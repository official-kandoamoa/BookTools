import contextlib, io, os, random, tempfile, unittest, zipfile
import booktools

try:
    from PIL import Image
except ImportError:           # pragma: no cover
    Image = None
try:
    import pikepdf
except ImportError:           # pragma: no cover
    pikepdf = None

CONTAINER = ('<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
             '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
             '</rootfiles></container>')
OPF = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0"><metadata/><manifest>'
       '<item id="c" href="ch.xhtml" media-type="application/xhtml+xml"/>'
       '<item id="p" href="p.jpg" media-type="image/jpeg"/><item id="n" href="n.png" media-type="image/png"/>'
       '</manifest><spine><itemref idref="c"/></spine></package>')


def photo(size, seed=1):
    rnd = random.Random(seed)
    img = Image.new("RGB", size)
    img.putdata([(rnd.randrange(256), (x // 7) % 256, (x // 11) % 256) for x in range(size[0] * size[1])])
    return img


def jpeg_bytes(size, quality=98):
    out = io.BytesIO()
    photo(size).save(out, "JPEG", quality=quality)
    return out.getvalue()


def png_bytes(size):
    out = io.BytesIO()
    Image.new("RGB", size, (10, 200, 30)).save(out, "PNG", compress_level=0)
    return out.getvalue()


def run(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = booktools.main(["compress", *args])
    return code, out.getvalue()


@unittest.skipIf(Image is None, "Pillow needed")
class CompressEpubTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        self.src = os.path.join(self.dir, "Book.epub")
        with zipfile.ZipFile(self.src, "w", zipfile.ZIP_STORED) as z:
            z.writestr("META-INF/container.xml", CONTAINER)
            z.writestr("mimetype", "application/epub+zip")          # deliberately not first
            z.writestr("OEBPS/content.opf", OPF)
            z.writestr("OEBPS/ch.xhtml", "<html><body>" + "<p id='a'>hello world</p>" * 2000 +
                       '<img src="p.jpg"/><img src="n.png"/></body></html>')
            z.writestr("OEBPS/p.jpg", jpeg_bytes((3000, 2000)))
            z.writestr("OEBPS/n.png", png_bytes((600, 600)))
            z.writestr("__MACOSX/._x", b"junk")
            z.writestr("OEBPS/.DS_Store", b"junk")

    def test_safe_is_lossless_and_valid(self):
        code, out = run(self.src, "--level", "safe")
        self.assertEqual(code, 0, out)
        small = os.path.join(self.dir, "Book.small.epub")
        with zipfile.ZipFile(small) as z:
            self.assertEqual(z.infolist()[0].filename, "mimetype")
            self.assertEqual(z.infolist()[0].compress_type, zipfile.ZIP_STORED)
            names = z.namelist()
            self.assertNotIn("__MACOSX/._x", names)
            self.assertNotIn("OEBPS/.DS_Store", names)
            with zipfile.ZipFile(self.src) as orig:                 # JPEG untouched, text identical
                self.assertEqual(z.read("OEBPS/p.jpg"), orig.read("OEBPS/p.jpg"))
                self.assertEqual(z.read("OEBPS/ch.xhtml"), orig.read("OEBPS/ch.xhtml"))
            a = Image.open(io.BytesIO(z.read("OEBPS/n.png")))
            self.assertEqual(a.size, (600, 600))
            self.assertEqual(a.convert("RGB").getpixel((5, 5)), (10, 200, 30))
        self.assertLess(os.path.getsize(small), os.path.getsize(self.src))
        self.assertEqual(booktools.check_epub_links(small).problems, [])

    def test_balanced_and_strong_shrink_pictures(self):
        sizes = {}
        for level in ("safe", "balanced", "strong"):
            run(self.src, "--level", level, "-o", os.path.join(self.dir, level))
            sizes[level] = os.path.getsize(os.path.join(self.dir, level, "Book.small.epub"))
        self.assertLess(sizes["balanced"], sizes["safe"])
        self.assertLess(sizes["strong"], sizes["balanced"])
        with zipfile.ZipFile(os.path.join(self.dir, "balanced", "Book.small.epub")) as z:
            self.assertEqual(max(Image.open(io.BytesIO(z.read("OEBPS/p.jpg"))).size), 2000)
        with zipfile.ZipFile(os.path.join(self.dir, "strong", "Book.small.epub")) as z:
            self.assertEqual(max(Image.open(io.BytesIO(z.read("OEBPS/p.jpg"))).size), 1400)

    def test_original_untouched_and_dry_run_writes_nothing(self):
        with open(self.src, "rb") as fh:
            before = fh.read()
        code, out = run(self.src, "--dry-run")
        self.assertIn("would be saved as", out)
        self.assertEqual(os.listdir(self.dir), ["Book.epub"])
        run(self.src)
        with open(self.src, "rb") as fh:
            self.assertEqual(fh.read(), before)

    def test_folder_skips_small_copies_and_second_run_is_stable(self):
        run(self.dir)
        run(self.dir)
        self.assertEqual(sorted(os.listdir(self.dir)), ["Book.epub", "Book.small.epub"])

    def test_already_small_makes_no_file(self):
        run(self.src, "--level", "strong")
        copy = os.path.join(self.dir, "Copy.epub")
        os.replace(os.path.join(self.dir, "Book.small.epub"), copy)
        code, out = run(copy, "--level", "strong")
        self.assertEqual(code, 0, out)
        self.assertIn("already as small as it gets", out)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "Copy.small.epub")))
        self.assertEqual(run(os.path.join(self.dir, "Book.epub"), "-o", self.dir)[0], 0)   # the .small name is skipped as input
        self.assertEqual(run(os.path.join(self.dir, "Book.small.epub"))[0], 2)

    def test_bad_input_and_nothing_found(self):
        bad = os.path.join(self.dir, "bad.epub")
        with open(bad, "wb") as fh:
            fh.write(b"nope")
        code, out = run(bad)
        self.assertEqual(code, 1)
        self.assertIn("not a readable EPUB", out)
        empty = tempfile.mkdtemp(dir=self.dir)
        self.assertEqual(run(empty)[0], 2)

    def test_output_file_name_and_bad_options(self):
        target = os.path.join(self.dir, "named.epub")
        self.assertEqual(run(self.src, "-o", target)[0], 0)
        self.assertTrue(os.path.exists(target))
        with self.assertRaises(SystemExit):
            run(self.src, "--quality", "99")
        with self.assertRaises(SystemExit):
            run(self.src, "-o", os.path.join(self.dir, "x.pdf"))


@unittest.skipIf(Image is None or pikepdf is None, "Pillow and pikepdf needed")
class CompressPdfTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        self.src = os.path.join(self.dir, "Doc.pdf")
        photo((2400, 1800)).save(self.src, "PDF", save_all=True,
                                 append_images=[photo((2400, 1800), 2)], quality=98)

    def pictures(self, path):
        with pikepdf.open(path) as pdf:
            return [(int(o.Width), int(o.Height)) for o in pdf.objects
                    if isinstance(o, pikepdf.Stream) and o.get("/Subtype") == "/Image"]

    def test_levels_shrink_and_keep_pages(self):
        for level in ("safe", "balanced", "strong"):
            code, out = run(self.src, "--level", level, "-o", os.path.join(self.dir, level))
            self.assertEqual(code, 0, out)
        sizes = {l: os.path.getsize(os.path.join(self.dir, l, "Doc.small.pdf")) for l in ("balanced", "strong")}
        self.assertLess(sizes["balanced"], os.path.getsize(self.src))
        self.assertLess(sizes["strong"], sizes["balanced"])
        self.assertEqual(self.pictures(os.path.join(self.dir, "balanced", "Doc.small.pdf")), [(2000, 1500)] * 2)
        self.assertEqual(self.pictures(os.path.join(self.dir, "strong", "Doc.small.pdf")), [(1400, 1050)] * 2)
        with pikepdf.open(os.path.join(self.dir, "strong", "Doc.small.pdf")) as pdf:
            self.assertEqual(len(pdf.pages), 2)

    def test_locked_pdf_keeps_its_password(self):
        locked = os.path.join(self.dir, "Locked.pdf")
        with pikepdf.open(self.src) as pdf:
            pdf.save(locked, encryption=pikepdf.Encryption(user="u", owner="o"))
        code, out = run(locked)
        self.assertEqual(code, 1)
        self.assertIn("-p", out)
        code, out = run(locked, "-p", "u")
        self.assertEqual(code, 0, out)
        small = os.path.join(self.dir, "Locked.small.pdf")
        with self.assertRaises(pikepdf.PasswordError):          # the protection is never taken off
            pikepdf.open(small)
        with pikepdf.open(small, password="u") as pdf:
            self.assertEqual(len(pdf.pages), 2)

    def test_flate_pictures_become_smaller_only_when_strong(self):
        flate = os.path.join(self.dir, "Flate.pdf")
        pdf = pikepdf.new()
        img = photo((1600, 1200))
        stream = pikepdf.Stream(pdf, img.tobytes())
        stream.write(__import__("zlib").compress(img.tobytes(), 6), filter=pikepdf.Name.FlateDecode)
        stream.Type, stream.Subtype = pikepdf.Name.XObject, pikepdf.Name.Image
        stream.Width, stream.Height, stream.ColorSpace = 1600, 1200, pikepdf.Name.DeviceRGB
        stream.BitsPerComponent = 8
        page = pdf.add_blank_page(page_size=(400, 300))
        page.Resources = pikepdf.Dictionary(XObject=pikepdf.Dictionary(Im0=stream))
        page.Contents = pdf.make_stream(b"q 400 0 0 300 0 0 cm /Im0 Do Q")
        pdf.save(flate)
        _, out = run(flate, "--level", "balanced", "-o", os.path.join(self.dir, "b"))   # fits 2000 px: nothing to gain
        self.assertFalse(os.path.exists(os.path.join(self.dir, "b", "Flate.small.pdf")), out)
        run(flate, "--level", "strong", "-o", os.path.join(self.dir, "s"))
        strong = os.path.join(self.dir, "s", "Flate.small.pdf")
        self.assertLess(os.path.getsize(strong), os.path.getsize(flate))
        with pikepdf.open(strong) as result:
            image = [o for o in result.objects if isinstance(o, pikepdf.Stream) and o.get("/Subtype") == "/Image"][0]
            self.assertEqual(str(image.Filter), "/DCTDecode")


class CompressWithoutPillowTest(unittest.TestCase):
    def test_lossless_part_still_works(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "B.epub")
            with zipfile.ZipFile(src, "w") as z:
                z.writestr("mimetype", "application/epub+zip")
                z.writestr("META-INF/container.xml", CONTAINER)
                z.writestr("OEBPS/content.opf", OPF.replace('<item id="p" href="p.jpg" media-type="image/jpeg"/>', "")
                           .replace('<item id="n" href="n.png" media-type="image/png"/>', ""))
                z.writestr("OEBPS/ch.xhtml", "<html><body>" + "<p>hi</p>" * 5000 + "</body></html>")
            original = booktools._pillow
            booktools._pillow = lambda: (None, None)
            try:
                code, out = run(src)
            finally:
                booktools._pillow = original
            self.assertEqual(code, 0, out)
            self.assertTrue(os.path.exists(os.path.join(d, "B.small.epub")))


if __name__ == "__main__":
    unittest.main()
