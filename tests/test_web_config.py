import unittest

from cpp_grader.web import MultipartData, UploadedFile, config_from_form


class WebConfigTests(unittest.TestCase):
    def test_form_creates_assignment_config_without_json(self):
        data = MultipartData(
            fields={
                "assignment": ["两数求和"],
                "compiler": ["g++"],
                "time_limit": ["2"],
                "test_name": ["样例"],
                "test_input": ["1 2\n"],
                "test_expected": ["3\n"],
                "test_points": ["100"],
                "style_enabled": ["on"],
            },
            files={},
        )
        config = config_from_form(data)
        self.assertEqual(config.assignment, "两数求和")
        self.assertEqual(len(config.tests), 1)
        self.assertTrue(config.style_enabled)

    def test_form_can_hold_multiple_uploaded_zips(self):
        data = MultipartData(
            fields={},
            files={
                "students_zip": [
                    UploadedFile("20260001.zip", b"one"),
                    UploadedFile("20260002.zip", b"two"),
                ]
            },
        )
        self.assertEqual(len(data.files_for("students_zip")), 2)


if __name__ == "__main__":
    unittest.main()
