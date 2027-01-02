"""A printed contents page must not be taken for the chapters themselves (no Calibre needed)."""

import contextlib
import io
import os
import re
import tempfile
import unittest
import zipfile
from unittest import mock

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

    def test_chapters_are_found_by_name_alone(self):
        story = "He walked down the long road and kept thinking. " * 8
        pages = ["<h1>Contents</h1><p>The Quiet Morning</p><p>The Road North</p><p>Home</p>",
                 f"<p>The Quiet Morning</p><p>{story}</p>",
                 f"<p>He went home. The Road North was long.</p><p><a id=\"p9\"></a><b>The Road North</b> {story}</p>",
                 f"<p>Home \u201cAt last,\u201d he said. {story}</p>"]
        make_epub(self.book, pages, [("Start", 0)])
        wanted = [("The Quiet Morning", ""), ("The Road North", ""), ("Home", ""), ("Nowhere", "")]
        added, missing = booktools.add_headings(self.book, wanted)
        self.assertEqual([title for title, _text in added], ["The Quiet Morning", "The Road North", "Home"])
        self.assertEqual(missing, ["Nowhere"])
        self.assertIn("<p>Home</p>", self.read("p0.html"))  # the printed list stays as it was
        self.assertRegex(self.read("p1.html"), r'<h2 class="chapter" id="added-heading-1">The Quiet Morning</h2><p>He')
        second = self.read("p2.html")
        self.assertIn("The Road North was long.</p>", second)  # a mention in a sentence is left alone
        self.assertRegex(second, r'<h2 [^>]*><a id="p9"></a>The Road North</h2>\s*<p>He walked')
        self.assertRegex(self.read("p3.html"), r">Home</h2>\s*<p>\u201cAt last")
        labels = re.findall(r"<text>([^<]*)</text>", self.read("toc.ncx"))
        self.assertEqual(labels, ["Start", "The Quiet Morning", "The Road North", "Home"])

    def test_a_name_left_at_the_end_of_the_page_before(self):
        story = "He walked down the long road and kept thinking. " * 8
        make_epub(self.book, [f"<p>{story} about the day that <b>The Road North</b></p>", f"<p>{story}</p>"],
                  [("Start", 0)])
        added, missing = booktools.add_headings(self.book, [("The Road North", "")])
        self.assertEqual((len(added), missing), (1, []))
        self.assertRegex(self.read("p0.html"), r"about the day that </p>|about the day that</p>")
        self.assertIn(">The Road North</h2>", self.read("p0.html"))

    def test_a_title_already_there_is_not_written_twice(self):
        story = "He walked down the long road and kept thinking."
        make_epub(self.book, [f"<p>The End</p><p>{story}</p>"], [("The End", 0)])
        booktools.add_headings(self.book, [("The End", "He walked down")])
        page = self.read("p0.html")
        self.assertEqual(page.count("The End"), 1)
        self.assertIn(">The End</h2>", page)
        self.assertEqual(self.read("toc.ncx").count("<text>The End</text>"), 1)

    def test_the_list_is_tried_in_order_then_the_marker(self):
        story = "He walked down the long road and kept thinking. " * 8
        pages = ["<h2>Table of Contents</h2><p>Yen Newsletter</p><p>Copyright Page</p>",
                 "<p>This book is a work of fiction.</p><p>Insert</p><p>\u201cRun.\u201d</p>",
                 f"<p>{story}</p><p>The end of the beginning.</p><p>\u2014Not again.</p><p>{story}</p>"]
        make_epub(self.book, pages, [("Start", 0)])
        added, how, _choice = booktools.add_first_chapter(self.book, [("No Such Name", ""), ("", "Not again")], ["Insert"])
        self.assertEqual((added[0][0], how), ("Chapter 1", "found from your list: Not again"))
        self.assertIn('Chapter 1</h2>\n<p>\u2014Not again.', self.read("p2.html"))

        make_epub(self.book, pages, [("Start", 0)])
        added, how, _choice = booktools.add_first_chapter(self.book, [("No Such Name", "")], ["Table of Contents"])
        self.assertEqual(how, "found after: Table of Contents")
        self.assertIn('Chapter 1</h2>\n<p>\u201cRun.', self.read("p1.html"))  # past the notices

        make_epub(self.book, pages, [("Start", 0)])
        booktools.add_first_chapter(self.book, [], ["the end of the beginning."], "The Return")
        self.assertIn('The Return</h2>\n<p>\u2014Not again.', self.read("p2.html"))
        self.assertEqual(booktools.add_first_chapter(self.book, [("Nowhere", "")], ["nor here"]), ([], None, ([], [])))

    def test_a_notice_wrapped_over_several_lines_is_skipped_whole(self):
        notice = ["<p>Yen Press, LLC supports the right to free expression and the value of copyright. The</p>",
                  "<p>purpose of copyright is to encourage writers and artists to produce the creative</p>",
                  "<p>works that enrich our culture.</p>"]
        make_epub(self.book, ["<h2>Contents</h2>" + "".join(notice) + "<p>\u201cRun.\u201d</p>"], [("Start", 0)])
        booktools.add_first_chapter(self.book, [], ["Contents"])
        self.assertIn('Chapter 1</h2>\n<p>\u201cRun.', self.read("p0.html"))

    def test_the_list_file_and_the_command(self):
        listing = self.book + ".txt"
        with open(listing, "w", encoding="utf-8-sig") as handle:
            handle.write("# comment\n\nNo Such Name\nDawn = He walked down\n")
        self.assertEqual(booktools.read_chapter_list(listing), [("No Such Name", ""), ("Dawn", "He walked down")])
        make_epub(self.book, ["<p>He walked down the road.</p>"], [("Start", 0)])
        code = booktools.metadata_main(["metadata", self.book, "--first-chapter-list", listing, "-y", "--no-config"][1:])
        self.assertFalse(code)
        self.assertIn(">Dawn</h2>", self.read("p0.html"))


    def run_metadata(self, *options):
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()):
            booktools.metadata_main([self.book, "--no-config", *options])
        return out.getvalue()

    def test_a_fix_is_only_applied_with_consent(self):
        pages = ["<p>He walked down the road.</p><p>Night fell.</p>"]
        make_epub(self.book, pages, [("Start", 0)])
        before = self.read("p0.html")
        for options in (["--add-heading", "Dawn=He walked"], ["--add-heading", "Dawn=He walked", "-n"]):
            with mock.patch("sys.stdin", io.StringIO()):
                self.run_metadata(*options)
            self.assertEqual(self.read("p0.html"), before, options)
        self.run_metadata("--add-heading", "Dawn=He walked", "-y")
        self.assertIn(">Dawn</h2>", self.read("p0.html"))

    def test_a_refused_find_moves_on_to_the_next(self):
        make_epub(self.book, ["<p>He walked down the road.</p><p>Night fell.</p>"], [("Start", 0)])
        listing = self.book + ".txt"
        with open(listing, "w", encoding="utf-8") as handle:
            handle.write("One=He walked\nTwo=Night fell\n")
        with mock.patch("booktools.ask_yes_no", side_effect=[False, True]) as ask:
            self.run_metadata("--first-chapter-list", listing)
        self.assertEqual(ask.call_count, 2)
        page = self.read("p0.html")
        self.assertNotIn(">One</h2>", page)
        self.assertIn(">Two</h2>", page)


if __name__ == "__main__":
    unittest.main()
