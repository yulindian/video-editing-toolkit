import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from replacement import compose, direction, Tracker, object_asset


class ReplacementTests(unittest.TestCase):
    def setUp(self):
        self.scene = np.full((180, 240, 3), 150, np.uint8)
        self.roi = np.s_[10:170, 20:220]
        self.empty = self.scene[self.roi].copy()
        self.mask = np.ones((160, 200), np.float32)

    def test_shadow_direction(self):
        self.scene[70:110, 90:150] = [210, 45, 65]
        self.scene[110:128, 64:118] = 65
        x, y, method, _ = direction(self.scene, self.roi, self.empty, self.mask)
        self.assertEqual(method, "shadow")
        self.assertGreater(x, 0)
        self.assertLess(y, 0)

    def test_light_and_contact(self):
        with tempfile.TemporaryDirectory() as name:
            img = Image.new('RGBA', (80, 80))
            ImageDraw.Draw(img).ellipse((0, 0, 79, 79), fill=(210, 80, 65, 255))
            img.save(Path(name)/"item.png")
            spec = dict(image="item.png", width=.33, anchor=[.5, 2/3])
            for x in (0, 1):
                spec["light"] = [x, .35]
                plate, mask = compose(self.scene, self.roi, self.empty, self.mask, spec, Path(name))
                self.assertLess(plate[111, 100].mean(), 100)
                self.assertGreater(mask[70, 100], .99)
                self.assertEqual(mask[0, 0], 0)
                self.assertEqual(plate[70, 120].mean() > plate[70, 80].mean(), x == 1)
                self.assertEqual(plate[97, 56].mean() < plate[97, 144].mean(), x == 1)
            spec['width'] = 1
            with self.assertRaises(ValueError):
                compose(self.scene, self.roi, self.empty, self.mask, spec, Path(name))

    def test_builtin_objects(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("apple", "mug", "can", "plant"):
                spec = dict(image="builtin:"+name, width=.22, anchor=[.5, .75])
                plate, mask = compose(self.scene, self.roi, self.empty, self.mask, spec, Path(folder))
                self.assertGreater(mask[108, 100], .9)
                self.assertFalse(np.array_equal(plate, self.empty))
            with self.assertRaises(ValueError):
                object_asset(Path(folder), "builtin:unknown")

    def test_tracking(self):
        texture = np.random.default_rng(13).integers(0, 255, self.scene.shape, dtype=np.uint8)
        plate = self.empty.copy()
        plate[60:80, 80:100] = 0
        tracker = Tracker(self.roi, self.mask, plate)
        tracker.apply(texture)
        moved = tracker.apply(np.roll(texture, 7, axis=1))
        self.assertEqual(moved[80, 125].max(), 0)
        self.assertEqual(moved[80, 102].min(), 150)
