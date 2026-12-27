"""The unified `merge` command: it reads from the files whether they are EPUBs or PDFs."""
import os
import subprocess
import sys
import tempfile
import unittest

from pypdf import PdfReader, PdfWriter

from test_damaged import make_epub

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # the main folder
SCRIPT = os.path.join(HERE, "booktools.py")


def make_pdf(path, pages=2):
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(200, 200)
    with open(path, "wb") as fh:
        writer.write(fh)


def run(*args, cwd=None):
    done = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=120, cwd=cwd)
    return done.returncode, done.stdout, done.stderr


class MergeCommand(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        for sub in ("books", "docs", "both", "lib/A", "lib/B"):
            os.makedirs(os.path.join(self.dir, sub))
        for i in (1, 2, 10):
            make_epub(self.p("books", f"Saga {i}.epub"), f"Saga {i}")
            make_pdf(self.p("docs", f"Doc {i}.pdf"))
        make_epub(self.p("both", "a.epub"))
        make_epub(self.p("both", "b.epub"))
        make_pdf(self.p("both", "c.pdf"))
        make_pdf(self.p("both", "d.pdf"))
        for letter in "AB":
            make_epub(self.p("lib", letter, f"{letter}1.epub"), f"{letter}1")
            make_epub(self.p("lib", letter, f"{letter}2.epub"), f"{letter}2")

    def tearDown(self):
        self._tmp.cleanup()

    def p(self, *parts):
        return os.path.join(self.dir, *parts)

    def test_epubs_from_a_folder(self):
        code, out, err = run("merge", self.p("books"), "-y", "-o", self.p("out.epub"))
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.getsize(self.p("out.epub")) > 0)
        self.assertLess(out.index("Saga 2"), out.index("Saga 10"))           # numbers count as numbers

    def test_pdfs_from_a_folder_and_page_selection(self):
        code, out, err = run("merge", self.p("docs"), "-y", "-o", self.p("out.pdf"))
        self.assertEqual(code, 0, err)
        self.assertEqual(len(PdfReader(self.p("out.pdf")).pages), 6)
        code, out, err = run("merge", self.p("docs", "Doc 1.pdf") + ":1", self.p("docs", "Doc 2.pdf"),
                             "-y", "-o", self.p("sel.pdf"))
        self.assertEqual(code, 0, err)
        self.assertEqual(len(PdfReader(self.p("sel.pdf")).pages), 3)

    def test_default_output_name_follows_the_kind(self):
        code, out, err = run("merge", self.p("books"), "-y", cwd=self.dir)
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.exists(self.p("merged.epub")))
        code, out, err = run("merge", self.p("docs"), "-y", cwd=self.dir)
        self.assertEqual(code, 0, err)
        self.assertTrue(os.path.exists(self.p("merged.pdf")))

    def test_mixed_folder_needs_a_choice(self):
        code, out, err = run("merge", self.p("both"), "-y", "-o", self.p("x"))
        self.assertEqual(code, 2)
        self.assertIn("both EPUB and PDF", err)
        self.assertNotIn("Traceback", err)
        code, out, err = run("merge", self.p("both"), "--type", "pdf", "-y", "-o", self.p("only.pdf"))
        self.assertEqual(code, 0, err)
        self.assertEqual(len(PdfReader(self.p("only.pdf")).pages), 4)

    def test_options_of_the_other_kind_are_refused(self):
        code, out, err = run("merge", self.p("books"), "-p", "secret", "-y")
        self.assertEqual(code, 2)
        self.assertIn("only works when merging PDF", err)
        code, out, err = run("merge", self.p("docs"), "--cover", "2", "-y")
        self.assertEqual(code, 2)
        self.assertIn("only works when merging EPUB", err)

    def test_nothing_to_merge(self):
        empty = self.p("empty")
        os.makedirs(empty)
        code, out, err = run("merge", "-y", cwd=empty)
        self.assertEqual(code, 2)
        self.assertIn("no .epub or .pdf files", err)

    def test_flat_works_for_both_kinds(self):
        code, out, err = run("merge", self.p("books"), "--flat", "-y", "-o", self.p("f.epub"))
        self.assertEqual(code, 0, err)
        code, out, err = run("merge", self.p("docs"), "--flat", "-y", "-o", self.p("f.pdf"))
        self.assertEqual(code, 0, err)

    def test_each_folder(self):
        code, out, err = run("merge", "--each-folder", self.p("lib"), "-y", "-o", self.p("outlib"))
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(os.listdir(self.p("outlib"))), ["A.epub", "B.epub"])

    def test_settings_section_and_old_names(self):
        code, out, err = run("merge", "--init-config", "--config", self.p("t.ini"))
        self.assertEqual(code, 0, err)
        with open(self.p("t.ini"), encoding="utf-8") as fh:
            self.assertIn("[merge]", fh.read())
        code, out, err = run("merge", "--check-config", "--config", self.p("t.ini"))
        self.assertEqual(code, 0, err + out)
        code, out, err = run("merge-epubs", self.p("books"), "-y", "-o", self.p("old.epub"))      # older names still work
        self.assertEqual(code, 0, err)
        code, out, err = run("merge-pdfs", self.p("docs"), "-y", "-o", self.p("old.pdf"))
        self.assertEqual(code, 0, err)


if __name__ == "__main__":
    unittest.main()
