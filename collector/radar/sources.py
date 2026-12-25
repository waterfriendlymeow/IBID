"""외부 소스에서 논문과 소식을 가져온다. 표준 라이브러리만 사용."""
import gzip
import html
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

UA = "Mozilla/5.0 (compatible; paper-radar/0.1)"
A = "{http://www.w3.org/2005/Atom}"


def tls():
    """python.org판 macOS Python처럼 루트 인증서가 비어 있으면 시스템 인증서를 쓴다. 검증은 끄지 않는다."""
    ctx = ssl.create_default_context()
    if not ctx.cert_store_stats()["x509_ca"] and Path("/etc/ssl/cert.pem").exists():
        ctx.load_verify_locations("/etc/ssl/cert.pem")
    return ctx


TLS = tls()


def get(url, tries=3, timeout=25):
    for n in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=timeout, context=TLS) as r:
                body = r.read()
            return gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body
        except Exception as e:
            code = getattr(e, "code", None)
            if n == tries - 1 or (code and code < 500 and code != 429):
                raise
            time.sleep(4 * (n + 1))


def clean(s, limit=None):
    s = re.sub(r"<(script|style).*?</\1>", " ", s or "", flags=re.S | re.I)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    s = re.sub(r"\s+", " ", s).strip()
    return s if not limit or len(s) <= limit else s[:limit].rsplit(" ", 1)[0] + "…"


def web_url(u):
    u = (u or "").strip()
    return u if re.match(r"https?://", u) else ""


def when(s):
    """RSS/Atom 날짜를 UTC ISO로. 시간대가 없는 한국 매체 날짜는 KST로 본다."""
    s = (s or "").strip()
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except (ValueError, TypeError):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except ValueError:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone(timedelta(hours=9)))
    return d.astimezone(timezone.utc).isoformat(timespec="seconds")


def arxiv_id(text):
    m = re.search(r"(?:arxiv\.org/(?:abs|pdf|html)/|huggingface\.co/papers/)(\d{4}\.\d{4,5})", text or "")
    return m.group(1) if m else None


def parse_arxiv(raw):
    out = []
    for e in ET.fromstring(raw).iter(A + "entry"):
        pid = arxiv_id(e.findtext(A + "id"))
        if pid:
            out.append({
                "id": pid, "title": clean(e.findtext(A + "title")),
                "abstract": clean(e.findtext(A + "summary")),
                "authors": [clean(a.findtext(A + "name")) for a in e.iter(A + "author")],
                "published": when(e.findtext(A + "published")),
                "cats": [c.get("term") for c in e.iter(A + "category")],
                "comment": clean(e.findtext("{http://arxiv.org/schemas/atom}comment")),
                "updated": when(e.findtext(A + "updated")),
            })
    return out


def arxiv(topics, count=200):
    """arXiv는 3초 간격 순차 요청을 요구한다."""
    papers, errors = [], []
    for n, t in enumerate(topics):
        if n:
            time.sleep(3)
        q = urllib.parse.urlencode({"search_query": t["arxiv"], "sortBy": "submittedDate",
                                    "sortOrder": "descending", "max_results": count})
        try:
            papers += parse_arxiv(get("https://export.arxiv.org/api/query?" + q, timeout=50))
        except Exception as e:
            errors.append(f"{t['id']}: {e}")
    if errors and not papers:
        raise RuntimeError("; ".join(errors))
    return papers


def arxiv_range(topic, start, end, count=100):
    q = f"({topic['arxiv']}) AND submittedDate:[{start:%Y%m%d}0000 TO {end:%Y%m%d}2359]"
    return parse_arxiv(get("https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
        {"search_query": q, "sortBy": "submittedDate", "sortOrder": "descending", "max_results": count}), timeout=50))


def arxiv_ids(ids):
    out, ids = [], list(ids)
    for n in range(0, len(ids), 100):
        if n:
            time.sleep(3)
        part = ids[n:n + 100]
        out += parse_arxiv(get("https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
            {"id_list": ",".join(part), "max_results": len(part)}), timeout=50))
    return out


def arxiv_title(title):
    q = 'ti:"' + re.sub(r"[^\w\s-]", " ", title) + '"'
    return parse_arxiv(get("https://export.arxiv.org/api/query?" + urllib.parse.urlencode({"search_query": q, "max_results": 3}), timeout=40, tries=2))


def arxiv_accepted(venues, years, since, count=300):
    """채택 표시가 붙은 논문을 최근에 고친 순서로. 채택 소식은 흔히 예전 논문의 코멘트를 고쳐 알린다."""
    q = " OR ".join(f'co:"{v["short"]} {y}"' for v in venues for y in years)
    rows = parse_arxiv(get("https://export.arxiv.org/api/query?" + urllib.parse.urlencode(
        {"search_query": q, "sortBy": "lastUpdatedDate", "sortOrder": "descending", "max_results": count}), timeout=60))
    return [r for r in rows if r["updated"] and datetime.fromisoformat(r["updated"]) >= since]


def hf_day(day):
    try:
        rows = json.loads(get(f"https://huggingface.co/api/daily_papers?date={day}&limit=100"))
    except urllib.error.HTTPError as e:
        if e.code in (400, 404):  # 아직 열리지 않은 날짜
            return []
        raise
    out = []
    for r in rows:
        p = r["paper"]
        out.append({
            "id": p["id"], "title": clean(p["title"]), "abstract": clean(p.get("summary")),
            "authors": [a.get("name", "") for a in p.get("authors", [])],
            "published": when(p.get("publishedAt")), "featured": str(day),
            "up": p.get("upvotes") or 0, "stars": p.get("githubStars") or 0,
            "code": web_url(p.get("githubRepo")), "tldr": clean(p.get("ai_summary")),
            "keywords": p.get("ai_keywords") or [], "cats": [],
        })
    return out


def hf(days):
    with ThreadPoolExecutor(5) as ex:
        return [p for rows in ex.map(hf_day, days) for p in rows]


def hn(start, end, min_points, query=None):
    p = {"tags": "story", "hitsPerPage": 300,
         "numericFilters": f"created_at_i>{int(start.timestamp())},created_at_i<{int(end.timestamp())},points>{min_points}"}
    if query:
        p |= {"query": query, "restrictSearchableAttributes": "url"}
    rows = json.loads(get("https://hn.algolia.com/api/v1/search_by_date?" + urllib.parse.urlencode(p)))["hits"]
    return [{"title": clean(h.get("title")), "url": web_url(h.get("url")), "points": h.get("points") or 0,
             "comments": h.get("num_comments") or 0, "published": when(h["created_at"]),
             "hn": f"https://news.ycombinator.com/item?id={h['objectID']}"} for h in rows]


def parse_feed(raw, name):
    out = []
    root = ET.fromstring(raw.lstrip())
    for e in list(root.iter("item")) + list(root.iter(A + "entry")):
        link = e.findtext("link")
        if not link:
            a = e.find(A + "link[@rel='alternate']")
            a = a if a is not None else e.find(A + "link")
            link = a.get("href") if a is not None else ""
        title = clean(e.findtext("title") or e.findtext(A + "title"))
        body = e.findtext("description") or e.findtext(A + "summary") or e.findtext(A + "content")
        date = (e.findtext("pubDate") or e.findtext(A + "published") or e.findtext(A + "updated")
                or e.findtext("{http://purl.org/dc/elements/1.1/}date"))
        if title and web_url(link):
            out.append({"title": title, "url": web_url(link), "source": name,
                        "excerpt": clean(body, 400), "published": when(date)})
    return out


def feed(f):
    return parse_feed(get(f["url"]), f["name"])
