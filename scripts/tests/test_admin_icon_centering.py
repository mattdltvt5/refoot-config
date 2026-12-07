"""UIcons glyphs line up with their text in the Web Admin.

A UIcons glyph's em box has no descent, so inside a normal line box it rides
about 0.14em above the capitals: 1-2px high in every badge, button and label
(the Approved check / Rejected cross were the visible ones). Making every
fi-br <i> an inline-flex box sizes it to exactly the glyph's 1em, so a flex
parent's align-items: center centres it on the text.
"""
from pathlib import Path

ADMIN = (Path(__file__).resolve().parents[2] / "admin.html").read_text(encoding="utf-8")


def test_every_uicons_i_is_an_inline_flex_box():
    assert ':where(i[class^="fi-br-"], i[class*=" fi-br-"]) { display: inline-flex; }' in ADMIN


def test_rule_has_zero_specificity():
    # :where() so any element's own display rule (hide / show toggles) still wins.
    line = next(l for l in ADMIN.splitlines() if 'display: inline-flex; }' in l and 'fi-br-' in l)
    assert line.strip().startswith(":where(")


def test_block_icon_labels_centre_their_icon():
    # Icon + text holders that weren't flex rows yet.
    assert ".wf-head-label { color: var(--text); font-weight: 600; display: inline-flex; align-items: center; gap: var(--space-1); }" in ADMIN
    grip = ADMIN.split(".bcast-grip {", 1)[1].split("}", 1)[0]
    assert "display: flex; align-items: center;" in grip


def test_icon_inline_gap_is_a_token():
    assert ".icon-inline { display: inline-flex; align-items: center; gap: var(--space-1); }" in ADMIN
