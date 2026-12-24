"""Check Prospero's library Socket against Anamnesis's own prototype (eraevous/anamnesis PR #47).

    python3 experiments/anamnesis-socket/check_against_prototype.py [ANAMNESIS_CHECKOUT]

Run by hand, not in CI: it needs an Anamnesis checkout that has PR #47's
experiments/library-mcp/ (default: ../anamnesis beside this repository). It
builds Anamnesis's synthetic demo library in a temporary folder, reads it as
the hosted-model reader "lane", and checks that every search hit reads back
word for word and that crediting each conversation turn to its own speaker
passes check_attributions. No real material is involved: the demo is
Anamnesis's synthetic fixture.
"""
from __future__ import annotations

import importlib.util
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO))
from prospero.packet.library import LibrarySource, check_attributions, is_ref  # noqa: E402


def main(argv: list[str]) -> int:
    checkout = Path(argv[0]) if argv else REPO.parent / "anamnesis"
    prototype = checkout / "experiments" / "library-mcp" / "governed_library.py"
    if not prototype.is_file():
        print(f"no prototype at {prototype}", file=sys.stderr)
        return 2
    spec = importlib.util.spec_from_file_location("governed_library", prototype)
    module = importlib.util.module_from_spec(spec)
    sys.modules["governed_library"] = module  # dataclasses look their module up here
    spec.loader.exec_module(module)
    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        reader = module.Reader(module.build_demo(Path(tmp, "lib")), "lane")
        tools = {"library_get": reader.get, "library_search": reader.search}
        lib = LibrarySource(lambda tool, args: tools[tool](**args), "demo")
        for query in ("water north bed", "valve drip line"):
            for hit in lib.search(query, limit=20):
                ok = is_ref(hit["ref"]) and lib.read(hit["ref"]) == hit["text"]
                if hit.get("speaker"):
                    credit = "Zach" if hit["speaker"] == "user" else hit["speaker"]
                    quote = {"text": hit["text"][:20], "source": hit["ref"], "speaker": credit}
                    ok = ok and check_attributions({"quotations": [quote]}, lib)[0] == []
                print("ok  " if ok else "FAIL", hit["ref"])
                failures += not ok
    print(f"{failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
