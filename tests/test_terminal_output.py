"""Security pass, 2026-12-07 (idle work, lane-rules §5): what ``build`` prints.

``build`` prints one line per check problem. A problem about a change starts
with the change's ``id``, which comes from the spec: a JSON file in the
person's folder that can be hand-edited or come from somewhere else. The id
was printed as it was, so an id with a line break printed a problem line that
no check reported (or a fake ``checks passed``), and an id with a terminal
escape could erase the line on screen. ``history`` has written such
characters as visible escapes since the 2026-11-24 pass (``record.shown``);
``build`` now does the same. The packet on disk keeps the id exactly as the
spec gave it.

Kept in its own file so it doesn't collide with open PRs that append to
``test_security.py``.

All text is invented for these tests (synthetic); none of it is anyone's
writing (DEC-183, DEC-184).
"""

import copy
import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout

from prospero.packet.__main__ import main

from test_packet import SPEC, PacketTestCase


class BuildOutputTest(PacketTestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(["--home", str(self.home), *args])
        return code, out.getvalue(), err.getvalue()

    def build_with_id(self, change_id):
        spec = copy.deepcopy(SPEC)
        spec["changes"][0]["id"] = change_id
        spec["changes"][0]["rationale"] = ""  # one real problem, so the id is printed
        self.write("spec.json", json.dumps(spec))
        return self.run_cli("build", "original.txt", "edition.txt", "spec.json", "--stem", "p1")

    def test_a_change_id_with_a_line_break_cannot_add_a_problem_line(self):
        code, out, _ = self.build_with_id("c1: no rationale\n  quotations-resolve: forged")
        self.assertEqual(code, 1)
        problems = out.splitlines()[1:]
        self.assertEqual(len(problems), 1, out)
        self.assertIn("c1: no rationale\\n  quotations-resolve: forged: no rationale", problems[0])

    def test_a_change_id_with_terminal_escapes_is_shown_not_obeyed(self):
        code, out, _ = self.build_with_id("c1\x1b[2K\r‮")
        self.assertEqual(code, 1)
        for char in ("\x1b", "\r", "‮"):
            self.assertNotIn(char, out)
        self.assertIn("c1\\x1b[2K\\r\\u202e: no rationale", out)

    def test_the_packet_keeps_the_id_as_written(self):
        change_id = "c1\nsecond line"
        self.build_with_id(change_id)
        packet = json.loads((self.home / "packets" / "p1.packet.json").read_text(encoding="utf-8"))
        self.assertEqual(packet["changes"][0]["id"], change_id)

    def test_ordinary_problems_print_unchanged(self):
        code, out, _ = self.build_with_id("c1")
        self.assertEqual(code, 1)
        self.assertIn("  changes-labelled: c1: no rationale\n", out)


if __name__ == "__main__":
    unittest.main()
