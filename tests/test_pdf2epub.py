"""pdf2epub: split, convert piece by piece, merge, and carry on after a failure. Calibre is replaced by a stub."""
import glob
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

try:
    from pypdf import PdfWriter
except ImportError:
    PdfWriter = None

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "booktools.py")

STUB = r'''#!{python}
import os, sys, zipfile
if sys.argv[1] == "--version":
    sys.exit(0)
source, target = sys.argv[1], sys.argv[2]
title = sys.argv[sys.argv.index("--title") + 1]
if os.path.exists(os.environ["STUB_FAIL"]) and title.startswith("pages 0000003"):
    sys.exit("boom")
with zipfile.ZipFile(target, "w") as z:
    z.writestr("mimetype", "application/epub+zip")
    z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
               '<rootfiles><rootfile full-path="content.opf"/></rootfiles></container>')
    z.writestr("content.opf", '<package xmlns="http://www.idpf.org/2007/opf" version="2.0">'
               '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>' + title + '</dc:title></metadata>'
               '<manifest><item id="a" href="a.html" media-type="application/xhtml+xml"/></manifest>'
               '<spine><itemref idref="a"/></spine></package>')
    z.writestr("a.html", '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>' + title + '</p></body></html>')
'''


@unittest.skipIf(os.name == "nt" or PdfWriter is None, "needs pypdf and a system that runs script stubs")
class Pdf2Epub(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = temp.name
        stub = os.path.join(self.folder, "ebook-convert")
        with open(stub, "w", encoding="utf-8") as handle:
            handle.write(STUB.replace("{python}", sys.executable))
        os.chmod(stub, 0o755)
        self.fail_flag = os.path.join(self.folder, "fail")
        self.env = dict(os.environ, BOOKTOOLS_EBOOK_CONVERT=stub, STUB_FAIL=self.fail_flag)
        writer = PdfWriter()
        for _ in range(5):
            writer.add_blank_page(100, 100)
        with open(os.path.join(self.folder, "my book.pdf"), "wb") as handle:
            writer.write(handle)

    def run_it(self, *extra):
        return subprocess.run([sys.executable, SCRIPT, "pdf2epub", "my book.pdf", "--pages", "2", "--no-config",
                               *extra], cwd=self.folder, env=self.env, capture_output=True, text=True, timeout=60)

    def test_one_book_in_page_order_and_no_leftovers(self):
        done = self.run_it()
        self.assertEqual(done.returncode, 0, done.stderr)
        with zipfile.ZipFile(os.path.join(self.folder, "my book.epub")) as book:
            pages = [n for n in book.namelist() if n.endswith("a.html")]
        self.assertEqual(len(pages), 3)
        self.assertEqual(glob.glob(os.path.join(self.folder, "*.pieces-*")), [])

    def test_without_pages_the_book_is_not_split(self):
        stub_run = subprocess.run([sys.executable, SCRIPT, "pdf2epub", "my book.pdf", "--no-config"],
                                  cwd=self.folder, env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(stub_run.returncode, 0, stub_run.stderr)
        self.assertNotIn("piece", stub_run.stdout)
        self.assertTrue(zipfile.is_zipfile(os.path.join(self.folder, "my book.epub")))

    def test_a_failed_run_is_carried_on(self):
        open(self.fail_flag, "w").close()
        first = self.run_it()
        self.assertEqual(first.returncode, 1)
        self.assertFalse(os.path.exists(os.path.join(self.folder, "my book.epub")))
        os.remove(self.fail_flag)
        second = self.run_it()
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(second.stdout.count("already done"), 1)

    def test_existing_output_is_kept_without_permission(self):
        with open(os.path.join(self.folder, "my book.epub"), "w") as handle:
            handle.write("mine")
        self.assertEqual(self.run_it("-n").returncode, 1)
        with open(os.path.join(self.folder, "my book.epub")) as handle:
            self.assertEqual(handle.read(), "mine")


if __name__ == "__main__":
    unittest.main()
