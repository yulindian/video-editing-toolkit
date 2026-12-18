"""Timed local editing of SDR footage."""
import argparse
import subprocess as sp
import tempfile
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from replacement import Tracker, compose, prepare_object
from media import FF, Media, check, check_output, read_job


class FixedPatch:
    """Apply a static reference frame or a stationary replacement."""
    def __init__(self, roi, mask, plate):
        self.roi = roi
        self.mask = mask
        self.plate = plate

    def apply(self, frame):
        frame[self.roi] = cv2.blendLinear(self.plate, frame[self.roi], self.mask, 1-self.mask)
        return frame


def region(data, w, h):
    vertices = np.asarray(data["polygon"], dtype=float)
    check(vertices.ndim == 2 and vertices.shape[1] == 2 and len(vertices) >= 3
          and np.all((vertices >= 0) & (vertices <= 1)), "Invalid normalized polygon")
    points = np.rint(vertices * [w-1, h-1]).astype(np.int32)
    check(cv2.contourArea(points) > 1, "Region too small")
    mask = np.zeros((h, w), np.uint8)
    cv2.fillPoly(mask, [points], 255)
    feather = float(data.get("feather", 6))
    check(0 <= feather <= min(w, h), "Invalid feather in pixels")
    if feather:
        # Feather inwards so the user-selected boundary is a hard limit.
        distance = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
        alpha = np.minimum(distance / feather, 1)
        check(alpha.max() >= 1, "Reduce feather or enlarge polygon")
    else:
        alpha = mask.astype(np.float32) / 255
    x, y, rw, rh = cv2.boundingRect(points)
    roi = np.s_[y:y+rh, x:x+rw]
    return roi, alpha[roi].copy()


def render(config, out=None, plan=False, *, job=None):
    data = job if job is not None else read_job(config, "events")
    media = Media.open(config.parent, data)
    src, w, h, fps = media.src, media.w, media.h, media.fps
    timeline = media.timeline(data["events"])
    roi, alpha = region(data, w, h)
    decode = FF + ["-i", str(src), "-map", "0:v:0"]
    filters = f"setpts=PTS-STARTPTS,fps={fps},scale={w}:{h}"
    raw = ["-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    size = w*h*3

    def reference(value, full=False):
        if isinstance(value, dict):
            with Image.open(config.parent / value["image"]) as im:
                plate = ImageOps.exif_transpose(im).convert("RGB")
                check(plate.size == (w, h), f"Expected {w}x{h} aligned image")
                return np.asarray(plate)[roi].copy()
        n = media.frame(value)
        buf = sp.check_output(decode + ["-vf", filters + f",select=eq(n\\,{n})",
                                        "-frames:v", "1"] + raw)
        check(len(buf) == size, f"No reference frame at {value}")
        frame = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
        return frame if full else frame[roi].copy()

    cues = {n: state for n, _, state in timeline}
    print(w, h, fps, "frame events", sorted(cues.items()))
    states = set(cues.values())
    empty = reference(data["empty"]) if states & {"hide", "replace"} else None
    fixed = {"original": None}
    if "hide" in states:
        fixed["hide"] = FixedPatch(roi, alpha, empty)
    if "show" in states:
        fixed["show"] = FixedPatch(roi, alpha, reference(data["visible"]))
    objects = {}
    for action, section in (("insert", "insertion"), ("replace", "replacement")):
        if action in states:
            spec = data[section]
            objects[action] = spec, prepare_object((w, h), roi, alpha, spec, config.parent)

    def start(state, frame):
        if state in fixed:
            return fixed[state]
        spec, prepared = objects[state]
        result = compose(frame, roi, empty if state == "replace" else None,
                         alpha, spec, config.parent, prepared=prepared)
        if state == "insert":
            return result
        plate, mask = result
        effect = Tracker if spec.get("track", False) else FixedPatch
        return effect(roi, mask, plate)

    if plan:
        for _, sec, state in timeline:
            if state in objects:
                start(state, reference(sec, full=True))
        return
    check_output(out)
    encode = media.encoder(16)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        part = Path(tmp) / "output.mp4"
        with sp.Popen(decode + ["-vf", filters] + raw, stdout=sp.PIPE) as dec, \
                sp.Popen(encode + [str(part)], stdin=sp.PIPE) as enc:
            try:
                count = 0
                active = None
                while buf := dec.stdout.read(size):
                    check(len(buf) == size, "Incomplete frame")
                    if count in cues or active is not None:
                        frame = np.frombuffer(buf, np.uint8).reshape(h, w, 3).copy()
                        if count in cues:
                            active = start(cues[count], frame)
                        if active is not None:
                            buf = active.apply(frame).tobytes()
                    enc.stdin.write(buf)
                    count += 1
                enc.stdin.close()
                check(dec.wait() == 0 and enc.wait() == 0 and count > max(cues),
                      "Render failed or event exceeds decoded frames")
            finally:
                for proc in (dec, enc):
                    if proc.poll() is None:
                        proc.kill()
        media.verify(part, count)
        part.rename(out)
        print(count, "frames", out)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("config", type=Path)
    parser.add_argument("out", type=Path, nargs="?")
    parser.add_argument("--plan", action="store_true")
    args = parser.parse_args()
    try:
        render(args.config.resolve(), args.out, args.plan)
    except (ValueError, OSError, KeyError, TypeError, ArithmeticError, sp.CalledProcessError) as exc:
        parser.error(str(exc))
