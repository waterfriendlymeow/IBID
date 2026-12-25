"""로그인 없이 공개로 읽을 수 있는 SNS에서 논문 링크가 붙은 글을 모은다.

{논문 id: {곳: {"n": 반응 수, "url": 가장 반응이 큰 글}}}. X, Threads, Instagram, Facebook은
유료이거나 앱 심사가 필요하고 Reddit은 자동 접속을 막아서 넣지 않았다."""
import json
import re
import urllib.parse
from datetime import datetime

from . import sources

IDS = re.compile(r"arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{4,5})")


def tally(rows):
    """rows: (글 전체 텍스트, 반응 수, 글 주소)"""
    out = {}
    for text, n, url in rows:
        for pid in set(IDS.findall(text)):
            o = out.setdefault(pid, {"n": 0, "url": url, "top": -1})
            o["n"] += n
            if n > o["top"]:
                o["top"], o["url"] = n, url
    return {k: {"n": o["n"], "url": o["url"]} for k, o in out.items() if o["n"] > 0}


def bluesky(start):
    """로그인 없이는 반응 순 상위 100개 글까지만 열려 있다."""
    q = {"q": "arxiv.org", "domain": "arxiv.org", "sort": "top", "limit": 100, "since": start.strftime("%Y-%m-%dT%H:%M:%SZ")}
    d = json.loads(sources.get("https://api.bsky.app/xrpc/app.bsky.feed.searchPosts?" + urllib.parse.urlencode(q)))
    return tally((json.dumps([p["record"], p.get("embed")]), sum(p.get(k, 0) for k in ("likeCount", "repostCount", "quoteCount", "replyCount")),
                  f"https://bsky.app/profile/{p['author']['handle']}/post/{p['uri'].rsplit('/', 1)[-1]}") for p in d["posts"])


def mastodon(start, hosts=("sigmoid.social", "mastodon.social"), tags=("arxiv", "machinelearning", "llm")):
    seen, errors = {}, []
    for h in hosts:
        for t in tags:
            try:
                for p in json.loads(sources.get(f"https://{h}/api/v1/timelines/tag/{t}?limit=40", tries=2)):
                    if datetime.fromisoformat(p["created_at"].replace("Z", "+00:00")) >= start:
                        n = p["favourites_count"] + p["reblogs_count"] + p["replies_count"]
                        text = p["content"] + json.dumps(p.get("card") or {})
                        if p["uri"] not in seen or n > seen[p["uri"]][1]:    # 같은 글이 서버마다 보인다
                            seen[p["uri"]] = (text, n, sources.web_url(p.get("url") or p["uri"]))
            except OSError as e:
                errors.append(str(e))
    if errors and not seen:
        raise RuntimeError(errors[0])
    return tally(seen.values())


def lobsters(start):
    rows = json.loads(sources.get("https://lobste.rs/domains/arxiv.org.json"))
    return tally((r["url"], r["score"] + r["comment_count"], r["comments_url"]) for r in rows
                 if datetime.fromisoformat(r["created_at"]) >= start)
