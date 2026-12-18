"""Image-space lighting for RGB frames. Source positions are relative to the fitted plate."""
import cv2 as cv
import numpy as np


def estimate(rgb):
    """Rank broad highlights and compact practical lights, suppress nearby duplicates."""
    thumb = cv.resize(rgb, (96, 64), interpolation=cv.INTER_AREA).astype(np.float32)
    smooth = cv.GaussianBlur(thumb, (0, 0), 2)
    lum = smooth @ np.array([.24, .66, .10], np.float32)
    baseline = np.median(lum)
    chroma = float(np.median(smooth[:, :, 0] - smooth[:, :, 2]))
    ambient = round(float(np.clip(chroma / 90, -1, 1)), 3)
    contrast = float(np.percentile(lum, 98) - np.percentile(lum, 15))
    sources = []
    if contrast > 14:
        peaks = (lum - baseline) * .65 + .35 * (lum - cv.GaussianBlur(lum, (0, 0), 12))
        yy, xx = np.indices(lum.shape)
        for _ in range(3):
            y, x = np.unravel_index(peaks.argmax(), peaks.shape)
            score = peaks[y, x]
            if score < max(13, .19 * contrast) or lum[y, x] < 52:
                break
            region = (xx - x)**2 + (yy - y)**2 <= 36
            weights = np.maximum(lum[region] - baseline, 1)
            red, green, blue = np.average(smooth[region], axis=0, weights=weights)
            tone = np.clip((red - blue - .47*chroma - .28 * max(0, green - red)) / 70, -1, 1)
            sources.append([round(float(z), 3) for z in
                            ((x+.5)/96, (y+.5)/64, tone, np.clip(score/82, .16, 1))])
            peaks[((xx-x)/21)**2 + ((yy-y)/22)**2 < 1] = -999
    return {"ambient": ambient, "sources": sources}


class Lighting:
    def __init__(self, w, h, profile):
        self.size = w, h
        scale = 480 / max(w, h)
        self.small = sw, sh = max(1, round(w*scale)), max(1, round(h*scale))
        y, x = np.indices((sh, sw), dtype=np.float32)
        unit = min(sw, sh)
        self.sources = []
        self.fill = np.zeros((sh, sw, 3), np.float32)
        for u, v, tone, power in profile["sources"]:
            dx, dy = sw*u-x, sh*v-y
            dist = np.sqrt(dx*dx + dy*dy + (.14*unit)**2)
            strength = power / (1 + (dist/(unit*.76))**2)
            tint = np.array([1+.65*tone, .84, .82-.53*tone], np.float32)
            self.fill += (strength*4)[:, :, None] * tint
            self.sources.append((dx/dist, dy/dist, strength, tint))
        self.fill = np.minimum(self.fill, 10)
        z = np.arange(256, dtype=np.float32)
        mid = np.maximum(0, np.sin(z*np.pi/255))**.85
        warm = profile["ambient"]
        shift = np.array([4*warm-3, -3, -9*warm-1], np.float32)
        self.lut = np.clip(z[:, None, None]+mid[:, None, None]*shift, 0, 255).astype(np.uint8)

    def apply(self, rgb, alpha):
        # Outward normals follow the moving silhouette. Emitters stay fixed in the room.
        a = cv.resize(alpha, self.small, interpolation=cv.INTER_AREA)
        soft = cv.GaussianBlur(a, (0, 0), 2.6)
        wide = cv.GaussianBlur(a, (0, 0), 8)
        nx = -cv.Sobel(wide, cv.CV_32F, 1, 0)
        ny = -cv.Sobel(wide, cv.CV_32F, 0, 1)
        norm = np.sqrt(nx*nx + ny*ny + .00016)
        rim = (.85*np.maximum(a-soft, 0) + .65*np.maximum(a-wide, 0))/norm
        light = self.fill.copy()
        for dx, dy, strength, tint in self.sources:
            amount = np.maximum(0, nx*dx+ny*dy)*strength*rim
            light += amount[:, :, None]*tint*65
        extra = cv.resize(np.clip(light, 0, 80).astype(np.uint8), self.size)
        # Reduce chroma contamination only near matte edges, without assuming a green screen.
        band = cv.resize(np.clip((1-soft)*1.6, 0, 1), self.size)
        gray = cv.cvtColor(rgb, cv.COLOR_RGB2GRAY)
        gray = cv.cvtColor(gray, cv.COLOR_GRAY2RGB)
        clean = cv.blendLinear(rgb, gray, 1-.46*band, .46*band)
        return cv.add(cv.LUT(clean, self.lut), extra)
