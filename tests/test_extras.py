"""The extra metadata options, toc, the web form and PDF --cover all."""
import contextlib
import io
import json
import os
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile

import booktools

OPF = """<?xml version="1.0" encoding="utf-8"?>
<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="u">
<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">
<dc:identifier id="u">urn:x:1</dc:identifier><dc:title>Old</dc:title><dc:language>en</dc:language>
<meta property="dcterms:modified">2020-01-01T00:00:00Z</meta></metadata>
<manifest><item id="n" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/></manifest>
<spine><itemref idref="n"/></spine></package>"""
NAV = """<?xml version="1.0" encoding="utf-8"?>
<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>t</title></head>
<body><nav epub:type="toc"><ol><li><a href="nav.xhtml">One</a></li></ol></nav></body></html>"""
CONTAINER = ('<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
             '<rootfiles><rootfile full-path="c.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = booktools.main(list(argv))
        except SystemExit as exc:
            code = exc.code
    return code, out.getvalue(), err.getvalue()


@unittest.skipIf(booktools.etree is None, "needs lxml")
class Extras(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir)
        self.book = os.path.join(self.dir, "b.epub")
        with zipfile.ZipFile(self.book, "w") as zf:
            zf.writestr("mimetype", "application/epub+zip")
            zf.writestr("META-INF/container.xml", CONTAINER)
            zf.writestr("c.opf", OPF)
            zf.writestr("nav.xhtml", NAV)
            zf.writestr("../evil.txt", "x")

    def info(self):
        return booktools.EpubMeta(self.book).info()

    def test_extra_and_ordinary_details_together(self):
        code, out, err = run("metadata", self.book, "--title", "New", "--subtitle", "Sub", "--no-config")
        self.assertEqual(code, 0, err)
        self.assertEqual(self.info()["subtitle"], "Sub")
        self.assertIn("New", self.info()["titles"])
        with zipfile.ZipFile(self.book) as zf:
            self.assertNotIn("../evil.txt", zf.namelist())
        with zipfile.ZipFile(self.book + ".bak") as zf:
            self.assertIn(b"Old", zf.read("c.opf"))

    def test_empty_text_removes_and_bad_value_changes_nothing(self):
        run("metadata", self.book, "--subtitle", "Sub", "--no-config")
        run("metadata", self.book, "--subtitle", "", "--no-config")
        self.assertFalse(self.info()["subtitle"])
        with open(self.book, "rb") as fh:
            before = fh.read()
        code, out, err = run("metadata", self.book, "--layout", "sideways", "--no-config")
        self.assertEqual(code, 1)
        with open(self.book, "rb") as fh:
            self.assertEqual(fh.read(), before)

    def test_toc_rename_and_no_silent_overwrite(self):
        code, out, err = run("toc", self.book, "--rename", "toc.1=Start")
        self.assertEqual(code, 0, err)
        self.assertIn("Start", run("toc", self.book)[1])
        other = os.path.join(self.dir, "keep.txt")
        open(other, "w").close()
        self.assertEqual(run("toc", self.book, "--rename", "toc.1=X", "-o", other)[0], 2)
        self.assertEqual(os.path.getsize(other), 0)

    def test_web_command_uses_booktools(self):
        command = booktools.web_build_command("b.epub", {"title": ["T"], "subject": [], "rename": ["toc.1=A"]})
        self.assertIn("booktools.py metadata b.epub", command)
        self.assertIn("booktools.py toc b.epub", command)
        self.assertNotIn("epub_meta", command)

    def test_web_page_needs_the_key(self):
        server = booktools.http.server.ThreadingHTTPServer(("127.0.0.1", 0), booktools._make_web_handler())
        server.token, server.sess = "secret", booktools._WebSession(self.book)
        self.addCleanup(shutil.rmtree, server.sess.tmp, True)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.shutdown)
        url = "http://127.0.0.1:%d/" % server.server_address[1]
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(url)
        self.assertEqual(caught.exception.code, 403)
        caught.exception.close()
        with urllib.request.urlopen(url + "api/state?t=secret") as reply:
            self.assertTrue(json.load(reply)["loaded"])


@unittest.skipIf(booktools.importlib.util.find_spec("PIL") is None or booktools.importlib.util.find_spec("pypdf") is None
                 or not shutil.which("pdftoppm"), "needs Pillow, pypdf and pdftoppm")
class PdfCover(unittest.TestCase):
    def test_all_covers_page_and_refused_number(self):
        from PIL import Image
        from pypdf import PdfReader
        with tempfile.TemporaryDirectory() as folder:
            names = []
            for number, colour in enumerate(("red", "green", "blue"), 1):
                names.append(os.path.join(folder, f"{number}.pdf"))
                Image.new("RGB", (600, 900), colour).save(names[-1])
            out = os.path.join(folder, "all.pdf")
            for command in ("merge", "merge-pdfs"):
                code, _, err = run(command, *names, "--cover", "all", "-o", out, "--force", "--no-config")
                self.assertEqual(code, 0, err)
                pages = PdfReader(out).pages
                self.assertEqual(len(pages), 4)
                self.assertAlmostEqual(float(pages[0].mediabox.width), float(pages[1].mediabox.width), delta=1)
                self.assertEqual(run(command, *names, "--cover", "2", "-o", out, "--force", "--no-config")[0], 2)


if __name__ == "__main__":
    unittest.main()
