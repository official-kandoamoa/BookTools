"""File names that only some systems can store: inside books, inside PDFs, and the names the tools make."""
import os
import subprocess
import sys
import tempfile
import unicodedata
import unittest
import zipfile
from urllib.parse import quote

import booktools

try:
    import cover_fixtures as fx
except ImportError:                      # Pillow is missing
    fx = None

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))      # the main folder
SCRIPT = os.path.join(HERE, "booktools.py")


def run(*args):
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=120)


class EngineTest(unittest.TestCase):
    def test_names_are_made_portable(self):
        self.assertEqual(booktools.portable_path("Text/CON.xhtml"), "Text/_CON.xhtml")
        self.assertEqual(booktools.portable_path("a/nul.tar.gz"), "a/_nul.tar.gz")
        self.assertEqual(booktools.portable_path('Images/pic?.jpg'), "Images/pic_.jpg")
        self.assertEqual(booktools.portable_path('x/a:b"c|d*e<f>.png'), "x/a_b_c_d_e_f_.png")
        self.assertEqual(booktools.portable_path("Images/dotted.jpg."), "Images/dotted.jpg")
        self.assertEqual(booktools.portable_path("Images/spaced .jpg "), "Images/spaced .jpg")
        self.assertEqual(booktools.portable_path("a/ima\x01ge.jpg"), "a/ima_ge.jpg")
        self.assertEqual(booktools.portable_path("a/b\u202ec.txt"), "a/b_c.txt")
        self.assertEqual(booktools.portable_path("ok/fine-name_1.xhtml"), "ok/fine-name_1.xhtml")

    def test_long_names_are_cut_by_bytes_and_keep_their_extension(self):
        name = booktools.portable_part("\u4e2d" * 200 + ".xhtml")
        self.assertLessEqual(len(name.encode("utf-8")), booktools.MAX_PART_BYTES)
        self.assertTrue(name.endswith(".xhtml"))

    def test_names_that_would_become_one_file_get_a_number(self):
        plan = booktools.plan_portable_names(["T/Chapter.xhtml", "T/chapter.xhtml", "T/CHAPTER.xhtml", "T/ok.css"])
        self.assertEqual(sorted(plan.values()), ["T/CHAPTER-3.xhtml", "T/chapter-2.xhtml"])
        accent = booktools.plan_portable_names(["caf\u00e9.xhtml", unicodedata.normalize("NFD", "caf\u00e9.xhtml")])
        self.assertEqual(len(accent), 1)
        self.assertEqual(booktools.plan_portable_names([unicodedata.normalize("NFD", "caf\u00e9.xhtml")]), {})

    def test_names_that_climb_out_are_recognised(self):
        for bad in ("../a", "/a", "C:/a", "a/../b", "OEBPS\\..\\x", "a\x00b"):
            self.assertTrue(booktools.unsafe_member_name(bad), bad)
        for fine in ("OEBPS/a.xhtml", "a/b..c.txt", "a/.hidden"):
            self.assertFalse(booktools.unsafe_member_name(fine), fine)

    def test_links_follow_a_renamed_file(self):
        mapping = {"OEBPS/ch1.xhtml": "OEBPS/ch1.xhtml", "OEBPS/Text/CON.xhtml": "OEBPS/Text/_CON.xhtml",
                   "OEBPS/Images/pic?.jpg": "OEBPS/Images/pic_.jpg"}
        page = ('<a href="Text/CON.xhtml#x">a</a><img src="Images/pic%3F.jpg" srcset="Images/pic%3F.jpg 1x, '
                'Images/pic%3F.jpg 2x"/><style>b{background:url(Images/pic%3F.jpg)}</style>'
                '<a href="http://example.com/Text/CON.xhtml">outside</a><a href="#top">same page</a>')
        out = booktools.relink_text(page, "OEBPS/ch1.xhtml", "OEBPS/ch1.xhtml", mapping)
        self.assertIn('href="Text/_CON.xhtml#x"', out)
        self.assertIn('src="Images/pic_.jpg"', out)
        self.assertIn("Images/pic_.jpg 1x, Images/pic_.jpg 2x", out)
        self.assertIn("url(Images/pic_.jpg)", out)
        self.assertIn("http://example.com/Text/CON.xhtml", out)       # a web address is not a file of the book
        self.assertIn('href="#top"', out)

    def test_generated_file_names_are_safe(self):
        self.assertEqual(booktools.sanitize("CON"), "_CON")
        self.assertEqual(booktools.sanitize("a/b\\c:d*e?f"), "abc -def")
        self.assertEqual(booktools.sanitize("evil\u202e.epub"), "evil.epub")      # no right-to-left override
        cjk = booktools.sanitize("\u4e2d\u6587" * 90)
        self.assertLessEqual(len((cjk + ".epub").encode("utf-8")), 255)
        self.assertLessEqual(len((booktools.sanitize("\U0001F600" * 100) + ".epub (99)").encode("utf-8")), 255)


NASTY = {
    "Text/CON.xhtml": "page", "Styles/aux.css": "css", 'Images/pic?.jpg': "jpg", "Images/a:b.jpg": "jpg",
    "Images/dotted.jpg.": "jpg", "Text/Chapter.xhtml": "page", "Text/chapter.xhtml": "page",
    "Images/ima\x01ge.jpg": "jpg",
}


@unittest.skipIf(fx is None, "Pillow is not installed")
class NastyBookTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dir = cls._tmp.name
        cls.book = os.path.join(cls.dir, "nasty.epub")
        jpg = fx.picture("red", "JPEG", size=(30, 45))
        items, spine, files = [], [], {}
        for number, (name, kind) in enumerate(NASTY.items(), 1):
            iid = f"i{number}"
            if kind == "page":
                files[name] = fx.page(f'<p>{name}</p><img src="../Images/pic%3F.jpg" alt=""/>'
                                      f'<a href="../Text/CON.xhtml">con</a><a href="../../OEBPS/Text/chapter.xhtml">up</a>')
                items.append((iid, name, "application/xhtml+xml"))
                spine.append(iid)
            elif kind == "css":
                files[name] = "body{background:url(../Images/pic%3F.jpg)}"
                items.append((iid, name, "text/css"))
            else:
                files[name] = jpg
                items.append((iid, name, "image/jpeg"))
        manifest = "".join(f'<item id="{i}" href="{quote(h)}" media-type="{m}"/>' for i, h, m in items)
        opf = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="i">'
               '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Nasty</dc:title><dc:creator>A</dc:creator>'
               '<dc:identifier id="i">x</dc:identifier><dc:language>en</dc:language></metadata>'
               f'<manifest>{manifest}</manifest><spine>{"".join(f"<itemref idref={chr(34)}{i}{chr(34)}/>" for i in spine)}</spine></package>')
        with zipfile.ZipFile(cls.book, "w") as z:
            z.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
            z.writestr("META-INF/container.xml", fx.CONTAINER)
            z.writestr("OEBPS/content.opf", opf)
            for name, data in files.items():
                z.writestr("OEBPS/" + name, data)
            for evil in ("../evil.txt", "/abs.txt", "OEBPS/../../up.txt", "C:/drive.txt"):
                z.writestr(evil, "x")
        cls.partner = os.path.join(cls.dir, "partner.epub")
        fx.simple_epub(cls.partner, "Partner", {"ch1.xhtml": fx.page("<p>x</p>")}, [("c1", "ch1.xhtml")])

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def members(self, path):
        with zipfile.ZipFile(path) as zf:
            return zf.namelist()

    def awkward(self, path):
        names = [n for n in self.members(path) if not n.endswith("/")]
        return [n for n in names if booktools.unsafe_member_name(n)] + list(booktools.plan_portable_names(names))

    def test_validate_reports_both_kinds(self):
        text = run("validate", self.book).stdout
        self.assertIn("Unsafe file name in archive: ../evil.txt", text)
        self.assertIn("cannot be stored on every system", text)

    def test_merge_gives_every_file_a_portable_name_and_keeps_the_links(self):
        out = os.path.join(self.dir, "merged.epub")
        result = run("merge", self.book, self.partner, "-o", out, "-y")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("file name(s) that some systems cannot store", result.stderr)
        self.assertEqual(self.awkward(out), [])
        checked = run("check-links", out)
        self.assertIn("everything is fine", checked.stdout, checked.stdout)

    def test_clean_names_fixes_a_single_book(self):
        out = os.path.join(self.dir, "clean.epub")
        result = run("metadata", self.book, "--clean-names", "-o", out, "-y")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("cannot store were renamed", result.stdout)
        self.assertIn("not copied", result.stdout)
        self.assertEqual(self.awkward(out), [])
        checked = run("check-links", out)
        self.assertIn("everything is fine", checked.stdout, checked.stdout)
        with zipfile.ZipFile(out) as zf:
            self.assertEqual(zf.namelist()[0], "mimetype")
            self.assertIn("OEBPS/Text/_CON.xhtml", zf.namelist())
            self.assertIn("../Images/pic_.jpg", zf.read("OEBPS/Text/_CON.xhtml").decode())

    def test_clean_names_does_nothing_to_a_tidy_book(self):
        result = run("metadata", self.partner, "--clean-names", "--dry-run")
        self.assertIn("already portable", result.stdout)

    def test_a_dry_run_changes_nothing(self):
        before = os.path.getsize(self.book)
        result = run("metadata", self.book, "--clean-names", "--dry-run")
        self.assertIn("file names:", result.stdout)
        self.assertEqual(os.path.getsize(self.book), before)

    def test_ordinary_edits_and_compress_never_copy_path_climbing_entries(self):
        for tag, args in (("meta", ("metadata", self.book, "--title", "T")),
                          ("small", ("compress", self.book, "--level", "safe"))):
            out = os.path.join(self.dir, tag + ".epub")
            result = run(*args, "-o", out, "-y")
            self.assertEqual(result.returncode, 0, tag + result.stdout + result.stderr)
            self.assertEqual([n for n in self.members(out) if booktools.unsafe_member_name(n)], [], tag)


class PdfAttachmentTest(unittest.TestCase):
    def test_validate_names_unsafe_attachments(self):
        try:
            import pikepdf
            import pypdf
        except ImportError:
            self.skipTest("pikepdf and pypdf are needed")
        if not hasattr(pikepdf.Pdf, "attachments"):
            self.skipTest("this pikepdf cannot list attachments")
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "att.pdf")
            writer = pypdf.PdfWriter()
            writer.add_blank_page(200, 300)
            writer.add_attachment("../../evil.exe", b"MZ")
            writer.add_attachment("CON.txt", b"x")
            writer.add_attachment("fine.txt", b"y")
            with open(path, "wb") as fh:
                writer.write(fh)
            text = run("validate", path).stdout
            self.assertIn("climbs out of the folder", text)
            self.assertIn("cannot be stored on every system", text)


class RenameLongTitleTest(unittest.TestCase):
    @unittest.skipIf(fx is None, "Pillow is not installed")
    def test_a_long_chinese_title_still_renames(self):
        with tempfile.TemporaryDirectory() as folder:
            book = os.path.join(folder, "b.epub")
            title = "\u4e2d\u6587" * 90
            fx.simple_epub(book, title, {"ch1.xhtml": fx.page("<p>x</p>")}, [("c1", "ch1.xhtml")])
            result = run("rename-epubs", folder, "-y")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            names = os.listdir(folder)
            self.assertEqual(len(names), 1)
            self.assertNotEqual(names[0], "b.epub")
            self.assertLessEqual(len(names[0].encode("utf-8")), 255)


if __name__ == "__main__":
    unittest.main()
