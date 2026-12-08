"""strip_region_restricted.py / prune_non_embeddable.py on videos.list.

No live calls: a fake session serves the videos.list responses in
fixtures/videos_list/ (the API's documented shape), returning only the
requested ids, like the API. Pins the region / embeddable decisions, that a
missing video counts as removed, and that a failed batch or a budget stop never
removes, restricts or prunes anything.
"""
import copy
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import prune_non_embeddable as pne  # noqa: E402
import strip_region_restricted as srr  # noqa: E402
import video_status as vs  # noqa: E402
import youtube_quota as yq  # noqa: E402

FIX = Path(__file__).parent / "fixtures" / "videos_list"
NOW = datetime(2026, 12, 8, 12, tzinfo=timezone.utc)


def fixture(name):
    return json.loads((FIX / name).read_text(encoding="utf-8"))


class Resp:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


class FakeYouTube:
    """Serves a recorded videos.list response, filtered to the requested ids."""

    def __init__(self, body, *, fail_batches=(), status_for=None):
        self.body = body
        self.fail_batches = set(fail_batches)   # 0-based batch numbers that raise
        self.status_for = status_for or {}      # batch number -> (status, body)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        assert url == vs.YT_VIDEOS
        n = len(self.calls)
        ids = params["id"].split(",")
        self.calls.append({"ids": ids, "part": params["part"], "fields": params["fields"]})
        assert len(ids) <= 50
        if n in self.fail_batches:
            raise requests.ConnectionError("recorded network failure")
        if n in self.status_for:
            return Resp(*self.status_for[n])
        body = copy.deepcopy(self.body)
        body["items"] = [it for it in body["items"] if it["id"] in ids]
        return Resp(200, body)


def tracker(tmp_path, budget=100, job="strip-region-restricted"):
    cfg = {"daily_limit": 10000, "fetch_job": "fetch-highlights", "fetch_reserve": 0,
           "jobs": {job: budget}, "unit_costs": dict(yq.DEFAULT_UNIT_COSTS)}
    return yq.QuotaTracker(NOW, job=job, config=cfg, tracker_path=tmp_path / "t.json",
                           run_path=tmp_path / "run.json")


def match(*ids, home="A", away="B"):
    return {"home_team": home, "away_team": away, "date": "2026-11-29",
            "videos": [{"video_id": i, "title": f"{home} v {away} {i}"} for i in ids]}


@pytest.fixture
def hl(tmp_path, monkeypatch):
    root = tmp_path / "highlights"
    for mod in (srr, pne):
        monkeypatch.setattr(mod, "HIGHLIGHTS_DIR", root)
        monkeypatch.setattr(mod, "generate_summary", lambda: None)
    monkeypatch.setenv("YOUTUBE_API_KEY", "test-key")
    return root


def write(root, matches, rel="premier-league/2026/gameweek-13.json"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    data = {"competition": "Premier League", "generated_at": "2026-11-30T00:00:00Z",
            "matches": matches}
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def kept(path, i=0):
    return [v["video_id"] for v in json.loads(path.read_text(encoding="utf-8"))["matches"][i]["videos"]]


# ── video_status: Found / MISSING / UNKNOWN ──────────────────────────────────────

def test_batches_of_50_and_one_unit_each(tmp_path):
    yt = FakeYouTube(fixture("content_details.json"))
    ids = [f"v{i:03d}" for i in range(120)] + ["vidGlobal01"]
    q = tracker(tmp_path)
    rep = vs.fetch_video_status(ids, "k", q, part="contentDetails", fields="f", session=yt)
    assert [len(c["ids"]) for c in yt.calls] == [50, 50, 21]
    assert q.job_units == 3 and rep.batches_ok == 3
    assert isinstance(rep.states["vidGlobal01"], vs.Found)
    assert rep.states["v000"] is vs.MISSING


def test_failed_batch_is_unknown_not_missing(tmp_path):
    yt = FakeYouTube(fixture("status.json"), fail_batches={0})
    ids = [f"x{i:03d}" for i in range(49)] + ["vidNoEmbed1", "vidEmbedOk1"]
    rep = vs.fetch_video_status(ids, "k", tracker(tmp_path), part="status", fields="f", session=yt)
    assert rep.states["vidNoEmbed1"] is vs.UNKNOWN          # first batch failed
    assert isinstance(rep.states["vidEmbedOk1"], vs.Found)  # second batch fine
    assert rep.batches_failed == 1


def test_http_error_batch_is_unknown_and_403_stops(tmp_path):
    yt = FakeYouTube(fixture("status.json"), status_for={0: (403, fixture("quota_exceeded.json"))})
    ids = [f"x{i:03d}" for i in range(60)]
    rep = vs.fetch_video_status(ids, "k", tracker(tmp_path), part="status", fields="f", session=yt)
    assert len(yt.calls) == 1 and "403" in rep.budget_stop
    assert all(s is vs.UNKNOWN for s in rep.states.values())


def test_budget_stop_leaves_the_rest_unknown(tmp_path):
    yt = FakeYouTube(fixture("status.json"))
    ids = [f"x{i:03d}" for i in range(149)] + ["vidNoEmbed1"]
    q = tracker(tmp_path, budget=2)
    rep = vs.fetch_video_status(ids, "k", q, part="status", fields="f", session=yt)
    assert len(yt.calls) == 2 and q.job_units == 2 and rep.budget_stop
    assert rep.states["x000"] is vs.MISSING
    assert rep.states["vidNoEmbed1"] is vs.UNKNOWN


def test_refused_before_any_call_when_budget_is_spent(tmp_path):
    yt = FakeYouTube(fixture("status.json"))
    rep = vs.fetch_video_status(["vidNoEmbed1"], "k", tracker(tmp_path, budget=0),
                                part="status", fields="f", session=yt)
    assert yt.calls == [] and rep.states["vidNoEmbed1"] is vs.UNKNOWN and rep.budget_stop


# ── strip_region_restricted ──────────────────────────────────────────────────────

@pytest.mark.parametrize("locked_id", [
    "vidAllowUS1",   # allow list
    "vidBlock002",   # block list
    "vidNowhere1",   # empty allow list: plays nowhere, NOT unrestricted
    "vidGone0001",   # not returned by the API: removed
])
def test_strip_drops_a_locked_clip_when_a_global_one_exists(hl, tmp_path, locked_id):
    p = write(hl, [match(locked_id, "vidGlobal01")])
    yt = FakeYouTube(fixture("content_details.json"))
    assert srr.main([], session=yt, quota=tracker(tmp_path)) == 0
    assert kept(p) == ["vidGlobal01"]
    assert yt.calls[0]["part"] == "contentDetails"
    assert "regionRestriction" in yt.calls[0]["fields"]


@pytest.mark.parametrize("ids", [
    ("vidGlobal01", "vidGlobal02"),    # no restriction at all
    ("vidGlobal01", "vidBlkEmpty"),    # empty block list = everywhere
    ("vidAllowUS1", "vidBlock002"),    # all locked: keep them all
])
def test_strip_leaves_matches_without_a_locked_and_global_pair(hl, tmp_path, ids):
    p = write(hl, [match(*ids)])
    before = p.read_bytes()
    srr.main([], session=FakeYouTube(fixture("content_details.json")), quota=tracker(tmp_path))
    assert p.read_bytes() == before


def test_strip_never_acts_on_a_failed_batch(hl, tmp_path):
    p = write(hl, [match("vidAllowUS1", "vidGlobal01")])
    before = p.read_bytes()
    srr.main([], session=FakeYouTube(fixture("content_details.json"), fail_batches={0}),
             quota=tracker(tmp_path))
    assert p.read_bytes() == before


def test_strip_never_acts_after_a_budget_stop(hl, tmp_path):
    p = write(hl, [match("vidAllowUS1", "vidGlobal01")])
    before = p.read_bytes()
    yt = FakeYouTube(fixture("content_details.json"))
    assert srr.main([], session=yt, quota=tracker(tmp_path, budget=0)) == 0   # clean stop
    assert yt.calls == [] and p.read_bytes() == before


def test_strip_skips_only_the_matches_it_could_not_check(hl, tmp_path):
    # 52 distinct ids: batch 1 (ids 0-49) fails, batch 2 (ids 50-51) succeeds.
    filler = [match(f"f{i:03d}", f"g{i:03d}", home=f"H{i}") for i in range(24)]
    p = write(hl, [match("vidAllowUS1", "vidGlobal01")] + filler
              + [match("vidBlock002", "vidGlobal02")])
    srr.main([], session=FakeYouTube(fixture("content_details.json"), fail_batches={0}),
             quota=tracker(tmp_path))
    assert kept(p, 0) == ["vidAllowUS1", "vidGlobal01"]   # in the failed batch: untouched
    assert kept(p, 25) == ["vidGlobal02"]                  # checked: stripped as usual


def test_strip_dry_run_writes_nothing_and_keeps_the_file_format(hl, tmp_path, capsys):
    p = write(hl, [match("vidAllowUS1", "vidGlobal01"), match("vidGlobal02")])
    before = p.read_bytes()
    srr.main(["--dry-run"], session=FakeYouTube(fixture("content_details.json")),
             quota=tracker(tmp_path))
    assert p.read_bytes() == before
    out = capsys.readouterr().out
    assert "REMOVE  [vidAllowUS1]" in out and "keep    [vidGlobal01]" in out
    assert "Unique videos probed:            2" in out
    assert "Geo-locked clips removed:        1" in out
    srr.main([], session=FakeYouTube(fixture("content_details.json")), quota=tracker(tmp_path))
    data = json.loads(p.read_text(encoding="utf-8"))
    assert set(data) == {"competition", "generated_at", "matches"}
    assert data["generated_at"] != "2026-11-30T00:00:00Z"
    assert data["matches"][0]["videos"] == [{"video_id": "vidGlobal01", "title": "A v B vidGlobal01"}]
    assert data["matches"][1]["videos"] == [{"video_id": "vidGlobal02", "title": "A v B vidGlobal02"}]


def test_strip_only_asks_for_matches_with_two_clips_and_records_units(hl, tmp_path):
    write(hl, [match("vidAllowUS1"), match("vidBlock002", "vidGlobal01")])
    yt = FakeYouTube(fixture("content_details.json"))
    q = tracker(tmp_path)
    srr.main([], session=yt, quota=q)
    assert yt.calls[0]["ids"] == ["vidBlock002", "vidGlobal01"]
    assert yq.load_run_days(tmp_path / "run.json") == {
        "2026-12-08": {"strip-region-restricted": {"videos.list": 1}}}


def test_strip_needs_an_api_key(hl, tmp_path, monkeypatch):
    write(hl, [match("vidAllowUS1", "vidGlobal01")])
    monkeypatch.delenv("YOUTUBE_API_KEY")
    yt = FakeYouTube(fixture("content_details.json"))
    assert srr.main([], session=yt, quota=tracker(tmp_path)) == 1 and yt.calls == []


# ── prune_non_embeddable ────────────────────────────────────────────────────────

def ptracker(tmp_path, budget=100):
    return tracker(tmp_path, budget, job="prune-non-embeddable")


@pytest.mark.parametrize("blocked_id", [
    "vidNoEmbed1",   # embedding disabled
    "vidPrivate1",   # private (status.embeddable may still say true)
    "vidGone0001",   # not returned: removed
])
def test_prune_drops_a_non_embeddable_clip_when_an_embeddable_one_exists(hl, tmp_path, blocked_id):
    p = write(hl, [match(blocked_id, "vidEmbedOk1")])
    yt = FakeYouTube(fixture("status.json"))
    assert pne.main([], session=yt, quota=ptracker(tmp_path)) == 0
    assert kept(p) == ["vidEmbedOk1"]
    assert yt.calls[0]["part"] == "status"
    assert "embeddable" in yt.calls[0]["fields"] and "privacyStatus" in yt.calls[0]["fields"]


@pytest.mark.parametrize("ids", [
    ("vidEmbedOk1", "vidEmbedOk2"),     # all embeddable
    ("vidEmbedOk1", "vidUnlisted"),     # unlisted still embeds
    ("vidNoEmbed1", "vidPrivate1"),     # all blocked: keep them all
])
def test_prune_leaves_matches_without_a_mixed_pair(hl, tmp_path, ids):
    p = write(hl, [match(*ids)])
    before = p.read_bytes()
    pne.main([], session=FakeYouTube(fixture("status.json")), quota=ptracker(tmp_path))
    assert p.read_bytes() == before


def test_prune_never_acts_on_a_failed_batch(hl, tmp_path):
    p = write(hl, [match("vidNoEmbed1", "vidEmbedOk1")])
    before = p.read_bytes()
    pne.main([], session=FakeYouTube(fixture("status.json"), fail_batches={0}),
             quota=ptracker(tmp_path))
    assert p.read_bytes() == before


def test_prune_never_acts_on_an_http_error_or_403(hl, tmp_path):
    p = write(hl, [match("vidNoEmbed1", "vidEmbedOk1")])
    before = p.read_bytes()
    for status in ((500, {}), (403, fixture("quota_exceeded.json"))):
        pne.main([], session=FakeYouTube(fixture("status.json"), status_for={0: status}),
                 quota=ptracker(tmp_path))
        assert p.read_bytes() == before


def test_prune_never_acts_after_a_budget_stop(hl, tmp_path):
    p = write(hl, [match("vidNoEmbed1", "vidEmbedOk1")])
    before = p.read_bytes()
    yt = FakeYouTube(fixture("status.json"))
    assert pne.main([], session=yt, quota=ptracker(tmp_path, budget=0)) == 0
    assert yt.calls == [] and p.read_bytes() == before


def test_prune_output_and_format(hl, tmp_path, capsys):
    p = write(hl, [match("vidNoEmbed1", "vidEmbedOk1")])
    pne.main([], session=FakeYouTube(fixture("status.json")), quota=ptracker(tmp_path))
    out = capsys.readouterr().out
    assert "REMOVE  [vidNoEmbed1]" in out and "Non-embeddable clips removed:    1" in out
    data = json.loads(p.read_text(encoding="utf-8"))
    assert set(data) == {"competition", "generated_at", "matches"}
    assert data["matches"][0]["videos"] == [{"video_id": "vidEmbedOk1", "title": "A v B vidEmbedOk1"}]
    assert yq.load_run_days(tmp_path / "run.json") == {
        "2026-12-08": {"prune-non-embeddable": {"videos.list": 1}}}


# ── No watch-page or oEmbed reads left ─────────────────────────────────────────────

def test_no_script_reads_youtube_watch_pages_or_oembed():
    scripts = Path(__file__).resolve().parents[1]
    for path in scripts.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        for needle in ("youtube.com/watch?v=", "youtube.com/oembed", "regionsAllowed"):
            assert needle not in text, f"{path.name} still uses {needle}"
