"""Pinned identity and failure recovery for the optional text reader models."""
import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import extra_scene_reader as extra
import scene_reader


class ExtraSceneReaderTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.payloads = {"det.onnx": b"reviewed detector model", "rec.onnx": b"reviewed recogniser model"}
        self.wheel = self.package(self.payloads)
        models = {name: (len(data), hashlib.sha256(data).hexdigest()) for name, data in self.payloads.items()}
        for target in (scene_reader, extra):
            patcher = patch.object(target, "MODELS", models)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.pin(self.wheel)

    def package(self, payloads, extra_member=None):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            for name, payload in payloads.items():
                archive.writestr(extra.MEMBERS[name], payload)
            archive.writestr("rapidocr/main.py", "raise SystemExit('package code must never run')")
            if extra_member:
                archive.writestr(*extra_member)
        return data.getvalue()

    def pin(self, wheel):
        for name, value in (("WHEEL_BYTES", len(wheel)), ("WHEEL_SHA256", hashlib.sha256(wheel).hexdigest())):
            patcher = patch.object(extra, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def installed_files(self):
        folder = self.root / "data" / scene_reader.FOLDER
        return sorted(path.name for path in folder.iterdir()) if folder.is_dir() else []

    def test_downloads_the_pinned_package_scans_then_installs_only_the_two_models(self):
        def download(url, timeout):
            self.assertEqual(extra.WHEEL_URL, url)
            self.assertTrue(url.startswith("https://files.pythonhosted.org/packages/"))
            return io.BytesIO(self.wheel)
        with patch.object(extra, "_open", side_effect=download) as opened, patch.object(extra, "_scan") as scan:
            self.assertEqual(0, extra.install(self.root))
            self.assertEqual(2, scan.call_count)
            # Already verified: neither a download nor a scan runs again, online or offline.
            self.assertEqual(0, extra.install(self.root))
            self.assertEqual(0, extra.install(self.root, offline=True))
            self.assertEqual(1, opened.call_count)
            self.assertEqual(2, scan.call_count)
        self.assertEqual(["det.onnx", "rec.onnx"], self.installed_files())
        self.assertTrue(scene_reader.installed(self.root / "data"))
        self.assertEqual([], list((self.root / ".lt-setup/scene-reader").iterdir()))

    def test_wrong_package_or_changed_model_installs_nothing_and_keeps_existing_files(self):
        target = self.root / "data" / scene_reader.FOLDER
        target.mkdir(parents=True)
        (target / "det.onnx").write_bytes(b"earlier file")
        tampered = self.package({"det.onnx": self.payloads["det.onnx"], "rec.onnx": b"reviewed recogniser MODEL"})
        cases = [("different bytes, same pin", io.BytesIO(b"not the reviewed package")),
                 ("oversized", io.BytesIO(self.wheel + b"x" * 64))]
        for label, response in cases:
            with self.subTest(label), patch.object(extra, "_open", return_value=response), patch.object(extra, "_scan") as scan:
                with self.assertRaises(ValueError):
                    extra.install(self.root)
                scan.assert_not_called()
                self.assertEqual(b"earlier file", (target / "det.onnx").read_bytes())
                self.assertEqual(["det.onnx"], self.installed_files())
        # A correctly pinned package whose inner model differs is refused too.
        self.pin(tampered)
        with patch.object(extra, "_open", return_value=io.BytesIO(tampered)), patch.object(extra, "_scan") as scan:
            with self.assertRaisesRegex(ValueError, "identity"):
                extra.install(self.root)
            scan.assert_not_called()
        self.assertEqual(b"earlier file", (target / "det.onnx").read_bytes())

    def test_failed_defender_scan_never_installs(self):
        with patch.object(extra, "_open", return_value=io.BytesIO(self.wheel)), \
             patch.object(extra, "_scan", side_effect=ValueError("scan failed")):
            with self.assertRaisesRegex(ValueError, "scan failed"):
                extra.install(self.root)
        self.assertEqual([], self.installed_files())

    def test_offline_needs_an_installed_reader_or_the_same_reviewed_package_file(self):
        with patch.object(extra, "_open", side_effect=AssertionError("offline must not download")), patch.object(extra, "_scan"):
            with self.assertRaisesRegex(ValueError, "online once"):
                extra.install(self.root, offline=True)
            copy = self.root / "rapidocr-3.10.1-py3-none-any.whl"
            copy.write_bytes(self.wheel + b"changed")
            with self.assertRaisesRegex(ValueError, "identity"):
                extra.install(self.root, offline=True, wheel=copy)
            copy.write_bytes(self.wheel)
            self.assertEqual(0, extra.install(self.root, offline=True, wheel=copy))
        self.assertTrue(scene_reader.installed(self.root / "data"))

    def test_real_pins_name_the_official_host_and_the_two_reviewed_models(self):
        # Checked against PyPI's release record for rapidocr 3.10.1 and RapidOCR's default_models.yaml.
        self.assertEqual({"det.onnx", "rec.onnx"}, set(extra.MEMBERS))
        self.assertRegex(extra.WHEEL_URL, r"^https://files\.pythonhosted\.org/packages/[0-9a-f/]+/rapidocr-3\.10\.1-py3-none-any\.whl$")


if __name__ == "__main__":
    unittest.main()
