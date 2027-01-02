"""학회별 많이 인용된 논문. python -m radar.venues [학회 id ...]

학회마다 파일을 따로 두고 일주일이 지난 것만 새로 받는다. 요청이 거절되면 기존 파일을
그대로 두고 다음 실행 때 다시 시도한다. S2_API_KEY가 있으면 거절이 훨씬 줄어든다."""
import json
import os
import re
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import rank, sources

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT.parent / "site" / "data" / "venues"
S2 = "https://api.semanticscholar.org/graph/v1/paper"
TOP, FRESH, THIN = 80, timedelta(days=7), 200


arxiv_busy = False                      # 한 번 거절되면 이번 실행에서는 arXiv를 더 부르지 않는다


class Busy(Exception):
    pass


def s2(path, body=None, tries=6):
    head = {"User-Agent": sources.UA, "Content-Type": "application/json"}
    if os.environ.get("S2_API_KEY"):
        head["x-api-key"] = os.environ["S2_API_KEY"]
    data = json.dumps(body).encode() if body is not None else None
    for n in range(tries):
        time.sleep(1.1)
        try:
            with urllib.request.urlopen(urllib.request.Request(S2 + path, data, head), timeout=30, context=sources.TLS) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                raise
            time.sleep(2 * (n + 1))
        except (TimeoutError, urllib.error.URLError):
            time.sleep(2)
    raise Busy("Semantic Scholar가 계속 거절함")


def indexed(venue, year):
    q = urllib.parse.urlencode({"venue": venue, "year": year, "sort": "citationCount:desc",
                                "fields": "title,abstract,authors,citationCount,externalIds,url"})
    d = s2("/search/bulk?" + q)
    rows = []
    for x in (d.get("data") or [])[:300]:
        ax = (x.get("externalIds") or {}).get("ArXiv")
        rows.append({"id": ax or x["paperId"], "title": sources.clean(x["title"]),
                     "abstract": sources.clean(x.get("abstract")), "cites": x.get("citationCount") or 0,
                     "authors": [a["name"] for a in x.get("authors") or []],
                     "url": f"https://arxiv.org/abs/{ax}" if ax else sources.web_url(x.get("url"))})
    return d.get("total") or 0, rows


def self_reported(short, year):
    """arXiv 코멘트에 학회명과 연도를 적은 논문. 워크숍은 뺀다."""
    q = urllib.parse.urlencode({"search_query": f'co:"{short} {year}" ANDNOT co:workshop',
                                "sortBy": "submittedDate", "sortOrder": "descending", "max_results": 200})
    time.sleep(3)
    rows = sources.parse_arxiv(sources.get("https://export.arxiv.org/api/query?" + q, timeout=30, tries=2))
    if rows:
        found = s2("/batch?fields=citationCount", {"ids": ["ARXIV:" + r["id"] for r in rows]})
        for r, f in zip(rows, found):
            r["cites"] = (f or {}).get("citationCount") or 0
            r["url"] = f"https://arxiv.org/abs/{r['id']}"
    return rows


def edition(cfg, v, year, usual=0):
    """usual은 이전 회차의 수록 편수. 그 10%도 안 되면 아직 수록 전이고, 있는 것은 대개
    연도가 잘못 붙은 옛 논문이라 버리고 arXiv 채택 표시만 쓴다."""
    total, rows = indexed(v["venue"], year)
    if total < usual * 0.1:
        total, rows = 0, []
    if v.get("only_topics"):
        rows = [r for r in rows if rank.classify(cfg["topics"], r["title"], r["abstract"])]
        total = len(rows)
    global arxiv_busy
    extra, partial = [], total < THIN and arxiv_busy
    if total < THIN and not arxiv_busy:
        try:
            extra = self_reported(v["short"], year)
        except (Busy, OSError):  # 보충만 실패하면 받은 만큼 저장하고 다음 날 다시 시도
            partial = arxiv_busy = True
    names = {re.sub(r"\W+", "", r["title"].lower()) for r in rows}
    extra = [r for r in extra if re.sub(r"\W+", "", r["title"].lower()) not in names]
    rows = sorted(rows + extra, key=lambda r: -r["cites"])
    out = []
    for r in rows[:TOP]:
        r["topics"] = [t for _, t in rank.classify(cfg["topics"], r["title"], r["abstract"], r.get("cats", ()))]
        r["abstract"] = sources.clean(r["abstract"], 700)
        if len(r["authors"]) > 6:
            r["more"], r["authors"] = len(r["authors"]) - 5, r["authors"][:5]
        out.append({k: r[k] for k in ("id", "title", "url", "abstract", "authors", "more", "cites", "topics") if r.get(k)})
    return {"year": year, "known": total + len(extra), "from_arxiv": len(extra), "papers": out, "partial": partial}


def editions(v, this):
    """최근 두 회차의 연도. 2년에 한 번 열리는 학회는 네 해를 봐야 두 번이 나온다."""
    return [y for y in range(this, this - 4, -1) if v.get("parity") in (None, "odd" if y % 2 else "even")][:2]


def update(cfg, only=(), budget=240):
    """오래된 학회부터 budget초 안에서 갱신한다."""
    OUT.mkdir(parents=True, exist_ok=True)
    now, begin = datetime.now(timezone.utc), time.monotonic()

    def stamp(v):
        f = OUT / f"{v['id']}.json"
        return json.loads(f.read_text("utf-8"))["updated"] if f.exists() else ""

    queue = sorted((v for v in cfg["venues"] if not only or v["id"] in only), key=stamp)
    for v in queue:
        if not only and stamp(v) and now - datetime.fromisoformat(stamp(v)) < FRESH:
            continue
        if time.monotonic() - begin > budget:
            print("  학회: 남은 곳은 다음 실행 때 이어서 받습니다.")
            break
        years = editions(v, date.today().year)
        try:
            old = edition(cfg, v, years[1])
            new = edition(cfg, v, years[0], old["known"] - old["from_arxiv"])
            got = [e for e in (new, old) if len(e["papers"]) >= 5]
        except Exception as e:  # 한 학회가 실패해도 나머지 자료는 저장한다
            print(f"  ! {v['short']}: {type(e).__name__}: {e}", flush=True)
            continue
        if got:
            seen = now - (FRESH - timedelta(hours=20) if any([e.pop("partial") for e in got]) else timedelta())
            text = json.dumps({"id": v["id"], "updated": seen.isoformat(timespec="seconds"), "years": got}, ensure_ascii=False, indent=1)
            (OUT / f"{v['id']}.json").write_text(text, "utf-8")
        print(f"  {v['short']}: " + (", ".join(f"{e['year']}년 {e['known']}편" for e in got) or "자료 없음"), flush=True)
    listed = [{"id": v["id"], "name": v["short"], "full": v.get("full", v["venue"]), "group": v["group"]}
              for v in cfg["venues"] if (OUT / f"{v['id']}.json").exists()]
    index = OUT.parent / "index.json"  # 학회만 따로 받아도 화면 목록에 바로 나타나게
    if index.exists():
        d = json.loads(index.read_text("utf-8")) | {"venues": listed}
        index.write_text(json.dumps(d, ensure_ascii=False, indent=1), "utf-8")
    return listed


if __name__ == "__main__":
    update(tomllib.loads((ROOT / "config.toml").read_text("utf-8")), sys.argv[1:], budget=900)
