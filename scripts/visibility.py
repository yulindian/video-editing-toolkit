"""Timed local visibility changes on locked-off SDR footage."""
import argparse
import json
import math
import subprocess as sp
import tempfile
from fractions import Fraction
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from replacement import Tracker, compose

FF = ["ffmpeg", "-v", "error", "-nostdin", "-n"]


def check(ok, message):
    if not ok:
        raise ValueError(message)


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


def render(config, out=None, plan=False):
    data = json.loads(config.read_text(encoding="utf-8-sig"), parse_float=str)
    src = (config.parent / data["video"]).resolve(strict=True)
    streams = json.loads(sp.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(src)]))["streams"]
    video = next(s for s in streams if s["codec_type"] == "video")
    audio = next((s for s in streams if s["codec_type"] == "audio"), {})
    check(video.get("color_transfer") not in ("smpte2084", "arib-std-b67"), "Convert HDR to SDR first")
    fps = Fraction(data.get("fps", video["avg_frame_rate"]))
    check(0 < fps <= 240, "Invalid fps")
    w, h = video["width"], video["height"]
    if any(int(meta.get("rotation", 0)) % 180 for meta in video.get("side_data_list", [])):
        w, h = h, w
    w, h = w+w%2, h+h%2
    roi, alpha = region(data, w, h)
    decode = FF + ["-i", str(src), "-map", "0:v:0"]
    filters = f"setpts=PTS-STARTPTS,fps={fps},scale={w}:{h}"
    raw = ["-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
    size = w*h*3

    def frame_number(sec):
        t = Fraction(sec)
        check(t >= 0 and ("duration" not in video or t < Fraction(video["duration"])),
              f"Time outside video: {t}")
        return math.ceil(t * fps)

    def reference(value, full=False):
        if isinstance(value, dict):
            with Image.open(config.parent / value["image"]) as im:
                plate = ImageOps.exif_transpose(im).convert("RGB")
                check(plate.size == (w, h), f"Expected {w}x{h} aligned image")
                return np.asarray(plate)[roi].copy()
        n = frame_number(value)
        buf = sp.check_output(decode + ["-vf", filters + f",select=eq(n\\,{n})",
                                        "-frames:v", "1"] + raw)
        check(len(buf) == size, f"No reference frame at {value}")
        frame = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
        return frame if full else frame[roi].copy()

    plates = {"original": None}
    cues = {}
    tracker = None
    masks = {}
    for sec, state in data["events"]:
        n = frame_number(sec)
        check(n not in cues, "Events collide on the same frame")
        check(state in ("hide", "show", "original", "replace"), f"Unknown state: {state}")
        if state == "replace":
            spec = data["replacement"]
            plates[n], masks[n] = compose(reference(sec, full=True), roi, reference(data["empty"]),
                                alpha, spec, config.parent)
            if spec.get("track", False):
                if tracker is not None:
                    raise ValueError("Use one tracked replacement interval per render")
                tracker = Tracker(roi, masks[n], plates[n])
        elif state not in plates:
            key = "empty" if state == "hide" else "visible"
            check(key in data, f"Missing {key} reference for {state}")
            plates[state] = reference(data[key])
        cues[n] = state
    check(cues, "No events")
    print(w, h, fps, "frame events", sorted(cues.items()))
    if plan:
        return
    check(out and out.suffix.lower() == ".mp4" and not out.exists(), "Choose a new MP4 path")
    offset = float(audio.get("start_time", 0)) - float(video.get("start_time", 0))
    encode = FF + ["-f", "rawvideo", "-s", f"{w}x{h}", "-r", str(fps), "-pix_fmt", "rgb24",
                   "-i", "-", "-itsoffset", str(offset), "-i", str(src), "-map", "0:v", "-map",
                   "1:a:0?", "-c:a", "copy" if audio.get("codec_name") == "aac" else "aac",
                   "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        part = Path(tmp) / "output.mp4"
        with sp.Popen(decode + ["-vf", filters] + raw, stdout=sp.PIPE) as dec, \
                sp.Popen(encode + [str(part)], stdin=sp.PIPE) as enc:
            try:
                count = 0
                plate = None
                while buf := dec.stdout.read(size):
                    check(len(buf) == size, "Incomplete frame")
                    if count in cues:
                        blend = masks.get(count, alpha)
                        plate = plates[count] if cues[count] == "replace" else plates[cues[count]]
                    if plate is not None:
                        frame = np.frombuffer(buf, np.uint8).reshape(h, w, 3).copy()
                        if tracker is not None and plate is tracker.plate:
                            frame = tracker.apply(frame)
                        else:
                            frame[roi] = cv2.blendLinear(plate, frame[roi], blend, 1-blend)
                        buf = frame.tobytes()
                    enc.stdin.write(buf)
                    count += 1
                enc.stdin.close()
                check(dec.wait() == 0 and enc.wait() == 0 and count > max(cues),
                      "Render failed or event exceeds decoded frames")
            finally:
                for proc in (dec, enc):
                    if proc.poll() is None:
                        proc.kill()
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
    except (ValueError, OSError, KeyError, sp.CalledProcessError) as exc:
        parser.error(str(exc))
