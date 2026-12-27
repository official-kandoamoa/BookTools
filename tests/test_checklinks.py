import contextlib, io, os, tempfile, unittest, zipfile
import booktools


def write_text(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)

CONTAINER = ('<?xml version="1.0"?><container xmlns="urn:oasis:names:tc:opendocument:xmlns:container" version="1.0">'
             '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
             '</rootfiles></container>')


def opf(items, spine):
    manifest = "".join(f'<item id="{i}" href="{h}" media-type="x/y"/>' for i, h in items)
    refs = "".join(f'<itemref idref="{i}"/>' for i in spine)
    return ('<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0">'
            f'<metadata/><manifest>{manifest}</manifest><spine>{refs}</spine></package>')


def run(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = booktools.main(["check-links", *args])
    return code, out.getvalue()


class CheckLinksTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.addCleanup(self.tmp.cleanup)

    def epub(self, files, name="b.epub"):
        path = os.path.join(self.dir, name)
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("mimetype", "application/epub+zip")
            z.writestr("META-INF/container.xml", CONTAINER)
            for n, data in files.items():
                z.writestr(n, data)
        return path

    def good_files(self):
        return {
            "OEBPS/content.opf": opf([("c", "ch1.xhtml"), ("s", "css/s.css"), ("i", "img/a.png")], ["c"]),
            "OEBPS/ch1.xhtml": '<html><head><link rel="stylesheet" href="css/s.css"/>'
                               '<script src="js/x.js"></script></head><body id="top"><h1 id="h">x</h1>'
                               '<a href="#h">me</a><a href="ch1.xhtml#h">me</a><img src="img/a%2E.png"/>'
                               '<a href="https://example.com/x.css">web</a></body></html>'.replace("a%2E.png", "a.png"),
            "OEBPS/css/s.css": "@import 'other.css'; p{background:url(../img/a.png)} /* url(nope.png) */",
            "OEBPS/css/other.css": "a{}",
            "OEBPS/img/a.png": b"x",
            "OEBPS/js/x.js": "1",
        }

    def test_good_epub_is_clean(self):
        files = self.good_files()
        files["OEBPS/content.opf"] = opf([("c", "ch1.xhtml"), ("s", "css/s.css"), ("o", "css/other.css"),
                                          ("i", "img/a.png"), ("j", "js/x.js")], ["c"])
        code, out = run(self.epub(files))
        self.assertEqual(code, 0, out)
        self.assertIn("everything is fine", out)

    def test_missing_css_js_image_and_fragment(self):
        files = self.good_files()
        del files["OEBPS/css/s.css"], files["OEBPS/js/x.js"], files["OEBPS/img/a.png"]
        files["OEBPS/ch1.xhtml"] = files["OEBPS/ch1.xhtml"].replace('href="#h"', 'href="#zzz"')
        code, out = run(self.epub(files))
        self.assertEqual(code, 1)
        for text in ("css/s.css", "js/x.js", "img/a.png", '"#zzz"'):
            self.assertIn(text, out)

    def test_capitals_backslash_outside_and_computer_path(self):
        files = self.good_files()
        files["OEBPS/ch1.xhtml"] = ('<a href="IMG/a.png">1</a><a href="img\\a.png">2</a>'
                                    '<a href="../../../x.png">3</a><img src="C:\\pics\\a.png"/>')
        code, out = run(self.epub(files))
        self.assertIn("capital letters differ", out)
        self.assertIn("instead of /", out)
        self.assertIn("outside the book", out)
        self.assertIn("your own computer", out)

    def test_file_list_problems(self):
        files = self.good_files()
        files["OEBPS/content.opf"] = opf([("c", "ch1.xhtml"), ("g", "gone.xhtml")], ["c", "nope"])
        code, out = run(self.epub(files))
        self.assertIn("gone.xhtml", out)
        self.assertIn('"nope"', out)
        self.assertIn("not in its file list", out)

    def test_disk_page_and_folder_scan(self):
        os.makedirs(os.path.join(self.dir, "site", "sub"))
        site = os.path.join(self.dir, "site")
        write_text(os.path.join(site, "style.css"), "a{background:url(missing.png)}")
        write_text(os.path.join(site, "index.html"),
            '<link href="style.css" rel="stylesheet"><script src="/app.js"></script><a href="sub/p.html#a">p</a>')
        write_text(os.path.join(site, "sub", "p.html"), '<p id="a"><a href="../index.html">i</a>')
        code, out = run(site)
        self.assertEqual(code, 1)
        self.assertIn("missing.png", out)
        self.assertIn("/app.js", out)
        self.assertNotIn("p.html: ", out)
        code, out = run(site, "--no-subfolders")
        self.assertNotIn("p.html", out)
        code, out = run(os.path.join(site, "sub", "p.html"))
        self.assertEqual(code, 0, out)

    def test_nothing_to_check(self):
        code, _ = run(self.dir)
        self.assertEqual(code, 2)

    def test_damaged_epub(self):
        path = os.path.join(self.dir, "bad.epub")
        with open(path, "wb") as f:
            f.write(b"not a zip")
        code, out = run(path)
        self.assertEqual(code, 1)
        self.assertIn("not a readable EPUB", out)


if __name__ == "__main__":
    unittest.main()
