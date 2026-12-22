import contextlib, io, json, os, random, tempfile, unittest, zipfile
import booktools


def read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)

try:
    import pikepdf
except ImportError:           # pragma: no cover
    pikepdf = None

CONTAINER = ('<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
             '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
             '</rootfiles></container>')
OPF = ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="2.0" unique-identifier="i">'
       '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>T</dc:title><dc:language>en</dc:language>'
       '<dc:identifier id="i">x</dc:identifier></metadata><manifest>'
       '<item id="n" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
       '<item id="c" href="ch.xhtml" media-type="application/xhtml+xml"/></manifest>'
       '<spine toc="n"><itemref idref="c"/></spine></package>')
NO_JAR = ["--epubcheck-jar", os.path.join(tempfile.gettempdir(), "no-such-epubcheck.jar")]   # forces the built-in check


def run(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        try:
            code = booktools.main(["validate", *args])
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue()


def write_epub(path, drop=(), mimetype_first=True, compress_mimetype=False, opf=OPF, extra=None):
    files = {"META-INF/container.xml": CONTAINER, "OEBPS/content.opf": opf, "OEBPS/ch.xhtml": "<html/>",
             "OEBPS/toc.ncx": "<ncx xmlns='http://www.daisy.org/z3986/2005/ncx/'/>"}
    files.update(extra or {})
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        def put_mime():
            z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip",
                       compress_type=zipfile.ZIP_DEFLATED if compress_mimetype else zipfile.ZIP_STORED)
        if mimetype_first:
            put_mime()
        for name, data in files.items():
            if name not in drop:
                z.writestr(name, data)
        if not mimetype_first:
            put_mime()


class ValidateEpubTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name

    def p(self, name):
        return os.path.join(self.dir, name)

    def test_good_epub_passes_with_basic_checks(self):
        write_epub(self.p("a.epub"))
        code, out = run(self.p("a.epub"), *NO_JAR)
        self.assertEqual(code, 0, out)
        self.assertIn("PASS", out)
        self.assertIn("basic checks only", out)

    def test_each_kind_of_damage_fails(self):
        cases = {
            "missing file": dict(drop=("OEBPS/ch.xhtml",)),
            "first": dict(mimetype_first=False),
            "stored": dict(compress_mimetype=True),
            "container": dict(drop=("META-INF/container.xml",)),
            "spine": dict(opf=OPF.replace('idref="c"', 'idref="zzz"')),
            "xml": dict(extra={"OEBPS/toc.ncx": "<ncx"}),
        }
        for name, kwargs in cases.items():
            write_epub(self.p(f"{name}.epub"), **kwargs)
        code, out = run(self.dir, *NO_JAR)
        self.assertEqual(code, 1)
        self.assertIn("6 failed", out)

    def test_not_an_epub_and_wrong_extension(self):
        with open(self.p("junk.epub"), "wb") as fh:
            fh.write(b"this is not a zip")
        with open(self.p("really.epub"), "wb") as fh:
            fh.write(b"%PDF-1.4\n")
        code, out = run(self.dir, *NO_JAR)
        self.assertEqual(code, 1)
        self.assertIn("2 failed", out)
        self.assertIn("content is a PDF", out)

    def test_folder_default_recursive_quiet_and_json(self):
        os.makedirs(self.p("sub"))
        write_epub(self.p("a.epub"))
        write_epub(self.p("sub/b.epub"), drop=("OEBPS/ch.xhtml",))
        code, out = run(self.dir, *NO_JAR)
        self.assertEqual((code, "Checked 1 file(s)" in out), (0, True), out)
        code, out = run(self.dir, "-r", "--quiet", "--json", self.p("r.json"), *NO_JAR)
        self.assertEqual(code, 1)
        self.assertNotIn("a.epub", out)
        data = read_json(self.p("r.json"))
        self.assertEqual(sorted(d["status"] for d in data), ["FAIL", "PASS"])

    def test_strict_counts_extra_files_as_failure(self):
        write_epub(self.p("a.epub"), extra={"OEBPS/extra.txt": "x"})
        self.assertEqual(run(self.p("a.epub"), *NO_JAR)[0], 0)
        self.assertEqual(run(self.p("a.epub"), "--strict", *NO_JAR)[0], 1)

    def test_nothing_to_check_and_compress_output_still_valid(self):
        empty = tempfile.mkdtemp(dir=self.dir)
        self.assertEqual(run(empty)[0], 2)
        # A junk file that compress drops (its content is varied, so it cannot shrink on its own): this makes the
        # result smaller on every Python version, whatever the zip library's own compression does.
        rng = random.Random(1)
        junk = "".join(rng.choice("abcdefghij klmnop") for _ in range(6000))
        write_epub(self.p("b.epub"), extra={"OEBPS/ch.xhtml": "<html>" + "<p>x</p>" * 3000 + "</html>",
                                            ".DS_Store": junk})
        self.assertEqual(booktools.main(["compress", self.p("b.epub")]), 0)
        self.assertTrue(os.path.exists(self.p("b.small.epub")))
        code, out = run(self.p("b.small.epub"), *NO_JAR)
        self.assertEqual(code, 0, out)

    def test_version_lists_tools(self):
        code, out = run("--version")
        self.assertEqual(code, 0)
        self.assertIn("EPUBCheck", out)


@unittest.skipIf(pikepdf is None, "pikepdf needed")
class ValidatePdfTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = self.tmp.name
        self.good = os.path.join(self.dir, "good.pdf")
        pdf = pikepdf.new()
        pdf.add_blank_page(page_size=(200, 200))
        pdf.save(self.good)

    def test_good_truncated_and_locked(self):
        with open(self.good, "rb") as fh:
            data = fh.read()
        with open(os.path.join(self.dir, "cut.pdf"), "wb") as fh:
            fh.write(data[: len(data) // 2])
        with pikepdf.open(self.good) as pdf:
            pdf.save(os.path.join(self.dir, "locked.pdf"), encryption=pikepdf.Encryption(user="u", owner="o"))
        code, out = run(self.dir, "--json", os.path.join(self.dir, "r.json"))
        self.assertEqual(code, 1)
        status = {os.path.basename(d["file"]): d["status"] for d in read_json(os.path.join(self.dir, "r.json"))}
        self.assertEqual(status, {"cut.pdf": "FAIL", "good.pdf": "PASS", "locked.pdf": "UNCHECKED"})
        code, out = run(os.path.join(self.dir, "locked.pdf"), "-p", "u")
        self.assertEqual(code, 0, out)

    def test_not_a_pdf(self):
        with open(os.path.join(self.dir, "x.pdf"), "wb") as fh:
            fh.write(b"PK\x03\x04")
        code, out = run(os.path.join(self.dir, "x.pdf"))
        self.assertEqual(code, 1)
        self.assertIn("ZIP-type", out)


if __name__ == "__main__":
    unittest.main()
