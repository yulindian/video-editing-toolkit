import json
from fractions import Fraction
from pathlib import Path
import subprocess as sp
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from media import Media, read_job
from toolkit import execute


class JobTests(unittest.TestCase):
    def test_invalid_jobs(self):
        with TemporaryDirectory() as directory:
            config = Path(directory)/"test.json"
            for data, field in [
                ({"cuts": [], "events": []}, "cuts"),
                ({"cuts": [[0, 1]]}, "images"),
                ({"events": [[0, "hide"]], "polygon": []}, "empty"),
                ({"events": [[0, "replace"]], "polygon": [], "empty": 1,
                  "replacement": {"anchor": [0, 0], "image": "test", "width": .2,
                                  "track": "false"}}, "track"),
                ({"events": [[0]]}, "events"),
            ]:
                config.write_text(json.dumps(dict(data, video="input.mp4")), encoding="utf8")
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                    read_job(config)
            config.write_text('{"video":"a","video":"b"}', encoding="utf8")
            with self.assertRaisesRegex(ValueError, "video"):
                read_job(config)

    def test_frame_rounding(self):
        media = Media(Path("x"), 320, 180, Fraction(25), Fraction(1), {}, 0)
        self.assertEqual(media.frame("0.0401"), 2)
        self.assertEqual(media.frame("0.04"), 1)
        with self.assertRaises(ValueError):
            media.timeline([["0.03", "a"], ["0.04", "b"]])
        for t in ("-1", "0.999", "1"):
            with self.assertRaises(ValueError):
                media.frame(t)

    def test_all_routes_without_model(self):
        with TemporaryDirectory() as name:
            folder = Path(name)
            sp.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "color=c=gray:s=160x120:d=1:r=10", "-c:v", "libx264",
                    str(folder/"input.mp4")], check=True)
            config = folder/"job.json"
            def write(**settings):
                config.write_text(json.dumps(dict(settings, video="input.mp4")), encoding="utf8")
            write(cuts=[[0, "builtin:04"]])
            execute(config)
            self.assertFalse(list(folder.glob("mask-*")))
            shape = [[.1,.1],[.9,.1],[.9,.9],[.1,.9]]
            write(events=[[0, "hide"]], empty=0, polygon=shape)
            out = folder/"test.mp4"
            execute(config, out)
            with self.assertRaises(ValueError):
                execute(config, out)
            image = Image.new("RGBA", (32, 32))
            image.paste((250, 0, 0, 255), (2, 2, 30, 30))
            image.save(folder/"asset.png")
            write(events=[[.2, "replace"], [.6, "original"]], empty=0, polygon=shape,
                  replacement=dict(image="asset.png", width=.2, anchor=[.5,.6]))
            result = folder/"new.mp4"
            execute(config, result)
            raw = sp.check_output(["ffmpeg", "-v", "error", "-i", str(result),
                                   "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
            reds = raw[(56*160+80)*3::160*120*3]
            self.assertEqual([i for i, c in enumerate(reds) if c > 165], [2,3,4,5])

    def test_insert_without_clean_plate(self):
        with TemporaryDirectory() as name:
            folder = Path(name)
            sp.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "color=c=gray:s=160x120:d=1:r=10", "-c:v", "libx264",
                    str(folder/"input.mp4")], check=True)
            item = Image.new("RGBA", (32, 32))
            item.paste((250, 0, 0, 255), (2, 2, 30, 30))
            item.save(folder/"asset.png")
            config = folder/"job.json"
            data = dict(video="input.mp4", polygon=[[0,0],[1,0],[1,1],[0,1]],
                        events=[[.2, "insert"], [.6, "original"], [.8, "insert"]])
            config.write_text(json.dumps(data), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "insertion"):
                read_job(config)
            data["insertion"] = dict(image="asset.png", width=.2, anchor=[.5,.6])
            config.write_text(json.dumps(data), encoding="utf8")
            result = folder/"insert.mp4"
            execute(config, result)
            raw = sp.check_output(["ffmpeg", "-v", "error", "-i", str(result),
                                   "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
            reds = raw[(56*160+80)*3::160*120*3]
            self.assertEqual([i for i, c in enumerate(reds) if c > 165], [2,3,4,5,8,9])
