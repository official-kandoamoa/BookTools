import contextlib, io, os, tempfile, unittest, unittest.mock
import booktools
import test_booktools as helpers


def cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = booktools.main(list(args))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


class Tty(io.StringIO):
    def isatty(self):
        return True


class AskYesNoTest(unittest.TestCase):
    def test_flags_answer_without_asking_and_say_so(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err), unittest.mock.patch("builtins.input", side_effect=AssertionError):
            self.assertIs(booktools.ask_yes_no("Go?", False, "yes"), True)
            self.assertIs(booktools.ask_yes_no("Go?", True, "no"), False)
        self.assertIn("Go? yes (-y)", err.getvalue())
        self.assertIn("Go? no (-n)", err.getvalue())

    def test_typed_answers_defaults_and_no_terminal(self):
        def typed(*answers):
            with unittest.mock.patch("sys.stdin", Tty()), \
                    unittest.mock.patch("builtins.input", side_effect=list(answers)), \
                    contextlib.redirect_stderr(io.StringIO()):
                return booktools.ask_yes_no("Go?", False)
        self.assertIs(typed("y"), True)
        self.assertIs(typed("No"), False)
        self.assertIs(typed(""), False)                       # the default
        self.assertIs(typed("maybe", "yes"), True)            # asked again
        with unittest.mock.patch("sys.stdin", io.StringIO()):
            self.assertIsNone(booktools.ask_yes_no("Go?", True))   # nobody to ask


class CommandLineAnswersTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        for n in (1, 2, 3):
            helpers.make_epub(os.path.join(self.dir, f"Saga {n}.epub"), f"Saga, Vol. {n}")
        self.out = os.path.join(self.dir, "out", "m.epub")

    def merge_folder(self, *flags):
        with unittest.mock.patch("sys.stdin", Tty()):          # a terminal, but input() must not be reached
            with unittest.mock.patch("builtins.input", side_effect=AssertionError("asked a question")):
                return cli("merge-epubs", self.dir, "-o", self.out, *flags)

    def test_y_merges_a_folder_without_asking(self):
        code, _, err = self.merge_folder("-y")
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.exists(self.out))
        self.assertIn("Continue? yes (-y)", err)

    def test_n_stops_before_anything_is_written(self):
        code, _, err = self.merge_folder("-n")
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(self.out))
        self.assertIn("Continue? no (-n)", err)

    def test_overwrite_question_follows_y_and_n(self):
        os.makedirs(os.path.dirname(self.out))
        with open(self.out, "wb") as fh:
            fh.write(b"old")
        files = [os.path.join(self.dir, f"Saga {n}.epub") for n in (1, 2)]
        for flag, code_expected, changed in (("-n", 1, False), ("-y", 0, True)):
            with open(self.out, "wb") as fh:
                fh.write(b"old")
            with unittest.mock.patch("sys.stdin", Tty()), \
                    unittest.mock.patch("builtins.input", side_effect=AssertionError("asked")):
                code, _, err = cli("merge-epubs", *files, "-o", self.out, flag)
            self.assertEqual(code, code_expected, err)
            with open(self.out, "rb") as fh:
                self.assertEqual(fh.read() != b"old", changed, flag)

    def test_both_flags_are_refused_and_every_command_accepts_them(self):
        code, _, err = cli("merge-epubs", self.dir, "-y", "-n")
        self.assertEqual(code, 2)
        self.assertIn("not allowed with", err)
        for command in ("check-links", "validate", "compress"):
            for flag in ("-y", "-n"):
                code, _, err = cli(command, self.dir, flag, *(["--dry-run"] if command == "compress" else []))
                self.assertNotEqual(code, 2, f"{command} {flag}: {err}")
        code, _, err = cli("rename-epubs", self.dir, "-y", "--dry-run")
        self.assertEqual(code, 0, err)

    def test_no_terminal_keeps_the_old_behaviour(self):
        code, _, err = cli("merge-epubs", self.dir, "-o", self.out)         # a folder, nobody to ask: goes on
        self.assertEqual(code, 0, err)
        code, _, err = cli("merge-epubs", self.dir, "-o", self.out)         # file exists, nobody to ask: error
        self.assertEqual(code, 2)
        self.assertIn("--force", err)


if __name__ == "__main__":
    unittest.main()
