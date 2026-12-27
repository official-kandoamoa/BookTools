# booktools

Thirteen small tools for ebooks and PDFs, all in one file (`booktools.py`).

| Command | What it does |
|---|---|
| `merge` | Joins several EPUB books into one, or several PDFs into one. It sees which kind you gave it. An EPUB gets a table of contents with one entry per book (plus cover, description and details pages when the book has them); a PDF gets a bookmark per file, and you can take only some pages of a file. (`merge-epubs` and `merge-pdfs` still work as older names.) |
| `convert` | Converts one file (many only with `--batch`) between PDF, EPUB, TXT, HTML, MOBI, AZW3, DOCX and FB2 with Calibre; can repair damaged PDFs and badly encoded text and OCR scanned pages; keeps a log. |
| `fast-epub` | Makes a text-only EPUB from a huge PDF or TXT without Calibre. |
| `install` | Installs or updates Calibre (package or newest from its website) and the repair/OCR tools. `install check` changes nothing and lists what is found, missing or broken. |
| `pdf2epub` | Turns a PDF into an EPUB with Calibre. With `--pages N` it splits a big one, converts each piece and merges them; run it again after a stop and it carries on. |
| `unlock-pdfs` | Makes unlocked copies of PDFs (removes printing/copying restrictions, or the open password if you give it). Your originals are never changed. |
| `rename-epubs` | Renames EPUB files to their real title (and author). |
| `validate` | Checks EPUBs and PDFs for problems and says PASS, FAIL or UNCHECKED for each. EPUBs use the official EPUBCheck when available (otherwise a basic built-in check); PDFs get a strict structure check and a page-by-page read. Works on files, a folder, or a folder with sub-folders (`-r`); `--json` saves a full report. |
| `compress` | Makes EPUBs and PDFs smaller. `--level safe` changes nothing you can see; `balanced` (default) lightens photos; `strong` makes the smallest file. Your originals are never changed; the small copy is saved as `name.small.epub` / `name.small.pdf`. |
| `check-links` | Checks that the files a book or web page links (css, js, images, other pages, "#places") really exist. Works on an EPUB, one page, or a whole folder. |
| `metadata` | Shows and changes the details of an EPUB or PDF: title, authors, publisher, language, description, date, subjects, series, ISBN and cover. |
| `reorder` | Moves chapters or whole books around (also into another book), in an EPUB's contents list and reading order or in a PDF's bookmarks and pages. Works in the terminal or on a page in your browser (`--ui`). |
| `serve` | Opens an EPUB, or a folder of PDFs, as a small website you read in your browser. |

## What you need

Python 3.8 or newer. Each command needs only what it uses:

| Command | Install first |
|---|---|
| `merge` (EPUBs), `rename-epubs`, `check-links`, `serve` | nothing |
| `metadata`, `reorder` | nothing for EPUBs; `pip install pypdf` for PDFs (`pillow` only to convert a new cover picture) |
| `validate` | nothing for the basic EPUB check; `pip install epubcheck` (+ Java) for the full one; `pip install pikepdf pypdf` for PDFs |
| `compress` | nothing for the safe part of EPUBs; `pip install pillow` for pictures; `pip install pikepdf` for PDFs |
| `merge` (PDFs) | `pip install pypdf` |
| `convert` | Calibre (`install`); `install fixers` for `--fix` / `--ocr` |
| `fast-epub` | nothing for TXT; `pdftotext` (poppler) for PDF |
| `pdf2epub` | Calibre; `pip install pypdf` only for `--pages` |
| `install` | nothing |
| `unlock-pdfs` | `pip install pikepdf` |

(`pip install pillow` is optional: it lets `merge` turn a WebP/AVIF cover into PNG or JPG. It always asks first: see "WebP and AVIF covers" below.)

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

If the folder holds both EPUBs and PDFs, `merge` stops and asks you to choose: add `--type epub` or `--type pdf`. EPUBs and PDFs are never mixed in one result. Options that belong to one kind only (EPUB: `-d`, `--cover`, `--cover-format`, `--jpg-quality`; PDF: `-p`, `--password`, `--password-env`, `--password-file`, `--no-bookmarks`) are refused for the other kind.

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

## Good to know

- Your original files are only changed by the commands made for it: `rename-epubs` (file names), `metadata` and `reorder` (the book itself). Those two first make a safety copy next to the file (`name.epub.bak` / `name.pdf.bak`), unless you use `-o` (save a copy elsewhere) or `--no-backup`. Every other command only reads them.
- `unlock-pdfs` only uses passwords that you give it. It never guesses passwords. Use it on PDFs you own or are allowed to unlock.
- Tests are in the `tests` folder. Run them all from the main folder with `python -m unittest` (needs `pypdf`, `pikepdf`, `pillow` and `cryptography`; one test is skipped on machines that cannot use the IPv6 address ::1).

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
