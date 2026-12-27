"""convert and fast-epub. Calibre is replaced by a stub, so this needs nothing installed."""
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "booktools.py")

STUB = r'''#!{python}
import sys, zipfile
if sys.argv[1] == "--version":
    sys.exit(0)
source, target = sys.argv[1], sys.argv[2]
if "bad" in source:
    open(target, "w").write("partial")
    sys.exit("boom")
with zipfile.ZipFile(target, "w") as z:
    z.writestr("mimetype", "application/epub+zip")
    z.writestr("args.txt", " ".join(sys.argv[3:]))
'''


class Base(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = temp.name
        self.env = dict(os.environ)

    def write(self, name, text):
        with open(os.path.join(self.folder, name), "w", encoding="utf-8") as handle:
            handle.write(text)

    def path(self, *parts):
        return os.path.join(self.folder, *parts)

    def run_it(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args, "--no-config"], cwd=self.folder, env=self.env,
                              capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)


@unittest.skipIf(os.name == "nt", "needs a system that runs script stubs")
class Convert(Base):
    def setUp(self):
        super().setUp()
        stub = self.path("stub")
        self.write("stub", STUB.replace("{python}", sys.executable))
        os.chmod(stub, 0o755)
        self.env["BOOKTOOLS_EBOOK_CONVERT"] = stub
        self.write("good.txt", "hello")
        self.write("bad.txt", "hello")

    def test_one_failure_is_logged_and_the_rest_converted(self):
        done = self.run_it("convert", "txt-to-epub", "--batch")
        self.assertEqual(done.returncode, 1, done.stderr)
        out = self.path("converted-txt-to-epub")
        self.assertTrue(zipfile.is_zipfile(os.path.join(out, "good.epub")))
        self.assertFalse(os.path.exists(os.path.join(out, "bad.epub")))
        self.run_it("convert", "txt-to-epub", "--batch")
        with open(os.path.join(out, "errors.log"), encoding="utf-8") as handle:
            self.assertEqual(handle.read().count("##### Run"), 2)

    def test_a_folder_with_other_files_is_not_used_for_output(self):
        done = self.run_it("convert", "good.txt", "--batch", "-t", "epub", "-o", ".")
        self.assertEqual(done.returncode, 1)
        self.assertFalse(os.path.exists(self.path("good.epub")))

    def test_options_after_two_dashes_reach_calibre(self):
        done = subprocess.run([sys.executable, SCRIPT, "convert", "good.txt", "-t", "epub", "-o", "out.epub",
                               "--no-config", "--", "--authors", "Zed"], cwd=self.folder, env=self.env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        with zipfile.ZipFile(self.path("out.epub")) as book:
            self.assertIn("--authors Zed", book.read("args.txt").decode())


    def test_one_file_is_saved_beside_it_and_nothing_else_is_touched(self):
        done = self.run_it("convert", "good.txt", "-t", "epub")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(sorted(os.listdir(self.folder)), ["bad.txt", "good.epub", "good.txt", "stub"])

    def test_many_files_need_batch(self):
        for args in (["-t", "epub"], [".", "-t", "epub"], ["good.txt", "bad.txt", "-t", "epub"]):
            self.assertEqual(self.run_it("convert", *args).returncode, 2, args)
        self.assertFalse(os.path.exists(self.path("good.epub")))

    def test_an_existing_output_is_kept_without_permission(self):
        self.write("good.epub", "mine")
        self.assertEqual(self.run_it("convert", "good.txt", "-t", "epub", "-n").returncode, 1)
        with open(self.path("good.epub"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "mine")


    def test_a_calibre_that_does_not_start_is_reported_before_any_work(self):
        self.write("stub", "#!/bin/sh\necho missing library >&2\nexit 127\n")
        done = self.run_it("convert", "good.txt", "-t", "epub")
        self.assertEqual(done.returncode, 1)
        self.assertIn("does not start", done.stderr)
        self.assertNotIn("Converting", done.stdout)

    def test_a_missing_calibre_is_named(self):
        self.env["BOOKTOOLS_EBOOK_CONVERT"] = self.path("nothing")
        done = self.run_it("convert", "good.txt", "-t", "epub")
        self.assertEqual(done.returncode, 1)
        self.assertIn("was not found", done.stderr)


class FastEpub(Base):
    def setUp(self):
        super().setUp()
        self.write("book.txt", "Chapter 1\n\nAn exam-\nple.\n12\n\nChapter 2\n\nDone <here> & now.\n")

    def test_chapters_page_numbers_and_split_words(self):
        done = self.run_it("fast-epub", "book.txt")
        self.assertEqual(done.returncode, 0, done.stderr)
        with zipfile.ZipFile(self.path("book.epub")) as book:
            first = book.read("c1.xhtml").decode()
            self.assertIn("<p>An example.</p>", first)
            self.assertNotIn(">12<", first)
            self.assertIn("&lt;here&gt; &amp; now", book.read("c2.xhtml").decode())

    def test_an_existing_file_is_kept_without_permission(self):
        self.write("book.epub", "mine")
        self.assertEqual(self.run_it("fast-epub", "book.txt", "-n").returncode, 1)
        with open(self.path("book.epub"), encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "mine")


if __name__ == "__main__":
    unittest.main()
