"""`help COMMAND` explains every command, and the compress levels are explained in plain words."""
import os
import subprocess
import sys
import unittest

import booktools

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "booktools.py")


def run(*args):
    done = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True, timeout=60)
    return done.returncode, done.stdout, done.stderr


class HelpCommand(unittest.TestCase):
    def test_every_command_has_help_with_its_own_name(self):
        for name in booktools.COMMANDS:
            code, out, err = run("help", name)
            self.assertEqual(code, 0, (name, err))
            self.assertIn(f"booktools.py {name}", out)

    def test_help_alone_lists_the_commands(self):
        code, out, err = run("help")
        self.assertEqual(code, 0)
        for name in booktools.COMMANDS:
            self.assertIn(name, out)
        self.assertIn("help COMMAND", out)

    def test_unknown_help_topic_is_an_error_with_a_hint(self):
        code, out, err = run("help", "compres")
        self.assertEqual(code, 2)
        self.assertIn("Did you mean 'compress'", err)

    def test_compress_levels_are_explained(self):
        code, out, err = run("help", "compress")
        for word in ("safe", "balanced", "strong", "quality 80", "2000", "1400", "aggressive"):
            self.assertIn(word, out)


if __name__ == "__main__":
    unittest.main()
