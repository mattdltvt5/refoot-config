"""Regression corpus: the club-channel title gate against real uploads.

fixtures/club_channel_titles_2026_12.json holds 283 real (title, fixture) pairs
from 116 club channels (RSS feeds read 2026-12-09), each labelled with whether
the tier 1 gate should take the clip: 95 highlights packages taken; press
conferences, interviews, tunnel cams, replays, single goals, youth / women's
games and other matches refused.

Why it exists: a title rule written for one club (one channel, one team, one
country) must hold for every club. Before a rule change lands, this corpus
shows what it does everywhere else; a case that flips is either a real gain
(relabel it, with the reason in the commit) or a regression to fix.
"""
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from highlights_common import (
    CLUB_SCORE_RECAP_CHANNELS,
    COMP_EXCLUSION_KEYWORDS,
    _normalize,
    is_youth_reserve_title,
    search_playlist,
)

CORPUS = json.loads(
    (Path(__file__).parent / "fixtures" / "club_channel_titles_2026_12.json").read_text("utf-8"))


class _Quota:
    def increment(self, cap):
        pass


def tier1_takes(case: dict) -> bool:
    """The tier 1a / 1b decision for one upload: search_playlist as the matcher
    calls it for a club channel, then _try_once's youth filter and the
    competition exclusions."""
    fixture = CORPUS["fixtures"][str(case["match_id"])]
    item = {"snippet": {"title": case["title"], "publishedAt": case["published"],
                        "resourceId": {"videoId": case["video_id"]}}}
    resp = MagicMock(status_code=200, ok=True)
    resp.json.return_value = {"items": [item], "nextPageToken": None}
    with patch("highlights_common.requests.get", return_value=resp):
        got = search_playlist("UUx", "key", fixture, fixture["comp"], _Quota(), 10**6,
                              requires_both_teams=True, own_side=case["side"],
                              score_recap=case["channel"] in CLUB_SCORE_RECAP_CHANNELS)
    if not got or is_youth_reserve_title(case["title"]):
        return False
    norm = _normalize(case["title"])
    return not any(kw in norm for kw in COMP_EXCLUSION_KEYWORDS.get(fixture["comp"], ()))


def test_corpus_is_broad():
    channels = {c["channel"] for c in CORPUS["cases"]}
    comps = {f["comp"] for f in CORPUS["fixtures"].values()}
    assert len(channels) >= 50 and len(comps) >= 6


@pytest.mark.parametrize("case", CORPUS["cases"],
                         ids=[f'{c["video_id"]}-{c["match_id"]}' for c in CORPUS["cases"]])
def test_club_channel_gate_matches_the_labels(case):
    assert tier1_takes(case) == case["expect"], case["title"]
