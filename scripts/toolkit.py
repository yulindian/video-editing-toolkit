"""Command line interface for Video Editing Toolkit."""
import argparse
import hashlib
import importlib
from pathlib import Path
import shutil
import subprocess as sp
import sys

from media import read_job, check_output


def doctor(background=False):
    errors = []
    if sys.version_info < (3, 11):
        errors.append("需要 Python 3.11+")
    for name in ("ffmpeg", "ffprobe"):
        binary = shutil.which(name)
        if not binary:
            errors.append("PATH 缺少 " + name)
            continue
        print(name, binary)
        if name == "ffmpeg":
            encoders = sp.check_output([binary, "-hide_banner", "-encoders"])
            for codec in (["libx264", "aac"] + (["ffv1"] if background else [])):
                if codec.encode() not in encoders.split():
                    errors.append("缺少编码器 " + codec)
    for name in ["numpy", "PIL.Image", "cv2"] + (["onnxruntime"] if background else []):
        try:
            module = importlib.import_module(name)
            print(name, getattr(module, "__version__", "OK"))
        except (ImportError, OSError) as error:
            errors.append(f"{name}: {error}")
    if background and not errors:
        from switch import ASSETS, PRESETS, MODEL, SHA
        from PIL import Image
        for key in PRESETS:
            with Image.open(ASSETS/(key+".webp")) as image:
                image.load()
        if not MODEL.is_file() or hashlib.sha256(MODEL.read_bytes()).hexdigest() != SHA:
            errors.append("RVM 模型缺失或校验失败，请检查缓存并运行 python scripts/fetch_model.py")
        else:
            print("RVM SHA-256 OK,", len(PRESETS), "backgrounds")
    if errors:
        raise ValueError("\n".join(errors))
    print("OK", "background + objects" if background else "objects")


def execute(config, out=None):
    config = config.resolve(strict=True)
    data = read_job(config)
    if out is not None:
        check_output(out)
    if "cuts" in data:
        from switch import render
    else:
        from visibility import render
    render(config, out, out is None, job=data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("doctor", help="检查本地依赖").add_argument(
        "--background", action="store_true", help="同时检查人像模型和内置背景")
    for action in ("plan", "render"):
        sub = commands.add_parser(action)
        sub.add_argument("config", type=Path)
        if action == "render":
            sub.add_argument("out", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "doctor":
            doctor(args.background)
        else:
            execute(args.config, getattr(args, "out", None))
    except (ValueError, OSError, KeyError, ImportError, TypeError, ArithmeticError,
            sp.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
