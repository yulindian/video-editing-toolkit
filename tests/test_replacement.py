import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from replacement import compose, direction, Tracker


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

    def test_tracking(self):
        texture = np.random.default_rng(13).integers(0, 255, self.scene.shape, dtype=np.uint8)
        plate = self.empty.copy()
        plate[60:80, 80:100] = 0
        tracker = Tracker(self.roi, self.mask, plate)
        tracker.apply(texture)
        moved = tracker.apply(np.roll(texture, 7, axis=1))
        self.assertEqual(moved[80, 125].max(), 0)
        self.assertEqual(moved[80, 102].min(), 150)

    def test_live_insert(self):
        with tempfile.TemporaryDirectory() as name:
            img = Image.new("RGBA", (80, 80))
            ImageDraw.Draw(img).ellipse((0, 0, 79, 79), fill=(220, 40, 40, 255))
            img.save(Path(name)/"item.png")
            spec = dict(image="item.png", width=.26, anchor=[.5, 2/3], light=[.9,.1])
            overlay = compose(self.scene, self.roi, None, self.mask, spec, Path(name))
            first = overlay.apply(self.scene.copy())
            second = overlay.apply(self.scene.copy()+50)
            self.assertGreater(second[121, 120, 0], first[121, 120, 0])
            self.assertLess(second[121, 120, 0], 200)
            self.assertEqual(second[0,0,0], 200)
            spec["track"] = True
            overlay = compose(self.scene, self.roi, None, self.mask, spec, Path(name))
            texture = np.random.default_rng(12).integers(0, 255, self.scene.shape, dtype=np.uint8)
            initial = overlay.apply(texture.copy())
            moved = overlay.apply(np.roll(texture, 6, axis=1))
            np.testing.assert_allclose(initial[91, 120], moved[91, 126], atol=3)
