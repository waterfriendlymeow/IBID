import tomllib
import unittest
from datetime import datetime, timezone
from pathlib import Path

from radar import honors, rank, social, sources, venues
from radar.__main__ import build_news, build_papers, last_week, slim

CFG = tomllib.loads((Path(__file__).parent.parent / "config.toml").read_text("utf-8"))
NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)


def topics(title, body="", cats=()):
    return [t for _, t in rank.classify(CFG["topics"], title, body, cats)]


class Radar(unittest.TestCase):
    def test_classify(self):
        self.assertEqual(topics("An NPU compiler")[0], "npu")
        self.assertEqual(topics("리벨리온, 새 NPU 공개")[0], "npu")
        self.assertEqual(topics("휴머노이드 로봇 양산")[0], "robot")
        self.assertIn("llm", topics("RAG for finance"))
        self.assertEqual(topics("Good Rag: Typography details"), [])
        self.assertEqual(topics("자전거로 뉴욕 둘러보기"), [])

    def test_dates(self):
        self.assertEqual(sources.when("2026-12-24 09:00:00"), "2026-12-24T00:00:00+00:00")
        self.assertIsNone(sources.when("엊그제"))
        self.assertEqual(last_week(datetime(2027, 1, 4).date())[0], "2026-W53")
        self.assertEqual(last_week(datetime(2026, 12, 24).date())[0], "2026-W51")

    def test_urls_and_markup(self):
        self.assertEqual(sources.web_url("javascript:alert(1)"), "")
        self.assertEqual(sources.clean("<b>A</b> &amp; B<script>x()</script>"), "A & B")
        self.assertEqual(sources.arxiv_id("https://arxiv.org/pdf/2612.12345v2"), "2612.12345")

    def test_merge_same_paper(self):
        a = {"id": "2612.00001", "title": "LLM agents", "abstract": "", "cats": ["cs.CL"], "published": "2026-12-23T00:00:00+00:00"}
        b = {"id": "2612.00001", "title": "LLM agents", "up": 30, "stars": 5, "cats": []}
        h = {"url": "https://arxiv.org/abs/2612.00001", "points": 9, "comments": 2, "hn": "https://news.ycombinator.com/item?id=1"}
        got = build_papers(CFG, [a, b], [h], NOW)
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0]["up"], got[0]["hn"]["points"], got[0]["topics"][0]), (30, 9, "llm"))

    def test_slim_keeps_authors_for_citation(self):
        got = slim({"id": "1", "title": "t", "authors": [str(n) for n in range(30)]})
        self.assertEqual((len(got["authors"]), got.get("more")), (30, None))
        got = slim({"id": "1", "title": "t", "authors": [str(n) for n in range(90)]})
        self.assertEqual(len(got["authors"]) + got["more"], 90)

    def test_accepted_comment(self):
        def got(c):
            h = honors.accepted(c, CFG["venues"], 2026)
            return h and (h["name"], h["year"], h["level"])
        self.assertEqual(got("15 pages, accepted at HPCA 2027"), ("HPCA", 2027, "accept"))
        self.assertEqual(got("Published at ICML 2026 (Oral). Code: https://x.y"), ("ICML", 2026, "oral"))
        self.assertEqual(got("Architecture (HPCA 2027)"), ("HPCA", 2027, "accept"))
        self.assertEqual(got("CVPR'26 Highlight"), ("CVPR", 2026, "spotlight"))
        for c in ("Accepted at ASP-DAC 2027", "submitted to DAC 2027", "Accepted at CATS Workshop at ICML 2026", "NeurIPS 2019",
                  "Findings of EMNLP 2026", "accepted in the Engineering Track at DAC 2026", "", None):
            self.assertIsNone(got(c), c)

    def test_honor_outranks_buzz(self):
        base = {"title": "LLM agents", "abstract": "", "cats": ["cs.CL"], "published": "2026-12-20T00:00:00+00:00"}
        loud = {**base, "id": "1", "up": 500, "stars": 9000}
        good = {**base, "id": "2", "title": "LLM agents two", "comment": "Accepted to ICLR 2027"}
        got = {p["id"]: p for p in build_papers(CFG, [loud, good], [], NOW, {"Bluesky": {"1": {"n": 900, "url": "u"}}})}
        self.assertGreater(got["2"]["score"], got["1"]["score"])
        self.assertGreater(rank.buzz(got["1"]), rank.buzz(got["2"]))

    def test_award_page_and_social_tally(self):
        row = '<tr><td> <div>%s</div></td><td><a href="/virtual/2026/oral/12" style="x">A &amp; B</a></td></tr>'
        self.assertEqual(honors.parse_awards(row % "Best Paper"), [("Best Paper", "A & B", "/virtual/2026/oral/12", "12", "")])
        self.assertEqual(honors.parse_awards(row % "Test of Time Award"), [])
        got = social.tally([("x arxiv.org/abs/2612.00001v2", 3, "a"), ("arxiv.org/pdf/2612.00001", 9, "b"), ("arxiv.org/abs/2612.00002", 0, "c")])
        self.assertEqual(got, {"2612.00001": {"n": 12, "url": "b"}})

    def test_loudest_mixes_places(self):
        ps = [{"id": f"h{n}", "up": 100 + n} for n in range(5)] + [{"id": "b", "up": 0, "sns": {"Bluesky": {"n": 20}}}, {"id": "quiet", "up": 1}]
        self.assertEqual([p["id"] for p in rank.loudest(ps, 3)], ["h4", "b", "h3"])

    def test_pick_covers_topics_and_skips_seen(self):
        ps = [{"id": f"{t['id']}{n}", "topics": [t["id"]], "score": n + (50 if t["id"] == "llm" else 0)}
              for t in CFG["topics"] for n in range(5)]
        got = rank.pick(ps, CFG["topics"], 6, seen={"llm4"})
        self.assertEqual({p["topics"][0] for p in got}, {t["id"] for t in CFG["topics"]})
        self.assertEqual(len(got), 6)
        self.assertNotIn("llm4", [p["id"] for p in got])

    def test_news_window_and_duplicates(self):
        def n(title, src, date):
            return {"title": title, "url": f"https://{src}.kr/{len(title)}", "source": src, "excerpt": "", "published": date}
        rows = [n("리벨리온 새 NPU 공개 행사", "a", "2026-12-23T00:00:00+00:00"),
                n("리벨리온 새 NPU 공개", "b", "2026-12-23T01:00:00+00:00"),
                n("퓨리오사 NPU 투자", "a", "2026-11-01T00:00:00+00:00"), n("NPU 소식", "a", None)]
        got = build_news(CFG, rows, [], datetime(2026, 12, 20, tzinfo=timezone.utc), NOW)
        self.assertEqual(len(got), 1)
        self.assertEqual(len(got[0]["also"]), 1)

    def test_every_conference_has_two_editions_in_any_year(self):
        for this in range(2026, 2031):
            for v in CFG["venues"]:
                self.assertEqual(len(venues.editions(v, this)), 2, f"{v['id']} {this}")


if __name__ == "__main__":
    unittest.main()
