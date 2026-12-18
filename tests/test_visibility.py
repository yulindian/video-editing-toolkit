import json
import subprocess as sp
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from visibility import render, region


class VisibilityTests(unittest.TestCase):
    def test_static_scene(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            src, cfg, out = root/"桌面.mp4", root/"test.json", root/"out.mp4"
            sp.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "color=c=gray:s=320x180:r=10:d=4,"
                    "drawbox=x=100:y=60:w=48:h=40:color=red:t=fill:enable='between(n,10,29)',"
                    "drawbox=x=230:y=20:w=50:h=50:color=white:t=fill:enable='gte(t,2)'",
                    "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
                    "-c:v", "libx264", "-c:a", "aac", str(src)], check=True)
            data = {"video": src.name, "empty": 0.3, "visible": 1.2,
                    "polygon": [[.25,.25],[.52,.25],[.52,.65],[.25,.65]],
                    "events": [[.5,"show"],[1.5,"hide"],[2.01,"original"],[3.1,"show"]]}
            cfg.write_text(json.dumps(data), encoding="utf8")
            render(cfg, out)
            buf = sp.check_output(["ffmpeg","-v","error","-i",str(out),"-pix_fmt","rgb24",
                                   "-f","rawvideo","-"])
            frames = np.frombuffer(buf, np.uint8).reshape(-1,180,320,3)
            self.assertEqual(len(frames), 40)
            self.assertEqual(np.flatnonzero(frames[:,80,125,0] > 200).tolist(),
                             [*range(5,15), *range(21,30), *range(31,40)])
            self.assertEqual(np.flatnonzero(frames[:,40,250,0] > 200).tolist(), list(range(20,40)))
            def audio_hash(path):
                return sp.check_output(["ffmpeg","-v","error","-i",str(path),
                                        "-map","0:a","-c","copy","-f","hash","-"])
            self.assertEqual(audio_hash(src), audio_hash(out))
            for events in ([[4,"original"]], [[0,"original"],[0,"original"]], [[0,"bad"]]):
                cfg.write_text(json.dumps(dict(data, events=events)), encoding="utf8")
                with self.assertRaises(ValueError):
                    render(cfg, plan=True)

    def test_invalid_region(self):
        with self.assertRaises(ValueError):
            region({"polygon":[[0,0],[1,0],[1,2]]}, 320, 180)
