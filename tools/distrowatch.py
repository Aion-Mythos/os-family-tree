#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read DistroWatch's list of distributions and compare it with the tree.

1. List every distribution DistroWatch tracks: active, dormant and discontinued.
2. Read each one's page for its "Based on", "OS Type", "Origin", "Category" and "Status"
   lines, and the earliest date on the page.
3. Match each one to a system in the tree by name.

Writes data/distrowatch.json (all entries, matched or not) and reports/distrowatch.md
(the ones the tree is missing). It adds nothing to the tree: new systems are added to
the data files after review. tools/site_checks.py uses the matched entries as a second
source and to answer "based on" questions.

Needs open internet access, so it runs on GitHub Actions. robots.txt is respected and
pages are read one at a time, a second apart.

  python3 tools/distrowatch.py [--limit 50]
"""
import argparse, datetime as dt, html, json, re, sys, time
import urllib.parse, urllib.request, urllib.robotparser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import site_checks  # noqa: E402

UA = "os-family-tree-distrowatch-check/1.0 (+https://aion-mythos.github.io/os-family-tree/)"
BASE = "https://distrowatch.com/"
LISTS = [BASE + "search.php?ostype=All&category=All&origin=All&basedon=All&notbasedon=None&desktop=All&architecture=All"
         "&package=All&rolling=All&isosize=All&netinstall=All&language=All&defaultinit=All&status=" + s
         for s in ("Active", "Dormant", "Discontinued")]
NOT_DISTRO = {"index", "news", "search", "dwres", "weekly", "table", "about", "faq", "links", "mailing", "packages",
              "podcast", "reviews", "torrents", "advertising", "contact", "submit", "random", "alpha", "beta", "rss"}
FIELDS = ["OS Type", "Based on", "Origin", "Architecture", "Desktop", "Category", "Status", "Popularity"]
TODAY = dt.date.today()


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(2_000_000).decode(r.headers.get_content_charset() or "latin-1", "replace")


def text_of(h):
    h = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", h)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", h))).strip()


def slugs(page):
    out = []
    for s in re.findall(r'href="(?:https?://distrowatch\.com/)?(?:table\.php\?distribution=)?([a-z0-9][a-z0-9_-]*)"', page):
        if s not in NOT_DISTRO and not s.isdigit() and s not in out: out.append(s)
    return out


def parse(slug, page):
    t = text_of(page)
    m = re.search(r"DistroWatch\.com:\s*([^<]+?)\s*</title>", page, re.I)
    name = (m.group(1) if m else slug).strip()
    f = {}
    for i, k in enumerate(FIELDS):
        nxt = "|".join(re.escape(x) for x in FIELDS[i + 1:]) or "$^"
        m = re.search(re.escape(k) + r"\s*:\s*(.+?)\s*(?=(?:" + nxt + r")\s*:|$)", t[:20000])
        if m: f[k] = m.group(1)[:200]
    if "OS Type" not in f: return None   # not a distribution page
    based = [b.strip() for b in re.split(r",|\s+and\s+", re.sub(r"\([^)]*\)", "", f.get("Based on", ""))) if b.strip() and b.strip().lower() != "independent"]
    dates = sorted(d for d in re.findall(r"\b((?:19[89]|20[0-4])\d-[01]\d-[0-3]\d)\b", t) if d[:4] <= str(TODAY.year))
    st = f.get("Status", "").split()[0] if f.get("Status") else ""
    hm = re.search(r'Home\s*Page\s*</t[hd]>\s*<td[^>]*>\s*<a[^>]+href="(https?://[^"]+)"', page, re.I)
    home = hm.group(1) if hm and "distrowatch.com" not in hm.group(1) else ""
    return {"name": name, "url": BASE + "table.php?distribution=" + slug, "home": home, "os_type": f.get("OS Type", ""),
            "based_on": based, "independent": "independent" in f.get("Based on", "").lower(), "origin": f.get("Origin", ""),
            "category": f.get("Category", ""), "status": st, "first_date": dates[0] if dates else ""}


def match(r, slug, idx):
    """Whole-name match only: a prefix match paired "Ubuntu Sway Remix" with Ubuntu."""
    return site_checks.match_exact(r["name"], idx) or site_checks.match_exact(slug.replace("-", " "), idx)


def rematch_and_report(out):
    D = json.loads((ROOT / "web3" / "data.json").read_text())
    idx = site_checks.name_index(D["nodes"])
    for slug, r in out["entries"].items(): r["tree_id"] = match(r, slug, idx)
    (ROOT / "data" / "distrowatch.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    _report(out, out["entries"])


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--rematch", action="store_true", help="match the saved data/distrowatch.json again, without reading DistroWatch")
    a = ap.parse_args()
    if a.rematch:
        return rematch_and_report(json.loads((ROOT / "data" / "distrowatch.json").read_text()))
    rp = urllib.robotparser.RobotFileParser()
    try: rp.parse(get(BASE + "robots.txt").splitlines())
    except Exception: rp.parse([])
    allowed = lambda u: rp.can_fetch(UA, u)
    found = []
    for u in LISTS:
        if not allowed(u): print("robots.txt does not allow", u); continue
        try:
            for s in slugs(get(u)):
                if s not in found: found.append(s)
        except Exception as e:
            print("list failed", u, e)
        time.sleep(1)
    print(len(found), "candidate pages")
    if a.limit: found = found[:a.limit]
    entries = {}
    for i, s in enumerate(found):
        u = BASE + "table.php?distribution=" + s
        if not allowed(u): continue
        r = None
        for attempt in range(3):
            try:
                r = parse(s, get(u)); break
            except Exception as e:
                print("retry" if attempt < 2 else "skip", s, e); time.sleep(10 * (attempt + 1))
        if r:
            entries[s] = r
        if i % 100 == 0: print(i, len(entries))
        time.sleep(1)
    rematch_and_report({"checked": TODAY.isoformat(), "how": "tools/distrowatch.py", "entries": dict(sorted(entries.items()))})


def _report(out, entries):
    miss = [r for r in entries.values() if not r["tree_id"]]
    by_st = {}
    for r in miss: by_st.setdefault(r["status"] or "Unknown", []).append(r)
    L = [f"## DistroWatch check, {out['checked']}", "",
         f"- DistroWatch pages read: {len(entries)} · already in the tree: {len(entries) - len(miss)} · missing: {len(miss)}", ""]
    for st in sorted(by_st, key=lambda x: (x != "Active", x)):
        L += [f"### Missing, {st.lower()} ({len(by_st[st])})", ""]
        L += [f"- [{r['name']}]({r['url']}) — {r['os_type']}; based on {', '.join(r['based_on']) or ('nothing (independent)' if r['independent'] else '?')}; {r['origin']}; {r['category']}; earliest date {r['first_date'] or '?'}"
              for r in sorted(by_st[st], key=lambda r: r["name"].lower())] + [""]
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports" / "distrowatch.md").write_text("\n".join(L) + "\n")
    print("\n".join(L[:6]))


if __name__ == "__main__":
    main()
