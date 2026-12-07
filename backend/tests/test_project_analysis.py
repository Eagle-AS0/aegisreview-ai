import unittest
import zipfile
from io import BytesIO

from app.services.project_analysis import (
    ProjectArchiveError,
    calculate_health_score,
    inspect_project_archive,
)


def create_archive(files: dict[str, str | bytes], compression: int = zipfile.ZIP_DEFLATED) -> bytes:
    output = BytesIO()
    with zipfile.ZipFile(output, "w", compression=compression) as archive:
        for path, content in files.items():
            archive.writestr(path, content)
    return output.getvalue()


class ProjectAnalysisTests(unittest.TestCase):
    def test_scans_source_dependencies_and_configuration_with_paths(self) -> None:
        archive = create_archive(
            {
                "src/api.py": 'cursor.execute(f"SELECT * FROM users WHERE id = {user_id}")\n',
                "package.json": '{"dependencies":{"react":"*"}}',
                "requirements.txt": "fastapi\n",
                "compose.yaml": "services:\n  api:\n    privileged: true\n",
                "README.md": "Project overview",
                "assets/logo.png": b"\x00binary-content",
            }
        )

        report = inspect_project_archive(archive)
        rules = {finding["rule_id"]: finding for finding in report.findings}

        self.assertIn("PY-SQLI-001", rules)
        self.assertEqual(rules["PY-SQLI-001"]["file_path"], "src/api.py")
        self.assertIn("DEPENDENCY-UNBOUNDED-001", rules)
        self.assertIn("DEPENDENCY-UNPINNED-001", rules)
        self.assertIn("CONFIG-DOCKER-PRIVILEGED-001", rules)
        self.assertIn("DEPENDENCY-LOCKFILE-001", rules)
        self.assertIn("React", report.technologies)
        self.assertIn("Python", report.technologies)
        self.assertIn("src/", report.structure)
        self.assertEqual(report.reviewed_file_count, 4)
        self.assertEqual(report.skipped_file_count, 2)
        self.assertEqual(calculate_health_score(report.findings), 56)

    def test_rejects_zip_path_traversal(self) -> None:
        archive = create_archive({"../outside.py": "print('not extracted')"})

        with self.assertRaisesRegex(ProjectArchiveError, "Unsafe archive path"):
            inspect_project_archive(archive)

    def test_rejects_high_compression_ratio_archives(self) -> None:
        archive = create_archive({"src/data.py": "x" * 250_000})

        with self.assertRaisesRegex(ProjectArchiveError, "compression ratio"):
            inspect_project_archive(archive)

    def test_rejects_archives_without_supported_text_files(self) -> None:
        archive = create_archive({"assets/image.bin": "binary"})

        with self.assertRaisesRegex(ProjectArchiveError, "No supported text"):
            inspect_project_archive(archive)

    def test_rejects_non_zip_input(self) -> None:
        with self.assertRaisesRegex(ProjectArchiveError, "valid ZIP"):
            inspect_project_archive(b"not a zip file")


if __name__ == "__main__":
    unittest.main()
