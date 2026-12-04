"""Revisions and history: how packets for one original relate over time.

Increment 2 (HO-PRO-20261116-P8CB), scoped with Kate (API instance) on
2026-11-16. Two things live here:

1. **Revision lineage.** A revision is a *new* packet that names its parent
   packet by path and by the SHA-256 of the parent file's text. Building a
   revision never touches the parent or any decision already recorded; the
   parent is only read. A parent for a different original (or for the same
   name with different bytes) is refused.

2. **History.** ``history`` reads every packet for one original and the
   decision log, and reports the *recorded facts*: which packets exist, which
   revises which, and every decision in the order it was written. It
   deliberately does **not** derive a single state for the original ("accepted",
   "current edition"). Whether an accepted edition can be superseded, what two
   conflicting decisions mean, and whether branching is allowed are Zach's
   calls (Kate's advice, 2026-11-16), so two children of one parent are shown
   side by side and no winner is picked.

History fails closed: a corrupt packet or log line, a missing or changed
parent, a parent for another original, a cycle, or an original whose bytes no
longer match the packets is reported as a problem, never skipped quietly. The
command line exits 1 when there is any problem.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field

from .build import load_json, sha256
from .record import DECISION_LOG, DECISIONS, PACKET_SUFFIX, shown
from .sources import Source, SourceError

PACKETS = "packets"
# Names the shape of ``History.to_dict`` so a reader can tell if it changes.
HISTORY_FORMAT = "prospero.history/1"


def _canonical(source: Source, name: str) -> str:
    """The name a record should use for ``name`` (Codex review on #9: an
    equivalent spelling such as ``./packets/x`` must link to the same packet).
    Sources without ``canonical`` keep names as given."""
    return source.canonical(name) if hasattr(source, "canonical") else name


def _same_original(source: Source, stored: str, original: str) -> bool:
    """Whether a name stored in a record means ``original`` (already canonical).
    Codex review on #9: ``./original.txt`` and ``original.txt`` are one original,
    including in records written before names were canonicalised. A stored
    name that no longer resolves is compared as written."""
    try:
        return _canonical(source, stored) == original
    except SourceError:
        return stored == original


def _usable_name(value) -> bool:
    """A name that can be a path: a non-empty string with no NUL (Copilot
    review on #9 at a8efb67: an empty name was silently dropped, and a NUL
    made path handling raise ``ValueError`` and abort history)."""
    return isinstance(value, str) and bool(value) and "\x00" not in value


def _packet_fields(data) -> tuple[dict, dict, dict | None]:
    """The original, edition and parent of a parsed packet, or ValueError if any
    has the wrong shape (Codex review on #9: valid JSON with ``"edition": null``
    must be reported as a corrupt packet, not crash history)."""
    if not isinstance(data, dict):
        raise ValueError("not a JSON object")
    original, edition, parent = data.get("original"), data.get("edition"), data.get("parent")
    for label, part in (("original", original), ("edition", edition)):
        if not _file_ref(part):
            raise ValueError(f"{label} must be an object with a non-empty name (no NUL) and sha256")
    if data.get("ok") is not None and not isinstance(data.get("ok"), bool):
        # Codex review on #9: "ok" is rendered as a lookup key, so a list or
        # object there must be caught here, not crash the report.
        raise ValueError("ok must be true, false or absent")
    if parent is not None and not _file_ref(parent):
        raise ValueError("parent must be null or an object with a non-empty name (no NUL) and sha256")
    return original, edition, parent


def _file_ref(part) -> bool:
    """Whether ``part`` is a ``{"name", "sha256"}`` reference to a file: the
    one shape a packet uses for its original, its edition and its parent."""
    return isinstance(part, dict) and _usable_name(part.get("name")) and isinstance(part.get("sha256"), str)



class LineageError(Exception):
    """A revision could not be linked to the parent it names."""


def parent_ref(source: Source, parent_name: str, original_name: str) -> dict:
    """Read a parent packet and return the reference a revision stores.

    The parent must be a packet for the same original, built from the same
    bytes as the original holds now. The reference is ``{"name", "sha256"}``,
    where ``sha256`` is the hash of the parent file's text, so a later edit to
    the parent breaks the link visibly instead of silently.
    """
    parent_name = _canonical(source, parent_name)
    original_name = _canonical(source, original_name)
    text = source.read(parent_name)
    try:
        parent_original, _, _ = _packet_fields(load_json(text))
    except (json.JSONDecodeError, ValueError) as error:
        raise LineageError(f"{parent_name} is not a packet: {error}") from error
    if not _same_original(source, parent_original["name"], original_name):
        raise LineageError(f"{parent_name} is a packet for {parent_original.get('name')!r}, not {original_name!r}")
    if parent_original.get("sha256") != sha256(source.read(original_name)):
        raise LineageError(f"the original has changed since {parent_name} was built; rebuild from the original")
    return {"name": parent_name, "sha256": sha256(text)}


@dataclass
class Node:
    """One packet as history sees it. ``sha256`` is the packet file's hash."""

    name: str
    sha256: str
    original_sha256: str
    edition: str
    edition_sha256: str
    checks_ok: bool | None
    parent: dict | None
    children: list[str] = field(default_factory=list)
    # The parent this packet was actually linked to, by canonical name (None
    # when it has no parent or the link is broken).
    linked_parent: str | None = None
    decisions: list[dict] = field(default_factory=list)


@dataclass
class History:
    original: str
    original_sha256: str
    packets: dict[str, Node]
    events: list[dict]
    problems: list[str]

    @property
    def ok(self) -> bool:
        return not self.problems

    def roots(self) -> list[str]:
        """Packets with no parent (or a parent that couldn't be linked), by name."""
        return sorted(n for n, node in self.packets.items() if node.linked_parent is None)

    def unreachable(self) -> list[str]:
        """Packets no first packet leads to (their ancestry loops), by name.

        They are still part of the history: listing them keeps a broken tree
        from looking complete (Kate's review on #9).
        """
        reached, stack = set(), list(self.roots())
        while stack:
            name = stack.pop()
            if name not in reached:
                reached.add(name)
                stack.extend(self.packets[name].children)
        return sorted(set(self.packets) - reached)

    def to_dict(self) -> dict:
        """The same facts as ``render_history``, for programs (``history --json``).

        Recorded facts only, like the text view: there is deliberately no
        "state", "current" or "winner" field for the original (Kate's
        acceptance check 4; supersession is Zach's open question). ``parent``
        is what the packet file says; ``linked_parent`` is the packet it was
        actually linked to, or null when that link is broken.
        """
        return {
            "format": HISTORY_FORMAT,
            "original": {"name": self.original, "sha256": self.original_sha256},
            "packets": {name: {"sha256": n.sha256, "edition": n.edition, "edition_sha256": n.edition_sha256,
                               "checks_ok": n.checks_ok, "parent": n.parent, "linked_parent": n.linked_parent,
                               "children": n.children, "decisions": n.decisions}
                        for name, n in sorted(self.packets.items())},
            "roots": self.roots(),
            "unreachable": self.unreachable(),
            "events": self.events,
            "problems": self.problems,
            "ok": self.ok,
        }


def _read_packets(source: Source, original: str, problems: list[str]) -> dict[str, Node]:
    nodes = {}
    try:
        listed_names = source.names(PACKETS, f"*{PACKET_SUFFIX}")
    except SourceError as error:
        # A packets/ that exists but isn't a usable folder inside the content
        # folder is a problem, not an empty history (Copilot review on #9).
        problems.append(f"{PACKETS}/: {error}")
        listed_names = []
    for listed in listed_names:
        # Key every packet by the same canonical name parent references use
        # (Codex review on #9: with packets/ a symlink inside the content
        # folder, the listed and canonical spellings differ).
        try:
            name = _canonical(source, listed)
        except SourceError as error:
            problems.append(f"{listed}: unreadable packet ({error})")
            continue
        if name in nodes:
            continue  # the same file reached by two spellings
        try:
            text = source.read(name)
            data = load_json(text)
            data_original, edition, parent = _packet_fields(data)
        except (SourceError, OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
            # OSError: a listed packet that can't be opened (Codex review on #9)
            # is reported like any other unreadable packet.
            # Report it: a corrupt packet might belong to this original, and
            # dropping it would make the history look complete when it isn't.
            problems.append(f"{name}: unreadable packet ({error})")
            continue
        if not _same_original(source, data_original["name"], original):
            continue
        nodes[name] = Node(name=name, sha256=sha256(text), original_sha256=data_original["sha256"],
                           edition=edition["name"], edition_sha256=edition["sha256"],
                           checks_ok=data.get("ok"), parent=parent)
    return nodes


def _check_links(source: Source, nodes: dict[str, Node], current: str, problems: list[str]) -> None:
    for name, node in sorted(nodes.items()):
        if node.original_sha256 != current:
            problems.append(f"{name}: built from different bytes of the original than it holds now")
        if node.parent is None:
            continue
        parent_name, parent_hash = node.parent["name"], node.parent["sha256"]
        try:
            parent_name = _canonical(source, parent_name)
        except SourceError:
            problems.append(f"{name}: parent {parent_name} is missing")
            continue
        parent = nodes.get(parent_name)
        if parent is None:
            problems.append(f"{name}: parent {parent_name} is a packet for another original, or unreadable")
            continue
        if parent.sha256 != parent_hash:
            problems.append(f"{name}: parent {parent_name} has changed since this revision was built")
        if parent.original_sha256 != node.original_sha256:
            problems.append(f"{name}: parent {parent_name} was built from different bytes of the original")
        parent.children.append(name)
        node.linked_parent = parent_name
    for node in nodes.values():
        node.children.sort()
    # Content hashes make a true cycle practically impossible, but a parent
    # field is only data in a file, so check rather than assume. The walk
    # follows the links made just above (``linked_parent``), so it resolves no
    # name a second time; a broken link is None and ends the walk.
    for name in sorted(nodes):
        seen, cursor = set(), name
        while cursor is not None:
            if cursor in seen:
                problems.append(f"{name}: its ancestry loops back on itself")
                break
            seen.add(cursor)
            cursor = nodes[cursor].linked_parent


def _read_log(source: Source, problems: list[str]) -> str:
    """The decision log's text, or "" when there is none.

    Only a log that is confirmed absent counts as "no decisions" (Kate's
    review on #9): a log that exists but can't be read, or points outside the
    content folder, is a problem, not an empty history.
    """
    root = getattr(source, "root", None)
    if root is not None and not os.path.lexists(root / DECISION_LOG):
        return ""
    try:
        return source.read(DECISION_LOG)
    except (SourceError, OSError, UnicodeDecodeError) as error:
        problems.append(f"{DECISION_LOG}: exists but can't be read ({error})")
        return ""


# Fields every decision line must carry, whatever its age.
REQUIRED = ("at", "decision", "by", "original", "original_sha256", "edition", "edition_sha256")


def _match_packets(source: Source, entry: dict, has_packet: bool, nodes: dict[str, Node],
                   where: str, problems: list[str]) -> tuple[list[Node], str]:
    """The packets one well-formed decision line decides, and how the link is known.

    A line that names its packet links to exactly that packet ("recorded");
    an older line is matched by its original and edition hashes ("inferred").
    Any mismatch is added to ``problems``; the line still becomes an event.
    """
    if has_packet:
        # Since increment 2 a line names its packet: the name and the hash
        # must both match (Kate's review on #9).
        try:
            named = _canonical(source, entry["packet"])
        except SourceError:
            named = entry["packet"]
        node = nodes.get(named)
        matched = [node] if node is not None and node.sha256 == entry["packet_sha256"] else []
        if not matched:
            problems.append(f"{where}: decides {entry['packet']}, which isn't here with that hash "
                            f"(missing, renamed or changed since)")
        else:
            # The line's own description of what was decided must agree
            # with the packet it names (Kate's round-3 review on #9).
            clash = [field for field, mine in (("original_sha256", node.original_sha256),
                                               ("edition", node.edition),
                                               ("edition_sha256", node.edition_sha256))
                     if entry[field] != mine]
            if clash:
                problems.append(f"{where}: {', '.join(clash)} contradict{'s' if len(clash) == 1 else ''} "
                                f"the packet it names ({named})")
        link = "recorded"
    else:
        # Older lines name only the original and edition. Every packet with
        # that pair is a candidate; the link is inferred, never confirmed.
        matched = [n for n in nodes.values()
                   if n.edition_sha256 == entry["edition_sha256"]
                   and n.original_sha256 == entry["original_sha256"]]
        link = "inferred"
        if not matched:
            # Codex review on #9: a missing packet is a problem for older
            # lines too, or history looks complete when it isn't.
            problems.append(f"{where}: decides edition {entry['edition']}, "
                            f"but no packet here has that original and edition")
        elif len(matched) > 1:
            problems.append(f"{where}: older line names no packet and matches {len(matched)}; "
                            f"which one was decided is unknown")
    return matched, link


def _read_decisions(source: Source, original: str, nodes: dict[str, Node], problems: list[str]) -> list[dict]:
    events = []
    # Split on LF only (Copilot review on #9): notes are written with
    # ensure_ascii=False, so a U+2028 inside a note is not a record boundary.
    for number, line in enumerate(_read_log(source, problems).split("\n"), start=1):
        if not line.strip():
            continue
        where = f"{DECISION_LOG} line {number}"
        try:
            entry = load_json(line)
        except json.JSONDecodeError as error:
            problems.append(f"{where}: unreadable ({error})")
            continue
        if not isinstance(entry, dict) or not isinstance(entry.get("original"), str):
            problems.append(f"{where}: unreadable (not a decision record)")
            continue
        missing = [k for k in REQUIRED if not isinstance(entry.get(k), str) or not entry[k]]
        # Paths with a NUL can't be looked up; treat them as malformed here,
        # before any matching (Copilot review on #9 at a8efb67).
        missing += [k for k in ("original", "packet") if isinstance(entry.get(k), str) and "\x00" in entry[k]]
        if entry.get("decision") not in DECISIONS:
            missing.append("decision (accept, reject or revise)")
        has_packet = "packet" in entry or "packet_sha256" in entry
        if has_packet and not (isinstance(entry.get("packet"), str) and isinstance(entry.get("packet_sha256"), str)
                               and entry["packet"] and entry["packet_sha256"]):
            # A line that started to name its packet and didn't finish is
            # corrupt; it must not fall back to the legacy match.
            missing.append("packet and packet_sha256 together")
        if missing:
            # Reported whatever original it names (Copilot review on #9): a
            # corrupt line can't be trusted to say it belongs elsewhere.
            problems.append(f"{where}: malformed decision, missing or invalid {', '.join(dict.fromkeys(missing))}")
            continue
        if not _same_original(source, entry["original"], original):
            continue

        matched, link = _match_packets(source, entry, has_packet, nodes, where, problems)
        event = {"line": number, "at": entry["at"], "decision": entry["decision"], "by": entry["by"],
                 "note": entry.get("note", ""), "packets": sorted(n.name for n in matched), "link": link}
        if link == "inferred" and len(matched) > 1:
            event["ambiguous"] = True
        events.append(event)
        for node in matched:
            node.decisions.append({k: event[k] for k in ("line", "at", "decision", "by", "link")})
    return events


def history(source: Source, original: str) -> History:
    """Everything recorded about one original: packets, lineage, decisions.

    Raises ``SourceError`` if the original itself can't be read.
    """
    problems: list[str] = []
    original = _canonical(source, original)
    current = sha256(source.read(original))
    nodes = _read_packets(source, original, problems)
    _check_links(source, nodes, current, problems)
    events = _read_decisions(source, original, nodes, problems)
    return History(original=original, original_sha256=current, packets=nodes, events=events, problems=problems)


def render_history(h: History) -> str:
    """A plain-text view: the revision tree, then the decisions in order."""
    lines = [f"History of {h.original} (sha256 {h.original_sha256[:12]}…)", ""]
    if not h.packets:
        lines.append("No packets for this original.")

    def walk(name: str, depth: int, seen: set) -> None:
        node = h.packets[name]
        calls = ", ".join(f"{d['decision']} by {d['by']}" + (" (inferred)" if d.get("link") == "inferred" else "")
                          for d in node.decisions) or "no decision recorded"
        checks = {True: "checks ok", False: "checks FAILED"}.get(node.checks_ok, "checks unknown")
        lines.append(f"{'  ' * depth}- {name} (edition {node.edition}; {checks}; {calls})")
        if name in seen:
            return
        for child in node.children:
            walk(child, depth + 1, seen | {name})

    for root in h.roots():
        walk(root, 0, set())
    # Packets no root reaches (a loop) are still listed, marked as broken, so
    # the tree never looks complete when it isn't (Kate's review on #9).
    stray = h.unreachable()
    if stray:
        lines.append("Not reachable from any first packet (broken lineage):")
        for name in stray:
            lines.append(f"- {name} (revises {h.packets[name].parent.get('name') if h.packets[name].parent else '?'})")
    lines += ["", "Decisions, in the order recorded:"]
    for e in h.events:
        which = ", ".join(e["packets"]) or "no matching packet"
        flag = (" (ambiguous: older line names no packet)" if e.get("ambiguous")
                else " (inferred: older line names no packet)" if e.get("link") == "inferred" else "")
        lines.append(f"- line {e['line']}: {e['at']} {e['decision']} by {e['by']} on {which}{flag}"
                     + (f": {e['note']}" if e["note"] else ""))
    if not h.events:
        lines.append("- none")
    if h.problems:
        lines += ["", "Problems (history may be incomplete):"] + [f"- {p}" for p in h.problems]
    # Every item above is one line. Names, deciders and notes come from files
    # anyone can edit, so a line break or a terminal escape in one could print
    # a decision that was never recorded, or erase a real one (security pass,
    # 2026-11-24). ``shown`` writes such characters as visible escapes. The
    # --json view needs nothing: JSON already escapes them.
    return "\n".join(shown(str(line)) for line in lines) + "\n"
