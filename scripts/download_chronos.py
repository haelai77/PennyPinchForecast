"""Download the Chronos-2 ONNX model the forecast uses, and check it before keeping it.

    uv run python -m scripts.download_chronos

Pinned to one commit of OpenSTEF/chronos-2-onnx (Apache-2.0, fp32 export of amazon/chronos-2).
The file is checked against its SHA-256 before it replaces anything, so a changed or corrupted
download is never used. ONNX is a graph of standard maths operators and weights: loading it runs
no Python code, unlike a pickled PyTorch checkpoint.
"""

import hashlib
import sys
from pathlib import Path

import httpx

from app.core.config import get_settings

REPO = "OpenSTEF/chronos-2-onnx"
REVISION = "aaef5a553dbbf6e94c3427c2c6bdd7280ede495c"
FILE = "chronos-2.onnx"
SHA256 = "753116fbb02e99278650fa685bd419529cda0e446961f836014f1ac9588b9627"
URL = f"https://huggingface.co/{REPO}/resolve/{REVISION}/{FILE}"


def sha256(path: Path) -> str:
    """Hex SHA-256 of a file, read in 1 MB chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def download(target: Path) -> None:
    """Stream the model to a temporary file next to `target`, verify it, then move it in place."""
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_suffix(".partial")
    with httpx.stream("GET", URL, follow_redirects=True, timeout=60) as response:
        response.raise_for_status()
        with partial.open("wb") as f:
            for chunk in response.iter_bytes(1 << 20):
                f.write(chunk)
    if sha256(partial) != SHA256:
        partial.unlink()
        sys.exit("Checksum mismatch: the download was discarded.")
    partial.replace(target)


def main() -> None:
    """Download unless a verified copy is already there."""
    target = get_settings().chronos_model_path
    if target.is_file() and sha256(target) == SHA256:
        print(f"{target} is already installed and verified.")
        return
    print(f"Downloading {REPO}@{REVISION[:7]}/{FILE} (about 480 MB)…")
    download(target)
    print(f"Verified and saved to {target}.")


if __name__ == "__main__":
    main()
