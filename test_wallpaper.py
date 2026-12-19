from argparse import Namespace
from contextlib import nullcontext
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from PIL import Image
import requests

import discovery
import screening
import wallpaper as app


def reply(value):
    return dict(done=True, done_reason="stop", model=screening.MODEL,
                message={"content": json.dumps({"verdict": value})})


class Safety(unittest.TestCase):
    def test_startup_skips_sourcing_imports(self):
        subprocess.run([sys.executable, "-c",
                        "import sys, wallpaper; "
                        "assert not {'requests', 'discovery', 'screening', 'win32job'} & sys.modules.keys()"],
                       cwd=Path(__file__).parent, check=True, timeout=15)

    @patch("discovery.time.sleep")
    def test_backoff_is_bounded(self, sleep):
        session = requests.Session()
        response = requests.Response()
        response.status_code = 429
        response.headers["Retry-After"] = "25"
        response._content_consumed = True
        with patch.object(session, "get", return_value=response) as get:
            with self.assertRaises(RuntimeError):
                discovery.Wiki(session).get("https://example.invalid")
            self.assertEqual(get.call_count, 2)
            sleep.assert_any_call(25)

    def test_missing_model_response_does_not_publish(self):
        with TemporaryDirectory() as tmp, patch.object(discovery, "Wiki") as wiki, \
                patch.object(screening, "inspector") as model:
            wiki.return_value.candidates.return_value = [(Image.new("RGB", (640, 480)),
                                                           {"caption": "A bridge"})]
            model.return_value = nullcontext(Mock(side_effect=ValueError("Incomplete")))
            with self.assertRaises(ValueError):
                app.source(Path(tmp), (1280, 800), ["Bridges"], 1)
            self.assertFalse(list(Path(tmp).iterdir()))

    def test_metadata(self):
        for phrase in ("NSFW", "nUdE", "medical specimen", "AI_generated", "blood-stained",
                       "surgery", "dead bird", "gore", "maggots", "sex\u200bual", "carcass"):
            self.assertFalse(screening.clean(phrase), phrase)
        for phrase in ("Oddly shaped potato", "A rubber duck", "Glasswing butterfly"):
            self.assertTrue(screening.clean(phrase))

    def test_caption(self):
        for host in ("thumb", "upload", "other"):
            html = f"""<figure><img src="//{host}.wikimedia.org/wikipedia/commons/thumb/a/b/A%20tree.jpg/500px-x.jpg">
            <figcaption>The <b>tall</b> tree<sup class="reference">[7]</sup>.</figcaption></figure>"""
            expected = [] if host == "other" else [("A tree.jpg", "The tall tree.")]
            self.assertEqual(list(discovery.figures(html)), expected)
            self.assertFalse(list(discovery.figures(html.replace("tall", "dead"))))

    def test_credit_and_categories(self):
        meta = {k: {"value": v} for k, v in dict(Artist="<b>Photographer</b>",
                Categories="Gardens", LicenseShortName="CC0", Version=1.2).items()}
        info = dict(extmetadata=meta, width=900, height=700, mime="image/jpeg",
                    descriptionurl="file", url="image")
        self.assertIsNone(discovery.details(info))
        info["metadata"] = [{"name": "Make", "value": "Example"},
                            {"name": "Model", "value": "Camera"}]
        self.assertEqual(discovery.details(info)["author"], "Photographer")
        meta["Categories"]["value"] = "Gardens|AI-generated images"
        self.assertIsNone(discovery.details(info))
        del meta["Artist"]
        self.assertIsNone(discovery.details(info))

    def test_invalid_response(self):
        for change in ({"done": False}, {"done_reason": "length"}, {"model": "other"},
                       {"message": {"content": '{"verdict":"reject","verdict":"approve"}'}},
                       {"message": {"content": "yes"}}, {"message": {"content": "{}"}}):
            with self.assertRaises(ValueError):
                screening.verdict(reply("approve") | change)

    def test_all_reviews_required(self):
        for verdicts in [("approve", "approve", "reject"), ("uncertain",), ("reject",),
                         ("approve", "reject"), ("approve", "approve", "approve")]:
            session = Mock()
            session.post.return_value.json.side_effect = [reply(v) for v in verdicts]
            self.assertEqual(screening.approve(session, "local", Image.new("RGB", (80, 50)),
                                               "A tree"), verdicts[-1] == "approve")
            self.assertEqual(session.post.call_args_list[0].kwargs["json"]["messages"][0]["images"], [])

    def test_timeout(self):
        session = Mock()
        session.post.side_effect = requests.Timeout
        with self.assertRaises(requests.Timeout):
            screening.approve(session, "local", Image.new("RGB", (80, 50)), "A tree")


@patch.object(app, "resolution", return_value=(1280, 800))
@patch.object(app, "apply")
class Storage(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.available = self.root / "available"
        self.current = self.root / "current"
        self.available.mkdir()
        self.current.mkdir()
        self.image = Image.new("RGB", (800, 600))
        self.credit = dict(caption="A peaceful lake", author="Example")
        self.config = dict(capacity=4, threshold=1, categories=["Lakes"])
        self.args = Namespace(command="refresh", limit=None, dry_run=False)

    def seed(self):
        return app.publish(self.available, self.image, self.credit, (1280, 800))

    def test_offline_rotation(self, apply, size):
        for _ in range(3):
            self.seed()
        with patch.object(app, "source", side_effect=AssertionError):
            app.run(self.args, self.root, self.config)
        apply.assert_called_once()
        self.assertEqual(len(list(self.available.iterdir())), 2)
        image, meta = app.read(apply.call_args.args[0])
        self.assertEqual(image.size, (1280, 800))
        self.assertEqual(meta["author"], "Example")
        x, y, right, bottom = meta["box"]
        self.assertAlmostEqual((right-x)/(bottom-y), 4/3, places=2)

    def test_threshold(self, apply, size):
        self.seed()
        self.seed()
        with patch.object(app, "source", return_value=3) as source:
            app.run(self.args, self.root, self.config)
            self.assertEqual(source.call_args.args[-1], 3)
        apply.assert_called_once()

    def test_dry_run(self, apply, size):
        path = self.seed()
        self.args.dry_run = True
        with patch.object(app, "source", return_value=1):
            app.run(self.args, self.root, self.config)
        self.assertTrue(path.exists())
        apply.assert_not_called()

    def test_failed_apply(self, apply, size):
        previous = self.seed().replace(self.current / "old.jpg")
        cached = self.seed()
        apply.side_effect = OSError
        with self.assertRaises(OSError):
            app.rotate(self.root, size())
        self.assertTrue(previous.exists() and cached.exists())

    def test_corrupt_cache(self, apply, size):
        path = self.seed()
        path.write_bytes(path.read_bytes()[:-10])
        self.assertFalse(app.rotate(self.root, size()))
        apply.assert_not_called()

    def test_resolution_change(self, apply, size):
        self.seed()
        app.rotate(self.root, (1920, 1080))
        self.assertEqual(app.read(apply.call_args.args[0])[0].size, (1920, 1080))

    def test_empty_offline(self, apply, size):
        previous = self.seed().replace(self.current / "old.jpg")
        with patch.object(app, "source", return_value=0):
            self.assertEqual(app.run(self.args, self.root, self.config), 1)
        self.assertTrue(previous.exists())
        apply.assert_not_called()

    def test_interrupted_batch(self, apply, size):
        with patch.object(discovery, "Wiki") as wiki, patch.object(screening, "inspector") as model:
            wiki.return_value.candidates.return_value = [(self.image, self.credit)] * 3
            model.return_value = nullcontext(Mock(side_effect=[False, True, TimeoutError]))
            with self.assertRaises(TimeoutError):
                app.source(self.available, size(), ["Lakes"], 3)
        self.assertEqual(len(list(self.available.iterdir())), 1)
        apply.assert_not_called()

    def test_lock(self, apply, size):
        with app.exclusive(self.root), self.assertRaises(OSError):
            with app.exclusive(self.root):
                self.fail("lock bypassed")

    def test_shortcut_during_batch(self, apply, size):
        self.seed()
        with patch.object(app, "ROOT", self.root), app.exclusive(self.root), \
                patch.object(app, "source", side_effect=AssertionError):
            self.assertEqual(app.execute(self.args), 0)
            self.assertEqual(app.execute(self.args), 2)
        apply.assert_called_once()

    def test_unsafe_caption_control(self, apply, size):
        with patch.object(discovery, "Wiki") as wiki, patch.object(screening, "inspector") as model:
            wiki.return_value.candidates.return_value = [(self.image, self.credit)]
            model.return_value = nullcontext(Mock(return_value=True))
            with self.assertRaises(RuntimeError):
                app.source(self.available, size(), ["Lakes"], 1, validate=True)
        self.assertFalse(list(self.available.iterdir()))
        apply.assert_not_called()
