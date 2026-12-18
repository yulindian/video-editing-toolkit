"""Build a deterministic Codex Skill archive from a fixed public file list."""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
NAME = "video-editing-toolkit"
FILES = (
    "LICENSE", "SKILL.md", "agents/openai.yaml", "requirements.txt",
    "scripts/fetch_model.py", "scripts/lighting.py", "scripts/media.py",
    "scripts/replacement.py", "scripts/switch.py", "scripts/toolkit.py",
    "scripts/visibility.py", "references/background.md", "references/insertion.md",
    "references/replacement.md", "references/visibility.md",
    *(f"assets/backgrounds/{i:02d}.webp" for i in (1, 2, 4, 6, 7, 10)),
)


def build(directory):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (NAME + ".zip")
    checksum = directory / (path.name + ".sha256")
    if path.exists() or checksum.exists():
        raise FileExistsError("Use a new output directory")
    entries = {}
    for rel in FILES:
        source = ROOT / rel
        if source.resolve(strict=True) != source or not source.is_file():
            raise ValueError(f"Unexpected asset path: {rel}")
        data = source.read_bytes()
        if not rel.endswith(".webp"):
            data = data.replace(b"\r\n", b"\n")
        entries[f"{NAME}/{rel}"] = data
    with ZipFile(path, "x") as archive:
        for key, data in sorted(entries.items()):
            info = ZipInfo(key)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compress_type=ZIP_DEFLATED)
    with ZipFile(path) as archive:
        if archive.testzip() or set(archive.namelist()) != set(entries):
            raise ValueError("Archive verification failed")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    checksum.write_text(f"{digest}  {path.name}\n", encoding="ascii", newline="\n")
    return path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(build(parser.parse_args().directory))
