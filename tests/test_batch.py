import contextlib, io, os, sys, tempfile, unittest, unittest.mock
from pathlib import Path
import booktools
import test_booktools as helpers

try:
    from PIL import Image
    import pikepdf
except ImportError:           # pragma: no cover
    Image = pikepdf = None


def cli(*args, cwd=None):
    out, err = io.StringIO(), io.StringIO()
    old = os.getcwd()
    if cwd:
        os.chdir(cwd)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = booktools.main(list(args))
            except SystemExit as exc:
                code = exc.code if isinstance(exc.code, int) else 1
                if isinstance(exc.code, str):
                    print(exc.code, file=sys.stderr)
    finally:
        os.chdir(old)
    return code, out.getvalue(), err.getvalue()


class IgnorerTest(unittest.TestCase):
    def test_names_case_wildcards_and_folders(self):
        ig = booktools.Ignorer(["compiled_and_compressed", "*.SMALL.*; draft?.pdf"])
        root = "/books"
        self.assertTrue(ig.matches("/books/Compiled_And_Compressed", root))
        self.assertTrue(ig.matches("/books/compiled_and_compressed/a/b.pdf", root))     # inside an ignored folder
        self.assertTrue(ig.matches("/books/x/a.small.pdf", root))
        self.assertTrue(ig.matches("/books/draft1.pdf", root))
        self.assertFalse(ig.matches("/books/draft10.pdf", root))
        self.assertFalse(ig.matches("/books/Saga/part 1.pdf", root))
        self.assertEqual(len(ig.skipped), 4)

    def test_without_a_root_only_the_file_name_counts(self):
        ig = booktools.Ignorer(["tmp"])
        self.assertFalse(ig.matches("/tmp/books/a.pdf"))          # a folder above the file is not its business
        self.assertTrue(ig.matches("/anywhere/tmp"))

    def test_patterns_with_a_slash_match_the_path(self):
        ig = booktools.Ignorer(["old/*.pdf", "a/b"])
        self.assertTrue(ig.matches("/r/old/x.pdf", "/r"))
        self.assertFalse(ig.matches("/r/new/x.pdf", "/r"))
        self.assertTrue(ig.matches("/r/a/b/c.pdf", "/r"))
        self.assertFalse(booktools.Ignorer([]).matches("/r/x", "/r"))
        self.assertFalse(booktools.Ignorer(None))


@unittest.skipIf(Image is None, "Pillow and pikepdf needed")
class BatchPdfTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        for folder, count in (("Saga A", 3), ("Saga B", 2), ("Solo", 1), ("compiled_and_compressed", 2), ("Old", 2)):
            (self.dir / folder).mkdir()
            for i in range(1, count + 1):
                Image.new("RGB", (80, 60), (i * 40, 90, 200)).save(self.dir / folder / f"part {i}.pdf", "PDF")

    def pages(self, name):
        with pikepdf.open(self.dir / name) as pdf:
            return len(pdf.pages)

    def test_every_folder_becomes_its_own_pdf_and_ignored_ones_are_left_out(self):
        code, out, err = cli("merge-pdfs", "--each-folder", "--ignore", "compiled_and_compressed",
                             "--ignore", "old", "-y", cwd=self.dir)
        self.assertEqual(code, 0, err)
        names = sorted(p.name for p in self.dir.glob("*.pdf"))
        self.assertEqual(names, ["Saga A.pdf", "Saga B.pdf"])
        self.assertEqual((self.pages("Saga A.pdf"), self.pages("Saga B.pdf")), (3, 2))
        self.assertIn("Solo: 1 file(s)  ->  skipped", out)
        self.assertIn("Done: 2 merged, 1 skipped", out)

    def test_output_folder_dry_run_and_refusals(self):
        code, out, err = cli("merge-pdfs", str(self.dir), "--each-folder", "--dry-run", "--ignore", "old")
        self.assertEqual(code, 0)
        self.assertEqual(list(self.dir.glob("*.pdf")), [])
        code, out, err = cli("merge-pdfs", str(self.dir), "--each-folder", "-o", str(self.dir / "results"), "-y",
                             "--ignore", "old;compiled_and_compressed")
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(p.name for p in (self.dir / "results").glob("*.pdf")), ["Saga A.pdf", "Saga B.pdf"])
        for bad in (["-t", "x"], ["-o", "x.pdf"]):
            code, out, err = cli("merge-pdfs", str(self.dir), "--each-folder", *bad)
            self.assertEqual(code, 2, bad)
        code, out, err = cli("merge-pdfs", str(self.dir), "--each-folder", "-n", "--ignore", "old")
        self.assertEqual(code, 1)
        self.assertEqual(sorted(p.name for p in self.dir.glob("*.pdf")), [])

    def test_a_broken_folder_does_not_stop_the_others(self):
        (self.dir / "Saga A" / "part 2.pdf").write_bytes(b"not a pdf")
        code, out, err = cli("merge-pdfs", str(self.dir), "--each-folder", "-y", "--ignore", "old;compiled_and_compressed")
        self.assertEqual(code, 1)
        self.assertTrue((self.dir / "Saga B.pdf").exists())
        self.assertIn("Error processing 'Saga A'", err)
        self.assertIn("1 failed", out)

    def test_compress_after_merging(self):
        code, out, err = cli("merge-pdfs", str(self.dir / "Saga A"), "-o", str(self.dir / "A.pdf"), "--compress", "safe")
        self.assertEqual(code, 0, err)
        self.assertIn("Making a smaller copy (safe)", out)
        code, out, err = cli("merge-pdfs", str(self.dir / "Saga A"), "-o", str(self.dir / "A.pdf"), "--compress", "huge")
        self.assertEqual(code, 2)

    def test_flat_for_pdfs_adds_no_entry_per_file(self):
        titles = {}
        for flag in ([], ["--flat"]):
            out = self.dir / "m.pdf"
            code, _, err = cli("merge-pdfs", str(self.dir / "Saga A"), "-y", "--force", "-o", str(out), *flag)
            self.assertEqual(code, 0, err)
            with pikepdf.open(out) as pdf:
                with pdf.open_outline() as outline:
                    titles[bool(flag)] = len(outline.root)
        self.assertEqual(titles[False], 3)       # one bookmark per file
        self.assertEqual(titles[True], 0)        # the files have no bookmarks of their own, and none are added

    def test_ignore_in_the_other_commands(self):
        for folder in ("Saga A", "Old"):
            for p in (self.dir / folder).glob("*.pdf"):
                pass
        code, out, err = cli("validate", str(self.dir), "-r", "--ignore", "old", "--ignore", "compiled*",
                             "--ignore", "Saga B", "--ignore", "solo", "--quiet")
        self.assertEqual(code, 0, out)
        self.assertIn("Checked 3 file(s)", out)                     # only "Saga A" was looked at
        self.assertIn("ignored by --ignore", err)
        code, out, err = cli("compress", str(self.dir / "Saga A"), "--ignore", "part 1.pdf", "--ignore", "part 2.pdf",
                             "--ignore", "part 3.pdf")
        self.assertEqual(code, 2)
        jobs = booktools.collect_jobs([str(self.dir)], True, self.dir / "out", booktools.Ignorer(["old", "solo", "saga*"]))
        self.assertEqual(sorted(p.parent.name for p, _ in jobs), ["compiled_and_compressed"] * 2)

    def test_ignore_setting_in_the_settings_file_adds_to_the_command_line(self):
        cfg = self.dir / "s.ini"
        cfg.write_text("[merge-pdfs]\nignore = old; compiled_and_compressed\n", encoding="utf-8")
        code, out, err = cli("merge-pdfs", str(self.dir), "--each-folder", "--dry-run", "--config", str(cfg),
                             "--ignore", "solo")
        self.assertEqual(code, 0, err)
        self.assertIn("Saga A", out)
        for hidden in ("Old", "compiled_and_compressed", "Solo"):
            self.assertNotIn(hidden, out)


class BatchEpubAndReportsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        for folder, count in (("Saga", 3), ("Other", 2), ("skipme", 2)):
            (self.dir / folder).mkdir()
            for i in range(1, count + 1):
                helpers.make_epub(str(self.dir / folder / f"{folder} {i}.epub"), f"{folder}, Vol. {i}")

    def test_each_folder_epubs(self):
        code, out, err = cli("merge-epubs", "--each-folder", "--ignore", "skipme", "-o", "built", "-y", cwd=self.dir)
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(p.name for p in (self.dir / "built").iterdir()), ["Other.epub", "Saga.epub"])
        import zipfile
        with zipfile.ZipFile(self.dir / "built" / "Saga.epub") as z:
            self.assertIn("<dc:title>Saga</dc:title>", z.read("OEBPS/content.opf").decode("utf-8"))

    def test_rename_can_copy_into_another_folder(self):
        src = self.dir / "Saga"
        before = sorted(p.name for p in src.iterdir())
        code, out, err = cli("rename-epubs", str(src), "-o", str(self.dir / "named"), "--ignore", "*3.epub")
        self.assertEqual(code, 0, err)
        self.assertEqual(sorted(p.name for p in src.iterdir()), before)                    # originals untouched
        self.assertEqual(sorted(p.name for p in (self.dir / "named").iterdir()),
                         ["Saga, Vol. 1.epub", "Saga, Vol. 2.epub"])                        # *3.epub was ignored
        code, out, err = cli("rename-epubs", str(src), "-o", str(self.dir / "dry"), "--dry-run")
        self.assertFalse((self.dir / "dry").exists())
        self.assertIn("WOULD COPY", out)
        code, out, err = cli("rename-epubs", str(src))                                       # in place still works
        self.assertTrue((src / "Saga, Vol. 1.epub").exists())

    def test_reports_can_be_saved(self):
        report = self.dir / "report.txt"
        code, out, err = cli("validate", str(self.dir), "-r", "--ignore", "skipme", "-o", str(report),
                             "--epubcheck-jar", str(self.dir / "none.jar"))
        text = report.read_text(encoding="utf-8")
        self.assertIn("Checked 5 file(s)", text)
        self.assertIn("Checked 5 file(s)", out)
        self.assertNotIn("\r", text)
        report2 = self.dir / "links.txt"
        code, out, err = cli("check-links", str(self.dir), "-v", "-o", str(report2))
        self.assertIn("Checked", report2.read_text(encoding="utf-8"))
        code, out, err = cli("check-links", str(self.dir), "-o", str(self.dir / "nope" / "x.txt"))
        self.assertEqual(code, 1)
        self.assertIn("cannot write", err)

    def test_flat_has_three_names_and_puts_a_single_chapter_among_the_others(self):
        import re, zipfile
        extra = self.dir / "extra"
        extra.mkdir()
        helpers.make_epub(str(extra / "1 Saga A.epub"), "Saga, A", chapters=2)
        helpers.make_epub(str(extra / "2 Saga B.epub"), "Saga, B", chapters=1)
        for flag in ("--flat", "--no-nesting", "--flat-toc"):
            out = self.dir / "flat.epub"
            code, _, err = cli("merge-epubs", str(extra), "-y", "--force", "-o", str(out), flag)
            self.assertEqual(code, 0, err)
            with zipfile.ZipFile(out) as z:
                ncx = z.read([n for n in z.namelist() if n.endswith(".ncx")][0]).decode("utf-8")
            labels = re.findall(r"<text>([^<]*)</text>", ncx)
            self.assertEqual(labels[-3:], ["Chapter 1", "Chapter 2", "Chapter 1"], flag)    # nothing is grouped
            self.assertNotIn("Saga, B", labels, flag)

    def test_template_and_help_know_the_new_options(self):
        template = booktools.config_template()
        for key in ("ignore", "each_folder", "compress"):
            self.assertIn(f"# {key} = ", template)
        for command in ("merge-epubs", "merge-pdfs", "unlock-pdfs", "rename-epubs", "compress", "check-links", "validate"):
            code, out, err = cli(command, "--help")
            self.assertIn("--ignore", out, command)
        for command in ("merge-epubs", "merge-pdfs", "unlock-pdfs", "rename-epubs", "compress", "check-links", "validate"):
            code, out, err = cli(command, "--help")
            self.assertIn("-o ", out, command)


if __name__ == "__main__":
    unittest.main()
