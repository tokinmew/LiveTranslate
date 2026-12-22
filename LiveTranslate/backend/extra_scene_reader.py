"""Install the optional detector-based text reader (two local ONNX files).

Source: the official RapidOCR 3.10.1 wheel on PyPI, pinned by URL, size and
SHA-256. Only two model files are taken out of it; no Python code from the
wheel is installed or run. Each extracted file must match its own pinned
size and SHA-256 and pass a Microsoft Defender scan before it replaces
anything. Models: PP-OCRv6 small detection and recognition, Apache-2.0.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request
import zipfile

from checked_model_setup import _plain_directory, _plain_file
from scene_reader import FOLDER, MODELS, installed

WHEEL_URL = ("https://files.pythonhosted.org/packages/95/6b/9867b4316ef83931a631470c9a79145a4f1206866085363b012b7bf58c75/"
             "rapidocr-3.10.1-py3-none-any.whl")
WHEEL_BYTES = 27292350
WHEEL_SHA256 = "2ee479ab844a802aaffb22b8dd3ae05b5a5f73094578cfdd533c16bf8431a31d"
MEMBERS = {"det.onnx": "rapidocr/models/PP-OCRv6_det_small.onnx",
           "rec.onnx": "rapidocr/models/PP-OCRv6_rec_small.onnx"}
SCAN_SHA256 = "91e74a878f18d40334c9026a58492abdc3e690d72699bef7a7ca475412c04bd9"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise ValueError("The package host redirected the reviewed download. Nothing was installed.")


def _open(url, timeout):
    return urllib.request.build_opener(_NoRedirect).open(url, timeout=timeout)


def _scan(root, path):
    scan = _plain_file(root, "quality/scan.ps1")
    if hashlib.sha256(scan.read_bytes()).hexdigest() != SCAN_SHA256:
        raise ValueError("The reviewed model scanner is missing or changed. Restore the original application package.")
    shell = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe")
    result = subprocess.run([shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                             "-File", str(scan), "-File", str(path)], cwd=root,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=180)
    if result.returncode:
        raise ValueError("Windows Defender did not approve a text reader file. Nothing was installed.")


def _matches(path, size, digest):
    if not path.is_file() or path.is_symlink() or path.stat().st_size != size:
        return False
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest() == digest


def _download(path):
    print("Downloading the reviewed text reader package (26 MiB) from PyPI...", flush=True)
    total = 0
    with _open(WHEEL_URL, 60) as response, path.open("xb") as output:
        while True:
            block = response.read(min(1 << 20, WHEEL_BYTES + 1 - total))
            if not block:
                break
            total += len(block)
            if total > WHEEL_BYTES:
                raise ValueError("The text reader download exceeded its reviewed size. Nothing was installed.")
            output.write(block)


def _extract(wheel, stage):
    extracted = {}
    with zipfile.ZipFile(wheel) as archive:
        for name, member in MEMBERS.items():
            size, digest = MODELS[name]
            info = archive.getinfo(member)
            if info.file_size != size:
                raise ValueError("A text reader model has an unexpected size. Nothing was installed.")
            path = stage / name
            with archive.open(info) as source, path.open("xb") as output:
                remaining = size
                while remaining > 0:
                    block = source.read(min(1 << 20, remaining))
                    if not block:
                        break
                    output.write(block)
                    remaining -= len(block)
            if not _matches(path, size, digest):
                raise ValueError("A text reader model failed identity verification. Nothing was installed.")
            extracted[name] = path
    return extracted


def install(root, offline=False, wheel=None):
    """Verify or install both models. Returns zero only after identity and scan checks."""
    root = Path(root).absolute()
    data = root / "data"
    target = data / FOLDER
    staging = root / ".lt-setup/scene-reader"
    _plain_directory(root, target)
    _plain_directory(root, staging)
    for name in MODELS:
        if (target / name).exists():
            _plain_file(root, str((target / name).relative_to(root)))
    if installed(data):
        print("The photo and game text reader is installed and verified.", flush=True)
        return 0
    if offline and wheel is None:
        raise ValueError("The photo and game text reader is not installed. Run this setup online once.")
    target.mkdir(parents=True, exist_ok=True)
    staging.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="reviewed-", dir=staging) as folder:
        stage = Path(folder)
        package = stage / "package.whl"
        if wheel is not None:
            # A copy brought on a USB stick must be the same reviewed file.
            source = Path(wheel)
            if source.is_symlink() or not source.is_file():
                raise ValueError("Choose the downloaded rapidocr-3.10.1 wheel file.")
            package.write_bytes(source.read_bytes())
        else:
            _download(package)
        if not _matches(package, WHEEL_BYTES, WHEEL_SHA256):
            raise ValueError("The text reader package failed identity verification. Nothing was installed.")
        extracted = _extract(package, stage)
        for path in extracted.values():
            _scan(root, path)
        # Both files are verified before either replaces an existing model.
        for name, path in extracted.items():
            _plain_directory(root, target)
            destination = target / name
            if destination.exists():
                _plain_file(root, str(destination.relative_to(root)))
            os.replace(path, destination)
    if not installed(data):
        raise ValueError("The installed text reader could not be verified. Run this setup again.")
    print("The photo and game text reader is ready. LiveTranslate uses it from the next screen read; "
          "no restart is needed.", flush=True)
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="only verify an installed reader")
    parser.add_argument("--wheel", help="use an already downloaded rapidocr-3.10.1-py3-none-any.whl")
    parser.add_argument("--pause", action="store_true", help="keep the setup window open to read the result")
    args = parser.parse_args()
    print("Photo and game text reader (PP-OCRv6 small, Apache-2.0). Reads signs, photos, game and VR text.", flush=True)
    try:
        result = install(Path(__file__).resolve().parents[1], args.offline, args.wheel)
    except (OSError, ValueError, RuntimeError, KeyError, zipfile.BadZipFile, subprocess.TimeoutExpired, KeyboardInterrupt) as error:
        print("Setup stopped.", error, file=sys.stderr, flush=True)
        result = 1
    if args.pause and sys.stdin.isatty():
        try:
            input("Press Enter to close.")
        except (KeyboardInterrupt, EOFError):
            pass
    raise SystemExit(result)
