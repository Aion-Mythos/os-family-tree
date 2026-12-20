#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Turn the three "missing from the tree" lists into audited-format records.

Reads   data/distrowatch.json, data/epocalc.json, data/levenez.json   (scraped by tools/distrowatch.py, epocalc.py, levenez.py)
        web3/data.json                                                  (the built tree, to see what is already in it)
Writes  data/os-family-tree-imported.txt                                (same format as the other data/*.txt files; build4.py reads it)

What it does
- merges the three lists into one set: the same system in two sources (same normalised name or alias) becomes one record
- skips what is already in the tree (tree_id set, or a whole-name or alias match), things that are not operating systems
  (applications, shells, SDKs, hardware, emulators) and version rows (they belong to their system)
- gives every new system a record with its sources, a low or medium confidence and audit "new"; nothing is marked verified
- links each system to the system it is "based on" (DistroWatch, Epocalc), when that name matches a system in the tree or in this import;
  names that match nothing become an open question (section G) on that system
- places systems by family: Linux distributions under their base's group (else "Independent Linux"), BSD and Unix systems in the BSD and
  Unix groups, everything else by platform and description in the closest existing group. No new top-level family is made.

  python3 tools/import_missing.py
"""
import html, json, re, sys, unicodedata
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import site_checks  # noqa: E402
from site_checks import norm, name_index, match_exact, DROP  # noqa: E402

TODAY = "2026-12-20"
OUT = ROOT / "data" / "os-family-tree-imported.txt"
NOTE = f"Imported from {{src}} on {TODAY}; not yet checked by a person."
LEV_URL = "https://www.levenez.com/unix/"
LINUX_GROUPS = {"Debian family", "Red Hat family", "Arch family", "Gentoo family", "SUSE family", "Slackware family",
                "Independent Linux", "Android family (Linux kernel, not GNU)", "Embedded and automotive Linux",
                "Container and immutable Linux", "Routers, media centres and retro gaming", "Early Linux distributions (1992-93)"}
UNIX_GROUP = "More Unix systems (commercial)"
NO_INHERIT = {"Not operating systems: compatibility layers, emulators, runtimes, Kubernetes", "Aion products"}
GROUP_FAM = {g: "linux" for g in LINUX_GROUPS}; GROUP_FAM[UNIX_GROUP] = "otherunix"

# DistroWatch spells some bases differently from the tree
DW_BASE_ALIAS = {"LFS": "Linux From Scratch", "Puppy": "Puppy Linux", "Scientific": "Scientific Linux", "elementary": "elementary OS",
                 "Red Hat": "Red Hat Linux", "Mint": "Linux Mint", "Ubuntu LTS": "Ubuntu", "KANOTIX": "Kanotix", "Rocky": "Rocky Linux",
                 "Damn Small": "Damn Small Linux", "Tiny Core": "Tiny Core Linux", "Void": "Void Linux", "Arch": "Arch Linux",
                 "KNOPPIX": "Knoppix", "Mandriva": "Mandriva Linux", "Peanut": "Peanut Linux", "Feather": "Feather Linux",
                 "Porteus": "Porteus", "Progeny": "Progeny Debian", "Caldera": "Caldera OpenLinux"}

# ---------------------------------------------------------------- what is not an operating system
OS_WORD = re.compile(r"operating system|\bOS\b|\bkernel|\bRTOS|\bmonitor\b|\bexecutive\b|distribution|\bUNIX\b|\bDOS\b", re.I)
NOT_OS = re.compile(r"\b(emulator|emulation|window manager|desktop environment|SDK\b|software development kit|programming language|compiler|"
                    r"interpreter|toolkit|web browser|office suite|word processor|spreadsheet|middleware|simulator|file manager|"
                    r"text editor|package manager|calculator|build automation|software framework|software frameworks|programming environment)\b", re.I)
HARDWARE = re.compile(r"^(?:\w+[- ])?(computer system|computer|minicomputer|mainframe|microcomputer|workstation|video game console|calculator|"
                      r"processor|board|chip)\b", re.I)
DENY = {  # Epocalc rows read by hand: not operating systems
    "croquet": "SDK for virtual worlds", "htcondor": "batch-computing software", "kithara rts": "real-time extension for Windows",
    "lisa workshop": "program development environment", "microsoft invisible computing mmlite": "toolkit", "openembedded": "build framework",
    "qp": "software framework", "mzscheme": "programming-language implementation", "xenomai": "real-time framework for Linux",
    "ibm 360 30 os": "virtual machine, not a system", "hp 1000 rte": "computer line", "xts 300": "product line",
    "macworks": "emulation program", "multipop": "language runtime", "cosmos 1": "toolkit for building systems", "fox": "language project",
    "ml os": "language experiment", "wisdom": "shell", "plurix": "language environment",
}
NOISE = re.compile(r"^(<!--|\W+$|.{0,1}$)")


def fix_mojibake(s):
    try: return s.encode("cp1252").decode("utf-8")
    except Exception: return s


def ascii_slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    parts = re.findall(r"[A-Za-z0-9]+", s)
    return "".join(p[:1].upper() + p[1:] for p in parts)[:28]


def short(k): return " ".join(w for w in k.split() if w not in DROP)


def year_of(date): return int(date[:4]) if date and re.match(r"\d{4}", date) else 0


# ---------------------------------------------------------------- load
D = json.loads((ROOT / "web3" / "data.json").read_text())
# Running again after a build must give the same answer: systems this script imported earlier are not "in the tree" yet.
MINE = set(re.findall(r'"id": "(n_i[^"]+)"', OUT.read_text())) if OUT.exists() else set()
MINE |= {n["id"] for n in D["nodes"] if (n.get("no") or "").startswith("Imported from")}   # also from an older build of this file
D["nodes"] = [n for n in D["nodes"] if n["id"] not in MINE]
D["edges"] = [e for e in D["edges"] if e["t"] not in MINE and e["h"] not in MINE]
tree_nodes = [n for n in D["nodes"] if not n.get("legend") and n.get("lines")]
tree_ids = {n["id"] for n in D["nodes"]}
by_id = {n["id"]: n for n in tree_nodes}
def name_index2(nodes):
    """Like site_checks.name_index, but a system's own name wins over another system's alias ("Fedora" is Fedora, not Fedora Kinoite's alias)."""
    out = {}
    for pass_ in (0, 1):
        for n in nodes:
            names = [n["lines"][0], n.get("nm")] if pass_ == 0 else [n.get("wk"), *(n.get("al") or [])]
            for nm in names:
                k = norm(nm)
                if not k: continue
                out.setdefault(k, n["id"])
                sk = short(k)
                if sk and sk != k and len(sk) > 2: out.setdefault(sk, n["id"])
    return out


idx = name_index2(tree_nodes)
DW = json.loads((ROOT / "data/distrowatch.json").read_text())["entries"]
EP = json.loads((ROOT / "data/epocalc.json").read_text())["entries"]
COUNTRIES = {v["country"] for v in EP.values() if v.get("country")}
for v in EP.values():      # the scraper splits "company, country" at the last comma; a bare country ends up in "developer"
    if v.get("developer") in COUNTRIES:
        if not v.get("country"): v["country"] = v["developer"]
        v["developer"] = ""
LV = json.loads((ROOT / "data/levenez.json").read_text())["entries"]
skipped = Counter()
skip_examples = defaultdict(list)


def skip(reason, name):
    skipped[reason] += 1
    if len(skip_examples[reason]) < 6: skip_examples[reason].append(name)


def in_tree(name, aliases=()):
    for nm in [name, *aliases]:
        hit = match_exact(nm, idx)
        if hit: return hit
    return None


# ---------------------------------------------------------------- candidates, one per source row
cands = []   # {"src": "dw"|"ep"|"lv", "key": slug, "name", "aliases", "e": entry}
for slug, v in DW.items():
    name = html.unescape(v["name"]).strip()
    if v.get("tree_id"): skip("DistroWatch: already in the tree (tree_id)", name); continue
    if v.get("os_type") not in ("Linux", "BSD", "BSD , Linux", "Solaris"): skip(f"DistroWatch: not an operating system (os_type {v.get('os_type')})", name); continue
    if in_tree(name): skip("DistroWatch: whole-name match to a system in the tree", name); continue
    cands.append({"src": "dw", "key": slug, "name": name, "disp": name, "aliases": [], "e": v})

EP_BASE_VER = re.compile(r"\s+v?\d+(?:\.\d+)*[a-z]?$")
ep_names = {norm(v["name"]) for v in EP.values()}
for key, v in EP.items():
    name = v["name"].strip(); d = v.get("description", "")
    if v.get("tree_id"): skip("Epocalc: already in the tree (tree_id)", name); continue
    if v.get("is_version"): skip("Epocalc: version row (belongs to its system)", name); continue
    if NOISE.match(name) or name.startswith("_"): skip("Epocalc: empty or malformed name", name); continue
    if norm(name) in DENY: skip("Epocalc: not an operating system (" + DENY[norm(name)] + ")", name); continue
    if (NOT_OS.search(d) or HARDWARE.search(d)) and not OS_WORD.search(d) and norm(name) not in ("osd xc", "sms2"): skip("Epocalc: not an operating system (application, shell, toolkit or hardware)", name); continue
    if re.match(r"(?i)see\s", d) and (match_exact(re.sub(r"(?i)^see\s+", "", d).rstrip("."), idx) or in_tree(name)): skip("Epocalc: pointer to another system", name); continue
    hom = re.match(r"^(.*\S)\s+\((\d+)\)$", name)
    if hom:
        base, n = hom.group(1), int(hom.group(2))
        if n == 1 and in_tree(base): skip("Epocalc: first homonym of a system already in the tree", name); continue
    elif in_tree(name): skip("Epocalc: whole-name match to a system in the tree", name); continue
    vm = EP_BASE_VER.search(name)
    if vm and len(name[:vm.start()]) >= 3 and (in_tree(name[:vm.start()]) or norm(name[:vm.start()]) in ep_names - {norm(name)}):
        skip("Epocalc: version of a system (name ends in a version number)", name); continue
    cands.append({"src": "ep", "key": key, "name": name, "disp": re.sub(r"\s+\(\d+\)$", "", name), "aliases": [], "e": v})

for key, v in LV.items():
    name = fix_mojibake(html.unescape(v["name"])).strip()
    if v.get("tree_id"): skip("Lévénez: already in the tree (tree_id)", name); continue
    if NOISE.match(name) or not re.match(r"^[A-Za-z0-9]", name) or len(name) < 2 or "Ð" in name: skip("Lévénez: malformed name", name); continue
    al = [fix_mojibake(a) for a in v.get("aka") or []]
    if in_tree(name, al): skip("Lévénez: whole-name match to a system in the tree", name); continue
    cands.append({"src": "lv", "key": key, "name": name, "disp": name, "aliases": al, "e": v})

# ---------------------------------------------------------------- umbrella names: the tree splits some lines by version
GENERIC = {"inc", "corp", "systems", "system", "computer", "computers", "university", "software", "corporation", "company", "group", "labs", "research"}
def words(s): return {w for w in re.findall(r"[a-z]{3,}", (s or "").lower())} - GENERIC
prefixed = defaultdict(list)       # first-token prefixes of the tree's names -> nodes
for n in tree_nodes:
    toks = norm(n["lines"][0]).split()
    for L in range(1, len(toks)): prefixed[" ".join(toks[:L])].append(n)
umbrella_dropped = []
keep = []
for c in cands:
    k = norm(c["disp"])
    fam = defaultdict(list)
    for n in prefixed.get(k, []): fam[n["fam"]].append(n)
    hit = next((v for v in fam.values() if len(v) >= 2), None)
    if not hit and len(k.split()) >= 2 and c["src"] != "dw":    # "Windows Server": a product line inside a family the tree already splits by version (10+ systems under its first word)
        big = [v for v in ((prefixed.get(k.split()[0]) or []),) if len(v) >= 10 and len({n["fam"] for n in v}) == 1]
        hit = big[0] if big else None
    if hit and c["src"] == "lv" and len(k) < 3: hit = None
    if hit and c["disp"] != c["name"]:      # "DOS (3)" is a homonym, not an umbrella: drop it only if the tree already has numbered homonyms of the same name
        hit = [n for n in hit if re.match(re.escape(k) + r" \d+$", norm(n["lines"][0]))]
        hit = hit if len(hit) >= 1 and norm(c["name"]) in {norm(n["lines"][0]) for n in hit} else None
    if hit and c["src"] != "dw":
        cdev = words(c["e"].get("developer"))
        tdev = [words(n.get("dv")) for n in hit]
        if cdev and all(td and not (td & cdev) for td in tdev):     # a different company's system with the same name
            hit = None
    if hit and c["src"] != "dw":
        umbrella_dropped.append((c["name"], c["src"], len(hit), hit[0]["lines"][0]))
        skip("umbrella name: the tree already has the versions of this system (name is the common prefix of 2+ tree systems)", c["name"]); continue
    keep.append(c)
cands = keep

# ---------------------------------------------------------------- merge the same system across sources
parent_of = list(range(len(cands)))
def find(i):
    while parent_of[i] != i: parent_of[i] = parent_of[parent_of[i]]; i = parent_of[i]
    return i
seen = {}
merged_pairs = Counter()
for i, c in enumerate(cands):
    for nm in [c["name"], *c["aliases"]]:
        k = norm(nm)
        for kk in {k, short(k)}:
            if len(kk) < 3: continue
            j = seen.get((kk))
            if j is None: seen[kk] = i
            elif cands[j]["src"] != c["src"] and find(j) != find(i):
                parent_of[find(i)] = find(j); merged_pairs[tuple(sorted((cands[j]["src"], c["src"])))] += 1
groups = defaultdict(list)
for i, c in enumerate(cands): groups[find(i)].append(c)

# ---------------------------------------------------------------- build one system per group
SRCNAME = {"dw": "DistroWatch", "ep": "Epocalc", "lv": "Lévénez Unix History"}
systems = []
for members in groups.values():
    members.sort(key=lambda c: ("dw", "ep", "lv").index(c["src"]))
    s = {"members": members, "src": {c["src"]: c for c in members}}
    s["name"] = members[0]["disp"]; s["raw"] = members[0]["name"]     # ids keep the "(2)" so they stay unique and stable
    s["homonym"] = any(c["disp"] != c["name"] for c in members)
    s["aliases"] = []
    for c in members:
        for a in [c["disp"], *c["aliases"]]:
            if a.lower() != s["name"].lower() and a not in s["aliases"]: s["aliases"].append(a)
    systems.append(s)

used_ids = set(tree_ids)
for f in (ROOT / "data").glob("*.txt"):
    if f.resolve() == OUT.resolve(): continue
    used_ids.update(re.findall(r'"id": "([^"]+)"', f.read_text()))
systems.sort(key=lambda s: norm(s["raw"]))
for s in systems:
    base = "n_i" + (ascii_slug(s["raw"]) or "System")
    i, n = base, 2
    while i in used_ids or i.lower() in {u.lower() for u in ()}: i = f"{base}{n}"; n += 1
    used_ids.add(i); s["id"] = i


# ---------------------------------------------------------------- fields from the sources
def kernel_of(s, text):
    if "dw" in s["src"]: return "monolithic", "m"
    if re.search(r"microkernel|nanokernel|separation kernel", text, re.I): return "microkernel", "u"
    if re.search(r"hypervisor|virtual machine monitor", text, re.I): return "hypervisor", "v"
    if re.search(r"unikernel|library os", text, re.I): return "unikernel", "l"
    if re.search(r"exokernel", text, re.I): return "exokernel", "l"
    if re.search(r"\bunix|\bbsd\b|linux", text, re.I): return "monolithic", "m"
    if re.search(r"real[- ]?time|rtos|embedded|monitor|batch|\bdos\b|executive|cp/m|single", text, re.I): return "simple_executive", "s"
    return "unknown", "s"


def category_of(s, text):
    if "dw" in s["src"]: return "distribution"
    if re.search(r"hypervisor|virtual machine monitor", text, re.I): return "hypervisor"
    if re.search(r"unikernel|library os", text, re.I): return "unikernel_library_os"
    if re.search(r"network operating|router", text, re.I): return "network_os"
    if re.search(r"distribution", text, re.I) and "ep" in s["src"] and re.search(r"linux|bsd", text, re.I): return "distribution"
    if re.search(r"research|experimental|university|academic", text, re.I): return "research_os"
    return "operating_system"


YEAR_KIND = {"": "release", "circa": "first_use", "decade": "first_use", "or earlier": "first_use", "or later": "first_use", "approximate": "first_use"}
for s in systems:
    dw, ep, lv = (s["src"].get(k) for k in ("dw", "ep", "lv"))
    text = " ".join(filter(None, [ep["e"].get("description", "") + " " + ep["e"].get("platform", "") if ep else "", " ".join(dw["e"]["based_on"]) if dw else ""]))
    s["text"] = text
    cand_years = []
    if dw and year_of(dw["e"].get("first_date")): cand_years.append((year_of(dw["e"]["first_date"]), "first_seen", "DistroWatch"))
    if ep and ep["e"]["dates"] and ep["e"]["dates"][0]:
        note = ep["e"].get("year_note", "")
        cand_years.append((ep["e"]["dates"][0], "first_use" if note else "release", "Epocalc" + (f" ({note})" if note else "")))
    cand_years.sort()
    s["y"], s["ykind"], s["ysrc"] = cand_years[0] if cand_years else (0, "unknown", "")
    s["yextra"] = "; ".join(f"{src} says {y}" for y, _, src in cand_years[1:])
    if dw:
        st = dw["e"].get("status")
        s["status"] = {"Active": "active_development", "Dormant": "dormant", "Discontinued": "discontinued"}.get(st, "uncertain")
    else: s["status"] = "uncertain"
    s["eykind"] = {"active_development": "ongoing", "discontinued": "discontinued"}.get(s["status"], "unknown")
    s["kt"], s["k"] = kernel_of(s, text)
    s["cat"] = category_of(s, text)
    s["dev"] = (ep["e"].get("developer") or "unknown") if ep else "unknown"
    s["conf"] = "medium" if len(s["src"]) >= 2 else "low"
    s["indep"] = bool(dw and dw["e"].get("independent")) or bool(dw and not dw["e"]["based_on"])

# ---------------------------------------------------------------- parents
cand_idx = {}
for s in systems:
    for nm in [s["name"], *s["aliases"]]:
        k = norm(nm)
        for kk in {k, short(k)}:
            if len(kk) > 2: cand_idx.setdefault(kk, s["id"])
by_new = {s["id"]: s for s in systems}


REPOINT = {"android": "android"}     # dropped umbrella name -> the tree system that stands for it


def resolve(phrase, self_id):
    """Phrase -> id of a system in the tree or in this import (whole-name match only)."""
    p = phrase.strip().strip(".")
    tries = [p, DW_BASE_ALIAS.get(p), re.sub(r"(?i)^(?:an?|the|some)\s+", "", p)]
    if norm(p) in REPOINT and REPOINT[norm(p)] in tree_ids: return REPOINT[norm(p)]   # an umbrella name that was dropped as a duplicate
    q = tries[2]
    tries += [re.sub(r"(?i)\s+(operating system|os|kernel|core|distribution|distro)$", "", q), q + " Linux", re.sub(r"\s+v?\d+(?:\.\d+)*$", "", q)]
    for t in tries:
        if not t: continue
        hit = match_exact(t, idx) or match_exact(t, cand_idx)
        if hit and hit != self_id: return hit
    return None


children = defaultdict(set)
for e in D["edges"]:
    if not e.get("lg"): children[e["t"]].add(e["h"])


def reaches(a, b):
    stack, seen_ = [a], set()
    while stack:
        x = stack.pop()
        if x == b: return True
        if x in seen_: continue
        seen_.add(x); stack.extend(children.get(x, ()))
    return False


edges = {}      # (t, h) -> edge dict
noise = []
unresolved = []  # (system id, [phrases], source)
cycle_skips = 0
for s in systems:
    found = []
    for key, tag in (("dw", "DistroWatch"), ("ep", "Epocalc")):
        c = s["src"].get(key)
        if not c: continue
        bad = []
        for ph in c["e"].get("based_on") or []:
            pid = resolve(ph, s["id"])
            if not pid:
                if key == "ep" and not re.match(r"(?:(?:an?|the|some|discontinued)\s+)?[A-Z0-9]", ph) or len(ph.split()) > 5: noise.append(ph)   # a description fragment, not a name
                else: bad.append(ph)
                continue
            found.append((pid, ph, tag, c))
        if bad: unresolved.append((s["id"], bad, tag))
    for pid, ph, tag, c in found:
        if reaches(s["id"], pid):
            cycle_skips += 1; continue
        e = edges.get((pid, s["id"]))
        src = {"url": c["e"].get("url") or "", "title": f"{tag}: {c['name']}", "publisher": tag, "date": TODAY,
               "supports": f"{tag} lists '{ph}' as the system it is based on"}
        if e is None:
            edges[(pid, s["id"])] = e = {"t": pid, "h": s["id"], "k": "based", "origin": "new", "verdict": "new", "sources": [],
                                          "notes": f"Imported from {tag} on {TODAY}; not yet checked by a person.", "confidence": "medium" if tag == "DistroWatch" else "low"}
            children[pid].add(s["id"])
        if all(x["publisher"] != tag for x in e["sources"]): e["sources"].append(src)
        if tag == "DistroWatch": e["confidence"] = "medium"
    s["parents"] = [t for (t, h) in edges if h == s["id"]]

# ---------------------------------------------------------------- family placement
PLACE = [  # (regex on description, group, fam, why)
    (r"\bbsd\b", "", "bsd", "BSD in the description"),
    (r"\bunix\b|unix-like|\bsystem v\b|posix|\bsvr4\b|\bxenix\b", UNIX_GROUP, "otherunix", "Unix in the description"),
    (r"\bibm\b|system/3[67]|\bas/400\b|s/360|s/370|\bos/390\b", "IBM", "other", "IBM in the description", r"\bibm\b|international business machines"),
    (r"\bdec\b|digital equipment|pdp-?\d|\bvax\b|alpha axp", "DEC", "other", "DEC in the description", r"\bdec\b|digital equipment"),
    (r"microsoft|\bwindows\b|ms-dos", "Microsoft", "other", "Microsoft in the description", r"microsoft"),
    (r"\bapple\b|macintosh|\blisa\b", "Apple, before Mac OS X", "other", "Apple in the description", r"\bapple\b"),
    (r"console|playstation|\bxbox\b|nintendo|\bsega\b", "Game consoles", "other", "game console"),
    (r"mobile|phone|smartphone|\bpda\b|tablet|handheld|symbian|\bpalm\b", "Mobile", "other", "mobile or handheld"),
    (r"hypervisor|virtual machine monitor", "Hypervisors and virtualization", "other", "hypervisor"),
    (r"microkernel|nanokernel|separation kernel|\bl4\b|exokernel", "Microkernels and separation kernels", "other", "microkernel"),
    (r"unikernel|library os", "Unikernels and library OSes", "other", "unikernel or library OS"),
    (r"teaching|educational|education|didactic|students|toy os", "Teaching operating systems", "other", "teaching system"),
    (r"real[- ]?time|rtos|embedded|microcontroller|automotive|avionic|firmware|\bcortex\b|\barm\d", "Real-time and embedded", "other", "real-time or embedded"),
    (r"network operating|distributed|router|switch|cluster|grid", "Network and distributed", "other", "network or distributed"),
]
COMPANY = {"IBM": r"\bibm\b|international business machines", "DEC": r"\bdec\b|digital equipment", "Microsoft": r"microsoft", "Apple, before Mac OS X": r"\bapple\b"}
EARLY = "Early operating systems (1950s-60s)"
PLACE2 = [
    (r"mainframe|minicomputer|burroughs|univac|control data|\bcdc\b|honeywell|general electric|fujitsu|hitachi|\bnec\b|\bicl\b|siemens|tandem|data general|unisys|soviet|ussr|sperry|\bbull\b|\bprime\b|\bwang\b|hewlett|\bhp-?\d|batch|timesharing|time-sharing|\bhitac\b|toshiba|olivetti|ferranti|elliott|english electric",
     "Mainframe and enterprise (non-IBM)", "other", "mainframe or minicomputer system"),
    (r"\bdos\b|cp/m|home computer|personal computer|atari|amiga|commodore|\bzx\b|trs-80|\bx86\b|ia-32|\bpc\b|8-bit|16-bit|bk-0010|\bmsx\b|acorn|\bbbc\b|apple ii|pentium|i386",
     "Other personal-computer systems", "other", "personal-computer system"),
    (r"research|experimental|university|project|academic|kernel", "Research and experimental", "other", "research or experimental project"),
]


def place(s):
    ids = s["parents"]
    ep, dw, lv = (s["src"].get(k) for k in ("ep", "dw", "lv"))
    # a Linux or BSD distribution follows its base's family
    if dw:
        osn = dw["e"]["os_type"]
        pars = [p for p in ids if p in by_id or p in by_new]
        if osn == "Linux":
            for p in reversed(pars):
                g = (by_id[p]["group"] if p in by_id else by_new[p].get("group"))
                if g in LINUX_GROUPS: return g, "linux", f"based on {s['_pn'][p]} (its group)"
            return "Independent Linux", "linux", ("no base listed by DistroWatch" if not dw["e"]["based_on"] else "its base is not in the tree yet") + "; placed in the independent-Linux group"
        if osn.startswith("BSD"):
            return "", "bsd", "BSD system, placed with the BSD family"
        return "", next((by_id[p]["fam"] for p in pars if p in by_id and by_id[p].get("group") == ""), "otherunix"), "Solaris system, placed with the Unix family"
    if lv and not ep:
        n = lv["name"]
        if re.search(r"bsd", n, re.I): return UNIX_GROUP, "bsd", "Unix History lists it among the BSD systems (name); no parent known, placed in the closest Unix group"
        return UNIX_GROUP, "otherunix", "Unix History lists it as a Unix system; no parent known, placed in the closest Unix group"
    text = (ep["e"]["description"] + " " + ep["e"]["platform"] + " " + ep["e"]["developer"] + " " + ep["e"]["name"]).lower() if ep else ""
    devtext = (ep["e"]["developer"] + " " + ep["e"]["name"]).lower() if ep else ""
    for p in ids:
        if p in by_id:
            g, f = by_id[p]["group"], by_id[p]["fam"]
        else:
            g, f = by_new[p].get("group"), by_new[p].get("fam")
        if g is None or g in NO_INHERIT: continue
        if g in COMPANY and not re.search(COMPANY[g], devtext): continue    # a Microsoft-based system is not a Microsoft system
        if g == "" and f in ("genetic", "otherunix"): return UNIX_GROUP, "otherunix", f"based on {s['_pn'][p]}; placed in the closest Unix group"
        if f == "yours": continue
        return g, f, f"based on {s['_pn'][p]} (its group)"
    if re.search(r"linux", text) and ep and re.search(r"distribution|based on|linux-based", text): return "Independent Linux", "linux", "Linux system with no known base; placed in the independent-Linux group"
    if ep and norm(ep["name"]) == "versados": return "Real-time and embedded", "other", "Motorola real-time system (checked by hand); closest existing group"
    for rx, g, f, why, *need in PLACE:
        if need and not re.search(need[0], devtext): continue      # a company group needs the company as developer, not just a mention
        if re.search(rx, text): return g, f, f"{why}; closest existing group"
    if s["y"] and s["y"] <= 1969: return EARLY, "other", "first year 1969 or earlier; closest existing group"
    for rx, g, f, why in PLACE2:
        if re.search(rx, text): return g, f, f"{why}; closest existing group"
    return ("Mainframe and enterprise (non-IBM)" if 0 < s["y"] <= 1990 else "Research and experimental"), "other", "nothing in the description points to a group; placed by era in the closest existing group"


for s in systems:
    s["_pn"] = {p: (re.sub(r"\s*\(\d{4}[^)]*\)\s*$", "", by_id[p].get("nm") or by_id[p]["lines"][0]) if p in by_id else by_new[p]["name"]) for p in s["parents"]}
# parents inside the import first, so that a child can follow its parent's group
order, done = [], set()
def visit(s, stack=()):
    if s["id"] in done or s["id"] in stack: return
    for p in s["parents"]:
        if p in by_new: visit(by_new[p], stack + (s["id"],))
    done.add(s["id"]); order.append(s)
for s in systems: visit(s)
for s in order:
    s["group"], s["fam"], s["why"] = place(s)
    # a system with no group box stays in the top level only if it joins a sub-family box (a parent that has one); else the closest Unix group
    if s["group"] == "" and not any(by_id.get(p, {}).get("sub") for p in s["parents"]):
        s["group"] = UNIX_GROUP; s["why"] += "; no sub-family box to join, so placed in the closest Unix group"

# ---------------------------------------------------------------- records
GENERIC_DESC = re.compile(r"^(?:(?:real[- ]time|disk|batch|timesharing|time-sharing|multi\w*|general[- ]purpose|network|distributed|mobile|embedded|small|simple|early)\s+)*(?:operating system|os|rtos|kernel|system)\.?$", re.I)
def sub_line(s, limit=40):
    """Short second line that tells same-name systems apart: the name's expansion, then platform, then company."""
    ep = s["src"].get("ep")
    if not ep: return ""
    e = ep["e"]; parts = []
    first = re.split(r"(?<=[a-z0-9)])\.\s", e["description"].strip())[0].rstrip(".")
    if 0 < len(first) <= limit and re.match(r"^[A-Z]", first) and len(first.split()) >= 2 and all(w[:1].isupper() or w.lower() in ("of", "and", "for", "the", "a", "in", "on", "to") for w in first.split()) and not GENERIC_DESC.match(first):
        parts.append(first)
    plat = e["platform"].split(",")[0].strip()
    if plat: parts.append(plat)
    if e["developer"]: parts.append(e["developer"])
    out = ""
    for x in parts:
        cand = f"{out}, {x}" if out else x
        if len(cand) <= limit: out = cand
        elif not out: out = x[:limit - 1].rstrip() + "…"
    return out or first[:limit - 1].rstrip() + ("…" if len(first) >= limit else "")


_cnt = Counter(norm(s["name"]) for s in systems)
DUP_NAMES = {s["name"] for s in systems if s["homonym"] or _cnt[norm(s["name"])] > 1 or match_exact(s["name"], idx)}


def record(s):
    dw, ep, lv = (s["src"].get(k) for k in ("dw", "ep", "lv"))
    used = [SRCNAME[k] for k in ("dw", "ep", "lv") if k in s["src"]]
    src, notes = [], []
    if dw:
        e = dw["e"]
        src.append({"url": e["url"], "title": f"DistroWatch: {dw['name']}", "publisher": "DistroWatch", "date": TODAY,
                    "supports": f"listed as a {e['os_type']} distribution; status {e['status']}; based on {', '.join(e['based_on']) or 'nothing (independent)'}; earliest date on the page {e['first_date'] or 'unknown'}"})
        notes.append(f"DistroWatch: origin {e['origin'] or 'unknown'}; {re.sub(r' Release Model.*$', '', e['category']).strip() or 'no category'}.")
    if ep:
        e = ep["e"]
        yr = f"{e['dates'][0]}" + (f" ({e['year_note']})" if e.get("year_note") else "") if e["dates"] and e["dates"][0] else "year unknown"
        src.append({"url": e["url"], "title": f"Epocalc: {ep['name']}", "publisher": "Epocalc", "date": TODAY,
                    "supports": f"listed in the Epocalc Operating Systems Database; {yr}; platform {e['platform'] or 'not stated'}; developer {e['developer'] or 'not stated'}" + (f"; country {e['country']}" if e.get("country") else "") + f"; \"{e['description'][:200]}\""})
        notes.append(f"Epocalc: {e['description'][:240]}" + (f" Country: {e['country']}." if e.get("country") else ""))
    if lv:
        src.append({"url": lv["e"].get("url") or LEV_URL, "title": f"Unix History: {lv['name']}", "publisher": "Éric Lévénez, Unix History", "date": TODAY,
                    "supports": "named in the Unix history chart or its lists; the chart gives no dates or parents here"})
    note = NOTE.format(src="/".join(used).replace("Lévénez Unix History", "Lévénez"))
    placed = f"Placement: {s['why']}."
    extra = [n for n in notes if n]
    if s["yextra"]: extra.append("Other first-year claim: " + s["yextra"] + ".")
    if s["y"]: extra.append(f"First year {s['y']} is from {s['ysrc']}" + (" (the earliest date on its DistroWatch page, not necessarily its first release)." if s["ykind"] == "first_seen" else "."))
    label = [f"{s['name']} ({s['y']})" if s["y"] else s["name"]]
    if s["name"] in DUP_NAMES and sub_line(s): label.append(sub_line(s))
    return {
        "id": s["id"], "lines": label, "fam": s["fam"], "group": s["group"], "indep": s["indep"], "url": "",
        "y": s["y"], "ys": 0, "e": 0, "es": 0, "k": s["k"],
        "name": s["name"], "aliases": s["aliases"], "developer": s["dev"], "category": s["cat"], "kernel_type": s["kt"],
        "first_year": s["y"] or None, "first_year_kind": s["ykind"], "end_year": None, "end_year_kind": s["eykind"],
        "status": s["status"], "audit": "new", "confidence": s["conf"],
        "notes": " ".join([note, placed, *extra]), "sources": src, "audit_batch": 4, "corrections": []}


nodes = sorted((record(s) for s in systems), key=lambda r: r["id"])
elist = sorted(edges.values(), key=lambda e: (e["t"], e["h"]))
# every endpoint must exist
ok = tree_ids | {n["id"] for n in nodes}
assert all(e["t"] in ok and e["h"] in ok for e in elist)

G = []
for sid, phr, tag in sorted(unresolved):
    n = by_new[sid]
    G.append(f"  G{len(G) + 1}. [{sid}] Which system is {n['name']} based on? {tag} names {', '.join(repr(p) for p in phr)}, which matches no system in the tree or in this import. "
             f"Evidence: {tag} page for {n['name']}; not yet checked by a person.")

summary = Counter(); by_src = Counter(); by_status = Counter(); by_fam = Counter(); by_group = Counter()
for s in systems:
    by_src["+".join(sorted(s["src"]))] += 1; by_status[s["status"]] += 1; by_fam[s["fam"]] += 1; by_group[s["group"] or f"(no box: {s['fam']})"] += 1

header = f"""OPERATING SYSTEM GENEALOGY - IMPORT OF SYSTEMS THE SCRAPERS FOUND MISSING
Licence: CC BY-SA 4.0 (https://creativecommons.org/licenses/by-sa/4.0/). Credit: OS family tree by Aion.
File: os-family-tree-imported.txt   Produced: {TODAY}   by tools/import_missing.py
================================================================================
SUMMARY
- Adds {len(nodes)} systems found in DistroWatch, the Epocalc Operating Systems Database and Éric Lévénez's Unix History that were not in the tree,
  with {len(elist)} "based on" links. {sum(1 for n in nodes if n['confidence'] == 'medium')} records were found by two sources (confidence medium); the rest by one (low).
- Every record has audit "new" and the note that no person has checked it. Years from DistroWatch are the earliest date on the page (first_year_kind first_seen).
- Systems with no known base are placed in the closest existing group; no new top-level family was made. Each record's notes say why.
- {len(G)} systems have a "based on" name that matched nothing; they are listed in section G.
================================================================================
A-E. NEW NODES AND EDGES (JSON). New nodes have ids starting "n_i".
"""
body = json.dumps({"schema_version": "audited-1", "clusters": [], "nodes": nodes, "edges": elist, "removed_edges": []}, ensure_ascii=False, indent=1)
tail = "\n================================================================================\n" + f"G. UNRESOLVED AND LOW-CONFIDENCE CLAIMS ({len(G)})\n" + "\n".join(G) + "\n================================================================================\n"
OUT.write_text(header + body + tail)

print(f"new systems {len(nodes)} -> {OUT.relative_to(ROOT)}")
print("by source:", dict(by_src))
print("by status:", dict(by_status))
print("by family:", dict(by_fam))
print("by group:", dict(by_group.most_common()))
print("merged across sources:", dict(merged_pairs), "=", sum(merged_pairs.values()))
print("edges added:", len(elist), "· from DistroWatch", sum(1 for e in elist if any(s['publisher'] == 'DistroWatch' for s in e['sources'])),
      "· from Epocalc", sum(1 for e in elist if any(s['publisher'] == 'Epocalc' for s in e['sources'])), "· skipped to avoid a cycle", cycle_skips)
print("systems with unresolved bases:", len(G), "· description fragments ignored as bases:", len(noise))
print("skipped:", sum(skipped.values()))
for k, v in skipped.most_common(): print(f"  {v:5d}  {k}   e.g. {skip_examples[k][:4]}")
print("umbrella names dropped:", len(umbrella_dropped))
for nm, src_, n_, ex in umbrella_dropped: print(f"  {nm} ({src_}): prefix of {n_}+ tree systems, e.g. {ex}")
