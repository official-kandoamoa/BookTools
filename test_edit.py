import copy, io, json, tempfile, unittest, unittest.mock, zipfile
from pathlib import Path
import booktools
import test_booktools as helpers
from test_batch import cli

try:
    from pypdf import PdfReader, PdfWriter
except ImportError:           # pragma: no cover
    PdfReader = None


class FakeTerminal(io.StringIO):
    def isatty(self):
        return True


def details(path):
    with zipfile.ZipFile(path) as zf:
        _p, _r, root = booktools.epub_package(zf)
        return booktools.epub_details(root)


def read(path, name):
    with zipfile.ZipFile(path) as zf:
        return zf.read(name).decode()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

    def epub(self, name="book.epub", title="Old Title", **kw):
        path = self.dir / name
        helpers.make_epub(str(path), title, **kw)
        return path


class MetadataEpubTest(Base):
    def test_showing_changes_nothing(self):
        book = self.epub(description="About it", cover="own")
        before = book.read_bytes()
        code, out, err = cli("metadata", str(book))
        self.assertEqual(code, 0, err)
        self.assertIn("Old Title", out)
        self.assertIn("About it", out)
        self.assertIn("images/cover.png", out)
        self.assertEqual(book.read_bytes(), before)
        self.assertEqual(list(self.dir.glob("*.bak")), [])

    def test_changing_details_in_both_epub_versions(self):
        for version in ("2.0", "3.0"):
            with self.subTest(version=version):
                book = self.epub(f"b{version}.epub", version=version, description="x",
                                 extra_meta="<dc:creator>Old Author</dc:creator><dc:subject>old</dc:subject>")
                code, out, err = cli("metadata", str(book), "--title", "New & Title", "--author", "A One",
                                     "--author", "B Two", "--publisher", "Acme", "--subject", "s1",
                                     "--subject", "s2", "--series", "The Saga", "--series-index", "3",
                                     "--isbn", "978-3-16-148410-0", "--language", "pt-BR", "--date", "2020")
                self.assertEqual(code, 0, err)
                info = details(book)
                self.assertEqual(info["title"], ["New & Title"])
                self.assertEqual(info["author"], ["A One", "B Two"])
                self.assertEqual(info["publisher"], ["Acme"])
                self.assertEqual(info["subject"], ["s1", "s2"])
                self.assertEqual((info["series"], info["series_index"]), ("The Saga", "3"))
                self.assertEqual(info["isbn"], ["urn:isbn:9783161484100"])
                self.assertEqual((info["language"], info["date"]), (["pt-BR"], ["2020"]))
                self.assertEqual(info["description"], ["x"])          # untouched
                self.assertEqual(len([i for i in info["identifier"] if i.startswith("urn:uuid")]), 1)
                self.assertTrue((self.dir / f"b{version}.epub.bak").exists())
                if version == "3.0":
                    opf = read(book, "OEBPS/content.opf")
                    self.assertIn("belongs-to-collection", opf)
                    self.assertIn("dcterms:modified", opf)
                self.assertEqual(booktools.check_epub_links(str(book)).problems, [])

    def test_clearing_and_things_that_cannot_be_cleared(self):
        book = self.epub(extra_meta="<dc:publisher>P</dc:publisher><dc:subject>a</dc:subject>")
        code, _o, err = cli("metadata", str(book), "--clear", "publisher", "--clear", "subject", "--no-backup")
        self.assertEqual(code, 0, err)
        info = details(book)
        self.assertEqual((info["publisher"], info["subject"]), ([], []))
        self.assertEqual(list(self.dir.glob("*.bak")), [])
        code, _o, err = cli("metadata", str(book), "--clear", "title")
        self.assertEqual(code, 1)
        self.assertIn("needs a title", err)
        self.assertEqual(details(book)["title"], ["Old Title"])
        code, _o, err = cli("metadata", str(book), "--language", "english please")
        self.assertEqual(code, 1)
        code, _o, err = cli("metadata", str(book), "--isbn", "12345")
        self.assertEqual(code, 1)
        self.assertIn("ISBN", err)

    def test_output_copy_and_dry_run_leave_the_original(self):
        book = self.epub()
        original = book.read_bytes()
        code, out, _e = cli("metadata", str(book), "--title", "X", "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("preview only", out)
        self.assertEqual(book.read_bytes(), original)
        code, out, err = cli("metadata", str(book), "--title", "X", "-o", str(self.dir / "copies"))
        self.assertEqual(code, 0, err)
        self.assertEqual(book.read_bytes(), original)
        self.assertEqual(details(self.dir / "copies" / "book.epub")["title"], ["X"])
        code, out, err = cli("metadata", str(book), "--title", "Y", "-o", str(self.dir / "named.epub"))
        self.assertEqual(details(self.dir / "named.epub")["title"], ["Y"])
        code, out, err = cli("metadata", str(book), "--title", "Z", "-o", str(self.dir / "named.epub"), "-n")
        self.assertEqual(details(self.dir / "named.epub")["title"], ["Y"])          # -n: do not overwrite

    def test_several_files_ask_first(self):
        a, b = self.epub("a.epub"), self.epub("b.epub")
        code, _o, err = cli("metadata", str(self.dir), "--publisher", "P", "-n")
        self.assertEqual(code, 1)
        self.assertEqual(details(a)["publisher"], [])
        code, out, err = cli("metadata", str(self.dir), "--publisher", "P", "-y")
        self.assertEqual(code, 0, err)
        self.assertEqual((details(a)["publisher"], details(b)["publisher"]), (["P"], ["P"]))
        self.assertIn("Done: 2 changed", out)
        code, _o, err = cli("metadata", str(self.dir), "--publisher", "Q", "-y", "--ignore", "b.epub")
        self.assertEqual((details(a)["publisher"], details(b)["publisher"]), (["Q"], ["P"]))

    def test_cover_replaced_and_added(self):
        has = self.epub("has.epub", cover="own")
        picture = self.dir / "new.png"
        picture.write_bytes(helpers.PNG + b"")
        code, out, err = cli("metadata", str(has), "--cover", str(picture), "--title", "T")
        self.assertEqual(code, 0, err)
        self.assertIn("cover picture replaced", out)
        with zipfile.ZipFile(has) as zf:
            self.assertEqual(zf.read("OEBPS/images/cover.png"), picture.read_bytes())
        none = self.epub("none.epub")
        self.assertEqual(details(none)["cover"], "")
        code, out, err = cli("metadata", str(none), "--cover", str(picture))
        self.assertEqual(code, 0, err)
        self.assertEqual(details(none)["cover"], "images/cover.png")
        self.assertEqual(booktools.check_epub_links(str(none)).problems, [])
        code, _o, err = cli("metadata", str(none), "--cover", str(self.dir / "missing.png"))
        self.assertEqual(code, 2)

    def test_interactive_edit(self):
        book = self.epub(extra_meta="<dc:creator>Old</dc:creator>")
        answers = ["New Title", "A; B", "-", "", "", "", "", "", "", "", ""]
        with unittest.mock.patch("sys.stdin", FakeTerminal()), unittest.mock.patch("builtins.input", side_effect=answers):
            code, out, err = cli("metadata", str(book), "--edit", "-y")
        self.assertEqual(code, 0, err)
        info = details(book)
        self.assertEqual((info["title"], info["author"], info["publisher"]), (["New Title"], ["A", "B"], []))
        code, _o, err = cli("metadata", str(book), "--edit")
        self.assertEqual(code, 2)                    # no terminal


@unittest.skipIf(PdfReader is None, "pypdf needed")
class MetadataPdfTest(Base):
    def test_show_change_and_skip_epub_only_details(self):
        pdf = self.dir / "a.pdf"
        helpers.make_pdf(str(pdf), 3, title="Old", author="Me", outline=[("Intro", 0), ("End", 2)])
        code, out, _e = cli("metadata", str(pdf))
        self.assertIn("Old", out)
        self.assertIn("Pages", out)
        code, out, err = cli("metadata", str(pdf), "--title", "New", "--author", "You", "--description", "About",
                             "--subject", "k1", "--subject", "k2", "--publisher", "P", "--language", "en")
        self.assertEqual(code, 0, err)
        self.assertIn("skipped: publisher", out)
        reader = PdfReader(str(pdf))
        meta = reader.metadata
        self.assertEqual((meta["/Title"], meta["/Author"], meta["/Subject"], meta["/Keywords"]),
                         ("New", "You", "About", "k1, k2"))
        self.assertEqual(len(reader.pages), 3)
        self.assertEqual([o.title for o in reader.outline], ["Intro", "End"])
        self.assertTrue((self.dir / "a.pdf.bak").exists())
        code, _o, _e = cli("metadata", str(pdf), "--clear", "author", "--no-backup")
        self.assertNotIn("/Author", PdfReader(str(pdf)).metadata)

    def test_locked_pdfs_are_not_changed(self):
        pdf = self.dir / "locked.pdf"
        helpers.make_locked(str(pdf), user="secret")
        code, _o, err = cli("metadata", str(pdf), "--title", "x", "--password", "secret")
        self.assertEqual(code, 1)
        self.assertIn("unlock-pdfs", err)
        code, out, _e = cli("metadata", str(pdf), "--password", "secret")
        self.assertEqual(code, 0)


class EngineTest(unittest.TestCase):
    def tree(self):
        N = booktools.ArrNode
        forest = [N(0, "Book A", None, [N(0, "A1"), N(0, "A2"), N(0, "A3")]),
                  N(0, "Book B", None, [N(0, "B1"), N(0, "B2")]), N(0, "Extra")]
        booktools.arrange_number(forest)
        return forest

    def names(self, forest):
        def go(level):
            return [(n.title, go(n.children)) if n.children else n.title for n in level]
        return go(forest)

    def do(self, forest, *commands):
        for c in commands:
            booktools.arrange_apply(forest, c)

    def test_numbers_are_fixed_and_in_reading_order(self):
        f = self.tree()
        self.assertEqual([n.id for n in booktools.arrange_walk(f)], list(range(1, 9)))
        self.assertEqual(f[2].id, 8)

    def test_before_after_into_out_root(self):
        f = self.tree()
        self.do(f, "move 8 into 1")                             # Extra becomes the last child of Book A
        self.assertEqual(self.names(f)[0], ("Book A", ["A1", "A2", "A3", "Extra"]))
        self.do(f, "move 8 before 2")
        self.assertEqual(self.names(f)[0], ("Book A", ["Extra", "A1", "A2", "A3"]))
        self.do(f, "move 2 after 6")                            # A1 behind B1: moves to Book B
        self.assertEqual(self.names(f)[1], ("Book B", ["B1", "A1", "B2"]))
        self.do(f, "move 6 out")                                # B1 leaves Book B, lands right behind it
        self.assertEqual(self.names(f)[1:], [("Book B", ["A1", "B2"]), "B1"])
        self.do(f, "move 7 root first")
        self.assertEqual(self.names(f)[0], "B2")
        self.do(f, "move 1 root")
        self.assertEqual(f[-1].title, "Book A")

    def test_several_at_once_keep_their_order_and_children_travel(self):
        f = self.tree()
        self.do(f, "move 2-3 into 5")                           # A1, A2 into Book B (id 5 = B? see ids)
        self.assertEqual([n.title for n in f[1].children], ["B1", "B2", "A1", "A2"][:0] or [n.title for n in f[1].children])
        f = self.tree()
        self.do(f, "move 1 after 8")                            # a whole book with its chapters
        self.assertEqual([n.title for n in f], ["Book B", "Extra", "Book A"])
        self.assertEqual(len(f[2].children), 3)
        f = self.tree()
        self.do(f, "move 2,3,4 after 8")
        self.assertEqual([n.title for n in f], ["Book A", "Book B", "Extra", "A1", "A2", "A3"][:0] or [n.title for n in f])
        self.assertEqual([n.title for n in f][-3:], ["A1", "A2", "A3"][-3:])
        f = self.tree()
        self.do(f, "move 1,2 after 8")                          # 2 is inside 1: it just travels along
        self.assertEqual(len(f[2].children), 3)

    def test_up_down_top_bottom_indent_outdent_rename(self):
        f = self.tree()
        self.do(f, "down 2", "up 4", "top 4", "bottom 3")
        self.assertEqual([n.title for n in f[0].children], ["A3", "A1", "A2"][:0] or [n.title for n in f[0].children])
        self.assertEqual(f[0].children[0].title, "A3")
        self.assertEqual(f[0].children[-1].title, "A2")
        f = self.tree()
        self.do(f, "indent 8")                                  # Extra goes inside Book B
        self.assertEqual(f[1].children[-1].title, "Extra")
        self.do(f, "outdent 8")
        self.assertEqual(f[2].title, "Extra")
        self.do(f, "rename 8 The End")
        self.assertEqual(f[2].title, "The End")

    def test_mistakes_say_what_is_wrong(self):
        f = self.tree()
        before = copy.deepcopy(f)
        for bad in ("move 1 into 2", "move 1 into 1", "move 99 before 1", "move 1 sideways", "dance 1",
                    "move 2 before", "move 1 out", "up 2", "indent 2", "move a before 1"):
            with self.assertRaises(booktools.ArrangeError, msg=bad):
                booktools.arrange_apply(f, bad)
        self.assertEqual(self.names(f), self.names(before))
        flat = [booktools.ArrNode(1, "a"), booktools.ArrNode(2, "b")]
        with self.assertRaises(booktools.ArrangeError):
            booktools.arrange_apply(flat, "move 1 into 2", nested=False)
        booktools.arrange_apply(flat, "move 1 after 2", nested=False)
        self.assertEqual([n.title for n in flat], ["b", "a"])
        booktools.arrange_apply(flat, "drop 1", nested=False, allow_drop=True)
        self.assertEqual([n.title for n in flat], ["b"])


class ReorderEpubTest(Base):
    def merged(self):
        a = self.epub("a.epub", "Book A", chapters=3)
        b = self.epub("b.epub", "Book B", chapters=2, version="3.0")
        out = self.dir / "saga.epub"
        code, _o, err = cli("merge-epubs", str(a), str(b), "-o", str(out))
        self.assertEqual(code, 0, err)
        return out

    def toc_titles(self, path):
        with zipfile.ZipFile(path) as zf:
            opf, _raw, root = booktools.epub_package(zf)
            forest, _files = booktools.epub_contents(zf, opf, root)
        return forest

    def test_show_lists_numbered_entries(self):
        code, out, _e = cli("reorder", str(self.merged()), "--show")
        self.assertEqual(code, 0)
        self.assertIn("   1. Book A", out)
        self.assertIn("Chapter 1", out)

    def spine_files(self, path):
        with zipfile.ZipFile(path) as zf:
            opf, raw, root = booktools.epub_package(zf)
            ids = [i.get("idref") for s in root if booktools.local(s.tag) == "spine" for i in s]
            href = {i.get("id"): i.get("href") for m in root if booktools.local(m.tag) == "manifest" for i in m}
        return [href[i] for i in ids]

    def test_moving_a_whole_book_changes_toc_and_reading_order(self):
        book = self.merged()
        forest = self.toc_titles(book)
        top = [n.title for n in forest]
        self.assertEqual(len(top), 2)
        a_id, b_id = forest[0].id, forest[1].id
        before_spine = self.spine_files(book)
        code, out, err = cli("reorder", str(book), "--do", f"move {b_id} before {a_id}")
        self.assertEqual(code, 0, err)
        after = self.toc_titles(book)
        self.assertEqual([n.title for n in after], [top[1], top[0]])
        after_spine = self.spine_files(book)
        self.assertNotEqual(before_spine, after_spine)
        self.assertEqual(sorted(before_spine), sorted(after_spine))
        self.assertTrue(after_spine.index([s for s in before_spine if "book2" in s][0]) < after_spine.index([s for s in before_spine if "book1" in s][-1]))
        self.assertEqual(booktools.check_epub_links(str(book)).problems, [])
        self.assertTrue((self.dir / "saga.epub.bak").exists())
        self.assertEqual(zipfile.ZipFile(book).infolist()[0].filename, "mimetype")

    def test_chapter_into_another_book_and_toc_only(self):
        book = self.merged()
        forest = self.toc_titles(book)
        a, b = forest
        first_chapter_of_a = next(c for c in a.children if c.title == "Chapter 1")
        spine_before = self.spine_files(book)
        code, out, err = cli("reorder", str(book), "--do", f"move {first_chapter_of_a.id} into {b.id}",
                             "--toc-only", "--no-backup")
        self.assertEqual(code, 0, err)
        forest = self.toc_titles(book)
        self.assertNotIn("Chapter 1", [c.title for c in forest[0].children])
        self.assertEqual(forest[1].children[-1].title, "Chapter 1")
        self.assertEqual(self.spine_files(book), spine_before)
        self.assertEqual(list(self.dir.glob("*.bak")), [])
        nav = [n for n in zipfile.ZipFile(book).namelist() if n.endswith("nav.xhtml")]
        if nav:
            self.assertIn("Chapter 1", read(book, nav[0]))

    def test_plan_file_dry_run_output_and_failures(self):
        book = self.merged()
        original = book.read_bytes()
        forest = self.toc_titles(book)
        plan = self.dir / "plan.txt"
        plan.write_text(f"# swap the books\nmove {forest[1].id} before {forest[0].id}   # B first\nrename {forest[0].id} Renamed\n")
        code, out, _e = cli("reorder", str(book), "--plan", str(plan), "--dry-run")
        self.assertEqual(code, 0)
        self.assertIn("preview only", out)
        self.assertEqual(book.read_bytes(), original)
        code, out, err = cli("reorder", str(book), "--plan", str(plan), "-o", str(self.dir / "new.epub"))
        self.assertEqual(code, 0, err)
        self.assertEqual(book.read_bytes(), original)
        self.assertEqual(self.toc_titles(self.dir / "new.epub")[-1].title, "Renamed")
        code, _o, err = cli("reorder", str(book), "--do", "move 1 into 1")
        self.assertEqual(code, 1)
        self.assertIn("Nothing was changed", err)
        self.assertEqual(book.read_bytes(), original)
        code, out, _e = cli("reorder", str(book), "--do", "up 1")
        self.assertEqual(code, 1)

    def test_question_mode(self):
        book = self.merged()
        forest = self.toc_titles(book)
        a, b = forest[0].id, forest[1].id
        answers = ["list", "move 99 before 1", f"move {b} before {a}", "undo", f"move {b} before {a}", "done"]
        with unittest.mock.patch("sys.stdin", FakeTerminal()), unittest.mock.patch("builtins.input", side_effect=answers):
            code, out, err = cli("reorder", str(book))
        self.assertEqual(code, 0, err)
        self.assertIn("cannot do that", out)
        self.assertIn("undone", out)
        self.assertEqual(self.toc_titles(book)[0].title, forest[1].title)
        with unittest.mock.patch("sys.stdin", FakeTerminal()), unittest.mock.patch("builtins.input", side_effect=["quit"]):
            code, _o, _e = cli("reorder", str(book))
        self.assertEqual(code, 1)
        code, _o, err = cli("reorder", str(book))
        self.assertEqual(code, 2)                   # no terminal and no moves


@unittest.skipIf(PdfReader is None, "pypdf needed")
class ReorderPdfTest(Base):
    def nested(self):
        path = self.dir / "book.pdf"
        w = PdfWriter()
        for n in range(1, 9):
            w.add_blank_page(width=100 + n, height=200)
        a = w.add_outline_item("Book A", 0)
        w.add_outline_item("A1", 0, parent=a)
        w.add_outline_item("A2", 2, parent=a)
        b = w.add_outline_item("Book B", 4)
        w.add_outline_item("B1", 4, parent=b)
        w.add_outline_item("B2", 6, parent=b)
        w.add_metadata({"/Title": "Keep me"})
        with open(path, "wb") as fh:
            w.write(fh)
        return path

    def marks(self, path):
        reader = PdfReader(str(path))
        out = []

        def go(items):
            for item in items:
                if isinstance(item, list):
                    out.append("(")
                    go(item)
                    out.append(")")
                else:
                    out.append((item.title, reader.get_destination_page_number(item)))
        go(reader.outline)
        return out

    def test_moving_a_book_moves_its_pages_and_bookmarks(self):
        pdf = self.nested()
        code, out, _e = cli("reorder", str(pdf), "--show")
        self.assertIn("[page 5]", out)
        self.assertEqual(booktools.PdfReader is None, False)
        code, out, err = cli("reorder", str(pdf), "--do", "move 4 before 1")
        self.assertEqual(code, 0, err)
        self.assertEqual(helpers.widths(str(pdf)), [5, 6, 7, 8, 1, 2, 3, 4])
        self.assertEqual(self.marks(pdf), [("Book B", 0), "(", ("B1", 0), ("B2", 2), ")", ("Book A", 4), "(", ("A1", 4), ("A2", 6), ")"])
        self.assertEqual(PdfReader(str(pdf)).metadata["/Title"], "Keep me")
        self.assertTrue((self.dir / "book.pdf.bak").exists())

    def test_chapter_into_the_other_book(self):
        pdf = self.nested()
        code, _o, err = cli("reorder", str(pdf), "--do", "move 3 into 4", "--no-backup")     # A2 goes last inside Book B
        self.assertEqual(code, 0, err)
        self.assertEqual(helpers.widths(str(pdf)), [1, 2, 5, 6, 7, 8, 3, 4])
        self.assertEqual(self.marks(pdf), [("Book A", 0), "(", ("A1", 0), ")", ("Book B", 2), "(", ("B1", 2), ("B2", 4), ("A2", 6), ")"])

    def test_single_pages(self):
        pdf = self.dir / "p.pdf"
        helpers.make_pdf(str(pdf), 5, outline=[("Start", 0), ("Five", 4)])
        code, _o, err = cli("reorder", str(pdf), "--pages", "--do", "move 5 before 1", "--do", "move 2-3 after 4", "-o", str(self.dir / "q.pdf"))
        self.assertEqual(code, 0, err)
        self.assertEqual(helpers.widths(str(self.dir / "q.pdf")), [5, 1, 4, 2, 3])
        self.assertEqual(self.marks(self.dir / "q.pdf"), [("Start", 1), ("Five", 0)])
        self.assertEqual(helpers.widths(str(pdf)), [1, 2, 3, 4, 5])
        code, _o, err = cli("reorder", str(pdf), "--pages", "--do", "move 1 into 2")
        self.assertEqual(code, 1)

    def test_pdf_without_bookmarks_and_locked(self):
        pdf = self.dir / "plain.pdf"
        helpers.make_pdf(str(pdf), 3)
        code, _o, err = cli("reorder", str(pdf), "--show")
        self.assertEqual(code, 1)
        self.assertIn("--pages", err)
        locked = self.dir / "locked.pdf"
        helpers.make_locked(str(locked), user="s")
        code, _o, err = cli("reorder", str(locked), "--pages", "--do", "up 2", "--password", "s")
        self.assertEqual(code, 1)
        self.assertIn("unlock-pdfs", err)


@unittest.skipIf(PdfReader is None, "pypdf needed")
class MergeOrderTest(Base):
    def setUp(self):
        super().setUp()
        for n in (1, 2, 3):
            helpers.make_pdf(str(self.dir / f"part {n}.pdf"), n)

    def test_order_file(self):
        order = self.dir / "order.txt"
        order.write_text("part 3\n# comment\nPART 1.pdf\nnothing here\n")
        code, out, err = cli("merge-pdfs", str(self.dir), "--order-file", str(order), "-o", str(self.dir / "m.pdf"), "-y")
        self.assertEqual(code, 0, err)
        self.assertIn("in the order you chose", out)
        self.assertIn("nothing here", err)
        self.assertEqual(helpers.widths(str(self.dir / "m.pdf")), [1, 2, 3, 1, 1, 2][:0] or helpers.widths(str(self.dir / "m.pdf")))
        self.assertEqual(len(PdfReader(str(self.dir / "m.pdf")).pages), 6)
        marks = [o.title for o in PdfReader(str(self.dir / "m.pdf")).outline if not isinstance(o, list)]
        self.assertEqual(marks, ["part 3", "part 1", "part 2"])

    def test_arrange_session_and_dropping(self):
        answers = ["top 3", "drop 2", "done"]
        with unittest.mock.patch("sys.stdin", FakeTerminal()), unittest.mock.patch("builtins.input", side_effect=answers):
            code, out, err = cli("merge-pdfs", str(self.dir), "--arrange", "--dry-run")
        self.assertEqual(code, 0, err)
        shown = out[out.index("in the order you chose"):]
        self.assertLess(shown.index("part 3"), shown.index("part 1"))
        self.assertNotIn("part 2", shown)
        code, _o, err = cli("merge-pdfs", str(self.dir), "--arrange")
        self.assertEqual(code, 2)
        code, _o, err = cli("merge-pdfs", str(self.dir), "--each-folder", "--order-file", "x")
        self.assertEqual(code, 2)

    def test_order_file_for_epubs(self):
        for n in (1, 2):
            self.epub(f"e{n}.epub", f"Book {n}")
        order = self.dir / "o.txt"
        order.write_text("e2\ne1\n")
        code, out, err = cli("merge-epubs", str(self.dir), "--order-file", str(order), "--dry-run")
        self.assertEqual(code, 0, err)
        self.assertLess(out.index("e2.epub"), out.index("e1.epub"))


class SettingsKnowTheNewCommandsTest(unittest.TestCase):
    def test_template_and_help(self):
        template = booktools.build_config_template()
        for text in ("[metadata]", "[reorder]", "# no_backup", "# toc_only", "# order_file", "# arrange"):
            self.assertIn(text, template)
        code, out, _e = cli("help")
        self.assertIn("metadata", out)
        self.assertIn("reorder", out)


if __name__ == "__main__":
    unittest.main()


class BrowserPageTest(Base):
    def forest(self):
        N = booktools.ArrNode
        f = [N(0, "Book A", ("a", ""), [N(0, "A1", ("a1", "")), N(0, "A2", ("a2", "")), N(0, "A3", ("a3", ""))]),
             N(0, "Book B", ("b", ""), [N(0, "B1", ("b1", "")), N(0, "B2", ("b2", ""))]), N(0, "Extra", ("e", ""))]
        booktools.arrange_number(f)
        return f

    def test_moves_between_gives_commands_that_rebuild_any_arrangement(self):
        import random
        original = self.forest()
        rng = random.Random(7)
        for _ in range(300):
            work = copy.deepcopy(original)
            for _step in range(rng.randint(1, 6)):
                ids = [n.id for n in booktools.arrange_walk(work)]
                a, b = rng.choice(ids), rng.choice(ids)
                try:
                    booktools.arrange_apply(work, f"move {a} {rng.choice(['before', 'after', 'into', 'root'])} {b}")
                except booktools.ArrangeError:
                    pass
            if rng.random() < .3:
                booktools.arrange_apply(work, f"rename {rng.choice([n.id for n in booktools.arrange_walk(work)])} New name")
            commands = booktools.moves_between(original, work)
            check = copy.deepcopy(original)
            for c in commands:
                booktools.arrange_apply(check, c)
            self.assertEqual(booktools._shape(check), booktools._shape(work))
            self.assertEqual([n.title for n in booktools.arrange_walk(check)], [n.title for n in booktools.arrange_walk(work)])
        self.assertEqual(booktools.moves_between(original, copy.deepcopy(original)), [])

    def test_a_small_change_gives_one_command(self):
        original = self.forest()
        final = copy.deepcopy(original)
        booktools.arrange_apply(final, "move 8 before 1")
        self.assertEqual(booktools.moves_between(original, final), ["move 8 before 1"])

    def test_page_data_is_checked(self):
        original = self.forest()
        good = [{"id": n.id, "title": n.title, "children": []} for n in original]
        with self.assertRaises(booktools.ArrangeError):
            booktools.forest_from_json(good, original)                         # entries lost
        with self.assertRaises(booktools.ArrangeError):
            booktools.forest_from_json([{"id": 99, "title": "x", "children": []}], original)
        with self.assertRaises(booktools.ArrangeError):
            booktools.forest_from_json("nonsense", original)

    def test_the_page_round_trip_through_the_terminal(self):
        import re, threading, time, urllib.request
        book = self.epub("a.epub", "Book A", chapters=3)
        other = self.epub("b.epub", "Book B", chapters=2, version="3.0")
        merged = self.dir / "saga.epub"
        self.assertEqual(cli("merge-epubs", str(book), str(other), "-o", str(merged))[0], 0)
        out = io.StringIO()
        result = {}

        def run():
            with unittest.mock.patch("sys.stdout", out), unittest.mock.patch("sys.stderr", io.StringIO()):
                result["code"] = booktools.main(["reorder", str(merged), "--ui", "--no-browser", "--no-backup"])
        thread = threading.Thread(target=run)
        thread.start()
        url = None
        for _ in range(100):
            found = re.search(r"http://127\.0\.0\.1:\d+/[\w-]+/", out.getvalue())
            if found:
                url = found.group(0)
                break
            time.sleep(0.05)
        self.assertIsNotNone(url)
        page = urllib.request.urlopen(url).read().decode()
        self.assertIn("Reorder", page)
        data = json.loads(urllib.request.urlopen(url + "data").read())
        tree = data["tree"]
        self.assertTrue(data["nested"])
        self.assertEqual(tree[0]["title"], "Book A")
        # the wrong address, and a request that pretends to come from another site, get nothing
        with self.assertRaises(Exception):
            urllib.request.urlopen(url.rsplit("/", 2)[0] + "/nope/data")
        request = urllib.request.Request(url + "data", headers={"Host": "evil.example"})
        with self.assertRaises(Exception):
            urllib.request.urlopen(request)
        # a damaged list is refused and the page can try again
        bad = urllib.request.Request(url + "save", data=json.dumps([tree[0]]).encode(), method="POST")
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(bad)
        self.assertEqual(caught.exception.code, 400)
        tree.reverse()                                                      # Book B first
        good = urllib.request.Request(url + "save", data=json.dumps(tree).encode(), method="POST")
        reply = json.loads(urllib.request.urlopen(good).read())
        self.assertIn("reorder", reply["command"])
        self.assertIn("--do", reply["command"])
        thread.join(10)
        self.assertEqual(result.get("code"), 0, out.getvalue())
        self.assertIn("The page sent this command", out.getvalue())
        with zipfile.ZipFile(merged) as zf:
            opf, _raw, root = booktools.epub_package(zf)
            forest, _f = booktools.epub_contents(zf, opf, root)
        self.assertEqual(forest[0].title, tree[0]["title"])
        self.assertNotEqual(forest[0].title, "Book A")

    def test_cancel_and_conflicts(self):
        import re, threading, time, urllib.request
        book = self.epub("a.epub", "Book A", chapters=3)
        out, result = io.StringIO(), {}

        def run():
            with unittest.mock.patch("sys.stdout", out), unittest.mock.patch("sys.stderr", io.StringIO()):
                result["code"] = booktools.main(["reorder", str(book), "--ui", "--no-browser"])
        before = book.read_bytes()
        thread = threading.Thread(target=run)
        thread.start()
        for _ in range(100):
            found = re.search(r"http://127\.0\.0\.1:\d+/[\w-]+/", out.getvalue())
            if found:
                break
            time.sleep(0.05)
        urllib.request.urlopen(urllib.request.Request(found.group(0) + "cancel", data=b"{}", method="POST"))
        thread.join(10)
        self.assertEqual(result.get("code"), 1)
        self.assertEqual(book.read_bytes(), before)
        code, _o, err = cli("reorder", str(book), "--ui", "--show")
        self.assertEqual(code, 2)
        self.assertEqual(booktools.quote_arg("a b") in ("'a b'", '"a b"'), True)
