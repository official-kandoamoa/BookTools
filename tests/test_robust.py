"""Plain messages instead of crashes, install advice and the package check.

    python -m unittest tests.test_robust
"""
import contextlib
import io
import os
import tempfile
import unittest
import zipfile
from unittest import mock

import booktools


class DependencyError(Exception):
    """Stands in for pypdf's own error of the same name."""


@contextlib.contextmanager
def _nothing():
    yield


class CompressAll(unittest.TestCase):
    """compress --all: every sub-folder, originals replaced only after a yes."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = temp.name
        self.books = [self.book("a.epub"), self.book("x", "y", "b.epub")]
        self.hidden = self.book(".trash", "c.epub")
        self.copy = self.book("x", "old.small (2).epub")
        self.sizes = {path: os.path.getsize(path) for path in self.books + [self.hidden, self.copy]}

    def book(self, *parts):
        path = os.path.join(self.root, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with zipfile.ZipFile(path, "w") as out:             # stored, so there is something to squeeze
            out.writestr("mimetype", "application/epub+zip")
            out.writestr("text.txt", "word " * 5000)
        return path

    def run_compress(self, *argv, answer=None):
        out = io.StringIO()
        typed = mock.patch("builtins.input", return_value=answer)
        keyboard = mock.patch("sys.stdin", mock.Mock(isatty=lambda: True)) if answer is not None else _nothing()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), typed, keyboard:
            try:
                code = booktools.main(["compress", self.root, *argv])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue()

    def changed(self):
        return [path for path, size in self.sizes.items() if os.path.getsize(path) != size]

    def leftovers(self):
        return [name for _folder, folders, files in os.walk(self.root)
                for name in folders + files if name.startswith(".compress") or name.endswith(".part")]

    def test_yes_replaces_every_book_and_nothing_else(self):
        code, text = self.run_compress("--all", "--no-config", answer="y")
        self.assertEqual(code, 0, text)
        self.assertEqual(sorted(self.changed()), sorted(self.books), text)
        for path in self.books:
            with zipfile.ZipFile(path) as book:
                self.assertIsNone(book.testzip())
        self.assertEqual(self.leftovers(), [])

    @unittest.skipIf(os.name == "nt", "links need extra rights on Windows")
    def test_links_to_files_elsewhere_are_not_replaced(self):
        with tempfile.TemporaryDirectory() as elsewhere:
            target = os.path.join(elsewhere, "far.epub")
            os.replace(self.book("far.epub"), target)
            os.symlink(target, os.path.join(self.root, "link.epub"))
            size = os.path.getsize(target)
            self.run_compress("--all", "-y", "--no-config")
            self.assertEqual(os.path.getsize(target), size)

    def test_no_enter_and_dry_run_change_nothing(self):
        for argv, answer in ((["--all"], "n"), (["--all"], ""), (["--all", "-n"], None),
                             (["--all", "--dry-run"], None)):
            self.run_compress(*argv, "--no-config", answer=answer)
            self.assertEqual(self.changed(), [], argv)

    def test_without_a_terminal_it_refuses(self):
        with mock.patch("sys.stdin", io.StringIO()):
            code, text = self.run_compress("--all", "--no-config")
        self.assertEqual(code, 2, text)
        self.assertEqual(self.changed(), [])

    def test_settings_file_cannot_approve_it(self):
        ini = os.path.join(self.root, "s.ini")
        with open(ini, "w") as handle:
            handle.write("[general]\nanswer = yes\n")
        self.run_compress("--all", "--config", ini, answer="n")
        self.assertEqual(self.changed(), [])

    def test_output_folder_is_refused(self):
        code, _text = self.run_compress("--all", "-y", "-o", "elsewhere", "--no-config")
        self.assertEqual(code, 2)
        self.assertEqual(self.changed(), [])

    def test_recursive_alone_keeps_originals(self):
        code, text = self.run_compress("-r", "--no-config")
        self.assertEqual(code, 0, text)
        self.assertEqual(self.changed(), [])
        self.assertTrue(os.path.exists(os.path.join(self.root, "x", "y", "b.small.epub")))


class RestrictedPdf(unittest.TestCase):
    """Opens without a password, but copying and editing are forbidden."""

    def test_compress_keeps_the_restrictions(self):
        try:
            import pikepdf
        except ImportError:
            self.skipTest("needs pikepdf")
        for revision in (3, 6):
            with tempfile.TemporaryDirectory() as temp:
                source, small = os.path.join(temp, "a.pdf"), os.path.join(temp, "b.pdf")
                with pikepdf.new() as pdf:
                    pdf.add_blank_page()
                    pdf.pages[0].Contents = pdf.make_stream(b"0 0 m 10 10 l S\n" * 4000)
                    pdf.save(source, compress_streams=False, encryption=pikepdf.Encryption(
                        owner="owner", user="", R=revision, aes=revision >= 4, metadata=revision >= 4,
                        allow=pikepdf.Permissions(extract=False, modify_other=False)))
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    code = booktools.main(["compress", source, "-o", small, "--no-config"])
                self.assertEqual(code, 0, out.getvalue())
                with pikepdf.open(small) as result:
                    self.assertTrue(result.is_encrypted)
                    self.assertFalse(result.allow.extract)
                    self.assertFalse(result.allow.modify_other)


class UnusualMetadata(unittest.TestCase):
    """A details block that pikepdf cannot read must be carried over untouched, not emptied."""

    def test_compress_and_unlock_keep_it(self):
        try:
            import pikepdf
        except ImportError:
            self.skipTest("needs pikepdf")
        block = b'<?xml version="1.0"?><custom>KEEP ME</custom>'
        with tempfile.TemporaryDirectory() as temp:
            source, locked = os.path.join(temp, "a.pdf"), os.path.join(temp, "r.pdf")
            small, unlocked = os.path.join(temp, "b.pdf"), os.path.join(temp, "out")
            with pikepdf.new() as pdf:
                pdf.add_blank_page()
                pdf.pages[0].Contents = pdf.make_stream(b"0 0 m 10 10 l S\n" * 4000)
                pdf.Root.Metadata = pdf.make_stream(block)
                pdf.save(source, compress_streams=False, fix_metadata_version=False)
                pdf.save(locked, fix_metadata_version=False,
                         encryption=pikepdf.Encryption(owner="owner", user=""))
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                self.assertEqual(booktools.main(["compress", source, "-o", small, "--no-config"]), 0)
                self.assertEqual(booktools.main(["unlock-pdfs", locked, "-o", unlocked, "--no-config", "-y"]), 0)
            results = [small] + [os.path.join(unlocked, name) for name in os.listdir(unlocked)]
            self.assertEqual(len(results), 2, out.getvalue())
            for path in results:
                with pikepdf.open(path) as pdf:
                    self.assertEqual(pdf.Root.Metadata.read_bytes(), block, path)


class UnlockAll(unittest.TestCase):
    """unlock-pdfs --all: every sub-folder, locked originals replaced only after a yes."""

    def setUp(self):
        try:
            import pikepdf
        except ImportError:
            self.skipTest("needs pikepdf")
        self.pikepdf = pikepdf
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = temp.name
        self.restricted = self.pdf("x/y/restricted.pdf", user="")
        self.secret = self.pdf("secret.pdf", user="pw")
        self.plain = self.pdf("plain.pdf")
        self.hidden = self.pdf(".trash/old.pdf", user="")

    def pdf(self, name, user=None):
        path = os.path.join(self.root, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        options = {}
        if user is not None:
            options["encryption"] = self.pikepdf.Encryption(owner="owner", user=user)
        with self.pikepdf.new() as pdf:
            pdf.add_blank_page()
            pdf.save(path, **options)
        return path

    def locked(self, path):
        try:
            with self.pikepdf.open(path) as pdf:
                return pdf.is_encrypted
        except self.pikepdf.PasswordError:
            return True

    def run_unlock(self, *argv, answer=None):
        out = io.StringIO()
        typed = mock.patch("builtins.input", return_value=answer)
        keyboard = mock.patch("sys.stdin", mock.Mock(isatty=lambda: True) if answer is not None else io.StringIO())
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), typed, keyboard:
            try:
                code = booktools.main(["unlock-pdfs", self.root, "--no-prompt", *argv])
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue()

    def test_yes_replaces_the_locked_ones_only(self):
        plain = os.path.getmtime(self.plain)
        code, text = self.run_unlock("--all", "--no-config", "-p", "pw", answer="y")
        self.assertEqual(code, 0, text)
        self.assertFalse(self.locked(self.restricted))
        self.assertFalse(self.locked(self.secret))
        self.assertTrue(self.locked(self.hidden))
        self.assertEqual(os.path.getmtime(self.plain), plain)
        self.assertNotIn("plain.pdf", text)
        self.assertFalse(os.path.exists(os.path.join(self.root, "unlocked_pdfs")))

    def test_a_file_without_its_password_is_left_locked(self):
        code, text = self.run_unlock("--all", "--no-config", "-y")
        self.assertEqual(code, 1, text)
        self.assertTrue(self.locked(self.secret))
        self.assertFalse(self.locked(self.restricted))

    def test_no_dry_run_and_no_terminal_change_nothing(self):
        for argv, answer, expected in ((["--all"], "n", 1), (["--all"], "", 1), (["--all", "--dry-run"], None, 0),
                                       (["--all"], None, 2), (["--all", "-y", "-o", "z"], None, 2)):
            code, text = self.run_unlock(*argv, "--no-config", "-p", "pw", answer=answer)
            if "--dry-run" not in argv:
                self.assertEqual(code, expected, (argv, text))
            self.assertTrue(self.locked(self.restricted) and self.locked(self.secret), argv)

    def test_settings_file_cannot_approve_it(self):
        ini = os.path.join(self.root, "s.ini")
        with open(ini, "w") as handle:
            handle.write("[general]\nanswer = yes\n")
        self.run_unlock("--all", "--config", ini, answer="n")
        self.assertTrue(self.locked(self.restricted))


class BlankPictures(unittest.TestCase):
    """The tiny gray squares a PDF conversion leaves behind, shown by readers as dots."""

    def setUp(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("needs Pillow")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = os.path.join(temp.name, "a.epub")

        def png(size, colour):
            out = io.BytesIO()
            Image.new("RGB", size, colour).save(out, "PNG")
            return out.getvalue()
        noisy = Image.new("L", (16, 16))
        noisy.putdata(list(range(256)))
        detail = io.BytesIO()
        noisy.save(detail, "PNG")
        names = ["dot.png", "big.png", "glyph.png", "cover.png"]
        manifest = "".join(f'<item id="{n[:-4]}" href="img/{n}" media-type="image/png"/>' for n in names)
        page = ('<html><body><p class="c"><a id="p1"></a><img src="../img/dot.png" alt=""/></p>'
                '<p><img src="../img/dot.png"/></p><p>Text <img src="../img/glyph.png"/> here</p>'
                '<p><img src="../img/big.png"/></p><img src="../img/cover.png"/></body></html>')
        with zipfile.ZipFile(self.path, "w") as book:
            book.writestr("mimetype", "application/epub+zip")
            book.writestr("content.opf", '<package><metadata><meta name="cover" content="cover"/></metadata>'
                                         f"<manifest>{manifest}</manifest></package>")
            book.writestr("text/1.xhtml", page)
            book.writestr("img/dot.png", png((4, 4), (190, 190, 190)))
            book.writestr("img/big.png", png((300, 300), (190, 190, 190)))
            book.writestr("img/glyph.png", detail.getvalue())
            book.writestr("img/cover.png", png((8, 8), (0, 0, 0)))

    def test_only_the_tiny_flat_ones_go(self):
        self.assertEqual(booktools.remove_blank_pictures(self.path), 1)
        with zipfile.ZipFile(self.path) as book:
            self.assertEqual(book.namelist()[0], "mimetype")
            self.assertNotIn("img/dot.png", book.namelist())
            for kept in ("img/big.png", "img/glyph.png", "img/cover.png"):
                self.assertIn(kept, book.namelist())
            page, opf = book.read("text/1.xhtml").decode(), book.read("content.opf").decode()
        self.assertNotIn("dot.png", page + opf)
        self.assertIn('<a id="p1"></a>', page)                  # the contents page may point here
        self.assertNotIn("<p></p>", page)
        self.assertEqual(booktools.remove_blank_pictures(self.path), 0)

    def test_compress_cleans_an_existing_book(self):
        out = io.StringIO()
        small = self.path + ".out.epub"
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = booktools.main(["compress", self.path, "--level", "safe", "--remove-blank-pictures",
                                   "-o", small, "--no-config"])
        self.assertEqual(code, 0, out.getvalue())
        with zipfile.ZipFile(small) as book:
            self.assertNotIn("img/dot.png", book.namelist())


class CombinedCover(unittest.TestCase):
    """merge --cover all: every book's cover side by side."""

    def setUp(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("needs Pillow")
        self.Image = Image
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = temp.name

    def book(self, name, colour=None):
        path = os.path.join(self.dir, name)
        cover = '<item id="c" href="c.png" media-type="image/png" properties="cover-image"/>' if colour else ""
        with zipfile.ZipFile(path, "w") as out:
            out.writestr("mimetype", "application/epub+zip")
            out.writestr("META-INF/container.xml",
                         '<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                         '<rootfile full-path="p.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
            out.writestr("p.opf", '<package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
                         f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>{name}</dc:title></metadata>'
                         f'<manifest><item id="t" href="t.xhtml" media-type="application/xhtml+xml"/>{cover}</manifest>'
                         '<spine><itemref idref="t"/></spine></package>')
            out.writestr("t.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><head><title>t</title></head>'
                                    '<body><p>text</p></body></html>')
            if colour:
                picture = io.BytesIO()
                self.Image.new("RGB", (100, 150), colour).save(picture, "PNG")
                out.writestr("c.png", picture.getvalue())
        return path

    def merge(self, books, *options):
        output, out = os.path.join(self.dir, "m.epub"), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = booktools.main(["merge", *books, "-o", output, "--force", "--no-config", *options])
        self.assertEqual(code, 0, out.getvalue())
        return zipfile.ZipFile(output), out.getvalue()

    def test_all_covers_side_by_side(self):
        books = [self.book("1.epub", "red"), self.book("2.epub"), self.book("3.epub", "blue")]
        with self.merge(books, "--cover", "all")[0] as merged:
            sheet = self.Image.open(io.BytesIO(merged.read("OEBPS/__merge_cover_all.jpg"))).convert("RGB")
            opf = merged.read("OEBPS/content.opf").decode()
        self.assertGreater(sheet.width, sheet.height)
        left, right = sheet.getpixel((sheet.width // 4, sheet.height // 2)), \
            sheet.getpixel((sheet.width * 3 // 4, sheet.height // 2))
        self.assertTrue(left[0] > 200 > left[2] and right[2] > 200 > right[0], (left, right))
        self.assertIn('name="cover" content="merge-cover-all"', opf)
        self.assertEqual(opf.count('properties="cover-image"'), 1)
        self.assertLess(opf.index('idref="merge-cover-all-page"'), opf.index("idref=", opf.index("<spine") + 80))

    def test_one_cover_is_not_a_collage(self):
        merged, text = self.merge([self.book("1.epub", "red"), self.book("2.epub")], "--cover", "all")
        with merged:
            self.assertNotIn("OEBPS/__merge_cover_all.jpg", merged.namelist())
        self.assertIn("fewer than two", text)

    def test_many_covers_stay_within_limits(self):
        pictures = [self.Image.new("RGB", (100, 150), "red")] * 100
        for columns in (0, 100, 1):
            sheet = self.Image.open(io.BytesIO(booktools.make_collage(pictures, columns)))
            self.assertLessEqual(max(sheet.size), 4100, (columns, sheet.size))


class CryptographyMissing(unittest.TestCase):
    def run_main(self, error):
        def command(_argv):
            raise error
        out = io.StringIO()
        with mock.patch.dict(booktools.COMMANDS, {"validate": (command, "")}), contextlib.redirect_stderr(out):
            return booktools.main(["validate"]), out.getvalue()

    def test_message_instead_of_traceback(self):
        code, text = self.run_main(DependencyError("cryptography>=3.1 is required for AES algorithm"))
        self.assertEqual(code, 1)
        self.assertIn("AES", text)
        self.assertIn("cryptography", text)

    def test_other_errors_are_not_hidden(self):
        for error in (DependencyError("something else"), ValueError("cryptography")):
            with self.assertRaises(type(error)):
                self.run_main(error)


    def test_a_folder_run_carries_on_past_the_locked_file(self):
        seen = []

        def one(path, *_rest):
            seen.append(path)
            if path == "locked.pdf":
                raise DependencyError("cryptography>=3.1 is required for AES algorithm")
            return False
        targets = [("locked.pdf", "pdf"), ("open.pdf", "pdf")]
        out = io.StringIO()
        with mock.patch.object(booktools, "metadata_one", one), \
                mock.patch.object(booktools, "_compress_targets", return_value=targets), \
                contextlib.redirect_stderr(out):
            self.assertEqual(booktools.main(["metadata", ".", "--no-config"]), 1)
        self.assertEqual(seen, ["locked.pdf", "open.pdf"])
        self.assertIn("locked.pdf", out.getvalue())


class InstallAdvice(unittest.TestCase):
    def setUp(self):                    # the answers below are for a computer, even if the tests run in Termux
        patch = mock.patch.dict(os.environ, {"PREFIX": ""})
        patch.start()
        self.addCleanup(patch.stop)

    def test_termux_uses_its_own_packages(self):
        os.environ["PREFIX"] = "/data/data/com.termux/files/usr"
        self.assertEqual(booktools.pip_command("cryptography"), "pkg install python-cryptography")
        self.assertEqual(booktools.pip_command("Pillow"), "pkg install python-pillow")
        self.assertEqual(booktools.pip_command("pypdf"), "python -m pip install pypdf")
        both = booktools.pip_command("pikepdf", "pypdf")
        self.assertTrue(both.startswith("pkg install python-cryptography python-pillow python-lxml qpdf clang"), both)
        self.assertTrue(both.endswith("python -m pip install pikepdf && python -m pip install pypdf"), both)
        self.assertEqual(booktools.install_hint("ffmpeg"), "run: pkg install ffmpeg")

    def test_uv_environment_without_pip(self):
        with mock.patch("importlib.util.find_spec", return_value=None), \
                mock.patch("shutil.which", return_value="/usr/bin/uv"):
            self.assertIn("uv pip install --python", booktools.pip_command("pypdf"))

    def test_ordinary_python(self):
        with mock.patch("importlib.util.find_spec", return_value=object()):
            self.assertTrue(booktools.pip_command("pikepdf", "pypdf").startswith("pip install pikepdf pypdf"))


class PackageState(unittest.TestCase):
    def state(self, error):
        with mock.patch("importlib.import_module", side_effect=error):
            return booktools.package_state("PIL.Image", "Pillow")

    def test_ok_missing_and_broken(self):
        self.assertEqual(self.state(None), "ok")
        self.assertTrue(self.state(ModuleNotFoundError("no", name="PIL")).startswith("missing"))
        for error in (ImportError("libjpeg.so is gone"), OSError("bad library"),
                      ModuleNotFoundError("No module named '_x'", name="_x")):
            self.assertTrue(self.state(error).startswith("broken"), error)


class ConvertReason(unittest.TestCase):
    def test_known_problems_get_plain_words(self):
        for details, word in (("Command Line Error: Incorrect password", "password"),
                              ("x is not a valid EPUB file (could not find opf)", "EPUB"),
                              ("Syntax Error: Couldn't read xref table", "--fix")):
            text = booktools.convert_reason("exited with code 1", details)
            self.assertIn(word, text)
            self.assertIn("exited with code 1", text)

    def test_unknown_problem_is_unchanged(self):
        self.assertEqual(booktools.convert_reason("why", "something"), "why")


if __name__ == "__main__":
    unittest.main()
