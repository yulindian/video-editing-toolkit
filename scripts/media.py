"""Shared configuration, timing and media I/O for both renderers."""
import json
import math
import subprocess as sp
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

FF = ["ffmpeg", "-v", "error", "-nostdin", "-n"]


def check(ok, message):
    if not ok:
        raise ValueError(message)


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        check(key not in result, f"配置字段重复: {key}")
        result[key] = value
    return result


def validate_object(spec, section):
    check(isinstance(spec, dict), f"缺少 {section} 配置")
    image = spec.get("image")
    check(isinstance(image, str) and image.strip(), f"缺少 {section}.image 路径")
    check(isinstance(spec.get("track", False), bool), f"{section}.track 必须为 true 或 false")
    width = spec.get("width")
    check(type(width) in (int, float, str) and 0 < float(width) <= 1,
          f"{section}.width 必须大于 0 且不超过 1")
    for key in ("anchor", "light"):
        if key == "light" and key not in spec:
            continue
        coord = spec.get(key)
        check(isinstance(coord, list) and len(coord) == 2 and
              all(type(x) in (int, float, str) and 0 <= float(x) <= 1 for x in coord),
              f"{section}.{key} 需要归一化坐标 [x,y]")


def read_job(path, expected=None):
    data = json.loads(path.read_text(encoding="utf-8-sig"), parse_float=str,
                      object_pairs_hook=unique_keys)
    check(isinstance(data, dict), "配置必须是 JSON 对象")
    check(isinstance(data.get("video"), str) and data["video"].strip(), "缺少 video 路径")
    check(("cuts" in data) != ("events" in data), "请指定 cuts 或 events，混合操作请分两次执行")
    kind = "cuts" if "cuts" in data else "events"
    check(not expected or expected == kind, f"当前脚本要求 {expected}，收到 {kind}")
    if kind == "cuts":
        for key in ("images", "lights"):
            check(isinstance(data.get(key, {}), dict), f"{key} 必须是对象")
        check(all(isinstance(item, dict) for item in data.get("lights", {}).values()),
              "lights 中每个灯光配置必须是对象")
    rows = data[kind]
    check(isinstance(rows, list) and rows, f"{kind} 不能为空")
    for i, row in enumerate(rows):
        check(isinstance(row, list) and len(row) == 2, f"{kind}[{i}] 需要 [时间, 内容]")
        value = row[1]
        if kind == "cuts":
            check(isinstance(value, (int, str)), f"cuts[{i}] 需要图片编号")
            if value != "original" and not str(value).startswith("builtin:"):
                check(str(value) in data.get("images", {}), f"images 缺少编号 {value}")
        else:
            check(value in ("original", "show", "hide", "replace", "insert"), f"events[{i}] 未知操作 {value}")
            check("polygon" in data, "缺少 polygon 选区")
            if value in ("hide", "replace"):
                check("empty" in data, f"{value} 需要 empty 空景")
            if value == "show":
                check("visible" in data, "show 需要 visible 有物参考帧")
            if value in ("replace", "insert"):
                section = "replacement" if value == "replace" else "insertion"
                validate_object(data.get(section), section)
    if kind == "events":
        check("duration" not in data, "duration 仅用于换背景样片")
    return data


def streams(path):
    return json.loads(sp.check_output(["ffprobe", "-v", "error", "-show_streams",
                                       "-of", "json", str(path)]))["streams"]


def stream(items, kind):
    return next((s for s in items if s["codec_type"] == kind), {})


@dataclass(frozen=True)
class Media:
    src: Path
    w: int
    h: int
    fps: Fraction
    end: Fraction | None
    audio: dict
    offset: float

    @classmethod
    def open(cls, folder, data):
        src = (folder/data["video"]).resolve(strict=True)
        items = streams(src)
        video, audio = stream(items, "video"), stream(items, "audio")
        check(video, "输入中没有视频流")
        check(video.get("color_transfer") not in ("smpte2084", "arib-std-b67"),
              "HDR 请先转 SDR 工作副本")
        fps = Fraction(data.get("fps", video["avg_frame_rate"]))
        check(0 < fps <= 240, "帧率 fps 应在 0 到 240 之间")
        w, h = video["width"], video["height"]
        if any(int(m.get("rotation", 0)) % 180 for m in video.get("side_data_list", [])):
            w, h = h, w
        ends = [Fraction(d["duration"]) for d in (video, data) if "duration" in d]
        check(all(x > 0 for x in ends), "duration 必须为正")
        offset = float(audio.get("start_time", 0))-float(video.get("start_time", 0))
        return cls(src, w+w%2, h+h%2, fps, min(ends, default=None), audio, offset)

    def frame(self, seconds):
        t = Fraction(seconds)
        n = math.ceil(t*self.fps)
        check(t >= 0 and (self.end is None or n < self.end*self.fps),
              f"时间 {seconds} 秒对应帧超出片段范围")
        return n

    def timeline(self, rows):
        used = set()
        result = []
        for sec, action in rows:
            n = self.frame(sec)
            check(n not in used, f"时间 {sec} 与其他切点落在同一帧 {n}")
            used.add(n)
            result.append((n, sec, action))
        return sorted(result)

    def encoder(self, quality):
        return FF + ["-f", "rawvideo", "-s", f"{self.w}x{self.h}", "-r", str(self.fps),
                     "-pix_fmt", "rgb24", "-i", "-", "-itsoffset", str(self.offset),
                     "-i", str(self.src), "-map", "0:v", "-map", "1:a:0?", "-c:a",
                     "copy" if self.audio.get("codec_name") == "aac" else "aac",
                     "-c:v", "libx264", "-crf", str(quality), "-pix_fmt", "yuv420p",
                     "-movflags", "+faststart"]

    def verify(self, path, count):
        items = streams(path)
        video = stream(items, "video")
        check(video and (video["width"], video["height"]) == (self.w, self.h), "输出尺寸异常")
        check(int(video["nb_frames"]) == count, "输出帧数不匹配")
        check(abs(float(video["duration"])-float(count/self.fps)) <= max(.002, .5/float(self.fps)),
              "导出时长与帧率不匹配")
        if self.audio and self.offset < float(count/self.fps):
            check(stream(items, "audio"), "导出丢失音轨")
        print("verified", count, "frames", video["duration"], "seconds")


def check_output(out):
    check(out and out.parent.is_dir() and out.suffix.lower() == ".mp4"
          and not out.exists(), "输出目录须存在，请使用未占用的 MP4 路径")
