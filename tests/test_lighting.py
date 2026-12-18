import sys
import unittest
from pathlib import Path
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from lighting import estimate, Lighting


class LightingTests(unittest.TestCase):
    def test_flat(self):
        self.assertEqual(estimate(np.full((100, 100, 3), 90, np.uint8))["sources"], [])

    def test_direction_and_tint(self):
        for left in (True, False):
            bg = np.full((180, 320, 3), 48, np.uint8)
            if left:
                bg[50:130, 15:75] = [255, 190, 90]
            else:
                bg[50:130, 245:305] = [90, 190, 255]
            profile = estimate(bg)
            x, _, tone, _ = profile["sources"][0]
            self.assertEqual(x < .5, left)
            self.assertEqual(tone > 0, left)
            scene = Lighting(320, 180, profile)
            for center in (140, 180):
                mask = np.zeros((180, 320), np.float32)
                mask[:, center-60:center+60] = 1
                out = scene.apply(np.full_like(bg, 90), mask)
                self.assertEqual(out[90, center-59].mean() > out[90, center+58].mean(), left)


if __name__ == "__main__":
    unittest.main()
