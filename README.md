# booktools

Fifteen small tools for ebooks and PDFs, all in one file (`booktools.py`).

| Command | What it does |
|---|---|
| `merge` | Joins several EPUB books into one, or several PDFs into one. It sees which kind you gave it. An EPUB gets a table of contents with one entry per book (plus cover, description and details pages when the book has them); a PDF gets a bookmark per file, and you can take only some pages of a file. `--cover all` builds a collage of covers (or of first pages for PDFs). (`merge-epubs` and `merge-pdfs` still work as older names.) |
| `convert` | Converts one file (many only with `--batch`) between PDF, EPUB, TXT, HTML, MOBI, AZW3, DOCX and FB2 with Calibre; can repair damaged PDFs and badly encoded text and OCR scanned pages; keeps a log. |
| `fast-epub` | Makes a text-only EPUB from a huge PDF or TXT without Calibre. |
| `install` | Installs or updates Calibre (package or newest from its website) and the repair/OCR tools. `install check` changes nothing and lists what is found, missing or broken. |
| `pdf2epub` | Turns a PDF into an EPUB with Calibre. With `--pages N` it splits a big one, converts each piece and merges them; run it again after a stop and it carries on. |
| `unlock-pdfs` | Makes unlocked copies of PDFs (removes printing/copying restrictions, or the open password if you give it). Your originals are never changed. |
| `rename-epubs` | Renames EPUB files to their real title (and author). |
| `validate` | Checks EPUBs and PDFs for problems and says PASS, FAIL or UNCHECKED for each. EPUBs use the official EPUBCheck when available (otherwise a basic built-in check); PDFs get a strict structure check and a page-by-page read. Works on files, a folder, or a folder with sub-folders (`-r`); `--json` saves a full report. |
| `compress` | Makes EPUBs and PDFs smaller. `--level safe` changes nothing you can see; `balanced` (default) lightens photos; `strong` makes the smallest file. Your originals are never changed; the small copy is saved as `name.small.epub` / `name.small.pdf`. |
| `strip-exif` | Removes GPS, camera, date and other hidden details from pictures and videos. |
| `check-links` | Checks that the files a book or web page links (css, js, images, other pages, "#places") really exist. Works on an EPUB, one page, or a whole folder. |
| `metadata` | Shows and changes the details of an EPUB or PDF: title, authors, publisher, language, description, date, subjects, series, ISBN, cover, subtitle, contributors, identifiers, accessibility fields; `--web` opens a local form (EPUB, needs lxml). |
| `toc` | Lists or edits an EPUB's table of contents, landmarks, page list and guide (needs lxml). |
| `reorder` | Moves chapters or whole books around (also into another book), in an EPUB's contents list and reading order or in a PDF's bookmarks and pages. Works in the terminal or on a page in your browser (`--ui`). |
| `serve` | Opens an EPUB, or a folder of PDFs, as a small website you read in your browser. |

## What you need

Python 3.8 or newer. Each command needs only what it uses. (With [uv](https://docs.astral.sh/uv/), the Python packages are handled for you: see below.)

| Command | Install first |
|---|---|
| `merge` (EPUBs), `rename-epubs`, `check-links`, `serve` | nothing |
| `metadata`, `reorder` | nothing for basic EPUBs; `pip install lxml` for rich EPUB metadata / `--web` / `toc`; `pip install pypdf` for PDFs (`pillow` only to convert a new cover picture) |
| `validate` | nothing for the basic EPUB check; `pip install epubcheck` (+ Java) for the full one; `pip install pikepdf pypdf` for PDFs |
| `compress` | nothing for the safe part of EPUBs; `pip install pillow` for pictures; `pip install pikepdf` for PDFs |
| `strip-exif` | nothing for pictures; `ffmpeg` for videos |
| `merge` (PDFs) | `pip install pypdf` |
| `convert` | Calibre (`install`); `install fixers` for `--fix` / `--ocr` |
| `fast-epub` | nothing for TXT; `pdftotext` (poppler) for PDF |
| `pdf2epub` | Calibre; `pip install pypdf` only for `--pages` |
| `install` | nothing |
| `unlock-pdfs` | `pip install pikepdf` |

(`pip install pillow` is optional for most uses: it lets `merge` turn a WebP/AVIF cover into PNG or JPG, and is required for `--cover all`. It always asks first for WebP/AVIF conversion: see "WebP and AVIF covers" below. For PDF `--cover all`, `pdftoppm` from poppler is preferred for rendering first pages.)

### On Android (Termux)

Plain `pip install` fails for some of the packages here, because it tries to build them from source. This one line works (tested on a phone with Python 3.14):

```
pkg install -y python-cryptography python-pillow python-lxml qpdf clang cmake ninja && python -m pip install pypdf && python -m pip install pikepdf
```

Building `pikepdf` can take a while. Then run `python booktools.py install check`. Videos need `pkg install ffmpeg`, and `fast-epub` on PDFs needs `pkg install poppler`. Calibre (`convert`, `pdf2epub`) does not run in plain Termux: use Debian through `proot-distro`. Run the script with `python`, not `uv run`.

### Using uv

`uv run booktools.py COMMAND ...` reads the package list at the top of the script and installs `pypdf`, `cryptography`, `pikepdf` and `pillow` into an environment of its own. The first run needs the internet. If a package will not install on your system, `uv run --no-project python booktools.py ...` skips that list.

uv does not install Calibre, Ghostscript, qpdf, OCRmyPDF, Tesseract or pdftotext, and `epubcheck` is not on the list: add it with `uv run --with epubcheck booktools.py validate book.epub`.

PDFs protected with AES encryption need `cryptography`, whichever way you run the script.

### Install as a package (optional)

The script is one file and needs no install. If you prefer a normal package with a `booktools` command on your PATH:

```
pip install -e ".[all]"          # editable, all Python extras
# or pick what you need:
pip install -e ".[pdf,images]"   # merge/validate/compress PDFs + covers
pip install -r requirements.txt  # same packages without the extras machinery
```

Version: see `booktools --version` or the `__version__` constant in `booktools.py` / `pyproject.toml`.

## How to use it

Type these in a terminal, in the folder that holds `booktools.py`:

```
python booktools.py merge "ebook 1.epub" "ebook 2.epub"
python booktools.py merge "part 1.pdf" "part 2.pdf" -o book.pdf
python booktools.py install check
python booktools.py install
python booktools.py convert book.pdf -t epub
python booktools.py convert my_folder --batch -t epub
python booktools.py convert book.pdf -t pdf --fix
python booktools.py convert scan.pdf -t epub --ocr
python booktools.py fast-epub "huge book.pdf" --volume 500
python booktools.py pdf2epub "big book.pdf" --pages 500
python booktools.py unlock-pdfs "locked.pdf" -p yourpassword
python booktools.py rename-epubs --author
python booktools.py validate my_folder -r
python booktools.py compress book.epub
python booktools.py compress my_folder --level strong
python booktools.py check-links book.epub
python booktools.py check-links my_folder
python booktools.py metadata book.epub --title "My Book" --author "Jane Doe"
python booktools.py reorder book.epub --show
python booktools.py serve book.epub
```

### How much `compress` squeezes (`--level`)
| Level | What changes | Good for |
|---|---|---|
| `safe` | Nothing you can see. The file is packed tighter, junk files (`.DS_Store`, `Thumbs.db`, `__MACOSX`) are dropped, PNG pictures are re-saved without losing a pixel. JPEG photos are not touched. | Anything, including printing and archiving |
| `balanced` (default) | `safe`, plus photos are re-saved as JPEG at quality 80 and pictures bigger than 2000 pixels are shrunk to 2000. | Reading on a phone, tablet or screen |
| `strong` | The smallest file: photo quality 60, pictures shrunk to 1400 pixels, and in PDFs photo-like lossless pictures become JPEG. | Reading only; not for printing |

There is no level called "aggressive": `strong` is the top one. `--quality 1-95` and `--max-side PIXELS` replace a level's numbers if you want your own. A result is kept only if it is really smaller, and your original is never changed.

### Merging a whole folder

Name a folder instead of single files, or name nothing to use the folder you are in:

```
python booktools.py merge "C:\path\to\folder"
python booktools.py merge
```

If the folder holds both EPUBs and PDFs, `merge` stops and asks you to choose: add `--type epub` or `--type pdf`. EPUBs and PDFs are never mixed in one result. Options that belong to one kind only (EPUB: `-d`, `--cover`, `--cover-columns`, `--cover-format`, `--jpg-quality`; PDF: `-p`, `--password`, `--password-env`, `--password-file`, `--no-bookmarks`) are refused for the other kind.

- The files are put in order by name, with numbers counted as numbers: `Chapter 1`, `Chapter 2`, `Chapter 10`.
- `--sort name` gives plain alphabetical order instead (`Chapter 1`, `Chapter 10`, `Chapter 2`).
- `--reverse` turns the order around, `--dry-run` only shows the order, `-y` skips the "Continue?" question.

- The merged file gets a short title, however many files there are: the name they all start with (`Saga, Vol. 1` ... `Saga, Vol. 100` becomes `Saga`), otherwise the folder's name. `-t "My title"` sets your own.

Every command explains itself, with all its options and examples: `python booktools.py help compress` (or `python booktools.py compress --help`). `python booktools.py help` alone lists the commands.

### One file or many
`convert`, `fast-epub` and `pdf2epub` work on one file and save the result next to it (`book.pdf` becomes `book.epub`; if that would be the original itself, `book.new.pdf`). Nothing is split or done in bulk unless you ask:
- `convert --batch` takes several files or whole folders (`-r` for sub-folders) and puts the results in their own folder.
- `pdf2epub --pages 500` splits the PDF into pieces, and can carry on after a stop.
- `fast-epub --volume 500` writes several EPUB files of 500 chapters each.

## Each command in detail

Every command also explains itself: `python booktools.py help COMMAND`. Put names with spaces in quotes.

### `convert`: change a book's format
Needs Calibre (`install`). `--fix` and `--ocr` need more tools (`install fixers`). Reads and writes PDF, EPUB, TXT, HTML, MOBI, AZW3, DOCX and FB2.

```
python booktools.py convert book.epub -t pdf              # one file, saved as book.pdf
python booktools.py convert pdf-to-epub book.pdf          # the same idea, short form
python booktools.py convert book.pdf -t epub -o out.epub  # choose the name
python booktools.py convert my_folder --batch -t epub --from pdf,txt -r
python booktools.py convert book.pdf -t pdf --fix         # repair, saved as book.new.pdf
python booktools.py convert scan.pdf -t pdf --ocr         # make a scan searchable
python booktools.py convert scan.pdf -t epub --ocr --ocr-lang hin+eng
python booktools.py convert notes.txt -t epub -- --authors "Jane Doe"
```

| Option | What it does |
|---|---|
| `-t`, `--to FORMAT` | The format to make. Left out in a terminal, you are asked. |
| `--batch` | Several files or whole folders (none named = the current folder). |
| `--from LIST` | Only take these formats, such as `pdf,epub`. |
| `-r`, `--recursive` | With `--batch`: include sub-folders, keeping their layout. |
| `--ignore PATTERN` | With `--batch`: leave out matching names. |
| `-o`, `--output PATH` | Output file; with `--batch`, a new or empty output folder. |
| `-f`, `--force` | Overwrite, or redo books already converted, without asking. |
| `--dry-run` | Only show what would be converted. |
| `--fix` | Repair PDFs (Ghostscript, then qpdf) and save TXT files as UTF-8, working on copies. |
| `--ocr` | Read the text of scanned PDF pages. Slow. Pages that already have text are skipped. |
| `--ocr-lang CODE` | Language of the scan (default `eng`); join several with `+`. |
| `--no-heuristics` | Skip Calibre's extra clean-up of PDF and TXT. Much faster for huge books. |
| `--timeout MINUTES` | Give up on an attempt after this long (default: no limit). |
| `--log FILE.log` | Write a log to this file. |
| `--log-level errors\|all\|off` | What to record (default `errors`). |
| `--log-lines N` | Lines of program output kept per book (default 20, `0` = all). |
| `--new-log` | Start a new log; the old one is renamed, not erased. |
| `-- ...` | Everything after `--` is passed to Calibre's `ebook-convert`. |

- **Logs:** `--batch` writes `errors.log` in the output folder. One file writes a log only with `--log`. Old entries are kept, and a log over 5 MB is set aside under a dated name.
- **Batch results** go to `converted-FROM-to-TO`. Two books with the same name, such as `a.pdf` and `a.txt`, both get their format added to the name.
- **Limits:** PDF is hard to convert, so columns, tables and page headers may come out badly. A scanned PDF turned into an ebook keeps only the text. TXT output has no pictures. A TXT file that is not UTF-8 or UTF-16 is read as Windows-1252, which can be wrong for other languages.

**Dots that open as a gray square:** PDFs often build shading and decorations from tiny picture fragments. `convert` (PDF to EPUB) and `pdf2epub` now remove single-colour pictures of 64 pixels or less; `--keep-blank-pictures` keeps them. For a book you already converted, no need to convert again:

```
python booktools.py compress book.epub --level safe --remove-blank-pictures
```

### `merge`: one cover from all covers
**All covers on one cover (EPUB and PDF)**

```
python booktools.py merge my_series --cover all                        # covers side by side, wrapping into rows
python booktools.py merge my_series --cover all --cover-columns 100    # one single row
python booktools.py merge my_pdfs --cover all -o collection.pdf        # same for PDFs
```

The picture becomes the merged book's cover and first page. Up to three covers sit in one row; more make a roughly square grid so each stays visible. Books without a readable cover (or PDFs whose first page cannot be rendered) are left out. Needs Pillow. For PDFs it prefers `pdftoppm` (from poppler) for a full-page render of each first page; if that is missing it falls back to the largest embedded image on the page.

### The cover of a converted PDF

`convert` and `pdf2epub` use **page 1 of the PDF** as the book's cover (`--calibre-cover` gives Calibre's drawn one instead). This needs `pdftoppm` (Termux: `pkg install poppler`).

Books you converted earlier can be repaired without converting again:

```
python booktools.py metadata my_series --cover-first-picture --dry-run   # see which picture each book would get
python booktools.py metadata my_series --cover-first-picture             # asks once, keeps .bak copies
python booktools.py merge my_series --cover all -o series.epub
```

The first option takes the first large JPEG or PNG in the text. In a PDF made of page pictures that is page 1; in a text PDF it may be another illustration, so look at the preview.

### A messy "Chapter 1" title

Calibre's clean-up sometimes glues the first chapter heading to the credits or title lines before it. `convert` and `pdf2epub` now put it back on its own line. For books you already have:

```
python booktools.py metadata my_series --fix-first-chapter --dry-run
python booktools.py metadata my_series --fix-first-chapter
```

It also tidies a printed contents page whose lines Calibre took for chapters. It looks for a "Chapter 1", "Ch. 1", "Chapter One" or "Chapter I" heading that is stuck to other text, and passes over contents pages. When it changes nothing, it prints what the book has about Chapter 1. If the book lists Chapter 2 in its contents but not Chapter 1, the entry is added.

### Chapter headings missing? (Calibre 9)

Calibre 9 removes lines that repeat at the top of pages. Headings that differ only in the number, such as `Chapter 1`, `Chapter 2`, can be mistaken for such headers. To keep them:

```
python booktools.py convert book.pdf -t epub -- --pdf-header-skip 0
```

Real page headers and page numbers at the top then stay in the text too.

### Testing with your Calibre

```
python -m unittest tests.test_real_calibre -v
```

This converts a small sample PDF with the Calibre on your device and checks the cover, Chapter 1, EPUB 3 and passed-through options. It needs `pdftoppm`.

### Sending options to Calibre

```
python booktools.py convert book.pdf -t epub --epub-version 3
python booktools.py pdf2epub book.pdf --epub-version 3
python booktools.py pdf2epub book.pdf -- --base-font-size 12 --publisher "Me"
```

Everything after `--` goes to Calibre unchanged, so booktools options must come before it. `ebook-convert book.pdf book.epub --help` lists what Calibre accepts. To use EPUB 3 every time, set `epub_version` in your settings file.

### A chapter heading is missing altogether

If a heading is not in the book at all (it may have been a drawing in the PDF, or removed by the converter), add it yourself. Give the title, `=`, and a few words from the chapter's first line:

```
python booktools.py metadata book.epub --add-heading "Chapter 1: My Title=first words of the chapter" --dry-run
```

A chapter known only by its name (no "Chapter 1" in it) needs just the name. It is found whether it stands on its own line or is stuck to other text, and it is not written twice. Repeat the option for each chapter:

```sh
python booktools.py metadata book.epub --add-heading "The Quiet Morning" --add-heading "The Road North"
```

**Your OK is needed.** Every chapter fix (`--fix-first-chapter`, `--add-heading`, the first-chapter search, and the repairs offered after converting a PDF) is shown first and applied only if you answer `y`. If you refuse a find from your list, the next line is tried. `-y` accepts every fix without asking, `-n` refuses them, and where nobody can be asked (a script) nothing is changed unless `-y` is given. `--dry-run` only previews.

**Finding the first chapter from a list.** Put every possible first chapter in a text file, one per line. Each is tried in turn until one is found, so one file can serve a whole series:

```text
# chapters.txt
The Quiet Morning
Chapter 1: The Road North
=He woke before sunrise and
```

A line is a chapter name, `Name=first words`, or `=first words` (the heading is then "Chapter 1"). If nothing in the list is found, `--first-chapter-after "TEXT"` starts the chapter at the first line of story after that exact line, skipping pictures, short lines and copyright notices:

```sh
python booktools.py metadata *.epub --first-chapter-list chapters.txt --first-chapter-after "Table of Contents" --dry-run
```

Remove `--dry-run` to apply it. The option can be repeated, for example once for a prologue and once for Chapter 1.

### `pdf2epub`: a PDF to EPUB, whole or in pieces
Needs Calibre; `--pages` also needs `pip install pypdf`. Use it for big PDFs that you want to be able to resume.

```
python booktools.py pdf2epub book.pdf
python booktools.py pdf2epub "big book.pdf" --pages 500
python booktools.py pdf2epub book.pdf --pages 200 -o "My Book.epub" -t "My Book" -a "Jane Doe"
```

| Option | What it does |
|---|---|
| `--pages N` | Split into pieces of N pages (default: no splitting). |
| `-o`, `--output FILE` | Output file (default: the PDF's name with `.epub`). |
| `-t`, `--title` / `-a`, `--author` | Details of the book. |
| `--chapter REGEX` | What a chapter heading line looks like. The default finds `Chapter 1`, `Ch. 1`, `Prologue`, `Epilogue`. No single quotes. |
| `--heuristics` | Calibre's extra clean-up. Much slower. |
| `--timeout MINUTES` | Stop an attempt after this long (default: no limit). |
| `--keep-pieces` | Keep the pieces after saving. |
| `--force` | Overwrite without asking. |

- **Resuming:** with `--pages`, run the same command again. Changing the PDF, `--pages`, `--heuristics`, `--chapter` or the output name starts over.
- **Limits:** splitting does not necessarily make Calibre faster, and a chapter crossing two pieces may get a page break in the middle. Without `--pages` there is nothing to resume.

### `fast-epub`: huge text books, quickly
Does not use Calibre. A TXT file needs nothing; a PDF needs `pdftotext` (Termux: `pkg install poppler`; Debian: `install fixers`).

```
python booktools.py fast-epub "huge book.pdf"
python booktools.py fast-epub "huge book.pdf" --volume 500
python booktools.py fast-epub notes.txt --chapter "^\d+\.\s.{1,80}$"
```

| Option | What it does |
|---|---|
| `--volume N` | Write several files of N chapters each: `name - 01.epub`, `name - 02.epub` ... |
| `--chapter REGEX` | What a heading line looks like (default: `Chapter 1`, `Ch. 1`, `Prologue`, `Epilogue`). |
| `--language CODE` | The book's language (default `en`). |
| `-o`, `--output FOLDER` | Where to save (default: next to the book). |
| `-f`, `--force` | Overwrite without asking. |

**You lose** pictures, the cover, fonts and formatting. Paragraphs are guessed, and titles printed on every page may show up in the text. Scanned pages have no text to read: use `convert --ocr` first. If very few chapters are found, set `--chapter`.

### `install`: the programs other commands use

| Command | What it does |
|---|---|
| `python booktools.py install check` | Installs nothing. Lists what is found, missing or broken, and which commands need it. Try this first. |
| `python booktools.py install` | Installs or updates Calibre with your system's package manager. |
| `python booktools.py install latest` | Downloads the newest Calibre from calibre-ebook.com and runs its installer (64-bit Linux; on Windows and Mac it shows the download link). |
| `python booktools.py install fixers` | Ghostscript, qpdf, OCRmyPDF, Tesseract and pdftotext (Debian, Ubuntu). |

If `pip` refuses to install a package ("externally managed environment", common on Debian and with Homebrew), make a virtual environment and use its Python:

```
python -m venv ~/booktools-env
~/booktools-env/bin/python -m pip install pypdf cryptography pikepdf pillow
~/booktools-env/bin/python booktools.py install check
```

`sudo` is used only if you are not root and it exists; otherwise the commands to run are shown. `latest` runs a script from that website, so you are trusting it. Plain Termux has no Calibre: use Debian through `proot-distro`. More OCR languages are separate packages, such as `tesseract-ocr-hin`.

### `unlock-pdfs`: unlocked copies of PDFs
Needs `pip install pikepdf`. Originals are not changed unless you ask with `--overwrite` or `--all`, and passwords are never guessed. Use it only on PDFs you own or are allowed to unlock.

```
python booktools.py unlock-pdfs locked.pdf
python booktools.py unlock-pdfs my_folder -r -o unlocked
python booktools.py unlock-pdfs secret.pdf -p "my password"
python booktools.py unlock-pdfs my_folder --password-file passwords.txt --log report.csv
```

**Unlock everything in all folders and replace the originals**

```
python booktools.py unlock-pdfs my_folder --all --dry-run     # first see which files would change
python booktools.py unlock-pdfs my_folder --all               # lists them, asks once, then replaces
```

Only locked or restricted PDFs are listed. Answer `y` to go ahead; Enter or `n` changes nothing. There is **no backup**. Signed PDFs, hidden folders, links (shortcuts) inside folders and files whose password you did not give are left alone.

| Option | What it does |
|---|---|
| `--all` | Same as `-r --overwrite`. |
| `--overwrite` | Replace the originals, after asking once. |
| `-y`, `-n` | Answer that question in advance. A settings file cannot approve it. |
| `-o`, `--output FOLDER` | Where the copies go (default `unlocked_pdfs`; not with `--overwrite` or `--all`). |
| `-r`, `--recursive` | Include sub-folders. |
| `-p`, `--password` | A password to try; repeat for several. Other users of the computer may see it. |
| `--password-env VAR` / `--password-file FILE` | Safer ways to give passwords (one per line in a file). |
| `--sidecar-ext EXT` / `--no-sidecar` | By default `secret.txt` next to `secret.pdf` is tried first; change the ending or turn this off. |
| `--no-prompt` | Never ask for a password. |
| `--suffix TEXT` | Added to output names (default `_unlocked`). |
| `--on-exists rename\|skip\|overwrite` | When the copy already exists (default `rename`). |
| `--skip-unencrypted` | Do not copy PDFs that are not locked. |
| `--dry-run`, `--log CSV`, `--ignore PATTERN` | Preview, a report per file, and names to leave out. |

### `rename-epubs`: name files by their titles
Needs nothing. Works on the `.epub` files of the current folder, or the folder you name.

```
python booktools.py rename-epubs --dry-run          # look first
python booktools.py rename-epubs                    # Title.epub
python booktools.py rename-epubs books --author     # Title - Author.epub
python booktools.py rename-epubs --author-first -o renamed
```

| Option | What it does |
|---|---|
| `--author` / `--author-first` | Put the author after or before the title. |
| `-o`, `--output FOLDER` | Save renamed copies and leave the originals. |
| `--dry-run` | Only preview. |
| `--ignore PATTERN` | Leave out matching names. |

Without `-o` the files themselves are renamed and no backup copy is made, so preview with `--dry-run`.

### `validate`: find problems
For EPUBs, `pip install epubcheck` and Java give the official check; without them a simpler one runs and says "basic checks only". PDFs need `pikepdf` and/or `pypdf`. Nothing is changed.

```
python booktools.py validate book.epub
python booktools.py validate my_folder -r --quiet
python booktools.py validate my_folder --strict --json report.json
python booktools.py validate --version               # which checking tools were found
```

| Option | What it does |
|---|---|
| `-r`, `--recursive` | Include sub-folders. |
| `-o`, `--output FILE` / `--json FILE` | Save the report as text / full results as JSON. |
| `--strict` | Warnings and unchecked files count as failures. |
| `--quick` | PDF: skip the slow page-by-page checks. |
| `--quiet` / `--verbose` | Show only problems / show more detail. |
| `-p`, `--password` | Password of a locked PDF. |
| `--timeout SECONDS` | Limit for one EPUB check (default 300). |
| `--profile NAME` | EPUBCheck profile: `default`, `dict`, `edupub`, `idx`, `preview`. |
| `--epubcheck-jar FILE` | Use another EPUBCheck. |
| `--ignore PATTERN` | Leave out matching names. |

Each file is **PASS**, **FAIL** or **UNCHECKED** (could not be examined). The command ends with code 0 when nothing failed, 1 when something did, and 2 when there was nothing to check.

### `check-links`: are all linked files there?
Needs nothing. Takes EPUBs, web pages, style sheets or folders (with their sub-folders).

```
python booktools.py check-links book.epub
python booktools.py check-links my_site --no-subfolders -v -o report.txt
```

| Option | What it does |
|---|---|
| `--no-subfolders` | Look only in the folder itself. |
| `-v`, `--verbose` | Also list the files that are fine. |
| `-o`, `--output FILE` | Also save the report. |
| `--ignore PATTERN` | Leave out matching names. |

It reports missing files, wrong capital letters, missing `#places`, backslashes and links leaving the book. Website links are counted but not opened.

### `compress`: options
Needs `pillow` for pictures and `pikepdf` for PDFs. See the levels above. A folder means the files directly inside it; add `-r` for its sub-folders too.

```
python booktools.py compress my_folder --dry-run              # show the savings only
python booktools.py compress scan.pdf --quality 70 --max-side 1600
python booktools.py compress locked.pdf -p "my password" -o small
```

A PDF that opens without a password but forbids copying or editing is compressed too, and keeps those restrictions.

**Compress everything and replace the originals**

```
python booktools.py compress my_folder --all --dry-run        # first see what would happen
python booktools.py compress my_folder --all                  # lists the files, asks once, then replaces
```

`--all` covers the folder (default: the current one) and all its sub-folders. Answer `y` to go ahead; Enter or `n` changes nothing. There is **no backup**, and above level `safe` pictures lose quality for good. A file is replaced only when the new one is smaller and passes the checks. Signed PDFs, PDFs that need a password (unless you give it with `-p`), hidden folders, links (shortcuts) inside folders and `name.small` copies are left alone.

| Option | What it does |
|---|---|
| `--level safe\|balanced\|strong` | How much to squeeze (default `balanced`). |
| `--quality 1-95` / `--max-side PIXELS` | Your own picture quality and size. |
| `--remove-blank-pictures` | EPUB: remove the tiny single-colour pictures (dots) left by some PDF conversions. |
| `--all` | Same as `-r --overwrite`. |
| `-r`, `--recursive` | Include sub-folders. |
| `--overwrite` | Replace the originals, after asking once. |
| `-y`, `-n` | Answer that question in advance. `answer = yes` in the settings file is not enough to replace files. |
| `-o`, `--output FOLDER` | Where the small copies go (not with `--overwrite` or `--all`). |
| `-p`, `--password` | Password of a PDF that needs one to open. The copy keeps it. |
| `--dry-run`, `--ignore PATTERN` | Preview, and names to leave out. |

### `strip-exif`: remove GPS and other hidden details
Needs nothing for pictures (JPG, PNG); videos (MP4, MOV, M4V, MKV, AVI, WebM) need `ffmpeg`. It comes from [strip-exif](https://github.com/official-kandoamoa/strip-exif).

```
python booktools.py strip-exif photo.jpg                   # makes photo.clean.jpg
python booktools.py strip-exif photos -r -o cleaned        # a folder and its sub-folders
python booktools.py strip-exif photos --overwrite          # asks once, then replaces the originals
```

| Option | What it does |
|---|---|
| `-r`, `--recursive` | Include sub-folders. |
| `-o`, `--output FOLDER` | Where the clean copies go (or a file name, for one file). |
| `--suffix TEXT` | What a copy's name gets (default `.clean`). |
| `--overwrite` | Replace the originals, after asking once. No backup. |
| `-y`, `-n` | Answer that question in advance. A settings file cannot approve it. |
| `--drop-icc` | Also remove the colour profile. |
| `--ignore PATTERN` | Names to leave out. |

Pictures are not re-saved, so they keep their quality. The way up and the colour profile are kept. Different from the separate tool: copies are the default, and the colour profile stays unless you ask.

`compress --level strong` does the same to the JPEG and PNG pictures inside EPUBs and PDFs. It does not clean videos, GIF or WebP inside a book, or the book's title and author.

### `serve`: read in your browser
Needs nothing. Give it an EPUB, an unpacked EPUB folder, a PDF or a folder of PDFs. Stop it with Ctrl+C.

```
python booktools.py serve book.epub                 # this device only
python booktools.py serve my_pdfs --share           # also other devices on your Wi-Fi
python booktools.py serve book.epub --port 9000 --no-browser
```

| Option | What it does |
|---|---|
| `--only-me` / `--share` | This device only (default) / everyone on your network. |
| `--port N` | Port number (default 8000). |
| `--host ADDRESS` | The exact address to listen on, instead of the two above. |
| `--no-browser`, `--verbose` | Do not open a browser / log every request. |
| `--allow-scripts` / `--allow-remote` | Let a book run JavaScript / load things from websites. Both are off for safety. |
| `--pdfjs auto\|latest\|legacy\|off`, `--no-pdfjs` | A PDF viewer for browsers without one (such as some TVs), loaded from cdnjs.cloudflare.com. |
| `--pdfjs-latest-version X.Y.Z` | Which release `latest` means. |

**`--share` has no password**, so use it only on a network you trust. Books protected by DRM are reported, not opened.

## Good to know

- Your original files are only changed by the commands made for it: `rename-epubs` (file names), `metadata` and `reorder` (the book itself). Those two first make a safety copy next to the file (`name.epub.bak` / `name.pdf.bak`), unless you use `-o` (save a copy elsewhere) or `--no-backup`. Every other command only reads them.
- `unlock-pdfs` only uses passwords that you give it. It never guesses passwords. Use it on PDFs you own or are allowed to unlock.
- Tests are in the `tests` folder. Run them all from the main folder with `python -m unittest` (needs `pypdf`, `pikepdf`, `pillow` and `cryptography`; one test is skipped on machines that cannot use the IPv6 address ::1). `uvx ruff check` looks for coding mistakes, with the rules in `ruff.toml`.

### How the cover of an EPUB is found
Books describe their cover in several different ways, and some of them disagree with themselves. `merge`, `metadata` and `serve` all use the same rules, in this order, so they always agree about which picture is the cover:

1. the manifest item marked `cover-image` (EPUB 3);
2. the `<meta name="cover">` entry (EPUB 2). It may name an item id, or (some books do this) a file name;
3. the cover entry of the `<guide>`: either the picture itself, or a cover page (then the picture on that page);
4. a picture whose file name or id looks like a cover (`cover.jpg`, `front-cover.png`, ...);
5. the single picture on the book's first page, when that page has almost no text.

A pointer to a file that is not really in the book is ignored. If a book points at **several different pictures**, the one its cover page actually shows wins, and the other pictures are reported. When the book does not say which picture is its cover and one of the last two rules had to be used, a `note:` line says so. `merge` also reports a cover whose declared type does not match its bytes (it corrects the type and renames the file, e.g. `cover.jpg` that is really a PNG becomes `cover.png`).

`merge` keeps the cover of the **first** book. It adds a cover page only when the book has none of its own within its first three pages, so the cover is not shown twice. `metadata --cover` replaces that picture and then makes every pointer (property, `<meta>`, guide) name the same single picture, so no old cover is left behind in the cover page or the details.

### File names that only some systems can store
A zip file will hold any name at all, so a book can contain names that are fine on one system and impossible on another: `CON.xhtml` or `NUL.css` (reserved on Windows), `pic?.jpg` or `a:b.jpg` (characters Windows forbids), a name ending in a dot or space, names longer than 255 bytes, two names that differ only in capitals (they become one file on Windows and Mac), and hidden control characters. Worse are names that climb out of the folder a book is unpacked into (`../x`, `/x`, `C:/x`): a program that unpacks the book carelessly could write outside the folder.
- `validate` reports both kinds (path-climbing names are an error, the others a warning). For PDFs it checks the names of attached files the same way.
- `merge` renames such files in each book (`CON.xhtml` becomes `_CON.xhtml`, `pic?.jpg` becomes `pic_.jpg`, a second `chapter.xhtml` becomes `chapter-2.xhtml`) and rewrites every link to them (pages, style sheets, SVG, `srcset`); it prints a `note:` saying so.
- `metadata --clean-names` does the same for one book, and `--dry-run` shows what would be renamed. The `mimetype` file, `META-INF` and the package file keep their names because readers look for them by name.
- `metadata`, `reorder` and `compress` never copy path-climbing entries into the new file; they say how many were left out.
- File names the tools create themselves (`rename-epubs`) never use reserved or forbidden names, hidden direction-changing characters or more than 200 bytes (150 Chinese characters would be 450 bytes), and two names that differ only in capitals or accents are numbered.
- `serve` only ever reads names from inside the book, never from your disk, so no request can reach a file outside it.

### If a run is stopped, killed or fails
- For the commands other than `convert`, `fast-epub` and `pdf2epub`, every new file is first written under a temporary name (`something.epub.part`) and only moved to its real name when it is complete and checked. Your original is never touched until then, so a stop at any moment leaves either the old file or the finished new one.
- `convert`, `fast-epub` and `pdf2epub` build their results in a temporary folder (names starting `.convert.`, `.fast.` or `.pdf2epub-`) and move them into place when complete. If one is killed outright that folder may stay behind; delete it once nothing is running. `pdf2epub --pages` also keeps its finished pieces (`name.pieces-...`) until the whole book is saved, so the same command carries on.
- **Ctrl+C**, closing the terminal window and `kill` (not `kill -9`) all stop cleanly: the unfinished file is removed and a short "Stopped" message says so. Files a batch had already finished stay finished.
- **Killed outright** (power cut, "End task", `kill -9`): nothing can clean up after that, so an unfinished `.epub.part` / `.pdf.part` (or `.unlock_*.tmp`) may be left. Your original is still safe. The next time a tool writes in that folder it lists such old leftovers with a `note:` (it never deletes them for you); they are incomplete and safe to delete.
- A full disk, a missing permission or a file that vanished or was damaged while running gives one plain message ("the disk is full ... Nothing was changed") instead of a crash, and the other files of a batch carry on.

### Links, contents pages and reordering
- A link that climbs out of the book's own folder and back in (for example `../OEBPS/ch2.xhtml`) still works after `merge`; the tool rewrites it for the new place of the file.
- An EPUB 3 book whose contents page exists but was never labelled as the contents page (no `properties="nav"` in its file list) is recognised by what it contains, in `merge`, `reorder` and `serve`. `merge` prints a `note:` when it had to do this. Only files whose name looks like a contents page (nav, toc, contents) are opened for that.
- `reorder` leaves the book's cover (library thumbnail) as it was. If the book used to open on its cover and no longer does after your moves, it says so and tells you how to change the cover (`metadata --cover`).

### WebP and AVIF covers
Some readers cannot show a WebP or AVIF cover (they print "[image]"). `merge` can convert such a cover, but only with your say-so:

- It asks once: `Convert it to PNG? [Y/n, or type png / jpg]`. Press Enter for yes, `n` for no, or type `jpg` to get a JPG instead.
- `-y` always answers yes (no question). `-n` always answers no (the cover stays as it is). Where nobody can answer (no terminal, for example in a script) the answer is no.
- `--cover-format jpg` picks JPG instead of PNG for `-y` and for the Enter answer. JPG files are smaller but cannot be transparent (it becomes white); `--jpg-quality 1-95` sets the quality (default 90).
- `-y` and `-n` answer the other questions too: see "Answering questions automatically" below.

### Answering questions automatically (`-y` and `-n`)
Every command accepts `-y` ("yes") and `-n` ("no"). They answer every yes/no question for you, so nothing waits for a key press, and the answer that was given is printed so you can see what happened. You cannot use both at once.

| Question | `-y` | `-n` |
|---|---|---|
| "Continue?" before a whole folder is merged | continues | stops, nothing is merged |
| "Overwrite?" when the output file already exists (`merge`, `convert`, `fast-epub`, `pdf2epub`) | overwrites it | stops, the file is left alone |
| "Convert it to PNG?" for a WebP/AVIF cover | converts | leaves the cover as it is |
| "Change ... in all N files?" (`metadata` on several files) | changes them | stops, nothing is changed |

- Without `-y` or `-n`, and with no terminal to answer (a script, for example), nothing is asked: a folder is merged, an existing output file is an error (use `--force`), and covers are left alone. The exceptions: `metadata` on several files, and `-o` over a file that already exists, stop with a message asking you to use `-y`.
- `unlock-pdfs` asks only for passwords, which `-y` cannot supply. `-n` there means "never ask for a password" (the same as `--no-prompt`).
- `compress`, `rename-epubs`, `validate`, `check-links` and `install` ask no questions of their own (`sudo` may still ask for your password); they accept `-y` and `-n` anyway so your habits never cause an error.

### Settings file (`booktools.ini`)
Almost every option of every command can be saved in one settings file (not file names given on the command line, passwords, or options that take a list such as `--author` or `--do`; `--ignore` can be a list), so you do not have to type it each time. It works the same way for all commands (it is the settings file `serve` always had, made universal).

```
python booktools.py merge --init-config     (writes booktools.ini here, with every setting explained)
python booktools.py compress --check-config       (says whether the file is valid)
```
- Open `booktools.ini` in any text editor. Each command has its own section named after it (`[merge]`, `[compress]`, `[serve]` ...), and `[general]` is for everything. To use a setting, remove the `#` in front of it and change the value.
- A setting is the name of the command-line option, with `_` instead of `-`: `--cover-format jpg` is `cover_format = jpg`, `--dry-run` is `dry_run = yes`.
- **What you type on the command line always wins over the file**, and the file wins over the built-in defaults. `--no-config` ignores the file for one run; `--config FILE` uses another file.
- `[general]` has two settings of its own: `auto_apply_custom_settings` (yes = the file is used automatically, no = only with `--config`) and `answer` (ask, yes or no: the same as always typing `-y` or `-n`).
- Where the file is looked for (the first one found is used): `booktools.ini` in the current folder, next to the script, then in your user config folder. The old name `epub_server.ini` still works for `serve`. The list is `DEFAULT_CONFIG_LOCATIONS` near the top of the settings code in `booktools.py`.
- `merge` has the section `[merge]`. The older names `merge-epubs` and `merge-pdfs` keep their own sections, which only they read.
- Passwords are never read from the file (it is plain text). Use a password file or an environment variable instead (see `--help` of `merge` and `unlock-pdfs`).
- A mistake in the file is explained in plain words ("unknown setting ...", "must be one of ..."). A broken file that was found automatically is skipped with a warning; one you named with `--config` stops the command.

### What `-o` means
| Command | `-o` is... |
|---|---|
| `merge` (also `merge-epubs`, `merge-pdfs`) | the **file name** of the merged book (default `merged.epub` / `merged.pdf`). With `--each-folder` it is the **folder** the results go to. |
| `convert` | the output **file** (or a folder to put it in); with `--batch`, the output **folder**. |
| `pdf2epub` | the output **file**. |
| `fast-epub` | the **folder** for the result. |
| `compress` | the **folder** for the small copies (default: next to each original as `name.small.ext`). With one input file, a file name ending in `.epub` / `.pdf` also works. |
| `unlock-pdfs` | the **folder** for the unlocked copies (default `./unlocked_pdfs`). |
| `rename-epubs` | the **folder** to save renamed copies in (default: rename in place). |
| `validate`, `check-links` | a text **file** that also gets the report. |
| `metadata`, `reorder` | save a changed **copy** (a file name, or a folder) instead of changing the file itself. |

### No nesting (`--flat`)
By default a merged book has one contents entry per book, with that book's chapters inside it. `--flat` (also written `--no-nesting`, `--flat-toc` for EPUBs, `--keep-bookmarks-only` for PDFs) lists all chapters on one level, so an extra single-chapter file is treated exactly like the chapters of the other books. For EPUBs it also leaves out the generated cover, description and details pages, because those belong to a book entry.

### Batch work and ignoring things
- **`--each-folder`** (`merge`): every sub-folder of the folder you name (default: the current folder) is merged into its own file, named after the folder (`Saga/` becomes `Saga.pdf`). Folders with fewer than two files are skipped, one failing folder never stops the others, and you see a plan first (`--dry-run` shows only the plan). `-o FOLDER` chooses where the results go.
- **`--compress LEVEL`** (`merge`): also make a smaller copy of each merged file (`name.small.ext`) right after merging.
- **`--ignore PATTERN`** (every command that looks for files): leave out files and folders whose name matches. `*` `?` `[abc]` work, capital letters do not matter, and you can repeat it: `--ignore compiled_and_compressed --ignore "*.small.*"`. In `booktools.ini` write `ignore = old; *.tmp`; patterns from the file and the command line are added together.

For example, one command replaces a shell loop that merges each sub-folder and compresses the result:
```
python booktools.py merge --each-folder --ignore compiled_and_compressed --compress balanced -y
```

### Seeing and changing a book's details (`metadata`)
```
python booktools.py metadata "My Book.epub"                          # show title, author, publisher, cover ...
python booktools.py metadata "My Book.epub" --title "My Book" --author "Jane Doe" --series "The Saga" --series-index 2
python booktools.py metadata "My Book.epub" --cover cover.jpg         # replace the cover, or add one
python booktools.py metadata "My Book.epub" --edit                    # asks for every detail, one by one
python booktools.py metadata Saga -y --publisher "Acme"               # every book in a folder
```
- Details you can set: `--title --author --publisher --language --description --date --subject --rights --series --series-index --isbn --cover`, and `--clear DETAIL` removes one. Repeat `--author` / `--subject` for several.
- With nothing to change, the details are only shown. A change is saved in the file itself after a safety copy `name.epub.bak` is made next to it (`--no-backup` skips it; `-o` saves a changed copy instead; `--dry-run` only shows what would change). Pictures, text and layout are never touched. Changing several files at once asks once first (`-y` skips that).
- PDFs: `--description` is the PDF's Subject and `--subject` its keywords; `--creator` and `--producer` exist only for PDFs, while publisher, date, rights, series, ISBN and cover are EPUB-only and are skipped with a note. A locked PDF is not changed (use `unlock-pdfs` first) but can be shown with `--password`.

#### More EPUB details and the table of contents (need `pip install lxml`)

```
python booktools.py metadata book.epub --subtitle "A tale" --contributor "Jane Roe|Roe, Jane|trl"
python booktools.py metadata book.epub --a11y-hazard none --access-mode textual
python booktools.py metadata book.epub --web                    # a form in your browser
python booktools.py toc book.epub                               # list the contents and their ids
python booktools.py toc book.epub --rename "toc.3=The Storm"
```

`python booktools.py help metadata` lists every option; `""` removes a detail. The web form prints an address with a secret key in it: open that exact address, and don't share it.

### Moving chapters and books around (`reorder`)
```
python booktools.py reorder "Saga.epub" --show                      # the numbered list of chapters
python booktools.py reorder "Saga.epub"                             # asks for your moves, one by one
python booktools.py reorder "Saga.epub" --do "move 9 before 1" --do "move 12,13 into 5"
python booktools.py reorder "Saga.epub" --plan moves.txt            # the same moves, one per line
python booktools.py reorder "Report.pdf" --pages --do "move 10-12 before 1"
```
Every entry has a fixed number that does not change while you move things. The moves: `move 5 before|after 2`, `move 5 into 2` (last inside it, `first` for the start), `move 5 out` (out of its parent, right behind it), `move 5 root`, `up` / `down` / `top` / `bottom`, `indent` / `outdent`, `rename 5 New title`, and several at once with `5,7,10-12`. Moving something takes everything inside it along, so a whole book moves with its chapters, and a chapter can be moved into another book. In the question mode you can also type `list`, `undo`, `done` (save) and `quit`.
- **EPUB**: the contents list is rewritten (both the `nav` and the `.ncx` file) and the reading order follows it; `--toc-only` changes only the contents list.
- **PDF**: bookmarks and the pages they own move together (pages before the first bookmark stay in front); `--pages` moves single pages instead and the bookmarks follow their pages. Links between pages and page labels are not carried over to the rearranged copy.
- **In the browser (`--ui`)**: `python booktools.py reorder "Saga.epub" --ui` opens a page on your own device (nothing goes online). Drag the ☰ grip of an entry (upper part of a row = before it, middle = inside it, lower part = after it) or use its buttons (up, down, inside the entry above, out one level, rename). Big books start collapsed, so a whole volume is one row to move. When you press **Save**, the page sends the matching command to the terminal, which prints it (so you can reuse it with `--do`) and runs it. **Cancel** changes nothing. On a phone or when no browser opens, copy the printed address (`--no-browser`; `--port` picks the port).
- A safety copy `name.bak` is made before the file changes (`--no-backup`, `-o` and `--dry-run` work as in `metadata`).

### Choosing the order of the files before a merge
`merge` accepts `--arrange` (move the files around yourself, or `drop 3` to leave one out) and `--order-file order.txt` (file names, one per line, in the order you want; names it does not list follow in their usual order). To put books under a common parent or group, merge them and use `reorder` afterwards.

## License

MIT, see `LICENSE`. The `serve` command is the code of
[epub-server](https://github.com/official-kandoamoa/epub-server).
