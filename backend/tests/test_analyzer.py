import unittest

from app.services.analyzer import detect_language, scan_source


class AnalyzerTests(unittest.TestCase):
    def test_detects_concrete_sql_injection_and_secret_lines(self) -> None:
        source = (
            'query = f"SELECT * FROM accounts WHERE id = {account_id}"\n'
            "cursor.execute(query)\n"
            'api_key = "real-looking-key-value"\n'
        )

        findings = scan_source(source)

        self.assertEqual([finding["rule_id"] for finding in findings], ["SECRET-HARDCODED-001"])
        self.assertIn("[REDACTED]", findings[0]["code_snippet"])
        self.assertNotIn("real-looking-key-value", findings[0]["code_snippet"])

    def test_flags_interpolated_sql_at_the_sink(self) -> None:
        source = 'cursor.execute(f"SELECT * FROM accounts WHERE id = {account_id}")\n'

        findings = scan_source(source)

        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0]["rule_id"], "PY-SQLI-001")
        self.assertEqual(findings[0]["line_number"], 1)
        self.assertEqual(findings[0]["severity"], "high")
        self.assertIn("parameterized", findings[0]["recommendation"])

    def test_does_not_flag_parameterized_query_or_safe_html_text(self) -> None:
        source = 'cursor.execute("SELECT * FROM accounts WHERE id = %s", (account_id,))\nnode.textContent = message\n'

        self.assertEqual(scan_source(source), [])

    def test_reports_line_number_and_evidence_for_shell_command(self) -> None:
        source = "import subprocess\nsubprocess.run(command, shell=True)\n"

        finding = scan_source(source)[0]

        self.assertEqual(finding["line_number"], 2)
        self.assertEqual(finding["code_snippet"], "subprocess.run(command, shell=True)")
        self.assertEqual(finding["source"], "static")

    def test_language_detection_normalizes_windows_paths_and_rejects_unknown_extensions(self) -> None:
        self.assertEqual(detect_language(r"src\service.PY"), "Python")
        with self.assertRaises(ValueError):
            detect_language("notes.txt")


if __name__ == "__main__":
    unittest.main()
