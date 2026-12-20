#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Official-website check: read each system's own website and record what it says.

1. Find the site: a "website" set in the data files, else Wikidata's "official website"
   (P856), else a cited source that is clearly the project's own site.
2. Read it: the home page, plus up to three pages on the same site whose links mention
   about, history, download, release or news. robots.txt is respected.
3. Record the evidence: is the site up, the latest year it shows, "since 2015"-style
   start years, and "based on X" phrases that name another system in the tree.

Writes data/site-checks.json and reports/site-checks.md. It changes no other data file:
tools/site_checks.py turns the evidence into answers when the site is built.
Needs open internet access, so it runs on GitHub Actions (.github/workflows/verify-sites.yml).

  python3 tools/verify_sites.py               # check every system
  python3 tools/verify_sites.py --only ubuntu,n_feren --limit 20
"""
import argparse, concurrent.futures as cf, datetime as dt, html, json, re, socket, sys, time
import urllib.error, urllib.parse, urllib.request, urllib.robotparser
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import site_checks  # noqa: E402

UA = "os-family-tree-site-check/1.0 (+https://aion-mythos.github.io/os-family-tree/)"
TODAY = dt.date.today()
MAX_BYTES = 1_500_000
EXTRA_PAGE = re.compile(r"\b(about|history|story|download|get|release|news|blog|faq)\b", re.I)
PARKED = re.compile(r"domain (is|may be) for sale|buy this domain|this domain is parked|domain has expired|parkingcrew|sedoparking|hugedomains", re.I)
BASED = re.compile(r"\b(?:based on|built on|built upon|derived from|a fork of|forked from|derivative of|remaster of|respin of|spin of|on top of)\s+(?:the\s+|a\s+)?((?:[A-Z0-9][\w.+/!-]*)(?:\s+[A-Z0-9][\w.+/!-]*){0,3})")
SINCE = re.compile(r"\b(?:since|founded in|started in|began in|first released in|first release in|born in|established in|created in|launched in)\s+(?:[A-Z][a-z]+\s+)?((?:19[5-9]|20[0-4])\d)\b", re.I)
YEAR = re.compile(r"\b((?:19[5-9]|20[0-4])\d)\b")
COPY = re.compile(r"(?:©|&copy;|\(c\)|copyright)\s*((?:19|20)\d\d)(?:\s*[-–]\s*((?:19|20)\d\d))?", re.I)


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.text, self.links, self.title, self.desc = [], [], "", ""
        self._skip = 0; self._in_title = False; self._a = None
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag in ("script", "style", "noscript", "svg"): self._skip += 1
        elif tag == "title": self._in_title = True
        elif tag == "meta" and (a.get("name") or a.get("property") or "").lower() in ("description", "og:description") and not self.desc:
            self.desc = (a.get("content") or "").strip()
        elif tag == "a" and a.get("href"): self._a = [a["href"], ""]
    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg") and self._skip: self._skip -= 1
        elif tag == "title": self._in_title = False
        elif tag == "a" and self._a: self.links.append(tuple(self._a)); self._a = None
    def handle_data(self, d):
        if self._skip: return
        if self._in_title: self.title += d
        if self._a is not None: self._a[1] += d
        self.text.append(d)


def fetch(url, limit=MAX_BYTES):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*;q=0.5", "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=20) as r:
        body = r.read(limit)
        cs = r.headers.get_content_charset() or "utf-8"
        return r.status, r.geturl(), body.decode(cs, "replace"), r.headers.get_content_type()


_robots = {}
def allowed(url):
    p = urllib.parse.urlsplit(url); base = f"{p.scheme}://{p.netloc}"
    if base not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            st, _, body, _ = fetch(base + "/robots.txt")
            rp.parse(body.splitlines() if st == 200 else [])
        except Exception:
            rp.parse([])
        _robots[base] = rp
    return _robots[base].can_fetch(UA, url)


def wikidata_sites(qids):
    out = {}
    qids = sorted(set(q for q in qids if q))
    for i in range(0, len(qids), 50):
        u = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(
            {"action": "wbgetentities", "ids": "|".join(qids[i:i + 50]), "props": "claims", "format": "json"})
        for attempt in range(3):
            try:
                _, _, body, _ = fetch(u, limit=50_000_000); json.loads(body); break
            except Exception as e:
                print("wikidata retry", e, file=sys.stderr); time.sleep(5 * (attempt + 1))
        else:
            continue
        for q, ent in json.loads(body).get("entities", {}).items():
            cl = [c for c in ent.get("claims", {}).get("P856", []) if c.get("rank") != "deprecated"]
            cl.sort(key=lambda c: c.get("rank") != "preferred")
            for c in cl:
                v = c.get("mainsnak", {}).get("datavalue", {}).get("value")
                if isinstance(v, str) and v.startswith("http"): out[q] = v; break
        time.sleep(1)
    return out


def own_site_from_sources(n):
    """A cited source that is clearly the project's own site: marked official, or its host carries the name."""
    toks = {t for t in re.findall(r"[a-z0-9]{3,}", " ".join([n.get("nm") or "", (n.get("lines") or [""])[0]]).lower())
            if t not in ("linux", "the", "and", "for", "edition", "project", "system", "operating")}
    for s in n.get("src") or []:
        title, url, pub = (s + ["", "", ""])[:3]
        if not url.startswith("http"): continue
        host = urllib.parse.urlsplit(url).netloc.lower()
        if any(w in host for w in ("wikipedia", "wikidata", "distrowatch", "archive.org", "github.com", "sourceforge", "medium.com", "reddit")): continue
        if "official" in (title + " " + pub).lower() or any(t in host for t in toks):
            p = urllib.parse.urlsplit(url)
            return f"{p.scheme}://{p.netloc}/"
    return ""


def read_site(nid, url):
    rec = {"url": url, "checked": TODAY.isoformat()}
    try:
        if not allowed(url):
            rec.update(ok=False, error="robots.txt does not allow reading it"); return nid, rec
        st, final, body, ctype = fetch(url)
    except urllib.error.HTTPError as e:
        rec.update(ok=False, status=e.code, error=f"HTTP {e.code}"); return nid, rec
    except (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError, OSError) as e:
        r = getattr(e, "reason", e)
        gone = isinstance(r, socket.gaierror)
        rec.update(ok=False, error=("domain does not resolve" if gone else f"{type(r).__name__}: {r}")[:160], gone=gone); return nid, rec
    except Exception as e:
        rec.update(ok=False, error=f"{type(e).__name__}: {e}"[:160]); return nid, rec
    pg = Page(); pg.feed(body)
    texts, pages = [" ".join(pg.text)], [final]
    host = urllib.parse.urlsplit(final).netloc
    extra = []
    for href, label in pg.links:
        u = urllib.parse.urljoin(final, href.strip()).split("#")[0]
        if urllib.parse.urlsplit(u).netloc == host and u not in pages + extra and EXTRA_PAGE.search(label + " " + urllib.parse.urlsplit(u).path):
            extra.append(u)
    for u in extra[:3]:
        try:
            if not allowed(u): continue
            _, f2, b2, ct2 = fetch(u)
            if "html" not in ct2: continue
            p2 = Page(); p2.feed(b2); texts.append(" ".join(p2.text)); pages.append(f2)
        except Exception:
            pass
        time.sleep(0.5)
    text = re.sub(r"\s+", " ", html.unescape(" ".join(texts)))
    years = [int(y) for y in YEAR.findall(text) if int(y) <= TODAY.year]
    copy = [(int(a), int(b) if b else int(a)) for a, b in COPY.findall(text)]
    def quote(m): return text[max(0, m.start() - 70): m.end() + 70].strip()
    rec.update(
        ok=st == 200 and len(text) > 200 and not PARKED.search(text[:5000]),
        parked=bool(PARKED.search(text[:5000])), status=st, final=final, pages=pages,
        title=re.sub(r"\s+", " ", pg.title).strip()[:140], desc=pg.desc[:300],
        latest_year=max(years) if years else 0,
        copyright=[min(a for a, _ in copy), max(b for _, b in copy)] if copy else [],
        since=[[int(m.group(1)), quote(m)] for m in SINCE.finditer(text)][:5],
        based=[[m.group(1), quote(m)] for m in BASED.finditer(text)][:8])
    return nid, rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(ROOT / "web3" / "data.json"))
    ap.add_argument("--out", default=str(ROOT / "data" / "site-checks.json"))
    ap.add_argument("--only", default=""); ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    D = json.loads(Path(a.data).read_text())
    nodes = [n for n in D["nodes"] if not n.get("legend") and n.get("lines")]
    if a.only: nodes = [n for n in nodes if n["id"] in a.only.split(",")]
    wd = wikidata_sites([n.get("q") for n in nodes])
    # DistroWatch lists each distribution's home page: by tree id, and by its page URL (cited by imported systems)
    dw_home = {}
    dwp = ROOT / "data" / "distrowatch.json"
    if dwp.exists():
        for r in json.loads(dwp.read_text()).get("entries", {}).values():
            if r.get("home"):
                dw_home[r["url"]] = r["home"]
                if r.get("tree_id"): dw_home[r["tree_id"]] = r["home"]
    todo = {}
    for n in nodes:
        url, how = n.get("web") or "", "data file"
        if not url and n.get("q") in wd: url, how = wd[n["q"]], "Wikidata"
        if not url:
            h = dw_home.get(n["id"]) or next((dw_home[s[1]] for s in n.get("src") or [] if s[1] in dw_home), "")
            if h: url, how = h, "DistroWatch"
        if not url: url, how = own_site_from_sources(n), "cited source"
        if url: todo[n["id"]] = (url, how)
    if a.limit: todo = dict(list(todo.items())[:a.limit])
    print(f"{len(nodes)} systems, {len(todo)} with an official website ({sum(1 for v in todo.values() if v[1] == 'Wikidata')} from Wikidata)")
    sites = {}
    with cf.ThreadPoolExecutor(24) as ex:
        for nid, rec in ex.map(lambda kv: read_site(kv[0], kv[1][0]), todo.items()):
            rec["from"] = todo[nid][1]; sites[nid] = rec
    old = {}
    if Path(a.out).exists() and (a.only or a.limit):
        old = json.loads(Path(a.out).read_text()).get("sites", {})
    old.update(sites)
    out = {"checked": TODAY.isoformat(), "how": "tools/verify_sites.py", "sites": dict(sorted(old.items()))}
    Path(a.out).parent.mkdir(exist_ok=True)
    Path(a.out).write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n")
    # what the build will make of it, as a report for the pull request
    dwp = ROOT / "data" / "distrowatch.json"
    load = lambda p: json.loads(p.read_text()) if p.exists() else None
    summary = site_checks.apply(json.loads(Path(a.data).read_text()), out, load(dwp), load(dwp.with_name("levenez.json")), load(dwp.with_name("epocalc.json")))
    rep = ROOT / "reports" / "site-checks.md"; rep.parent.mkdir(exist_ok=True)
    rep.write_text(site_checks.report(summary, out))
    print(rep.read_text()[:1500])


if __name__ == "__main__":
    main()
