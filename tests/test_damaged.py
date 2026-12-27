"""A damaged or password-protected EPUB must be reported, never crash a command with a traceback."""
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # the main folder
SCRIPT = os.path.join(HERE, "booktools.py")

CONTAINER = ('<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
             '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
             '</rootfiles></container>')
PACKAGE = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="i">'
           '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>%s</dc:title>'
           '<dc:identifier id="i">x</dc:identifier><dc:language>en</dc:language></metadata>'
           '<manifest><item id="a" href="a.xhtml" media-type="application/xhtml+xml"/></manifest>'
           '<spine><itemref idref="a"/></spine></package>')
PAGE = "<html xmlns='http://www.w3.org/1999/xhtml'><body><p>hello</p></body></html>"


def make_epub(path, title="Title"):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", CONTAINER, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/content.opf", PACKAGE % title, compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("OEBPS/a.xhtml", PAGE, compress_type=zipfile.ZIP_DEFLATED)


def corrupt_entry(path, entry="OEBPS/content.opf"):
    """Flip bytes inside the compressed data of one entry (the zip stays openable)."""
    with open(path, "rb") as fh:
        data = bytearray(fh.read())
    start = data.find(entry.encode()) + len(entry)
    for i in range(start, start + 12):
        data[i] ^= 0xFF
    with open(path, "wb") as fh:
        fh.write(data)


def mark_encrypted(path):
    """Set the 'encrypted' flag on every entry, as a password-protected zip does."""
    with open(path, "rb") as fh:
        data = bytearray(fh.read())
    for signature, offset in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):
        i = data.find(signature)
        while i >= 0:
            data[i + offset] |= 1
            i = data.find(signature, i + 4)
    with open(path, "wb") as fh:
        fh.write(data)


def run(*args):
    done = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=120)
    return done.returncode, done.stdout, done.stderr


class DamagedBooks(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self.good = os.path.join(self.dir, "good.epub")
        self.bad = os.path.join(self.dir, "bad.epub")
        self.locked = os.path.join(self.dir, "locked.epub")
        make_epub(self.good, "Good Book")
        make_epub(self.bad)
        corrupt_entry(self.bad)
        make_epub(self.locked)
        mark_encrypted(self.locked)

    def tearDown(self):
        self._tmp.cleanup()

    def test_rename_skips_damaged_books_and_goes_on(self):
        folder = os.path.join(self.dir, "shelf")
        os.mkdir(folder)
        for name in ("a_bad.epub", "b_locked.epub", "c_good.epub"):
            source = {"a_bad.epub": self.bad, "b_locked.epub": self.locked, "c_good.epub": self.good}[name]
            with open(source, "rb") as fh, open(os.path.join(folder, name), "wb") as out:
                out.write(fh.read())
        code, out, err = run("rename-epubs", folder)
        self.assertNotIn("Traceback", err)
        self.assertEqual(code, 0)
        self.assertIn("SKIP  a_bad.epub", out)
        self.assertIn("SKIP  b_locked.epub", out)
        self.assertTrue(os.path.exists(os.path.join(folder, "Good Book.epub")))

    def test_merge_reports_damaged_book(self):
        for broken in (self.bad, self.locked):
            code, out, err = run("merge-epubs", self.good, broken, "-o", os.path.join(self.dir, "m.epub"), "-y")
            self.assertNotIn("Traceback", err)
            self.assertEqual(code, 1)
            self.assertIn("error:", err)

    def test_metadata_reports_damaged_book(self):
        for broken in (self.bad, self.locked):
            code, out, err = run("metadata", broken)
            self.assertNotIn("Traceback", err + out)
            self.assertNotEqual(code, 0)

    def test_metadata_edit_reports_damaged_book(self):
        code, out, err = run("metadata", self.bad, "--title", "New", "--no-backup")
        self.assertNotIn("Traceback", err + out)
        self.assertNotEqual(code, 0)


if __name__ == "__main__":
    unittest.main()
