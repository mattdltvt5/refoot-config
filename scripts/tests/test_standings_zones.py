"""standings-zones.json: the app's season-chart zones stay well-formed."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TEAM_COUNTS = {
    "premier-league": 20, "laliga": 20, "serie-a": 20, "bundesliga": 18,
    "ligue-1": 18, "ucl": 36, "uel": 36,
}
KINDS = {"top", "middle", "playoff", "bottom"}


class StandingsZonesTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((ROOT / "standings-zones.json").read_text(encoding="utf-8"))

    def _lists(self):
        for slug, entry in self.data["competitions"].items():
            yield slug, "zones", entry["zones"]
            for season, zones in entry.get("seasons", {}).items():
                yield slug, season, zones

    def test_every_competition_with_a_table(self):
        self.assertEqual(set(self.data["competitions"]), set(TEAM_COUNTS))

    def test_zones_in_range_ordered_and_apart(self):
        for slug, where, zones in self._lists():
            last = 0
            keys = set()
            for z in zones:
                with self.subTest(slug=slug, where=where, zone=z.get("key")):
                    self.assertTrue(z["label"].strip())
                    self.assertIn(z["kind"], KINDS)
                    self.assertNotIn(z["key"], keys)
                    keys.add(z["key"])
                    self.assertGreater(z["from"], last, "zones overlap or are out of order")
                    self.assertLessEqual(z["from"], z["to"])
                    self.assertLessEqual(z["to"], TEAM_COUNTS[slug])
                    last = z["to"]


if __name__ == "__main__":
    unittest.main()
