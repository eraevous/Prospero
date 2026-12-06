"""The tool manifest names code that exists.

``prospero/packet/manifest.json`` declares the tool's sockets (DEC-177), and
some sockets say which function or class implements them, as
``path/to/module.py:Name`` (several names separated by commas; a method as
``Class.method``). Nothing else reads those pointers, so a rename or a removed
function would leave them pointing at nothing without anyone noticing. This
test reads every pointer and checks that the module and the name are still
there, and that every socket that writes or reads files says where its code is.
"""

import importlib
import json
import unittest
from pathlib import Path

import prospero

PACKAGE = Path(prospero.__file__).parent
REPO = PACKAGE.parent
MANIFEST = json.loads((PACKAGE / "packet" / "manifest.json").read_text(encoding="utf-8"))


def sockets():
    """Every socket entry, with the group it is declared under."""
    for group, entries in MANIFEST["sockets"].items():
        if isinstance(entries, list):
            for entry in entries:
                yield group, entry


class ManifestTest(unittest.TestCase):
    def test_every_implementation_pointer_resolves(self):
        checked = 0
        for group, entry in sockets():
            pointer = entry.get("implementation")
            if pointer is None:
                continue
            path, _, names = pointer.partition(":")
            with self.subTest(socket=entry["id"]):
                self.assertTrue((REPO / path).is_file(), f"{group}/{entry['id']}: no file {path}")
                module = importlib.import_module(path[: -len(".py")].replace("/", "."))
                for name in (n.strip() for n in names.split(",")):
                    target = module
                    for part in name.split("."):
                        self.assertTrue(hasattr(target, part), f"{group}/{entry['id']}: {path} has no {name}")
                        target = getattr(target, part)
                    checked += 1
        self.assertGreater(checked, 0)

    def test_every_socket_names_its_implementation(self):
        # A socket a reader can't trace to code is a claim nobody can check.
        for group, entry in sockets():
            with self.subTest(socket=entry["id"]):
                self.assertIn("implementation", entry, f"{group}/{entry['id']} names no implementation")


if __name__ == "__main__":
    unittest.main()
