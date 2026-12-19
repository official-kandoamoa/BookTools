# booktools

Five small tools for ebooks and PDFs, all in one file (`booktools.py`).

| Command | What it does |
|---|---|
| `merge-epubs` | Joins several EPUB books into one, with a table of contents that has one entry per book (plus cover, description and details pages when the book has them). |
| `merge-pdfs` | Joins several PDFs into one, with a bookmark per file. You can take only some pages of a file. |
| `unlock-pdfs` | Makes unlocked copies of PDFs (removes printing/copying restrictions, or the open password if you give it). Your originals are never changed. |
| `rename-epubs` | Renames EPUB files to their real title (and author). |
| `validate` | Checks EPUBs and PDFs for problems and says PASS, FAIL or UNCHECKED for each. EPUBs use the official EPUBCheck when available (otherwise a basic built-in check); PDFs get a strict structure check and a page-by-page read. Works on files, a folder, or a folder with sub-folders (`-r`); `--json` saves a full report. |
| `compress` | Makes EPUBs and PDFs smaller. `--level safe` changes nothing you can see; `balanced` (default) lightens photos; `strong` makes the smallest file. Your originals are never changed; the small copy is saved as `name.small.epub` / `name.small.pdf`. |
| `check-links` | Checks that the files a book or web page links (css, js, images, other pages, "#places") really exist. Works on an EPUB, one page, or a whole folder. |
| `serve` | Opens an EPUB, or a folder of PDFs, as a small website you read in your browser. |

## What you need

Python 3.8 or newer. Each command needs only what it uses:

| Command | Install first |
|---|---|
| `merge-epubs`, `rename-epubs`, `check-links`, `serve` | nothing |
| `validate` | nothing for the basic EPUB check; `pip install epubcheck` (+ Java) for the full one; `pip install pikepdf pypdf` for PDFs |
| `compress` | nothing for the safe part of EPUBs; `pip install pillow` for pictures; `pip install pikepdf` for PDFs |
| `merge-pdfs` | `pip install pypdf` |
| `unlock-pdfs` | `pip install pikepdf` |

(`pip install pillow` is optional: it lets `merge-epubs` turn a WebP/AVIF cover into PNG or JPG. It always asks first: see "WebP and AVIF covers" below.)

## How to use it

Type these in a terminal, in the folder that holds `booktools.py`:

```
python booktools.py merge-epubs "ebook 1.epub" "ebook 2.epub"
python booktools.py merge-pdfs "part 1.pdf" "part 2.pdf" -o book.pdf
python booktools.py unlock-pdfs "locked.pdf" -p yourpassword
python booktools.py rename-epubs --author
python booktools.py validate my_folder -r
python booktools.py compress book.epub
python booktools.py compress my_folder --level strong
python booktools.py check-links book.epub
python booktools.py check-links my_folder
python booktools.py serve book.epub
```

### Merging a whole folder

Name a folder instead of single files, or name nothing to use the folder you are in:

```
python booktools.py merge-pdfs "C:\path\to\folder"
python booktools.py merge-epubs
```

- The files are put in order by name, with numbers counted as numbers: `Chapter 1`, `Chapter 2`, `Chapter 10`.
- `--sort name` gives plain alphabetical order instead (`Chapter 1`, `Chapter 10`, `Chapter 2`).
- `--reverse` turns the order around, `--dry-run` only shows the order, `-y` skips the "Continue?" question.

- The merged file gets a short title, however many files there are: the name they all start with (`Saga, Vol. 1` ... `Saga, Vol. 100` becomes `Saga`), otherwise the folder's name. `-t "My title"` sets your own.

Every command explains all its options: `python booktools.py merge-pdfs --help`.

## Good to know

- Your original files are never modified (`rename-epubs` only changes file names).
- `unlock-pdfs` only uses passwords that you give it. It never guesses passwords. Use it on PDFs you own or are allowed to unlock.
- Tests: `python -m unittest test_booktools test_serve` (needs `pypdf` and `pikepdf`).

## License

MIT, see `LICENSE`. The `serve` command is the code of
[epub-server](https://github.com/official-kandoamoa/epub-server).

### WebP and AVIF covers
Some readers cannot show a WebP or AVIF cover (they print "[image]"). `merge-epubs` can convert such a cover, but only with your say-so:

- It asks once: `Convert it to PNG? [Y/n, or type png / jpg]`. Press Enter for yes, `n` for no, or type `jpg` to get a JPG instead.
- `-y` always answers yes (no question). `-n` always answers no (the cover stays as it is). Where nobody can answer (no terminal, for example in a script) the answer is no.
- `--cover-format jpg` picks JPG instead of PNG for `-y` and for the Enter answer. JPG files are smaller but cannot be transparent (it becomes white); `--jpg-quality 1-95` sets the quality (default 90).
- `-y` and `-n` answer the other questions too: see "Answering questions automatically" below.

### Answering questions automatically (`-y` and `-n`)
Every command accepts `-y` ("yes") and `-n` ("no"). They answer every yes/no question for you, so nothing waits for a key press, and the answer that was given is printed so you can see what happened. You cannot use both at once.

| Question | `-y` | `-n` |
|---|---|---|
| "Continue?" before a whole folder is merged | continues | stops, nothing is merged |
| "Overwrite?" when the output file already exists | overwrites it | stops, the file is left alone |
| "Convert it to PNG?" for a WebP/AVIF cover | converts | leaves the cover as it is |

- Without `-y` or `-n`, and with no terminal to answer (a script, for example), nothing is asked: a folder is merged, an existing output file is an error (use `--force`), and covers are left alone.
- `unlock-pdfs` asks only for passwords, which `-y` cannot supply. `-n` there means "never ask for a password" (the same as `--no-prompt`).
- The other commands ask no questions; they accept `-y` and `-n` anyway so your habits never cause an error.
