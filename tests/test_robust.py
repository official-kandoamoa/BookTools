"""Plain messages instead of crashes, install advice and the package check.

    python -m unittest tests.test_robust
"""
import contextlib
import io
import unittest
from unittest import mock

import booktools


class DependencyError(Exception):
    """Stands in for pypdf's own error of the same name."""


class CryptographyMissing(unittest.TestCase):
    def run_main(self, error):
        def command(_argv):
            raise error
        out = io.StringIO()
        with mock.patch.dict(booktools.COMMANDS, {"validate": (command, "")}), contextlib.redirect_stderr(out):
            return booktools.main(["validate"]), out.getvalue()

    def test_message_instead_of_traceback(self):
        code, text = self.run_main(DependencyError("cryptography>=3.1 is required for AES algorithm"))
        self.assertEqual(code, 1)
        self.assertIn("AES", text)
        self.assertIn("cryptography", text)

    def test_other_errors_are_not_hidden(self):
        for error in (DependencyError("something else"), ValueError("cryptography")):
            with self.assertRaises(type(error)):
                self.run_main(error)


    def test_a_folder_run_carries_on_past_the_locked_file(self):
        seen = []

        def one(path, *_rest):
            seen.append(path)
            if path == "locked.pdf":
                raise DependencyError("cryptography>=3.1 is required for AES algorithm")
            return False
        targets = [("locked.pdf", "pdf"), ("open.pdf", "pdf")]
        out = io.StringIO()
        with mock.patch.object(booktools, "metadata_one", one), \
                mock.patch.object(booktools, "_compress_targets", return_value=targets), \
                contextlib.redirect_stderr(out):
            self.assertEqual(booktools.main(["metadata", ".", "--no-config"]), 1)
        self.assertEqual(seen, ["locked.pdf", "open.pdf"])
        self.assertIn("locked.pdf", out.getvalue())


class InstallAdvice(unittest.TestCase):
    def test_uv_environment_without_pip(self):
        with mock.patch("importlib.util.find_spec", return_value=None), \
                mock.patch("shutil.which", return_value="/usr/bin/uv"):
            self.assertIn("uv pip install --python", booktools.pip_command("pypdf"))

    def test_ordinary_python(self):
        with mock.patch("importlib.util.find_spec", return_value=object()):
            self.assertTrue(booktools.pip_command("pikepdf", "pypdf").startswith("pip install pikepdf pypdf"))


class PackageState(unittest.TestCase):
    def state(self, error):
        with mock.patch("importlib.import_module", side_effect=error):
            return booktools.package_state("PIL.Image", "Pillow")

    def test_ok_missing_and_broken(self):
        self.assertEqual(self.state(None), "ok")
        self.assertTrue(self.state(ModuleNotFoundError("no", name="PIL")).startswith("missing"))
        for error in (ImportError("libjpeg.so is gone"), OSError("bad library"),
                      ModuleNotFoundError("No module named '_x'", name="_x")):
            self.assertTrue(self.state(error).startswith("broken"), error)


class ConvertReason(unittest.TestCase):
    def test_known_problems_get_plain_words(self):
        for details, word in (("Command Line Error: Incorrect password", "password"),
                              ("x is not a valid EPUB file (could not find opf)", "EPUB"),
                              ("Syntax Error: Couldn't read xref table", "--fix")):
            text = booktools.convert_reason("exited with code 1", details)
            self.assertIn(word, text)
            self.assertIn("exited with code 1", text)

    def test_unknown_problem_is_unchanged(self):
        self.assertEqual(booktools.convert_reason("why", "something"), "why")


if __name__ == "__main__":
    unittest.main()
