#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read Éric Lévénez's Unix History (https://www.levenez.com/unix/) and compare it with the tree.

What the site offers: the history itself is a picture and PDF charts (A4, Letter, Plotter, and an index PDF).
The HTML page has one machine-readable part: the lists of every Unix in the chart ("Here is a listing of the
unixes that are present in my chart") and of those "not [yet] in my chart", with a link to each system's page
where there is one. Dates and "came from" arrows exist only inside the chart.

1. Read the lists from the HTML page: name, link, whether it is in the chart.
2. Best effort, standard library only: open the index PDF, inflate its streams and collect the text. Any
   release labels that start with a system's name (e.g. "FreeBSD 2.0") and any years in them are kept as
   "releases" / "dates". Fails soft: if the PDF cannot be read, the lists are still written.
3. Match each system to the tree by whole name (tools/site_checks.py).

Writes data/levenez.json and reports/levenez.md (systems the tree is missing, first-year differences).
It adds nothing to the tree. Needs open internet, so it runs on GitHub Actions. robots.txt is respected,
requests go one at a time, two seconds apart.

  python3 tools/levenez.py
"""
import datetime as dt, html, json, re, sys, time, urllib.parse, urllib.robotparser, zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import site_checks  # noqa: E402

SRC = "levenez"
BASE = "https://www.levenez.com/unix/"
PDFS = ["https://levenez.com/unix/redirect_indexunix_a4_pdf.html", "https://levenez.com/unix/redirect_unix_a4_pdf.html"]
TODAY = dt.date.today()
YEAR = re.compile(r"\b(19[6-9]\d|20[0-4]\d)\b")


def clean(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()


def parse_lists(page, base=BASE):
    """-> {name: {name, url, in_chart, aka}} from the two lists on the home page."""
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page)
    a = re.search(r"listing of the unix", page, re.I)
    if not a: return {}
    b = re.search(r"not\s*(?:\\?\[|&#91;)?\s*yet\s*(?:\\?\]|&#93;)?\s*in my chart", page[a.end():], re.I)
    cut = a.end() + b.start() if b else len(page)
    end = re.search(r"Some useful UNIX links|Some links about", page[cut:], re.I)
    segs = [(page[a.end():cut], True), (page[cut:cut + end.start() if end else len(page)], False)]
    out = {}
    # drop each list's introductory sentence ("... present in my chart :" / "... try Google :-)")
    segs[0] = (segs[0][0].split(":", 1)[-1], True)
    i = segs[1][0].find(":-)")
    segs[1] = (segs[1][0][i + 3:] if 0 <= i < 800 else re.sub(r"(?is)^.*?chart\\?\.", "", segs[1][0], count=1), False)
    for seg, in_chart in segs:
        seg = re.sub(r"(?is)<img\b[^>]*>", "", seg)
        for line in re.split(r"(?i)<br\s*/?>|</td>|\n", seg):
            anchors = re.findall(r'(?is)<a\b[^>]*href="([^"]*)"[^>]*>(.*?)</a>', line)
            if anchors:
                items = [(clean(t), urllib.parse.urljoin(base, h)) for h, t in anchors]
                rest = clean(re.sub(r"(?is)<a\b.*?</a>", "", line))
                aka = re.findall(r"\(([^)]+)\)", rest)
            else:
                t = clean(line)
                if not t or len(t) > 60 or t.lower().startswith(("here is", "if you", "and ", "lévénez")): continue
                items, aka = [(t, "")], []
            for name, url in items:
                m = re.match(r"^(.*?)\s*\(([^)]+)\)$", name)
                al = list(aka)
                if m: name = m.group(1); al.append(m.group(2))
                if not name or len(name) > 60: continue
                out.setdefault(name, {"name": name, "url": url, "in_chart": in_chart, "aka": al})
    return out


def pdf_text(raw):
    """All text strings from a PDF's content streams (stdlib only; no fonts or layout, so only a rough read)."""
    strings = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S):
        d = m.group(1)
        try: d = zlib.decompress(d)
        except Exception: pass
        for t in re.findall(rb"\(((?:\\.|[^\\()])*)\)\s*Tj|\[((?:\\.|[^\]])*)\]\s*TJ", d):
            if t[0]: strings.append(t[0])
            else: strings.append(b"".join(re.findall(rb"\(((?:\\.|[^\\()])*)\)", t[1])))
    return [re.sub(r"\\([()\\])", r"\1", s.decode("latin-1")).strip() for s in strings if s.strip()]


def add_pdf_labels(entries, texts):
    """Attach release labels (strings starting with the system's name) and the years seen in them."""
    names = sorted(entries, key=len, reverse=True)
    for t in texts:
        for n in names:
            if len(n) > 2 and t.startswith(n) and (len(t) == len(n) or not t[len(n)].isalpha()):
                e = entries[n]
                if t not in e.setdefault("releases", []) and len(e["releases"]) < 60: e["releases"].append(t)
                e["years"] = sorted(set(e.get("years", [])) | set(YEAR.findall(t)))
                break
    return entries


def finish(e, tree_id):
    ys = e.pop("years", [])
    # A release label can be later than the system's start, so these years are kept apart from "dates".
    # "dates" is only filled when the page itself gives a first year (it does not today).
    e["years_seen"] = [int(y) for y in ys]
    e["dates"] = [None, None]
    e["parents"] = []   # arrows exist only in the chart picture/PDF, which has no usable text for them
    e["tree_id"] = tree_id
    return e


def main():
    rp = urllib.robotparser.RobotFileParser()
    try: rp.parse(site_checks.fetch("https://www.levenez.com/robots.txt", SRC, tries=2).splitlines())
    except Exception: rp.parse([])
    ua = site_checks.UA_FMT.format(SRC)
    if not rp.can_fetch(ua, BASE): sys.exit("robots.txt does not allow " + BASE)
    entries = parse_lists(site_checks.fetch(BASE, SRC))
    print(len(entries), "systems in the lists")
    pdf_note = "lists only"
    for u in PDFS:
        time.sleep(2)
        if not rp.can_fetch(ua, u): continue
        try:
            raw = site_checks.fetch(u, SRC, binary=True, limit=40_000_000)
            if raw[:4] != b"%PDF":   # the redirect page names the real file
                m = re.search(rb'(?:url=|href=")([^"\'> ]+\.pdf)', raw, re.I)
                if not m: continue
                time.sleep(2); raw = site_checks.fetch(urllib.parse.urljoin(u, m.group(1).decode()), SRC, binary=True, limit=40_000_000)
            texts = pdf_text(raw)
            add_pdf_labels(entries, texts)
            pdf_note = f"lists + {len(texts)} text strings from {u.rsplit('/', 1)[-1]}"
            break
        except Exception as e:
            print("PDF not read:", u, e)
    D = json.loads((ROOT / "web3" / "data.json").read_text())
    idx = site_checks.name_index(D["nodes"])
    out_e = {}
    for name, e in entries.items():
        tid = site_checks.match_exact(name, idx) or next((site_checks.match_exact(a, idx) for a in e["aka"] if site_checks.match_exact(a, idx)), None)
        out_e[re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or name] = finish(e, tid)
    out = {"checked": TODAY.isoformat(), "how": "tools/levenez.py (" + pdf_note + ")", "entries": dict(sorted(out_e.items()))}
    (ROOT / "data").mkdir(exist_ok=True); (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "data" / "levenez.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    (ROOT / "reports" / "levenez.md").write_text(report(out, D))
    print(report(out, D)[:600])


def report(out, D):
    by = {n["id"]: n for n in D["nodes"]}
    es = list(out["entries"].values())
    miss = [e for e in es if not e["tree_id"]]
    L = [f"## Lévénez Unix History check, {out['checked']}", "",
         f"- Source: {BASE} ({out['how']})",
         f"- Systems listed: {len(es)} (in his chart: {sum(e['in_chart'] for e in es)}) · in the tree: {len(es) - len(miss)} · missing: {len(miss)}", "",
         "Dates and parent arrows exist only in the chart picture and PDF, so this list shows missing systems and, where the PDF text was readable, years seen in release labels; it cannot show missing links.", ""]
    for flag, title in ((True, "in his chart"), (False, "listed as not yet in his chart")):
        m = sorted((e for e in miss if e["in_chart"] == flag), key=lambda e: e["name"].lower())
        if m: L += [f"### Missing, {title} ({len(m)})", ""] + [f"- [{e['name']}]({e['url'] or BASE})" + (f" — years in its chart labels {e['years_seen'][0]}–{e['years_seen'][-1]}" if e["years_seen"] else "") for e in m] + [""]
    diff = [(by[e["tree_id"]], e) for e in es if e["tree_id"] and e["years_seen"] and by[e["tree_id"]].get("y") and e["years_seen"][0] < by[e["tree_id"]]["y"]]
    if diff:
        L += [f"### His chart labels show a year before the tree's first year ({len(diff)})", "",
              "(Only earlier years are listed: a version label can be later than a system's start, but not earlier.)", ""]
        L += [f"- {n['lines'][0]}: tree {n['y']}, earliest year in his labels {e['years_seen'][0]}" for n, e in diff[:200]] + [""]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
