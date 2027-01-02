"""A printed contents page must not be taken for the chapters themselves (no Calibre needed)."""

import os
import tempfile
import unittest
import zipfile

import booktools

LONG = "<p>" + "He walked down the long road and kept thinking. " * 40 + "</p>"
PAGES = [
    "<h2>Prologue</h2><p>Chapter 1: Dawn</p><p>Chapter 2: Noon</p>",
    "<h2>Chapter 3: Dusk</h2><p>Chapter 4: Night</p>",
    "<h2>Chapter 5: Home</h2>" + LONG,  # the list's last line, then the real opening
    "<h2>Chapter 1: Dawn</h2>" + LONG,
    "<h2>Chapter 2: Noon</h2>" + LONG,
    "<h2>Chapter 5: Home</h2>" + LONG,
]
ENTRIES = [("Prologue", 0), ("Chapter 3: Dusk", 1), ("Chapter 5: Home", 2),
           ("Chapter 1: Dawn", 3), ("Chapter 2: Noon", 4), ("Chapter 5: Home", 5)]


def make_epub(path, pages, entries):
    items = "".join(f'<item id="p{i}" href="p{i}.html" media-type="application/xhtml+xml"/>' for i in range(len(pages)))
    spine = "".join(f'<itemref idref="p{i}"/>' for i in range(len(pages)))
    points = "".join(
        f'<navPoint id="n{i}" playOrder="{i}"><navLabel><text>{label}</text></navLabel>'
        f'<content src="p{page}.html"/></navPoint>' for i, (label, page) in enumerate(entries, 1))
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip")
        zf.writestr("META-INF/container.xml",
                    '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0"><rootfiles>'
                    '<rootfile full-path="content.opf" media-type="application/oebps-package+xml"/>'
                    "</rootfiles></container>")
        zf.writestr("content.opf", '<package xmlns="http://www.idpf.org/2007/opf" version="2.0"><metadata/>'
                    f'<manifest>{items}</manifest><spine>{spine}</spine></package>')
        zf.writestr("toc.ncx", f"<ncx><navMap>{points}</navMap></ncx>")
        for i, body in enumerate(pages):
            zf.writestr(f"p{i}.html", f"<html><body>{body}</body></html>")


class ContentsPage(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.book = os.path.join(folder.name, "book.epub")

    def read(self, name):
        with zipfile.ZipFile(self.book) as zf:
            return zf.read(name).decode()

    def test_false_headings_and_entries_are_removed(self):
        make_epub(self.book, PAGES, ENTRIES)
        self.assertTrue(booktools.fix_contents_page(self.book))
        for name in ("p0.html", "p1.html"):
            self.assertNotIn("<h2>", self.read(name))
        self.assertIn("<p>Chapter 5: Home</p><p>He walked", self.read("p2.html"))
        for name in ("p3.html", "p5.html"):
            self.assertIn("<h2>Chapter", self.read(name))
        toc = self.read("toc.ncx")
        self.assertEqual(toc.count("<text>Contents</text>"), 1)
        self.assertEqual(toc.count("<navPoint"), 4)
        self.assertNotIn("Dusk", toc)
        self.assertFalse(booktools.fix_contents_page(self.book))  # a second run changes nothing

    def test_short_chapters_without_a_list_are_left_alone(self):
        pages = [f"<h2>Chapter {n}</h2><p>A very short chapter.</p>" for n in range(1, 6)]
        make_epub(self.book, pages, [(f"Chapter {n}", n - 1) for n in range(1, 6)])
        self.assertFalse(booktools.fix_contents_page(self.book))

    def test_a_list_run_together_is_not_made_the_chapter_1_heading(self):
        pages = ["<p>Chapter 1: Dawn Chapter 2: Noon Chapter 3: Dusk</p>" + LONG * 3,
                 "<p><b>Chapter 1: Dawn</b> He walked on.</p>" + LONG]
        make_epub(self.book, pages, [("Start", 0)])
        self.assertEqual(booktools.fix_first_chapter(self.book), "Chapter 1: Dawn")
        self.assertIn("Chapter 3: Dusk</p>", self.read("p0.html"))
        self.assertNotIn('id="first-chapter"', self.read("p0.html"))
        self.assertIn('id="first-chapter"', self.read("p1.html"))

    def test_a_whole_book_in_one_paragraph_still_gets_its_heading(self):
        story = "He walked down the long road and kept thinking. " * 20
        text = " ".join(f"<b>Chapter {n}: Dawn</b> {story}" for n in range(1, 6))
        make_epub(self.book, [f"<p>Translated by someone {text}</p>"], [("Start", 0)])
        self.assertEqual(booktools.fix_first_chapter(self.book), "Chapter 1: Dawn")


if __name__ == "__main__":
    unittest.main()
