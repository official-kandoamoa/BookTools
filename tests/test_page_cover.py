"""The PDF's first page becomes the cover, also for books that were converted before."""
import io
import os
import shutil
import struct
import tempfile
import unittest
import zipfile
import zlib
from unittest import mock

import booktools
from tests.test_extras import CONTAINER, run


def png(width, height, shade):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = (b"\0" + bytes([shade]) * width) * height
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


OPF = """<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="u">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="u">x</dc:identifier><dc:title>T</dc:title>
<dc:language>en</dc:language><meta name="cover" content="cover"/></metadata><manifest>
<item id="cover" href="cover_image.png" media-type="image/png"/>
<item id="tp" href="titlepage.xhtml" media-type="application/xhtml+xml"/>
<item id="t" href="index.html" media-type="application/xhtml+xml"/>
<item id="dot" href="dot.png" media-type="image/png"/><item id="one" href="index-1_1.png" media-type="image/png"/>
</manifest><spine><itemref idref="tp"/><itemref idref="t"/></spine>
<guide><reference type="cover" href="titlepage.xhtml"/></guide></package>"""
PAGE = '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>t</title></head><body>%s</body></html>'


class FirstPicture(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.book = os.path.join(self.dir, "b.epub")
        self.generated, self.page_one = png(600, 800, 10), png(600, 900, 200)
        with zipfile.ZipFile(self.book, "w") as zf:
            zf.writestr("mimetype", "application/epub+zip")
            zf.writestr("META-INF/container.xml", CONTAINER)
            zf.writestr("c.opf", OPF)
            zf.writestr("titlepage.xhtml", PAGE % '<img src="cover_image.png"/>')
            zf.writestr("index.html", PAGE % '<img src="dot.png"/><img alt="" src="index-1_1.png"/>')
            zf.writestr("cover_image.png", self.generated)
            zf.writestr("dot.png", png(3, 3, 128))
            zf.writestr("index-1_1.png", self.page_one)

    def test_the_page_one_picture_replaces_the_drawn_cover(self):
        code, out, err = run("metadata", self.book, "--cover-first-picture", "--no-config")
        self.assertEqual(code, 0, err)
        self.assertIn("index-1_1.png", out)
        with zipfile.ZipFile(self.book) as zf:
            self.assertEqual(zf.read("cover_image.png"), self.page_one)

    def test_a_second_run_does_not_move_on_to_page_two(self):
        run("metadata", self.book, "--cover-first-picture", "--no-config")
        # as after a find-and-replace by hand: the cover entry is the page picture itself
        with zipfile.ZipFile(self.book) as zf:
            parts = {n: zf.read(n) for n in zf.namelist()}
        parts["c.opf"] = parts["c.opf"].replace(b"cover_image.png", b"index-1_1.png")
        with zipfile.ZipFile(self.book, "w") as zf:
            for name, data in parts.items():
                zf.writestr(name, data)
        code, out, err = run("metadata", self.book, "--cover-first-picture", "--no-config")
        self.assertEqual(code, 0, err)
        self.assertIn("is the cover already", out)

    def test_dry_run_and_not_with_cover(self):
        with open(self.book, "rb") as fh:
            before = fh.read()
        self.assertEqual(run("metadata", self.book, "--cover-first-picture", "--dry-run", "--no-config")[0], 0)
        self.assertEqual(run("metadata", self.book, "--cover-first-picture", "--cover", self.book)[0], 2)
        with open(self.book, "rb") as fh:
            self.assertEqual(fh.read(), before)

    def test_picture_sizes(self):
        self.assertEqual(booktools.picture_dimensions(self.page_one), (600, 900))
        self.assertEqual(booktools.picture_dimensions(b"\xff\xd8\xff\xc0\x00\x11\x08\x03\x84\x02\x58" + b"\0" * 12),
                         (600, 900))
        self.assertEqual(booktools.picture_dimensions(io.BytesIO(b"junk").getvalue()), (0, 0))


NCX = ('<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/"><navMap>%s<navPoint id="b" playOrder="1"><navLabel>'
       '<text>Chapter 2: Two</text></navLabel><content src="a.html"/></navPoint></navMap></ncx>')
GLUED = ('<p class="c">Translated by Someone <a id="p3"></a><b class="b">Chapter 1: One</b></p>'
         '<p><b>Chapter 10: Ten</b></p>')


class FirstChapter(unittest.TestCase):
    def book(self, folder, body, entry=""):
        path = os.path.join(folder, "b.epub")
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("mimetype", "application/epub+zip")
            zf.writestr("a.html", PAGE % body)
            zf.writestr("toc.ncx", NCX % entry)
        return path

    def read(self, path, name):
        with zipfile.ZipFile(path) as zf:
            return zf.read(name).decode()

    def test_heading_gets_its_own_line_and_a_contents_entry(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.book(folder, GLUED)
            self.assertEqual(booktools.fix_first_chapter(booktools.Path(path)), "Chapter 1: One")
            self.assertIn('<p class="c">Translated by Someone</p>', self.read(path, "a.html"))
            self.assertIn('<p id="first-chapter" class="c"><a id="p3"></a><b', self.read(path, "a.html"))
            ncx = self.read(path, "toc.ncx")
            self.assertLess(ncx.index("Chapter 1: One"), ncx.index("Chapter 2: Two"))
            self.assertIn('src="a.html#first-chapter"', ncx)
            self.assertIsNone(booktools.fix_first_chapter(path))

    def test_a_messy_entry_is_renamed_not_doubled(self):
        entry = ('<navPoint id="a" playOrder="0"><navLabel><text>Saga Translated Chapter 1: One He walked</text>'
                 '</navLabel><content src="a.html"/></navPoint>')
        with tempfile.TemporaryDirectory() as folder:
            path = self.book(folder, GLUED, entry)
            booktools.fix_first_chapter(path)
            ncx = self.read(path, "toc.ncx")
            self.assertIn("<text>Chapter 1: One</text>", ncx)
            self.assertEqual(ncx.count("Chapter 1"), 1)

    def test_headings_without_bold_in_other_shapes(self):
        for body, heading in (
                ('<p>Translated by Someone Chapter 1: One</p>', "Chapter 1: One"),
                ('<h2 title="Volume 1, Chapter 1">Volume 1 Chapter 1 - One</h2>', "Chapter 1 - One"),
                ('<p><span class="x">www.site.com Chapter One: The Start</span></p>', "Chapter One: The Start")):
            with self.subTest(body), tempfile.TemporaryDirectory() as folder:
                path = self.book(folder, body)
                self.assertEqual(booktools.fix_first_chapter(path), heading)
                booktools.ET.fromstring(self.read(path, "a.html"))       # still well formed

    def test_sentences_are_not_headings(self):
        for body in ("<p>As I said in Chapter 1: nothing.</p>", "<p>He wrote Chapter 1 was too long.</p>"):
            with self.subTest(body), tempfile.TemporaryDirectory() as folder:
                self.assertIsNone(booktools.fix_first_chapter(self.book(folder, body)))

    def test_a_contents_page_is_passed_over(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.book(folder, "<p>Chapter 1: One</p><p>Chapter 2: Two</p><p>Chapter 3: Three</p>")
            self.assertIsNone(booktools.fix_first_chapter(path))
            self.assertTrue(any("Chapter 1: One" in line for line in booktools.describe_first_chapter(path)))

    def test_a_missing_heading_is_said_so(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.book(folder, "<p>Nothing here.</p>")
            self.assertIn("--pdf-header-skip 0", "".join(booktools.describe_first_chapter(path)))

    def test_a_missing_heading_can_be_added(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "b.epub")
            with zipfile.ZipFile(path, "w") as zf:
                zf.writestr("mimetype", "application/epub+zip")
                zf.writestr("META-INF/container.xml", CONTAINER)
                zf.writestr("c.opf", OPF.replace('href="titlepage.xhtml"', 'href="t.xhtml"')
                            .replace('href="index.html"', 'href="a.html"'))
                zf.writestr("a.html", PAGE % '<p>Front.</p><p id="s">\u2014It\u2019s  a problem.</p>'
                                             '<h2 id="two">Chapter 2: Two</h2>')
                zf.writestr("toc.ncx", (NCX % "").replace('src="a.html"', 'src="a.html#two"'))
            with open(path, "rb") as handle:
                before = handle.read()
            code, out, err = run("metadata", path, "--add-heading", "Chapter 1: One=-it's a problem",
                                 "--dry-run", "--no-config")
            with open(path, "rb") as handle:
                self.assertEqual((code, handle.read()), (0, before), err)
            code, out, err = run("metadata", path, "--add-heading", "Chapter 1: One=-it's a problem",
                                 "--add-heading", "Lost=no such words", "-y", "--no-config")
            self.assertEqual(code, 0, err)
            self.assertIn("not in the book", out)
            page, ncx = self.read(path, "a.html"), self.read(path, "toc.ncx")
            self.assertLess(page.index("Chapter 1: One</h2>"), page.index('<p id="s">'))
            self.assertLess(ncx.index("Chapter 1: One"), ncx.index("Chapter 2: Two"))
            booktools.ET.fromstring(page)

    def test_a_clean_book_is_left_alone(self):
        entry = ('<navPoint id="a" playOrder="0"><navLabel><text>Chapter 1: One</text></navLabel>'
                 '<content src="a.html"/></navPoint>')
        with tempfile.TemporaryDirectory() as folder:
            path = self.book(folder, '<p id="x"><b>Chapter 1: One</b></p>', entry)
            self.assertIsNone(booktools.fix_first_chapter(path))


@unittest.skipUnless(shutil.which("pdftoppm") and booktools.importlib.util.find_spec("PIL"), "needs pdftoppm, Pillow")
class PageCover(unittest.TestCase):
    def test_first_page_is_rendered(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as folder:
            pdf = os.path.join(folder, "v.pdf")
            Image.new("RGB", (600, 900), "red").save(pdf)
            with Image.open(booktools.pdf_page_cover(pdf, folder)) as cover:
                self.assertEqual(cover.height, 1600)



class CalibreOptions(unittest.TestCase):
    def command(self, *argv):
        """The Calibre command pdf2epub builds, with Calibre itself replaced."""
        seen = []

        def fake(command, log_path, timeout):
            seen.append(command)
            with zipfile.ZipFile(command[2], "w") as zf:
                zf.writestr("mimetype", "application/epub+zip")

        with tempfile.TemporaryDirectory() as folder:
            pdf = os.path.join(folder, "b.pdf")
            open(pdf, "wb").close()
            with mock.patch.object(booktools, "run_tool", fake), \
                    mock.patch.object(booktools, "find_ebook_convert", return_value="ebook-convert"), \
                    mock.patch.object(booktools, "calibre_problem", return_value=None), \
                    mock.patch.object(booktools, "pdf_page_cover", return_value="page.jpg"):
                code, _, err = run("pdf2epub", pdf, "--no-config", *argv)
        self.assertEqual(code, 0, err)
        return seen[0]

    def test_options_reach_calibre(self):
        command = self.command("--epub-version", "3", "--", "--base-font-size", "12")
        self.assertEqual(command[command.index("--epub-version") + 1], "3")
        self.assertEqual(command[-2:], ["--base-font-size", "12"])
        self.assertIn("page.jpg", command)

    def test_own_cover_wins(self):
        self.assertNotIn("page.jpg", self.command("--", "--cover", "mine.jpg"))

    def test_the_calibre_epub3_crash_is_explained(self):
        log = "in upgrade_to_epub3\nTypeError: sequence item 1: expected str instance, bytes found"
        self.assertIn("Update it", booktools.convert_reason("exit code 1", log))

    def test_nothing_extra_by_default(self):
        self.assertNotIn("--epub-version", self.command())


if __name__ == "__main__":
    unittest.main()
