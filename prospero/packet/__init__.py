"""Editorial packets: an original, a proposed edition, and the checks between them.

See ``build.py`` for what a packet is and what it checks, ``draft.py`` for
drafting a spec from the differences, ``sources.py`` for
how texts are read (the information-in socket), ``library.py`` for reading
cited passages from an Anamnesis library (the first Socket in use), ``record.py`` for writing
packets and decisions into the content folder, ``lineage.py`` for revisions
and history, ``review.py`` for the side-by-side HTML review sheet, and ``manifest.json`` for the
sockets this tool declares (DEC-177). Run ``python3 -m prospero.packet --help``.
"""

from .build import KINDS, Check, Packet, SpecError, build_packet, check_spec_shape
from .draft import draft_spec, write_spec
from .lineage import History, LineageError, history, parent_ref, render_history
from .record import DECISIONS, RecordError, record_decision, render_markdown, write_packet
from .review import render_review, write_review
from .library import LibrarySource, RoutedSource, check_attributions, stdio_caller
from .sources import FolderSource, Source, SourceError, content_home

__all__ = [
    "KINDS", "Check", "Packet", "SpecError", "build_packet", "check_spec_shape",
    "DECISIONS", "RecordError", "record_decision", "render_markdown", "write_packet",
    "draft_spec", "write_spec",
    "History", "LineageError", "history", "parent_ref", "render_history",
    "render_review", "write_review",
    "FolderSource", "Source", "SourceError", "content_home",
    "LibrarySource", "RoutedSource", "check_attributions", "stdio_caller",
]
