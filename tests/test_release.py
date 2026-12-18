import hashlib
import json
from pathlib import Path
import subprocess as sp
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"tools"))
sys.path.insert(0, str(ROOT/"scripts"))
from package_skill import build, NAME
from media import validate_object
import visibility


class ReleaseTests(unittest.TestCase):
    def test_coordinates(self):
        spec = dict(image="test.png", anchor=[0.5, 0.7], width=.2)
        for bad in (dict(light=[2, 0]), dict(light=[0]), dict(anchor=[True, 1]),
                    dict(width=True), dict(image=" ")):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_object({**spec, **bad}, "insertion")

    def test_portable_archive(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            first = build(root/"a")
            self.assertEqual(first.read_bytes(), build(root/"b").read_bytes())
            self.assertEqual(hashlib.sha256(first.read_bytes()).hexdigest(),
                             Path(str(first)+".sha256").read_text().split()[0])
            with ZipFile(first) as archive:
                archive.extractall(root)
            skill = root/NAME
            self.assertEqual(len(list(skill.rglob("*.webp"))), 6)
            self.assertEqual(len(list((skill/"references").glob("*.md"))), 4)
            self.assertIn("name: "+NAME, (skill/"SKILL.md").read_text("utf8"))
            sp.run([sys.executable, "-E", "-c",
                    "import sys; sys.path.insert(0,'scripts'); import switch, visibility, toolkit; "
                    "from pathlib import Path; assert Path(visibility.__file__).resolve().parent == Path('scripts').resolve()"],
                   cwd=skill, check=True)

    def test_mixed_intervals(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            sp.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "testsrc2=s=320x180:d=1:r=10", "-c:v", "libx264", str(root/"test.mp4")],
                   check=True)
            item = Image.new("RGBA", (40, 40))
            item.paste((250, 0, 0, 255), (2, 2, 38, 38))
            item.save(root/"test.png")
            spec = dict(image="test.png", width=.2, anchor=[.5,.6], track=True)
            job = dict(video="test.mp4", empty=0, insertion=spec, replacement=spec,
                       polygon=[[0,0],[1,0],[1,1],[0,1]],
                       events=[[0,"replace"],[.2,"original"],[.3,"insert"],[.5,"hide"],
                               [.6,"replace"],[.8,"original"]])
            config = root/"job.json"
            config.write_text(json.dumps(job), encoding="utf8")
            with patch.object(visibility, "prepare_object", wraps=visibility.prepare_object) as prep, \
                 patch.object(sp, "check_output", wraps=sp.check_output) as calls:
                visibility.render(config, root/"out.mp4")
                self.assertEqual(prep.call_count, 2)
                self.assertEqual(sum(c.args[0][0] == "ffmpeg" for c in calls.call_args_list), 1)
            raw = sp.check_output(["ffmpeg", "-v", "error", "-i", str(root/"out.mp4"),
                                   "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
            self.assertEqual(len(raw), 320*180*3*10)
            for index in [0, 1, 3, 4, 6, 7]:
                pos = (320*180*index + 76*320+160)*3
                self.assertGreater(raw[pos], raw[pos+1]+60)
