"""Channels team rows keep the team name readable on phones.

Opening a team's channel or playlist input used to squeeze `.team-name` to
0px at 375px, because the row was `flex-wrap: nowrap`. The row now wraps: the
name keeps at least `--team-name-min`, and the indicators (chips, inputs,
play buttons) move to their own right-aligned line, where the input shrinks
to fit instead of wrapping its play button onto a third line.
"""
import re
from pathlib import Path

ADMIN = (Path(__file__).resolve().parents[2] / "admin.html").read_text(encoding="utf-8")


def _rule(selector):
    m = re.search(r"^\s*" + re.escape(selector) + r"\s*\{([^}]*)\}", ADMIN, re.M)
    assert m, selector
    return m.group(1)


def test_name_min_is_a_token_not_a_pixel_value():
    assert "--team-name-min: calc(var(--space-6) * 3);" in ADMIN
    assert "flex: 1 1 var(--team-name-min);" in _rule(".team-name")


def test_row_wraps_instead_of_squeezing_the_name():
    row = _rule(".team-row")
    assert "flex-wrap: wrap;" in row
    assert "flex-wrap: nowrap" not in row
    assert "row-gap: var(--space-2);" in row


def test_indicators_stay_on_one_right_aligned_line():
    ind = _rule(".team-indicators")
    assert "flex-wrap: nowrap;" in ind
    assert "margin-left: auto;" in ind
    assert "min-width: 0;" in ind
