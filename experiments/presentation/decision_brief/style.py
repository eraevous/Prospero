"""Presentation-only helpers for an interactive brief and its printable edition.

The caller owns the words, measures and comparisons. Neither renderer needs
a network connection. The print helper needs only a small vector canvas.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent
COLORS = {
    "ink": "#23392f", "accent": "#245d49", "muted": "#495f52",
    "paper": "#fffdf7", "wash": "#edf3e9", "rule": "#c5d1c4",
    "conditional": "#79502d",
}
# Point size and baseline spacing; the caller selects its own fonts.
PRINT_TYPE = {"title": (30, 34), "section": (17, 21), "body": (11, 16),
              "label": (9, 12), "table": (10, 14)}


def web_css():
    """Provide the same semantic colors in CSS without global body overrides."""
    declarations = "\n".join(f"  --pr-{key}: {value};" for key, value in COLORS.items())
    return ":root {\n" + declarations + "\n}\n" + (ROOT / "brief.css").read_text(encoding="utf-8")


def draw_change(canvas, center, baseline, half_width, fraction, conditional=False):
    """Paint the normalized signed span emitted by comparison.js on a PDF canvas."""
    if not -1 <= fraction <= 1 or half_width <= 0:
        raise ValueError("Expected a signed fraction in [-1, 1] and positive half-width.")
    canvas.saveState()
    try:
        canvas.setStrokeColor(COLORS["rule"])
        canvas.setLineWidth(0.8)
        canvas.line(center - half_width, baseline, center + half_width, baseline)
        canvas.line(center, baseline - 4, center, baseline + 4)
        if fraction:
            color = COLORS["conditional"] if conditional else COLORS["accent"]
            canvas.setStrokeColor(color)
            canvas.setFillColor(color)
            start = center + min(0, fraction) * half_width
            canvas.rect(start, baseline - 2.8, abs(fraction) * half_width, 5.6,
                        stroke=1, fill=int(not conditional))
    finally:
        canvas.restoreState()
