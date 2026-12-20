#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read the Epocalc Operating Systems Database (http://www.epocalc.net/php/liste_os2.php) and compare it with the tree.

The whole database (about 2,700 systems and versions) is one HTML table on one page. Each row has: name, year,
description, platform, company and country, and a link (often Wikipedia). A system with several versions is a row
that has "(N versions)" after its name; the versions are rows inside a hidden table under it. The year can carry a
mark: 1977 exact, 1972c circa, 2000s decade, 1991< before, 1991> after. There is no last date and no family field,
so the base system is read from descriptions such as "Based on X", "Derived from X", "Fork of X", "See X".

Writes data/epocalc.json and reports/epocalc.md (systems the tree is missing, first-year differences).
Adds nothing to the tree. Needs open internet, so it runs on GitHub Actions. robots.txt is respected; it is a
single request.

  python3 tools/epocalc.py
"""
import datetime as dt, html, json, re, sys, urllib.parse, urllib.robotparser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import site_checks  # noqa: E402

SRC = "epocalc"
BASE = "http://www.epocalc.net/"
LIST = BASE + "php/liste_os2.php?cat=&texte=&look=All+fields&tri=Name&sens=ASC"
TODAY = dt.date.today()
BASED = re.compile(r"\b(?:based (?:up)?on|derived from|derivative of|fork of|forked from|descended from|variant of|version of|port of|clone of|evolution of|successor (?:to|of)|renamed from|rebranded from|see)\s+(?:the\s+)?([A-Z0-9][^.;,()]{1,60})", re.I)


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).replace("\xa0", " ").strip()


def parse_year(y):
    m = re.match(r"^\s*(\d{4})\s*(s|c|<|>|~)?", y)
    if not m: return None, ""
    return int(m.group(1)), {"s": "decade", "c": "circa", "<": "or earlier", ">": "or later", "~": "approximate"}.get(m.group(2) or "", "")


def parse(page):
    """-> {key: entry}. Each row of 6 cells: name, year, description, platform, company/country, link."""
    out, group = {}, ""
    for rm in re.finditer(r"(?is)<tr\b[^>]*>(.*?)</tr>", page):
        cells = re.findall(r"(?is)<td\b[^>]*>(.*?)</td>", rm.group(1))
        if len(cells) < 5 or "Style4" not in cells[0] and "Style8" not in cells[0]: continue
        is_ver = "Style8" in cells[0]
        name = re.sub(r"\s*\(\d+ versions?\)\s*$", "", clean(cells[0]))
        year, note = parse_year(clean(cells[1]))
        if not name or year is None or name.startswith("_"): continue
        desc = clean(cells[2])
        plat = clean(cells[3]); comp = clean(cells[4])
        link = re.search(r'(?is)href="([^"]+)"', cells[5]) if len(cells) > 5 else None
        company, _, country = comp.rpartition(",") if "," in comp else (comp, "", "")
        based = []
        for b in BASED.findall(desc):
            b = re.split(r"\s+(?:and|with|for|but|which|that|using)\s+|\s+\(", b.strip())[0].strip(" .")
            if b and b not in based: based.append(b)
        if not is_ver: group = name
        e = {"name": name, "url": link.group(1) if link else LIST, "dates": [year, None], "year_note": note,
             "description": desc[:300], "platform": "" if plat == "-" else plat,
             "developer": "" if comp == "-" else company.strip(), "country": country.strip(),
             "based_on": based, "is_version": is_ver, "group": group if is_ver else ""}
        key = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        while key in out: key += "-2"
        out[key] = e
    return out


def main():
    rp = urllib.robotparser.RobotFileParser()
    try: rp.parse(site_checks.fetch(BASE + "robots.txt", SRC, tries=2).splitlines())
    except Exception: rp.parse([])
    if not rp.can_fetch(site_checks.UA_FMT.format(SRC), LIST): sys.exit("robots.txt does not allow " + LIST)
    entries = parse(site_checks.fetch(LIST, SRC, limit=20_000_000))
    print(len(entries), "rows read")
    D = json.loads((ROOT / "web3" / "data.json").read_text())
    idx = site_checks.name_index(D["nodes"])
    for e in entries.values():
        e["tree_id"] = site_checks.match_exact(e["name"], idx)
    out = {"checked": TODAY.isoformat(), "how": "tools/epocalc.py", "entries": entries}
    (ROOT / "data").mkdir(exist_ok=True); (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "data" / "epocalc.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    (ROOT / "reports" / "epocalc.md").write_text(report(out, D))
    print(report(out, D)[:500])


def report(out, D):
    by = {n["id"]: n for n in D["nodes"]}
    es = list(out["entries"].values())
    top = [e for e in es if not e["is_version"]]
    miss = [e for e in top if not e["tree_id"]]
    L = [f"## Epocalc check, {out['checked']}", "",
         f"- Source: {LIST}",
         f"- Rows read: {len(es)} (systems {len(top)}, versions {len(es) - len(top)}) · systems in the tree: {len(top) - len(miss)} · missing: {len(miss)}", ""]
    miss.sort(key=lambda e: (e["dates"][0], e["name"].lower()))
    L += [f"### Missing systems ({len(miss)}), by first year", ""]
    L += [f"- {e['dates'][0]}{'?' if e['year_note'] else ''} [{e['name']}]({e['url']}) — {e['developer'] or '?'}{', ' + e['country'] if e['country'] else ''}; {e['platform'] or 'platform ?'}"
          + (f"; based on {', '.join(e['based_on'])}" if e["based_on"] else "") for e in miss[:150]]
    if len(miss) > 150: L.append(f"- … and {len(miss) - 150} more in data/epocalc.json")
    diff = [(by[e["tree_id"]], e) for e in es if e["tree_id"] and not e["year_note"] and by[e["tree_id"]].get("y") and by[e["tree_id"]]["y"] != e["dates"][0]]
    L += ["", f"### First year differs from the tree ({len(diff)})", ""] + [f"- {n['lines'][0]}: tree {n['y']}, Epocalc {e['dates'][0]}" for n, e in diff[:100]]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
