"""Run with: python -m unittest discover scripts"""
import unittest
from datetime import datetime, timezone

import build_data as b

NV = ["Nvidia"]


class Headlines(unittest.TestCase):
    def test_keeps_a_real_reason(self):
        self.assertGreater(b.score("Nvidia stock jumps nearly 12% on cloud business model report", "Yahoo Finance", NV, 11.75), 6)

    def test_drops_filler(self):
        for t in ["Prediction: Nvidia Stock Will Skyrocket in 2027 Thanks to This Incredible News",
                  "If You Had Invested $10,000 in Nvidia Stock 20 Years Ago, Here's How Much You'd Have Today",
                  "Could Nvidia Stock Really Fall to $62 a Share?",
                  "See How Much Nvidia Stock Is Held by Members of Congress",
                  "What To Watch Before Buying Nvidia Stock In 2027"]:
            self.assertEqual(b.score(t, "", NV, 5), 0, t)
            self.assertEqual(b.score(t, "", NV, -5), 0, t)

    def test_direction_belongs_to_the_asset(self):
        self.assertEqual(b.headline_direction("Much of Wall Street rises, but Nvidia's drop keeps the index in check", NV), -1)
        self.assertEqual(b.headline_direction("Gemini stock jumps 10% as crypto shares shrug off Nvidia and Tesla slide", NV), -1)
        self.assertIsNone(b.headline_direction("Broadcom rallies after earnings", NV))

    def test_real_headlines_rank_sensibly(self):
        items = [{"h": h, "s": ""} for h in [
            "US Stock Market Update | NVIDIA (NVDA.US) Falls Nearly 2% as Dominance in AI Chip Market Faces Challenges",
            "Nvidia stock falls 36% from peak as JPMorgan flags Icarus risk",
            "Nvidia Stock Falls as Singapore Charges Former Customer in $162 Million Chip Case",
            "Nvidia Drops to Fourth as Apple Takes the Market Lead",
            "Micron Stock Falls 15% Despite Record Profits: Has the Memory Boom Peaked?"]]
        got = [g["h"] for g in b.pick(items, NV, -2.4)]
        self.assertTrue(any("Singapore" in h for h in got), got)
        self.assertFalse(any("Micron" in h or "from peak" in h for h in got), got)
        self.assertEqual(b.score("Zcash Jumps 84% This Year, Nears $1,000 as Bitcoin Weakness Persists", "", ["Bitcoin"], 1), 0)
        self.assertGreater(b.score("Bitcoin Rises Ahead of Fed Minutes", "", ["Bitcoin"], 1), 6)
        self.assertGreater(b.score("Gold falls as dollar firms, traders eye Fed minutes", "Reuters", ["Gold"], -1), 6)

    def test_off_target_headlines_are_dropped(self):
        for t, who, chg in [("Meta Drops Appeal Against Italy's EUR25 Million Fine", "Meta", -2.3),
                            ("Solana Falls 56% for the Year, Market Value Wiped Out", "Solana", -.15),
                            ("Hyperliquid Price Gains 172% as HYPE Lifts Altcoin Returns", "Hyperliquid", .7),
                            ("ZEC Open Interest on Hyperliquid Rises 103% From December 16 Low", "Hyperliquid", .7)]:
            self.assertEqual(b.score(t, "", [who], chg), 0, t)
        self.assertGreater(b.score("Oklo Is Down 5% Today and 73% This Year as Nuclear Stocks Slide", "", ["Oklo"], -3.9), 3)
        self.assertGreater(b.score("IonQ Stock Rises 5% After S&P MidCap 400 Inclusion Announcement", "", ["IonQ"], 5.8), 6)

    def test_wrong_direction_is_dropped(self):
        self.assertEqual(b.score("Nvidia stock drops amid AI jitters", "CNBC", NV, 4), 0)

    def test_best_first(self):
        got = b.pick([{"h": "Nvidia stock rises", "s": "X"}, {"h": "Nvidia stock rises after earnings beat", "s": "Reuters"}], NV, 3)
        self.assertEqual([g["why"] for g in got], [True, False])


class OtherDay(unittest.TestCase):
    def test_names_another_day(self):
        t = datetime(2026, 12, 30, 14, 30, tzinfo=timezone.utc).timestamp()
        self.assertTrue(b.other_day("Nvidia Stock (NVDA) Falls 1.2% (Dec 29)", t))
        self.assertFalse(b.other_day("Bitcoin price on December 30: BTC rises", t))
        self.assertFalse(b.other_day("Nvidia stock may fall further", t))


class Moves(unittest.TestCase):
    def test_includes_a_move_in_the_net_direction(self):
        bars = [(0, 100), (1, 150), (2, 120), (3, 90), (4, 70), (5, 71)]
        self.assertTrue(any(m["chg"] > 0 for m in b.biggest(bars, 1, 2)))
        bars = [(0, 100), (1, 80), (2, 60), (3, 45), (4, 48)]
        got = b.biggest(bars, 5, 3)
        self.assertTrue(any(m["chg"] > 0 for m in got))
        self.assertEqual([m["t"] for m in got], sorted(m["t"] for m in got))

    def test_high_and_low_use_traded_prices_not_closes(self):
        got = b.series([(1, 10, 12, 9), (2, 11, 11.5, 8), (3, 10.5, 11, 10)])
        self.assertEqual((got["hi"], got["hiT"], got["lo"], got["loT"]), (12, 1, 8, 2))

    def test_swing_ignores_a_partial_last_point(self):
        rows = [(i * 3600, 100 + i % 3) for i in range(20)]
        sw = b.sharpest_swing(rows + [(19 * 3600 + 600, 101)])
        self.assertLessEqual(sw["to"] - sw["from"], 3600)

    def test_market_move_matches_the_day(self):
        bench = [(0, 100), (b.DAY, 98), (2 * b.DAY, 99)]
        self.assertEqual(b.market_move(bench, b.DAY + 3600, "1d"), -2.0)
        self.assertIsNone(b.market_move(bench, 9 * b.DAY, "1d"))

    def test_months_ago(self):
        now = datetime(2026, 3, 31, tzinfo=timezone.utc).timestamp()
        self.assertEqual(datetime.fromtimestamp(b.months_ago(now, 1), timezone.utc).date().isoformat(), "2026-02-28")
        now = datetime(2026, 12, 30, tzinfo=timezone.utc).timestamp()
        self.assertEqual(datetime.fromtimestamp(b.months_ago(now, 12), timezone.utc).date().isoformat(), "2025-12-30")


class Break(unittest.TestCase):
    def test_futures_break_uses_last_prices(self):
        rows = [(i * 900, 100 + i % 7) for i in range(400)]
        real, b.closes = b.closes, lambda y, r, i: (([], None) if r == "1d" else (rows, 100))
        try:
            got = b.build_prices({"yahoo": "GC=F", "kind": "metal", "ticker": "GOLD"}, {}, 400 * 900)
        finally:
            b.closes = real
        self.assertGreater(len(got["ranges"]["1d"]["p"]), 50)

    def test_daily_prices_only_still_works(self):
        rows = [(i * b.DAY, 100 + i % 7) for i in range(400)]
        real, b.closes = b.closes, lambda y, r, i: (([], None) if i.endswith("m") else (rows, 100))
        try:
            got = b.build_prices({"yahoo": "GC=F", "kind": "metal", "ticker": "GOLD"}, {}, 400 * b.DAY)
        finally:
            b.closes = real
        self.assertIn("1d", got["ranges"])
        self.assertIn("1w", got["ranges"])


class Budget(unittest.TestCase):
    def test_no_budget_means_not_looked_up_yet(self):
        n = b.News({}, 1_800_000_000, budget=0)
        self.assertIsNone(n.explain({"ticker": "NVDA", "search": "", "mentions": NV}, {"t": 1_799_000_000, "bar": "1d", "chg": 1}))


if __name__ == "__main__":
    unittest.main()
