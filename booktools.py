#!/usr/bin/env python3
# /// script
# requires-python = ">=3.8"
# dependencies = ["pypdf", "cryptography", "pikepdf", "pillow"]
# ///
"""
booktools.py - fifteen small tools for ebooks and PDFs in one file.

    python booktools.py merge        a.epub b.epub [-o out.epub] [-t TITLE] [-a AUTHOR] ...   (EPUBs or PDFs)
    python booktools.py merge        a.pdf b.pdf [-o out.pdf] ["c.pdf:1-3,7"] [-p PASSWORD] ...
    python booktools.py merge        [folder] [--sort natural|name]   (a whole folder; none = current folder)
    (merge-epubs and merge-pdfs are the older names of the same thing)
    python booktools.py convert      book.pdf -t epub            (one file; --batch for many; --fix, --ocr)
    python booktools.py fast-epub    huge.pdf [--volume 500]   (no Calibre, text only)
    python booktools.py install      [calibre | latest | fixers | check]
    python booktools.py pdf2epub     big.pdf [--pages 500]   (Calibre; splits only with --pages)
    python booktools.py unlock-pdfs  [files or folders] [-p PASSWORD] [-o FOLDER] [--dry-run] ...
    python booktools.py rename-epubs [folder] [--author | --author-first] [--dry-run]
    python booktools.py COMMAND --init-config      (write booktools.ini: every setting of every command)
    python booktools.py validate     [book.epub | file.pdf | folder] [-r] [--json report.json]
    python booktools.py compress     [book.epub | file.pdf | folder] [--level safe|balanced|strong]
    python booktools.py strip-exif   photo.jpg | folder  [-r] [--overwrite]   (GPS and other hidden details)
    python booktools.py check-links  [book.epub | page.html | folder] ...   (are all linked files there?)
    python booktools.py metadata     [book.epub | file.pdf | folder] [--title T] [--author A] [--cover IMG] [--edit] ...
    python booktools.py reorder      book.epub | file.pdf  [--show] [--do "move 5 before 2"] [--ui] ...
    python booktools.py serve        book.epub | file.pdf | folder  [--share] [--port N] ...

Every command has its own help, with all options and examples:
    python booktools.py merge --help

Needs Python 3.8+. A command needs only what it uses:
    merge          EPUBs: nothing (standard library; Pillow is optional, to convert WebP/AVIF covers, asks first;
                   required for --cover all). PDFs: pip install pypdf (Pillow + pdftoppm for --cover all)
    convert        Calibre (install); repair and OCR tools for --fix / --ocr (install fixers)
    strip-exif     nothing for pictures; ffmpeg for videos
    fast-epub      nothing for TXT; pdftotext (poppler) for PDF
    pdf2epub       Calibre; pip install pypdf only for --pages
    install        nothing (it installs the others; "install check" shows what is missing)
    unlock-pdfs    pip install pikepdf
    rename-epubs   nothing (standard library)
    validate       nothing for a basic EPUB check; pip install epubcheck (+ Java) for the full one; pikepdf / pypdf for PDF
    compress       nothing for EPUB without pictures; pip install pillow (pictures), pikepdf (PDF)
    check-links    nothing (standard library)
    metadata       nothing for EPUB (Pillow only to convert a cover picture); pip install pypdf for PDF
    reorder        nothing for EPUB; pip install pypdf for PDF
    serve          nothing (standard library)

Your original files are only changed by the commands whose job it is: rename-epubs (file names), and metadata
and reorder (the book itself, after a safety copy "name.epub.bak" / "name.pdf.bak", unless you use -o or
--no-backup). The other commands only read them.
"""
from __future__ import annotations

import sys

if sys.version_info < (3, 8):  # checked before anything newer is imported or used
    sys.exit(
        'error: booktools.py needs Python 3.8 or newer '
        f'(this is {sys.version_info[0]}.{sys.version_info[1]}). Install a newer Python and run '
        'it with that, e.g. "python3.11 booktools.py serve book.epub".'
    )

if __name__ == "__main__":
    # Ctrl+C while Python is still loading this file would print a long error; nothing exists yet that needs
    # cleaning up, so just leave. (Replaced by the normal handling right before the command starts.)
    import os as _early_os
    import signal as _early_signal
    _early_signal.signal(_early_signal.SIGINT, lambda *_: _early_os._exit(130))

import argparse
import base64
import http.server
import secrets
import urllib.parse
import importlib.util
from itertools import groupby
from collections import Counter
import urllib.request
import platform
import bisect
import configparser
import csv
import datetime
import difflib
import errno
import getpass
import glob
import hashlib
import html
import io
import math
import json
import logging
import html.entities as html_entities
import html.parser
import mimetypes
import os
import posixpath
import re
import shlex
import shutil
import signal
import contextlib
import copy
import fnmatch
import socket
import stat
import subprocess
import sysconfig
import tempfile
import threading
import time
import traceback
import unicodedata
import uuid
import webbrowser
import zipfile
import zlib
import xml.etree.ElementTree as ET
from collections import OrderedDict
from dataclasses import dataclass, field
from html import unescape as html_unescape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Sequence, Set, Tuple
from urllib.parse import quote, unquote, urlsplit
from xml.sax.saxutils import escape, quoteattr

PROG = os.path.basename(sys.argv[0]) if sys.argv and sys.argv[0] else "booktools.py"
__version__ = "1.0.0"

# The two PDF libraries are only imported when a command needs them, so the EPUB commands work without them.
PdfReader = PdfWriter = PdfReadError = None
pikepdf = None


def in_termux():
    """Plain Termux on Android (not a Linux inside proot-distro, which does not set this)."""
    return "com.termux" in os.environ.get("PREFIX", "")


# In Termux pip cannot build these from source; Termux has its own packages or needs build tools first
TERMUX_PACKAGES = {"cryptography": "python-cryptography", "pillow": "python-pillow"}
TERMUX_PIKEPDF_NEEDS = "python-cryptography python-pillow python-lxml qpdf clang cmake ninja"


def termux_install_command(packages):
    ready = [TERMUX_PACKAGES[n.lower()] for n in packages if n.lower() in TERMUX_PACKAGES]
    by_pip = [n for n in packages if n.lower() not in TERMUX_PACKAGES]
    if "pikepdf" in by_pip:
        ready = TERMUX_PIKEPDF_NEEDS.split()
    steps = [f"pkg install {' '.join(ready)}"] if ready else []
    steps += [f"python -m pip install {name}" for name in by_pip]
    return " && ".join(steps)


def pip_command(*packages):
    """The command that installs these packages into the Python that is running this script."""
    if in_termux():
        return termux_install_command(packages)
    names = " ".join(packages)
    if importlib.util.find_spec("pip") is None and shutil.which("uv"):   # uv environments have no pip
        return f'uv pip install --python "{sys.executable}" {names}'
    managed = os.path.join(sysconfig.get_path("stdlib"), "EXTERNALLY-MANAGED")
    if sys.prefix == sys.base_prefix and os.path.exists(managed):        # pip refuses here (Debian, Homebrew)
        return f"pip install {names}  (if pip refuses, use a virtual environment: see 'install' in the README)"
    return f"pip install {names}"


def needs_cryptography(exc):
    """Is this pypdf saying that an AES-protected PDF needs the 'cryptography' package?"""
    return type(exc).__name__ == "DependencyError" and "cryptography" in str(exc)


def require_pypdf():
    global PdfReader, PdfWriter, PdfReadError
    if PdfReader is None:
        try:
            from pypdf import PdfReader as _reader, PdfWriter as _writer
            from pypdf.errors import PdfReadError as _error
        except ImportError:
            sys.exit(f"error: this command needs pypdf. Install it with:  {pip_command('pypdf')}")
        PdfReader, PdfWriter, PdfReadError = _reader, _writer, _error


def require_pikepdf():
    global pikepdf
    if pikepdf is None:
        try:
            import pikepdf as _pikepdf
        except ImportError:
            sys.exit(f"Missing dependency. Install it with:  {pip_command('pikepdf')}")
        pikepdf = _pikepdf


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

# --------------------------------------------------------------------------- small helpers

# Everything a damaged, password-protected or oddly compressed zip entry can raise while it is read.
# Catch this (not just BadZipFile) wherever a book is opened, so one bad file is reported, not a crash.
ZIP_READ_ERRORS = (zipfile.BadZipFile, zlib.error, EOFError, RuntimeError, NotImplementedError, OSError)


def sha1_for_labels(data):
    """SHA-1 where the EPUB standard (font keys) or a cache label needs it, never for security."""
    try:
        return hashlib.sha1(data, usedforsecurity=False)    # Python 3.9+
    except TypeError:
        return hashlib.sha1(data)    # nosec B324 - Python 3.8 has no usedforsecurity flag; not used for security


def local(tag):
    """'{namespace}name' -> 'name'."""
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def natural_key(name):
    """Sort key that puts 'ebook 2' before 'ebook 10'."""
    return [int(p) if i % 2 else p.casefold() for i, p in enumerate(re.split(r"(\d+)", name))]


def unique(values):
    seen, out = set(), []
    for value in values:
        if value and value.casefold() not in seen:
            seen.add(value.casefold())
            out.append(value)
    return out


def same_file(a, b):
    """True if two paths name the same file (also across symlinks and, where the system ignores it, letter case)."""
    try:
        if os.path.exists(a) and os.path.exists(b):
            return os.path.samefile(a, b)
    except OSError:
        pass
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


class Ignorer:
    """Names of files and folders to leave out (--ignore). Wildcards * ? [abc] work and capital letters do
    not matter. A pattern without / is tried on every name along the path below the folder that was given
    (so --ignore old skips a folder called old and everything in it); a pattern with / is tried on that path."""

    def __init__(self, patterns=None):
        self.patterns = []
        for item in patterns or []:
            for piece in re.split(r"[;\n]", item):
                piece = piece.strip()
                if piece:
                    self.patterns.append(piece.replace("\\", "/").strip("/").casefold())
        self.skipped = []

    @classmethod
    def from_args(cls, args):
        return cls(getattr(args, "ignore", None))

    def __bool__(self):
        return bool(self.patterns)

    def matches(self, path, root=None):
        """Should `path` be left out? With `root` (the folder it was found in) every folder name between
        them counts too; without it only the file's own name does."""
        if not self.patterns:
            return False
        path = os.fspath(path)
        if root is not None:
            try:
                path = os.path.relpath(path, root)
            except ValueError:
                pass
        parts = [p for p in path.replace("\\", "/").split("/") if p and p not in (".", "..")]
        if root is None:
            parts = parts[-1:]
        names = [p.casefold() for p in parts]
        prefixes = ["/".join(names[:k]) for k in range(1, len(names) + 1)]
        for pattern in self.patterns:
            candidates = prefixes if "/" in pattern else names
            if any(fnmatch.fnmatchcase(c, pattern) for c in candidates):
                self.skipped.append(path)
                return True
        return False

    def report(self):
        """A one-line note for the end of a command (nothing when nothing was ignored)."""
        if self.skipped:
            unique_names = list(dict.fromkeys(self.skipped))
            shown = ", ".join(unique_names[:3]) + (f", ... ({len(unique_names)} in all)" if len(unique_names) > 3 else "")
            print(f"(ignored by --ignore: {shown})", file=sys.stderr)


def add_ignore_option(parser):
    parser.add_argument("--ignore", action="append", metavar="PATTERN",
                        help="leave out files and folders whose name matches PATTERN: wildcards * ? [abc] work, "
                             "capital letters do not matter; repeat the option for several patterns "
                             "(--ignore old --ignore '*.small.*'), or separate them with ; in a settings file")


SORT_MODES = ("natural", "name")


def sort_key(mode):
    """How file names are put in order. 'natural' counts numbers as numbers (part 2 comes before part 10);
    'name' is plain alphabetical order, letter by letter (part 10 comes before part 2)."""
    if mode == "natural":
        return lambda name: (natural_key(name), name)
    return lambda name: (name.casefold(), name)


def files_in_folder(folder, extension, sort="natural", reverse=False, skip=None, ignore=None):
    """The files of one type directly inside `folder` (not in its sub-folders), in order.

    Hidden files (names that start with a dot, such as the '._x.pdf' copies macOS leaves behind) and the
    file `skip` (the output file, so a merge is never fed its own result) are left out."""
    try:
        names = os.listdir(folder)
    except OSError as exc:
        raise ValueError(f"cannot read the folder {folder}: {exc.strerror or exc}")
    found = sorted((n for n in names
                    if n.lower().endswith(extension) and not n.startswith(".")
                    and os.path.isfile(os.path.join(folder, n))),
                   key=sort_key(sort), reverse=reverse)
    paths = [os.path.normpath(os.path.join(folder, n)) for n in found]
    return [p for p in paths if not (skip and same_file(p, skip)) and not (ignore and ignore.matches(p, folder))]


def gather_inputs(arguments, extension, sort="natural", reverse=False, skip=None, ignore=None):
    """Turn what was typed on the command line into the list of files to merge.

    A file stands for itself and keeps the place where it was typed. A folder stands for every file of that
    type inside it, in the chosen order. A pattern such as part*.pdf (which Windows does not expand by itself)
    stands for the files that match it, in the chosen order. With nothing typed, the current folder is used.
    Returns (files, expanded); `expanded` is True when anything came from a folder or a pattern."""
    files, expanded = [], False
    for argument in arguments or ["."]:
        if os.path.isdir(argument):
            files += files_in_folder(argument, extension, sort, reverse, skip, ignore)
            expanded = True
        elif not os.path.exists(argument) and any(c in argument for c in "*?["):
            matches = [m for m in glob.glob(argument)
                       if os.path.isfile(m) and m.lower().endswith(extension)
                       and not os.path.basename(m).startswith(".") and not (skip and same_file(m, skip))
                       and not (ignore and ignore.matches(m))]
            if not matches:
                raise ValueError(f"no {extension} files match: {argument}")
            files += sorted(matches, key=sort_key(sort), reverse=reverse)
            expanded = True
        elif not (ignore and ignore.matches(argument)):
            files.append(argument)
    return files, expanded


def add_answer_options(parser, asks=True):
    """-y / -n: the answer to every yes/no question the command would ask, so nothing waits for you."""
    group = parser.add_mutually_exclusive_group()
    if asks:
        group.add_argument("-y", "--yes", action="store_true",
                           help="answer 'yes' to every yes/no question, so none is asked (continue with a whole "
                                "folder, overwrite an existing output file, convert images ...)")
        group.add_argument("-n", "--no", action="store_true",
                           help="answer 'no' to every yes/no question, so none is asked (a 'no' to 'Continue?' or "
                                "to 'Overwrite?' stops the command before it changes anything)")
    else:
        group.add_argument("-y", "--yes", action="store_true",
                           help="accepted for convenience: this command asks no yes/no questions")
        group.add_argument("-n", "--no", action="store_true",
                           help="accepted for convenience: this command asks no yes/no questions")


def answer_mode(args):
    """'yes' (-y), 'no' (-n) or None (ask the person)."""
    return "yes" if getattr(args, "yes", False) else "no" if getattr(args, "no", False) else None


def ask_yes_no(question, default, mode=None):
    """The answer to a yes/no question: True or False. With -y or -n (`mode`) nobody is asked; the automatic
    answer is shown so it is clear what happened. None when nobody can answer (no terminal).
    `default` is what an empty answer (or the end of the input) means."""
    if mode in ("yes", "no"):
        print(f"{question} {'yes' if mode == 'yes' else 'no'} (-{mode[0]})", file=sys.stderr)
        return mode == "yes"
    if not sys.stdin or not sys.stdin.isatty():
        return None
    hint = "[Y/n]" if default else "[y/N]"
    while True:
        try:
            answer = input(f"{question} {hint} ").strip().lower()
        except EOFError:
            return default
        if answer == "":
            return default
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        print("Please answer y or n.", file=sys.stderr)


def consent_to_fix(what, mode):
    """Show a chapter fix and apply it only if the person agrees (-y agrees, -n refuses)."""
    print(what)
    answer = ask_yes_no("  Apply this fix?", False, mode)
    if answer is None:
        print("  (not applied: a fix needs your OK; add -y to accept fixes without being asked)")
    return bool(answer)


class _Tee:
    """Writes to the screen and to a file at once (the file does not get the one-line progress updates)."""

    def __init__(self, screen, handle):
        self.screen, self.handle = screen, handle

    def write(self, text):
        self.screen.write(text)
        if "\r" not in text:
            self.handle.write(text)
        return len(text)

    def flush(self):
        self.screen.flush()
        self.handle.flush()

    def __getattr__(self, name):
        return getattr(self.screen, name)


@contextlib.contextmanager
def save_report(path):
    """-o FILE: everything the command prints is also saved in FILE."""
    if not path:
        yield
        return
    try:
        handle = open(path, "w", encoding="utf-8")
    except OSError as exc:
        sys.exit(f"error: cannot write {path}: {exc.strerror or exc}")
    screen = sys.stdout
    sys.stdout = _Tee(screen, handle)
    try:
        yield
    finally:
        sys.stdout = screen
        handle.close()
        print(f"Report saved to {path}")


def announce_files(files, expanded, args):
    """Show the order the files will be merged in (when they came from a folder, or with --dry-run).

    Returns an exit code if the run should stop here (--dry-run, or the answer was 'no'), else None."""
    manual = getattr(args, "manual_order", False)
    if not (expanded or args.dry_run or manual):
        return None
    if manual:
        print(f"{len(files)} files, in the order you chose:")
    elif expanded:
        how = ("sorted by name, numbers counted as numbers (part 2 before part 10)" if args.sort == "natural"
               else "sorted by name, letter by letter (part 10 before part 2)")
        print(f"{len(files)} files, {how}{', last to first' if args.reverse else ''}:")
    else:
        print(f"{len(files)} files, in the order given:")
    for n, name in enumerate(files, 1):
        print(f"  {n}. {name}")
    if args.dry_run:
        print("(preview only - nothing was merged)")
        return 0
    if (expanded or manual) and not getattr(args, "no_confirm", False) and ask_yes_no("Continue?", True, answer_mode(args)) is False:
        print("Stopped: nothing was merged.", file=sys.stderr)
        return 1
    return None


def add_folder_options(parser):
    """The options that decide which files of a folder are merged, and in which order."""
    parser.add_argument("--sort", choices=SORT_MODES, default="natural",
                        help="order of the files found in a folder: 'natural' (default) counts numbers as numbers, "
                             "so part 2 comes before part 10; 'name' is plain alphabetical order, so part 10 "
                             "comes before part 2")
    parser.add_argument("--reverse", action="store_true", help="put the files found in a folder in the opposite order")
    parser.add_argument("--dry-run", action="store_true", help="only show the order the files would be merged in")
    add_answer_options(parser)
    add_ignore_option(parser)
    parser.add_argument("--each-folder", action="store_true",
                        help="batch mode: every sub-folder of the folder you name (or of the current folder) is merged "
                             "into its own file, named after the folder (Saga/ -> Saga.epub). With this, -o names the "
                             "FOLDER the results go to (default: the folder you named), and -t/-a/-d cannot be used")
    parser.add_argument("--arrange", action="store_true",
                        help="before merging, choose the order of the files yourself: move them around, or leave some "
                             "out (needs a terminal; type 'help' there for the moves)")
    parser.add_argument("--order-file", metavar="FILE",
                        help="a text file with the file names in the order you want, one per line (files it does not "
                             "name follow in their usual order); the same as --arrange without the questions")
    parser.add_argument("--compress", metavar="LEVEL", choices=tuple(COMPRESS_LEVELS),
                        help="after merging, also make a smaller copy with the compress command, at this level "
                             "(safe, balanced or strong; see 'help compress' for what they mean); the copy is saved "
                             "next to the merged file as name.small.ext")


# Words that cannot end the shared start of some titles: "Saga, Vol." gives "Saga", "Harry Potter and the" gives
# "Harry Potter".
TITLE_FILLER = {"vol", "vols", "volume", "volumen", "book", "bk", "part", "pt", "tome", "no", "number", "issue",
                "chapter", "band", "teil", "livre", "libro", "livro",
                "the", "a", "an", "and", "of", "in", "to", "on", "for", "&", "de", "la", "le", "les", "el", "der",
                "die", "das", "und", "et"}
MAX_JOINED_TITLES = 2           # this many different titles are still joined with " + "
MAX_COMBINED_DESCRIPTIONS = 3   # more different descriptions than this are not stuck together
MAX_NAMED_AUTHORS = 3           # more different authors than this become "First Author et al."


def common_title_start(titles):
    """What all the titles begin with, when that names a series: 'Saga' for 'Saga, Vol. 1' ... 'Saga, Vol. 100'.
    None when they share nothing that is worth using (for example only 'The', or only 'Volume')."""
    shared = []
    for group in zip(*(t.split() for t in titles)):
        if len({w.casefold() for w in group}) != 1:
            break
        shared.append(group[0])
    while shared and (not re.search(r"\w", shared[-1])
                      or re.sub(r"[^\w&]", "", shared[-1]).casefold() in TITLE_FILLER):
        shared.pop()
    text = " ".join(shared).rstrip(" ,;:.-\u2013\u2014")
    return text if len(re.findall(r"[^\W\d_]", text)) >= 2 else None


def merged_title(titles, folder_name=None):
    """A short title for a merged book, however many books go into it.

    One title: that title. A name all the titles start with: that name. Two different titles: both, joined
    with ' + '. Otherwise the name of the folder they came from, and failing that 'First title and N more'."""
    distinct = unique(titles)
    if len(distinct) <= 1:
        return distinct[0] if distinct else (folder_name or "Merged book")
    series = common_title_start(distinct)
    if series:
        return series
    if len(distinct) <= MAX_JOINED_TITLES:
        return " + ".join(distinct)
    return folder_name or f"{distinct[0]} and {len(distinct) - 1} more"


def folder_name_of(files, expanded):
    """The name of the folder the files came from, if they all came from the same one (else None)."""
    if not expanded or not files:
        return None
    folders = {os.path.dirname(os.path.abspath(f)) for f in files}
    return (os.path.basename(folders.pop()) or None) if len(folders) == 1 else None


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def warn(msg: str) -> None:
    print(f"[warn] {msg}", file=sys.stderr)


def make_console_safe() -> None:
    """Never crash on odd characters in file names (e.g. cp1252 consoles)."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except Exception:
            pass


# ---------------------------------------------------------------------------
# merge-epubs
# ---------------------------------------------------------------------------

MERGE_EPUBS_HELP = r"""
merge-epubs: merge two or more EPUB files into a single EPUB.

Needs Python 3.8+ and nothing else (standard library only). Pillow (pip install pillow) or the 'dwebp' tool
is optional: with one of them a cover image stored as WebP can be converted to PNG or JPG (after asking you), see the
note near the end of this text.

Examples
    python booktools.py merge-epubs "ebook 1.epub" "ebook 2.epub"
    python booktools.py merge-epubs vol1.epub vol2.epub vol3.epub -o omnibus.epub -t "The Complete Saga" -d "All three volumes."
    python booktools.py merge-epubs                    # merges every .epub in the current folder (asks first)
    python booktools.py merge-epubs "D:\My Books\Saga" # merges every .epub in the folder you name
    python booktools.py merge-epubs Saga --sort name   # plain alphabetical order instead of number order
    python booktools.py merge-epubs Saga --dry-run     # only shows the order, merges nothing
    python booktools.py merge-epubs Saga "extra.epub"  # a folder, then one more book at the end

What the merged book looks like
  * The books follow each other in the order you list them. A folder you name (or the current folder, when
    you name nothing) stands for all the .epub files directly inside it, in name order: by default numbers
    count as numbers ("book 2" before "book 10"); --sort name gives plain alphabetical order ("book 10"
    before "book 2"); --reverse turns the order around. Names starting with a dot are skipped, and so is the
    output file. A pattern like "vol*.epub" works too (Windows does not expand it for you). --dry-run only
    shows the order; -y skips the question before a whole folder is merged.
  * Every book keeps its own CSS, fonts, images and internal links: its files go into their own sub-folder
    (book1/, book2/, ...), keeping their relative layout, so identical file names (cover.jpg, style.css)
    cannot clash.
  * The table of contents has one entry per book. Under it come a "Cover" link, a "Description" chapter and
    a "Details" page (when the book has a cover image, a description, or details such as author, publisher,
    subjects, date, ISBN or rights, respectively), followed by that book's own chapters, nested as they were
    in the original book. A book that has none of these simply gets none of these pages. A book that has no
    table of contents of its own gets one entry per section. No separate cover page is generated when a book
    already opens with its own; in that case the description and details pages follow that cover. The labels
    ("Cover", "Description", "Details", "Author", ...) are translated for common languages, following each
    book's own language.
    --flat-toc puts all chapters on a single level instead, without book entries and without the generated
    cover and description pages (neither in the contents nor in the reading order).
  * Metadata is combined: authors and contributors (with their roles and sort names), languages, publishers,
    subjects, rights, the first publication date and any ISBNs. The title stays short, however many
    books there are: the name they all start with ("Saga" for "Saga, Vol. 1" ... "Saga, Vol. 100"); for two
    books with nothing in common both titles joined with "+"; otherwise the name of the folder, or "First title
    and N more". -t sets your own. Each book's own title also stays in the contents list. Descriptions are
    kept too: one the books share (or the only one there is) is used as it is, up to three different ones
    are all kept and labelled with their book's title (with more, the merged book gets no description of its
    own, because every book keeps its description on its own page); -d sets your own (-d "" leaves the description out). The cover comes from the first
    book that has one; --cover N prefers the N-th book. Series information is not carried over (a warning
    says so).
  * The result is EPUB 3 if any input is EPUB 3, otherwise EPUB 2. A legacy NCX contents file is always
    included, so older readers work as well.

Your original files are only read, never modified. An existing output file is only replaced after
confirmation (or with --force). Set SOURCE_DATE_EPOCH for byte-identical rebuilds.

What is changed inside a book's files (everything else is copied byte for byte):
  * Cover repair: some books keep WebP data in a file called cover.png (or declare the wrong image type).
    Several readers (MuPDF-based ones, for example) cannot show WebP/AVIF and print "[image]" instead. The
    script checks the real bytes of each cover. A wrong declared image type is corrected. A WebP/AVIF cover
    is only converted after you agree: you are asked once ("Convert them to PNG? [Y/n, or type png / jpg]").
    -y answers yes (no question), -n answers no (the covers stay as they are), and where nobody can answer
    (no terminal) the answer is no. --cover-format png|jpg picks the new format (default png; jpg is smaller
    but flattens transparency to white; --jpg-quality sets its quality). The converted file gets the new
    extension and the book's own references to it are updated. Needs Pillow (or dwebp for WebP -> PNG).
  * Root-absolute links: a link such as src="/OEBPS/images/a.png" points into the original archive. It is
    rewritten to the file's new location (links inside XHTML, CSS and SVG files only).
"""


NS_DC = "http://purl.org/dc/elements/1.1/"


NS_OPF = "http://www.idpf.org/2007/opf"


NS_OPS = "http://www.idpf.org/2007/ops"


NCX_TYPE = "application/x-dtbncx+xml"


# The only two "encryption" schemes that are really just font obfuscation (not DRM):
FONT_IDPF = "http://www.idpf.org/2008/embedding"


FONT_ADOBE = "http://ns.adobe.com/pdf/enc#RC"


# Files that sometimes ride along in an EPUB archive without being part of the book (no warning for these):
JUNK_FILES = {".DS_Store", "Thumbs.db", "iTunesMetadata.plist", "iTunesArtwork", "calibre_bookmarks.txt"}


# Refuse to unpack absurdly large books (guards against zip bombs; the merge holds one file in memory at a time).
MAX_UNPACKED_BYTES = 4 * 1024 ** 3


# EPUB 3 metadata that the merged book cannot carry over (reported once per book as a warning):
DROPPED_META_PROPERTIES = {"belongs-to-collection", "collection-type", "group-position",
                           "media:duration", "media:active-class", "media:playback-active-class", "media:narrator"}


DROPPED_META_NAMES = {"calibre:series", "calibre:series_index"}


XHTML_TYPE = "application/xhtml+xml"


XHTML11_DOCTYPE = ('<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.1//EN" '
                   '"http://www.w3.org/TR/xhtml11/DTD/xhtml11.dtd">')


# Files whose text may contain links that have to be rewritten:
TEXT_TYPES = (XHTML_TYPE, "text/html", "text/css", "image/svg+xml")


ABSOLUTE_LINK = re.compile(
    r"""(?P<pre>\b(?:href|src|poster|data|xlink:href)\s*=\s*["']|url\(\s*["']?|@import\s+["'])"""
    r"""/(?!/)(?P<path>[^"'()\s#?<>]+)""", re.I)
# Every ABSOLUTE_LINK match has a quote or "(" (and maybe spaces) right before its "/", so a file without one of
# those cannot contain a match. This cheap search lets most files skip the much slower full pattern.
ABSOLUTE_LINK_HINT = re.compile(r"""["'(]\s*/(?!/)""")
# A relative link that starts by climbing out of its folder ("../x"). When it climbs out of the whole book (for
# example "../OEBPS/ch2.xhtml" from OEBPS/ch1.xhtml) it cannot stay as written once the book lives in a folder.
CLIMBING_LINK = re.compile(
    r"""(?P<pre>\b(?:href|src|poster|data|xlink:href)\s*=\s*["']|url\(\s*["']?|@import\s+["'])"""
    r"""(?P<path>\.\./[^"'()\s#?<>]*)""", re.I)


CONTAINER_XML = """<?xml version="1.0" encoding="utf-8"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
  <rootfiles>
    <rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/>
  </rootfiles>
</container>
"""


def explain_os_error(exc):
    """A file-system error in plain words (and say that the original file was not touched)."""
    code = getattr(exc, "errno", None)
    reasons = {errno.ENOSPC: "the disk is full", errno.EFBIG: "the file would be too large for this disk or folder",
               errno.EACCES: "no permission to write there", errno.EPERM: "no permission to write there",
               errno.EROFS: "that place is read-only"}
    if getattr(errno, "EDQUOT", None):
        reasons[errno.EDQUOT] = "the disk quota is used up"
    return reasons.get(code) or getattr(exc, "strerror", None) or str(exc)


_leftover_folders_checked = set()


def note_old_leftovers(folder):
    """Say so (once per folder) when files from an earlier run that was killed are lying around: a run that is
    stopped with Ctrl+C or a normal close cleans up after itself, but one that is killed outright (power cut,
    "End task", kill -9) cannot. Nothing is deleted; only old files of the kinds this tool makes are listed."""
    folder = os.path.abspath(folder or ".")
    if folder in _leftover_folders_checked:
        return
    _leftover_folders_checked.add(folder)
    old = []
    try:
        base = glob.escape(folder)
        for pattern in ("*.epub.part", "*.pdf.part", ".unlock_*.tmp", ".booktools_*.tmp"):
            for path in glob.glob(os.path.join(base, pattern)):
                try:
                    if time.time() - os.path.getmtime(path) > 600:      # younger ones may belong to a run in progress
                        old.append(os.path.basename(path))
                except OSError:
                    pass
    except Exception:
        return
    if old:
        shown = ", ".join(sorted(old)[:5]) + (f" and {len(old) - 5} more" if len(old) > 5 else "")
        print(f"note: {len(old)} unfinished file(s) from an earlier run that was killed are in {folder}: {shown}. "
              f"They are incomplete and safe to delete.", file=sys.stderr)


class EpubError(Exception):
    """A problem with an input book that makes merging impossible."""


class Labels(NamedTuple):
    """The few words the script adds to a book itself."""
    cover: str
    description: str
    section: str
    contents: str
    details: str
    author: str
    contributor: str
    publisher: str
    subjects: str
    language: str
    published: str
    isbn: str
    rights: str


LABELS = {
    "en": Labels("Cover", "Description", "Section", "Contents", "Details", "Author", "Contributor", "Publisher", "Subjects", "Language", "Published", "ISBN", "Rights"),
    "de": Labels("Cover", "Beschreibung", "Abschnitt", "Inhalt", "Details", "Autor", "Mitwirkende", "Verlag", "Themen", "Sprache", "Erschienen", "ISBN", "Rechte"),
    "fr": Labels("Couverture", "Description", "Section", "Table des matières", "Détails", "Auteur", "Contributeur", "Éditeur", "Sujets", "Langue", "Publication", "ISBN", "Droits"),
    "es": Labels("Portada", "Descripción", "Sección", "Contenido", "Detalles", "Autor", "Colaborador", "Editorial", "Temas", "Idioma", "Publicado", "ISBN", "Derechos"),
    "it": Labels("Copertina", "Descrizione", "Sezione", "Indice", "Dettagli", "Autore", "Collaboratore", "Editore", "Argomenti", "Lingua", "Pubblicato", "ISBN", "Diritti"),
    "pt": Labels("Capa", "Descrição", "Seção", "Conteúdo", "Detalhes", "Autor", "Colaborador", "Editora", "Assuntos", "Idioma", "Publicado", "ISBN", "Direitos"),
    "nl": Labels("Omslag", "Beschrijving", "Sectie", "Inhoud", "Details", "Auteur", "Bijdrager", "Uitgever", "Onderwerpen", "Taal", "Gepubliceerd", "ISBN", "Rechten"),
    "sv": Labels("Omslag", "Beskrivning", "Avsnitt", "Innehåll", "Detaljer", "Författare", "Medverkande", "Förlag", "Ämnen", "Språk", "Utgiven", "ISBN", "Rättigheter"),
    "da": Labels("Omslag", "Beskrivelse", "Afsnit", "Indhold", "Detaljer", "Forfatter", "Bidragyder", "Forlag", "Emner", "Sprog", "Udgivet", "ISBN", "Rettigheder"),
    "no": Labels("Omslag", "Beskrivelse", "Avsnitt", "Innhold", "Detaljer", "Forfatter", "Bidragsyter", "Forlag", "Emner", "Språk", "Utgitt", "ISBN", "Rettigheter"),
    "nb": Labels("Omslag", "Beskrivelse", "Avsnitt", "Innhold", "Detaljer", "Forfatter", "Bidragsyter", "Forlag", "Emner", "Språk", "Utgitt", "ISBN", "Rettigheter"),
    "fi": Labels("Kansi", "Kuvaus", "Osa", "Sisällys", "Tiedot", "Kirjoittaja", "Avustaja", "Kustantaja", "Aiheet", "Kieli", "Julkaistu", "ISBN", "Oikeudet"),
    "pl": Labels("Okładka", "Opis", "Sekcja", "Spis treści", "Szczegóły", "Autor", "Współtwórca", "Wydawca", "Tematy", "Język", "Data wydania", "ISBN", "Prawa"),
    "cs": Labels("Obálka", "Popis", "Oddíl", "Obsah", "Podrobnosti", "Autor", "Přispěvatel", "Nakladatel", "Témata", "Jazyk", "Vydáno", "ISBN", "Práva"),
    "ru": Labels("Обложка", "Описание", "Раздел", "Содержание", "Сведения", "Автор", "Участник", "Издатель", "Темы", "Язык", "Опубликовано", "ISBN", "Права"),
    "tr": Labels("Kapak", "Açıklama", "Bölüm", "İçindekiler", "Ayrıntılar", "Yazar", "Katkıda bulunan", "Yayıncı", "Konular", "Dil", "Yayın tarihi", "ISBN", "Haklar"),
    "ja": Labels("表紙", "説明", "セクション", "目次", "詳細", "著者", "寄稿者", "出版社", "主題", "言語", "出版日", "ISBN", "権利"),
    "zh": Labels("封面", "简介", "章节", "目录", "详情", "作者", "贡献者", "出版社", "主题", "语言", "出版日期", "ISBN", "版权"),
}


def labels_for(lang):
    """The labels for a language code such as 'de', 'de-AT' or 'pt_BR' (English when unknown)."""
    primary = (lang or "en").lower().replace("_", "-").split("-")[0]
    return LABELS.get(primary, LABELS["en"])


def text_of(el):
    """All text inside an element, whitespace normalised."""
    return " ".join("".join(el.itertext()).split())


def block_text(el):
    """Like text_of, but keeps line breaks (descriptions often consist of several paragraphs)."""
    raw = "".join(el.itertext()).replace("\r\n", "\n").replace("\r", "\n")
    text = "\n".join(" ".join(line.split()) for line in raw.split("\n"))
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def parse_xml(data):
    return parse_untrusted_xml(data.lstrip())


def is_external(href):
    return re.match(r"[A-Za-z][A-Za-z0-9+.\-]*:", href) is not None


def make_id(prefix, original):
    return re.sub(r"[^A-Za-z0-9_.\-]", "_", f"{prefix}_{original}")


def reserve_id(used, base):
    """`base`, or `base_2`, `base_3` ... if that is taken; the result is recorded in `used`."""
    new_id, count = base, 1
    while new_id in used:
        count += 1
        new_id = f"{base}_{count}"
    used.add(new_id)
    return new_id


def attrs(pairs):
    """{'id': 'x', 'href': 'y'} -> id="x" href="y" (empty values are left out)."""
    return " ".join(f"{k}={quoteattr(v)}" for k, v in pairs.items() if v)


def count_nodes(nodes):
    return sum(1 + count_nodes(n.children) for n in nodes)


def depth(nodes):
    return max((1 + depth(n.children) for n in nodes), default=0)


def common_root(items):
    """The folder that all of a book's files share (so it can be dropped from their new paths)."""
    folders = [posixpath.dirname(i.path) for i in items if i.media_type != NCX_TYPE]
    if not folders:
        return ""
    try:
        return posixpath.commonpath(folders)
    except ValueError:
        return ""


def normalize_isbn(value, scheme=""):
    """'urn:isbn:978-3-16-148410-0' / 'ISBN 3161484100' / (scheme ISBN) -> 'urn:isbn:...', or None."""
    bare = re.sub(r"(?i)^(urn:isbn:|isbn[:\s]*)", "", value.strip())
    digits = re.sub(r"[\s-]", "", bare)
    if not re.fullmatch(r"\d{9}[\dXx]|\d{13}", digits):
        return None
    marked = scheme.lower() == "isbn" or bare != value.strip()
    if marked or (len(digits) == 13 and digits.startswith(("978", "979"))):
        return "urn:isbn:" + digits.upper()
    return None


def deobfuscate(data, algorithm, identifier):
    """Undo EPUB font obfuscation.

    The obfuscation key is derived from the book's identifier. A merged book gets a new identifier,
    so the fonts are stored de-obfuscated (which every reader accepts)."""
    if algorithm == FONT_IDPF:
        key = sha1_for_labels(re.sub(r"[ \t\r\n]", "", identifier).encode("utf-8")).digest()
        size = 1040
    else:  # Adobe scheme: the key is the book's UUID
        try:
            key = bytes.fromhex(re.sub(r"(?i)^urn:uuid:|-|\s", "", identifier))
        except ValueError:
            key = b""
        if len(key) != 16:
            raise EpubError("a font is obfuscated with Adobe's scheme but the book's identifier is not a UUID")
        size = 1024
    head = bytes(b ^ key[i % len(key)] for i, b in enumerate(data[:size]))
    return head + data[size:]


IMAGE_TYPES = {"png": "image/png", "jpeg": "image/jpeg", "gif": "image/gif",
               "webp": "image/webp", "avif": "image/avif"}


NEEDS_CONVERSION = ("webp", "avif")     # formats many readers (e.g. MuPDF) cannot display


def sniff_image(data):
    """The real image format of some bytes ('png', 'jpeg', 'gif', 'webp', 'avif'), or None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:4] == b"GIF8":
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[4:8] == b"ftyp" and data[8:12] in (b"avif", b"avis"):
        return "avif"
    return None


def image_to_png(data):
    """Convert image bytes to PNG with Pillow (an optional dependency; raises ImportError without it)."""
    import io
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    img.load()
    has_alpha = img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info
    out = io.BytesIO()
    img.convert("RGBA" if has_alpha else "RGB").save(out, "PNG", optimize=True)
    return out.getvalue()


def image_to_jpeg(data, quality=90):
    """Convert image bytes to JPEG with Pillow (an optional dependency; raises ImportError without it).
    Transparent parts become white, because JPEG cannot be transparent."""
    import io
    from PIL import Image
    img = Image.open(io.BytesIO(data))
    img.load()
    if img.mode in ("RGBA", "LA", "PA") or "transparency" in img.info:
        img = img.convert("RGBA")
        flat = Image.new("RGB", img.size, (255, 255, 255))
        flat.paste(img, mask=img.getchannel("A"))
        img = flat
    out = io.BytesIO()
    img.convert("RGB").save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue()


def convert_image(data, kind, target="png", quality=90):
    """(bytes, media type) of an image converted to 'png' or 'jpg'."""
    if target == "jpg":
        return image_to_jpeg(data, quality), "image/jpeg"
    return convert_to_png(data, kind), "image/png"


def convert_to_png(data, kind):
    """Image bytes -> PNG bytes. Uses Pillow; when Pillow is missing or was built without WebP support, a WebP
    is converted with the 'dwebp' command line tool instead (Termux: pkg install libwebp), if there is one."""
    try:
        return image_to_png(data)
    except Exception:
        exe = shutil.which("dwebp") if kind == "webp" else None
        if not exe:
            raise
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = os.path.join(tmp, "in.webp"), os.path.join(tmp, "out.png")
            with open(src, "wb") as fh:
                fh.write(data)
            result = subprocess.run([exe, src, "-o", dst], capture_output=True)
            if result.returncode != 0 or not os.path.exists(dst):
                raise
            with open(dst, "rb") as fh:
                return fh.read()


# --------------------------------------------------------------------------- data classes

@dataclass
class Item:
    """One <item> of a book's manifest."""
    id: str
    path: str                       # where the file lives inside the source EPUB
    media_type: str
    properties: list
    fallback: Optional[str] = None
    overlay: Optional[str] = None


@dataclass
class SpineRef:
    idref: str
    linear: Optional[str] = None
    properties: Optional[str] = None


@dataclass
class TocNode:
    """A table-of-contents entry as found in a source book."""
    title: str
    path: Optional[str] = None      # file inside the source EPUB (None = heading without a link)
    frag: str = ""
    children: list = field(default_factory=list)


@dataclass
class OutNode:
    """A table-of-contents entry of the merged book (href is relative to the OEBPS folder)."""
    title: str
    href: str
    children: list = field(default_factory=list)


@dataclass
class Person:
    """An author or contributor, with the role (a MARC relator code such as 'aut') and sort name if known."""
    name: str
    role: str = ""
    file_as: str = ""


# --------------------------------------------------------------------------- finding the cover
# ONE finder is used by merge, metadata and serve, so they always agree on which picture is the cover.
# Books point at their cover in several ways, and real books mix them up, so every way is read, pointers to files
# that are not in the book are ignored, and when the pointers disagree the picture the book's own cover page shows
# wins. In order of trust:
#   1. an item marked properties="cover-image" (EPUB 3)
#   2. <meta name="cover" content="..."> (EPUB 2): the content is an item id, or (as some programs write it) a file name
#   3. <guide><reference type="cover">: it names the picture, or the cover page (then the picture on that page)
#   4. no pointer at all: a picture whose file name or id looks like a cover ("cover", "cover-image", "coverpage"...)
#   5. no name either: the picture on the first page, if that page looks like a cover page

PICTURE_EXTENSIONS = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".avif", ".bmp", ".svg")
HTML_PAGE_TYPES = ("application/xhtml+xml", "text/html", "application/x-dtbook+xml")
_PAGE_PICTURE = re.compile(r"""<(?:img|image)\b[^>]*?\b(?:src|(?:xlink:)?href)\s*=\s*(?:"([^"]*)"|'([^']*)')""",
                           re.I | re.S)
_CSS_PICTURE = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)\s]*))\s*\)""", re.I)
_COVER_MARK = re.compile(r"""epub:type\s*=\s*["'][^"']*\bcover\b|\b(?:id|class)\s*=\s*["'][^"']*\bcover\b""", re.I)
COVER_MARKUP_BYTES = 300_000          # a page is only read this far when looking for its pictures


@dataclass
class CoverChoice:
    id: str                 # manifest id of the cover picture
    path: str               # where it is inside the zip
    how: str                # how it was found, in plain words
    pointed: bool           # True when the book itself names it (cover-image, <meta>, guide); False for a guess
    others: list            # manifest ids of OTHER pictures the book's own pointers name (a disagreement)


def looks_like_cover_name(name):
    """'cover', 'cover-image', 'cover_1' ... but not 'discover', 'covers-of-x' or 'cover-back'."""
    name = name.lower()
    return re.match(r"cover(image|page)?([^a-z]|$)", name) is not None and "back" not in name


def pictures_on_page(page_path, markup):
    """Paths (inside the zip) of the pictures a page shows, in the order they appear."""
    found = []
    for pattern in (_PAGE_PICTURE, _CSS_PICTURE):
        for m in pattern.finditer(markup):
            ref = html.unescape(next((g for g in m.groups() if g), "")).strip()
            ref = ref.split("#")[0].split("?")[0]
            if not ref or is_external(ref) or ref.startswith("data:"):
                continue
            path = posixpath.normpath(posixpath.join(posixpath.dirname(page_path), unquote(ref).replace("\\", "/")))
            found.append((m.start(), path.lstrip("/")))
    return [path for _pos, path in sorted(found)]


def page_text_length(markup):
    """How many visible characters (not counting spaces) a page has: a cover page has hardly any."""
    body = re.sub(r"(?is)<(script|style|head)\b.*?</\1\s*>", "", markup)
    return len(re.sub(r"\s+", "", html.unescape(re.sub(r"(?s)<[^>]*>", "", body))))


def find_cover(items, meta_values, guide_path, spine_pages, read_page, exists):
    """The cover picture of a book as a CoverChoice, or None.

    items        [(id, path, media_type, properties)] of the whole manifest
    meta_values  the content="..." of every <meta name="cover">
    guide_path   the path named by <guide><reference type="cover"> (a picture or a page), or None
    spine_pages  paths of the book's (x)html pages in reading order
    read_page    function(path) -> the page's markup as text, or None when it cannot be read
    exists       function(path) -> True when the file is really in the book"""
    pictures, by_id = {}, {}                        # only pictures whose file is really there can be covers
    for item_id, path, media_type, _props in items:
        if (media_type or "").lower().startswith("image/") or path.lower().endswith(PICTURE_EXTENSIONS):
            if exists(path):
                pictures.setdefault(path, item_id)
                by_id[item_id] = path

    pointers = []                                   # (picture id, how) in order of trust
    for item_id, path, _media, props in items:
        if "cover-image" in props and item_id in by_id:
            pointers.append((item_id, 'its "cover-image" property'))
    for value in meta_values:
        value = (value or "").strip()
        if value in by_id:
            pointers.append((value, 'its <meta name="cover">'))
            continue
        name = unquote(value).replace("\\", "/").lstrip("./")
        named = [i for p, i in pictures.items() if name and (p == name or p.endswith("/" + name))]
        if len(named) == 1:                         # the content is a file name, not an item id
            pointers.append((named[0], 'its <meta name="cover"> (which names a file instead of an item id)'))

    page_picture = None                             # the picture its cover page shows, to settle disagreements
    if guide_path:
        if guide_path in pictures:
            pointers.append((pictures[guide_path], "its guide entry"))
            page_picture = guide_path
        else:
            markup = read_page(guide_path)
            shown = [p for p in pictures_on_page(guide_path, markup) if p in pictures] if markup else []
            if shown:
                page_picture = shown[0]
                pointers.append((pictures[shown[0]], "the picture on its cover page (guide entry)"))

    first_page_picture = None                       # the first page counts only when it looks like a cover page
    if spine_pages:
        first = spine_pages[0]
        markup = read_page(first)
        shown = [p for p in pictures_on_page(first, markup) if p in pictures] if markup else []
        if shown:
            stem = posixpath.splitext(posixpath.basename(first))[0]
            if (looks_like_cover_name(stem) or _COVER_MARK.search(markup)
                    or (len(shown) == 1 and page_text_length(markup) <= 40)):
                first_page_picture = shown[0]
    visible = page_picture or first_page_picture

    ordered = []
    for item_id, how in pointers:
        if item_id not in [i for i, _h in ordered]:
            ordered.append((item_id, how))
    if ordered:
        chosen = ordered[0]
        if len(ordered) > 1 and visible in pictures:
            chosen = next((o for o in ordered if o[0] == pictures[visible]), chosen)
        return CoverChoice(chosen[0], by_id[chosen[0]], chosen[1], True, [i for i, _h in ordered if i != chosen[0]])

    for item_id, path, _media, _props in items:     # no pointer: a file named like a cover
        if item_id in by_id:
            stem = posixpath.splitext(posixpath.basename(path))[0]
            if looks_like_cover_name(stem) or looks_like_cover_name(item_id):
                return CoverChoice(item_id, path, "a picture named like a cover", False, [])
    if first_page_picture:
        return CoverChoice(pictures[first_page_picture], first_page_picture, "the picture on its first page",
                           False, [])
    return None


_TOC_PAGE_NAME = re.compile(r"nav|toc|content", re.I)
_TOC_MARK = re.compile(r"""<nav\b[^>]*\b(?:epub:)?type\s*=\s*["'][^"']*\btoc\b""", re.I)


def find_toc_page(pages, read_page):
    """The contents page of an EPUB 3 book that forgot the properties="nav" label: pages is [(id, path)] of the
    book's (x)html files. Only pages whose name looks like a contents page are opened, so no chapter is read."""
    for page_id, path in pages:
        name = posixpath.splitext(posixpath.basename(path))[0]
        if _TOC_PAGE_NAME.search(name) or _TOC_PAGE_NAME.search(page_id or ""):
            markup = read_page(path)
            if markup and _TOC_MARK.search(markup):
                return page_id, path
    return None


def read_cover_markup(read_bytes, path):
    """Markup of a page for find_cover: text, read only as far as needed; None when it cannot be read."""
    try:
        data = read_bytes(path)
    except (KeyError, *ZIP_READ_ERRORS):
        return None
    return data[:COVER_MARKUP_BYTES].decode("utf-8", "ignore") if data else None


# --------------------------------------------------------------------------- reading a book

class Book:
    def __init__(self, file, index):
        self.file = file
        self.index = index                  # 1-based position in the merge
        self.prefix = f"book{index}"        # sub-folder inside the merged EPUB
        self.warnings = []
        self._toc = None
        try:
            self.zf = zipfile.ZipFile(file)
        except ZIP_READ_ERRORS as exc:
            raise EpubError(f"{file}: cannot be opened as an EPUB ({exc})")
        self.names = {i.filename for i in self.zf.infolist() if not i.filename.endswith("/")}
        self.guide_cover = None             # path of the image/page named by <guide><reference type="cover">
        self._dropped_meta = False
        try:
            if sum(i.file_size for i in self.zf.infolist()) > MAX_UNPACKED_BYTES:
                raise EpubError(f"{file}: the unpacked book is larger than "
                                f"{MAX_UNPACKED_BYTES // 1024 ** 3} GiB, refusing to merge it")
            self._read_package()
            self._read_encryption()
            self._check_contents()
        except Exception:
            self.zf.close()
            raise

    # -- basics ---------------------------------------------------------------------------------
    @property
    def title(self):
        return (self.meta.get("title") or [os.path.splitext(os.path.basename(self.file))[0]])[0]

    @property
    def lang(self):
        return (self.meta.get("language") or ["en"])[0]

    @property
    def words(self):
        """The labels in this book's language."""
        return labels_for(self.lang)

    def _xml(self, name):
        try:
            return parse_xml(self.zf.read(name))
        except KeyError:
            raise EpubError(f"{self.file}: '{name}' is missing, so this is not a valid EPUB")
        except ET.ParseError as exc:
            raise EpubError(f"{self.file}: cannot parse '{name}' ({exc})")
        except ZIP_READ_ERRORS as exc:
            raise EpubError(f"{self.file}: cannot read '{name}' ({exc})")

    def resolve(self, base, href):
        """Turn a link found inside file `base` into (path inside the archive, fragment without '#')."""
        href, _, frag = href.partition("#")
        if not href:
            return base, frag
        folder = posixpath.dirname(base)
        decoded = posixpath.normpath(posixpath.join(folder, unquote(href)))
        raw = posixpath.normpath(posixpath.join(folder, href))
        return (raw if raw in self.names and decoded not in self.names else decoded), frag

    # -- package document (.opf) ------------------------------------------------------------------
    def _read_package(self):
        container = self._xml("META-INF/container.xml")
        rootfile = next((e for e in container.iter() if local(e.tag) == "rootfile" and e.get("full-path")), None)
        if rootfile is None:
            raise EpubError(f"{self.file}: container.xml does not point to a package (.opf) file")
        self.opf_path = posixpath.normpath(unquote(rootfile.get("full-path")))
        opf = self._xml(self.opf_path)

        self.version = opf.get("version", "2.0")
        self.meta = {}              # Dublin Core element name -> [values]
        self.identifiers = []       # [(id attribute, value)]
        self.isbns = []             # ['urn:isbn:...']
        self.people = {"creator": [], "contributor": []}
        self._raw_people = []       # (kind, id, name, role, file-as) as written in the package
        self._refines = {}          # element id -> {"role": ..., "file-as": ...} (EPUB 3 <meta refines="#id">)
        self.cover_metas = []       # the content of every <meta name="cover"> (an item id, or a file name)
        self._cover = False         # the cover found by cover_choice(), once looked for
        self.items = {}             # manifest id -> Item
        self.spine = []
        self.spine_toc = None
        self._remote = []
        for section in opf:
            kind = local(section.tag)
            if kind == "metadata":
                self._read_metadata(section)
            elif kind == "manifest":
                self._read_manifest(section)
            elif kind == "spine":
                self.spine_toc = section.get("toc")
                self.spine = [SpineRef(e.get("idref"), e.get("linear"), e.get("properties"))
                              for e in section if local(e.tag) == "itemref" and e.get("idref")]
            elif kind == "guide":
                for ref in section:
                    href = ref.get("href")
                    if (local(ref.tag) == "reference" and (ref.get("type") or "").lower() == "cover"
                            and href and not is_external(href)):
                        self.guide_cover = self.resolve(self.opf_path, href)[0]
        for kind, pid, name, role, file_as in self._raw_people:
            refined = self._refines.get(pid, {}) if pid else {}
            self.people[kind].append(Person(name, role or refined.get("role", ""),
                                            file_as or refined.get("file-as", "")))
        if self._remote:
            self.warnings.append(f"{len(self._remote)} remote resource(s) not copied (they only display if the "
                                 f"reader can go online), e.g. {self._remote[0]}")
        by_id = {i: v for i, v in self.identifiers if i}
        first = self.identifiers[0][1] if self.identifiers else ""
        self.unique_id = by_id.get(opf.get("unique-identifier")) or first

    def _read_metadata(self, section):
        for el in section:
            name = local(el.tag)
            if el.tag == f"{{{NS_DC}}}{name}":
                value = block_text(el) if name == "description" else text_of(el)
                if name == "identifier":
                    self.identifiers.append((el.get("id"), value))
                    isbn = normalize_isbn(value, el.get(f"{{{NS_OPF}}}scheme", ""))
                    if isbn:
                        self.isbns.append(isbn)
                elif name in ("creator", "contributor"):
                    if value:
                        self._raw_people.append((name, el.get("id"), value, el.get(f"{{{NS_OPF}}}role", ""),
                                                 el.get(f"{{{NS_OPF}}}file-as", "")))
                elif value:
                    self.meta.setdefault(name, []).append(value)
            elif name == "meta":
                refines = el.get("refines") or ""
                if refines.startswith("#") and el.get("property") in ("role", "file-as"):
                    self._refines.setdefault(refines[1:], {})[el.get("property")] = text_of(el)
                if el.get("name") == "cover" and el.get("content"):
                    self.cover_metas.append(el.get("content"))
                if (el.get("property") in DROPPED_META_PROPERTIES or el.get("name") in DROPPED_META_NAMES) \
                        and not self._dropped_meta:
                    self._dropped_meta = True
                    self.warnings.append("series/collection and media-overlay timing metadata are not carried over")
                if el.get("property") == "rendition:layout" and text_of(el) == "pre-paginated":
                    self.warnings.append("this is a fixed-layout book; its layout settings are not carried over, "
                                         "so the pages may look different")

    def _read_manifest(self, section):
        for el in section:
            item_id, href = el.get("id"), el.get("href")
            if local(el.tag) != "item" or not item_id or not href:
                continue
            if is_external(href):
                self._remote.append(href)
                continue
            path = self.resolve(self.opf_path, href)[0]
            if path.startswith(("/", "../")) or path == "..":
                self.warnings.append(f"file outside the book skipped: {href}")
                continue
            self.items[item_id] = Item(item_id, path, el.get("media-type", ""),
                                       (el.get("properties") or "").split(), el.get("fallback"),
                                       el.get("media-overlay"))

    def _read_encryption(self):
        """Font obfuscation is handled; real encryption (DRM) makes the merge impossible."""
        self.obfuscated = {}        # path in archive -> algorithm
        if "META-INF/encryption.xml" not in self.names:
            return
        for data in self._xml("META-INF/encryption.xml").iter():
            if local(data.tag) != "EncryptedData":
                continue
            method = next((e for e in data.iter() if local(e.tag) == "EncryptionMethod"), None)
            ref = next((e for e in data.iter() if local(e.tag) == "CipherReference"), None)
            algorithm = method.get("Algorithm") if method is not None else None
            if algorithm not in (FONT_IDPF, FONT_ADOBE) or ref is None:
                raise EpubError(f"{self.file}: the book is encrypted (DRM-protected) and cannot be merged")
            uri = ref.get("URI", "")
            decoded = posixpath.normpath(unquote(uri))
            raw = posixpath.normpath(uri)
            self.obfuscated[decoded] = algorithm
            if raw != decoded:
                self.obfuscated[raw] = algorithm

    def _check_contents(self):
        missing = [i for i, item in self.items.items() if item.path not in self.names]
        if missing:
            self.warnings.append(f"{len(missing)} file(s) listed in the manifest are missing from the archive "
                                 f"(e.g. {self.items[missing[0]].path}) and were skipped")
            for i in missing:
                del self.items[i]
        self.spine = [r for r in self.spine if r.idref in self.items]
        if not any(self.items[r.idref].media_type != NCX_TYPE for r in self.spine):
            raise EpubError(f"{self.file}: the book has no readable content (its spine is empty)")
        listed = {item.path for item in self.items.values()} | {self.opf_path, "mimetype"}
        extra = sorted(n for n in self.names
                       if n not in listed and not n.startswith(("META-INF/", "__MACOSX/"))
                       and posixpath.basename(n) not in JUNK_FILES)
        if extra:
            self.warnings.append(f"{len(extra)} file(s) that are not listed in the manifest were left out "
                                 f"(e.g. {extra[0]})")

    def data(self, item):
        """File contents, with obfuscated fonts restored to their real bytes."""
        blob = self.zf.read(item.path)
        algorithm = self.obfuscated.get(item.path)
        return deobfuscate(blob, algorithm, self.unique_id) if algorithm else blob

    def cover_choice(self):
        """The book's cover as a CoverChoice (see find_cover), or None."""
        if self._cover is False:
            pages = [self.items[r.idref].path for r in self.spine
                     if self.items[r.idref].media_type in HTML_PAGE_TYPES]
            self._cover = find_cover(
                [(i.id, i.path, i.media_type, i.properties) for i in self.items.values()],
                self.cover_metas, self.guide_cover, pages,
                lambda path: read_cover_markup(self.zf.read, path), lambda path: path in self.names)
        return self._cover

    def cover_id(self):
        """Manifest id of this book's cover image, or None."""
        choice = self.cover_choice()
        return choice.id if choice else None

    def cover_page_position(self, cover_item, look=3):
        """Where the book's own cover page is: 0 when its first section already shows the cover (so none needs to
        be generated), 1 or 2 when a later section among the first few does, None when there is none."""
        sections = [self.items[r.idref] for r in self.spine if self.items[r.idref].media_type != NCX_TYPE]
        for position, section in enumerate(sections[:look]):
            if section.id == cover_item.id:
                return position
            if section.media_type != XHTML_TYPE:
                continue
            try:
                markup = self.zf.read(section.path)[:COVER_MARKUP_BYTES].decode("utf-8", "ignore")
            except (KeyError, *ZIP_READ_ERRORS):
                continue
            stem = posixpath.splitext(posixpath.basename(section.path))[0].lower()
            if position == 0 and re.match(r"cover(page)?([^a-z]|$)", stem):
                return 0
            if cover_item.path in pictures_on_page(section.path, markup) and (
                    position == 0 or (page_text_length(markup) <= 300      # a chapter that merely reuses the picture
                                      and (looks_like_cover_name(stem) or _COVER_MARK.search(markup)))):
                return position                                            # is no cover page; a marked one is
        return None

    def opens_with_cover(self, cover_item):
        """True if the book's first section already is a cover page (so none needs to be generated)."""
        return self.cover_page_position(cover_item, look=1) == 0

    # -- table of contents ------------------------------------------------------------------------
    def toc(self):
        """The book's own table of contents as a tree of TocNode (empty if it has none)."""
        if self._toc is None:
            self._toc = []
            nav = next((i for i in self.items.values() if "nav" in i.properties), None)
            ncx = self.items.get(self.spine_toc) or next(
                (i for i in self.items.values() if i.media_type == NCX_TYPE), None)
            order = [(nav, self._parse_nav), (ncx, self._parse_ncx)]
            if not self.version.startswith("3"):
                order.reverse()
            for item, parse in order:
                if item is None:
                    continue
                try:
                    nodes = parse(item)
                except EpubError:
                    continue
                if nodes:
                    self._toc = nodes
                    break
            if not self._toc and nav is None:               # a contents page that was never labelled as one
                found = find_toc_page([(i.id, i.path) for i in self.items.values() if i.media_type in HTML_PAGE_TYPES],
                                      lambda path: read_cover_markup(self.zf.read, path))
                if found:
                    try:
                        self._toc = self._parse_nav(self.items[found[0]])
                    except EpubError:
                        pass
                    if self._toc:
                        print(f"note: book {self.index} does not label its contents page ({found[1]}); "
                              f"it was found by its content", file=sys.stderr)
        return self._toc

    def _parse_ncx(self, item):
        root = self._xml(item.path)
        navmap = next((e for e in root.iter() if local(e.tag) == "navMap"), None)

        def walk(parent):
            nodes = []
            for point in parent:
                if local(point.tag) != "navPoint":
                    continue
                label = next((c for c in point if local(c.tag) == "navLabel"), None)
                content = next((c for c in point if local(c.tag) == "content"), None)
                src = content.get("src") if content is not None else None
                path, frag = self.resolve(item.path, src) if src and not is_external(src) else (None, "")
                nodes.append(TocNode(text_of(label) if label is not None else "", path, frag, walk(point)))
            return nodes

        return walk(navmap) if navmap is not None else []

    def _parse_nav(self, item):
        root = self._xml(item.path)
        nav = next((e for e in root.iter()
                    if local(e.tag) == "nav"
                    and "toc" in (e.get(f"{{{NS_OPS}}}type") or e.get("type") or "").split()), None)
        top = next((e for e in nav.iter() if local(e.tag) == "ol"), None) if nav is not None else None

        def walk(ol):
            nodes = []
            for li in ol:
                if local(li.tag) != "li":
                    continue
                label = next((c for c in li if local(c.tag) in ("a", "span")), None)
                href = label.get("href") if label is not None and local(label.tag) == "a" else None
                path, frag = self.resolve(item.path, href) if href and not is_external(href) else (None, "")
                sub = next((c for c in li if local(c.tag) == "ol"), None)
                nodes.append(TocNode(text_of(label) if label is not None else "", path, frag,
                                     walk(sub) if sub is not None else []))
            return nodes

        return walk(top) if top is not None else []


# --------------------------------------------------------------------------- generated pages and files

BLOCK_TAGS = (r"</?(?:p|br|hr|div|li|ul|ol|dl|dt|dd|h[1-6]|blockquote|table|tr|td|th|section|article|pre|figure)"
              r"\b[^<>]*>")


ANY_TAG = r"<!--.*?-->|</?[A-Za-z][^<>]*>"


def paragraphs_of(markup):
    """Split a description into plain-text paragraphs. Calibre and other programs store descriptions as HTML,
    so tags are removed (block-level tags separate paragraphs, every other tag is simply dropped) and
    entities decoded. Text such as "1 < 2" is not a tag and stays."""
    text = re.sub(r"(?i)" + BLOCK_TAGS, "\n\n", markup)
    text = html_unescape(re.sub(ANY_TAG, "", text, flags=re.S))
    paras = (" ".join(p.split()) for p in re.split(r"\n\s*\n", text))
    return [p for p in paras if p]


def description_paragraphs(book):
    """The book's description(s) as a list of plain-text paragraphs (HTML stripped)."""
    return [p for raw in book.meta.get("description", []) for p in paragraphs_of(raw)]


def combine_descriptions(books, labels):
    """One description for the merged book.

    A description the books share (or the only one there is) is used as it is; when up to three differ, each is
    kept and labelled with the title of the book it belongs to. With more than that, the merged book gets no
    description of its own (every book keeps its description on its own page, and -d sets one)."""
    found = [(label, "\n\n".join(description_paragraphs(b)))
             for b, label in zip(books, labels) if description_paragraphs(b)]
    distinct = unique(text for _, text in found)
    if len(distinct) <= 1:
        return distinct[0] if distinct else ""
    if len(distinct) > MAX_COMBINED_DESCRIPTIONS:
        return ""
    return "\n\n".join(f"{label}: {text}" for label, text in found)


def remap_toc(nodes, book, path_map):
    """Point a source book's TOC entries at the files' new locations in the merged book."""
    out = []
    for n in nodes:
        kids = remap_toc(n.children, book, path_map)
        target = path_map.get((book.index, n.path)) if n.path else None
        if target:
            href = quote(target) + (f"#{n.frag}" if n.frag else "")
        elif kids:
            href = kids[0].href         # a heading without a link: point at its first child
        else:
            continue                    # nothing to link to
        out.append(OutNode(n.title or "(untitled)", href, kids))
    return out


def render_ncx(identifier, title, nodes):
    counter = [0]
    orders = {}                         # entries with the same target share their playOrder

    def points(level, pad):
        out = []
        for n in level:
            counter[0] += 1
            order = orders.setdefault(n.href, len(orders) + 1)
            out.append(f'{pad}<navPoint id="navPoint-{counter[0]}" playOrder="{order}">')
            out.append(f"{pad}  <navLabel><text>{escape(n.title)}</text></navLabel>")
            out.append(f"{pad}  <content src={quoteattr(n.href)}/>")
            out += points(n.children, pad + "  ")
            out.append(f"{pad}</navPoint>")
        return out

    head = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">',
        "  <head>",
        f"    <meta name=\"dtb:uid\" content={quoteattr(identifier)}/>",
        f'    <meta name="dtb:depth" content="{depth(nodes)}"/>',
        '    <meta name="dtb:totalPageCount" content="0"/>',
        '    <meta name="dtb:maxPageNumber" content="0"/>',
        "  </head>",
        f"  <docTitle><text>{escape(title)}</text></docTitle>",
        "  <navMap>",
    ]
    return "\n".join(head + points(nodes, "    ") + ["  </navMap>", "</ncx>", ""])


def render_nav(title, lang, heading, nodes):
    def lists(level, pad):
        out = [f"{pad}<ol>"]
        for n in level:
            link = f"<a href={quoteattr(n.href)}>{escape(n.title)}</a>"
            if n.children:
                out.append(f"{pad}  <li>{link}")
                out += lists(n.children, pad + "    ")
                out.append(f"{pad}  </li>")
            else:
                out.append(f"{pad}  <li>{link}</li>")
        out.append(f"{pad}</ol>")
        return out

    head = [
        '<?xml version="1.0" encoding="utf-8"?>',
        "<!DOCTYPE html>",
        f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
        f"lang={quoteattr(lang)} xml:lang={quoteattr(lang)}>",
        f'<head><meta charset="utf-8"/><title>{escape(title)}</title></head>',
        "<body>",
        '<nav epub:type="toc" id="toc">',
        f"  <h1>{escape(heading)}</h1>",
    ]
    return "\n".join(head + lists(nodes, "  ") + ["</nav>", "</body>", "</html>", ""])


def page_head(epub3, title, lang, extra_head=()):
    """Opening of a generated XHTML page. EPUB 3 gets the HTML5 doctype; EPUB 2 (which validators and older
    readers expect to be XHTML 1.1) gets that doctype and none of the EPUB 3-only markup."""
    if epub3:
        top = ["<!DOCTYPE html>",
               f'<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops" '
               f"lang={quoteattr(lang)} xml:lang={quoteattr(lang)}>",
               "<head>", '  <meta charset="utf-8"/>']
    else:
        top = [XHTML11_DOCTYPE, f'<html xmlns="http://www.w3.org/1999/xhtml" xml:lang={quoteattr(lang)}>',
               "<head>", '  <meta http-equiv="Content-Type" content="application/xhtml+xml; charset=utf-8"/>']
    return ['<?xml version="1.0" encoding="utf-8"?>'] + top + [f"  <title>{escape(title)}</title>",
                                                                 *extra_head, "</head>"]


def make_cover_page(image_href, book_title, word, lang, epub3=True):
    """XHTML page that shows a cover image, centred and scaled to fit (plain CSS, no flexbox, so old
    readers cope as well). max-height is given twice: readers without 'vh' units keep the percentage."""
    body_attr = ' epub:type="cover"' if epub3 else ""
    style = ['  <style type="text/css">',
             "    body { margin: 0; padding: 0; text-align: center; }",
             "    img { max-width: 100%; max-height: 98%; max-height: 98vh; height: auto; }",
             "  </style>"]
    return "\n".join(page_head(epub3, f"{book_title} — {word}", lang, style) + [
        f"<body{body_attr}>",
        f'  <div><img src={quoteattr(quote(image_href))} alt={quoteattr(book_title + " — " + word.lower())}/></div>',
        "</body>",
        "</html>",
        "",
    ])


def make_description_page(book_title, word, lang, paragraphs, epub3=True):
    """XHTML chapter containing a book's description as plain-text paragraphs."""
    body = "\n".join(f"    <p>{escape(p)}</p>" for p in paragraphs)
    return "\n".join(page_head(epub3, f"{book_title} — {word}", lang) + [
        "<body>",
        f"  <h1>{escape(book_title)}</h1>",
        body,
        "</body>",
        "</html>",
        "",
    ])


def info_rows(book):
    """The (label, value) pairs for a book's details page. Language alone does not justify a page, so the
    list is empty unless the book has at least one other detail."""
    words, meta = book.words, book.meta
    fields = [(words.author, [p.name for p in book.people["creator"]]),
              (words.contributor, [p.name for p in book.people["contributor"]]),
              (words.publisher, unique(meta.get("publisher", []))),
              (words.subjects, unique(meta.get("subject", []))),
              (words.language, unique(meta.get("language", []))),
              (words.published, meta.get("date", [])[:1]),
              (words.isbn, [i.replace("urn:isbn:", "") for i in unique(book.isbns)]),
              (words.rights, unique(meta.get("rights", [])))]
    if not any(values for label, values in fields if label != words.language):
        return []
    return [(label, ", ".join(values)) for label, values in fields if values]


def make_info_page(book_title, word, lang, rows, epub3=True):
    """XHTML page listing a book's details (author, publisher, ...) as a simple two-column list."""
    style = ['  <style type="text/css">',
             "    dt { font-weight: bold; margin-top: 0.8em; }",
             "    dd { margin: 0 0 0 1em; }",
             "  </style>"]
    body = "\n".join(f"    <dt>{escape(label)}</dt>\n    <dd>{escape(value)}</dd>" for label, value in rows)
    return "\n".join(page_head(epub3, f"{book_title} — {word}", lang, style) + [
        "<body>",
        f"  <h1>{escape(book_title)}</h1>",
        "  <dl>",
        body,
        "  </dl>",
        "</body>",
        "</html>",
        "",
    ])


def manifest_entry(item_id, href, media_type, properties="", fallback="", overlay=""):
    return {"id": item_id, "href": href, "media-type": media_type, "properties": properties,
            "fallback": fallback, "media-overlay": overlay}


def render_people(tag, people, epub3):
    """<dc:creator> / <dc:contributor> lines. EPUB 3 states role and sort name with <meta refines>, EPUB 2
    with opf: attributes."""
    lines = []
    for n, p in enumerate(people, 1):
        if epub3:
            pid = f"{tag}{n}"
            lines.append(f'    <dc:{tag} id="{pid}">{escape(p.name)}</dc:{tag}>')
            if p.role:
                scheme = ' scheme="marc:relators"' if re.fullmatch(r"[a-z]{3}", p.role) else ""
                lines.append(f'    <meta refines="#{pid}" property="role"{scheme}>{escape(p.role)}</meta>')
            if p.file_as:
                lines.append(f'    <meta refines="#{pid}" property="file-as">{escape(p.file_as)}</meta>')
        else:
            extra = attrs({"opf:role": p.role, "opf:file-as": p.file_as})
            lines.append(f"    <dc:{tag}{' ' + extra if extra else ''}>{escape(p.name)}</dc:{tag}>")
    return lines


# --------------------------------------------------------------------------- the merge itself

class Merger:
    """Builds the merged book step by step; `run()` goes through all of them."""

    def __init__(self, books, title=None, author=None, cover_book=1, flat_toc=False, description=None,
                 folder_name=None, convert_images="ask", cover_format="png", jpg_quality=90):
        self.books = books
        self.convert_images = convert_images    # "ask" (the default), "yes" or "no": WebP/AVIF covers
        self.cover_format = cover_format        # what they are converted to: "png" or "jpg"
        self.jpg_quality = jpg_quality
        self.folder_name = folder_name      # used for the title when the books share no series name
        self.title = title
        self.author = author
        self.cover_book = cover_book
        self.collage = self.collage_page = None     # --cover all
        self.cover_columns = 0
        self.flat_toc = flat_toc
        self.description = description
        self.version = "3.0" if any(b.version.startswith("3") for b in books) else "2.0"
        self.epub3 = self.version == "3.0"
        self.titles = [b.title for b in books]
        self.names = [t if self.titles.count(t) == 1
                      else f"{t} ({os.path.splitext(os.path.basename(b.file))[0]})"
                      for b, t in zip(books, self.titles)]
        self.used = set()           # every id given out so far
        self.id_map = {}            # (book index, manifest id) -> new id
        self.path_map = {}          # (book index, path in source) -> path below OEBPS in the merged book
        self.fixed_images = {}      # (book index, manifest id) -> (bytes, media type) for repaired covers
        self.renames = {}           # book index -> [(old file name, new file name)] inside that book
        self.portable = {}          # book index -> {old inner path: new inner path} for names that were not portable
        self._book_maps = {}
        self.own_cover = set()      # books whose first section already is their cover
        self.cover_pages = {}       # book index -> (id, path, page text)
        self.desc_pages = {}        # book index -> (id, path, page text)
        self.info_pages = {}        # book index -> (id, path, page text)
        self.first_href = {}        # book index -> href of the first page of that book in the reading order
        self.unresolved = {}        # book index -> root-absolute links that point to nothing known
        self.cover_key = None

    # 1) Every resource gets a new id and a new home: <book prefix>/<its path relative to the book's root>.
    #    Old NCX files are dropped (a fresh contents file is built); so are EPUB 3 navigation documents that
    #    are not part of the reading order (the merged book gets its own).
    def plan_resources(self):
        for b in self.books:
            root = common_root(b.items.values())
            in_spine = {r.idref for r in b.spine}
            for item in b.items.values():
                if item.media_type == NCX_TYPE or ("nav" in item.properties and item.id not in in_spine):
                    continue
                self.id_map[(b.index, item.id)] = reserve_id(self.used, make_id(f"b{b.index}", item.id))
                inner = posixpath.relpath(item.path, root) if root else item.path
                self.path_map[(b.index, item.path)] = f"{b.prefix}/{inner}"
            self.make_names_portable(b, root)

    def make_names_portable(self, b, root):
        """Give files whose names some systems cannot store (CON.xhtml, pic?.jpg, a name ending in a dot, two
        names that differ only in capitals ...) a name that every system can; their links are fixed in rewrite()."""
        keys = [k for k in self.path_map if k[0] == b.index]
        inner = {k: self.path_map[k][len(b.prefix) + 1:] for k in keys}
        plan = plan_portable_names(inner.values())
        if not plan:
            return
        for key in keys:
            if inner[key] in plan:
                self.path_map[key] = f"{b.prefix}/{plan[inner[key]]}"
        self.portable[b.index] = plan
        examples = ", ".join(f"{old} -> {new}" for old, new in list(plan.items())[:3])
        print(f"note: book {b.index} has {len(plan)} file name(s) that some systems cannot store; they were "
              f"renamed and every link to them was updated ({examples}{', ...' if len(plan) > 3 else ''})",
              file=sys.stderr)

    # 2) Cover repair: look at the real bytes of every cover image. A wrongly declared type is corrected. WebP/AVIF
    #    covers are converted to PNG or JPG (needs Pillow, or dwebp for WebP -> PNG) and the file gets the new
    #    extension - but only after the person agreed (or -y was given); with -n they stay as they are.
    def report_cover_pointers(self):
        """Say so when a book's cover is not simply named by the book, or its own pointers disagree."""
        for b in self.books:
            choice = b.cover_choice()
            if choice is None:
                print(f"note: book {b.index} has no cover picture that could be found", file=sys.stderr)
            elif choice.others:
                names = ", ".join(b.items[i].path for i in choice.others)
                print(f"note: book {b.index} points at more than one cover picture; used {choice.path} "
                      f"({choice.how}), not {names}", file=sys.stderr)
            elif not choice.pointed:
                print(f"note: book {b.index} does not say which picture is its cover; {choice.path} was taken "
                      f"as the cover ({choice.how})", file=sys.stderr)

    def repair_covers(self):
        self.report_cover_pointers()
        found = []
        for b in self.books:
            cid = b.cover_id()
            if cid:
                item = b.items[cid]
                kind = sniff_image(b.data(item))
                if kind in NEEDS_CONVERSION:
                    found.append((b, item, kind))
        target = self.decide_conversion(found) if found else None
        pillow_missing = False
        for b in self.books:
            cid = b.cover_id()
            if not cid:
                continue
            item = b.items[cid]
            data = b.data(item)
            kind = sniff_image(data)
            if kind is None:
                continue
            media = IMAGE_TYPES[kind]
            if kind in NEEDS_CONVERSION:
                if target is None:
                    continue                    # not allowed: the cover stays as it is
                try:
                    data, media = convert_image(data, kind, target, self.jpg_quality)
                except ImportError:
                    if not pillow_missing:
                        pillow_missing = True
                        print(f"warning: the cover of book {b.index} is {kind.upper()} data, which some readers "
                              f"(e.g. MuPDF) show as '[image]'. Install Pillow ({pip_command('pillow')}) "
                              f"and run again to convert it to {target.upper()} "
                              f"automatically.", file=sys.stderr)
                    continue
                except Exception as exc:        # unreadable image, or Pillow built without that codec
                    print(f"warning: could not convert the {kind.upper()} cover of book {b.index} to "
                          f"{target.upper()} ({exc})", file=sys.stderr)
                    if not pillow_missing:
                        pillow_missing = True
                        print("         Pillow may lack WebP support. Either install a Pillow with it (Termux: "
                              "pip uninstall pillow, then pkg install python-pillow) or install the 'dwebp' "
                              "tool (Termux: pkg install libwebp; Debian/Ubuntu: apt install webp) and run again.",
                              file=sys.stderr)
                    continue
                renamed = self._rename_cover(b, item, ".png" if target == "png" else ".jpg")
                print(f"note: the cover of book {b.index} ({item.path}) was {kind.upper()} data; converted to "
                      f"{target.upper()}{' and renamed to ' + renamed if renamed else ''}", file=sys.stderr)
            elif media != item.media_type:
                renamed = self._rename_cover(b, item, {"png": ".png", "jpeg": ".jpg", "gif": ".gif"}.get(kind, ""))
                print(f"note: the cover of book {b.index} ({item.path}) is declared as {item.media_type} but is "
                      f"really {media}; corrected{' and renamed to ' + renamed if renamed else ''}", file=sys.stderr)
            else:
                continue
            self.fixed_images[(b.index, item.id)] = (data, media)

    def decide_conversion(self, found):
        """Which format (png/jpg) the WebP/AVIF covers in `found` are converted to - or None for 'leave them'.

        With convert_images "yes" the answer is the chosen format, with "no" it is None. With "ask" the person is
        asked once for all covers; where nobody can answer (no terminal) the answer is no."""
        names = ", ".join(f"book {b.index} ({posixpath.basename(item.path)}, {kind.upper()})"
                          for b, item, kind in found[:5]) + (f", and {len(found) - 5} more" if len(found) > 5 else "")
        why = ("Some readers (MuPDF-based ones, for example) cannot show WebP/AVIF and print '[image]' instead.")
        if self.convert_images == "yes":
            return self.cover_format
        if self.convert_images == "no":
            print(f"note: {len(found)} cover(s) are WebP/AVIF ({names}) and were left as they are (-n).",
                  file=sys.stderr)
            return None
        if not sys.stdin.isatty():
            print(f"note: {len(found)} cover(s) are WebP/AVIF ({names}) and were left as they are, because "
                  f"there is nobody to ask. {why} Use -y to convert them to {self.cover_format.upper()} "
                  f"(or --cover-format jpg), or -n to stop this note.", file=sys.stderr)
            return None
        print(f"{len(found)} cover image(s) are WebP/AVIF: {names}.\n{why}", file=sys.stderr)
        for _ in range(3):
            try:
                answer = input(f"Convert {'it' if len(found) == 1 else 'them'} to {self.cover_format.upper()}? "
                               f"[Y/n, or type png / jpg] ").strip().lower()
            except EOFError:
                answer = "n"
            if answer in ("", "y", "yes"):
                return self.cover_format
            if answer in ("png", "jpg", "jpeg"):
                return "png" if answer == "png" else "jpg"
            if answer in ("n", "no"):
                print("Left as they are.", file=sys.stderr)
                return None
            print("Please answer y, n, png or jpg.", file=sys.stderr)
        return None

    def _rename_cover(self, b, item, new_ext):
        """Give a converted cover the extension of its new format (readers that go by the extension need it).
        Returns the new file name, or None when nothing had to change or the name is already taken."""
        if not new_ext:
            return None
        old = self.path_map[(b.index, item.path)]
        stem, ext = posixpath.splitext(old)
        new = stem + new_ext
        if ext.lower() in (new_ext, ".jpeg" if new_ext == ".jpg" else new_ext) or new in set(self.path_map.values()):
            return None
        self.path_map[(b.index, item.path)] = new
        self.renames.setdefault(b.index, []).append((posixpath.basename(old), posixpath.basename(new)))
        return posixpath.basename(new)

    # 3) The cover of the merged book: the preferred book's cover if it has one, otherwise the first book's.
    def build_collage(self):
        """--cover all: (manifest id, file name, JPEG bytes) of every book's cover side by side, or None when
        fewer than two covers can be read."""
        pictures, left_out = [], []
        for b in self.books:
            cid = b.cover_id()
            if not cid:
                left_out.append(b.index)
                continue
            try:
                fixed = self.fixed_images.get((b.index, cid))
                pictures.append(cover_picture(fixed[0] if fixed else b.data(b.items[cid])))
            except Exception:                   # SVG, damaged, or a kind Pillow cannot read
                left_out.append(b.index)
        if len(pictures) < 2:
            print("note: fewer than two books have a cover picture that can be read, so one ordinary cover "
                  "is used", file=sys.stderr)
            return None
        if left_out:
            listed = ", ".join(map(str, left_out[:10])) + (" ..." if len(left_out) > 10 else "")
            print(f"note: no usable cover in book {listed}; left out of the combined cover", file=sys.stderr)
        print(f"  Combined cover made from {len(pictures)} covers", flush=True)
        return (reserve_id(self.used, "merge-cover-all"), "__merge_cover_all.jpg",
                make_collage(pictures, self.cover_columns, self.jpg_quality))

    def choose_cover(self):
        number = self.cover_book
        if number == "all":
            self.collage = self.build_collage()
            if self.collage:
                return None
            number = 1
        preferred = self.books[number - 1]
        for b in [preferred] + [x for x in self.books if x is not preferred]:
            cover = b.cover_id()
            if cover:
                if b is not preferred:
                    print(f"note: book {preferred.index} has no cover image, so the cover of book {b.index} "
                          f"is used for the merged book", file=sys.stderr)
                return (b.index, cover)
        return None

    # 4) Generated pages: a cover page (unless the book opens with its own cover) and a description page per
    #    book, stored under bookN/ with names that cannot clash with the book's own files.
    def build_generated_pages(self):
        for b in self.books:
            cid = b.cover_id()
            position = b.cover_page_position(b.items[cid]) if cid else None
            if position == 0:
                self.own_cover.add(b.index)
            if self.flat_toc:
                continue
            if cid and position is None:            # the book has no cover page of its own near its front
                img_path = self.path_map[(b.index, b.items[cid].path)]
                page_id = reserve_id(self.used, make_id(f"b{b.index}", "coverpage"))
                self.cover_pages[b.index] = (
                    page_id, f"{b.prefix}/__merge_cover.xhtml",
                    make_cover_page(posixpath.relpath(img_path, b.prefix), b.title, b.words.cover, b.lang,
                                    self.epub3))
            paras = description_paragraphs(b)
            if paras:
                page_id = reserve_id(self.used, make_id(f"b{b.index}", "descpage"))
                self.desc_pages[b.index] = (
                    page_id, f"{b.prefix}/__merge_description.xhtml",
                    make_description_page(b.title, b.words.description, b.lang, paras, self.epub3))
            rows = info_rows(b)
            if rows:
                page_id = reserve_id(self.used, make_id(f"b{b.index}", "infopage"))
                self.info_pages[b.index] = (
                    page_id, f"{b.prefix}/__merge_details.xhtml",
                    make_info_page(b.title, b.words.details, b.lang, rows, self.epub3))

    # 5) Manifest and spine. Reading order of a book: cover, description, then its own sections; a book that
    #    opens with its own cover keeps that cover first and gets the description right after it.
    def build_manifest_and_spine(self):
        entries, spine, href_of = [], [], {}
        if self.collage:
            picture_id, picture_name, _data = self.collage
            page_id = reserve_id(self.used, "merge-cover-all-page")
            first = self.books[0]
            self.collage_page = ("__merge_cover_all.xhtml", make_cover_page(
                picture_name, self.title or merged_title(self.titles, self.folder_name), first.words.cover,
                first.lang, self.epub3))
            entries.append(manifest_entry(picture_id, picture_name, "image/jpeg",
                                          "cover-image" if self.epub3 else ""))
            entries.append(manifest_entry(page_id, self.collage_page[0], XHTML_TYPE))
            spine.append({"idref": page_id, "linear": "yes", "properties": ""})
        for b in self.books:
            generated = []
            for page in (self.cover_pages.get(b.index), self.desc_pages.get(b.index),
                         self.info_pages.get(b.index)):
                if page:
                    entries.append(manifest_entry(page[0], quote(page[1]), XHTML_TYPE))
                    href_of[page[0]] = quote(page[1])
                    generated.append({"idref": page[0], "linear": "yes", "properties": ""})

            for item in b.items.values():
                key = (b.index, item.id)
                if key not in self.id_map:
                    continue
                props = [p for p in item.properties if p not in ("nav", "cover-image")]
                if self.epub3 and not b.version.startswith("3") and item.media_type == XHTML_TYPE:
                    # EPUB 2 documents carry no properties; EPUB 3 wants them declared, so look for them.
                    markup = b.data(item).lower()
                    for prop, marker in (("svg", b"<svg"), ("scripted", b"<script"), ("mathml", b"<math")):
                        if marker in markup and prop not in props:
                            props.append(prop)
                if key == self.cover_key:
                    props.append("cover-image")
                href = quote(self.path_map[key[0], item.path])
                href_of[self.id_map[key]] = href
                entries.append(manifest_entry(
                    self.id_map[key], href,
                    self.fixed_images[key][1] if key in self.fixed_images else item.media_type,
                    " ".join(props) if self.epub3 else "",
                    self.id_map.get((b.index, item.fallback), ""),
                    self.id_map.get((b.index, item.overlay), "") if self.epub3 else ""))

            own = [{"idref": self.id_map[(b.index, r.idref)], "linear": r.linear,
                    "properties": r.properties if self.epub3 else ""}
                   for r in b.spine if (b.index, r.idref) in self.id_map]
            if b.index in self.own_cover and b.index not in self.cover_pages and own:
                ordered = own[:1] + generated + own[1:]         # the book's own cover stays first
            else:
                ordered = generated + own
            spine += ordered
            if ordered:
                self.first_href[b.index] = href_of[ordered[0]["idref"]]
        return entries, spine

    # 6) Table of contents: one entry per book (or all chapters on one level with --flat-toc).
    def build_toc(self):
        toc = []
        for b, name in zip(self.books, self.names):
            nodes = remap_toc(b.toc(), b, self.path_map)
            if not nodes:       # the book has no usable contents of its own: one entry per section instead
                prefix = f"{name}: " if self.flat_toc else ""
                refs = [r for r in b.spine if (b.index, r.idref) in self.id_map]
                nodes = [OutNode(f"{prefix}{b.words.section} {n}",
                                 quote(self.path_map[(b.index, b.items[r.idref].path)]))
                         for n, r in enumerate(refs, 1)]
            if self.flat_toc:
                toc += nodes
                continue
            href = self.first_href.get(b.index) or (nodes[0].href if nodes else None)
            if not href:
                continue
            children = []
            if b.index in self.cover_pages:
                children.append(OutNode(b.words.cover, quote(self.cover_pages[b.index][1])))
            if b.index in self.desc_pages:
                children.append(OutNode(b.words.description, quote(self.desc_pages[b.index][1])))
            if b.index in self.info_pages:
                children.append(OutNode(b.words.details, quote(self.info_pages[b.index][1])))
            children.extend(nodes)
            toc.append(OutNode(name, href, children))
        if not toc:
            raise EpubError("nothing to merge: none of the books has readable content")
        return toc

    # 7) Metadata of the merged book.
    def collect_people(self, kind):
        if kind == "creator" and self.author:
            return [Person(self.author)]
        seen, out = set(), []
        for b in self.books:
            for p in b.people[kind]:
                if p.name.casefold() not in seen:
                    seen.add(p.name.casefold())
                    out.append(p)
        return out

    def build_metadata(self):
        import datetime as _dt

        books = self.books
        meta = {"title": self.title or merged_title(self.titles, self.folder_name)}
        meta["description"] = (self.description if self.description is not None   # -d "" means: none at all
                               else combine_descriptions(books, self.names))
        meta["creators"] = self.collect_people("creator")
        meta["contributors"] = self.collect_people("contributor")
        meta["languages"] = unique(v for b in books for v in b.meta.get("language", [])) or ["en"]
        meta["isbns"] = unique(i for b in books for i in b.isbns)
        meta["date"] = unique(v for b in books for v in b.meta.get("date", []))[:1]
        # Same books, same order and same settings -> same id; a different title or layout -> a different book
        # to readers that track books by identifier.
        seed = "|".join([b.unique_id or os.path.basename(b.file) for b in books]
                        + [meta["title"], "|".join(p.name for p in meta["creators"]), meta["description"] or "",
                           str(self.cover_book), str(self.flat_toc)])
        meta["identifier"] = "urn:uuid:" + str(uuid.uuid5(uuid.NAMESPACE_URL, "epub-merge:" + seed))
        stamp = _dt.datetime.now(_dt.timezone.utc)
        if os.environ.get("SOURCE_DATE_EPOCH", "").isdigit():       # reproducible builds
            stamp = _dt.datetime.fromtimestamp(int(os.environ["SOURCE_DATE_EPOCH"]), _dt.timezone.utc)
        stamp = stamp.replace(microsecond=0)
        meta["modified"] = stamp.strftime("%Y-%m-%dT%H:%M:%SZ")
        meta["zip_time"] = max(stamp.timetuple()[:6], (1980, 1, 1, 0, 0, 0))   # zip cannot go before 1980
        return meta

    def build_opf(self, entries, spine, meta):
        opf = [
            '<?xml version="1.0" encoding="utf-8"?>',
            f'<package xmlns="http://www.idpf.org/2007/opf" version="{self.version}" unique-identifier="bookid">',
            '  <metadata xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:opf="http://www.idpf.org/2007/opf">',
            f'    <dc:identifier id="bookid">{meta["identifier"]}</dc:identifier>',
        ]
        opf += [f"    <dc:identifier>{escape(i)}</dc:identifier>" for i in meta["isbns"]]
        opf.append(f"    <dc:title>{escape(meta['title'])}</dc:title>")
        opf += render_people("creator", meta["creators"], self.epub3)
        opf += render_people("contributor", meta["contributors"], self.epub3)
        opf += [f"    <dc:language>{escape(lang)}</dc:language>" for lang in meta["languages"]]
        if meta["description"]:
            opf.append(f"    <dc:description>{escape(meta['description'])}</dc:description>")
        opf += [f"    <dc:date>{escape(d)}</dc:date>" for d in meta["date"]]
        for tag in ("publisher", "subject", "rights"):
            opf += [f"    <dc:{tag}>{escape(v)}</dc:{tag}>"
                    for v in unique(x for b in self.books for x in b.meta.get(tag, []))]
        if self.epub3:
            opf.append(f'    <meta property="dcterms:modified">{meta["modified"]}</meta>')
        if self.cover_key:
            opf.append(f"    <meta name=\"cover\" content={quoteattr(self.id_map[self.cover_key])}/>")
        elif self.collage:
            opf.append(f"    <meta name=\"cover\" content={quoteattr(self.collage[0])}/>")
        opf += ["  </metadata>", "  <manifest>", f'    <item id="ncx" href="toc.ncx" media-type="{NCX_TYPE}"/>']
        if self.epub3:
            opf.append('    <item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>')
        opf += [f"    <item {attrs(e)}/>" for e in entries]
        opf += ["  </manifest>", '  <spine toc="ncx">']
        opf += [f"    <itemref {attrs(s)}/>" for s in spine]
        opf += ["  </spine>", "</package>", ""]
        return "\n".join(opf)

    # 8) Text files: follow renamed covers and turn root-absolute links ("/OEBPS/x.png") into links to the
    #    file's new place. Everything else is copied byte for byte.
    def rewrite(self, b, item, data):
        if item.media_type not in TEXT_TYPES:
            return data
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            return data
        if self.portable.get(b.index):                      # links to files that were renamed for portability
            if b.index not in self._book_maps:
                self._book_maps[b.index] = {k[1]: v for k, v in self.path_map.items() if k[0] == b.index}
            here = self.path_map.get((b.index, item.path))
            if here is not None:
                relinked = relink_text(text, item.path, here, self._book_maps[b.index])
                if relinked != text:
                    text, data = relinked, relinked.encode("utf-8")

        def absolute(match):
            target = posixpath.normpath(unquote(match.group("path")))
            new = self.path_map.get((b.index, target))
            if new is None:
                self.unresolved[b.index] = self.unresolved.get(b.index, 0) + 1
                return match.group(0)
            return match.group("pre") + "/OEBPS/" + quote(new)

        new_text = ABSOLUTE_LINK.sub(absolute, text) if ABSOLUTE_LINK_HINT.search(text) else text

        def climbing(match):
            """Keep a link that leaves the book's folder pointing at the same file in the new layout."""
            here = self.path_map.get((b.index, item.path))
            written = unquote(match.group("path"))
            target = posixpath.normpath(posixpath.join(posixpath.dirname(item.path), written))
            new_target = self.path_map.get((b.index, target))
            if here is None or new_target is None:
                return match.group(0)
            if posixpath.normpath(posixpath.join(posixpath.dirname(here), written)) == new_target:
                return match.group(0)                       # still lands on the right file
            return match.group("pre") + quote(posixpath.relpath(new_target, posixpath.dirname(here)))

        if "../" in new_text:
            new_text = CLIMBING_LINK.sub(climbing, new_text)
        for old, new in self.renames.get(b.index, []):
            for spelling in unique([old, quote(old)]):
                if spelling not in new_text:                # the pattern below needs the name itself to be there
                    continue
                new_text = re.sub(r"(?<![\w%.\-])" + re.escape(spelling) + r"(?![\w\-])",
                                  quote(new) if spelling != old else new, new_text)
        return new_text.encode("utf-8") if new_text != text else data

    # 9) Write the EPUB (to a temporary file first, so a failure never leaves a half-written book behind).
    def write_epub(self, output, opf, toc, meta):
        os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
        note_old_leftovers(os.path.dirname(os.path.abspath(output)))
        tmp = output + ".part"
        try:
            with zipfile.ZipFile(tmp, "w") as zf:
                deflate = zipfile.ZIP_DEFLATED

                def put(name, data, compress_type):
                    info = zipfile.ZipInfo(name, date_time=meta["zip_time"])     # fixed timestamp: reproducible
                    info.compress_type = compress_type
                    info.external_attr = 0o644 << 16
                    zf.writestr(info, data)

                put("mimetype", "application/epub+zip", zipfile.ZIP_STORED)       # first, uncompressed
                put("META-INF/container.xml", CONTAINER_XML, deflate)
                put("OEBPS/content.opf", opf, deflate)
                put("OEBPS/toc.ncx", render_ncx(meta["identifier"], meta["title"], toc), deflate)
                if self.epub3:
                    put("OEBPS/nav.xhtml", render_nav(meta["title"], meta["languages"][0],
                                                      labels_for(meta["languages"][0]).contents, toc), deflate)
                written = set()
                if self.collage:
                    put("OEBPS/" + self.collage[1], self.collage[2], zipfile.ZIP_STORED)
                    put("OEBPS/" + self.collage_page[0], self.collage_page[1], deflate)
                for b in self.books:
                    for item in b.items.values():
                        new_path = self.path_map.get((b.index, item.path))
                        if new_path is None or new_path in written:
                            continue
                        written.add(new_path)
                        fixed = self.fixed_images.get((b.index, item.id))
                        put("OEBPS/" + new_path, fixed[0] if fixed else self.rewrite(b, item, b.data(item)),
                            deflate)
                    for page in (self.cover_pages.get(b.index), self.desc_pages.get(b.index),
                                 self.info_pages.get(b.index)):
                        if page and page[1] not in written:
                            written.add(page[1])
                            put("OEBPS/" + page[1], page[2], deflate)
            os.replace(tmp, output)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    def report(self):
        """Say, per book, what happened with its cover and description (and why nothing was added)."""
        for b in self.books:
            if self.flat_toc:
                state = "--flat-toc is on, so no cover or description page is generated"
            else:
                if b.index in self.cover_pages:
                    cover = "cover page added"
                elif b.index in self.own_cover:
                    cover = "the book opens with its own cover, so none was added"
                elif b.cover_id():
                    cover = "cover image found but no page generated"
                else:
                    cover = "no cover image found in the book"
                desc = ("description page added" if b.index in self.desc_pages
                        else "no description in the book's metadata")
                info = ("details page added" if b.index in self.info_pages
                        else "no author/publisher/subject/date/ISBN/rights details to list")
                state = f"{cover}; {desc}; {info}"
            print(f"     book {b.index}: {state}", file=sys.stderr)

    def run(self, output):
        self.plan_resources()
        self.repair_covers()
        self.cover_key = self.choose_cover()
        self.build_generated_pages()
        self.report()
        entries, spine = self.build_manifest_and_spine()
        toc = self.build_toc()
        meta = self.build_metadata()
        self.write_epub(output, self.build_opf(entries, spine, meta), toc, meta)
        for index, count in sorted(self.unresolved.items()):
            print(f"note: book {index} has {count} root-absolute link(s) that point to files not in the book; "
                  f"they were left as they are", file=sys.stderr)


def cover_choice_argument(text):
    """--cover: the number of one book, or "all" for every cover side by side."""
    if text.strip().lower() == "all":
        return "all"
    try:
        return int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f"'{text}' is neither a book number nor 'all'") from None


def make_collage(pictures, columns=0, quality=90):
    """One JPEG showing all `pictures` (opened Pillow images) side by side, wrapping into rows.
    `columns` 0 picks them: up to three covers in one row, more in a roughly square grid."""
    from PIL import Image, ImageOps
    count = len(pictures)
    columns = min(columns or (count if count <= 3 else math.ceil(math.sqrt(count))), count)
    rows = math.ceil(count / columns)
    cell = min(800, max(200, 1600 // columns))
    # no side longer than 4000 pixels, or e-readers struggle
    cell = max(8, min(cell, int(4000 / (columns * 1.02)) - 2, int(4000 / (rows * 1.52)) - 2))
    high, gap = cell * 3 // 2, max(2, cell // 50)
    width = columns * cell + (columns + 1) * gap
    sheet = Image.new("RGB", (width, rows * high + (rows + 1) * gap), "white")
    for number, picture in enumerate(pictures):
        row, column = divmod(number, columns)
        in_row = min(columns, count - row * columns)
        left = (width - in_row * cell - (in_row - 1) * gap) // 2       # a short last row is centred
        small = ImageOps.contain(picture, (cell, high), Image.LANCZOS)   # whole cover, never cropped
        sheet.paste(small, (left + column * (cell + gap) + (cell - small.width) // 2,
                            gap + row * (high + gap) + (high - small.height) // 2))
    out = io.BytesIO()
    sheet.save(out, "JPEG", quality=quality, optimize=True)
    return out.getvalue()


def cover_picture(data):
    """A cover's bytes as a small RGB Pillow image (see-through parts become white)."""
    from PIL import Image, ImageOps
    try:
        picture = Image.open(io.BytesIO(data))
        picture.load()
    except Exception:
        if sniff_image(data) != "webp":
            raise
        picture = Image.open(io.BytesIO(convert_to_png(data, "webp")))    # Pillow without WebP: dwebp
    picture = ImageOps.exif_transpose(picture).convert("RGBA")
    picture.thumbnail((800, 1200), Image.LANCZOS)           # keeps memory low with hundreds of books
    flat = Image.new("RGB", picture.size, "white")
    flat.paste(picture, mask=picture.getchannel("A"))
    return flat


def merge_epubs(books, output, title=None, author=None, cover_book=1, flat_toc=False, description=None,
                folder_name=None, convert_images="ask", cover_format="png", jpg_quality=90, cover_columns=0):
    merger = Merger(books, title, author, cover_book, flat_toc, description, folder_name,
                    convert_images, cover_format, jpg_quality)
    merger.cover_columns = cover_columns
    merger.run(output)


# --------------------------------------------------------------------------- command line

def compress_after(output, args):
    """--compress LEVEL: make a smaller copy of a merged file (name.small.ext) right after the merge."""
    level = getattr(args, "compress", None)
    if not level:
        return
    print(f"Making a smaller copy ({level}):", flush=True)
    try:
        code = compress_main([output, "--level", level])
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
    if code not in (0, None):
        warn(f"the smaller copy of {output} could not be made")


def merge_each_folder(args, parser, extension, run):
    """--each-folder: merge every sub-folder of one folder into its own file, named after the sub-folder."""
    kind = extension.lstrip(".").upper()
    if len(args.inputs) > 1:
        parser.error("--each-folder takes one folder: the one that holds the sub-folders")
    root = args.inputs[0] if args.inputs else "."
    if not os.path.isdir(root):
        parser.error(f"--each-folder needs a folder, but {root} is not one")
    for name, flag in (("title", "-t"), ("author", "-a"), ("description", "-d")):
        if getattr(args, name, None):
            parser.error(f"{flag} cannot be used with --each-folder: each result is named after its folder")
    if getattr(args, "arrange", False) or getattr(args, "order_file", None):
        parser.error("--arrange and --order-file choose the order of one set of files, so they cannot be used with --each-folder")
    out_dir = args.output or root
    if out_dir.lower().endswith(extension):
        parser.error(f"with --each-folder, -o names the folder the results go to, not a file ({out_dir})")
    ignore = Ignorer.from_args(args)
    out_real = os.path.realpath(out_dir)
    try:
        names = os.listdir(root)
    except OSError as exc:
        parser.error(f"cannot read the folder {root}: {exc.strerror or exc}")
    plan = []
    for name in sorted(names, key=sort_key(args.sort), reverse=args.reverse):
        folder = os.path.join(root, name)
        if name.startswith(".") or not os.path.isdir(folder) or os.path.realpath(folder) == out_real:
            continue
        if ignore.matches(folder, root):
            continue
        files = files_in_folder(folder, extension, args.sort, args.reverse, ignore=ignore)
        plan.append((name, folder, os.path.join(out_dir, name + extension), len(files)))
    ignore.report()
    if not plan:
        print(f"No sub-folders found in {root}.", file=sys.stderr)
        return 2
    print(f"{len(plan)} sub-folder(s) of {root}, each merged into its own {kind}:")
    for name, folder, target, count in plan:
        print(f"  {name}: {count} file(s)  ->  {target}" if count >= 2 else
              f"  {name}: {count} file(s)  ->  skipped (a merge needs at least two)")
    if args.dry_run:
        print("(preview only - nothing was merged)")
        return 0
    todo = [p for p in plan if p[3] >= 2]
    if not todo:
        print("Nothing to merge.", file=sys.stderr)
        return 2
    if ask_yes_no("Continue?", True, answer_mode(args)) is False:
        print("Stopped: nothing was merged.", file=sys.stderr)
        return 1
    try:
        os.makedirs(out_dir, exist_ok=True)
    except OSError as exc:
        print(f"error: cannot create {out_dir}: {exc.strerror or exc}", file=sys.stderr)
        return 1
    done = failed = 0
    for number, (name, folder, target, count) in enumerate(todo, 1):
        print(f"\n[{number}/{len(todo)}] {name}", flush=True)
        child = copy.copy(args)
        child.inputs, child.output, child.each_folder, child.no_confirm = [folder], target, False, True
        try:
            code = run(child, parser)
        except SystemExit as exc:                    # a problem the command reports by stopping (already printed)
            code = exc.code if isinstance(exc.code, int) else 1
        if code == 0:
            done += 1
        else:
            failed += 1
            print(f"Error processing '{name}'", file=sys.stderr)
    skipped = len(plan) - len(todo)
    print(f"\nDone: {done} merged" + (f", {failed} failed" if failed else "")
          + (f", {skipped} skipped" if skipped else "") + ".")
    return 1 if failed else 0


def build_merge_epubs_parser():
    """The command line of merge-epubs (also used to build the settings file)."""
    parser = argparse.ArgumentParser(
        prog=f"{PROG} merge-epubs", description=MERGE_EPUBS_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="With nothing named, every .epub in the current folder is merged. Name a folder to merge the .epub "
               "files in that folder instead. Files from a folder are put in order by name, with numbers counted "
               "as numbers ('ebook 2' comes before 'ebook 10'); --sort name gives plain alphabetical order.")
    parser.add_argument("inputs", nargs="*", metavar="EPUB_OR_FOLDER",
                        help="the books to merge, in reading order; a folder stands for all the .epub files in it "
                             "(with nothing named, the current folder is used)")
    add_folder_options(parser)
    parser.add_argument("-o", "--output", metavar="FILE",
                        help="output file (default: merged.epub); with --each-folder, the folder the results go to")
    parser.add_argument("-t", "--title",
                        help="title of the merged book (default: the name all the titles start with, such as "
                             "'Saga' for 'Saga, Vol. 1' ... 'Saga, Vol. 100'; else the folder's name)")
    parser.add_argument("-a", "--author", help="author of the merged book (default: the authors of the inputs)")
    parser.add_argument("-d", "--description",
                        help="description of the merged book (default: the descriptions of the inputs)")
    parser.add_argument("--cover", type=cover_choice_argument, default=1, metavar="N|all",
                        help="use the cover of the N-th book (default: 1), or 'all': every cover side by side "
                             "in one picture (needs Pillow)")
    parser.add_argument("--cover-columns", type=int, default=0, metavar="N",
                        help="with --cover all: covers per row (default: automatic; a large number = one row)")
    parser.add_argument("--flat-toc", "--flat", "--no-nesting", dest="flat_toc", action="store_true",
                        help="no nesting: list all chapters of all books on one level instead of one entry per "
                             "book, so a single extra chapter sits among the others "
                             "(and leave out the generated cover and description pages)")
    parser.add_argument("--force", action="store_true", help="overwrite the output file without asking")
    parser.add_argument("--cover-format", choices=("png", "jpg"), default="png",
                        help="what WebP/AVIF covers are converted to (default: png; jpg is smaller but loses a "
                             "little quality and transparency)")
    parser.add_argument("--jpg-quality", type=int, default=90, metavar="1-95",
                        help="quality when converting to jpg (default: 90)")
    add_config_options(parser)
    return parser


def merge_epubs_main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")      # odd characters in titles must never crash the script

    parser = build_merge_epubs_parser()
    args = parse_with_settings(parser, "merge-epubs", argv)
    if not 1 <= args.jpg_quality <= 95:
        parser.error("--jpg-quality must be between 1 and 95")
    if args.each_folder:
        return merge_each_folder(args, parser, ".epub", merge_epubs_run)
    return merge_epubs_run(args, parser)


def merge_epubs_run(args, parser):
    """Merge the books named in `args`; returns the exit code."""
    convert_images = answer_mode(args) or "ask"
    ignore = Ignorer.from_args(args)

    output = args.output or "merged.epub"
    if not output.lower().endswith(".epub"):
        output += ".epub"
    try:
        inputs, expanded = gather_inputs(args.inputs, ".epub", args.sort, args.reverse, skip=output, ignore=ignore)
    except ValueError as exc:
        parser.error(str(exc))
    ignore.report()
    try:
        inputs = arrange_files(inputs, args)
    except ValueError as exc:
        parser.error(str(exc))
    if len(inputs) < 2:
        parser.error(f"need at least two EPUB files to merge, but found {len(inputs)}. Name the files, or give "
                     f"the folder they are in (with nothing named, the current folder is used)")
    stop = announce_files(inputs, expanded, args)
    if stop is not None:
        return stop
    if args.cover == "all" and importlib.util.find_spec("PIL") is None:
        parser.error(f"--cover all needs Pillow: {pip_command('pillow')}")
    if args.cover_columns < 0:
        parser.error("--cover-columns cannot be negative")
    if args.cover != "all" and not 1 <= args.cover <= len(inputs):
        parser.error(f"--cover must be a number from 1 to {len(inputs)}")
    if any(same_file(output, f) for f in inputs):
        parser.error("the output file would overwrite one of the input books - choose another name with -o")
    if os.path.exists(output) and not args.force:
        overwrite = ask_yes_no(f"{output} already exists. Overwrite?", False, answer_mode(args))
        if overwrite is None:
            parser.error(f"{output} already exists - choose another name with -o or use --force")
        if not overwrite:
            print("Stopped: the existing file was left as it is.", file=sys.stderr)
            return 1

    books = []
    try:
        for n, name in enumerate(inputs, 1):
            books.append(Book(name, n))
        print("Merging:", flush=True)
        for b in books:
            print(f"  {b.index}. {b.title}  (EPUB {b.version}, {len(b.spine)} sections, "
                  f"{count_nodes(b.toc())} contents entries)", flush=True)
            for warning in b.warnings:
                print(f"     warning: {warning}", file=sys.stderr, flush=True)
        merge_epubs(books, output, args.title, args.author, args.cover, args.flat_toc, args.description,
                    folder_name_of(inputs, expanded), convert_images, args.cover_format, args.jpg_quality,
                    args.cover_columns)
    except (EpubError, *ZIP_READ_ERRORS) as exc:
        if isinstance(exc, OSError) and not isinstance(exc, FileNotFoundError):
            exc = f"could not save the merged book: {explain_os_error(exc)}. Nothing was changed"
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        for b in books:
            b.zf.close()
    print(f"Saved {output} ({os.path.getsize(output) / 1024:.0f} KB)")
    compress_after(output, args)
    return 0


# ---------------------------------------------------------------------------
# merge-pdfs
# ---------------------------------------------------------------------------

MERGE_PDFS_HELP = r"""
merge-pdfs: merge two or more PDF files into a single PDF.

Needs Python 3.8+ and pypdf (pip install pypdf). Nothing else.

Examples
    python booktools.py merge-pdfs "part 1.pdf" "part 2.pdf"
    python booktools.py merge-pdfs a.pdf b.pdf c.pdf -o book.pdf -t "The Complete Book" -a "Jane Doe"
    python booktools.py merge-pdfs "a.pdf:1-3,7" "b.pdf:5-"       # only some pages of each file
    python booktools.py merge-pdfs --password secret locked.pdf other.pdf
    python booktools.py merge-pdfs                                  # merges every .pdf in the current folder (asks first)
    python booktools.py merge-pdfs "D:\My Scans\Report"             # merges every .pdf in the folder you name
    python booktools.py merge-pdfs Report --sort name               # plain alphabetical order instead of number order
    python booktools.py merge-pdfs Report --dry-run                 # only shows the order, merges nothing
    python booktools.py merge-pdfs Report "appendix.pdf:1-3"        # a folder, then three pages of one more file

What the merged PDF looks like
  * The files follow each other in the order you list them. A folder you name (or the current folder, when
    you name nothing) stands for all the .pdf files directly inside it, in name order: by default numbers
    count as numbers ("part 2" before "part 10"); --sort name gives plain alphabetical order ("part 10"
    before "part 2"); --reverse turns the order around. Names starting with a dot are skipped, and so is the
    output file. A pattern like "part*.pdf" works too (Windows does not expand it for you). --dry-run only
    shows the order; -y skips the question before a whole folder is merged.
  * The bookmarks (outline) have one entry per file, named after the file's title (or its file name), and
    each file's own bookmarks are kept nested below it. --no-bookmarks leaves them out, --keep-bookmarks-only
    drops the per-file entries and keeps just the files' own bookmarks.
  * Links inside a file keep working: they are re-pointed at the pages' new positions. Page labels
    ("i, ii, 1, 2 ...") and fill-in form fields are not specially handled; check them in the result if
    your files use them.
  * Page selection: "file.pdf:1-3,7,9-" takes pages 1 to 3, page 7 and page 9 to the end (1-based). A file
    name that really contains a colon after its last dot-extension still works: only a trailing
    ":<digits, commas, dashes>" is read as a page selection.
  * Document information: the title stays short, however many files there are: the name all the titles (or
    file names) start with ("Saga" for "Saga 001" ... "Saga 100"); for two files with nothing in common both
    joined with "+"; otherwise the name of the folder, or "First title and N more". -t sets your own. Authors
    are combined (more than three different ones become "First Author et al.") unless you give one with -a; subject and keywords are kept when all files that have them agree.
    Other details (creator program, dates) are not carried over.

  * Encrypted files: a PDF that opens without a password (only printing/copying is restricted) is merged
    as it is. For one that needs a password give -p (repeat it to try several, in order), --password-env
    VAR or --password-file FILE (one password per line); each file uses the first one that fits.
    The merged file is not encrypted. To remove restrictions from single files, use unlock-pdfs.
  * Combined cover: --cover all (needs Pillow) takes the first page of each input (or the first page of its
    page selection), makes a grid of them, and puts that picture as the very first page of the result.
    Books whose first page cannot be turned into a picture are left out of the grid. --cover-columns and
    --jpg-quality control the layout and the JPEG quality. A plain --cover N is ignored for PDFs.

Your original files are only read, never modified. An existing output file is only replaced after
confirmation (or with --force). The output is written to a temporary file first, so a failure never leaves a
half-written PDF behind.
"""


class PdfMergeError(Exception):
    """A problem with an input file that makes merging impossible."""


SELECTION = re.compile(r"^(?P<path>.*?):(?P<pages>\d*(?:-\d*)?(?:,\d*(?:-\d*)?)*)$")


def split_selection(argument):
    """'a.pdf:1-3,7' -> ('a.pdf', '1-3,7'); 'a.pdf' -> ('a.pdf', None).

    A real file with that exact name wins, so a name such as 'report:2020.pdf' is never misread."""
    if os.path.exists(argument):
        return argument, None
    match = SELECTION.match(argument)
    if match and match.group("pages") and re.search(r"\d", match.group("pages")):
        return match.group("path"), match.group("pages")
    return argument, None


def parse_pages(spec, count, label):
    """'1-3,7,9-' -> [0, 1, 2, 6, 8, ...] (zero-based page indexes, in the order written)."""
    pages = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            start_text, _, end_text = part.partition("-")
            start = int(start_text) if start_text else 1
            end = int(end_text) if end_text else count
        else:
            start = end = int(part)
        if start < 1 or end < start or end > count:
            raise PdfMergeError(f"{label}: the page selection '{part}' does not fit a document with "
                                f"{count} page(s)")
        pages.extend(range(start - 1, end))
    if not pages:
        raise PdfMergeError(f"{label}: the page selection '{spec}' selects no pages")
    return pages


# --------------------------------------------------------------------------- reading a file

@dataclass
class Source:
    path: str
    index: int                      # 1-based position in the merge
    reader: PdfReader
    pages: List[int]                # zero-based page indexes that go into the merged file
    selection: Optional[str] = None

    @property
    def info(self):
        try:
            return self.reader.metadata or {}
        except Exception:           # a damaged information dictionary must not stop the merge
            return {}

    @property
    def title(self):
        title = (self.info.get("/Title") or "").strip()
        return title or os.path.splitext(os.path.basename(self.path))[0]


def open_source(argument, index, password=None):
    require_pypdf()
    path, selection = split_selection(argument)
    try:
        reader = PdfReader(path)
    except FileNotFoundError:
        raise PdfMergeError(f"{path}: file not found")
    except (PdfReadError, OSError, ValueError) as exc:
        raise PdfMergeError(f"{path}: cannot be opened as a PDF ({exc})")
    if reader.is_encrypted:
        # `password` may be one password or a list; an empty one is tried first (owner-only protection).
        candidates = [password] if isinstance(password, str) else list(password or [])
        if not any(reader.decrypt(pw) for pw in [""] + candidates):
            raise PdfMergeError(f"{path}: the PDF is password protected "
                                f"({'none of the passwords given fits' if candidates else 'use --password'})")
    try:
        count = len(reader.pages)
    except Exception as exc:
        raise PdfMergeError(f"{path}: the page tree is damaged ({exc})")
    if count == 0:
        raise PdfMergeError(f"{path}: the PDF has no pages")
    pages = parse_pages(selection, count, path) if selection else list(range(count))
    return Source(path, index, reader, pages, selection)


# --------------------------------------------------------------------------- the merge itself

def combined_info(sources, title, author, folder_name=None):
    """Title, author and the other document information fields of the merged PDF."""
    info = {"/Title": title or merged_title([s.title for s in sources], folder_name)}
    authors = [author] if author else unique(str(s.info.get("/Author") or "").strip() for s in sources)
    if len(authors) > MAX_NAMED_AUTHORS:
        authors = [f"{authors[0]} et al."]
    if authors:
        info["/Author"] = ", ".join(authors)
    for key in ("/Subject", "/Keywords"):
        values = unique(str(s.info.get(key) or "").strip() for s in sources)
        if len(values) == 1:                    # kept only when every file that has it agrees
            info[key] = values[0]
    return info


def _pdf_page_to_picture(path, page_index, password=None, dpi=100):
    """Return a Pillow RGB image of one page of a PDF, or None when it cannot be rendered.

    Prefers pdftoppm (poppler). Falls back to the largest embedded image on that page via pikepdf when
    pdftoppm is missing. page_index is zero-based.
    """
    from PIL import Image
    # 1) pdftoppm: high-quality full-page render
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        with tempfile.TemporaryDirectory(prefix="booktools-cover-") as tmp:
            out_base = os.path.join(tmp, "page")
            cmd = [pdftoppm, "-jpeg", "-r", str(dpi), "-f", str(page_index + 1),
                   "-l", str(page_index + 1), "-singlefile"]
            if password:
                cmd.extend(["-upw", password, "-opw", password])
            cmd.extend([path, out_base])
            try:
                result = subprocess.run(cmd, capture_output=True, timeout=120)
                jpg = out_base + ".jpg"
                if result.returncode == 0 and os.path.isfile(jpg):
                    with open(jpg, "rb") as fh:
                        data = fh.read()
                    picture = Image.open(io.BytesIO(data))
                    picture.load()
                    return picture.convert("RGB")
            except (OSError, subprocess.TimeoutExpired, Exception):
                pass
    # 2) Largest image on the page (works when the cover is a full-page picture)
    try:
        require_pikepdf()
        open_kw = {"password": password} if password else {}
        with pikepdf.open(path, **open_kw) as pdf:
            if page_index >= len(pdf.pages):
                return None
            page = pdf.pages[page_index]
            best, best_area = None, 0
            for name, obj in (page.get("/Resources") or {}).get("/XObject", {}).items():
                try:
                    if obj.get("/Subtype") != "/Image":
                        continue
                    w, h = int(obj.get("/Width", 0)), int(obj.get("/Height", 0))
                    area = w * h
                    if area <= best_area:
                        continue
                    filt = obj.get("/Filter")
                    if isinstance(filt, pikepdf.Array):
                        filt = filt[0] if len(filt) == 1 else None
                    raw = obj.read_raw_bytes() if str(filt) == "/DCTDecode" else obj.read_bytes()
                    img = Image.open(io.BytesIO(raw))
                    img.load()
                    best = img.convert("RGB")
                    best_area = area
                except Exception:
                    continue
            return best
    except Exception:
        return None


def pdf_cover_pictures(sources, passwords=None):
    """Pillow images of the first selected page of each source that can be rendered.

    passwords is a list of candidate passwords (same order as open_source uses). Returns (pictures, left_out
    indexes).
    """
    from PIL import Image
    pictures, left_out = [], []
    for s in sources:
        page = s.pages[0] if s.pages else 0
        # Try without password first, then the candidates that were used to open the file.
        candidates = [None]
        if passwords:
            candidates.extend(passwords)
        pic = None
        for pw in candidates:
            pic = _pdf_page_to_picture(s.path, page, password=pw)
            if pic is not None:
                break
        if pic is None:
            left_out.append(s.index)
        else:
            # Keep memory reasonable for many books (same limit as EPUB covers)
            resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
            pic.thumbnail((800, 1200), resample)
            pictures.append(pic)
    return pictures, left_out


def make_cover_page_pdf(collage_jpeg_bytes, page_width=595.0):
    """One-page PDF whose only content is the given JPEG (returned as a PdfReader)."""
    require_pypdf()
    from PIL import Image
    img = Image.open(io.BytesIO(collage_jpeg_bytes))
    img.load()
    # Pillow can write a single-page PDF directly from an image.
    buf = io.BytesIO()
    # the picture keeps all its pixels; the page is only as wide as the pages that follow it
    img.save(buf, format="PDF", resolution=img.width * 72.0 / max(page_width, 72.0))
    buf.seek(0)
    return PdfReader(buf)


def merge_pdfs(sources, output, title=None, author=None, bookmarks="files", folder_name=None,
               cover_all=False, cover_columns=0, jpg_quality=90, passwords=None):
    """bookmarks: 'files' (one entry per file, its own bookmarks nested), 'own' (only the files' own
    bookmarks) or 'none'.

    When cover_all is true, a first page made of a collage of the first pages of the inputs is inserted
    (needs Pillow; uses pdftoppm when available).
    """
    require_pypdf()
    writer = PdfWriter()
    if cover_all:
        if importlib.util.find_spec("PIL") is None:
            raise PdfMergeError(f"--cover all needs Pillow: {pip_command('pillow')}")
        pictures, left_out = pdf_cover_pictures(sources, passwords)
        if len(pictures) < 2:
            print("note: fewer than two PDF first pages could be turned into pictures, so no combined cover "
                  "page is added", file=sys.stderr)
        else:
            if left_out:
                listed = ", ".join(map(str, left_out[:10])) + (" ..." if len(left_out) > 10 else "")
                print(f"note: no usable first-page picture in file {listed}; left out of the combined cover",
                      file=sys.stderr)
            print(f"  Combined cover made from {len(pictures)} first pages", flush=True)
            collage = make_collage(pictures, cover_columns, jpg_quality)
            first = sources[0].reader.pages[sources[0].pages[0]].mediabox
            cover_reader = make_cover_page_pdf(collage, float(first.width))
            writer.append(cover_reader)
            # Optional outline entry for the collage page
            if bookmarks == "files":
                try:
                    writer.add_outline_item(title="Cover", page_number=0)
                except Exception:
                    pass
    for s in sources:
        whole = s.pages == list(range(len(s.reader.pages)))
        # pypdf takes a page selection as a list of indexes; None means the whole file.
        pages = None if whole else s.pages
        outline_title = s.title if bookmarks == "files" else None
        try:
            writer.append(s.reader, outline_item=outline_title, pages=pages,
                          import_outline=bookmarks != "none")
        except Exception as exc:
            raise PdfMergeError(f"{s.path}: could not be added ({exc})")
    writer.add_metadata(combined_info(sources, title, author, folder_name))
    total = len(writer.pages)
    os.makedirs(os.path.dirname(os.path.abspath(output)), exist_ok=True)
    note_old_leftovers(os.path.dirname(os.path.abspath(output)))
    tmp = output + ".part"
    try:
        with open(tmp, "wb") as fh:
            writer.write(fh)
        os.replace(tmp, output)
    finally:
        writer.close()
        if os.path.exists(tmp):
            os.remove(tmp)
    return total


# --------------------------------------------------------------------------- command line

def build_merge_pdfs_parser():
    """The command line of merge-pdfs (also used to build the settings file)."""
    parser = argparse.ArgumentParser(
        prog=f"{PROG} merge-pdfs", description=MERGE_PDFS_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="With nothing named, every .pdf in the current folder is merged. Name a folder to merge the .pdf "
               "files in that folder instead. Files from a folder are put in order by name, with numbers counted "
               "as numbers ('part 2' comes before 'part 10'); --sort name gives plain alphabetical order.")
    parser.add_argument("inputs", nargs="*", metavar="PDF_OR_FOLDER",
                        help="the files to merge, in order; 'file.pdf:1-3,7' selects pages; a folder stands for "
                             "all the .pdf files in it (with nothing named, the current folder is used)")
    add_folder_options(parser)
    parser.add_argument("-o", "--output", metavar="FILE",
                        help="output file (default: merged.pdf); with --each-folder, the folder the results go to")
    parser.add_argument("-t", "--title",
                        help="title of the merged PDF (default: the name all the titles start with, such as "
                             "'Saga' for 'Saga 1' ... 'Saga 100'; else the folder's name)")
    parser.add_argument("-a", "--author", help="author of the merged PDF (default: the authors of the inputs)")
    parser.add_argument("--cover", type=cover_choice_argument, default=1, metavar="N|all",
                        help="with 'all': make a first page that is every input's first page side by side "
                             "(needs Pillow; a number N is ignored for PDF and the ordinary pages are kept)")
    parser.add_argument("--cover-columns", type=int, default=0, metavar="N",
                        help="with --cover all: covers per row (default: automatic; a large number = one row)")
    parser.add_argument("--jpg-quality", type=int, default=90, metavar="1-95",
                        help="quality of the combined cover JPEG (default: 90)")
    parser.add_argument("-p", "--password", action="append", metavar="PASSWORD",
                        help="password for encrypted input files; repeat it to try several in order")
    parser.add_argument("--password-env", metavar="VAR",
                        help="read a password from this environment variable")
    parser.add_argument("--password-file", metavar="FILE",
                        help="text file with one password per line (passwords you already know)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--no-bookmarks", action="store_true", help="leave bookmarks out completely")
    group.add_argument("--keep-bookmarks-only", "--flat", "--no-nesting", dest="keep_bookmarks_only",
                       action="store_true",
                       help="no nesting: keep the files' own bookmarks but add no entry per file, so a single "
                            "extra chapter file sits among the others")
    parser.add_argument("--force", action="store_true", help="overwrite the output file without asking")
    add_config_options(parser)
    return parser


def merge_pdfs_main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")      # odd characters in titles must never crash the script

    parser = build_merge_pdfs_parser()
    args = parse_with_settings(parser, "merge-pdfs", argv)

    if args.each_folder:
        return merge_each_folder(args, parser, ".pdf", merge_pdfs_run)
    return merge_pdfs_run(args, parser)


def merge_pdfs_run(args, parser):
    """Merge the PDF files named in `args`; returns the exit code."""
    ignore = Ignorer.from_args(args)
    output = args.output or "merged.pdf"
    if not output.lower().endswith(".pdf"):
        output += ".pdf"
    try:
        inputs, expanded = gather_inputs(args.inputs, ".pdf", args.sort, args.reverse, skip=output, ignore=ignore)
    except ValueError as exc:
        parser.error(str(exc))
    ignore.report()
    try:
        inputs = arrange_files(inputs, args, lambda f: split_selection(f)[0])
    except ValueError as exc:
        parser.error(str(exc))
    if len(inputs) < 2:
        parser.error(f"need at least two PDF files to merge, but found {len(inputs)}. Name the files, or give "
                     f"the folder they are in (with nothing named, the current folder is used)")
    stop = announce_files(inputs, expanded, args)
    if stop is not None:
        return stop
    if any(same_file(output, split_selection(f)[0]) for f in inputs):
        parser.error("the output file would overwrite one of the input files - choose another name with -o")
    if os.path.exists(output) and not args.force:
        overwrite = ask_yes_no(f"{output} already exists. Overwrite?", False, answer_mode(args))
        if overwrite is None:
            parser.error(f"{output} already exists - choose another name with -o or use --force")
        if not overwrite:
            print("Stopped: the existing file was left as it is.", file=sys.stderr)
            return 1

    cover_all = args.cover == "all"
    if cover_all and importlib.util.find_spec("PIL") is None:
        parser.error(f"--cover all needs Pillow: {pip_command('pillow')}")
    if not cover_all and args.cover != 1:
        parser.error("--cover N works only for EPUBs; for PDFs use --cover all")
    if args.cover_columns < 0:
        parser.error("--cover-columns cannot be negative")
    if not cover_all and (args.cover_columns or args.jpg_quality != 90):
        parser.error("--cover-columns and --jpg-quality apply to PDFs only with --cover all")
    if not 1 <= args.jpg_quality <= 95:
        parser.error("--jpg-quality must be between 1 and 95")

    bookmarks = "none" if args.no_bookmarks else "own" if args.keep_bookmarks_only else "files"
    try:
        passwords = load_passwords(args)
        sources = [open_source(name, n, passwords) for n, name in enumerate(inputs, 1)]
        print("Merging:", flush=True)
        for s in sources:
            part = f", pages {s.selection}" if s.selection else ""
            print(f"  {s.index}. {s.title}  ({len(s.pages)} of {len(s.reader.pages)} pages{part})", flush=True)
        total = merge_pdfs(sources, output, args.title, args.author, bookmarks,
                           folder_name_of(inputs, expanded),
                           cover_all=cover_all,
                           cover_columns=getattr(args, "cover_columns", 0),
                           jpg_quality=getattr(args, "jpg_quality", 90),
                           passwords=passwords)
    except (PdfMergeError, OSError) as exc:
        if isinstance(exc, OSError) and not isinstance(exc, FileNotFoundError):
            exc = f"could not save the merged PDF: {explain_os_error(exc)}. Nothing was changed"
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(f"Saved {output} ({total} pages, {os.path.getsize(output) / 1024:.0f} KB)")
    compress_after(output, args)
    return 0


# ---------------------------------------------------------------------------
# merge (EPUBs and PDFs in one command)
# ---------------------------------------------------------------------------

MERGE_HELP = r"""
merge: merge two or more EPUB files, or two or more PDF files, into a single file.

You do not say which kind: it is read from the files you name (or from the folder you name). EPUBs and PDFs
cannot be mixed in one result; if a folder holds both, say which with --type epub or --type pdf.

Examples:
    python booktools.py merge "ebook 1.epub" "ebook 2.epub"
    python booktools.py merge part1.pdf part2.pdf -o book.pdf -t "The Complete Book"
    python booktools.py merge "a.pdf:1-3,7" "b.pdf:5-"      # PDF only: some pages of each file
    python booktools.py merge Saga --sort name              # every book in the folder Saga
    python booktools.py merge Saga --type pdf               # only the PDFs of a folder that has both kinds
    python booktools.py merge --each-folder Library -y      # every sub-folder becomes its own file

Options that belong to one kind only (EPUB: -d, --cover-format and --cover N; PDF: -p, --password,
--password-env, --password-file, --no-bookmarks) are refused when the files are of the other kind.
--cover, --cover-columns and --jpg-quality work for both (for PDF, --cover all makes a first page that is a collage of the first pages of the input files; a number N is for EPUB only).
--flat means "no nesting" for both kinds (a contents list or bookmarks without one entry per file).

The older commands merge-epubs and merge-pdfs still work exactly as before.
"""

MERGE_KINDS = {".epub": "epub", ".pdf": "pdf"}
MERGE_EPUB_ONLY = {"description": "-d/--description", "cover_format": "--cover-format"}
MERGE_PDF_ONLY = {"password": "-p/--password", "password_env": "--password-env",
                  "password_file": "--password-file", "no_bookmarks": "--no-bookmarks"}


def build_merge_parser():
    """The command line of merge (also used to build the settings file): every option of both kinds."""
    parser = argparse.ArgumentParser(
        prog=f"{PROG} merge", description=MERGE_HELP, formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="With nothing named, the .epub or .pdf files of the current folder are merged. Files from a folder "
               "are put in order by name, with numbers counted as numbers ('part 2' comes before 'part 10'); "
               "--sort name gives plain alphabetical order.")
    parser.add_argument("inputs", nargs="*", metavar="FILE_OR_FOLDER",
                        help="the files to merge, in order (all EPUBs or all PDFs); 'file.pdf:1-3,7' selects pages "
                             "of a PDF; a folder stands for all the .epub or .pdf files in it (with nothing named, "
                             "the current folder is used)")
    parser.add_argument("--type", dest="kind", choices=("auto", "epub", "pdf"), default="auto",
                        help="what to merge: auto (default) reads it from the files; epub or pdf is needed only "
                             "when a folder holds both kinds")
    add_folder_options(parser)
    parser.add_argument("-o", "--output", metavar="FILE",
                        help="output file (default: merged.epub or merged.pdf); with --each-folder, the folder the "
                             "results go to")
    parser.add_argument("-t", "--title",
                        help="title of the merged file (default: the name all the titles start with, such as "
                             "'Saga' for 'Saga 1' ... 'Saga 100'; else the folder's name)")
    parser.add_argument("-a", "--author", help="author of the merged file (default: the authors of the inputs)")
    parser.add_argument("-d", "--description",
                        help="EPUB only: description of the merged book (default: the descriptions of the inputs)")
    parser.add_argument("--cover", type=cover_choice_argument, default=1, metavar="N|all",
                        help="use the cover of the N-th book (default: 1), or 'all': every cover side by side "
                             "in one picture that becomes the first page (needs Pillow; for PDF the first page "
                             "of each input is used)")
    parser.add_argument("--cover-columns", type=int, default=0, metavar="N",
                        help="with --cover all: covers per row (default: automatic; a large number = one row)")
    parser.add_argument("--cover-format", choices=("png", "jpg"), default="png",
                        help="EPUB only: what WebP/AVIF covers are converted to (default: png)")
    parser.add_argument("--jpg-quality", type=int, default=90, metavar="1-95",
                        help="quality when making the combined cover JPEG (default: 90)")
    parser.add_argument("-p", "--password", action="append", metavar="PASSWORD",
                        help="PDF only: password for encrypted input files; repeat it to try several in order")
    parser.add_argument("--password-env", metavar="VAR",
                        help="PDF only: read a password from this environment variable")
    parser.add_argument("--password-file", metavar="FILE",
                        help="PDF only: text file with one password per line (passwords you already know)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--no-bookmarks", action="store_true", help="PDF only: leave bookmarks out completely")
    group.add_argument("--flat", "--flat-toc", "--no-nesting", "--keep-bookmarks-only", dest="flat_toc",
                       action="store_true",
                       help="no nesting: list all chapters on one level instead of one entry per file, so a single "
                            "extra chapter file sits among the others (EPUB: also leaves out the generated cover "
                            "and description pages)")
    parser.add_argument("--force", action="store_true", help="overwrite the output file without asking")
    add_config_options(parser)
    return parser


def detect_merge_kind(args, ignore=None):
    """'epub' or 'pdf', read from the files (or the folders) that `args` names. Raises ValueError when it
    cannot be told: nothing to merge, or both kinds present."""
    seen = {}                                   # kind -> one example file

    def look_at(path):
        extension = os.path.splitext(path)[1].lower()
        kind = MERGE_KINDS.get(extension)
        if kind is None and os.path.isfile(path):
            try:
                kind = {"pdf": "pdf", "zip": "epub"}.get(validate_sniff(path))
            except OSError:
                kind = None
        if kind:
            seen.setdefault(kind, path)

    def look_in(folder):
        for extension, kind in MERGE_KINDS.items():
            found = files_in_folder(folder, extension, ignore=ignore)
            if found:
                seen.setdefault(kind, found[0])

    arguments = args.inputs or ["."]
    if args.each_folder:
        root = arguments[0]
        if os.path.isdir(root):
            for name in sorted(os.listdir(root)):
                folder = os.path.join(root, name)
                if not name.startswith(".") and os.path.isdir(folder):
                    look_in(folder)
    else:
        for argument in arguments:
            path = split_selection(argument)[0]
            if os.path.isdir(path):
                look_in(path)
            elif not os.path.exists(path) and any(c in path for c in "*?["):
                for match in glob.glob(path):
                    look_at(match)
            else:
                look_at(path)
    if len(seen) == 2:
        raise ValueError(f"these are both EPUB and PDF files ({seen['epub']} and {seen['pdf']}), and the two kinds "
                         f"cannot be merged into one file. Merge them separately: name only one kind, or add "
                         f"--type epub or --type pdf")
    if not seen:
        raise ValueError("no .epub or .pdf files to merge were found. Name the files, or give the folder they are "
                         "in (with nothing named, the current folder is used)")
    return next(iter(seen))


def merge_main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")      # odd characters in titles must never crash the script

    argv = sys.argv[1:] if argv is None else list(argv)
    parser = build_merge_parser()
    args = parse_with_settings(parser, "merge", argv)
    kind = args.kind
    if kind == "auto":
        try:
            kind = detect_merge_kind(args, Ignorer.from_args(args))
        except ValueError as exc:
            parser.error(str(exc))
    typed = options_given(parser, argv)
    wrong = MERGE_PDF_ONLY if kind == "epub" else MERGE_EPUB_ONLY
    for dest, flag in wrong.items():
        if dest in typed:
            parser.error(f"{flag} only works when merging {'PDF' if kind == 'epub' else 'EPUB'} files, "
                         f"and these are {kind.upper()} files")
    if kind == "pdf" and args.cover not in (1, "all"):
        parser.error("--cover N only works when merging EPUB files, and these are PDF files (--cover all works for both)")
    if not 1 <= getattr(args, "jpg_quality", 90) <= 95:
        parser.error("--jpg-quality must be between 1 and 95")
    if kind == "epub":
        run, extension = merge_epubs_run, ".epub"
    else:
        args.keep_bookmarks_only = args.flat_toc        # the one --flat option, as the PDF code names it
        run, extension = merge_pdfs_run, ".pdf"
    if args.each_folder:
        return merge_each_folder(args, parser, extension, run)
    return run(args, parser)


# ---------------------------------------------------------------------------
# Running other programs (convert, pdf2epub, fast-epub, install)
# ---------------------------------------------------------------------------

HEARTBEAT_SECONDS = 60          # how often a long conversion says it is still working


def install_hint(tool):
    """How to get a missing program on this system."""
    termux = "com.termux" in os.environ.get("PREFIX", "")
    if tool == "calibre":
        if termux:
            return "Calibre does not run in plain Termux; use Debian (pkg install proot-distro)"
        return "run: python booktools.py install"
    if termux:
        package = {"pdftotext": "poppler", "gs": "ghostscript", "qpdf": "qpdf", "ffmpeg": "ffmpeg",
                   "tesseract": "tesseract"}.get(tool)
        if package:
            return f"run: pkg install {package}"
    if shutil.which("apt-get") and not termux:
        return "run: python booktools.py install fixers"
    return f"install {tool} with your system's package manager"


def program_output(command):
    """(worked, what it printed) of a quick question to a program, such as --version."""
    with tempfile.TemporaryDirectory() as temp:
        log = os.path.join(temp, "out.log")
        try:
            reason = run_tool(command, log, 120)
        except OSError as exc:
            return False, str(exc)
        with open(log, encoding="utf-8", errors="replace") as handle:
            return reason is None, handle.read().strip()


def calibre_problem(tool):
    """None when Calibre is there and starts, otherwise what is wrong."""
    if not tool:
        return f"Calibre (ebook-convert) was not found - {install_hint('calibre')}"
    worked, output = program_output([tool, "--version"])
    if worked:
        return None
    last = output.splitlines()[-1] if output else "no message"
    return (f"Calibre was found at {tool} but does not start ({last}). "
            f"Reinstall it - {install_hint('calibre')}")


def ocr_languages():
    """The languages Tesseract has, or None when they cannot be listed."""
    worked, output = program_output(["tesseract", "--list-langs"])
    if not worked:
        return None
    return {line.strip() for line in output.splitlines() if line.strip() and " " not in line.strip()}


def ocr_problems(languages):
    """What stops OCR in these languages ('eng' or 'hin+eng'); an empty list when nothing does."""
    problems = [f"{name} was not found - {install_hint(name)}"
                for name in ("ocrmypdf", "tesseract", "pdftotext") if not shutil.which(name)]
    if shutil.which("tesseract"):
        have = ocr_languages()
        if have is None:
            problems.append("tesseract was found but does not start")
        else:
            for code in languages.split("+"):
                if code not in have:
                    problems.append(f"OCR language '{code}' is not installed (you have: {', '.join(sorted(have))}). "
                                    f"On Debian: apt-get install tesseract-ocr-{code.replace('_', '-')}")
    return problems


def package_state(module, package):
    """'ok', or what is wrong: really imports it, so a damaged install is not reported as fine."""
    try:
        importlib.import_module(module)
        return "ok"
    except ModuleNotFoundError as exc:
        if exc.name == module.split(".")[0]:
            return f"missing - run: {pip_command(package)}"
        reason = str(exc)
    except Exception as exc:        # a broken compiled part can raise almost anything
        reason = str(exc) or type(exc).__name__
    return f"broken ({reason.splitlines()[0]}) - reinstall it: {pip_command(package)}"


def check_tools():
    """'install check': what is here and what is missing."""
    rows, missing = [], 0
    tool = find_ebook_convert()
    problem = calibre_problem(tool)
    rows.append(("Calibre", problem or f"ok ({tool})", "convert, pdf2epub"))
    missing += bool(problem)
    for label, names, used in (("pdftotext", ("pdftotext",), "fast-epub (PDF), convert --ocr"),
                               ("Ghostscript", ("gs", "gswin64c"), "convert --fix"),
                               ("qpdf", ("qpdf",), "convert --fix, validate"),
                               ("ffmpeg", ("ffmpeg",), "strip-exif (videos)"),
                               ("OCRmyPDF", ("ocrmypdf",), "convert --ocr"),
                               ("Tesseract", ("tesseract",), "convert --ocr")):
        found = next((shutil.which(n) for n in names if shutil.which(n)), None)
        rows.append((label, f"ok ({found})" if found else f"missing - {install_hint(names[0])}", used))
        missing += not found
    if shutil.which("tesseract"):
        rows.append(("OCR languages", ", ".join(sorted(ocr_languages() or [])) or "could not list", "convert --ocr"))
    for module, package, used in (("pypdf", "pypdf", "merge, metadata, pdf2epub --pages"),
                                  ("cryptography", "cryptography", "pypdf, for AES-protected PDFs"),
                                  ("pikepdf", "pikepdf", "unlock-pdfs, compress"),
                                  ("PIL.Image", "Pillow", "pictures: merge, compress")):
        state = package_state(module, package)
        rows.append((package, state, used))
        missing += state != "ok"
    for label, state, used in rows:
        print(f"{label:<14} {state}\n{'':<14} used by: {used}")
    print(f"\n{missing} missing or broken." if missing else "\nEverything is there.")
    return 1 if missing else 0


def is_root():
    return hasattr(os, "geteuid") and os.geteuid() == 0


def official_calibre_places():
    """Where Calibre's own installers put ebook-convert."""
    if sys.platform.startswith("linux"):
        return [Path.home() / "calibre-bin" / "calibre" / "ebook-convert", Path("/opt/calibre/ebook-convert")]
    if sys.platform == "darwin":
        return [Path("/Applications/calibre.app/Contents/MacOS/ebook-convert")]
    if sys.platform == "win32":
        return [Path(r"C:\Program Files\Calibre2\ebook-convert.exe")]
    return []


def find_ebook_convert():
    """Calibre's converter. BOOKTOOLS_EBOOK_CONVERT names one yourself; else the official (newer) install,
    else the one on the PATH."""
    chosen = os.environ.get("BOOKTOOLS_EBOOK_CONVERT")
    if chosen:
        return chosen if os.path.isfile(chosen) else None
    for path in official_calibre_places():
        if path.is_file() and os.access(str(path), os.X_OK):
            return str(path)
    return shutil.which("ebook-convert")


def stop_process(process):
    """Stop a program and any helpers it started."""
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except OSError:
        pass
    process.wait()


def run_tool(command, run_log, timeout=None, ok=(0,)):
    """Run one program with its messages saved in `run_log`. None on success, otherwise the reason."""
    env = os.environ.copy()
    if sys.platform.startswith("linux") and not (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
        env["QT_QPA_PLATFORM"] = "offscreen"        # a server or phone without a screen
    if is_root():
        env["QTWEBENGINE_CHROMIUM_FLAGS"] = "--no-sandbox"      # Calibre's web engine refuses root otherwise
    with open(run_log, "wb") as log:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                   env=env, start_new_session=(os.name == "posix"))
        start = time.monotonic()
        try:
            while True:
                pause = HEARTBEAT_SECONDS
                if timeout is not None:
                    pause = max(0, min(pause, timeout - (time.monotonic() - start)))
                try:
                    code = process.wait(timeout=pause)
                    break
                except subprocess.TimeoutExpired:
                    spent = time.monotonic() - start
                    if timeout is not None and spent >= timeout:
                        stop_process(process)
                        return "timed out (raise or remove --timeout)"
                    print(f"  Still working: {int(spent // 60)} min", flush=True)
        except BaseException:
            stop_process(process)
            raise
    if code not in ok:
        return f"{Path(command[0]).name} exited with code {code}"
    return None


# ---------------------------------------------------------------------------
# convert (any format to any other, with repair and OCR) and install
# ---------------------------------------------------------------------------

CONVERT_HELP = """Convert books between PDF, EPUB, TXT, HTML, MOBI, AZW3, DOCX and FB2 with Calibre.

One file is converted and saved next to the original (book.pdf -> book.epub). Nothing is done in bulk unless
you add --batch; then the results go into a separate folder (converted-FROM-to-TO, or -o) and books already
converted are skipped. Your input books are never changed. HTML results are a folder with index.html.

examples:
  python booktools.py convert book.pdf -t epub
  python booktools.py convert pdf-to-epub book.pdf
  python booktools.py convert my_folder --batch -r -t txt --from pdf,epub
  python booktools.py convert "a.pdf" "b.txt" --batch -t mobi
  python booktools.py convert book.pdf -t pdf --fix                 (repair a damaged PDF)
  python booktools.py convert scan.pdf -t epub --ocr --ocr-lang eng (a scanned PDF)
  python booktools.py convert notes.txt -t epub -- --authors "Jane Doe"   (options after -- go to Calibre)

Repair and OCR tools: python booktools.py install fixers
"""

INSTALL_HELP = """Install or update the programs that convert, pdf2epub and fast-epub use.

  calibre   Calibre from your system's package manager (the default)
  latest    the newest Calibre from calibre-ebook.com (64-bit Linux)
  fixers    Ghostscript, qpdf, OCRmyPDF, Tesseract and pdftotext (Debian, Ubuntu)
  check     install nothing; list what is found, missing or broken

sudo is used only if you are not root and it exists; without it the commands to run are shown.

examples:
  python booktools.py install check
  python booktools.py install
  python booktools.py install latest
  python booktools.py install fixers
"""


# format name -> file endings it covers as input
CONVERT_FORMATS = {
    "pdf": [".pdf"],
    "epub": [".epub"],
    "txt": [".txt"],
    "html": [".html", ".htm", ".xhtml"],
    "mobi": [".mobi"],
    "azw3": [".azw3"],
    "docx": [".docx"],
    "fb2": [".fb2"],
}
CONVERT_ZIP_BASED = {".epub", ".docx", ".htmlz"}
CONVERT_LOG_NAME = "errors.log"
CONVERT_LOG_LIMIT = 5 * 1024 * 1024  # a bigger log is set aside, not deleted
CONVERT_MARKER = ".convert-output"  # marks folders that this script created
CONVERT_TEMP_PREFIX = ".convert."
CALIBRE_INSTALLER_URL = "https://download.calibre-ebook.com/linux-installer.sh"


def convert_format_list(text):
    names = [n.strip().lower().lstrip(".") for n in text.split(",") if n.strip()]
    bad = [n for n in names if n not in CONVERT_FORMATS]
    if bad or not names:
        raise argparse.ArgumentTypeError(
            f"unknown format; choose from {', '.join(CONVERT_FORMATS)}")
    return names


def convert_find_books(args, out_folder, ignore=None):
    """Return (file, subfolder to mirror in the output) pairs."""
    endings = {e for name in args.sources for e in CONVERT_FORMATS[name]}
    books = {}
    for item in args.inputs:
        path = Path(item).resolve()
        if path.is_file():
            if path.suffix.lower() in endings:
                books.setdefault(path, Path())
            else:
                print(f"Ignored (not a chosen format): {path.name}")
            continue
        if not path.is_dir():
            raise OSError(f"not found: {item}")
        for root, folders, files in os.walk(path):
            root = Path(root)
            # Never pick up hidden folders or earlier results
            folders[:] = sorted(
                d for d in folders
                if args.recursive and not d.startswith(".")
                and root / d != out_folder and not (root / d / CONVERT_MARKER).exists())
            for name in sorted(files):
                book = root / name
                if (book.suffix.lower() in endings and not name.startswith(".")
                        and name != CONVERT_LOG_NAME and book.is_file()
                        and not (ignore and ignore.matches(book, path))):
                    books.setdefault(book, root.relative_to(path))
    return sorted(books.items())


def convert_plan(books, out_folder, out_type):
    """Give every book its own output name."""
    def key(sub, name):
        return str(sub / name).lower()

    stems = Counter(key(sub, book.stem) for book, sub in books)
    used, plan = set(), []
    for book, sub in books:
        stem = book.stem
        if stems[key(sub, stem)] > 1:
            stem += f" ({book.suffix[1:].lower()})"
        name, number = stem, 2
        while key(sub, name) in used:
            name, number = f"{stem} {number}", number + 1
        used.add(key(sub, name))
        # HTML needs a folder, because it comes with styles and pictures
        ending = "" if out_type == "html" else "." + out_type
        plan.append((book, out_folder / sub / (name + ending)))
    return plan


def convert_is_complete(path):
    """Basic check that a result is not empty or cut off."""
    try:
        if path.is_dir():
            return convert_is_complete(path / "index.html")
        if path.suffix.lower() in CONVERT_ZIP_BASED:
            return zipfile.is_zipfile(path)
        if path.suffix.lower() == ".pdf":
            with open(path, "rb") as book:
                start = book.read(5)
                book.seek(max(0, path.stat().st_size - 2048))
                return start == b"%PDF-" and b"%%EOF" in book.read()
        return path.stat().st_size > 0
    except OSError:
        return False


def convert_fix_text(source, fixed):
    """Save a text file as clean UTF-8."""
    data = source.read_bytes()
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            # A guess: the usual encoding of old Windows text files
            print("  Not UTF-8; reading it as Windows-1252. Check the result.")
            text = data.decode("cp1252", errors="replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\0", "")
    fixed.write_bytes(text.encode("utf-8"))


def convert_repair_pdf(source, fixed, run_log, timeout):
    """Rewrite a PDF with Ghostscript, or with qpdf if that fails."""
    reason = "no repair tool found"
    gs = shutil.which("gs") or shutil.which("gswin64c")
    qpdf = shutil.which("qpdf")
    attempts = []
    if gs:
        # Ghostscript treats % in an output name as special, so double it
        attempts.append(([gs, "-dSAFER", "-dBATCH", "-dNOPAUSE",
                          "-sDEVICE=pdfwrite", "-dAutoRotatePages=/None",
                          "-o", str(fixed).replace("%", "%%"), str(source)], (0,)))
    if qpdf:  # code 3 means "worked, with warnings"
        attempts.append(([qpdf, str(source), str(fixed)], (0, 3)))
    for command, ok in attempts:
        if fixed.exists():
            fixed.unlink()
        reason = run_tool(command, run_log, timeout, ok)
        if reason is None and convert_is_complete(fixed):
            return None
        reason = reason or "repaired file is damaged"
    return reason


def convert_extract_text(pdf, text_file, run_log, timeout):
    """Save a PDF's text layer. Return a failure reason, or None."""
    return run_tool(["pdftotext", "-enc", "UTF-8", str(pdf), str(text_file)],
                    run_log, timeout)


def convert_is_scan(text_file):
    """True if the pages hold hardly any text, so they are probably pictures."""
    text = text_file.read_text(encoding="utf-8", errors="replace")
    pages = max(1, text.count("\f"))
    return len("".join(text.split())) < 50 * pages


def convert_prepare(book, work, timeout, args):
    """Make a fixed copy if asked. Return (file to use, failure reason)."""
    kind = book.suffix.lower()
    folder = work / "fixed"
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir()
    fixed = folder / book.name  # same name, so the book title is unchanged
    current = book

    if args.fix and kind == ".txt":
        convert_fix_text(book, fixed)
        return fixed, None
    if kind != ".pdf":
        return book, None

    if args.fix:
        print("  Repairing PDF...", flush=True)
        reason = convert_repair_pdf(book, fixed, work / "run.log", timeout)
        if reason is None:
            current = fixed
        elif args.to == "pdf" and not args.ocr:
            return None, reason
        else:
            print("  Repair failed; using the original.")

    if args.ocr:
        scanned = False
        if args.to != "pdf":
            before = folder / "before.txt"
            reason = convert_extract_text(current, before, work / "run.log", timeout)
            if reason:
                return None, reason
            scanned = convert_is_scan(before)
        print("  Running OCR (this can be slow)...", flush=True)
        result = folder / "ocr" / book.name
        result.parent.mkdir()
        reason = run_tool(
            ["ocrmypdf", "--skip-text", "--output-type", "pdf",
             "-l", args.ocr_lang, str(current), str(result)],
            work / "run.log", timeout)
        if reason or not convert_is_complete(result):
            return None, reason or "OCR result is damaged"
        current = result
        if scanned:
            # Calibre misses the hidden OCR text, so hand it plain text
            text_file = folder / (book.stem + ".txt")
            reason = convert_extract_text(result, text_file, work / "run.log", timeout)
            if reason:
                return None, reason
            text = text_file.read_text(encoding="utf-8", errors="replace")
            if not text.strip():
                return None, "OCR found no text"
            text_file.write_text(text.replace("\f", "\n\n"), encoding="utf-8")
            current = text_file
    return current, None


def convert_tool_problems(args, books):
    """What stops these books from being converted, found before any work starts."""
    endings = {book.suffix.lower() for book, _ in books}
    problems = []
    if ".pdf" in endings:
        if args.fix and not any(map(shutil.which, ("gs", "gswin64c", "qpdf"))):
            problems.append(f"ghostscript or qpdf was not found - {install_hint('ghostscript')}")
        if args.ocr:
            problems += ocr_problems(args.ocr_lang)
    # Repairing a PDF or TXT without changing its format does not use Calibre
    repair_only = ((args.fix or args.ocr) and not args.extra and args.to in ("pdf", "txt")
                   and endings == {"." + args.to})
    if not repair_only:
        problem = calibre_problem(find_ebook_convert())
        if problem:
            problems.append(problem)
    return problems


def convert_shorten(text, limit):
    """Merge repeated lines, then keep the last 'limit' lines (0 = all)."""
    lines = []
    for line, group in groupby(text.splitlines()):
        count = sum(1 for _ in group)
        lines.append(f"{line}  (x{count})" if count > 1 else line)
    return "\n".join(lines[-limit:] if limit else lines)


def convert_reason(reason, details):
    """Put what is wrong with the book, in plain words, beside a tool's own long error."""
    if is_epub3_bug(details):
        return EPUB3_CALIBRE_BUG
    for signs, meaning in (
            (("Incorrect password",), "the PDF needs a password; make an unlocked copy with unlock-pdfs first"),
            (("DRMError",), "the book is DRM protected, so it cannot be converted"),
            (("is not a valid EPUB", "Not a ZIP file", "BadZipFile"), "this is not a working EPUB file (damaged?)"),
            (("Couldn't read xref table", "May not be a PDF file"), "the PDF looks damaged; try again with --fix")):
        if any(sign in details for sign in signs):
            return f"{meaning} ({reason})"
    return reason


class ConvertLog:
    """Adds to a log file. Earlier entries are never erased."""

    def __init__(self, path, level, new):
        self.path, self.level, self.new = path, level, new
        self.started = False
        self.written = False

    def set_aside(self):
        """Rename the current log, keeping it under a dated name."""
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        old = self.path.with_name(f"{self.path.stem}-{stamp}.log")
        number = 2
        while old.exists():
            old = self.path.with_name(f"{self.path.stem}-{stamp}-{number}.log")
            number += 1
        os.replace(self.path, old)

    def write(self, text, error=True):
        if self.level == "off" or (self.level == "errors" and not error):
            return
        try:
            if not self.started:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.is_file() and (
                        self.new or self.path.stat().st_size > CONVERT_LOG_LIMIT):
                    self.set_aside()
            with open(self.path, "a", encoding="utf-8",
                      errors="backslashreplace") as log:
                if not self.started:
                    when = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                    log.write(f"\n##### Run {when}: "
                              f"{' '.join(sys.argv[1:]) or '(menu)'}\n")
                log.write(text.rstrip() + "\n")
            self.started = self.written = True
        except OSError as problem:
            print(f"  Could not write the log: {problem}")


def convert_one(tool, source, target, out_type, work, timeout, extra, heuristics):
    """Convert one book. Return None on success, otherwise (reason, details)."""
    ending = "htmlz" if out_type == "html" else out_type
    output = work / f"out.{ending}"
    run_log = work / "run.log"
    # Heuristics help rebuild paragraphs from PDF and plain text
    if heuristics and source.suffix.lower() in (".pdf", ".txt"):
        attempts = [["--enable-heuristics"], []]
    else:
        attempts = [[]]
    reason = None
    for attempt, options in enumerate(attempts, 1):
        if output.exists():
            output.unlink()
        reason = run_tool(
            [tool, str(source), str(output), *options, *extra], run_log, timeout)
        if reason is None and not convert_is_complete(output):
            reason = "output is missing or damaged"
        if reason is None:
            break
        if reason.startswith("timed out"):
            break
        if attempt < len(attempts):
            print("  Retrying without heuristics...", flush=True)
    if reason:
        return reason, run_log.read_text(errors="replace")

    target.parent.mkdir(parents=True, exist_ok=True)
    if out_type != "html":
        os.replace(output, target)  # appears only when complete
        return None
    with tempfile.TemporaryDirectory(dir=work) as staging:
        unpacked = Path(staging) / "new"
        with zipfile.ZipFile(output) as archive:
            archive.extractall(unpacked)
        if not convert_is_complete(unpacked):
            return "HTML result has no index.html", ""
        if target.exists():  # only with -f; the old copy is removed afterwards
            os.replace(target, Path(staging) / "old")
        os.replace(unpacked, target)
    return None


def install_root_prefix():
    """What to put before a command that needs root.

    Returns [] if already root, ["sudo"] if sudo works, or None if neither.
    """
    if is_root():
        return []
    if not shutil.which("sudo"):
        return None
    print("Checking sudo (it may ask for your password)...", flush=True)
    if subprocess.run(["sudo", "-v"]).returncode != 0:
        print("sudo did not give permission.")
        return None
    return ["sudo"]


def install_calibre_latest():
    """Download Calibre's official Linux installer and run it."""
    termux = "com.termux" in os.environ.get("PREFIX", "")
    if sys.platform == "win32":
        print("Download the newest installer: https://calibre-ebook.com/dist/win64")
        return 1
    if sys.platform == "darwin":
        print("Download the newest version: https://calibre-ebook.com/dist/osx")
        return 1
    if termux:
        print("This doesn't work in plain Termux. Run it inside Debian (proot-distro).")
        return 1
    if (platform.machine().lower() not in ("x86_64", "amd64", "aarch64", "arm64")
            or sys.maxsize <= 2**32):
        print("The official build needs a 64-bit Intel or ARM system. "
              "Use: python booktools.py install calibre")
        return 1

    # An existing private copy is updated in place, which needs no root
    private = official_calibre_places()[0].is_file() and not is_root()
    prefix = None if private else install_root_prefix()

    # Programs and libraries the installer and Calibre need (Debian/Ubuntu)
    if shutil.which("apt-get"):
        needed = ["ca-certificates", "wget", "xz-utils", "xdg-utils", "libegl1",
                  "libopengl0", "libxcb-cursor0", "libxkbcommon0", "libnss3"]
        commands = [["apt-get", "update"], ["apt-get", "install", "-y", *needed]]
        if prefix is not None:
            for command in commands:
                if subprocess.run(prefix + command).returncode != 0:
                    print("Could not install the required packages.")
                    return 1
        else:
            print("System packages were not checked. If this fails, "
                  "run these as root:")
            for command in commands:
                print("  " + " ".join(command))

    # With root or sudo: /opt/calibre. Without: a private copy in your home.
    options = [] if prefix is not None else [
        f"install_dir={Path.home() / 'calibre-bin'}", "isolated=y"]

    with tempfile.TemporaryDirectory() as temp:
        script = Path(temp) / "linux-installer.sh"
        print(f"Downloading {CALIBRE_INSTALLER_URL}", flush=True)
        try:
            with urllib.request.urlopen(CALIBRE_INSTALLER_URL, timeout=60) as response:
                data = response.read()
        except OSError as error:
            print(f"Download failed: {error}")
            return 1
        if not data.startswith(b"#!"):
            print("The download is not a shell script, so it was not run.")
            return 1
        script.write_bytes(data)
        if subprocess.run((prefix or []) + ["sh", str(script), *options]).returncode != 0:
            print("The Calibre installer failed. See its messages above.")
            return 1

    tool = find_ebook_convert()
    if not tool or subprocess.run([tool, "--version"]).returncode != 0:
        print("Calibre did not start. A system library may be missing; "
              "see the message above.")
        return 1
    print(f"Ready: {tool}")
    return 0


def install_commands():
    """Return (commands, needs_root) for this system, or (None, False)."""
    if sys.platform == "win32":
        if shutil.which("winget"):
            have = subprocess.run(["winget", "list", "--id", "calibre.calibre", "-e"],
                                  stdout=subprocess.DEVNULL).returncode == 0
            action = "upgrade" if have else "install"
            return [["winget", action, "--id", "calibre.calibre", "-e"]], False
    elif sys.platform == "darwin":
        if shutil.which("brew"):
            have = subprocess.run(["brew", "list", "--cask", "calibre"],
                                  stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL).returncode == 0
            action = "upgrade" if have else "install"
            return [["brew", action, "--cask", "calibre"]], False
    elif "com.termux" in os.environ.get("PREFIX", ""):
        return None, False  # plain Termux has its own apt, without Calibre
    else:
        # apt-get and the others install, or update if already installed
        choices = [
            ("apt-get", [["apt-get", "update"],
                         ["apt-get", "install", "-y", "calibre"]]),
            ("dnf", [["dnf", "install", "-y", "calibre"],
                     ["dnf", "upgrade", "-y", "calibre"]]),
            # Arch does not support updating one package on its own
            ("pacman", [["pacman", "-Syu", "--needed", "calibre"]]),
            ("zypper", [["zypper", "install", "calibre"]]),
        ]
        for manager, commands in choices:
            if shutil.which(manager):
                return commands, True
    return None, False


def install_fixers():
    """Install Ghostscript, qpdf and OCRmyPDF."""
    packages = ["ghostscript", "qpdf", "ocrmypdf", "tesseract-ocr",
                "poppler-utils"]
    commands = [["apt-get", "update"], ["apt-get", "install", "-y", *packages]]
    if in_termux():
        print("In Termux run:  pkg install ghostscript qpdf poppler tesseract\n"
              "OCRmyPDF (for convert --ocr) is easier inside Debian (proot-distro).")
        return 1
    if not shutil.which("apt-get"):
        print("Automatic install needs Debian or Ubuntu. Install these yourself: "
              "ghostscript, qpdf, ocrmypdf (with Tesseract).")
        return 1
    prefix = install_root_prefix()
    if prefix is None:
        print("Installing needs root. Log in as root, then run:")
        for command in commands:
            print("  " + " ".join(command))
        return 1
    if prefix:
        prefix = prefix + ["env", "DEBIAN_FRONTEND=noninteractive"]
    env = os.environ.copy()
    env["DEBIAN_FRONTEND"] = "noninteractive"
    for command in commands:
        if subprocess.run(prefix + command, env=env).returncode != 0:
            print("Could not install the repair tools.")
            return 1
    print("Repair tools are ready.")
    return 0


def install_calibre_package():
    """Install or update Calibre with the system's package manager."""
    found = find_ebook_convert()
    if found and (Path(found) in official_calibre_places()
                  or str(Path(found).resolve()).startswith("/opt/calibre")):
        print("Calibre came from the official installer. "
              "Update it with: python booktools.py install latest")
        return 1

    commands, needs_root = install_commands()
    if not commands:
        if "com.termux" in os.environ.get("PREFIX", ""):
            print("Termux has no Calibre package. Run this inside Debian:\n"
                  "  pkg install proot-distro\n"
                  "  proot-distro install debian\n"
                  "  proot-distro login debian\n"
                  "  apt update && apt install python3 calibre")
        else:
            print("No supported installer found. "
                  "Get Calibre from https://calibre-ebook.com/download")
        return 1

    prefix = install_root_prefix() if needs_root else []
    if prefix is None:
        print("Installing needs root. Log in as root, then run:")
        for command in commands:
            print("  " + " ".join(command))
        return 1

    env = os.environ.copy()
    env["DEBIAN_FRONTEND"] = "noninteractive"  # no setup questions
    if prefix:  # sudo drops environment settings, so pass it through env
        prefix = prefix + ["env", "DEBIAN_FRONTEND=noninteractive"]
    for command in commands:
        print("Running: " + " ".join(prefix + command), flush=True)
        code = subprocess.run(prefix + command, env=env).returncode
        if code != 0:
            print(f"Stopped: that command returned code {code}.")
            return 1

    tool = shutil.which("ebook-convert")
    if not tool:
        print("Finished, but ebook-convert is not on the PATH. "
              "Open a new terminal and try again.")
        return 1
    subprocess.run([tool, "--version"])
    return 0


BLANK_MAX_SIDE = 64     # pixels; a single-colour picture this small is a fragment of a PDF's artwork, not a picture


def _is_blank_picture(data):
    """Tiny and all one colour (or wholly see-through): the "dots" that open as a gray square."""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as picture:
            if max(picture.size) > BLANK_MAX_SIDE or getattr(picture, "n_frames", 1) > 1:
                return False
            rgba = picture.convert("RGBA")
    except Exception:
        return False
    if rgba.getextrema()[3][1] <= 8:
        return True
    return all(high - low <= 8 for low, high in rgba.getextrema())


def remove_blank_pictures(path):
    """Take the tiny single-colour pictures out of the EPUB at `path`. How many went; None without Pillow."""
    if importlib.util.find_spec("PIL") is None:
        return None
    with zipfile.ZipFile(path) as book:
        names = book.namelist()
        blank = {n for n in names if n.lower().endswith((".png", ".jpg", ".jpeg", ".gif"))
                 and book.getinfo(n).file_size < 100_000 and _is_blank_picture(book.read(n))}
        if not blank:
            return 0
        texts = {}
        for name in names:
            if name.lower().endswith((".html", ".xhtml", ".htm", ".opf", ".css", ".ncx", ".svg")):
                try:
                    texts[name] = book.read(name).decode("utf-8")
                except UnicodeDecodeError:
                    pass

    def target(holder, link):
        return posixpath.normpath(posixpath.join(posixpath.dirname(holder), unquote(link.split("#")[0])))

    # a picture named as the cover stays, however plain it is
    for name, text in texts.items():
        if name.lower().endswith(".opf"):
            cover = re.search(r'<meta\b[^>]*name="cover"[^>]*content="([^"]*)"', text) \
                or re.search(r'<meta\b[^>]*content="([^"]*)"[^>]*name="cover"', text)
            for item in re.findall(r"<item\b[^>]*>", text):
                href = re.search(r'\bhref="([^"]*)"', item)
                if href and ("cover-image" in item or (cover and f'id="{cover.group(1)}"' in item)):
                    blank.discard(target(name, href.group(1)))

    changed = {}
    for name, text in texts.items():
        if not name.lower().endswith((".html", ".xhtml", ".htm")):
            continue

        def drop(match, name=name):
            link = re.search(r'\bsrc\s*=\s*(["\'])(.*?)\1', match.group(0))
            return "\x00" if link and target(name, link.group(2)) in blank else match.group(0)

        new = re.sub(r"<img\b[^>]*?/?>(?:\s*</img>)?", drop, text)
        if "\x00" not in new:
            continue
        # a paragraph that held nothing else goes too; anchors in it stay, the contents page may point at them
        new = re.sub(r"<(p|div)\b(?![^>]*\bid=)[^>]*>((?:\s|\x00|<a\b[^>]*/>|<a\b[^>]*>\s*</a>)*)</\1>",
                     lambda m: m.group(2) if "\x00" in m.group(2) else m.group(0), new)
        changed[name] = new.replace("\x00", "")

    # only delete a file that nothing mentions any more
    left = dict(texts, **changed)
    gone = set()
    for picture in blank:
        base = posixpath.basename(picture)
        mentions = (base, quote(base))
        if not any(m in text for name, text in left.items() if not name.lower().endswith(".opf") for m in mentions):
            gone.add(picture)
    for name, text in left.items():
        if name.lower().endswith(".opf"):
            def unlist(match, name=name):
                href = re.search(r'\bhref="([^"]*)"', match.group(0))
                return "" if href and target(name, href.group(1)) in gone else match.group(0)
            changed[name] = re.sub(r"<item\b[^>]*?/>\s*", unlist, text)
    if not gone and all(changed[n] == texts[n] for n in changed):
        return 0

    fd, temp = tempfile.mkstemp(prefix=".blank-", suffix=".tmp", dir=os.path.dirname(os.path.abspath(path)))
    os.close(fd)
    try:
        with zipfile.ZipFile(path) as book, zipfile.ZipFile(temp, "w") as out:
            for info in book.infolist():            # same order and compression, so "mimetype" stays first
                if info.filename in gone:
                    continue
                data = changed[info.filename].encode("utf-8") if info.filename in changed else book.read(info)
                out.writestr(info, data)
        with contextlib.suppress(OSError):
            shutil.copymode(path, temp)
        os.replace(temp, path)
    finally:
        with contextlib.suppress(OSError):
            os.remove(temp)
    return len(gone)


def clean_converted_epub(path):
    """After a PDF conversion: remove blank pictures and say so. Never makes a good conversion fail."""
    try:
        count = remove_blank_pictures(path)
    except Exception as exc:
        warn(f"could not look for blank pictures ({type(exc).__name__}: {exc}); the book is as Calibre made it")
        return
    if count is None:
        warn(f"Pillow is not installed, so blank pictures (dots) were not removed ({pip_command('pillow')})")
    elif count:
        print(f"  Removed {count} tiny blank picture{'s' if count != 1 else ''} left over from the PDF")


PAGE_COVER_TYPES = ("epub", "azw3", "mobi", "fb2")


EPUB3_CALIBRE_BUG = ("this Calibre has a bug that stops it from making EPUB 3. Update it (python booktools.py install "
                     "latest), or leave out --epub-version 3")


def is_epub3_bug(log):
    """The crash of Calibre 7.6 as packaged by Ubuntu and Debian when it writes EPUB 3."""
    return "upgrade_to_epub3" in log and "expected str instance, bytes found" in log


def has_cover_option(options):
    """True when the user's own Calibre options already name a cover."""
    return any(option == "--cover" or option.startswith("--cover=") for option in options)


def pdf_page_cover(pdf, folder):
    """Page 1 of `pdf` as a JPEG in `folder`, to be the book's cover; None (with a warning) if that fails."""
    target = os.path.join(str(folder), "page-cover.jpg")
    pdftoppm = shutil.which("pdftoppm")
    if pdftoppm:
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            subprocess.run([pdftoppm, "-jpeg", "-f", "1", "-l", "1", "-singlefile", "-scale-to", "1600",
                            os.path.abspath(str(pdf)), target[:-4]], capture_output=True, timeout=120, check=True)
    elif importlib.util.find_spec("PIL") is not None:
        with contextlib.suppress(Exception):
            picture = _pdf_page_to_picture(str(pdf), 0)
            if picture is not None:
                picture.save(target, "JPEG", quality=90)
    if os.path.isfile(target) and os.path.getsize(target):
        return target
    warn("the first page could not be made into a cover, so Calibre makes its own "
         "(install poppler: pkg install poppler, or apt install poppler-utils)")
    return None


# "Chapter 1" (not 10, not 1.5), also written "Ch. 1", "Chapter One" or "Chapter I"
_ONE = r"(?:chapter|ch\.)\s*(?:0*1(?![\d]|[.,]\d)|one\b|i\b(?!['\u2019]))"
CHAPTER_ONE = re.compile(r"\b" + _ONE, re.I)
CHAPTER_TWO = re.compile(r"\s*(?:chapter|ch\.)\s*(?:0*2(?![\d]|[.,]\d)|two\b|ii\b)", re.I)
# the heading inside a block, with the tags and page anchors that open it
FIRST_CHAPTER = re.compile(r"((?:<a\b[^<>]*(?:/>|></a>)\s*|<(?:b|strong|i|em|span)\b[^<>]*>\s*)*)\b(" + _ONE + r")", re.I)
TEXT_BLOCK = re.compile(r"<(p|h[1-6]|div)\b([^<>]*)>((?:(?!<(?:p|h[1-6]|div|ul|ol|table)\b).)*?)</\1>", re.S)
# words after which "chapter 1" is part of a sentence, not a heading
IN_A_SENTENCE = re.compile(r"\b(?:a|an|the|in|of|to|at|on|for|from|with|see|and|or|since|until|after|before|this|that|"
                           r"read|reading|into|about)\s*$", re.I)


def _balanced(fragment):
    """True when every tag opened in this piece of a paragraph is also closed in it."""
    depth = []
    for closing, name, alone in re.findall(r"<(/?)([A-Za-z0-9:]+)\b[^<>]*?(/?)>", fragment):
        if alone or name.lower() in ("br", "img", "hr"):
            continue
        if not closing:
            depth.append(name)
        elif not depth or depth.pop() != name:
            return False
    return not depth


def _visible(fragment):
    return " ".join(html.unescape(re.sub(r"<[^<>]*>", "", re.sub(r"<br\b[^<>]*>", " ", fragment))).split())


def _open_tags(fragment):
    """The tags left open at the end of a piece of a block, outermost first, as (name, opening tag)."""
    opened = []
    for match in re.finditer(r"<(/?)([A-Za-z0-9:]+)\b[^<>]*?(/?)>", fragment):
        closing, name, alone = match.groups()
        if alone or name.lower() in ("br", "img", "hr"):
            continue
        if not closing:
            opened.append((name, match.group(0)))
        elif opened and opened[-1][0] == name:
            opened.pop()
    return opened


def _split_first_chapter(text):
    """(new text, heading, id of its block) with the Chapter 1 heading starting its own block, or None."""
    for block in TEXT_BLOCK.finditer(text):
        tag, attrs, inner = block.groups()
        found = FIRST_CHAPTER.search(inner)
        if not found or _is_list_line(_visible(inner)):
            continue
        before, rest = inner[:found.start()].rstrip(), inner[found.start():]
        lead, after_word = _visible(before), _visible(inner[found.end():])
        starts_ok = not lead or not IN_A_SENTENCE.search(lead)
        marked = bool(found.group(1).strip()) or tag.startswith("h")
        # a heading is followed by nothing, a separator or a capital letter: "Chapter 1 was long" is prose
        ends_ok = not after_word or after_word[0] in ":.-\u2013\u2014|" or after_word[0].isupper()
        if not (starts_ok and ends_ok and (marked or not lead or after_word[:1] in (":", "", "-", "\u2014", "\u2013"))):
            continue
        # the heading ends where its bold or other inner element ends, else with the block
        closers = re.search(r"</(?:b|strong|i|em|span)>(?:\s*</(?:b|strong|i|em|span)>)*", rest)
        cut = closers.end() if found.group(1).strip() and closers else len(rest)
        core, after = rest[:cut].strip(), rest[cut:].strip()
        outer = _open_tags(before)          # e.g. one <span> around the credits and the heading
        shut = "".join(f"</{name}>" for name, _tag in reversed(outer))
        reopen = "".join(opening for _name, opening in outer)
        before, core = before + shut, reopen + core
        if after:
            core, after = core + shut, reopen + after
        if not (_balanced(before) and _balanced(core) and _balanced(after)):
            continue
        heading = _visible(core)
        if not heading or len(heading) > 150:
            continue
        glued = bool(lead or _visible(after))
        own_id = re.search(r"""\sid\s*=\s*["']([^"']+)["']""", attrs)
        plain = re.sub(r"""\sid\s*=\s*["'][^"']*["']""", "", attrs)
        plain_title = re.sub(r"""\stitle\s*=\s*["'][^"']*["']""", "", plain)
        if not glued:                       # already on its own line; it may only be missing from the contents
            if own_id:
                return text, heading, own_id.group(1)
            anchor, new = "first-chapter", f'<{tag} id="first-chapter"{attrs}>{inner}</{tag}>'
        else:
            anchor = "first-chapter" if lead or not own_id else own_id.group(1)
            parts = [f"<p{plain_title}>{before}</p>"] if lead else []
            parts.append(f'<{tag} id="{anchor}"{plain_title}>{core}</{tag}>')
            if _visible(after):
                parts.append(f"<p{plain_title}>{after}</p>")
            new = "\n".join(parts)
        return text[:block.start()] + new + text[block.end():], heading, anchor
    return None


def _is_list_line(line):
    """Chapter names run together: three or more chapters with next to no text for each."""
    chapters = len(set(CHAPTER_NUMBER.findall(line)))
    return chapters >= 3 and len(line) < 150 * chapters


def _is_listing(text):
    """A contents page: it names three or more different chapters and holds no paragraphs of story."""
    if len(set(CHAPTER_NUMBER.findall(_visible(text)))) < 3 or len(_visible(text)) >= 5000:
        return False
    blocks = (_visible(b.group(3)) for b in TEXT_BLOCK.finditer(text))
    # a long line is story, unless it is a whole list run together
    return not any(len(block) > 400 and not _is_list_line(block) for block in blocks)


def describe_first_chapter(path):
    """What the book says about Chapter 1, to show when nothing was changed."""
    lines, mentions = [], 0
    with zipfile.ZipFile(path) as zf:
        names = sorted(zf.namelist())
        for name in names:
            if name.lower().endswith(".ncx"):
                labels = re.findall(r"<text>([^<]*)</text>", zf.read(name).decode("utf-8", "replace"))
                lines.append("contents begin: " + " | ".join(show_text(html.unescape(x), 50) for x in labels[:5]))
        for name in names:
            if not name.lower().endswith((".html", ".xhtml", ".htm")) or posixpath.basename(name) == "nav.xhtml":
                continue
            for block in TEXT_BLOCK.finditer(zf.read(name).decode("utf-8", "replace")):
                words = _visible(block.group(3))
                hit = CHAPTER_ONE.search(words)
                if hit and mentions < 4:
                    mentions += 1
                    lines.append(f"{name} <{block.group(1)}>: {show_text(words[max(0, hit.start() - 60):hit.end() + 60], 140)}")
    if not mentions:
        lines.append('there is no "Chapter 1" text in this book. Calibre 9 may have removed it as a page header: '
                     "convert the PDF again with  -- --pdf-header-skip 0")
    return lines


def _first_chapter_contents(text, is_ncx, href, heading):
    """The contents list with a clean "Chapter 1" entry: a messy one is renamed, a missing one is added."""
    label = r"(<text>)([^<]*)(</text>)" if is_ncx else r"(<a\b[^<>]*>)([^<]*)(</a>)"
    seen = []

    def rename(match):
        words = " ".join(html.unescape(match.group(2)).split())
        if not CHAPTER_ONE.search(words):
            return match.group(0)
        seen.append(words)
        return match.group(1) + html.escape(heading, quote=False) + match.group(3) if words != heading else match.group(0)

    new = re.sub(label, rename, text)
    if seen:
        return new
    entry = (r"<navPoint\b[^<>]*>\s*<navLabel>\s*<text>([^<]*)</text>" if is_ncx
             else r"<li\b[^<>]*>\s*<a\b[^<>]*>([^<]*)</a>")
    for match in re.finditer(entry, new):
        if CHAPTER_TWO.match(html.unescape(match.group(1))):
            words, link = html.escape(heading, quote=False), html.escape(href)
            added = (f'<navPoint id="first-chapter-entry" playOrder="0"><navLabel><text>{words}</text></navLabel>'
                     f'<content src="{link}"/></navPoint>\n' if is_ncx else f'<li><a href="{link}">{words}</a></li>\n')
            new = new[:match.start()] + added + new[match.start():]
            if is_ncx:
                numbers = iter(range(1, new.count("playOrder=") + 1))
                new = re.sub(r'playOrder="\d+"', lambda _m: f'playOrder="{next(numbers)}"', new)
            break
    return new


CHAPTER_NUMBER = re.compile(r"(?:chapter|ch\.)\s*(\d+)", re.I)


def _plain_listing(text):
    """The text of a printed contents page with every chapter on its own plain line."""
    def line(block):
        tag, attrs, inner = block.groups()
        if not CHAPTER_NUMBER.search(_visible(inner)) and not tag.startswith("h"):
            return block.group(0)
        cuts = [m.start() for m in CHAPTER_NUMBER.finditer(inner)][1:]
        parts = [inner[a:b].strip() for a, b in zip([0, *cuts], [*cuts, len(inner)])]
        if not all(_balanced(part) for part in parts):
            parts = [inner]
        first = f"<p{attrs}>{parts[0]}</p>"
        bare = re.sub(r"""\sid\s*=\s*["'][^"']*["']""", "", attrs)
        return "\n".join([first, *(f"<p{bare}>{part}</p>" for part in parts[1:])])

    return TEXT_BLOCK.sub(line, text)


def _without_entries(text, is_ncx, points_into):
    """The contents list with the entries for one page reduced to a single "Contents" entry."""
    entry = (r"<navPoint\b(?:(?!<navPoint\b|</navPoint>).)*?</navPoint>\s*" if is_ncx
             else r"<li\b[^<>]*>\s*<a\b[^<>]*>[^<]*</a>\s*</li>\s*")
    link = r"""<content\s+src=["']([^"']+)["']""" if is_ncx else r"""href=["']([^"']+)["']"""
    kept = []

    def one(match):
        target = re.search(link, match.group(0))
        if not target or not points_into(target.group(1)):
            return match.group(0)
        if kept:
            return ""
        kept.append(True)
        label = r"(<text>)[^<]*(</text>)" if is_ncx else r"(<a\b[^<>]*>)[^<]*(</a>)"
        return re.sub(label, r"\g<1>Contents\g<2>", match.group(0), count=1)

    new = re.sub(entry, one, text, flags=re.S)
    if is_ncx and new != text:
        order = iter(range(1, new.count("playOrder=") + 1))
        new = re.sub(r'playOrder="\d+"', lambda _m: f'playOrder="{next(order)}"', new)
    return new


def _chapter_headings(text):
    return {m.group(1) for b in TEXT_BLOCK.finditer(text) if b.group(1).startswith("h")
            for m in [CHAPTER_NUMBER.match(_visible(b.group(3)))] if m}


def _contents_pages(pages):
    """The files that together hold a printed contents page. `pages` is {name: text} in reading order.

    Calibre starts a new file at every heading, so one contents page can be spread over several short files.
    They are a run of files with only short lines, naming three or more chapters that get headings later on."""
    names = list(pages)
    runs, run, listed = [], [], set()
    for name in names:
        blocks = [_visible(b.group(3)) for b in TEXT_BLOCK.finditer(pages[name])]
        numbers = set(CHAPTER_NUMBER.findall(" ".join(blocks)))
        short = sum(map(len, blocks)) < 1500 and all(len(block) <= 150 for block in blocks)
        # A chapter number seen again means the list is over and the chapters themselves have begun.
        again = bool(_chapter_headings(pages[name]) & listed)
        if short and not again:
            run.append(name)
            listed |= numbers
        else:
            runs.append((run, listed))
            run, listed = [], set()
    runs.append((run, listed))
    for run, listed in runs:
        if len(listed) < 3:
            continue
        after = names[names.index(run[-1]) + 1:]
        if len(listed & set().union(*(_chapter_headings(pages[n]) for n in after), set())) < 2:
            continue
        with_numbers = [i for i, n in enumerate(run) if CHAPTER_NUMBER.search(_visible(pages[n]))]
        start = with_numbers[0]
        if start and any(b.group(1).startswith("h") for b in TEXT_BLOCK.finditer(pages[run[start - 1]])):
            start -= 1  # the page with the list's own heading, or its "Prologue" line
        return run[start:with_numbers[-1] + 1]
    return []


def _stray_line(pages, listing_pages):
    """The list's last line, when it starts the file that holds the following text: (name, block) or None."""
    names = list(pages)
    position = names.index(listing_pages[-1]) + 1
    if position >= len(names):
        return None
    name = names[position]
    first = next((b for b in TEXT_BLOCK.finditer(pages[name]) if _visible(b.group(3))), None)
    number = CHAPTER_NUMBER.match(_visible(first.group(3))) if first else None
    if not number or not first.group(1).startswith("h"):
        return None
    if any(number.group(1) in _chapter_headings(pages[n]) for n in names[position + 1:]):
        return name, first
    return None


def _reading_order_pages(zf):
    """{name: text} for the book's pages in reading order; empty when the package can't be read."""
    names = set(zf.namelist())
    try:
        opf_path, _raw, root = epub_package(zf)
        items = {e.get("id"): e.get("href") for e in root.iter() if local(e.tag) == "item" and e.get("href")}
        order = [posixpath.normpath(posixpath.join(posixpath.dirname(opf_path), unquote(items[e.get("idref")])))
                 for e in root.iter() if local(e.tag) == "itemref" and e.get("idref") in items]
    except (KeyError, ValueError, ET.ParseError, EditError):
        return {}
    return {n: zf.read(n).decode("utf-8", "surrogateescape") for n in order
            if n in names and posixpath.basename(n).lower() != "nav.xhtml"}


def fix_contents_page(path):
    """Calibre can take the lines of a printed contents page for real chapter headings. When the same chapters
    have headings later in the book, make the page plain text and take its false entries out of the contents.
    Changes `path`; returns True when something changed."""
    path, changes = os.fspath(path), {}
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        contents = [n for n in names if n.lower().endswith(".ncx") or posixpath.basename(n).lower() == "nav.xhtml"]
        pages = _reading_order_pages(zf)
        listing_pages = _contents_pages(pages)
        if not listing_pages:
            return False
        for name in listing_pages:
            new = _plain_listing(pages[name])
            if new != pages[name]:
                changes[name] = new.encode("utf-8", "surrogateescape")
        stray = _stray_line(pages, listing_pages)
        if stray:
            name, block = stray
            text = pages[name]
            changes[name] = (text[:block.start()] + _plain_listing(block.group(0))
                             + text[block.end():]).encode("utf-8", "surrogateescape")
            listing_pages = [*listing_pages, name]
        for listing in contents:
            old = zf.read(listing).decode("utf-8", "surrogateescape")

            def points_into(target, folder=posixpath.dirname(listing)):
                return posixpath.normpath(posixpath.join(folder, unquote(target.split("#")[0]))) in listing_pages

            fixed = _without_entries(old, listing.lower().endswith(".ncx"), points_into)
            if fixed != old:
                changes[listing] = fixed.encode("utf-8", "surrogateescape")
    if not changes:
        return False
    new_path = path + ".contents.part"
    try:
        rewrite_zip(path, new_path, changes)
        os.replace(new_path, path)
    finally:
        if os.path.exists(new_path):
            os.remove(new_path)
    return True


def fix_first_chapter(path):
    """Put a glued "Chapter 1" heading on its own line and give the contents list a clean entry for it.
    Changes `path` itself; returns the heading when something changed, else None."""
    path, changes = os.fspath(path), {}
    with zipfile.ZipFile(path) as zf:
        names = zf.namelist()
        contents = [n for n in names if n.lower().endswith(".ncx") or posixpath.basename(n).lower() == "nav.xhtml"]
        listed = set(_contents_pages(_reading_order_pages(zf)))
        for name in names:
            if not name.lower().endswith((".html", ".xhtml", ".htm")) or name in contents or name in listed:
                continue
            text = zf.read(name).decode("utf-8", "surrogateescape")
            found = None if _is_listing(text) else _split_first_chapter(text)
            if not found:
                continue
            new, heading, anchor = found
            if new != text:
                changes[name] = new.encode("utf-8", "surrogateescape")
            for listing in contents:
                old = zf.read(listing).decode("utf-8", "surrogateescape")
                href = posixpath.relpath(name, posixpath.dirname(listing) or ".") + "#" + anchor
                fixed = _first_chapter_contents(old, listing.lower().endswith(".ncx"), href, heading)
                if fixed != old:
                    changes[listing] = fixed.encode("utf-8", "surrogateescape")
            break
        else:
            return None
    if not changes:
        return None
    new_path = path + ".chapter.part"
    try:
        rewrite_zip(path, new_path, changes)
        os.replace(new_path, path)
    finally:
        if os.path.exists(new_path):
            os.remove(new_path)
    return heading


def warn_if_heading_removed(pdf, epub):
    """Say so when the PDF's first pages have "Chapter 1" and the EPUB has none (needs pdftotext)."""
    program = shutil.which("pdftotext")
    if not program:
        return
    with contextlib.suppress(OSError, subprocess.SubprocessError, *ZIP_READ_ERRORS):
        found = subprocess.run([program, "-l", "60", os.path.abspath(str(pdf)), "-"], capture_output=True, timeout=120)
        if not CHAPTER_ONE.search(found.stdout.decode("utf-8", "replace")):
            return
        with zipfile.ZipFile(epub) as zf:
            for name in zf.namelist():
                if name.lower().endswith((".html", ".xhtml", ".htm")):
                    if CHAPTER_ONE.search(_visible(zf.read(name).decode("utf-8", "replace"))):
                        return
        warn('the PDF has a "Chapter 1" heading but the book does not: Calibre probably removed it as a page '
             "header. Convert again with  -- --pdf-header-skip 0")


def _loose(text):
    """Text for comparing what someone typed with the book: quotes, dashes, spaces and case do not matter."""
    for old, new in (("\u2019", "'"), ("\u2018", "'"), ("\u201c", '"'), ("\u201d", '"'), ("\u2014", "-"),
                     ("\u2013", "-"), ("\u00ad", "")):
        text = text.replace(old, new)
    return " ".join(text.split()).casefold()


def _name_pattern(name):
    """A regex finding this name in a block's markup: spacing, tags, case and quote or dash style may differ."""
    marks = {"'": "['\u2018\u2019]", '"': '["\u201c\u201d]', "-": "[-\u2013\u2014]"}
    words = []
    for word in _loose(name).split():
        words.append("".join(marks.get(c) or re.escape(html.escape(c, quote=False)) for c in word))
    inline = r"(?:a|b|strong|i|em|span|br)"
    gap = r"(?:\s|</?%s\b[^<>]*>)+" % inline
    return re.compile(r"((?:<%s\b[^<>]*>\s*(?:</a>\s*)?)*)(?<!\w)%s(?!\w)((?:\s*</%s>)*)"
                      % (inline, gap.join(words), inline), re.I)


def _name_in_block(block, name):
    """How this block holds the name: "own" line, "glued" to other text, or None for an ordinary mention."""
    inner, goal = block.group(3), _loose(name)
    if _loose(_visible(inner)) == goal:
        return "own"
    found = _name_pattern(name).search(inner)
    if not found:
        return None
    lead, rest = _visible(inner[:found.start()]), _visible(inner[found.end():])
    if found.group(1).strip() and found.group(2).strip():  # it has its own bold or other markup
        # At the very end of a paragraph it is a heading left on the page before; elsewhere a capital follows it.
        if not rest:
            return "glued"
        return "glued" if rest[:1].isupper() or rest[:1] in ('"', "\u201c", "\u2014") else None
    follows = rest[:1] in ('"', "\u201c", "\u2014", "-", ":") or rest[:1].isupper()
    return "glued" if not lead and follows else None


def _as_heading(text, block, name, anchor):
    """(new text, place of the heading, its id, the text after it) with the name in `block` made a heading."""
    tag, attrs, inner = block.groups()
    own_id = re.search(r"""\sid\s*=\s*["']([^"']+)["']""", attrs)
    shown = html.escape(name, quote=False)
    if _loose(_visible(inner)) == _loose(name):
        after = _visible(text[block.end():block.end() + 2000])
        if tag.startswith("h") and own_id:
            return text, block.start(), own_id.group(1), after
        anchor = own_id.group(1) if own_id else anchor
        pictures = "".join(re.findall(r"<a\b[^<>]*(?:/>|></a>)|<img\b[^<>]*>", inner))
        plain = re.sub(r"""\s(?:id|class)\s*=\s*["'][^"']*["']""", "", attrs)
        level = tag if tag.startswith("h") else "h2"
        new = f'<{level} class="chapter" id="{anchor}"{plain}>{pictures}{shown}</{level}>'
        return text[:block.start()] + new + text[block.end():], block.start(), anchor, after
    found = _name_pattern(name).search(inner)
    before, upto = inner[:found.start()].rstrip(), inner[:found.end()]
    before += "".join(f"</{n}>" for n, _opening in reversed(_open_tags(before)))
    after = "".join(opening for _n, opening in _open_tags(upto)) + inner[found.end():].lstrip()
    if not (_balanced(before) and _balanced(after)):
        return None
    pictures = "".join(re.findall(r"<a\b[^<>]*(?:/>|></a>)", found.group(0)))
    heading = f'<h2 class="chapter" id="{anchor}">{pictures}{shown}</h2>'
    lead = bool(_visible(before) or "<img" in before)
    parts = [f"<{tag}{attrs}>{before}</{tag}>"] if lead else [before] if before else []
    plain = re.sub(r"""\sid\s*=\s*["'][^"']*["']""", "", attrs) if lead else attrs
    parts.append(heading)
    if _visible(after):
        parts.append(f"<{tag}{plain}>{after}</{tag}>")
    new = "\n".join(parts)
    return (text[:block.start()] + new + text[block.end():], block.start() + new.index(heading), anchor,
            _visible(after))


def _find_named_chapter(pages, name):
    """(page, block) where the chapter with this name starts, or None. `pages` is {name: text} in reading order."""
    skip = set(_contents_pages(pages))
    blocks = [(page, b) for page, text in pages.items() for b in TEXT_BLOCK.finditer(text) if _visible(b.group(3))]
    found = []
    for index, (page, block) in enumerate(blocks):
        kind = None if page in skip or _is_listing(pages[page]) else _name_in_block(block, name)
        if not kind:
            continue
        match = None if kind == "own" else _name_pattern(name).search(block.group(3))
        following = _visible(block.group(3)[match.end():]) if match else ""
        if len(following) < 150 and index + 1 < len(blocks):
            following = _visible(blocks[index + 1][1].group(3))
        found.append((len(following) >= 150, block.group(1).startswith("h"), page, block))
    # Prefer places where the story follows (a printed list has only more names), then real headings.
    for wanted in ([f for f in found if f[0] and f[1]], [f for f in found if f[0]], found):
        if wanted:
            # the first of two is usually the printed list; with more, the later ones are page headers
            best = wanted[-1] if len(wanted) <= 2 else wanted[1]
            return best[2], best[3]
    return None


def _without_label(text, is_ncx, title):
    """The contents list without an earlier entry of exactly this name, so it is not listed twice."""
    entry = (r"<navPoint\b(?:(?!<navPoint\b|</navPoint>).)*?</navPoint>\s*" if is_ncx
             else r"<li\b[^<>]*>\s*<a\b[^<>]*>[^<]*</a>\s*</li>\s*")
    label = r"<text>([^<]*)</text>" if is_ncx else r"<a\b[^<>]*>([^<]*)</a>"

    def one(match):
        shown = re.search(label, match.group(0))
        return "" if shown and _loose(html.unescape(shown.group(1))) == _loose(title) else match.group(0)

    return re.sub(entry, one, text, flags=re.S)


# publisher's matter between a contents page and the story
BOILERPLATE = re.compile(r"copyright|\u00a9|\bisbn\b|all rights reserved|work of fiction|resemblance to actual|www\.|https?://|"
                         r"\.com\b|published by|yen press|yen on\b|newsletter|library of congress|translation by|"
                         r"cover art by|without permission|first yen|e-?book edition|intellectual property|author.s rights|"
                         r"contact the publisher", re.I)


def _is_story(text):
    """A line of the story rather than a title, a list entry or the publisher's notices."""
    ends = text.rstrip()[-1:] in ('.', '!', '?', '"', "'", "\u201d", "\u2019", "\u2014", "\u2026")
    return bool(ends or len(text) >= 150) and not BOILERPLATE.search(text)


def _paragraphs(blocks):
    """(index of the first block, text, is a heading) for each paragraph, rejoining lines a PDF wrapped."""
    index = 0
    while index < len(blocks):
        start, block = index, blocks[index][1]
        line, heading = _visible(block.group(3)), block.group(1).startswith("h")
        index += 1
        # a long line with no end punctuation carries on into the next one
        last = line
        while (not heading and index < len(blocks) and len(last) >= 60 and last[-1:] not in '.!?"\u201d\u2019\u2014\u2026'
               and not blocks[index][1].group(1).startswith("h")):
            last = _visible(blocks[index][1].group(3))
            line += " " + last
            index += 1
        yield start, line, heading


def _block_after(pages, marker):
    """(page, place, heading text or None) of the chapter that follows the line `marker`, or None.

    `pages` is {name: text} in reading order."""
    goal = _loose(marker)
    blocks = [(page, b) for page, text in pages.items() for b in TEXT_BLOCK.finditer(text) if _visible(b.group(3))]
    words = [_loose(_visible(b.group(3))) for _page, b in blocks]
    same = [i for i, line in enumerate(words) if line == goal]
    titles = [i for i in same if blocks[i][1].group(1).startswith("h")]
    inside = [i for i, line in enumerate(words) if goal in line]
    if not inside:
        return None
    after = titles[-1] if titles else same[-1] if same else inside[0]
    paragraphs = list(_paragraphs(blocks[after + 1:]))
    for number, (start, line, heading) in enumerate(paragraphs):
        page, block = blocks[after + 1 + start]
        if heading:
            # a real heading has story under it; a line of a printed list does not
            follows = paragraphs[number + 1][1] if number + 1 < len(paragraphs) else ""
            if _is_story(follows) and not BOILERPLATE.search(line):
                return page, block.start(), line
        elif _is_story(line):
            return page, block.start(), None
    return None


def read_chapter_list(path):
    """[(name, first words)] from a text file: one "Name", "Name=first words" or "=first words" per line."""
    with open(path, encoding="utf-8-sig") as handle:
        lines = [line.strip() for line in handle]
    wanted = [tuple(part.strip() for part in line.partition("=")[::2]) for line in lines
              if line and not line.startswith("#")]
    return [(name, words) for name, words in wanted if name or words]


def add_first_chapter(path, candidates, markers, title=None, confirm=None):
    """Try each listed chapter in turn, then each marker line, until one is found and accepted. Changes `path`.

    `candidates` is [(name, first words)]. `confirm(added, how)` may refuse a find; the next one is then tried.
    Returns (what was added as [(title, text)], how it was found, (candidates, markers) that repeat it)."""
    with open(path, "rb") as handle:
        original = handle.read()
    seen = []

    def accept(added, how):
        if added not in seen:
            seen.append(added)
            if confirm is None or confirm(added, how):
                return True
        with open(path, "wb") as handle:
            handle.write(original)
        return False

    for name, words in candidates:
        added, _missing = add_headings(path, [(name or title or "Chapter 1", words)])
        how = f"found from your list: {name or words}"
        if added and accept(added, how):
            return added, how, ([(name, words)], [])
    for marker in markers:
        with zipfile.ZipFile(path) as zf:
            found = _block_after(_reading_order_pages(zf), marker)
        if found:
            page, place, heading = found
            added, _missing = add_headings(path, [(title or heading or "Chapter 1", (page, place))])
            how = f"found after: {marker}"
            if added and accept(added, how):
                return added, how, ([], [marker])
    return [], None, ([], [])


def add_headings(path, wanted):
    """Give chapters a heading and an entry in the contents. `wanted` is [(title, words)].

    With words, the heading goes before the first paragraph containing them. Without, the title itself is
    looked for in the book and made the heading. Changes `path`; returns (what was added, what was not found)."""
    path, added, missing, changes = os.fspath(path), [], [], {}
    with zipfile.ZipFile(path) as zf:
        opf_path, _raw, root = epub_package(zf)
        base, names = posixpath.dirname(opf_path), zf.namelist()
        items = {e.get("id"): e.get("href") for e in root.iter() if local(e.tag) == "item" and e.get("href")}
        spine = [posixpath.normpath(posixpath.join(base, unquote(items[e.get("idref")])))
                 for e in root.iter() if local(e.tag) == "itemref" and e.get("idref") in items]
        spine = [n for n in spine if n in names]
        contents = [n for n in names if n.lower().endswith(".ncx") or posixpath.basename(n).lower() == "nav.xhtml"]

        def read(name):
            return (changes[name] if name in changes else zf.read(name)).decode("utf-8", "surrogateescape")

        def position(target, listing):
            """(place in reading order, place in that page) that a contents link points to."""
            link, _, anchor = html.unescape(target).partition("#")
            name = posixpath.normpath(posixpath.join(posixpath.dirname(listing), unquote(link)))
            if name not in spine:
                return None
            where = re.search(r"""\sid\s*=\s*["']%s["']""" % re.escape(anchor), read(name)) if anchor else None
            return spine.index(name), where.start() if where else 0

        for number, (title, words) in enumerate(wanted, 1):
            pages = {name: read(name) for name in spine if name not in contents}
            block = named = None
            if isinstance(words, tuple):  # a place already found: (page, where its line starts)
                name, start = words
                text = pages[name]
                block = TEXT_BLOCK.match(text, start)
                named = block if block and _name_in_block(block, title) else None
            elif words:
                goal = _loose(words)
                for name, text in pages.items():
                    blocks = [b for b in TEXT_BLOCK.finditer(text) if _visible(b.group(3))]
                    at = next((i for i, b in enumerate(blocks) if goal in _loose(_visible(b.group(3)))), None)
                    if at is not None:
                        block = blocks[at]
                        # the title may already be there, at the start of that line or on the line before
                        named = next((b for b in (block, blocks[at - 1] if at else None)
                                      if b and _name_in_block(b, title)), None)
                        break
            else:
                found = _find_named_chapter(pages, title)
                if found:
                    name, block = found
                    named, text = block, pages[name]
            if not block:
                missing.append(words or title)
                continue
            anchor = f"added-heading-{number}"
            while f'"{anchor}"' in text:
                anchor += "x"
            made = _as_heading(text, named, title, anchor) if named else None
            if made:
                new_text, place, anchor, paragraph = made
            else:
                heading = f'<h2 class="chapter" id="{anchor}">{html.escape(title, quote=False)}</h2>\n'
                new_text, place = text[:block.start()] + heading + text[block.start():], block.start()
                paragraph = _visible(block.group(3))
            changes[name] = new_text.encode("utf-8", "surrogateescape")
            here = (spine.index(name), place + 1)
            for listing in contents:
                is_ncx = listing.lower().endswith(".ncx")
                old = _without_label(read(listing), is_ncx, title)
                link = html.escape(posixpath.relpath(name, posixpath.dirname(listing) or ".") + "#" + anchor)
                shown = html.escape(title, quote=False)
                if is_ncx:
                    entry = (f'<navPoint id="{anchor}-entry" playOrder="0"><navLabel><text>{shown}</text></navLabel>'
                             f'<content src="{link}"/></navPoint>\n')
                    points = re.finditer(r"""<navPoint\b(?:(?!<navPoint\b).)*?<content\s+src=["']([^"']+)["']""",
                                         old, re.S)
                    end = old.rfind("</navMap>")
                else:
                    entry = f'<li><a href="{link}">{shown}</a></li>\n'
                    points = re.finditer(r"""<li\b[^<>]*>\s*<a\b[^<>]*?href=["']([^"']+)["']""", old)
                    end = old.find("</ol>")
                for point in points:
                    at = position(point.group(1), listing)
                    if at and at > here:
                        end = point.start()
                        break
                if end < 0:
                    continue
                new = old[:end] + entry + old[end:]
                if is_ncx:
                    order = iter(range(1, new.count("playOrder=") + 1))
                    new = re.sub(r'playOrder="\d+"', lambda _m: f'playOrder="{next(order)}"', new)
                changes[listing] = new.encode("utf-8", "surrogateescape")
            added.append((title, paragraph))
    if changes:
        new_path = path + ".heading.part"
        try:
            rewrite_zip(path, new_path, changes)
            os.replace(new_path, path)
        finally:
            if os.path.exists(new_path):
                os.remove(new_path)
    return added, missing


def tidy_first_chapter(path, mode=None):
    """After a PDF conversion: offer to repair chapter headings. Never makes a good conversion fail."""
    try:
        with tempfile.TemporaryDirectory(prefix="booktools-tidy-") as folder:
            trial = os.path.join(folder, "book.epub")
            shutil.copyfile(path, trial)
            if fix_contents_page(trial):
                if consent_to_fix("  The printed contents page has lines taken for chapters: make them plain text.", mode):
                    shutil.copyfile(trial, path)
                else:
                    shutil.copyfile(path, trial)
            heading = fix_first_chapter(trial)
            if heading and consent_to_fix(f'  The first chapter title can be tidied: "{show_text(heading, 60)}"', mode):
                shutil.copyfile(trial, path)
    except Exception as exc:
        warn(f"could not check the first chapter title ({type(exc).__name__}: {exc})")


def convert_book(tool, book, target, args, work, timeout):
    """Convert (or only repair) one book into `target`. None on success, otherwise (reason, details)."""
    source, reason = convert_prepare(book, work, timeout, args)
    if reason:
        log_file = work / "run.log"
        return reason, log_file.read_text(errors="replace") if log_file.exists() else ""
    kind = "." + args.to
    ocr_text = args.to == "txt" and source.suffix == ".txt" and book.suffix.lower() == ".pdf"
    repair_only = ((args.fix or args.ocr) and not args.extra and book.suffix.lower() == kind
                   and kind in (".pdf", ".txt"))
    if repair_only and source == book:
        return "nothing to fix with these options", ""
    if ocr_text or repair_only:         # keep the layout: no Calibre rebuild
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(source), str(target))
        return None
    extra = args.extra
    if args.epub_version and args.to == "epub":
        extra = ["--epub-version", args.epub_version, *extra]   # one typed after -- comes later and wins
    if (book.suffix.lower() == ".pdf" and args.to in PAGE_COVER_TYPES and not args.calibre_cover
            and not has_cover_option(extra)):
        cover = pdf_page_cover(book, work)
        if cover:
            extra = [*extra, "--cover", cover]
    problem = convert_one(tool, source, target, args.to, work, timeout, extra, not args.no_heuristics)
    if not problem and args.to == "epub" and (book.suffix.lower() == ".pdf" or args.fix) \
            and not args.keep_blank_pictures:
        clean_converted_epub(target)
    if not problem and args.to == "epub" and book.suffix.lower() == ".pdf":
        tidy_first_chapter(target, answer_mode(args))
        warn_if_heading_removed(book, target)
    return problem


def convert_single(args, parser):
    """The normal way: one file in, one file out, next to the original."""
    book = Path(args.inputs[0]).resolve()
    if not book.is_file():
        parser.error(f"not a file: {args.inputs[0]} (to convert a folder, add --batch)")
    if not any(book.suffix.lower() in endings for endings in CONVERT_FORMATS.values()):
        parser.error(f"unknown kind of file: {book.name}")
    if args.sources and not any(book.suffix.lower() in CONVERT_FORMATS[n] for n in args.sources):
        parser.error(f"{book.name} is not a {' or '.join(args.sources)} file")

    ending = "" if args.to == "html" else "." + args.to        # HTML is a folder with its pictures and styles
    name = book.stem + ("_html" if args.to == "html" else ending)
    if args.output:
        target = Path(args.output).resolve()
        if args.to != "html":
            if target.is_dir():
                target = target / name
            elif target.suffix.lower() != ending:
                target = target.with_name(target.name + ending)
    else:
        target = book.parent / name
        if target == book:          # same format: never write over the original
            target = book.parent / f"{book.stem}.new{ending}"
    if target == book or target in book.parents:
        parser.error("the output would overwrite the input book; choose another name with -o")
    if args.dry_run:
        print(f"{book} -> {target}\nNothing was changed.")
        return 0
    if target.exists():
        if args.to == "html" and not (target / "index.html").is_file() and any(target.iterdir() if target.is_dir() else [1]):
            parser.error(f"{target} holds other files; choose a new folder with -o")
        if not args.force:
            overwrite = ask_yes_no(f"{target.name} already exists. Overwrite?", False, answer_mode(args))
            if not overwrite:
                print("Stopped: the existing file was left as it is. Use --force to overwrite.", file=sys.stderr)
                return 1
    problems = convert_tool_problems(args, [(book, Path())])
    if problems:
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        return 1
    tool = find_ebook_convert()
    if not book.stat().st_size:
        print("error: the file is empty", file=sys.stderr)
        return 1

    log = ConvertLog(Path(args.log).resolve(), args.log_level, args.new_log) if args.log else None
    target.parent.mkdir(parents=True, exist_ok=True)
    print(f"Converting {book.name} ...", flush=True)
    with tempfile.TemporaryDirectory(prefix=CONVERT_TEMP_PREFIX, dir=str(target.parent)) as temp:
        timeout = args.timeout * 60 if args.timeout > 0 else None
        problem = convert_book(tool, book, target, args, Path(temp), timeout)
    if problem:
        reason, details = problem
        reason = convert_reason(reason, details)
        print(f"error: {reason}", file=sys.stderr)
        if details:
            print(convert_shorten(details, args.log_lines), file=sys.stderr)
        if log:
            log.write(f"FAILED {book}: {reason}\n" + convert_shorten(details, args.log_lines))
        return 1
    if log:
        log.write(f"OK {book} -> {target}", error=False)
    print(f"Saved {target}")
    return 0


def convert_run(args):
    first = Path(args.inputs[0]).resolve()
    base = first.parent if first.is_file() else first
    source_label = args.sources[0] if len(args.sources) == 1 else "all"
    out_folder = (Path(args.output).resolve() if args.output
                  else base / f"converted-{source_label}-to-{args.to}")

    # Writing into a folder full of your own files could overwrite them
    if out_folder.exists() and not (out_folder / CONVERT_MARKER).exists():
        if not out_folder.is_dir() or any(out_folder.iterdir()):
            print(f"Error: {out_folder} already has other files. "
                  "Choose a new folder with -o.", file=sys.stderr)
            return 1
    for item in args.inputs:
        path = Path(item).resolve()
        folder = path.parent if path.is_file() else path
        if folder == out_folder or out_folder in folder.parents:
            print("Error: inputs can't be inside the output folder.", file=sys.stderr)
            return 1

    ignore = Ignorer.from_args(args)
    books = convert_find_books(args, out_folder, ignore)
    ignore.report()
    if not books:
        print("No matching books found.")
        return 0
    plan = convert_plan(books, out_folder, args.to)

    if args.dry_run:
        for book, target in plan:
            print(f"{book} -> {target}")
        print(f"{len(plan)} book(s). Nothing was changed.")
        return 0

    problems = convert_tool_problems(args, books)
    if problems:
        for problem in problems:
            print(f"error: {problem}", file=sys.stderr)
        return 1
    tool = find_ebook_convert()

    out_folder.mkdir(parents=True, exist_ok=True)
    (out_folder / CONVERT_MARKER).touch()
    log_path = Path(args.log).resolve() if args.log else out_folder / CONVERT_LOG_NAME
    log = ConvertLog(log_path, args.log_level, args.new_log)
    log.write("Started", error=False)

    timeout = args.timeout * 60 if args.timeout > 0 else None
    converted = skipped = failed = 0

    with tempfile.TemporaryDirectory(prefix=CONVERT_TEMP_PREFIX, dir=out_folder) as temp:
        for number, (book, target) in enumerate(plan, 1):
            print(f"[{number}/{len(plan)}] {book.name}", flush=True)
            problem = None
            run_output = Path(temp) / "run.log"
            try:
                if run_output.exists():
                    run_output.unlink()  # don't log the previous book's output
                if target.exists() and not args.force:
                    if convert_is_complete(target):
                        print("  Skipped: already converted")
                        log.write(f"SKIPPED {book}", error=False)
                        skipped += 1
                    else:
                        problem = ("existing output is damaged; use -f", "")
                elif book.stat().st_size == 0:
                    problem = ("file is empty", "")
                else:
                    problem = convert_book(tool, book, target, args, Path(temp), timeout)
                    if problem is None:
                        print("  Done")
                        output = (run_output.read_text(errors="replace")
                                  if run_output.exists() else "")
                        log.write(f"OK {book} -> {target}\n"
                                  + convert_shorten(output, args.log_lines), error=False)
                        converted += 1
            except (OSError, zipfile.BadZipFile) as error:
                problem = (str(error), "")

            if problem:
                reason, details = problem
                reason = convert_reason(reason, details)
                print(f"  FAILED: {reason}")
                failed += 1
                log.write(f"FAILED {book}: {reason}\n"
                          + convert_shorten(details, args.log_lines))

    log.write(f"Finished. Converted: {converted}, Skipped: {skipped}, "
              f"Failed: {failed}", error=False)
    print(f"Results are in: {out_folder}")
    print(f"Done. Converted: {converted}, Skipped: {skipped}, Failed: {failed}")
    if log.written:
        print(f"Log: {log_path}")
    return 1 if failed else 0


def build_convert_parser():
    parser = argparse.ArgumentParser(prog=f"{PROG} convert", description=CONVERT_HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inputs", nargs="*", help="one file (with --batch: files or folders), or a short form "
                                                  "such as pdf-to-epub book.pdf")
    parser.add_argument("--batch", action="store_true",
                        help="convert many files: several files or whole folders (none named = current folder), "
                             "into a separate folder")
    parser.add_argument("-t", "--to", choices=tuple(CONVERT_FORMATS), help="the format to make")
    parser.add_argument("--from", dest="sources", metavar="LIST", help="formats to take, separated by commas")
    parser.add_argument("-o", "--output", metavar="PATH",
                        help="output file (default: next to the original); with --batch, the output folder")
    parser.add_argument("-r", "--recursive", action="store_true", help="with --batch: include sub-folders")
    parser.add_argument("-f", "--force", action="store_true", help="overwrite without asking")
    parser.add_argument("--dry-run", action="store_true", help="only show what would be converted")
    parser.add_argument("--fix", action="store_true", help="repair PDF and TXT files first (works on copies)")
    parser.add_argument("--ocr", action="store_true", help="read the text of scanned PDF pages")
    parser.add_argument("--ocr-lang", default="eng", metavar="CODE", help="OCR language, such as eng or hin+eng")
    parser.add_argument("--keep-blank-pictures", action="store_true",
                        help="keep tiny single-colour pictures (dots) that PDFs leave in an EPUB")
    parser.add_argument("--calibre-cover", action="store_true",
                        help="from a PDF: let Calibre draw its own cover instead of using page 1")
    parser.add_argument("--epub-version", choices=("2", "3"),
                        help="which EPUB to make (default: Calibre's choice, 2); other Calibre options go after --")
    parser.add_argument("--no-heuristics", action="store_true",
                        help="skip Calibre's extra clean-up of PDF and TXT (much faster for huge books)")
    parser.add_argument("--timeout", type=float, default=0, metavar="MINUTES",
                        help="stop an attempt after this long (default: no limit)")
    parser.add_argument("--log", metavar="FILE", help="log file, ending in .log (with --batch the default is errors.log in the output folder; "
                             "for one file no log is written without this)")
    parser.add_argument("--log-level", choices=("errors", "all", "off"), default="errors", help="what to record")
    parser.add_argument("--log-lines", type=int, default=20, metavar="N",
                        help="lines of program output kept per book (0 = all)")
    parser.add_argument("--new-log", action="store_true", help="start a new log; the old one is renamed, not erased")
    add_answer_options(parser)
    add_ignore_option(parser)
    add_config_options(parser)
    return parser


def convert_main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    extra = []
    if "--" in argv:                    # everything after -- belongs to Calibre
        cut = argv.index("--")
        argv, extra = argv[:cut], argv[cut + 1:]
    parser = build_convert_parser()
    args = parse_with_settings(parser, "convert", argv)
    args.extra = extra
    if args.log and not args.log.lower().endswith(".log"):
        parser.error("the log file name must end in .log")
    if args.log_lines < 0:
        parser.error("--log-lines can't be negative")

    # Short form: pdf-to-epub [folder]
    if args.inputs and "-to-" in args.inputs[0] and not os.path.exists(args.inputs[0]):
        source, _, to = args.inputs.pop(0).partition("-to-")
        if source not in CONVERT_FORMATS or to not in CONVERT_FORMATS:
            parser.error("unknown formats; a short form looks like pdf-to-epub")
        args.sources, args.to = source, to
    if not args.to:
        if not sys.stdin or not sys.stdin.isatty():
            parser.error("say what to make, for example: -t epub")
        print("Formats: " + ", ".join(CONVERT_FORMATS))
        try:
            if args.batch:
                args.sources = input("Convert from (Enter = everything else): ").strip() or args.sources
            args.to = input("Convert to: ").strip().lower()
        except EOFError:
            return 1
        if args.to not in CONVERT_FORMATS:
            parser.error("unknown output format")
    if args.sources:
        try:
            args.sources = convert_format_list(args.sources)
        except argparse.ArgumentTypeError as exc:
            parser.error(str(exc))
    elif args.batch:    # repairing may keep the same format, so include it then
        args.sources = [n for n in CONVERT_FORMATS if n != args.to or args.fix or args.ocr]
    if not args.batch:
        if len(args.inputs) != 1:
            parser.error("name one file to convert; for several files or a folder, add --batch")
        if args.recursive or args.ignore:
            parser.error("-r and --ignore need --batch")
    args.inputs = args.inputs or ["."]
    try:
        return convert_run(args) if args.batch else convert_single(args, parser)
    except OSError as exc:
        print(f"error: {explain_os_error(exc)}", file=sys.stderr)
        return 1


def build_install_parser():
    parser = argparse.ArgumentParser(prog=f"{PROG} install", description=INSTALL_HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", nargs="?", default="calibre", choices=("calibre", "latest", "fixers", "check"),
                        help="what to install, or check (default: calibre)")
    add_answer_options(parser, asks=False)
    add_config_options(parser)
    return parser


def install_main(argv=None):
    args = parse_with_settings(build_install_parser(), "install", argv)
    run = {"calibre": install_calibre_package, "latest": install_calibre_latest, "fixers": install_fixers,
           "check": check_tools}
    return run[args.what]()


# ---------------------------------------------------------------------------
# fast-epub (huge text books to EPUB without Calibre)
# ---------------------------------------------------------------------------

FAST_EPUB_HELP = """Make an EPUB from a huge PDF or TXT file quickly, without Calibre. Text only.

Chapters are found by their heading lines, page numbers are removed and split words are joined. Pictures and
formatting are dropped, and paragraph breaks are guessed. A PDF needs pdftotext (poppler); scanned pages
need OCR first (convert --ocr).

examples:
  python booktools.py fast-epub "big book.pdf"
  python booktools.py fast-epub "big book.pdf" --volume 500     (500 chapters in each file)
  python booktools.py fast-epub notes.txt --chapter "^\\d+\\.\\s.{1,80}$"
"""


FAST_CHAPTER = r"^(chapter|ch\.)\s*\d+\b.{0,80}$|^(prologue|epilogue)$"
FAST_PAGE_NUMBER = re.compile(r"^(page[\s\-]*)?\d+(\s*(/|of)\s*\d+)?$", re.I)
FAST_BAD_XML = re.compile("[^\t\n\r\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
FAST_SENTENCE_END = tuple('.!?"\'\u201d\u2019\u2026:\u3002\uff01\uff1f\u300d')
FAST_PART_LIMIT = 150_000  # characters; big files make readers slow
FAST_CONTAINER = """<?xml version="1.0"?>
<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">
<rootfiles><rootfile full-path="book.opf" media-type="application/oebps-package+xml"/></rootfiles>
</container>"""


def fast_esc(text):
    return html.escape(text, quote=True)


def fast_page(title, body):
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<html xmlns="http://www.w3.org/1999/xhtml" '
            'xmlns:epub="http://www.idpf.org/2007/ops">'
            f"<head><title>{fast_esc(title)}</title></head><body>{body}</body></html>")


def fast_read_chapters(path, pattern):
    """Yield (title, paragraphs) while reading, to save memory."""
    title, paragraphs, buffer = "Start", [], ""

    def end_paragraph():
        nonlocal buffer
        if buffer:
            paragraphs.append(buffer)
            buffer = ""

    with open(path, encoding="utf-8-sig", errors="replace") as book:
        for raw in book:
            line = FAST_BAD_XML.sub("", raw.replace("\f", "\n")).strip()
            if not line:
                # A page break also gives blank lines; don't cut a sentence there
                if buffer.endswith(FAST_SENTENCE_END):
                    end_paragraph()
                continue
            if FAST_PAGE_NUMBER.match(line):
                continue
            if pattern.match(line):
                if line == title:  # heading repeated at the top of each page
                    continue
                end_paragraph()
                if paragraphs:
                    yield title, paragraphs
                elif title != "Start":  # contents-page entry: keep as text
                    paragraphs = [title]
                    title, paragraphs = line, paragraphs
                    continue
                title, paragraphs = line, []
                continue
            if not buffer:
                buffer = line
            elif (buffer[-1] == "-" and buffer[-2:-1].isalpha()
                  and line[0].islower()):
                buffer = buffer[:-1] + line  # join a word split across lines
            else:
                buffer += " " + line
            # A short line ending a sentence usually ends a paragraph
            if len(line) < 55 and line.endswith(FAST_SENTENCE_END):
                end_paragraph()
            elif len(buffer) > 5000:
                end_paragraph()
    end_paragraph()
    if paragraphs:
        yield title, paragraphs


class FastVolume:
    """One EPUB file, written chapter by chapter."""

    def __init__(self, path, name, language):
        self.name, self.language, self.entries, self.files = name, language, [], []
        self.zip = zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6)
        self.zip.writestr("mimetype", "application/epub+zip", zipfile.ZIP_STORED)
        self.zip.writestr("META-INF/container.xml", FAST_CONTAINER)

    def add(self, title, paragraphs):
        parts, size = [[]], 0
        for text in paragraphs:
            if size > FAST_PART_LIMIT:
                parts.append([])
                size = 0
            parts[-1].append(f"<p>{fast_esc(text)}</p>")
            size += len(text)
        for index, part in enumerate(parts):
            file = f"c{len(self.files) + 1}.xhtml"
            head = f"<h2>{fast_esc(title)}</h2>" if index == 0 else ""
            self.zip.writestr(file, fast_page(title, head + "\n".join(part)))
            self.files.append(file)
            if index == 0:
                self.entries.append((title, file))

    def close(self):
        ident = "urn:uuid:" + str(uuid.uuid4())
        links = "".join(f'<li><a href="{f}">{fast_esc(t)}</a></li>' for t, f in self.entries)
        self.zip.writestr("nav.xhtml", fast_page(
            "Contents", f'<nav epub:type="toc"><h1>Contents</h1><ol>{links}</ol></nav>'))
        points = "".join(
            f'<navPoint id="n{i}" playOrder="{i}"><navLabel><text>{fast_esc(t)}</text>'
            f'</navLabel><content src="{f}"/></navPoint>'
            for i, (t, f) in enumerate(self.entries, 1))
        self.zip.writestr("toc.ncx", (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1">'
            f'<head><meta name="dtb:uid" content="{ident}"/></head>'
            f"<docTitle><text>{fast_esc(self.name)}</text></docTitle>"
            f"<navMap>{points}</navMap></ncx>"))
        items = "".join(
            f'<item id="c{i}" href="{f}" media-type="application/xhtml+xml"/>'
            for i, f in enumerate(self.files, 1))
        spine = "".join(f'<itemref idref="c{i}"/>' for i in range(1, len(self.files) + 1))
        now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.zip.writestr("book.opf", (
            '<?xml version="1.0" encoding="utf-8"?>\n'
            '<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
            '<metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
            f'<dc:identifier id="id">{ident}</dc:identifier>'
            f"<dc:title>{fast_esc(self.name)}</dc:title>"
            f"<dc:language>{fast_esc(self.language)}</dc:language>"
            f'<meta property="dcterms:modified">{now}</meta></metadata><manifest>'
            '<item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>'
            '<item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/>'
            f'{items}</manifest><spine toc="ncx">{spine}</spine></package>'))
        self.zip.close()


def build_fast_epub_parser():
    parser = argparse.ArgumentParser(prog=f"{PROG} fast-epub", description=FAST_EPUB_HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inputs", nargs="*", metavar="PDF_OR_TXT", help="the book to convert")
    parser.add_argument("-o", "--output", metavar="FOLDER", help="folder for the result (default: next to the book)")
    parser.add_argument("--volume", type=int, default=0, metavar="N", help="split into files of N chapters")
    parser.add_argument("--chapter", default=FAST_CHAPTER, metavar="REGEX",
                        help="what a chapter heading line looks like")
    parser.add_argument("--language", default="en", help="language code of the book")
    parser.add_argument("-f", "--force", action="store_true", help="overwrite without asking")
    add_answer_options(parser)
    add_config_options(parser)
    return parser


def fast_epub_main(argv=None):
    parser = build_fast_epub_parser()
    args = parse_with_settings(parser, "fast-epub", argv)
    if len(args.inputs) != 1:
        parser.error("name one .pdf or .txt file")
    args.book = args.inputs[0]
    try:
        return fast_epub_run(args, parser)
    except OSError as exc:
        print(f"error: {explain_os_error(exc)}", file=sys.stderr)
        return 1


def fast_epub_run(args, parser):
    book = Path(args.book).resolve()
    kind = book.suffix.lower()
    if not book.is_file() or kind not in (".pdf", ".txt"):
        parser.error("give an existing .pdf or .txt file")
    if args.volume < 0:
        parser.error("--volume can't be negative")
    try:
        pattern = re.compile(args.chapter, re.I)
    except re.error as error:
        parser.error(f"bad --chapter pattern: {error}")

    with tempfile.TemporaryDirectory(prefix=".fast.", dir=book.parent) as temp:
        text = book
        if kind == ".pdf":
            if not shutil.which("pdftotext"):
                print(f"error: pdftotext was not found - {install_hint('pdftotext')}", file=sys.stderr)
                return 1
            text = Path(temp) / "book.txt"
            print("Step 1/2: reading the PDF...", flush=True)
            if subprocess.run(["pdftotext", "-enc", "UTF-8",
                               str(book), str(text)]).returncode != 0:
                print("pdftotext failed.")
                return 1

        print("Step 2/2: building the EPUB...", flush=True)
        made, volume, count = [], None, 0
        for count, (title, paragraphs) in enumerate(fast_read_chapters(text, pattern), 1):
            if volume is None or (args.volume and len(volume.entries) >= args.volume):
                if volume:
                    volume.close()
                name = book.stem + (f" - {len(made) + 1:02d}" if args.volume else "")
                made.append((Path(temp) / f"{len(made)}.epub", name))
                volume = FastVolume(made[-1][0], name, args.language)
            volume.add(title, paragraphs)
            if count % 500 == 0:
                print(f"  {count} chapters", flush=True)
        if volume is None:
            print("No text found. A scanned PDF needs OCR first.")
            return 1
        volume.close()

        folder = Path(args.output).resolve() if args.output else book.parent
        folder.mkdir(parents=True, exist_ok=True)
        targets = [folder / f"{name}.epub" for _, name in made]
        existing = [t.name for t in targets if t.exists()]
        if existing and not args.force:
            question = f"{len(existing)} file(s) such as {existing[0]} already exist. Overwrite?"
            if not ask_yes_no(question, False, answer_mode(args)):
                print("Stopped: nothing was replaced. Use --force to overwrite.", file=sys.stderr)
                return 1
        for (source, _), target in zip(made, targets):
            shutil.move(str(source), str(target))
            print(f"Saved: {target}")
    print(f"Done: {count} chapters.")
    if count < 3:
        print("Few chapters found. If headings look different, use --chapter.")
    return 0


# ---------------------------------------------------------------------------
# pdf2epub (split a big PDF, convert each piece with Calibre, merge the pieces)
# ---------------------------------------------------------------------------

PDF2EPUB_HELP = """Turn a PDF into an EPUB with Calibre, in one go or a piece at a time.

By default the whole PDF is converted at once. With --pages N it is split into pieces of N pages, Calibre
converts each piece, and the pieces are merged into one EPUB with one list of chapters. Finished pieces are kept until the whole book is saved, so if it stops (Ctrl+C, a flat
battery, one bad piece) run the same command again and it carries on where it was.

Needs Calibre (its ebook-convert program); --pages also needs: pip install pypdf

examples:
  python booktools.py pdf2epub book.pdf
  python booktools.py pdf2epub book.pdf --pages 500

Page 1 of the PDF becomes the cover (--calibre-cover keeps the one Calibre draws).
Options after -- go to Calibre:  python booktools.py pdf2epub book.pdf -- --base-font-size 12
  python booktools.py pdf2epub book.pdf --pages 200 -o "My Book.epub" -a "Jane Doe"
"""

# A line that is a chapter heading. It goes into an XPath string, so it cannot contain a single quote.
PDF2EPUB_CHAPTER = r"^\s*((chapter|ch\.)\s*\d+.{0,80}|prologue|epilogue)\s*$"


def build_pdf2epub_parser():
    parser = argparse.ArgumentParser(prog=f"{PROG} pdf2epub", description=PDF2EPUB_HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("inputs", nargs="*", metavar="PDF", help="the PDF to convert")
    parser.add_argument("-o", "--output", metavar="FILE", help="output file (default: the PDF's name with .epub)")
    parser.add_argument("--pages", type=int, default=0, metavar="N",
                        help="split into pieces of N pages (default: 0, no splitting)")
    parser.add_argument("-t", "--title", help="title of the book (default: the PDF's file name)")
    parser.add_argument("-a", "--author", help="author of the book")
    parser.add_argument("--chapter", default=PDF2EPUB_CHAPTER, metavar="REGEX",
                        help="what a chapter heading line looks like (no single quotes)")
    parser.add_argument("--keep-blank-pictures", action="store_true",
                        help="keep tiny single-colour pictures (dots) that PDFs leave in an EPUB")
    parser.add_argument("--heuristics", action="store_true",
                        help="Calibre's extra clean-up of the text (much slower)")
    parser.add_argument("--calibre-cover", action="store_true",
                        help="let Calibre draw its own cover instead of using page 1 of the PDF")
    parser.add_argument("--epub-version", choices=("2", "3"),
                        help="which EPUB to make (default: Calibre's choice, 2); other Calibre options go after --")
    parser.add_argument("--timeout", type=float, default=0, metavar="MINUTES",
                        help="stop a piece after this long (default: no limit)")
    parser.add_argument("--keep-pieces", action="store_true", help="do not delete the pieces afterwards")
    parser.add_argument("--force", action="store_true", help="overwrite the output file without asking")
    add_answer_options(parser)
    add_config_options(parser)
    return parser


def pdf2epub_main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    extra = []
    if "--" in argv:                    # everything after -- belongs to Calibre
        cut = argv.index("--")
        argv, extra = argv[:cut], argv[cut + 1:]
    parser = build_pdf2epub_parser()
    args = parse_with_settings(parser, "pdf2epub", argv)
    args.extra = extra
    if len(args.inputs) != 1:
        parser.error("name one PDF to convert")
    source = args.inputs[0]
    if not os.path.isfile(source) or not source.lower().endswith(".pdf"):
        parser.error(f"not a PDF file: {source}")
    if args.pages < 0:
        parser.error("--pages can't be negative")
    if "'" in args.chapter:
        parser.error("--chapter cannot contain a single quote")
    try:
        re.compile(args.chapter)
    except re.error as exc:
        parser.error(f"--chapter is not a valid pattern: {exc}")
    output = args.output or os.path.splitext(source)[0] + ".epub"
    if not output.lower().endswith(".epub"):
        output += ".epub"
    if os.path.exists(output) and not args.force:
        overwrite = ask_yes_no(f"{output} already exists. Overwrite?", False, answer_mode(args))
        if overwrite is None:
            parser.error(f"{output} already exists - choose another name with -o or use --force")
        if not overwrite:
            print("Stopped: the existing file was left as it is.", file=sys.stderr)
            return 1
    calibre = find_ebook_convert()
    problem = calibre_problem(calibre)
    if problem:
        print(f"error: {problem}", file=sys.stderr)
        return 1
    if args.pages:
        require_pypdf()
    try:
        if not args.pages:
            return pdf2epub_whole(args, source, output, calibre)
        return pdf2epub_run(args, source, output, calibre)
    except KeyboardInterrupt:
        if args.pages:
            print("\nRun the same command again to carry on with the pieces that are left.", file=sys.stderr)
        raise
    except OSError as exc:
        print(f"error: {explain_os_error(exc)}", file=sys.stderr)
    except (EpubError, *ZIP_READ_ERRORS) as exc:
        print(f"error: the pieces could not be merged: {exc}", file=sys.stderr)
    except Exception as exc:
        if not (args.pages and isinstance(exc, PdfReadError)):
            raise
        print(f"error: cannot read {source}: {exc}", file=sys.stderr)
    return 1


def pdf2epub_command(args, calibre, source, target, title):
    """The Calibre command for one PDF (the whole book, or one piece of it)."""
    heading = ("//*[(name()='p' or name()='h1' or name()='h2') and "
               f"re:test(., '{args.chapter}', 'i')]")
    command = [calibre, source, target, "--title", title, "--chapter", heading, "--level1-toc", heading]
    if args.heuristics:
        command += ["--enable-heuristics", "--disable-dehyphenate"]
    if args.epub_version:
        command += ["--epub-version", args.epub_version]
    return command


def pdf2epub_whole(args, source, output, calibre):
    """No splitting: one PDF, one Calibre run."""
    folder = os.path.dirname(os.path.abspath(output))
    os.makedirs(folder, exist_ok=True)
    print(f"Converting {os.path.basename(source)} ...", flush=True)
    with tempfile.TemporaryDirectory(prefix=".pdf2epub-", dir=folder) as temp:
        result, log_path = os.path.join(temp, "book.epub"), os.path.join(temp, "run.log")
        title = args.title or os.path.splitext(os.path.basename(source))[0]
        command = pdf2epub_command(args, calibre, os.path.abspath(source), result, title)
        if args.author:
            command += ["--authors", args.author]
        cover = None if args.calibre_cover or has_cover_option(args.extra) else pdf_page_cover(source, temp)
        if cover:
            command += ["--cover", cover]
        command += args.extra
        reason = run_tool(command, log_path, args.timeout * 60 if args.timeout > 0 else None)
        if reason or not zipfile.is_zipfile(result):
            with open(log_path, encoding="utf-8", errors="replace") as log:
                text = log.read()
            if is_epub3_bug(text):
                print(f"error: {EPUB3_CALIBRE_BUG}", file=sys.stderr)
                return 1
            print(convert_shorten(text, 20), file=sys.stderr)
            print(f"error: {reason or 'the result is damaged'}. For a very big PDF, try --pages 500",
                  file=sys.stderr)
            return 1
        if not args.keep_blank_pictures:
            clean_converted_epub(result)
        tidy_first_chapter(result, answer_mode(args))
        warn_if_heading_removed(source, result)
        os.replace(result, output)
    print(f"Saved {output} ({os.path.getsize(output) / 1024:.0f} KB)")
    return 0


def pdf2epub_run(args, source, output, calibre):
    reader = PdfReader(source)
    if reader.is_encrypted and not reader.decrypt(""):
        print("error: this PDF needs a password. Make an unlocked copy with unlock-pdfs first.", file=sys.stderr)
        return 1
    total = len(reader.pages)
    if not total:
        print("error: this PDF has no pages", file=sys.stderr)
        return 1

    # A changed PDF or changed settings get a new folder, so old pieces are never mixed in.
    info = os.stat(source)
    stamp = f"{info.st_size}|{info.st_mtime_ns}|{args.pages}|{args.heuristics}|{args.chapter}"
    if args.epub_version or args.extra:
        stamp += f"|{args.epub_version}|{args.extra}"
    work = os.path.splitext(output)[0] + ".pieces-" + sha1_for_labels(stamp.encode("utf-8")).hexdigest()[:8]
    os.makedirs(work, exist_ok=True)
    starts = range(0, total, args.pages)
    print(f"{total} pages in {len(starts)} piece(s). Finished pieces are kept in {work}", flush=True)

    pieces, made, spent = [], 0, 0.0
    for number, start in enumerate(starts, 1):
        end = min(start + args.pages, total)
        name = f"pages {start + 1:07d}-{end:07d}"
        piece = os.path.join(work, name + ".epub")
        pieces.append(piece)
        print(f"  [{number}/{len(starts)}] pages {start + 1}-{end}: ", end="", flush=True)
        if zipfile.is_zipfile(piece):
            print("already done", flush=True)
            continue
        began = time.monotonic()
        pdf_part, epub_part = os.path.join(work, "piece.pdf"), os.path.join(work, "partial.epub")
        log_path = os.path.join(work, name + ".log")
        if os.path.exists(epub_part):
            os.remove(epub_part)
        writer = PdfWriter()
        for index in range(start, end):
            writer.add_page(reader.pages[index])
        with open(pdf_part, "wb") as handle:
            writer.write(handle)
        command = pdf2epub_command(args, calibre, pdf_part, epub_part, name)
        if not args.calibre_cover and not has_cover_option(args.extra):
            # page 1 of the whole PDF is the cover; other pieces need none
            cover = pdf_page_cover(source, work) if number == 1 else None
            if cover:
                command += ["--cover", cover]
            elif number > 1:
                command += ["--no-default-epub-cover"]
        command += args.extra
        reason = run_tool(command, log_path, args.timeout * 60 if args.timeout > 0 else None)
        if reason or not zipfile.is_zipfile(epub_part):
            print(f"FAILED: {reason or 'the result is damaged'}", flush=True)
            print(f"error: Calibre could not convert these pages; its messages are in {log_path}", file=sys.stderr)
            with open(log_path, encoding="utf-8", errors="replace") as log:
                if is_epub3_bug(log.read()):
                    print(f"error: {EPUB3_CALIBRE_BUG}", file=sys.stderr)
            return 1
        os.replace(epub_part, piece)
        os.remove(pdf_part)
        os.remove(log_path)
        made += 1
        spent += time.monotonic() - began
        left = spent / made * (len(starts) - number)
        print(f"done (about {int(left // 60) + 1} min left)" if left else "done", flush=True)

    print("Merging the pieces...", flush=True)
    books, notes = [], io.StringIO()
    partial = os.path.join(work, "merged.epub")
    try:
        for n, piece in enumerate(pieces, 1):
            books.append(Book(piece, n))
        # The merger reports on every book; for pieces of one book that is only noise.
        with contextlib.redirect_stderr(notes):
            merge_epubs(books, partial, args.title or os.path.splitext(os.path.basename(source))[0],
                        args.author, 1, True, None, None, "no")
    finally:
        for book in books:
            book.zf.close()
    if not args.keep_blank_pictures:
        clean_converted_epub(partial)
    tidy_first_chapter(partial, answer_mode(args))
    warn_if_heading_removed(source, partial)
    os.replace(partial, output)
    print(f"Saved {output} ({os.path.getsize(output) / 1024:.0f} KB)")
    if not args.keep_pieces:
        # Only the files this command made; anything else in the folder stays, and then so does the folder.
        for leftover in pieces + [os.path.join(work, name) for name in ("piece.pdf", "partial.epub",
                                                                        "page-cover.jpg")]:
            with contextlib.suppress(OSError):
                os.remove(leftover)
        for leftover in glob.glob(os.path.join(glob.escape(work), "pages *.log")):
            with contextlib.suppress(OSError):
                os.remove(leftover)
        with contextlib.suppress(OSError):
            os.rmdir(work)
    return 0


# ---------------------------------------------------------------------------
# unlock-pdfs
# ---------------------------------------------------------------------------

UNLOCK_PDFS_HELP = r"""
unlock-pdfs: batch-create unlocked (decrypted, restriction-free) copies of PDFs.

Handles two cases:
  1. Owner-password-only PDFs (open freely, but block printing/copying/editing).
     Unlocked automatically; no password needed.
  2. PDFs with an open (user) password. You must supply the password
     (-p/--password, --password-env, --password-file, a per-file sidecar
     text file, or an interactive prompt). Give -p more than once to try a
     short chain of candidates in order, e.g. -p old -p new tries "old"
     first and "new" if that fails. This script never guesses or
     brute-forces passwords.

     By default, for a PDF named "secret.pdf" the script also looks for a
     same-name "secret.txt" next to it and tries the password(s) in that
     file first. Point it at a different extension with --sidecar-ext, or
     turn this off with --no-sidecar.

Safety guarantees:
  * Originals are never modified, unless you ask with --overwrite or --all.
  * Each output is written to a temp file, verified (opens, unencrypted, same
    page count), then atomically moved into place. A failed file never leaves
    a partial or corrupt output behind.
  * The output folder is excluded from scanning, so re-runs never re-process
    their own output.

Replacing the originals:
  --overwrite   unlock the files themselves instead of making copies
  --all         --recursive and --overwrite together: every PDF under the folder
Only locked or restricted PDFs are listed and changed. It asks once first; the answer is "no"
unless you type y. No backup is kept. A signed PDF, hidden folders and links found in folders
are left alone, and so is a file whose password you did not give.

Requirements:
    pip install pikepdf

Examples:
    python booktools.py unlock-pdfs                 # unlock every PDF in the current folder
    python booktools.py unlock-pdfs secret.pdf
    python booktools.py unlock-pdfs --all --dry-run        # what --all would change from here down
    python booktools.py unlock-pdfs my_folder --all        # asks, then replaces the locked originals
    python booktools.py unlock-pdfs C:\docs\pdfs --recursive -o C:\docs\unlocked
    python booktools.py unlock-pdfs secret.pdf -p old_password -p new_password -p backup_password
    python booktools.py unlock-pdfs "C:\docs\*.pdf" --password-env PDF_PASS
    python booktools.py unlock-pdfs folder -r --password-file known_passwords.txt --log report.csv
    python booktools.py unlock-pdfs folder --dry-run
    python booktools.py unlock-pdfs folder -r --sidecar-ext pwd   # secret.pdf -> secret.pwd
    python booktools.py unlock-pdfs folder -r --no-sidecar        # ignore any secret.txt files

Exit codes: 0 all good, 1 one or more files failed, 2 usage/setup error,
            130 interrupted (Ctrl+C).
"""


MAX_PROMPT_ATTEMPTS = 3


@dataclass
class Result:
    src: Path
    status: str          # ok | skipped | failed | dry
    detail: str
    output: Path | None = None


class NeedPassword(Exception):
    pass


# --------------------------------------------------------------------------- #
# Input discovery
# --------------------------------------------------------------------------- #
def expand_inputs(inputs):
    """Expand wildcards ourselves (Windows cmd/PowerShell don't)."""
    out = []
    for item in inputs:
        if any(c in item for c in "*?[") and not os.path.exists(item):
            matches = sorted(glob.glob(item, recursive=True))
            if not matches:
                warn(f"no files match pattern: {item}")
            out.extend(matches)
        else:
            out.append(item)
    return out


def collect_jobs(inputs, recursive: bool, out_dir, ignore=None, replacing=False):
    """Return [(pdf_path, relative_subdir)] with duplicates and output dir removed."""
    jobs, seen = [], set()

    def add(path: Path, rel: Path, root=None):
        try:
            rp = path.resolve()
        except OSError:
            return
        if rp in seen or (out_dir and out_dir in rp.parents):
            return
        if ignore and ignore.matches(path, root):
            return
        seen.add(rp)
        jobs.append((path, rel))

    for item in expand_inputs(inputs):
        p = Path(item)
        if p.is_file():
            if p.suffix.lower() == ".pdf":
                add(p, Path("."))
            else:
                warn(f"skipping (not a .pdf): {p}")
        elif p.is_dir():
            if recursive:
                def on_error(e):
                    warn(f"cannot read folder: {e}")
                for root, dirs, files in os.walk(p, onerror=on_error):
                    dirs.sort()
                    # prune the output folder so we never scan our own output
                    dirs[:] = [d for d in dirs if (Path(root) / d).resolve() != out_dir
                               and not (replacing and d.startswith("."))
                               and not (ignore and ignore.matches(Path(root) / d, p))]
                    rel = Path(root).relative_to(p)
                    for name in sorted(files):
                        if name.lower().endswith(".pdf") and not (replacing and os.path.islink(Path(root) / name)):
                            add(Path(root) / name, rel, p)
            else:
                try:
                    names = sorted(os.listdir(p))
                except OSError as e:
                    warn(f"cannot read folder {p}: {e}")
                    continue
                for name in names:
                    f = p / name
                    if name.lower().endswith(".pdf") and f.is_file() and not (replacing and f.is_symlink()):
                        add(f, Path("."), p)
        else:
            warn(f"not found: {p}")
    return jobs


# --------------------------------------------------------------------------- #
# Passwords
# --------------------------------------------------------------------------- #
def read_password_lines(path: Path) -> list:
    """One password per line from a text file. Handles BOM, CRLF, and lone-CR
    line endings; trailing spaces on a line are kept (a password can
    legitimately end in a space), only the line ending is stripped, and
    truly empty lines are skipped. A whitespace-only line is NOT empty, so
    a password that consists solely of whitespace is preserved."""
    # utf-8-sig tolerates the BOM Windows Notepad adds.
    text = path.read_text(encoding="utf-8-sig")
    # Normalise line endings ourselves instead of using str.splitlines(),
    # which also splits on \x0b, \x1c, \x85, \u2028, \u2029, etc. and would
    # silently corrupt a password containing one of those characters.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return [line for line in text.split("\n") if line]


def load_passwords(args):
    """Build the ordered list of passwords to try per file (first match wins).

    Order: each -p/--password, in the order given, then --password-env,
    then each line of --password-file. (Any per-file sidecar password is
    tried before all of these -- see sidecar_passwords().)
    """
    pwds = []
    if args.password:
        pwds.extend(args.password)
    if args.password_env:
        val = os.environ.get(args.password_env)
        if val:
            pwds.append(val)
        else:
            warn(f"environment variable {args.password_env} is not set or empty")
    if args.password_file:
        try:
            pwds.extend(read_password_lines(Path(args.password_file)))
        except (OSError, UnicodeDecodeError) as e:
            sys.exit(f"Could not read password file: {e}")
    # de-duplicate, keep order
    return list(dict.fromkeys(pwds))


def sidecar_path(src: Path, ext: str) -> Path:
    # src.with_suffix() mishandles names with dots (e.g. "v1.2.pdf" -> "v1.txt"),
    # so build the sidecar name from the full filename instead.
    return src.with_name(src.stem + "." + ext.lstrip("."))


def sidecar_passwords(src: Path, args) -> list:
    """Passwords from <same name as src>.<sidecar-ext> (default: .txt), if any.

    One password per line, so a sidecar can hold a short list of candidates
    (e.g. a couple of guesses) and not just a single password.
    """
    if args.no_sidecar:
        return []
    path = sidecar_path(src, args.sidecar_ext)
    if path.resolve() == src.resolve() or not path.is_file():
        return []
    try:
        pwds = read_password_lines(path)
    except (OSError, UnicodeDecodeError) as e:
        warn(f"cannot read password sidecar {path.name}: {e}")
        return []
    if not pwds:
        warn(f"password sidecar {path.name} is empty")
    return pwds


def open_pdf(src: Path, passwords: list, interactive: bool, **options):
    """Open src, trying no password, each candidate in `passwords`, then
    (optionally) an interactive prompt.

    Returns (pdf, how, matched_password). `matched_password` is the entry
    from `passwords` that worked, or None if no password was needed or one
    was typed at the prompt (callers that care about the typed one should
    look at `how == "entered password"` and keep track of it themselves).
    """
    try:
        return pikepdf.open(src, **options), "no password needed", None
    except pikepdf.PasswordError:
        pass

    for pw in passwords:
        try:
            return pikepdf.open(src, password=pw, **options), "supplied password", pw
        except pikepdf.PasswordError:
            continue

    if interactive:
        for _ in range(MAX_PROMPT_ATTEMPTS):
            pw = getpass.getpass(f"Password for '{src.name}' (blank to skip): ")
            if not pw:
                break
            try:
                pdf = pikepdf.open(src, password=pw, **options)
                return pdf, "entered password", pw
            except pikepdf.PasswordError:
                print("  incorrect password")
        raise NeedPassword("password required (skipped or incorrect)")

    raise NeedPassword("password required (none supplied; prompting disabled)")


# --------------------------------------------------------------------------- #
# PDF inspection
# --------------------------------------------------------------------------- #
def describe_encryption(pdf) -> str:
    if not pdf.is_encrypted:
        return "was not encrypted"
    try:
        enc = pdf.encryption
        return f"removed encryption (R{enc.R}, {enc.bits}-bit)"
    except Exception:
        return "removed encryption"


def has_signature(pdf) -> bool:
    try:
        acro = pdf.Root.get("/AcroForm")
        return acro is not None and (int(acro.get("/SigFlags", 0)) & 1) == 1
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# Output handling
# --------------------------------------------------------------------------- #
def choose_output(dst: Path, policy: str) -> Path | None:
    if not dst.exists() or policy == "overwrite":
        return dst
    if policy == "skip":
        return None
    n = 1
    while True:
        cand = dst.with_name(f"{dst.stem}_{n}{dst.suffix}")
        if not cand.exists():
            return cand
        n += 1


def locked_pdfs(jobs):
    """The jobs that would actually change: PDFs that are restricted or need a password.
    A file that cannot be read is kept too, so that it gets reported."""
    locked = []
    for src, rel in jobs:
        try:
            with pikepdf.open(src) as pdf:
                if not pdf.is_encrypted:
                    continue
        except Exception:
            pass
        locked.append((src, rel))
    return locked


def confirm_unlock(jobs, mode):
    """One question for the whole run, before protection is taken off any original."""
    count = f"{len(jobs)} PDF{'s' if len(jobs) != 1 else ''}"
    print(f"About to REMOVE protection from {count}, replacing the original files:", file=sys.stderr)
    for src, _rel in jobs[:20]:
        print(f"  {src}", file=sys.stderr)
    if len(jobs) > 20:
        print(f"  ... and {len(jobs) - 20} more (--dry-run shows them all)", file=sys.stderr)
    print("No backup is kept. Only do this with PDFs you are allowed to unlock.", file=sys.stderr)
    return ask_yes_no(f"Overwrite all {count}?", False, mode)


def save_verified(pdf, final: Path, expected_pages: int) -> None:
    """Write to a temp file, verify it, then atomically move it into place."""
    final.parent.mkdir(parents=True, exist_ok=True)
    note_old_leftovers(str(final.parent))
    fd, tmp_name = tempfile.mkstemp(prefix=".unlock_", suffix=".tmp", dir=final.parent)
    os.close(fd)
    # mkstemp creates the file with mode 0600; apply the usual default
    # (0666 & ~umask) so the output isn't unexpectedly owner-only.
    try:
        if final.is_file():                             # replacing: keep the file's own permissions
            shutil.copymode(final, tmp_name)
        else:
            current_umask = os.umask(0)
            os.umask(current_umask)
            os.chmod(tmp_name, 0o666 & ~current_umask)
    except (OSError, AttributeError):
        pass
    try:
        pdf.save(tmp_name, encryption=False, fix_metadata_version=False)   # leave XMP as is
        try:
            with pikepdf.open(tmp_name) as check:  # must open with NO password
                if check.is_encrypted:
                    raise RuntimeError("verification failed: output is still encrypted")
                if len(check.pages) != expected_pages:
                    raise RuntimeError(
                        f"verification failed: page count {len(check.pages)} != {expected_pages}"
                    )
        except pikepdf.PasswordError:
            raise RuntimeError("verification failed: output still needs a password")
        os.replace(tmp_name, final)
    except BaseException:
        try:
            os.remove(tmp_name)
        except OSError:
            pass
        raise


# --------------------------------------------------------------------------- #
# Per-file work
# --------------------------------------------------------------------------- #
def process_one(src: Path, rel: Path, args, passwords, interactive, out_dir: Path) -> Result:
    try:
        if src.stat().st_size == 0:
            return Result(src, "failed", "file is empty (0 bytes)")
    except OSError as e:
        return Result(src, "failed", f"cannot read: {e}")

    pdf = None
    try:
        # Pick the destination and check --on-exists / self-overwrite *before*
        # opening the PDF, so we never prompt for a password on a file whose
        # output would just be skipped.
        replacing = args.overwrite_originals
        if replacing:
            dst = Path(os.path.realpath(src))           # a link stays a link; the file it points to changes
        else:
            dst = choose_output(out_dir / rel / f"{src.stem}{args.suffix}.pdf", args.on_exists)
        if dst is None:
            return Result(src, "skipped", "output already exists (--on-exists skip)")
        if not replacing and dst.resolve() == src.resolve():
            return Result(src, "failed", "refusing to overwrite the original file")

        sidecar = sidecar_passwords(src, args)
        # Try this file's own sidecar password(s) first (most likely to
        # match), then the batch-wide ones. A sidecar password is never
        # added to the batch-wide list, so it can't leak into other files.
        try_order = list(dict.fromkeys(sidecar + passwords))
        try:
            # read into memory when replacing, so the file is not held open (Windows cannot replace an open file)
            pdf, how, matched = open_pdf(src, try_order, interactive,
                                         **({"allow_overwriting_input": True} if replacing else {}))
        except NeedPassword as e:
            return Result(src, "failed", str(e))
        except (pikepdf.PdfError, OSError) as e:
            return Result(src, "failed", f"cannot open: {e}")

        if how == "supplied password" and matched in sidecar:
            how = "sidecar password"
        elif how == "entered password":
            # Remember it for the rest of the batch. (An interactive password
            # can never be a duplicate: the batch list was already tried, and
            # pikepdf's password check is deterministic.)
            passwords.append(matched)

        was_encrypted = pdf.is_encrypted
        if args.skip_unencrypted and not was_encrypted:
            return Result(src, "skipped", "not encrypted (--skip-unencrypted)")

        if replacing and not was_encrypted:
            return Result(src, "skipped", "not locked, left as it is")
        note = describe_encryption(pdf)
        if replacing and has_signature(pdf):
            return Result(src, "skipped", "has a digital signature, which unlocking would break; left as it is "
                                          "(run without --overwrite or --all to make an unlocked copy)")
        if has_signature(pdf):
            note += "; WARNING: digital signature will no longer validate"
        detail = f"{note} ({how})"

        if args.dry_run:
            what = "would replace the original" if replacing else f"would write {dst}"
            return Result(src, "dry", f"{what}  [{detail}]", dst)

        try:
            save_verified(pdf, dst, len(pdf.pages))
        except (pikepdf.PdfError, OSError, RuntimeError) as e:
            return Result(src, "failed", f"cannot save: {e}")
        return Result(src, "ok", detail, dst)
    except Exception as e:  # last-resort guard: one bad file must not stop the batch
        return Result(src, "failed", f"unexpected error: {type(e).__name__}: {e}")
    finally:
        if pdf is not None:
            try:
                pdf.close()
            except Exception:
                pass


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def unlock_build_parser():
    ap = argparse.ArgumentParser(
        prog=f"{PROG} unlock-pdfs", description=UNLOCK_PDFS_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_answer_options(ap)
    ap.add_argument("inputs", nargs="*",
                    help="PDF files, folders, and/or wildcards "
                         "(default: every PDF in the current folder)")
    ap.add_argument("--all", action="store_true", dest="unlock_all",
                    help="Every PDF in the folder and all its sub-folders, replacing the originals "
                         "after asking once (the same as --recursive --overwrite)")
    ap.add_argument("--overwrite", action="store_true", dest="overwrite_originals",
                    help="Replace the originals instead of making copies; asks once first, keeps no "
                         "backup (-y typed on the command line skips the question)")
    ap.add_argument("-o", "--output", default="unlocked_pdfs",
                    help="Output folder (default: ./unlocked_pdfs)")
    ap.add_argument("-r", "--recursive", action="store_true",
                    help="Search folders recursively (subfolder layout is preserved)")
    ap.add_argument("-p", "--password", action="append", metavar="PASSWORD",
                    help="Open password to try. Repeat to try several in order, "
                         "e.g. -p first -p second -p third tries 'first'; if that's "
                         "wrong, tries 'second'; if that's wrong, tries 'third'. "
                         "Visible in process lists; prefer --password-env or "
                         "--password-file for anything sensitive.")
    ap.add_argument("--password-env", metavar="VAR",
                    help="Read an open password from this environment variable")
    ap.add_argument("--password-file", metavar="FILE",
                    help="Text file with one password per line "
                         "(passwords YOU already know, not a cracking wordlist)")
    ap.add_argument("--sidecar-ext", default="txt", metavar="EXT",
                    help="For each PDF, also try the password(s) in a same-name "
                         "file with this extension before anything else, e.g. "
                         "secret.pdf -> secret.txt (default: txt). One password "
                         "per line; a missing sidecar file is fine, it's just "
                         "skipped.")
    ap.add_argument("--no-sidecar", action="store_true",
                    help="Don't look for per-file <name>.<sidecar-ext> password files")
    ap.add_argument("--no-prompt", action="store_true",
                    help="Never ask for a password interactively (-n does the same)")
    ap.add_argument("--suffix", default="_unlocked",
                    help="Suffix added to output names (default: _unlocked)")
    ap.add_argument("--on-exists", choices=["rename", "skip", "overwrite"],
                    default="rename",
                    help="If an output file already exists (default: rename)")
    ap.add_argument("--skip-unencrypted", action="store_true",
                    help="Don't copy PDFs that aren't encrypted")
    ap.add_argument("--dry-run", action="store_true",
                    help="Show what would happen; write nothing")
    ap.add_argument("--log", metavar="CSV", help="Write a per-file CSV report")
    add_ignore_option(ap)
    add_config_options(ap)
    return ap


def write_log(path: str, results) -> None:
    try:
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(["source", "status", "output", "detail"])
            for r in results:
                w.writerow([str(r.src), r.status, str(r.output or ""), r.detail])
        print(f"Report written: {path}")
    except OSError as e:
        warn(f"could not write log file: {e}")


def unlock_pdfs_main(argv=None) -> int:
    make_console_safe()
    parser = unlock_build_parser()
    args = parse_with_settings(parser, "unlock-pdfs", argv)
    given = options_given(parser, sys.argv[1:] if argv is None else list(argv))
    replacing = args.overwrite_originals or args.unlock_all
    args.overwrite_originals = replacing
    if args.unlock_all:
        args.recursive = True
    if replacing:
        clash = [flag for flag, dest in (("-o", "output"), ("--suffix", "suffix"), ("--on-exists", "on_exists"))
                 if dest in given]
        if clash:
            parser.error(f"{clash[0]} is about copies, so it cannot be used with --overwrite or --all")
    require_pikepdf()
    no_args_given = not args.inputs
    if no_args_given:
        args.inputs = ["."]

    # Reject path separators / '..' in name components that get joined into
    # output paths, otherwise --suffix / --sidecar-ext could write outside
    # the output folder.
    for flag_name, value in (("--suffix", args.suffix),
                             ("--sidecar-ext", args.sidecar_ext)):
        if (os.sep in value
                or (os.altsep is not None and os.altsep in value)
                or ".." in value):
            parser.error(f"{flag_name} must not contain path separators or '..'")

    out_dir = None if replacing else Path(args.output).resolve()
    if not replacing and not args.suffix and not args.dry_run and args.on_exists == "overwrite":
        print("Refusing: empty --suffix with --on-exists overwrite risks overwriting "
              "originals.", file=sys.stderr)
        return 2

    ignore = Ignorer.from_args(args)
    jobs = collect_jobs(args.inputs, args.recursive, out_dir, ignore, replacing)
    ignore.report()
    if not jobs:
        print("No PDF files found.", file=sys.stderr)
        return 2

    if replacing:
        found = len(jobs)
        jobs = locked_pdfs(jobs)
        if not jobs:
            print(f"Nothing to do: none of the {found} PDF(s) found is locked or restricted.")
            return 0
        if not args.dry_run:
            mode = answer_mode(args)
            if mode == "yes" and "yes" not in given:    # "answer = yes" in a settings file is not enough here
                mode = None
            answer = confirm_unlock(jobs, mode)
            if answer is None:
                parser.error("replacing files asks first: run it in a terminal, or add -y to go ahead "
                             "without asking")
            if not answer:
                print("Stopped: nothing was changed.", file=sys.stderr)
                return 1

    if not args.dry_run and not replacing:
        try:
            out_dir.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            print(f"Cannot create output folder {out_dir}: {e}", file=sys.stderr)
            return 2

    passwords = load_passwords(args)
    interactive = (not args.no_prompt) and not args.no and sys.stdin is not None and sys.stdin.isatty()

    where = "Replacing the originals" if replacing else f"Output folder: {out_dir}"
    print(f"Found {len(jobs)} PDF(s). {where}"
          f"{'  [DRY RUN]' if args.dry_run else ''}\n")

    results: list[Result] = []
    interrupted = False
    try:
        for i, (src, rel) in enumerate(jobs, 1):
            r = process_one(src, rel, args, passwords, interactive, out_dir)
            results.append(r)
            tag = {"ok": " OK ", "skipped": "SKIP", "failed": "FAIL", "dry": "DRY "}[r.status]
            target = f" -> {r.output.name}" if r.output and r.status == "ok" else ""
            print(f"[{tag}] ({i}/{len(jobs)}) {src.name}{target}  {r.detail}")
    except KeyboardInterrupt:
        interrupted = True
        print("\nInterrupted. Finished files are kept; the file in progress was discarded.")

    ok = sum(r.status == "ok" for r in results)
    skipped = sum(r.status == "skipped" for r in results)
    failed = [r for r in results if r.status == "failed"]
    dry = sum(r.status == "dry" for r in results)
    remaining = len(jobs) - len(results)

    summary = f"\nDone. {ok} unlocked, {skipped} skipped, {len(failed)} failed"
    if dry:
        summary += f", {dry} would be processed (dry run)"
    if remaining:
        summary += f", {remaining} not processed"
    print(summary + ".")
    if failed:
        print("\nFailures:")
        for r in failed:
            print(f"  - {r.src}: {r.detail}")

    if args.log:
        write_log(args.log, results)

    if interrupted:
        return 130
    return 1 if failed else 0


# ---------------------------------------------------------------------------
# rename-epubs
# ---------------------------------------------------------------------------

RENAME_EPUBS_HELP = r"""Rename every .epub in the current directory to the title stored in its OPF.

Usage:
    python booktools.py rename-epubs                   # "Title.epub"
    python booktools.py rename-epubs --author          # "Title - Author.epub"
    python booktools.py rename-epubs --author-first    # "Author - Title.epub"
    python booktools.py rename-epubs --dry-run         # preview only (combine with any option)
    python booktools.py rename-epubs ~/books           # a folder instead of the current one

Filenames are sanitized so they are valid on both Linux and Windows.
Standard library only. Files are only renamed, never changed.
"""


NS_OPF_BRACED = "{http://www.idpf.org/2007/opf}"


# Characters illegal on Windows (superset of Linux's "/" and NUL), plus ";"
ILLEGAL = re.compile(r'[<>:"/\\|?*;\x00-\x1f\x7f]')


# Device names Windows refuses as filenames (with or without extension)
RESERVED = {"CON", "PRN", "AUX", "NUL",
            *(f"COM{i}" for i in range(1, 10)),
            *(f"LPT{i}" for i in range(1, 10))}


MAX_LEN = 150      # leaves room for ".epub" and " (n)" suffixes
MAX_FILE_BYTES = 200   # file names are limited in BYTES (usually 255), and 150 Chinese characters are 450 bytes


MAX_AUTHORS = 3    # more than this becomes "First Author et al."


def clean_text(el):
    """All text inside an element, with whitespace flattened."""
    return " ".join("".join(el.itertext()).split())


def pick_title(opf):
    """Main <dc:title>, whatever attributes the tags carry."""
    titles = []  # (id, text)
    for el in opf.iter():
        if local(el.tag) == "title":
            text = clean_text(el)
            if text:
                titles.append((el.attrib.get("id"), text))
    if not titles:
        return None

    # EPUB 3: <meta refines="#id" property="title-type">main</meta>
    main_ids = {
        el.attrib.get("refines", "").lstrip("#")
        for el in opf.iter()
        if local(el.tag) == "meta"
        and el.attrib.get("property") == "title-type"
        and (el.text or "").strip() == "main"
    }
    for tid, text in titles:
        if tid and tid in main_ids:
            return text
    return titles[0][1]  # EPUB 2 / no markers: first title wins


def pick_author(opf):
    """Author(s) from <dc:creator>, preferring ones with role 'aut'."""
    # EPUB 3 roles: <meta refines="#id" property="role">aut</meta>
    roles = {}
    for el in opf.iter():
        if local(el.tag) == "meta" and el.attrib.get("property") == "role":
            roles[el.attrib.get("refines", "").lstrip("#")] = (el.text or "").strip()

    creators = []  # (text, role)
    for el in opf.iter():
        if local(el.tag) == "creator":
            text = clean_text(el)
            if not text:
                continue
            # EPUB 2: opf:role="aut"  /  EPUB 3: refines meta above
            role = el.attrib.get(NS_OPF_BRACED + "role") or roles.get(el.attrib.get("id", ""))
            creators.append((text, role))
    if not creators:
        return None

    authors = [t for t, r in creators if r == "aut"] or [t for t, _ in creators]
    authors = list(dict.fromkeys(authors))  # drop duplicates, keep order
    if len(authors) > MAX_AUTHORS:
        return f"{authors[0]} et al."
    return ", ".join(authors)


def get_metadata(epub_path):
    """Return (title, author) from the book's OPF; either may be None."""
    with zipfile.ZipFile(epub_path) as z:
        container = parse_untrusted_xml(z.read("META-INF/container.xml"))
        opf_path = None
        for el in container.iter():
            if local(el.tag) == "rootfile":
                opf_path = unquote(el.attrib["full-path"])
                break
        if not opf_path:
            return None, None
        opf = parse_untrusted_xml(z.read(opf_path))
    return pick_title(opf), pick_author(opf)


def sanitize(name):
    name = name.replace(":", " -")        # "Title: Sub" -> "Title - Sub"
    name = ILLEGAL.sub("", name)          # drop everything else illegal
    name = BAD_NAME_CHARS.sub("", name)   # and invisible controls (a right-to-left override can fake an extension)
    name = unicodedata.normalize("NFC", name)
    name = re.sub(r"\s+", " ", name)      # collapse whitespace/newlines
    name = name.strip(" .")               # Windows disallows trailing dot/space
    name = fit_bytes(name[:MAX_LEN], MAX_FILE_BYTES).rstrip(" .")
    if name.split(".")[0].upper() in RESERVED:
        name = "_" + name
    return name


# ---- file names inside a book: the ones that only some systems can store ---------------------------------------
# A zip file will hold any name at all. Names that are fine on one system can be impossible on another: Windows
# cannot store  < > : " | ? *  or a name ending in a dot or space, or CON / NUL / COM1 ...; a Mac treats "e" +
# accent and "é" as the same name; a name may not be longer than 255 bytes; two names that differ only in capital
# letters become one file on Windows and Mac. Worst are names that climb out of the folder a book is unpacked
# into ("../x", "/x", "C:/x"). The helpers below find such names and give them a portable spelling.

BAD_NAME_CHARS = re.compile(
    "[<>:\"|?*\\\\\x00-\x1f\x7f-\x9f\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069\ufeff]")
MAX_PART_BYTES = 150        # one file or folder name; far below the 255 most systems allow, so suffixes fit


def unsafe_member_name(name):
    """True for a zip member name that could write outside the folder it is unpacked into."""
    plain = name.replace("\\", "/")
    return (plain.startswith("/") or ".." in plain.split("/") or "\x00" in name
            or re.match(r"^[A-Za-z]:", plain) is not None)


def fit_bytes(text, limit):
    """`text` cut (by whole characters, keeping a file extension) to at most `limit` bytes of UTF-8."""
    if len(text.encode("utf-8")) <= limit:
        return text
    stem, ext = posixpath.splitext(text)
    if len(ext.encode("utf-8")) > 20:
        stem, ext = text, ""
    while stem and len((stem + ext).encode("utf-8")) > limit:
        stem = stem[:-1]
    return (stem.rstrip(" .") or "_") + ext


def portable_part(part):
    """One file or folder name, spelled so that every system can store it."""
    part = BAD_NAME_CHARS.sub("_", part).rstrip(" .")
    if part.split(".")[0].strip().upper() in RESERVED:
        part = "_" + part
    return fit_bytes(part, MAX_PART_BYTES) if part else "_"


def portable_path(path):
    return "/".join(portable_part(piece) for piece in path.split("/"))


def fold_name(name):
    """What a Windows or Mac file system sees: the same name whatever the capitals or accent spelling."""
    return unicodedata.normalize("NFC", name).casefold()


def plan_portable_names(paths):
    """{old path: new path} for every path that has to change. Names that are fine keep their spelling; of two
    names that would become one file, the later one gets a number (name-2.ext)."""
    paths = list(paths)
    taken, plan = set(), {}
    for old in sorted(paths, key=lambda path: portable_path(path) != path):      # untouched names first
        new = portable_path(old)
        if fold_name(new) in taken:
            stem, ext = posixpath.splitext(new)
            number = 2
            while fold_name(f"{stem}-{number}{ext}") in taken:
                number += 1
            new = f"{stem}-{number}{ext}"
        taken.add(fold_name(new))
        if new != old:
            plan[old] = new
    return plan


_REF_ATTR = re.compile(r"""(?P<pre>\b(?:href|src|poster|data|xlink:href)\s*=\s*)(?P<q>["'])(?P<val>[^"']*)(?P=q)""", re.I)
_REF_URL = re.compile(r"""(?P<pre>\burl\(\s*)(?P<q>["']?)(?P<val>[^"')]*)(?P=q)""", re.I)
_REF_IMPORT = re.compile(r"""(?P<pre>@import\s+)(?P<q>["'])(?P<val>[^"']*)(?P=q)""", re.I)
_REF_SRCSET = re.compile(r"""(?P<pre>\bsrcset\s*=\s*)(?P<q>["'])(?P<val>[^"']*)(?P=q)""", re.I)
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")


def relink_text(text, old_here, new_here, mapping):
    """`text` (a page, style sheet, svg or package file that was at `old_here`) with every link to a file that
    moved written for the new place: `mapping` is {old path: new path} for all the files of the book."""
    folder_now = posixpath.dirname(new_here)
    folder_was = posixpath.dirname(old_here)

    def one(value):
        raw = value.strip()
        if not raw or raw.startswith(("#", "/", "data:")) or _SCHEME.match(raw):
            return None
        path, tail = re.match(r"([^?#]*)(.*)", raw, re.S).groups()
        if not path:
            return None
        written = unquote(path).replace("\\", "/")
        target = posixpath.normpath(posixpath.join(folder_was, written))
        new_target = mapping.get(target)
        if new_target is None or posixpath.normpath(posixpath.join(folder_now, written)) == new_target:
            return None                                     # not a file of this book, or still lands right
        return value.replace(raw, quote(posixpath.relpath(new_target, folder_now or ".")) + tail, 1)

    def plain(match):
        fixed = one(match.group("val"))
        return match.group(0) if fixed is None else f'{match.group("pre")}{match.group("q")}{fixed}{match.group("q")}'

    def several(match):
        pieces, changed = [], False
        for candidate in match.group("val").split(","):
            words = candidate.strip().split(None, 1)
            fixed = one(words[0]) if words else None
            if fixed is None:
                pieces.append(candidate)
            else:
                changed = True
                pieces.append(" ".join([fixed.strip()] + words[1:]))
        return (f'{match.group("pre")}{match.group("q")}{", ".join(pieces)}{match.group("q")}'
                if changed else match.group(0))

    for pattern in (_REF_ATTR, _REF_URL, _REF_IMPORT):
        text = pattern.sub(plain, text)
    return _REF_SRCSET.sub(several, text)


def epub_name_plan(names, opf_path):
    """{old member name: new member name} for a book's files. The mimetype file, META-INF and the package file are
    never renamed (readers look for them by name), and names that climb out of the book are not kept at all."""
    keep = {"mimetype", opf_path}
    names = [n for n in names if not n.endswith("/") and not unsafe_member_name(n)]
    plan = plan_portable_names(names)
    return {old: new for old, new in plan.items() if old not in keep and not old.startswith("META-INF/")}


def build_stem(title, author, mode):
    """Combine title/author per mode: 'title', 'author', or 'author-first'."""
    title = sanitize(title) if title else ""
    author = sanitize(author) if author else ""
    if not title:
        return ""
    if mode == "title" or not author:
        return title
    parts = [title, author] if mode == "author" else [author, title]
    return sanitize(" - ".join(parts))   # re-check combined length / edge cases


def unique_path(folder, stem, taken):
    """Pick a name that doesn't clash (case-insensitively, for Windows)."""
    candidate, n = f"{stem}.epub", 2
    while fold_name(candidate) in taken:
        candidate = f"{stem} ({n}).epub"
        n += 1
    return folder / candidate


def build_rename_epubs_parser():
    """The command line of rename-epubs (also used to build the settings file)."""
    parser = argparse.ArgumentParser(prog=f"{PROG} rename-epubs", description=RENAME_EPUBS_HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    add_answer_options(parser, asks=False)
    parser.add_argument("folder", nargs="?", default=".",
                        help="folder with the .epub files (default: the current folder)")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--author", action="store_true", help='name files "Title - Author.epub"')
    group.add_argument("--author-first", action="store_true", help='name files "Author - Title.epub"')
    parser.add_argument("-o", "--output", metavar="FOLDER",
                        help="do not rename the files: save copies with the new names in this folder (created if "
                             "needed) and leave the originals as they are")
    parser.add_argument("--dry-run", action="store_true", help="preview only; rename nothing")
    add_ignore_option(parser)
    add_config_options(parser)
    return parser


def rename_epubs_main(argv=None):
    parser = build_rename_epubs_parser()
    args = parse_with_settings(parser, "rename-epubs", argv)
    dry_run = args.dry_run
    mode = "author-first" if args.author_first else "author" if args.author else "title"

    folder = Path(args.folder).resolve()
    if not folder.is_dir():
        print(f"error: not a folder: {folder}", file=sys.stderr)
        return 2
    ignore = Ignorer.from_args(args)
    epubs = sorted(p for p in folder.iterdir()
                   if p.is_file() and p.suffix.lower() == ".epub" and not ignore.matches(p, folder))
    ignore.report()
    if not epubs:
        print("No .epub files found in", folder)
        return 0

    target_folder = Path(args.output).resolve() if args.output else folder
    copying = target_folder != folder
    if copying and not dry_run:
        try:
            target_folder.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            print(f"error: cannot create {target_folder}: {e.strerror or e}", file=sys.stderr)
            return 2
    taken = {fold_name(p.name) for p in epubs} if not copying else (
        {fold_name(p.name) for p in target_folder.glob("*")} if target_folder.is_dir() else set())
    renamed = failed = 0
    for path in epubs:
        try:
            title, author = get_metadata(path)
        except (KeyError, ET.ParseError, *ZIP_READ_ERRORS) as e:
            print(f"SKIP  {path.name}: unreadable ({e})")
            continue

        stem = build_stem(title, author, mode)
        if not stem:
            print(f"SKIP  {path.name}: no usable title")
            continue
        if path.name == f"{stem}.epub" and not copying:
            print(f"OK    {path.name}: already named correctly")
            continue

        if not copying:
            taken.discard(fold_name(path.name))
        target = unique_path(target_folder, stem, taken)
        taken.add(fold_name(target.name))

        verb = "COPY" if copying else "RENAME"
        print(f"{'WOULD ' if dry_run else ''}{verb}  {path.name}  ->  {target.name}")
        if not dry_run:
            try:
                if copying:
                    shutil.copy2(path, target)
                else:
                    path.rename(target)
            except OSError as e:
                print(f"FAIL  {path.name}: cannot {'copy' if copying else 'rename'} ({e})")
                taken.discard(fold_name(target.name))
                if not copying:
                    taken.add(fold_name(path.name))
                failed += 1
                continue
        renamed += 1

    print(f"\n{renamed} file(s) {'would be ' if dry_run else ''}{'copied to ' + str(target_folder) if copying else 'renamed'}.")
    return 1 if failed else 0


# ---------------------------------------------------------------------------
# serve
# ---------------------------------------------------------------------------

# This section is the single-file server from github.com/official-kandoamoa/epub-server
# (MIT License, Copyright (c) 2026 official-kandoamoa), with five names changed so they do not clash
# with the rest of this file: Book -> ServedBook, open_source -> open_book_source,
# parse_xml -> parse_untrusted_xml, warn -> serve_warn, main -> serve_main.

SERVE_HELP = r"""serve: serve an EPUB as a local website so you can read it in a browser.

Stdlib only - no pip installs needed, works anywhere Python does (including
Termux). Reads the epub's own container.xml to find the OPF file, whatever
it's actually named, and always serves text with an explicit UTF-8 charset
so accented characters, curly quotes, CJK, emoji, etc. don't turn into
mojibake, no matter what encoding the original files were authored in.

Aims to support "all kinds" of epub in the wild, not just tidy ones:
  - EPUB2 (toc.ncx) and EPUB3 (nav.xhtml) table of contents, nested, with a
    heuristic per-chapter fallback when neither is present or parseable.
  - Cover image, on the index page, from either EPUB3 or EPUB2 metadata.
  - Multiple authors, right-to-left languages.
  - Percent-encoded / oddly-normalized / legacy-CP437 filenames inside the
    zip, which real-world epubs from a variety of tools do use.
  - Embedded fonts obfuscated with the standard IDPF or Adobe schemes are
    de-obfuscated on the fly, so custom typefaces actually render.
  - Genuine DRM (anything else listed in encryption.xml) is detected and
    reported clearly instead of being served as garbage or crashing - this
    tool does not attempt to circumvent real content-protection schemes.

Works on a raw .epub file, or a folder you already extracted one into.

It can also host PDFs: point it at a single .pdf, or at a folder of PDFs (searched
recursively) and it serves a library page plus an in-browser viewer. PDFs are
streamed straight from disk with HTTP Range support, so big files open quickly
and the browser can jump around in them without downloading everything first.

Usage:
    python booktools.py serve book.epub
    python booktools.py serve book.epub --port 9000
    python booktools.py serve ./already-extracted-folder
    python booktools.py serve paper.pdf
    python booktools.py serve ./folder-of-pdfs
"""


CONTAINER_NS = {'c': 'urn:oasis:names:tc:opendocument:xmlns:container'}


OPF_NS = {'opf': 'http://www.idpf.org/2007/opf'}


DC_NS = {'dc': 'http://purl.org/dc/elements/1.1/'}


XHTML_NS_URI = 'http://www.w3.org/1999/xhtml'


EPUB_OPS_NS_URI = 'http://www.idpf.org/2007/ops'


NCX_NS_URI = 'http://www.daisy.org/z3986/2005/ncx/'


XML_ENC_NS_URI = 'http://www.w3.org/2001/04/xmlenc#'


TAG_RE = re.compile(r'<[^<>]*>')


XML_DECL_RE = re.compile(r'^\s*<\?xml[^>]*\?>\s*')


# Everything below that looks through a chapter's markup is written to take time proportional
# to the chapter's size, whatever it contains. A pattern like `<!--.*?-->` is not: given a
# file with thousands of unterminated `<!--`, each one rescans the rest of the file, so a
# few hundred KB of hostile markup can freeze the (single-threaded-in-practice) server for
# minutes. So the openers are matched with patterns that cannot run past the next `<` or `>`,
# and the closers are looked for with one forward search that, on failure, ends the work.
_SKIP_START_RE = re.compile(r'<!--|<!\[CDATA\[|<(script|style)\b[^<>]*>', re.IGNORECASE)


_COMMENT_CDATA_START_RE = re.compile(r'<!--|<!\[CDATA\[')


_SKIP_END_RES = {
    '<!--': re.compile(r'-->'),
    '<![cdata[': re.compile(r'\]\]>'),
    'script': re.compile(r'</script\s*>', re.IGNORECASE),
    'style': re.compile(r'</style\s*>', re.IGNORECASE),
}


_OPEN_TAG_RES = {
    name: re.compile(rf'<{name}\b[^<>]*>', re.IGNORECASE) for name in ('title', 'h1', 'body')
}


_CLOSE_TAG_RES = {name: re.compile(rf'</{name}\s*>', re.IGNORECASE) for name in ('title', 'h1')}


# Only the start of a chapter is searched for its title.
TITLE_SCAN_CHARS = 256 * 1024


IDPF_FONT_ALG = 'http://www.idpf.org/2008/embedding'


ADOBE_FONT_ALG = 'http://ns.adobe.com/pdf/enc#RC'


FONT_OBFUSCATION_WINDOWS = {IDPF_FONT_ALG: 1040, ADOBE_FONT_ALG: 1024}


RTL_LANGUAGES = {'ar', 'he', 'fa', 'ur', 'yi', 'ps', 'sd', 'dv', 'ckb', 'syr'}


# Resource handling. Chapters, stylesheets and the book's metadata files are read fully into
# memory (and the cap below stops a hostile or corrupt entry from exhausting it); anything
# bigger than STREAM_THRESHOLD that isn't text - and all audio/video - is streamed in chunks
# instead, with Range support so media can seek.
MAX_INMEMORY_BYTES = 32 * 1024 * 1024


# A table of contents nested deeper than this is cut off there (real ones are 2-4 levels), so
# a hostile one can't exhaust the interpreter's recursion limit while it is parsed and drawn.
MAX_TOC_DEPTH = 32


STREAM_THRESHOLD = 4 * 1024 * 1024


STREAM_CHUNK = 64 * 1024


CHAPTER_CACHE_BYTES = 32 * 1024 * 1024


TEXT_DOC_EXTS = ('.xhtml', '.html', '.htm')


# Bump when the way chapters are processed changes, so browsers drop their cached copies.
ETAG_SALT = 'e2'


# A request for a PDF the last scan did not find triggers a rescan (the file may have been added
# since), but at most this often: walking a big folder for every bad URL would let anyone who can
# reach the port keep the server busy. The library and viewer pages always rescan.
PDF_RESCAN_MIN_INTERVAL = 1.0  # seconds


def build_csp(allow_scripts=False, allow_remote=False):
    """The Content-Security-Policy sent with every EPUB response.

    A book is untrusted content served from your own machine, so by default it may not run
    scripts and may only load things from the book itself (or inline `data:` URLs): no
    tracking pixels, remote fonts or stylesheets, no forms, no framing by other sites.
    --allow-scripts and --allow-remote relax that for a book you trust."""
    remote = ' https:' if allow_remote else ''
    scripts = ("'self' 'unsafe-inline' 'unsafe-eval'" + remote) if allow_scripts else "'none'"
    return '; '.join(
        [
            f"default-src 'self' data:{remote}",
            f"style-src 'self' 'unsafe-inline'{remote}",
            f'script-src {scripts}',
            "object-src 'self'",
            "base-uri 'self'",
            "form-action 'none'",
            "frame-ancestors 'none'",
        ]
    )


LOOPBACK_NAMES = {'localhost', '127.0.0.1', '::1'}


def allowed_host_names(bind_host):
    """The Host header values to accept when listening on a loopback address, else None.

    A web page can point its own domain name at 127.0.0.1 ("DNS rebinding") and then read
    whatever is served here as if it were its own site. Browsers still send that page's
    domain in the Host header, so refusing anything that isn't a loopback name stops it."""
    if bind_host in LOOPBACK_NAMES or bind_host.startswith('127.'):
        return LOOPBACK_NAMES | {bind_host}
    return None


def host_header_name(value):
    """The host part of a Host header: no port, no brackets, lower case, no trailing dot."""
    value = value.strip().lower()
    if value.startswith('['):
        return value[1 : value.find(']')] if ']' in value else value
    return value.rsplit(':', 1)[0].rstrip('.') if value.count(':') == 1 else value.rstrip('.')


for ext, ctype in [
    ('.woff2', 'font/woff2'),
    ('.woff', 'font/woff'),
    ('.ttf', 'font/ttf'),
    ('.otf', 'font/otf'),
]:
    mimetypes.add_type(ctype, ext)


def serve_warn(message):
    """Report something that went wrong but isn't fatal, instead of hiding it."""
    print(f'warning: {message}', file=sys.stderr)


class ResourceTooLargeError(Exception):
    def __init__(self, name, size, limit):
        super().__init__(f'{name} is {size} bytes, over the {limit}-byte in-memory limit')
        self.name, self.size, self.limit = name, size, limit


class UnsupportedContentError(Exception):
    """An entry this tool can't read (a password-protected zip entry, an unsupported
    compression method), as opposed to one that is missing or DRM-protected."""

    def __init__(self, name, reason):
        super().__init__(f'{name}: {reason}')
        self.name, self.reason = name, reason


def _check_size(name, size):
    if size > MAX_INMEMORY_BYTES:
        raise ResourceTooLargeError(name, size, MAX_INMEMORY_BYTES)


class _LockedReader:
    """An open zip entry whose reads wait for the ZipSource lock.

    Python 3.8's zipfile checks "does this entry overlap the next one?" with the position of the one file
    shared by every open entry. While another thread was still streaming from the same book, that position was
    wrong, and a good file was reported as a zip bomb (a 500 error, about one run in five under 60 simultaneous
    requests). Taking the same lock for every read, not just for opening, keeps the position consistent."""

    def __init__(self, entry, lock):
        self._entry = entry
        self._lock = lock

    def read(self, *args):
        with self._lock:
            return self._entry.read(*args)

    def read1(self, *args):
        with self._lock:
            return self._entry.read1(*args)

    def readinto(self, buffer):
        with self._lock:
            return self._entry.readinto(buffer)

    def seek(self, *args):
        with self._lock:
            return self._entry.seek(*args)

    def close(self):
        with self._lock:
            self._entry.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self.close()

    def __getattr__(self, name):                # anything else (readable, closed, name, ...) is passed on
        return getattr(self._entry, name)


class ZipSource:
    """Reads epub content directly from the .epub zip - no extraction."""

    def __init__(self, path):
        self._zf = zipfile.ZipFile(path)
        self._lock = threading.Lock()
        # Indexes for _find_alt_name, built once so a request for a name that isn't there
        # costs a dictionary lookup rather than a pass over every entry in the book.
        self._by_nfc, self._by_cp437 = {}, {}
        for n in self._zf.namelist():
            self._by_nfc.setdefault(unicodedata.normalize('NFC', n), n)
            try:
                self._by_cp437.setdefault(n.encode('cp437'), n)
            except UnicodeEncodeError:
                pass

    def _resolve(self, name):
        """The ZipInfo for `name`, tolerating odd Unicode normalization / legacy encodings."""
        try:
            return self._zf.getinfo(name)
        except KeyError:
            alt = self._find_alt_name(name)
            if alt is None:
                raise
            return self._zf.getinfo(alt)

    def exists(self, name):
        with self._lock:
            try:
                self._resolve(name)
            except KeyError:
                return False
            return True

    @staticmethod
    def _unsupported(name, exc):
        """The error for an entry the zip library can't open, in plain words."""
        if isinstance(exc, NotImplementedError):
            return UnsupportedContentError(name, f'unsupported zip compression ({exc})')
        return UnsupportedContentError(name, 'password-protected zip entry')

    def read(self, name):
        """The whole entry as bytes (refuses entries bigger than MAX_INMEMORY_BYTES).

        The size recorded in the zip's directory is only a first, cheap check: a hostile
        file can understate it. ZipFile.read() would still inflate the entry's real size
        in one go, so the entry is read through a bounded read instead, which can never
        produce more than the cap (plus one byte, to notice an entry that is over it)."""
        with self._lock:
            info = self._resolve(name)
            _check_size(name, info.file_size)
            try:
                with self._zf.open(info) as f:
                    data = f.read(MAX_INMEMORY_BYTES + 1)
            except (NotImplementedError, RuntimeError) as exc:  # RuntimeError: encrypted
                raise self._unsupported(name, exc) from exc
        _check_size(name, len(data))
        return data

    def open(self, name):
        """Open an entry for streaming: (file object, size, validator).

        Nothing is loaded up front, so this is safe for very large entries. The
        validator changes whenever the entry's content does (used for ETags)."""
        with self._lock:
            info = self._resolve(name)
            try:
                f = self._zf.open(info)
            except (NotImplementedError, RuntimeError) as exc:
                raise self._unsupported(name, exc) from exc
        return _LockedReader(f, self._lock), info.file_size, f'{info.CRC:08x}-{info.file_size:x}'

    def canonical(self, name):
        """The name `name` is really stored under (reads tolerate Unicode-normalization and
        legacy-encoding spelling differences), or `name` itself if there is no such entry."""
        with self._lock:
            try:
                return self._resolve(name).filename
            except KeyError:
                return name

    def list_names(self):
        """Every file entry (not folders)."""
        with self._lock:
            return [n for n in self._zf.namelist() if not n.endswith('/')]

    def find_opf_names(self):
        """Every .opf entry, shallowest first (the fallback when container.xml is no help)."""
        with self._lock:
            names = [n for n in self._zf.namelist() if n.lower().endswith('.opf')]
        return sorted(names, key=lambda n: (n.count('/'), n.lower()))

    def _find_alt_name(self, name):
        alt = self._by_nfc.get(unicodedata.normalize('NFC', name))
        if alt is not None:
            return alt
        try:
            return self._by_cp437.get(name.encode('utf-8', 'surrogateescape'))
        except UnicodeEncodeError:
            return None


class DirSource:
    """Reads epub content from an already-extracted folder."""

    def __init__(self, path):
        self._root = Path(path).resolve()

    def _locate(self, name):
        """Find the regular file for `name` inside the root: (path, stat result)."""
        last_exc = None
        for candidate in self._candidates(name):
            # Hidden files and folders (.git, .env, ...) are never part of a book, and
            # '..' starts with a dot too: neither is ever served.
            if any(part.startswith('.') for part in candidate.split('/')):
                continue
            try:
                p = (self._root / candidate).resolve()
                if self._root != p and self._root not in p.parents:
                    continue  # path escaped the root - never follow it
                # A symlink can lead into a hidden folder under a name that is not hidden
                # ("visible" -> ".git"); judge the place the file really is, too.
                if any(part.startswith('.') for part in p.relative_to(self._root).parts):
                    continue
                st = p.stat()
                if stat.S_ISREG(st.st_mode):
                    return p, st
            except (OSError, ValueError) as exc:  # ValueError: e.g. NUL byte in a crafted URL
                last_exc = exc
        raise FileNotFoundError(name) from last_exc

    def exists(self, name):
        try:
            self._locate(name)
        except FileNotFoundError:
            return False
        return True

    def read(self, name):
        """The whole file as bytes (refuses files bigger than MAX_INMEMORY_BYTES)."""
        p, st = self._locate(name)
        _check_size(name, st.st_size)
        try:
            return p.read_bytes()
        except OSError as exc:
            raise FileNotFoundError(name) from exc

    def open(self, name):
        """Open a file for streaming: (file object, size, validator)."""
        p, st = self._locate(name)
        try:
            f = open(p, 'rb')
        except OSError as exc:
            raise FileNotFoundError(name) from exc
        return f, st.st_size, f'{st.st_mtime_ns:x}-{st.st_size:x}'

    def list_names(self, limit=50000):
        """Every regular file inside the folder (hidden folders and files skipped)."""
        names = []
        for dirpath, dirnames, filenames in os.walk(self._root):
            dirnames[:] = [d for d in dirnames if not d.startswith('.')]
            for f in filenames:
                rel = Path(dirpath, f).relative_to(self._root).as_posix()
                if not f.startswith('.') and self.exists(rel):
                    names.append(rel)
            if len(names) > limit:
                break
        return names

    def find_opf_names(self, limit=20000):
        """Every .opf file in the folder (hidden folders skipped), shallowest first."""
        found, seen = [], 0
        for dirpath, dirnames, filenames in os.walk(self._root):
            dirnames[:] = [d for d in dirnames if not d.startswith('.')]
            for f in filenames:
                seen += 1
                if f.lower().endswith('.opf') and not f.startswith('.'):
                    rel = Path(dirpath, f).relative_to(self._root).as_posix()
                    if self.exists(rel):  # regular file inside the root, not a symlink escape
                        found.append(rel)
            if seen > limit:
                break
        return sorted(found, key=lambda n: (n.count('/'), n.lower()))

    @staticmethod
    def canonical(name):
        return name

    @staticmethod
    def _candidates(name):
        seen = set()
        for form in (name, unicodedata.normalize('NFC', name), unicodedata.normalize('NFD', name)):
            if form not in seen:
                seen.add(form)
                yield form


def open_book_source(path):
    path = Path(path)
    source = DirSource(path) if path.is_dir() else ZipSource(path)
    source.label = (
        path.name if path.is_dir() else path.stem
    )  # used as the title of a book with no OPF
    return source


def sniff_text(raw):
    """Decode text while honoring declared encodings, with safe fallbacks."""
    # The 'utf-16' codec reads the BOM to pick the byte order *and* consumes it; 'utf-16-le'/'-be'
    # would leave a U+FEFF at the start of the text, which stops the leading <?xml ...?>
    # declaration from being recognised and stripped (so the chapter fell back to HTML mode).
    for bom, enc in (
        (b'\xef\xbb\xbf', 'utf-8-sig'),
        (b'\xff\xfe', 'utf-16'),
        (b'\xfe\xff', 'utf-16'),
    ):
        if raw.startswith(bom):
            return raw.decode(enc, errors='replace')
    head = raw[:1024].decode('ascii', errors='ignore')
    m = (
        re.search(r'encoding=["\']([\w-]+)["\']', head, re.IGNORECASE)
        or re.search(r'@charset\s+["\']([\w-]+)["\']', head, re.IGNORECASE)
        or re.search(r'charset=["\']?([\w-]+)', head, re.IGNORECASE)
    )
    seen, encodings = set(), []
    for enc in (m.group(1) if m else None, 'utf-8'):
        if enc and enc.lower() not in seen:
            seen.add(enc.lower())
            encodings.append(enc)
    for enc in encodings:
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode('latin-1')


def display_text(text):
    """`text` made safe to put in a page: a file name whose bytes are not valid UTF-8 is read
    by Python as lone surrogate characters, which cannot be encoded into a response; they are
    shown as U+FFFD (the replacement character) instead."""
    try:
        return text.encode('utf-8', 'surrogateescape').decode('utf-8', 'replace')
    except UnicodeEncodeError:  # a lone surrogate that did not come from an undecodable byte
        return text.encode('utf-8', 'replace').decode('utf-8')


def resolve_href(href, base_dir):
    href = unquote(href).replace('\\', '/')
    path_part, _, frag = href.partition('#')
    if not path_part:
        return '', frag
    full = posixpath.join(base_dir, path_part) if base_dir else path_part
    # EPUB paths are package-relative; a leading slash (seen in some encryption.xml
    # URIs and OPF hrefs) is noise and would otherwise never match zip/folder entries.
    return posixpath.normpath(full).lstrip('/'), frag


def is_rtl_language(lang):
    return bool(lang and lang.split('-')[0].strip().lower() in RTL_LANGUAGES)


def skipped_spans(text, comments_only=False):
    """(start, end) spans of the comments, CDATA sections and - unless `comments_only` -
    <script>/<style> blocks in `text`, in order. Something never closed runs to the end of
    the text, which is how a browser treats it. Time is linear in len(text)."""
    start_re = _COMMENT_CDATA_START_RE if comments_only else _SKIP_START_RE
    spans, pos = [], 0
    while True:
        m = start_re.search(text, pos)
        if m is None:
            return spans
        token = m.group(0)
        if token.startswith('<!--'):
            end_re = _SKIP_END_RES['<!--']
        elif token.startswith('<!['):  # CDATA
            end_re = _SKIP_END_RES['<![cdata[']
        elif token.endswith('/>'):  # <script src="x"/>: nothing between the tags to skip
            spans.append(m.span())
            pos = m.end()
            continue
        else:
            end_re = _SKIP_END_RES[m.group(1).lower()]
        end = end_re.search(text, m.end())
        if end is None:
            spans.append((m.start(), len(text)))
            return spans
        spans.append((m.start(), end.end()))
        pos = end.end()


def _inside(spans, pos):
    i = bisect.bisect_right(spans, (pos, float('inf'))) - 1
    return i >= 0 and pos < spans[i][1]


def first_real_tag(text, name, spans=None):
    """The match for the first opening <name ...> that isn't inside a comment, CDATA section
    or <script>/<style> block - or None."""
    spans = skipped_spans(text) if spans is None else spans
    pos = 0
    while True:
        m = _OPEN_TAG_RES[name].search(text, pos)
        if m is None:
            return None
        if not _inside(spans, m.start()):
            return m
        pos = m.end()


def first_real_element_text(text, name):
    """The markup between the first real <name> and its closing tag, or None."""
    spans = skipped_spans(text)
    m = first_real_tag(text, name, spans)
    if m is None or m.group(0).endswith('/>'):
        return None
    end = _CLOSE_TAG_RES[name].search(text, m.end())
    return text[m.end() : end.start()] if end else None


_ENTITY_DECL_SIGNATURES = tuple(
    '<!ENTITY'.encode(enc) for enc in ('ascii', 'utf-16-le', 'utf-16-be')
)


def _has_entity_declaration(data):
    if isinstance(data, str):
        return '<!ENTITY' in data
    return any(sig in data for sig in _ENTITY_DECL_SIGNATURES)


LOOSE_PAGE_EXTENSIONS = ('.html', '.htm', '.xhtml')


def natural_sort_key(name):
    """Sort by name with numbers in order: page2 before page10, case-insensitive."""
    return [int(t) if t.isdecimal() else t for t in re.split(r'(\d+)', name.lower())] + [name]


def parse_untrusted_xml(data):
    """ET.fromstring for files that come out of an untrusted book.

    Documents that declare their own entities are refused: that is the way to build a
    "billion laughs" file (a few hundred bytes that expand to gigabytes). Current versions
    of expat defend against it too, but this runs on whatever Python the user has. Real
    books don't declare entities - a DOCTYPE that merely points at the XHTML DTD is fine."""
    if _has_entity_declaration(data):
        raise ET.ParseError('entity declarations (<!ENTITY ...>) are not allowed')
    return ET.fromstring(data)  # nosec B314 - entity declarations were refused just above


def _find_child(el, name, ns_uri):
    found = el.find(f'{{{ns_uri}}}{name}')
    return found if found is not None else el.find(name)


def _find_children(el, name, ns_uri):
    found = el.findall(f'{{{ns_uri}}}{name}')
    return found if found else el.findall(name)


def _find_descendants(el, name, ns_uri):
    found = el.findall(f'.//{{{ns_uri}}}{name}')
    return found if found else el.findall(f'.//{name}')


def _idpf_font_key(identifier):
    cleaned = ''.join(c for c in identifier if c not in ' \t\r\n')
    return sha1_for_labels(cleaned.encode('utf-8')).digest()


def _adobe_font_key(identifier):
    hex_digits = ''.join(c for c in identifier if c in '0123456789abcdefABCDEF')
    try:
        return bytes.fromhex(hex_digits[:32])
    except ValueError:
        return None


def deobfuscate_font(data, algorithm, identifier):
    window = FONT_OBFUSCATION_WINDOWS.get(algorithm)
    if window is None or not identifier:
        return data
    key = _idpf_font_key(identifier) if algorithm == IDPF_FONT_ALG else _adobe_font_key(identifier)
    if not key:
        return data
    out = bytearray(data)
    for i in range(min(window, len(data))):
        out[i] ^= key[i % len(key)]
    return bytes(out)


@dataclass
class ManifestItem:
    id: str
    href: str
    media_type: str
    properties: frozenset


@dataclass
class TocEntry:
    title: str
    path: str
    fragment: str
    children: list = field(default_factory=list)


class DrmProtectedError(Exception):
    def __init__(self, path, algorithm):
        super().__init__(f'{path} is DRM-protected (algorithm: {algorithm})')
        self.path, self.algorithm = path, algorithm


class ServedBook:
    def __init__(self, source):
        self.source = source
        self.opf_dir, self.opf_path = self._find_opf()
        if self.opf_path is not None:  # a loose folder of pages was never meant to be an EPUB
            self._check_mimetype_entry()
        if self.opf_path is None:
            self._parse_loose_pages()
        else:
            self._parse_opf()
        obfuscated, drm = self._parse_encryption()
        # Keyed by canonical name, so asking for a protected file under a different (but
        # equivalent) Unicode spelling can't slip past the DRM check or skip de-obfuscation.
        self.obfuscated_fonts = {self._key(p): alg for p, alg in obfuscated.items()}
        self.drm_paths = {self._key(p): alg for p, alg in drm.items()}
        self.has_drm = bool(self.drm_paths)
        self._cover_value = False           # worked out on first use: finding it may read a page or two
        if self._cover_candidate and not self.source.exists(self._cover_candidate):
            serve_warn(f'the book declares a cover image that is missing: {self._cover_candidate}')
        self._titles = {}  # chapter path -> title, filled in on demand by title_for()
        # Precompute once: make_nav_bar used to re-canonicalize the whole spine on every chapter.
        self._spine_keys = [self._key(p) for p in self.spine]
        # What a served page depends on besides its own bytes: the nav bar shows where the
        # chapter sits in this book's spine. Part of the ETag of every page, so a browser that
        # kept a page of one book is never told it is still good for a different book.
        spine_text = '\0'.join(self._spine_keys).encode('utf-8', 'replace')
        self.page_token = sha1_for_labels(spine_text).hexdigest()[:10]
        try:
            self.toc = self._build_toc()
        except Exception as exc:
            serve_warn(
                f'could not read the table of contents ({type(exc).__name__}: {exc}); '
                'showing a plain chapter list instead'
            )
            self.toc = []

    def _find_opf(self):
        """Where the package (.opf) file is: (its folder, its path).

        container.xml is the proper source. If it is missing, unreadable, or points at a
        file that isn't there, look for an .opf file directly (and say so). If there is
        none at all, this isn't a usable book."""
        problem = None
        try:
            root = parse_untrusted_xml(self.source.read('META-INF/container.xml'))
        except (KeyError, FileNotFoundError):
            problem = 'META-INF/container.xml is missing'
        except Exception as exc:  # unparseable, too large, entity declarations...
            problem = f'META-INF/container.xml is unusable ({printable(str(exc))})'
        else:
            for rootfile in root.findall('.//c:rootfile', CONTAINER_NS):
                href = rootfile.get('full-path')
                if not href:
                    continue
                full_path, _ = resolve_href(href, '')
                if self.source.exists(full_path):
                    return posixpath.dirname(full_path), full_path
            problem = 'META-INF/container.xml does not point to a package file that exists'
        candidates = self.source.find_opf_names()
        if not candidates:
            self._opf_problem = f'{problem}, and no .opf package file was found'
            return '', None
        full_path = candidates[0]
        serve_warn(f'{problem}; using {full_path} instead')
        return posixpath.dirname(full_path), full_path

    def _check_mimetype_entry(self):
        """Some readers refuse an EPUB whose 'mimetype' entry is missing or wrong; this one
        doesn't, but the book's author would want to know."""
        try:
            declared = self.source.read('mimetype').strip()
        except (KeyError, FileNotFoundError, UnsupportedContentError, ResourceTooLargeError):
            serve_warn("the book has no 'mimetype' file; strict EPUB readers may refuse it")
            return
        except (zipfile.BadZipFile, zlib.error) as exc:
            serve_warn(f"the book's 'mimetype' file is damaged in the zip ({exc}); skipping that check")
            return
        if declared != b'application/epub+zip':
            serve_warn(
                "the book's 'mimetype' file does not say application/epub+zip; strict readers may refuse it"
            )

    def _check_package_compatibility(self, root, manifest, spine):
        """Warn about things that are legal but won't look or work as the author intended here."""
        version = (root.get('version') or '').strip()
        if not version:
            serve_warn('the package file declares no EPUB version; assuming it is EPUB 2 or 3')
        elif version.split('.')[0] not in ('2', '3'):
            serve_warn(
                f'EPUB version {version} is not one this tool knows (2.x and 3.x); '
                'some features may not display'
            )
        for meta in root.findall('.//opf:metadata/opf:meta', OPF_NS):
            if (
                meta.get('property') == 'rendition:layout'
                and (meta.text or '').strip() == 'pre-paginated'
            ):
                serve_warn(
                    'this is a fixed-layout book: pages are positioned exactly, so the reading '
                    'bar may overlap content and text may not reflow'
                )
                break
        by_path = {mi.href: mi for mi in manifest.values()}
        odd = [
            p
            for p in spine
            if by_path.get(p)
            and not by_path[p].media_type.startswith(
                ('application/xhtml', 'text/html', 'text/x-oeb1-document', 'application/x-dtbook')
            )
        ]
        if odd:
            serve_warn(
                f'{len(odd)} reading-order item(s) are not HTML pages (images or SVG, for '
                f'example, such as {odd[0]}); they are served as they are, without the reading bar'
            )

    def _parse_loose_pages(self):
        """No package file at all: serve every .html/.htm/.xhtml file, sorted by name.

        There is no metadata, manifest or table of contents, so the title is the file or
        folder name, and the contents page is a flat list of the pages' own titles."""
        pages = sorted(
            (
                n
                for n in self.source.list_names()
                if n.lower().endswith(LOOSE_PAGE_EXTENSIONS) and not n.startswith('META-INF/')
            ),
            key=natural_sort_key,
        )
        if not pages:
            raise ValueError(
                f'{self._opf_problem}, and no .html/.htm/.xhtml pages were found - '
                'not a valid EPUB'
            )
        serve_warn(f'{self._opf_problem}; listing the {len(pages)} HTML page(s) by name instead')
        self.title = display_text(getattr(self.source, 'label', '')) or 'Untitled'
        self.authors, self.language, self.identifier = [], None, None
        self.manifest, self.spine, self._toc_ref, self._cover_candidate = {}, pages, None, None

    def _parse_opf(self):
        root = parse_untrusted_xml(self.source.read(self.opf_path))

        def texts(tag):
            return [
                el.text.strip()
                for el in root.findall(f'.//dc:{tag}', DC_NS)
                if el.text and el.text.strip()
            ]

        titles, languages = texts('title'), texts('language')
        unique_ref, identifier = root.get('unique-identifier'), None
        for el in root.findall('.//dc:identifier', DC_NS):
            if el.text and el.text.strip():
                if identifier is None or (unique_ref and el.get('id') == unique_ref):
                    identifier = el.text.strip()
        manifest = {}
        for item in root.findall('.//opf:manifest/opf:item', OPF_NS):
            href, item_id = item.get('href'), item.get('id')
            if href and item_id:
                path, _ = resolve_href(href, self.opf_dir)
                manifest[item_id] = ManifestItem(
                    item_id,
                    path,
                    item.get('media-type', ''),
                    frozenset((item.get('properties') or '').split()),
                )
        spine_el, spine = root.find('.//opf:spine', OPF_NS), []
        if spine_el is not None:
            for itemref in spine_el.findall('opf:itemref', OPF_NS):
                mi = manifest.get(itemref.get('idref'))
                if mi and mi.href:
                    spine.append(mi.href)
        toc_ref = None
        nav_item = next((mi for mi in manifest.values() if 'nav' in mi.properties), None)
        if nav_item:
            toc_ref = ('nav', nav_item.href)
        if toc_ref is None and spine_el is not None:
            ncx_item = manifest.get(spine_el.get('toc', ''))
            if ncx_item:
                toc_ref = ('ncx', ncx_item.href)
        if toc_ref is None:
            ncx_item = next(
                (mi for mi in manifest.values() if mi.media_type == 'application/x-dtbncx+xml'),
                None,
            )
            if ncx_item:
                toc_ref = ('ncx', ncx_item.href)
        if toc_ref is None:             # a contents page that was never labelled as one
            found = find_toc_page(
                [(mi.id, mi.href) for mi in manifest.values() if mi.media_type in HTML_PAGE_TYPES],
                lambda path: read_cover_markup(self.source.read, path))
            if found:
                toc_ref = ('nav', found[1])
        cover_item = next((mi for mi in manifest.values() if 'cover-image' in mi.properties), None)
        cover = cover_item.href if cover_item else None
        if cover is None:
            meta_cover = root.find(".//opf:metadata/opf:meta[@name='cover']", OPF_NS)
            if meta_cover is not None:
                mi = manifest.get(meta_cover.get('content', ''))
                if mi:
                    cover = mi.href
        meta_values = [
            el.get('content') for el in root.findall(".//opf:metadata/opf:meta[@name='cover']", OPF_NS)
            if el.get('content')
        ]
        guide_ref = next(
            (r.get('href') for r in root.findall('.//opf:guide/opf:reference', OPF_NS)
             if (r.get('type') or '').lower() == 'cover' and r.get('href')), None)
        pages = [path for path in spine
                 if next((mi.media_type for mi in manifest.values() if mi.href == path), '') in HTML_PAGE_TYPES]

        def read_page(path):
            return read_cover_markup(self.source.read, path)
        manifest_rows = [(mi.id, mi.href, mi.media_type, mi.properties) for mi in manifest.values()]
        guide_path = resolve_href(guide_ref, self.opf_dir)[0] if guide_ref else None
        self._find_cover = lambda: find_cover(            # one answer, shared with merge and metadata
            manifest_rows, meta_values, guide_path, pages, read_page, self.source.exists)
        self._check_package_compatibility(root, manifest, spine)
        self.title = titles[0] if titles else 'Untitled'
        self.authors, self.language, self.identifier = (
            texts('creator'),
            (languages[0] if languages else None),
            identifier,
        )
        self.manifest, self.spine, self._toc_ref, self._cover_candidate = (
            manifest,
            spine,
            toc_ref,
            cover,
        )

    @property
    def cover(self):
        """Path of the cover picture inside the book, or None (looked for the first time it is asked for)."""
        if self._cover_value is False:
            self._cover_value = self._resolve_cover()
        return self._cover_value

    def _resolve_cover(self):
        finder = getattr(self, '_find_cover', None)
        found = finder() if finder else None
        if found is not None:
            return found.path
        if not self._cover_candidate:
            return None
        if not self.source.exists(self._cover_candidate):
            return None                     # (already warned about when the book was opened)
        return self._cover_candidate

    def _parse_encryption(self):
        try:
            raw = self.source.read('META-INF/encryption.xml')
        except (KeyError, FileNotFoundError):
            return {}, {}
        except (
            UnsupportedContentError,
            ResourceTooLargeError,
            zipfile.BadZipFile,
            zlib.error,
        ) as exc:
            # A password-protected or oversized encryption.xml shouldn't kill the whole book;
            # treat it as missing and warn so the user knows DRM detection was skipped.
            serve_warn(
                f'META-INF/encryption.xml could not be read ({exc}); protected content, '
                'if there is any, will not be detected and may show up as garbage'
            )
            return {}, {}
        try:
            root = parse_untrusted_xml(raw)
        except ET.ParseError as exc:
            serve_warn(
                f'META-INF/encryption.xml is not valid XML ({exc}); protected content, '
                'if there is any, will not be detected and may show up as garbage'
            )
            return {}, {}
        obfuscated, drm = {}, {}
        for ed in _find_descendants(root, 'EncryptedData', XML_ENC_NS_URI):
            method = _find_child(ed, 'EncryptionMethod', XML_ENC_NS_URI)
            alg = method.get('Algorithm', '') if method is not None else ''
            cipher_data = _find_child(ed, 'CipherData', XML_ENC_NS_URI)
            ref = (
                _find_child(cipher_data, 'CipherReference', XML_ENC_NS_URI)
                if cipher_data is not None
                else None
            )
            if ref is None or not ref.get('URI'):
                continue
            path, _ = resolve_href(ref.get('URI'), '')
            (obfuscated if alg in FONT_OBFUSCATION_WINDOWS else drm)[path] = alg or 'unknown'
        return obfuscated, drm

    def _key(self, path):
        return unicodedata.normalize('NFC', self.source.canonical(path))

    def is_drm(self, path):
        return self._key(path) in self.drm_paths

    def is_obfuscated(self, path):
        return self._key(path) in self.obfuscated_fonts

    def exists(self, path):
        return self.source.exists(path)

    def read_resource(self, path):
        key = self._key(path)
        if key in self.drm_paths:
            raise DrmProtectedError(path, self.drm_paths[key])
        raw = self.source.read(path)
        alg = self.obfuscated_fonts.get(key)
        return deobfuscate_font(raw, alg, self.identifier) if alg else raw

    def open_resource(self, path):
        """Open a resource for streaming: (file object, size, validator).

        Not for obfuscated fonts, which have to be de-obfuscated in memory."""
        key = self._key(path)
        if key in self.drm_paths:
            raise DrmProtectedError(path, self.drm_paths[key])
        return self.source.open(path)

    def _build_toc(self):
        if not self._toc_ref:
            return []
        kind, path = self._toc_ref
        return self._parse_nav_toc(path) if kind == 'nav' else self._parse_ncx_toc(path)

    def _parse_nav_toc(self, nav_path):
        root, base_dir = parse_untrusted_xml(self.source.read(nav_path)), posixpath.dirname(nav_path)
        toc_nav = None
        navs = _find_descendants(root, 'nav', XHTML_NS_URI)
        for nav in navs:
            t = nav.get(f'{{{EPUB_OPS_NS_URI}}}type', '') or nav.get('type', '')
            if 'toc' in t.split():
                toc_nav = nav
                break
        if toc_nav is None and navs:
            toc_nav = navs[0]  # no epub:type="toc" found - best guess
        ol = _find_child(toc_nav, 'ol', XHTML_NS_URI) if toc_nav is not None else None
        return self._parse_nav_ol(ol, base_dir) if ol is not None else []

    def _warn_toc_truncated(self):
        if not getattr(self, '_toc_truncated_warned', False):
            self._toc_truncated_warned = True
            serve_warn(
                f'table of contents nests deeper than {MAX_TOC_DEPTH} levels; deeper entries dropped'
            )

    def _parse_nav_ol(self, ol, base_dir, depth=0):
        entries = []
        for li in _find_children(ol, 'li', XHTML_NS_URI):
            a = _find_child(li, 'a', XHTML_NS_URI)
            # `a or ...` would be a bug: an Element with no child tags is falsy, so a
            # plain <a>text</a> was skipped.
            label = a if a is not None else _find_child(li, 'span', XHTML_NS_URI)
            title = ' '.join(''.join(label.itertext()).split()) if label is not None else ''
            path = frag = ''
            if (
                a is not None
                and a.get('href')
                and not a.get('href').startswith(('http://', 'https://', 'mailto:'))
            ):
                path, frag = resolve_href(a.get('href'), base_dir)
            child = _find_child(li, 'ol', XHTML_NS_URI)
            if child is not None and depth >= MAX_TOC_DEPTH:
                self._warn_toc_truncated()
            children = (
                self._parse_nav_ol(child, base_dir, depth + 1)
                if child is not None and depth < MAX_TOC_DEPTH
                else []
            )
            if title or children:
                entries.append(TocEntry(title or path or 'Untitled', path, frag, children))
        return entries

    def _parse_ncx_toc(self, ncx_path):
        root, base_dir = parse_untrusted_xml(self.source.read(ncx_path)), posixpath.dirname(ncx_path)
        navmap = _find_child(root, 'navMap', NCX_NS_URI)
        return self._parse_navpoints(navmap, base_dir) if navmap is not None else []

    def _parse_navpoints(self, parent, base_dir, depth=0):
        entries = []
        for np in _find_children(parent, 'navPoint', NCX_NS_URI):
            label = _find_child(np, 'navLabel', NCX_NS_URI)
            text_el = _find_child(label, 'text', NCX_NS_URI) if label is not None else None
            title = ' '.join((text_el.text or '').split()) if text_el is not None else ''
            content = _find_child(np, 'content', NCX_NS_URI)
            path = frag = ''
            if content is not None and content.get('src'):
                path, frag = resolve_href(content.get('src'), base_dir)
            if depth >= MAX_TOC_DEPTH and _find_children(np, 'navPoint', NCX_NS_URI):
                self._warn_toc_truncated()
            children = (
                self._parse_navpoints(np, base_dir, depth + 1) if depth < MAX_TOC_DEPTH else []
            )
            if title or children:
                entries.append(TocEntry(title or path or 'Untitled', path, frag, children))
        return entries

    def title_for(self, path, text=None):
        """A chapter's title from its <title> or first <h1>, else its file name.

        Looked up on first use and remembered, so starting the server never has to
        read every chapter. Pass `text` if the chapter has already been decoded."""
        cached = self._titles.get(path)
        if cached is not None:
            return cached
        title = display_text(posixpath.splitext(posixpath.basename(path))[0])
        if text is None:
            try:
                text = sniff_text(self.read_resource(path))
            except (
                KeyError,
                FileNotFoundError,
                DrmProtectedError,
                ResourceTooLargeError,
                UnsupportedContentError,
                zipfile.BadZipFile,
                zlib.error,
            ):
                text = None
        if text is not None:
            text = text[:TITLE_SCAN_CHARS]
            for name in ('title', 'h1'):  # a blank <title> falls through to the <h1>
                inner = first_real_element_text(text, name)
                if inner is not None:
                    # Collapse internal whitespace the same way TOC parsing does, so a
                    # multi-line <title> doesn't put newlines into the nav bar attribute.
                    clean = ' '.join(html.unescape(TAG_RE.sub('', inner)).split())
                    if clean:
                        title = clean
                        break
        self._titles[path] = title
        return title

    def resolve(self, url_path):
        # surrogateescape: a file name that is not valid UTF-8 is linked as %E9 and so on;
        # read back the same way it is the name the file system knows the file by.
        return posixpath.normpath(unquote(url_path, errors='surrogateescape').lstrip('/'))


NAV_CSS = (
    '<style>'
    '#__reader_nav{position:sticky;top:0;background:#222;color:#eee;font-family:sans-serif;'
    'font-size:14px;padding:8px 14px;display:flex;flex-wrap:wrap;gap:8px 16px;'
    'align-items:center;z-index:9999}'
    '#__reader_nav a{color:#9cf;text-decoration:none;white-space:nowrap}'
    '#__reader_nav a:hover{text-decoration:underline}'
    '#__reader_nav .sp{flex:1 1 auto}'
    '#__reader_nav .mid{display:flex;align-items:baseline;gap:8px;min-width:0}'
    '#__reader_nav .ch{max-width:40vw;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}'
    '#__reader_nav .pos{opacity:.7;white-space:nowrap}'
    '</style>'
)


INDEX_CSS = (
    'body{font-family:sans-serif;max-width:640px;margin:40px auto;padding:0 16px}'
    'li{margin:6px 0}'
    'ol ol{margin-top:6px}'
    '.toc-heading{font-weight:bold;color:#444}'
    '.cover{display:block;max-width:220px;max-height:320px;margin:0 auto 20px;'
    'box-shadow:0 2px 10px rgba(0,0,0,.25)}'
    '.byline{color:#555;margin-top:-8px}'
    '.drm-notice{background:#fff3e0;border:1px solid #ffcc80;padding:10px 14px;'
    'border-radius:6px;font-size:14px}'
    '.lock{opacity:.6;font-size:.85em}'
)


def make_link(path, fragment=''):
    url = f'/book/{quote(path, errors="surrogateescape")}'
    return url + ('#' + html.escape(fragment, quote=True) if fragment else '')


def make_nav_bar(book, current_path, text=None):
    keys = book._spine_keys  # precomputed in Book.__init__ (NFC / zip-name canonical form)
    current_key = book._key(current_path)
    idx = keys.index(current_key) if current_key in keys else -1
    prev = f'<a href="{make_link(book.spine[idx-1])}">&#8592; Prev</a>' if idx > 0 else ''
    nxt = (
        f'<a href="{make_link(book.spine[idx+1])}">Next &#8594;</a>'
        if 0 <= idx < len(book.spine) - 1
        else ''
    )
    title = html.escape(book.title_for(current_path, text) if idx >= 0 else '')
    pos = f'{idx+1} / {len(book.spine)}' if idx >= 0 else ''
    middle = (
        f'<span class="mid"><span class="ch" title="{title}">{title}</span>'
        f'<span class="pos">{pos}</span></span>'
        if title or pos
        else ''
    )
    return (
        f'{NAV_CSS}<div id="__reader_nav"><a href="/">&#8962; Contents</a>{prev}'
        f'<span class="sp"></span>{middle}<span class="sp"></span>{nxt}</div>'
    )


def _lock_badge(book, path):
    return ' <span class="lock" title="DRM-protected">🔒</span>' if book.is_drm(path) else ''


def render_toc_entries(entries, book):
    items = []
    for e in entries:
        content = (
            f'<a href="{make_link(e.path, e.fragment)}">{html.escape(e.title)}</a>'
            f'{_lock_badge(book, e.path)}'
            if e.path
            else f'<span class="toc-heading">{html.escape(e.title)}</span>'
        )
        if e.children:
            content += render_toc_entries(e.children, book)
        items.append(f'<li>{content}</li>')
    return f'<ol>{"".join(items)}</ol>' if items else ''


def render_flat_list(book):
    return (
        '<ol>'
        + ''.join(
            f'<li><a href="{make_link(p)}">{html.escape(book.title_for(p))}</a>'
            f'{_lock_badge(book, p)}</li>'
            for p in book.spine
        )
        + '</ol>'
    )


def make_index_html(book, notice=None):
    toc = render_toc_entries(book.toc, book) if book.toc else render_flat_list(book)
    author = (
        f'<p class="byline">by {html.escape(", ".join(book.authors))}</p>' if book.authors else ''
    )
    cover = f'<img class="cover" src="{make_link(book.cover)}" alt="Cover">' if book.cover else ''
    drm = (
        '<p class="drm-notice">🔒 Part of this book is DRM-protected; '
        'those pages can\'t be shown here.</p>'
        if book.has_drm
        else ''
    )
    direction = ' dir="rtl"' if is_rtl_language(book.language) else ''
    title = html.escape(book.title)
    return (
        f'<!DOCTYPE html><html{direction}><head>{HTML_META}'
        f'<title>{title}</title><style>{INDEX_CSS}{COMPAT_CSS}</style></head>'
        f'<body>{compat_banner(notice)}{cover}<h1>{title}</h1>{author}{drm}{toc}</body></html>'
    )


# ---------------------------------------------------------------------------
# Browser compatibility
# ---------------------------------------------------------------------------

# The oldest browser versions the pages here are known to be fine in. The reading bar needs
# flexbox `gap` and `position: sticky`; these are the first releases with both.
MIN_BROWSER_VERSIONS = {
    'Chrome': 84,
    'Edge': 84,
    'Firefox': 78,
    'Safari': 14,
    'Opera': 70,
    'Samsung Internet': 14,
}


MIN_IOS_VERSION = 14


# Programs that fetch pages without being a browser: never shown a browser warning.
_TOOL_AGENT_RE = re.compile(
    r'curl|wget|python|urllib|http[._-]?client|bot\b|spider|crawl|libwww|go-http|okhttp|java/|'
    r'postman|insomnia|httpie',
    re.IGNORECASE,
)


_IOS_RE = re.compile(r'\b(iPhone|iPad|iPod)\b.*?\bOS (\d+)[_.]', re.IGNORECASE)


# (token in the User-Agent, name shown, regex capturing the version), most specific first.
_BROWSER_TOKENS = (
    ('Edg/', 'Edge', r'Edg/(\d+)'),
    ('EdgA/', 'Edge', r'EdgA/(\d+)'),
    ('EdgiOS/', 'Edge', r'EdgiOS/(\d+)'),
    ('OPR/', 'Opera', r'OPR/(\d+)'),
    ('SamsungBrowser/', 'Samsung Internet', r'SamsungBrowser/(\d+)'),
    ('Firefox/', 'Firefox', r'Firefox/(\d+)'),
    ('FxiOS/', 'Firefox', r'FxiOS/(\d+)'),
    ('Chrome/', 'Chrome', r'Chrome/(\d+)'),
    ('CriOS/', 'Chrome', r'CriOS/(\d+)'),
    ('Safari/', 'Safari', r'Version/(\d+)'),
)


# Phones/tablets + smart-TV engines (VIDAA/Hisense "Odin", many other TV browsers)
# that usually ship without a usable native PDF plugin.
_PDF_INLINE_TROUBLE_RE = re.compile(
    r'Android|iPhone|iPad|iPod|Mobile|Silk|Kindle|VIDAA|SmartTV|Hisense|Odin/|Web0S|Tizen|WebOS',
    re.IGNORECASE,
)


def assess_browser(user_agent, for_pdf=False, pdfjs=True):
    """A short heads-up for browsers this reader may not work well in, or None.

    A User-Agent can be wrong or missing, so this only ever *advises*: the page is
    served in full either way. Programs that are not browsers (curl, scripts, crawlers),
    and requests with no User-Agent at all, get no message."""
    ua = (user_agent or '').strip()[:500]
    if not ua or _TOOL_AGENT_RE.search(ua):
        return None
    notes = []
    ios = _IOS_RE.search(ua)
    if 'MSIE ' in ua or 'Trident/' in ua:
        notes.append(
            'Internet Explorer is too old to show this page properly '
            '(a current Edge, Chrome, Firefox or Safari is recommended)'
        )
    elif re.search(r'\bEdge/\d', ua):
        notes.append(
            'This is the old, pre-2020 Microsoft Edge, which is too old for this page '
            '(update Edge, or use Chrome or Firefox)'
        )
    elif ios and int(ios.group(2)) < MIN_IOS_VERSION:
        notes.append(
            f'This iPhone/iPad runs iOS {ios.group(2)}, older than the iOS {MIN_IOS_VERSION} '
            'this page is known to work in'
        )
    else:
        for token, name, version_re in _BROWSER_TOKENS:
            if token in ua:
                found = re.search(version_re, ua)
                version = int(found.group(1)) if found else None
                minimum = MIN_BROWSER_VERSIONS[name]
                if ios and name != 'Safari':
                    break  # on iOS every browser is built on Safari; iOS version decides above
                if version is not None and version < minimum:
                    notes.append(
                        f'Your browser ({name} {version}) is older than {name} {minimum}, '
                        'the oldest this page is known to work in'
                    )
                break
        else:
            notes.append(
                "This browser isn't one this page has been tested with"
                if ua.startswith('Mozilla/')
                else 'This looks like an unusual or text-mode browser'
            )
    if for_pdf and _PDF_INLINE_TROUBLE_RE.search(ua):
        if pdfjs:
            notes.append(
                'phones, tablets and many smart-TV browsers (including VIDAA / Hisense) often '
                'have no native PDF viewer - the page should switch to the PDF.js viewer '
                'automatically; if not, use the "PDF.js viewer" button'
            )
        else:
            notes.append(
                'phones, tablets and smart TVs often cannot show a PDF inside a page - if it '
                'looks wrong, use "Open in new tab" or "Download" (the PDF.js viewer is switched '
                'off on this server)'
            )
    if for_pdf and ('MSIE ' in ua or 'Trident/' in ua):
        notes.append(
            'it has no built-in PDF viewer - try "PDF.js viewer" or "Download"'
            if pdfjs
            else 'it has no built-in PDF viewer, so use "Download"'
        )
    if not notes:
        return None
    text = '; '.join(notes)
    return text[0].upper() + text[1:] + '. Some things may not work, but you can keep going.'


COMPAT_CSS = (
    '.compat{background:#fff4d6;color:#4a3800;border:1px solid #e0b84a;border-radius:6px;'
    'padding:10px 14px;margin:12px 0;font:14px/1.4 sans-serif}'
)


def compat_banner(notice):
    """The heads-up box for `notice` (plain text, or None for no box)."""
    if not notice:
        return ''
    return f'<div class="compat" role="note"><strong>Heads-up:</strong> {html.escape(notice)}</div>'


HTML_META = (
    '<meta charset="utf-8">' '<meta name="viewport" content="width=device-width, initial-scale=1">'
)


DRM_MESSAGE = (
    b'This part of the book is protected by DRM (rights-management encryption). '
    b"This tool doesn't attempt to circumvent real content protection, "
    b"so it can't display it."
)


_XML_ONLY_ENTITIES = {'lt', 'gt', 'amp', 'quot', 'apos'}


_ENTITY_REF_RE = re.compile(r'&([A-Za-z][A-Za-z0-9]*);')


def numeric_entities(text):
    """Rewrite named HTML entities (&nbsp;, &eacute;, &mdash; ...) as numeric
    character references (&#160; ...).

    Named entities are only legal in XML when a DTD defines them, and XML
    parsers (expat, and the browser's) only honour the XHTML set when the
    document carries a matching DOCTYPE - plenty of books use &nbsp; under an
    HTML5 doctype or none at all. Numeric references are valid everywhere.
    Comments, CDATA sections, and <script>/<style> blocks are left alone: there,
    "&nbsp;" is literal text (e.g. a code sample) and must stay exactly as written."""

    def repl(m):
        name = m.group(1)
        if name in _XML_ONLY_ENTITIES:
            return m.group(0)
        codepoint = html_entities.name2codepoint.get(name)
        return f'&#{codepoint};' if codepoint is not None else m.group(0)

    out, pos = [], 0
    for start, end in skipped_spans(text, comments_only=False):
        out.append(_ENTITY_REF_RE.sub(repl, text[pos:start]))
        out.append(text[start:end])
        pos = end
    out.append(_ENTITY_REF_RE.sub(repl, text[pos:]))
    return ''.join(out)


class _RootTagProbe:
    """An XMLParser target that remembers only the first element's tag.

    Checking a chapter for well-formedness needs no element tree. Building one anyway
    costs roughly 100 bytes per element, so a hostile chapter made of millions of tiny
    elements (which compresses to almost nothing in the zip) used to need hundreds of
    megabytes just to be checked."""

    def __init__(self):
        self.root_tag = None

    def start(self, tag, attrib):
        if self.root_tag is None:
            self.root_tag = tag

    def end(self, tag):
        pass

    def data(self, data):
        pass

    def close(self):
        return self.root_tag


def is_wellformed_xhtml(text):
    """True if `text` parses as XML *and* its root is an XHTML <html>.

    EPUB content documents are XHTML, i.e. XML. Served as text/html a browser
    uses its HTML parser instead, which mishandles perfectly valid XHTML:
    self-closing non-void tags like <a id="page_12"/> or <span/> are treated
    as *open* tags, so everything after them ends up nested inside (an empty
    page-anchor <a/> turns the rest of the chapter into one giant link). Real
    readers parse these as XML. Run numeric_entities() first so named HTML
    entities don't cause a false "not well-formed"."""
    if _has_entity_declaration(text):
        return False
    parser = ET.XMLParser(target=_RootTagProbe())  # nosec B314 - the probe only reads the root tag's name
    try:
        parser.feed(text.encode('utf-8'))
        root_tag = parser.close()
    except (ET.ParseError, ValueError):
        return False
    return root_tag == f'{{{XHTML_NS_URI}}}html'


def render_chapter(book, epub_path, raw):
    """Prepare an HTML/XHTML chapter for serving: (body bytes, content type)."""
    decoded = sniff_text(raw)
    text, nav = XML_DECL_RE.sub('', decoded), make_nav_bar(book, epub_path, decoded)
    body = first_real_tag(text, 'body')
    text = f'{text[: body.end()]}{nav}{text[body.end() :]}' if body else nav + text
    # Well-formed XHTML is served as XML so the browser parses it the way the author
    # intended; anything sloppy falls back to the forgiving HTML parser rather than
    # showing an XML error page.
    xml_text = numeric_entities(text)
    if is_wellformed_xhtml(xml_text):
        return xml_text.encode(), 'application/xhtml+xml; charset=utf-8'
    return text.encode(), 'text/html; charset=utf-8'


class QuietThreadingHTTPServer(ThreadingHTTPServer):
    """Threading server that doesn't print a traceback each time a client hangs up."""

    def handle_error(self, request, client_address):
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionError, TimeoutError)):
            return
        print(f'warning: error while handling a request: {printable(repr(exc))}', file=sys.stderr)


class ByteLRU:
    """A small least-recently-used cache, bounded by the total size of what it holds."""

    def __init__(self, max_bytes):
        self.max_bytes = max_bytes
        self._items = OrderedDict()  # key -> (value, size)
        self._total = 0
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            entry = self._items.get(key)
            if entry is None:
                return None
            self._items.move_to_end(key)
            return entry[0]

    def put(self, key, value, size):
        if size > self.max_bytes // 4:  # one huge chapter shouldn't flush everything else
            return
        with self._lock:
            old = self._items.pop(key, None)
            if old is not None:
                self._total -= old[1]
            self._items[key] = (value, size)
            self._total += size
            while self._total > self.max_bytes:
                _, (_, evicted_size) = self._items.popitem(last=False)
                self._total -= evicted_size


def etag_matches(header, etag):
    """Whether an If-None-Match header means the client's copy is still current."""
    if not header:
        return False
    if header.strip() == '*':
        return True

    def strip_weak(tag):
        return tag[2:] if tag.startswith('W/') else tag

    return any(strip_weak(tag.strip()) == strip_weak(etag) for tag in header.split(','))


def printable(text, limit=200):
    """`text` made safe to print: control characters (a terminal escape sequence in a
    request path, say) are shown as \\xNN, and it is cut off at `limit` characters."""
    text = '-' if text is None else str(text)  # e.g. no request method when the line was garbage
    shown = ''.join(c if c.isprintable() else f'\\x{ord(c):02x}' for c in text[:limit])
    return shown + ('...' if len(text) > limit else '')


PDFJS_LATEST_VERSION = '6.5.438'


PDFJS_LEGACY_VERSION = '3.11.174'


PDFJS_MODES = ('auto', 'latest', 'legacy', 'off')


_PDFJS_VERSION_RE = re.compile(r'\d{1,3}\.\d{1,3}\.\d{1,4}')


class ReaderHandler(BaseHTTPRequestHandler):
    book = None
    verbose = False
    csp = None  # Content-Security-Policy to send with every response, if set
    chapter_cache = None  # ByteLRU of processed chapters, if set
    for_pdf = False  # whether entry pages host PDFs (changes the browser heads-up)
    pdfjs = True  # whether the PDF viewer may fall back to PDF.js (loaded from a CDN)
    pdfjs_mode = 'auto'  # auto / latest / legacy (which PDF.js version(s) to try)
    pdfjs_latest = PDFJS_LATEST_VERSION
    allowed_hosts = None  # accepted Host header names (DNS-rebinding defence), if set
    timeout = 60  # seconds a client may stall on the socket before its connection is dropped
    security_headers = {
        'X-Content-Type-Options': 'nosniff',
        'Referrer-Policy': 'same-origin',  # lets failed requests name the page that asked
        # Other sites can't embed this server's files (images, media, ...) into their pages.
        'Cross-Origin-Resource-Policy': 'same-origin',
    }
    _head_only = False

    def log_message(self, fmt, *args):
        pass  # all request logging goes through log_request below

    def log_request(self, code='-', size='-'):
        # Always surface failures (a 404 for a stylesheet or font is the usual
        # reason a book looks wrong); log every request with --verbose.
        try:
            failed = int(code) >= 400
        except (TypeError, ValueError):
            failed = False
        if self.verbose or failed:
            line = f'{code} {printable(self.command)} {printable(getattr(self, "path", None))}'
            source = self._referring_page() if failed else None
            if source:
                line += f'  (requested by {source})'
            print(line, file=sys.stderr)

    def _referring_page(self):
        """The page of ours that asked for this URL, from the Referer header, if any."""
        headers = getattr(self, 'headers', None)  # absent if the request line itself was bad
        referer = headers.get('Referer') if headers else None
        if not referer:
            return None
        parts = urlsplit(referer)
        if parts.netloc.lower() != (headers.get('Host') or '').strip().lower():
            return None  # not one of our own pages: don't repeat what an outside site sent
        return printable(unquote(parts.path), 120) or None

    def end_headers(self):
        # Every response gets these - including the ones the standard library generates for
        # malformed requests - so no code path can forget them.
        for name, value in self.security_headers.items():
            self.send_header(name, value)
        if self.csp:
            self.send_header('Content-Security-Policy', self.csp)
        super().end_headers()

    def _host_allowed(self):
        if self.allowed_hosts is None:
            return True
        value = self.headers.get('Host')
        return value is None or host_header_name(value) in self.allowed_hosts

    def do_GET(self):
        try:
            if not self._host_allowed():
                self._send(403, b'Forbidden: unexpected Host header', 'text/plain; charset=utf-8')
                return
            self._route()
        except (ConnectionError, TimeoutError, socket.timeout):
            # The browser gave up (closed the tab, seeked in a video) or stopped reading.
            self.close_connection = True
        except Exception:
            traceback.print_exc()  # the details stay in this terminal, not in the response
            try:
                self._send(500, b'Internal server error', 'text/plain; charset=utf-8')
            except OSError:
                self.close_connection = True

    def do_HEAD(self):  # same status and headers as GET, no body
        self._head_only = True
        self.do_GET()

    def _route(self):
        path = self.path.split('?', 1)[0]
        if path == '/':
            self._send_entry_page(lambda notice: make_index_html(self.book, notice))
        elif path.startswith('/book/'):
            self._serve_epub_file(self.book.resolve(path[6:]))
        else:
            # Some books reference resources by a root-absolute URL such as href="/styles/main.css"
            # or src="/OEBPS/images/a.png", meaning "from the root of the book". Serve those too,
            # trying the epub root first, then the package folder.
            rel = self.book.resolve(path)
            candidates = [rel] + (
                [posixpath.normpath(posixpath.join(self.book.opf_dir, rel))]
                if self.book.opf_dir
                else []
            )
            # (A DRM-protected file still counts as found: _serve_epub_file explains why it
            # can't be shown.)
            found = next((c for c in candidates if self.book.exists(c)), None)
            if found is None:
                self._send_not_found(path)
            else:
                self._serve_epub_file(found)

    def _serve_epub_file(self, epub_path):
        lower = epub_path.lower()
        is_text = lower.endswith(TEXT_DOC_EXTS) or lower.endswith('.css')
        # Text is processed (nav bar, entities, charset), and obfuscated fonts are decoded,
        # so both need the whole file in memory. Everything else - images, audio, video,
        # plain fonts - is opened and, when it's big, streamed.
        buffered = is_text or self.book.is_obfuscated(epub_path)
        try:
            if buffered:
                fetched = self.book.read_resource(epub_path)
            else:
                fetched = self.book.open_resource(epub_path)
        except DrmProtectedError:
            self._send(403, DRM_MESSAGE, 'text/plain; charset=utf-8')
            return
        except (KeyError, FileNotFoundError):
            message = display_text(f'Not found in EPUB: {epub_path}')
            self._send(404, message.encode(), 'text/plain; charset=utf-8')
            return
        except ResourceTooLargeError as exc:
            self._send(
                413, display_text(f'Too large to show: {exc}').encode(), 'text/plain; charset=utf-8'
            )
            return
        except UnsupportedContentError as exc:
            self._send(
                415, display_text(f'Cannot be shown: {exc}').encode(), 'text/plain; charset=utf-8'
            )
            return
        except (zipfile.BadZipFile, zlib.error) as exc:
            message = display_text(f'This file is damaged inside the EPUB: {epub_path} ({exc})')
            self._send(500, message.encode(), 'text/plain; charset=utf-8')
            return
        if buffered:
            self._send_buffered(epub_path, lower, is_text, fetched)
        else:
            self._send_opened(lower, *fetched)

    def _send_buffered(self, epub_path, lower, is_text, raw):
        digest = sha1_for_labels(raw).hexdigest()[:20]
        # A page carries this book's nav bar, so its ETag must tell books apart. A stylesheet
        # or font is the same bytes whichever book it is in, and keeps the plain form.
        is_page = lower.endswith(TEXT_DOC_EXTS)
        token = f'{self.book.page_token}-' if is_page else ''
        etag = f'"{ETAG_SALT}-{token}{digest}"'
        if self._not_modified(etag):
            self._send_not_modified(etag)
            return
        if is_text:
            body, ctype = self._rendered(epub_path, lower, raw, digest)
        else:  # an obfuscated font, already de-obfuscated by the book
            body, ctype = raw, mimetypes.guess_type(lower)[0] or 'application/octet-stream'
        self._send(200, body, ctype, etag=etag)

    def _rendered(self, epub_path, lower, raw, digest):
        """The processed form of a chapter or stylesheet, from the cache when possible."""
        key = (
            epub_path,
            digest,
        )  # keyed on content, so an edited extracted folder never goes stale
        cache = self.chapter_cache
        result = cache.get(key) if cache is not None else None
        if result is None:
            if lower.endswith('.css'):
                result = sniff_text(raw).encode(), 'text/css; charset=utf-8'
            else:
                result = render_chapter(self.book, epub_path, raw)
            if cache is not None:
                cache.put(key, result, len(result[0]))
        return result

    def _send_opened(self, lower, f, size, validator):
        ctype = mimetypes.guess_type(lower)[0] or 'application/octet-stream'
        etag = f'"{validator}"'
        if ctype.startswith(('audio/', 'video/')) or size > STREAM_THRESHOLD:
            self._send_stream(f, size, ctype, etag)
            return
        try:
            if self._not_modified(etag):
                self._send_not_modified(etag)
                return
            body = f.read()
        finally:
            f.close()
        self._send(200, body, ctype, etag=etag)

    def _not_modified(self, etag):
        return etag_matches(self.headers.get('If-None-Match'), etag)

    def _send_common_headers(self, etag=None, extra_headers=None):
        if etag:
            self.send_header('ETag', etag)
            # Browsers may keep a copy but must check back first; the ETag makes that check
            # a cheap 304 instead of a re-download, and edits to a folder show up at once.
            self.send_header('Cache-Control', 'no-cache')
        for name, value in (extra_headers or {}).items():
            self.send_header(name, value)

    def _send_entry_page(self, make_html):
        """Send an entry page (contents, PDF library or viewer). It may carry a browser
        heads-up, so it varies with the User-Agent and caches are told so."""
        notice = assess_browser(self.headers.get('User-Agent'), self.for_pdf, self.pdfjs)
        self._send(
            200,
            make_html(notice).encode(),
            'text/html; charset=utf-8',
            extra_headers={'Vary': 'User-Agent', 'Cache-Control': 'no-cache'},
        )

    def _send_not_modified(self, etag):
        self.send_response(304)
        self._send_common_headers(etag)
        self.end_headers()

    def _send_not_found(self, path):
        """404, except for /favicon.ico: browsers ask for it unprompted, and a logged 404
        for something nobody wrote would bury the real failures. Answer 'no icon' quietly."""
        if path == '/favicon.ico':
            self.send_response(204)
            self.send_header('Content-Length', '0')
            self.end_headers()
        else:
            self._send(404, b'Not found', 'text/plain; charset=utf-8')

    def _send(self, status, body, ctype, etag=None, extra_headers=None):
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self._send_common_headers(etag, extra_headers)
        self.end_headers()
        if not self._head_only:
            self.wfile.write(body)

    def _send_stream(self, f, size, ctype, etag, extra_headers=None):
        """Send an open file in chunks (closing it afterwards).

        Supports Range, so browsers can seek in big PDFs, audio and video without
        downloading the lot, plus If-Range and If-None-Match."""
        with f:
            if self._not_modified(etag):
                self._send_not_modified(etag)
                return
            range_header, if_range = self.headers.get('Range'), self.headers.get('If-Range')
            if range_header and if_range and if_range.strip() != etag:
                range_header = None  # the file changed since the client's copy: send all of it
            byte_range = parse_byte_range(range_header, size)
            if byte_range is False:
                self.send_response(416)
                self.send_header('Content-Range', f'bytes */{size}')
                self.send_header('Content-Length', '0')
                self.end_headers()
                return
            start, end = byte_range if byte_range else (0, size - 1)
            length = max(end - start + 1, 0)
            self.send_response(206 if byte_range else 200)
            self.send_header('Content-Type', ctype)
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Content-Length', str(length))
            if byte_range:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self._send_common_headers(etag, extra_headers)
            self.end_headers()
            if self._head_only:
                return
            f.seek(start)
            remaining = length
            try:
                while remaining > 0:
                    chunk = f.read(min(STREAM_CHUNK, remaining))
                    if not chunk:  # file shrank mid-transfer: drop the connection rather than hang
                        self.close_connection = True
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the browser closed the tab or seeked elsewhere
            except Exception as exc:  # corrupt zip entry, disk error...
                # The headers are already out, so a 500 can't follow: report and drop the connection.
                serve_warn(f'stream failed part-way: {printable(repr(exc))}')
                self.close_connection = True


# ---------------------------------------------------------------------------
# PDF hosting
# ---------------------------------------------------------------------------

PDF_MAGIC = b'%PDF-'


PDF_URL_RE = re.compile(r'/(view|pdf|dl)/([0-9a-f]{12})')


PDF_CSS = (
    'body{font-family:sans-serif;max-width:640px;margin:40px auto;padding:0 16px}'
    'li{margin:8px 0}'
    '.meta{color:#666;font-size:.85em;margin-left:6px}'
    '.dl{font-size:.85em;margin-left:10px}'
    'body.viewer{max-width:none;margin:0;padding:0;height:100vh;'
    'display:flex;flex-direction:column}'
    '#bar{background:#222;color:#eee;font-size:14px;padding:8px 14px;display:flex;'
    'flex-wrap:wrap;gap:8px 16px;align-items:center}'
    '#bar a,#bar button{color:#9cf;text-decoration:none;white-space:nowrap;'
    'background:none;border:0;padding:0;font:inherit;cursor:pointer}'
    '#bar a:hover,#bar button:hover{text-decoration:underline}'
    '#bar .t{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;min-width:0;flex:0 1 auto}'
    '#bar .sp{flex:1 1 auto}'
    'body.viewer .compat{margin:0;border-radius:0;border-width:0 0 1px}'
    'object,#native-wrap{flex:1 1 auto;width:100%;border:0;min-height:0}'
    'object p{padding:16px}'
)


# Only sent with the PDF.js fallback viewer, so a server run with --no-pdfjs has none of it.
PDFJS_CSS = (
    '#pdfjs-wrap{display:none;flex:1 1 auto;flex-direction:column;min-height:0;'
    'background:#525659}'
    '#pdfjs-wrap.active{display:flex}'
    '#pdfjs-toolbar{background:#323639;color:#eee;font-size:13px;padding:6px 12px;'
    'display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center}'
    '#pdfjs-toolbar button{background:#4a4d50;color:#eee;border:0;border-radius:3px;'
    'padding:4px 10px;cursor:pointer;font:inherit}'
    '#pdfjs-toolbar button:hover{background:#5c5f63}'
    '#pdfjs-toolbar button:disabled{opacity:.4;cursor:default}'
    '#pdfjs-toolbar .pg{min-width:4.5em;text-align:center}'
    '#pdfjs-scroll{flex:1 1 auto;overflow:auto;text-align:center;padding:12px}'
    '#pdfjs-scroll canvas{display:block;margin:0 auto 12px;box-shadow:0 2px 8px rgba(0,0,0,.4)}'
    '#pdfjs-status{color:#ccc;padding:24px;font:14px sans-serif}'
    '#pdfjs-status.error{color:#f88}'
)


# Mozilla PDF.js, loaded from a CDN, only when the browser has no PDF viewer of its own (or
# the "PDF.js viewer" button is pressed). The PDF itself is still fetched from this server.
# Two pinned versions: the newest, which is the one that gets security fixes, and an old
# classic-script release (3.11.x) that still runs on very old engines such as smart TVs and
# so serves as the backup if the newest does not load, open or draw the file.

PDFJS_VIEWER_SCRIPT = r'''
(function () {
  var body = document.body;
  var pdfUrl = body.getAttribute('data-pdf-url');
  var mode = body.getAttribute('data-pdfjs-mode') || 'auto';
  var versions = {
    latest: body.getAttribute('data-pdfjs-latest'),
    legacy: body.getAttribute('data-pdfjs-legacy')
  };
  var CDN = 'https://cdnjs.cloudflare.com/ajax/libs/pdf.js/';
  var SKIP_KEY = 'epub_server_pdfjs_skip_latest';
  var nativeWrap = document.getElementById('native-wrap');
  var pdfjsWrap = document.getElementById('pdfjs-wrap');
  var statusEl = document.getElementById('pdfjs-status');
  var scrollEl = document.getElementById('pdfjs-scroll');
  var pageLabel = document.getElementById('pdfjs-page');
  var verLabel = document.getElementById('pdfjs-ver');
  var btnPrev = document.getElementById('pdfjs-prev');
  var btnNext = document.getElementById('pdfjs-next');
  var btnZoomIn = document.getElementById('pdfjs-zoomin');
  var btnZoomOut = document.getElementById('pdfjs-zoomout');
  var btnNative = document.getElementById('btn-native');
  var btnPdfjs = document.getElementById('btn-pdfjs');
  var pdfDoc = null;
  var started = false;
  var pageNum = 1;
  var scale = 1.1;
  var rendering = false;
  var pending = null;

  function setStatus(msg, isError) {
    statusEl.textContent = msg || '';
    statusEl.className = isError ? 'error' : '';
    statusEl.style.display = msg ? 'block' : 'none';
  }

  function message(err) {
    return err && err.message ? err.message : String(err);
  }

  function updateControls() {
    if (!pdfDoc) return;
    pageLabel.textContent = pageNum + ' / ' + pdfDoc.numPages;
    btnPrev.disabled = pageNum <= 1;
    btnNext.disabled = pageNum >= pdfDoc.numPages;
  }

  function withTimeout(promise, ms, what) {
    return new Promise(function (resolve, reject) {
      var timer = setTimeout(function () { reject(new Error(what + ' took too long')); }, ms);
      promise.then(
        function (value) { clearTimeout(timer); resolve(value); },
        function (err) { clearTimeout(timer); reject(err); }
      );
    });
  }

  function loadScript(src) {
    return new Promise(function (resolve, reject) {
      var s = document.createElement('script');
      s.src = src;
      s.onload = resolve;
      s.onerror = function () { reject(new Error('could not load ' + src)); };
      document.head.appendChild(s);
    });
  }

  // The newest PDF.js is an ES module; the old 3.x release is a classic script that works
  // on much older engines (smart TVs). import() is called through Function so that a browser
  // too old to parse it fails here, where it is caught, instead of breaking this whole script.
  function loadEngine(name) {
    var v = versions[name];
    if (name === 'latest') {
      var load;
      try { load = new Function('u', 'return import(u)'); } catch (e) {
        return Promise.reject(new Error('this browser cannot load modern scripts'));
      }
      return withTimeout(load(CDN + v + '/pdf.min.mjs'), 20000, 'loading PDF.js ' + v)
        .then(function (lib) {
          lib.GlobalWorkerOptions.workerSrc = CDN + v + '/pdf.worker.min.mjs';
          return lib;
        });
    }
    return withTimeout(loadScript(CDN + v + '/pdf.min.js'), 20000, 'loading PDF.js ' + v)
      .then(function () {
        if (!window.pdfjsLib) throw new Error('PDF.js loaded but pdfjsLib is missing');
        window.pdfjsLib.GlobalWorkerOptions.workerSrc = CDN + v + '/pdf.worker.min.js';
        return window.pdfjsLib;
      });
  }

  function openDocument(lib) {
    // isEvalSupported:false is Mozilla's mitigation for CVE-2024-4367 (a crafted PDF font
    // could run script in this page); keep it for every version.
    var task = lib.getDocument({
      url: pdfUrl,
      withCredentials: false,
      isEvalSupported: false,
      enableXfa: false
    });
    return withTimeout(task.promise, 45000, 'opening the PDF');
  }

  // Draws one page into a fresh canvas and swaps it in when it is done.
  function drawPage(pdf, num) {
    return pdf.getPage(num).then(function (page) {
      var viewport = page.getViewport({ scale: scale });
      var canvas = document.createElement('canvas');
      var ctx = canvas.getContext('2d');
      canvas.height = viewport.height;
      canvas.width = viewport.width;
      var task = page.render({ canvasContext: ctx, canvas: canvas, viewport: viewport });
      return task.promise.then(function () {
        scrollEl.innerHTML = '';
        scrollEl.appendChild(canvas);
      });
    });
  }

  function run(num) {
    rendering = true;
    drawPage(pdfDoc, num).then(function () {
      rendering = false;
      if (pending !== null) {
        var p = pending;
        pending = null;
        run(p);
      }
    }).catch(function (err) {
      rendering = false;
      setStatus('Could not render page: ' + message(err), true);
    });
  }

  function queue(num) {
    if (!pdfDoc || num < 1 || num > pdfDoc.numPages) return;
    pageNum = num;
    updateControls();
    if (rendering) {
      pending = num;
    } else {
      run(num);
    }
  }

  // An engine only counts as working once it has loaded, opened the file AND drawn page 1.
  function tryEngine(name) {
    setStatus('Loading PDF.js ' + versions[name] + '…');
    return loadEngine(name).then(function (lib) {
      setStatus('Opening PDF…');
      return openDocument(lib).then(function (pdf) {
        return drawPage(pdf, 1).then(function () {
          pdfDoc = pdf;
          pageNum = 1;
          verLabel.textContent = 'PDF.js ' + versions[name];
          updateControls();
          setStatus('');
        });
      });
    });
  }

  function skipLatest() {
    try { return window.localStorage.getItem(SKIP_KEY) === versions.latest; } catch (e) { return false; }
  }

  function rememberSkip() {
    try { window.localStorage.setItem(SKIP_KEY, versions.latest); } catch (e) {}
  }

  // Problems with the file itself: another PDF.js version would fail the same way.
  function isFileProblem(err) {
    var n = err && err.name;
    return n === 'PasswordException' || n === 'InvalidPDFException' || n === 'MissingPDFException';
  }

  function engineOrder() {
    if (mode === 'latest') return ['latest'];
    if (mode === 'legacy') return ['legacy'];
    return skipLatest() ? ['legacy'] : ['latest', 'legacy'];
  }

  function startViewer() {
    var order = engineOrder();
    (function next(i) {
      tryEngine(order[i]).catch(function (err) {
        var name = order[i];
        if (!isFileProblem(err) && i + 1 < order.length) {
          if (name === 'latest') rememberSkip();
          setStatus('PDF.js ' + versions[name] + ' did not work here (' + message(err) +
                    '); trying PDF.js ' + versions[order[i + 1]] + '…');
          next(i + 1);
          return;
        }
        setStatus(
          'Could not show this PDF with PDF.js ' + versions[name] + ': ' + message(err) +
          (isFileProblem(err)
            ? '. The file may be corrupt or password-protected.'
            : '. If this device has no internet access to cdnjs.cloudflare.com, PDF.js cannot load.'),
          true
        );
      });
    })(0);
  }

  function showPdfJs() {
    nativeWrap.style.display = 'none';
    pdfjsWrap.classList.add('active');
    btnPdfjs.style.display = 'none';
    if (btnNative) btnNative.style.display = '';
    if (!started) { started = true; startViewer(); }
  }

  function showNative() {
    pdfjsWrap.classList.remove('active');
    nativeWrap.style.display = '';
    if (btnNative) btnNative.style.display = 'none';
    btnPdfjs.style.display = '';
  }

  if (btnPdfjs) btnPdfjs.addEventListener('click', showPdfJs);
  if (btnNative) btnNative.addEventListener('click', showNative);
  btnPrev.addEventListener('click', function () { queue(pageNum - 1); });
  btnNext.addEventListener('click', function () { queue(pageNum + 1); });
  btnZoomIn.addEventListener('click', function () {
    scale = Math.min(scale + 0.2, 3);
    queue(pageNum);
  });
  btnZoomOut.addEventListener('click', function () {
    scale = Math.max(scale - 0.2, 0.4);
    queue(pageNum);
  });
  document.addEventListener('keydown', function (e) {
    if (!pdfjsWrap.classList.contains('active')) return;
    if (e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); queue(pageNum - 1); }
    if (e.key === 'ArrowRight' || e.key === 'PageDown') { e.preventDefault(); queue(pageNum + 1); }
  });

  // Switch automatically on engines with no native PDF viewer (VIDAA / many smart-TV
  // Chromium builds, locked-down WebViews). navigator.pdfViewerEnabled is the modern
  // signal; older engines fall back to the plugin list.
  function nativePdfSupported() {
    if (typeof navigator.pdfViewerEnabled === 'boolean') {
      return navigator.pdfViewerEnabled;
    }
    try {
      var plugs = navigator.plugins;
      if (!plugs || !plugs.length) return false;
      for (var i = 0; i < plugs.length; i++) {
        var name = (plugs[i].name || '') + ' ' + (plugs[i].filename || '');
        if (/pdf/i.test(name)) return true;
      }
    } catch (e) {}
    return false;
  }
  if (!nativePdfSupported()) {
    showPdfJs();
  }
})();
'''


def is_pdf_file(path):
    """True for a file that is a PDF by extension or by its magic bytes."""
    path = Path(path)
    if not path.is_file():
        return False
    if path.suffix.lower() == '.pdf':
        return True
    try:
        with open(path, 'rb') as f:
            return f.read(len(PDF_MAGIC)) == PDF_MAGIC
    except OSError:
        return False


@dataclass
class PdfEntry:
    id: str
    path: Path
    name: str  # path relative to the library root, '/'-separated, shown in the list
    title: str
    size: int


class PdfLibrary:
    """A single PDF, or every PDF found (recursively) under a folder.

    The folder is rescanned whenever the list or a viewer page is loaded, so PDFs
    dropped in while the server is running show up on a page reload (the many
    Range requests a PDF viewer makes are answered from the last scan instead).
    Files are addressed by an id derived from their relative path - never by a
    path taken from the URL - so a request can only ever reach a file the scan
    found. A folder's PDFs must really be inside it: a symlink pointing at some
    other part of the disk is skipped, as is anything that isn't a regular file."""

    def __init__(self, path):
        self.root = Path(path).resolve()
        self.single = self.root.is_file()
        self._by_id = {}
        self._scan_lock = threading.Lock()
        self._last_scan = None  # time.monotonic() when the last scan finished

    def is_inside(self, path):
        """Whether `path`, with symlinks followed, still lies within the served folder."""
        if self.single:
            return Path(path).resolve() == self.root
        try:
            real = Path(path).resolve()
        except (OSError, RuntimeError):  # RuntimeError: a symlink loop on older Pythons
            return False
        return real == self.root or self.root in real.parents

    def find(self, entry_id):
        """The entry with this id: from the last scan, else (a PDF added since) a fresh one.

        A miss rescans only if the last scan is older than PDF_RESCAN_MIN_INTERVAL, and the
        check is made under the lock, so a burst of requests for ids that do not exist
        costs one scan, not one each."""
        entry = self._by_id.get(entry_id)
        if entry is not None:
            return entry
        with self._scan_lock:
            entry = self._by_id.get(entry_id)  # another request may have just rescanned
            if entry is not None:
                return entry
            recent = (
                self._last_scan is not None
                and time.monotonic() - self._last_scan < PDF_RESCAN_MIN_INTERVAL
            )
            if not recent:
                self._scan_locked()
            return self._by_id.get(entry_id)

    def scan(self):
        with self._scan_lock:
            return self._scan_locked()

    def _scan_locked(self):
        """Scan the folder; the caller holds _scan_lock."""
        if self.single:
            found, base = [self.root], self.root.parent
        else:
            found, base = [], self.root
            for dirpath, dirnames, filenames in os.walk(self.root):
                dirnames[:] = sorted(d for d in dirnames if not d.startswith('.'))
                found.extend(
                    Path(dirpath, f)
                    for f in sorted(filenames)
                    if f.lower().endswith('.pdf') and not f.startswith('.')
                )
            found.sort(key=lambda p: str(p.relative_to(base)).lower())
        entries = []
        for p in found:
            try:
                st = p.stat()
            except OSError:
                continue
            if not stat.S_ISREG(st.st_mode) or not self.is_inside(p):
                continue
            rel = p.relative_to(base).as_posix()
            entry_id = sha1_for_labels(rel.encode('utf-8', 'surrogateescape')).hexdigest()[:12]
            # `rel` stays as is for the id; what is shown is made safe for a page.
            entries.append(
                PdfEntry(entry_id, p, display_text(rel), display_text(p.stem), st.st_size)
            )
        self._by_id = {e.id: e for e in entries}
        self._last_scan = time.monotonic()
        return entries


def human_size(n):
    size = float(n)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if size < 1024 or unit == 'GB':
            return f'{int(size)} {unit}' if unit == 'B' else f'{size:.1f} {unit}'
        size /= 1024


def parse_byte_range(header, size):
    """Interpret a Range header for a file of `size` bytes.

    Returns (start, end) inclusive for a satisfiable single range, None when the
    header should be ignored (absent, malformed, multi-range - the whole file is
    sent instead, which the HTTP spec allows), or False when it can't be satisfied."""
    # At most 18 digits per number (fits any file size that exists); anything longer is
    # treated as malformed. Converting a header's worth of digits would otherwise raise.
    m = re.fullmatch(r'\s*bytes\s*=\s*(\d{0,18})\s*-\s*(\d{0,18})\s*', header or '')
    if not m:
        return None
    first, last = m.groups()
    if not first and not last:
        return None
    if not first:  # suffix range: the last N bytes
        n = int(last)
        if n == 0 or size == 0:
            return False
        return max(size - n, 0), size - 1
    start = int(first)
    if start >= size:
        return False
    end = size - 1 if not last else min(int(last), size - 1)
    return None if end < start else (start, end)


def content_disposition(kind, filename):
    ascii_name = re.sub(r'[^\x20-\x7e]|["\\]', '_', filename)
    encoded = quote(filename, safe='', errors='replace')
    return f'{kind}; filename="{ascii_name}"; filename*=UTF-8\'\'{encoded}'


def make_pdf_library_html(entries, notice=None):
    if entries:
        items = ''.join(
            f'<li><a href="/view/{e.id}">{html.escape(e.name)}</a>'
            f'<span class="meta">{human_size(e.size)}</span>'
            f'<a class="dl" href="/dl/{e.id}">download</a></li>'
            for e in entries
        )
        body = f'<ol>{items}</ol>'
    else:
        body = '<p>No PDF files found.</p>'
    return (
        f'<!DOCTYPE html><html><head>{HTML_META}'
        f'<title>PDF library</title><style>{PDF_CSS}{COMPAT_CSS}</style></head>'
        f'<body>{compat_banner(notice)}<h1>PDF library</h1>{body}</body></html>'
    )


def make_pdf_viewer_html(entry, show_back, notice=None, pdfjs='auto', latest=PDFJS_LATEST_VERSION):
    """The viewer page: the browser's own PDF viewer, with Mozilla's PDF.js as the fallback
    for browsers that have none (many smart TVs and locked-down WebViews).

    `pdfjs` is the mode: 'auto' (newest PDF.js, the old one as backup), 'latest', 'legacy', or
    'off' / False, where nothing is loaded from any other site and no script is included."""
    mode = 'off' if pdfjs is False else ('auto' if pdfjs is True else pdfjs)
    pdfjs = mode != 'off'
    title = html.escape(entry.title)
    back = '<a href="/">&#8962; Library</a>' if show_back else ''
    src, dl = f'/pdf/{entry.id}', f'/dl/{entry.id}'
    pdfjs_buttons = (
        '<button type="button" id="btn-pdfjs">PDF.js viewer</button>'
        '<button type="button" id="btn-native" style="display:none">Native viewer</button>'
        if pdfjs
        else ''
    )
    hint = (
        'or use the <strong>PDF.js viewer</strong> button above '
        '(works even when the native plugin and download UI are disabled).'
        if pdfjs
        else ''
    )
    pdfjs_panel = (
        '<div id="pdfjs-wrap">'
        '<div id="pdfjs-toolbar">'
        '<button type="button" id="pdfjs-prev">&larr; Prev</button>'
        '<span class="pg" id="pdfjs-page">&ndash;</span>'
        '<button type="button" id="pdfjs-next">Next &rarr;</button>'
        '<button type="button" id="pdfjs-zoomout">&minus;</button>'
        '<button type="button" id="pdfjs-zoomin">+</button>'
        '<span class="pg" id="pdfjs-ver"></span>'
        '</div>'
        '<div id="pdfjs-status"></div>'
        '<div id="pdfjs-scroll"></div>'
        '</div>'
        f'<script>{PDFJS_VIEWER_SCRIPT}</script>'
        if pdfjs
        else ''
    )
    data_attr = (
        f' data-pdf-url="{html.escape(src, quote=True)}" data-pdfjs-mode="{html.escape(mode)}"'
        f' data-pdfjs-latest="{html.escape(latest)}" data-pdfjs-legacy="{PDFJS_LEGACY_VERSION}"'
        if pdfjs
        else ''
    )
    return (
        f'<!DOCTYPE html><html><head>{HTML_META}'
        f'<title>{title}</title><style>{PDF_CSS}{PDFJS_CSS if pdfjs else ""}{COMPAT_CSS}</style></head>'
        f'<body class="viewer"{data_attr}>'
        f'{compat_banner(notice)}'
        f'<div id="bar">{back}<span class="t" title="{title}">{title}</span>'
        f'<span class="sp"></span>{pdfjs_buttons}'
        f'<a href="{src}" target="_blank">Open in new tab</a>'
        f'<a href="{dl}">Download</a></div>'
        f'<div id="native-wrap">'
        f'<object data="{src}" type="application/pdf">'
        f"<p>Your browser can't show PDFs inline. "
        f'<a href="{src}">Open it</a> or <a href="{dl}">download it</a>'
        f'{", " + hint if hint else "."}</p>'
        f'</object></div>'
        f'{pdfjs_panel}'
        f'</body></html>'
    )


class PdfHandler(ReaderHandler):
    library = None
    for_pdf = True
    csp = None  # PDFs are shown by the browser's own viewer; a script policy would get in its way
    # No Cross-Origin-Resource-Policy here: some browsers fetch a PDF for their built-in
    # viewer in a way that header can break.
    security_headers = {'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer'}

    def _route(self):
        path = unquote(self.path.split('?', 1)[0])
        if path == '/':
            entries = self.library.scan()
            if self.library.single and entries:
                self._send_entry_page(
                    lambda n: make_pdf_viewer_html(entries[0], False, n, *self._pdfjs())
                )
            else:
                self._send_entry_page(lambda n: make_pdf_library_html(entries, n))
            return
        m = PDF_URL_RE.fullmatch(path)
        entry = self.library.find(m.group(2)) if m else None
        if entry is None:
            self._send_not_found(path)
        elif m.group(1) == 'view':
            show_back = not self.library.single
            self._send_entry_page(
                lambda n: make_pdf_viewer_html(entry, show_back, n, *self._pdfjs())
            )
        else:
            self._send_pdf(entry, 'attachment' if m.group(1) == 'dl' else 'inline')

    def _pdfjs(self):
        """(mode, newest version) for the viewer page."""
        return (self.pdfjs_mode if self.pdfjs else 'off'), self.pdfjs_latest

    def _send_pdf(self, entry, disposition):
        gone = (b'That PDF is no longer available', 'text/plain; charset=utf-8')
        # Checked again here: the file may have been swapped for a symlink since the scan.
        if not self.library.is_inside(entry.path):
            self._send(404, *gone)
            return
        try:
            f = open(entry.path, 'rb')
        except OSError:
            self._send(404, *gone)
            return
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode):
            f.close()
            self._send(404, *gone)
            return
        self._send_stream(
            f,
            st.st_size,
            'application/pdf',
            f'"{st.st_mtime_ns:x}-{st.st_size:x}"',
            {'Content-Disposition': content_disposition(disposition, entry.path.name)},
        )


def foreign_format(path):
    """The name of a well-known non-EPUB format this file is in, judged by its first bytes."""
    try:
        with open(path, 'rb') as f:
            head = f.read(70)
    except OSError:
        return None
    if head[60:68] in (b'BOOKMOBI', b'TEXtREAd'):
        return 'a Kindle/Mobipocket (MOBI/AZW) book'
    if head.startswith(b'ITSF'):
        return 'a CHM help file'
    if head.startswith(b'AT&TFORM'):
        return 'a DjVu document'
    if head.startswith((b'Rar!', b'7z\xbc\xaf', b'\x1f\x8b')):
        return 'a compressed archive (extract it first, then point this at the folder)'
    if head.lstrip().startswith(b'<?xml') and b'FictionBook' in head:
        return 'an FB2 book'
    return None


def _folder_has_pages(path):
    """Whether the folder holds a .html/.htm/.xhtml page (outside hidden folders)."""
    for _dirpath, dirnames, filenames in os.walk(path):
        dirnames[:] = [d for d in dirnames if not d.startswith('.')]
        if any(f.lower().endswith(TEXT_DOC_EXTS) and not f.startswith('.') for f in filenames):
            return True
    return False


def detect_mode(path):
    """'pdf' for a PDF file or a folder of PDFs, otherwise 'epub'.

    A folder with META-INF/container.xml is an extracted book. Without one, a folder that
    holds PDFs is a PDF library - unless it also has an .opf package file *and* web pages,
    which looks like a book whose container.xml has gone missing. An .opf alone does not
    decide it: Calibre keeps a metadata.opf beside every book in its library, PDFs included."""
    if path.is_file():
        return 'pdf' if is_pdf_file(path) else 'epub'
    if (
        path.is_dir()
        and not (path / 'META-INF' / 'container.xml').is_file()
        and PdfLibrary(path).scan()
        and not (DirSource(path).find_opf_names() and _folder_has_pages(path))
    ):
        return 'pdf'
    return 'epub'


def run_server(handler, host, port, no_browser):
    handler.allowed_hosts = allowed_host_names(host)
    if handler.allowed_hosts is None:
        serve_warn(
            f'listening on {host}: anyone who can reach this machine on port {port} '
            'can read everything being served'
        )
    try:
        server_class = QuietThreadingHTTPServer
        if ':' in host:  # an IPv6 address such as ::1
            server_class = type(
                'QuietThreadingHTTPServerV6',
                (QuietThreadingHTTPServer,),
                {'address_family': socket.AF_INET6},
            )
        server = server_class((host, port), handler)
    except socket.gaierror as exc:
        sys.exit(f'error: {host!r} is not an address this machine can listen on ({exc.strerror})')
    except OSError as exc:
        if exc.errno in (errno.EAFNOSUPPORT, errno.EADDRNOTAVAIL):
            sys.exit(
                f'error: this machine cannot listen on {host} ({exc.strerror or exc}). '
                'Is it an address this machine has (IPv6 may be switched off)? '
                'Try 127.0.0.1, or 0.0.0.0 for every IPv4 interface.'
            )
        sys.exit(
            f'error: could not listen on {host}:{port} ({exc.strerror or exc}). '
            'Is another copy already running? Try a different --port.'
        )
    if host in WILDCARD_HOSTS:
        # 0.0.0.0 / :: only means "every network connection"; it is not an address to visit.
        url = f'http://localhost:{port}/'
        print(f'serving at {url} on this device  (Ctrl+C to stop)', flush=True)
        addresses = lan_addresses()
        for address in addresses:
            shown = f'[{address}]' if ':' in address else address
            print(f'on your network, open  http://{shown}:{port}/', flush=True)
        if not addresses:
            print(
                'on your network, open  http://<this device\'s IP address>:' + str(port) + '/  '
                "(couldn't work out the address; see your Wi-Fi settings or run `ip a`)",
                flush=True,
            )
    else:
        url = f'http://[{host}]:{port}/' if ':' in host else f'http://{host}:{port}/'
        print(f'serving at {url}  (Ctrl+C to stop)', flush=True)
    if not no_browser:
        try:
            threading.Timer(0.5, lambda: webbrowser.open(url)).start()
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\nstopped')


WILDCARD_HOSTS = ('0.0.0.0', '::', '')


def lan_addresses():
    """This machine's local-network IPv4 addresses (best effort; the router-facing one first).

    Nothing is sent: connecting a UDP socket only asks the OS which interface it would use."""
    found = []
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(('10.255.255.255', 1))
            found.append(probe.getsockname()[0])
    except OSError:
        pass
    try:
        found.extend(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    result = []
    for address in found:
        if address not in result and not address.startswith(('127.', '0.', '169.254.')):
            result.append(address)
    return result


# ---------------------------------------------------------------------------
# Config file: settings that would otherwise be typed on every run
# ---------------------------------------------------------------------------

CONFIG_FILE_NAME = 'booktools.ini'


# >>> Where the settings file is looked for when you don't pass --config. Edit this list. <<<
# The first file that exists is used, and --init-config writes to the FIRST entry. A relative
# path means "relative to the folder you run the script from". These are understood:
#   ~               your home folder
#   {script_dir}    the folder this script is in
#   {user_config}   your per-user config folder (~/.config, or %APPDATA% on Windows)
# (The epub_server.ini names at the end are the file's old name, still read.)
DEFAULT_CONFIG_LOCATIONS = [
    'booktools.ini',
    '{script_dir}/booktools.ini',
    '{user_config}/booktools/config.ini',
    'epub_server.ini',
    '{script_dir}/epub_server.ini',
    '{user_config}/epub_server/config.ini',
]


MAX_CONFIG_BYTES = 64 * 1024


# The settings of "serve" are written by hand, because several of them (access, path, open_browser)
# are not simply the name of a command-line option. The other commands' settings are made from
# their command-line options, see build_config_template().
SERVE_TEMPLATE = """\
[serve]

# Who can open it:
#   only-me  - only this device (the default)
#   share    - any device on the same Wi-Fi/network (there is no password: trusted networks only)
# access = only-me

# Advanced alternative to "access": the exact network address to listen on
# (127.0.0.1 = this device only, 0.0.0.0 = every network connection).
# Use either "access" or "host", not both.
# host = 127.0.0.1

# Port number, 1-65535.
# port = 8000

# Open a browser tab automatically when the server starts.
# open_browser = yes

# Print every request in the terminal (failed requests are always printed).
# verbose = no

# Let books run their own JavaScript / load things from https:// sites.
# Both are off by default for safety; turn on only for books you trust.
# allow_scripts = no
# allow_remote = no

# PDF pages: browsers that have no PDF viewer of their own (many smart TVs, e.g. VIDAA) use
# PDF.js, loaded from cdnjs.cloudflare.com only when needed.
#   auto   - try the newest PDF.js first and fall back to the old 3.11.174 if it doesn't work
#            on that device (the default)
#   latest - the newest only         legacy - the old 3.11.174 only
#   off    - never load anything from another site (same as "no")
# pdfjs = auto
# Which version "latest" means (default: the one this script was released with).
# pdfjs_latest_version = 6.5.438

# A book, PDF or folder to serve when none is given on the command line, so that
# running the script with no arguments opens the book you want.
# A relative path is relative to this file's folder.  ~ means your home folder.
# path = ~/Books/my-book.epub
"""


CONFIG_KEYS = (
    'auto_apply_custom_settings',
    'access',
    'host',
    'port',
    'open_browser',
    'verbose',
    'allow_scripts',
    'allow_remote',
    'pdfjs',
    'pdfjs_latest_version',
    'path',
)


# Other spellings accepted for a setting name (after lower-casing and '-' -> '_').
CONFIG_ALIASES = {
    'auto_apply_settings': 'auto_apply_custom_settings',
    'auto_apply': 'auto_apply_custom_settings',
}


class ConfigError(ValueError):
    """The config file can't be used; the message says why, in plain words."""


def user_config_dir():
    """Your per-user config folder (it need not exist)."""
    if os.name == 'nt':
        return Path(os.environ.get('APPDATA') or Path.home() / 'AppData' / 'Roaming')
    return Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config')


def config_candidates(locations=None):
    """The places an unnamed settings file is looked for, in order (see DEFAULT_CONFIG_LOCATIONS)."""
    found, seen = [], set()
    for text in DEFAULT_CONFIG_LOCATIONS if locations is None else locations:
        text = str(text).replace('{script_dir}', str(Path(__file__).resolve().parent))
        text = text.replace('{user_config}', str(user_config_dir()))
        try:
            place = Path(text).expanduser()
            key = place.resolve()
        except (OSError, RuntimeError, ValueError):
            continue
        if key not in seen:
            seen.add(key)
            found.append(place)
    return found


def find_config_file():
    """The config file to use when none was named: the first of `config_candidates` that exists."""
    for candidate in config_candidates():
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


GENERAL_KEYS = ('auto_apply_custom_settings', 'answer')

# Names accepted for a section (after lower-casing and '_' -> '-').
SECTION_NAMES = ('general', 'merge', 'merge-epubs', 'merge-pdfs', 'convert', 'pdf2epub', 'fast-epub', 'install', 'unlock-pdfs', 'rename-epubs', 'compress', 'strip-exif',
                 'check-links', 'validate', 'metadata', 'reorder', 'serve')
SECTION_ALIASES = {'server': 'serve'}

# Options that are never read from the settings file: the file-related ones, the answers (use "answer"
# instead) and passwords (a settings file is plain text; keep passwords out of it).
CONFIG_SKIP_DESTS = frozenset({'help', 'config', 'no_config', 'init_config', 'check_config', 'yes', 'no',
                               'password', 'version',
                               'compress_all', 'unlock_all', 'overwrite_originals'})   # replacing originals is always typed

_YES_NO = {'1': True, 'yes': True, 'true': True, 'on': True, '0': False, 'no': False, 'false': False, 'off': False}


def parse_yes_no(text, key):
    try:
        return _YES_NO[text.strip().lower()]
    except KeyError:
        raise ConfigError(f'"{key}" must be yes or no, not "{text.strip()}"') from None


def read_ini(path):
    """Read a settings file's text: {section name: {setting: text}}. Only the file's form is checked here
    (readable, valid INI, known section names); what the settings mean is checked per command."""
    path = Path(path)
    try:
        with open(path, 'rb') as f:
            raw = f.read(MAX_CONFIG_BYTES + 1)
    except OSError as exc:
        raise ConfigError(f'cannot be read ({exc.strerror or exc})') from None
    if len(raw) > MAX_CONFIG_BYTES:
        raise ConfigError(f'is too big to be a settings file (over {MAX_CONFIG_BYTES // 1024} KB)')
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ConfigError('is not UTF-8 text') from None
    # Both # and ; are accepted as inline comment markers (INI convention). Values that
    # themselves contain # or ; should put the comment on its own line instead.
    parser = configparser.ConfigParser(interpolation=None, inline_comment_prefixes=('#', ';'))
    parser.optionxform = lambda key: CONFIG_ALIASES.get(
        key.strip().lower().replace('-', '_'), key.strip().lower().replace('-', '_')
    )
    try:
        parser.read_string(text, source=path.name)
    except configparser.MissingSectionHeaderError:
        raise ConfigError('must start with a section line such as [general] or [serve] before the '
                          'settings') from None
    except configparser.Error as exc:
        raise ConfigError(f'is not valid settings text ({" ".join(str(exc).split())})') from None
    found = {}
    for name in parser.sections():
        key = name.strip().lower().replace('_', '-')
        key = SECTION_ALIASES.get(key, key)
        if key not in SECTION_NAMES:
            raise ConfigError(f'has an unknown section [{name}]; the sections are: {", ".join(SECTION_NAMES)}')
        if key in found:
            raise ConfigError(f'has the section [{key}] twice')
        found[key] = dict(parser[name])
    return found


def auto_apply_of(sections):
    """Does the file ask to be applied automatically? ([general] says so; the old [server] section may too.)"""
    for name in ('general', 'serve'):
        if 'auto_apply_custom_settings' in sections.get(name, {}):
            return parse_yes_no(sections[name]['auto_apply_custom_settings'], 'auto_apply_custom_settings')
    return False


def check_general(sections):
    """The [general] section: {'answer': 'yes'/'no'/None, ...}."""
    general = sections.get('general', {})
    for key in general:
        if key not in GENERAL_KEYS:
            raise ConfigError(f'has an unknown setting "{key}" in [general] (valid: {", ".join(GENERAL_KEYS)})')
    result = {}
    if 'auto_apply_custom_settings' in general:
        result['auto_apply_custom_settings'] = parse_yes_no(general['auto_apply_custom_settings'],
                                                            'auto_apply_custom_settings')
    return result


def answer_defaults(text, key='answer'):
    word = text.strip().lower()
    if word in ('', 'ask'):
        return {}
    if word in ('yes', 'y', 'true', 'on', 'always-yes'):
        return {'yes': True}
    if word in ('no', 'n', 'false', 'off', 'always-no'):
        return {'no': True}
    raise ConfigError(f'"{key}" must be ask, yes or no, not "{text.strip()}"')


def serve_settings(sections, path):
    """The [serve] settings (and auto_apply_custom_settings), checked and converted."""
    section = sections.get('serve', {})
    for key in section:
        if key not in CONFIG_KEYS:
            raise ConfigError(f'has an unknown setting "{key}" (valid: {", ".join(CONFIG_KEYS)})')
    settings = {}
    for key in (
        'auto_apply_custom_settings',
        'open_browser',
        'verbose',
        'allow_scripts',
        'allow_remote',
    ):
        if key in section:
            settings[key] = parse_yes_no(section[key], key)
    if 'pdfjs' in section:
        settings['pdfjs'] = parse_pdfjs_mode(section['pdfjs'], ConfigError)
    if 'pdfjs_latest_version' in section:
        try:
            settings['pdfjs_latest_version'] = pdfjs_version_text(section['pdfjs_latest_version'])
        except argparse.ArgumentTypeError as exc:
            raise ConfigError(f'"pdfjs_latest_version": {exc}') from None
    if 'port' in section:
        try:
            settings['port'] = port_number(section['port'].strip())
        except argparse.ArgumentTypeError as exc:
            raise ConfigError(f'"port": {exc}') from None
    if 'access' in section:
        access = section['access'].strip().lower().replace('_', '-')
        if access not in ('only-me', 'share'):
            raise ConfigError(f'"access" must be only-me or share, not "{section["access"]}"')
        settings['access'] = access
    if 'host' in section:
        settings['host'] = section['host'].strip()
        if not settings['host']:
            raise ConfigError('"host" is empty')
    if 'access' in settings and 'host' in settings:
        raise ConfigError('sets both "access" and "host"; use one of them')
    if 'path' in section:
        value = section['path'].strip()
        if not value:
            raise ConfigError('"path" is empty')
        settings['path'] = str((Path(path).resolve().parent / Path(value).expanduser()))
    general = check_general(sections)
    if 'auto_apply_custom_settings' in general:
        settings['auto_apply_custom_settings'] = general['auto_apply_custom_settings']
    return settings


def read_config(path):
    """Read and check a settings file for `serve`; returns only the settings it actually sets.
    (The other commands' sections are checked by `command_settings`.)"""
    return serve_settings(read_ini(path), path)


# ---- the settings of the other commands: made from their command-line options ----

def settings_options(parser):
    """{setting name: argparse action} - the options of a command that can be set in the settings file: not the
    file-related ones (CONFIG_SKIP_DESTS), not the options that take a list of values (--author, --do ...), except
    --ignore, whose patterns from the file and the command line are added together."""
    found = {}
    for action in parser._actions:
        if not action.option_strings or action.dest in CONFIG_SKIP_DESTS:
            continue
        if isinstance(action, (argparse._HelpAction, argparse._VersionAction, argparse._AppendAction,
                               argparse._CountAction, argparse._AppendConstAction)) and action.dest != 'ignore':
            continue
        found[action.dest] = action
    return found


def convert_setting(action, raw, key):
    """The value of one setting as the command-line option would have made it; NOTHING when left empty."""
    text = raw.strip()
    if text == '':
        return NOTHING
    if isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction)):
        return action.const if parse_yes_no(text, key) else action.default
    if isinstance(action, argparse._AppendAction):         # --ignore: several patterns, separated by ; or new lines
        return [piece.strip() for piece in re.split(r'[;\n]', text) if piece.strip()]
    if action.nargs is not None:
        raise ConfigError(f'"{key}" cannot be set in a settings file')
    value = text
    if action.type is not None:
        try:
            value = action.type(text)
        except (ValueError, TypeError, argparse.ArgumentTypeError) as exc:
            raise ConfigError(f'"{key}": {exc}') from None
    if action.choices is not None and value not in action.choices:
        if isinstance(value, str) and value.lower().replace('_', '-') in action.choices:
            value = value.lower().replace('_', '-')
        else:
            raise ConfigError(f'"{key}" must be one of {", ".join(map(str, action.choices))}, not "{text}"')
    if isinstance(value, str) and value.startswith('~'):
        value = os.path.expanduser(value)
    return value


NOTHING = object()


def command_settings(parser, command, sections):
    """{option name: value} to use as defaults for `command`, from [general] and the command's own section."""
    options = settings_options(parser)
    check_general(sections)
    defaults = {}
    for source, name in (('general', 'answer'), (command, 'answer')):
        if name in sections.get(source, {}):
            defaults.pop('yes', None)
            defaults.pop('no', None)
            defaults.update(answer_defaults(sections[source][name]))
    section = sections.get(command, {})
    for key, raw in section.items():
        if key == 'answer':
            continue
        if key not in options:
            valid = ', '.join(sorted(set(options) | {'answer'}))
            raise ConfigError(f'has an unknown setting "{key}" in [{command}] (valid: {valid})')
        value = convert_setting(options[key], raw, key)
        if value is not NOTHING:
            defaults[key] = value
    for group in parser._mutually_exclusive_groups:
        chosen = [a.dest for a in group._group_actions if defaults.get(a.dest) not in (None, False)]
        if len(chosen) > 1:
            raise ConfigError(f'sets both "{chosen[0]}" and "{chosen[1]}" in [{command}]; use one of them')
    return defaults


def options_given(parser, argv):
    """The option names (dest) that were typed on the command line."""
    given = set()
    table = parser._option_string_actions
    for token in argv:
        if token == '--':
            break
        if not token.startswith('-') or token == '-':
            continue
        option = token.split('=', 1)[0]
        action = table.get(option)
        if action is None and option.startswith('--'):
            matches = {a for name, a in table.items() if name.startswith(option)}
            if len(matches) == 1:
                action = next(iter(matches))
        if action is not None:
            given.add(action.dest)
        elif not option.startswith('--'):             # joined short flags such as -ry
            for letter in option[1:]:
                action = table.get('-' + letter)
                if action is not None:
                    given.add(action.dest)
                    if action.nargs != 0:
                        break
    return given


def add_config_options(parser):
    group = parser.add_argument_group('settings file (booktools.ini)')
    group.add_argument('--config', metavar='FILE',
                       help='read default settings from this file (otherwise the first file that exists in '
                            'DEFAULT_CONFIG_LOCATIONS, a list in the settings part of this script, is used)')
    group.add_argument('--no-config', action='store_true', help='ignore any settings file this time')
    group.add_argument('--init-config', action='store_true',
                       help='write a commented settings file with every setting of every command (to --config '
                            'FILE, or the first entry of DEFAULT_CONFIG_LOCATIONS) and exit')
    group.add_argument('--check-config', action='store_true',
                       help='report whether the settings file is valid, without doing anything else')


def settings_parsers():
    """{command: parser} of every command whose settings are made from its command-line options."""
    return {'merge': build_merge_parser(), 'merge-epubs': build_merge_epubs_parser(), 'merge-pdfs': build_merge_pdfs_parser(),
            'unlock-pdfs': unlock_build_parser(), 'rename-epubs': build_rename_epubs_parser(),
            'compress': build_compress_parser(), 'strip-exif': build_strip_parser(),
            'check-links': build_check_links_parser(),
            'validate': build_validate_parser(), 'metadata': build_metadata_parser(),
            'reorder': build_reorder_parser(), 'pdf2epub': build_pdf2epub_parser(),
            'convert': build_convert_parser(), 'fast-epub': build_fast_epub_parser(),
            'install': build_install_parser()}


def parse_with_settings(parser, command, argv):
    """parser.parse_args(argv), with the defaults of the settings file under the command line:
    what you type beats the file, and the file beats the built-in defaults."""
    argv = sys.argv[1:] if argv is None else list(argv)
    if '-h' in argv or '--help' in argv:     # help must work even when the settings file is broken
        return parser.parse_args(argv)
    pre = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    pre.add_argument('--config')
    pre.add_argument('--no-config', action='store_true')
    pre.add_argument('--init-config', action='store_true')
    pre.add_argument('--check-config', action='store_true')
    known, _ = pre.parse_known_args(argv)
    if known.config and known.no_config:
        parser.error('--config cannot be combined with --no-config')
    if known.check_config:
        sys.exit(check_config(Path(known.config) if known.config else None))
    if known.init_config:
        places = config_candidates()
        if not known.config and not places:
            sys.exit('error: DEFAULT_CONFIG_LOCATIONS in this script is empty; name a file with --config')
        sys.exit(init_config(Path(known.config) if known.config else places[0]))
    defaults, used = {}, None
    if not known.no_config:
        explicit = bool(known.config)
        path = Path(known.config) if explicit else find_config_file()
        if path is not None:
            try:
                sections = read_ini(path)
                if explicit or auto_apply_of(sections):
                    defaults = command_settings(parser, command, sections)
                    used = path
            except ConfigError as exc:
                if explicit:
                    sys.exit(f'error: settings file {path} {exc}')
                warn(f'ignoring settings file {path}: it {exc}')
    if defaults:
        given = options_given(parser, argv)
        for group in parser._mutually_exclusive_groups:
            names = {a.dest for a in group._group_actions}
            if names & given:                      # a choice typed on the command line replaces the file's
                for name in names - given:
                    defaults.pop(name, None)
        adds_up = {a.dest for a in parser._actions if isinstance(a, argparse._AppendAction)}
        for name in given - adds_up:                # a list option (--ignore): the file's and the typed ones add up
            defaults.pop(name, None)
        if defaults:
            print(f'using settings from {used}', file=sys.stderr)
            parser.set_defaults(**defaults)
    elif used is not None and known.config:
        print(f'using settings from {used}', file=sys.stderr)
    return parser.parse_args(argv)


def write_new_file_atomically(target, text):
    """Create `target` with `text` so that it either exists completely or not at all.

    The text goes to a temporary file in the same folder first, is flushed to disk, and is
    then put in place without overwriting anything. A crash or a full disk part-way can leave
    a stray temporary file, never a half-written settings file. Raises FileExistsError if
    `target` is already there."""
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(dir=str(target.parent), prefix='.booktools_', suffix='.tmp')
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.link(str(temp), str(target))  # fails, atomically, if target exists
        except FileExistsError:
            raise
        except OSError:  # a file system without hard links: check, then rename
            if target.exists():
                raise FileExistsError(str(target)) from None
            os.rename(str(temp), str(target))
    finally:
        try:
            temp.unlink()
        except OSError:
            pass


def parse_pdfjs_mode(text, error=ValueError):
    """auto / latest / legacy / off; yes means auto and no means off."""
    word = text.strip().lower()
    word = {'yes': 'auto', 'true': 'auto', 'on': 'auto', '1': 'auto'}.get(word, word)
    word = {'no': 'off', 'false': 'off', '0': 'off'}.get(word, word)
    if word not in PDFJS_MODES:
        raise error(
            f'"pdfjs" must be auto, latest, legacy or off (yes and no also work), not "{text.strip()}"'
        )
    return word


def pdfjs_version_text(text):
    """argparse type: a PDF.js version number such as 6.5.438 (it ends up in a URL)."""
    value = text.strip()
    if not _PDFJS_VERSION_RE.fullmatch(value):
        raise argparse.ArgumentTypeError(f'{value!r} is not a version number like 6.5.438')
    return value


def build_config_template():
    """The commented settings file with every setting of every command."""
    import textwrap
    out = [
        '# booktools settings.  Anything you type on the command line wins over this file,',
        '# and anything left out here uses the built-in default.',
        '# Lines starting with # or ; are comments.  Yes/no values: yes, no, true, false, on, off.',
        '# Each command has its own section named after it; [general] applies to all of them.',
        '# To use a setting, remove the # in front of it and change the value.',
        '',
        '[general]',
        '',
        '# Apply this file automatically whenever you run a command without --config.',
        '# With "no" (or this line missing) the file is only used when you pass --config FILE.',
        'auto_apply_custom_settings = yes',
        '',
        '# What to answer when a command asks a yes/no question ("Continue?", "Overwrite?", "Convert it',
        '# to PNG?"): ask = ask me (the default), yes = always yes (like -y), no = always no (like -n).',
        '# A section below can set its own "answer".',
        '# answer = ask',
        '',
    ]
    parsers = settings_parsers()
    for command in SECTION_NAMES[1:]:
        if command == 'serve':
            out.extend(SERVE_TEMPLATE.rstrip('\n').split('\n'))
            out.append('')
            continue
        parser = parsers[command]
        formatter = parser._get_formatter()
        out += [f'[{command}]', '']
        for key, action in settings_options(parser).items():
            help_text = formatter._expand_help(action) if action.help else ''
            out += ['# ' + line for line in textwrap.wrap(' '.join(help_text.split()), 92)] if help_text else []
            if action.choices is not None:
                out.append('# Values: ' + ', '.join(map(str, action.choices)))
            if isinstance(action, (argparse._StoreTrueAction, argparse._StoreFalseAction)):
                example = 'no' if action.default in (None, False) else 'yes'
            elif action.default not in (None, ''):
                example = str(action.default)
            else:
                example = '<' + (action.metavar if isinstance(action.metavar, str) else 'value') + '>'
            out += [f'# {key} = {example}', '']
    return '\n'.join(out).rstrip('\n') + '\n'


_TEMPLATE_CACHE = []


def config_template():
    if not _TEMPLATE_CACHE:
        _TEMPLATE_CACHE.append(build_config_template())
    return _TEMPLATE_CACHE[0]


def __getattr__(name):          # CONFIG_TEMPLATE is built on first use, because it is made from the commands
    if name == 'CONFIG_TEMPLATE':
        return config_template()
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


def init_config(target):
    """Write the commented template to `target`. Returns 0, or an error message to exit with."""
    try:
        write_new_file_atomically(target, config_template())
    except FileExistsError:
        return f'error: {target} already exists; edit it, or remove it first to start over'
    except OSError as exc:
        return f'error: could not write {target}: {exc.strerror or exc}'
    print(f'wrote {target}\nEdit it to change the defaults; command-line options still win.')
    return 0


def check_sections(sections, path):
    """Check every section of a settings file; returns how many settings it sets (apart from auto-apply)."""
    serve_settings(sections, path)
    for command, parser in settings_parsers().items():
        command_settings(parser, command, sections)
    return sum(len([key for key in section if key != 'auto_apply_custom_settings'])
               for section in sections.values())


def describe_config(path):
    """(is it fine, one line saying what the file is) for `check_config`."""
    if not path.is_file():
        return True, 'not found (that is fine: built-in defaults are used)'
    try:
        sections = read_ini(path)
        count = check_sections(sections, path)
        auto = auto_apply_of(sections)
    except ConfigError as exc:
        return False, f'CORRUPTED or invalid: it {exc}. It will be skipped.'
    if auto:
        return True, f'valid, and applied automatically ({count} setting(s) changed)'
    return (
        True,
        'valid, but auto_apply_custom_settings is not "yes", so it is only used with --config',
    )


def check_config(explicit):
    """Report on the settings file(s) without running a command; returns the exit status."""
    if explicit is not None:
        ok, message = describe_config(explicit)
        if not explicit.is_file():
            ok, message = False, 'not found'
        print(f'{explicit}: {message}')
        return 0 if ok else 1
    status = 0
    for candidate in config_candidates():
        ok, message = describe_config(candidate)
        print(f'{candidate}: {message}')
        status = status or (0 if ok else 1)
    return status


def port_number(text):
    """argparse type: a TCP port, 1-65535."""
    try:
        value = int(text)
    except ValueError:
        raise argparse.ArgumentTypeError(f'{text!r} is not a number') from None
    if not 1 <= value <= 65535:
        raise argparse.ArgumentTypeError(f'{value} is not a valid port (use 1-65535)')
    return value


def serve_main(argv=None):
    parser = argparse.ArgumentParser(
        prog=f'{PROG} serve', description=SERVE_HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    add_answer_options(parser, asks=False)
    parser.add_argument(
        'epub',
        metavar='path',
        nargs='?',
        help='.epub or .pdf file, or a folder: either extracted epub contents or PDFs to host '
        '(may be left out if a config file sets "path")',
    )
    who = parser.add_mutually_exclusive_group()
    who.add_argument(
        '--only-me',
        action='store_true',
        help='only this device can open it (this is the default)',
    )
    who.add_argument(
        '--share',
        action='store_true',
        help='any device on the same Wi-Fi/network can open it (no password: use trusted networks)',
    )
    parser.add_argument(
        '--port',
        type=port_number,
        default=None,
        help='port number to serve on, 1-65535 (default 8000)',
    )
    parser.add_argument(
        '--host',
        default=None,
        metavar='ADDRESS',
        help='advanced: the exact network address to listen on, instead of --only-me/--share '
        '(127.0.0.1 = this device only, 0.0.0.0 = every network connection)',
    )
    parser.add_argument(
        '--no-browser', action='store_true', help="don't try to auto-open a browser tab"
    )
    parser.add_argument(
        '--verbose',
        action='store_true',
        help='log every request (failed requests are always logged)',
    )
    parser.add_argument(
        '--allow-scripts',
        action='store_true',
        help='let EPUBs run their own JavaScript (blocked by default; only for books you trust)',
    )
    parser.add_argument(
        '--pdfjs',
        metavar='MODE',
        type=lambda text: parse_pdfjs_mode(text, argparse.ArgumentTypeError),
        default=None,
        help='PDF.js fallback viewer for browsers with no PDF viewer of their own (many smart TVs; '
        'loaded from cdnjs.cloudflare.com): auto = newest, with the old 3.11.174 as backup '
        '(default); latest = newest only; legacy = old only; off = never load it',
    )
    parser.add_argument(
        '--no-pdfjs',
        action='store_true',
        help='same as --pdfjs off',
    )
    parser.add_argument(
        '--pdfjs-latest-version',
        metavar='X.Y.Z',
        type=pdfjs_version_text,
        default=None,
        help=f'which PDF.js release "latest" means (default {PDFJS_LATEST_VERSION})',
    )
    parser.add_argument(
        '--allow-remote',
        action='store_true',
        help='let EPUBs load images, fonts and styles from https:// sites '
        '(blocked by default, so a book cannot phone home while you read it)',
    )
    configuration = parser.add_argument_group('settings file')
    configuration.add_argument(
        '--config',
        metavar='FILE',
        help='read default settings from this file (otherwise the first file that exists in '
        'DEFAULT_CONFIG_LOCATIONS, a list in the settings part of this script, is used)',
    )
    configuration.add_argument(
        '--no-config', action='store_true', help='ignore any settings file this time'
    )
    configuration.add_argument(
        '--init-config',
        action='store_true',
        help='write a commented settings file (to --config FILE, or the first entry of '
        'DEFAULT_CONFIG_LOCATIONS) and exit',
    )
    configuration.add_argument(
        '--check-config',
        action='store_true',
        help='report whether the settings file is valid, without starting a server',
    )
    args = parser.parse_args(argv)
    if args.host is not None and (args.share or args.only_me):
        parser.error('--host cannot be combined with --share or --only-me (pick one way to choose)')
    if args.config and args.no_config:
        parser.error('--config cannot be combined with --no-config')
    if args.check_config:
        sys.exit(check_config(Path(args.config) if args.config else None))
    if args.init_config:
        places = config_candidates()
        if not args.config and not places:
            sys.exit(
                'error: DEFAULT_CONFIG_LOCATIONS in this script is empty; name a file with --config'
            )
        sys.exit(init_config(Path(args.config) if args.config else places[0]))
    settings, config_file = {}, None
    if args.config and not args.no_config:
        # A file you named yourself is always applied, and a problem with it is an error.
        config_file = Path(args.config)
        try:
            settings = read_config(config_file)
        except ConfigError as exc:
            sys.exit(f'error: settings file {config_file} {exc}')
        print(f'using settings from {config_file}')
    elif not args.no_config:
        # A file found automatically is applied only if it is valid AND says to apply itself;
        # a missing, unreadable or broken one is simply skipped.
        candidate = find_config_file()
        if candidate is not None:
            try:
                found = read_config(candidate)
            except ConfigError as exc:
                serve_warn(f'ignoring settings file {candidate}: it {exc}')
            else:
                if found.get('auto_apply_custom_settings'):
                    settings, config_file = found, candidate
                    print(f'using settings from {candidate} (auto-applied)')
    if args.share or args.only_me or args.host is not None:
        chosen_host = '0.0.0.0' if args.share else args.host or '127.0.0.1'  # the command line wins
    elif settings.get('access') == 'share':
        chosen_host = '0.0.0.0'
    else:
        chosen_host = settings.get('host') or '127.0.0.1'
    args.host = chosen_host
    args.port = args.port if args.port is not None else settings.get('port', 8000)
    args.no_browser = args.no_browser or not settings.get('open_browser', True)
    for flag in ('verbose', 'allow_scripts', 'allow_remote'):
        setattr(args, flag, getattr(args, flag) or settings.get(flag, False))
    if args.no_pdfjs and args.pdfjs not in (None, 'off'):
        parser.error('--no-pdfjs cannot be combined with --pdfjs ' + args.pdfjs)
    args.pdfjs = 'off' if args.no_pdfjs else args.pdfjs or settings.get('pdfjs', 'auto')
    args.pdfjs_latest_version = (
        args.pdfjs_latest_version or settings.get('pdfjs_latest_version') or PDFJS_LATEST_VERSION
    )
    args.epub = args.epub or settings.get('path')
    if not args.epub:
        parser.error(
            'the following arguments are required: path (or set "path" in a settings file)'
        )
    for stream in (sys.stdout, sys.stderr):
        # A Windows console in a legacy code page would crash on a title with, say, CJK
        # characters; show a replacement mark instead.
        try:
            stream.reconfigure(errors='replace')
        except (AttributeError, ValueError):
            pass
    src_path = Path(args.epub)
    if not src_path.exists():
        sys.exit(f'error: {src_path} not found')
    if detect_mode(src_path) == 'pdf':
        library = PdfLibrary(src_path)
        count = len(library.scan())
        print(f'hosting {count} PDF file{"" if count == 1 else "s"} from {library.root}')
        PdfHandler.library = library
        PdfHandler.verbose = args.verbose
        PdfHandler.pdfjs = args.pdfjs != 'off'
        PdfHandler.pdfjs_mode = args.pdfjs if PdfHandler.pdfjs else 'auto'
        PdfHandler.pdfjs_latest = args.pdfjs_latest_version
        if PdfHandler.pdfjs:
            newest, old = args.pdfjs_latest_version, PDFJS_LEGACY_VERSION
            plan = {
                'auto': f'PDF.js {newest}, with {old} as backup',
                'latest': f'PDF.js {newest} only',
                'legacy': f'PDF.js {old} only',
            }[args.pdfjs]
            print(
                f'PDF.js fallback is on ({plan}): browsers with no PDF viewer of their own '
                '(many smart TVs) load it from cdnjs.cloudflare.com; --pdfjs off turns it off'
            )
        run_server(PdfHandler, args.host, args.port, args.no_browser)
        return
    try:
        book = ServedBook(open_book_source(src_path))
    except zipfile.BadZipFile as exc:
        other = foreign_format(src_path) if src_path.is_file() else None
        sys.exit(
            f'error: {src_path} is not an EPUB'
            + (
                f': it looks like {other}. Convert it to EPUB first.'
                if other
                else f' - it is not a readable zip file ({exc}). Is the download incomplete?'
            )
        )
    except PermissionError:
        sys.exit(f'error: no permission to read {src_path}')
    except (NotImplementedError, UnsupportedContentError) as exc:
        sys.exit(f'error: this EPUB uses a zip feature that is not supported: {exc}')
    except ResourceTooLargeError as exc:
        sys.exit(f'error: a required file in this EPUB is too large to open: {exc}')
    except OSError as exc:
        sys.exit(f'error: could not read {src_path}: {exc.strerror or exc}')
    except Exception as exc:
        sys.exit(f'error: could not parse EPUB structure: {exc}')
    print(f'"{book.title}"' + (f' by {", ".join(book.authors)}' if book.authors else ''))
    print(
        f'{len(book.spine)} chapters, ' + (f'OPF at {book.opf_path}' if book.opf_path else 'no OPF')
    )
    if book.toc:
        print(f'table of contents: {len(book.toc)} top-level entries')
    if book.obfuscated_fonts:
        print(f'{len(book.obfuscated_fonts)} obfuscated font(s) will be de-obfuscated on the fly')
    if book.has_drm:
        serve_warn(f'{len(book.drm_paths)} resource(s) are DRM-protected and will not be viewable')
    ReaderHandler.book = book
    ReaderHandler.verbose = args.verbose
    ReaderHandler.chapter_cache = ByteLRU(CHAPTER_CACHE_BYTES)
    if args.allow_scripts:
        serve_warn('scripts inside the book are allowed to run - only do this for books you trust')
    if args.allow_remote:
        serve_warn('the book may load content from https:// sites - only for books you trust')
    ReaderHandler.csp = build_csp(args.allow_scripts, args.allow_remote)
    run_server(ReaderHandler, args.host, args.port, args.no_browser)


# ---------------------------------------------------------------------------
# check-links
# ---------------------------------------------------------------------------

CHECK_LINKS_HELP = r"""
Check that the files a book or web page points to really exist: the .css, .js,
images, fonts and other .html files it links, and the "#places" inside them.

What you can give it (several at once is fine; nothing = the current folder):
  book.epub        looks inside the EPUB. Also checks the book's own file list
                   and reading order, the contents page and the cover.
  page.html        one web page (or .xhtml / .htm); links are looked up next to it
  style.css        one style sheet (its url(...) and @import files)
  a folder         every .epub, .html, .xhtml, .htm and .css inside it,
                   and inside its sub-folders too (--no-subfolders = only this folder)

What counts as a problem:
  - a linked file that is missing
  - a file that exists but with other capital letters (works on Windows, breaks on
    phones, Linux and most web servers)
  - a link to a "#place" that is not in that page
  - a link that goes outside the book, or to a file on your own computer (C:\...)
  - a link written with backslashes (\) instead of slashes (/)
  - EPUB only: a file in the file list that is not in the book, a reading-order entry
    that is not in the file list, a file in the book that is not in the file list

Links to websites (https://...), mail and data: links are not opened, only counted.
Scripts (.js) are checked as files, but what a script loads while running cannot be
checked. Nothing is ever changed.

Examples:
  python booktools.py check-links book.epub
  python booktools.py check-links
  python booktools.py check-links "C:\Books" site/index.html
  python booktools.py check-links my_folder --no-subfolders -v

Exit code: 0 = everything is fine, 1 = problems found, 2 = could not start.
"""

LINK_HTML_SUFFIXES = {".html", ".xhtml", ".htm"}
LINK_CSS_SUFFIXES = {".css"}
LINK_MAX_MEMBER = 64 * 1024 * 1024   # bigger files inside a book are not read, only looked up
LINK_MAX_PROBLEMS = 200              # per container, so a broken book cannot flood the screen
_LINK_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:")
_CSS_COMMENT = re.compile(r"/\*.*?\*/", re.S)
_CSS_URL = re.compile(r"""url\(\s*(?:"([^"]*)"|'([^']*)'|([^)\s"']*))\s*\)""", re.I)
_CSS_IMPORT = re.compile(r"""@import\s+(?:"([^"]*)"|'([^']*)')""", re.I)
_LINK_URL_ATTRS = {
    "a": ("href",), "area": ("href",), "link": ("href",), "script": ("src",),
    "img": ("src",), "image": ("href", "xlink:href"), "source": ("src",),
    "audio": ("src",), "video": ("src", "poster"), "track": ("src",),
    "iframe": ("src",), "embed": ("src",), "object": ("data",), "use": ("href", "xlink:href"),
    "input": ("src",), "body": ("background",),
}


def _decode_text(data):
    for encoding in ("utf-8-sig", "utf-16"):
        try:
            return data.decode(encoding)
        except UnicodeError:
            pass
    return data.decode("latin-1")


class LinkCollector(html.parser.HTMLParser):
    """Collects (line, attribute, value) for every file reference, plus the ids on a page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.refs = []        # (line, kind, value) kind: 'link' or 'css'
        self.ids = set()
        self._in_style = False
        self._style_line = 1

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        line = self.getpos()[0]
        for name, value in attrs:
            if value is None:
                continue
            name = name.lower()
            if name in ("id", "name") or name == "xml:id":
                self.ids.add(value)
            if name in _LINK_URL_ATTRS.get(tag, ()) and value.strip():
                self.refs.append((line, "link", value.strip(), tag))
            elif name in ("srcset", "imagesrcset") and tag in ("img", "source", "link"):
                for piece in value.split(","):
                    piece = piece.strip().split(None, 1)
                    if piece:
                        self.refs.append((line, "link", piece[0], tag))
            elif name == "style":
                self.refs.extend((line + n, k, v, "style") for n, k, v in css_references(value))
        if tag == "style":
            self._in_style = True
            self._style_line = line

    def handle_endtag(self, tag):
        if tag.lower() == "style":
            self._in_style = False

    def handle_startendtag(self, tag, attrs):  # <tag/> must not open a <style> block
        self.handle_starttag(tag, attrs)
        if tag.lower() == "style":
            self._in_style = False

    def handle_data(self, data):
        if self._in_style:
            line = self._style_line
            self.refs.extend((line + n, k, v, "style") for n, k, v in css_references(data))
            self._style_line += data.count("\n")


def css_references(text):
    """[(line offset, 'css', value)] for url(...) and @import in a style sheet."""
    text = _CSS_COMMENT.sub(lambda m: "\n" * m.group(0).count("\n"), text)
    found = []
    for pattern in (_CSS_URL, _CSS_IMPORT):
        for m in pattern.finditer(text):
            value = next((g for g in m.groups() if g), "").strip()
            if value:
                found.append((text.count("\n", 0, m.start()), "css", value))
    return found


class LinkSource:
    """Either the inside of an EPUB (names in a zip) or a folder on disk.

    Files are named by a key: a zip name, or a path on disk. find() says whether a key
    exists, and when it only exists with other capital letters, what the real name is."""

    def __init__(self):
        self.ids_cache = {}

    def key_for(self, base_key, path):
        raise NotImplementedError

    def find(self, key):
        raise NotImplementedError

    def read(self, key):
        raise NotImplementedError


class ZipLinkSource(LinkSource):
    def __init__(self, zf):
        super().__init__()
        self.zf = zf
        self.sizes = {}
        for info in zf.infolist():
            if not info.filename.endswith("/"):
                self.sizes[info.filename] = info.file_size
        self.lower = {}
        for name in self.sizes:
            self.lower.setdefault(name.casefold(), name)

    def key_for(self, base_key, path):
        if path.startswith("/"):
            joined = path.lstrip("/")
        else:
            joined = posixpath.join(posixpath.dirname(base_key), path)
        parts = []
        for part in joined.split("/"):
            if part in ("", "."):
                continue
            if part == "..":
                if not parts:
                    return None            # climbs out of the book
                parts.pop()
            else:
                parts.append(part)
        return "/".join(parts)

    def find(self, key):
        if key in self.sizes:
            return "ok", key
        real = self.lower.get(key.casefold())
        if real:
            return "case", real
        if any(n.startswith(key.rstrip("/") + "/") for n in self.sizes):
            return "folder", key
        return "missing", None

    def read(self, key):
        if self.sizes.get(key, 0) > LINK_MAX_MEMBER:
            return b""
        try:
            return self.zf.read(key)
        except (KeyError, zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, zlib.error):
            return b""

    def label(self, key):
        return key


class DiskLinkSource(LinkSource):
    def __init__(self, root):
        super().__init__()
        self.root = os.path.abspath(root)     # where a link starting with "/" points

    def key_for(self, base_key, path):
        if path.startswith("/"):
            joined = os.path.join(self.root, *path.lstrip("/").split("/"))
        else:
            joined = os.path.join(os.path.dirname(base_key), *path.split("/"))
        return os.path.normpath(joined)

    def find(self, key):
        if os.path.isfile(key):
            return self._case(key)
        if os.path.isdir(key):
            return "folder", key
        return "missing", None

    @staticmethod
    def _case(key):
        """'ok' when every part of the path has exactly the right capitals."""
        head, tail = os.path.split(key)
        try:
            names = os.listdir(head or ".")
        except OSError:
            return "ok", key
        if tail in names:
            return "ok", key
        for name in names:
            if name.casefold() == tail.casefold():
                return "case", os.path.join(head, name)
        return "ok", key        # a filesystem that matched it some other way (e.g. Unicode forms)

    def read(self, key):
        try:
            if os.path.getsize(key) > LINK_MAX_MEMBER:
                return b""
            with open(key, "rb") as handle:
                return handle.read()
        except OSError:
            return b""

    def label(self, key):
        return key


class LinkReport:
    def __init__(self, name):
        self.name = name
        self.problems = []      # (where, text)
        self.checked = 0
        self.external = 0
        self.files = 0
        self.hidden_problems = 0

    def problem(self, where, text):
        if len(self.problems) >= LINK_MAX_PROBLEMS:
            self.hidden_problems += 1
        else:
            self.problems.append((where, text))


def _split_link(value):
    """(path, fragment) with %20 etc. decoded and ?query removed."""
    value = html_unescape(value)
    path, _, fragment = value.partition("#")
    path = path.partition("?")[0]
    return unquote(path), unquote(fragment)


def _page_ids(source, key):
    if key not in source.ids_cache:
        collector = LinkCollector()
        try:
            collector.feed(_decode_text(source.read(key)))
            collector.close()
        except Exception:
            pass
        source.ids_cache[key] = collector.ids
    return source.ids_cache[key]


def check_one_reference(source, report, base_key, line, value, ids_of_base, what=""):
    """Look up one link found in the file base_key."""
    where = f"{source.label(base_key)}:{line}"
    raw = value
    if _LINK_SCHEME.match(value):
        if re.match(r"^[A-Za-z]:[\\/]", value):
            report.problem(where, f"points to a file on your own computer: {raw}")
        else:
            report.external += 1
        return
    if value.startswith("//"):
        report.external += 1
        return
    if "\\" in value.partition("#")[0]:
        report.problem(where, f"uses \\ instead of / (breaks in most readers): {raw}")
        value = value.replace("\\", "/")
    path, fragment = _split_link(value)
    report.checked += 1
    if not path:                                   # "#place" in the same page
        if fragment and not fragment.startswith(("epubcfi(", "t=")) and what in ("a", "area", "use", "image"):
            if fragment not in ids_of_base and fragment != "top":
                report.problem(where, f'no place named "#{fragment}" on this page')
        return
    target = source.key_for(base_key, path)
    if target is None:
        report.problem(where, f"goes outside the book: {raw}")
        return
    status, real = source.find(target)
    if status == "missing":
        report.problem(where, f"file not found: {raw}")
        return
    if status == "case":
        report.problem(where, f"capital letters differ: {raw}   (real name: {posixpath.basename(real.replace(os.sep, '/'))})")
        target = real
    elif status == "folder":
        for index in ("index.html", "index.htm", "index.xhtml"):
            candidate = source.key_for(target + "/x", index) if isinstance(source, ZipLinkSource) \
                else os.path.join(target, index)
            if source.find(candidate)[0] != "missing":
                return
        if isinstance(source, DiskLinkSource):
            return        # a folder link is fine on a web server that lists folders
        report.problem(where, f"points to a folder, not a file: {raw}")
        return
    if fragment and not fragment.startswith(("epubcfi(", "t=")) \
            and os.path.splitext(target)[1].lower() in LINK_HTML_SUFFIXES:
        if fragment not in _page_ids(source, target):
            report.problem(where, f'no place named "#{fragment}" in {posixpath.basename(path)}: {raw}')


def check_document(source, report, key, kind):
    """Check every reference inside one html/css/xml file."""
    text = _decode_text(source.read(key))
    report.files += 1
    if kind == "css":
        for line, _, value in css_references(text):
            check_one_reference(source, report, key, line + 1, value, set(), "css")
        return
    collector = LinkCollector()
    try:
        collector.feed(text)
        collector.close()
    except Exception as exc:                        # damaged markup: report, keep going
        report.problem(source.label(key), f"could not be read as a web page ({exc})")
    source.ids_cache[key] = collector.ids
    for line, ref_kind, value, tag in collector.refs:
        if ref_kind == "css":
            if value.startswith("#"):
                continue                            # url(#filter) inside the same SVG/page
            check_one_reference(source, report, key, line, value, collector.ids, "css")
        else:
            check_one_reference(source, report, key, line, value, collector.ids, tag)


def _kind_of(name):
    suffix = os.path.splitext(name)[1].lower()
    if suffix in LINK_HTML_SUFFIXES:
        return "html"
    if suffix in LINK_CSS_SUFFIXES:
        return "css"
    return None


def check_epub_links(path):
    report = LinkReport(path)
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        report.problem(path, f"not a readable EPUB ({exc})")
        return report
    with zf:
        source = ZipLinkSource(zf)
        # 1. where is the book's file list (.opf)?
        opf_key = None
        container = source.read("META-INF/container.xml")
        if not container:
            report.problem("META-INF/container.xml", "missing: readers cannot find the book")
        else:
            try:
                root = parse_untrusted_xml(container)
                for el in root.iter():
                    if local(el.tag) == "rootfile" and el.get("full-path"):
                        opf_key = unquote(el.get("full-path"))
                        break
            except ET.ParseError as exc:
                report.problem("META-INF/container.xml", f"damaged ({exc})")
        listed = set()
        if opf_key and source.find(opf_key)[0] != "ok":
            report.problem("META-INF/container.xml", f"book file list not found: {opf_key}")
            opf_key = None
        if opf_key:
            listed |= _check_opf(source, report, opf_key)
        # 2. every page, style sheet and the contents file
        for name in sorted(source.sizes):
            kind = _kind_of(name)
            if kind:
                check_document(source, report, name, kind)
            elif name.lower().endswith(".ncx"):
                _check_ncx(source, report, name)
        # 3. files in the book that its file list does not mention
        if opf_key:
            for name in sorted(source.sizes):
                if name in listed or name == opf_key or name == "mimetype" \
                        or name.startswith("META-INF/") or name.endswith("/"):
                    continue
                report.problem(name, "is in the book but not in its file list")
    return report


def _check_opf(source, report, opf_key):
    """Manifest and reading order. Returns the set of file names the manifest lists."""
    listed = set()
    try:
        root = parse_untrusted_xml(source.read(opf_key))
    except ET.ParseError as exc:
        report.problem(opf_key, f"damaged ({exc})")
        return listed
    items = {}
    for el in root.iter():
        if local(el.tag) == "item" and el.get("href"):
            items[el.get("id")] = el
    for item_id, el in items.items():
        href = el.get("href")
        if _LINK_SCHEME.match(href):
            report.external += 1
            continue
        path, _ = _split_link(href)
        key = source.key_for(opf_key, path)
        report.checked += 1
        if key is None:
            report.problem(opf_key, f"file list entry goes outside the book: {href}")
            continue
        status, real = source.find(key)
        if status == "missing":
            report.problem(opf_key, f"file list entry not in the book: {href}")
        elif status == "case":
            report.problem(opf_key, f"file list entry has other capital letters: {href}   (real name: {real})")
            listed.add(real)
        else:
            listed.add(key)
    for el in root.iter():
        if local(el.tag) == "itemref":
            ref = el.get("idref")
            if ref not in items:
                report.problem(opf_key, f'reading order mentions "{ref}", which is not in the file list')
    for el in root.iter():
        if local(el.tag) == "meta" and el.get("name") == "cover":
            if el.get("content") not in items:
                report.problem(opf_key, f'cover points to "{el.get("content")}", which is not in the file list')
        if local(el.tag) == "reference" and el.get("href"):          # old-style guide (cover, toc)
            path, _ = _split_link(el.get("href"))
            key = source.key_for(opf_key, path)
            if key is not None and not _LINK_SCHEME.match(path) and source.find(key)[0] == "missing":
                report.problem(opf_key, f"guide entry not in the book: {el.get('href')}")
    return listed


def _check_ncx(source, report, key):
    try:
        root = parse_untrusted_xml(source.read(key))
    except ET.ParseError as exc:
        report.problem(key, f"damaged ({exc})")
        return
    report.files += 1
    for el in root.iter():
        if local(el.tag) == "content" and el.get("src"):
            check_one_reference(source, report, key, 0, el.get("src"), set(), "a")


def check_disk_links(path, root):
    report = LinkReport(path)
    source = DiskLinkSource(root)
    kind = _kind_of(path)
    if not os.path.isfile(path):
        report.problem(path, "file not found")
        return report
    check_document(source, report, os.path.abspath(path), kind)
    return report


def _collect_link_targets(arguments, subfolders, ignore=None):
    """Expand files and folders into [(kind, path, root)]; kind is 'epub', 'html' or 'css'."""
    targets, seen = [], set()

    def add(kind, path, root):
        real = os.path.realpath(path)
        if real not in seen:
            seen.add(real)
            targets.append((kind, path, root))

    for arg in arguments:
        if os.path.isdir(arg):
            for folder, dirs, files in os.walk(arg):
                dirs[:] = sorted((d for d in dirs if not d.startswith(".")
                                  and not (ignore and ignore.matches(os.path.join(folder, d), arg))),
                                 key=natural_key) if subfolders else []
                for name in sorted(files, key=natural_key):
                    if name.startswith(".") or (ignore and ignore.matches(os.path.join(folder, name), arg)):
                        continue
                    full = os.path.join(folder, name)
                    if name.lower().endswith(".epub"):
                        add("epub", full, None)
                    elif _kind_of(name):
                        add(_kind_of(name), full, arg)
        elif os.path.isfile(arg):
            if ignore and ignore.matches(arg):
                continue
            if arg.lower().endswith(".epub"):
                add("epub", arg, None)
            elif _kind_of(arg):
                add(_kind_of(arg), arg, os.path.dirname(os.path.abspath(arg)))
            else:
                warn(f"skipped (not an .epub, .html, .xhtml, .htm or .css file): {arg}")
        else:
            warn(f"not found: {arg}")
    return targets


def build_check_links_parser():
    """The command line of check-links (also used to build the settings file)."""
    parser = argparse.ArgumentParser(prog=f"{PROG} check-links", description=CHECK_LINKS_HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    add_answer_options(parser, asks=False)
    parser.add_argument("paths", nargs="*", metavar="PATH",
                        help="EPUB files, web pages, style sheets or folders (default: the current folder)")
    parser.add_argument("--no-subfolders", action="store_true",
                        help="for a folder: look only in the folder itself")
    parser.add_argument("-v", "--verbose", action="store_true",
                        help="also list the files that are fine")
    parser.add_argument("-o", "--output", metavar="FILE", help="also save the report (what is printed) in this text file")
    add_ignore_option(parser)
    add_config_options(parser)
    return parser


def check_links_main(argv=None):
    parser = build_check_links_parser()
    args = parse_with_settings(parser, "check-links", argv)
    with save_report(args.output):
        return check_links_run(args, parser)


def check_links_run(args, parser):
    paths = []
    for p in args.paths or ["."]:
        expanded = sorted(glob.glob(p), key=natural_key) if glob.has_magic(p) and not os.path.exists(p) else [p]
        paths.extend(expanded or [p])
    ignore = Ignorer.from_args(args)
    targets = _collect_link_targets(paths, not args.no_subfolders, ignore)
    ignore.report()
    if not targets:
        print("Nothing to check: no .epub, .html, .xhtml, .htm or .css files found.", file=sys.stderr)
        return 2
    bad = 0
    total_problems = 0
    for kind, path, root in targets:
        report = check_epub_links(path) if kind == "epub" else check_disk_links(path, root)
        count = len(report.problems) + report.hidden_problems
        total_problems += count
        if count:
            bad += 1
            print(f"\n{path}: {count} problem{'s' if count != 1 else ''}")
            for where, text in report.problems:
                print(f"  {where}  {text}")
            if report.hidden_problems:
                print(f"  ... and {report.hidden_problems} more")
        elif args.verbose:
            print(f"{path}: OK ({report.checked} links in {report.files} files, "
                  f"{report.external} to websites not opened)")
    print(f"\nChecked {len(targets)} item{'s' if len(targets) != 1 else ''}: "
          + ("everything is fine." if not bad else f"{bad} with problems ({total_problems} in all)."))
    return 1 if bad else 0


# ---------------------------------------------------------------------------
# compress
# ---------------------------------------------------------------------------

COMPRESS_HELP = r"""
Make EPUB and PDF files smaller. Your originals are not changed unless you ask with --overwrite or
--all: the small copy is saved next to each one as "name.small.epub" / "name.small.pdf" (or in the
folder you give with -o). A result is only kept when it really is smaller.

What you can give it (several at once is fine; nothing = the current folder):
  book.epub  file.pdf   single files
  a folder              every .epub and .pdf directly inside it (-r: in its sub-folders too)
  "part*.pdf"           a pattern

Replacing the originals:
  --overwrite   replace the files instead of making copies
  --all         --recursive and --overwrite together: every EPUB and PDF under the folder
It lists the files and asks once before touching anything; the answer is "no" unless you type y.
No backup is kept, so try --dry-run first, or keep a copy of anything you cannot replace.
A PDF with a digital signature is left alone. Existing "name.small" copies are skipped, and so are
links (shortcuts) found inside a folder, which could lead to files somewhere else.

How much to squeeze (--level):
  safe       nothing visible changes. EPUB: packed tighter, junk files (.DS_Store, Thumbs.db,
             __MACOSX) dropped, PNG pictures re-saved without losing a pixel.
             PDF: re-packed tighter, unused parts removed.
  balanced   (default) safe + photos re-saved as lighter JPEG (quality 80) and pictures bigger
             than 2000 pixels shrunk to 2000. Looks the same on a phone, tablet or screen.
  strong     the smallest file: photo quality 60, pictures shrunk to 1400 pixels, and in PDFs the
             photo-like lossless pictures become JPEG too. Fine for reading; not for printing.
             It also removes hidden details (EXIF, GPS, camera) from the JPEG and PNG pictures (see
             strip-exif), and keeps the result for that even when it is no smaller. The book's own
             title and author stay.

Fine tuning: --quality 1-95 (JPEG quality) and --max-side PIXELS (longest side of a picture)
replace the numbers of the level.

Pictures need Pillow (pip install pillow); without it only the lossless part is done.
PDFs need pikepdf (pip install pikepdf). EPUBs need nothing.

PDFs that open without a password but restrict copying or editing are compressed, and keep the
same restrictions. One that needs a password to open needs -p, and keeps that password.

What it does not touch: text, fonts, links, bookmarks, the table of contents. Pictures with transparency masks,
CMYK or special colour spaces are left as they are. Every result is re-opened and checked
(page count for PDFs; links and file list for EPUBs) and thrown away if anything looks wrong.

Examples:
  python booktools.py compress book.epub
  python booktools.py compress                          (every EPUB and PDF in this folder)
  python booktools.py compress my_folder -o small --level strong
  python booktools.py compress scan.pdf --quality 70 --max-side 1600
  python booktools.py compress locked.pdf -p secret
  python booktools.py compress my_folder --dry-run      (shows the savings, writes nothing)
  python booktools.py compress my_folder -r             (sub-folders too; makes copies)
  python booktools.py compress --all --dry-run          (what --all would save from here down)
  python booktools.py compress --all                    (asks, then replaces the originals)
  python booktools.py compress my_folder --all -y       (no question: be sure first)
"""

COMPRESS_LEVELS = {            # level: (JPEG quality, longest side in pixels, make lossless photos JPEG)
    "safe": (None, None, False),
    "balanced": (80, 2000, False),
    "strong": (60, 1400, True),
}
COMPRESS_JUNK_NAMES = {".ds_store", "thumbs.db", "desktop.ini"}
COMPRESS_KEEP_RATIO = 0.98     # a rebuilt picture must be at least this much smaller to be used


class CompressError(Exception):
    pass


def _pillow():
    try:
        from PIL import Image, ImageOps
    except ImportError:
        return None, None
    return Image, ImageOps


def _resample_filter(Image):
    return getattr(getattr(Image, "Resampling", Image), "LANCZOS")


def _fit_size(size, max_side):
    """New (width, height) so the longest side is at most max_side; the same size when it already fits."""
    biggest = max(size)
    if not max_side or biggest <= max_side:
        return size
    scale = max_side / biggest
    return max(1, round(size[0] * scale)), max(1, round(size[1] * scale))


def rebuild_picture(data, suffix, quality, max_side):
    """A smaller version of a .jpg/.jpeg/.png picture (bytes), or None when it cannot be made smaller.

    PNG stays PNG and JPEG stays JPEG, so no link has to change. Nothing is ever made bigger."""
    Image, ImageOps = _pillow()
    if Image is None:
        return None
    import warnings
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            img = Image.open(io.BytesIO(data))
            kind = img.format
            if kind not in ("JPEG", "PNG") or getattr(img, "n_frames", 1) > 1:
                return None
            img.load()
        out = io.BytesIO()
        if kind == "JPEG":
            if quality is None:
                return None
            img = ImageOps.exif_transpose(img)
            new_size = _fit_size(img.size, max_side)
            if new_size != img.size:
                img = img.resize(new_size, _resample_filter(Image))
            if img.mode not in ("RGB", "L", "CMYK"):
                img = img.convert("RGB")
            options = {"quality": quality, "optimize": True, "progressive": True}
            if img.info.get("icc_profile"):
                options["icc_profile"] = img.info["icc_profile"]
            img.save(out, "JPEG", **options)
        else:
            new_size = _fit_size(img.size, max_side if quality is not None else None)
            if new_size != img.size and img.mode in ("RGB", "RGBA", "L", "LA"):
                img = img.resize(new_size, _resample_filter(Image))
            options = {"optimize": True}
            if img.info.get("icc_profile"):
                options["icc_profile"] = img.info["icc_profile"]
            if "transparency" in img.info:
                options["transparency"] = img.info["transparency"]
            img.save(out, "PNG", **options)
        result = out.getvalue()
    except Exception:           # any odd picture is simply left as it is
        return None
    return result if len(result) < len(data) * COMPRESS_KEEP_RATIO else None


def compress_epub(src, dst, quality, max_side, strip=False):
    """Write a smaller copy of an EPUB. Returns a dict of what was done."""
    done = {"pictures": 0, "junk": 0, "unsafe": 0, "stripped": 0}
    try:
        zf = zipfile.ZipFile(src)
    except (zipfile.BadZipFile, OSError) as exc:
        raise CompressError(f"not a readable EPUB ({exc})")
    tmp = dst + ".part"
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    note_old_leftovers(os.path.dirname(os.path.abspath(dst)))
    try:
        with zf, zipfile.ZipFile(tmp, "w") as out:
            infos = [i for i in zf.infolist() if not i.filename.endswith("/")]
            infos.sort(key=lambda i: i.filename != "mimetype")      # the mimetype file must come first
            written = set()
            for info in infos:
                name = info.filename
                base = posixpath.basename(name).lower()
                if (name.startswith("__MACOSX/") or base in COMPRESS_JUNK_NAMES or base.startswith("._")) \
                        and name != "mimetype":
                    done["junk"] += 1
                    continue
                if unsafe_member_name(name):                # a path that climbs out of the folder the book is unpacked in
                    done["unsafe"] += 1
                    done["junk"] += 1
                    continue
                if name in written:
                    continue
                written.add(name)
                try:
                    data = zf.read(info)
                except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, zlib.error) as exc:
                    raise CompressError(f"cannot read {name} ({exc})")
                suffix = posixpath.splitext(name)[1].lower()
                if suffix in (".jpg", ".jpeg", ".png") and not name.startswith("META-INF/"):
                    smaller = rebuild_picture(data, suffix, quality, max_side)
                    if smaller is not None:
                        data = smaller
                        done["pictures"] += 1
                    if strip:
                        with contextlib.suppress(StripError):       # an odd picture stays as it is
                            clean = strip_picture(data)
                            if clean != data:
                                data = clean
                                done["stripped"] += 1
                member = zipfile.ZipInfo(name, date_time=info.date_time)
                member.external_attr = 0o644 << 16
                member.compress_type = zipfile.ZIP_STORED if name == "mimetype" else zipfile.ZIP_DEFLATED
                out.writestr(member, data, compresslevel=9)
        # Pictures keep their names and everything else is copied as it was, so the links can only change when
        # junk files were left out: the (slow) link check is only needed then.
        _verify_epub(src, tmp, check_links=done["junk"] > 0)
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return done


def _verify_epub(src, result, check_links=True):
    """The rebuilt book must be a sound zip and must not have more broken links than the original."""
    try:
        with zipfile.ZipFile(result) as zf:
            bad = zf.testzip()
            first = zf.infolist()[0].filename if zf.infolist() else ""
    except (zipfile.BadZipFile, OSError) as exc:
        raise CompressError(f"the small copy is damaged ({exc})")
    if bad:
        raise CompressError(f"the small copy is damaged ({bad})")
    with zipfile.ZipFile(src) as zf:
        had_mimetype = "mimetype" in zf.namelist()
    if had_mimetype and first != "mimetype":
        raise CompressError("the small copy does not start with the mimetype file")
    if not check_links:
        return
    after = check_epub_links(result)
    if after.problems or after.hidden_problems:
        before = check_epub_links(src)
        if len(after.problems) + after.hidden_problems > len(before.problems) + before.hidden_problems:
            raise CompressError("the small copy would have broken links, so it was not kept")


def _pdf_image_info(obj):
    """(components, filter name) for a picture this tool may rebuild, else None."""
    P = pikepdf
    try:
        if obj.get("/ImageMask", False) or "/Decode" in obj or "/Mask" in obj:
            return None
        if int(obj.get("/BitsPerComponent", 8)) != 8:
            return None
        smask = obj.get("/SMask")
        if smask is not None and "/Matte" in smask:
            return None
        space = obj.get("/ColorSpace")
        if isinstance(space, P.Array) and len(space) == 2 and str(space[0]) == "/ICCBased":
            components = int(space[1].get("/N", 0))
        elif str(space) == "/DeviceRGB":
            components = 3
        elif str(space) == "/DeviceGray":
            components = 1
        else:
            return None
        if components not in (1, 3):
            return None
        filt = obj.get("/Filter")
        if isinstance(filt, P.Array):
            if len(filt) != 1:
                return None
            filt = filt[0]
        return components, str(filt)
    except Exception:
        return None


def _rebuild_pdf_picture(obj, quality, max_side, flate_to_jpeg):
    """Shrink one picture inside a PDF in place. Returns True when it was replaced."""
    info = _pdf_image_info(obj)
    Image, _ = _pillow()
    if info is None or Image is None:
        return False
    components, filt = info
    width, height = int(obj.Width), int(obj.Height)
    mode = "RGB" if components == 3 else "L"
    new_size = _fit_size((width, height), max_side)
    import warnings
    try:
        if filt == "/DCTDecode":
            if quality is None:
                return False
            raw = obj.read_raw_bytes()
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                img = Image.open(io.BytesIO(raw))
                img.load()
            if img.mode != mode or img.size != (width, height):
                return False
            if new_size != img.size:
                img = img.resize(new_size, _resample_filter(Image))
            out = io.BytesIO()
            img.save(out, "JPEG", quality=quality, optimize=True, progressive=True)
            data = out.getvalue()
            if len(data) >= len(raw) * COMPRESS_KEEP_RATIO:
                return False
            obj.write(data, filter=pikepdf.Name.DCTDecode, decode_parms=None)
        elif filt == "/FlateDecode":
            if quality is None:
                return False
            raw = obj.read_bytes()
            if len(raw) != width * height * components:
                return False
            old_size = len(obj.read_raw_bytes())
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                img = Image.frombytes(mode, (width, height), raw)
            if new_size != img.size:
                img = img.resize(new_size, _resample_filter(Image))
            if flate_to_jpeg:
                out = io.BytesIO()
                img.save(out, "JPEG", quality=quality, optimize=True, progressive=True)
                data = out.getvalue()
                if len(data) < old_size * 0.7:                  # much smaller: it was a photograph
                    obj.write(data, filter=pikepdf.Name.DCTDecode, decode_parms=None)
                    obj.Width, obj.Height = img.size
                    return True
            if new_size == (width, height):
                return False
            data = zlib.compress(img.tobytes(), 9)
            if len(data) >= old_size * COMPRESS_KEEP_RATIO:
                return False
            obj.write(data, filter=pikepdf.Name.FlateDecode, decode_parms=None)
        else:
            return False
        obj.Width, obj.Height = img.size
        return True
    except Exception:
        return False


def compress_pdf(src, dst, passwords, quality, max_side, flate_to_jpeg, strip=False):
    """Write a smaller copy of a PDF. Returns a dict of what was done."""
    require_pikepdf()
    pdf = None
    for password in [""] + list(passwords or []):
        try:
            pdf = pikepdf.open(src, password=password)
            opened_with = password
            break
        except pikepdf.PasswordError:
            continue
        except Exception as exc:
            raise CompressError(f"not a readable PDF ({exc})")
    if pdf is None:
        raise CompressError("password protected: give the password with -p")
    done = {"pictures": 0, "stripped": 0}
    tmp = dst + ".part"
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    note_old_leftovers(os.path.dirname(os.path.abspath(dst)))
    try:
        with pdf:
            # Many PDFs open without a password but carry restrictions (no copying, no editing), which are stored
            # as encryption. The small copy keeps them, and any password, exactly as they were.
            locked = pdf.is_encrypted
            allowed = pdf.allow if locked else None
            pages = len(pdf.pages)
            if quality is not None:
                for obj in pdf.objects:
                    if isinstance(obj, pikepdf.Stream) and obj.get("/Subtype") == "/Image":
                        if _rebuild_pdf_picture(obj, quality, max_side, flate_to_jpeg):
                            done["pictures"] += 1
            if strip:
                for obj in pdf.objects:
                    if isinstance(obj, pikepdf.Stream) and obj.get("/Subtype") == "/Image" and _strip_pdf_picture(obj):
                        done["stripped"] += 1
            try:
                pdf.remove_unreferenced_resources()
            except Exception:
                pass
            pdf.save(tmp, compress_streams=True, recompress_flate=True,
                     object_stream_mode=pikepdf.ObjectStreamMode.generate,
                     fix_metadata_version=False,        # else an XMP block it cannot read is replaced by an empty one
                     **({"encryption": True} if locked else {}))
        try:
            with pikepdf.open(tmp, password=opened_with) as check:
                if check.is_encrypted != locked or (locked and check.allow != allowed):
                    raise CompressError("the small copy would not keep the same restrictions, so it was not kept")
                if len(check.pages) != pages:
                    raise CompressError("the small copy has a different number of pages, so it was not kept")
        except pikepdf.PdfError as exc:
            raise CompressError(f"the small copy is damaged ({exc})")
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    return done


# A small copy this script made: "name.small.epub", or "name.small (2).pdf" when two had the same name
COMPRESS_COPY = re.compile(r"\.small( \(\d+\))?\.(epub|pdf)$", re.I)


def _compress_targets(arguments, ignore=None, recursive=False, links=True):
    """[(path, kind)] for the files, folders and patterns typed; kind is 'epub' or 'pdf'."""
    found, seen = [], set()

    def add(path, root=None):
        kind = "epub" if path.lower().endswith(".epub") else "pdf" if path.lower().endswith(".pdf") else None
        base = os.path.basename(path)
        if kind is None or base.startswith(".") or COMPRESS_COPY.search(base):
            return False
        if ignore and ignore.matches(path, root):
            return True                                 # found, but left out on purpose
        real = os.path.realpath(path)
        if real not in seen:
            seen.add(real)
            found.append((path, kind))
        return True

    for argument in arguments or ["."]:
        if os.path.isdir(argument) and recursive:
            # hidden folders are left alone, and links to folders are not followed (no endless loops)
            for folder, subfolders, names in os.walk(argument, onerror=lambda exc: warn(
                    f"cannot look inside {exc.filename} ({exc.strerror})")):
                subfolders[:] = sorted((d for d in subfolders if not d.startswith(".")), key=natural_key)
                for name in sorted(names, key=natural_key):
                    full = os.path.join(folder, name)
                    if os.path.isfile(full) and (links or not os.path.islink(full)):
                        add(full, argument)
        elif os.path.isdir(argument):
            for name in sorted(os.listdir(argument), key=natural_key):
                full = os.path.join(argument, name)
                if os.path.isfile(full) and (links or not os.path.islink(full)):
                    add(full, argument)
        elif not os.path.exists(argument) and any(c in argument for c in "*?["):
            matches = sorted(glob.glob(argument), key=natural_key)
            if not sum(bool(os.path.isfile(m) and add(m)) for m in matches):     # every match, not just the first
                warn(f"no .epub or .pdf files match: {argument}")
        elif os.path.isfile(argument):
            if not add(argument):
                warn(f"skipped (not an .epub or .pdf, or already a .small copy): {argument}")
        else:
            warn(f"not found: {argument}")
    return found


def _strip_pdf_picture(obj):
    """Hidden details out of one picture inside a PDF. True when there were some."""
    changed = False
    try:
        if "/Metadata" in obj:              # an XMP block of the picture's own
            del obj["/Metadata"]
            changed = True
        filters = obj.get("/Filter")
        if isinstance(filters, pikepdf.Array):
            filters = filters[0] if len(filters) == 1 else None
        if filters == pikepdf.Name.DCTDecode:
            raw = obj.read_raw_bytes()
            clean = strip_picture(raw)
            if clean != raw:
                obj.write(clean, filter=pikepdf.Name.DCTDecode, decode_parms=obj.get("/DecodeParms"))
                changed = True
    except Exception:                       # an odd picture stays as it is
        pass
    return changed


def pdf_is_signed(path, passwords=()):
    """Does the PDF carry a digital signature? Saving it again would break the signature."""
    try:
        for password in [""] + list(passwords or []):
            with contextlib.suppress(pikepdf.PasswordError), pikepdf.open(path, password=password) as pdf:
                return bool(int(pdf.Root.AcroForm.SigFlags) & 1)
    except Exception:           # no form at all or unreadable: compress_pdf reports the last one itself
        pass
    return False


def confirm_overwrite(targets, mode):
    """One question for the whole run, before any original is replaced. True to go ahead."""
    total = sum(os.path.getsize(path) for path, _kind in targets)
    count = f"{len(targets)} file{'s' if len(targets) != 1 else ''}"
    print(f"About to REPLACE {count} ({human_size(total)}) with smaller versions:", file=sys.stderr)
    for path, _kind in targets[:20]:
        print(f"  {path}", file=sys.stderr)
    if len(targets) > 20:
        print(f"  ... and {len(targets) - 20} more (--dry-run shows them all)", file=sys.stderr)
    print("No backup is kept. Unless the level is 'safe', pictures lose quality for good.", file=sys.stderr)
    return ask_yes_no(f"Overwrite all {count}?", False, mode)


def build_compress_parser():
    """The command line of compress (also used to build the settings file)."""
    parser = argparse.ArgumentParser(prog=f"{PROG} compress", description=COMPRESS_HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    add_answer_options(parser)
    parser.add_argument("paths", nargs="*", metavar="PATH",
                        help="EPUB or PDF files, or folders (default: the current folder)")
    parser.add_argument("--remove-blank-pictures", action="store_true",
                        help="EPUB: also remove tiny single-colour pictures (the dots some PDF conversions leave)")
    parser.add_argument("--all", action="store_true", dest="compress_all",
                        help="every EPUB and PDF in the folder and all its sub-folders, replacing the originals "
                             "after asking once (the same as --recursive --overwrite)")
    parser.add_argument("-r", "--recursive", action="store_true",
                        help="also look in sub-folders (hidden ones are skipped)")
    parser.add_argument("--overwrite", action="store_true", dest="overwrite_originals",
                        help="replace the originals instead of making copies; asks once first, keeps no backup "
                             "(-y typed on the command line skips the question)")
    parser.add_argument("-o", "--output", metavar="FOLDER",
                        help='where to save the small copies (default: next to each original, as "name.small.ext"); '
                             "with a single file, a file name ending in .epub / .pdf also works")
    parser.add_argument("--level", choices=list(COMPRESS_LEVELS), default="balanced",
                        help="how much to squeeze. safe: nothing visible changes (packs the file tighter, drops junk "
                             "files, re-saves PNGs without losing a pixel; JPEG photos are left alone). balanced "
                             "(default): also re-saves photos as JPEG quality 80 and shrinks pictures bigger than "
                             "2000 pixels to 2000; looks the same on a screen. strong: the smallest file: photo "
                             "quality 60, pictures shrunk to 1400 pixels, and in PDFs photo-like lossless pictures "
                             "become JPEG; hidden picture details (GPS, camera ...) are removed; fine for reading, not for "
                             "printing. (There is no level called "
                             "aggressive: strong is the top one.)")
    parser.add_argument("--quality", type=int, metavar="1-95", help="JPEG quality of pictures (replaces the level's)")
    parser.add_argument("--max-side", type=int, metavar="PIXELS",
                        help="shrink pictures whose longest side is bigger than this (replaces the level's)")
    parser.add_argument("-p", "--password", action="append", metavar="PASSWORD",
                        help="password for locked PDFs; repeat it to try several")
    parser.add_argument("--dry-run", action="store_true", help="show the savings but save nothing")
    add_ignore_option(parser)
    add_config_options(parser)
    return parser


def compress_main(argv=None):
    parser = build_compress_parser()
    args = parse_with_settings(parser, "compress", argv)
    quality, max_side, flate_to_jpeg = COMPRESS_LEVELS[args.level]
    if args.quality is not None:
        if not 1 <= args.quality <= 95:
            parser.error("--quality must be between 1 and 95")
        quality = args.quality
    if args.max_side is not None:
        if args.max_side < 100:
            parser.error("--max-side must be at least 100")
        max_side = args.max_side
        quality = 80 if quality is None else quality     # asking for shrinking means pictures are processed
    overwrite = args.overwrite_originals or args.compress_all
    strip = args.level == "strong"                      # also remove pictures' hidden details
    given = options_given(parser, sys.argv[1:] if argv is None else list(argv))
    if overwrite and args.output:
        if "output" in given:
            parser.error("-o saves copies, so it cannot be used with --overwrite or --all")
        args.output = None                              # it came from the settings file
    ignore = Ignorer.from_args(args)
    # Replacing: a link found in a folder could lead anywhere, so only real files there (or a link typed by name)
    targets = _compress_targets(args.paths, ignore, args.recursive or args.compress_all, links=not overwrite)
    ignore.report()
    if not targets:
        print("Nothing to compress: no .epub or .pdf files found.", file=sys.stderr)
        return 2
    if quality is not None and _pillow()[0] is None:
        warn(f"Pillow is not installed, so pictures are left as they are ({pip_command('pillow')}). "
             "Only the lossless part is done.")
        quality = None
    single_file = None
    if args.output and len(targets) == 1 and args.output.lower().endswith((".epub", ".pdf")):
        single_file = args.output
        if not single_file.lower().endswith("." + targets[0][1]):
            parser.error(f"-o {args.output}: the name must end in .{targets[0][1]} like the input")

    if any(kind == "pdf" for _path, kind in targets):
        require_pikepdf()               # stop now, not halfway through with some files already replaced
    if overwrite and not args.dry_run:
        mode = answer_mode(args)
        if mode == "yes" and "yes" not in given:        # "answer = yes" in a settings file is not enough here
            mode = None
        answer = confirm_overwrite(targets, mode)
        if answer is None:
            parser.error("replacing files asks first: run it in a terminal, or add -y to go ahead without asking")
        if not answer:
            print("Stopped: nothing was changed.", file=sys.stderr)
            return 1

    total_before = total_after = made = failed = 0
    used = set()
    scratch = tempfile.mkdtemp(prefix="booktools-compress-") if args.dry_run else None
    work = None                         # --overwrite: a hidden folder beside the file being done
    try:
        for path, kind in targets:
            if work:
                shutil.rmtree(work, ignore_errors=True)
                work = None
            try:
                before = os.path.getsize(path)
            except OSError as exc:          # deleted or unplugged since the list was made
                print(f"{path}: {explain_os_error(exc)}")
                failed += 1
                continue
            stem, ext = os.path.splitext(os.path.basename(path))
            if overwrite:
                final = path
            elif single_file:
                final = single_file
            elif args.output:
                final = os.path.join(args.output, f"{stem}.small{ext}")
            else:
                final = os.path.join(os.path.dirname(path), f"{stem}.small{ext}")
            number = 2
            while not overwrite and os.path.normcase(os.path.abspath(final)) in used:
                final = os.path.join(os.path.dirname(final), f"{stem}.small ({number}){ext}")
                number += 1
            if not overwrite and same_file(final, path):
                print(f"skipped {path}: the small copy would replace the original")
                failed += 1
                continue
            used.add(os.path.normcase(os.path.abspath(final)))
            target = os.path.join(scratch, os.path.basename(final)) if scratch else final
            try:
                if overwrite and kind == "pdf" and pdf_is_signed(path, args.password):
                    print(f"{path}: has a digital signature, which compressing would break. Left as it is")
                    continue
                if overwrite and not scratch:
                    real = os.path.realpath(path)       # a link stays a link; the file it points to is replaced
                    work = tempfile.mkdtemp(prefix=".compress-", dir=os.path.dirname(real))
                    target = os.path.join(work, "small" + ext.lower())
                if kind == "epub":
                    done = compress_epub(path, target, quality, max_side, strip)
                else:
                    done = compress_pdf(path, target, args.password, quality, max_side, flate_to_jpeg, strip)
            except CompressError as exc:
                print(f"{path}: {exc}")
                failed += 1
                continue
            except OSError as exc:
                print(f"{path}: {explain_os_error(exc)}. The original was not changed")
                failed += 1
                continue
            except Exception as exc:        # one strange file must not end a run over hundreds
                print(f"{path}: could not be compressed ({type(exc).__name__}: {exc}). The original was not changed")
                failed += 1
                continue
            blank = 0
            if args.remove_blank_pictures and kind == "epub":
                try:
                    blank = remove_blank_pictures(target) or 0
                except Exception as exc:
                    print(f"{path}: blank pictures were not removed ({type(exc).__name__}: {exc})")
            after = os.path.getsize(target)
            total_before += before
            if after >= before and not done["stripped"] and not blank:
                os.remove(target)
                total_after += before
                left = "left as it is" if overwrite else "no new file"
                print(f"{path}: already as small as it gets ({human_size(before)}), {left}")
                continue
            if overwrite and not scratch:
                try:
                    with contextlib.suppress(OSError):          # some phone storage has no permissions to copy
                        shutil.copymode(real, target)
                    os.replace(target, real)
                except OSError as exc:
                    print(f"{path}: {explain_os_error(exc)}. The original was not changed")
                    total_after += before
                    failed += 1
                    continue
            total_after += after
            made += 1
            extra = f", {done['pictures']} picture{'s' if done['pictures'] != 1 else ''} lightened" if done["pictures"] else ""
            extra += (f", {done['junk'] - done.get('unsafe', 0)} junk file{'s' if done['junk'] - done.get('unsafe', 0) != 1 else ''} dropped"
                      if done.get("junk", 0) - done.get("unsafe", 0) else "")
            extra += (f", {done['unsafe']} entr{'y' if done['unsafe'] == 1 else 'ies'} with a path that climbs out of "
                      f"the book left out" if done.get("unsafe") else "")
            if blank:
                extra += f", {blank} blank picture{'s' if blank != 1 else ''} removed"
            if done["stripped"]:
                extra += f", hidden details removed from {done['stripped']} picture{'s' if done['stripped'] != 1 else ''}"
            percent = round(100 * (before - after) / before)
            if overwrite:
                where = "would replace the original" if args.dry_run else "replaced the original"
            else:
                where = f"{'would be saved as' if args.dry_run else '->'} {final}"
            print(f"{path}: {human_size(before)} -> {human_size(after)} ({'-' if percent >= 0 else '+'}{abs(percent)}%){extra}\n    {where}")
            if scratch:
                os.remove(target)
    finally:
        for folder in (scratch, work):
            if folder:
                shutil.rmtree(folder, ignore_errors=True)
    if total_before:
        saved = max(total_before - total_after, 0)
        print(f"\n{len(targets)} file{'s' if len(targets) != 1 else ''}: {made} made smaller"
              + (f", {failed} could not be done" if failed else "")
              + f". Saved {human_size(saved)} of {human_size(total_before)}."
              + (" (preview only - nothing was saved)" if args.dry_run else ""))
    elif failed:
        print(f"\n{failed} could not be done.")
    return 1 if failed else 0


# ---------------------------------------------------------------------------
# validate
# ---------------------------------------------------------------------------
# strip-exif (hidden details out of pictures and videos)
# From https://github.com/official-kandoamoa/strip-exif (MIT). Pictures are no longer re-saved here: the
# hidden blocks are cut out of the file, so no quality is lost. Also used by compress --level strong.
# ---------------------------------------------------------------------------

STRIP_IMAGE_EXTS = (".jpg", ".jpeg", ".png")
STRIP_VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".mkv", ".avi", ".webm")

STRIP_HELP = r"""
Remove hidden details (EXIF, GPS location, camera, date, comments, thumbnails) from pictures and videos.

The picture itself is not re-saved, so it loses no quality. Kept: which way up it goes, and the colour
profile (--drop-icc removes that too; colours may then look a little different). Videos need ffmpeg and
are copied without re-encoding.

Your originals are not changed unless you ask with --overwrite: the clean copy is "name.clean.ext".

Examples:
  python booktools.py strip-exif photo.jpg                    (makes photo.clean.jpg)
  python booktools.py strip-exif photo.jpg -o safe.jpg
  python booktools.py strip-exif photos                       (every picture and video in the folder)
  python booktools.py strip-exif photos -r -o cleaned         (sub-folders too, copies into "cleaned")
  python booktools.py strip-exif "photos/img_*.jpg"
  python booktools.py strip-exif photos --overwrite           (asks once, then replaces the originals)

What you can see in a picture (faces, street signs, screens) is of course still there.
For pictures inside EPUBs and PDFs use: python booktools.py compress --level strong
"""

PNG_KEEP = frozenset({b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"iCCP",
                      b"sBIT", b"bKGD", b"pHYs", b"cICP", b"acTL", b"fcTL", b"fdAT"})


class StripError(Exception):
    pass


def _exif_orientation(tiff):
    """The 'which way up' number (1-8) of an EXIF block, 1 when there is none or it cannot be read."""
    order = {b"II": "little", b"MM": "big"}.get(tiff[:2])
    if not order:
        return 1

    def number(at, size):
        return int.from_bytes(tiff[at:at + size], order)

    start = number(4, 4)
    for entry in range(min(number(start, 2), 512)):
        at = start + 2 + 12 * entry
        if number(at, 2) == 0x0112:
            value = number(at + 8, 2)
            return value if 1 <= value <= 8 else 1
    return 1


def _orientation_only(value):
    """An EXIF block that says which way up the picture goes and nothing else."""
    return (b"MM\x00\x2a\x00\x00\x00\x08\x00\x01\x01\x12\x00\x03\x00\x00\x00\x01"
            + value.to_bytes(2, "big") + b"\x00\x00\x00\x00\x00\x00")


def _strip_jpeg(data, drop_icc):
    kept, at, orientation = [], 2, 1
    while True:
        if at + 2 > len(data) or data[at] != 0xFF:
            raise StripError("damaged JPEG")
        marker = data[at + 1]
        if marker == 0xFF:                              # padding
            at += 1
            continue
        if marker == 0xD9:                              # the end; anything after it (hidden extras) is left out
            break
        if marker == 0x01 or 0xD0 <= marker <= 0xD7:
            kept.append(data[at:at + 2])
            at += 2
            continue
        length = int.from_bytes(data[at + 2:at + 4], "big")
        end = at + 2 + length
        if length < 2 or end > len(data):
            raise StripError("damaged JPEG")
        body = data[at + 4:end]
        if marker == 0xE1 and body.startswith(b"Exif\x00\x00"):
            orientation = _exif_orientation(body[6:])
        # APP0 (JFIF) and APP14 (Adobe: says how the colours are stored) are needed to show the picture
        wanted = not (0xE0 <= marker <= 0xEF or marker == 0xFE) \
            or (marker == 0xE0 and body.startswith(b"JFIF\x00")) \
            or (marker == 0xEE and body.startswith(b"Adobe")) \
            or (marker == 0xE2 and body.startswith(b"ICC_PROFILE\x00") and not drop_icc)
        if wanted:
            kept.append(data[at:end])
        at = end
        if marker == 0xDA:                              # picture data runs up to the next real marker
            while True:
                at = data.find(b"\xff", at)
                if at < 0 or at + 1 >= len(data):
                    raise StripError("the JPEG is cut off")
                following = data[at + 1]
                if following == 0x00 or 0xD0 <= following <= 0xD7:
                    at += 2
                elif following == 0xFF:
                    at += 1
                else:
                    break
            kept.append(data[end:at])
    if orientation != 1:
        block = b"Exif\x00\x00" + _orientation_only(orientation)
        place = 1 if kept and kept[0][:2] == b"\xff\xe0" else 0
        kept.insert(place, b"\xff\xe1" + (len(block) + 2).to_bytes(2, "big") + block)
    return b"\xff\xd8" + b"".join(kept) + b"\xff\xd9"


def _png_chunk(kind, body):
    return len(body).to_bytes(4, "big") + kind + body + zlib.crc32(kind + body).to_bytes(4, "big")


def _strip_png(data, drop_icc):
    kept, at, orientation = [data[:8]], 8, 1
    while True:
        length = int.from_bytes(data[at:at + 4], "big")
        kind, end = data[at + 4:at + 8], at + 12 + length
        if len(kind) != 4 or end > len(data):
            raise StripError("damaged PNG")
        if kind == b"eXIf":
            orientation = _exif_orientation(data[at + 8:end - 4])
        elif kind in PNG_KEEP and not (drop_icc and kind == b"iCCP"):
            kept.append(data[at:end])
        elif not kind[0] & 0x20 and kind not in PNG_KEEP:
            raise StripError("this PNG has a part it cannot be shown without")
        if kind == b"IEND":
            break
        at = end
    if orientation != 1:
        kept.insert(2, _png_chunk(b"eXIf", _orientation_only(orientation)))     # right after IHDR
    return b"".join(kept)


def strip_picture(data, drop_icc=False):
    """The JPEG or PNG `data` without its hidden details; the pixels are untouched. StripError if it cannot be."""
    if data.startswith(b"\xff\xd8"):
        return _strip_jpeg(data, drop_icc)
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return _strip_png(data, drop_icc)
    raise StripError("not a JPEG or PNG picture")


def strip_video(source, target):
    """A copy of the video without its details, chapters and data tracks (where phones keep GPS)."""
    if not shutil.which("ffmpeg"):
        raise StripError(f"videos need ffmpeg - {install_hint('ffmpeg')}")
    command = ["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", os.path.abspath(source), "-map", "0",
               "-map", "-0:d?", "-map_metadata", "-1", "-map_chapters", "-1", "-fflags", "+bitexact",
               "-flags:v", "+bitexact", "-flags:a", "+bitexact", "-c", "copy", os.path.abspath(target)]
    done = subprocess.run(command, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    if done.returncode or not os.path.isfile(target) or not os.path.getsize(target):
        lines = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise StripError(f"ffmpeg could not do it ({lines[-1] if lines else 'no message'})")


def _strip_targets(arguments, ignore, recursive, links, suffix):
    """The pictures and videos named by files, folders and patterns."""
    found, seen = [], set()
    types = STRIP_IMAGE_EXTS + STRIP_VIDEO_EXTS

    def add(path, root=None):
        base = os.path.basename(path)
        stem, ext = os.path.splitext(base)
        if ext.lower() not in types or base.startswith("."):
            return False
        if root is not None and suffix and re.search(re.escape(suffix) + r"( \(\d+\))?$", stem):
            return False                                    # a copy made by an earlier run
        if ignore and ignore.matches(path, root):
            return True
        real = os.path.realpath(path)
        if real not in seen:
            seen.add(real)
            found.append(path)
        return True

    for argument in arguments:
        if os.path.isdir(argument):
            for folder, subfolders, names in os.walk(argument, onerror=lambda exc: warn(
                    f"cannot look inside {exc.filename} ({exc.strerror})")):
                subfolders[:] = sorted((d for d in subfolders if recursive and not d.startswith(".")),
                                       key=natural_key)
                for name in sorted(names, key=natural_key):
                    full = os.path.join(folder, name)
                    if os.path.isfile(full) and (links or not os.path.islink(full)):
                        add(full, argument)
        elif os.path.isfile(argument):
            if not add(argument):
                warn(f"skipped (not a picture or video this command knows): {argument}")
        elif any(c in argument for c in "*?["):
            matches = [m for m in sorted(glob.glob(argument), key=natural_key) if os.path.isfile(m)]
            if not sum(bool(add(m)) for m in matches):
                warn(f"no pictures or videos match: {argument}")
        else:
            warn(f"not found: {argument}")
    return found


def build_strip_parser():
    """The command line of strip-exif (also used to build the settings file)."""
    parser = argparse.ArgumentParser(prog=f"{PROG} strip-exif", description=STRIP_HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    add_answer_options(parser)
    parser.add_argument("paths", nargs="*", metavar="PATH", help="pictures, videos, folders or patterns")
    parser.add_argument("-r", "--recursive", action="store_true", help="also look in sub-folders")
    parser.add_argument("-o", "--output", metavar="FOLDER",
                        help="where to save the clean copies (default: next to each original); with a single "
                             "file, a file name with the same ending also works")
    parser.add_argument("--suffix", default=".clean", help="what is added to a copy's name (default: .clean)")
    parser.add_argument("--overwrite", action="store_true", dest="overwrite_originals",
                        help="replace the originals; asks once first, keeps no backup")
    parser.add_argument("--drop-icc", action="store_true", help="also remove the colour profile")
    add_ignore_option(parser)
    add_config_options(parser)
    return parser


def strip_exif_main(argv=None):
    parser = build_strip_parser()
    args = parse_with_settings(parser, "strip-exif", argv)
    given = options_given(parser, sys.argv[1:] if argv is None else list(argv))
    overwrite = args.overwrite_originals
    if not args.paths:
        parser.error("say which pictures, videos or folders (for this folder, use a dot: strip-exif .)")
    if overwrite and args.output:
        if "output" in given:
            parser.error("-o saves copies, so it cannot be used with --overwrite")
        args.output = None
    if not overwrite and not args.output and not args.suffix:
        parser.error("an empty --suffix would replace the original: use --overwrite for that")
    if os.sep in args.suffix or "/" in args.suffix:
        parser.error("--suffix is part of a file name, so it cannot hold a folder")
    ignore = Ignorer.from_args(args)
    targets = _strip_targets(args.paths, ignore, args.recursive, not overwrite, args.suffix)
    ignore.report()
    if not targets:
        print("Nothing to do: no pictures or videos found.", file=sys.stderr)
        return 2

    single = None
    ext_of_first = os.path.splitext(targets[0])[1].lower()
    if args.output and len(targets) == 1 and args.output.lower().endswith(STRIP_IMAGE_EXTS + STRIP_VIDEO_EXTS):
        single = args.output
        if os.path.splitext(single)[1].lower() != ext_of_first:
            parser.error(f"-o {single}: the name must end in {ext_of_first} like the input")

    if overwrite:
        mode = answer_mode(args)
        if mode == "yes" and "yes" not in given:        # a settings file must not approve this
            mode = None
        count = f"{len(targets)} file{'s' if len(targets) != 1 else ''}"
        print(f"About to REPLACE {count} with copies without hidden details:", file=sys.stderr)
        for path in targets[:20]:
            print(f"  {path}", file=sys.stderr)
        if len(targets) > 20:
            print(f"  ... and {len(targets) - 20} more", file=sys.stderr)
        print("No backup is kept; dates, places and camera details are gone for good.", file=sys.stderr)
        answer = ask_yes_no(f"Overwrite all {count}?", False, mode)
        if answer is None:
            parser.error("replacing files asks first: run it in a terminal, or add -y to go ahead without asking")
        if not answer:
            print("Stopped: nothing was changed.", file=sys.stderr)
            return 1

    used, done, failed = set(), 0, 0
    for path in targets:
        stem, ext = os.path.splitext(os.path.basename(path))
        folder = args.output or os.path.dirname(path) or "."
        final = path if overwrite else single or os.path.join(folder, f"{stem}{args.suffix}{ext}")
        number = 2
        while not overwrite and os.path.normcase(os.path.abspath(final)) in used:
            final = os.path.join(folder, f"{stem}{args.suffix} ({number}){ext}")
            number += 1
        if not overwrite and same_file(final, path):
            print(f"{path}: the copy would replace the original; use --overwrite for that")
            failed += 1
            continue
        used.add(os.path.normcase(os.path.abspath(final)))
        try:
            real = os.path.realpath(final)
            os.makedirs(os.path.dirname(real), exist_ok=True)
            with tempfile.TemporaryDirectory(prefix=".strip-", dir=os.path.dirname(real)) as work:
                clean = os.path.join(work, "clean" + ext.lower())
                if ext.lower() in STRIP_VIDEO_EXTS:
                    strip_video(path, clean)
                else:
                    with open(path, "rb") as handle:
                        data = handle.read()
                    result = strip_picture(data, args.drop_icc)
                    if overwrite and result == data:
                        print(f"{path}: nothing hidden to remove")
                        continue
                    with open(clean, "wb") as handle:
                        handle.write(result)
                if overwrite:
                    with contextlib.suppress(OSError):
                        shutil.copymode(path, clean)
                os.replace(clean, real)
        except StripError as exc:
            print(f"{path}: {exc}. Nothing was changed")
            failed += 1
            continue
        except OSError as exc:
            print(f"{path}: {explain_os_error(exc)}. Nothing was changed")
            failed += 1
            continue
        done += 1
        print(f"{path}: cleaned" if overwrite else f"{path} -> {final}")
    print(f"\nDone: {done} cleaned" + (f", {failed} could not be done" if failed else "") + ".")
    return 1 if failed else 0


# ---------------------------------------------------------------------------

VALIDATE_HELP = r"""
Check EPUB and PDF files for problems (broken structure, damaged pages, bad packaging).

Usage:
    python booktools.py validate book.epub
    python booktools.py validate book.pdf other.epub
    python booktools.py validate                    (every .epub/.pdf in the current folder)
    python booktools.py validate "C:\my books"          (every .epub/.pdf in the folder)
    python booktools.py validate "C:\my books" -r        (also sub-folders)

Useful options:
    --json report.json    also save the full results to a JSON file
    --strict              treat warnings (and unchecked files) as failures
    --quick               PDF: skip the slow page-by-page checks
    --quiet               only print files that did not pass
    --verbose             also show EPUBCheck "usage" notes and error details
    -p, --password SECRET password for encrypted PDFs
    --timeout 300         seconds allowed per EPUB check
    --epubcheck-jar FILE  use a newer EPUBCheck .jar instead of the bundled one
    --version             show which tools were found (Java, EPUBCheck, pikepdf, pypdf), then exit

Install once:
    pip install epubcheck pikepdf pypdf
    (EPUBCheck also needs Java 8 or newer on your PATH.)

How it checks
    EPUB  EPUBCheck, the official validator. If Java or EPUBCheck cannot run, a
          simpler built-in check runs instead and the result is labelled
          "basic checks only" so you know it is less thorough.
    PDF   pikepdf (qpdf engine): strict structure check, cross-reference table,
          content streams of every page.  pypdf: reads every page and collects
          its warnings.  Plus header / end-of-file checks.

Result per file
    PASS       nothing wrong found
    FAIL       at least one error
    UNCHECKED  could not be examined (e.g. password-protected PDF, no library)

Exit code: 0 = no failures, 1 = at least one failure, 2 = no usable files given.
Nothing is changed in your files. Without Java/EPUBCheck, EPUBs get the built-in basic check
(needs nothing); PDFs need pikepdf and/or pypdf.
"""

VALIDATE_PASS, VALIDATE_FAIL, VALIDATE_UNCHECKED = "PASS", "FAIL", "UNCHECKED"
VALIDATE_MAX_LOCATIONS = 3
VALIDATE_MAX_LINES = 25
VALIDATE_TAIL_READ = 4096
VALIDATE_HEAD_READ = 1100


class ValidateReport:
    def __init__(self, path: Path | str, kind: str) -> None:
        self.path = Path(path)
        self.kind = kind  # "epub" or "pdf"
        self.errors: List[str] = []
        self.warnings: List[str] = []
        self.notes: List[str] = []  # always shown
        self.details: List[str] = []  # only with --verbose (also in JSON)
        self.unchecked: Optional[str] = None  # reason if the file could not be examined
        self.basic_only: bool = False  # EPUB: EPUBCheck could not run

    def status(self, strict: bool = False) -> str:
        if self.errors or (strict and self.warnings):
            return VALIDATE_FAIL
        if self.unchecked:
            return VALIDATE_FAIL if strict else VALIDATE_UNCHECKED
        return VALIDATE_PASS

    def as_dict(self, strict: bool = False) -> Dict[str, Any]:
        return {
            "file": str(self.path),
            "type": self.kind,
            "status": self.status(strict),
            "basic_checks_only": self.basic_only,
            "unchecked_reason": self.unchecked,
            "errors": self.errors,
            "warnings": self.warnings,
            "notes": self.notes,
            "details": self.details,
        }


def validate_short(text: Any, limit: int = 300) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def validate_sniff(path: Path | str) -> str:
    """Look at the first bytes to see what the file really is."""
    with open(path, "rb") as f:
        head = f.read(VALIDATE_HEAD_READ)
    if b"%PDF-" in head[:1024]:
        return "pdf"
    if head[:2] == b"PK":
        return "zip"
    return "unknown"


# --------------------------------------------------------------------------
# EPUB: EPUBCheck
# --------------------------------------------------------------------------

def validate_find_java() -> Optional[str]:
    candidates: List[str] = []
    java_home = os.environ.get("JAVA_HOME")
    if java_home:
        candidates.append(os.path.join(java_home, "bin", "java"))
    found = shutil.which("java")
    if found:
        candidates.append(found)
    for c in candidates:
        if os.path.isfile(c) or os.path.isfile(c + ".exe"):
            return c
    return None


def validate_find_epubcheck_jar(override: Optional[str] = None) -> Optional[str]:
    if override:
        return override if os.path.isfile(override) else None
    try:
        from epubcheck import const  # type: ignore[import-untyped]
        if os.path.isfile(const.EPUBCHECK):
            return const.EPUBCHECK
    except Exception:
        pass
    return None


def _validate_location_text(loc: Dict[str, Any]) -> str:
    path = loc.get("path") or ""
    line, col = loc.get("line", -1), loc.get("column", -1)
    text = path
    if isinstance(line, int) and line > 0:
        text += f":{line}"
        if isinstance(col, int) and col > 0:
            text += f":{col}"
    return text


def validate_run_epubcheck(path: Path, rep: ValidateReport, ctx: Dict[str, Any]) -> bool:
    """Run EPUBCheck. Returns True if it produced a trustworthy result."""
    java = ctx["java"]
    jar = ctx["jar"]
    if not java:
        rep.notes.append(
            "EPUBCheck needs Java (version 8 or newer), which was not found on PATH or JAVA_HOME."
        )
        return False
    if not jar:
        rep.notes.append(
            f"EPUBCheck was not found: run '{pip_command('epubcheck')}' (or pass --epubcheck-jar)."
        )
        return False

    cmd = [
        java,
        "-Duser.language=en",
        "-jar",
        jar,
        str(path.resolve()),
        "-q",
        "--profile",
        ctx["profile"],
        "--json",
        "-",
    ]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=ctx["timeout"])
    except subprocess.TimeoutExpired:
        rep.notes.append(
            f"EPUBCheck did not finish within {ctx['timeout']} s (use --timeout to allow more)."
        )
        return False
    except OSError as exc:
        rep.notes.append(f"EPUBCheck could not be started: {exc}")
        return False

    out = proc.stdout.decode("utf-8", "replace")
    err_lines = [
        line
        for line in proc.stderr.decode("utf-8", "replace").splitlines()
        if line.strip() and not line.startswith("Picked up")
    ]
    start = out.find("{")
    data: Optional[Dict[str, Any]] = None
    if start >= 0:
        try:
            data, _ = json.JSONDecoder().raw_decode(out[start:])
        except ValueError:
            data = None
    if data is None or proc.returncode not in (0, 1):
        reason_parts: List[str] = []
        if err_lines:
            reason_parts.append(validate_short(" | ".join(err_lines[:3])))
        reason_parts.append(f"exit code {proc.returncode}")
        if not data:
            reason_parts.append("no readable JSON result")
        rep.notes.append(f"EPUBCheck failed to run properly: {'; '.join(reason_parts)}")
        if err_lines and len(err_lines) > 3:
            rep.details.append(f"EPUBCheck stderr: {validate_short(' | '.join(err_lines[3:8]), 400)}")
        return False

    # Group identical messages so a book with 500 of the same problem stays readable.
    groups: OrderedDict[Tuple[str, str, str], Dict[str, Any]] = OrderedDict()
    for m in data.get("messages") or []:
        sev = (m.get("severity") or "").upper()
        key = (sev, m.get("ID") or "", m.get("message") or "")
        g = groups.setdefault(key, {"count": 0, "locs": []})
        g["count"] += 1
        g["locs"].extend(_validate_location_text(line) for line in (m.get("locations") or []))

    for (sev, mid, text), g in groups.items():
        locs = [line for line in dict.fromkeys(g["locs"]) if line]
        shown = "; ".join(locs[:VALIDATE_MAX_LOCATIONS])
        if len(locs) > VALIDATE_MAX_LOCATIONS:
            shown += f"; +{len(locs) - VALIDATE_MAX_LOCATIONS} more"
        line = f"[{mid}] {validate_short(text)}"
        if g["count"] > 1:
            line += f" (x{g['count']})"
        if shown:
            line += f"  @ {shown}"
        if sev in ("FATAL", "ERROR"):
            rep.errors.append(line)
        elif sev == "WARNING":
            rep.warnings.append(line)
        else:
            # USAGE, INFO, etc. — only shown with --verbose
            rep.details.append(f"{sev.lower() or 'info'} {line}")

    counts = data.get("checker") or {}
    if not rep.errors and (
        (counts.get("nFatal") or 0) + (counts.get("nError") or 0) > 0 or proc.returncode == 1
    ):
        rep.errors.append("EPUBCheck reported errors but gave no details.")

    pub = data.get("publication") or {}
    bits: List[str] = []
    if pub.get("ePubVersion"):
        bits.append(f"EPUB {pub['ePubVersion']}")
    if pub.get("title"):
        bits.append(f"title: {validate_short(pub['title'], 80)}")
    if counts.get("checkerVersion"):
        bits.append(f"EPUBCheck {counts['checkerVersion']}")
    if bits:
        rep.notes.append(", ".join(bits))
    return True


# --------------------------------------------------------------------------
# EPUB: built-in fallback checks (used only when EPUBCheck cannot run)
# --------------------------------------------------------------------------

def validate_basic_epub_checks(path: Path, rep: ValidateReport) -> None:
    try:
        zf = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as exc:
        rep.errors.append(f"Not a readable ZIP archive: {validate_short(exc)}")
        return

    with zf:
        try:
            bad = zf.testzip()
        except Exception as exc:
            bad = f"(archive unreadable: {validate_short(exc)})"
        if bad:
            rep.errors.append(f"Corrupt data inside the archive: {bad}")

        names = zf.namelist()
        if len(set(names)) != len(names):
            rep.errors.append("The archive contains duplicate file names.")
        for n in names:
            # Reject absolute paths, parent traversal, drive letters; a backslash is a separator on Windows.
            if unsafe_member_name(n) or "\\" in n:
                rep.errors.append(f"Unsafe file name in archive: {n}")
        awkward = plan_portable_names([n for n in names if not n.endswith("/") and not unsafe_member_name(n)
                                       and "\\" not in n])
        if awkward:
            shown = ", ".join(f"{old!r}" for old in list(awkward)[:4])
            rep.warnings.append(
                f"{len(awkward)} file name(s) cannot be stored on every system (Windows or a Mac may refuse or "
                f"merge them): {shown}{', ...' if len(awkward) > 4 else ''}. "
                f"'metadata --clean-names' renames them and fixes the links.")

        if "mimetype" not in names:
            rep.errors.append("Missing 'mimetype' file.")
        else:
            if names[0] != "mimetype":
                rep.errors.append("'mimetype' must be the first file in the archive.")
            if zf.getinfo("mimetype").compress_type != zipfile.ZIP_STORED:
                rep.errors.append("'mimetype' must be stored without compression.")
            if zf.read("mimetype") != b"application/epub+zip":
                rep.errors.append("'mimetype' must contain exactly 'application/epub+zip'.")

        def parse(name: str) -> Any:
            try:
                return parse_untrusted_xml(zf.read(name))     # refuses entity tricks: the book is untrusted
            except ET.ParseError as exc:
                rep.errors.append(f"{name} is not well-formed XML: {validate_short(exc, 150)}")
            except Exception as exc:
                rep.errors.append(f"{name} could not be read: {validate_short(exc, 150)}")
            return None

        if "META-INF/container.xml" not in names:
            rep.errors.append("Missing META-INF/container.xml.")
            return
        container = parse("META-INF/container.xml")
        if container is None:
            return
        rootfile = container.find(
            ".//{urn:oasis:names:tc:opendocument:xmlns:container}rootfile"
        )
        opf_path = rootfile.get("full-path") if rootfile is not None else None
        if not opf_path:
            rep.errors.append("container.xml does not point to a package (OPF) file.")
            return
        if opf_path not in names:
            rep.errors.append(f"Package file named in container.xml is missing: {opf_path}")
            return
        opf = parse(opf_path)
        if opf is None:
            return

        ns = {
            "o": "http://www.idpf.org/2007/opf",
            "dc": "http://purl.org/dc/elements/1.1/",
        }
        base = posixpath.dirname(opf_path)
        version = opf.get("version") or ""

        for tag in ("title", "language", "identifier"):
            el = opf.find(f".//dc:{tag}", ns)
            if el is None or not (el.text or "").strip():
                rep.errors.append(f"Metadata is missing a value for dc:{tag}.")
        if version.startswith("3") and opf.find(
            ".//o:meta[@property='dcterms:modified']", ns
        ) is None:
            rep.errors.append("EPUB 3 metadata is missing dcterms:modified.")

        manifest: Dict[str, Tuple[Optional[str], str, Any]] = {}
        seen_ids: Set[str] = set()
        for item in opf.findall(".//o:manifest/o:item", ns):
            item_id, href = item.get("id"), item.get("href")
            if not item_id or not href:
                rep.errors.append("A manifest item has no id or href.")
                continue
            if item_id in seen_ids:
                rep.errors.append(f"Duplicate manifest id: {item_id}")
            seen_ids.add(item_id)
            if href.startswith(("http://", "https://")):
                manifest[item_id] = (None, item.get("media-type", ""), item)
                continue
            full = posixpath.normpath(posixpath.join(base, unquote(href.split("#")[0])))
            manifest[item_id] = (full, item.get("media-type", ""), item)
            if full not in names:
                rep.errors.append(f"Manifest file not found in archive: {full}")

        spine = opf.findall(".//o:spine/o:itemref", ns)
        if not spine:
            rep.errors.append("The spine is empty (the book has no reading order).")
        for ref in spine:
            if ref.get("idref") not in manifest:
                rep.errors.append(f"Spine refers to an unknown item id: {ref.get('idref')}")

        has_nav = any(
            "nav" in (m[2].get("properties") or "").split() for m in manifest.values()
        )
        has_ncx = any(m[1] == "application/x-dtbncx+xml" for m in manifest.values())
        if version.startswith("3") and not has_nav:
            rep.errors.append(
                'EPUB 3 needs a navigation document (manifest item with properties="nav").'
            )
        elif not version.startswith("3") and not has_ncx:
            rep.errors.append("EPUB 2 needs an NCX table of contents.")

        for full, media, _ in manifest.values():
            if full in names and media in (
                "application/xhtml+xml",
                "application/x-dtbncx+xml",
                "image/svg+xml",
            ):
                parse(full)

        listed = {m[0] for m in manifest.values() if m[0]}
        for n in names:
            if (
                n in (opf_path, "mimetype")
                or n.endswith("/")
                or n.startswith("META-INF/")
                or n in listed
            ):
                continue
            rep.warnings.append(f"File is in the archive but not listed in the manifest: {n}")


def validate_epub_file(path: Path, ctx: Dict[str, Any]) -> ValidateReport:
    rep = ValidateReport(path, "epub")
    kind = validate_sniff(path)
    if kind == "pdf":
        rep.errors.append("The extension says EPUB but the content is a PDF.")
        return rep
    if validate_run_epubcheck(path, rep, ctx):
        return rep
    rep.basic_only = True
    rep.notes.append(
        "Basic built-in checks were used instead; they are less thorough than EPUBCheck."
    )
    validate_basic_epub_checks(path, rep)
    return rep


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------

def _validate_page_list(numbers: Sequence[int], limit: int = 15) -> str:
    numbers = sorted(numbers)
    text = ", ".join(map(str, numbers[:limit]))
    return text + (f", … (+{len(numbers) - limit} more)" if len(numbers) > limit else "")


def validate_pdf_file(path: Path, ctx: Dict[str, Any]) -> ValidateReport:
    rep = ValidateReport(path, "pdf")
    password: str = ctx["password"]

    try:
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            head = f.read(1024)
            f.seek(max(0, size - VALIDATE_TAIL_READ))
            tail = f.read()
    except OSError as exc:
        rep.errors.append(f"Cannot read file: {exc}")
        return rep
    if size == 0:
        rep.errors.append("File is empty.")
        return rep
    kind = validate_sniff(path)
    if kind == "zip":
        rep.errors.append(
            "The extension says PDF but the content is a ZIP-type file (EPUB or similar)."
        )
        return rep
    if b"%PDF-" not in head:
        rep.errors.append("Missing '%PDF-' header: this is not a PDF.")
        return rep
    if b"%%EOF" not in tail:
        rep.errors.append("Missing '%%EOF' end marker: the file is probably truncated.")

    try:
        import pikepdf
    except ImportError:
        pikepdf = None  # type: ignore[assignment]
    try:
        import pypdf
    except ImportError:
        pypdf = None  # type: ignore[assignment]

    if not pikepdf and not pypdf:
        rep.unchecked = (
            f"Neither pikepdf nor pypdf is installed ('{pip_command('pikepdf', 'pypdf')}')."
        )
        return rep
    if not pikepdf:
        rep.notes.append(
            "pikepdf is not installed, so the strict structure check was skipped."
        )
    if not pypdf:
        rep.notes.append(
            "pypdf is not installed, so the page-reading check was skipped."
        )

    page_count: Optional[int] = None

    # ---- pikepdf / qpdf: strict structure ----
    if pikepdf:
        pdf = None
        try:
            try:
                pdf = pikepdf.open(path, password=password, attempt_recovery=False)
            except pikepdf.PasswordError:
                rep.unchecked = (
                    "The PDF is password-protected; run again with --password."
                )
                return rep
            except pikepdf.PdfError as exc:
                rep.errors.append(
                    f"Damaged structure (cross-reference table or objects): {validate_short(exc, 200)}"
                )
                try:
                    pdf = pikepdf.open(path, password=password, attempt_recovery=True)
                    rep.notes.append(
                        "The file opens only after automatic repair; many viewers do this silently."
                    )
                except pikepdf.PasswordError:
                    rep.unchecked = (
                        "The PDF is password-protected; run again with --password."
                    )
                    return rep
                except pikepdf.PdfError as exc2:
                    rep.errors.append(f"Cannot be repaired: {validate_short(exc2, 200)}")
                    pdf = None
            except Exception as exc:
                rep.errors.append(f"Could not be opened: {validate_short(exc, 200)}")

            if pdf is not None:
                page_count = len(pdf.pages)
                rep.notes.append(
                    f"PDF {pdf.pdf_version}, {page_count} page(s)"
                    + (", encrypted" if pdf.is_encrypted else "")
                )
                if page_count == 0:
                    rep.errors.append("The PDF has no pages.")
                try:                                # attached files carry names that a viewer may save under
                    attached = list(pdf.attachments.keys())
                except Exception:
                    attached = []
                if attached:
                    rep.notes.append(f"{len(attached)} attached file(s) inside the PDF")
                    escaping = [n for n in attached if unsafe_member_name(n)]
                    awkward = [n for n in attached if n not in escaping and plan_portable_names([n])]
                    if escaping:
                        rep.errors.append(
                            f"{len(escaping)} attached file(s) have a name that climbs out of the folder it is saved "
                            f"into: {', '.join(repr(n) for n in escaping[:4])}")
                    if awkward:
                        rep.warnings.append(
                            f"{len(awkward)} attached file(s) have a name that cannot be stored on every system: "
                            f"{', '.join(repr(n) for n in awkward[:4])}")

                problems: List[Any] = []
                try:
                    if hasattr(pdf, "check"):
                        problems = list(pdf.check())
                    else:
                        problems = list(pdf.check_pdf_syntax())
                        if getattr(pdf, "is_linearized", False):
                            problems += list(pdf.check_linearization())
                except Exception as exc:
                    rep.errors.append(
                        f"Structure check could not complete: {validate_short(exc, 200)}"
                    )
                for line in dict.fromkeys(validate_short(p, 300) for p in problems if str(p).strip()):
                    (
                        rep.warnings if line.upper().startswith("WARNING") else rep.errors
                    ).append(f"[qpdf] {line}")

                if not ctx["quick"]:
                    bad_pages: List[int] = []
                    for i, page in enumerate(pdf.pages, start=1):
                        try:
                            pikepdf.parse_content_stream(page)
                        except Exception:
                            bad_pages.append(i)
                    if bad_pages:
                        rep.errors.append(
                            f"Page content is damaged on {len(bad_pages)} page(s): "
                            f"{_validate_page_list(bad_pages)}"
                        )
        finally:
            if pdf is not None:
                pdf.close()

    # ---- pypdf: read every page ----
    if pypdf:
        log_stream = io.StringIO()
        handler = logging.StreamHandler(log_stream)
        plog = logging.getLogger("pypdf")
        old_propagate = plog.propagate
        plog.addHandler(handler)
        plog.propagate = False
        try:
            reader = pypdf.PdfReader(str(path), strict=False)
            if reader.is_encrypted:
                if not reader.decrypt(password or ""):
                    # Prefer an existing unchecked reason; only set if nothing else failed hard.
                    if rep.unchecked is None and not rep.errors:
                        rep.unchecked = (
                            "The PDF is password-protected; run again with --password."
                        )
                    return rep
            total = len(reader.pages)
            if page_count is not None and page_count != total:
                rep.warnings.append(
                    f"Page count differs between readers (qpdf: {page_count}, pypdf: {total})."
                )
            if not ctx["quick"]:
                unreadable: List[int] = []
                no_text = 0
                for i, page in enumerate(reader.pages, start=1):
                    try:
                        if not (page.extract_text() or "").strip():
                            no_text += 1
                    except Exception:
                        unreadable.append(i)
                if unreadable:
                    rep.errors.append(
                        f"{len(unreadable)} page(s) could not be read: {_validate_page_list(unreadable)}"
                    )
                if total and no_text == total:
                    rep.warnings.append(
                        "No extractable text on any page (scanned images, or missing text layer)."
                    )
                elif no_text:
                    rep.notes.append(
                        f"{no_text} of {total} page(s) have no extractable text (probably images)."
                    )
        except Exception as exc:
            name = type(exc).__name__
            if name == "DependencyError":
                rep.notes.append(
                    "pypdf needs the 'cryptography' package for this encryption "
                    f"('{pip_command('cryptography')}')."
                )
            elif not rep.errors:
                rep.errors.append(f"[pypdf] Cannot read PDF: {validate_short(exc, 200)}")
            else:
                rep.details.append(f"pypdf also failed: {validate_short(exc, 200)}")
        finally:
            plog.removeHandler(handler)
            plog.propagate = old_propagate
        lines = list(
            dict.fromkeys(line.strip() for line in log_stream.getvalue().splitlines() if line.strip())
        )
        for line in lines[:10]:
            rep.warnings.append(f"[pypdf] {validate_short(line, 250)}")
        if len(lines) > 10:
            rep.warnings.append(f"[pypdf] … and {len(lines) - 10} more warnings")

    return rep


def validate_collect(paths: Sequence[str], recursive: bool, ignore: Optional[Ignorer] = None) -> List[Path]:
    files: List[Path] = []
    seen: Set[Path] = set()

    def add(p: Path) -> None:
        try:
            key = p.resolve()
        except OSError:
            key = p
        if key not in seen:
            seen.add(key)
            files.append(p)

    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            it = p.rglob("*") if recursive else p.glob("*")
            try:
                found = sorted(
                    f
                    for f in it
                    if f.is_file()
                    and not f.name.startswith(".")
                    and f.suffix.lower() in (".epub", ".pdf")
                    and not (ignore and ignore.matches(f, p))
                )
            except OSError as exc:
                print(f"Could not read folder {p}: {exc}", file=sys.stderr)
                continue
            for f in found:
                add(f)
        elif p.is_file():
            if not (ignore and ignore.matches(p)):
                add(p)
        else:
            print(f"Not found: {p}", file=sys.stderr)
    return files


def validate_print_report(rep: ValidateReport, args: argparse.Namespace) -> None:
    status = rep.status(args.strict)
    if args.quiet and status == VALIDATE_PASS:
        return
    label = status + (
        " - basic checks only" if rep.basic_only and status == VALIDATE_PASS else ""
    )
    print(f"\n[{label}] {rep.path}")
    if rep.unchecked:
        print(f"   UNCHECKED {rep.unchecked}")
    for kind, items in (("ERROR  ", rep.errors), ("WARNING", rep.warnings)):
        for line in items[:VALIDATE_MAX_LINES]:
            print(f"   {kind} {line}")
        if len(items) > VALIDATE_MAX_LINES:
            print(
                f"   {kind} … and {len(items) - VALIDATE_MAX_LINES} more "
                f"(use --json for the full list)"
            )
    for line in rep.notes:
        print(f"   info    {line}")
    if args.verbose:
        for line in rep.details:
            print(f"   detail  {line}")


def validate_print_version() -> None:
    print(f"{PROG} validate")
    java = validate_find_java()
    jar = validate_find_epubcheck_jar()
    print(f"  Java:       {java or 'not found'}")
    missing = f"not found ({pip_command('epubcheck')})"
    print(f"  EPUBCheck:  {jar or missing}")
    try:
        import pikepdf
        print(f"  pikepdf:    {getattr(pikepdf, '__version__', 'installed')}")
    except ImportError:
        print("  pikepdf:    not installed")
    try:
        import pypdf
        print(f"  pypdf:      {getattr(pypdf, '__version__', 'installed')}")
    except ImportError:
        print("  pypdf:      not installed")


def build_validate_parser():
    """The command line of validate (also used to build the settings file)."""
    ap = argparse.ArgumentParser(prog=f"{PROG} validate", description=VALIDATE_HELP,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    add_answer_options(ap, asks=False)
    ap.add_argument("paths", nargs="*", help="files or folders to check (default: the current folder)")
    ap.add_argument("-r", "--recursive", action="store_true", help="include sub-folders")
    ap.add_argument("-o", "--output", metavar="FILE", help="also save the report (what is printed) in this text file")
    ap.add_argument("--json", metavar="FILE", help="also write full results to a JSON file")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="warnings and unchecked files count as failures",
    )
    ap.add_argument(
        "--quick", action="store_true", help="PDF: skip slow page-by-page checks"
    )
    ap.add_argument(
        "--quiet", action="store_true", help="only print files that did not pass"
    )
    ap.add_argument("--verbose", action="store_true", help="show extra details")
    ap.add_argument("-p", "--password", default="", help="password for encrypted PDFs")
    ap.add_argument(
        "--timeout",
        type=int,
        default=300,
        help="seconds allowed per EPUB check (default 300)",
    )
    ap.add_argument(
        "--profile",
        default="default",
        choices=["default", "dict", "edupub", "idx", "preview"],
        help="EPUBCheck profile",
    )
    ap.add_argument(
        "--epubcheck-jar",
        metavar="FILE",
        help="use this EPUBCheck .jar instead of the bundled one",
    )
    ap.add_argument(
        "--version", action="store_true", help="print version and tool status, then exit"
    )
    add_ignore_option(ap)
    add_config_options(ap)
    return ap


def validate_main(argv=None) -> int:
    ap = build_validate_parser()
    args = parse_with_settings(ap, "validate", argv)
    with save_report(args.output):
        return validate_run(args, ap)


def validate_run(args, ap) -> int:

    if args.version:
        validate_print_version()
        return 0

    ignore = Ignorer.from_args(args)
    files = validate_collect(args.paths or ["."], args.recursive, ignore)
    ignore.report()
    if not files:
        print("No .epub or .pdf files found.")
        return 2

    ctx: Dict[str, Any] = {
        "java": validate_find_java(),
        "jar": validate_find_epubcheck_jar(args.epubcheck_jar),
        "timeout": args.timeout,
        "profile": args.profile,
        "password": args.password,
        "quick": args.quick,
    }

    reports: List[ValidateReport] = []
    skipped = 0
    total = len(files)
    try:
        for idx, f in enumerate(files, start=1):
            ext = f.suffix.lower()
            if ext not in (".epub", ".pdf"):
                print(f"\n[SKIP] {f} (not .epub or .pdf)")
                skipped += 1
                continue
            if not args.quiet and total > 1:
                # Simple progress so long batches do not look hung.
                print(f"Checking {idx}/{total} …", end="\r", flush=True)
            try:
                rep = (
                    validate_epub_file(f, ctx) if ext == ".epub" else validate_pdf_file(f, ctx)
                )
            except KeyboardInterrupt:
                raise
            except Exception as exc:  # one bad file must never stop the batch
                rep = ValidateReport(f, ext[1:])
                rep.errors.append(
                    f"Internal error while checking this file: "
                    f"{type(exc).__name__}: {validate_short(exc, 200)}"
                )
            reports.append(rep)
            if not args.quiet and total > 1:
                # Clear the progress line before the report.
                print(" " * 40, end="\r")
            validate_print_report(rep, args)
            sys.stdout.flush()
    except KeyboardInterrupt:
        print("\nInterrupted; summary of what was checked so far:")

    counts = {VALIDATE_PASS: 0, VALIDATE_FAIL: 0, VALIDATE_UNCHECKED: 0}
    for r in reports:
        counts[r.status(args.strict)] += 1
    basic = sum(1 for r in reports if r.basic_only)
    print(
        f"\nChecked {len(reports)} file(s): {counts[VALIDATE_PASS]} passed, "
        f"{counts[VALIDATE_FAIL]} failed, {counts[VALIDATE_UNCHECKED]} unchecked."
    )
    if basic:
        print(
            f"Note: {basic} EPUB(s) got basic checks only because EPUBCheck could not run."
        )
    if skipped:
        print(f"Skipped {skipped} non-.epub/.pdf file(s).")

    if args.json:
        try:
            with open(args.json, "w", encoding="utf-8") as fh:
                json.dump(
                    [r.as_dict(args.strict) for r in reports],
                    fh,
                    indent=2,
                    ensure_ascii=False,
                )
            print(f"Full results saved to {args.json}")
        except OSError as exc:
            print(f"Could not write {args.json}: {exc}", file=sys.stderr)

    return 1 if counts[VALIDATE_FAIL] else 0


# ---------------------------------------------------------------------------
# metadata: see and change the details of EPUBs and PDFs
# ---------------------------------------------------------------------------


# ===========================================================================
# Advanced EPUB metadata (from epub_meta.py) — EPUB 2/3 aware show/set/toc/web
# Requires optional dependency: lxml  (pip install lxml)
# ===========================================================================

try:
    from lxml import etree as _lxml_etree
    etree = _lxml_etree
except ImportError:  # pragma: no cover
    etree = None

def _require_lxml():
    if etree is None:
        sys.exit(f"error: advanced EPUB metadata needs lxml. Install it with:  {pip_command('lxml')}")

EM_NS = {
    "c": "urn:oasis:names:tc:opendocument:xmlns:container",
    "opf": "http://www.idpf.org/2007/opf",
    "dc": "http://purl.org/dc/elements/1.1/",
}
EM_OPF = "{%s}" % EM_NS["opf"]
EM_DC = "{%s}" % EM_NS["dc"]

EM_IMAGE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".webp": "image/webp",
}


# EPUB 3 "property" metadata: dest -> (property, prefix to declare, multi-valued, allowed values)
EM_SCHEMA = "http://schema.org/"
EM_PREFIX_URIS = {
    "schema": EM_SCHEMA,
    "a11y": "http://www.idpf.org/epub/vocab/package/a11y/#",
    "rendition": "http://www.idpf.org/vocab/rendition/#",
}
EM_PROPERTY_FIELDS = {
    "conforms_to": ("dcterms:conformsTo", None, True, None,
                    'e.g. "EPUB Accessibility 1.1 - WCAG 2.1 Level AA"'),
    "access_mode": ("schema:accessMode", "schema", True, None,
                    "textual, visual, auditory, tactile ..."),
    "access_mode_sufficient": ("schema:accessModeSufficient", "schema", True, None,
                               'e.g. "textual" or "textual,visual"'),
    "a11y_feature": ("schema:accessibilityFeature", "schema", True, None,
                     "e.g. alternativeText, tableOfContents, readingOrder"),
    "a11y_hazard": ("schema:accessibilityHazard", "schema", True, None,
                    "e.g. none, noFlashingHazard, unknown"),
    "a11y_summary": ("schema:accessibilitySummary", "schema", False, None,
                     "free-text accessibility summary"),
    "certified_by": ("a11y:certifiedBy", "a11y", True, None, "who certified the book"),
    "layout": ("rendition:layout", "rendition", False,
               ("reflowable", "pre-paginated"), "reflowable | pre-paginated"),
    "orientation": ("rendition:orientation", "rendition", False,
                    ("auto", "landscape", "portrait"), "auto | landscape | portrait"),
    "spread": ("rendition:spread", "rendition", False,
               ("none", "landscape", "portrait", "both", "auto"),
               "none | landscape | portrait | both | auto"),
}
# refinements of the first a11y:certifiedBy
EM_CERTIFIER_FIELDS = {
    "certifier_credential": ("a11y:certifierCredential", "credential of the certifier"),
    "certifier_report": ("a11y:certifierReport", "URL of the certification report"),
}
EM_EXTRA_DC = ("type", "source", "relation", "coverage", "format")
EM_XHTML_NS = "http://www.w3.org/1999/xhtml"
EM_OPS_NS = "http://www.idpf.org/2007/ops"
EM_NCX_NS = "http://www.daisy.org/z3986/2005/ncx/"
EM_USER_META_PREFIX = "calibre:user_metadata:"


def _q(ns, tag):
    return "{%s}%s" % (ns, tag)


def _clean(text):
    return " ".join((text or "").split())


EM_MODIFIED_RE = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


class EpubMetaError(Exception):
    """Problem reading or writing EPUB metadata (advanced engine)."""


def _same_ext(a, b):
    def norm(e):
        return ".jpg" if e.lower() == ".jpeg" else e.lower()
    return norm(a) == norm(b)


def _fmt_number(value):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    return str(int(f)) if f == int(f) else str(f)


class EpubMeta:
    def __init__(self, path):
        _require_lxml()
        self.path = path
        self.replacements = {}   # zip name -> bytes (new or replaced files)
        self.removed = set()     # zip names to drop
        self._modified = None    # explicit dcterms:modified chosen by the user
        self._keep_modified = False
        self._docs = {}          # zip name -> parsed nav/NCX tree
        self._dirty = set()      # parsed docs that must be written back
        try:
            self._load()
        except EpubMetaError:
            raise
        except (KeyError, ValueError, etree.LxmlError, *ZIP_READ_ERRORS) as exc:
            raise EpubMetaError(f"not a readable EPUB ({exc})")

    # ------------------------------------------------------------------ load
    def _load(self):
        try:
            zf = zipfile.ZipFile(self.path)
        except zipfile.BadZipFile as exc:
            raise EpubMetaError("Not a valid EPUB/zip file: %s" % exc)
        except OSError as exc:
            raise EpubMetaError("Cannot open %s: %s" % (self.path, exc.strerror or exc))
        with zf:
            try:
                container = etree.fromstring(zf.read("META-INF/container.xml"))
            except KeyError:
                raise EpubMetaError("META-INF/container.xml not found")
            rootfile = container.find(".//c:rootfile", EM_NS)
            if rootfile is None:
                raise EpubMetaError("No rootfile listed in container.xml")
            self.opf_path = rootfile.get("full-path")
            try:
                opf_bytes = zf.read(self.opf_path)
            except KeyError:
                raise EpubMetaError("EM_OPF file %r missing from archive" % self.opf_path)
        self.opf_dir = posixpath.dirname(self.opf_path)
        parser = etree.XMLParser(remove_blank_text=False, resolve_entities=False)
        self.root = etree.fromstring(opf_bytes, parser)
        self.metadata = self.root.find("{*}metadata")
        self.manifest = self.root.find("{*}manifest")
        if self.metadata is None or self.manifest is None:
            raise EpubMetaError("EM_OPF is missing <metadata> or <manifest>")
        self.version, self.version_source = self._detect_version()

    # ----------------------------------------------------------- inspection
    def _manifest_items(self):
        return self.manifest.findall("{*}item")

    def _metas(self):
        return self.metadata.findall("{*}meta")

    def _has_refines(self):
        return any(m.get("refines") for m in self._metas())

    def _has_opf_attrs(self):
        for el in self.metadata.iter(etree.Element):
            for key in el.attrib:
                if key.startswith(EM_OPF):
                    return True
        return False

    def _detect_version(self):
        declared = (self.root.get("version") or "").strip()
        if declared[:1] in ("2", "3"):
            return declared[:1], "declared"
        # No usable declaration: sniff from what is in the file.
        v3_signals = (
            any("nav" in (i.get("properties") or "").split() for i in self._manifest_items())
            or any(m.get("property") for m in self._metas())
            or self._has_refines()
        )
        return ("3" if v3_signals else "2"), "sniffed"

    def uses_refines(self):
        """True -> write EPUB3-style refinements; False -> opf: attributes."""
        has_refines, has_attrs = self._has_refines(), self._has_opf_attrs()
        if has_refines and not has_attrs:
            return True
        if has_attrs and not has_refines:
            return False
        return self.version == "3"

    def features(self):
        items = self._manifest_items()
        found = []
        if any(i.get("media-type") == "application/x-dtbncx+xml" for i in items):
            found.append("NCX table of contents (EPUB 2 style)")
        if any("nav" in (i.get("properties") or "").split() for i in items):
            found.append("nav document (EPUB 3)")
        if self._has_refines():
            found.append("meta refines (EPUB 3 style)")
        if self._has_opf_attrs():
            found.append("opf: attributes on metadata (EPUB 2 style)")
        if any(i.get("properties") and "cover-image" in i.get("properties").split() for i in items):
            found.append("cover-image property (EPUB 3)")
        if any(m.get("name") == "cover" for m in self._metas()):
            found.append('<meta name="cover"> (EPUB 2 style)')
        if any((m.get("name") or "").startswith("calibre:") for m in self._metas()):
            found.append("calibre meta tags")
        if any(m.get("property") == "belongs-to-collection" for m in self._metas()):
            found.append("belongs-to-collection (EPUB 3 series)")
        return found

    # --------------------------------------------------------------- helpers
    def _all_ids(self):
        return set(self.root.xpath("//@id"))

    def _new_id(self, base):
        ids = self._all_ids()
        if base not in ids:
            return base
        n = 2
        while "%s-%d" % (base, n) in ids:
            n += 1
        return "%s-%d" % (base, n)

    def _ensure_id(self, el, base):
        if not el.get("id"):
            el.set("id", self._new_id(base))
        return el.get("id")

    def _refines_of(self, el):
        i = el.get("id")
        if not i:
            return []
        return [m for m in self._metas() if m.get("refines") == "#" + i]

    def _refine_value(self, el, prop):
        for m in self._refines_of(el):
            if m.get("property") == prop:
                return (m.text or "").strip() or None
        return None

    def _append(self, el):
        """Append to <metadata> keeping the existing indentation style."""
        if el.getparent() is self.metadata:
            self.metadata.remove(el)
        children = list(self.metadata)
        if children:
            last = children[-1]
            el.tail = last.tail
            last.tail = self.metadata.text if self.metadata.text and not self.metadata.text.strip() else "\n    "
        else:
            el.tail = "\n  "
        self.metadata.append(el)
        return el

    def _drop(self, el):
        for m in self._refines_of(el):
            self.metadata.remove(m)
        self.metadata.remove(el)

    def _new_dc(self, name, text):
        el = etree.Element(EM_DC + name)
        el.text = text
        return self._append(el)

    def _make_meta(self):
        """Create <meta> in the EM_OPF default namespace (never as <opf:meta>)."""
        return etree.SubElement(self.metadata, EM_OPF + "meta", nsmap={None: EM_NS["opf"]})

    def _add_meta_property(self, prop, text, refines=None, scheme=None):
        el = self._make_meta()
        el.set("property", prop)
        if refines:
            el.set("refines", "#" + refines)
        if scheme:
            el.set("scheme", scheme)
        el.text = text
        return self._append(el)

    def _add_meta_named(self, name, content):
        el = self._make_meta()
        el.set("name", name)
        el.set("content", content)
        return self._append(el)

    def _named_meta(self, name):
        for m in self._metas():
            if m.get("name") == name:
                return m
        return None

    def _property_metas(self, prop, refined=False):
        return [
            m for m in self._metas()
            if m.get("property") == prop and (bool(m.get("refines")) == refined)
        ]

    # ------------------------------------------------------------------ read
    def _people(self, tag):
        people = []
        for el in self.metadata.findall(EM_DC + tag):
            people.append({
                "name": (el.text or "").strip(),
                "file_as": el.get(EM_OPF + "file-as") or self._refine_value(el, "file-as"),
                "role": el.get(EM_OPF + "role") or self._refine_value(el, "role"),
            })
        return people

    def _texts(self, tag):
        return [(e.text or "").strip() for e in self.metadata.findall(EM_DC + tag)]

    def _first(self, tag):
        vals = self._texts(tag)
        return vals[0] if vals else None

    def get_identifiers(self):
        uid = self.root.get("unique-identifier")
        out = []
        for el in self.metadata.findall(EM_DC + "identifier"):
            value = (el.text or "").strip()
            scheme = el.get(EM_OPF + "scheme") or self._refine_value(el, "identifier-type")
            if not scheme and value.lower().startswith("urn:") and value.count(":") >= 2:
                scheme = value.split(":")[1]
            out.append({
                "value": value,
                "scheme": scheme,
                "unique": bool(uid and el.get("id") == uid),
            })
        return out

    def get_series(self):
        # EPUB 3 style
        for m in self._property_metas("belongs-to-collection"):
            ctype = self._refine_value(m, "collection-type")
            if ctype in (None, "series"):
                return {
                    "name": (m.text or "").strip(),
                    "index": self._refine_value(m, "group-position"),
                    "source": "belongs-to-collection",
                }
        # Calibre style (valid in both versions)
        s = self._named_meta("calibre:series")
        if s is not None:
            idx = self._named_meta("calibre:series_index")
            return {
                "name": s.get("content"),
                "index": idx.get("content") if idx is not None else None,
                "source": "calibre",
            }
        return None

    def get_cover_item(self):
        for item in self._manifest_items():
            if "cover-image" in (item.get("properties") or "").split():
                return item
        m = self._named_meta("cover")
        if m is not None:
            cid = m.get("content")
            for item in self._manifest_items():
                if item.get("id") == cid:
                    return item
        return None

    def get_cover_zip_path(self, item=None):
        item = item if item is not None else self.get_cover_item()
        if item is None:
            return None
        return posixpath.normpath(posixpath.join(self.opf_dir, unquote(item.get("href"))))

    # ---- title helpers
    def _is_subtitle(self, el):
        return self._refine_value(el, "title-type") == "subtitle" or el.get("id") == "subtitle"

    def _main_titles(self):
        return [e for e in self.metadata.findall(EM_DC + "title") if not self._is_subtitle(e)]

    def _subtitle_el(self):
        for e in self.metadata.findall(EM_DC + "title"):
            if self._is_subtitle(e):
                return e
        return None

    def get_title_sort(self):
        mains = self._main_titles()
        if mains:
            v = mains[0].get(EM_OPF + "file-as") or self._refine_value(mains[0], "file-as")
            if v:
                return v
        m = self._named_meta("calibre:title_sort")
        return m.get("content") if m is not None else None

    def get_dates(self):
        return [{"value": (e.text or "").strip(), "event": e.get(EM_OPF + "event")}
                for e in self.metadata.findall(EM_DC + "date")]

    def get_direction(self):
        spine = self.root.find("{*}spine")
        return spine.get("page-progression-direction") if spine is not None else None

    def get_properties(self):
        out = {}
        for dest, (prop, _prefix, multi, _choices, _help) in EM_PROPERTY_FIELDS.items():
            vals = [(m.text or "").strip() for m in self._property_metas(prop)]
            if vals:
                out[dest] = vals if multi else vals[0]
        cert = next(iter(self._property_metas("a11y:certifiedBy")), None)
        if cert is not None:
            for dest, (prop, _h) in EM_CERTIFIER_FIELDS.items():
                v = self._refine_value(cert, prop)
                if v:
                    out[dest] = v
        return out

    def get_rating(self):
        m = self._named_meta("calibre:rating")
        if m is None:
            return None
        try:
            return float(m.get("content")) / 2.0
        except (TypeError, ValueError):
            return None

    def info(self):
        cover = self.get_cover_item()
        handled_names = {"cover", "calibre:series", "calibre:series_index",
                         "calibre:title_sort", "calibre:rating", "calibre:timestamp"}
        handled_props = {"dcterms:modified", "belongs-to-collection"}
        handled_props |= {v[0] for v in EM_PROPERTY_FIELDS.values()}
        other = []
        for m in self._metas():
            if m.get("refines"):
                continue
            if m.get("property") and m.get("property") not in handled_props:
                other.append({"name": m.get("property"), "value": (m.text or "").strip()})
            elif m.get("name") and m.get("name") not in handled_names \
                    and not m.get("name").startswith(EM_USER_META_PREFIX):
                other.append({"name": m.get("name"), "value": m.get("content")})
        modified = self._property_metas("dcterms:modified")
        sub = self._subtitle_el()
        ts = self._named_meta("calibre:timestamp")
        dates = self.get_dates()
        return {
            "file": os.path.basename(self.path),
            "opf": self.opf_path,
            "declared_version": self.root.get("version"),
            "version": self.version,
            "version_source": self.version_source,
            "metadata_style": "EPUB 3 refinements" if self.uses_refines() else "opf: attributes",
            "features": self.features(),
            "titles": [(e.text or "").strip() for e in self._main_titles()],
            "subtitle": (sub.text or "").strip() if sub is not None else None,
            "title_sort": self.get_title_sort(),
            "authors": self._people("creator"),
            "contributors": self._people("contributor"),
            "publisher": self._first("publisher"),
            "language": self._texts("language"),
            "date": dates[0]["value"] if dates else None,
            "dates": dates,
            "modified": (modified[0].text or "").strip() if modified else None,
            "description": self._first("description"),
            "subjects": self._texts("subject"),
            "types": self._texts("type"),
            "sources": self._texts("source"),
            "relations": self._texts("relation"),
            "coverage": self._texts("coverage"),
            "formats": self._texts("format"),
            "rights": self._first("rights"),
            "identifiers": self.get_identifiers(),
            "series": self.get_series(),
            "direction": self.get_direction(),
            "properties": self.get_properties(),
            "rating": self.get_rating(),
            "timestamp": ts.get("content") if ts is not None else None,
            "user_metadata": self.get_user_metadata(),
            "cover": self.get_cover_zip_path(cover) if cover is not None else None,
            "other_meta": other,
        }

    # ----------------------------------------------------------------- write
    def set_single(self, tag, value):
        """Set/replace/clear the first dc:<tag>. Empty string clears it."""
        els = self.metadata.findall(EM_DC + tag)
        if value == "":
            if tag == "title":
                raise EpubMetaError("A title is required; it cannot be cleared.")
            for el in els:
                self._drop(el)
        elif els:
            els[0].text = value
        else:
            self._new_dc(tag, value)

    def set_multi(self, tag, values):
        """Replace all dc:<tag> elements (e.g. subjects)."""
        for el in self.metadata.findall(EM_DC + tag):
            self._drop(el)
        for v in values:
            if v.strip():
                self._new_dc(tag, v.strip())

    def set_people(self, tag, specs, default_role=None):
        """Replace all dc:<tag> (creator/contributor).

        specs: "Name", "Name|File As" or "Name|File As|role" (MARC relator code
        such as aut, trl, edt, ill, pbl). Empty list clears.
        """
        refines = self.uses_refines()  # decide BEFORE removing anything
        for el in self.metadata.findall(EM_DC + tag):
            self._drop(el)
        for spec in specs:
            parts = [x.strip() for x in spec.split("|")]
            name = parts[0]
            file_as = parts[1] if len(parts) > 1 else ""
            role = (parts[2] if len(parts) > 2 else "") or default_role
            if not name:
                continue
            el = self._new_dc(tag, name)
            if refines:
                eid = self._ensure_id(el, tag)
                if role:
                    self._add_meta_property("role", role, refines=eid, scheme="marc:relators")
                if file_as:
                    self._add_meta_property("file-as", file_as, refines=eid)
            else:
                if role:
                    el.set(EM_OPF + "role", role)
                if file_as:
                    el.set(EM_OPF + "file-as", file_as)

    def set_authors(self, specs):
        self.set_people("creator", specs, default_role="aut")

    def set_contributors(self, specs):
        self.set_people("contributor", specs)

    # ------------------------------------------------------------ identifiers
    @staticmethod
    def _split_identifier(spec):
        """'isbn:978...' -> ('isbn', '978...'); 'urn:uuid:x' / plain -> (None, value)."""
        spec = spec.strip()
        head, sep, rest = spec.partition(":")
        if sep and head.lower() != "urn" and rest and head.replace("-", "").isalnum() \
                and not rest.startswith("//") and len(head) <= 12:
            return head, rest.strip()
        return None, spec

    def _write_identifier(self, el, scheme, value, refines):
        """Fill an existing/new dc:identifier in the style the book uses."""
        for m in self._refines_of(el):
            if m.get("property") == "identifier-type":
                self.metadata.remove(m)
        for key in (EM_OPF + "scheme",):
            if key in el.attrib:
                del el.attrib[key]
        if refines:
            if scheme and scheme.lower() in ("isbn", "uuid", "doi") and not value.lower().startswith("urn:"):
                value = "urn:%s:%s" % (scheme.lower(), value)
            elif scheme:
                eid = self._ensure_id(el, "identifier")
                self._add_meta_property("identifier-type", scheme, refines=eid)
            el.text = value
        else:
            el.text = value
            if scheme:
                el.set(EM_OPF + "scheme", scheme.upper() if scheme.lower() in ("isbn", "uuid", "doi") else scheme)

    def set_identifiers(self, specs):
        """Replace every identifier EXCEPT the package's unique one.

        specs: "isbn:978...", "doi:10.x/y", "urn:uuid:...", or a bare value.
        An empty list removes all non-unique identifiers. The unique identifier
        (the one the package's unique-identifier attribute points at) is left
        alone; change it with set_unique_identifier().
        """
        refines = self.uses_refines()
        uid = self.root.get("unique-identifier")
        for el in self.metadata.findall(EM_DC + "identifier"):
            if not (uid and el.get("id") == uid):
                self._drop(el)
        for spec in specs:
            if not spec.strip():
                continue
            scheme, value = self._split_identifier(spec)
            el = self._new_dc("identifier", value)
            self._write_identifier(el, scheme, value, refines)

    def set_unique_identifier(self, spec):
        """Change the package's unique identifier (creates one if missing)."""
        if not spec.strip():
            raise EpubMetaError("The unique identifier cannot be cleared.")
        refines = self.uses_refines()
        scheme, value = self._split_identifier(spec)
        uid = self.root.get("unique-identifier")
        el = None
        for cand in self.metadata.findall(EM_DC + "identifier"):
            if uid and cand.get("id") == uid:
                el = cand
                break
        if el is None:
            el = self._new_dc("identifier", value)
            self.root.set("unique-identifier", self._ensure_id(el, "bookid"))
        self._write_identifier(el, scheme, value, refines)

    def set_series(self, name, index=None):
        """Empty name clears the series."""
        # remove whatever exists, in either style
        for m in self._property_metas("belongs-to-collection"):
            self._drop(m)
        for n in ("calibre:series", "calibre:series_index"):
            m = self._named_meta(n)
            if m is not None:
                self.metadata.remove(m)
        if not name:
            return
        idx = _fmt_number(index) if index not in (None, "") else None
        if self.version == "3" or self.uses_refines():
            m = self._add_meta_property("belongs-to-collection", name)
            mid = self._ensure_id(m, "series")
            self._add_meta_property("collection-type", "series", refines=mid)
            if idx:
                self._add_meta_property("group-position", idx, refines=mid)
        # Calibre pair: always valid, read by most apps, so write it for EPUB 2
        # and keep it alongside EPUB 3 data.
        self._add_meta_named("calibre:series", name)
        if idx:
            self._add_meta_named("calibre:series_index", idx)

    def set_custom(self, name, value):
        """Set a free-form meta in whichever form it already exists in."""
        v3 = self._property_metas(name)
        legacy = [m for m in self._metas() if m.get("name") == name]
        if value == "":
            for m in v3:
                self._drop(m)
            for m in legacy:
                self.metadata.remove(m)
            return
        if v3:
            v3[0].text = value
        if legacy:
            legacy[0].set("content", value)
        if not v3 and not legacy:
            if self.version == "3" or self.uses_refines():
                self._prefix_for(name)
                self._add_meta_property(name, value)
            else:
                self._add_meta_named(name, value)

    def set_cover(self, image_path):
        if not os.path.isfile(image_path):
            raise EpubMetaError("Cover image not found: %s" % image_path)
        ext = os.path.splitext(image_path)[1].lower()
        if ext not in EM_IMAGE_TYPES:
            raise EpubMetaError("Unsupported cover type %r (use %s)" % (ext, ", ".join(EM_IMAGE_TYPES)))
        with open(image_path, "rb") as fh:
            data = fh.read()

        item = self.get_cover_item()
        old_zip = None
        if item is not None:
            old_href = unquote(item.get("href"))
            old_zip = self.get_cover_zip_path(item)
            if _same_ext(posixpath.splitext(old_href)[1], ext):
                new_href = old_href
            else:
                new_href = posixpath.splitext(old_href)[0] + ext
                print("note: cover extension changed (%s -> %s); any XHTML cover page that "
                      "references the old file name is not rewritten."
                      % (posixpath.splitext(old_href)[1], ext), file=sys.stderr)
        else:
            new_href = "images/cover" + ext
            item = etree.SubElement(self.manifest, EM_OPF + "item")
            item.set("id", self._new_id("cover-image"))

        item.set("href", quote(new_href))
        item.set("media-type", EM_IMAGE_TYPES[ext])

        new_zip = posixpath.normpath(posixpath.join(self.opf_dir, new_href))
        self.replacements[new_zip] = data
        self.removed.discard(new_zip)
        if old_zip and old_zip != new_zip:
            still_used = any(
                posixpath.normpath(posixpath.join(self.opf_dir, unquote(i.get("href", "")))) == old_zip
                for i in self._manifest_items() if i is not item
            )
            if not still_used:
                self.removed.add(old_zip)

        legacy = self._named_meta("cover")
        if self.version == "3":
            # exactly one item may carry cover-image
            for other in self._manifest_items():
                props = (other.get("properties") or "").split()
                if other is not item and "cover-image" in props:
                    props.remove("cover-image")
                    if props:
                        other.set("properties", " ".join(props))
                    else:
                        del other.attrib["properties"]
            props = set((item.get("properties") or "").split())
            props.add("cover-image")
            item.set("properties", " ".join(sorted(props)))
        if self.version == "2" or legacy is not None or self.version == "3":
            # EPUB 2 needs it; EPUB 3 keeps it for older reading systems.
            if legacy is None:
                legacy = self._add_meta_named("cover", item.get("id"))
            else:
                legacy.set("content", item.get("id"))

    # ------------------------------------------------------ extended writers
    def _warn(self, msg):
        print("warning: " + msg, file=sys.stderr)

    def _ensure_prefix(self, prefix, uri):
        """Declare an EPUB 3 vocabulary prefix on <package> if not declared yet."""
        tokens = (self.root.get("prefix") or "").split()
        declared = {}
        for i in range(0, len(tokens) - 1, 2):
            declared[tokens[i].rstrip(":")] = tokens[i + 1]
        if prefix not in declared:
            declared[prefix] = uri
            self.root.set("prefix", " ".join("%s: %s" % kv for kv in declared.items()))

    def _prefix_for(self, name):
        head = name.split(":", 1)[0] if ":" in name else None
        if head in EM_PREFIX_URIS and self.version == "3":
            self._ensure_prefix(head, EM_PREFIX_URIS[head])

    def set_list(self, tag, values, required=False):
        """Replace the values of dc:<tag> by position, keeping the attributes and
        refinements of elements that stay. [] / [""] clears."""
        vals = [v.strip() for v in values if v and v.strip()]
        if required and not vals:
            raise EpubMetaError("%s is required; it cannot be cleared." % tag.capitalize())
        els = self.metadata.findall(EM_DC + tag)
        for i, v in enumerate(vals):
            if i < len(els):
                els[i].text = v
            else:
                self._new_dc(tag, v)
        for e in els[len(vals):]:
            self._drop(e)

    def set_titles(self, values):
        vals = [v.strip() for v in values if v and v.strip()]
        if not vals:
            raise EpubMetaError("A title is required; it cannot be cleared.")
        els = self._main_titles()
        for i, v in enumerate(vals):
            if i < len(els):
                els[i].text = v
            else:
                self._new_dc("title", v)
        for e in els[len(vals):]:
            self._drop(e)
        # the first dc:title is the main one: keep a subtitle behind the main titles
        sub, mains = self._subtitle_el(), self._main_titles()
        if sub is not None and mains and \
                list(self.metadata).index(sub) < list(self.metadata).index(mains[0]):
            self.metadata.remove(sub)
            self._append(sub)

    def set_subtitle(self, value):
        el = self._subtitle_el()
        if value == "":
            if el is not None:
                self._drop(el)
            return
        if el is not None:
            el.text = value
            return
        el = self._new_dc("title", value)
        if self.version == "3":
            eid = self._ensure_id(el, "subtitle")
            self._add_meta_property("title-type", "subtitle", refines=eid)
            self._add_meta_property("display-seq", "2", refines=eid)
        else:
            el.set("id", self._new_id("subtitle"))
            self._warn("EPUB 2 has no title types; the subtitle is stored as a second "
                       "dc:title (id=\"subtitle\"). Some readers may show it oddly.")

    def set_title_sort(self, value):
        mains = self._main_titles()
        if not mains:
            raise EpubMetaError("No title to attach a sort name to.")
        main = mains[0]
        for m in self._refines_of(main):
            if m.get("property") == "file-as":
                self.metadata.remove(m)
        main.attrib.pop(EM_OPF + "file-as", None)
        legacy = self._named_meta("calibre:title_sort")
        if legacy is not None:
            self.metadata.remove(legacy)
        if value == "":
            return
        if self.version == "3":
            eid = self._ensure_id(main, "title")
            self._add_meta_property("file-as", value, refines=eid)
        else:
            main.set(EM_OPF + "file-as", value)
        if self.version == "2" or legacy is not None:
            self._add_meta_named("calibre:title_sort", value)

    def set_date(self, value=None, event=None):
        els = self.metadata.findall(EM_DC + "date")
        if value == "":
            for e in els:
                self._drop(e)
            return
        if value is not None:
            if els:
                els[0].text = value
            else:
                els = [self._new_dc("date", value)]
        if event is not None:
            if not els:
                raise EpubMetaError("There is no dc:date to attach an event to; pass --date too.")
            if self.uses_refines():
                self._warn("EPUB 3 style metadata has no date events; --date-event ignored.")
            elif event == "":
                els[0].attrib.pop(EM_OPF + "event", None)
            else:
                els[0].set(EM_OPF + "event", event)

    def set_modified(self, value):
        if self.version != "3":
            raise EpubMetaError("EPUB 2 has no dcterms:modified; --modified needs an EPUB 3 book.")
        if value.lower() == "now":
            value = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        if not EM_MODIFIED_RE.match(value):
            raise EpubMetaError("--modified must be 'now' or CCYY-MM-DDThh:mm:ssZ (UTC), got %r" % value)
        self._modified = value

    def keep_modified(self):
        self._keep_modified = True

    def set_direction(self, value):
        spine = self.root.find("{*}spine")
        if spine is None:
            raise EpubMetaError("EM_OPF has no <spine>.")
        if self.version != "3":
            self._warn("page-progression-direction is EPUB 3 only; --direction ignored.")
            return
        v = value.strip().lower()
        if v in ("", "default", "auto"):
            spine.attrib.pop("page-progression-direction", None)
        elif v in ("ltr", "rtl"):
            spine.set("page-progression-direction", v)
        else:
            raise EpubMetaError("--direction must be ltr, rtl or default, got %r" % value)

    def set_property_field(self, dest, values):
        prop, prefix, multi, choices, _h = EM_PROPERTY_FIELDS[dest]
        if self.version != "3":
            self._warn("%s is EPUB 3 metadata; ignored on an EPUB 2 book." % prop)
            return
        if isinstance(values, str):
            values = [values]
        vals = [v.strip() for v in values if v and v.strip()]
        if not multi:
            vals = vals[:1]
        if choices:
            for v in vals:
                if v not in choices:
                    raise EpubMetaError("%s must be one of: %s (got %r)" % (prop, ", ".join(choices), v))
        for m in self._property_metas(prop):
            self._drop(m)
        if vals and prefix:
            self._ensure_prefix(prefix, EM_PREFIX_URIS[prefix])
        for v in vals:
            self._add_meta_property(prop, v)

    def set_certifier_field(self, dest, value):
        prop = EM_CERTIFIER_FIELDS[dest][0]
        if self.version != "3":
            self._warn("%s is EPUB 3 metadata; ignored on an EPUB 2 book." % prop)
            return
        cert = next(iter(self._property_metas("a11y:certifiedBy")), None)
        if cert is None:
            raise EpubMetaError("%s refines a11y:certifiedBy; set --certified-by first." % prop)
        for m in self._refines_of(cert):
            if m.get("property") == prop:
                self.metadata.remove(m)
        if value.strip():
            eid = self._ensure_id(cert, "certifier")
            self._add_meta_property(prop, value.strip(), refines=eid)

    def set_named_meta(self, name, value):
        """<meta name= content=> in every EPUB version (the Calibre convention)."""
        for m in self._metas():
            if m.get("name") == name:
                self.metadata.remove(m)
        if value != "":
            self._add_meta_named(name, value)

    def set_rating(self, value):
        if value == "":
            return self.set_named_meta("calibre:rating", "")
        try:
            stars = float(value)
        except ValueError:
            raise EpubMetaError("--rating must be a number from 0 to 5, got %r" % value)
        if not 0 <= stars <= 5:
            raise EpubMetaError("--rating must be between 0 and 5 stars")
        self.set_named_meta("calibre:rating", "%.1f" % (stars * 2))

    def set_timestamp(self, value):
        if value == "":
            return self.set_named_meta("calibre:timestamp", "")
        if value.lower() == "now":
            value = datetime.datetime.now(datetime.timezone.utc).isoformat()
        else:
            try:
                datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
            except ValueError:
                raise EpubMetaError("--timestamp must be 'now' or an ISO date/time, got %r" % value)
        self.set_named_meta("calibre:timestamp", value)

    def add_custom(self, name, value):
        """Add one more <meta> with this name (does not replace existing ones)."""
        if self.version == "3" or self.uses_refines():
            self._prefix_for(name)
            self._add_meta_property(name, value)
        else:
            self._add_meta_named(name, value)

    def remove_custom(self, spec):
        """'name' removes every entry of that name; 'name=value' only matching ones."""
        name, sep, value = spec.partition("=")
        name = name.strip()
        removed = 0
        for m in list(self._metas()):
            if m.get("refines"):
                continue
            is_prop = bool(m.get("property"))
            key = m.get("property") if is_prop else m.get("name")
            val = (m.text or "").strip() if is_prop else m.get("content")
            if key == name and (not sep or val == value):
                self._drop(m)
                removed += 1
        if not removed:
            self._warn("no meta entry matched %r" % spec)

    # ---------------------------------------------- calibre custom columns
    def _user_meta_els(self):
        return [m for m in self._metas() if (m.get("name") or "").startswith(EM_USER_META_PREFIX)]

    def get_user_metadata(self):
        out = {}
        for m in self._user_meta_els():
            col = m.get("name")[len(EM_USER_META_PREFIX):]
            try:
                d = json.loads(m.get("content") or "")
            except ValueError:
                d = None
            if isinstance(d, dict):
                out[col] = {"name": d.get("name"), "datatype": d.get("datatype"),
                            "value": d.get("#value#")}
            else:
                out[col] = {"name": None, "datatype": None, "value": m.get("content")}
        return out

    def set_user_metadata(self, spec):
        """'#column=value' edits an EXISTING Calibre custom column (its definition
        lives in the same JSON, so a brand-new column can't be created here)."""
        col, sep, val = spec.partition("=")
        if not sep:
            raise EpubMetaError("--user-meta expects #column=value, got %r" % spec)
        col = col.strip()
        if not col.startswith("#"):
            col = "#" + col
        el = next((m for m in self._user_meta_els()
                   if m.get("name") == EM_USER_META_PREFIX + col), None)
        if el is None:
            have = ", ".join(sorted(k for k in self.get_user_metadata())) or "none"
            raise EpubMetaError("No Calibre custom column %s in this book (have: %s)." % (col, have))
        try:
            d = json.loads(el.get("content"))
        except ValueError:
            raise EpubMetaError("Custom column %s holds unreadable JSON." % col)
        old, dt = d.get("#value#"), d.get("datatype")
        val = val.strip()
        try:
            if val == "":
                new = None
            elif isinstance(old, list):
                new = [x.strip() for x in val.split(",") if x.strip()]
            elif dt == "int":
                new = int(val)
            elif dt == "float":
                new = float(val)
            elif dt == "bool":
                if val.lower() in ("true", "yes", "1"):
                    new = True
                elif val.lower() in ("false", "no", "0"):
                    new = False
                else:
                    raise ValueError
            else:
                new = val
        except ValueError:
            raise EpubMetaError("%r is not a valid %s value for column %s." % (val, dt, col))
        d["#value#"] = new
        el.set("content", json.dumps(d, ensure_ascii=False))

    # ------------------------------------------- toc / landmarks / guide
    def _zip_path(self, item):
        return posixpath.normpath(posixpath.join(self.opf_dir, unquote(item.get("href", ""))))

    def _nav_name(self):
        for i in self._manifest_items():
            if "nav" in (i.get("properties") or "").split():
                return self._zip_path(i)
        return None

    def _ncx_name(self):
        for i in self._manifest_items():
            if i.get("media-type") == "application/x-dtbncx+xml":
                return self._zip_path(i)
        return None

    def _doc(self, name):
        if name not in self._docs:
            with zipfile.ZipFile(self.path) as zf:
                if name not in zf.namelist():
                    raise EpubMetaError("%s is listed in the manifest but missing from the file." % name)
                raw = self.replacements.get(name) or zf.read(name)
            parser = etree.XMLParser(resolve_entities=False, load_dtd=False, no_network=True)
            try:
                self._docs[name] = etree.parse(io.BytesIO(raw), parser)
            except etree.XMLSyntaxError as exc:
                raise EpubMetaError("Cannot parse %s as XML: %s" % (name, exc))
        return self._docs[name]

    def _flush_docs(self):
        for name in self._dirty:
            self.replacements[name] = etree.tostring(
                self._docs[name], encoding="utf-8", xml_declaration=True)

    def _nav_sections(self, name):
        """{'toc'|'landmarks'|'page-list': (nav element, [entries])} from a nav document."""
        out = {}
        root = self._doc(name).getroot()
        for nav in root.iter(_q(EM_XHTML_NS, "nav")):
            types = (nav.get(_q(EM_OPS_NS, "type")) or nav.get("type") or "").split()
            for sec in ("toc", "landmarks", "page-list"):
                if sec in types and sec not in out:
                    entries = []
                    for li in nav.iter(_q(EM_XHTML_NS, "li")):
                        label = next((c for c in li if c.tag in (_q(EM_XHTML_NS, "a"), _q(EM_XHTML_NS, "span"))), None)
                        if label is None:
                            continue
                        depth = sum(1 for a in li.iterancestors(_q(EM_XHTML_NS, "li")))
                        entries.append({"kind": "nav", "doc": name, "section": sec, "node": li,
                                        "label": label, "depth": depth,
                                        "title": _clean("".join(label.itertext())),
                                        "href": label.get("href") or ""})
                    out[sec] = (nav, entries)
        return out

    def _ncx_sections(self, name):
        out = {}
        root = self._doc(name).getroot()
        for sec, container, tag in (("toc", "navMap", "navPoint"), ("page-list", "pageList", "pageTarget")):
            cont = root.find(_q(EM_NCX_NS, container))
            if cont is None:
                continue
            entries = []
            for np_ in cont.iter(_q(EM_NCX_NS, tag)):
                text = np_.find("%s/%s" % (_q(EM_NCX_NS, "navLabel"), _q(EM_NCX_NS, "text")))
                content = np_.find(_q(EM_NCX_NS, "content"))
                if text is None:
                    continue
                depth = sum(1 for a in np_.iterancestors(_q(EM_NCX_NS, "navPoint")))
                entries.append({"kind": "ncx", "doc": name, "section": sec, "node": np_,
                                "label": text, "depth": depth, "title": _clean(text.text),
                                "href": content.get("src") if content is not None else ""})
            out[sec] = (cont, entries)
        return out

    def _guide_entries(self):
        guide = self.root.find("{*}guide")
        if guide is None:
            return []
        return [{"kind": "guide", "doc": self.opf_path, "section": "guide", "node": r,
                 "label": r, "depth": 0, "title": r.get("title") or "",
                 "href": r.get("href") or "", "type": r.get("type")}
                for r in guide.findall("{*}reference")]

    def outline(self):
        """Primary entries (nav if there is one, else NCX) plus the mirror document's."""
        nav, ncx = self._nav_name(), self._ncx_name()
        primary, mirror = {}, {}
        nav_s = self._nav_sections(nav) if nav else {}
        ncx_s = self._ncx_sections(ncx) if ncx else {}
        base, other = (nav_s, ncx_s) if nav_s else (ncx_s, {})
        for sec, (_c, entries) in base.items():
            primary[sec] = entries
        for sec, (_c, entries) in other.items():
            mirror[sec] = entries
        g = self._guide_entries()
        if g:
            primary["guide"] = g
        for sec, entries in primary.items():
            for n, e in enumerate(entries, 1):
                e["id"] = "%s.%d" % (sec, n)
        return {"primary": primary, "mirror": mirror,
                "sources": [x for x, y in (("nav", nav_s), ("NCX", ncx_s)) if y]}

    def _set_entry_title(self, e, title):
        if e["kind"] == "guide":
            e["node"].set("title", title)
        elif e["kind"] == "ncx":
            e["label"].text = title
            self._dirty.add(e["doc"])
        else:
            lab = e["label"]
            for c in list(lab):
                lab.remove(c)
            lab.text = title
            self._dirty.add(e["doc"])

    def _remove_entry(self, e):
        node = e["node"]
        parent = node.getparent()
        parent.remove(node)
        if e["kind"] != "guide":
            self._dirty.add(e["doc"])

    def _renumber_ncx(self, name):
        root = self._doc(name).getroot()
        navmap = root.find(_q(EM_NCX_NS, "navMap"))
        if navmap is None:
            return
        points = list(navmap.iter(_q(EM_NCX_NS, "navPoint")))
        if not any(p.get("playOrder") for p in points):
            return
        for other in ("pageList", "navList"):
            c = root.find(_q(EM_NCX_NS, other))
            if c is not None and any(x.get("playOrder") for x in c.iter()):
                self._warn("NCX %s has playOrder values; navMap playOrder was not renumbered." % other)
                return
        seen = {}
        for p in points:
            c = p.find(_q(EM_NCX_NS, "content"))
            src = c.get("src") if c is not None else str(id(p))
            seen.setdefault(src, len(seen) + 1)
            p.set("playOrder", str(seen[src]))

    def edit_outline(self, renames=(), removes=(), add_landmarks=(), add_guides=()):
        out = self.outline()
        byid = {e["id"]: e for ents in out["primary"].values() for e in ents}

        def find(raw):
            key = raw.strip()
            if key.isdigit():
                key = "toc." + key
            if key not in byid:
                raise EpubMetaError("No entry %r. Run the toc command without edits to list ids." % raw)
            return byid[key]

        def mirrors(e):
            return [m for m in out["mirror"].get(e["section"], []) if m["href"] == e["href"]]

        jobs_r = []
        for spec in renames:
            key, sep, title = spec.partition("=")
            if not sep or not title.strip():
                raise EpubMetaError("--rename expects ID=New title, got %r" % spec)
            jobs_r.append((find(key), title.strip()))
        jobs_d = [find(r) for r in removes]
        # validate before touching anything
        for e in jobs_d:
            if e["section"] == "toc":
                sec = out["primary"]["toc"]
                gone = {x["id"] for x in jobs_d if x["section"] == "toc"}
                if len(gone) >= len(sec):
                    raise EpubMetaError("That would remove every table-of-contents entry.")
        for e, title in jobs_r:
            self._set_entry_title(e, title)
            for m in mirrors(e):
                self._set_entry_title(m, title)
        done = set()
        for e in jobs_d:
            if e["id"] in done:
                continue
            done.add(e["id"])
            for m in mirrors(e):
                if m["node"].getparent() is not None:
                    self._remove_entry(m)
            if e["node"].getparent() is not None:
                self._remove_entry(e)
        # tidy nav lists left without <li>, and NCX numbering
        for name in {e["doc"] for e in byid.values() if e["kind"] == "nav"} & self._dirty:
            root = self._doc(name).getroot()
            for ol in list(root.iter(_q(EM_XHTML_NS, "ol"))):
                if not any(c.tag == _q(EM_XHTML_NS, "li") for c in ol):
                    par = ol.getparent()
                    if par is not None and par.tag == _q(EM_XHTML_NS, "li"):
                        par.remove(ol)
        ncx = self._ncx_name()
        if ncx and ncx in self._dirty and jobs_d:
            self._renumber_ncx(ncx)
        for spec in add_landmarks:
            self._add_landmark(spec)
        for spec in add_guides:
            self._add_guide(spec)

    @staticmethod
    def _split_ref(spec):
        parts = [x.strip() for x in spec.split("|")]
        if len(parts) != 3 or not all(parts):
            raise EpubMetaError('Expected "type|title|href", got %r' % spec)
        return parts

    def _add_guide(self, spec):
        rtype, title, href = self._split_ref(spec)
        guide = self.root.find("{*}guide")
        if guide is None:
            guide = etree.SubElement(self.root, EM_OPF + "guide", nsmap={None: EM_NS["opf"]})
        ref = etree.SubElement(guide, EM_OPF + "reference", nsmap={None: EM_NS["opf"]})
        ref.set("type", rtype)
        ref.set("title", title)
        ref.set("href", href)

    def _add_landmark(self, spec):
        if self.version != "3":
            raise EpubMetaError("Landmarks are EPUB 3; use --add-guide for an EPUB 2 book.")
        rtype, title, href = self._split_ref(spec)
        nav_name = self._nav_name()
        if not nav_name:
            raise EpubMetaError("This book has no EPUB 3 nav document to hold landmarks.")
        sections = self._nav_sections(nav_name)
        if "landmarks" in sections:
            nav = sections["landmarks"][0]
            ol = nav.find(".//" + _q(EM_XHTML_NS, "ol"))
        else:
            body = self._doc(nav_name).getroot().find(_q(EM_XHTML_NS, "body"))
            if body is None:
                raise EpubMetaError("Nav document has no <body>.")
            nav = etree.SubElement(body, _q(EM_XHTML_NS, "nav"))
            nav.set(_q(EM_OPS_NS, "type"), "landmarks")
            nav.set("hidden", "hidden")
            h = etree.SubElement(nav, _q(EM_XHTML_NS, "h2"))
            h.text = "Landmarks"
            ol = etree.SubElement(nav, _q(EM_XHTML_NS, "ol"))
        li = etree.SubElement(ol, _q(EM_XHTML_NS, "li"))
        a = etree.SubElement(li, _q(EM_XHTML_NS, "a"))
        a.set(_q(EM_OPS_NS, "type"), rtype)
        a.set("href", href)
        a.text = title
        self._dirty.add(nav_name)

    # ---------------------------------------------------- content language
    _ROOT_TAG = re.compile(rb"<(?:[A-Za-z_][\w.-]*:)?(html|ncx)\b[^>]*>", re.S | re.I)

    @staticmethod
    def _set_root_lang(raw, lang, add_lang_attr):
        if raw[:2] in (b"\xff\xfe", b"\xfe\xff") or b"\x00" in raw[:8]:
            return None  # UTF-16: leave untouched
        m = EpubMeta._ROOT_TAG.search(raw)
        if not m:
            return None
        tag = m.group(0)
        value = lang.encode("ascii")
        new = tag

        def put(tag, attr, val, force):
            pat = re.compile(rb"(\s)" + re.escape(attr) + rb"\s*=\s*(\"[^\"]*\"|'[^']*')")
            if pat.search(tag):
                return pat.sub(lambda mm: mm.group(1) + attr + b'="' + val + b'"', tag, count=1)
            if not force:
                return tag
            name_end = re.match(rb"<[^\s>/]+", tag).end()
            return tag[:name_end] + b" " + attr + b'="' + val + b'"' + tag[name_end:]

        new = put(new, b"xml:lang", value, True)
        new = put(new, b"lang", value, add_lang_attr)
        if new == tag:
            return raw
        return raw[:m.start()] + new + raw[m.end():]

    def sync_content_language(self):
        """Write the book's first dc:language into the XHTML/NCX root elements."""
        lang = self._first("language")
        if not lang or not re.match(r"^[A-Za-z0-9-]+$", lang):
            raise EpubMetaError("Cannot sync content language: dc:language is missing or not a "
                            "plain language tag (%r)." % lang)
        wanted = {"application/xhtml+xml": self.version == "3",
                  "application/x-dtbncx+xml": False, "text/html": False}
        changed = 0
        with zipfile.ZipFile(self.path) as zf:
            names = set(zf.namelist())
            for item in self._manifest_items():
                mt = item.get("media-type")
                if mt not in wanted:
                    continue
                name = posixpath.normpath(posixpath.join(self.opf_dir, unquote(item.get("href", ""))))
                if name not in names:
                    continue
                raw = self.replacements.get(name) or zf.read(name)
                new = self._set_root_lang(raw, lang, wanted[mt])
                if new is not None and new != raw:
                    self.replacements[name] = new
                    changed += 1
        return changed

    def _touch_modified(self):
        if self._keep_modified and not self._modified:
            return
        now = self._modified or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        existing = self._property_metas("dcterms:modified")
        if existing:
            existing[0].text = now
        elif self.version == "3":
            self._add_meta_property("dcterms:modified", now)

    # ------------------------------------------------------------------ save
    def save(self, out=None, backup=True):
        """Write the book; returns where. The file is only replaced once the new one is complete."""
        out = out or self.path
        in_place = same_file(out, self.path)
        self._touch_modified()
        self._flush_docs()
        opf_bytes = etree.tostring(self.root, xml_declaration=True, encoding="utf-8")
        if self.root.nsmap.get(None) == EM_NS["opf"]:
            # lxml may serialise new elements as <opf:meta> when an opf: prefix is
            # also declared; that is the same namespace, but plain <meta> is what
            # EPUB 2 readers (some not namespace-aware) expect.
            opf_bytes = opf_bytes.replace(b"<opf:meta", b"<meta").replace(b"</opf:meta>", b"</meta>")
        tmp = out + ".part"
        self.skipped_unsafe = []
        try:
            written = set()
            with zipfile.ZipFile(self.path) as zin, zipfile.ZipFile(tmp, "w") as zout:
                # 'mimetype' must be first and uncompressed
                infos = sorted(zin.infolist(), key=lambda i: i.filename != "mimetype")
                for info in infos:
                    name = info.filename
                    if name in written or name in self.removed:
                        continue
                    if unsafe_member_name(name):
                        self.skipped_unsafe.append(name)    # could write outside the folder when unpacked
                        continue
                    if name == "mimetype":
                        zout.writestr("mimetype", zin.read(info), compress_type=zipfile.ZIP_STORED)
                    else:
                        if name == self.opf_path:
                            data = opf_bytes
                        elif name in self.replacements:
                            data = self.replacements[name]
                        else:
                            data = zin.read(info)
                        zout.writestr(info, data, compress_type=info.compress_type)
                    written.add(name)
                for name, data in self.replacements.items():
                    if name not in written:
                        zout.writestr(name, data, compress_type=zipfile.ZIP_DEFLATED)
            commit_edit(tmp, self.path, out, in_place, backup)
        except ZIP_READ_ERRORS as exc:
            if isinstance(exc, OSError):
                raise EpubMetaError(f"could not save: {explain_os_error(exc)}. Nothing was changed")
            raise EpubMetaError(f"not a readable EPUB ({exc}). Nothing was changed")
        except OSError as exc:
            raise EpubMetaError(f"could not save: {explain_os_error(exc)}. Nothing was changed")
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        return out


# ------------------------------------------------------------------ display
def _person_str(p):
    extras = []
    if p["file_as"]:
        extras.append("file-as: %s" % p["file_as"])
    if p["role"]:
        extras.append("role: %s" % p["role"])
    return p["name"] + ("  (%s)" % ", ".join(extras) if extras else "")


def print_info(info):
    ver = "EPUB %s  (%s%s)" % (
        info["version"], info["version_source"],
        ", package version=%r" % info["declared_version"] if info["declared_version"] else "")
    print("File        :", info["file"])
    print("Format      :", ver)
    print("EM_OPF         :", info["opf"])
    print("Meta style  :", info["metadata_style"])
    if info["features"]:
        print("Detected    :")
        for f in info["features"]:
            print("   -", f)
    print()
    for t in info["titles"] or ["(none)"]:
        print("Title       :", t)
    if info["subtitle"]:
        print("Subtitle    :", info["subtitle"])
    if info["title_sort"]:
        print("Title sort  :", info["title_sort"])
    for p in info["authors"]:
        print("Author      :", _person_str(p))
    for p in info["contributors"]:
        print("Contributor :", _person_str(p))
    print("Publisher   :", info["publisher"] or "")
    print("Language    :", ", ".join(info["language"]))
    if info["dates"]:
        for d in info["dates"]:
            print("Date        : %s%s" % (d["value"], "  (%s)" % d["event"] if d["event"] else ""))
    else:
        print("Date        :")
    if info["modified"]:
        print("Modified    :", info["modified"])
    for label, key in (("Type", "types"), ("Source", "sources"), ("Relation", "relations"),
                       ("Coverage", "coverage"), ("Format", "formats")):
        for v in info[key]:
            print("%-12s: %s" % (label, v))
    print("Subjects    :", ", ".join(info["subjects"]))
    print("Rights      :", info["rights"] or "")
    for i in info["identifiers"]:
        tag = " [unique id]" if i["unique"] else ""
        sch = " (%s)" % i["scheme"] if i["scheme"] else ""
        print("Identifier  : %s%s%s" % (i["value"], sch, tag))
    s = info["series"]
    if s:
        idx = " #%s" % _fmt_number(s["index"]) if s["index"] else ""
        print("Series      : %s%s   [%s]" % (s["name"], idx, s["source"]))
    else:
        print("Series      :")
    print("Cover       :", info["cover"] or "(none)")
    if info["direction"]:
        print("Direction   :", info["direction"])
    if info["rating"] is not None:
        print("Rating      : %s stars" % _fmt_number(info["rating"]))
    if info["timestamp"]:
        print("Timestamp   :", info["timestamp"])
    for col, d in info["user_metadata"].items():
        v = d["value"]
        v = ", ".join(map(str, v)) if isinstance(v, list) else v
        label = " (%s)" % d["name"] if d.get("name") else ""
        print("Custom col  : %s%s = %s" % (col, label, "" if v is None else v))
    props = info["properties"]
    if props:
        print("EPUB 3 properties:")
        for dest, val in props.items():
            name = EM_PROPERTY_FIELDS[dest][0] if dest in EM_PROPERTY_FIELDS else EM_CERTIFIER_FIELDS[dest][0]
            print("   %s = %s" % (name, "; ".join(val) if isinstance(val, list) else val))
    desc = info["description"]
    if desc:
        short = desc if len(desc) < 300 else desc[:297] + "..."
        print("Description :", short.replace("\n", " "))
    if info["other_meta"]:
        print("Other meta  :")
        for m in info["other_meta"]:
            print("   %s = %s" % (m["name"], m["value"]))


# ---------------------------------------------------------------- commands
def _g(a, name):
    return getattr(a, name, None)


def apply_changes(book, a):
    if _g(a, "title") is not None:
        book.set_titles(a.title)
    if _g(a, "subtitle") is not None:
        book.set_subtitle(a.subtitle)
    if _g(a, "title_sort") is not None:
        book.set_title_sort(a.title_sort)
    if _g(a, "author") is not None:
        book.set_authors([x for x in a.author if x != ""])
    if _g(a, "contributor") is not None:
        book.set_contributors([x for x in a.contributor if x != ""])
    if _g(a, "unique_id") is not None:
        book.set_unique_identifier(a.unique_id)
    if _g(a, "identifier") is not None:
        book.set_identifiers([x for x in a.identifier if x != ""])
    if _g(a, "language") is not None:
        book.set_list("language", a.language, required=True)
    for tag in EM_EXTRA_DC:
        if _g(a, tag) is not None:
            book.set_list(tag, getattr(a, tag))
    for attr in ("publisher", "description", "rights"):
        if _g(a, attr) is not None:
            book.set_single(attr, getattr(a, attr))
    if _g(a, "date") is not None or _g(a, "date_event") is not None:
        book.set_date(_g(a, "date"), _g(a, "date_event"))
    if _g(a, "modified") is not None:
        book.set_modified(a.modified)
    if _g(a, "keep_modified"):
        book.keep_modified()
    if _g(a, "subject") is not None:
        book.set_multi("subject", [x for x in a.subject])
    if _g(a, "series") is not None or _g(a, "series_index") is not None:
        current = book.get_series()
        name = a.series if a.series is not None else (current["name"] if current else "")
        index = a.series_index if a.series_index is not None else (current["index"] if current else None)
        book.set_series(name, index)
    if _g(a, "direction") is not None:
        book.set_direction(a.direction)
    for dest in EM_PROPERTY_FIELDS:
        if _g(a, dest) is not None:
            book.set_property_field(dest, getattr(a, dest))
    for dest in EM_CERTIFIER_FIELDS:
        if _g(a, dest) is not None:
            book.set_certifier_field(dest, getattr(a, dest))
    if _g(a, "rating") is not None:
        book.set_rating(a.rating)
    if _g(a, "timestamp") is not None:
        book.set_timestamp(a.timestamp)
    for pair in _g(a, "meta") or []:
        if "=" not in pair:
            raise EpubMetaError("--meta expects name=value, got %r" % pair)
        k, v = pair.split("=", 1)
        book.set_custom(k.strip(), v)
    for spec in _g(a, "user_meta") or []:
        book.set_user_metadata(spec)
    for pair in _g(a, "add_meta") or []:
        if "=" not in pair:
            raise EpubMetaError("--add-meta expects name=value, got %r" % pair)
        k, v = pair.split("=", 1)
        book.add_custom(k.strip(), v)
    for spec in _g(a, "remove_meta") or []:
        book.remove_custom(spec)
    if _g(a, "cover"):
        book.set_cover(a.cover)
    if _g(a, "sync_content_language"):
        n = book.sync_content_language()
        print("Updated the language of %d content file(s)." % n)


def cmd_toc(a):
    book = EpubMeta(a.epub)
    editing = a.rename or a.remove or a.add_landmark or a.add_guide
    if editing:
        book.edit_outline(a.rename or (), a.remove or (), a.add_landmark or (), a.add_guide or ())
        print("Saved:", book.save(a.output, backup=not a.no_backup))
        return
    out = book.outline()
    if a.json:
        print(json.dumps({sec: [{k: e[k] for k in ("id", "depth", "title", "href")} for e in ents]
                          for sec, ents in out["primary"].items()}, indent=2, ensure_ascii=False))
        return
    if not out["primary"]:
        print("No table of contents, landmarks, page list or guide found.")
        return
    print("Sources     :", " + ".join(out["sources"] + (["guide"] if "guide" in out["primary"] else [])))
    for sec, ents in out["primary"].items():
        mir = out["mirror"].get(sec)
        note = "  (mirrored in NCX, %d entries)" % len(mir) if mir is not None else ""
        print("\n[%s]%s" % (sec, note))
        for e in ents:
            kind = "  <%s>" % e["type"] if e.get("type") else ""
            print("  %-12s %s%s%s  ->  %s" % (e["id"], "    " * e["depth"], e["title"], kind, e["href"]))


# ------------------------------------------------------------------ web UI
# `epub_meta.py web [book.epub]` starts a small server on 127.0.0.1 and opens a
# form with every editable field. The form sends only what you changed; the
# edits are applied by the very same code as the command line.
WEB_TOC_KEYS = ("rename", "remove", "add_landmark", "add_guide")
WEB_LIST_KEYS = {"title", "language", "type", "source", "relation", "coverage", "format", "subject",
                 "author", "contributor", "identifier", "add_meta", "remove_meta", "meta", "user_meta"}
WEB_LIST_KEYS |= {d for d, v in EM_PROPERTY_FIELDS.items() if v[2]}
WEB_LIST_KEYS |= set(WEB_TOC_KEYS)
WEB_STR_KEYS = {"subtitle", "title_sort", "unique_id", "publisher", "description", "rights", "date",
                "date_event", "modified", "series", "series_index", "direction", "rating", "timestamp",
                "cover_name", "cover_b64"}
WEB_STR_KEYS |= {d for d, v in EM_PROPERTY_FIELDS.items() if not v[2]}
WEB_STR_KEYS |= set(EM_CERTIFIER_FIELDS)
WEB_BOOL_KEYS = {"keep_modified", "sync_content_language"}


def web_clean_changes(raw):
    """Validate the JSON the page sends; return a dict with only known keys/types."""
    if not isinstance(raw, dict):
        raise EpubMetaError("Malformed request.")
    out = {}
    for k, v in raw.items():
        if k in WEB_LIST_KEYS:
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                raise EpubMetaError("Field %r must be a list of text values." % k)
        elif k in WEB_STR_KEYS:
            if not isinstance(v, str):
                raise EpubMetaError("Field %r must be text." % k)
        elif k in WEB_BOOL_KEYS:
            if not isinstance(v, bool):
                raise EpubMetaError("Field %r must be true/false." % k)
        else:
            raise EpubMetaError("Unknown field %r." % k)
        out[k] = v
    return out


def _shell_quote(s, shell):
    if shell == "powershell":
        return "'" + s.replace("'", "''") + "'"
    if shell == "cmd":
        return '"' + s.replace('"', '""') + '"'
    return shlex.quote(s)


def web_build_command(epub, changes, shell="bash"):
    """Turn a validated changes dict into the equivalent booktools command line(s)."""
    cont = {"bash": " \\\n  ", "powershell": " `\n  ", "cmd": " ^\n  "}.get(shell, " \\\n  ")
    q = lambda s: _shell_quote(s, shell)    # noqa: E731
    prog = ("python3" if shell == "bash" else "python") + " booktools.py"
    set_parts, toc_parts, notes = [], [], []
    for k, v in changes.items():
        if k == "cover_b64":
            continue
        flag = "--" + k.replace("_", "-")
        target = toc_parts if k in WEB_TOC_KEYS else set_parts
        if k == "cover_name":
            target.append("--cover " + q(v))
        elif isinstance(v, bool):
            if v:
                target.append(flag)
        elif isinstance(v, list):
            if k in ("title", "language") and len(v) > 1:
                notes.append(f"# only the first {k} can be set from the command line")
                v = v[:1]
            target.extend("%s %s" % (flag, q(x)) for x in v or [""])
        else:
            target.append("%s %s" % (flag, q(v)))
    cmds = list(notes)
    if set_parts:
        cmds.append(cont.join(["%s metadata %s" % (prog, q(epub))] + set_parts))
    if toc_parts:
        cmds.append(cont.join(["%s toc %s" % (prog, q(epub))] + toc_parts))
    return "\n".join(cmds)


def web_apply(path, changes, out=None, backup=True):
    """Apply a changes dict to the EPUB at `path`; returns (saved_path, messages)."""
    book = EpubMeta(path)
    meta = {k: v for k, v in changes.items()
            if k not in WEB_TOC_KEYS and k not in ("cover_name", "cover_b64")}
    ns = argparse.Namespace(**meta)
    tmpdir = None
    err, outbuf = io.StringIO(), io.StringIO()
    try:
        if changes.get("cover_b64"):
            ext = os.path.splitext(changes.get("cover_name", ""))[1].lower()
            if ext not in EM_IMAGE_TYPES:
                raise EpubMetaError("Unsupported cover type %r (use %s)" % (ext, ", ".join(EM_IMAGE_TYPES)))
            try:
                data = base64.b64decode(changes["cover_b64"], validate=True)
            except ValueError:
                raise EpubMetaError("The cover image could not be read.")
            tmpdir = tempfile.mkdtemp(prefix="epubmeta_cover_")
            cover = os.path.join(tmpdir, "cover" + ext)
            with open(cover, "wb") as fh:
                fh.write(data)
            ns.cover = cover
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(outbuf):
            apply_changes(book, ns)
            toc = {k: changes[k] for k in WEB_TOC_KEYS if changes.get(k)}
            if toc:
                book.edit_outline(toc.get("rename", ()), toc.get("remove", ()),
                                  toc.get("add_landmark", ()), toc.get("add_guide", ()))
        saved = book.save(out, backup=backup)
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)
    msgs = [line.strip() for line in (err.getvalue() + outbuf.getvalue()).splitlines() if line.strip()]
    return saved, [m.replace("warning: ", "", 1) for m in msgs]


class _WebSession:
    def __init__(self, path=None):
        self.lock = threading.Lock()
        self.tmp = tempfile.mkdtemp(prefix="epubmeta_web_")
        self.path = path
        self.name = os.path.basename(path) if path else None
        self.mode = "file" if path else "upload"
        self.downloads = {}


def web_state(sess):
    if not sess.path:
        return {"loaded": False}
    book = EpubMeta(sess.path)
    info = book.info()
    out = book.outline()
    toc = [{"id": e["id"], "section": sec, "depth": e["depth"], "title": e["title"],
            "href": e["href"], "type": e.get("type")}
           for sec, ents in out["primary"].items() for e in ents]
    schema = {d: {"prop": v[0], "multi": v[2], "choices": v[3], "hint": v[4]}
              for d, v in EM_PROPERTY_FIELDS.items()}
    return {"loaded": True, "name": sess.name, "mode": sess.mode, "info": info, "toc": toc,
            "sources": out["sources"], "schema": schema,
            "certifier": {d: {"prop": v[0]} for d, v in EM_CERTIFIER_FIELDS.items()}}


def _make_web_handler():
    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "epub-meta-web"

        def log_message(self, *a):
            pass

        # -- helpers
        def _send(self, code, body, ctype, headers=None):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code=200):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

        def _fail(self, msg, code=400):
            self._json({"error": msg}, code)

        def _guard(self):
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
            if host not in ("127.0.0.1", "localhost"):
                self._fail("Forbidden host.", 403)
                return False
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            tok = self.headers.get("X-Token") or (q.get("t") or [""])[0]
            if not secrets.compare_digest(tok.encode("utf-8", "replace"), self.server.token.encode()):
                self._fail("Forbidden.", 403)
                return False
            return True

        def _body(self, limit):
            n = int(self.headers.get("Content-Length") or 0)
            if n < 0 or n > limit:
                raise EpubMetaError("File too large (limit %d MB)." % (limit // (1024 * 1024)))
            return self.rfile.read(n)

        # -- routes
        def do_GET(self):
            route = urllib.parse.urlparse(self.path).path
            if route == "/":
                if not self._guard():
                    return
                page = WEB_HTML.replace("__TOKEN__", self.server.token)
                return self._send(200, page.encode("utf-8"), "text/html; charset=utf-8",
                                  {"Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; "
                                   "style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'"})
            if not self._guard():
                return
            sess = self.server.sess
            try:
                if route == "/api/state":
                    with sess.lock:
                        return self._json(web_state(sess))
                if route == "/api/cover":
                    with sess.lock:
                        book = EpubMeta(sess.path)
                        name = book.get_cover_zip_path()
                        if not name:
                            return self._fail("No cover.", 404)
                        with zipfile.ZipFile(sess.path) as zf:
                            data = zf.read(name)
                    ext = os.path.splitext(name)[1].lower()
                    return self._send(200, data, EM_IMAGE_TYPES.get(ext, "application/octet-stream"))
                if route.startswith("/api/download/"):
                    tok = route.rsplit("/", 1)[1]
                    item = sess.downloads.get(tok)
                    if not item:
                        return self._fail("Download expired.", 404)
                    with open(item[0], "rb") as fh:
                        data = fh.read()
                    fname = urllib.parse.quote(item[1])
                    return self._send(200, data, "application/epub+zip",
                                      {"Content-Disposition": "attachment; filename*=UTF-8''" + fname})
            except EpubMetaError as exc:
                return self._fail(str(exc))
            self._fail("Not found.", 404)

        def do_POST(self):
            route = urllib.parse.urlparse(self.path).path
            if not self._guard():
                return
            sess = self.server.sess
            try:
                if route == "/api/upload":
                    data = self._body(400 * 1024 * 1024)
                    name = os.path.basename(urllib.parse.unquote(self.headers.get("X-Filename") or "book.epub"))
                    name = re.sub(r"[^\w .()-]", "_", name) or "book.epub"
                    if not name.lower().endswith(".epub"):
                        name += ".epub"
                    dest = os.path.join(sess.tmp, "up_%s_%s" % (secrets.token_hex(4), name))
                    with open(dest, "wb") as fh:
                        fh.write(data)
                    try:
                        EpubMeta(dest)
                    except Exception:
                        os.remove(dest)
                        raise
                    with sess.lock:
                        sess.path, sess.name, sess.mode = dest, name, "upload"
                        return self._json(web_state(sess))
                if route == "/api/quit":
                    self._json({"ok": True})
                    threading.Thread(target=self.server.shutdown, daemon=True).start()
                    return
                try:
                    req = json.loads(self._body(60 * 1024 * 1024) or b"{}")
                except ValueError:
                    raise EpubMetaError("Malformed request.")
                if route == "/api/command":
                    changes = web_clean_changes(req.get("changes") or {})
                    shell = req.get("shell") if req.get("shell") in ("bash", "powershell", "cmd") else "bash"
                    return self._json({"command": web_build_command(sess.name or "book.epub", changes, shell)})
                if route == "/api/save":
                    changes = web_clean_changes(req.get("changes") or {})
                    if not changes:
                        raise EpubMetaError("Nothing to save.")
                    if not sess.path:
                        raise EpubMetaError("No book is open.")
                    with sess.lock:
                        if req.get("mode") == "inplace":
                            if sess.mode != "file":
                                raise EpubMetaError("This book was uploaded; use 'Download edited copy'.")
                            _p, msgs = web_apply(sess.path, changes, out=None, backup=True)
                            return self._json({"saved": sess.path, "messages": msgs})
                        stem = os.path.splitext(sess.name)[0]
                        fname = stem + "-edited.epub"
                        out = os.path.join(sess.tmp, "dl_%s.epub" % secrets.token_hex(6))
                        _p, msgs = web_apply(sess.path, changes, out=out, backup=False)
                        tok = secrets.token_urlsafe(12)
                        sess.downloads[tok] = (out, fname)
                        return self._json({"download": "/api/download/" + tok, "filename": fname,
                                           "messages": msgs})
            except EpubMetaError as exc:
                return self._fail(str(exc))
            except Exception as exc:  # keep the server alive, show the reason in the page
                return self._fail("%s: %s" % (type(exc).__name__, exc), 500)
            self._fail("Not found.", 404)

    return Handler


def cmd_web(a):
    path = None
    if a.epub:
        path = os.path.abspath(a.epub)
        EpubMeta(path)  # fail early with a clear message if it is not an EPUB
    sess = _WebSession(path)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", a.port), _make_web_handler())
    srv.token = secrets.token_urlsafe(18)
    srv.sess = sess
    url = "http://127.0.0.1:%d/?t=%s" % (srv.server_address[1], srv.token)
    print("EPUB metadata editor is running at", url, flush=True)
    print("Only this computer can reach it. Press Ctrl+C (or use Quit in the page) to stop.", flush=True)
    if not a.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        shutil.rmtree(sess.tmp, ignore_errors=True)
        print("Stopped.", flush=True)


WEB_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EPUB metadata editor</title>
<style>
:root{
  --bg:#f6f5f2; --panel:#ffffff; --ink:#1c1b19; --muted:#6b6963; --line:#dedbd3;
  --accent:#2f5d50; --accent-ink:#ffffff; --accent-soft:#e3eee9; --warn:#8a5a00; --warn-bg:#fff4dc;
  --err:#a12622; --err-bg:#fde9e7; --chip:#ece9e1; --radius:10px;
  --mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;
}
@media (prefers-color-scheme:dark){
  :root{ --bg:#161614; --panel:#201f1d; --ink:#ecebe6; --muted:#a09d95; --line:#38362f;
    --accent:#6fb59f; --accent-ink:#0f1a16; --accent-soft:#22332d; --warn:#e8b64d; --warn-bg:#33290f;
    --err:#f09a95; --err-bg:#3a1a18; --chip:#302e29; }
}
*{box-sizing:border-box}
html,body{margin:0}
body{background:var(--bg);color:var(--ink);font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;padding-bottom:84px}
header{display:flex;gap:12px;align-items:center;flex-wrap:wrap;padding:14px 20px;background:var(--panel);border-bottom:1px solid var(--line);position:sticky;top:0;z-index:5}
header h1{font-size:17px;margin:0;font-weight:650}
.badge{font-size:12px;padding:2px 9px;border-radius:99px;background:var(--accent-soft);color:var(--accent);font-weight:600}
.fname{color:var(--muted);font-size:13px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:40vw}
.spacer{flex:1}
button,.btn{font:inherit;border:1px solid var(--line);background:var(--panel);color:var(--ink);padding:7px 14px;border-radius:8px;cursor:pointer}
button:hover,.btn:hover{border-color:var(--accent)}
button.primary{background:var(--accent);color:var(--accent-ink);border-color:var(--accent);font-weight:600}
button.primary:disabled{opacity:.45;cursor:not-allowed}
button.ghost{border-color:transparent;background:transparent;color:var(--muted)}
button.small{padding:3px 9px;font-size:13px}
button.danger:hover{border-color:var(--err);color:var(--err)}
.layout{display:grid;grid-template-columns:200px minmax(0,1fr);gap:20px;max-width:1100px;margin:20px auto;padding:0 20px}
nav.tabs{display:flex;flex-direction:column;gap:2px;position:sticky;top:78px;align-self:start}
nav.tabs button{text-align:left;border:0;background:transparent;padding:8px 12px;border-radius:8px;color:var(--muted)}
nav.tabs button.on{background:var(--accent-soft);color:var(--accent);font-weight:600}
nav.tabs .dot{display:inline-block;width:7px;height:7px;border-radius:50%;background:var(--accent);margin-left:6px;vertical-align:middle}
main{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:22px 24px;min-height:300px}
main h2{margin:0 0 4px;font-size:18px}
main .lead{margin:0 0 18px;color:var(--muted);font-size:13.5px}
.field{margin-bottom:16px}
.field>label{display:block;font-weight:600;font-size:13.5px;margin-bottom:5px}
.hint{color:var(--muted);font-size:12.5px;margin-top:4px}
input[type=text],input[type=number],input:not([type]),textarea,select{width:100%;font:inherit;color:var(--ink);background:var(--bg);border:1px solid var(--line);border-radius:8px;padding:8px 10px}
input:focus,textarea:focus,select:focus{outline:2px solid var(--accent);outline-offset:-1px;border-color:transparent}
textarea{resize:vertical}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.row{display:flex;gap:8px;align-items:center;margin-bottom:7px}
.row input,.row select{flex:1;min-width:0}
.row .tag{font-size:11px;color:var(--muted);width:44px;flex:none}
.row.people input:nth-child(1){flex:2}
.tags{display:flex;flex-wrap:wrap;gap:6px;border:1px solid var(--line);border-radius:8px;padding:6px;background:var(--bg)}
.tags:focus-within{outline:2px solid var(--accent);outline-offset:-1px}
.tags input{flex:1;min-width:140px;border:0;background:transparent;padding:3px 4px}
.tags input:focus{outline:none}
.chip{background:var(--chip);border-radius:99px;padding:2px 4px 2px 11px;font-size:13px;display:inline-flex;align-items:center;gap:4px}
.chip button{border:0;background:transparent;padding:0 6px;color:var(--muted);font-size:15px;line-height:1}
.note{padding:9px 12px;border-radius:8px;background:var(--warn-bg);color:var(--warn);font-size:13px;margin-bottom:16px}
.note.err{background:var(--err-bg);color:var(--err)}
fieldset{border:0;margin:0;padding:0;min-width:0}
fieldset:disabled{opacity:.45}
.cover{display:flex;gap:20px;align-items:flex-start;flex-wrap:wrap}
.cover img{max-width:180px;max-height:260px;border:1px solid var(--line);border-radius:6px;background:var(--bg)}
.dropzone{border:2px dashed var(--line);border-radius:var(--radius);padding:60px 20px;text-align:center;color:var(--muted)}
.dropzone.over{border-color:var(--accent);background:var(--accent-soft)}
.toc-row{display:flex;gap:8px;align-items:center;margin-bottom:6px}
.toc-row input[type=text]{flex:1}
.toc-row .href{color:var(--muted);font-size:12px;font-family:var(--mono);max-width:190px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.toc-row.gone input[type=text]{text-decoration:line-through;opacity:.5}
.toc-sec{margin:20px 0 8px;font-size:12px;letter-spacing:.06em;text-transform:uppercase;color:var(--muted)}
.chg{border-left:3px solid var(--accent);padding-left:10px}
.bar{position:fixed;left:0;right:0;bottom:0;background:var(--panel);border-top:1px solid var(--line);padding:12px 20px;display:flex;gap:10px;align-items:center;flex-wrap:wrap;z-index:6}
.bar .count{color:var(--muted);font-size:13.5px}
.drawer{position:fixed;left:0;right:0;bottom:61px;background:var(--panel);border-top:1px solid var(--line);padding:14px 20px;z-index:5;max-height:46vh;overflow:auto;box-shadow:0 -8px 24px rgba(0,0,0,.12)}
.drawer pre{margin:8px 0;padding:12px;background:var(--bg);border:1px solid var(--line);border-radius:8px;font:12.5px/1.5 var(--mono);white-space:pre-wrap;word-break:break-all}
.toasts{position:fixed;right:16px;bottom:78px;display:flex;flex-direction:column;gap:8px;z-index:9;max-width:min(440px,90vw)}
.toast{padding:10px 14px;border-radius:8px;background:var(--ink);color:var(--bg);font-size:13.5px;box-shadow:0 6px 20px rgba(0,0,0,.25);white-space:pre-wrap}
.toast.err{background:var(--err);color:#fff}
.toast.warn{background:var(--warn);color:#fff}
.hidden{display:none!important}
@media(max-width:760px){
  .layout{grid-template-columns:1fr}
  nav.tabs{flex-direction:row;overflow-x:auto;position:static}
  nav.tabs button{white-space:nowrap}
  .grid2{grid-template-columns:1fr}
  main{padding:16px}
}
</style>
</head>
<body>
<header>
  <h1>EPUB metadata editor</h1>
  <span class="badge hidden" id="ver"></span>
  <span class="fname" id="fname"></span>
  <span class="spacer"></span>
  <button id="openBtn" type="button">Open another EPUB…</button>
  <input id="openInput" type="file" accept=".epub,application/epub+zip" class="hidden">
  <button id="quitBtn" type="button" class="ghost" title="Stop the local server">Quit</button>
</header>

<div class="layout" id="layout">
  <nav class="tabs" id="tabs"></nav>
  <main id="pane"></main>
</div>

<div class="drawer hidden" id="drawer">
  <div style="display:flex;gap:10px;align-items:center;flex-wrap:wrap">
    <strong>Equivalent command</strong>
    <select id="shell" style="width:auto">
      <option value="bash">bash / zsh</option>
      <option value="powershell">PowerShell</option>
      <option value="cmd">Windows cmd</option>
    </select>
    <span class="spacer"></span>
    <button type="button" class="small" id="copyCmd">Copy</button>
    <button type="button" class="small" id="dlCmd">Download script</button>
    <button type="button" class="small ghost" id="closeDrawer">Close</button>
  </div>
  <pre id="cmdText"></pre>
  <div class="hint">Runs the same edits from a terminal. The cover file name is a placeholder: put your image next to the book or adjust the path.</div>
</div>

<div class="bar" id="bar">
  <button class="primary" id="saveBtn" type="button">Save to file</button>
  <button id="dlBtn" type="button">Download edited copy</button>
  <button id="cmdBtn" type="button">Show command</button>
  <span class="count" id="count"></span>
  <span class="spacer"></span>
  <button id="resetBtn" type="button" class="ghost">Discard changes</button>
</div>
<div class="toasts" id="toasts"></div>

<script>
"use strict";
const TOKEN = "__TOKEN__";
let S = null;      // server state
let V = {};        // current form values
let V0 = {};       // values as loaded
let current = "basics";

const ROLES = [["aut","Author"],["trl","Translator"],["edt","Editor"],["ill","Illustrator"],["pbl","Publisher"],
  ["cov","Cover designer"],["cre","Creator"],["ctb","Contributor"],["adp","Adapter"],["aft","Afterword"],
  ["aui","Foreword"],["pht","Photographer"],["nrt","Narrator"],["com","Compiler"],["prt","Printer"],["bkp","Book producer"]];
const SCHEMES = ["isbn","doi","uuid","issn","asin","uri","oclc","lccn"];
const A11Y_FEATURES = ["alternativeText","annotations","bookmarks","braille","captions","ChemML","describedMath","displayTransformability","highContrastDisplay","index","largePrint","latex","longDescription","MathML","none","printPageNumbers","readingOrder","rubyAnnotations","signLanguage","structuralNavigation","synchronizedAudioText","tableOfContents","taggedPDF","tactileGraphic","tactileObject","timingControl","transcript","ttsMarkup","unknown","unlocked"];
const HAZARDS = ["none","flashing","noFlashingHazard","motionSimulation","noMotionSimulationHazard","sound","noSoundHazard","unknown","unknownFlashingHazard","unknownMotionSimulationHazard","unknownSoundHazard"];
const ACCESS_MODES = ["textual","visual","auditory","tactile","chartOnVisual","chemOnVisual","diagramOnVisual","mathOnVisual","musicOnVisual","textOnVisual","colorDependent"];
const TYPES = ["Novel","Short stories","Non-fiction","Poetry","Textbook","Comic","Manual","Magazine"];
const FORMATS = ["application/epub+zip"];

/* ---------- tiny DOM helper ---------- */
function h(tag, attrs, ...kids){
  const e = document.createElement(tag);
  for (const [k,v] of Object.entries(attrs || {})){
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (v === true) e.setAttribute(k, "");
    else e.setAttribute(k, v);
  }
  for (const kid of kids.flat(3)){
    if (kid == null || kid === false) continue;
    e.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return e;
}
const $ = (s) => document.querySelector(s);
async function api(path, opts = {}){
  const r = await fetch(path, {...opts, headers: {"X-Token": TOKEN, ...(opts.headers || {})}});
  const t = await r.text();
  let j; try { j = JSON.parse(t); } catch { j = {error: t}; }
  if (!r.ok) throw new Error(j.error || ("HTTP " + r.status));
  return j;
}
function toast(msg, kind = "", ms = 5200){
  const t = h("div", {class: "toast " + kind}, msg);
  $("#toasts").append(t);
  setTimeout(() => t.remove(), ms);
}
const clone = (x) => JSON.parse(JSON.stringify(x));
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const isV3 = () => S && S.info.version === "3";

/* ---------- widgets ---------- */
let dlCount = 0;
function datalist(options){
  const id = "dl" + (++dlCount);
  const dl = h("datalist", {id}, options.map(o => Array.isArray(o) ? h("option", {value:o[0]}, o[1]) : h("option", {value:o})));
  return [id, dl];
}
function textIn(k, o = {}){
  const e = h(o.area ? "textarea" : "input", {type: o.area ? null : (o.type || "text"), rows: o.area ? 5 : null,
    placeholder: o.placeholder || "", step: o.step, min: o.min, max: o.max, list: o.list});
  e.value = V[k] ?? "";
  e.addEventListener("input", () => { V[k] = e.value; refresh(); });
  return e;
}
function selIn(k, opts){
  const e = h("select", {}, opts.map(([v, l]) => h("option", {value: v}, l)));
  e.value = V[k] ?? "";
  e.addEventListener("change", () => { V[k] = e.value; refresh(); });
  return e;
}
function checkIn(k, label){
  const c = h("input", {type: "checkbox"});
  c.checked = !!V[k];
  c.addEventListener("change", () => { V[k] = c.checked; refresh(); });
  return h("label", {style: "display:flex;gap:8px;align-items:center;font-weight:400"}, c, label);
}
function field(label, widget, hint, cls = ""){
  return h("div", {class: "field " + cls}, label ? h("label", {}, label) : null, widget, hint ? h("div", {class: "hint"}, hint) : null);
}
function tags(k, suggest = [], placeholder = "type and press Enter", store = V){
  const wrap = h("div", {class: "tags"});
  const [id, dl] = datalist(suggest);
  const input = h("input", {type: "text", placeholder, list: id});
  const get = () => store[k];
  const set = (a) => { store[k] = a; refresh(); };
  function draw(){
    wrap.querySelectorAll(".chip").forEach(c => c.remove());
    get().forEach((t, i) => wrap.insertBefore(
      h("span", {class: "chip"}, t, h("button", {type: "button", title: "remove", onclick: () => { const a = get().slice(); a.splice(i, 1); set(a); draw(); }}, "×")), input));
  }
  function add(raw){
    const parts = raw.split(/\n/).map(s => s.trim()).filter(Boolean);
    if (!parts.length) return;
    set([...get(), ...parts.filter(p => !get().includes(p))]);
    input.value = ""; draw();
  }
  input.addEventListener("keydown", e => {
    if (e.key === "Enter"){ e.preventDefault(); add(input.value); }
    else if (e.key === "Backspace" && !input.value && get().length){ const a = get().slice(); a.pop(); set(a); draw(); }
  });
  input.addEventListener("blur", () => add(input.value));
  input.addEventListener("paste", e => {
    const t = (e.clipboardData || window.clipboardData).getData("text");
    if (t.includes("\n")){ e.preventDefault(); add(t); }
  });
  wrap.append(input, dl);
  draw();
  return wrap;
}
function listRows(k, o = {}){
  const box = h("div");
  function draw(){
    box.replaceChildren();
    V[k].forEach((val, i) => {
      const inp = h("input", {type: "text", placeholder: o.placeholder || ""});
      inp.value = val;
      inp.addEventListener("input", () => { V[k][i] = inp.value; refresh(); });
      box.append(h("div", {class: "row"},
        o.labels ? h("span", {class: "tag"}, i === 0 ? o.labels[0] : o.labels[1]) : null, inp,
        h("button", {type: "button", class: "small danger", title: "remove", onclick: () => { V[k].splice(i, 1); draw(); refresh(); }}, "−")));
    });
    box.append(h("button", {type: "button", class: "small", onclick: () => { V[k].push(""); draw(); box.querySelector(".row:last-of-type input").focus(); }}, "+ add"));
  }
  draw();
  return box;
}
function rowsWidget(k, cols, newRow, o = {}){
  const box = h("div");
  function draw(){
    box.replaceChildren();
    V[k].forEach((row, i) => {
      const r = h("div", {class: "row " + (o.cls || "")});
      cols.forEach(c => {
        let inp;
        if (c.select){ inp = h("select", {}, c.select.map(([v, l]) => h("option", {value: v}, l))); }
        else { const [id, dl] = c.list ? datalist(c.list) : [null, null]; inp = h("input", {type: "text", placeholder: c.ph || "", list: id}); if (dl) r.append(dl); }
        inp.value = row[c.key] ?? "";
        inp.addEventListener("input", () => { row[c.key] = inp.value; refresh(); });
        inp.addEventListener("change", () => { row[c.key] = inp.value; refresh(); });
        r.append(inp);
      });
      r.append(h("button", {type: "button", class: "small danger", title: "remove", onclick: () => { V[k].splice(i, 1); draw(); refresh(); }}, "−"));
      box.append(r);
    });
    box.append(h("button", {type: "button", class: "small", onclick: () => { V[k].push(newRow()); draw(); refresh(); }}, "+ add"));
  }
  draw();
  return box;
}

/* ---------- loading ---------- */
const personRow = (p) => ({name: p.name || "", file_as: p.file_as || "", role: p.role || ""});
function idRow(x){
  const urn = /^urn:/i.test(x.value);
  return {scheme: urn ? "" : (x.scheme || ""), value: x.value};
}
function initValues(){
  const i = S.info, p = i.properties || {};
  const arr = (x) => Array.isArray(x) ? x.slice() : (x ? [x] : []);
  V = {
    title: i.titles.slice(), subtitle: i.subtitle || "", title_sort: i.title_sort || "", language: i.language.slice(),
    date: i.date || "", date_event: (i.dates[0] && i.dates[0].event) || "",
    author: i.authors.map(personRow), contributor: i.contributors.map(personRow),
    identifier: i.identifiers.filter(x => !x.unique).map(idRow),
    unique_id: (i.identifiers.find(x => x.unique) || {}).value || "",
    publisher: i.publisher || "", rights: i.rights || "", description: i.description || "",
    subject: i.subjects.slice(), type: i.types.slice(), source: i.sources.slice(), relation: i.relations.slice(),
    coverage: i.coverage.slice(), format: i.formats.slice(),
    series: (i.series && i.series.name) || "", series_index: (i.series && i.series.index != null) ? String(i.series.index) : "",
    rating: i.rating == null ? "" : String(i.rating), timestamp: i.timestamp || "",
    direction: i.direction || "", modified: "", keep_modified: false, sync_content_language: false,
    meta: i.other_meta.map((m, n) => ({id: n, name: m.name, value: m.value == null ? "" : String(m.value)})),
    user: Object.fromEntries(Object.entries(i.user_metadata || {}).map(([c, d]) =>
      [c, Array.isArray(d.value) ? d.value.slice() : (d.value == null ? "" : String(d.value))])),
    tocTitles: {}, tocRemoved: [], newLandmarks: [], newGuides: [], cover: null,
  };
  for (const [dest, d] of Object.entries(S.schema)) V[dest] = d.multi ? arr(p[dest]) : (p[dest] || "");
  for (const dest of Object.keys(S.certifier)) V[dest] = p[dest] || "";
  V0 = clone(V);
}
async function loadState(keepTab){
  S = await api("/api/state");
  if (S.loaded){ initValues(); if (!keepTab) current = "basics"; }
  render();
}

/* ---------- diff -> changes ---------- */
function personSpec(r){
  const parts = [r.name.trim(), r.file_as.trim(), r.role.trim()];
  while (parts.length > 1 && parts[parts.length - 1] === "") parts.pop();
  return parts.join("|");
}
const idSpec = (r) => r.scheme.trim() ? r.scheme.trim() + ":" + r.value.trim() : r.value.trim();
function collect(){
  if (!S || !S.loaded) return {};
  const c = {}, v3 = isV3();
  const simple = ["subtitle","title_sort","date","publisher","rights","description","series","series_index","rating","timestamp","unique_id"];
  const lists = ["title","language","subject","type","source","relation","coverage","format"];
  const v3only = {subtitle:1};
  for (const k of simple) if (V[k] !== V0[k] && (v3 || !v3only[k])) c[k] = V[k];
  if (!v3 && V.date_event !== V0.date_event) c.date_event = V.date_event;
  for (const k of lists){
    const cur = V[k].map(s => s.trim()).filter(Boolean), old = V0[k].map(s => s.trim()).filter(Boolean);
    if (!same(cur, old)) c[k] = cur;
  }
  for (const k of ["author","contributor"]){
    const cur = V[k].filter(r => r.name.trim());
    if (!same(cur, V0[k].filter(r => r.name.trim()))) c[k] = cur.map(personSpec);
  }
  const ids = V.identifier.filter(r => r.value.trim());
  if (!same(ids, V0.identifier.filter(r => r.value.trim()))) c.identifier = ids.map(idSpec);
  if (v3){
    if (V.direction !== V0.direction) c.direction = V.direction || "default";
    if (V.modified.trim()) c.modified = V.modified.trim();
    for (const [dest, d] of Object.entries(S.schema)){
      if (d.multi){
        const cur = V[dest].map(s => s.trim()).filter(Boolean), old = V0[dest].map(s => s.trim()).filter(Boolean);
        if (!same(cur, old)) c[dest] = cur;
      } else if (V[dest] !== V0[dest]) c[dest] = V[dest];
    }
    for (const dest of Object.keys(S.certifier)) if (V[dest] !== V0[dest]) c[dest] = V[dest];
  }
  if (V.keep_modified && v3) c.keep_modified = true;
  if (V.sync_content_language) c.sync_content_language = true;
  // other meta entries
  const add = [], rem = [];
  for (const o of V0.meta){
    const now = V.meta.find(r => r.id === o.id);
    if (!now || now.name.trim() !== o.name || now.value !== o.value) rem.push(o.name + "=" + o.value);
  }
  for (const r of V.meta){
    const o = V0.meta.find(x => x.id === r.id);
    if (r.name.trim() && (!o || o.name !== r.name.trim() || o.value !== r.value)) add.push(r.name.trim() + "=" + r.value);
  }
  if (add.length) c.add_meta = add;
  if (rem.length) c.remove_meta = rem;
  const um = [];
  for (const [col, val] of Object.entries(V.user)) if (!same(val, V0.user[col])) um.push(col + "=" + (Array.isArray(val) ? val.join(", ") : val));
  if (um.length) c.user_meta = um;
  if (V.cover) { c.cover_name = V.cover.name; c.cover_b64 = V.cover.b64; }
  // table of contents
  const ren = [], rm = V.tocRemoved.slice();
  for (const e of S.toc){
    const t = V.tocTitles[e.id];
    if (t !== undefined && t.trim() && t.trim() !== e.title && !rm.includes(e.id)) ren.push(e.id + "=" + t.trim());
  }
  if (ren.length) c.rename = ren;
  if (rm.length) c.remove = rm;
  const lm = V.newLandmarks.filter(r => r.type.trim() && r.title.trim() && r.href.trim()).map(r => [r.type, r.title, r.href].map(s => s.trim()).join("|"));
  const gd = V.newGuides.filter(r => r.type.trim() && r.title.trim() && r.href.trim()).map(r => [r.type, r.title, r.href].map(s => s.trim()).join("|"));
  if (lm.length) c.add_landmark = lm;
  if (gd.length) c.add_guide = gd;
  return c;
}
const countChanges = (c) => Object.keys(c).filter(k => k !== "cover_b64" && k !== "cover_name").length + (c.cover_name ? 1 : 0);

/* ---------- panes ---------- */
function v3Note(){ return isV3() ? null : h("div", {class: "note"}, "This is an EPUB 2 book. EPUB 3-only fields on this page are shown but cannot be saved."); }
function wrapV3(...kids){ return h("fieldset", {disabled: !isV3()}, kids); }

function paneBasics(){
  return [
    h("h2", {}, "Basics"), h("p", {class: "lead"}, "Title, language and date."),
    field("Title(s)", listRows("title", {labels: ["main", "also"], placeholder: "Title"}), "The first row is the book’s main title."),
    isV3() ? field("Subtitle", textIn("subtitle"), "Stored as title-type “subtitle”. Leave empty to remove it.") : null,
    field("Title sort name", textIn("title_sort"), "How libraries sort the book, e.g. “Hobbit, The”."),
    field("Language(s)", listRows("language", {labels: ["main", "also"], placeholder: "en, fr-CA, de …"}), "BCP 47 codes. The first row is the main language."),
    field("", checkIn("sync_content_language", "Also write the language into every chapter file (xml:lang / lang)"), "Tick this after changing the main language so the text agrees with the metadata."),
    h("div", {class: "grid2"},
      field("Publication date", textIn("date", {placeholder: "2024-05-01"}), "Year, or full date YYYY-MM-DD."),
      isV3() ? null : field("Date event", selIn("date_event", [["", "(none)"], ["publication", "publication"], ["creation", "creation"], ["modification", "modification"]]), "EPUB 2 only (opf:event).")),
  ];
}
function panePeople(){
  const roleList = ROLES.map(([c, l]) => [c, c + " – " + l]);
  const cols = [{key: "name", ph: "Name"}, {key: "file_as", ph: "File as (Doe, Jane)"}, {key: "role", ph: "role", list: roleList}];
  return [
    h("h2", {}, "People"), h("p", {class: "lead"}, "Authors and other contributors. “File as” is the sort form; role is a MARC code."),
    field("Authors", rowsWidget("author", cols, () => ({name: "", file_as: "", role: "aut"}), {cls: "people"}), "Leave role empty to get the default “aut”."),
    field("Contributors", rowsWidget("contributor", cols, () => ({name: "", file_as: "", role: "trl"}), {cls: "people"}), "Translators, editors, illustrators…"),
  ];
}
function paneIds(){
  return [
    h("h2", {}, "Identifiers & series"), h("p", {class: "lead"}, "ISBNs and other IDs, plus the series the book belongs to."),
    field("Other identifiers", rowsWidget("identifier", [{key: "scheme", ph: "isbn / doi / uuid", list: SCHEMES}, {key: "value", ph: "value"}], () => ({scheme: "isbn", value: ""})),
      "Replaces every identifier except the unique one below."),
    h("div", {class: "note"}, "Unique identifier: this is the book’s identity. Some readers will treat the book as new if you change it."),
    field("Unique identifier", textIn("unique_id"), "e.g. urn:uuid:… or isbn:978…"),
    h("div", {class: "grid2"},
      field("Series", textIn("series"), "Written in both EPUB 3 and Calibre form."),
      field("Number in series", textIn("series_index", {placeholder: "1, 2, 2.5 …"}))),
  ];
}
function paneAbout(){
  return [
    h("h2", {}, "Description"), h("p", {class: "lead"}, "Publisher, blurb, subjects and the other Dublin Core fields."),
    h("div", {class: "grid2"}, field("Publisher", textIn("publisher")), field("Rights", textIn("rights"), "e.g. © 2024 Jane Doe")),
    field("Description", textIn("description", {area: true}), "Plain text blurb."),
    field("Subjects", tags("subject", [], "genre, topic … press Enter"), ""),
    h("div", {class: "grid2"},
      field("Type", tags("type", TYPES), ""), field("Format", tags("format", FORMATS), "")),
    field("Source", listRows("source", {placeholder: "e.g. the original edition"})),
    field("Relation", listRows("relation", {placeholder: "e.g. Sequel to …"})),
    field("Coverage", listRows("coverage", {placeholder: "place or period"})),
  ];
}
function paneCover(){
  const img = h("img", {alt: "cover", src: S.info.cover ? "/api/cover?t=" + TOKEN + "&r=" + Date.now() : ""});
  if (!S.info.cover) img.classList.add("hidden");
  const file = h("input", {type: "file", accept: "image/jpeg,image/png,image/gif,image/svg+xml,image/webp"});
  file.addEventListener("change", () => {
    const f = file.files[0]; if (!f) return;
    const rd = new FileReader();
    rd.onload = () => {
      V.cover = {name: f.name, b64: String(rd.result).split(",")[1]};
      img.src = rd.result; img.classList.remove("hidden"); refresh();
    };
    rd.readAsDataURL(f);
  });
  return [
    h("h2", {}, "Cover"), h("p", {class: "lead"}, S.info.cover ? "Current file: " + S.info.cover : "This book has no cover image yet."),
    h("div", {class: "cover"}, img, h("div", {}, field("Replace the cover", file, "JPG, PNG, GIF, SVG or WebP."),
      V.cover ? h("button", {type: "button", class: "small", onclick: () => { V.cover = null; render(); }}, "Keep the old cover") : null)),
  ];
}
function paneA11y(){
  const sch = S.schema, hint = (d) => sch[d] ? sch[d].hint : "";
  return [
    h("h2", {}, "Accessibility"), h("p", {class: "lead"}, "EPUB Accessibility metadata (schema.org / a11y vocabulary)."), v3Note(),
    wrapV3(
      field("Conformance", listRows("conforms_to", {placeholder: "EPUB Accessibility 1.1 - WCAG 2.1 Level AA"}), "dcterms:conformsTo"),
      field("Access modes", tags("access_mode", ACCESS_MODES), "How the content can be perceived."),
      field("Sufficient access modes", tags("access_mode_sufficient", ["textual","visual","textual,visual","auditory"]), "A combination that is enough on its own, e.g. “textual,visual”."),
      field("Accessibility features", tags("a11y_feature", A11Y_FEATURES), ""),
      field("Hazards", tags("a11y_hazard", HAZARDS), ""),
      field("Summary", textIn("a11y_summary", {area: true}), "Human-readable accessibility summary."),
      h("div", {class: "grid2"},
        field("Certified by", listRows("certified_by", {placeholder: "organisation"}), ""),
        h("div", {}, field("Certifier credential", textIn("certifier_credential"), "Needs “Certified by”."), field("Certifier report URL", textIn("certifier_report"), ""))))
  ];
}
function paneLayout(){
  return [
    h("h2", {}, "Layout & reading"), h("p", {class: "lead"}, "Reading direction, fixed-layout settings and the modified date."), v3Note(),
    wrapV3(
      field("Reading direction", selIn("direction", [["", "default"], ["ltr", "left to right"], ["rtl", "right to left"]]), "Use right to left for Arabic, Hebrew and manga."),
      h("div", {class: "grid2"},
        field("Layout", selIn("layout", [["", "(not set)"], ["reflowable", "reflowable"], ["pre-paginated", "fixed layout (pre-paginated)"]])),
        field("Orientation", selIn("orientation", [["", "(not set)"], ["auto", "auto"], ["landscape", "landscape"], ["portrait", "portrait"]]))),
      field("Spread", selIn("spread", [["", "(not set)"], ["none", "none"], ["landscape", "landscape"], ["portrait", "portrait"], ["both", "both"], ["auto", "auto"]])),
      h("div", {class: "field"},
        h("label", {}, "Modified date"),
        h("div", {class: "row"}, textIn("modified", {placeholder: "now  or  2024-01-01T00:00:00Z"}),
          h("button", {type: "button", class: "small", onclick: () => { V.modified = "now"; render(); refresh(); }}, "now")),
        h("div", {class: "hint"}, "Currently " + (S.info.modified || "not set") + ". Normally refreshed automatically on save."),
        checkIn("keep_modified", "Don’t refresh the modified date on save"))),
  ];
}
function paneCalibre(){
  const cols = Object.keys(V.user);
  return [
    h("h2", {}, "Calibre"), h("p", {class: "lead"}, "Rating, timestamp and custom columns."),
    h("div", {class: "grid2"},
      field("Rating (0–5 stars)", textIn("rating", {type: "number", step: "0.5", min: "0", max: "5"}), "Half stars allowed."),
      field("Timestamp", textIn("timestamp", {placeholder: "2024-01-02T03:04:05+00:00"}), "calibre:timestamp")),
    h("h3", {style: "margin:22px 0 10px;font-size:15px"}, "Custom columns"),
    cols.length ? cols.map(col => {
      const d = S.info.user_metadata[col];
      const w = Array.isArray(V.user[col])
        ? tags(col, [], "type and press Enter", V.user)
        : (() => { const e = h("input", {type: "text"}); e.value = V.user[col]; e.addEventListener("input", () => { V.user[col] = e.value; refresh(); }); return e; })();
      return field(col + (d.name ? " (" + d.name + ")" : ""), w, d.datatype ? "type: " + d.datatype : "");
    }) : h("div", {class: "hint"}, "This book has no Calibre custom columns. (Columns can only be edited, not created, because their definition lives in Calibre.)"),
  ];
}
function paneMeta(){
  return [
    h("h2", {}, "Other metadata"), h("p", {class: "lead"}, "Any other <meta> entries in the book. Edit values, remove rows or add your own (name = value)."),
    field("", rowsWidget("meta", [{key: "name", ph: "name or property"}, {key: "value", ph: "value"}], () => ({id: -1 - (V.meta.length + Math.random()), name: "", value: ""})), ""),
  ];
}
function paneToc(){
  const secs = {};
  S.toc.forEach(e => (secs[e.section] = secs[e.section] || []).push(e));
  const out = [h("h2", {}, "Contents"),
    h("p", {class: "lead"}, S.sources.length ? "Sources: " + S.sources.join(" + ") + ". Renames and removals are applied to the nav and the NCX together." : "This book has no table of contents.")];
  const names = {toc: "Table of contents", landmarks: "Landmarks", "page-list": "Page list", guide: "Guide (EPUB 2)"};
  for (const [sec, ents] of Object.entries(secs)){
    out.push(h("div", {class: "toc-sec"}, names[sec] || sec));
    ents.forEach(e => {
      const gone = V.tocRemoved.includes(e.id);
      const inp = h("input", {type: "text"});
      inp.value = V.tocTitles[e.id] !== undefined ? V.tocTitles[e.id] : e.title;
      inp.addEventListener("input", () => { V.tocTitles[e.id] = inp.value; refresh(); });
      out.push(h("div", {class: "toc-row" + (gone ? " gone" : ""), style: "padding-left:" + (e.depth * 22) + "px"},
        inp, h("span", {class: "href", title: e.href}, (e.type ? "<" + e.type + "> " : "") + e.href),
        h("button", {type: "button", class: "small " + (gone ? "" : "danger"), onclick: () => {
          const i = V.tocRemoved.indexOf(e.id); if (i >= 0) V.tocRemoved.splice(i, 1); else V.tocRemoved.push(e.id); render(); refresh();
        }}, gone ? "undo" : "remove")));
    });
  }
  const trio = [{key: "type", ph: "type (bodymatter)"}, {key: "title", ph: "title"}, {key: "href", ph: "href (ch1.xhtml#a)"}];
  if (isV3()) out.push(h("div", {class: "toc-sec"}, "Add landmark"), rowsWidget("newLandmarks", trio, () => ({type: "", title: "", href: ""})));
  out.push(h("div", {class: "toc-sec"}, "Add guide reference"), rowsWidget("newGuides", trio, () => ({type: "", title: "", href: ""})));
  out.push(h("div", {class: "hint", style: "margin-top:14px"}, "Removing an entry also removes the entries nested under it. Links (href) can’t be edited here."));
  return out;
}
const TABS = [
  ["basics", "Basics", paneBasics], ["people", "People", panePeople], ["ids", "Identifiers & series", paneIds],
  ["about", "Description", paneAbout], ["cover", "Cover", paneCover], ["a11y", "Accessibility", paneA11y],
  ["layout", "Layout & reading", paneLayout], ["calibre", "Calibre", paneCalibre], ["meta", "Other metadata", paneMeta],
  ["toc", "Contents", paneToc],
];

/* ---------- render ---------- */
function render(){
  const loaded = S && S.loaded;
  $("#bar").classList.toggle("hidden", !loaded);
  $("#ver").classList.toggle("hidden", !loaded);
  $("#fname").textContent = loaded ? S.name : "";
  if (!loaded){
    $("#tabs").replaceChildren();
    const dz = h("div", {class: "dropzone", id: "dz"}, h("p", {style: "font-size:17px;margin:0 0 10px;color:var(--ink)"}, "Drop an EPUB here"),
      h("p", {style: "margin:0 0 16px"}, "or"), h("button", {type: "button", class: "primary", onclick: () => $("#openInput").click()}, "Choose a file…"));
    dz.addEventListener("dragover", e => { e.preventDefault(); dz.classList.add("over"); });
    dz.addEventListener("dragleave", () => dz.classList.remove("over"));
    dz.addEventListener("drop", e => { e.preventDefault(); dz.classList.remove("over"); if (e.dataTransfer.files[0]) uploadFile(e.dataTransfer.files[0]); });
    $("#pane").replaceChildren(h("h2", {}, "Open a book"), h("p", {class: "lead"}, "Everything stays on this computer; nothing is sent over the internet."), dz);
    return;
  }
  $("#ver").textContent = "EPUB " + S.info.version;
  $("#saveBtn").classList.toggle("hidden", S.mode !== "file");
  const nav = $("#tabs"); nav.replaceChildren();
  for (const [id, label] of TABS){
    const b = h("button", {type: "button", class: id === current ? "on" : "", onclick: () => { current = id; render(); }}, label);
    nav.append(b);
  }
  const tab = TABS.find(t => t[0] === current) || TABS[0];
  $("#pane").replaceChildren(...tab[2]().flat(4).filter(Boolean));
  refresh();
}
let cmdTimer = null;
function refresh(){
  if (!S || !S.loaded) return;
  const c = collect(), n = countChanges(c);
  $("#count").textContent = n ? n + " change" + (n === 1 ? "" : "s") + " pending" : "No changes yet";
  $("#saveBtn").disabled = $("#dlBtn").disabled = !n;
  $("#resetBtn").classList.toggle("hidden", !n);
  const dirty = { basics: ["title","subtitle","title_sort","language","date","date_event","sync_content_language"], people: ["author","contributor"],
    ids: ["identifier","unique_id","series","series_index"], about: ["publisher","rights","description","subject","type","source","relation","coverage","format"],
    cover: ["cover_name"], a11y: ["conforms_to","access_mode","access_mode_sufficient","a11y_feature","a11y_hazard","a11y_summary","certified_by","certifier_credential","certifier_report"],
    layout: ["direction","layout","orientation","spread","modified","keep_modified"], calibre: ["rating","timestamp","user_meta"],
    meta: ["add_meta","remove_meta"], toc: ["rename","remove","add_landmark","add_guide"] };
  document.querySelectorAll("#tabs button").forEach((b, i) => {
    const id = TABS[i][0], on = dirty[id].some(k => k in c);
    b.querySelector(".dot")?.remove();
    if (on) b.append(h("span", {class: "dot"}));
  });
  if (!$("#drawer").classList.contains("hidden")){ clearTimeout(cmdTimer); cmdTimer = setTimeout(updateCommand, 250); }
}
async function updateCommand(){
  const c = collect(); delete c.cover_b64;
  try {
    const r = await api("/api/command", {method: "POST", body: JSON.stringify({changes: c, shell: $("#shell").value})});
    $("#cmdText").textContent = r.command || "(no changes yet)";
  } catch (e){ $("#cmdText").textContent = "Error: " + e.message; }
}

/* ---------- actions ---------- */
function validate(c){
  if (c.title && !c.title.length) return "A book needs at least one title.";
  if (c.language && !c.language.length) return "A book needs at least one language.";
  return null;
}
async function save(mode){
  const c = collect(), bad = validate(c);
  if (bad) return toast(bad, "err");
  try {
    const r = await api("/api/save", {method: "POST", body: JSON.stringify({changes: c, mode})});
    (r.messages || []).forEach(m => toast(m, "warn", 9000));
    if (mode === "download"){
      const a = h("a", {href: r.download + "?t=" + TOKEN, download: r.filename}); document.body.append(a); a.click(); a.remove();
      toast("Edited copy downloaded as " + r.filename);
    } else {
      toast("Saved. A backup was kept next to the book (.bak).");
      await loadState(true);
    }
  } catch (e){ toast(e.message, "err", 9000); }
}
async function uploadFile(f){
  try {
    toast("Opening " + f.name + "…");
    S = await api("/api/upload", {method: "POST", body: f, headers: {"X-Filename": encodeURIComponent(f.name)}});
    initValues(); current = "basics"; render();
  } catch (e){ toast(e.message, "err", 9000); }
}
$("#openBtn").addEventListener("click", () => $("#openInput").click());
$("#openInput").addEventListener("change", e => { if (e.target.files[0]) uploadFile(e.target.files[0]); e.target.value = ""; });
$("#saveBtn").addEventListener("click", () => save("inplace"));
$("#dlBtn").addEventListener("click", () => save("download"));
$("#resetBtn").addEventListener("click", () => { if (confirm("Discard all unsaved changes?")){ initValues(); render(); } });
$("#cmdBtn").addEventListener("click", () => { $("#drawer").classList.toggle("hidden"); updateCommand(); });
$("#closeDrawer").addEventListener("click", () => $("#drawer").classList.add("hidden"));
$("#shell").addEventListener("change", updateCommand);
$("#copyCmd").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("#cmdText").textContent); toast("Command copied"); }
  catch { const r = document.createRange(); r.selectNodeContents($("#cmdText")); getSelection().removeAllRanges(); getSelection().addRange(r); toast("Select-all done; press Ctrl+C"); }
});
$("#dlCmd").addEventListener("click", () => {
  const sh = $("#shell").value, ext = sh === "bash" ? "sh" : sh === "powershell" ? "ps1" : "bat";
  const head = sh === "bash" ? "#!/bin/sh\n" : "";
  const a = h("a", {href: URL.createObjectURL(new Blob([head + $("#cmdText").textContent + "\n"], {type: "text/plain"})), download: "epub_meta_edit." + ext});
  document.body.append(a); a.click(); a.remove();
});
$("#quitBtn").addEventListener("click", async () => {
  if (!confirm("Stop the local server? Unsaved changes will be lost.")) return;
  try { await api("/api/quit", {method: "POST"}); } catch {}
  document.body.innerHTML = "<p style='padding:40px;font:16px system-ui'>Server stopped. You can close this tab.</p>";
});
document.addEventListener("keydown", e => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s"){ e.preventDefault(); if (S && S.loaded && !$("#saveBtn").disabled) save(S.mode === "file" ? "inplace" : "download"); }
});
window.addEventListener("beforeunload", e => { if (S && S.loaded && countChanges(collect())){ e.preventDefault(); e.returnValue = ""; } });
loadState().catch(e => toast(e.message, "err", 12000));
</script>
</body>
</html>
"""


class EditError(Exception):
    """Something that stops the edit of one file; the message says what, in plain words."""


ZIP_PROBLEMS = (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError, zlib.error)
OPF_ROLE = "{http://www.idpf.org/2007/opf}role"
EPUB_TEXT_FIELDS = ("title", "publisher", "language", "description", "date", "rights")
PDF_KEYS = {"title": "/Title", "author": "/Author", "description": "/Subject", "subject": "/Keywords",
            "creator": "/Creator", "producer": "/Producer"}
METADATA_CLEARABLE = ("author", "publisher", "description", "date", "subject", "rights", "series", "isbn",
                      "creator", "producer", "title")
METADATA_HELP = r"""
metadata: see and change the details of EPUB and PDF files (title, author, publisher, cover ...).

Examples
    python booktools.py metadata "My Book.epub"                      # just show the details
    python booktools.py metadata "My Book.epub" --title "My Book" --author "Jane Doe"
    python booktools.py metadata Saga --series "The Saga" --publisher "Acme"   # every book in the folder
    python booktools.py metadata "My Book.epub" --cover cover.jpg    # new cover picture (or add one)
    python booktools.py metadata "My Book.epub" --edit               # asks for each detail, one by one
    python booktools.py metadata scan.pdf --title "Report 2026" --subject report --subject finance
    python booktools.py metadata "My Book.epub" --clear publisher    # remove a detail
    python booktools.py metadata "My Book.epub" --subtitle "A Tale" --title-sort "Tale, A"
    python booktools.py metadata "My Book.epub" --contributor "Marie Curie|Curie, Marie|trl"
    python booktools.py metadata "My Book.epub" --unique-id "isbn:9780000000002"
    python booktools.py metadata "My Book.epub" --json               # full dump
    python booktools.py metadata --web book.epub                     # browser form (needs lxml)
    python booktools.py toc book.epub                                # list / edit contents

With nothing to change the details are only shown. A change is saved in the same file, after a safety copy
named "file.epub.bak" is made next to it (--no-backup skips the copy; -o saves a changed copy elsewhere
instead). Text and layout are never touched, and pictures only when you ask for a new cover.

In PDFs: --description is the "Subject" of the PDF and --subject (repeatable) are its keywords;
--publisher, --date, --rights, --series, --isbn and --cover only exist in EPUBs and are skipped for PDFs.
--creator and --producer (the program that made the file) only exist in PDFs.
Locked PDFs are not changed (remove the lock first with unlock-pdfs); they can still be shown with --password.
"""
EDIT_FIELDS_EPUB = (("title", "Title"), ("author", "Author(s), separated by ;"), ("publisher", "Publisher"),
                    ("language", "Language code (en, fr ...)"), ("description", "Description"),
                    ("date", "Date"), ("subject", "Subjects, separated by ;"), ("rights", "Rights"),
                    ("series", "Series"), ("series_index", "Number in the series"), ("isbn", "ISBN"))
EDIT_FIELDS_PDF = (("title", "Title"), ("author", "Author"), ("description", "Subject"),
                   ("subject", "Keywords, separated by ;"), ("creator", "Created with"),
                   ("producer", "Producer"), ("language", "Language code (en, fr ...)"))
LIST_FIELDS = ("author", "subject")


def rewrite_zip(src, dst, changes=None, additions=None, drop=(), renames=None):
    """Copy a zip file to `dst`, with some members replaced (`changes`: {name: bytes}), added (`additions`),
    left out (`drop`) or stored under another name (`renames`: {old: new}; `changes` and `drop` use the old
    names). The mimetype member stays first and every other member keeps its date and storage. Members whose
    names climb out of the folder the book is unpacked into ("../x", "/x") are never copied; returns their names."""
    changes, additions, renames = changes or {}, additions or {}, renames or {}
    seen, unsafe = set(), []
    try:
        with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w") as out:
            infos = sorted(zin.infolist(), key=lambda i: i.filename != "mimetype")
            for info in infos:
                name = info.filename
                if name in seen or name in drop:
                    continue
                seen.add(name)
                if unsafe_member_name(name):
                    unsafe.append(name)
                    continue
                data = changes[name] if name in changes else zin.read(info)
                member = zipfile.ZipInfo(renames.get(name, name), date_time=info.date_time)
                member.external_attr = info.external_attr
                member.compress_type = zipfile.ZIP_STORED if name == "mimetype" else info.compress_type
                out.writestr(member, data)
            for name, data in additions.items():
                if name not in seen:
                    member = zipfile.ZipInfo(name, date_time=time.localtime()[:6])
                    member.external_attr = 0o644 << 16
                    member.compress_type = zipfile.ZIP_DEFLATED
                    out.writestr(member, data)
        return unsafe
    except OSError as exc:
        raise EditError(f"cannot save the new file: {explain_os_error(exc)}. Nothing was changed")
    except ZIP_PROBLEMS as exc:
        raise EditError(f"cannot read the book ({exc})")


def edit_destination(path, output, count):
    """(where the changed file goes, whether that is the file itself) for -o: a folder, or a file name."""
    if not output:
        return path, True
    if count == 1 and output.lower().endswith((".epub", ".pdf")):
        if os.path.splitext(output)[1].lower() != os.path.splitext(path)[1].lower():
            raise EditError(f"-o {output}: the name must end in {os.path.splitext(path)[1]} like the input")
        final = output
    else:
        final = os.path.join(output, os.path.basename(path))
    return (path, True) if same_file(final, path) else (final, False)


def prepare_destination(path, final, in_place, mode):
    """Make the folder of a copy and settle an existing copy; returns False when told not to overwrite."""
    if in_place:
        return True
    folder = os.path.dirname(os.path.abspath(final))
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError as exc:
        raise EditError(f"cannot create the folder {folder}: {exc.strerror or exc}")
    if os.path.exists(final):
        answer = ask_yes_no(f"{final} already exists. Overwrite?", False, mode)
        if answer is None:
            raise EditError(f"{final} already exists - choose another name with -o, or use -y to overwrite")
        return answer
    return True


def commit_edit(tmp, src, final, in_place, backup):
    """Put the finished temporary file in place; returns the name of the safety copy (or '')."""
    saved = ""
    if in_place:
        if backup:
            saved = src + ".bak"
            number = 2
            while os.path.exists(saved):
                saved = f"{src}.bak{number}"
                number += 1
            shutil.copy2(src, saved)
        os.replace(tmp, src)
    else:
        os.replace(tmp, final)
    return saved


# --------------------------------------------------------------------------- reading EPUB details

def epub_package(zf):
    """(opf path, opf bytes, opf root element) of an open EPUB."""
    try:
        container = parse_xml(zf.read("META-INF/container.xml"))
    except KeyError:
        raise EditError("not an EPUB: META-INF/container.xml is missing")
    except ET.ParseError as exc:
        raise EditError(f"the book's container.xml is damaged ({exc})")
    opf_path = next((unquote(e.get("full-path")) for e in container.iter()
                     if local(e.tag) == "rootfile" and e.get("full-path")), None)
    if not opf_path or opf_path not in zf.namelist():
        raise EditError("the book's package (.opf) file is missing")
    raw = zf.read(opf_path)
    try:
        return opf_path, raw, parse_xml(raw)
    except ET.ParseError as exc:
        raise EditError(f"the book's package (.opf) file is damaged ({exc})")


def picture_dimensions(data):
    """(width, height) of a JPEG or PNG from its header, or (0, 0)."""
    if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:2] == b"\xff\xd8":
        at = 2
        while at + 9 < len(data) and data[at] == 0xFF:
            marker = data[at + 1]
            if marker in (0xC0, 0xC1, 0xC2, 0xC3):
                return int.from_bytes(data[at + 7:at + 9], "big"), int.from_bytes(data[at + 5:at + 7], "big")
            at += 1 if marker == 0xFF else 2 + int.from_bytes(data[at + 2:at + 4], "big")
    return 0, 0


def first_page_picture(path):
    """(name, bytes, is it the cover already) of the first large JPEG or PNG in reading order, not looking at the
    cover page; None when there is none. In a book converted from a PDF that is the picture of page 1."""
    with zipfile.ZipFile(path) as zf:
        opf_path, _raw, root = epub_package(zf)
        base, names = posixpath.dirname(opf_path), set(zf.namelist())

        def inside(folder, href):
            return posixpath.normpath(posixpath.join(folder, unquote(href.split("#")[0])))

        items = {e.get("id"): e for e in root.iter() if local(e.tag) == "item" and e.get("href")}
        cover_ids = {e.get("content") for e in root.iter() if local(e.tag) == "meta" and e.get("name") == "cover"}
        current = {inside(base, e.get("href")) for i, e in items.items()
                if i in cover_ids or "cover-image" in (e.get("properties") or "").split()}
        cover_pages = {inside(base, e.get("href")) for e in root.iter()
                       if local(e.tag) == "reference" and e.get("type") == "cover" and e.get("href")}
        for ref in (e for e in root.iter() if local(e.tag) == "itemref"):
            item = items.get(ref.get("idref"))
            if item is None:
                continue
            page = inside(base, item.get("href"))
            if page in cover_pages or page not in names:
                continue
            text = zf.read(page).decode("utf-8", "replace")
            for match in re.finditer(r"""<(?:img|image)\b[^>]*?\s(?:src|xlink:href|href)\s*=\s*["']([^"']+)["']""",
                                     text, re.I):
                name = inside(posixpath.dirname(page), html.unescape(match.group(1)))
                if name not in names:
                    continue
                data = zf.read(name)
                if min(picture_dimensions(data)) >= 300:     # not a dot, rule or small logo
                    return name, data, name in current
    return None


def _plain(el):
    return " ".join("".join(el.itertext()).split())


def package_cover(root, opf_path="", zf=None):
    """The cover of an EPUB, read from its package element: (CoverChoice or None, manifest <item> or None).
    With the open zip `zf` the files are checked and the cover pages read; without it the manifest is trusted."""
    folder = posixpath.dirname(opf_path)
    manifest = next((c for c in root if local(c.tag) == "manifest"), None)
    meta = next((c for c in root if local(c.tag) == "metadata"), None)
    elements = {}
    for el in (manifest if manifest is not None else []):
        if local(el.tag) == "item" and el.get("id") and el.get("href") is not None:
            elements[el.get("id")] = el

    def full(href):
        return resolve_href(href or "", folder)[0]
    items = [(i, full(el.get("href")), el.get("media-type"), (el.get("properties") or "").split())
             for i, el in elements.items()]
    paths = {i: path for i, path, _m, _p in items}
    metas = [el.get("content") for el in (meta if meta is not None else [])
             if local(el.tag) == "meta" and el.get("name") == "cover" and el.get("content")]
    guide = next((c for c in root if local(c.tag) == "guide"), None)
    guide_path = next((full(r.get("href")) for r in (guide if guide is not None else [])
                       if local(r.tag) == "reference" and (r.get("type") or "").lower() == "cover" and r.get("href")), None)
    spine = next((c for c in root if local(c.tag) == "spine"), None)
    pages = [paths[r.get("idref")] for r in (spine if spine is not None else [])
             if local(r.tag) == "itemref" and r.get("idref") in elements
             and (elements[r.get("idref")].get("media-type") or "") in HTML_PAGE_TYPES]
    if zf is not None:
        names = set(zf.namelist())
        exists, read = names.__contains__, (lambda path: read_cover_markup(zf.read, path))
    else:
        exists, read = (lambda path: True), (lambda path: None)
    choice = find_cover(items, metas, guide_path, pages, read, exists)
    return choice, (elements.get(choice.id) if choice else None)


def epub_details(root, zf=None, opf_path=""):
    """The details of a book from its package element, as a dict."""
    meta = next((c for c in root if local(c.tag) == "metadata"), None)
    if meta is None:
        raise EditError("the book's package file has no <metadata> section")
    info = {k: [] for k in ("title", "author", "publisher", "language", "description", "date", "subject",
                            "rights", "isbn", "identifier", "other_people")}
    info.update(series="", series_index="", cover="", version=root.get("version", ""))
    roles, positions, collections, types = {}, {}, {}, {}
    for el in meta:
        if local(el.tag) != "meta":
            continue
        ref = (el.get("refines") or "").lstrip("#")
        prop = el.get("property")
        if prop == "role" and ref:
            roles[ref] = _plain(el)
        elif prop == "group-position" and ref:
            positions[ref] = _plain(el)
        elif prop == "collection-type" and ref:
            types[ref] = _plain(el)
        elif prop == "belongs-to-collection" and el.get("id"):
            collections[el.get("id")] = _plain(el)
        elif el.get("name") == "calibre:series":
            info["series"] = el.get("content", "")
        elif el.get("name") == "calibre:series_index":
            info["series_index"] = el.get("content", "")
    for el in meta:
        tag, text = local(el.tag), _plain(el)
        if not text:
            continue
        if tag == "creator" or tag == "contributor":
            role = el.get(OPF_ROLE) or el.get("role") or roles.get(el.get("id"), "")
            if tag == "creator" and role in ("", "aut"):
                info["author"].append(text)
            else:
                info["other_people"].append(f"{text} ({role or tag})")
        elif tag == "identifier":
            info["identifier"].append(text)
            if normalize_isbn(text, el.get(f"{{{NS_OPF}}}scheme") or el.get("scheme") or ""):
                info["isbn"].append(text)
        elif tag in info:
            info[tag].append(text)
    if not info["series"] and collections:
        wanted = [i for i in collections if types.get(i, "series") == "series"] or list(collections)
        info["series"] = collections[wanted[0]]
        info["series_index"] = positions.get(wanted[0], "")
    _choice, cover = package_cover(root, opf_path, zf)
    info["cover"] = cover.get("href", "") if cover is not None else ""
    return info


def show_text(values, limit=300):
    text = "; ".join(values) if isinstance(values, (list, tuple)) else str(values or "")
    return text if len(text) <= limit else text[:limit - 3].rstrip() + "..."


def epub_rows(info):
    rows = [("Title", show_text(info["title"])), ("Author", show_text(info["author"])),
            ("Publisher", show_text(info["publisher"])), ("Language", show_text(info["language"])),
            ("Date", show_text(info["date"])), ("Subjects", show_text(info["subject"])),
            ("Description", show_text(info["description"])), ("Rights", show_text(info["rights"])),
            ("Series", info["series"] + (f" #{info['series_index']}" if info["series"] and info["series_index"] else "")),
            ("ISBN", show_text([normalize_isbn(v, "ISBN") or v for v in info["isbn"]]).replace("urn:isbn:", "")),
            ("Others", show_text(info["other_people"])), ("Cover", info["cover"]),
            ("EPUB version", info["version"])]
    return rows


# --------------------------------------------------------------------------- changing EPUB details

def _tag_pattern(prefix, name):
    return re.compile(r"<%s%s\b([^>]*?)(?:/>|>(.*?)</%s%s\s*>)" % (re.escape(prefix), name, re.escape(prefix), name), re.S)


def _id_of(attrs):
    found = re.search(r"""\bid\s*=\s*["']([^"']+)["']""", attrs)
    return found.group(1) if found else None


def _tidy(inner):
    return re.sub(r"\n[ \t]*(?=\n)", "", inner)


def _append(inner, markup):
    """Add `markup` at the end of the metadata, indented like the lines already there."""
    body = inner.rstrip()
    tail = inner[len(body):] or "\n"
    first = re.match(r"\s*", inner).group()
    indent = first if "\n" in first else "\n    "
    return body + indent + markup + tail


def _make(prefix, name, value, attrs=""):
    return f"<{prefix}{name}{attrs}>{escape(value)}</{prefix}{name}>"


def _drop_refines(inner, ids):
    for item in ids:
        inner = re.sub(r"""<meta\b[^>]*\brefines\s*=\s*["']#%s["'][^>]*?(?:/>|>.*?</meta\s*>)""" % re.escape(item),
                       "", inner, flags=re.S)
    return _tidy(inner)


def _set_single(inner, prefix, name, value):
    """One element (title, publisher ...) set to `value`, or removed when `value` is empty."""
    matches = list(_tag_pattern(prefix, name).finditer(inner))
    if not matches:
        return (_append(inner, _make(prefix, name, value)) if value else inner), []
    gone = []
    for n in range(len(matches) - 1, -1, -1):
        m = matches[n]
        if n == 0 and value:
            attrs = m.group(1).rstrip("/").rstrip()
            inner = inner[:m.start()] + _make(prefix, name, value, attrs) + inner[m.end():]
        else:
            if _id_of(m.group(1)):
                gone.append(_id_of(m.group(1)))
            inner = inner[:m.start()] + inner[m.end():]
    return _tidy(inner), gone


def _set_many(inner, prefix, name, values, keep=None, plain_attrs=""):
    """All elements of one kind (subjects, authors) replaced by `values`; `keep(attrs)` spares some of them."""
    matches = [m for m in _tag_pattern(prefix, name).finditer(inner) if not (keep and keep(m.group(1)))]
    slot = "\x00SLOT\x00"
    gone = []
    for n in range(len(matches) - 1, -1, -1):
        m = matches[n]
        if _id_of(m.group(1)):
            gone.append(_id_of(m.group(1)))
        inner = inner[:m.start()] + (slot if n == 0 else "") + inner[m.end():]
    markup = [_make(prefix, name, v, plain_attrs) for v in values]
    if slot in inner:
        first = re.match(r"\s*", inner).group()
        indent = first if "\n" in first else "\n    "
        inner = inner.replace(slot, indent.join(markup))
    else:
        for item in markup:
            inner = _append(inner, item)
    return _tidy(inner), gone


def _set_series(inner, series, index, epub3):
    """Series name and number as Calibre writes them (and as EPUB 3 collections too, in an EPUB 3 book)."""
    gone = []
    for m in list(re.finditer(r"""<meta\b[^>]*\bproperty\s*=\s*["']belongs-to-collection["'][^>]*>.*?</meta\s*>""",
                              inner, re.S)):
        if _id_of(m.group(0)):
            gone.append(_id_of(m.group(0)))
    inner = re.sub(r"""<meta\b[^>]*\bproperty\s*=\s*["']belongs-to-collection["'][^>]*>.*?</meta\s*>""", "", inner,
                   flags=re.S)
    inner = re.sub(r"""<meta\b[^>]*\bname\s*=\s*["']calibre:series(?:_index)?["'][^>]*?(?:/>|>\s*</meta\s*>)""", "",
                   inner, flags=re.S)
    inner = _drop_refines(inner, gone)
    if series:
        inner = _append(inner, f'<meta name="calibre:series" content={quoteattr(series)}/>')
        if index:
            inner = _append(inner, f'<meta name="calibre:series_index" content={quoteattr(index)}/>')
        if epub3:
            ident = "booktools-series"
            inner = _append(inner, f'<meta property="belongs-to-collection" id="{ident}">{escape(series)}</meta>')
            inner = _append(inner, f'<meta refines="#{ident}" property="collection-type">series</meta>')
            if index:
                inner = _append(inner, f'<meta refines="#{ident}" property="group-position">{escape(index)}</meta>')
    return _tidy(inner)


def _set_isbn(inner, prefix, text, isbn):
    """Replace the ISBN identifiers (never the one the book is identified by) with `isbn`, or just remove them."""
    unique_id = re.search(r"""unique-identifier\s*=\s*["']([^"']+)["']""", text)
    unique_id = unique_id.group(1) if unique_id else None
    gone = []
    for m in reversed(list(_tag_pattern(prefix, "identifier").finditer(inner))):
        scheme = re.search(r"""scheme\s*=\s*["']([^"']*)["']""", m.group(1))
        if normalize_isbn(" ".join((m.group(2) or "").split()), scheme.group(1) if scheme else "") \
                and _id_of(m.group(1)) != unique_id:
            if _id_of(m.group(1)):
                gone.append(_id_of(m.group(1)))
            inner = inner[:m.start()] + inner[m.end():]
    inner = _tidy(_drop_refines(inner, gone))
    if isbn:
        inner = _append(inner, _make(prefix, "identifier", isbn))
    return inner


def _is_author(attrs, roles):
    role = re.search(r"""\brole\s*=\s*["']([^"']*)["']""", attrs)
    role = role.group(1) if role else roles.get(_id_of(attrs) or "", "")
    return role in ("", "aut")


def edit_opf(text, root, changes):
    """The package file text with `changes` applied; returns (new text, [what was skipped])."""
    found = re.search(r"(<(?:[\w.-]+:)?metadata\b[^>]*?(?<!/)>)(.*?)(</(?:[\w.-]+:)?metadata\s*>)", text, re.S)
    if not found:
        raise EditError("the book's package file has no <metadata> section")
    head, inner, tail = found.group(1), found.group(2), found.group(3)
    dc = re.search(r"""xmlns:([\w.-]+)\s*=\s*["']%s["']""" % re.escape(NS_DC), text)
    if dc:
        prefix = dc.group(1) + ":"
    else:
        prefix = "dc:"
        head = head[:-1] + f' xmlns:dc="{NS_DC}">'
    epub3 = (root.get("version") or "2").startswith("3")
    has_opf_ns = bool(re.search(r"""xmlns:opf\s*=""", text))
    roles = {}
    meta = next((c for c in root if local(c.tag) == "metadata"), None)
    for el in (meta if meta is not None else []):
        if local(el.tag) == "meta" and el.get("property") == "role" and el.get("refines"):
            roles[el.get("refines").lstrip("#")] = _plain(el)
    notes = []
    for name in EPUB_TEXT_FIELDS:
        if name in changes:
            if name == "title" and not changes[name]:
                raise EditError("an EPUB needs a title, so it cannot be removed")
            if name == "language":
                if not changes[name]:
                    raise EditError("an EPUB needs a language, so it cannot be removed")
                if not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]+)*", changes[name]):
                    raise EditError(f"'{changes[name]}' is not a language code (use something like en, fr or pt-BR)")
            inner, gone = _set_single(inner, prefix, name, changes[name])
            inner = _drop_refines(inner, gone)
    if "author" in changes:
        role = ' opf:role="aut"' if has_opf_ns and not epub3 else ""
        inner, gone = _set_many(inner, prefix, "creator", changes["author"], keep=lambda a: not _is_author(a, roles),
                                plain_attrs=role)
        inner = _drop_refines(inner, gone)
    if "subject" in changes:
        inner, gone = _set_many(inner, prefix, "subject", changes["subject"])
        inner = _drop_refines(inner, gone)
    if "isbn" in changes:
        value = changes["isbn"]
        if value:
            value = normalize_isbn(value, "ISBN")
            if not value:
                raise EditError(f"'{changes['isbn']}' does not look like an ISBN (10 or 13 digits)")
        inner = _set_isbn(inner, prefix, text, value)
    if "series" in changes or "series_index" in changes:
        current = epub_details(root)
        series = changes["series"] if "series" in changes else current["series"]
        index = changes["series_index"] if "series_index" in changes else current["series_index"]
        if not series and index:
            raise EditError("a number in the series needs a series name (--series)")
        inner = _set_series(inner, series, index or "", epub3)
    if epub3:
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        modified = re.compile(r"""(<meta\b[^>]*\bproperty\s*=\s*["']dcterms:modified["'][^>]*>)[^<]*(</meta\s*>)""")
        if modified.search(inner):
            inner = modified.sub(lambda m: m.group(1) + stamp + m.group(2), inner, count=1)
        else:
            inner = _append(inner, f'<meta property="dcterms:modified">{stamp}</meta>')
    return text[:found.start()] + head + inner + tail + text[found.end():], notes


def _image_for(old_media, data, mode):
    """The bytes of a new cover in the picture format the book already uses (converted when needed)."""
    kind = sniff_image(data)
    if kind not in ("png", "jpeg", "gif", "webp", "avif"):
        raise EditError("the cover file is not a picture this tool knows (use a JPG or PNG)")
    wanted = {"image/png": "png", "image/jpeg": "jpeg", "image/gif": "gif"}.get(old_media)
    if kind in ("webp", "avif"):
        answer = ask_yes_no(f"The cover is a {kind.upper()} picture, which many readers cannot show. "
                            f"Convert it to {'PNG' if wanted in (None, 'png') else 'JPG'}?", True, mode)
        if not answer:
            raise EditError("the cover was not changed (use a JPG or PNG file)")
    elif wanted in (None, kind):
        return data, kind
    target = "jpg" if wanted == "jpeg" else "png"
    try:
        new, media = convert_image(data, kind, target)
    except Exception as exc:
        raise EditError(f"the cover must be converted to {target.upper()} but that failed ({exc}); "
                        f"Pillow ({pip_command('pillow')}) is needed for that")
    return new, "jpeg" if media == "image/jpeg" else "png"


_COVER_META = re.compile(r"""[ \t]*<(?:[\w.-]+:)?meta\b[^>]*\bname\s*=\s*["']cover["'][^>]*?(?:/>|>\s*</(?:[\w.-]+:)?meta\s*>)[ \t]*\n?""")


def point_cover_at(text, root, item_id, href, zf_names, opf_path):
    """The package text with every cover pointer (cover-image property, <meta name="cover">, guide entry that
    names a picture) made to name the one cover item `item_id`; returns (new text, number of pointers changed)."""
    changed = 0
    epub3 = (root.get("version") or "2").startswith("3")

    def fix_item(match):
        nonlocal changed
        tag = match.group(0)
        mine = re.search(r"""\bid\s*=\s*["']%s["']""" % re.escape(item_id), tag) is not None
        props = re.search(r"""(\s)properties\s*=\s*(["'])(.*?)\2""", tag)
        words = props.group(3).split() if props else []
        if mine and epub3 and "cover-image" not in words:
            changed += 1
            if props:
                return tag.replace(props.group(0), f'{props.group(1)}properties={props.group(2)}'
                                   f'{" ".join(words + ["cover-image"])}{props.group(2)}', 1)
            return re.sub(r"\s*/?>$", lambda m: ' properties="cover-image"' + m.group(0).lstrip(), tag, count=1)
        if not mine and "cover-image" in words:
            changed += 1
            rest = " ".join(w for w in words if w != "cover-image")
            return tag.replace(props.group(0), f'{props.group(1)}properties={props.group(2)}{rest}{props.group(2)}'
                               if rest else "", 1)
        return tag
    text = re.sub(r"<(?:[\w.-]+:)?item\b[^>]*>", fix_item, text)

    existing = _COVER_META.findall(text)
    right = [m for m in existing if re.search(r"""content\s*=\s*["']%s["']""" % re.escape(item_id), m)]
    if not (len(existing) == 1 and len(right) == 1):
        if existing:
            changed += len(existing) - len(right) if right else len(existing)
        text = _COVER_META.sub("", text)
        text, count = re.subn(r"(</(?:[\w.-]+:)?metadata\s*>)",
                              lambda m: f'  <meta name="cover" content={quoteattr(item_id)}/>\n  ' + m.group(1), text, count=1)
        if not count:
            raise EditError("the book's package file has no <metadata> section")

    guide = re.search(r"""(<(?:[\w.-]+:)?reference\b[^>]*\btype\s*=\s*["']cover["'][^>]*>)""", text)
    if guide:
        ref = re.search(r"""\bhref\s*=\s*(["'])(.*?)\1""", guide.group(1))
        if ref:
            where = resolve_href(html_unescape(ref.group(2)), posixpath.dirname(opf_path))[0]
            if where.lower().endswith(PICTURE_EXTENSIONS) and where != href[0]:
                new = f'href={quoteattr(quote(posixpath.relpath(href[0], posixpath.dirname(opf_path) or ".")))}'
                text = text.replace(guide.group(1), guide.group(1).replace(ref.group(0), new, 1), 1)
                changed += 1
    return text, changed


def clean_epub_names(zf, opf_path, replace, add):
    """Rename the files of the book whose names some systems cannot store, and rewrite every link to them (in
    `replace`, the changed members so far, by their old names). Returns (renames, notes)."""
    plan = epub_name_plan(zf.namelist() + list(add), opf_path)
    if not plan:
        return {}, []
    names = [n for n in zf.namelist() if not n.endswith("/") and not unsafe_member_name(n)] + list(add)
    mapping = {n: plan.get(n, n) for n in names}
    text_ends = (".xhtml", ".html", ".htm", ".css", ".svg", ".opf", ".ncx", ".xml")
    for name in names:
        if not name.lower().endswith(text_ends) or name.startswith("META-INF/"):
            continue
        try:
            data = replace[name] if name in replace else (add[name] if name in add else zf.read(name))
            text = data.decode("utf-8")
        except (UnicodeDecodeError, KeyError):
            continue
        relinked = relink_text(text, name, mapping[name], mapping)
        if relinked != text:
            replace[name] = relinked.encode("utf-8")
    for old in [n for n in add if n in plan]:               # a member added in this run keeps to the same rule
        add[plan[old]] = add.pop(old)
    shown = ", ".join(f"{old} -> {new}" for old, new in list(plan.items())[:3])
    return plan, [f"{len(plan)} file name(s) that some systems cannot store were renamed and every link to them "
                  f"was updated ({shown}{', ...' if len(plan) > 3 else ''})"]


def edit_epub(src, dst, changes, cover_file=None, mode=None, clean_names=False):
    """Write a copy of an EPUB with new details; returns notes about what was done."""
    notes = []
    try:
        zf = zipfile.ZipFile(src)
    except ZIP_READ_ERRORS as exc:
        raise EditError(f"not a readable EPUB ({exc})")
    with zf:
        opf_path, raw, root = epub_package(zf)
        text = raw.decode("utf-8-sig", "replace")
        text, _ = edit_opf(text, root, changes)
        replace, add = {}, {}
        if cover_file:
            try:
                with open(cover_file, "rb") as fh:
                    picture = fh.read()
            except OSError as exc:
                raise EditError(f"cannot read the cover file {cover_file} ({exc.strerror or exc})")
            choice, old = package_cover(root, opf_path, zf)
            folder = posixpath.dirname(opf_path)
            if old is not None:
                data, _kind = _image_for(old.get("media-type"), picture, mode)
                target = choice.path
                replace[target] = data
                notes.append("cover picture replaced")
                text, fixed = point_cover_at(text, root, choice.id, (target,), None, opf_path)
                if choice.others or not choice.pointed or fixed:
                    notes.append("every cover pointer in the book now names the same picture"
                                 + ("" if choice.pointed else " (the book did not say which picture was its cover; "
                                    f"{choice.path} was taken as the cover, {choice.how})"))
            else:
                data, kind = _image_for(None, picture, mode)
                extension = {"jpeg": "jpg"}.get(kind, kind)
                names = set(zf.namelist())
                target, number = posixpath.join(folder, f"images/cover.{extension}"), 2
                while target in names:
                    target = posixpath.join(folder, f"images/cover-{number}.{extension}")
                    number += 1
                href = posixpath.relpath(target, folder or ".")
                ids = set(re.findall(r"""\bid\s*=\s*["']([^"']+)["']""", text))
                item_id = "cover-image"
                while item_id in ids:
                    item_id += "-x"
                props = ' properties="cover-image"' if (root.get("version") or "").startswith("3") else ""
                item = f'<item id="{item_id}" href={quoteattr(quote(href))} media-type="image/{kind}"{props}/>'
                text, count = re.subn(r"(</(?:[\w.-]+:)?manifest\s*>)", lambda m: "  " + item + "\n  " + m.group(1),
                                      text, count=1)
                if not count:
                    raise EditError("the book's package file has no <manifest> section")
                text = _COVER_META.sub("", text)        # a pointer to a picture that is not there
                text = re.sub(r"(</(?:[\w.-]+:)?metadata\s*>)",
                              lambda m: f'  <meta name="cover" content="{item_id}"/>\n  ' + m.group(1), text, count=1)
                add[target] = data
                notes.append("cover picture added")
        replace[opf_path] = text.encode("utf-8")
        try:
            parse_xml(replace[opf_path])
        except ET.ParseError as exc:
            raise EditError(f"the changed package file would be broken ({exc}); nothing was saved")
        renames = {}
        if clean_names:
            renames, more = clean_epub_names(zf, opf_path, replace, add)
            notes += more
            if renames:
                try:
                    parse_xml(replace[opf_path])
                except ET.ParseError as exc:
                    raise EditError(f"the changed package file would be broken ({exc}); nothing was saved")
    unsafe = rewrite_zip(src, dst, replace, add, renames=renames)
    if unsafe:
        notes.append(f"{len(unsafe)} entr{'y' if len(unsafe) == 1 else 'ies'} with a path that climbs out of the "
                     f"book (for example {unsafe[0]}) {'was' if len(unsafe) == 1 else 'were'} not copied")
    return notes


# --------------------------------------------------------------------------- PDF details

def open_pdf_reader(path, passwords):
    """(reader, locked) of a PDF; a locked one is opened with a password given, or EditError."""
    require_pypdf()
    try:
        reader = PdfReader(path)
    except (PdfReadError, OSError, ValueError) as exc:
        raise EditError(f"cannot be opened as a PDF ({exc})")
    locked = bool(reader.is_encrypted)
    if locked and not any(reader.decrypt(pw) for pw in [""] + list(passwords or [])):
        raise EditError("the PDF is password protected" + ("; none of the passwords given fits" if passwords
                                                           else " (use --password to look inside)"))
    return reader, locked


def pdf_details(reader):
    meta = reader.metadata or {}

    def get(key):
        value = meta.get(key)
        return str(value).strip() if value is not None else ""
    info = {"title": get("/Title"), "author": get("/Author"), "description": get("/Subject"),
            "subject": get("/Keywords"), "creator": get("/Creator"), "producer": get("/Producer"),
            "created": get("/CreationDate"), "modified": get("/ModDate"), "pages": len(reader.pages)}
    try:
        info["language"] = str(reader.trailer["/Root"].get("/Lang") or "")
    except Exception:
        info["language"] = ""
    info["extra"] = {k[1:]: str(v) for k, v in meta.items() if k not in PDF_KEYS.values()
                     and k not in ("/CreationDate", "/ModDate", "/Trapped")}
    return info


def pdf_date(text):
    """'D:20260102030405+01'00'' -> '2026-01-02 03:04:05'."""
    found = re.match(r"D:(\d{4})(\d\d)?(\d\d)?(\d\d)?(\d\d)?(\d\d)?", text or "")
    if not found:
        return text or ""
    year, month, day, hour, minute, sec = found.groups()
    out = f"{year}-{month or '01'}-{day or '01'}"
    return out + (f" {hour}:{minute or '00'}:{sec or '00'}" if hour else "")


def pdf_rows(info):
    rows = [("Title", info["title"]), ("Author", info["author"]), ("Subject", info["description"]),
            ("Keywords", info["subject"]), ("Created with", info["creator"]), ("Producer", info["producer"]),
            ("Language", info["language"]), ("Created", pdf_date(info["created"])),
            ("Changed", pdf_date(info["modified"])), ("Pages", str(info["pages"]))]
    rows += [(k, show_text(v, 120)) for k, v in info["extra"].items()]
    return rows


def edit_pdf(src, dst, reader, changes):
    """Write a copy of a PDF with new details; returns notes about what was done."""
    from pypdf.generic import NameObject, TextStringObject
    writer = PdfWriter(clone_from=reader)
    if writer._info is None:                        # a PDF that has no details block at all yet
        writer.add_metadata({})
    info = writer._info
    for field_name, key in PDF_KEYS.items():
        if field_name not in changes:
            continue
        value = changes[field_name]
        if isinstance(value, list):
            value = ", ".join(value)
        if value:
            info[NameObject(key)] = TextStringObject(value)
        elif NameObject(key) in info:
            del info[NameObject(key)]
    if "language" in changes:
        root = writer._root_object
        if changes["language"]:
            root[NameObject("/Lang")] = TextStringObject(changes["language"])
        elif "/Lang" in root:
            del root["/Lang"]
    info[NameObject("/ModDate")] = TextStringObject(time.strftime("D:%Y%m%d%H%M%SZ", time.gmtime()))
    notes = []
    if "/Metadata" in writer._root_object:
        del writer._root_object[NameObject("/Metadata")]       # an old XMP copy would disagree with the new details
        notes.append("the old XMP details block was removed so it cannot disagree")
    try:
        with open(dst, "wb") as fh:
            writer.write(fh)
    except OSError as exc:
        raise EditError(f"cannot write the file ({exc.strerror or exc})")
    return notes


def verify_pdf_pages(dst, pages):
    try:
        check = PdfReader(dst)
        if len(check.pages) != pages:
            raise EditError("the changed PDF lost pages, so it was not kept")
    except (PdfReadError, OSError, ValueError) as exc:
        raise EditError(f"the changed PDF is damaged ({exc}), so it was not kept")


# --------------------------------------------------------------------------- the command

def build_metadata_parser():
    """The command line of metadata (also used to build the settings file)."""
    parser = argparse.ArgumentParser(prog=f"{PROG} metadata", description=METADATA_HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    add_answer_options(parser)
    parser.add_argument("paths", nargs="*", metavar="PATH",
                        help="EPUB or PDF files, or folders (default: the current folder)")
    parser.add_argument("--title", help="new title")
    parser.add_argument("--author", action="append", metavar="NAME",
                        help="new author; repeat it for several authors (replaces the authors now there)")
    parser.add_argument("--publisher", help="new publisher (EPUB)")
    parser.add_argument("--language", help="new language code such as en, fr or pt-BR")
    parser.add_argument("--description", help="new description (in a PDF: its Subject)")
    parser.add_argument("--date", help="new publication date, as you want it written (EPUB)")
    parser.add_argument("--subject", action="append", metavar="WORD",
                        help="new subject / keyword; repeat it for several (replaces those now there)")
    parser.add_argument("--rights", help="new rights line (EPUB)")
    parser.add_argument("--series", help="series the book belongs to (EPUB)")
    parser.add_argument("--series-index", metavar="NUMBER", help="number of the book in its series (EPUB)")
    parser.add_argument("--isbn", help="ISBN of the book (EPUB)")
    parser.add_argument("--subtitle", help="EPUB 3 subtitle (title-type=subtitle); empty string removes it")
    parser.add_argument("--title-sort", dest="title_sort",
                        help="sort name for the main title (file-as / calibre:title_sort)")
    parser.add_argument("--contributor", action="append", metavar="SPEC",
                        help='EPUB contributor: "Name", "Name|File As" or "Name|File As|role" (MARC code); repeatable')
    parser.add_argument("--identifier", action="append", metavar="SPEC",
                        help='EPUB identifier: "isbn:978...", "doi:10.x/y", "urn:uuid:..." (non-unique); repeatable')
    parser.add_argument("--unique-id", dest="unique_id",
                        help="EPUB package unique identifier (the book's identity)")
    parser.add_argument("--direction", help="EPUB 3 reading direction: ltr, rtl or default")
    parser.add_argument("--modified", help="EPUB 3 dcterms:modified: 'now' or CCYY-MM-DDThh:mm:ssZ")
    parser.add_argument("--keep-modified", dest="keep_modified", action="store_true",
                        help="do not refresh dcterms:modified on save")
    parser.add_argument("--rating", help="Calibre rating 0-5 stars")
    parser.add_argument("--date-event", dest="date_event",
                        help="EPUB 2 kind of date: publication, creation, modification")
    for tag in EM_EXTRA_DC:
        parser.add_argument("--" + tag, action="append", help=f"EPUB dc:{tag}; repeatable, \"\" clears")
    for dest, (prop, _prefix, multi, _choices, hint) in EM_PROPERTY_FIELDS.items():
        parser.add_argument("--" + dest.replace("_", "-"), dest=dest, action="append" if multi else "store",
                            help=f"EPUB {prop} ({hint})")
    for dest, (prop, hint) in EM_CERTIFIER_FIELDS.items():
        parser.add_argument("--" + dest.replace("_", "-"), dest=dest, help=f"EPUB {prop} ({hint})")
    parser.add_argument("--timestamp", help="EPUB calibre:timestamp: 'now' or a date")
    parser.add_argument("--meta", action="append", metavar="NAME=VALUE", help="EPUB: set any other detail")
    parser.add_argument("--add-meta", dest="add_meta", action="append", metavar="NAME=VALUE",
                        help="EPUB: add another entry without replacing")
    parser.add_argument("--remove-meta", dest="remove_meta", action="append", metavar="NAME[=VALUE]",
                        help="EPUB: remove entries")
    parser.add_argument("--user-meta", dest="user_meta", action="append", metavar="#COLUMN=VALUE",
                        help="EPUB: change a Calibre custom column")
    parser.add_argument("--sync-content-language", dest="sync_content_language", action="store_true",
                        help="EPUB: also write the book's language into its chapter files")
    parser.add_argument("--json", action="store_true", help="print details as JSON (show only)")
    parser.add_argument("--web", action="store_true",
                        help="open a local browser form to edit EPUB metadata (needs lxml)")
    parser.add_argument("--clean-names", action="store_true",
                        help="EPUB: rename files inside the book whose names some systems cannot store (CON.xhtml, "
                             "pic?.jpg, a name ending in a dot, names that differ only in capitals ...) and fix every "
                             "link to them")
    parser.add_argument("--cover", metavar="PICTURE", help="a JPG or PNG that becomes the cover (EPUB); one is added "
                                                           "when the book has none")
    parser.add_argument("--cover-first-picture", dest="cover_first_picture", action="store_true",
                        help="EPUB: make the first large picture in the text the cover (for books converted from "
                             "PDF, where Calibre drew its own)")
    parser.add_argument("--fix-first-chapter", dest="fix_first_chapter", action="store_true",
                        help='EPUB: put a "Chapter 1" heading that is stuck to other text on its own line, and tidy '
                             "its entry in the contents")
    parser.add_argument("--add-heading", dest="add_heading", action="append", metavar="NAME[=FIRST WORDS]",
                        help="EPUB: make this chapter name a heading and list it in the contents; if the book does not "
                             "have the name, add =first words of the chapter to say where it goes; repeatable")
    parser.add_argument("--first-chapter-list", metavar="FILE",
                        help="EPUB: a text file of possible first chapters, one per line (Name, Name=first words, or "
                             "=first words); each is tried until one is found")
    parser.add_argument("--first-chapter-after", action="append", metavar="TEXT",
                        help="EPUB: the first chapter is what follows this exact line, such as a contents title or the "
                             "prologue's last sentence; used when the list finds nothing; repeatable")
    parser.add_argument("--first-chapter-title", metavar="NAME",
                        help='EPUB: what to call the chapter when no name is listed (default "Chapter 1")')
    parser.add_argument("--creator", help="program that made the PDF (PDF)")
    parser.add_argument("--producer", help="program that wrote the PDF file (PDF)")
    parser.add_argument("--clear", action="append", choices=METADATA_CLEARABLE, metavar="DETAIL",
                        help="remove a detail (one of: " + ", ".join(METADATA_CLEARABLE) + "); repeatable")
    parser.add_argument("--edit", action="store_true",
                        help="ask for each detail one by one (Enter keeps it, - removes it)")
    parser.add_argument("-o", "--output", metavar="FOLDER",
                        help="do not change the files: save changed copies in this folder (created if needed); "
                             "with a single file, a file name ending in .epub / .pdf also works")
    parser.add_argument("--no-backup", action="store_true",
                        help='do not keep a safety copy "file.epub.bak" of a file that is changed in place')
    parser.add_argument("--dry-run", action="store_true", help="show what would change, save nothing")
    parser.add_argument("-p", "--password", action="append", metavar="PASSWORD",
                        help="password for looking inside locked PDFs; repeat it to try several")
    add_ignore_option(parser)
    add_config_options(parser)
    return parser


def metadata_changes(args):
    """{detail: new value} typed on the command line (a value of None or [] removes the detail)."""
    changes = {}
    for name in ("title", "publisher", "language", "description", "date", "rights", "series", "series_index",
                 "isbn", "creator", "producer"):
        if getattr(args, name, None) is not None:
            changes[name] = getattr(args, name).strip()
    for name in LIST_FIELDS:
        if getattr(args, name, None):
            changes[name] = [v.strip() for v in getattr(args, name) if v.strip()]
    for name in args.clear or []:
        changes[name] = [] if name in LIST_FIELDS else ""
    return changes


def current_value(info, kind, name):
    """The value of a detail now, in the shape used for `changes`."""
    value = info.get(name, "")
    if name == "series_index":
        value = info.get("series_index", "")
    if kind == "pdf" and name == "subject":
        return [v.strip() for v in re.split(r"[;,]", value) if v.strip()]
    if kind == "epub" and name in ("title", "publisher", "language", "description", "date", "rights", "isbn"):
        return "; ".join(value) if isinstance(value, list) else value
    return value


def ask_details(info, kind):
    """--edit: ask for every detail of one file. Returns {detail: new value}, or None when cancelled."""
    changes = {}
    fields = EDIT_FIELDS_EPUB if kind == "epub" else EDIT_FIELDS_PDF
    print("Enter keeps what is there, - removes it, Ctrl+C stops.", file=sys.stderr)
    try:
        for name, label in fields:
            now = current_value(info, kind, name)
            shown = "; ".join(now) if isinstance(now, list) else now
            answer = input(f"{label} [{show_text(shown, 80)}]: ").strip()
            if answer == "":
                continue
            if answer == "-":
                changes[name] = [] if name in LIST_FIELDS else ""
            elif name in LIST_FIELDS:
                changes[name] = [v.strip() for v in answer.split(";") if v.strip()]
            else:
                changes[name] = answer
    except (EOFError, KeyboardInterrupt):
        print("", file=sys.stderr)
        return None
    return changes


def describe_change(name, old, new):
    old_text = "; ".join(old) if isinstance(old, list) else str(old or "")
    new_text = "; ".join(new) if isinstance(new, list) else str(new or "")
    return f"  {name}: {show_text(old_text, 80) or '(empty)'}  ->  {show_text(new_text, 80) or '(removed)'}"


EPUB_ONLY = {"publisher", "date", "rights", "series", "series_index", "isbn"}
PDF_ONLY = {"creator", "producer"}



def toc_main(argv=None):
    """List or edit EPUB table of contents / landmarks / guide (needs lxml)."""
    _require_lxml()
    parser = argparse.ArgumentParser(
        prog=f"{PROG} toc",
        description="List or edit an EPUB's table of contents, landmarks, page list and guide.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Ids in --rename / --remove come from the listing (toc.3, landmarks.1, guide.2; "
               "a bare number means toc.N). Needs lxml.")
    parser.add_argument("epub", help="EPUB file")
    parser.add_argument("--json", action="store_true", help="list as JSON")
    parser.add_argument("--rename", action="append", metavar="ID=TITLE",
                        help="rename an entry (e.g. toc.3=The Storm)")
    parser.add_argument("--remove", action="append", metavar="ID",
                        help="remove an entry and its children")
    parser.add_argument("--add-landmark", dest="add_landmark", action="append", metavar="TYPE|TITLE|HREF",
                        help="EPUB 3 landmark, e.g. bodymatter|Start|ch1.xhtml")
    parser.add_argument("--add-guide", dest="add_guide", action="append", metavar="TYPE|TITLE|HREF",
                        help="EPUB 2 guide reference")
    parser.add_argument("-o", "--output", help="write to a new file instead of in place")
    parser.add_argument("--no-backup", action="store_true", help='do not keep a safety copy "file.epub.bak"')
    parser.add_argument("-f", "--force", action="store_true", help="overwrite the -o file if it exists")
    args = parser.parse_args(argv)
    if args.output and os.path.exists(args.output) and not args.force and not same_file(args.output, args.epub):
        parser.error(f"{args.output} already exists - choose another name with -o, or use --force")
    try:
        return cmd_toc(args) or 0
    except EpubMetaError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


ADVANCED_DESTS = (("subtitle", "title_sort", "contributor", "identifier", "unique_id", "direction", "modified",
                   "keep_modified", "rating", "date_event", "timestamp", "meta", "add_meta", "remove_meta",
                   "user_meta", "sync_content_language")
                  + EM_EXTRA_DC + tuple(EM_PROPERTY_FIELDS) + tuple(EM_CERTIFIER_FIELDS))


def advanced_changes(args):
    """The extra EPUB details typed on the command line (an empty text still counts: it removes the detail)."""
    given = {name: getattr(args, name, None) for name in ADVANCED_DESTS}
    return {name: value for name, value in given.items() if value is not None and value is not False}


def apply_advanced(path, advanced, date=None):
    """Load the EPUB at `path` and make the extra changes in memory; returns the EpubMeta to save."""
    if etree is None:
        raise EditError(f"these details need lxml: {pip_command('lxml')}")
    try:
        book = EpubMeta(path)
        values = argparse.Namespace(**advanced)
        if "date_event" in advanced:
            values.date = date
        apply_changes(book, values)
    except (EpubMetaError, ValueError, etree.LxmlError, *ZIP_READ_ERRORS) as exc:
        raise EditError(str(exc))
    return book


def metadata_main(argv=None):
    parser = build_metadata_parser()
    args = parse_with_settings(parser, "metadata", argv)
    mode = answer_mode(args)
    if args.web:
        if etree is None:
            parser.error(f"--web needs lxml: {pip_command('lxml')}")
        if len(args.paths) > 1 or (args.paths and not args.paths[0].lower().endswith(".epub")):
            parser.error("--web opens one EPUB file")
        try:
            return cmd_web(argparse.Namespace(epub=args.paths[0] if args.paths else None, port=0,
                                              no_browser=False)) or 0
        except (EpubMetaError, OSError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 1
    changes = metadata_changes(args)
    advanced = advanced_changes(args)
    if args.edit and (changes or advanced or args.cover):
        parser.error("--edit asks for the details itself; do not combine it with --title, --author ... or --cover")
    ignore = Ignorer.from_args(args)
    targets = _compress_targets(args.paths, ignore)
    ignore.report()
    if not targets:
        print("No .epub or .pdf files found.", file=sys.stderr)
        return 2
    changing = bool(changes or advanced or args.cover or args.cover_first_picture or args.fix_first_chapter
                    or args.add_heading or args.first_chapter_list or args.first_chapter_after
                    or args.edit or args.clean_names)
    headings = [tuple(part.strip() for part in item.partition("=")[::2]) for item in args.add_heading or []]
    if any(not title or ("=" in item and not words) for item, (title, words) in zip(args.add_heading or [], headings)):
        parser.error('--add-heading needs  "Chapter name"  or  "Title=first words of the chapter"')
    args.headings = headings
    args.chapters = []
    if args.first_chapter_list:
        try:
            args.chapters = read_chapter_list(args.first_chapter_list)
        except (OSError, UnicodeError) as exc:
            parser.error(f"cannot read the chapter list {args.first_chapter_list} ({exc})")
        if not args.chapters:
            parser.error(f"the chapter list {args.first_chapter_list} has no chapters in it")
    if args.first_chapter_after and not all(marker.strip() for marker in args.first_chapter_after):
        parser.error("--first-chapter-after needs the text to look for")
    if args.cover_first_picture and (args.cover or args.edit):
        parser.error("--cover-first-picture picks the cover itself; do not combine it with --cover or --edit")
    if args.cover and not os.path.isfile(args.cover):
        parser.error(f"the cover file {args.cover} was not found")
    if args.output and not changing:
        parser.error("-o saves changed copies, but nothing was asked to change")
    if args.edit and (not sys.stdin or not sys.stdin.isatty()):
        parser.error("--edit asks questions, so it needs a terminal; type the details with --title, --author ... instead")
    asked_one_by_one = not (changes or advanced_changes(args) or args.cover or args.cover_first_picture
                            or args.clean_names)
    if changing and len(targets) > 1 and not args.edit and not args.dry_run and not asked_one_by_one:
        names = ", ".join(sorted(set(changes) | set(advanced) | ({"cover"} if args.cover or args.cover_first_picture else set())
                       | ({"first chapter title"} if args.fix_first_chapter else set())
                       | ({"new headings"} if args.add_heading else set())
                       | ({"first chapter"} if args.first_chapter_list or args.first_chapter_after else set()) | ({"clean-names"} if args.clean_names else set())))
        answer = ask_yes_no(f"Change {names} in all {len(targets)} files?", True, mode)
        if answer is None:
            parser.error("this changes several files, so it asks first: use -y to go ahead without asking")
        if not answer:
            print("Stopped: nothing was changed.", file=sys.stderr)
            return 1
    changed = failed = 0
    for path, kind in targets:
        try:
            changed += 1 if metadata_one(path, kind, changes, args, mode, len(targets)) else 0
        except EditError as exc:
            print(f"{path}: {exc}", file=sys.stderr)
            failed += 1
        except Exception as exc:
            if not needs_cryptography(exc):
                raise
            print(f"{path}: protected with AES encryption; install 'cryptography' with:  "
                  f"{pip_command('cryptography')}", file=sys.stderr)
            failed += 1
        except KeyboardInterrupt:
            print("\nStopped.", file=sys.stderr)
            return 130
    if changing and len(targets) > 1:
        print(f"\nDone: {changed} changed, {failed} failed, {len(targets) - changed - failed} left as they were.")
    return 1 if failed else 0


def metadata_one(path, kind, changes, args, mode, count):
    """Show, or change, the details of one file. True when the file was (or would be) changed."""
    passwords = args.password or []
    advanced = advanced_changes(args)
    changing = bool(changes or advanced or args.cover or args.cover_first_picture or args.fix_first_chapter
                    or args.add_heading or args.first_chapter_list or args.first_chapter_after
                    or args.edit or args.clean_names)
    reader = None
    if kind == "epub":
        try:
            with zipfile.ZipFile(path) as zf:
                opf_path, _raw, root = epub_package(zf)
                info = epub_details(root, zf, opf_path)
        except (KeyError, ET.ParseError, *ZIP_READ_ERRORS) as exc:
            raise EditError(f"not a readable EPUB ({exc})")
        rows = epub_rows(info)
    else:
        reader, locked = open_pdf_reader(path, passwords)
        info = pdf_details(reader)
        rows = pdf_rows(info)
        if locked and changing:
            raise EditError("this PDF has restrictions or a password, which changing it would remove; make an unlocked "
                            "copy first with unlock-pdfs (no password is needed if it opens without one)")
    if not changing:
        if args.json:
            if kind == "epub" and etree is not None:
                try:
                    full = EpubMeta(path).info()
                except EpubMetaError as exc:
                    raise EditError(str(exc))
            else:
                full = info
            print(json.dumps(full, ensure_ascii=False, indent=2, default=str))
            return False
        print(f"{path}")
        width = max(len(label) for label, _ in rows)
        for label, value in rows:
            if value:
                print(f"  {label:<{width}}  {value}")
        print()
        return False
    todo = dict(changes)
    picked = None
    if args.cover_first_picture and kind == "epub":
        try:
            picked = first_page_picture(path)
        except (KeyError, ET.ParseError, *ZIP_READ_ERRORS) as exc:
            raise EditError(f"not a readable EPUB ({exc})")
    already = bool(picked and picked[2])
    if already:
        picked = None
    if args.edit:
        print(f"\n{path}")
        todo = ask_details(info, kind)
        if todo is None:
            raise EditError("stopped, nothing was changed")
    skipped = sorted(k for k in todo if (kind == "pdf" and k in EPUB_ONLY | {"series_index"}) or
                     (kind == "epub" and k in PDF_ONLY))
    for name in skipped:
        todo.pop(name)
    cover = args.cover if kind == "epub" else None
    notes = []
    if already:
        notes.append("the first picture in the text is the cover already")
    elif args.cover_first_picture and not picked:
        notes.append("no large JPEG or PNG picture was found in the text, so the cover stays as it is"
                     if kind == "epub" else "--cover-first-picture is for EPUBs; skipped")
    if skipped:
        notes.append(f"not available for {kind.upper()}s, skipped: {', '.join(skipped)}")
    if args.cover and kind == "pdf":
        notes.append("a cover cannot be set in a PDF, skipped")
    if args.clean_names and kind == "pdf":
        notes.append("--clean-names renames files inside an EPUB; skipped for a PDF")
    lines, real = [], {}
    for name, new in todo.items():
        old = current_value(info, kind, name)
        if (old or "") != (new or ""):
            lines.append(describe_change(name, old, new))
            real[name] = new
    todo = real
    if cover:
        lines.append(f"  cover: {info['cover'] or '(none)'}  ->  {cover}")
    elif picked:
        lines.append(f"  cover: {info['cover'] or '(none)'}  ->  the picture {posixpath.basename(picked[0])}")
    clean = bool(args.clean_names and kind == "epub")
    if clean:
        with zipfile.ZipFile(path) as names_zf:
            plan = epub_name_plan(names_zf.namelist(), opf_path)
        if plan:
            sample = ", ".join(f"{old} -> {new}" for old, new in list(plan.items())[:3])
            lines.append(f"  file names: {len(plan)} to rename ({sample}{', ...' if len(plan) > 3 else ''})")
        else:
            notes.append("every file name inside the book is already portable")
    if advanced and kind == "pdf":
        notes.append(f"not available for PDFs, skipped: {', '.join(sorted(advanced))}")
        advanced = {}
    for name, value in advanced.items():
        shown = "; ".join(value) if isinstance(value, list) else "yes" if value is True else str(value)
        lines.append(f"  {name}: {show_text(shown, 80) or '(removed)'}")
    if advanced:
        apply_advanced(path, advanced, todo.get("date"))     # refuses bad values before anything is written
    chapter = listing = None

    def agreed(what):
        return args.dry_run or consent_to_fix(f"{path}\n{what}", mode)

    if args.fix_first_chapter and kind == "epub":
        with tempfile.TemporaryDirectory(prefix="booktools-chapter-") as folder:
            trial = os.path.join(folder, "book.epub")
            shutil.copyfile(path, trial)
            try:
                listing = found = fix_contents_page(trial)
                if listing and not agreed("  the printed contents page: make it plain text and remove its false "
                                          "chapter entries"):
                    listing = False
                    shutil.copyfile(path, trial)
                chapter = fix_first_chapter(trial)
                found = found or bool(chapter)
                if chapter and not agreed(f"  first chapter title to tidy: {show_text(chapter, 80)}"):
                    chapter = None
            except (KeyError, *ZIP_READ_ERRORS) as exc:
                raise EditError(f"not a readable EPUB ({exc})")
        if listing:
            lines.append("  the printed contents page: made plain text, its false chapter entries removed")
        if chapter:
            lines.append(f"  first chapter title tidied: {show_text(chapter, 80)}")
        if not found:
            notes.append("no Chapter 1 title that needs tidying was found. What the book has:")
            try:
                notes.extend("  " + line for line in describe_first_chapter(path))
            except ZIP_READ_ERRORS:
                pass
    added = []
    if args.add_heading and kind == "epub":
        with tempfile.TemporaryDirectory(prefix="booktools-heading-") as folder:
            trial = os.path.join(folder, "book.epub")
            shutil.copyfile(path, trial)
            try:
                added, missing = add_headings(trial, args.headings)
            except (KeyError, ET.ParseError, *ZIP_READ_ERRORS) as exc:
                raise EditError(f"not a readable EPUB ({exc})")
        shown = [f'  new heading "{show_text(title, 60)}" before: {show_text(text, 60)}' for title, text in added]
        if added and agreed("\n".join(shown)):
            lines.extend(shown)
        else:
            added = []
        for words in missing:
            notes.append(f'not found in the book: "{show_text(words, 60)}" (if the chapter name is not in the book, '
                         'write "Name=first words of the chapter")')
    first, choice = [], ([], [])
    if (args.chapters or args.first_chapter_after) and kind == "epub":
        offered = []

        def confirm(found_here, how):
            offered.append(how)
            return agreed("\n".join([f"  first chapter {show_text(how, 80)}", *(
                f'  new heading "{show_text(title, 60)}" before: {show_text(text, 60)}' for title, text in found_here)]))

        with tempfile.TemporaryDirectory(prefix="booktools-first-") as folder:
            trial = os.path.join(folder, "book.epub")
            shutil.copyfile(path, trial)
            try:
                first, how, choice = add_first_chapter(trial, args.chapters, args.first_chapter_after or [],
                                                       args.first_chapter_title, confirm)
            except (KeyError, ET.ParseError, *ZIP_READ_ERRORS) as exc:
                raise EditError(f"not a readable EPUB ({exc})")
        if first:
            lines.append(f"  first chapter {show_text(how, 80)}")
            lines.extend(f'  new heading "{show_text(title, 60)}" before: {show_text(text, 60)}' for title, text in first)
        elif not offered:
            notes.append("no first chapter was found: nothing in your list or marker text is in this book")
    print(f"{path}")
    for note in notes:
        print(f"  ({note})")
    if not lines:
        print("  nothing to change.")
        return False
    print("\n".join(lines))
    if args.dry_run:
        print("  (preview only - nothing was saved)")
        return True
    if args.edit:
        answer = ask_yes_no("Save these changes?", True, mode)
        if not answer:
            print("  not saved.")
            return False
    final, in_place = edit_destination(path, args.output, count)
    if not prepare_destination(path, final, in_place, mode):
        print("  Stopped: the existing file was left as it is.", file=sys.stderr)
        return False
    tmp = (path if in_place else final) + ".part"
    note_old_leftovers(os.path.dirname(os.path.abspath(tmp)))
    picked_folder = None
    if picked:
        picked_folder = tempfile.TemporaryDirectory(prefix="booktools-cover-")
        ending = ".png" if picked[1][:4] == b"\x89PNG" else ".jpg"
        cover = os.path.join(picked_folder.name, "cover" + ending)
        with open(cover, "wb") as handle:
            handle.write(picked[1])
    try:
        if kind == "epub":
            if todo or cover or clean:
                done = edit_epub(path, tmp, todo, cover, mode, clean_names=clean)
            else:
                shutil.copyfile(path, tmp)
                done = []
            if listing:
                fix_contents_page(tmp)
            if chapter:
                fix_first_chapter(tmp)
            if added:
                add_headings(tmp, args.headings)
            if first:
                add_first_chapter(tmp, *choice, args.first_chapter_title)
            if advanced:
                book = apply_advanced(tmp, advanced, todo.get("date"))
                try:
                    book.save(backup=False)
                except EpubMetaError as exc:
                    raise EditError(str(exc))
                if book.skipped_unsafe:
                    done.append(f"{len(book.skipped_unsafe)} unsafe file name(s) inside the book were not copied")
            try:
                _verify_epub(path, tmp)
            except CompressError as exc:
                raise EditError(str(exc).replace("the small copy", "the changed book"))
        else:
            done = edit_pdf(path, tmp, reader, todo)
            verify_pdf_pages(tmp, info["pages"])
        saved = commit_edit(tmp, path, final, in_place, not args.no_backup)
    finally:
        if picked_folder:
            picked_folder.cleanup()
        if os.path.exists(tmp):
            os.remove(tmp)
    for note in done:
        print(f"  ({note})")
    print(f"  saved{'' if in_place else ' as ' + final}" + (f"; the old file is kept as {saved}" if saved else ""))
    return True

# ---------------------------------------------------------------------------
# reorder: move chapters (or whole books) around, also into another parent
# ---------------------------------------------------------------------------

class ArrangeError(Exception):
    """A reorder command that cannot be done; the message says why."""


@dataclass
class ArrNode:
    """One entry of the list being arranged: a contents entry, a bookmark, a page or a file."""
    id: int
    title: str
    target: Any = None              # EPUB: (path in the book, fragment) / PDF: page number from 0 / file: its name
    children: list = field(default_factory=list)


REORDER_HELP = r"""
reorder: move the chapters of an EPUB, or the bookmarks and pages of a PDF, into the order (and the
nesting) you want. Whole books of a merged file move too, with everything inside them.

Examples
    python booktools.py reorder "Saga.epub"                        # asks for your moves, one by one
    python booktools.py reorder "Saga.epub" --ui                   # arrange it on a page in your browser
    python booktools.py reorder "Saga.epub" --show                 # only shows the numbered list
    python booktools.py reorder "Saga.epub" --do "move 7 before 2" --do "move 8,9 into 1"
    python booktools.py reorder "Saga.epub" --plan moves.txt       # the same moves, one per line in a file
    python booktools.py reorder "Report.pdf" --pages --do "move 10-12 before 1"   # loose pages

Every entry has a fixed number (shown by --show or the 'list' command); the numbers do not change while you
move things, so you can type all your moves in one go. The moves:

    move 5 before 2           put 5 in front of 2 (the same level as 2)
    move 5 after 2            put 5 behind 2
    move 5 into 2             make 5 the last item inside 2  (add "first" to make it the first)
    move 5 out                take 5 out of its parent, right behind that parent
    move 5 root               put 5 at the end of the top level  (add "first" for the very start)
    up 5 / down 5 [times]     one step up or down among its neighbours
    top 5 / bottom 5          first or last among its neighbours
    indent 5 / outdent 5      go inside the entry above / go out one level
    rename 5 New name         change its title
    move 5,7,10-12 ...        several at once (numbers separated by commas, or ranges)

Moving an entry takes everything inside it along. In an EPUB the reading order follows the contents list
(--toc-only leaves the reading order alone). In a PDF the pages move with their bookmarks (pages before the
first bookmark stay in front). A safety copy "file.epub.bak" (or .pdf.bak) is made before the file is changed (--no-backup skips it).
In the question mode type: list, undo, help, done (save) or quit (leave without saving).
"""


def arrange_walk(forest):
    for node in forest:
        yield node
        yield from arrange_walk(node.children)


def arrange_number(forest):
    """Give the entries their fixed numbers 1, 2, 3 ... in the order they are now."""
    for n, node in enumerate(arrange_walk(forest), 1):
        node.id = n


def arrange_find(forest, node_id, parent=None):
    """(list holding the entry, its place in that list, its parent) or None."""
    for place, node in enumerate(forest):
        if node.id == node_id:
            return forest, place, parent
        found = arrange_find(node.children, node_id, node)
        if found:
            return found
    return None


def arrange_lines(forest, show):
    """The numbered, indented list for the screen; `show(node)` adds what each entry points to."""
    out = []

    def go(level, depth):
        for node in level:
            extra = show(node)
            out.append(f"{'   ' * depth}{node.id:>4}. {show_text(node.title, 70) or '(no title)'}"
                       + (f"   [{extra}]" if extra else ""))
            go(node.children, depth + 1)
    go(forest, 0)
    return out


def arrange_ids(text):
    """'3,5-7' -> [3, 5, 6, 7]."""
    ids = []
    for piece in text.replace(" ", "").split(","):
        found = re.fullmatch(r"(\d+)(?:-(\d+))?", piece)
        if not found:
            raise ArrangeError(f"'{text}' is not a number or a list of numbers like 3,5-7")
        low, high = int(found.group(1)), int(found.group(2) or found.group(1))
        if high < low or high - low > 5000:
            raise ArrangeError(f"'{piece}' is not a sensible range")
        ids += range(low, high + 1)
    return list(dict.fromkeys(ids))


def _contains(node, other):
    return node is other or any(_contains(c, other) for c in node.children)


def arrange_detach(forest, node):
    sibs, place, _parent = arrange_find(forest, node.id)
    del sibs[place]


def arrange_apply(forest, line, nested=True, allow_drop=False):
    """Do one command on the list; returns a sentence about what happened, or raises ArrangeError."""
    words = [w for w in line.replace(";", " ").split() if w.lower() not in ("to", "the", "of")]
    if not words:
        raise ArrangeError("empty command")
    verb = words[0].lower()

    def node_of(node_id):
        found = arrange_find(forest, node_id)
        if not found:
            raise ArrangeError(f"there is no entry number {node_id} (see the list for the numbers)")
        return found[0][found[1]]

    def label(node):
        return f"{node.id} ({show_text(node.title, 40)})"

    if verb == "rename":
        found = re.match(r"\s*rename\s+(\d+)\s+(.+)$", line, re.I)
        if not found:
            raise ArrangeError("use: rename NUMBER New title")
        node = node_of(int(found.group(1)))
        node.title = found.group(2).strip()
        return f"renamed {node.id}"
    if allow_drop and verb in ("drop", "remove", "skip"):
        if len(words) != 2:
            raise ArrangeError("use: drop NUMBERS")
        nodes = [node_of(i) for i in arrange_ids(words[1])]
        for node in nodes:
            arrange_detach(forest, node)
        return f"left out {', '.join(label(n) for n in nodes)}"
    if verb in ("up", "down", "top", "bottom", "first", "last"):
        if len(words) < 2:
            raise ArrangeError(f"use: {verb} NUMBER")
        ids = arrange_ids(words[1])
        if verb in ("up", "down"):
            steps = int(words[2]) if len(words) > 2 and words[2].isdigit() else 1
        nodes = [node_of(i) for i in ids]
        if verb in ("up", "down") and len(nodes) != 1:
            raise ArrangeError(f"{verb} moves one entry at a time")
        for node in nodes:
            sibs, place, _p = arrange_find(forest, node.id)
            if verb == "up":
                new = max(0, place - steps)
            elif verb == "down":
                new = min(len(sibs) - 1, place + steps)
            elif verb in ("top", "first"):
                new = 0
            else:
                new = len(sibs) - 1
            if new == place and len(nodes) == 1:
                raise ArrangeError(f"{label(node)} cannot go further {'up' if new == 0 else 'down'} on its level")
            del sibs[place]
            sibs.insert(new, node)
        return f"moved {', '.join(label(n) for n in nodes)}"
    if verb in ("indent", "outdent"):
        if len(words) != 2:
            raise ArrangeError(f"use: {verb} NUMBERS")
        if not nested:
            raise ArrangeError("this list has no levels, so nothing can go inside anything")
        if verb == "outdent":
            return arrange_apply(forest, f"move {words[1]} out", nested)
        node = node_of(arrange_ids(words[1])[0])
        sibs, place, _p = arrange_find(forest, node.id)
        if place == 0:
            raise ArrangeError(f"{label(node)} is the first on its level, so there is nothing above it to go into")
        return arrange_apply(forest, f"move {words[1]} into {sibs[place - 1].id}", nested)
    if verb not in ("move", "mv"):
        raise ArrangeError(f"unknown command '{words[0]}' (type help for the list of commands)")
    if len(words) < 3:
        raise ArrangeError("use: move NUMBERS before|after|into NUMBER, or move NUMBERS out|root")
    where = words[2].lower()
    if where in ("top", "bottom", "first", "last"):
        return arrange_apply(forest, f"{where} {words[1]}", nested, allow_drop)
    chosen = [node_of(i) for i in arrange_ids(words[1])]
    first = words[-1].lower() == "first"
    if where in ("into", "inside", "in", "under"):
        if not nested:
            raise ArrangeError("this list has no levels, so nothing can go inside anything")
    if where in ("out", "root", "top-level") and not nested and where == "out":
        raise ArrangeError("this list has no levels")
    # entries inside another chosen entry travel with it
    chosen = [n for n in chosen if not any(o is not n and _contains(o, n) for o in chosen)]
    if where in ("before", "after", "into", "inside", "in", "under"):
        if len(words) < 4:
            raise ArrangeError(f"use: move NUMBERS {where} NUMBER")
        anchor = node_of(int(words[3])) if words[3].isdigit() else None
        if anchor is None:
            raise ArrangeError(f"'{words[3]}' is not an entry number")
        if any(_contains(n, anchor) for n in chosen):
            raise ArrangeError(f"{label(anchor)} is part of what you are moving, so it cannot be the destination")
        for node in chosen:
            arrange_detach(forest, node)
        if where in ("before", "after"):
            sibs, place, _p = arrange_find(forest, anchor.id)
            at = place if where == "before" else place + 1
            sibs[at:at] = chosen
        else:
            at = 0 if first else len(anchor.children)
            anchor.children[at:at] = chosen
        return f"moved {', '.join(label(n) for n in chosen)} {where} {label(anchor)}"
    if where == "out":
        if not nested:
            raise ArrangeError("this list has no levels")
        last_after = {}
        for node in chosen:
            _s, _pl, parent = arrange_find(forest, node.id)
            if parent is None:
                raise ArrangeError(f"{label(node)} is already on the top level")
        for node in chosen:
            _s, _pl, parent = arrange_find(forest, node.id)
            arrange_detach(forest, node)
            sibs, place, _gp = arrange_find(forest, parent.id)
            anchor_place = place
            if id(parent) in last_after:
                anchor_place = next(i for i, s in enumerate(sibs) if s is last_after[id(parent)])
            sibs.insert(anchor_place + 1, node)
            last_after[id(parent)] = node
        return f"took {', '.join(label(n) for n in chosen)} out of their parent"
    if where in ("root", "top-level", "toplevel"):
        for node in chosen:
            arrange_detach(forest, node)
        at = 0 if first else len(forest)
        forest[at:at] = chosen
        return f"moved {', '.join(label(n) for n in chosen)} to the top level"
    raise ArrangeError(f"'{words[2]}' is not before, after, into, out or root")


HELP_SHORT = """commands:  move 5 before 2 | move 5 after 2 | move 5 into 2 [first] | move 5 out | move 5 root [first]
           up 5 [n] | down 5 [n] | top 5 | bottom 5 | indent 5 | outdent 5 | rename 5 New title
           several at once: move 5,7,10-12 into 2      list | undo | done (save) | quit (leave)"""


def arrange_session(forest, show, nested=True, allow_drop=False, intro=""):
    """Ask for moves until the person says done. Returns True to save, False to leave."""
    history = []
    print(intro or "")
    print("\n".join(arrange_lines(forest, show)))
    print(HELP_SHORT)
    while True:
        try:
            line = input("move> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("", file=sys.stderr)
            return False
        low = line.lower()
        if not line:
            continue
        if low in ("done", "save", "d", "go", "ok"):
            return True
        if low in ("quit", "q", "cancel", "exit"):
            if history and ask_yes_no("Leave without saving your moves?", False) is False:
                continue
            return False
        if low in ("list", "l", "ls"):
            print("\n".join(arrange_lines(forest, show)))
            continue
        if low in ("help", "?", "h"):
            print(REORDER_HELP)
            continue
        if low == "undo":
            if history:
                forest[:] = history.pop()
                print("undone.")
            else:
                print("nothing to undo.")
            continue
        before = copy.deepcopy(forest)
        try:
            print(arrange_apply(forest, line, nested, allow_drop))
            history.append(before)
        except ArrangeError as exc:
            print(f"cannot do that: {exc}")


def arrange_commands(args):
    """The moves given with --plan and --do, in that order."""
    commands = []
    if args.plan:
        try:
            with open(args.plan, encoding="utf-8-sig") as fh:
                for raw in fh:
                    line = raw.split("#", 1)[0].strip()
                    if line:
                        commands.append(line)
        except OSError as exc:
            raise EditError(f"cannot read the plan file {args.plan} ({exc.strerror or exc})")
    return commands + list(args.do or [])


# --------------------------------------------------------------------------- EPUB contents list

def _rel_href(from_file, path, fragment=""):
    base = posixpath.dirname(from_file) or "."
    return quote(posixpath.relpath(path, base)) + (f"#{fragment}" if fragment else "")


def epub_contents(zf, opf_path, root):
    """(forest, toc files) of an EPUB: the entries of its contents list, and where that list is stored."""
    folder = posixpath.dirname(opf_path)
    manifest = next((c for c in root if local(c.tag) == "manifest"), None)
    items = [i for i in (manifest if manifest is not None else []) if local(i.tag) == "item"]
    names = set(zf.namelist())

    def full(item):
        return posixpath.normpath(posixpath.join(folder, unquote(item.get("href", ""))))

    def target(base, src):
        if not src or is_external(src):
            return None
        path, _hash, frag = src.partition("#")
        joined = posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(path))) if path else base
        return (joined, unquote(frag))

    nav = next((i for i in items if "nav" in (i.get("properties") or "").split() and full(i) in names), None)
    if nav is None:                                 # a contents page that was never labelled as one
        found = find_toc_page(
            [(i.get("id"), full(i)) for i in items
             if (i.get("media-type") or "") in HTML_PAGE_TYPES and full(i) in names],
            lambda path: read_cover_markup(zf.read, path))
        nav = next((i for i in items if found and i.get("id") == found[0]), None)
    spine = next((c for c in root if local(c.tag) == "spine"), None)
    ncx_id = spine.get("toc") if spine is not None else None
    ncx = next((i for i in items if (i.get("media-type") == "application/x-dtbncx+xml" or i.get("id") == ncx_id)
                and full(i) in names), None)
    files = {"nav": full(nav) if nav is not None else None, "ncx": full(ncx) if ncx is not None else None}
    forest = []
    if nav is not None:
        try:
            doc = parse_xml(zf.read(files["nav"]))
        except (ET.ParseError, KeyError):
            doc = None
        if doc is not None:
            toc = next((e for e in doc.iter() if local(e.tag) == "nav"
                        and "toc" in (e.get(f"{{{NS_OPS}}}type") or e.get("type") or "").split()), None)
            ol = next((c for c in (toc if toc is not None else []) if local(c.tag) == "ol"), None)

            def walk_ol(ol_el):
                out = []
                for li in ol_el:
                    if local(li.tag) != "li":
                        continue
                    label = next((c for c in li if local(c.tag) in ("a", "span")), None)
                    node = ArrNode(0, _plain(label) if label is not None else _plain(li),
                                   target(files["nav"], label.get("href")) if label is not None and local(label.tag) == "a" else None)
                    sub = next((c for c in li if local(c.tag) == "ol"), None)
                    node.children = walk_ol(sub) if sub is not None else []
                    out.append(node)
                return out
            if ol is not None:
                forest = walk_ol(ol)
    if not forest and ncx is not None:
        try:
            doc = parse_xml(zf.read(files["ncx"]))
        except (ET.ParseError, KeyError):
            doc = None
        if doc is not None:
            def walk_points(parent):
                out = []
                for point in parent:
                    if local(point.tag) != "navPoint":
                        continue
                    text = next((_plain(t) for t in point.iter() if local(t.tag) == "text"), "")
                    content = next((c for c in point if local(c.tag) == "content"), None)
                    out.append(ArrNode(0, text, target(files["ncx"], content.get("src")) if content is not None else None,
                                       walk_points(point)))
                return out
            nav_map = next((e for e in doc if local(e.tag) == "navMap"), None)
            forest = walk_points(nav_map) if nav_map is not None else []
    if not forest:
        raise EditError("this book has no contents list (table of contents) to rearrange")
    arrange_number(forest)
    return forest, files


def _first_target(node):
    if node.target:
        return node.target
    for child in node.children:
        found = _first_target(child)
        if found:
            return found
    return None


def _out_nodes(nodes, toc_file):
    """OutNode entries for render_ncx / render_nav, with links worked out from the file that holds the list."""
    out = []
    for node in nodes:
        point = _first_target(node)
        if not point:
            continue
        out.append(OutNode(node.title or "(untitled)", _rel_href(toc_file, point[0], point[1]),
                           _out_nodes(node.children, toc_file)))
    return out


def opens_with_its_cover(path):
    """(cover picture path or None, True when the book's first page shows that picture)."""
    with zipfile.ZipFile(path) as zf:
        opf_path, _raw, root = epub_package(zf)
        choice, _item = package_cover(root, opf_path, zf)
        if choice is None:
            return None, False
        folder = posixpath.dirname(opf_path)
        ids = {i.get("id"): i for m in root if local(m.tag) == "manifest" for i in m if local(i.tag) == "item"}
        spine = next((c for c in root if local(c.tag) == "spine"), None)
        for ref in (spine if spine is not None else []):
            item = ids.get(ref.get("idref"))
            if item is None or (item.get("media-type") or "") not in HTML_PAGE_TYPES:
                continue
            page = resolve_href(item.get("href") or "", folder)[0]
            markup = read_cover_markup(zf.read, page)
            return choice.path, bool(markup) and choice.path in pictures_on_page(page, markup)
        return choice.path, False


def edit_epub_contents(src, dst, forest, files, toc_only=False):
    """Write a copy of an EPUB whose contents list (and, unless toc_only, reading order) follows `forest`."""
    with zipfile.ZipFile(src) as zf:
        opf_path, raw, root = epub_package(zf)
        opf_text = raw.decode("utf-8-sig", "replace")
        changes, notes = {}, []
        if files["ncx"]:
            text = zf.read(files["ncx"]).decode("utf-8-sig", "replace")
            nodes = _out_nodes(forest, files["ncx"])
            rendered = render_ncx("x", "x", nodes)
            new_map = re.search(r"<navMap>.*?</navMap>", rendered, re.S).group(0)
            text, count = re.subn(r"<(?:\w+:)?navMap\b.*?</(?:\w+:)?navMap\s*>", lambda m: new_map, text, count=1,
                                  flags=re.S)
            if not count:
                raise EditError("the book's .ncx contents file has no navMap")
            text = re.sub(r"""(name\s*=\s*["']dtb:depth["']\s+content\s*=\s*["'])\d+""",
                          lambda m: m.group(1) + str(max(1, depth(nodes))), text)
            changes[files["ncx"]] = text.encode("utf-8")
        if files["nav"]:
            text = zf.read(files["nav"]).decode("utf-8-sig", "replace")
            nodes = _out_nodes(forest, files["nav"])
            rendered = render_nav("x", "en", "x", nodes)
            new_list = rendered[rendered.index("<ol>"):rendered.rindex("</ol>") + 5]
            found = re.search(r"""(<nav\b[^>]*(?:epub:type|type)\s*=\s*["'][^"']*\btoc\b[^"']*["'][^>]*>)(.*?)(</nav\s*>)""",
                              text, re.S)
            if not found:
                raise EditError("the book's navigation file has no contents list")
            body = found.group(2)
            start, end = body.find("<ol"), body.rfind("</ol>")
            body = (body[:start] + new_list + body[end + 5:]) if start >= 0 and end >= 0 else body + new_list
            text = text[:found.start(2)] + body + text[found.end(2):]
            changes[files["nav"]] = text.encode("utf-8")
        if not toc_only:
            moved = respine(zf, opf_path, opf_text, root, forest, changes)
            if moved:
                notes.append(f"reading order rearranged ({moved} sections moved)")
        for name, data in changes.items():
            try:
                parse_xml(data)
            except ET.ParseError as exc:
                raise EditError(f"the changed file {name} would be broken ({exc}); nothing was saved")
    unsafe = rewrite_zip(src, dst, changes)
    if unsafe:
        notes.append(f"{len(unsafe)} entr{'y' if len(unsafe) == 1 else 'ies'} with a path that climbs out of the "
                     f"book (for example {unsafe[0]}) {'was' if len(unsafe) == 1 else 'were'} not copied")
    if not toc_only and any(n.startswith("reading order") for n in notes):
        try:
            _cover, was = opens_with_its_cover(src)
            _cover, now = opens_with_its_cover(dst)
        except (KeyError, ET.ParseError, *ZIP_READ_ERRORS):
            was = now = False
        if was and not now:
            notes.append(f"the book used to open with its cover ({_cover}) but no longer does; the cover itself "
                         f"(library thumbnail) was left as it was. To change it use: metadata --cover PICTURE")
    return notes


def respine(zf, opf_path, opf_text, root, forest, changes):
    """Rearrange the reading order (spine) so it follows the contents list; returns how many sections moved."""
    folder = posixpath.dirname(opf_path)
    manifest = next((c for c in root if local(c.tag) == "manifest"), None)
    path_of = {i.get("id"): posixpath.normpath(posixpath.join(folder, unquote(i.get("href", ""))))
               for i in (manifest if manifest is not None else []) if local(i.tag) == "item"}
    block = re.search(r"(<(?:\w+:)?spine\b[^>]*>)(.*?)(</(?:\w+:)?spine\s*>)", opf_text, re.S)
    if not block:
        return 0
    refs = list(re.finditer(r"<(?:\w+:)?itemref\b[^>]*?(?:/>|>.*?</(?:\w+:)?itemref\s*>)", block.group(2), re.S))
    paths = []
    for ref in refs:
        found = re.search(r"""idref\s*=\s*["']([^"']*)["']""", ref.group(0))
        paths.append(path_of.get(found.group(1)) if found else None)
    order = []
    for node in arrange_walk(forest):
        if node.target and node.target[0] in paths and node.target[0] not in order:
            order.append(node.target[0])
    groups, front, current = {}, [], None
    for ref, path in zip(refs, paths):
        if path in order:
            current = path
        if current is None:
            front.append(ref.group(0))
        else:
            groups.setdefault(current, []).append(ref.group(0))
    new = front + [t for p in order for t in groups.get(p, [])]
    old = [r.group(0) for r in refs]
    if new == old:
        return 0
    pieces, last = [], 0
    for ref, text in zip(refs, new):
        pieces.append(block.group(2)[last:ref.start()] + text)
        last = ref.end()
    inner = "".join(pieces) + block.group(2)[last:]
    changes[opf_path] = (opf_text[:block.start(2)] + inner + opf_text[block.end(2):]).encode("utf-8")
    return sum(1 for a, b in zip(old, new) if a != b)


# --------------------------------------------------------------------------- PDF bookmarks and pages

def pdf_forest(reader, pages_mode=False):
    """The bookmarks of a PDF as a list of entries, or (pages_mode) one entry per page."""
    total = len(reader.pages)
    if pages_mode:
        forest = [ArrNode(0, f"Page {n}", n - 1) for n in range(1, total + 1)]
        arrange_number(forest)
        return forest
    dropped = [0]

    def walk(items):
        out = []
        for item in items:
            if isinstance(item, list):
                if out:
                    out[-1].children = walk(item)
                else:
                    out.extend(walk(item))
                continue
            try:
                page = reader.get_destination_page_number(item)
            except Exception:
                page = None
            out.append(ArrNode(0, str(getattr(item, "title", "") or "").strip(), page if page is not None and page >= 0 else None))
        return out

    def settle(nodes):
        kept = []
        for node in nodes:
            node.children = settle(node.children)
            if node.target is None and node.children:
                node.target = node.children[0].target
            if node.target is None:
                dropped[0] += 1
                continue
            kept.append(node)
        return kept
    try:
        forest = settle(walk(reader.outline))
    except Exception as exc:
        raise EditError(f"the bookmarks cannot be read ({exc})")
    if not forest:
        raise EditError("this PDF has no bookmarks to rearrange; use --pages to move loose pages instead")
    arrange_number(forest)
    pdf_forest.dropped = dropped[0]
    return forest


def pdf_blocks(forest, total):
    """({entry number: its pages}, the pages before the first entry): the pages each bookmark owns."""
    order = list(arrange_walk(forest))
    starts = [n.target for n in order]
    if any(b < a for a, b in zip(starts, starts[1:])):
        raise EditError("the bookmarks are not in page order, so the pages cannot be matched to them; "
                        "use --pages to move loose pages instead")
    blocks = {}
    for n, node in enumerate(order):
        if n + 1 < len(order) and starts[n + 1] == starts[n]:
            blocks[node.id] = []
        else:
            end = starts[n + 1] if n + 1 < len(order) else total
            blocks[node.id] = list(range(starts[n], end))
    return blocks, list(range(0, starts[0]))


def edit_pdf_order(src, dst, reader, original, forest, pages_mode):
    """Write a copy of a PDF with its pages and bookmarks in the new order."""
    total = len(reader.pages)
    writer = PdfWriter()
    if pages_mode:
        order = [node.target for node in forest]
        where = {page: n for n, page in enumerate(order)}
        try:
            old_marks = pdf_forest(reader)
        except EditError:
            old_marks = []
        outline = lambda: _write_outline(writer, old_marks, lambda page: where.get(page, 0))   # noqa: E731
    else:
        blocks, front = pdf_blocks(original, total)
        order, starts = list(front), {}
        for node in arrange_walk(forest):
            starts[node.id] = min(len(order), total - 1)
            order += blocks[node.id]
        outline = lambda: _write_outline(writer, forest, None, starts)   # noqa: E731
    if sorted(order) != list(range(total)):
        raise EditError("internal error: the new page order lost or doubled pages; nothing was saved")
    writer.append(reader, pages=order, import_outline=False)
    if reader.metadata:
        writer.add_metadata({k: v for k, v in dict(reader.metadata).items()})
    outline()
    try:
        with open(dst, "wb") as fh:
            writer.write(fh)
    except OSError as exc:
        raise EditError(f"cannot write the file ({exc.strerror or exc})")


def _write_outline(writer, forest, page_map, starts=None, parent=None):
    for node in forest:
        page = starts[node.id] if starts is not None else page_map(node.target)
        item = writer.add_outline_item(
            title=node.title or "(untitled)",
            page_number=page,
            parent=parent,
        )
        _write_outline(writer, node.children, page_map, starts, item)


# --------------------------------------------------------------------------- the command

def build_reorder_parser():
    """The command line of reorder (also used to build the settings file)."""
    parser = argparse.ArgumentParser(prog=f"{PROG} reorder", description=REORDER_HELP,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    add_answer_options(parser)
    parser.add_argument("file", metavar="FILE", help="the EPUB or PDF to rearrange")
    parser.add_argument("--show", action="store_true", help="only show the numbered list of chapters, change nothing")
    parser.add_argument("--do", action="append", metavar="MOVE",
                        help='one move, e.g. --do "move 7 before 2"; repeat it for more (done in the order given); '
                             "without --do and --plan you are asked for moves one by one")
    parser.add_argument("--plan", metavar="FILE", help="a text file with one move per line (# starts a comment)")
    parser.add_argument("--ui", action="store_true",
                        help="arrange the list on a page in your browser (drag, or use the buttons); when you press "
                             "Save the page sends the matching command to this terminal, which prints and runs it")
    parser.add_argument("--no-browser", action="store_true", help="with --ui: only print the address, do not open it")
    parser.add_argument("--port", type=int, default=0, metavar="PORT",
                        help="with --ui: the port of the page (default: any free one)")
    parser.add_argument("--pages", action="store_true",
                        help="PDF only: move single pages instead of bookmarks (bookmarks follow their pages)")
    parser.add_argument("--toc-only", action="store_true",
                        help="EPUB only: change the contents list but leave the reading order as it is")
    parser.add_argument("-o", "--output", metavar="FILE",
                        help="do not change the file: save the rearranged copy under this name "
                             "(or in this folder, when it has no .epub / .pdf ending)")
    parser.add_argument("--no-backup", action="store_true", help='no safety copy "file.epub.bak" / "file.pdf.bak" when changing in place')
    parser.add_argument("--dry-run", action="store_true", help="show the result of the moves, save nothing")
    parser.add_argument("-p", "--password", action="append", metavar="PASSWORD",
                        help="password for locked PDFs; repeat it to try several")
    add_config_options(parser)
    return parser


def reorder_main(argv=None):
    parser = build_reorder_parser()
    args = parse_with_settings(parser, "reorder", argv)
    mode = answer_mode(args)
    path = args.file
    lower = path.lower()
    if not os.path.isfile(path):
        parser.error(f"file not found: {path}")
    if not lower.endswith((".epub", ".pdf")):
        parser.error("reorder works on .epub and .pdf files")
    kind = "epub" if lower.endswith(".epub") else "pdf"
    if args.pages and kind != "pdf":
        parser.error("--pages is for PDFs")
    if args.toc_only and kind != "epub":
        parser.error("--toc-only is for EPUBs")
    try:
        commands = arrange_commands(args)
        reader = None
        if kind == "epub":
            try:
                with zipfile.ZipFile(path) as zf:
                    opf_path, _raw, root = epub_package(zf)
                    forest, files = epub_contents(zf, opf_path, root)
            except (zipfile.BadZipFile, OSError) as exc:
                raise EditError(f"not a readable EPUB ({exc})")
            show = lambda n: n.target[0] + (f"#{n.target[1]}" if n.target[1] else "") if n.target else ""   # noqa: E731
        else:
            reader, locked = open_pdf_reader(path, args.password or [])
            if locked and not (args.show):
                raise EditError("this PDF has restrictions or a password, which rearranging would remove; make an "
                                "unlocked copy first with unlock-pdfs (no password is needed if it opens without one)")
            forest = pdf_forest(reader, args.pages)
            show = lambda n: f"page {n.target + 1}"   # noqa: E731
            if getattr(pdf_forest, "dropped", 0) and not args.pages:
                warn(f"{pdf_forest.dropped} bookmark(s) point nowhere and are left out")
        original = copy.deepcopy(forest)
        nested = not args.pages
        if args.ui and (commands or args.show):
            parser.error("--ui cannot be combined with --do, --plan or --show")
        if args.show:
            print(f"{path}")
            print("\n".join(arrange_lines(forest, show)))
            return 0
        if args.ui:
            commands = reorder_in_browser(args, original, show, nested, path)
            if commands is None:
                print("Stopped: nothing was changed.", file=sys.stderr)
                return 1
        if commands:
            for command in commands:
                try:
                    print(arrange_apply(forest, command, nested))
                except ArrangeError as exc:
                    raise EditError(f"'{command}': {exc}. Nothing was changed.")
        elif not args.ui:
            if not sys.stdin or not sys.stdin.isatty():
                parser.error("without a terminal, give the moves with --do or --plan (or use --show to see the numbers)")
            if not arrange_session(forest, show, nested, intro=f"{path}\nMove things until it looks right, then type done."):
                print("Stopped: nothing was changed.", file=sys.stderr)
                return 1
        if [(n.id, n.title) for n in arrange_walk(forest)] == [(n.id, n.title) for n in arrange_walk(original)] \
                and _shape(forest) == _shape(original):
            print("Nothing moved, so the file was left as it is.")
            return 0
        print("\nNew order:")
        print("\n".join(arrange_lines(forest, show)))
        if args.dry_run:
            print("(preview only - nothing was saved)")
            return 0
        final, in_place = edit_destination(path, args.output, 1)
        if not prepare_destination(path, final, in_place, mode):
            print("Stopped: the existing file was left as it is.", file=sys.stderr)
            return 1
        tmp = (path if in_place else final) + ".part"
        note_old_leftovers(os.path.dirname(os.path.abspath(tmp)))
        try:
            notes = []
            if kind == "epub":
                notes = edit_epub_contents(path, tmp, forest, files, args.toc_only)
                try:
                    _verify_epub(path, tmp)
                except CompressError as exc:
                    raise EditError(str(exc).replace("the small copy", "the rearranged book"))
            else:
                edit_pdf_order(path, tmp, reader, original, forest, args.pages)
                verify_pdf_pages(tmp, len(reader.pages))
            saved = commit_edit(tmp, path, final, in_place, not args.no_backup)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        for note in notes:
            print(f"({note})")
        print(f"Saved{'' if in_place else ' as ' + final}" + (f"; the old file is kept as {saved}" if saved else ""))
        return 0
    except EditError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


def _shape(forest):
    return [(n.id, _shape(n.children)) for n in forest]


# --------------------------------------------------------------------------- the browser page (reorder --ui)

def quote_arg(text):
    """One word of a command line, quoted so a terminal reads it back the same."""
    if os.name == "nt":
        return '"' + text.replace('"', '""') + '"' if re.search(r'[\s"&|<>^]', text) or not text else text
    return shlex.quote(text)


def moves_between(original, final):
    """The commands ('move 5 before 2', 'rename 3 X' ...) that turn the `original` list into the `final` one."""
    work = copy.deepcopy(original)
    commands = []
    info, siblings = {}, {None: [n.id for n in final]}

    def note(level, parent):
        for place, node in enumerate(level):
            info[node.id] = (parent, place)
            siblings[node.id] = [c.id for c in node.children]
            note(node.children, node.id)
    note(final, None)
    for node in arrange_walk(final):
        parent_id, place = info[node.id]
        sibs, here, parent = arrange_find(work, node.id)
        if parent_id is None:
            target = work
        else:
            holder, at, _gp = arrange_find(work, parent_id)
            target = holder[at].children
        wanted = siblings[parent_id]
        if (parent.id if parent else None) == parent_id and [n.id for n in target[:place + 1]] == wanted[:place + 1]:
            continue
        if place < len(target):
            command = f"move {node.id} before {target[place].id}"
        elif parent_id is None:
            command = f"move {node.id} root"
        else:
            command = f"move {node.id} into {parent_id}"
        arrange_apply(work, command)
        commands.append(command)
    titles = {n.id: n.title for n in arrange_walk(final)}
    for node in arrange_walk(work):
        if node.title != titles[node.id]:
            command = f"rename {node.id} {titles[node.id]}"
            arrange_apply(work, command)
            commands.append(command)
    if _shape(work) != _shape(final):
        raise ArrangeError("internal error: the moves do not give the list you made")
    return commands


def forest_from_json(data, original):
    """The list the browser page sends back, checked against the original (same entries, none lost or doubled)."""
    known = {n.id: n for n in arrange_walk(original)}
    seen = set()

    def build(level, depth):
        if not isinstance(level, list) or depth > 60:
            raise ArrangeError("the list from the page is not valid")
        out = []
        for item in level:
            if not isinstance(item, dict) or item.get("id") not in known or item["id"] in seen:
                raise ArrangeError("the list from the page does not match the book")
            seen.add(item["id"])
            title = " ".join(str(item.get("title", "")).split())
            out.append(ArrNode(item["id"], title, known[item["id"]].target, build(item.get("children", []), depth + 1)))
        return out
    final = build(data, 0)
    if seen != set(known):
        raise ArrangeError("the list from the page lost some entries")
    return final


REORDER_PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Reorder</title>
<style>
:root{--bg:#fafaf7;--fg:#1d1d1b;--mut:#77756d;--line:#dcdacf;--card:#fff;--acc:#2f6f4e;--hi:#e4f1ea;--bad:#b3261e}
@media(prefers-color-scheme:dark){:root{--bg:#181816;--fg:#ecebe4;--mut:#9a988e;--line:#37362f;--card:#22221f;--acc:#6fcf9c;--hi:#20342a;--bad:#f2b8b5}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:16px/1.35 system-ui,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 16px}
h1{font-size:17px;margin:0 0 2px}p.sub{margin:0 0 8px;color:var(--mut);font-size:13px}
.bar{display:flex;flex-wrap:wrap;gap:6px}
button{font:inherit;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:8px;padding:6px 10px;cursor:pointer}
button:disabled{opacity:.35;cursor:default}button.main{background:var(--acc);color:#fff;border-color:var(--acc)}
@media(prefers-color-scheme:dark){button.main{color:#111}}
main{padding:10px 16px 90px;max-width:900px}
.row{display:flex;align-items:center;gap:6px;border:1px solid var(--line);background:var(--card);border-radius:8px;margin:4px 0;padding:4px 6px}
.row.sel{outline:2px solid var(--acc)}.row.before{box-shadow:0 -3px 0 var(--acc)}.row.after{box-shadow:0 3px 0 var(--acc)}.row.into{background:var(--hi)}
.grip{cursor:grab;color:var(--mut);padding:0 4px;user-select:none}.tw{width:22px;text-align:center;color:var(--mut);cursor:pointer;user-select:none}
.t{flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.t small{color:var(--mut);margin-left:8px}
.row input{flex:1;font:inherit;min-width:0}
.mini{padding:2px 8px}.kids{margin-left:0}
#msg{padding:10px 16px;margin:8px 16px;border-radius:8px;display:none}#msg.ok{display:block;background:var(--hi)}#msg.bad{display:block;color:var(--bad);border:1px solid var(--bad)}
@media(max-width:640px){.t small{display:none}.mini{padding:2px 6px}.row{gap:3px}}
code{display:block;white-space:pre-wrap;word-break:break-all;margin-top:6px;font-size:13px}
</style></head><body>
<header><h1 id="name"></h1>
<p class="sub">Drag the grip (top part of a row = before it, middle = inside it, bottom = after it), or use the buttons. Moving an entry moves everything inside it.</p>
<div class="bar"><button id="undo">Undo</button><button id="reset">Reset</button><button id="open">Expand all</button><button id="shut">Collapse all</button>
<button id="cancel">Cancel</button><button id="save" class="main">Save</button></div></header>
<div id="msg"></div><main id="list"></main>
<script>
const token=location.pathname.split('/')[1];let tree=[],orig='',nested=true,undo=[],shut=new Set(),sel=null,dragId=null;
const $=s=>document.querySelector(s);
function find(list,id,parent){for(let i=0;i<list.length;i++){if(list[i].id===id)return{list,i,parent};const r=find(list[i].children,id,list[i]);if(r)return r}return null}
function inside(n,id){return n.id===id||n.children.some(c=>inside(c,id))}
function snap(){undo.push(JSON.stringify(tree));if(undo.length>200)undo.shift()}
function take(id){const f=find(tree,id);return f.list.splice(f.i,1)[0]}
function place(id,where,anchor){const a=find(tree,id),t=find(tree,anchor);if(!a||!t||id===anchor)return;
 const node=a.list[a.i];if(inside(node,anchor))return;if(where==='into'&&!nested)where='after';snap();take(id);const f=find(tree,anchor);
 if(where==='into'){f.list[f.i].children.push(node);shut.delete(anchor)}else f.list.splice(where==='before'?f.i:f.i+1,0,node);sel=id;draw()}
function step(id,d){const f=find(tree,id);const j=f.i+d;if(j<0||j>=f.list.length)return;snap();const x=f.list.splice(f.i,1)[0];f.list.splice(j,0,x);draw()}
function indent(id){const f=find(tree,id);if(!nested||f.i===0)return;snap();const x=f.list.splice(f.i,1)[0];const p=f.list[f.i-1];p.children.push(x);shut.delete(p.id);draw()}
function outdent(id){const f=find(tree,id);if(!f.parent)return;snap();const x=f.list.splice(f.i,1)[0];const g=find(tree,f.parent.id);g.list.splice(g.i+1,0,x);draw()}
function rename(id){sel=id;draw(true)}
function count(l){return l.reduce((n,c)=>n+1+count(c.children),0)}
function draw(edit){const box=$('#list');box.innerHTML='';
 (function go(list,depth){list.forEach((n,i)=>{const r=document.createElement('div');r.className='row'+(n.id===sel?' sel':'');r.style.marginLeft=(depth*22)+'px';r.dataset.id=n.id;
  const g=document.createElement('span');g.className='grip';g.textContent='\u2630';g.draggable=true;g.title='drag';
  g.addEventListener('dragstart',e=>{dragId=n.id;e.dataTransfer.setData('text/plain',String(n.id));e.dataTransfer.effectAllowed='move'});
  g.addEventListener('dragend',()=>{dragId=null;document.querySelectorAll('.row').forEach(x=>x.classList.remove('before','after','into'))});
  r.addEventListener('dragover',e=>{if(dragId===null)return;e.preventDefault();const b=r.getBoundingClientRect(),y=(e.clientY-b.top)/b.height;
   r.classList.remove('before','after','into');r.classList.add(y<.28?'before':y>.72?'after':(nested?'into':(y<.5?'before':'after')))});
  r.addEventListener('dragleave',()=>r.classList.remove('before','after','into'));
  r.addEventListener('drop',e=>{e.preventDefault();const c=r.classList.contains('before')?'before':r.classList.contains('after')?'after':'into';r.classList.remove('before','after','into');if(dragId!==null)place(dragId,c,n.id);dragId=null});
  const tw=document.createElement('span');tw.className='tw';if(n.children.length){tw.textContent=shut.has(n.id)?'\u25B8':'\u25BE';tw.onclick=()=>{shut.has(n.id)?shut.delete(n.id):shut.add(n.id);draw()}}
  let t;if(edit&&n.id===sel){t=document.createElement('input');t.value=n.title;const done=()=>{if(t.value.trim()&&t.value!==n.title){snap();n.title=t.value.trim()}sel=n.id;draw()};t.onblur=done;t.onkeydown=e=>{if(e.key==='Enter')done();if(e.key==='Escape'){t.onblur=null;draw()}};setTimeout(()=>t.focus(),0)}
  else{t=document.createElement('span');t.className='t';t.textContent=n.title||'(no title)';const h=document.createElement('small');h.textContent=n.hint+(n.children.length?'  ('+count(n.children)+' inside)':'');t.appendChild(h);t.onclick=()=>{sel=n.id;draw()};t.ondblclick=()=>rename(n.id)}
  r.append(g,tw,t);
  const mk=(s,tip,fn,off)=>{const b=document.createElement('button');b.className='mini';b.textContent=s;b.title=tip;b.disabled=!!off;b.onclick=ev=>{ev.stopPropagation();fn()};r.appendChild(b)};
  const f=find(tree,n.id);mk('\u2191','up',()=>step(n.id,-1),f.i===0);mk('\u2193','down',()=>step(n.id,1),f.i===f.list.length-1);
  mk('\u21E5','go inside the entry above',()=>indent(n.id),!nested||f.i===0);mk('\u21E4','go out one level',()=>outdent(n.id),!f.parent);mk('\u270E','rename',()=>rename(n.id));
  box.appendChild(r);if(n.children.length&&!shut.has(n.id))go(n.children,depth+1)})})(tree,0);
 $('#undo').disabled=!undo.length;$('#reset').disabled=JSON.stringify(tree)===orig}
function say(text,cls,code){const m=$('#msg');m.className=cls;m.textContent=text;if(code){const c=document.createElement('code');c.textContent=code;m.appendChild(c)}}
async function post(what,body){const r=await fetch('/'+token+'/'+what,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{})});return[r.ok,await r.json()]}
$('#undo').onclick=()=>{if(undo.length){tree=JSON.parse(undo.pop());draw()}};
$('#reset').onclick=()=>{snap();tree=JSON.parse(orig);draw()};
$('#open').onclick=()=>{shut.clear();draw()};
$('#shut').onclick=()=>{(function go(l){l.forEach(n=>{if(n.children.length){shut.add(n.id);go(n.children)}})})(tree);draw()};
$('#save').onclick=async()=>{$('#save').disabled=true;const[ok,d]=await post('save',tree);if(ok){say('Saved. This command was sent to your terminal, which is doing the work now. You can close this tab.','ok',d.command)}else{$('#save').disabled=false;say(d.error,'bad')}};
$('#cancel').onclick=async()=>{await post('cancel');say('Cancelled: nothing was changed. You can close this tab.','ok')};
fetch('/'+token+'/data').then(r=>r.json()).then(d=>{tree=d.tree;orig=JSON.stringify(tree);nested=d.nested;$('#name').textContent=d.name;if(count(tree)>150)(function go(l){l.forEach(n=>{if(n.children.length){shut.add(n.id);go(n.children)}})})(tree);draw()});
</script></body></html>
"""


def reorder_in_browser(args, original, show, nested, path):
    """--ui: let the person arrange the list on a page in the browser. Returns the moves, or None when cancelled."""
    import http.server
    import secrets
    import threading
    token = secrets.token_urlsafe(16)
    done = threading.Event()
    result = {"commands": None}

    def line_for(commands):
        words = [f"python {PROG}", "reorder", quote_arg(path)]
        for flag, on in (("--pages", args.pages), ("--toc-only", args.toc_only), ("--no-backup", args.no_backup)):
            if on:
                words.append(flag)
        if args.output:
            words += ["-o", quote_arg(args.output)]
        words += ["--do " + quote_arg(c) for c in commands]
        return " ".join(words)

    def tree_json(level):
        return [{"id": n.id, "title": n.title, "hint": show(n), "children": tree_json(n.children)} for n in level]

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, kind="application/json"):
            data = body if isinstance(body, bytes) else body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; "
                             "style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(data)

        def allowed(self):
            port = self.server.server_address[1]
            return self.headers.get("Host", "") in (f"127.0.0.1:{port}", f"localhost:{port}") \
                and self.path.split("?")[0].startswith(f"/{token}/")

        def do_GET(self):
            if not self.allowed():
                return self.send(404, "{}")
            what = self.path.split("?")[0][len(token) + 2:]
            if what == "":
                return self.send(200, REORDER_PAGE, "text/html")
            if what == "data":
                return self.send(200, json.dumps({"tree": tree_json(original), "nested": nested,
                                                  "name": os.path.basename(path)}))
            self.send(404, "{}")

        def do_POST(self):
            if not self.allowed():
                return self.send(404, "{}")
            what = self.path.split("?")[0][len(token) + 2:]
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if size > 8_000_000:
                    return self.send(413, json.dumps({"error": "too big"}))
                body = json.loads(self.rfile.read(size) or b"{}")
            except (ValueError, OSError):
                return self.send(400, json.dumps({"error": "unreadable request"}))
            if what == "cancel":
                done.set()
                return self.send(200, "{}")
            if what != "save":
                return self.send(404, "{}")
            try:
                commands = moves_between(original, forest_from_json(body, original))
            except ArrangeError as exc:
                return self.send(400, json.dumps({"error": str(exc)}))
            result["commands"] = commands
            self.send(200, json.dumps({"command": line_for(commands) if commands else "(nothing was moved)"}))
            done.set()

    try:
        server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    except OSError as exc:
        raise EditError(f"cannot start the page on port {args.port}: {exc.strerror or exc}")
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/{token}/"
    print(f"Open this page in your browser and press Save when it looks right (Ctrl+C here stops):\n  {url}",
          flush=True)
    if not args.no_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        while not done.wait(0.5):
            pass
        time.sleep(0.4)                       # let the page get its answer
    except KeyboardInterrupt:
        result["commands"] = None
    finally:
        server.shutdown()
        server.server_close()
    commands = result["commands"]
    if commands is not None:
        print("\nThe page sent this command:\n  " + (line_for(commands) if commands else "(nothing was moved)"))
    return commands


# --------------------------------------------------------------------------- choosing the order of files to merge

def apply_order_file(files, order_file, path_of=lambda f: f):
    """Put `files` in the order of the names listed in a text file (names not listed follow, in their old order)."""
    try:
        with open(order_file, encoding="utf-8-sig") as fh:
            wanted = [line.split("#", 1)[0].strip() for line in fh]
    except OSError as exc:
        raise ValueError(f"cannot read the order file {order_file} ({exc.strerror or exc})")
    wanted = [w for w in wanted if w]
    left, first = list(files), []
    for name in wanted:
        low = name.replace("\\", "/").casefold()
        match = None
        for f in left:
            real = path_of(f).replace("\\", "/")
            base = posixpath.basename(real)
            stem = posixpath.splitext(base)[0]
            if low in (real.casefold(), base.casefold(), stem.casefold()):
                match = f
                break
        if match is None:
            warn(f"the order file names '{name}', but no such file is being merged")
        else:
            first.append(match)
            left.remove(match)
    return first + left


def arrange_files(files, args, path_of=lambda f: f):
    """--order-file and --arrange of the merge commands; returns the files in their new order."""
    if getattr(args, "order_file", None):
        files = apply_order_file(files, args.order_file, path_of)
        args.manual_order = True
    if getattr(args, "arrange", False):
        if not sys.stdin or not sys.stdin.isatty():
            raise ValueError("--arrange asks questions, so it needs a terminal; write the order in a text file "
                             "and use --order-file instead")
        forest = [ArrNode(n, os.path.basename(path_of(f)), f) for n, f in enumerate(files, 1)]
        if not arrange_session(forest, lambda n: "", nested=False, allow_drop=True,
                               intro=f"{len(files)} files will be merged in this order. Change it if you like, then type done."):
            raise ValueError("stopped: nothing was merged")
        files = [n.target for n in forest]
        args.manual_order = True
    return files


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

COMMANDS = {
    "merge": (merge_main, "merge two or more EPUB files, or two or more PDF files, into one (the kind is detected)"),
    "merge-epubs": (merge_epubs_main, "merge EPUBs into one (older name: the same as merge, for EPUBs only)"),
    "merge-pdfs": (merge_pdfs_main, "merge PDFs into one (older name: the same as merge, for PDFs only)"),
    "convert": (convert_main, "convert between PDF, EPUB, TXT, HTML, MOBI ... (Calibre), with repair and OCR"),
    "fast-epub": (fast_epub_main, "huge PDF or TXT to EPUB in seconds, text only, no Calibre"),
    "install": (install_main, "install or update Calibre and the repair and OCR tools, or check what is missing"),
    "pdf2epub": (pdf2epub_main, "PDF to EPUB with Calibre; --pages splits a big one and merges the pieces"),
    "unlock-pdfs": (unlock_pdfs_main, "make unlocked, restriction-free copies of PDFs"),
    "rename-epubs": (rename_epubs_main, "rename EPUB files to their title (and author)"),
    "validate": (validate_main, "check EPUBs and PDFs for problems (EPUBCheck, qpdf, page by page)"),
    "compress": (compress_main, "make EPUBs and PDFs smaller (lossless, or lighter pictures)"),
    "strip-exif": (strip_exif_main, "remove GPS, camera and other hidden details from pictures and videos"),
    "check-links": (check_links_main, "check that linked files (html, css, js, images) exist, in EPUBs, pages or folders"),
    "metadata": (metadata_main, "see and change the title, author, cover ... of EPUBs and PDFs (rich EPUB 2/3 support)"),
    "toc": (toc_main, "list or edit an EPUB's table of contents, landmarks, page list and guide"),
    "reorder": (reorder_main, "move chapters or books around, also into another parent (EPUB and PDF)"),
    "serve": (serve_main, "read an EPUB, or browse PDFs, in your browser (a local website)"),
}


def usage():
    width = max(map(len, COMMANDS))
    lines = [f"usage: {PROG} COMMAND [options]", "", "commands:"]
    lines += [f"  {name:<{width}}  {text}" for name, (_, text) in COMMANDS.items()]
    lines += ["", f"Run '{PROG} help COMMAND' (or '{PROG} COMMAND --help') for what one command does, all its",
              "options and examples, for instance:  python booktools.py help compress",
              f"Version: {__version__}  ({PROG} --version)"]
    return "\n".join(lines)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    make_console_safe()
    if not argv or argv[0] in ("-h", "--help"):
        print(usage())
        return 0
    if argv[0] in ("-V", "--version"):
        print(f"booktools {__version__}")
        return 0
    if argv[0] == "help":                       # "help" alone lists the commands; "help compress" explains one
        if len(argv) == 1:
            print(usage())
            return 0
        argv = [argv[1], "--help"]
    name, rest = argv[0], argv[1:]
    if name not in COMMANDS:
        close = difflib.get_close_matches(name, COMMANDS, n=1)
        hint = f" Did you mean '{close[0]}'?" if close else ""
        print(f"error: unknown command '{name}'.{hint}\n\n{usage()}", file=sys.stderr)
        return 2
    try:
        return COMMANDS[name][0](rest)
    except Exception as exc:
        # pypdf raises this from deep inside, only when it meets an AES-protected PDF
        if not needs_cryptography(exc):
            raise
        print("error: a PDF here is protected with AES encryption, which needs the 'cryptography' package. "
              f"Install it with:  {pip_command('cryptography')}", file=sys.stderr)
        return 1


def _stop_like_ctrl_c(_signum, _frame):
    raise KeyboardInterrupt


def _install_stop_handlers():
    """Closing the terminal window or `kill` (not kill -9) should clean up like Ctrl+C does."""
    signal.signal(signal.SIGINT, signal.default_int_handler)
    for name in ("SIGTERM", "SIGHUP", "SIGBREAK"):          # SIGHUP: terminal closed; SIGBREAK: Windows
        number = getattr(signal, name, None)
        if number is not None:
            try:
                signal.signal(number, _stop_like_ctrl_c)
            except (ValueError, OSError):
                pass


if __name__ == "__main__":
    try:
        _install_stop_handlers()
        code = main()
        sys.stdout.flush()
        # Double-clicked / run with no arguments on Windows: keep the window open.
        if len(sys.argv) == 1 and os.name == "nt" and sys.stdin and sys.stdin.isatty():
            input("\nPress Enter to close...")
    except KeyboardInterrupt:
        print("\nStopped. A file is only replaced once its new version is complete, so nothing is left half-written; "
              "files finished before this point are kept.", file=sys.stderr)
        code = 130
    except BrokenPipeError:
        # Output was piped into something that closed early (e.g. `| head`).
        try:
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        except Exception:
            pass
        code = 141
    sys.exit(code)
