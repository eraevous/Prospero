"""Command line: ``python3 -m prospero.packet draft-spec|build|decide|history|review``.

Every path is relative to the content folder (``--home`` or ``$PROSPERO_HOME``);
the tool reads and writes nothing else.

  draft-spec ORIGINAL EDITION --out SPEC.json
          write a spec listing every difference, labels left blank for a person to fill
  build   ORIGINAL EDITION SPEC.json --stem NAME [--parent PACKET.json]
          write NAME.packet.json/.md under packets/; --parent makes it a revision
  decide  PACKET.json accept|reject|revise --by WHO [--note TEXT]   append to decisions.jsonl
  history ORIGINAL [--json]   show every packet for ORIGINAL, which revises which, and the
          decisions; --json prints the same facts as one JSON object
  review  PACKET.json   write NAME.review.html beside it: both texts side by side, every
          change highlighted by label, unlabelled differences marked (decides nothing)

``build`` exits 1 when a check fails (the packet is still written, so the
problems can be read); ``decide`` exits 1 when the decision is refused;
``history`` exits 1 when anything recorded is broken (it still prints);
``review`` exits 1 when the packet failed a check or its original has changed
(the sheet is still written, so the problems can be seen).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .build import SpecError, build_packet, sha256
from .draft import draft_spec, write_spec
from .lineage import LineageError, history, parent_ref, render_history
from .review import original_status, write_review
from .record import DECISIONS, RecordError, record_decision, shown, write_packet
from .sources import FolderSource, SourceError, content_home


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python3 -m prospero.packet", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--home", help="content folder (default: $PROSPERO_HOME)")
    sub = parser.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="build an editorial packet")
    b.add_argument("original")
    b.add_argument("edition")
    b.add_argument("spec")
    b.add_argument("--stem", required=True, help="file name stem for the packet")
    b.add_argument("--parent", help="the packet this one revises (path under the content folder)")
    s = sub.add_parser("draft-spec", help="draft a spec: every difference listed, labels left blank")
    s.add_argument("original")
    s.add_argument("edition")
    s.add_argument("--out", required=True, help="where to write the spec (path under the content folder)")
    d = sub.add_parser("decide", help="record accept, reject or revise")
    d.add_argument("packet")
    d.add_argument("decision", choices=DECISIONS)
    d.add_argument("--by", required=True)
    d.add_argument("--note", default="")
    h = sub.add_parser("history", help="packets, revisions and decisions for one original")
    h.add_argument("original")
    h.add_argument("--json", action="store_true", help="print the history as JSON (same facts, same exit code)")
    r = sub.add_parser("review", help="write a side-by-side HTML review sheet for a packet")
    r.add_argument("packet")
    args = parser.parse_args(argv)

    try:
        home = content_home(args.home)
        source = FolderSource(home)
        if args.command == "draft-spec":
            spec = draft_spec(source.read(args.original), source.read(args.edition))
            # Resolve the folder only and keep the file name as given, so a
            # symlink at that name (even a dangling one) reaches write_spec,
            # whose exclusive create refuses it (Codex on #11).
            out = Path(args.out)
            if out.name in ("", ".", ".."):
                raise SourceError(f"--out must name a file, not {args.out!r}")
            folder = source.contained((home / out).parent, args.out, "content folder")
            path = write_spec(spec, folder / out.name)
            blank = sum(1 for q in spec["quotations"] if not q["source"])
            print(f"wrote {path.name}: {len(spec['changes'])} change(s) and {len(spec['quotations'])} "
                  f"quotation(s); label every change{' and name ' + str(blank) + ' quotation source(s)' if blank else ''}"
                  " before build")
            return 0
        if args.command == "build":
            spec = json.loads(source.read(args.spec))
            # One spelling per original, so history finds every packet for it.
            original = source.canonical(args.original)
            parent = parent_ref(source, args.parent, original) if args.parent else None
            packet = build_packet(source, original, args.edition, spec, parent=parent)
            # packets/ may be a symlink, but only to a folder inside the content
            # folder: a packet carries the whole original, so it must not land
            # anywhere the person didn't choose for their writing.
            packets = source.contained("packets", where="content folder")
            json_path, md_path = write_packet(packet, packets, args.stem)
            print(f"wrote {json_path.name} and {md_path.name}; checks {'passed' if packet.ok else 'FAILED'}")
            # A problem can quote a change id from the spec, a file anyone can
            # edit: shown() keeps a line break or terminal escape in it from
            # printing a problem no check found (security pass, 2026-12-07).
            for check in packet.checks:
                for problem in check.problems:
                    print(shown(f"  {check.name}: {problem}"))
            return 0 if packet.ok else 1
        if args.command == "history":
            result = history(source, args.original)
            if args.json:
                print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
            else:
                print(render_history(result), end="")
            return 0 if result.ok else 1
        if args.command == "review":
            # The sheet lands beside the packet; path_of keeps it in the content folder.
            packet_path = source.path_of(args.packet)
            packet_text = source.read(args.packet)
            path = write_review(packet_text, source.canonical(args.packet), packet_path.parent, source)
            packet = json.loads(packet_text)
            fresh, status = original_status(packet, source)
            print(f"wrote {path.name}; checks {'passed' if packet.get('ok') else 'FAILED'}; {status}")
            return 0 if packet.get("ok") and fresh else 1
        packet_text = source.read(args.packet)
        packet_dict = json.loads(packet_text)
        entry = record_decision(home, packet_dict, source, args.decision, args.by, args.note,
                                packet_name=args.packet, packet_sha256=sha256(packet_text))
        print(f"recorded {entry['decision']} by {entry['by']} at {entry['at']}")
        return 0
    except (SourceError, SpecError, RecordError, LineageError, json.JSONDecodeError, KeyError, TypeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
