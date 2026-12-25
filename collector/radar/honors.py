"""유명 학회가 인정한 논문. python -m radar.honors

학회 공식 홈페이지의 수상작·발표 등급(Oral, Spotlight)을 읽고, 자동으로 읽을 수 없는 학회의
수상작은 awards.toml에 공식 페이지를 보고 적어 둔다. 새 논문은 저자가 arXiv에 적은 채택 표시로 찾는다."""
import json
import re
import sys
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import rank, sources

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT.parent / "site" / "data" / "honors.json"
VENUES = ROOT.parent / "site" / "data" / "venues"
FRESH, PER_VENUE = timedelta(days=7), 80
LEVEL = {"accept": 1, "spotlight": 2, "oral": 3, "award": 4}
NOT_MAIN = re.compile(r"workshop|challenge|competition|findings|submi(t|ssion)|under review|withdrawn|reject|tutorial|demo\b"
                      r"|(engineering|industry|student|late[- ]breaking)[\w ]* track|co-?located|doctoral|poster abstract", re.I)


def key(title):
    return re.sub(r"\W+", "", title.lower())


def accepted(comment, venues, since):
    """arXiv 코멘트에서 본 학회 채택 표시를 찾는다. 워크숍, Findings, 투고 중은 뺀다."""
    for part in re.split(r"[;\n]|\.\s", comment or ""):
        if NOT_MAIN.search(part):
            continue
        for v in venues:
            m = re.search(rf"(?<![\w-]){re.escape(v['short'])}\b[\s,'’]*(20\d\d|\d\d)\b", part)
            year = int(m.group(1)) + (2000 if len(m.group(1)) == 2 else 0) if m else 0
            if since <= year <= since + 2:
                level = ("award" if re.search(r"(best|outstanding) (student )?paper(?! (candidate|finalist|nominee))", part, re.I) else
                         "oral" if re.search(r"\boral\b", part, re.I) else
                         "spotlight" if re.search(r"spotlight|highlight", part, re.I) else "accept")
                return {"name": v["short"], "year": year, "level": level, "by": "author"}
    return None


def better(a, b):
    return a if not b or (a and LEVEL[a["level"]] > LEVEL[b["level"]]) else b


def parse_awards(page):
    """공식 수상 페이지의 표에서 (상 이름, 제목, 주소, id, 초록)을 읽는다. 10년 전 논문에 주는 상은 뺀다."""
    out = []
    for row in re.findall(r"<tr>(.*?)</tr>", page, re.S):
        a = re.search(r"<div>\s*([^<]+?)\s*</div>", row)
        t = re.search(r'<a href="(/virtual/\d+/\w+/(\d+))"[^>]*>(.*?)</a>', row, re.S)
        if a and t and not re.search(r"test[- ]of[- ]time|reviewer|chair", a.group(1), re.I):
            d = re.search(r"</summary>(.*?)</details>", row, re.S)
            out.append((sources.clean(a.group(1)), sources.clean(t.group(3)), t.group(1), t.group(2), sources.clean(d.group(1)) if d else ""))
    return out


def grade(text):
    t = text.lower()
    return "oral" if "oral" in t or "candidate" in t else "spotlight" if "spotlight" in t or "highlight" in t else ""


def official(cfg, v, year):
    site, name = v["site"], f"{v['id']}-{year}"
    base = f"{site}/static/virtual/data/{name}"
    rows = json.loads(sources.get(f"{base}-orals-posters.json", tries=2, timeout=90))["results"]
    texts = json.loads(sources.get(f"{base}-abstracts.json", tries=2, timeout=90))
    try:
        prizes = parse_awards(sources.get(f"{site}/virtual/{year}/awards_detail", tries=2, timeout=60).decode("utf-8", "replace"))
    except OSError:
        prizes = []
    by = {}
    for r in rows:
        level = max((grade(str(r.get("decision"))), grade(str(r.get("eventtype")))), key=lambda g: LEVEL.get(g, 0))
        title = sources.clean(r["name"])
        o = by.setdefault(key(title), {"title": title, "honor": None})
        o["abstract"] = o.get("abstract") or sources.clean(texts.get(str(r["id"])))
        o["authors"] = o.get("authors") or [a["fullname"] for a in r.get("authors") or []]
        o["url"] = o.get("url") or sources.web_url(r.get("paper_url")) or sources.web_url(r.get("paper_pdf_url")) or site + r["virtualsite_url"]
        o["id"] = o.get("id") or f"{name}-{r['id']}"
        if level:
            o["honor"] = better({"level": level}, o["honor"])
    for prize, title, href, eid, text in prizes:
        o = by.setdefault(key(title), {"title": title, "url": site + href, "id": f"{name}-{eid}", "authors": [],
                                       "abstract": "", "honor": None})
        o["abstract"] = o["abstract"] or sources.clean(texts.get(eid)) or text
        level = grade(prize) or "award"
        o["honor"] = better({"level": level, **({"prize": prize} if level == "award" else {})}, o["honor"])
    return [{**o, "honor": {"name": v["short"], "year": year, "by": "official", **o["honor"]}} for o in by.values() if o["honor"]]


def written(cfg):
    """awards.toml에 적어 둔 수상작. 초록은 arXiv에서 제목으로 찾는다."""
    out = []
    for a in tomllib.loads((ROOT / "awards.toml").read_text("utf-8"))["award"]:
        time.sleep(3)
        p = {}
        try:
            found = sources.arxiv_title(a["title"])
            p = next((x for x in found if key(x["title"]) == key(a["title"])), {})
        except OSError:
            pass
        out.append({"id": p.get("id") or f"{a['venue'].lower()}-{a['year']}-{key(a['title'])[:40]}", "title": a["title"],
                    "url": f"https://arxiv.org/abs/{p['id']}" if p else a["source"], "abstract": p.get("abstract", ""),
                    "authors": p.get("authors") or a["authors"], "topic": a.get("topic"),
                    "honor": {"name": a["venue"], "year": a["year"], "level": "award", "prize": a["prize"], "by": "official"}})
    return out


def finish(cfg, rows, cap):
    """우리 분야 논문만 남기고, 학회 자료에 같은 논문이 있으면 인용 수와 arXiv 주소를 붙인다."""
    known = {key(p["title"]): p for f in VENUES.glob("*.json") for y in json.loads(f.read_text("utf-8"))["years"] for p in y["papers"]}
    out = []
    for r in rows:
        got = rank.classify(cfg["topics"], r["title"], r.get("abstract", "")) or ([(3, r["topic"])] if r.get("topic") else [])
        if not got:
            continue
        k = known.get(key(r["title"]), {})
        if re.fullmatch(r"\d{4}\.\d{4,5}", k.get("id", "")):
            r |= {"id": k["id"], "url": k["url"]}
        r |= {"topics": [t for _, t in got], "fit": got[0][0], "cites": k.get("cites"), "abstract": sources.clean(r.get("abstract"), 900)}
        if len(r["authors"]) > 60:
            r["more"], r["authors"] = len(r["authors"]) - 50, r["authors"][:50]
        out.append(r)
    out.sort(key=lambda r: (-LEVEL[r["honor"]["level"]], -(r["cites"] or 0), -r["fit"], r["id"]))
    return [{k: v for k, v in r.items() if k not in ("fit", "topic") and v not in (None, "", [])} for r in out[:cap]]


def load():
    return json.loads(OUT.read_text("utf-8")) if OUT.exists() else {}


def update(cfg):
    old = load()
    now, year = datetime.now(timezone.utc), date.today().year

    def stale(k):
        return k not in old or now - datetime.fromisoformat(old[k]["updated"]) > FRESH

    def one(v):
        for y in (year, year - 1):    # 올해 등급이 아직 없으면 지난해 것을 쓴다
            try:
                rows = official(cfg, v, y)
            except (OSError, ValueError, KeyError) as e:
                print(f"  ! {v['short']} {y} 공식 자료: {type(e).__name__}: {str(e)[:100]}", file=sys.stderr)
                continue
            if rows:
                return v["id"], {"updated": now.isoformat(timespec="seconds"), "papers": finish(cfg, rows, PER_VENUE)}
        return v["id"], None

    with ThreadPoolExecutor(3) as ex:
        for k, got in ex.map(one, [v for v in cfg["venues"] if v.get("site") and stale(v["id"])]):
            if got:
                old[k] = got
                print(f"  {k}: 인정받은 논문 {len(got['papers'])}편")
    if stale("written") or (ROOT / "awards.toml").stat().st_mtime > datetime.fromisoformat(old["written"]["updated"]).timestamp():
        old["written"] = {"updated": now.isoformat(timespec="seconds"), "papers": finish(cfg, written(cfg), 200)}
        print(f"  직접 적은 수상작: {len(old['written']['papers'])}편")
    OUT.write_text(json.dumps(old, ensure_ascii=False, indent=1), "utf-8")
    return old


def papers(data):
    """같은 논문은 더 높은 등급으로 하나만."""
    by = {}
    for group in data.values():
        for p in group["papers"]:
            k = key(p["title"])
            if k not in by or LEVEL[p["honor"]["level"]] > LEVEL[by[k]["honor"]["level"]]:
                by[k] = p
    return by


if __name__ == "__main__":
    update(tomllib.loads((ROOT / "config.toml").read_text("utf-8")))
