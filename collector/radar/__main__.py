"""python -m radar          오늘 자료 수집 + 필요하면 지난주 요약
python -m radar --weekly  지난주 요약을 다시 만들기"""
import argparse
import json
import sys
import time as pause
import tomllib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

from . import honors, rank, social, sources, venues

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT.parent / "site" / "data"
KST = timezone(timedelta(hours=9))


def load(path, default):
    return json.loads(path.read_text("utf-8")) if path.exists() else default


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=1), "utf-8")
    tmp.replace(path)


class Status(list):
    def run(self, name, fn, *a):
        try:
            rows = fn(*a)
            self.append({"name": name, "ok": True, "count": len(rows)})
            return rows
        except Exception as e:
            self.append({"name": name, "ok": False, "count": 0, "error": f"{type(e).__name__}: {str(e)[:120]}"})
            print(f"  ! {name}: {e}", file=sys.stderr)
            return []


def build_papers(cfg, raw, talk, now, sns=None, known=None):
    """같은 논문의 arXiv·HF·HN 정보를 합치고 분류와 점수를 붙인다."""
    by = {}
    for p in raw:
        o = by.setdefault(p["id"], {"up": 0, "stars": 0, "cats": []})
        for k, v in p.items():
            if k in ("up", "stars"):
                o[k] = max(o[k], v)
            elif v and not o.get(k):
                o[k] = v
    for h in sorted(talk, key=lambda h: h["points"]):
        pid = sources.arxiv_id(h["url"])
        if pid in by:
            by[pid]["hn"] = {"points": h["points"], "comments": h["comments"], "url": h["hn"]}
    for place, found in (sns or {}).items():
        for pid, v in found.items():
            if pid in by:
                by[pid].setdefault("sns", {})[place] = v
    out = []
    for p in by.values():
        p["honor"] = honors.better((known or {}).get(honors.key(p["title"]), {}).get("honor"),
                                   honors.accepted(p.get("comment"), cfg["venues"], now.year))
        if p["honor"] and not p.get("featured"):    # 채택 소식이 새 소식이다
            p["featured"] = (p.get("updated") or p.get("published") or "")[:10]
        got = rank.classify(cfg["topics"], p["title"], p.get("abstract", ""), p["cats"])
        if got:
            p["topics"], p["fit"] = [t for _, t in got], got[0][0]
            p["url"] = f"https://arxiv.org/abs/{p['id']}"
            p["score"] = rank.paper_score(p, now)
            out.append(p)
    return out


def build_news(cfg, rows, talk, start, now, end=None):
    """end가 없으면 지금까지. 날짜를 모르는 기사는 언제 것인지 알 수 없어 뺀다."""
    end = end or now
    rows = rows + [{"title": h["title"], "url": h["url"] or h["hn"], "source": "Hacker News", "excerpt": "",
                    "published": h["published"], "hn": {"points": h["points"], "comments": h["comments"], "url": h["hn"]}}
                   for h in talk if not sources.arxiv_id(h["url"]) and not h["title"].startswith(("Ask HN", "Tell HN"))]
    out = []
    for n in rows:
        if not n["published"] or not start <= datetime.fromisoformat(n["published"]) <= end:
            continue
        got = rank.classify(cfg["topics"], n["title"], n["excerpt"])
        if got:
            out.append({**n, "topics": [t for _, t in got], "fit": got[0][0]})
    out = rank.merge_news(out)
    for n in out:
        n["id"], n["score"] = n["url"], rank.news_score(n, now)
    out.sort(key=lambda n: -n["score"])
    count, kept = Counter(), []
    for n in out:  # 한 매체가 목록을 채우지 않게 제한
        count[n["source"]] += 1
        if count[n["source"]] <= cfg["limits"]["per_source"]:
            kept.append(n)
    return kept


KEEP = ("id", "title", "url", "abstract", "authors", "published", "featured", "topics", "score", "up", "stars",
        "code", "tldr", "hn", "sns", "honor", "source", "excerpt", "also")


def slim(item):
    o = {k: item[k] for k in KEEP if item.get(k)}
    if "excerpt" in o:
        o["excerpt"] = sources.clean(o["excerpt"], 160)
    if len(o.get("authors", [])) > 60:    # 인용에 쓰니 웬만하면 모두 남긴다
        o["more"], o["authors"] = len(o["authors"]) - 50, o["authors"][:50]
    return o


def daily(cfg, today, now, feeds, st):
    lim = cfg["limits"]
    start = now - timedelta(days=7)
    days = [today - timedelta(days=n) for n in range(7)]
    known = honors.papers(honors.load())
    with ThreadPoolExecutor(7) as ex:
        a = ex.submit(st.run, "arXiv", sources.arxiv, cfg["topics"])
        b = ex.submit(st.run, "Hugging Face Papers", sources.hf, days)
        d = ex.submit(st.run, "Hacker News 논문", sources.hn, start, now, 3, "arxiv.org")
        e = ex.submit(st.run, "Hacker News", sources.hn, now - timedelta(days=3), now, 80)
        f = {k: ex.submit(st.run, k, fn, start) for k, fn in
             (("Bluesky", social.bluesky), ("Mastodon", social.mastodon), ("Lobsters", social.lobsters))}
    new, hot, talk, top = a.result(), b.result(), d.result(), e.result()
    sns = {k: v.result() or {} for k, v in f.items()}
    if not new and not hot:
        raise SystemExit("논문 소스가 모두 실패해서 기존 데이터를 그대로 둡니다.")
    pause.sleep(3)
    new = new + st.run("학회 채택 표시", sources.arxiv_accepted, cfg["venues"], (today.year, today.year + 1), start)
    # HF에서 온 논문은 채택 표시가 없어 arXiv에서 다시 받고, SNS에서 화제인데 빠진 논문도 채운다.
    want = {p["id"] for p in hot} | {sources.arxiv_id(h["url"]) for h in talk} | {i for v in sns.values() for i, x in v.items() if x["n"] >= 5}
    extra = sorted(want - {p["id"] for p in new} - {None})
    if extra:
        pause.sleep(3)
        new = new + st.run("화제 논문 보충", sources.arxiv_ids, extra)
    papers = build_papers(cfg, new + hot, talk, now, sns, known)

    seen = {i for n in range(1, 8) for i in load(DATA / "daily" / f"{today - timedelta(days=n)}.json", {}).get("picks", [])}
    picks = rank.pick(papers, cfg["topics"], lim["picks"], seen)
    fresh = [p for p in papers if p.get("published") and rank.age_days({"published": p["published"]}, now) <= 4]
    # 새 논문은 분야별로 돌아가며 뽑아 논문이 적은 NPU도 묻히지 않게 한다.
    lanes = [sorted((p for p in fresh if p["topics"][0] == t["id"]), key=lambda p: (-p["fit"], -p["score"], p["id"]))
             for t in cfg["topics"]]
    latest = [lane[n] for n in range(lim["per_list"]) for lane in lanes if n < len(lane)][:lim["per_list"]]
    chosen = sorted((p for p in papers if p["honor"]), key=lambda p: -p["score"])[:lim["per_list"]]
    loud = rank.loudest(papers, lim["per_list"])
    news = build_news(cfg, feeds, top, now - timedelta(days=3), now)[:lim["news"]]

    shown = {p["id"]: p for p in picks + chosen + loud + latest}
    out = {"date": str(today), "generated": now.isoformat(timespec="seconds"),
           "picks": [p["id"] for p in picks],
           "lists": {"new": [p["id"] for p in latest], "accepted": [p["id"] for p in chosen], "buzz": [p["id"] for p in loud]},
           "papers": {k: slim(v) for k, v in shown.items()}, "news": [slim(n) for n in news],
           "sources": list(st), "scanned": len({p["id"] for p in new + hot}), "ids": sorted(p["id"] for p in papers)}
    # 관심 키워드는 추천 목록에 못 든 논문에서도 찾는다. 날마다 덮어쓰고 저장소에는 넣지 않는다.
    save(DATA / "pool.json", {"date": str(today), "papers": [slim(p) for p in sorted(papers, key=lambda p: -p["score"])]})
    save(DATA / "daily" / f"{today}.json", out)
    print(f"{today}: 후보 {out['scanned']}편, 추천 {len(picks)}편, 소식 {len(news)}건")


def last_week(today):
    monday = today - timedelta(days=today.weekday() + 7)
    y, w, _ = monday.isocalendar()
    return f"{y}-W{w:02d}", monday


def weekly(cfg, today, feeds):
    name, monday = last_week(today)
    start = datetime.combine(monday, time(), KST)
    end = start + timedelta(days=7)
    this = sources.hf([monday + timedelta(days=n) for n in range(7)])
    before = sources.hf([monday - timedelta(days=n) for n in range(1, 8)])
    if not this:
        raise RuntimeError("지난주 논문을 가져오지 못했습니다.")
    talk = sources.hn(start, end, 3, "arxiv.org")
    pause.sleep(3)
    noted, known = sources.arxiv_ids(sorted({p["id"] for p in this})), honors.papers(honors.load())
    papers = build_papers(cfg, noted + this, talk, end, known=known)
    # HF에 잘 올라오지 않는 분야(주로 NPU)는 그 주 arXiv로 채운다.
    have = Counter(p["topics"][0] for p in papers)
    more = []
    for t in cfg["topics"]:
        if have[t["id"]] < 5:
            pause.sleep(3)
            more += sources.arxiv_range(t, monday, monday + timedelta(days=6))
    if more:
        papers = build_papers(cfg, noted + this + more, talk, end, known=known)
    papers.sort(key=lambda p: -p["score"])
    per = {t["id"]: [p["id"] for p in papers if p["topics"][0] == t["id"]][:5] for t in cfg["topics"]}
    ids = {i for v in per.values() for i in v}
    # 지난주 매일 모아둔 소식도 합친다. RSS는 오래된 글을 금방 내린다.
    saved = [n for d in range(7) for n in load(DATA / "daily" / f"{monday + timedelta(days=d)}.json", {}).get("news", [])]
    rows = [{**n, "excerpt": n.get("excerpt", "")} for n in saved if n["source"] != "Hacker News"]
    news = build_news(cfg, feeds + rows, sources.hn(start, end, 100), start, end, end)[:15]
    shown = [p for p in papers if p["id"] in ids]
    week = {"week": name, "start": str(monday), "end": str(monday + timedelta(days=6)),
            "keywords": rank.keyword_trend(this, before), "papers": shown, "news": news}
    week |= {"by_topic": per, "papers": {p["id"]: slim(p) for p in shown}, "news": [slim(n) for n in news],
             "counts": {"papers": len(this), "before": len(before)}}
    save(DATA / "weekly" / f"{name}.json", week)
    print(f"{name}: 논문 {len(this)}편, 소식 {len(news)}건, 키워드 {len(week['keywords'])}개")


def main():
    ap = argparse.ArgumentParser(prog="radar", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--weekly", action="store_true")
    only_weekly = ap.parse_args().weekly
    cfg = tomllib.loads((ROOT / "config.toml").read_text("utf-8"))
    now = datetime.now(timezone.utc)
    today = now.astimezone(KST).date()

    st = Status()
    with ThreadPoolExecutor(8) as ex:
        feeds = [n for rows in ex.map(lambda f: st.run(f["name"], sources.feed, f), cfg["feeds"]) for n in rows]
    honors.update(cfg)
    if not only_weekly:
        daily(cfg, today, now, feeds, st)
    if only_weekly or not (DATA / "weekly" / f"{last_week(today)[0]}.json").exists():
        try:
            weekly(cfg, today, feeds)
        except Exception as e:
            print(f"  ! 주간 요약: {type(e).__name__}: {e}", file=sys.stderr)
            if only_weekly:
                raise SystemExit(1)
    listed = venues.update(cfg, budget=cfg["limits"]["venue_seconds"])
    save(DATA / "index.json", {
        "venues": listed,
        "days": sorted((p.stem for p in (DATA / "daily").glob("*.json")), reverse=True),
        "weeks": sorted((p.stem for p in (DATA / "weekly").glob("*.json")), reverse=True),
        "topics": [{"id": t["id"], "name": t["name"]} for t in cfg["topics"]]})


if __name__ == "__main__":
    main()
