"use strict";
const $ = s => document.querySelector(s);
const main = $("#main"), sheet = $("#sheet");
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const link = u => /^https?:\/\//.test(u || "") ? esc(u) : "#";
const num = n => Number(n || 0).toLocaleString("en-US");

const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem("radar." + k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem("radar." + k, JSON.stringify(v)); } catch { } },
};
const root = document.documentElement;
/* 화면 문구는 L(한국어, 영어)로 적는다. 논문 제목과 기술명, 학회 이름은 어느 쪽에서든 영문 그대로 둔다. */
const paper = root.dataset.look === "paper";    // 디자인 비교용: 논문 한 편처럼 생긴 안
let lang = root.lang === "en" ? "en" : "ko";
const L = (ko, en) => lang === "en" ? en : ko;
const locale = () => L("ko-KR", "en-GB");
function theme(t) {
  root.dataset.theme = t;
  $("#mode").textContent = t === "dark" ? L("라이트 모드", "Light mode") : L("다크 모드", "Dark mode");
  $("meta[name=theme-color]").content = t === "dark" ? "#101214" : "#ffffff";
}
function shell() {    // index.html에 있는 고정 문구
  root.lang = lang;
  document.querySelectorAll("[data-en]").forEach(n => { n.dataset.ko ??= n.textContent; n.textContent = n.dataset[lang]; });
  $("#lang").textContent = L("English", "한국어"); $("#lang").lang = L("en", "ko");
  theme(root.dataset.theme);
}
shell();
$("#mode").addEventListener("click", () => { const t = root.dataset.theme === "dark" ? "light" : "dark"; theme(t); store.set("theme", t); });
$("#lang").addEventListener("click", () => { lang = L("en", "ko"); store.set("lang", lang); shell(); if (index) { labels(); freshNote(); draw(); } });
const PAGE = 12;
let index, day, shown = {};    // shown: 지금 화면에 있는 항목
let topic = "", conf = "", sort = "", query = "", pageNo = 1;
let saved = store.get("saved", {}), read = store.get("read", {});

/* 새 글: 지난번 방문 때 있던 id를 기억해 두고, 자료가 바뀌면 없던 것만 표시한다. 첫 방문에는 표시하지 않는다. */
let fresh = new Set();
function visit(d) {
  const ids = [...(d.ids || []), ...Object.keys(d.papers), ...d.news.map(n => n.id)];
  let v = store.get("visit", null);
  if (!v) v = { gen: d.generated, ids: [...new Set(ids)], added: [] };
  else if (v.gen !== d.generated) {
    const old = new Set(v.ids), added = [...new Set(ids)].filter(i => !old.has(i));
    v = { gen: d.generated, ids: [...v.ids, ...added].slice(-6000), added };
  }
  store.set("visit", v);
  fresh = new Set(v.added);
}
const isNew = x => fresh.has(x.id) && !read[x.id];

/* 관심 키워드: "KV cache"는 KV-cache와 KVCache도 찾고, "VLA"는 VLAs는 찾되 다른 단어 속 글자는 건너뛴다. */
let keys = store.get("keywords", []);
function keyRule(k) {
  const body = k.trim().split(/[\s-]+/).map(w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("[\\s-]*");
  const end = /[\p{L}\p{N}]$/u.test(k) && !/[가-힣]$/.test(k) ? "(?:s|es)?(?![\\p{L}\\p{N}])" : "";
  return new RegExp((/^[\p{L}\p{N}]/u.test(k) ? "(?<![\\p{L}\\p{N}])" : "") + body + end, "iu");
}
async function mine() {
  const d = await json(`daily/${index.days[0]}.json`), all = await json("pool.json").catch(() => null);
  const list = all?.date === index.days[0] ? all.papers.map(p => ({ ...p, ...d.papers[p.id] })) : Object.values(d.papers);
  const rules = keys.map(k => [k, keyRule(k)]), out = [];
  for (const p of list) {
    const text = [p.title, p.abstract, p.tldr].join("\n"), hit = rules.filter(([, r]) => r.test(text)).map(([k]) => k);
    if (hit.length) out.push({ ...p, hit, rank: rules.filter(([, r]) => r.test(p.title)).length * 2 + (isNew(p) ? 1 : 0) });
  }
  return { total: list.length, out: out.sort((a, b) => b.rank - a.rank || (b.published || "").localeCompare(a.published || "")) };
}
const HINTS = ["KV cache", "quantization", "VLA", "world model", "coding agent"];
const keyBox = () => `<form class="keys" id="keys"><input id="key" type="text" maxlength="40" autocomplete="off" placeholder="${L("키워드 추가", "Add a keyword")}" aria-label="${L("관심 키워드 추가", "Add a keyword")}"><button class="btn">${L("추가", "Add")}</button></form>
  <div class="chips">${keys.length ? keys.map(k => `<button data-unkey="${esc(k)}" aria-label="${esc(k)} ${L("삭제", "remove")}">${esc(k)}<span aria-hidden="true">×</span></button>`).join("")
    : `<span>${L("예를 들면", "Try")}</span>${HINTS.map(k => `<button data-key="${esc(k)}" aria-label="${esc(k)} ${L("추가", "add")}">${esc(k)}</button>`).join("")}`}</div>`;
const noKey = n => `<p class="empty">${L(`최근 논문 ${num(n)}편 중에는 맞는 게 없어요. 논문은 영어로 찾으니 영어 단어로 등록해 보세요.`, `No match in ${num(n)} recent papers.`)}</p>`;
async function addKey(raw) {
  const k = raw.trim().replace(/\s+/g, " ").slice(0, 40);
  if (!k) return;
  if (!keys.some(x => x.toLowerCase() === k.toLowerCase())) { keys = [...keys, k].slice(-20); store.set("keywords", keys); freshNote(); }
  await draw(); $("#key")?.focus({ preventScroll: true });
}

const files = {};
async function json(path) {
  if (files[path]) return files[path];
  const r = await fetch("data/" + path, { cache: "no-cache" });
  if (!r.ok) throw new Error(`${path} (${r.status})`);
  return files[path] = await r.json();
}

const EN = { npu: "NPU", llm: "LLM & Agents", vision: "Vision & Multimodal", robot: "Robotics & Physical AI" };
const SHORT = { npu: ["NPU", "NPU"], llm: ["LLM", "LLM"], vision: ["비전", "Vision"], robot: ["로보틱스", "Robotics"] };
const shortName = id => SHORT[id] ? L(...SHORT[id]) : topicName(id);
const topicName = id => L(index.topics.find(t => t.id === id)?.name, EN[id]) || L("기타", "Other");
const day0 = d => new Date(d + "T00:00");
const paperDate = d => day0(d).toLocaleDateString(locale(), { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const date = (d, o) => day0(d).toLocaleDateString(locale(), { month: "long", day: "numeric", ...o });
function ago(iso) {
  if (!iso) return "";
  const d = new Date(iso), h = (Date.now() - d) / 36e5;
  if (h < 1) return L("방금", "just now");
  if (h < 24) return L(`${Math.floor(h)}시간 전`, `${Math.floor(h)}h ago`);
  if (h < 24 * 7) return L(`${Math.floor(h / 24)}일 전`, `${Math.floor(h / 24)}d ago`);
  return d.toLocaleDateString(locale(), { ...(d.getFullYear() !== new Date().getFullYear() && { year: "numeric" }), month: "long", day: "numeric" });
}
const get = (d, ids) => (ids || []).map(i => d.papers[i]).filter(Boolean);

/* skip에 적은 조건은 빼고 본다. 버튼과 목록 옆의 편수를 셀 때 쓴다. */
function match(x, skip) {
  if (skip !== "topic" && topic && !(x.topics || []).includes(topic)) return false;
  if (skip !== "conf" && conf && x.honor?.name !== conf) return false;
  if (!query) return true;
  const text = [x.title, x.abstract, x.tldr, x.excerpt, x.source, badge(x), ...(x.authors || [])].join(" ").toLowerCase();
  return query.toLowerCase().split(/\s+/).every(w => text.includes(w));
}

/* 학회의 인정: 공식 발표(official)거나 저자가 arXiv에 적은 채택 표시(author)다. */
const RANK = { accept: 1, spotlight: 2, oral: 3, award: 4 };
const badge = x => x.honor ? `${x.honor.name} ${x.honor.year} ${x.honor.prize || { accept: L("채택", "accepted"), spotlight: "Spotlight", oral: "Oral", award: "Best Paper" }[x.honor.level]}` : "";
/* 커뮤니티 반응: 어디에서 센 숫자인지 늘 함께 적는다. */
const places = x => [
  x.up && { name: "Hugging Face", n: x.up, text: L("추천", "upvotes"), url: "https://huggingface.co/papers/" + x.id },
  x.hn && { name: "Hacker News", n: x.hn.comments, text: L("댓글", "comments"), url: x.hn.url },
  ...Object.entries(x.sns || {}).map(([name, v]) => ({ name, n: v.n, text: L("반응", "reactions"), url: v.url })),
].filter(Boolean).sort((a, b) => b.n - a.n);
const said = p => L(`${p.name} ${p.text} ${num(p.n)}`, `${num(p.n)} ${p.text} on ${p.name}`);
const loud = (x, n) => places(x).slice(0, n).map(said).join(", ");
const why = x => badge(x) || (places(x)[0]?.n >= 10 ? loud(x, 1) : L(`새 ${topicName(x.topics?.[0])} 논문`, `New in ${topicName(x.topics?.[0])}`));

/* 제목 하나가 기사 하나. 위에는 뽑힌 이유(또는 분야·매체)와 곁들이는 값 하나만 둔다. */
const kind = x => x.source ? L(x.source, SOURCE_EN[x.source] || x.source) : topicName(x.topics?.[0]);
const side = {
  ago: x => [kind(x), ago(x.published)],
  why: x => [why(x), ""],
  honor: x => [badge(x), kind(x)],
  prize: x => [badge(x), ""],
  buzz: x => [loud(x, 2), kind(x)],
  loud: x => [loud(x, 1), ""],
  cites: x => [kind(x), L(`인용 ${num(x.cites)}`, `${num(x.cites)} citations`)],
  date: x => [badge(x) || kind(x), ago(x.published)],
  react: x => [badge(x) || kind(x), loud(x, 2)],
  hit: x => [kind(x), x.hit.slice(0, 2).join(", ")],
};
const summary = x => x.tldr || x.abstract || x.excerpt;
const keep = x => `<button class="keep" data-save="${esc(x.id)}" aria-pressed="${!!saved[x.id]}" aria-label="${esc(x.title)} ${L("저장", "save")}" title="${L("저장", "Save")}"><svg viewBox="0 0 16 20" aria-hidden="true"><path d="M2 1.5h12v16.5l-6-4.6-6 4.6z"/></svg></button>`;
const isArxiv = x => /^\d{4}\.\d{4,5}$/.test(x.id);
const canPeek = x => !x.source && (x.abstract || x.tldr);
const peekButton = x => canPeek(x) ? `<button class="keep look" data-peek="${esc(x.id)}" aria-label="${esc(x.title)} ${L("미리보기", "preview")}" title="${L("미리보기", "Preview")}"><svg viewBox="0 0 16 20" aria-hidden="true"><path d="M2 1.5h8l4 4v13H2zM10 1.5v4h4M5 10h6M5 13.5h6"/></svg></button>` : "";
/* 논문 모양 안: 글 하나는 근거, 제목, 저자 순서로 적고 필요하면 초록 몇 줄을 붙인다. */
const people = (x, n) => (x.authors || []).slice(0, n).join(", ") + ((x.authors?.length || 0) > n || x.more ? L(" 외", " et al.") : "");
function entry(x, by, text) {
  shown[x.id] = x;
  const [a, b] = side[x.source ? "ago" : by](x), say = text && summary(x);
  return `<li class="story${read[x.id] ? " read" : ""}"><div class="tt"><button class="t" data-open="${esc(x.id)}">${isNew(x) ? `<span class="dot"><span class="sr">${L("새 글", "New")}</span></span>` : ""}${esc(x.title)}</button><div class="ic">${keep(x)}</div></div>
    ${x.authors?.length ? `<p class="au">${esc(people(x, 3))}</p>` : ""}<p class="at"><span>${esc(a)}</span>${b ? `<span>${esc(b)}</span>` : ""}</p>${say ? `<p class="ab"${x.source ? "" : ' lang="en"'}>${esc(say)}</p>` : ""}</li>`;
}
/* 초록은 문장 단위로 앞부분만 보여준다. */
function opening(text, max) {
  if (text.length <= max) return text;
  const cut = text.slice(0, max), end = Math.max(cut.lastIndexOf(". "), cut.lastIndexOf("? "));
  return end > max * .5 ? cut.slice(0, end + 1) : cut.slice(0, cut.lastIndexOf(" ")) + "…";
}
function front(x, d) {
  shown[x.id] = x;
  const text = x.abstract || x.tldr || "", id = esc(x.id);
  return `<section class="front story"><h2 class="label">${L("오늘의 대표 논문", "Paper of the day")}</h2><h1><button class="t" data-open="${id}">${esc(x.title)}</button></h1>
    <p class="au">${esc(people(x, 6))}</p><p class="at"><span>${esc(why(x))}</span><span>${esc(kind(x))}</span></p>
    ${text ? `<div class="abs"><h2>Abstract</h2><p lang="en">${esc(opening(text, 620))}</p></div>` : ""}
    <div class="go"><button data-open="${id}">${L("자세히 읽기", "Read more")}</button>${isArxiv(x) ? `<a href="https://arxiv.org/pdf/${id}" target="_blank" rel="noopener">PDF</a>` : ""}<button data-save="${id}" aria-pressed="${!!saved[x.id]}">${saved[x.id] ? L("저장됨", "Saved") : L("저장", "Save")}</button></div>
    <p class="how">${L(`오늘 모은 논문 ${num(d.scanned)}편 가운데 점수가 가장 높아요. 학회의 인정을 가장 크게 보고, 분야와 커뮤니티 반응, 최신성을 더해 매일 새로 골라요.`, `Today’s top score among ${num(d.scanned)} papers. Conference recognition counts most, then topic, community response and recency. A new one is chosen every day.`)}</p></section>`;
}
function story(x, by, text) {
  if (paper) return entry(x, by, text);
  shown[x.id] = x;
  const first = text === "lead", say = text && summary(x), [a, b] = side[x.source ? "ago" : by](x);
  return `<li class="story${first ? " lead" : ""}${read[x.id] ? " read" : ""}"><div class="k"><span>${esc(a)}</span><span>${esc(b)}</span></div>
    <div class="tt"><button class="t" data-open="${esc(x.id)}">${isNew(x) ? `<span class="dot"><span class="sr">${L("새 글", "New")}</span></span>` : ""}${esc(x.title)}</button><div class="ic">${keep(x)}${peekButton(x)}</div></div>${say ? `<p class="clamp">${esc(say)}</p>` : ""}</li>`;
}
const items = (list, by) => `<ol class="rows">${list.map(x => story(x, by, true)).join("")}</ol>`;
const cols = (list, by, text) => `<ol class="cols">${list.map(x => story(x, by, text)).join("")}</ol>`;
/* 번호는 다섯 개까지, 지금 쪽이 가운데 오게 보여준다. */
function pager(last) {
  if (last < 2) return "";
  const from = Math.max(1, Math.min(pageNo - 2, last - 4)), nums = Array.from({ length: Math.min(5, last) }, (_, i) => from + i);
  const step = (n, sign, name) => `<button data-page="${n}" aria-label="${name}"${n < 1 || n > last ? " disabled" : ""}>${sign}</button>`;
  return `<nav class="pager" aria-label="${L("쪽 이동", "Pages")}">${step(pageNo - 1, "‹", L("이전 쪽", "Previous page"))}${nums.map(n => `<button data-page="${n}" aria-label="${L(n + "쪽", "Page " + n)}"${n === pageNo ? ' aria-current="page"' : ""}>${n}</button>`).join("")}${step(pageNo + 1, "›", L("다음 쪽", "Next page"))}<span>${L(`전체 ${num(last)}쪽`, `${num(last)} pages`)}</span></nav>`;
}
async function turnTo(n) {
  pageNo = n;
  await draw();
  const list = $("main .rows");
  if (list) scrollTo(0, scrollY + list.getBoundingClientRect().top - $("body > nav").offsetHeight - 24);
  main.focus({ preventScroll: true });
}
/* 정렬: 고르지 않으면 받은 순서 그대로 둔다. 고른 기준은 목록에도 값으로 보여준다. */
const total = x => places(x).reduce((n, p) => n + p.n, 0);
const SORTS = {
  new: { by: "date", fn: (a, b) => (Date.parse(b.published) || 0) - (Date.parse(a.published) || 0) },
  loud: { by: "react", fn: (a, b) => total(b) - total(a) },
};
function found(list, by) {
  let hit = list.filter(x => match(x));
  if (!hit.length) return `<p class="empty">${L("맞는 항목이 없어요. 분야나 검색어를 바꿔 보세요.", "Nothing matches. Try another field or search.")}</p>${topic || conf || query ? `<p class="empty"><button class="btn" data-reset>${L("조건 지우기", "Clear filters")}</button></p>` : ""}`;
  if (SORTS[sort]) { hit = [...hit].sort(SORTS[sort].fn); by = SORTS[sort].by; }
  const last = Math.ceil(hit.length / PAGE);
  pageNo = Math.min(pageNo, last);
  return items(hit.slice((pageNo - 1) * PAGE, pageNo * PAGE), by) + pager(last);
}
const pick = (id, label, list, on) => `<select id="${id}" aria-label="${label}">${list.map(([v, name]) => `<option value="${esc(v)}"${String(v) === String(on) ? " selected" : ""}>${esc(name)}</option>`).join("")}</select>`;
/* 한 줄에 분야, 학회·정렬, 검색. first는 기본 순서의 이름이고 없으면 정렬을 보이지 않는다. */
function finder(list, first) {
  const count = (skip, ok) => list.filter(x => match(x, skip) && ok(x)).length;
  const fields = [["", L("전체", "All"), L("모든 분야", "All fields")], ...index.topics.map(t => [t.id, shortName(t.id), topicName(t.id)])];
  const names = [...new Set(list.map(x => x.honor?.name))], confs = names.filter(Boolean).map(n => [n, count("conf", x => x.honor?.name === n)]).sort((a, b) => b[1] - a[1]);
  return `<div class="find"><div class="fields" role="group" aria-label="${L("분야", "Field")}">${fields.map(([id, name, full]) => {
    const n = count("topic", x => !id || (x.topics || []).includes(id));
    return `<button data-topic="${esc(id)}" aria-pressed="${id === topic}" aria-label="${esc(`${full} ${L(num(n) + "개", num(n))}`)}"${n ? "" : ' class="none"'}>${esc(name)} <small>${num(n)}</small></button>`;
  }).join("")}</div>${names.length > 1 || first ? `<div class="sift">${names.length > 1 ? pick("conf", L("학회", "Conference"), [["", L("모든 학회", "All conferences")], ...confs.map(([n, c]) => [n, `${n} (${num(c)})`])], conf) : ""}${first ? pick("sort", L("정렬", "Sort"), [["", first], ["new", L("최신순", "Newest")], ["loud", L("반응순", "Reactions")]], sort) : ""}</div>` : ""}<input id="q" type="search" placeholder="${L("검색", "Search")}" aria-label="${L("검색", "Search")}" value="${esc(query)}"></div>`;
}
const tabs = list => `<div class="tabs">${list.map(([href, name, on]) => `<a href="${href}"${on ? ' aria-current="true"' : ""}>${name}</a>`).join("")}</div>`;
const page = (head, body) => `<div class="narrow">${head}${body}</div>`;
const dayPick = () => index.days.length > 1 ? pick("day", L("날짜", "Date"), index.days.map(d => [d, date(d, { weekday: "long" })]), day) : "";

const SOURCE_EN = { "Hacker News 논문": "Hacker News papers", "학회 채택 표시": "Conference acceptances", "화제 논문 보충": "Extra papers", "디일렉": "The Elec", "AI타임스": "AI Times", "로봇신문": "Robot News" };
const GROUP_EN = { "NPU·컴퓨터 구조": "NPU & Architecture", "AI 전반": "General AI", "LLM·언어": "LLM & Language", "비전": "Vision", "로보틱스": "Robotics" };
function about(d) {
  const bad = d.sources.filter(s => !s.ok).length, at = new Date(d.generated).toLocaleString(locale(), { month: "long", day: "numeric", hour: "numeric", minute: "2-digit" });
  return `<details class="about"><summary>${esc(L(`${at} 업데이트${bad ? `, ${bad}곳은 받지 못했어요` : ""}`, `Updated ${at}${bad ? `, ${bad} sources unavailable` : ""}`))}</summary>
    <p>${L("ibid.는 각주에서 ‘바로 앞과 같은 출처’를 뜻하는 말이에요.", "The name comes from ibid., the footnote shorthand for “in the same place.”")}</p>
    <p>${d.sources.map(s => `${esc(L(s.name, SOURCE_EN[s.name] || s.name))} ${s.ok ? num(s.count) : L("실패", "failed")}`).join(", ")}</p>
    <p>${L("수상작과 발표 등급은 학회 공식 홈페이지, ‘채택’은 저자가 arXiv에 적은 표시, 학회 논문과 인용 수는 Semantic Scholar 자료예요. arXiv 메타데이터를 사용하지만 arXiv가 만든 서비스는 아니에요.",
      "Awards and presentation tiers come from official conference sites, “accepted” from authors’ own notes on arXiv, and conference papers and citations from Semantic Scholar. Thank you to arXiv for use of its open access interoperability.")}</p></details>`;
}

/* 수상작·Oral·Spotlight. 같은 논문은 높은 등급 하나만 남긴다. */
async function honored() {
  const by = {};
  for (const g of Object.values(await json("honors.json").catch(() => ({})))) for (const p of g.papers) {
    const k = p.title.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
    if (!by[k] || RANK[p.honor.level] > RANK[by[k].honor.level]) by[k] = p;
  }
  return Object.values(by).sort((a, b) => RANK[b.honor.level] - RANK[a.honor.level] || (b.cites || 0) - (a.cites || 0));
}
/* 첫 화면에는 수상작과 Oral을 날마다 다섯 편씩, 분야가 섞이게 돌아가며 보여준다. */
function rotate(list, n) {
  const lanes = index.topics.map(t => list.filter(x => x.topics[0] === t.id && RANK[x.honor.level] >= 3)), turn = Math.floor(Date.parse(day) / 864e5), out = [];
  for (let i = 0; out.length < n && i < n * 2; i++) for (const l of lanes) if (l.length && out.length < n) {
    const x = l[(turn * 2 + i) % l.length];
    if (!out.includes(x)) out.push(x);
  }
  return out;
}

const KINDS = { accepted: ["학회 채택", "Accepted"], awards: ["수상·Oral", "Awards & Orals"], buzz: ["커뮤니티", "Community"], new: ["최신", "New"] };
const paperTabs = on => tabs(Object.entries(KINDS).map(([k, n]) => ["#/papers/" + k, L(...n), k === on]));
const more = (href, name, text) => `<a href="${href}" aria-label="${name} ${L("모두 보기", "see all")}">${text || L("모두 보기", "See all")}</a>`;

const views = {
  /* 추천 1편을 크게, 그 아래 오늘의 추천·학회가 인정한 논문·커뮤니티 화제 세 갈래. */
  async today() {
    const d = await json(`daily/${day}.json`), [x, ...rest] = get(d, d.picks), now = day === index.days[0];
    const buzz = get(d, d.lists.buzz).filter(p => !d.picks.includes(p.id)).slice(0, 5), best = rotate(await honored(), 5);
    const my = now && keys.length ? await mine() : null;
    const heads = index.topics.map(t => d.news.find(n => n.topics[0] === t.id)).filter(Boolean).slice(0, 3);
    const part = (name, href, list, by, cut) => list.length ? `<section${cut ? ' class="cut"' : ""}><div class="h"><h2>${name}</h2>${href ? more(href, name) : ""}</div><ol>${list.map(p => story(p, by)).join("")}</ol></section>` : "";
    if (paper) {
      let n = 0;
      const sec = (name, note, href, list, by, text) => list.length ? `<section class="part"><div class="h"><h2><i>${++n}</i>${name}</h2>${more(href, name)}</div><p class="note">${note}</p><ol class="two">${list.map(p => entry(p, by, text)).join("")}</ol></section>` : "";
      return (x ? front(x, d) : "") + (now ? `<section class="kw"><h2>${L("관심 키워드", "Keywords")}</h2>${keyBox()}</section>` : "") +
        (my?.out.length ? sec(L("내 키워드 논문", "For your keywords"), L("최근 논문에서 관심 키워드가 들어간 것만 모았어요.", "Recent papers that mention your keywords."), "#/mine", my.out.slice(0, 4), "hit") : my ? noKey(my.total) : "") +
        sec(L("오늘의 추천", "Picked today"), L("대표 논문 다음으로 점수가 높은 논문이에요.", "The next highest scores after the paper of the day."), "#/papers/accepted", rest.slice(0, 4), "why", true) +
        sec(L("학회가 인정한 논문", "Awards & Orals"), L("학회가 공식 발표한 수상작과 Oral이에요. 날마다 바뀌어요.", "Award papers and orals announced by conferences. Changes daily."), "#/papers/awards", best.slice(0, 4), "prize") +
        sec(L("커뮤니티 화제", "Community buzz"), L("최근 7일 동안 온라인에서 반응이 컸어요.", "Most talked about online in the past 7 days."), "#/papers/buzz", buzz.slice(0, 4), "loud") +
        (heads.length ? `<section class="part refs"><div class="h"><h2>${L("업계 소식", "Industry")}</h2>${more("#/news", L("업계 소식", "Industry"))}</div><ol>${heads.map(p => entry(p, "ago")).join("")}</ol></section>` : "") +
        `<p class="foot">${L("ibid.는 각주에서 ‘앞과 같은 출처’를 뜻해요. 매일 아침 같은 곳으로 돌아와 새 논문을 읽는 자리예요.", "In a footnote, ibid. means “in the same place.” Come back to this one each morning for new papers.")}</p>` +
        (index.days.length > 1 ? `<div class="ctl">${dayPick()}</div>` : "") + about(d);
    }
    return (x ? `<ol class="top">${story(x, "why", "lead")}</ol>` : `<p class="empty">${L("오늘은 추천할 논문이 없어요.", "No picks today.")}</p>`) +
      (now ? `<section class="mine"><div class="h"><h2>${L("관심 키워드", "My keywords")}</h2>${my?.out.length > 6 ? more("#/mine", L("관심 키워드", "My keywords"), L(`${num(my.out.length)}편 모두 보기`, `See all ${num(my.out.length)}`)) : ""}</div>${keyBox()}
      ${my ? my.out.length ? cols(my.out.slice(0, 6), "hit") : noKey(my.total) : ""}</section>` : "") +
      `<div class="tri">${part(L("오늘의 추천", "Picked today"), "#/papers/accepted", rest, "why")}
      ${part(L("학회가 인정한 논문", "Awards & Orals"), "#/papers/awards", best, "prize", true)}
      ${part(L("커뮤니티 화제", "Community buzz"), "#/papers/buzz", buzz, "loud", true)}</div>
      ${heads.length ? `<section class="sec"><div class="h"><h2>${L("업계 소식", "Industry")}</h2>${more("#/news", L("업계 소식", "Industry"))}</div>${cols(heads, "ago")}</section>` : ""}
      ${index.days.length > 1 ? `<div class="ctl" style="margin-top:44px">${dayPick()}</div>` : ""}${about(d)}`;
  },
  async mine() {
    const { total, out } = await mine();
    return page(`<h1>${L("관심 키워드", "My keywords")}</h1><p>${L(`최근 논문 ${num(total)}편에서 찾았어요. 키워드는 이 브라우저에만 남아요.`, `Searched ${num(total)} recent papers. Keywords stay in this browser.`)}</p>${keyBox()}${out.length ? finder(out) : ""}`,
      !keys.length ? `<p class="empty">${L("키워드를 추가하면 맞는 논문이 여기에 모여요.", "Add a keyword and matching papers gather here.")}</p>` : out.length ? found(out, "hit") : noKey(total));
  },
  async week(name) {
    const title = L("지난주", "Last week");
    if (!index.weeks.length) return page(`<h1>${title}</h1>`, `<p class="empty">${L("아직 주간 요약이 없어요.", "No weekly summary yet.")}</p>`);
    if (!index.weeks.includes(name)) name = index.weeks[0];
    const w = await json(`weekly/${name}.json`), words = w.keywords.slice(0, 3).map(k => esc(k.word)).join(", ");
    return `<div class="wk"><h1>${title}</h1><p>${L(`${date(w.start)}부터 ${date(w.end)}까지`, `${date(w.start)} to ${date(w.end)}`)}</p>${words ? `<p>${L("많이 늘어난 주제", "Rising topics")}: ${words}</p>` : ""}
      ${index.weeks.length > 1 ? `<div class="ctl">${pick("week", L("주", "Week"), index.weeks.map(k => [k, L(k.replace("-W", "년 ") + "주차", k.replace("-W", ", week "))]), name)}</div>` : ""}</div>` +
      index.topics.map(t => { const l = get(w, w.by_topic[t.id]).slice(0, 3); return l.length ? `<section class="sec"><h2>${esc(topicName(t.id))}</h2>${cols(l, "why")}</section>` : ""; }).join("") +
      (w.news.length ? `<section class="sec"><h2>${L("업계 소식", "Industry")}</h2>${cols(w.news.slice(0, 6), "ago")}</section>` : "");
  },
  async papers(kind = "accepted", id, year) {
    if (kind === "venues") return views.venues(id, year);    // 예전 주소
    if (kind === "hot" || kind === "talk") kind = "buzz";
    if (!KINDS[kind]) kind = "accepted";
    const d = await json(`daily/${day}.json`);
    const note = { accepted: L("저자나 학회가 채택됐다고 밝힌 최근 논문", "Recent papers accepted to major conferences, per authors or organizers"),
      awards: L("학회가 공식 발표한 수상작, Oral, Spotlight", "Official award papers, orals and spotlights"),
      buzz: L("최근 7일 동안 온라인에서 반응이 컸던 논문", "Most talked about online in the past 7 days"),
      new: L("최근 4일 안에 arXiv에 올라온 논문", "Posted to arXiv in the past 4 days") }[kind];
    const list = kind === "awards" ? await honored() : get(d, d.lists[kind]);
    return page(`<h1 class="sr">${L("논문", "Papers")}</h1>${paperTabs(kind)}<p>${note}</p>${finder(list, { accepted: L("추천순", "Top"), buzz: L("기본순", "Default order"), new: L("기본순", "Default order") }[kind])}`,
      found(list, { accepted: "honor", awards: "honor", buzz: "buzz", new: "ago" }[kind]));
  },
  async venues(id, year) {
    const list = index.venues || [];
    if (!list.length) return page(`<h1>${L("학회", "Conferences")}</h1>`, `<p class="empty">${L("아직 모은 학회 논문이 없어요.", "No conference papers yet.")}</p>`);
    const v = list.find(v => v.id === id) || list.find(v => v.id === store.get("venue", "")) || list[0];
    store.set("venue", v.id);
    const d = await json(`venues/${v.id}.json`), e = d.years.find(y => y.year === +year) || d.years.find(y => y.known >= 50) || d.years[0];
    const groups = [...new Set(list.map(v => v.group))], rows = e.papers.map(p => ({ cites: 0, ...p, venue: { name: v.name, full: v.full, year: e.year } }));
    return page(`<h1>${esc(v.name)} ${e.year}</h1><p>${L(`확인된 ${num(e.known)}편 중 인용이 많은 순서예요.`, `Most cited of ${num(e.known)} known papers.`)}${e.from_arxiv ? L(` ${num(e.from_arxiv)}편은 저자가 arXiv에 적은 채택 표시로 찾았어요.`, ` ${num(e.from_arxiv)} were found through authors’ notes on arXiv.`) : ""}</p>
      <div class="ctl"><select id="venue" aria-label="${L("학회", "Conference")}">${groups.map(g => `<optgroup label="${esc(L(g, GROUP_EN[g] || g))}">${list.filter(x => x.group === g).map(x => `<option value="${esc(x.id)}"${x === v ? " selected" : ""}>${esc(x.name)}</option>`).join("")}</optgroup>`).join("")}</select>
      ${pick("year", L("연도", "Year"), d.years.map(y => [y.year, L(y.year + "년", y.year)]), e.year)}</div>${finder(rows)}`,
      found(rows, "cites"));
  },
  async news() {
    const d = await json(`daily/${day}.json`);
    return page(`<h1 class="sr">${L("업계 소식", "Industry")}</h1><p>${L("최근 3일 동안 나온 소식이에요.", "News from the past 3 days, in its original language.")}</p>${finder(d.news)}`, found(d.news, "ago"));
  },
  async saved() {
    const list = Object.values(saved).sort((a, b) => b.savedAt - a.savedAt);
    return page(`<h1 class="sr">${L("저장한 글", "Saved")}</h1><p>${L("이 브라우저에만 남아요.", "Kept only in this browser.")}</p>${list.length ? finder(list) : ""}`,
      list.length ? found(list, "ago") : `<p class="empty">${L("아직 저장한 게 없어요. 제목 옆 책갈피를 누르면 여기에 모여요.", "Nothing saved yet. Tap the bookmark next to a title to keep it here.")}</p>`);
  },
};

function bibtex(x) {
  if (!x.venue && x.honor) x = { ...x, venue: { name: x.honor.name, year: x.honor.year, full: index.venues.find(v => v.name === x.honor.name)?.full } };
  const arx = /^\d{4}\.\d{4,5}$/.test(x.id), year = x.venue?.year || (x.published ? x.published.slice(0, 4) : arx ? "20" + x.id.slice(0, 2) : "");
  const tex = s => String(s).replace(/(^|[^\\])([&%#])/g, "$1\\$2"), plain = s => s.normalize("NFKD").replace(/[^A-Za-z0-9]/g, "").toLowerCase();
  const word = x.title.split(/[\s:,-]+/).find(w => plain(w).length > 3) || x.title;
  const names = (x.authors || []).map(tex);
  const rows = [["title", `{${tex(x.title)}}`], ["author", [...names, ...(x.more ? ["others"] : [])].join(" and ")], ["year", year],
    ...(x.venue ? [["booktitle", tex(x.venue.full ? `${x.venue.full} (${x.venue.name})` : x.venue.name)]] : []),
    ...(arx ? [["eprint", x.id], ["archivePrefix", "arXiv"]] : []), ["url", x.url]].filter(([, v]) => v);
  return `@${x.venue ? "inproceedings" : "misc"}{${plain((x.authors?.[0] || "").split(" ").pop()) || "paper"}${year}${plain(word)},\n${rows.map(([k, v]) => `  ${k} = {${v}}`).join(",\n")}\n}`;
}
async function cite(id, b) {
  const text = bibtex(shown[id]);
  try { await navigator.clipboard.writeText(text); b.textContent = L("복사했어요", "Copied"); }
  catch { if (!$(".bib")) b.parentNode.insertAdjacentHTML("afterend", `<pre class="bib" tabindex="0">${esc(text)}</pre>`); b.textContent = L("아래에서 복사해 주세요", "Copy it below"); }
  setTimeout(() => { b.textContent = L("BibTeX 복사", "Copy BibTeX"); }, 2500);
}

function detail(x) {
  const short = x.tldr, full = x.abstract || "", from = places(x);
  const names = (x.authors || []).slice(0, 6).join(", ") + ((x.authors?.length || 0) > 6 || x.more ? L(" 외", " et al.") : "");
  const facts = [x.published && ago(x.published), x.stars && L(`GitHub 별 ${num(x.stars)}`, `${num(x.stars)} GitHub stars`), x.cites != null && L(`인용 ${num(x.cites)}`, `${num(x.cites)} citations`)].filter(Boolean).join(", ");
  const proof = x.honor && `${badge(x)} (${x.honor.by === "official" ? L("학회 공식 발표", "announced by the conference") : L("저자가 arXiv에 적은 표시", "as noted by the authors on arXiv")})`;
  const out = (href, text, go) => `<a class="btn${go ? " go" : ""}" href="${link(href)}" target="_blank" rel="noopener">${text}</a>`;
  return `<button class="back" data-close>${L("목록으로", "Back")}</button><article><p class="kind">${esc(kind(x))}</p><h2 id="art">${esc(x.title)}</h2>
    <p class="by">${[names, proof, facts].filter(Boolean).map(esc).join("<br>")}</p>
    <p class="big">${esc(short || x.excerpt || full || L("등록된 초록이 없어요. 원문에서 확인해 주세요.", "No abstract available. Please see the original."))}</p>
    <div class="act">${out(x.url, L("원문 보기", "Read original"), true)}
    ${/^\d{4}\.\d{4,5}$/.test(x.id) ? out("https://arxiv.org/pdf/" + x.id, "PDF") : ""}${x.code ? out(x.code, L("코드", "Code")) : ""}
    ${x.source ? "" : `<button class="btn" data-cite="${esc(x.id)}" aria-live="polite">${L("BibTeX 복사", "Copy BibTeX")}</button>`}
    <button class="btn" data-save="${esc(x.id)}" aria-pressed="${!!saved[x.id]}">${saved[x.id] ? L("저장됨", "Saved") : L("저장", "Save")}</button></div>
    ${from.length ? `<h3>${L("커뮤니티 반응", "Community")}</h3><div class="from">${from.map(p => `<a href="${link(p.url)}" target="_blank" rel="noopener">${esc(said(p))}</a>`).join("")}</div>` : ""}
    ${short && full ? `<h3>Abstract</h3><p lang="en">${esc(full)}</p>` : ""}</article>`;
}

/* 미리보기: 제목에 마우스를 올리면 잠시 뜨고, 버튼을 누르면 닫을 때까지 남는다.
   첫 장은 제목·저자·초록으로 조판한 것이고, 실제 PDF는 링크로 연다. */
const peek = $("#peek");
let leaveWait, peekId = "", pinned = false, peekFrom;
function hidePeek(back) {
  if (!peekId) return;
  peek.hidden = true; peek.innerHTML = ""; peekId = ""; pinned = false;
  if (back) peekFrom?.focus({ preventScroll: true });
}
function showPeek(id, from, pin) {
  const x = shown[id];
  if (!x || !canPeek(x)) return;
  pinned = pin; peekFrom = from;
  if (peekId !== id) {
    const pdf = isArxiv(x) && "https://arxiv.org/pdf/" + x.id, text = x.abstract || x.tldr || "";
    peekId = id;
    peek.innerHTML = `<div class="bar"><span>${L("미리보기", "Preview")}</span>${pdf ? `<a href="${pdf}" target="_blank" rel="noopener">${L("PDF 열기", "Open PDF")}</a>` : ""}<button data-unpeek>${L("닫기", "Close")}</button></div>
      <div class="pg"><div class="sheet1"><b>${esc(x.title)}</b><i>${esc((x.authors || []).slice(0, 6).join(", "))}</i>${text ? `<div><strong>Abstract</strong>${esc(text)}</div>` : ""}</div></div>`;
    peek.hidden = false;
    const at = from.closest(".story").getBoundingClientRect(), w = peek.offsetWidth, h = peek.offsetHeight, W = document.documentElement.clientWidth;
    const left = at.right + 14 + w <= W ? at.right + 14 : at.left - 14 - w >= 0 ? at.left - 14 - w : W - w - 16;
    peek.style.left = Math.max((W - w) / 2 < 16 ? (W - w) / 2 : 16, left) + "px";
    peek.style.top = Math.max(12, Math.min(at.top - 20, innerHeight - h - 12)) + "px";
  }
  if (pin) peek.querySelector("[data-unpeek]").focus({ preventScroll: true });
}
document.addEventListener("pointerover", e => {
  if (e.pointerType !== "mouse" || pinned || paper) return;
  const on = e.target.closest?.(".t,[data-peek]"), id = on?.dataset.open || on?.dataset.peek;
  if (e.target.closest?.("#peek") || id && id === peekId) return clearTimeout(leaveWait);
  clearTimeout(leaveWait);
  if (id) { if (peekId) leaveWait = setTimeout(() => { hidePeek(); showPeek(id, on, false); }, 250); else leaveWait = setTimeout(() => showPeek(id, on, false), 450); }
  else if (peekId) leaveWait = setTimeout(hidePeek, 300);
});
addEventListener("scroll", () => { if (!pinned) { clearTimeout(leaveWait); hidePeek(); } }, { passive: true });
addEventListener("keydown", e => { if (e.key === "Escape" && peekId) hidePeek(pinned); });

/* 기사는 전체 화면으로 열고, 브라우저의 뒤로 가기로도 닫힌다. */
function show(id) {
  const x = shown[id];
  if (!x) return;
  clearTimeout(leaveWait); hidePeek();
  read[id] = Date.now(); store.set("read", read); freshNote();
  document.querySelectorAll(`.t[data-open="${CSS.escape(id)}"] .dot`).forEach(n => n.remove());
  document.querySelector(`.t[data-open="${CSS.escape(id)}"]`)?.closest(".story").classList.add("read");
  sheet.innerHTML = detail(x);
  history.pushState({ sheet: 1 }, "");
  sheet.showModal(); sheet.scrollTop = 0;
}
sheet.addEventListener("close", () => { if (history.state?.sheet) history.back(); });
addEventListener("popstate", () => { if (sheet.open && !history.state?.sheet) sheet.close(); });
if (history.state?.sheet) history.replaceState(null, "");

/* 주소의 #/papers/new/npu 처럼 끝에 분야를 적으면 그 분야만 보여준다. */
function topicFromHash() {
  const [, name, , id] = location.hash.split("/");
  if (name === "papers" && (id === "all" || index.topics.some(t => t.id === id))) topic = id === "all" ? "" : id;
}
async function categories(view) {
  const d = await json(`daily/${day}.json`).catch(() => null);
  if (!d) return;
  const l = get(d, d.lists.new), on = view === "papers" ? topic : null;
  $("#cats").innerHTML = [["", L("모든 논문", "All papers"), l.length], ...index.topics.map(t => [t.id, topicName(t.id), l.filter(x => (x.topics || []).includes(t.id)).length])]
    .map(([id, name, n]) => `<a href="#/papers/new/${id || "all"}"${id === on ? ' aria-current="true"' : ""}>${esc(name)} <small>(${n})</small></a>`).join("");
}
async function freshNote() {
  const d = await json(`daily/${index.days[0]}.json`), my = keys.length ? (await mine()).out : [];
  const n = new Set([...Object.values(d.papers), ...d.news, ...my].filter(isNew).map(x => x.id)).size;
  $("#fresh").innerHTML = n ? `<span class="dot"></span>${L(`지난번 이후 새 글 ${num(n)}개`, `${num(n)} new since last visit`)}` : "";
}
let turn = 0;
async function draw(top) {
  const mine = ++turn, [, name = "today", ...args] = location.hash.split("/");
  const view = Object.hasOwn(views, name) ? name : "today", tab = view === "papers" && args[0] === "venues" ? "venues" : view;
  document.querySelectorAll("nav a").forEach(a => a.getAttribute("href") === "#/" + tab ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  clearTimeout(leaveWait); hidePeek();
  shown = {};
  let html;
  try { html = await views[view](...args.map(decodeURIComponent)); }
  catch (e) { html = `<p class="empty">${L("자료를 열지 못했어요. 잠시 뒤 새로고침해 주세요.", "Couldn’t load this. Please refresh in a moment.")} ${esc(e.message)}</p>`; }
  if (mine !== turn) return;
  main.innerHTML = html;
  await categories(view);
  const at = tab === "venues" && $("#venue")?.value;
  document.querySelectorAll("#confs a").forEach(a => a.dataset.venue === at ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  if (top) scrollTo(0, 0);
}

function toggle(id) {
  if (saved[id]) delete saved[id];
  else if (shown[id]) saved[id] = { ...shown[id], savedAt: Date.now() };
  store.set("saved", saved);
  document.querySelectorAll(`[data-save="${CSS.escape(id)}"]`).forEach(b => { b.setAttribute("aria-pressed", !!saved[id]); if (!b.classList.contains("keep")) b.textContent = saved[id] ? L("저장됨", "Saved") : L("저장", "Save"); });
}

document.addEventListener("click", e => {
  if (pinned && !e.target.closest("#peek,[data-peek]")) hidePeek();
  const d = e.target.closest("[data-peek],[data-unpeek],[data-open],[data-save],[data-cite],[data-key],[data-unkey],[data-page],[data-topic],[data-reset],[data-close]")?.dataset;
  if (!d) return;
  if (d.peek) { const again = pinned && peekId === d.peek; clearTimeout(leaveWait); again ? hidePeek(true) : showPeek(d.peek, e.target.closest("button"), true); }
  else if ("unpeek" in d) hidePeek(true);
  else if (d.open) show(d.open);
  else if (d.cite) cite(d.cite, e.target.closest("button"));
  else if (d.key) addKey(d.key);
  else if (d.unkey) { keys = keys.filter(k => k !== d.unkey); store.set("keywords", keys); freshNote(); draw().then(() => $("#key")?.focus({ preventScroll: true })); }
  else if (d.save) toggle(d.save);
  else if (d.page) turnTo(+d.page);
  else if ("topic" in d) setTopic(d.topic);
  else if ("reset" in d) { conf = query = ""; setTopic(""); }
  else sheet.close();
});
async function setTopic(id) {
  topic = id; pageNo = 1; clearTimeout(wait);
  const [, name, kind] = location.hash.split("/");
  if (name === "papers") history.replaceState(null, "", `#/papers/${kind || "accepted"}/${topic || "all"}`);
  await draw();
  document.querySelector(`[data-topic="${CSS.escape(id)}"]`)?.focus({ preventScroll: true });
}
document.addEventListener("change", async e => {
  const { id, value } = e.target;
  if (id === "venue") location.hash = "#/venues/" + value;
  else if (id === "year") location.hash = `#/venues/${$("#venue").value}/${value}`;
  else if (id === "week") location.hash = "#/week/" + value;
  else if (["day", "conf", "sort"].includes(id)) {
    if (id === "day") { day = value; labels(); } else if (id === "conf") conf = value; else sort = value;
    pageNo = 1;
    await draw(); $("#" + id)?.focus({ preventScroll: true });
  }
});
document.addEventListener("submit", e => { if (e.target.id === "keys") { e.preventDefault(); addKey($("#key").value); } });
let wait;
function search(box) {
  clearTimeout(wait);
  wait = setTimeout(async () => {
    const raw = box.value, at = box.selectionStart;
    query = raw.trim(); pageNo = 1;
    await draw();
    const q = $("#q");
    if (q) { q.value = raw; q.focus(); q.setSelectionRange(at, at); }
  }, 250);
}
document.addEventListener("input", e => { if (e.target.id === "q" && !e.isComposing) search(e.target); });
document.addEventListener("compositionend", e => { if (e.target.id === "q") search(e.target); });
addEventListener("hashchange", () => { clearTimeout(wait); query = conf = sort = ""; pageNo = 1; if (sheet.open) sheet.close(); topicFromHash(); draw(true); });

function labels() { $("#date").textContent = paperDate(day); }
(async () => {
  try {
    index = await json("index.json");
    if (!index.days.length) throw new Error("수집된 날짜가 없어요.");
    day = index.days[0];
    labels();
    $("#confs").innerHTML = (index.venues || []).map(v => `<a href="#/venues/${esc(v.id)}" data-venue="${esc(v.id)}">${esc(v.name)}</a>`).join("");
    visit(await json(`daily/${day}.json`));
    freshNote();
    topicFromHash();
    await draw();
  } catch (e) {
    main.innerHTML = `<p class="empty">${L("아직 자료가 없어요. 수집기를 한 번 실행하면 채워져요.", "No data yet.")} ${esc(e.message)}</p>`;
  }
})();
