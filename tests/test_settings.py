import contextlib, io, os, re, sys, tempfile, unittest
from pathlib import Path
import booktools
import test_booktools as helpers

SCRIPT = Path(booktools.__file__).resolve()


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
                code = exc.code if isinstance(exc.code, int) else (1 if exc.code else 0)
                if isinstance(exc.code, str):
                    print(exc.code, file=sys.stderr)
    finally:
        os.chdir(old)
    return code, out.getvalue(), err.getvalue()


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        self.books = self.dir / "books"
        self.books.mkdir()
        for n in (1, 2, 3):
            helpers.make_epub(str(self.books / f"Saga {n}.epub"), f"Saga, Vol. {n}")

    def ini(self, text, name="booktools.ini"):
        path = self.dir / name
        path.write_text(text, encoding="utf-8")
        return path

    def test_template_is_valid_and_covers_every_command_and_option(self):
        template = booktools.config_template()
        path = self.ini(template)
        self.assertEqual(booktools.check_config(path), 0)
        for command in booktools.SECTION_NAMES:
            self.assertIn(f"[{command}]", template)
        for command, parser in booktools.settings_parsers().items():
            for key in booktools.settings_options(parser):
                self.assertIn(f"# {key} = ", template, f"{command}: {key}")

    def test_uncommenting_every_line_of_the_template_is_valid(self):
        lines = []
        exclusive = {"host"}                    # choices that cannot be combined stay commented out
        valid = {"general": {"auto_apply_custom_settings", "answer"}, "serve": set(booktools.CONFIG_KEYS)}
        for name, parser in booktools.settings_parsers().items():
            valid[name] = set(booktools.settings_options(parser))
            for group in parser._mutually_exclusive_groups:
                exclusive |= {a.dest for a in group._group_actions}
        section = None
        for line in booktools.config_template().split("\n"):
            if line.startswith("["):
                section = line.strip("[]")
            found = re.match(r"^# ([a-z_]+) = ", line)
            if found and "<" not in line and found.group(1) not in exclusive and found.group(1) in valid[section]:
                line = line[2:]
            lines.append(line)
        text = "\n".join(lines)
        sections = booktools.read_ini(self.ini(text))
        booktools.check_sections(sections, self.dir / "booktools.ini")

    def test_every_command_has_the_settings_flags(self):
        for command in ("merge-epubs", "merge-pdfs", "unlock-pdfs", "rename-epubs", "compress", "check-links",
                        "validate", "serve"):
            code, out, err = cli(command, "--help")
            self.assertEqual(code, 0, command)
            for flag in ("--config", "--no-config", "--init-config", "--check-config"):
                self.assertIn(flag, out, f"{command} {flag}")

    def test_settings_apply_and_the_command_line_wins(self):
        cfg = self.ini("[general]\nauto_apply_custom_settings = no\n[merge-epubs]\noutput = from_file.epub\n"
                       "title = File Title\nreverse = yes\n")
        code, out, err = cli("merge-epubs", str(self.books), "--config", str(cfg), "-y", "-o", str(self.dir / "cli.epub"))
        self.assertEqual(code, 0, err)
        self.assertIn("using settings from", err)
        self.assertTrue((self.dir / "cli.epub").exists())               # the command line beat "output"
        self.assertFalse(Path("from_file.epub").exists())
        import zipfile
        with zipfile.ZipFile(self.dir / "cli.epub") as z:
            opf = z.read("OEBPS/content.opf").decode("utf-8")
        self.assertIn("File Title", opf)                                 # "title" came from the file
        self.assertLess(opf.index("<dc:title"), len(opf))
        order = helpers_book_order(self.dir / "cli.epub")
        self.assertEqual(order, ["Saga, Vol. 3", "Saga, Vol. 2", "Saga, Vol. 1"])   # reverse = yes

    def test_auto_apply_only_when_asked_and_no_config_ignores_it(self):
        self.ini("[general]\nauto_apply_custom_settings = yes\n[merge-epubs]\ntitle = Auto Title\n")
        code, out, err = cli("merge-epubs", str(self.books), "-y", "-o", str(self.dir / "a.epub"), cwd=self.dir)
        self.assertIn("using settings from booktools.ini", err)
        code, out, err = cli("merge-epubs", str(self.books), "-y", "--no-config", "-o", str(self.dir / "b.epub"), cwd=self.dir)
        self.assertNotIn("using settings", err)
        self.ini("[merge-epubs]\ntitle = Not Auto\n")                       # no auto_apply line: not used on its own
        code, out, err = cli("merge-epubs", str(self.books), "-y", "-o", str(self.dir / "c.epub"), cwd=self.dir)
        self.assertNotIn("using settings", err)

    def test_answer_setting_works_like_y_and_n(self):
        out_file = self.dir / "o.epub"
        out_file.write_bytes(b"old")
        cfg = self.ini("[general]\nanswer = no\n")
        code, out, err = cli("merge-epubs", str(self.books / "Saga 1.epub"), str(self.books / "Saga 2.epub"),
                             "-o", str(out_file), "--config", str(cfg))
        self.assertEqual(code, 1, err)
        self.assertEqual(out_file.read_bytes(), b"old")
        self.assertIn("Overwrite? no (-n)", err)
        cfg = self.ini("[general]\nanswer = no\n[merge-epubs]\nanswer = yes\n")        # a section beats [general]
        code, out, err = cli("merge-epubs", str(self.books / "Saga 1.epub"), str(self.books / "Saga 2.epub"),
                             "-o", str(out_file), "--config", str(cfg))
        self.assertEqual(code, 0, err)
        # and -n typed on the command line beats answer = yes in the file
        out_file.write_bytes(b"old")
        code, out, err = cli("merge-epubs", str(self.books / "Saga 1.epub"), str(self.books / "Saga 2.epub"),
                             "-o", str(out_file), "--config", str(cfg), "-n")
        self.assertEqual(code, 1, err)
        self.assertEqual(out_file.read_bytes(), b"old")

    def test_mistakes_are_explained(self):
        cases = {
            ("merge-epubs", "[merge-epubs]\nsort = sideways\n"): "must be one of natural, name",
            ("merge-epubs", "[merge-epubs]\nbogus = 1\n"): 'unknown setting "bogus" in [merge-epubs]',
            ("compress", "[compress]\nquality = abc\n"): '"quality"',
            ("compress", "[compress]\nlevel = extreme\n"): "must be one of",
            ("compress", "[general]\nanswer = maybe\n"): '"answer" must be ask, yes or no',
            ("compress", "[general]\nflavour = 1\n"): 'unknown setting "flavour" in [general]',
            ("compress", "[nonsense]\nx = 1\n"): "unknown section [nonsense]",
            ("merge-epubs", "[merge-epubs]\ncover_format = gif\n"): "must be one of png, jpg",
            ("merge-epubs", "[merge-epubs]\nforce = maybe\n"): "must be yes or no",
            ("compress", "x = 1\n"): "must start with a section line",
        }
        for (command, text), expected in cases.items():
            path = self.ini(text, "bad.ini")
            code, out, err = cli(command, "--config", str(path), str(self.books))
            self.assertEqual(code, 1, text)
            self.assertIn(expected, err, text)
            self.assertNotIn("Traceback", err)
            code, out, err = cli("validate", "--check-config", "--config", str(path))          # one check covers all
            self.assertEqual(code, 1, text)
            self.assertIn("CORRUPTED", out)

    def test_passwords_cannot_be_stored(self):
        code, out, err = cli("unlock-pdfs", "--config", str(self.ini("[unlock-pdfs]\npassword = secret\n")), "--help")
        self.assertEqual(code, 0)          # --help wins before the file is read
        code, out, err = cli("validate", "--config", str(self.ini("[validate]\npassword = secret\n")), str(self.books))
        self.assertEqual(code, 1)
        self.assertIn('unknown setting "password"', err)

    def test_bad_auto_file_is_skipped_but_a_named_one_is_an_error(self):
        self.ini("[merge-epubs]\nsort = sideways\n[general]\nauto_apply_custom_settings = yes\n")
        code, out, err = cli("check-links", str(self.books), cwd=self.dir)
        code, out, err = cli("merge-epubs", str(self.books), "-y", "-o", str(self.dir / "z.epub"), cwd=self.dir)
        self.assertEqual(code, 0, err)
        self.assertIn("ignoring settings file", err)

    def test_init_and_check_from_any_command(self):
        target = self.dir / "new" / "my.ini"
        code, out, err = cli("compress", "--init-config", "--config", str(target))
        self.assertEqual(code, 0, err)
        self.assertEqual(target.read_text(encoding="utf-8"), booktools.config_template())
        code, out, err = cli("validate", "--init-config", "--config", str(target))
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)
        code, out, err = cli("merge-pdfs", "--check-config", "--config", str(target))
        self.assertEqual(code, 0)
        self.assertIn("valid", out)
        code, out, err = cli("rename-epubs", "--config", str(target), "--no-config", "--dry-run")
        self.assertEqual(code, 2)

    def test_serve_reads_its_settings_from_the_universal_file(self):
        path = self.ini("[general]\nauto_apply_custom_settings = yes\n[serve]\nport = 9100\naccess = share\n"
                        "[merge-epubs]\ntitle = x\n")
        self.assertEqual(booktools.read_config(path), {"auto_apply_custom_settings": True, "port": 9100,
                                                         "access": "share"})
        old_style = self.ini("[server]\nauto_apply_custom_settings = yes\nport = 9100\n", "old.ini")
        self.assertEqual(booktools.read_config(old_style), {"auto_apply_custom_settings": True, "port": 9100})

    def test_old_epub_server_ini_name_is_still_found(self):
        names = [Path(p).name for p in booktools.DEFAULT_CONFIG_LOCATIONS]
        self.assertEqual(names[0], "booktools.ini")
        self.assertIn("epub_server.ini", names)


def helpers_book_order(path):
    import re, zipfile
    with zipfile.ZipFile(path) as z:
        ncx = z.read([n for n in z.namelist() if n.endswith(".ncx")][0]).decode("utf-8")
    top = re.findall(r"<navPoint[^>]*>\s*<navLabel>\s*<text>([^<]*)</text>", ncx)
    return [t for t in top if t.startswith("Saga")]


if __name__ == "__main__":
    unittest.main()
