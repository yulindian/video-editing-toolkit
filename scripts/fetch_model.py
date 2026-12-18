"""Download the upstream RVM model separately and verify before installation."""
import hashlib
import urllib.request
from switch import MODEL, SHA

URL = "https://github.com/PeterL1n/RobustVideoMatting/releases/download/v1.0.0/rvm_mobilenetv3_fp32.onnx"

if __name__ == "__main__":
    if MODEL.exists():
        data = MODEL.read_bytes()
    else:
        with urllib.request.urlopen(URL, timeout=90) as response:
            data = response.read(20_000_000)
    if hashlib.sha256(data).hexdigest() != SHA:
        raise SystemExit("Model checksum mismatch. No changes made.")
    MODEL.parent.mkdir(parents=True, exist_ok=True)
    if not MODEL.exists():
        with MODEL.open("xb") as output:
            output.write(data)
    print("Verified", MODEL)
