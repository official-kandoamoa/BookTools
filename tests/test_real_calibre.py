"""End to end with the real Calibre, whatever version is installed. Skipped when there is none.

    python -m unittest tests.test_real_calibre -v

To try another copy of Calibre, set BOOKTOOLS_EBOOK_CONVERT to its ebook-convert."""
import os
import posixpath
import re
import shutil
import tempfile
import unittest
import zipfile
import zlib

import booktools
from tests.test_extras import run

CALIBRE = booktools.find_ebook_convert()


TITLES = ("A Quiet Morning", "The Road North", "Fire", "Old Friends Return", "Home")


def make_pdf(path, titles=TITLES, with_contents=False, numbered=True):
    """A small novel: a picture on page 1, short title and credit lines, then one page per chapter."""
    def text(lines):
        return "".join(f"BT /{font} {size} Tf {x} {y} Td ({line}) Tj ET\n" for font, size, x, y, line in lines).encode()

    contents = [b"q 400 0 0 600 0 0 cm /Im Do Q",
                text([("F1", 11, 130, 450 - n * 30, line) for n, line in enumerate(
                    ("My Great Saga", "Volume 1", "Translated by Someone", "www.example-site.com"))])]
    body = "He walked down the long road and thought about the day that"
    if with_contents:
        listed = ["Prologue"] + [f"Chapter {n}: {title}" if numbered else title for n, title in enumerate(titles, 1)]
        contents.insert(1, text([("F1", 11, 50, 550 - n * 18, line) for n, line in enumerate(listed)]))
    for number, title in enumerate(titles, 1):
        contents.append(text([("F2", 18, 50, 550, f"Chapter {number}: {title}" if numbered else title)]
                             + [("F1", 11, 50, 515 - n * 18, body) for n in range(25)]))
    pixels = zlib.compress(b"\xc8\x14\x14" * (400 * 600))
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>",
               b"<< /Type /XObject /Subtype /Image /Width 400 /Height 600 /ColorSpace /DeviceRGB "
               b"/BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n%s\nendstream" % (len(pixels), pixels)]
    kids = []
    for content in contents:
        page = len(objects) + 1
        kids.append(b"%d 0 R" % page)
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 400 600] /Contents %d 0 R /Resources "
                       b"<< /Font << /F1 3 0 R /F2 4 0 R >> /XObject << /Im 5 0 R >> >> >>" % (page + 1))
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(content), content))
    objects[1] = b"<< /Type /Pages /Count %d /Kids [%s] >>" % (len(kids), b" ".join(kids))
    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body_bytes in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body_bytes)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    with open(path, "wb") as handle:
        handle.write(out)


@unittest.skipUnless(CALIBRE and shutil.which("pdftoppm"), "needs Calibre and pdftoppm")
class RealCalibre(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        cls.pdf = os.path.join(cls.dir, "Vol 1.pdf")
        make_pdf(cls.pdf)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def make(self, command, name, *options):
        target = os.path.join(self.dir, name)
        to = ["-t", "epub"] if command == "convert" else []
        code, out, err = run(command, self.pdf, *to, "-o", target, "--no-config", *options)
        if booktools.EPUB3_CALIBRE_BUG in out + err:
            self.skipTest("this Calibre cannot make EPUB 3 (a known bug in 7.6.0 as packaged)")
        self.assertEqual(code, 0, out + err)
        return target

    def package(self, path):
        with zipfile.ZipFile(path) as zf:
            _name, raw, _root = booktools.epub_package(zf)
        return raw.decode("utf-8", "replace") if isinstance(raw, bytes) else str(raw)

    def pages(self, path):
        with zipfile.ZipFile(path) as zf:
            return "".join(zf.read(n).decode("utf-8", "replace") for n in sorted(zf.namelist())
                           if n.endswith((".html", ".xhtml")) and posixpath.basename(n) != "nav.xhtml")

    def cover_shape(self, path):
        with zipfile.ZipFile(path) as zf:
            opf_name, _raw, root = booktools.epub_package(zf)
            items = {e.get("id"): e for e in root.iter() if booktools.local(e.tag) == "item"}
            ids = [e.get("content") for e in root.iter()
                   if booktools.local(e.tag) == "meta" and e.get("name") == "cover"]
            ids += [i for i, e in items.items() if "cover-image" in (e.get("properties") or "")]
            self.assertTrue(ids, "the book has no cover")
            name = posixpath.join(posixpath.dirname(opf_name), items[ids[0]].get("href"))
            width, height = booktools.picture_dimensions(zf.read(name))
        return round(width / height, 2)

    def assert_chapter_heading_alone(self, path):
        paragraphs = [re.sub(r"<[^>]+>", "", p).strip()
                      for p in re.findall(r"<(?:p|h\d)\b[^>]*>(.*?)</(?:p|h\d)>", self.pages(path), re.S)]
        found = [p for p in paragraphs if "Chapter 1:" in p]
        self.assertTrue(found, "Chapter 1 is missing")
        self.assertTrue(found[0].startswith("Chapter 1:"), found[0][:120])

    def test_convert_uses_page_one_and_tidies_chapter_one(self):
        book = self.make("convert", "c.epub")
        self.assertEqual(self.cover_shape(book), 0.67)      # the 2:3 page, not Calibre's 3:4 drawing
        self.assert_chapter_heading_alone(book)

    def test_pdf2epub_and_pieces(self):
        for name, options in (("w.epub", ()), ("p.epub", ("--pages", "3"))):
            with self.subTest(name):
                book = self.make("pdf2epub", name, *options)
                self.assertEqual(self.cover_shape(book), 0.67)
                self.assert_chapter_heading_alone(book)

    def test_look_alike_headings_can_be_kept(self):
        # Calibre 9 takes headings that differ only in the number for page headers and removes them
        pdf = os.path.join(self.dir, "alike.pdf")
        make_pdf(pdf, titles=[f"The Part {n}" for n in range(1, 6)])
        target = os.path.join(self.dir, "alike.epub")
        code, out, err = run("convert", pdf, "-t", "epub", "-o", target, "--no-config", "--", "--pdf-header-skip", "0")
        if "no such option: --pdf-header-skip" in out + err:
            self.skipTest("this older Calibre does not remove headers by itself, and has no such option")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(len(re.findall(r"Chapter \d:", self.pages(target))), 5)

    def test_a_printed_contents_page_gives_no_false_chapters(self):
        pdf = os.path.join(self.dir, "listed.pdf")
        make_pdf(pdf, with_contents=True)
        target = os.path.join(self.dir, "listed.epub")
        code, out, err = run("convert", pdf, "-t", "epub", "-o", target, "-y", "--no-config")
        self.assertEqual(code, 0, out + err)
        with zipfile.ZipFile(target) as zf:
            labels = re.findall(r"<text>([^<]*)</text>", zf.read("toc.ncx").decode())
            text = "".join(zf.read(n).decode() for n in zf.namelist() if n.endswith("html"))
        # Calibre versions differ in how much they call a heading, so check what must hold for all of them.
        named = [re.findall(r"Chapter (\d+)", label) for label in labels]
        self.assertTrue(all(len(found) <= 1 for found in named), labels)
        numbered = [found[0] for found in named if found]
        self.assertEqual(len(numbered), len(set(numbered)), labels)
        # the real heading stands on its own, directly before the story, and is not the printed list
        self.assertRegex(text, r"Chapter 1: A Quiet Morning(?:</[^>]*>|\s)*</(?:p|h[1-3])>\s*(?:<[^>]*>\s*)*He walked")
        self.assertNotRegex(text, r'id="first-chapter"[^>]*>[^<]*Chapter 2')

    def test_chapters_known_only_by_name_get_headings(self):
        names = ["A Quiet Morning", "The Road North", "Fire", "Old Friends Return", "Home"]
        pdf = os.path.join(self.dir, "named.pdf")
        make_pdf(pdf, names, with_contents=True, numbered=False)
        target = os.path.join(self.dir, "named.epub")
        code, out, err = run("convert", pdf, "-t", "epub", "-o", target, "-y", "--no-config")
        self.assertEqual(code, 0, out + err)
        options = [part for name in names for part in ("--add-heading", name)]
        code, out, err = run("metadata", target, *options, "-y", "--no-config")
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("not found", out + err)
        with zipfile.ZipFile(target) as zf:
            labels = re.findall(r"<text>([^<]*)</text>", zf.read("toc.ncx").decode())
            text = "".join(zf.read(n).decode() for n in sorted(zf.namelist()) if n.endswith("html"))
        self.assertEqual([label for label in labels if label in names], names)
        for name in names:
            self.assertRegex(text, rf'<h[1-3] class="chapter"[^>]*>(?:<[^>]*>)*{name}</h[1-3]>\s*(?:<[^>]*>\s*)*He walked')

    def test_calibre_draws_its_own_cover_when_asked(self):
        self.assertNotEqual(self.cover_shape(self.make("convert", "own.epub", "--calibre-cover")), 0.67)

    def test_repairing_a_book_converted_without_the_page_cover(self):
        book = self.make("convert", "old.epub", "--calibre-cover")
        code, out, err = run("metadata", book, "--cover-first-picture", "--no-config")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.cover_shape(book), 0.67)

    def test_epub_version_three(self):
        book = self.make("convert", "three.epub", "--epub-version", "3")
        self.assertRegex(self.package(book), r'<package[^>]*\sversion="3')
        self.assertEqual(self.cover_shape(book), 0.67)

    def test_options_after_the_dashes_reach_calibre(self):
        target = os.path.join(self.dir, "o.epub")
        code, out, err = run("pdf2epub", self.pdf, "-o", target, "--no-config", "--", "--publisher", "Me Books")
        self.assertEqual(code, 0, out + err)
        self.assertIn("Me Books", self.package(target))


if __name__ == "__main__":
    unittest.main()
