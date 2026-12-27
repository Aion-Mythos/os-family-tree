# OS family tree

An interactive family tree of operating systems by Aion: 3,344 systems, 2,481 links, and 5,917 sources, drawn with WebGL. The first 828 systems and their links were checked against published sources in a December 2026 audit. The later additions in `data/os-family-tree-linux-more.txt`, `data/os-family-tree-bsd-other-more.txt` and `data/os-family-tree-win-mac-versions.txt` were mostly written without fetching their sources, so they carried low or medium confidence and open questions until checked. A second pass on 19 December 2026 read Wikipedia article abstracts for about 90 of their records (most of `os-family-tree-win-mac-versions.txt`, about 50 of `os-family-tree-linux-more.txt`) and fixed several end years; `os-family-tree-bsd-other-more.txt` (about 160 Unix-like, retro and hobby systems) and the DistroWatch-sourced Linux records are still unchecked because the lookup credits ran out. 13 systems that had no source now cite their project README. A further pass on 25 December 2026 raised ratings from existing evidence (see the confidence rule below): 252 records went from Medium to High and 171 from Low to Medium. That pass did not re-check those records, so a raised rating does not mean a record was verified by a person. The page shows Wikidata facts too.

`web3/index.html` is the landing page and `web3/app.html` is the tree. Open `web3/app.html` through a local web server (for example `python3 -m http.server` inside `web3/`), or open `web3/os-family-tree-wikipedia-offline.html` straight from disk. The offline file holds the whole page, its data and its fonts.

## What's in it

- The Carbon theme (from the Leix design system) in dark and light, switched with ☀ / ☾ in the top bar or the ⋯ menu. The choice is remembered, and the page follows the system setting until you pick one.
- Links between two different group boxes are drawn faint and dashed (a filter hides them; the selected system's links stay strong)
- 4 layouts (family tree, by year, radial, groups), a timeline, filters (status, audit confidence, licence, era, link kind, family, group, sub-family, hide links between families) and search by name, alias, developer or year
- Cards for each system (each with a "Suggest a correction" link, see below): first year and how it's dated, status and end year, kernel type, audit result and confidence, developer, aliases, licence, language, the audit's notes and corrections, links the audit removed, and the sources it cited. Each link has its own evidence.
- Sub-families inside each group box (for example the Ubuntu, Knoppix and Devuan families inside Debian, Windows NT inside Microsoft, FreeBSD and OpenBSD as their own boxes), drawn as nested boxes, shown on the card, searchable, filterable (double-tap a chip to show only it) and in the CSV and JSON exports. The rules live in `SUBFAMILIES` in `build4.py`, not in `data/`: a system joins the sub-family whose root it descends from through based/same links, nearest root first.
- Narrowed views: when one family, sub-family or lineage is shown on its own, its systems glide together into a compact map (layers left to right, one box per family and sub-family) and glide back when cleared; it jumps instead under reduced motion, and works in both the WebGL and canvas drawing
- Guided tours, compare two systems, a family-only view and stats
- A0 posters (841 × 1189 mm) in dark and light, as PDF for printing and SVG for editing, plus PNG, CSV and JSON downloads and an offline copy

## Confidence rule

The audit's confidence is shown as "High" only with 2 or more sources and no open questions. `build4.py` enforces this when it builds `web3/data.json`: a system or link the audit rated high but that has fewer than 2 sources, or (for systems) any open question, is shown as medium. For links an open question counts when it names both ends. The audit's own value is kept (`cf0`) with the reasons (`cfw`), and the card says "Lowered from high: only 1 source · 2 open questions" under the confidence meter. The current build lowers 101 systems and 367 links. Fixing the data (a second source, closing a question) raises them again on the next build.

`data/os-family-tree-confidence-upgrade.txt` also raises systems with no open questions one step (Medium to High, Low to Medium) when sources on 2 or more different domains were read and state something about the system. Failed or unread lookups, recalled text, bare listings and website checks that only say the site is up do not count. The rule does not test that the sources agree with each other, and the raised value replaces the audit's own rating. It was applied once, on 25 December 2026; the build does not apply it again.

`data/os-family-tree-zz-raised-2026-12-26.txt` holds a record-by-record check run on 21 and 26 December 2026: 642 records that were not high were checked against sources fetched for them (Wikipedia, Wikidata, DistroWatch, Epocalc, official sites, vendor pages). A record was raised to high only when at least 2 fetched sources support its first year, status and parent links and every open question about it is answered; 150 were raised (16 of them still show medium because an `owner_overrides` entry sets them to medium), and section H of the file says why each other record stayed. Where an `owner_overrides` entry in an earlier file sets a lower rating, that entry still wins. `data/os-family-tree-retro-audit.txt` is the owner's own 25 December 2026 check of 94 Unix-like, retro and hobby records (from the `claude/admiring-pascal-ge7gg4` branch); it rates them medium and corrects 12 of them. Without Graphviz, `python3 tools/patch_confidence.py <data file>` copies fact-only changes like these into `web3/data.json`; labels and positions are redrawn only by `build4.py`.

## Colours

Colours are chosen in OKLCH in the Carbon theme (from the Leix design system). Families and groups keep the same lightness and chroma and differ only in hue; the light theme is generated from the dark colours by the same method in `build4.py` (`retheme`). Two groups were moved to a new hue to stay apart from their neighbours: Mainframe and enterprise is now `#69b0a2` (oklch(70.7% 0.075 180), was `#c69474`, too close to Linux) and Real-time and embedded is `#b59c9f` (oklch(71.5% 0.03 10), was `#a3a3a3`, too close to Apple). Both are set in `HUEFIX` and `EXACT_DARK` in `build4.py`. The About sheet in the page explains this too.

## Suggest a correction

Every system card ends with a "Suggest a correction" link. It opens a new GitHub issue prefilled with the system id, name and current facts. The repository is the `REPO` constant at the top of the script in `web3/app.html`.

## Phone

On screens narrower than 700 px the page opens on a families overview (groups and sub-families with counts). Tapping one shows only that family in the compact view; "See the whole tree" opens everything. A `#system` link skips the overview. The ⋯ menu has "Families overview" to come back to it.

## Adding more systems

Put another audited `.txt` file in `data/`, in the same layout as `data/os-family-tree-audited-expanded.txt`: a JSON block with `nodes`, `edges` and `removed_edges` after the `A-E.` line, ending at the next `=====` line. Files are read in name order, and a later file adds to an earlier one or overrides it: a system by its `id`, a link by its pair of ends. A file may also carry a `resolved_questions` list, `[{"ids": ["a", "b"], "prefix": "Question text starts with"}]`, which drops matching open questions (section G of an earlier file) for those systems; `data/os-family-tree-owner-fixes.txt` uses it. Then rebuild:

```
DOT=/path/to/graphviz-9-or-later/dot python3 build4.py   # data.json, tree.svg, the posters
python3 build_offline3.py                                # the single-file offline page
```

`build4.py` needs Python 3 and Graphviz 9 or later. Graphviz 2.43, the one in many Linux distributions, fails on this tree with "trouble in init_rank". The posters' PDFs and thumbnails need `cairosvg` (`pip install cairosvg`) and the Arimo, Inter and Space Grotesk fonts installed for Cairo. Without `cairosvg` you still get the SVG posters.

## Files

- `os-family-tree.dot`: the hand-made layout (groups, legend and layout hints)
- `os-family-tree-extended.dot`: the tree with more systems added, with groups, legend and layout hints
- `data/`: the audited datasets, and `os-family-tree-owner-fixes.txt` with the owner's corrections (Feren OS: based on Linux Mint 2015 to 2019.12, rebased onto Ubuntu since 2020.11)
- `build4.py`: builds `web3/data.json`, `web3/tree.svg` and `os-family-tree-carbon.dot` from the extended tree, the audited data and the facts in `facts/`
- `poster.py`: the A0 posters, called by `build4.py`
- `build_offline3.py`: builds the single-file offline page
- `build3.py`: the previous build (before the audit), kept for reference
- `facts/`: the Wikidata queries and their answers
- `web3/`: the site: `index.html` (landing page, its figures are rewritten from `stats.json` by `build4.py`), `app.html` (the tree), `stats.json`, `data.json`

## Checking official websites, DistroWatch, Lévénez and Epocalc

A system's own website answers many open questions: is it still active, what is it based on, when did it start.
`.github/workflows/verify-sites.yml` runs on GitHub Actions (it needs open internet access) on the 1st of each month,
or by hand from the Actions tab, and opens a pull request with what it found. Nothing changes until a person merges it.

- `tools/verify_sites.py` finds each system's official website (a `website` set in the data files, Wikidata's
  "official website", or a cited source that is clearly the project's own) and reads the home page plus up to three
  about, history, download or news pages. It writes `data/site-checks.json`.
- `tools/distrowatch.py` reads DistroWatch's list of active, dormant and discontinued distributions and each one's
  page. It writes `data/distrowatch.json`, and `reports/distrowatch.md` lists the ones the tree is missing.
- `tools/levenez.py` reads Éric Lévénez's [Unix History](https://www.levenez.com/unix/). The history itself is a picture and
  PDF charts; the only machine-readable part of the page is its two lists of Unixes (in his chart, and "not yet" in it),
  so the tool reads those names and links, and best-effort the text of the index PDF for release labels and years.
  It writes `data/levenez.json`; `reports/levenez.md` lists the systems the tree is missing. His arrows (which system
  came from which) are only in the chart, so no parent links are read from it yet.
- `tools/epocalc.py` reads the [Epocalc Operating Systems Database](http://www.epocalc.net/php/liste_os2.php), about 2,700
  systems and versions on one page: name, first year (marked circa, decade, before or after), description, platform,
  company and country, and a link. Where the description says "Based on X", "Derived from X" or "See X" that is kept as
  the base system. It writes `data/epocalc.json` and `reports/epocalc.md` (missing systems by year, first-year differences).
- `tools/site_checks.py` turns that evidence into the cards: the website, the DistroWatch page, the Lévénez entry and the Epocalc entry become sources;
  "A -[based]-> B is uncertain" is answered when B's own site, DistroWatch, Lévénez or Epocalc says it is based on A (or on a later
  system in A's line); questions about status and first years get a hint with what the site shows, but stay open.
  The build runs it, and it can also patch `web3/data.json` on its own. All the readers respect robots.txt.

## Hosting on GitHub Pages

`.github/workflows/pages.yml` publishes the `web3/` folder to GitHub Pages on every push to `main`. One-time setup: in the repository's Settings → Pages, set "Build and deployment" → Source to "GitHub Actions". The site is then at `https://aion-mythos.github.io/os-family-tree/`. A Pages site is public even when the repository is private, and GitHub Pages for a private repository needs a paid plan (GitHub Pro or higher).

## Licence

- **Data: [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).** This covers the datasets in `data/`, `web3/data.json`, the CSV and JSON downloads, and the drawings made from the data: `web3/tree.svg`, the posters and their thumbnails. Credit it as "OS family tree by Aion", link to the licence, and share changed versions under the same licence. Full text: `data/LICENSE`.
- **Code: [GNU AGPL 3.0 or later](https://www.gnu.org/licenses/agpl-3.0.html).** This covers the page and its scripts (`web3/app.html`, `web3/sw.js`, `web3/manifest.webmanifest`) and the build scripts (`build4.py`, `build_offline3.py`, `poster.py`). If you run a changed version as a website, you must offer its source to its users. Full text: `LICENSE`.
- **Not covered by either:**
  - The fonts keep the SIL Open Font License 1.1.
  - Facts from Wikidata are CC0.
  - Operating system names and trademarks belong to their owners.

## Sources and credits

- Systems, links, families and groups: this database.
- Years, status, kernel types, confidence, notes and sources: the December 2026 audit of the tree (`data/`).
- Developers, licences and languages: [Wikidata](https://www.wikidata.org/), read in December 2026, used under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).
- Wikipedia buttons link to Wikipedia. Short excerpts quoted in the sources come from the cited pages; Wikipedia text is CC BY-SA, which matches the data licence.
- Operating system names and trademarks belong to their owners and are used only to say which system each box is.
- Theme: Carbon, from the Leix design system.
- Fonts: Space Grotesk, Inter and Arimo, under the SIL Open Font License 1.1. See `web3/fonts/OFL-SpaceGrotesk.txt`, `web3/fonts/OFL-Inter.txt` and `web3/fonts/OFL-Arimo.txt`.

## License

- **Code:** `AGPL-3.0-or-later` — see [LICENSE](LICENSE).
- **Data (`data/` and `web3/data.json`):** `CC BY-SA 4.0` — see [data/LICENSE](data/LICENSE).
