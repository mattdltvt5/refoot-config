"""standings-zones.json: valid, per-season, and the allocations the app shows."""
import copy
import io
import json
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import standings_zones  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TEAM_COUNTS = {
    "premier-league": 20, "laliga": 20, "serie-a": 20, "bundesliga": 18,
    "ligue-1": 18, "ucl": 36, "uel": 36,
}
LEAGUES = ["premier-league", "laliga", "serie-a", "bundesliga", "ligue-1"]


def base(zones):
    return [(z["id"], z["from"], z["to"]) for z in zones if not z["conditional"]]


def possible(zones):
    return [(z["id"], z["from"], z["to"]) for z in zones if z["conditional"]]


class FileTests(unittest.TestCase):
    def setUp(self):
        self.data = standings_zones.load()
        self.comps = self.data["competitions"]

    def zones(self, slug, season):
        return self.comps[slug]["standings_zones"][season]

    def test_file_is_valid(self):
        self.assertEqual(standings_zones.problems(self.data), [])

    def test_every_competition_with_a_table_and_its_team_count(self):
        self.assertEqual({s: c["teams"] for s, c in self.comps.items()}, TEAM_COUNTS)

    def test_team_counts_match_the_cached_tables(self):
        for slug, teams in TEAM_COUNTS.items():
            for f in (ROOT / "standings" / slug).glob("*.json"):
                rows = json.loads(f.read_text(encoding="utf-8")).get("standings") or []
                if rows:  # UEL may be empty (paywalled current season)
                    with self.subTest(slug=slug, file=f.name):
                        self.assertEqual(len(rows), teams)

    def test_every_league_season_in_the_data_has_its_own_zones(self):
        seasons = json.loads((ROOT / "fixtures" / "seasons.json").read_text(encoding="utf-8"))["seasons"]
        for slug in LEAGUES:
            for season in seasons.get(slug, []):
                with self.subTest(slug=slug, season=season):
                    self.assertIn(str(season), self.comps[slug]["standings_zones"])

    def test_conditional_zones_say_why(self):
        for slug, c in self.comps.items():
            for season, zones in c["standings_zones"].items():
                for z in zones:
                    if z["conditional"]:
                        with self.subTest(slug=slug, season=season, zone=z["label"]):
                            self.assertTrue(z.get("note", "").strip())
                            self.assertTrue(z.get("rules"), "one if / then per row")

    def test_default_is_never_conditional(self):
        # A season without its own list must not present an undecided place.
        for slug, c in self.comps.items():
            with self.subTest(slug=slug):
                self.assertEqual(possible(c["standings_zones"]["default"]), [])

    # ── 2026/27 (qualifying for 2027/28) ─────────────────────────────────────

    def test_premier_league_2026(self):
        z = self.zones("premier-league", "2026")
        self.assertEqual(base(z), [("ucl", 1, 4), ("uel", 5, 5), ("relegation", 18, 20)])
        self.assertEqual(possible(z), [("ucl", 5, 5), ("uel", 6, 6), ("uecl", 7, 7)])

    def test_laliga_and_serie_a_2026(self):
        for slug in ("laliga", "serie-a"):
            with self.subTest(slug=slug):
                z = self.zones(slug, "2026")
                self.assertEqual(base(z), [("ucl", 1, 4), ("uel", 5, 5), ("uecl", 6, 6),
                                           ("relegation", 18, 20)])
                self.assertEqual(possible(z), [("ucl", 5, 5), ("uel", 6, 6), ("uecl", 7, 7)])

    def test_bundesliga_2026(self):
        z = self.zones("bundesliga", "2026")
        self.assertEqual(base(z), [("ucl", 1, 4), ("uel", 5, 5), ("uecl", 6, 6),
                                   ("relegation_playoff", 16, 16), ("relegation", 17, 18)])
        self.assertEqual(possible(z), [("ucl", 5, 5), ("uel", 6, 6), ("uecl", 7, 7)])

    def test_ligue_1_2026(self):
        z = self.zones("ligue-1", "2026")
        self.assertEqual(base(z), [("ucl", 1, 3), ("ucl_qual", 4, 4), ("uel", 5, 5), ("uecl", 6, 6),
                                   ("relegation_playoff", 16, 16), ("relegation", 17, 18)])
        self.assertEqual(possible(z), [("ucl", 4, 4), ("uel", 6, 6), ("uecl", 7, 7)])

    def test_2026_performance_spot_notes_move_the_other_places_down(self):
        for slug in ("premier-league", "laliga", "serie-a", "bundesliga"):
            with self.subTest(slug=slug):
                [eps] = [z for z in self.zones(slug, "2026") if z["conditional"] and z["id"] == "ucl"]
                self.assertIn("Europa League and Conference League places also move down one",
                              eps["note"])
                self.assertEqual([r["then"] for r in eps["rules"]], [
                    "5th place gets a Champions League place",
                    "The extra place drops to 6th",
                    "Europa League and Conference League places move down one"])

    def test_2026_cup_rules_name_the_same_cup_and_competition_as_the_note(self):
        for slug in LEAGUES:
            for z in self.zones(slug, "2026"):
                if not z["conditional"] or z["id"] == "ucl":
                    continue
                with self.subTest(slug=slug, zone=z["label"]):
                    [rule] = z["rules"]
                    self.assertTrue(z["note"].startswith(rule["if"] + ", its "))
                    self.assertIn(f"Its {z['label']} place passes", rule["then"])

    # ── 2025/26: finished and fully resolved (checked against the 2026/27 entrants) ──

    def test_2025_is_fully_resolved(self):
        # Every cup cascade and Performance Spot is decided: no "possible" places.
        for slug in LEAGUES:
            with self.subTest(slug=slug):
                self.assertEqual(possible(self.zones(slug, "2025")), [])

    def test_2025_premier_league(self):
        # England's Performance Spot (5th); FA Cup and EFL Cup winner Man City (2nd)
        # passed both cup places down: 6th-7th Europa League, 8th Conference League.
        self.assertEqual(base(self.zones("premier-league", "2025")),
                         [("ucl", 1, 5), ("uel", 6, 7), ("uecl", 8, 8), ("relegation", 18, 20)])

    def test_2025_laliga(self):
        # Spain's Performance Spot (5th); Copa del Rey winner Real Sociedad (10th)
        # took its own Europa League place, so nothing passed down.
        self.assertEqual(base(self.zones("laliga", "2025")),
                         [("ucl", 1, 5), ("uel", 6, 6), ("uecl", 7, 7), ("relegation", 18, 20)])

    def test_2025_serie_a(self):
        # Coppa Italia winner Inter (1st): its places passed to 6th and 7th.
        self.assertEqual(base(self.zones("serie-a", "2025")),
                         [("ucl", 1, 4), ("uel", 5, 6), ("uecl", 7, 7), ("relegation", 18, 20)])

    def test_2025_bundesliga(self):
        # DFB-Pokal winner Bayern (1st): its places passed to 6th and 7th.
        self.assertEqual(base(self.zones("bundesliga", "2025")),
                         [("ucl", 1, 4), ("uel", 5, 6), ("uecl", 7, 7),
                          ("relegation_playoff", 16, 16), ("relegation", 17, 18)])

    def test_2025_ligue_1(self):
        # Coupe de France winner Lens (2nd): its places passed to 6th and 7th.
        self.assertEqual(base(self.zones("ligue-1", "2025")),
                         [("ucl", 1, 3), ("ucl_qual", 4, 4), ("uel", 5, 6), ("uecl", 7, 7),
                          ("relegation_playoff", 16, 16), ("relegation", 17, 18)])

    def test_league_phase_bands(self):
        for slug in ("ucl", "uel"):
            with self.subTest(slug=slug):
                c = self.comps[slug]["standings_zones"]
                self.assertEqual(list(c), ["default"])  # never keyed by a domestic season
                self.assertEqual(base(c["default"]),
                                 [("ko_r16", 1, 8), ("ko_playoff", 9, 24), ("eliminated", 25, 36)])


class ValidatorTests(unittest.TestCase):
    def setUp(self):
        self.good = {"competitions": {"x": {"teams": 18, "standings_zones": {"default": [
            {"id": "ucl", "label": "Champions League", "from": 1, "to": 4, "conditional": False},
            {"id": "ucl", "label": "Champions League", "from": 5, "to": 5, "conditional": True,
             "note": "If"},
            {"id": "uel", "label": "Europa League", "from": 5, "to": 5, "conditional": False},
            {"id": "relegation", "label": "Relegation", "from": 17, "to": 18, "conditional": False},
        ]}}}}

    def zones(self, d):
        return d["competitions"]["x"]["standings_zones"]["default"]

    def test_good_passes_and_conditional_may_overlap_base(self):
        self.assertEqual(standings_zones.problems(self.good), [])

    def test_overlapping_base_zones(self):
        d = copy.deepcopy(self.good)
        self.zones(d)[2]["from"] = 4
        self.assertTrue(any("overlaps" in p for p in standings_zones.problems(d)))

    def test_zone_past_team_count(self):
        d = copy.deepcopy(self.good)
        self.zones(d)[3]["to"] = 20
        self.assertTrue(any("exceeds 18 teams" in p for p in standings_zones.problems(d)))

    def test_bad_season_key(self):
        d = copy.deepcopy(self.good)
        d["competitions"]["x"]["standings_zones"]["26/27"] = []
        self.assertTrue(any("season key" in p for p in standings_zones.problems(d)))

    def test_missing_default_unknown_id_bad_range(self):
        d = copy.deepcopy(self.good)
        zs = d["competitions"]["x"]["standings_zones"]
        zs["2026"] = zs.pop("default")
        zs["2026"][0]["id"] = "champions"
        zs["2026"][3]["from"] = 19
        ps = standings_zones.problems(d)
        self.assertTrue(any("no 'default'" in p for p in ps))
        self.assertTrue(any("unknown id" in p for p in ps))
        self.assertTrue(any("bad range" in p for p in ps))

    def test_rules_need_if_then_and_a_note(self):
        d = copy.deepcopy(self.good)
        z = self.zones(d)[1]
        z["rules"] = [{"if": "If a", "then": "b", "detail": "c"}, {"if": "If d", "then": "e"}]
        self.assertEqual(standings_zones.problems(d), [])
        for bad, says in (([], "non-empty list"), ([{"if": "If a"}], "'then'"), (["x"], "not an object"),
                          ([{"if": "If a", "then": "b", "detail": ""}], "detail"),
                          ([{"if": "If a", "then": "b", "than": "c"}], "unknown keys")):
            with self.subTest(says=says):
                z["rules"] = bad
                self.assertTrue(any(says in p for p in standings_zones.problems(d)))
        z["rules"] = [{"if": "If a", "then": "b"}]
        del z["note"]
        self.assertTrue(any("need a note" in p for p in standings_zones.problems(d)))

    def test_check_table(self):
        d = copy.deepcopy(self.good)
        d["competitions"]["x"]["standings_zones"]["2026"] = self.zones(d)
        self.assertEqual(standings_zones.check_table(d, "x", 2026, 18), [])
        self.assertTrue(standings_zones.check_table(d, "x", 2026, 20))
        self.assertTrue(any("uses 'default'" in p
                            for p in standings_zones.check_table(d, "x", 2027, 18)))

    def test_sync_standings_logs_problems_without_failing(self):
        import sync_standings
        d = copy.deepcopy(self.good)
        d["competitions"]["premier-league"] = {"teams": 20, "standings_zones": {
            "default": [], "2026": []}}
        err = io.StringIO()
        with mock.patch.object(standings_zones, "load", return_value=d), redirect_stderr(err):
            sync_standings._log_zone_problems("premier-league", 2027, 18)
        self.assertIn("table has 18 teams", err.getvalue())
        self.assertIn("uses 'default'", err.getvalue())


if __name__ == "__main__":
    unittest.main()
