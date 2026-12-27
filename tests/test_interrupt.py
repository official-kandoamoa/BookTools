"""Stopping, killing and failing: nothing is left half-written, the original stays as it was, and the messages are clear."""
import errno
import os
import subprocess
import sys
import tempfile
import time
import unittest

import booktools

try:
    import cover_fixtures as fx
except ImportError:                      # Pillow is missing
    fx = None

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # the main folder
SCRIPT = os.path.join(HERE, "booktools.py")
POSIX = os.name == "posix"


def run(*args, cwd=None, preexec=None):
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=120,
                          cwd=cwd, preexec_fn=preexec if POSIX else None)


class LeftoverNoteTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        booktools._leftover_folders_checked.discard(os.path.abspath(self.dir))

    def tearDown(self):
        self._tmp.cleanup()

    def make(self, name, age):
        path = os.path.join(self.dir, name)
        with open(path, "wb") as fh:
            fh.write(b"x")
        old = time.time() - age
        os.utime(path, (old, old))

    def note(self):
        import contextlib
        import io
        buffer = io.StringIO()
        with contextlib.redirect_stderr(buffer):
            booktools.note_old_leftovers(self.dir)
        return buffer.getvalue()

    def test_old_unfinished_files_are_reported_but_not_deleted(self):
        self.make("book.epub.part", 3600)
        self.make(".unlock_abc.tmp", 3600)
        text = self.note()
        self.assertIn("2 unfinished file(s)", text)
        self.assertIn("book.epub.part", text)
        self.assertTrue(os.path.exists(os.path.join(self.dir, "book.epub.part")))

    def test_young_files_and_other_programs_files_are_left_alone(self):
        self.make("running.epub.part", 5)           # may belong to a run that is still going
        self.make("video.mp4.part", 3600)           # a browser download, not ours
        self.assertEqual(self.note(), "")

    def test_it_speaks_only_once_per_folder(self):
        self.make("book.pdf.part", 3600)
        self.assertNotEqual(self.note(), "")
        self.assertEqual(self.note(), "")


class ErrorWordsTest(unittest.TestCase):
    def test_disk_errors_are_explained(self):
        self.assertEqual(booktools.explain_os_error(OSError(errno.ENOSPC, "No space left on device")), "the disk is full")
        self.assertIn("too large", booktools.explain_os_error(OSError(errno.EFBIG, "File too large")))
        self.assertIn("permission", booktools.explain_os_error(PermissionError(errno.EACCES, "Permission denied")))
        self.assertEqual(booktools.explain_os_error(OSError(errno.EIO, "Input/output error")), "Input/output error")


@unittest.skipUnless(POSIX, "uses Unix signals and limits")
class StopTest(unittest.TestCase):
    def test_kill_and_terminal_close_act_like_ctrl_c(self):
        code = ("import booktools, os, signal\n"
                "booktools._install_stop_handlers()\n"
                "for sig in (signal.SIGTERM, signal.SIGHUP):\n"
                "    try:\n"
                "        os.kill(os.getpid(), sig)\n"
                "        print('NOT STOPPED')\n"
                "    except KeyboardInterrupt:\n"
                "        print('stopped')\n")
        result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=HERE, timeout=60)
        self.assertEqual(result.stdout.split(), ["stopped", "stopped"], result.stderr)

    @unittest.skipIf(fx is None, "Pillow is not installed")
    def test_full_disk_leaves_the_original_and_no_unfinished_file(self):
        import hashlib
        import random
        import resource
        with tempfile.TemporaryDirectory() as folder:
            book = os.path.join(folder, "b.epub")
            noise = bytes(random.Random(1).getrandbits(8) for _ in range(60000)).hex()      # does not compress
            fx.simple_epub(book, "B", {"ch1.xhtml": fx.page("<p>" + noise + "</p>")}, [("c1", "ch1.xhtml")])

            def small_disk():
                resource.setrlimit(resource.RLIMIT_FSIZE, (20000, 20000))
            def digest():
                with open(book, "rb") as fh:
                    return hashlib.md5(fh.read()).hexdigest()
            before = digest()
            result = run("metadata", book, "--title", "Changed", "-y", preexec=small_disk)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertIn("Nothing was changed", result.stdout + result.stderr)
            self.assertNotIn("Traceback", result.stderr)
            self.assertEqual(digest(), before)
            self.assertEqual(sorted(os.listdir(folder)), ["b.epub"])


class PdfWithoutDetailsTest(unittest.TestCase):
    def test_a_pdf_with_no_details_block_can_be_edited(self):
        try:
            import pikepdf
        except ImportError:
            self.skipTest("pikepdf is not installed")
        import pypdf
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "plain.pdf")
            pdf = pikepdf.new()
            pdf.add_blank_page(page_size=(200, 300))
            pdf.save(path)
            pdf.close()
            with pikepdf.open(path) as check:
                self.assertNotIn("/Info", check.trailer)
            result = run("metadata", path, "--title", "Hello", "-y")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(pypdf.PdfReader(path).metadata.title, "Hello")


if __name__ == "__main__":
    unittest.main()
