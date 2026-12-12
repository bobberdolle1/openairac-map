"""Offline regression tests for the X-Plane release archive gate."""

import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import package_all_release_artifacts as packaging
else:
    import package_all_release_artifacts as packaging


REQUIRED_FILES = (
    "earth_fix.dat", "earth_nav.dat", "earth_awy.dat", "earth_hold.dat",
    "README.txt", "PROVENANCE.json", "LICENSES.txt",
)


class XPlaneReleaseArchiveTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        self.source = root / "export" / "Custom Data"
        self.source.mkdir(parents=True)
        for filename in REQUIRED_FILES:
            (self.source / filename).write_text(filename, encoding="utf-8")
        self.output = root / "release"
        self.output.mkdir()
        self.destination = self.output / "xplane.zip"

    def test_every_required_member_is_enforced(self):
        for filename in REQUIRED_FILES:
            with self.subTest(filename=filename):
                member = self.source / filename
                member.unlink()
                try:
                    with self.assertRaises(FileNotFoundError) as failure:
                        packaging.package_xplane_zip(self.source, self.destination)
                    self.assertIn(filename, str(failure.exception))
                    self.assertEqual(list(self.output.iterdir()), [])
                finally:
                    member.write_text(filename, encoding="utf-8")

    def test_complete_source_produces_exact_archive_layout(self):
        (self.source / "unrelated.dat").write_text("do not package", encoding="utf-8")
        packaging.package_xplane_zip(self.source, self.destination)
        with zipfile.ZipFile(self.destination) as archive:
            self.assertEqual(archive.namelist(), [f"Custom Data/{f}" for f in REQUIRED_FILES])
            self.assertIsNone(archive.testzip())
            for filename in REQUIRED_FILES:
                self.assertEqual(archive.read(f"Custom Data/{filename}"), filename.encode("utf-8"))
        self.assertEqual(list(self.output.iterdir()), [self.destination])

    def test_incomplete_source_stops_pipeline_before_any_release_writes(self):
        # A non-file with a required name is also incomplete.
        member = self.source / "earth_hold.dat"
        member.unlink()
        member.mkdir()
        old_checksums = self.output / "SHA256SUMS.txt"
        old_checksums.write_bytes(b"previous release manifest\n")
        with (
            patch.object(packaging, "XPLANE_EXPORT_DIR", self.source),
            patch.object(packaging, "OUTPUT_DIR", self.output),
            patch.object(packaging.subprocess, "run") as run,
        ):
            with self.assertRaisesRegex(SystemExit, "earth_hold.dat"):
                packaging.main()
        run.assert_not_called()
        self.assertEqual(old_checksums.read_bytes(), b"previous release manifest\n")
        self.assertEqual(list(self.output.iterdir()), [old_checksums])

    def test_interrupted_write_does_not_replace_existing_archive(self):
        self.destination.write_bytes(b"previous archive")
        original_write = zipfile.ZipFile.write
        count = 0

        def interrupted_write(archive, *args, **kwargs):
            nonlocal count
            count += 1
            if count == 2:
                raise OSError("simulated packaging failure")
            return original_write(archive, *args, **kwargs)

        with patch.object(zipfile.ZipFile, "write", interrupted_write):
            with self.assertRaisesRegex(OSError, "simulated packaging failure"):
                packaging.package_xplane_zip(self.source, self.destination)
        self.assertEqual(count, 2)
        self.assertEqual(self.destination.read_bytes(), b"previous archive")
        self.assertEqual(list(self.output.iterdir()), [self.destination])


if __name__ == "__main__":
    unittest.main()
