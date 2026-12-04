"""Prospero: a creative-collaboration tool.

The repository was bootstrapped under handoff HO-PRO-20261109-9XH2 with
Telosmith purpose records in ``.aec/`` (the purpose ``P0`` is still a stub
waiting for Zach's own words), tests and CI, the MIT licence and the
contributor licence agreement.

Its one tool so far is ``prospero.packet``: editorial packets (an original, a
proposed edition, labelled changes and resolved quotations) and the decision
log for them (handoff HO-PRO-20261109-CDAD); revisions that name their parent
packet, and a history of each original (HO-PRO-20261116-P8CB); a side-by-side
HTML review sheet and a drafted spec listing every difference for a person to
label; and the history as JSON for other programs. The README describes each.

Product direction comes from Zach. Nothing in this package decides scope.
"""

# Semantic versioning; 0.x means the interface can still change.
# Kept equal to the "version" in prospero/packet/manifest.json, which is bumped
# with each increment; tests/test_package.py checks that the two agree.
__version__ = "0.5.0"
