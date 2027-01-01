"""The PDF's first page becomes the cover, also for books that were converted before."""
import io
import os
import shutil
import struct
import tempfile
import unittest
import zipfile
import zlib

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


@unittest.skipUnless(shutil.which("pdftoppm") and booktools.importlib.util.find_spec("PIL"), "needs pdftoppm, Pillow")
class PageCover(unittest.TestCase):
    def test_first_page_is_rendered(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as folder:
            pdf = os.path.join(folder, "v.pdf")
            Image.new("RGB", (600, 900), "red").save(pdf)
            with Image.open(booktools.pdf_page_cover(pdf, folder)) as cover:
                self.assertEqual(cover.height, 1600)


if __name__ == "__main__":
    unittest.main()
