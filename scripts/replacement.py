"""Image-space light and motion for a cutout resting on a flat surface."""
import cv2 as cv
import numpy as np
from PIL import Image, ImageOps

from lighting import estimate


def direction(scene, roi, empty, mask, override=None, centre=None):
    """Infer the key from a neutral darkening beside the object, then scene peaks."""
    profile = estimate(scene)
    cx, cy = centre or (roi[1].start+mask.shape[1]/2, roi[0].start+mask.shape[0]/2)
    crop = scene[roi].astype('f')
    base = empty.astype('f')
    delta = np.linalg.norm(crop-base, axis=2)
    valid = mask > .9
    ratio = (crop.mean(2)+5)/(base.mean(2)+5)
    residual = np.linalg.norm(crop-base*ratio[:, :, None], axis=2)
    dark = valid & (ratio < .72) & (ratio > .18) & (residual < 23)
    body = valid & (delta > 34) & ~dark
    method = 'diffuse'
    dx = dy = 0.
    if override is not None:
        x, y = map(float, override)
        if not (0 <= x <= 1 and 0 <= y <= 1):
            raise ValueError('light must be a normalized position')
        dx = x*scene.shape[1]-cx
        dy = y*scene.shape[0]-cy
        method = 'manual'
    elif dark.sum() > max(12, .005*valid.sum()) and body.sum() > .02*valid.sum():
        dy, dx = np.mean(np.where(body), axis=1)-np.mean(np.where(dark), axis=1)
        if np.hypot(dx, dy) > min(mask.shape)*.1:
            method = 'shadow'
    if method == 'diffuse':
        dx = dy = 0.
        for x, y, _, power in profile['sources']:
            dx += power*(x*scene.shape[1]-cx)
            dy += power*(y*scene.shape[0]-cy)
        if np.hypot(dx, dy) > 1:
            method = 'highlights'
    norm = max(1., np.hypot(dx, dy))
    return float(dx/norm), float(dy/norm), method, profile


def prepare_object(size, roi, mask, spec, folder):
    """Validate once and resize the reusable cutout before opening the encoder."""
    with Image.open(folder/spec['image']) as image:
        rgba = ImageOps.exif_transpose(image).convert('RGBA')
        bounds = rgba.getchannel('A').point(lambda a: 255 if a > 32 else 0).getbbox()
        if not bounds or rgba.getchannel('A').getextrema()[0] == 255:
            raise ValueError('Use a transparent cutout without a baked shadow')
        rgba = rgba.crop(bounds)
    h, w = mask.shape
    # Anchor is the bottom centre in full-frame coordinates.
    ax, ay = map(float, spec['anchor'])
    x = round(ax*size[0])-roi[1].start
    y = round(ay*size[1])-roi[0].start
    width = round(float(spec['width'])*size[0])
    height = round(width*rgba.height/rgba.width)
    left, top = x-width//2, y-height
    if min(width, height) < 3 or left < 0 or top < 0 or left+width > w or y > h:
        raise ValueError('Expand polygon or adjust anchor and width')
    layer = np.asarray(rgba.resize((width, height), Image.Resampling.LANCZOS), dtype='f')
    area = np.s_[top:y, left:left+width]
    alpha = layer[:, :, 3:]/255
    if np.any((mask[area] < .98) & (alpha[:, :, 0] > .1)):
        raise ValueError('选区边界会截断物品，请扩大 polygon 或调整 anchor 和 width')
    return layer, area, x, y


def compose(scene, roi, empty, mask, spec, folder, *, prepared=None):
    insert = empty is None
    centre = None
    if insert:
        empty = scene[roi]
        ax, ay = map(float, spec['anchor'])
        centre = (ax*scene.shape[1], ay*scene.shape[0])
    dx, dy, method, profile = direction(scene, roi, empty, mask, spec.get('light'), centre)
    print('key direction (right, down)', round(dx, 3), round(dy, 3), method,
          'scene lights', profile['sources'])
    if prepared is None:
        prepared = prepare_object((scene.shape[1], scene.shape[0]), roi, mask, spec, folder)
    layer, area, x, y = prepared
    height, width = layer.shape[:2]
    h, w = mask.shape
    top, left = area[0].start, area[1].start
    alpha = layer[:, :, 3:]/255
    yy, xx = np.indices((h, w), dtype='f')
    u, v = (xx-x)/width, (yy-y)/width
    def spot(a, b, sx, sy):
        return np.exp(-((u-a)/sx)**2-((v-b)/sy)**2)

    # Project the silhouette onto the surface, soften far edges and retain grain.
    projection = np.float32([[1, .49*dx, -height*.49*dx],
                             [0, .56, -height*(.73+.25*dy)]])
    projection[:, 2] += [left, y]
    cast = cv.warpAffine(alpha, projection, (w, h))
    def blur(k):
        return cv.GaussianBlur(cast, (0, 0), max(.6, width*k))
    contact = .66*spot(0, -.035, .32, .126)+.17*spot(0, 0, .24, .039)
    strength = .2 if method == 'diffuse' else .42
    shading = (1-contact)*(1-strength*(.74*blur(.035)+.26*blur(.09)))

    # A slight local colour bounce around the point of contact.
    rgb = layer[:, :, :3]
    tint = rgb[alpha[:, :, 0] > .5].mean(0) if alpha.max() > .5 else rgb.mean((0, 1))
    bounce = spot(0, -.02, .41, .21)[:, :, None]*(tint-tint.mean())*.085
    px, py = u[area]*2, (v[area]*width/height+.5)*2
    facing = np.clip(px*dx+py*dy, -1, 1)
    exposure = np.clip(np.median(empty)/154, .65, 1.12)
    gain = exposure*(.95+.15*facing-.37*np.maximum(py, 0)**1.6)
    color = (.88*rgb+.12*rgb.mean(2, keepdims=True))*gain[:, :, None]+6
    color += np.float32([6, 0, -6])*profile['ambient']
    for sx, sy, _, power in profile['sources']:
        ix, iy = int(sx*scene.shape[1]), int(sy*scene.shape[0])
        hue = scene[max(0,iy-8):iy+9, max(0,ix-8):ix+9].mean((0, 1))
        angle = np.arctan2(iy-top-roi[0].start-height/2, ix-x-roi[1].start)
        rim = np.exp(-((px-.87*np.cos(angle))**2+(py-.87*np.sin(angle))**2)/.084)
        color += rim[:, :, None]*power*(hue*.08+(hue-hue.mean())*.21)
    soft = max(.5, width*.0027)
    a = cv.GaussianBlur(alpha, (0, 0), soft)[:, :, None]
    paint = cv.GaussianBlur(color*alpha, (0, 0), soft)
    if insert:
        # Preserve the live video under partially transparent pixels and shadows.
        transmission = shading.copy()
        transmission[area] *= 1-a[:, :, 0]
        bounce[area] = bounce[area]*(1-a)+paint
        return Overlay(roi, mask, (1-transmission)*mask, bounce*mask[:, :, None],
                       spec.get('track', False))
    surface = empty*shading[:, :, None]+bounce
    surface[area] = surface[area]*(1-a)+paint
    # Leave live texture outside the original silhouette and its replacement.
    diff = np.linalg.norm(scene[roi].astype('f')-empty, axis=2)
    repair = ((diff > 32) & (mask > .96)).astype('uint8')
    k = max(3, round(width*.025) | 1)
    kernel = cv.getStructuringElement(cv.MORPH_ELLIPSE, (k, k))
    repair = cv.morphologyEx(repair, cv.MORPH_OPEN, kernel)
    repair = cv.dilate(cv.morphologyEx(repair, cv.MORPH_CLOSE, kernel), kernel, iterations=3)
    cover = np.maximum(repair.astype('f'), np.clip((1-shading)*9, 0, 1))
    cover[area] = np.maximum(cover[area], a[:, :, 0])
    cover = cv.GaussianBlur(cover, (0, 0), max(1., width*.018))
    cover[area] = np.maximum(cover[area], np.minimum(1, 4*a[:, :, 0]))
    return surface.clip(0, 255).astype('uint8'), mask*cover


class Motion:
    """Track a rigid patch across adjacent frames. Stop on insufficient evidence."""
    def __init__(self, roi, alpha):
        self.roi = roi
        self.alpha = alpha
        self.previous = None
        self.transform = np.eye(3)

    def motion(self, frame):
        gray = cv.cvtColor(frame, cv.COLOR_RGB2GRAY)
        h, w = gray.shape
        def warp(image):
            matrix = self.transform[:2].copy()
            matrix[:, 2] += matrix[:, :2] @ [self.roi[1].start, self.roi[0].start]
            return cv.warpAffine(image, matrix, (w, h))
        if self.previous is not None:
            mask = (warp(self.alpha) > .5).astype('uint8')
            pts = cv.goodFeaturesToTrack(self.previous, 160, .006, 6, mask=mask)
            if pts is None or len(pts) < 5:
                raise ValueError('Tracking failed: too few features')
            nxt, ok, _ = cv.calcOpticalFlowPyrLK(self.previous, gray, pts, None,
                                                 winSize=(25, 25), maxLevel=3)
            keep = ok.ravel() == 1
            if keep.sum() < 5:
                raise ValueError('Tracking lost')
            step, good = cv.estimateAffinePartial2D(pts[keep], nxt[keep], ransacReprojThreshold=2)
            if step is None or good.sum() < 5 or not .9 < np.linalg.det(step[:, :2]) < 1.1:
                raise ValueError('Unstable tracking, split the shot')
            self.transform = np.vstack((step, [0, 0, 1])) @ self.transform
        self.previous = gray
        return warp


class Tracker(Motion):
    def __init__(self, roi, alpha, plate):
        super().__init__(roi, alpha)
        self.plate = plate

    def apply(self, frame):
        h, w = frame.shape[:2]
        warp = self.motion(frame)
        a = warp(self.alpha)
        plate = warp(self.plate)
        # Estimate local exposure change on the transition band, excluding the object.
        ring = ((a > .015) & (a < .35)).astype('f')
        if ring.sum() > 32:
            size = max(1, w//8), max(1, h//8)
            def smooth(v):
                return cv.GaussianBlur(cv.resize(v, size, interpolation=cv.INTER_AREA),
                                       (0, 0), max(1., self.alpha.shape[1]/64))
            diff = np.clip(frame.astype('f')-plate, -24, 24)
            correction = smooth(diff*ring[:, :, None])/(smooth(ring)[:, :, None]+.008)
            plate = cv.add(plate, cv.resize(correction, (w, h)), dtype=cv.CV_8U)
        return cv.blendLinear(plate, frame, a, 1-a)


class Overlay:
    def __init__(self, roi, mask, opacity, color, track):
        self.roi = roi
        self.opacity = opacity.astype('f')
        self.color = color.astype('f')
        self.tracker = Motion(roi, mask) if track else None

    def apply(self, frame):
        if self.tracker:
            warp = self.tracker.motion(frame)
            alpha, rgb, target = warp(self.opacity), warp(self.color), frame
        else:
            alpha, rgb, target = self.opacity, self.color, frame[self.roi]
        target[:] = np.clip(target*(1-alpha[:, :, None])+rgb, 0, 255)
        return frame
