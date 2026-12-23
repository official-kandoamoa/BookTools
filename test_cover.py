"""How the cover of an EPUB is found, and that merge, metadata and serve all agree on it."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile

import booktools

try:
    import cover_fixtures as fx
except ImportError:                      # Pillow is missing
    fx = None

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "booktools.py")


def run(*args):
    return subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=120)


@unittest.skipIf(fx is None, "Pillow is not installed")
class CoverTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.dir = cls._tmp.name
        fx.build(os.path.join(cls.dir, "src"))
        fx.make(os.path.join(cls.dir, "partner.epub"), title="Partner", version="2.0", meta_cover="img0",
                images={"images/cover.jpg": ("green", "JPEG")}, guide="cover.xhtml")
        with open(os.path.join(cls.dir, "new.jpg"), "wb") as fh:
            fh.write(fx.picture("green", "JPEG", seed=99))

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def src(self, name):
        return os.path.join(self.dir, "src", name + ".epub")

    def out(self, name):
        return os.path.join(self.dir, name)

    def color(self, path, member):
        with zipfile.ZipFile(path) as zf:
            return fx.dominant(zf.read(member))

    def cover_colors(self, name):
        """The colour of the cover as merge, metadata and serve each see it."""
        path = self.src(name)
        with contextlib.redirect_stderr(io.StringIO()):
            book = booktools.Book(path, 1)
            served = booktools.ServedBook(booktools.ZipSource(path))
        cid = book.cover_id()
        merge = self.color(path, book.items[cid].path) if cid else None
        with zipfile.ZipFile(path) as zf:
            opf, _raw, root = booktools.epub_package(zf)
            _choice, item = booktools.package_cover(root, opf, zf)
        meta = self.color(path, "OEBPS/" + item.get("href")) if item is not None else None
        serve = self.color(path, served.cover) if served.cover else None
        return merge, meta, serve

    def test_all_three_tools_agree_and_find_the_real_cover(self):
        for name in fx.VARIANTS:
            if name == "08_dangling_meta":
                continue
            with self.subTest(name):
                self.assertEqual(self.cover_colors(name), ("red", "red", "red"))

    def test_a_pointer_to_a_missing_file_is_not_a_cover(self):
        self.assertEqual(self.cover_colors("08_dangling_meta"), (None, None, None))

    def merged(self, name):
        out = self.out(name + "-merged.epub")
        result = run("merge", self.src(name), os.path.join(self.dir, "partner.epub"), "-o", out, "-y")
        self.assertEqual(result.returncode, 0, result.stderr)
        return out, result.stderr

    def test_merge_keeps_the_first_books_own_cover(self):
        for name in ("03_html_only", "04_html_only_epub3", "05_meta_is_filename", "06_conflict",
                     "09_guide_to_image", "12_cover_name_only"):
            with self.subTest(name):
                out, _ = self.merged(name)
                res = fx.inspect(out)
                self.assertEqual(res["first pages"][0], "red")
                self.assertNotIn("green", [c for c in (res["meta(epub2)"] or [])])
                self.assertEqual(res["problems"], [])

    def test_merge_says_so_when_it_has_to_guess_or_pointers_disagree(self):
        _, notes = self.merged("06_conflict")
        self.assertIn("more than one cover picture", notes)
        _, notes = self.merged("12_cover_name_only")
        self.assertIn("does not say which picture is its cover", notes)

    def test_merge_does_not_add_a_second_cover_page(self):
        out, _ = self.merged("13_cover_page_not_first")
        res = fx.inspect(out)
        self.assertEqual(res["first pages"].count("red"), 1)

    def test_merge_does_not_mistake_a_similar_picture_name(self):
        out, _ = self.merged("14_similar_names")
        self.assertEqual(fx.inspect(out)["first pages"][0], "red")      # 1.jpg gets a cover page; 11.jpg does not count

    def test_merge_renames_a_cover_whose_type_was_wrong(self):
        out, notes = self.merged("10_wrong_mediatype")
        self.assertIn("renamed", notes)
        self.assertEqual(fx.inspect(out)["problems"], [])

    def test_new_cover_leaves_no_old_picture_or_pointer_behind(self):
        for name in ("01_normal_calibre", "03_html_only", "04_html_only_epub3", "05_meta_is_filename",
                     "06_conflict", "07_two_properties", "09_guide_to_image", "10_wrong_mediatype",
                     "12_cover_name_only", "13_cover_page_not_first"):
            with self.subTest(name):
                out = self.out(name + "-new.epub")
                result = run("metadata", self.src(name), "--cover", os.path.join(self.dir, "new.jpg"), "-o", out, "-y")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                res = fx.inspect(out)
                shown = [res["guide"]] + res["first pages"] + (res["property(epub3)"] or []) + (res["meta(epub2)"] or [])
                self.assertNotIn("red", shown)
                self.assertEqual(len(res["meta(epub2)"] or []), 1)
                self.assertLessEqual(len(res["property(epub3)"] or []), 1)
                self.assertEqual(res["problems"], [])

    def test_compress_never_moves_the_cover_pointers(self):
        for name in ("03_html_only", "06_conflict", "09_guide_to_image"):
            with self.subTest(name):
                out = self.out(name + "-small.epub")
                run("compress", self.src(name), "-o", out, "-y")
                if os.path.exists(out):
                    before, after = fx.inspect(self.src(name)), fx.inspect(out)
                    for key in ("property(epub3)", "meta(epub2)", "guide", "first pages"):
                        self.assertEqual(before[key], after[key])


if __name__ == "__main__":
    unittest.main()
