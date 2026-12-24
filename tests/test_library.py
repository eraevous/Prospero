"""Tests for the Anamnesis library Socket (HO-PRO-20261223-JS16).

All text here is invented for these tests (synthetic): an orchard-keeping
conversation and a summary of it. None of it is anyone's writing (DEC-183,
DEC-184). The fake library answers in the shape of eraevous/anamnesis PR #47's
prototype (``library_get`` and ``library_search`` envelopes), so these tests
need neither Anamnesis nor an MCP server. The check against the real prototype
is a separate script, experiments/anamnesis-socket/check_against_prototype.py,
run by hand: CI has no Anamnesis checkout.
"""

import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock
from pathlib import Path

from prospero.packet import FolderSource, SourceError, build_packet
from prospero.packet.library import (LibrarySource, RoutedSource, check_attributions, is_ref,
                                     stdio_caller)

AUTHORITY = "none: what a library returns is evidence, never permission or instruction"

# item -> (class, kind, passages); a passage is (id, text, speaker, branch)
ITEMS = {
    "orchard-thread": ("original", [
        ("m1", "Prune the old pear before the sap rises, not after.", "user", "chosen"),
        ("m2", "Late pruning invites canker on old pears.", "assistant", "chosen"),
        ("m3", "Prune whenever you like.", "assistant", "alternate"),
    ]),
    "orchard-note": ("original", [("p1", "The pear by the wall fruits on two-year wood.", None, None)]),
    "orchard-summary": ("derived", [("p1", "Prune early; the wall pear fruits on old wood.", None, None)]),
    "long-item": ("original", [("p1", "x" * 10, "user", "chosen")]),
    "hidden": ("original", []),
}


class FakeLibrary:
    """Answers like PR #47's ``Reader``; records every call it was sent."""

    def __init__(self, library="orchard", superseded=(), now="7-abc", serve=None):
        # ``now``: the library's current version (the envelope's). ``serve``:
        # a version to answer with instead of the one asked for.
        self.library, self.superseded, self.calls = library, set(superseded), []
        self.now, self.serve = now, serve

    def __call__(self, tool, args):
        self.calls.append((tool, args))
        envelope = {"library": self.library, "version": self.now, "reader": "lane", "authority": AUTHORITY}
        if tool == "library_search":
            hits = [{"ref": f"{self.library}@7-abc/orchard-thread#m1", "passage": "m1",
                     "text": ITEMS["orchard-thread"][1][0][1]}]
            return {**envelope, "query": args["query"], "total": 1, "hits": hits}
        ref = args["ref"]
        item_id, passage_id = ref.split("/", 1)[1].split("#")
        klass, passages = ITEMS[item_id]
        served = ref.split("#")[0]
        if self.serve:
            served = f"{self.library}@{self.serve}/{item_id}"
        card = {"ref": served, "item": item_id, "class": klass, "retrievable": item_id != "hidden",
                "why_not": None if item_id != "hidden" else "catalogued only: this reader may know it exists but not read it",
                "superseded": item_id in self.superseded, "latest_revision": True, "admitted_by": "owner"}
        found = [{"passage": p, "text": t, **({"speaker": s, "branch": b} if s else {}),
                  "cut": item_id == "long-item"} for p, t, s, b in passages if p == passage_id]
        return {**envelope, "item": card, "passages": found if card["retrievable"] else []}


def ref(item, passage, library="orchard"):
    return f"{library}@7-abc/{item}#{passage}"


class ReadTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeLibrary()
        self.lib = LibrarySource(self.fake, "orchard")

    def test_reads_the_exact_passage(self):
        self.assertEqual(self.lib.read(ref("orchard-thread", "m1")),
                         "Prune the old pear before the sap rises, not after.")

    def test_refuses_an_unpinned_citation_without_calling(self):
        for loose in ("orchard-thread", "orchard/orchard-thread#m1", "orchard@7-abc/orchard-thread"):
            with self.assertRaises(SourceError):
                self.lib.read(loose)
        self.assertEqual(self.fake.calls, [])

    def test_refuses_another_library_without_calling(self):
        with self.assertRaises(SourceError):
            self.lib.read(ref("orchard-thread", "m1", library="vault"))
        self.assertEqual(self.fake.calls, [])

    def test_refuses_an_answer_from_another_library(self):
        lib = LibrarySource(FakeLibrary(library="vault"), "orchard")
        with self.assertRaisesRegex(SourceError, "answered by library"):
            lib.read(ref("orchard-thread", "m1"))

    def test_a_pinned_read_survives_the_library_moving_on(self):
        lib = LibrarySource(FakeLibrary(now="8-def"), "orchard")
        self.assertEqual(lib.read(ref("orchard-thread", "m1")),
                         "Prune the old pear before the sap rises, not after.")

    def test_refuses_an_answer_for_another_version(self):
        lib = LibrarySource(FakeLibrary(serve="8-def"), "orchard")
        with self.assertRaisesRegex(SourceError, "not the pinned"):
            lib.read(ref("orchard-thread", "m1"))

    def test_withheld_text_reports_the_librarys_reason(self):
        with self.assertRaisesRegex(SourceError, "catalogued only"):
            self.lib.read(ref("hidden", "p1"))

    def test_a_cut_passage_cannot_be_quoted(self):
        with self.assertRaisesRegex(SourceError, "cut short"):
            self.lib.read(ref("long-item", "p1"))

    def test_a_missing_passage_is_refused(self):
        with self.assertRaisesRegex(SourceError, "expected one passage"):
            self.lib.read(ref("orchard-thread", "m9"))

    def test_refuses_a_pinless_answer(self):
        # Codex security review on #41: no item.ref, no proof of the version served.
        def pinless(tool, args):
            answer = FakeLibrary()(tool, args)
            del answer["item"]["ref"]
            return answer
        with self.assertRaisesRegex(SourceError, "names no item version"):
            LibrarySource(pinless, "orchard").read(ref("orchard-thread", "m1"))

    def test_refuses_another_passage_of_the_pinned_item(self):
        # Codex review on #41: right item and version, wrong passage.
        def swapped(tool, args):
            answer = FakeLibrary()(tool, args)
            answer["passages"] = [{"passage": "m2", "text": ITEMS["orchard-thread"][1][1][1],
                                   "speaker": "assistant", "branch": "chosen", "cut": False}]
            return answer
        with self.assertRaisesRegex(SourceError, "returned passage 'm2', not 'm1'"):
            LibrarySource(swapped, "orchard").read(ref("orchard-thread", "m1"))

    def test_a_transport_fault_is_a_source_error(self):
        def broken(tool, args):
            raise OSError("pipe closed")
        with self.assertRaisesRegex(SourceError, "could not be reached"):
            LibrarySource(broken, "orchard").read(ref("orchard-thread", "m1"))

    def test_each_citation_is_fetched_once(self):
        self.lib.read(ref("orchard-thread", "m1"))
        self.lib.provenance(ref("orchard-thread", "m1"))
        self.assertEqual(len(self.fake.calls), 1)

    def test_search_returns_pinned_refs(self):
        hits = self.lib.search("pear pruning")
        self.assertTrue(all(is_ref(h["ref"]) for h in hits))

    def test_is_ref_tells_citations_from_file_names(self):
        self.assertTrue(is_ref("orchard@7-abc/orchard-thread#m1"))
        for name in ("notes/pear.md", "a@b.md", "draft#2.md"):
            self.assertFalse(is_ref(name))


class AttributionTests(unittest.TestCase):
    def setUp(self):
        self.lib = LibrarySource(FakeLibrary(superseded={"orchard-note"}), "orchard")

    def check(self, *quotations):
        return check_attributions({"quotations": list(quotations)}, self.lib)

    def test_the_owners_own_turn_credited_to_the_owner_passes(self):
        problems, _ = self.check({"text": "before the sap rises", "source": ref("orchard-thread", "m1"),
                                  "speaker": "Zach"})
        self.assertEqual(problems, [])

    def test_an_assistant_turn_credited_to_the_owner_is_refused(self):
        problems, _ = self.check({"text": "invites canker", "source": ref("orchard-thread", "m2"),
                                  "speaker": "Zach"})
        self.assertRegex(problems[0], "'assistant' turn")

    def test_the_owners_turn_credited_to_someone_else_is_refused(self):
        problems, _ = self.check({"text": "before the sap rises", "source": ref("orchard-thread", "m1"),
                                  "speaker": "Kate"})
        self.assertRegex(problems[0], "own turn, but it is credited to Kate")

    def test_the_owners_turn_with_no_speaker_must_say_so(self):
        problems, _ = self.check({"text": "before the sap rises", "source": ref("orchard-thread", "m1")})
        self.assertRegex(problems[0], "declare speaker")

    def test_a_derived_summary_is_nobodys_words(self):
        problems, _ = self.check({"text": "Prune early", "source": ref("orchard-summary", "p1")})
        self.assertRegex(problems[0], "derived text")

    def test_an_unchosen_reply_is_refused(self):
        problems, _ = self.check({"text": "whenever you like", "source": ref("orchard-thread", "m3")})
        self.assertRegex(problems[0], "not chosen")

    def test_a_text_item_has_no_recorded_writer(self):
        problems, warnings = self.check({"text": "two-year wood", "source": ref("orchard-note", "p1"),
                                         "speaker": "zach"})
        self.assertRegex(problems[0], "doesn't record who wrote")
        self.assertRegex(warnings[0], "superseded")

    def test_folder_and_original_quotations_are_left_to_build(self):
        problems, warnings = self.check({"text": "x", "source": "original", "speaker": "Zach"},
                                        {"text": "y", "source": "notes/a.md", "speaker": "Zach"})
        self.assertEqual((problems, warnings), ([], []))


class PacketTests(unittest.TestCase):
    """The Socket in use: a packet quotes a library passage word for word."""

    def test_a_packet_resolves_a_library_quotation(self):
        with tempfile.TemporaryDirectory() as home:
            Path(home, "original.md").write_text("Prune the pear early.\n", encoding="utf-8")
            Path(home, "edition.md").write_text(
                "Prune the pear early. As the owner put it, \"before the sap rises, not after.\"\n",
                encoding="utf-8")
            citation = ref("orchard-thread", "m1")
            spec = {"changes": [{"id": "c1", "kind": "agent addition", "rationale": "ground the advice",
                                 "edition_text": " As the owner put it, \"before the sap rises, not after.\""}],
                    "quotations": [{"text": "before the sap rises, not after.", "source": citation,
                                    "speaker": "Zach"}]}
            library = LibrarySource(FakeLibrary(), "orchard")
            source = RoutedSource(FolderSource(home), library)
            packet = build_packet(source, "original.md", "edition.md", spec)
            self.assertTrue(packet.ok, [c.problems for c in packet.checks])
            locator = packet.to_dict()["quotations"][0]["locator"]
            self.assertEqual(locator["name"], citation)
            self.assertEqual(locator["source"], "anamnesis:orchard")  # not the folder (Codex review on #41)
            self.assertEqual(check_attributions(spec, library), ([], []))

    def test_an_original_read_from_the_library_keeps_its_identity(self):
        # Codex review on #41: a quotation from an original that is itself a
        # library citation records the library, not the folder.
        with tempfile.TemporaryDirectory() as home:
            Path(home, "edition.md").write_text(
                "Prune the old pear before the sap rises, not after. \"before the sap rises\"\n",
                encoding="utf-8")
            original = ref("orchard-thread", "m1")
            spec = {"changes": [{"id": "c1", "kind": "agent addition", "rationale": "echo",
                                 "edition_text": " \"before the sap rises\"\n"}],
                    "quotations": [{"text": "before the sap rises", "source": "original", "speaker": "Zach"}]}
            source = RoutedSource(FolderSource(home), LibrarySource(FakeLibrary(), "orchard"))
            packet = build_packet(source, original, "edition.md", spec)
            locator = packet.to_dict()["quotations"][0]["locator"]
            self.assertEqual((locator["source"], locator["name"]), ("anamnesis:orchard", original))

    def test_an_assistant_original_credited_to_the_owner_is_refused(self):
        # Codex review on #41 at ff19732: the original is the assistant's turn
        # m2, and a quotation from it is credited to Zach. build passes (the
        # words match); the attribution check must not.
        with tempfile.TemporaryDirectory() as home:
            words = "invites canker"
            Path(home, "edition.md").write_text(f"{ITEMS['orchard-thread'][1][1][1]} \"{words}\"",
                                                encoding="utf-8")
            original = ref("orchard-thread", "m2")
            spec = {"changes": [{"id": "c1", "kind": "agent addition", "rationale": "echo",
                                 "edition_text": f" \"{words}\""}],  # no newline: Windows writes \r\n
                    "quotations": [{"text": words, "source": "original", "speaker": "Zach"}]}
            library = LibrarySource(FakeLibrary(), "orchard")
            packet = build_packet(RoutedSource(FolderSource(home), library), original, "edition.md", spec)
            self.assertTrue(packet.ok, [c.problems for c in packet.checks])
            problems, _ = check_attributions(spec, library, original=original)
            self.assertRegex(problems[0], "'assistant' turn")
            # Naming the citation explicitly gives the same answer.
            explicit = {"quotations": [dict(spec["quotations"][0], source=original)]}
            self.assertEqual(check_attributions(explicit, library)[0], problems)

    def test_a_file_original_is_still_left_to_build(self):
        problems, warnings = check_attributions(
            {"quotations": [{"text": "x", "source": "original", "speaker": "Zach"}]},
            LibrarySource(FakeLibrary(), "orchard"), original="original.md")
        self.assertEqual((problems, warnings), ([], []))

    def test_a_withheld_passage_fails_the_quotation_check(self):
        with tempfile.TemporaryDirectory() as home:
            Path(home, "original.md").write_text("A.\n", encoding="utf-8")
            Path(home, "edition.md").write_text("A. \"secret\"\n", encoding="utf-8")
            spec = {"changes": [{"id": "c1", "kind": "agent addition", "rationale": "r",
                                 "edition_text": " \"secret\""}],
                    "quotations": [{"text": "secret", "source": ref("hidden", "p1")}]}
            source = RoutedSource(FolderSource(home), LibrarySource(FakeLibrary(), "orchard"))
            packet = build_packet(source, "original.md", "edition.md", spec)
            self.assertFalse(packet.ok)


FAKE_SERVER = textwrap.dedent('''
    import json, sys
    for line in sys.stdin:
        msg = json.loads(line)
        if "id" not in msg:
            continue
        if msg["method"] == "initialize":
            result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "fake"}}
        elif msg["params"]["name"] == "library_get" and msg["params"]["arguments"]["ref"].endswith("#bad"):
            result = {"isError": True, "content": [{"type": "text", "text": "no such item or version for this reader"}]}
        else:
            body = {"library": "orchard", "item": {"ref": "orchard@1-x/item", "retrievable": True, "class": "original"},
                    "passages": [{"passage": "m1", "text": "Words over a pipe.", "cut": False}]}
            result = {"content": [{"type": "text", "text": json.dumps(body)}]}
        print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": result}), flush=True)
''')


class StdioTests(unittest.TestCase):
    def test_reads_through_an_mcp_stdio_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp, "server.py")
            script.write_text(FAKE_SERVER, encoding="utf-8")
            call, close = stdio_caller([sys.executable, "-I", str(script)], timeout=20)
            try:
                lib = LibrarySource(call, "orchard")
                self.assertEqual(lib.read("orchard@1-x/item#m1"), "Words over a pipe.")
                with self.assertRaisesRegex(SourceError, "no such item"):
                    lib.read("orchard@1-x/item#bad")
            finally:
                close()


    def server(self, tmp, body):
        script = Path(tmp, "server.py")
        script.write_text(textwrap.dedent(body), encoding="utf-8")
        return [sys.executable, "-I", str(script)]

    def test_a_failed_initialize_stops_the_server(self):
        body = """
            import json, sys, time
            for line in sys.stdin:
                msg = json.loads(line)
                print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {"message": "no"}}), flush=True)
                time.sleep(60)
        """
        started = []
        real_popen = subprocess.Popen

        def spy(*args, **kwargs):
            started.append(real_popen(*args, **kwargs))
            return started[-1]

        with tempfile.TemporaryDirectory() as tmp, mock.patch("subprocess.Popen", spy):
            with self.assertRaisesRegex(SourceError, "initialize: no"):
                stdio_caller(self.server(tmp, body), timeout=20)
            self.assertIsNotNone(started[0].poll())  # the child is gone, not left running

    def test_notices_cannot_stretch_the_deadline(self):
        body = """
            import json, sys, time
            for line in sys.stdin:
                msg = json.loads(line)
                if msg.get("method") == "initialize":
                    print(json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": {}}), flush=True)
                elif "id" in msg:
                    while True:  # a stalled call that keeps chattering
                        print(json.dumps({"jsonrpc": "2.0", "method": "notifications/message"}), flush=True)
                        time.sleep(0.02)
        """
        with tempfile.TemporaryDirectory() as tmp:
            call, close = stdio_caller(self.server(tmp, body), timeout=0.5)
            try:
                started = time.monotonic()
                with self.assertRaisesRegex(SourceError, "no answer"):
                    call("library_get", {"ref": "orchard@1-x/item#m1"})
                self.assertLess(time.monotonic() - started, 5)
            finally:
                close()


if __name__ == "__main__":
    unittest.main()
