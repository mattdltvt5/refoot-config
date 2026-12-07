"""Coverage league rows: the "N missing" filter is a real tap target.

It used to be a 10px-text, ~16px-tall button in a 48px row. It is now a
SelectionChip-sized chip (--chip-height, --font-small, --radius-chip) whose
invisible ::after stretches the hit area to --tap-min; the "N awaiting" chip
beside it shares the same size. With both chips a phone row would squeeze the
league name to 0px, so the row wraps like the Channels team rows: the name
keeps --row-name-min and the chips / bar wrap below it, right-aligned.
"""
import re
from pathlib import Path

ADMIN = (Path(__file__).resolve().parents[2] / "admin.html").read_text(encoding="utf-8")


def _rule(selector):
    m = re.search(r"^\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", ADMIN, re.M)
    assert m, selector
    return m.group(1)


def test_missing_filter_and_awaiting_chip_share_chip_tokens():
    chip = _rule(".cov-filter-btn, .cov-awaiting-chip")
    for token in ("min-height: var(--chip-height);", "font-size: var(--font-small);",
                  "border-radius: var(--radius-chip);", "var(--chip-border) solid"):
        assert token in chip
    assert "10px" not in chip


def test_missing_filter_hit_area_reaches_tap_min():
    assert "position: relative;" in _rule(".cov-filter-btn")
    hit = _rule(".cov-filter-btn::after")
    assert "height: var(--tap-min);" in hit
    assert "min-width: var(--tap-min);" in hit


def test_coverage_row_wraps_instead_of_squeezing_the_name():
    assert "flex-wrap: wrap;" in _rule(".cov-comp-row")
    assert "flex: 1 1 var(--row-name-min);" in _rule(".cov-comp-name")
    assert ".cov-comp-row > .cov-filter-btn, .cov-comp-row > .cov-awaiting-chip, .cov-comp-row > .cov-bar-wrap { margin-left: auto; }" in ADMIN
