# Instructions for AI assistants (and anyone else) changing BookTools

Read this whole file before changing anything.

## The project

- One script, `booktools.py` (about 16,700 lines), holds every command. Tests are in `tests/`.
- It must run on **Python 3.8** and newer, including Termux on Android.
- Third-party packages and outside programs are **optional**. A command that needs one says what to
  install (see `pip_command`); the other commands keep working without it.
- The owner does not write Python. Explain changes and results in plain words.

## Workflow (required)

1. Start from an up-to-date `main` and work on a new branch.
2. Never commit or upload straight to `main` (this includes "Add files via upload" on GitHub).
3. Run the checks below **before** your changes and **after** them.
4. Open a pull request that says what changed, why, how it was tested and what was not tested.
5. Do not merge it. The owner merges.

## Checks

```
python -m unittest        # every test must pass; takes a few minutes
uvx ruff check            # must say "All checks passed!" (settings: ruff.toml)
```

- Install the optional packages first (`pip install -r requirements.txt`), or tests are skipped.
- If a test fails, fix your code. Do not delete, skip or weaken the test. If the behaviour really
  should change, say so in the pull request.
- Add a test for each new feature and each bug you fix.
- `git status` afterwards: a failing test can leave files such as `merged.pdf` behind. Do not commit them.

## Never paste another script into booktools.py

This broke `main` once. A separate metadata tool was pasted into the middle of the file, and:

- its `from datetime import datetime` hid the `datetime` module, so `fast-epub` crashed;
- `metadata` switched to the new code and lost safety checks and cover replacement;
- it left a second command line behind, and its web form printed commands for a script
  that does not exist here.

To add features from elsewhere:

- Merge the imports into the ones at the top. Never add a second import block.
- Reuse the existing helpers (listed below) instead of bringing your own.
- Do not move existing commands onto new code. Route only the new options to it.
- Add every option to the command's `build_..._parser`, so that `help` and the settings file see it.
- Check that each option named in the README or help text really exists.

## Safety rules for files

- Never overwrite or delete a user's file without asking (`ask_yes_no`) or an explicit option.
- Write to a temporary file first, then put it in place (`commit_edit`, which keeps `.bak` copies).
- Rewrite EPUBs so that unsafe member names are dropped (`rewrite_zip`, `unsafe_member_name`).
- A damaged book, a full disk or Ctrl+C gives a plain message, not a traceback, and leaves the
  original as it was.
- Never guess or brute-force a PDF password.
- Web pages listen on `127.0.0.1` (this device only) by default. Only `serve` may open to the network,
  and only when the user asks for it (`--share`, `--host` or their settings file).
- A web page that can change files (`reorder --ui`, `metadata --web`) listens on `127.0.0.1` only and
  requires a secret key.

## How the owner wants it to behave

- One input file by default. Batch work and splitting happen only when the user asks for them.
- Use `sudo` only when it is needed and exists; the user may already be root.

## When you finish

Update `README.md` and the command's help text. Do not claim something works unless you ran it.
