"""Tests for booktools.py - run with:  python -m unittest tests.test_booktools -v"""
import base64
import contextlib
import io
import os
import tempfile
import unittest
import unittest.mock
import xml.etree.ElementTree as ET
import zipfile

import pikepdf
from pypdf import PdfReader, PdfWriter

import booktools as me          # merge-epubs
mp = bt = me                    # merge-pdfs / everything else: same module, shorter names per section


def quiet(func, *args, **kwargs):
    """Run func and return (result, captured stdout)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
        result = func(*args, **kwargs)
    return result, buf.getvalue()


PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
OPF_NS = "{http://www.idpf.org/2007/opf}"
NCX_NS = "{http://www.daisy.org/z3986/2005/ncx/}"


def xhtml(body, title="t"):
    return ('<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml">'
            f"<head><title>{title}</title></head><body>{body}</body></html>")


def make_epub(path, title, *, version="2.0", lang="en", cover=None, description=None, extra_meta="",
              chapters=2, nav_orphan=False, with_toc=True, cover_name="cover.png", cover_bytes=PNG,
              cover_media="image/png", chapter_body="<p>text</p>"):
    """cover: None, 'generated' (image only, first page is a title page) or 'own' (first page is the cover)."""
    items = [f'<item id="ch{n}" href="text/ch{n}.xhtml" media-type="application/xhtml+xml"/>'
             for n in range(1, chapters + 1)]
    spine = [f'<itemref idref="ch{n}"/>' for n in range(1, chapters + 1)]
    files = {f"OEBPS/text/ch{n}.xhtml": xhtml(chapter_body, f"Chapter {n}") for n in range(1, chapters + 1)}
    meta = f"<dc:title>{title}</dc:title><dc:language>{lang}</dc:language>"
    meta += '<dc:identifier id="bookid">urn:uuid:11111111-2222-3333-4444-%012d</dc:identifier>' % (abs(hash(title)) % 10**12)
    if description:
        meta += f"<dc:description>{description}</dc:description>"
    meta += extra_meta
    if cover:
        cover_properties = ' properties="cover-image"' if version.startswith("3") else ""
        items.append(f'<item id="cover-image" href="images/{cover_name}" media-type="{cover_media}"'
                     f'{cover_properties}/>')
        files[f"OEBPS/images/{cover_name}"] = cover_bytes
        if not version.startswith("3"):
            meta += '<meta name="cover" content="cover-image"/>'
        if cover == "own":
            items.append('<item id="coverpage" href="text/cover.xhtml" media-type="application/xhtml+xml"/>')
            spine.insert(0, '<itemref idref="coverpage"/>')
            files["OEBPS/text/cover.xhtml"] = xhtml(f'<img src="../images/{cover_name}"/>', "Cover")
        else:
            items.append('<item id="titlepage" href="text/title.xhtml" media-type="application/xhtml+xml"/>')
            spine.insert(0, '<itemref idref="titlepage"/>')
            files["OEBPS/text/title.xhtml"] = xhtml("<h1>Title page</h1>", "Title")
    if with_toc:
        items.append('<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>')
        points = "".join(
            f'<navPoint id="n{n}" playOrder="{n}"><navLabel><text>Chapter {n}</text></navLabel>'
            f'<content src="text/ch{n}.xhtml"/></navPoint>' for n in range(1, chapters + 1))
        files["OEBPS/toc.ncx"] = (
            '<?xml version="1.0"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
            f"<head/><docTitle><text>{title}</text></docTitle><navMap>{points}</navMap></ncx>")
    if version.startswith("3"):
        nav_props = ' properties="nav"'
        items.append(f'<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml"{nav_props}/>')
        files["OEBPS/nav.xhtml"] = (
            '<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:epub="http://www.idpf.org/2007/ops"><body><nav epub:type="toc"><ol>'
            + "".join(f'<li><a href="text/ch{n}.xhtml">Chapter {n}</a></li>' for n in range(1, chapters + 1))
            + "</ol></nav></body></html>")
        if not nav_orphan:
            spine.insert(0, '<itemref idref="nav" linear="no"/>')
    toc_attribute = ' toc="ncx"' if with_toc else ""
    opf = (f'<?xml version="1.0"?><package xmlns="http://www.idpf.org/2007/opf" version="{version}" '
           'unique-identifier="bookid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/" '
           f'xmlns:opf="http://www.idpf.org/2007/opf">{meta}</metadata><manifest>{"".join(items)}</manifest>'
           f'<spine{toc_attribute}>{"".join(spine)}</spine></package>')
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        zf.writestr("META-INF/container.xml",
                    '<?xml version="1.0"?><container version="1.0" '
                    'xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                    '<rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>'
                    "</rootfiles></container>")
        zf.writestr("OEBPS/content.opf", opf)
        for name, data in files.items():
            zf.writestr(name, data)


class MergeTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def path(self, name):
        return os.path.join(self.dir, name)

    def merge(self, specs, **kwargs):
        """specs: list of kwargs for make_epub (must include 'title'). Returns the merged EPUB's path."""
        books = []
        try:
            for n, spec in enumerate(specs, 1):
                p = self.path(f"in{n}.epub")
                make_epub(p, **spec)
                books.append(me.Book(p, n))
            out = self.path("out.epub")
            me.merge_epubs(books, out, **kwargs)
        finally:
            for b in books:
                b.zf.close()
        return out

    @staticmethod
    def opf(out):
        with zipfile.ZipFile(out) as zf:
            return zf.read("OEBPS/content.opf").decode("utf-8"), zf.namelist()

    def spine_hrefs(self, out):
        text, _ = self.opf(out)
        root = ET.fromstring(text)
        hrefs = {i.get("id"): i.get("href") for i in root.iter(f"{OPF_NS}item")}
        return [hrefs[r.get("idref")] for r in root.iter(f"{OPF_NS}itemref")]

    def ncx(self, out):
        with zipfile.ZipFile(out) as zf:
            return ET.fromstring(zf.read("OEBPS/toc.ncx"))

    # -- reading order ---------------------------------------------------------------------------
    def test_generated_cover_then_description_then_book(self):
        out = self.merge([dict(title="A", cover="generated", description="About A."), dict(title="B")])
        order = self.spine_hrefs(out)
        self.assertEqual(order[:4], ["book1/__merge_cover.xhtml", "book1/__merge_description.xhtml",
                                     "book1/text/title.xhtml", "book1/text/ch1.xhtml"])

    def test_own_cover_stays_first_and_description_follows_it(self):
        out = self.merge([dict(title="A", cover="own", description="About A."), dict(title="B")])
        order = self.spine_hrefs(out)
        self.assertEqual(order[:3], ["book1/text/cover.xhtml", "book1/__merge_description.xhtml",
                                     "book1/text/ch1.xhtml"])
        _, names = self.opf(out)
        self.assertNotIn("OEBPS/book1/__merge_cover.xhtml", names)

    def test_description_only_comes_first_and_title_entry_points_to_it(self):
        out = self.merge([dict(title="A", description="About A."), dict(title="B")])
        self.assertEqual(self.spine_hrefs(out)[0], "book1/__merge_description.xhtml")
        first = self.ncx(out).find(f".//{NCX_NS}navPoint/{NCX_NS}content")
        self.assertEqual(first.get("src"), "book1/__merge_description.xhtml")

    # -- descriptions ----------------------------------------------------------------------------
    def test_unusual_html_tags_are_stripped_but_plain_less_than_survives(self):
        paras = me.paragraphs_of("&lt;p&gt;x&lt;/p&gt;".replace("&lt;", "<").replace("&gt;", ">")
                                 + "<p>a <s>old</s> <abbr title='x'>b</abbr></p><p>1 < 2 and 3 > 2</p>"
                                 "<section>sec</section>")
        self.assertEqual(paras, ["x", "a old b", "1 < 2 and 3 > 2", "sec"])

    # -- metadata --------------------------------------------------------------------------------
    def test_contributors_roles_date_and_isbn_are_carried_over_epub2(self):
        extra = ('<dc:creator opf:role="aut" opf:file-as="Doe, John">John Doe</dc:creator>'
                 '<dc:contributor opf:role="trl" opf:file-as="Roe, Jane">Jane Roe</dc:contributor>'
                 '<dc:date>2001-02-03</dc:date>'
                 '<dc:identifier opf:scheme="ISBN">978-3-16-148410-0</dc:identifier>')
        out = self.merge([dict(title="A", extra_meta=extra), dict(title="B")])
        text, _ = self.opf(out)
        self.assertIn('opf:role="trl"', text)
        self.assertIn('opf:file-as="Doe, John"', text)
        self.assertIn("<dc:date>2001-02-03</dc:date>", text)
        self.assertIn("urn:isbn:9783161484100", text)

    def test_epub3_refines_roles_survive(self):
        extra = ('<dc:contributor id="c1">Jane Roe</dc:contributor>'
                 '<meta refines="#c1" property="role" scheme="marc:relators">trl</meta>'
                 '<meta refines="#c1" property="file-as">Roe, Jane</meta>')
        out = self.merge([dict(title="A", version="3.0", extra_meta=extra), dict(title="B")])
        text, _ = self.opf(out)
        self.assertIn('property="role" scheme="marc:relators">trl<', text)
        self.assertIn('property="file-as">Roe, Jane<', text)

    # -- table of contents -----------------------------------------------------------------------
    def test_entries_with_the_same_target_share_play_order(self):
        out = self.merge([dict(title="A", cover="generated"), dict(title="B")])
        points = self.ncx(out).findall(f".//{NCX_NS}navPoint")
        by_title = {p.find(f"{NCX_NS}navLabel/{NCX_NS}text").text: p for p in points}
        self.assertEqual(by_title["A"].get("playOrder"), by_title["Cover"].get("playOrder"))

    def test_labels_follow_the_books_language(self):
        out = self.merge([dict(title="A", lang="de", description="Text."), dict(title="B")])
        with zipfile.ZipFile(out) as zf:
            self.assertIn("Beschreibung", zf.read("OEBPS/toc.ncx").decode("utf-8"))
        self.assertEqual(me.labels_for("pt_BR").cover, "Capa")
        self.assertEqual(me.labels_for("xx").cover, "Cover")

    def test_flat_toc_section_names_are_distinct_per_book(self):
        out = self.merge([dict(title="A", with_toc=False), dict(title="B", with_toc=False)], flat_toc=True)
        titles = [t.text for t in self.ncx(out).iter(f"{NCX_NS}text")][1:]
        self.assertIn("A: Section 1", titles)
        self.assertIn("B: Section 1", titles)

    # -- files and paths -------------------------------------------------------------------------
    def test_common_folder_is_not_duplicated(self):
        out = self.merge([dict(title="A", cover="generated"), dict(title="B")])
        _, names = self.opf(out)
        self.assertIn("OEBPS/book1/text/ch1.xhtml", names)
        self.assertFalse([n for n in names if "book1/OEBPS" in n])

    def test_unused_navigation_document_is_dropped(self):
        out = self.merge([dict(title="A", version="3.0", nav_orphan=True), dict(title="B", version="3.0",
                                                                                nav_orphan=True)])
        text, names = self.opf(out)
        self.assertEqual(text.count('properties="nav"'), 1)
        self.assertNotIn("OEBPS/book1/nav.xhtml", names)

    def test_root_absolute_links_are_rewritten(self):
        body = ('<img src="/OEBPS/images/cover.png"/><img src="/OEBPS/images/missing.png"/>'
                '<p style="background:url(/OEBPS/images/cover.png)">x</p>')
        out = self.merge([dict(title="A", cover="generated", chapter_body=body), dict(title="B")])
        with zipfile.ZipFile(out) as zf:
            page = zf.read("OEBPS/book1/text/ch1.xhtml").decode("utf-8")
        self.assertIn('src="/OEBPS/book1/images/cover.png"', page)
        self.assertIn("url(/OEBPS/book1/images/cover.png)", page)
        self.assertIn('src="/OEBPS/images/missing.png"', page)     # unknown target: left alone

    # -- covers ----------------------------------------------------------------------------------
    def test_wrongly_declared_cover_type_is_corrected(self):
        out = self.merge([dict(title="A", cover="generated", cover_media="image/jpeg"), dict(title="B")])
        text, _ = self.opf(out)
        self.assertIn('media-type="image/png"', text)

    def webp_specs(self):
        try:
            from PIL import Image
            buf = io.BytesIO()
            Image.new("RGB", (4, 4), "red").save(buf, "WEBP")
        except Exception:
            self.skipTest("Pillow with WebP support is not available")
        return [dict(title="A", cover="generated", cover_name="cover.webp", cover_media="image/webp",
                     cover_bytes=buf.getvalue(), chapter_body='<img src="../images/cover.webp"/>'),
                dict(title="B")]

    def test_webp_cover_becomes_png_with_png_name_and_updated_references(self):
        out = self.merge(self.webp_specs(), convert_images="yes")
        with zipfile.ZipFile(out) as zf:
            names = zf.namelist()
            self.assertIn("OEBPS/book1/images/cover.png", names)
            self.assertNotIn("OEBPS/book1/images/cover.webp", names)
            self.assertEqual(zf.read("OEBPS/book1/images/cover.png")[:4], b"\x89PNG")
            self.assertIn("../images/cover.png", zf.read("OEBPS/book1/text/ch1.xhtml").decode("utf-8"))
            self.assertIn("images/cover.png", zf.read("OEBPS/book1/__merge_cover.xhtml").decode("utf-8"))

    def test_webp_cover_can_become_jpg(self):
        out = self.merge(self.webp_specs(), convert_images="yes", cover_format="jpg")
        with zipfile.ZipFile(out) as zf:
            names = zf.namelist()
            self.assertIn("OEBPS/book1/images/cover.jpg", names)
            self.assertNotIn("OEBPS/book1/images/cover.webp", names)
            self.assertEqual(zf.read("OEBPS/book1/images/cover.jpg")[:3], b"\xff\xd8\xff")
            self.assertIn("../images/cover.jpg", zf.read("OEBPS/book1/text/ch1.xhtml").decode("utf-8"))
        text, _ = self.opf(out)
        self.assertIn('media-type="image/jpeg"', text)

    def test_webp_cover_is_left_alone_when_the_answer_is_no_or_nobody_can_answer(self):
        for mode in ("no", "ask"):                      # "ask" without a terminal counts as no
            out = self.merge(self.webp_specs(), convert_images=mode)
            with zipfile.ZipFile(out) as zf:
                names = zf.namelist()
                self.assertIn("OEBPS/book1/images/cover.webp", names, mode)
                self.assertNotIn("OEBPS/book1/images/cover.png", names, mode)
                self.assertEqual(zf.read("OEBPS/book1/images/cover.webp")[:4], b"RIFF", mode)

    def test_webp_question_is_asked_once_and_the_answer_decides(self):
        answers = {"": "png", "y": "png", "n": None, "jpg": "jpg", "PNG": "png"}
        for typed, expected in answers.items():
            asked = []
            def fake_input(prompt, typed=typed):
                asked.append(prompt)
                return typed
            class Tty(io.StringIO):
                def isatty(self):
                    return True
            with unittest.mock.patch("builtins.input", fake_input), unittest.mock.patch("sys.stdin", Tty()), \
                    contextlib.redirect_stderr(io.StringIO()):
                out = self.merge(self.webp_specs())
            self.assertEqual(len(asked), 1, typed)
            with zipfile.ZipFile(out) as zf:
                names = zf.namelist()
            ext = {"png": "cover.png", "jpg": "cover.jpg", None: "cover.webp"}[expected]
            self.assertIn("OEBPS/book1/images/" + ext, names, typed)

    def test_command_line_y_n_and_format_options(self):
        specs = self.webp_specs()
        paths = []
        for n, spec in enumerate(specs, 1):
            p = self.path(f"c{n}.epub")
            make_epub(p, **spec)
            paths.append(p)
        def cli(*extra):
            out = self.path("cli.epub")
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = me.merge_epubs_main([*paths, "-o", out, "--force", *extra])
            with zipfile.ZipFile(out) as zf:
                return code, zf.namelist()
        code, names = cli("-y")
        self.assertIn("OEBPS/book1/images/cover.png", names)
        code, names = cli("-y", "--cover-format", "jpg")
        self.assertIn("OEBPS/book1/images/cover.jpg", names)
        code, names = cli("-n")
        self.assertIn("OEBPS/book1/images/cover.webp", names)
        with self.assertRaises(SystemExit):
            cli("-y", "-n")
        with self.assertRaises(SystemExit):
            cli("--jpg-quality", "0")

    # -- details page ----------------------------------------------------------------------------
    def test_details_page_lists_metadata_after_cover_and_description(self):
        extra = ('<dc:creator>John Doe</dc:creator><dc:publisher>Acme &amp; Sons</dc:publisher>'
                 '<dc:subject>Fantasy</dc:subject><dc:subject>Adventure</dc:subject>'
                 '<dc:date>2001-02-03</dc:date><dc:rights>Some rights</dc:rights>'
                 '<dc:identifier opf:scheme="ISBN">978-3-16-148410-0</dc:identifier>')
        out = self.merge([dict(title="A", cover="generated", description="About.", extra_meta=extra),
                          dict(title="B")])
        self.assertEqual(self.spine_hrefs(out)[:3], ["book1/__merge_cover.xhtml", "book1/__merge_description.xhtml",
                                                     "book1/__merge_details.xhtml"])
        with zipfile.ZipFile(out) as zf:
            page = zf.read("OEBPS/book1/__merge_details.xhtml").decode("utf-8")
            ET.fromstring(page)                                    # well-formed
            ncx = zf.read("OEBPS/toc.ncx").decode("utf-8")
        for text in ("John Doe", "Acme &amp; Sons", "Fantasy, Adventure", "en", "2001-02-03", "9783161484100",
                     "Some rights"):
            self.assertIn(text, page)
        self.assertIn("<text>Details</text>", ncx)

    def test_no_details_page_without_metadata_and_language_alone_does_not_count(self):
        out = self.merge([dict(title="A"), dict(title="B")])
        _, names = self.opf(out)
        self.assertFalse([n for n in names if "__merge_details" in n])
        self.assertNotIn("<text>Details</text>", zipfile.ZipFile(out).read("OEBPS/toc.ncx").decode("utf-8"))

    def test_details_labels_are_translated(self):
        out = self.merge([dict(title="A", lang="de", extra_meta="<dc:creator>X</dc:creator>"), dict(title="B")])
        page = zipfile.ZipFile(out).read("OEBPS/book1/__merge_details.xhtml").decode("utf-8")
        self.assertIn("<dt>Autor</dt>", page)
        self.assertIn("<dt>Sprache</dt>", page)

    def test_details_page_follows_own_cover(self):
        out = self.merge([dict(title="A", cover="own", description="D", extra_meta="<dc:creator>X</dc:creator>"),
                          dict(title="B")])
        self.assertEqual(self.spine_hrefs(out)[:4], ["book1/text/cover.xhtml", "book1/__merge_description.xhtml",
                                                     "book1/__merge_details.xhtml", "book1/text/ch1.xhtml"])

    # -- helpers ---------------------------------------------------------------------------------
    def test_same_file(self):
        p = self.path("x.epub")
        open(p, "wb").close()
        self.assertTrue(me.same_file(p, os.path.join(self.dir, ".", "x.epub")))
        self.assertFalse(me.same_file(p, self.path("y.epub")))

    def test_isbn_detection(self):
        self.assertEqual(me.normalize_isbn("urn:isbn:978-3-16-148410-0"), "urn:isbn:9783161484100")
        self.assertEqual(me.normalize_isbn("3161484100", "ISBN"), "urn:isbn:3161484100")
        self.assertIsNone(me.normalize_isbn("urn:uuid:1234"))
        self.assertIsNone(me.normalize_isbn("1234567890"))      # ten digits without any ISBN marker


def make_pdf(path, pages, title=None, author=None, outline=None, password=None, subject=None):
    """A PDF whose page n has no content but a distinctive width (100 + n), so pages can be told apart."""
    w = PdfWriter()
    for n in range(1, pages + 1):
        w.add_blank_page(width=100 + n, height=200)
    for label, page in (outline or []):
        w.add_outline_item(label, page)
    meta = {}
    if title:
        meta["/Title"] = title
    if author:
        meta["/Author"] = author
    if subject:
        meta["/Subject"] = subject
    if meta:
        w.add_metadata(meta)
    if password:
        w.encrypt(password)
    with open(path, "wb") as fh:
        w.write(fh)


def widths(path):
    return [int(p.mediabox.width) - 100 for p in PdfReader(path).pages]


def titles(items):
    out = []
    for it in items:
        if isinstance(it, list):
            out.append(titles(it))
        else:
            out.append(it.title)
    return out


class MergePdfTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def p(self, name):
        return os.path.join(self.dir, name)

    def run_merge(self, args, **kw):
        sources = [mp.open_source(a, n, kw.pop("password", None)) for n, a in enumerate(args, 1)]
        out = self.p("out.pdf")
        total = mp.merge_pdfs(sources, out, **kw)
        return out, total

    def test_pages_follow_in_order(self):
        make_pdf(self.p("a.pdf"), 2)
        make_pdf(self.p("b.pdf"), 3)
        out, total = self.run_merge([self.p("a.pdf"), self.p("b.pdf")])
        self.assertEqual(total, 5)
        self.assertEqual(widths(out), [1, 2, 1, 2, 3])

    def test_page_selection(self):
        make_pdf(self.p("a.pdf"), 6)
        make_pdf(self.p("b.pdf"), 4)
        out, total = self.run_merge([self.p("a.pdf") + ":1-2,5", self.p("b.pdf") + ":3-"])
        self.assertEqual(widths(out), [1, 2, 5, 3, 4])

    def test_bad_page_selection_is_an_error(self):
        make_pdf(self.p("a.pdf"), 3)
        with self.assertRaises(mp.PdfMergeError):
            mp.open_source(self.p("a.pdf") + ":2-9", 1)

    def test_file_name_with_colon_is_not_misread(self):
        name = self.p("report:2020.pdf")
        make_pdf(name, 2)
        self.assertEqual(mp.split_selection(name), (name, None))

    def test_one_bookmark_per_file_with_own_bookmarks_nested(self):
        make_pdf(self.p("a.pdf"), 2, title="Alpha", outline=[("A chapter", 1)])
        make_pdf(self.p("b.pdf"), 1)                                    # no title: file name is used
        out, _ = self.run_merge([self.p("a.pdf"), self.p("b.pdf")])
        self.assertEqual(titles(PdfReader(out).outline), ["Alpha", ["A chapter"], "b"])

    def test_keep_bookmarks_only_and_none(self):
        make_pdf(self.p("a.pdf"), 2, title="Alpha", outline=[("A chapter", 1)])
        make_pdf(self.p("b.pdf"), 1)
        out, _ = self.run_merge([self.p("a.pdf"), self.p("b.pdf")], bookmarks="own")
        self.assertEqual(titles(PdfReader(out).outline), ["A chapter"])
        out, _ = self.run_merge([self.p("a.pdf"), self.p("b.pdf")], bookmarks="none")
        self.assertEqual(PdfReader(out).outline, [])

    def test_bookmark_points_at_the_right_merged_page(self):
        make_pdf(self.p("a.pdf"), 2)
        make_pdf(self.p("b.pdf"), 3, outline=[("Second page of b", 1)])
        out, _ = self.run_merge([self.p("a.pdf"), self.p("b.pdf")])
        reader = PdfReader(out)
        nested = [i for i in reader.outline if isinstance(i, list)][0][0]
        self.assertEqual(reader.get_destination_page_number(nested), 3)   # 2 pages of a + page index 1 of b

    def test_metadata(self):
        make_pdf(self.p("a.pdf"), 1, title="Alpha", author="Ann", subject="Same")
        make_pdf(self.p("b.pdf"), 1, title="Beta", author="Bob", subject="Same")
        out, _ = self.run_merge([self.p("a.pdf"), self.p("b.pdf")])
        meta = PdfReader(out).metadata
        self.assertEqual(meta.title, "Alpha + Beta")
        self.assertEqual(meta.author, "Ann, Bob")
        self.assertEqual(meta.subject, "Same")
        out, _ = self.run_merge([self.p("a.pdf"), self.p("b.pdf")], title="Mine", author="Me")
        meta = PdfReader(out).metadata
        self.assertEqual((meta.title, meta.author), ("Mine", "Me"))

    def test_differing_subjects_are_left_out(self):
        make_pdf(self.p("a.pdf"), 1, subject="One")
        make_pdf(self.p("b.pdf"), 1, subject="Two")
        out, _ = self.run_merge([self.p("a.pdf"), self.p("b.pdf")])
        self.assertIsNone(PdfReader(out).metadata.subject)

    def test_encrypted_input_needs_the_password(self):
        make_pdf(self.p("a.pdf"), 1, password="secret")
        make_pdf(self.p("b.pdf"), 1)
        with self.assertRaises(mp.PdfMergeError):
            mp.open_source(self.p("a.pdf"), 1)
        with self.assertRaises(mp.PdfMergeError):
            mp.open_source(self.p("a.pdf"), 1, "wrong")
        out, total = self.run_merge([self.p("a.pdf"), self.p("b.pdf")], password="secret")
        self.assertEqual(total, 2)

    def test_not_a_pdf_and_missing_file(self):
        with open(self.p("x.pdf"), "wb") as fh:
            fh.write(b"this is not a pdf")
        with self.assertRaises(mp.PdfMergeError):
            mp.open_source(self.p("x.pdf"), 1)
        with self.assertRaises(mp.PdfMergeError):
            mp.open_source(self.p("missing.pdf"), 1)

    def test_no_partial_file_is_left_behind_on_failure(self):
        make_pdf(self.p("a.pdf"), 1)
        make_pdf(self.p("b.pdf"), 1)
        sources = [mp.open_source(self.p("a.pdf"), 1), mp.open_source(self.p("b.pdf"), 2)]
        with open(self.p("afile"), "w") as fh:
            fh.write("x")
        missing_dir = self.p("afile/out.pdf")          # a file where a folder is needed: cannot be written
        with self.assertRaises(OSError):
            mp.merge_pdfs(sources, missing_dir)
        self.assertFalse(os.path.exists(missing_dir + ".part"))

    def test_command_line_refuses_to_overwrite_an_input_and_merges(self):
        make_pdf(self.p("a.pdf"), 1)
        make_pdf(self.p("b.pdf"), 2)
        with self.assertRaises(SystemExit):
            mp.merge_pdfs_main([self.p("a.pdf"), self.p("b.pdf"), "-o", self.p("a.pdf")])
        self.assertEqual(mp.merge_pdfs_main([self.p("a.pdf"), self.p("b.pdf"), "-o", self.p("m.pdf")]), 0)
        self.assertEqual(len(PdfReader(self.p("m.pdf")).pages), 3)
        with self.assertRaises(SystemExit):                              # exists, no terminal, no --force
            mp.merge_pdfs_main([self.p("a.pdf"), self.p("b.pdf"), "-o", self.p("m.pdf")])
        self.assertEqual(mp.merge_pdfs_main([self.p("a.pdf"), self.p("b.pdf"), "-o", self.p("m.pdf"), "--force"]), 0)

    def test_natural_order(self):
        names = ["part 10.pdf", "part 2.pdf", "part 1.pdf"]
        self.assertEqual(sorted(names, key=mp.natural_key), ["part 1.pdf", "part 2.pdf", "part 10.pdf"])


# =============================================================================== unlock-pdfs

def make_locked(path, user="", owner="owner-pw", pages=2):
    pdf = pikepdf.new()
    for _ in range(pages):
        pdf.add_blank_page(page_size=(100, 100))
    pdf.save(path, encryption=pikepdf.Encryption(user=user, owner=owner,
                                                 allow=pikepdf.Permissions(extract=False, print_lowres=False)))


class UnlockTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self.addCleanup(self._tmp.cleanup)
        self.out = os.path.join(self.dir, "unlocked")

    def p(self, name):
        return os.path.join(self.dir, name)

    def run_unlock(self, *args):
        code, _ = quiet(bt.unlock_pdfs_main, list(args) + ["-o", self.out, "--no-prompt"])
        return code

    def test_owner_password_only_needs_no_password(self):
        make_locked(self.p("a.pdf"))
        self.assertEqual(self.run_unlock(self.p("a.pdf"), "--no-sidecar"), 0)
        with pikepdf.open(os.path.join(self.out, "a_unlocked.pdf")) as pdf:
            self.assertFalse(pdf.is_encrypted)
            self.assertEqual(len(pdf.pages), 2)
        with pikepdf.open(self.p("a.pdf")) as original:          # the original stays as it was
            self.assertTrue(original.is_encrypted)

    def test_open_password_is_required_and_a_chain_is_tried_in_order(self):
        make_locked(self.p("s.pdf"), user="pw")
        self.assertEqual(self.run_unlock(self.p("s.pdf"), "--no-sidecar"), 1)
        self.assertEqual(self.run_unlock(self.p("s.pdf"), "--no-sidecar", "-p", "wrong"), 1)
        self.assertEqual(self.run_unlock(self.p("s.pdf"), "--no-sidecar", "-p", "wrong", "-p", "pw"), 0)
        with pikepdf.open(os.path.join(self.out, "s_unlocked.pdf")) as pdf:
            self.assertFalse(pdf.is_encrypted)

    def test_sidecar_password_file(self):
        make_locked(self.p("s.pdf"), user="pw")
        with open(self.p("s.txt"), "w", encoding="utf-8") as fh:
            fh.write("nope\npw\n")
        self.assertEqual(self.run_unlock(self.p("s.pdf")), 0)
        self.assertEqual(self.run_unlock(self.p("s.pdf"), "--no-sidecar", "--on-exists", "skip"), 0)  # skipped

    def test_output_folder_inside_the_input_folder_is_not_scanned_again(self):
        make_locked(self.p("a.pdf"))
        self.assertEqual(self.run_unlock(self.dir, "--no-sidecar"), 0)
        self.assertEqual(self.run_unlock(self.dir, "--no-sidecar"), 0)
        names = sorted(os.listdir(self.out))
        self.assertEqual(names, ["a_unlocked.pdf", "a_unlocked_1.pdf"])      # never "a_unlocked_unlocked"

    def test_dry_run_writes_nothing_and_a_non_pdf_is_reported(self):
        make_locked(self.p("a.pdf"))
        self.assertEqual(self.run_unlock(self.p("a.pdf"), "--no-sidecar", "--dry-run"), 0)
        self.assertFalse(os.path.exists(self.out))
        with open(self.p("bad.pdf"), "wb") as fh:
            fh.write(b"not a pdf")
        self.assertEqual(self.run_unlock(self.p("bad.pdf"), "--no-sidecar"), 1)


class MergePdfPasswordTest(unittest.TestCase):
    def test_password_list_and_password_file_in_merge_pdfs(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.pdf"), os.path.join(d, "b.pdf")
            make_locked(a, user="pw")
            make_pdf(b, 1)
            src = mp.open_source(a, 1, ["bad", "pw"])
            self.assertEqual(len(src.pages), 2)
            with self.assertRaises(mp.PdfMergeError):
                mp.open_source(a, 1, ["bad"])
            pwfile = os.path.join(d, "pw.txt")
            with open(pwfile, "w", encoding="utf-8") as fh:
                fh.write("bad\npw\n")
            code, _ = quiet(mp.merge_pdfs_main, [a, b, "-o", os.path.join(d, "m.pdf"), "--password-file", pwfile])
            self.assertEqual(code, 0)
            self.assertEqual(len(PdfReader(os.path.join(d, "m.pdf")).pages), 3)

    def test_owner_only_protected_pdf_merges_without_a_password(self):
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.pdf"), os.path.join(d, "b.pdf")
            make_locked(a)
            make_pdf(b, 1)
            code, _ = quiet(mp.merge_pdfs_main, [a, b, "-o", os.path.join(d, "m.pdf")])
            self.assertEqual(code, 0)


# =============================================================================== rename-epubs

class RenameTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self.addCleanup(self._tmp.cleanup)

    def book(self, name, title, author=None):
        extra = f"<dc:creator>{author}</dc:creator>" if author else ""
        make_epub(os.path.join(self.dir, name), title, extra_meta=extra)

    def names(self):
        return sorted(os.listdir(self.dir))

    def rename(self, *args):
        code, out = quiet(bt.rename_epubs_main, list(args) + [self.dir])
        return code, out

    def test_title_only_and_illegal_characters(self):
        self.book("x1.epub", "Dune: Messiah?")
        self.assertEqual(self.rename()[0], 0)
        self.assertEqual(self.names(), ["Dune - Messiah.epub"])

    def test_author_modes(self):
        self.book("x1.epub", "Dune", "Frank Herbert")
        self.book("x2.epub", "Emma", "Jane Austen")
        self.rename("--author")
        self.assertEqual(self.names(), ["Dune - Frank Herbert.epub", "Emma - Jane Austen.epub"])
        self.rename("--author-first")
        self.assertEqual(self.names(), ["Frank Herbert - Dune.epub", "Jane Austen - Emma.epub"])

    def test_clashing_titles_get_a_number_and_dry_run_changes_nothing(self):
        self.book("x1.epub", "Same")
        self.book("x2.epub", "Same")
        before = self.names()
        code, out = self.rename("--dry-run")
        self.assertEqual(self.names(), before)
        self.assertIn("WOULD RENAME", out)
        self.rename()
        self.assertEqual(self.names(), ["Same (2).epub", "Same.epub"])

    def test_unreadable_file_is_skipped_and_the_rest_is_renamed(self):
        with open(os.path.join(self.dir, "broken.epub"), "wb") as fh:
            fh.write(b"not a zip")
        self.book("x1.epub", "Good")
        code, out = self.rename()
        self.assertEqual(code, 0)
        self.assertIn("SKIP  broken.epub", out)
        self.assertEqual(self.names(), ["Good.epub", "broken.epub"])

    def test_missing_folder(self):
        code, _ = quiet(bt.rename_epubs_main, [os.path.join(self.dir, "nope")])
        self.assertEqual(code, 2)


# =============================================================================== the combined command

class DispatcherTest(unittest.TestCase):
    def test_help_unknown_command_and_routing(self):
        code, out = quiet(bt.main, [])
        self.assertEqual(code, 0)
        for name in ("merge-epubs", "merge-pdfs", "unlock-pdfs", "rename-epubs", "serve"):
            self.assertIn(name, out)
        code, _ = quiet(bt.main, ["merge-epub"])
        self.assertEqual(code, 2)
        with tempfile.TemporaryDirectory() as d:
            code, out = quiet(bt.main, ["rename-epubs", "--dry-run", d])
            self.assertEqual(code, 0)
            self.assertIn("No .epub files found", out)

    def test_each_command_has_help(self):
        for name in ("merge-epubs", "merge-pdfs", "unlock-pdfs", "rename-epubs", "serve"):
            with self.assertRaises(SystemExit) as ctx:
                quiet(bt.main, [name, "--help"])
            self.assertEqual(ctx.exception.code, 0)


# =============================================================================== merging a whole folder

class FolderMergeTest(unittest.TestCase):
    NAMES = ["part 10", "part 2", "part 1"]

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.dir = self._tmp.name
        self.addCleanup(self._tmp.cleanup)
        self.old_cwd = os.getcwd()
        self.addCleanup(os.chdir, self.old_cwd)

    def p(self, *parts):
        return os.path.join(self.dir, *parts)

    def touch(self, *parts):
        path = self.p(*parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "wb").close()
        return path

    def base(self, paths):
        return [os.path.basename(x) for x in paths]

    # -- ordering --------------------------------------------------------------------------------
    def test_natural_order_counts_numbers_as_numbers(self):
        for n in self.NAMES:
            self.touch(n + ".pdf")
        found = me.files_in_folder(self.dir, ".pdf", "natural")
        self.assertEqual(self.base(found), ["part 1.pdf", "part 2.pdf", "part 10.pdf"])

    def test_name_order_is_plain_alphabetical(self):
        for n in self.NAMES:
            self.touch(n + ".pdf")
        found = me.files_in_folder(self.dir, ".pdf", "name")
        self.assertEqual(self.base(found), ["part 1.pdf", "part 10.pdf", "part 2.pdf"])

    def test_reverse_and_letter_case_and_leading_zeros(self):
        for n in ("B 02.pdf", "a 10.pdf", "A 2.pdf", "b 01.pdf"):
            self.touch(n)
        self.assertEqual(self.base(me.files_in_folder(self.dir, ".pdf", "natural")),
                         ["A 2.pdf", "a 10.pdf", "b 01.pdf", "B 02.pdf"])
        self.assertEqual(self.base(me.files_in_folder(self.dir, ".pdf", "natural", reverse=True)),
                         ["B 02.pdf", "b 01.pdf", "a 10.pdf", "A 2.pdf"])

    # -- what is picked up ----------------------------------------------------------------------
    def test_only_the_right_type_no_hidden_files_no_subfolders_and_not_the_output(self):
        self.touch("a.pdf")
        self.touch("B.PDF")                      # the extension is not case sensitive
        self.touch("notes.txt")
        self.touch("book.epub")
        self.touch("._a.pdf")                    # macOS leftovers
        self.touch(".hidden.pdf")
        self.touch("sub", "inner.pdf")           # sub-folders are not entered
        self.touch("merged.pdf")                 # the output of an earlier run
        found = me.files_in_folder(self.dir, ".pdf", "natural", skip=self.p("merged.pdf"))
        self.assertEqual(self.base(found), ["a.pdf", "B.PDF"])

    def test_unreadable_folder_is_a_clear_error(self):
        with self.assertRaises(ValueError):
            me.files_in_folder(self.p("missing"), ".pdf")

    def test_explicit_files_keep_their_place_and_a_folder_expands_in_between(self):
        for n in ("b 1.pdf", "b 2.pdf"):
            self.touch("dir", n)
        last = self.touch("z.pdf")
        first = self.touch("y.pdf")
        files, expanded = me.gather_inputs([last, self.p("dir"), first], ".pdf")
        self.assertTrue(expanded)
        self.assertEqual(self.base(files), ["z.pdf", "b 1.pdf", "b 2.pdf", "y.pdf"])
        files, expanded = me.gather_inputs([last, first], ".pdf")
        self.assertFalse(expanded)
        self.assertEqual(files, [last, first])

    def test_wildcard_patterns_are_expanded_and_sorted(self):
        for n in ("v10.epub", "v2.epub", "v1.epub", "other.epub"):
            self.touch(n)
        files, expanded = me.gather_inputs([self.p("v*.epub")], ".epub")
        self.assertTrue(expanded)
        self.assertEqual(self.base(files), ["v1.epub", "v2.epub", "v10.epub"])
        with self.assertRaises(ValueError):
            me.gather_inputs([self.p("nothing*.epub")], ".epub")

    def test_nothing_named_means_the_current_folder(self):
        self.touch("b 2.epub")
        self.touch("b 10.epub")
        os.chdir(self.dir)
        files, expanded = me.gather_inputs([], ".epub")
        self.assertTrue(expanded)
        self.assertEqual(files, ["b 2.epub", "b 10.epub"])

    # -- the two commands, start to finish --------------------------------------------------------
    def make_epub_folder(self):
        folder = self.p("books")
        os.makedirs(folder)
        for name, title in (("book 10.epub", "Ten"), ("book 2.epub", "Two"), ("book 1.epub", "One")):
            make_epub(os.path.join(folder, name), title)
        return folder

    def test_merge_epubs_folder_in_number_order_and_in_name_order(self):
        folder = self.make_epub_folder()
        out = self.p("m.epub")
        code, _ = quiet(me.merge_epubs_main, [folder, "-o", out, "--yes"])
        self.assertEqual(code, 0)
        self.assertEqual(self.book_order(out), ["One", "Two", "Ten"])
        code, _ = quiet(me.merge_epubs_main, [folder, "-o", out, "--sort", "name", "--force"])
        self.assertEqual(code, 0)
        self.assertEqual(self.book_order(out), ["One", "Ten", "Two"])
        code, _ = quiet(me.merge_epubs_main, [folder, "-o", out, "--reverse", "--force"])
        self.assertEqual(self.book_order(out), ["Ten", "Two", "One"])

    @staticmethod
    def book_order(path):
        """The books of a merged EPUB, in the order of its table of contents."""
        ncx = ET.fromstring(zipfile.ZipFile(path).read("OEBPS/toc.ncx"))
        navmap = ncx.find(f".//{NCX_NS}navMap")
        return [p.find(f"{NCX_NS}navLabel/{NCX_NS}text").text for p in navmap.findall(f"{NCX_NS}navPoint")]

    def test_merge_epubs_in_the_current_folder_never_eats_its_own_output(self):
        folder = self.make_epub_folder()
        os.chdir(folder)
        self.assertEqual(quiet(me.merge_epubs_main, ["-y"])[0], 0)           # writes merged.epub here
        code, out = quiet(me.merge_epubs_main, ["-y", "--force"])             # again: merged.epub is not an input
        self.assertEqual(code, 0)
        self.assertNotIn("merged.epub", out.split("Merging:")[0])
        self.assertEqual(self.book_order("merged.epub"), ["One", "Two", "Ten"])

    def test_merge_pdfs_folder_order_shows_in_the_bookmarks(self):
        folder = self.p("scans")
        os.makedirs(folder)
        for name, pages in (("part 10.pdf", 1), ("part 2.pdf", 2), ("part 1.pdf", 3)):
            make_pdf(os.path.join(folder, name), pages)
        out = self.p("m.pdf")
        self.assertEqual(quiet(mp.merge_pdfs_main, [folder, "-o", out])[0], 0)
        self.assertEqual(titles(PdfReader(out).outline), ["part 1", "part 2", "part 10"])
        self.assertEqual(len(PdfReader(out).pages), 6)
        self.assertEqual(quiet(mp.merge_pdfs_main, [folder, "-o", out, "--sort", "name", "--force"])[0], 0)
        self.assertEqual(titles(PdfReader(out).outline), ["part 1", "part 10", "part 2"])

    def test_dry_run_only_shows_the_order(self):
        folder = self.make_epub_folder()
        out = self.p("m.epub")
        code, text = quiet(me.merge_epubs_main, [folder, "-o", out, "--dry-run"])
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(out))
        self.assertLess(text.index("book 1.epub"), text.index("book 2.epub"))
        self.assertLess(text.index("book 2.epub"), text.index("book 10.epub"))
        self.assertIn("nothing was merged", text)

    def test_a_folder_with_fewer_than_two_files_is_a_clear_error(self):
        os.makedirs(self.p("one"))
        make_pdf(self.p("one", "only.pdf"), 1)
        with self.assertRaises(SystemExit) as ctx:
            quiet(mp.merge_pdfs_main, [self.p("one"), "-o", self.p("m.pdf")])
        self.assertEqual(ctx.exception.code, 2)
        self.assertFalse(os.path.exists(self.p("m.pdf")))


# =============================================================================== short titles for merged books

class MergedTitleTest(unittest.TestCase):
    def test_a_long_series_gets_the_series_name_not_a_list_of_titles(self):
        vols = [f"Saga, Vol. {n}" for n in range(1, 101)]
        self.assertEqual(me.merged_title(vols), "Saga")
        self.assertEqual(me.merged_title([f"Saga {n:03d}" for n in range(1, 101)]), "Saga")
        self.assertEqual(me.merged_title([f"Saga - Volume {n}: Something {n}" for n in (1, 2, 3)]), "Saga")
        self.assertEqual(me.merged_title(["Harry Potter and the Philosopher's Stone",
                                          "Harry Potter and the Chamber of Secrets"]), "Harry Potter")

    def test_words_like_the_or_volume_alone_are_not_a_name(self):
        self.assertEqual(me.merged_title(["The Hobbit", "The Lord of the Rings"]),
                         "The Hobbit + The Lord of the Rings")
        self.assertEqual(me.merged_title(["Volume 1", "Volume 2"]), "Volume 1 + Volume 2")
        self.assertIsNone(me.common_title_start(["Volume 1", "Volume 2", "Volume 3"]))

    def test_one_title_two_titles_and_many_titles_without_a_common_name(self):
        self.assertEqual(me.merged_title(["Dune", "Dune"]), "Dune")
        self.assertEqual(me.merged_title(["Emma", "Persuasion"]), "Emma + Persuasion")
        many = [f"Unrelated {chr(65 + n)}{'x' * n}" for n in range(1)] + ["Emma", "Persuasion", "Dracula"]
        self.assertEqual(me.merged_title(many), "Unrelated A and 3 more")
        self.assertEqual(me.merged_title(many, folder_name="My Shelf"), "My Shelf")
        self.assertLess(len(me.merged_title([f"Chapter {n}" for n in range(1, 101)], "Saga")), 10)

    def test_folder_name_is_only_used_when_everything_came_from_one_folder(self):
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, "Saga"))
            os.makedirs(os.path.join(d, "Other"))
            a, b = os.path.join(d, "Saga", "a.pdf"), os.path.join(d, "Saga", "b.pdf")
            c = os.path.join(d, "Other", "c.pdf")
            self.assertEqual(me.folder_name_of([a, b], True), "Saga")
            self.assertEqual(me.folder_name_of([a, b + ":1-2"], True), "Saga")
            self.assertIsNone(me.folder_name_of([a, c], True))
            self.assertIsNone(me.folder_name_of([a, b], False))

    def test_merged_epub_of_100_volumes_has_a_short_title_and_no_giant_description(self):
        with tempfile.TemporaryDirectory() as d:
            books = []
            try:
                for n in range(1, 101):
                    path = os.path.join(d, f"v{n}.epub")
                    make_epub(path, f"Saga, Vol. {n}", chapters=1, description=f"What happens in volume {n}.")
                    books.append(me.Book(path, n))
                out = os.path.join(d, "all.epub")
                quiet(me.merge_epubs, books, out)
            finally:
                for b in books:
                    b.zf.close()
            opf = zipfile.ZipFile(out).read("OEBPS/content.opf").decode()
        self.assertIn("<dc:title>Saga</dc:title>", opf)
        self.assertNotIn("<dc:description>", opf)
        self.assertLess(len(opf.split("<manifest>")[0]), 1500)          # the header of the book stays small

    def test_up_to_three_different_descriptions_are_still_combined(self):
        with tempfile.TemporaryDirectory() as d:
            books = []
            try:
                for n in (1, 2, 3):
                    path = os.path.join(d, f"v{n}.epub")
                    make_epub(path, f"Title {n}", chapters=1, description=f"Story {n}.")
                    books.append(me.Book(path, n))
                self.assertEqual(me.combine_descriptions(books, ["T1", "T2", "T3"]), "T1: Story 1.\n\nT2: Story 2.\n\nT3: Story 3.")
                path = os.path.join(d, "v4.epub")
                make_epub(path, "Title 4", chapters=1, description="Story 4.")
                books.append(me.Book(path, 4))
                self.assertEqual(me.combine_descriptions(books, list("ABCD")), "")
            finally:
                for b in books:
                    b.zf.close()

    def test_merged_pdf_title_and_author_stay_short(self):
        with tempfile.TemporaryDirectory() as d:
            sources = []
            for n in range(1, 11):
                path = os.path.join(d, f"Saga {n:02d}.pdf")
                make_pdf(path, 1, author=f"Author {n}")
                sources.append(mp.open_source(path, n))
            info = mp.combined_info(sources, None, None)
            self.assertEqual(info["/Title"], "Saga")
            self.assertEqual(info["/Author"], "Author 1 et al.")
            self.assertEqual(mp.combined_info(sources, "Mine", "Me")["/Title"], "Mine")
            out = os.path.join(d, "m.pdf")
            self.assertEqual(quiet(mp.merge_pdfs_main, [d, "-o", out, "--yes"])[0], 0)
            self.assertEqual(PdfReader(out).metadata.title, "Saga")

    def test_merge_pdfs_of_unrelated_files_in_a_folder_is_named_after_the_folder(self):
        with tempfile.TemporaryDirectory() as d:
            folder = os.path.join(d, "Reading Pile")
            os.makedirs(folder)
            for name in ("alpha", "beta", "gamma", "delta"):
                make_pdf(os.path.join(folder, name + ".pdf"), 1)
            out = os.path.join(d, "m.pdf")
            self.assertEqual(quiet(mp.merge_pdfs_main, [folder, "-o", out, "-y"])[0], 0)
            self.assertEqual(PdfReader(out).metadata.title, "Reading Pile")


if __name__ == "__main__":
    unittest.main()
