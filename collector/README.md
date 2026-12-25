# Collector

Gathers papers and news, scores them, and writes JSON files to `../site/data`. The website reads those files, so there is no server. GitHub Actions runs the collector every day and publishes the site to GitHub Pages.

```
radar/          sources, honors, community, ranking
tests/          unit tests
tools/          font build script
config.toml     fields, keywords, news feeds, conferences, limits
awards.toml     award papers added by hand
```

## Run it locally

You need [uv](https://docs.astral.sh/uv/). Run these from this folder.

Collect today's papers:

```bash
uv run python -m radar
```

Start the site, then open http://localhost:8420:

```bash
uv run python -m http.server 8420 -d ../site
```

| Other commands | What they do |
|---|---|
| `uv run python -m radar --weekly` | Rebuilds last week's summary |
| `uv run python -m radar.venues neurips` | Refreshes one conference |
| `uv run python -m unittest` | Runs the tests |

## Where the data comes from

- **New papers:** arXiv, from the past 4 days.
- **Awards, orals, and spotlights:** the official sites of NeurIPS, ICML, ICLR, CVPR, and ECCV. Winners from conferences that can't be read automatically are added by hand to `awards.toml`, with a link to the official page.
- **Accepted papers:** authors' own notes on arXiv. Workshop papers, Findings, and submissions under review are left out.
- **Conference papers and citations:** Semantic Scholar. When it lists fewer than 200 papers for a conference, arXiv acceptance notes fill the gap.
- **Community response:** Hugging Face, Hacker News, Bluesky (top 100 posts only), Mastodon, and Lobsters, over the past 7 days.
- **Industry news:** Hacker News and the feeds listed in `config.toml`.

X, Threads, Instagram, Facebook, and Reddit are not included. X charges for access, Threads requires an app review, Reddit blocks automated requests, and no way to search public Instagram or Facebook posts has been confirmed.

Score weights are in `radar/rank.py`.

## Host your own copy

1. Fork this repository.
2. In **Settings → Pages**, set **Source** to **GitHub Actions**.
3. In the **Actions** tab, enable workflows and run **Daily update**.

After that, it runs every day at about 07:30 KST (22:30 UTC) and adds the weekly summary on Mondays. Pushing a change to the code or settings on `main` also republishes the site.

To make conference updates more reliable, you can add a free Semantic Scholar API key as a repository secret named `S2_API_KEY`.

## Fonts

The Korean font in `../site/fonts` is a modified version of Pretendard, narrowed to 95% of its original width. It is distributed under the SIL Open Font License, like the original. `tools/narrow_font.py` rebuilds it.
