"""The goals-compilation label block (TITLE_BLOCKLIST_PATTERNS).

A pipe-separated part that is just "GOALS" ("Real Madrid 2-0 Oviedo | GOALS |
LaLiga") is a goals compilation and stays blocked. The old substring rule
"goals |" also blocked highlights packages whose scorer list ends before a pipe
("Arsenal 1-1 Man City | Haaland & Martinelli Goals | Premier League"); those
pass now, on every source.
"""
import pytest

import highlights_common as hc


@pytest.mark.parametrize("title", [
    "Real Madrid 2-0 Oviedo| GOALS | LaLiga",
    "GOALS | Athletic Club 1-1 Real Madrid | LaLiga",
    "Real Madrid 3-0 Manchester City | GOALS | #UCL",
    "Real Madrid 2-0 Oviedo | ALL GOALS",
    "All the goals | Real Madrid 2-0 Oviedo",
])
def test_goals_label_is_blocked(title):
    assert hc.title_block_reason(title)


@pytest.mark.parametrize("title", [
    "HIGHLIGHTS! Arsenal 1-1 Man City | Haaland & Martinelli Goals | Premier League",
    "HIGHLIGHTS | Man City 0-2 Tottenham Hotspur | Johnson & Palhinha Goals",
    "Highlights: Tottenham 1-2 Liverpool | Isak & Ekitike Goals! | Premier League",
    "MBAPPE & BELLINGHAM GOALS ⚽️ Real Madrid vs. Valencia | LALIGA Highlights | ESPN FC",
    "6(!) GOALS By Leverkusen! | BAYER 04 LEVERKUSEN - HEIDENHEIM | Highlights | Bundesliga 2025/26",
])
def test_scorer_lists_pass(title):
    assert hc.title_block_reason(title) is None
    assert hc.is_highlight_title(title)


def test_cached_scorer_list_clip_is_kept():
    video = {"title": "HIGHLIGHTS! Arsenal 1-1 Man City | Haaland & Martinelli Goals | "
                      "Premier League", "tier_used": 1}
    assert hc.title_gate_guard(video, {}, "Premier League") is None
