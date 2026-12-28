"""strip-exif, and its part in compress --level strong.

    python -m unittest tests.test_strip
"""
import contextlib
import io
import os
import shutil
import struct
import subprocess
import tempfile
import unittest
import zipfile
import zlib
from unittest import mock

import booktools

try:
    from PIL import Image
except ImportError:
    Image = None


def exif(orientation=None):
    block = Image.Exif()
    block[0x010F] = "SECRETCAM"
    if orientation:
        block[0x0112] = orientation
    return block.tobytes()


def picture(kind, mode="RGB", **options):
    image = Image.new("RGB", (40, 24))
    image.putdata([(x % 256, (x * 7) % 256, 90) for x in range(40 * 24)])
    if mode != "RGB":
        image = image.convert(mode)
    out = io.BytesIO()
    image.save(out, kind, **options)
    return out.getvalue()


def pixels(data):
    return Image.open(io.BytesIO(data)).convert("RGBA").tobytes()


def cli(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out), mock.patch("sys.stdin", io.StringIO()):
        try:
            code = booktools.main([*argv, "--no-config"])
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue()


@unittest.skipIf(Image is None, "needs Pillow")
class StripPicture(unittest.TestCase):
    def check(self, data):
        clean = booktools.strip_picture(data)
        self.assertNotIn(b"SECRET", clean)
        self.assertEqual(pixels(clean), pixels(data))
        self.assertEqual(booktools.strip_picture(clean), clean)         # nothing left to remove
        return Image.open(io.BytesIO(clean))

    def test_jpeg_kinds_keep_their_pixels(self):
        for options in ({}, {"progressive": True}, {"comment": b"SECRET note"}):
            self.check(picture("JPEG", exif=exif(), **options))

    def test_way_up_and_colour_profile_are_kept(self):
        for kind in ("JPEG", "PNG"):
            seen = self.check(picture(kind, exif=exif(6), icc_profile=b"profile"))
            self.assertEqual(seen.getexif().get(0x0112), 6, kind)
            self.assertIsNone(seen.getexif().get(0x010F))
            self.assertEqual(seen.info.get("icc_profile"), b"profile", kind)

    def test_drop_icc(self):
        for kind in ("JPEG", "PNG"):
            clean = booktools.strip_picture(picture(kind, icc_profile=b"profile"), drop_icc=True)
            self.assertIsNone(Image.open(io.BytesIO(clean)).info.get("icc_profile"), kind)

    def test_png_palette_transparency_and_text(self):
        data = picture("PNG", "P", transparency=3, exif=exif())
        body = b"tEXtComment\x00SECRET"
        chunk = struct.pack(">I", len(body) - 4) + body + struct.pack(">I", zlib.crc32(body))
        self.check(data[:33] + chunk + data[33:])

    def test_hidden_data_after_the_end_is_removed(self):
        for kind in ("JPEG", "PNG"):
            self.check(picture(kind) + b"SECRET video stuck on the end")

    def test_damaged_and_unknown_files(self):
        for data in (b"hello", picture("JPEG")[:100], picture("PNG")[:50]):
            with self.assertRaises(booktools.StripError):
                booktools.strip_picture(data)


@unittest.skipIf(Image is None, "needs Pillow")
class StripCommand(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = temp.name
        self.top = self.file("a.jpg", picture("JPEG", exif=exif()))
        self.deep = self.file("sub/b.png", picture("PNG", exif=exif()))

    def file(self, name, data):
        path = os.path.join(self.root, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as handle:
            handle.write(data)
        return path

    def hidden(self, path):
        with open(path, "rb") as handle:
            return b"SECRET" in handle.read()

    def test_copies_by_default_and_no_copy_of_a_copy(self):
        for _ in range(2):
            code, text = cli("strip-exif", self.root, "-r", "-y")
            self.assertEqual(code, 0, text)
        self.assertTrue(self.hidden(self.top))
        self.assertFalse(self.hidden(os.path.join(self.root, "a.clean.jpg")))
        self.assertFalse(os.path.exists(os.path.join(self.root, "a.clean.clean.jpg")))

    def test_without_recursive_sub_folders_are_left(self):
        cli("strip-exif", self.root)
        self.assertFalse(os.path.exists(os.path.join(self.root, "sub", "b.clean.png")))

    def test_overwrite_asks_first(self):
        code, text = cli("strip-exif", self.root, "--overwrite")
        self.assertEqual(code, 2, text)
        cli("strip-exif", self.root, "--overwrite", "-n")
        self.assertTrue(self.hidden(self.top))
        code, text = cli("strip-exif", self.root, "-r", "--overwrite", "-y")
        self.assertEqual(code, 0, text)
        self.assertFalse(self.hidden(self.top) or self.hidden(self.deep))
        self.assertEqual(sorted(os.listdir(self.root)), ["a.jpg", "sub"])

    def test_one_bad_file_does_not_stop_the_rest(self):
        self.file("broken.jpg", b"not a picture")
        code, text = cli("strip-exif", self.root)
        self.assertEqual(code, 1, text)
        self.assertTrue(os.path.exists(os.path.join(self.root, "a.clean.jpg")))

    def test_path_is_required(self):
        self.assertEqual(cli("strip-exif")[0], 2)

    def test_strong_compression_strips_even_when_no_smaller(self):
        data = picture("JPEG", quality=20, exif=exif())
        book = os.path.join(self.root, "b.epub")
        with zipfile.ZipFile(book, "w", zipfile.ZIP_DEFLATED) as out:
            out.writestr("mimetype", "application/epub+zip", compress_type=zipfile.ZIP_STORED)
            out.writestr("p.jpg", data, compresslevel=9)
        for level, expected in (("safe", True), ("strong", False)):
            small = os.path.join(self.root, level + ".epub")
            code, text = cli("compress", book, "--level", level, "-o", small)
            self.assertEqual(code, 0, text)
            with zipfile.ZipFile(small if os.path.exists(small) else book) as result:
                self.assertEqual(b"SECRET" in result.read("p.jpg"), expected, level + text)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_video(self):
        video = os.path.join(self.root, "v.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=size=32x32:duration=1",
                        "-metadata", "location=+12.3456+065.4321/", "-metadata", "title=SECRETTITLE", video],
                       check=True)
        code, text = cli("strip-exif", video)
        self.assertEqual(code, 0, text)
        with open(os.path.join(self.root, "v.clean.mp4"), "rb") as handle:
            clean = handle.read()
        self.assertNotIn(b"SECRETTITLE", clean)
        self.assertNotIn(b"+12.3456", clean)


if __name__ == "__main__":
    unittest.main()
