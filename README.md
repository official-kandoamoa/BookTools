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

### Settings file (`booktools.ini`)
Every option of every command can be saved in one settings file, so you do not have to type it each time. It works the same way for all commands (it is the settings file `serve` always had, made universal).

```
python booktools.py merge-epubs --init-config     (writes booktools.ini here, with every setting explained)
python booktools.py compress --check-config       (says whether the file is valid)
```
- Open `booktools.ini` in any text editor. Each command has its own section named after it (`[merge-epubs]`, `[compress]`, `[serve]` ...), and `[general]` is for everything. To use a setting, remove the `#` in front of it and change the value.
- A setting is the name of the command-line option, with `_` instead of `-`: `--cover-format jpg` is `cover_format = jpg`, `--dry-run` is `dry_run = yes`.
- **What you type on the command line always wins over the file**, and the file wins over the built-in defaults. `--no-config` ignores the file for one run; `--config FILE` uses another file.
- `[general]` has two settings of its own: `auto_apply_custom_settings` (yes = the file is used automatically, no = only with `--config`) and `answer` (ask, yes or no: the same as always typing `-y` or `-n`).
- Where the file is looked for (the first one found is used): `booktools.ini` in the current folder, next to the script, then in your user config folder. The old name `epub_server.ini` still works for `serve`. The list is `DEFAULT_CONFIG_LOCATIONS` near the top of the settings code in `booktools.py`.
- Passwords are never read from the file (it is plain text). Use a password file or an environment variable instead (see `--help` of `merge-pdfs` and `unlock-pdfs`).
- A mistake in the file is explained in plain words ("unknown setting ...", "must be one of ..."). A broken file that was found automatically is skipped with a warning; one you named with `--config` stops the command.

### What `-o` means
| Command | `-o` is... |
|---|---|
| `merge-epubs`, `merge-pdfs` | the **file name** of the merged book (default `merged.epub` / `merged.pdf`). With `--each-folder` it is the **folder** the results go to. |
| `compress` | the **folder** for the small copies (default: next to each original as `name.small.ext`). With one input file, a file name ending in `.epub` / `.pdf` also works. |
| `unlock-pdfs` | the **folder** for the unlocked copies (default `./unlocked_pdfs`). |
| `rename-epubs` | the **folder** to save renamed copies in (default: rename in place). |
| `validate`, `check-links` | a text **file** that also gets the report. |

### No nesting (`--flat`)
By default a merged book has one contents entry per book, with that book's chapters inside it. `--flat` (also written `--no-nesting`, `--flat-toc` for EPUBs, `--keep-bookmarks-only` for PDFs) lists all chapters on one level, so an extra single-chapter file is treated exactly like the chapters of the other books. For EPUBs it also leaves out the generated cover, description and details pages, because those belong to a book entry.

### Batch work and ignoring things
- **`--each-folder`** (`merge-epubs`, `merge-pdfs`): every sub-folder of the folder you name (default: the current folder) is merged into its own file, named after the folder (`Saga/` becomes `Saga.pdf`). Folders with fewer than two files are skipped, one failing folder never stops the others, and you see a plan first (`--dry-run` shows only the plan). `-o FOLDER` chooses where the results go.
- **`--compress LEVEL`** (`merge-epubs`, `merge-pdfs`): also make a smaller copy of each merged file (`name.small.ext`) right after merging.
- **`--ignore PATTERN`** (every command that looks for files): leave out files and folders whose name matches. `*` `?` `[abc]` work, capital letters do not matter, and you can repeat it: `--ignore compiled_and_compressed --ignore "*.small.*"`. In `booktools.ini` write `ignore = old; *.tmp`; patterns from the file and the command line are added together.

For example, one command replaces a shell loop that merges each sub-folder and compresses the result:
```
python booktools.py merge-pdfs --each-folder --ignore compiled_and_compressed --compress balanced -y
```

