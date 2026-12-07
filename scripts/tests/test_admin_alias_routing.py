"""Alias proposals from both daily jobs are reviewed in one place: the Alias tab.

detect_alias_gaps.py writes highlights/alias-candidates.json; gap_finder.py
writes reports/gap-finder/latest.json, whose `kind: "alias"` proposals used to
show only in the Countries tab's Gap finder. The admin now lists those in the
Alias tab (one card per team + short form, rejected ones never re-surfaced),
counts them in the Gap finder instead of listing them, and redraws both after
either loads or an alias decision. Nothing is auto-adopted.
"""
from pathlib import Path

ADMIN = (Path(__file__).resolve().parents[2] / "admin.html").read_text(encoding="utf-8")


def test_alias_tab_lists_gap_finder_alias_proposals_once():
    assert "function gapAliasProposals()" in ADMIN
    assert "if (p.kind !== 'alias' || gapDecided(p) === 'rejected') return false;" in ADMIN
    assert "function aliasKey(team, alias)" in ADMIN
    # A key both jobs propose shows once (the Gap finder card).
    assert "if (fromGap.has(aliasKey(team, row.alias))) return;" in ADMIN
    assert "gapAliasShown.forEach(p => { n++; body.appendChild(makeGapCard(p, gapDecided(p))); });" in ADMIN


def test_gap_finder_counts_alias_proposals_instead_of_listing_them():
    assert "if (p.kind === 'alias') return;" in ADMIN
    assert "' from this report ' + (aliasOpen === 1 ? 'is' : 'are') + ' in the Alias tab'" in ADMIN


def test_both_tabs_redraw_after_loads_and_decisions():
    assert "if (gapLoaded) renderGapFinder();" in ADMIN
    assert "if (aliasGapsLoaded) renderAliasGaps(aliasGapsData);" in ADMIN
    # approveAlias and rejectAlias both refresh the Gap finder's count.
    assert ADMIN.count("if (gapLoaded) renderGapFinder();") >= 3


def test_rejected_aliases_still_hidden_and_nothing_auto_adopted():
    # Detector cards: rejected hidden; Gap finder: gapDecided covers both rejection files.
    assert "if (aliasRejected(team, row.alias)) return;" in ADMIN
    assert "if (aliasRejected(p.team, p.alias)) return 'rejected';" in ADMIN
    # Approving still needs a click: every approveAlias call sits in a click handler.
    lines = [l for l in ADMIN.splitlines() if 'approveAlias(' in l and 'async function approveAlias' not in l]
    assert lines and all("addEventListener('click'" in l for l in lines), lines


# ── Tab count badges (audit 3 fix B) ─────────────────────────────────────────

def test_tab_count_badges_exist_for_the_review_tabs():
    for tab in ("candidates", "aliasgaps", "countries"):
        assert f'<span class="tab-count" id="count-{tab}" aria-hidden="true" hidden></span>' in ADMIN, tab
    # Outside .tab-label, so the header title (activateTab reads .tab-label) is unaffected.
    assert '<span class="tab-label">Alias</span><span class="tab-count"' in ADMIN


def test_counts_exclude_approved_rejected_and_dismissed():
    # Candidates: skipped (dismissed) and approved left out.
    assert "if (!candSkipped.has(comp + '::' + team) && !isTeamApproved(team)) n++;" in ADMIN
    # Alias: rejected + approved left out, Gap finder duplicates counted once.
    assert "if (aliasRejected(team, row.alias) || aliasApproved(team, row.alias)) return;" in ADMIN
    assert "return n + gapAlias.filter(p => gapDecided(p) !== 'approved').length;" in ADMIN
    # Countries: non-alias Gap finder proposals neither approved nor rejected/dismissed.
    assert "p.kind !== 'alias' && !gapDecided(p)" in ADMIN


def test_counts_refresh_after_loads_and_decisions():
    assert "function updateTabCounts()" in ADMIN
    # Candidate pills, Alias render, Gap finder render, and the three decision paths.
    assert ADMIN.count("updateTabCounts();") >= 6
    assert "t.setAttribute('aria-label', label + ', ' + n + ' to review');" in ADMIN
