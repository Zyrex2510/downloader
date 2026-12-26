"""The number of the version stands in two places."""

import re

from . import PROGRAM, TestCase


class Version(TestCase):
    def test_program_and_window_agree(self):
        program = re.search(r'^VERSION = "([\d.]+)"', (PROGRAM / "app.py").read_text("utf-8"), re.M)[1]
        window = re.search(r'AssemblyVersion\("([\d.]+)"\)', (PROGRAM.parent / "window" / "Program.cs").read_text("utf-8"))[1]
        self.assertEqual(f"{program}.0.0", window)
