"""Safety and reproducibility tests for local repository snapshots."""

import tempfile
import unittest
from pathlib import Path

from engineering_intelligence.ingestion import (
    IngestionLimitExceeded,
    IngestionLimits,
    InvalidRepositoryRoot,
    snapshot_repository,
)


class RepositorySnapshotTests(unittest.TestCase):
    def test_includes_allowlisted_files_and_excludes_known_noise_and_secrets(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "src").mkdir()
            (root / ".git").mkdir()
            (root / "node_modules").mkdir()
            (root / "src" / "main.py").write_bytes(b"print('hello')\n")
            (root / "README.md").write_text("Project notes", encoding="utf-8")
            (root / "image.png").write_bytes(b"not source")
            (root / ".env").write_text("TOKEN=should-not-be-read", encoding="utf-8")
            (root / ".git" / "config").write_text("git data", encoding="utf-8")
            (root / "node_modules" / "vendor.py").write_text("vendor", encoding="utf-8")

            snapshot = snapshot_repository(root)

            self.assertEqual([item.path for item in snapshot.files], ["README.md", "src/main.py"])
            self.assertEqual(snapshot.files[1].content, b"print('hello')\n")
            self.assertEqual(snapshot.total_bytes, len(b"Project notesprint('hello')\n"))
            self.assertNotIn(str(root), " ".join(item.path for item in snapshot.files))

    def test_snapshot_order_and_digest_are_deterministic(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "z.py").write_text("z = 1\n", encoding="utf-8")
            (root / "a.py").write_text("a = 1\n", encoding="utf-8")
            (root / "pkg").mkdir()
            (root / "pkg" / "nested.py").write_text("nested = 1\n", encoding="utf-8")

            first = snapshot_repository(root)
            second = snapshot_repository(root)

            self.assertEqual(
                [item.path for item in first.files],
                ["a.py", "pkg/nested.py", "z.py"],
            )
            self.assertEqual(first.sha256, second.sha256)
            self.assertEqual(first.files, second.files)

    def test_symlinks_are_skipped_instead_of_followed(self):
        with tempfile.TemporaryDirectory() as directory, tempfile.TemporaryDirectory() as outside:
            root = Path(directory)
            outside_file = Path(outside) / "private.py"
            outside_file.write_text("private data", encoding="utf-8")
            (root / "linked.py").symlink_to(outside_file)
            (root / "linked-dir").symlink_to(Path(outside), target_is_directory=True)
            (root / "real.py").write_text("safe = True", encoding="utf-8")

            snapshot = snapshot_repository(root)

            self.assertEqual([item.path for item in snapshot.files], ["real.py"])

    def test_missing_root_and_file_root_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            file_path = root / "repo.py"
            file_path.write_text("x = 1", encoding="utf-8")

            with self.assertRaises(InvalidRepositoryRoot):
                snapshot_repository(root / "missing")
            with self.assertRaises(InvalidRepositoryRoot):
                snapshot_repository(file_path)

    def test_file_and_total_byte_limits_fail_without_partial_snapshot(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "large.py").write_bytes(b"12345")

            with self.assertRaises(IngestionLimitExceeded):
                snapshot_repository(root, limits=IngestionLimits(max_file_bytes=4))
            with self.assertRaises(IngestionLimitExceeded):
                snapshot_repository(
                    root,
                    limits=IngestionLimits(max_file_bytes=10, max_total_bytes=4),
                )

    def test_file_count_limit_fails(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "one.py").write_text("1", encoding="utf-8")
            (root / "two.py").write_text("2", encoding="utf-8")

            with self.assertRaises(IngestionLimitExceeded):
                snapshot_repository(root, limits=IngestionLimits(max_files=1))

    def test_entry_limit_counts_files_even_when_they_are_filtered_out(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "one.bin").write_bytes(b"ignored")
            (root / "two.bin").write_bytes(b"ignored")

            with self.assertRaises(IngestionLimitExceeded):
                snapshot_repository(root, limits=IngestionLimits(max_entries=1))


if __name__ == "__main__":
    unittest.main()
