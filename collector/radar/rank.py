"""분야 분류와 추천 점수."""
import math
import re
from collections import Counter
from datetime import datetime


def classify(topics, title, body, cats=()):
    """[(점수, 분야 id)]를 높은 순으로. 3점 미만이면 해당 없음."""
    out = []
    for t in topics:
        s = 0
        for rx in t["strong"]:
            s += 4 if re.search(rx, title, re.I) else 2 if re.search(rx, body, re.I) else 0
        weak = sum(1 for rx in t["weak"] if re.search(rx, title + " " + body, re.I))
        s += min(weak, 3)
        if t["category"] in cats:
            s += 3 if cats[0] == t["category"] and t["id"] != "npu" else 1
        if s >= 3:
            out.append((s, t["id"]))
    return sorted(out, key=lambda x: -x[0])


def age_days(item, now):
    d = item.get("featured") or item.get("published")
    if not d:
        return 7
    d = datetime.fromisoformat(d)
    if d.tzinfo is None:
        d = d.replace(tzinfo=now.tzinfo)
    return max((now - d).total_seconds() / 86400, 0)


def norm(x, full):
    return min(math.log1p(x) / math.log1p(full), 1)


HONOR = {"award": 1, "oral": 0.9, "spotlight": 0.8, "accept": 0.65}


def buzz(p):
    """커뮤니티 반응 0~1. 곳마다 규모가 달라 만점 기준을 따로 둔다."""
    talk, sns = p.get("hn") or {}, p.get("sns") or {}
    return (0.40 * norm(p.get("up", 0), 150)
            + 0.25 * norm(talk.get("points", 0) + talk.get("comments", 0), 400)
            + 0.25 * norm(sns.get("Bluesky", {}).get("n", 0), 300)
            + 0.10 * norm(sum(sns.get(k, {}).get("n", 0) for k in ("Mastodon", "Lobsters")), 60))


def loudest(papers, n):
    """곳마다 가장 반응이 큰 논문을 번갈아 뽑아, 이용자가 많은 한 곳이 목록을 채우지 않게 한다."""
    def sns(p, *names):
        return sum((p.get("sns") or {}).get(k, {}).get("n", 0) for k in names)
    counts = [(lambda p: p.get("up", 0), 10), (lambda p: (p.get("hn") or {}).get("points", 0) + (p.get("hn") or {}).get("comments", 0), 10),
              (lambda p: sns(p, "Bluesky"), 10), (lambda p: sns(p, "Mastodon", "Lobsters"), 5)]
    lanes = [sorted((p for p in papers if f(p) >= least), key=lambda p: (-f(p), p["id"])) for f, least in counts]
    out = {}
    for i in range(max(map(len, lanes), default=0)):
        for lane in lanes:
            if i < len(lane) and len(out) < n:
                out.setdefault(lane[i]["id"], lane[i])
    return list(out.values())


def paper_score(p, now):
    """유명 학회의 인정이 절반을 넘게 차지한다. 커뮤니티 반응은 비슷한 논문 사이의 순서를 가른다."""
    return round(100 * (
        0.55 * HONOR.get((p.get("honor") or {}).get("level"), 0)
        + 0.18 * min(p["fit"] / 14, 1)
        + 0.15 * buzz(p)
        + 0.12 * math.exp(-age_days(p, now) / 3)), 1)


def pick(papers, topics, n, seen=()):
    """분야마다 하나를 먼저 뽑고 나머지는 점수순. 한 분야가 추천을 독차지하지 않게 제한."""
    pool = sorted((p for p in papers if p["id"] not in seen), key=lambda p: -p["score"])
    out = []
    for t in topics:
        first = next((p for p in pool if p["topics"][0] == t["id"]), None)
        if first:
            out.append(first)
    cap = math.ceil(n / max(len(topics), 1))
    count = Counter(p["topics"][0] for p in out)
    for p in pool:
        if len(out) >= n:
            break
        if p not in out and count[p["topics"][0]] < cap:
            out.append(p)
            count[p["topics"][0]] += 1
    return sorted(out, key=lambda p: -p["score"])[:n]


def words(title):
    return set(re.findall(r"[a-z0-9]{3,}|[가-힣]{2,}", title.lower()))


def merge_news(items):
    """제목이 많이 겹치는 기사는 하나로 묶고 다른 매체는 also에 남긴다."""
    out = []
    for it in sorted(items, key=lambda x: x.get("published") or "", reverse=True):
        w = words(it["title"])
        for o in out:
            ow = words(o["title"])
            if it["url"] == o["url"] or (w and ow and len(w & ow) / len(w | ow) >= 0.5):
                if it["source"] != o["source"]:
                    o["also"].append({"source": it["source"], "url": it["url"]})
                if it.get("hn"):
                    o["hn"] = it["hn"]
                break
        else:
            out.append({**it, "also": []})
    return out


def news_score(n, now):
    talk = n.get("hn") or {}
    return round(100 * (0.40 * math.exp(-age_days(n, now) / 2)
                        + 0.30 * norm(talk.get("points", 0) + talk.get("comments", 0), 800)
                        + 0.20 * min(n["fit"] / 10, 1) + 0.10 * min(len(n["also"]), 2) / 2), 1)


GENERIC = {"large language models", "language models", "llms", "large language model", "benchmark",
           "reinforcement learning", "fine-tuning", "generalization", "inference", "training"}


def keyword_trend(now_papers, before_papers, n=12):
    """지난 기간 대비 늘어난 키워드. 비율은 각 기간의 논문 수로 맞춘다."""
    def count(ps):
        return Counter(k for p in ps for k in {k.lower().strip() for k in p.get("keywords", [])} - GENERIC)
    a, b = count(now_papers), count(before_papers)
    scale = len(now_papers) / max(len(before_papers), 1)
    rows = [{"word": k, "now": v, "before": b[k], "gain": v - b[k] * scale} for k, v in a.items() if v >= 3]
    rows.sort(key=lambda r: (-r["gain"], -r["now"], r["word"]))
    return [{k: r[k] for k in ("word", "now", "before")} for r in rows[:n] if r["gain"] > 0]
