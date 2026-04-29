import unittest
import zipfile
from pathlib import Path

from cpp_grader.models import StudentReport
from cpp_grader.xlsx import write_grade_workbook


class XlsxExportTests(unittest.TestCase):
    def test_grade_workbook_is_valid_zip_package(self):
        report = StudentReport(
            student_id="20260001",
            source_files=[],
            compile_success=True,
            compile_command=[],
            compile_stdout="",
            compile_stderr="",
            tests=[],
            score=100,
            max_score=100,
        )
        path = Path("reports") / "_test_summary.xlsx"
        path.parent.mkdir(parents=True, exist_ok=True)
        write_grade_workbook(path, "测试作业", [report], [], 0.75)
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
        path.unlink(missing_ok=True)
        self.assertIn("[Content_Types].xml", names)
        self.assertIn("xl/workbook.xml", names)
        self.assertIn("xl/worksheets/sheet1.xml", names)


if __name__ == "__main__":
    unittest.main()
