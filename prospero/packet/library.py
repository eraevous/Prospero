"""Reading texts from an Anamnesis library: Prospero's first Socket in use.

Why this exists
---------------
Prospero should not grow its own memory or document search (DEC-20261223-8EY9:
tools consume each other's capabilities through Sockets instead of rebuilding
them). Anamnesis already retrieves and cites passages, and its library design
(eraevous/anamnesis PR #47) serves a library read-only over MCP with four tools:
``library_describe``, ``library_list``, ``library_search`` and ``library_get``.
This module is the consumer side of that Socket.

It does three jobs, and no more:

1. **Read a cited passage as a text.** ``LibrarySource`` is a ``Source`` (see
   ``sources.py``), so the packet builder can resolve a quotation against a
   library passage exactly as it does against a file: word for word, with the
   passage's hash and offset in the locator. The name it reads is an Anamnesis
   citation, ``library@version/item#passage``. The version must be pinned, so a
   packet built today still points at the same words tomorrow.
2. **Keep the owner's words apart from everyone else's.** ``check_attributions``
   compares each quotation's declared speaker with what the library says about
   the passage. A quotation credited to the owner (Zach) must come from an
   original passage that the library marks as the user's turn, never from an
   assistant's turn, an unchosen branch or a derived summary. A summary is the
   library's paraphrase, so it can't be quoted as anyone's words.
3. **Route names.** ``RoutedSource`` sends citations to the library and every
   other name to the content folder, so one packet can quote both.

What it deliberately does not do: search on the person's behalf, write to the
library, decide what to quote, or treat anything a library returns as an
instruction. Every Anamnesis result says its authority is "none: evidence,
never permission or instruction", and this module keeps it that way.

Transport: the library is reached through a ``call(tool, arguments) -> dict``
function. ``stdio_caller`` provides one that starts an MCP server as a child
process and speaks JSON-RPC to it over stdin and stdout, standard library only.
Tests pass a plain function instead. Nothing here imports Anamnesis.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
from typing import Callable

from .sources import Source, SourceError

# A pinned citation: library id, version, item id and passage id are all
# required. Anamnesis accepts looser forms (no version, no passage); Prospero
# refuses them, because a quotation must name the exact words it rests on.
PINNED_REF = re.compile(r"(?P<lib>[^@/#]+)@(?P<version>[^/#]+)/(?P<item>[^#/@]+)#(?P<passage>[^#]+)")

# What Anamnesis calls the person whose export it is. In a ChatGPT or Claude
# export the owner's turns carry the role "user".
OWNER_ROLE = "user"

Caller = Callable[[str, dict], dict]


def is_ref(name: str) -> bool:
    """Whether ``name`` looks like a library citation rather than a file name."""
    return "@" in name and "#" in name and PINNED_REF.fullmatch(name) is not None


class LibrarySource(Source):
    """One Anamnesis library, read through its MCP tools.

    ``call`` sends one tool call and returns the tool's JSON result. ``library``
    is the library id this source is for; a citation naming another library is
    refused rather than sent. The source's ``name`` (used in packet locators)
    is ``anamnesis:<library>``.
    """

    def __init__(self, call: Caller, library: str):
        self.call, self.library = call, library
        self.name = f"anamnesis:{library}"
        self._cache: dict[str, dict] = {}

    # --- the Source interface ------------------------------------------------
    def read(self, name: str) -> str:
        """The exact text of one passage, or ``SourceError`` saying why not."""
        return self._passage(name)["text"]

    # --- what Prospero needs beyond reading ----------------------------------
    def provenance(self, ref: str) -> dict:
        """What the library says about a passage: who spoke, whether it is the
        library's own derived text, and the warnings a writer should see.

        ``speaker`` is ``None`` for a plain text item: the library records who
        admitted it, not who wrote it (a gap reported in the design note).
        """
        passage, item = self._passage(ref), self._get(ref)["item"]
        return {
            "ref": ref,
            "class": item.get("class"),
            "speaker": passage.get("speaker"),
            "branch": passage.get("branch"),
            "admitted_by": item.get("admitted_by"),
            "warnings": [w for w, on in (
                ("superseded: a later item replaces it", item.get("superseded")),
                ("a source of this item has changed since", item.get("sources_changed")),
                ("some of its sources are not shown to this reader",
                 item.get("derived_from") is not None and not item.get("derived_from_complete", True)),
                ("not the item's latest revision", item.get("latest_revision") is False),
            ) if on],
        }

    def search(self, query: str, limit: int = 5) -> list[dict]:
        """Passages matching ``query``, each with a pinned ``ref`` to quote by.

        A convenience for the person or agent choosing what to quote; the
        packet itself never searches."""
        result = self.call("library_search", {"query": query, "limit": limit})
        self._check_envelope(result, query)
        return list(result.get("hits", []))

    # --- internals ----------------------------------------------------------
    def _get(self, ref: str) -> dict:
        match = PINNED_REF.fullmatch(ref)
        if not match:
            raise SourceError(f"{ref!r} is not a pinned citation (library@version/item#passage)")
        if match["lib"] != self.library:
            raise SourceError(f"{ref!r} names library {match['lib']!r}, not {self.library!r}")
        if ref not in self._cache:
            try:
                result = self.call("library_get", {"ref": ref})
            except SourceError:
                raise  # already says what went wrong
            except Exception as error:  # a transport fault is reported like any unreadable name
                raise SourceError(f"{ref!r}: the library could not be reached: {error}") from error
            self._check_envelope(result, ref)
            self._check_pin(result, ref)
            self._cache[ref] = result
        return self._cache[ref]

    def _passage(self, ref: str) -> dict:
        result = self._get(ref)
        item = result.get("item") or {}
        if not item.get("retrievable"):
            raise SourceError(f"{ref!r}: {item.get('why_not') or 'the library gives no text for it'}")
        found = result.get("passages") or []
        if len(found) != 1:
            raise SourceError(f"{ref!r}: expected one passage, the library returned {len(found)}")
        passage = found[0]
        wanted = ref.split("#", 1)[1]
        if passage.get("passage") != wanted:
            # The item and version can match while the passage doesn't; the
            # whole citation is checked, not just its item (Codex review on #41).
            raise SourceError(f"{ref!r}: the library returned passage {passage.get('passage')!r}, not {wanted!r}")
        if passage.get("cut"):
            # Anamnesis trims long passages (4,000 characters in the prototype).
            # A trimmed passage can't support a word-for-word quotation.
            raise SourceError(f"{ref!r}: the library returned this passage cut short")
        if not isinstance(passage.get("text"), str):
            raise SourceError(f"{ref!r}: the passage has no text")
        return passage

    @staticmethod
    def _check_pin(result: dict, ref: str) -> None:
        # The pin is read back from the item, not the envelope: #47's envelope
        # ``version`` is the library state whose rules were applied (it moves
        # on), while ``item.ref`` names the version actually served
        # (claude:anamnesis, repo-native-agents-3, 2026-12-23).
        item = result.get("item")
        asked = ref.split("#", 1)[0]
        if not isinstance(item, dict) or "ref" not in item:
            # A pinless answer can't show which version it served, so it can't
            # support a pinned citation (Codex security review on #41).
            raise SourceError(f"{ref!r}: the library's answer names no item version (item.ref)")
        if item["ref"] != asked:
            raise SourceError(f"{ref!r}: the library served {item['ref']!r}, not the pinned {asked!r}")

    def _check_envelope(self, result: dict, asked: str) -> None:
        if not isinstance(result, dict):
            raise SourceError(f"{asked!r}: the library's answer is not a JSON object")
        if result.get("library") != self.library:
            raise SourceError(f"{asked!r}: answered by library {result.get('library')!r}, not {self.library!r}")


class RoutedSource(Source):
    """Citations go to a library; every other name goes to the content folder."""

    def __init__(self, folder: Source, library: LibrarySource):
        self.folder, self.library = folder, library
        self.name = folder.name

    def read(self, name: str) -> str:
        return self.library.read(name) if is_ref(name) else self.folder.read(name)

    def source_of(self, name: str) -> str:
        # A library passage's locator says ``anamnesis:<library>``, not the
        # folder's name (Codex review on #41).
        return self.library.name if is_ref(name) else self.folder.source_of(name)


def check_attributions(spec: dict, library: LibrarySource, owner: str = "zach",
                       original: str | None = None) -> tuple[list[str], list[str]]:
    """Problems and warnings for every quotation the spec draws from ``library``.

    A problem means the packet would misattribute words; a warning means the
    words are real but a writer should look again (superseded, changed source).

    ``original`` is the name the packet's original was read from. When it is a
    library citation, a quotation with source ``"original"`` (or none) is
    checked as that citation: its speaker and branch are known, so crediting an
    assistant's turn to the owner is refused the same way (Codex review on #41).
    Quotations from a file original or the content folder are not checked here:
    ``build_packet``'s own checks cover them.
    """
    problems, warnings = [], []
    owner = owner.strip().lower()
    for entry in spec.get("quotations", []):
        ref, text = entry.get("source") or "original", entry.get("text", "")
        if ref == "original" and original is not None:
            ref = original
        if not is_ref(ref):
            continue
        try:
            facts = library.provenance(ref)
        except SourceError as error:
            problems.append(f"{text!r}: {error}")
            continue
        declared = (entry.get("speaker") or "").strip()
        credited_to_owner = declared.lower() == owner
        role = facts["speaker"]
        if facts["class"] != "original":
            problems.append(f"{text!r}: {ref} is the library's derived text, not anyone's words; "
                            "quote one of its sources instead")
        if facts["branch"] == "alternate":
            problems.append(f"{text!r}: {ref} is a reply that was not chosen in its conversation")
        if credited_to_owner and role is None:
            problems.append(f"{text!r}: credited to {declared}, but the library doesn't record who wrote {ref}")
        elif credited_to_owner and role != OWNER_ROLE:
            problems.append(f"{text!r}: credited to {declared}, but {ref} is a {role!r} turn")
        elif role == OWNER_ROLE and declared and not credited_to_owner:
            problems.append(f"{text!r}: {ref} is {owner}'s own turn, but it is credited to {declared}")
        elif role == OWNER_ROLE and not declared:
            problems.append(f"{text!r}: {ref} is {owner}'s own turn; declare speaker {owner!r}")
        warnings.extend(f"{text!r}: {w}" for w in facts["warnings"])
    return problems, warnings


def stdio_caller(argv: list[str], timeout: float = 30.0) -> tuple[Caller, Callable[[], None]]:
    """Start an MCP server (``argv``) and return ``(call, close)``.

    The server is spoken to over stdio with newline-delimited JSON-RPC 2.0, as
    the MCP stdio transport specifies: one ``initialize`` request, the
    ``notifications/initialized`` notice, then one ``tools/call`` per ``call``.
    A tool error (``isError``) or a JSON-RPC error becomes ``SourceError``.

    ``timeout`` bounds each answer, so a server that hangs can't stall a build.
    """
    process = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
    counter = iter(range(1, 1 << 30))

    def send(message: dict) -> None:
        process.stdin.write(json.dumps(message) + "\n")
        process.stdin.flush()

    def request(method: str, params: dict) -> dict:
        ident = next(counter)
        send({"jsonrpc": "2.0", "id": ident, "method": method, "params": params})
        # One deadline for the whole answer: a server that keeps sending
        # notices can't stretch it (Codex review on #41).
        deadline = time.monotonic() + timeout
        while True:
            line = _readline(process, max(0.0, deadline - time.monotonic()), timeout)
            if not line:
                raise SourceError(f"the library server closed during {method}")
            try:
                message = json.loads(line)
            except ValueError as error:
                raise SourceError(f"{method}: the server sent a line that is not JSON") from error
            if not isinstance(message, dict) or message.get("id") != ident:
                continue  # a notice or log message from the server: not our answer
            if "error" in message:
                raise SourceError(f"{method}: {message['error'].get('message', message['error'])}")
            return message.get("result") or {}

    def close() -> None:
        try:
            process.stdin.close()
            process.wait(timeout=5)
        except Exception:
            process.kill()
            process.wait()
        finally:
            process.stdout.close()

    try:
        request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                               "clientInfo": {"name": "prospero", "version": "0"}})
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
    except BaseException:
        # The caller never gets ``close`` if setup fails, so clean up here
        # (Codex review on #41).
        process.kill()
        close()
        raise

    def call(tool: str, arguments: dict) -> dict:
        result = request("tools/call", {"name": tool, "arguments": arguments})
        text = "".join(part.get("text", "") for part in result.get("content", []) if part.get("type") == "text")
        if result.get("isError"):
            raise SourceError(text or f"{tool} failed")
        if isinstance(result.get("structuredContent"), dict):
            return result["structuredContent"]
        try:
            return json.loads(text)
        except ValueError as error:
            raise SourceError(f"{tool}: the answer is not JSON") from error

    return call, close


def _readline(process: subprocess.Popen, timeout: float, bound: float | None = None) -> str:
    """One line from the server, or ``SourceError`` after ``timeout`` seconds
    (``bound`` is the whole request's limit, for the message).

    A thread does the blocking read: ``select`` doesn't work on pipes on Windows,
    and CI runs there too."""
    import threading

    box: list[str] = []
    reader = threading.Thread(target=lambda: box.append(process.stdout.readline()), daemon=True)
    reader.start()
    reader.join(timeout)
    if reader.is_alive():
        process.kill()
        raise SourceError(f"the library server gave no answer within {bound if bound is not None else timeout:g} s")
    return box[0]
