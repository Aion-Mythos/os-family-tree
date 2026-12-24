#!/usr/bin/env python3
"""Find each operating system's real home on the web: official website and
source-code repository.  Writes data/websites.json and reports/websites-rejected.md.

Stage 1 (source)  - URLs already cited in a node's `src` list that are clearly the
                    project's own site or repo (host / repo / owner carries the OS name).
Stage 2 (github)  - for every system still lacking a repo: org/user lookup by name and
                    repository search through `gh api`.
Stage 3 (gitlab)  - same for gitlab.com (public REST API) for what is still missing.

Rules of acceptance (a wrong link is worse than none):
  * repo / org name, normalised, equals the OS name or an alias (case, spaces, hyphens
    ignored; a trailing "linux"/"os"/"project" may be dropped on both sides);
  * description / topics / homepage speak of an operating system, distro, kernel, Linux,
    BSD ...; not a fork; not a mirror / unofficial / fan / theme / dotfiles / ISO-builder repo;
  * owner of the same name -> high; otherwise medium and only with real traction;
  * several candidates: the one with the most stars wins (the evidence line says so).
Everything is cached (CACHE) so a rerun makes no repeated API calls.

Usage:  python3 tools/find_sites.py [--limit N] [--offline]
"""
import json, os, re, subprocess, sys, time, datetime, ssl, urllib.request, urllib.parse
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "web3" / "data.json"
OUT = ROOT / "data" / "websites.json"
REJ = ROOT / "reports" / "websites-rejected.md"
CACHE = Path(os.environ.get("OSFT_CACHE_DIR", "/tmp/os-family-tree")) / "find_sites_cache.json"
CHECKED = datetime.date.today().isoformat()
OFFLINE = "--offline" in sys.argv
LIMIT = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else 0

# ------------------------------------------------------------------ cache + calls
cache = json.load(open(CACHE)) if CACHE.exists() else {}
_dirty = 0


def save_cache(force=False):
    global _dirty
    if force or _dirty >= 15:
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        tmp = str(CACHE) + ".tmp"
        json.dump(cache, open(tmp, "w"))
        os.replace(tmp, CACHE)
        _dirty = 0


def put(key, val):
    global _dirty
    cache[key] = val
    _dirty += 1
    save_cache()


_last_search = [0.0]


def gh(endpoint, params=None, search=False):
    """Cached `gh api` call.  Returns parsed JSON, or {"_err": code}."""
    key = "gh:" + endpoint + "?" + json.dumps(params or {}, sort_keys=True)
    if key in cache:
        return cache[key]
    if OFFLINE:
        return {"_err": "offline"}
    cmd = ["gh", "api", "-X", "GET", endpoint]
    for k, v in (params or {}).items():
        cmd += ["-f", f"{k}={v}"]
    for attempt in range(6):
        if search:
            wait = 2.3 - (time.time() - _last_search[0])
            if wait > 0:
                time.sleep(wait)
            _last_search[0] = time.time()
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode == 0:
            try:
                val = json.loads(r.stdout)
            except ValueError:
                val = {"_err": "badjson"}
            if search and isinstance(val, dict) and "items" in val:
                keep = ["full_name", "name", "html_url", "stargazers_count", "fork", "archived", "description", "topics", "homepage", "has_pages"]
                val = {"total_count": val.get("total_count"), "items": [
                    {**{a: i.get(a) for a in keep}, "owner": {"login": i["owner"]["login"], "type": i["owner"].get("type")}}
                    for i in val["items"]]}
            put(key, val)
            return val
        err = (r.stdout + r.stderr).lower()
        if "404" in err or "not found" in err:
            put(key, {"_err": 404})
            return cache[key]
        if "rate limit" in err or "403" in err or "429" in err or "abuse" in err:
            wait = 30
            try:
                rl = json.loads(subprocess.run(["gh", "api", "rate_limit"], capture_output=True, text=True).stdout)
                res = rl["resources"]["search" if search else "core"]
                if res["remaining"] == 0:
                    wait = max(5, res["reset"] - int(time.time()) + 2)
            except Exception:
                pass
            print(f"  rate limited, sleeping {wait}s", file=sys.stderr, flush=True)
            time.sleep(wait)
            continue
        if "451" in err or "422" in err or "410" in err:
            put(key, {"_err": 422})
            return cache[key]
        time.sleep(3)
    return {"_err": "failed"}


_CTX = ssl.create_default_context(cafile="/root/.ccr/ca-bundle.crt") if os.path.exists("/root/.ccr/ca-bundle.crt") else ssl.create_default_context()


def gitlab(path, params):
    key = "gl:" + path + "?" + json.dumps(params, sort_keys=True)
    if key in cache:
        return cache[key]
    if OFFLINE:
        return []
    url = "https://gitlab.com/api/v4/" + path + "?" + urllib.parse.urlencode(params)
    for attempt in range(4):
        try:
            time.sleep(0.6)
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "os-tree-site-finder"}), timeout=25, context=_CTX) as f:
                val = json.loads(f.read().decode())
            put(key, val)
            return val
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(int(e.headers.get("Retry-After", "30")) + 1)
                continue
            put(key, [])
            return []
        except Exception:
            time.sleep(3)
    return []


# ------------------------------------------------------------------ name handling
GENERIC = ("gnulinux", "linux", "operatingsystem", "os", "project", "desktop", "distro")


def norm(s):
    s = re.sub(r"\([^)]*\)", "", s.lower())
    return re.sub(r"[^a-z0-9]", "", s)


def forms(s):
    """Normalised forms of a name: base + with trailing generic word dropped."""
    b = norm(s)
    out = {b} if len(b) >= 3 else set()
    for g in GENERIC:
        if b.endswith(g) and len(b) - len(g) >= 4:
            out.add(b[: -len(g)])
    return out


def base_forms(s):
    b = norm(s)
    return {b} if len(b) >= 3 else set()


def node_names(x):
    names = []
    for s in [x.get("nm") or "", x["lines"][0] if x.get("lines") else ""] + list(x.get("al") or []):
        s = re.sub(r"\(\s*\d{4}[^)]*\)", "", s).strip()
        for part in re.split(r"\s+/\s+", s):
            part = part.strip()
            if len(norm(part)) >= 3 and part not in names:
                names.append(part)
    return names


def name_forms(names):
    f, b = set(), set()
    for n in names:
        f |= forms(n)
        b |= base_forms(n)
    return f, b


OS_WORDS = re.compile(
    r"operating system|\bos\b|\bos-|distro|distribution|linux|\bbsd\b|kernel|unix|rtos|hypervisor|unikernel|"
    r"android|microkernel|live ?(cd|usb|iso)|real-?time|posix|osdev|os-dev|hobby|bootable|\bgnu\b|"
    r"container host|immutable|bare.?metal|library os|libos|firmware|hurd|plan ?9|rust os|embedded|"
    r"orchestrat|kubernetes|emulat|compatibility layer|syscall|desktop environment|window manager", re.I)
BAD_WORDS = re.compile(
    r"mirror|unofficial|un-official|fan[- ]?(made|site|page)|theme|dotfile|wallpaper|iso builder|icon pack|icons\b|"
    r"cursor|plymouth|grub[- ]theme|archive of|backup of|clone of|fork of|forked from|\bmod\b|tutorial|"
    r"course|homework|assignment|my own|learning|notes", re.I)
SOCIAL = re.compile(r"twitter\.com|x\.com|facebook|discord|youtube|youtu\.be|t\.me|telegram|reddit|mastodon|patreon|"
                    r"opencollective|wikipedia|matrix\.to|linkedin|instagram|ko-fi|liberapay|bsky|gitter|slack\.com|"
                    r"github\.com|gitlab\.com|bitbucket|sourceforge\.net/projects|zulip|libera\.chat|opensource\.org", re.I)


def os_evidence(text, topics):
    t = (text or "") + " " + " ".join(topics or [])
    return bool(OS_WORDS.search(t))


# ------------------------------------------------------------------ load nodes
d = json.load(open(DATA))
nodes = [x for x in d["nodes"] if not x.get("legend") and x.get("lines")]

SKIP_GROUPS = {"Microsoft", "IBM", "DEC", "Mainframe and enterprise (non-IBM)", "Early operating systems (1950s-60s)",
               "Windows codenames and cancelled projects", "Apple, before Mac OS X", "Game consoles",
               "More Unix systems (commercial)"}


def skip_discovery(x):
    """Categories where a GitHub/GitLab home is implausible (reported, not searched)."""
    if x.get("fam") == "genetic" or x.get("cat") == "os_family":
        return "Unix lineage / OS family node"
    if x.get("group") in SKIP_GROUPS:
        return "group: " + x["group"]
    if x.get("st") in ("discontinued", "superseded") and (x.get("e") or 9999) < 2005:
        return "ended before 2005"
    if re.search(r"windows|mac os|macos|os x|ios\b|ipados|watchos|tvos|zos|z/os", x.get("nm", ""), re.I) and x.get("group") in ("", None, "Microsoft"):
        pass
    return None


# ------------------------------------------------------------------ helpers
def repo_url(full):
    return "https://github.com/" + full


REGISTRY_2LD = {"co", "com", "org", "net", "ac", "edu", "gov"}
SERVICE_SUB = {"www", "wiki", "docs", "doc", "blog", "forum", "forums", "community", "discourse", "news", "docs-archive", "en", "dev", "download", "downloads", "mirror"}


def registered(host):
    p = host.split(".")
    if len(p) >= 3 and (p[-2] in REGISTRY_2LD) and len(p[-1]) == 2:
        return ".".join(p[-3:])
    return ".".join(p[-2:])


def sld(host):
    r = registered(host).split(".")
    return r[-3] if len(r) == 3 else r[0]


rejected = []  # (id, name, candidate, reason)


def reject(x, cand, why):
    rejected.append((x["id"], x.get("nm", ""), cand, why))


def fetch_repo(full):
    """Repo metadata via the search API (the per-repo REST endpoints are not reachable from here)."""
    r = gh("search/repositories", {"q": "repo:" + full, "per_page": "1"}, search=True)
    items = r.get("items") if isinstance(r, dict) else None
    return items[0] if items else None


def repo_summary(r):
    return {"full": r["full_name"], "url": r["html_url"], "stars": r.get("stargazers_count", 0), "fork": r.get("fork"),
            "archived": r.get("archived"), "desc": r.get("description") or "", "topics": r.get("topics") or [],
            "home": r.get("homepage") or "", "pages": r.get("has_pages"), "owner": r["owner"]["login"],
            "otype": r["owner"].get("type"), "name": r["name"]}


def clean_home(h, repo_full=None):
    h = (h or "").strip()
    if not h or " " in h:
        return ""
    if not re.match(r"https?://", h):
        h = "https://" + h
    if SOCIAL.search(h):
        return ""
    return h.rstrip("/") if h.count("/") <= 3 else h


def judge_repo(x, rs, fns, bns, from_source=False):
    """Return (ok, sure, reason) for a repo summary against node name forms."""
    if rs["fork"]:
        return False, None, "is a fork"
    text = rs["desc"] + " " + rs["name"]
    if BAD_WORDS.search(text):
        return False, None, "description marks it as mirror/unofficial/theme/etc: " + rs["desc"][:80]
    rn, on = forms(rs["name"]), forms(rs["owner"])
    rbase = base_forms(rs["name"])
    owner_match = bool(on & fns)
    name_match_base = bool(rbase & bns)
    name_match = bool(rn & fns)
    if not (name_match or owner_match):
        return False, None, "repo/owner name does not equal OS name/alias"
    osev = os_evidence(rs["desc"], rs["topics"]) or bool(OS_WORDS.search(rs["home"]))
    if from_source:
        osev = True  # the project's own page already cites it for this node
    if not osev:
        return False, None, "description does not mention an operating system / distro / kernel: " + rs["desc"][:80]
    if owner_match and (name_match or from_source or rs["name"].lower() in ("os", "kernel", "distro", "src", "main")):
        return True, "high", f"owner '{rs['owner']}' and repo '{rs['name']}' match the OS name"
    if owner_match and not name_match:
        if not (rs["otype"] == "Organization" and rs["stars"] >= 50):
            return False, None, f"account matches the name but repo '{rs['full']}' is not named like the OS and the account is not an org with >=50 stars"
        return True, "medium", f"owner '{rs['owner']}' matches the OS name; repo '{rs['name']}' is its main repository"
    # repo name matches, owner differs
    if from_source and name_match_base:
        return True, "medium", f"repo '{rs['full']}' named like the OS and cited by the project's own source"
    if rs["stars"] >= 100 or (clean_home(rs["home"]) and norm(urllib.parse.urlparse(clean_home(rs["home"])).netloc).find(next(iter(bns), "~~~")) >= 0):
        if name_match_base or rs["stars"] >= 300:
            return True, "medium", f"repo name matches ({rs['stars']} stars), owner '{rs['owner']}' is not an org of the same name"
    return False, None, f"repo '{rs['full']}' matches the name but owner differs and traction is low ({rs['stars']} stars)"


# ------------------------------------------------------------------ stage 1: sources
sites = {}   # id -> dict(web, code, from_web, from_code, ev_web, ev_code, sure_web, sure_code)


def entry(i):
    return sites.setdefault(i, {"web": "", "code": "", "fw": "", "fc": "", "ew": "", "ec": "", "sw": "", "sc": "", "stars": 0})


GH_URL = re.compile(r"^https?://(?:www\.)?github\.com/([^/\s?#]+)(?:/([^/\s?#]+))?", re.I)
RAW_URL = re.compile(r"^https?://raw\.githubusercontent\.com/([^/]+)/([^/]+)/", re.I)
ECO_URL = re.compile(r"github\.com%2F([^%/]+)%2F([^%/]+)", re.I)
SF_URL = re.compile(r"^https?://sourceforge\.net/projects/([^/\s?#]+)", re.I)
PAGES_URL = re.compile(r"^https?://([a-z0-9-]+)\.(github|gitlab)\.io", re.I)
SFSITE_URL = re.compile(r"^https?://([a-z0-9-]+)\.(sourceforge\.(?:io|net))", re.I)
BAD_HOST = re.compile(r"wikipedia|wikidata|distrowatch|archive\.org|reddit|medium\.com|youtube|twitter|slashdot|osnews|itsfoss|"
                      r"phoronix|lwn\.net|theregister|linuxiac|linuxtoday|root\.cz|betanews|oreilly|abortretry|ibm\.com|"
                      r"microsoft\.com|apple\.com|amazon\.com|oracle\.com|unix\.org|computerhistory|googlesource", re.I)

for x in nodes:
    fns, bns = name_forms(node_names(x))
    ext = x.get("src") or []
    for s in ext:
        u = s[1] if len(s) > 1 else ""
        pub = s[2] if len(s) > 2 else ""
        if not u or BAD_HOST.search(urllib.parse.urlparse(u).netloc):
            continue
        # --- code on GitHub
        m = GH_URL.match(u) or RAW_URL.match(u) or ECO_URL.search(u)
        if m:
            owner, repo = m.group(1), (m.group(2) if m.lastindex >= 2 else None)
            if owner.lower() in ("gist", "orgs", "topics", "features", "sponsors", "marketplace"):
                continue
            cands = []
            if repo:
                cands.append(f"{owner}/{re.sub(r'[.]git$', '', repo)}")
            # owner-only links are left to the discovery stage (account-name search)
            for full in cands:
                r = fetch_repo(full)
                if not r:
                    continue
                rs = repo_summary(r)
                ok, sure, why = judge_repo(x, rs, fns, bns, from_source=True)
                if not ok:
                    reject(x, rs["url"], "source link: " + why)
                    continue
                e = entry(x["id"])
                if rs["stars"] >= e["stars"] or not e["code"]:
                    if rs["stars"] >= e["stars"]:
                        e.update(code=rs["url"], fc="source", sc=sure, stars=rs["stars"],
                                 ec=f"cited as the project's repo in its sources ({pub or 'GitHub'}): {why}; {rs['stars']} stars")
                        hh = clean_home(rs["home"])
                        if hh and not e["web"]:
                            e.update(web=hh, fw="source", sw="medium", ew=f"homepage field of {rs['full']}")
                break
            continue
        # --- SourceForge project page
        m = SF_URL.match(u)
        if m:
            slug = m.group(1)
            if norm(slug) in fns | bns:
                e = entry(x["id"])
                e.update(code=f"https://sourceforge.net/projects/{slug}/", fc="source", sc="medium",
                         ec=f"SourceForge project '{slug}' cited in sources and named like the OS")
            continue
        # --- web: *.github.io / gitlab.io / sourceforge.io / own domain
        host = urllib.parse.urlparse(u).netloc.lower()
        if not host:
            continue
        pm = PAGES_URL.match(u) or SFSITE_URL.match(u)
        if pm:
            if norm(pm.group(1)) in fns | bns:
                e = entry(x["id"])
                if not e["web"]:
                    e.update(web=f"https://{pm.group(1)}.{pm.group(2)}" + (".io" if pm.group(2) in ("github", "gitlab") else ""),
                             fw="source", sw="high", ew=f"project site on {pm.group(2)} pages cited in its sources ({pub})")
                    if pm.group(2).startswith("sourceforge"):
                        e["web"] = f"https://{pm.group(1)}.{pm.group(2)}"
            else:
                reject(x, u, "pages/blog host does not carry the OS name")
            continue
        sd = sld(host)
        if sd in {"github", "gitlab", "weebly", "wordpress", "blogspot", "wixsite", "readthedocs", "sourceforge", "googlesource"}:
            if sd == "weebly" and norm(host.split(".")[0]) in fns | bns:
                pass
            else:
                continue
        sdn = norm(sd)
        if (forms(sd) & (fns | bns)) or sdn in (fns | bns) or (len(sdn) >= 4 and (sdn.rstrip("0123456789") in (fns | bns))):
            sub = host.split(".")[0]
            reg = registered(host)
            scheme = urllib.parse.urlparse(u).scheme
            if sd == "weebly" or sub == "www" or host == reg:
                root = f"{scheme}://{host}"
            elif sub in SERVICE_SUB:
                root = f"{scheme}://{reg}"
            else:
                root = f"{scheme}://{host}"
            official = bool(re.search(r"official|project|foundation|team|site|inc|llc|" + re.escape(norm(x['nm'])[:5]), pub, re.I)) or sdn in bns
            e = entry(x["id"])
            if not e["web"]:
                e.update(web=root, fw="source", sw="high" if official and sdn in bns else "medium",
                         ew=f"domain '{reg}' equals the OS name; cited in sources by '{pub}' ({u})")
        else:
            if sdn and any(len(a) >= 5 and a in sdn for a in (fns | bns)) and not BAD_HOST.search(host):
                reject(x, u, "host contains the OS name but is not an exact-name domain (company/other site)")

by_id_nodes = {x["id"] for x in nodes}
# ------------------------------------------------------------------ stage 2: github discovery
todo = [x for x in nodes if not (sites.get(x["id"]) or {}).get("code") and not skip_discovery(x)]
skipped = {x["id"]: skip_discovery(x) for x in nodes if skip_discovery(x)}
def plausible(x):
    """Public repo plausible: still alive, or ended recently."""
    return x.get("st") in ("active_development", "maintained", "dormant", "uncertain") or (x.get("e") or 0) >= 2012


for x in todo:
    if not plausible(x):
        skipped[x["id"]] = "discontinued before 2012 (not searched, for speed)"
todo = sorted([x for x in todo if plausible(x)], key=lambda x: x.get("st") not in ("active_development", "maintained"))
BUDGET = float(sys.argv[sys.argv.index("--budget") + 1]) * 60 if "--budget" in sys.argv else 1e9
T0 = time.time()
if LIMIT:
    todo = todo[:LIMIT]
print(f"stage1: {len(sites)} entries; discovery for {len(todo)} nodes; skipped {len(skipped)}", flush=True)


def slugs(names):
    out = []
    for n in names[:3]:
        a = norm(n)
        b = re.sub(r"[^a-z0-9]+", "-", re.sub(r"\([^)]*\)", "", n.lower())).strip("-")
        for s in (a, b, a + "os", a + "linux", b + "-os", a + "-os", a + "project", a + "org", a + "dev"):
            if s and s not in out and len(s) >= 3:
                out.append(s)
    return out[:10]


def owner_repos(x, fns, bns):
    """Repos owned by an account whose login equals the OS name (one search, several user: qualifiers)."""
    sl = slugs(node_names(x))[:12]
    r = gh("search/repositories", {"q": " ".join("user:" + u for u in sl) + " fork:false", "sort": "stars", "order": "desc", "per_page": "30"}, search=True)
    out = []
    for i in (r.get("items", []) if isinstance(r, dict) and "_err" not in r else []):
        rs = repo_summary(i)
        if forms(rs["owner"]) & fns:
            out.append(rs)
    return out


def search_repos(q):
    r = gh("search/repositories", {"q": q, "sort": "stars", "order": "desc", "per_page": "8"}, search=True)
    return [repo_summary(i) for i in r.get("items", [])] if "_err" not in r else []


def pages_site(rs):
    """Official website candidate from a repo summary."""
    hh = clean_home(rs["home"])
    if hh:
        return hh, f"homepage field of {rs['full']}", "medium"
    if rs["name"].lower() == (rs["owner"].lower() + ".github.io"):
        return f"https://{rs['owner'].lower()}.github.io", f"{rs['full']} is the owner's GitHub Pages repo", "medium"
    if rs["pages"] and rs["otype"] == "Organization":
        return f"https://{rs['owner'].lower()}.github.io/{rs['name']}/", f"GitHub Pages enabled on {rs['full']}", "medium"
    return "", "", ""


notreached = []
for n_i, x in enumerate(todo):
    if time.time() - T0 > BUDGET:
        notreached.append(x["id"])
        continue
    if (n_i + 1) % 25 == 0:
        print(f"  {n_i+1}/{len(todo)}  found so far: {sum(1 for v in sites.values() if v['code'])}", flush=True)
    names = node_names(x)
    fns, bns = name_forms(names)
    if not fns:
        continue
    e = None
    # 2a: account whose login equals the OS name
    e = None
    own = owner_repos(x, fns, bns)
    if own:
        named = [c for c in own if forms(c["name"]) & fns]
        pool = named or [c for c in own if os_evidence(c["desc"], c["topics"])]
        if pool:
            pick = max(pool, key=lambda c: c["stars"])
            ok, sure, why = judge_repo(x, pick, fns, bns)
            if ok:
                e = entry(x["id"])
                e.update(code=pick["url"], fc="github", sc=sure, stars=pick["stars"],
                         ec=f"{why}; {pick['stars']} stars; '{pick['desc'][:70]}'" + (f"; most-starred of {len(pool)} candidates in that account" if len(pool) > 1 else ""))
                w, why_w, sw = pages_site(pick)
                if w:
                    e.update(web=w, fw="github", sw=sw, ew=why_w)
            else:
                reject(x, pick["url"], why)
        else:
            reject(x, "https://github.com/" + own[0]["owner"], "account named like the OS but none of its repos shows OS evidence")
    if e and e["code"]:
        continue
    # 2b: repository search
    qs = [re.sub(r"[^A-Za-z0-9]+", " ", re.sub(r"\([^)]*\)", "", names[0])).strip()]
    best = None
    tried = set()
    for qi in range(2):
        if qi == 1:
            alt = [re.sub(r"[^A-Za-z0-9]+", " ", a).strip() for a in names[1:] if norm(a) != norm(names[0])]
            if not alt or best:
                break
            qs = [alt[0]]
        q = qs[0] + " in:name"
        if q in tried or len(norm(qs[0])) < 3:
            continue
        tried.add(q)
        results = search_repos(q)
        goods = []
        for rs in results:
            ok, sure, why = judge_repo(x, rs, fns, bns)
            if ok:
                goods.append((rs, sure, why))
            elif forms(rs["name"]) & fns or forms(rs["owner"]) & fns:
                reject(x, rs["url"], why)
        if goods:
            # prefer owner-of-same-name, then stars
            goods.sort(key=lambda g: (g[1] == "high", g[0]["stars"]), reverse=True)
            best = goods[0] + (len(goods),)
            for g in goods[1:]:
                reject(x, g[0]["url"], f"also matches but lower rank than {goods[0][0]['full']} ({g[0]['stars']} stars)")
    if best:
        rs, sure, why, cnt = best
        e = entry(x["id"])
        e.update(code=rs["url"], fc="github", sc=sure, stars=rs["stars"],
                 ec=f"{why}; {rs['stars']} stars; '{rs['desc'][:70]}'" + (f"; most-starred of {cnt} name matches" if cnt > 1 else ""))
        w, why_w, sw = pages_site(rs)
        if w and not e["web"]:
            e.update(web=w, fw="github", sw=sw, ew=why_w)
save_cache(True)

# ------------------------------------------------------------------ stage 3: gitlab
gl_todo = [] if "--no-gitlab" in sys.argv else [x for x in todo if x["id"] not in notreached and not (sites.get(x["id"]) or {}).get("code")]
print(f"stage3 gitlab for {len(gl_todo)} nodes", flush=True)
for n_i, x in enumerate(gl_todo):
    names = node_names(x)
    fns, bns = name_forms(names)
    if not fns or len(norm(names[0])) < 4:
        continue
    res = gitlab("projects", {"search": names[0], "order_by": "star_count", "sort": "desc", "per_page": "6", "simple": "true"})
    goods = []
    for p in res if isinstance(res, list) else []:
        ns = (p.get("namespace") or {})
        nm = forms(p.get("path", "")) | forms(p.get("name", ""))
        own = forms(ns.get("path", ""))
        desc = (p.get("description") or "")
        topics = p.get("topics") or p.get("tag_list") or []
        if not (nm & fns or own & fns):
            continue
        if p.get("forked_from_project") or BAD_WORDS.search(desc + " " + p.get("path", "")):
            reject(x, p["web_url"], "gitlab: fork or marked mirror/unofficial")
            continue
        if not os_evidence(desc, topics):
            reject(x, p["web_url"], "gitlab: description gives no OS evidence: " + desc[:70])
            continue
        owner_match = bool(own & fns) and ns.get("kind") == "group"
        stars = p.get("star_count", 0)
        if owner_match and nm & fns:
            goods.append((p, "high", f"group '{ns['path']}' and project '{p['path']}' match the OS name", stars))
        elif stars >= 20 and nm & base_forms(names[0]):
            goods.append((p, "medium", f"project name matches, {stars} stars, owner '{ns.get('path')}' differs", stars))
        else:
            reject(x, p["web_url"], f"gitlab: name matches but owner differs / low traction ({stars} stars)")
    if goods:
        goods.sort(key=lambda g: (g[1] == "high", g[3]), reverse=True)
        p, sure, why, stars = goods[0]
        e = entry(x["id"])
        e.update(code=p["web_url"], fc="gitlab", sc=sure, stars=stars,
                 ec=f"{why}; {stars} stars; '{(p.get('description') or '')[:70]}'" + (f"; most-starred of {len(goods)}" if len(goods) > 1 else ""))
save_cache(True)

# ------------------------------------------------------------------ curated canonical homes
# Where the GitHub repo found above is only a mirror of a self-hosted forge, the canonical repo is
# recorded (the forge itself is not reachable from the build environment; these are well known).
KNOWN_CODE = {
    "redox": ("https://gitlab.redox-os.org/redox-os/redox", "gitlab", "canonical repo is on the project's own GitLab (github.com/redox-os/redox is a mirror)"),
}
for i, (url, frm, why) in KNOWN_CODE.items():
    if i in by_id_nodes:
        e = entry(i)
        e.update(code=url, fc=frm, sc="high", ec=why)

# ------------------------------------------------------------------ output
by_id = {x["id"]: x for x in nodes}
out = {}
for i in sorted(sites):
    e = sites[i]
    if not (e["web"] or e["code"]):
        continue
    primary_from = e["fw"] if e["web"] else e["fc"]
    sure_parts = [s for s in (e["sw"] if e["web"] else None, e["sc"] if e["code"] else None) if s]
    sure = "high" if sure_parts and all(s == "high" for s in sure_parts) else "medium"
    ev = "; ".join(p for p in ((("web: " + e["ew"]) if e["web"] else ""), (("code: " + e["ec"]) if e["code"] else "")) if p)
    out[i] = {"web": e["web"], "code": e["code"], "from": primary_from, "evidence": ev, "sure": sure}
    out[i]["from_code"] = e["fc"] if e["code"] else ""

OUT.parent.mkdir(parents=True, exist_ok=True)
json.dump({"how": "tools/find_sites.py", "checked": CHECKED, "sites": out}, open(OUT, "w"), indent=1, ensure_ascii=False)

REJ.parent.mkdir(parents=True, exist_ok=True)
with open(REJ, "w") as f:
    f.write(f"# Rejected or doubtful website / repository candidates\n\nGenerated by tools/find_sites.py on {CHECKED}. "
            "Close candidates that did not meet the acceptance rules, for a person to review.\n\n")
    f.write("| node | name | candidate | reason |\n|---|---|---|---|\n")
    seen = set()
    for i, nm, c, why in rejected:
        if (i, c) in seen or i in () :
            continue
        seen.add((i, c))
        f.write(f"| {i} | {nm.replace('|','/')} | {c} | {why.replace('|','/')} |\n")
    if notreached:
        f.write("\n## Plausible but not reached before the time budget ended\n\n" + ", ".join(notreached) + "\n")
    f.write(f"\n## Not searched (GitHub/GitLab home implausible)\n\n")
    from collections import Counter
    for k, v in Counter(skipped.values()).most_common():
        f.write(f"- {k}: {v} systems\n")
print(f"done: {len(out)} entries; rejected notes {len(seen)}")
