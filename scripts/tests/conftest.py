"""Shared test isolation.

Since the Europa League is switched on, any test that runs a whole job
(sync_tournaments.main, sync_standings.main, fetch_all_fixtures) also builds the
TheSportsDB provider. Without this, such a test would make real TheSportsDB
requests and write highlights/thesportsdb-rounds.json into the repo. Tests that
exercise TheSportsDB patch ``urllib.request.urlopen`` themselves, which takes
precedence over the guard below inside their ``with patch(...)`` block.
"""
import urllib.request

import pytest

import fixture_providers as fp
import highlights_common as hc

# LAUNCH_COUNTRIES follows countries.json, which the Web Admin edits: tests use a
# fixed list so switching a country on or off never breaks them.
TEST_LAUNCH_COUNTRIES = ["US", "GB", "CA", "IE", "ES"]

_real_urlopen = urllib.request.urlopen


def _guarded_urlopen(req, *args, **kwargs):
    url = req.full_url if hasattr(req, "full_url") else str(req)
    if "thesportsdb.com" in url:
        raise AssertionError("real TheSportsDB request attempted in a test")
    return _real_urlopen(req, *args, **kwargs)


@pytest.fixture(autouse=True)
def _isolate_thesportsdb(tmp_path, monkeypatch):
    monkeypatch.setattr(fp, "TSDB_ROUNDS_CACHE", tmp_path / "thesportsdb-rounds.json")
    monkeypatch.setattr(urllib.request, "urlopen", _guarded_urlopen)


@pytest.fixture(autouse=True)
def _fixed_launch_countries():
    """Every module imported LAUNCH_COUNTRIES by name: change the shared list in
    place, then put the real one back."""
    real = list(hc.LAUNCH_COUNTRIES)
    hc.LAUNCH_COUNTRIES[:] = TEST_LAUNCH_COUNTRIES
    yield
    hc.LAUNCH_COUNTRIES[:] = real
