#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the Carbon-themed OS family tree page from the audited dataset.

Run: python3 build4.py            (needs Python 3 and Graphviz 9 or later; set DOT=/path/to/dot to pick one.
                                   Graphviz 2.43 fails on this tree with "trouble in init_rank")

Reads
  data/*.txt                       audited datasets (the JSON block after the "A-E." line); later files add to
                                   or override earlier ones, so a new file can bring more systems and links
  os-family-tree-extended.dot      the hand-made tree: groups, legend and layout hints
  facts/                           Wikidata facts (CC0) and the Wikipedia title for each box
Writes
  web3/data.json                   drawing instructions + facts for the page (Carbon dark colours, plus a dark->light map)
  web3/tree.svg                    the whole tree as a picture (dark)
  os-family-tree-carbon.dot        the tree as laid out: audited links, new systems, Carbon colours
  web3/poster-dark.svg, web3/poster-light.svg, web3/poster-dark.pdf, web3/poster-light.pdf, web3/poster-*-thumb.png   posters
"""
import json, re, subprocess, pathlib, html, sys, tempfile, math, glob, os

HERE = pathlib.Path(__file__).resolve().parent
DOTBIN = os.environ.get("DOT", "dot")
OUT = HERE / "web3"
DROP = {"wifos", "wernixbsd"}          # Aion (Dec 18): WIFOS is "just a thought"; WernixBSD "remove for now"

# ---------------------------------------------------------------- audited data
def load_audited(path):
    L = pathlib.Path(path).read_text().split("\n")
    a = next(i for i, l in enumerate(L) if l.startswith("A-E.")) + 1
    b = next(i for i in range(a, len(L)) if L[i].startswith("====="))
    return json.loads("\n".join(L[a:b]))

def load_open(path):
    """Section G: open questions the audit could not settle, keyed by the systems they name."""
    out = {}
    L = pathlib.Path(path).read_text().split("\n")
    g = next((i for i, l in enumerate(L) if l.startswith("G. ")), None)
    if g is None: return out
    for l in L[g + 1:]:
        if l.startswith("====="): break
        m = re.match(r"\s+G\d+\. \[([^\]]+)\] (.*?)(?: Evidence: (.*))?$", l)
        if m:
            for i in m.group(1).split(","):
                out.setdefault(i.strip(), []).append([m.group(2).strip(), (m.group(3) or "").strip()])
            continue
        m = re.match(r"\s+chronology: (\w+)\((\d+)\) -\[(\w+)\]-> (\w+)\((\d+)\)", l)
        if m:
            q = f"{m.group(4)} ({m.group(5)}) is drawn as {m.group(3)} on {m.group(1)} ({m.group(2)}), which came later. Was it rebased onto it, or is the link wrong?"
            for i in (m.group(1), m.group(4)): out.setdefault(i, []).append([q, "Date check: the child's first year is earlier than the parent's."])
            continue
        m = re.match(r"\s+(\w+): audit first_year (\d+) differs from kept y (\d+)", l)
        if m:
            out.setdefault(m.group(1), []).append([f"First year: the audit found {m.group(2)}, but {m.group(3)} was kept because no correction was filed.", "Merge check."])
    return out

files = sorted(glob.glob(str(HERE / "data" / "*.txt")))
assert files, "no audited dataset in data/"
AN, AE, REMOVED, OPENQ, RESOLVED, OVERRIDES = {}, {}, [], {}, [], []
for f in files:
    d = load_audited(f)
    for n in d["nodes"]:
        AN[n["id"]] = n
    for e in d["edges"]:
        AE[(e["t"], e["h"])] = e
    REMOVED += d.get("removed_edges", [])
    RESOLVED += d.get("resolved_questions", [])
    OVERRIDES += d.get("owner_overrides", [])
    for k, v in load_open(f).items(): OPENQ.setdefault(k, []).extend(v)
# "resolved_questions": [{"ids": [...], "prefix": "..."}] drops open questions (section G) that a later file answers
for r in RESOLVED:
    for i in r["ids"]:
        OPENQ[i] = [q for q in OPENQ.get(i, []) if not q[0].startswith(r["prefix"])]
# "owner_overrides": [{"id", "set": {audit fields}, "add_sources": [...], "owner_high": bool}] are the owner's own decisions
OWNER_HIGH = set()
for o in OVERRIDES:
    a = AN[o["id"]]
    a.update(o.get("set", {}))
    if o.get("add_sources"): a["sources"] = (a.get("sources") or []) + o["add_sources"]
    if o.get("owner_high"): OWNER_HIGH.add(o["id"])
for x in DROP: AN.pop(x, None)
AE = {key: e for key, e in AE.items() if e["t"] in AN and e["h"] in AN}
print("audited", len(files), "file(s):", len(AN), "systems,", len(AE), "links")

# ---------------------------------------------------------------- colour: Carbon dark, and a light twin
def srgb2lin(c): return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
def lin2srgb(c): return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
def hex2oklch(h):
    r, g, b = (srgb2lin(int(h[i:i + 2], 16) / 255) for i in (1, 3, 5))
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    L = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    A = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    B = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return L, math.hypot(A, B), math.degrees(math.atan2(B, A)) % 360
def oklch2hex(L, C, H):
    for _ in range(40):                      # reduce chroma until it fits in sRGB
        A, B = C * math.cos(math.radians(H)), C * math.sin(math.radians(H))
        l = (L + 0.3963377774 * A + 0.2158037573 * B) ** 3
        m = (L - 0.1055613458 * A - 0.0638541728 * B) ** 3
        s = (L - 0.0894841775 * A - 1.2914855480 * B) ** 3
        rgb = [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
               -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
               -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s]
        if all(-1e-4 <= v <= 1.0001 for v in rgb): break
        C *= 0.92
    return "#" + "".join(f"{round(max(0, min(1, lin2srgb(max(0, v)))) * 255):02x}" for v in rgb)

CARBON = {  # fixed Carbon roles (from the Carbon theme study)
    "#0f1418": ("#08090c", "#f1f2f5"),   # canvas
    "#e6edf3": ("#e8e9eb", "#1b1d20"),   # ink
    "#9fb0bb": ("#b2b4b8", "#585b5f"),   # muted ink
    "#3a4a55": ("#2a2c30", "#c9cbd0"),   # default box outline / legend frame
    "#1c252c": ("#141619", "#fafbfd"),   # default box fill
    "#9eb9cb": ("#a9a6c9", "#5c5979"),   # Aion products: the lilac accent
    "#ffffff": ("#e4e3ee", "#323142"),
}
# Owner's colour fix: two groups were too close to others (Mainframe to Linux, Embedded to Apple). Keep OKLCH lightness and chroma
# and change only the hue: source colour -> (new hue, minimum chroma for greys). The usual mapping below then gives dark and light.
HUEFIX = {"#d0804a": (180, 0), "#3d2a1c": (180, 0),     # Mainframe and enterprise: Linux-brown -> teal  (dark #69b0a2)
          "#a0a0a0": (10, 0.05), "#2a2a2a": (10, 0.05)}
EXACT_DARK = {"#d0804a": "#69b0a2", "#a0a0a0": "#b59c9f"}   # the owner's hex values, oklch(70.7% 0.075 180) and oklch(71.5% 0.03 10)  # Real-time and embedded: grey -> rose-grey   (dark #b59c9f)
def retheme(h):
    """Original colour -> (Carbon dark, Carbon light). Grounds go near-black/near-white; lines keep their hue at low chroma."""
    h = h.lower()
    if h in CARBON: return CARBON[h]
    L, C, H = hex2oklch(h)
    if h in HUEFIX: H, cmin = HUEFIX[h]; C = max(C, cmin)
    exact = EXACT_DARK.get(h)
    if L < 0.5:      # a ground: box or group fill
        dl, dc = 0.155 + max(0, L - 0.2) * 0.42, min(C, 0.075) * 0.62
        ll, lc = 0.968 - max(0, L - 0.2) * 0.22, min(C, 0.075) * 0.5
    else:            # a line, outline or label
        dl, dc = 0.70 + (L - 0.65) * 0.25, min(C, 0.15) * 0.62
        ll, lc = 0.47 - (L - 0.65) * 0.15, min(C, 0.15) * 0.78
    return exact or oklch2hex(max(0, min(1, dl)), dc, H), oklch2hex(max(0, min(1, ll)), lc, H)

# ---------------------------------------------------------------- the tree file
src = (HERE / "os-family-tree-extended.dot").read_text()
assert 'label="Your projects"' in src
src = src.replace('label="Your projects"', 'label="Aion products"')
_wif = '''  subgraph cluster_wifos { label=""; color="#0f1418"; margin=40;
  wifos [label="WIFOS / WernixBSD\\nplanned architecture\\n(open wifos-architecture.svg)", URL="wifos-architecture.svg", target="_blank", fillcolor="#9eb9cb", color="#ffffff", fontcolor="#0f1418", penwidth=3, fontsize=18];
  }
  lgYours -> wifos [style=invis, minlen=1];
'''
assert _wif in src; src = src.replace(_wif, "")
_wb = """  // ---------- Your BSD project ----------
  wernixbsd [URL="wifos-architecture.svg", target="_blank", label="WernixBSD\\ncodename WIFOS\\nBSD port of Wernix OS\\n+ Hyprland desktop", fillcolor="#9eb9cb", color="#ffffff", fontcolor="#0f1418", penwidth=3, fontsize=20];
  freebsd -> wernixbsd [color="#9eb9cb", penwidth=2.5];
"""
assert _wb in src; src = src.replace(_wb, "")
assert '\\nBSD port: WernixBSD"' in src; src = src.replace('\\nBSD port: WernixBSD"', '"')
assert "wernixbsd" not in src.lower() and "wifos" not in src.lower()

Q = r'"(?:[^"\\]|\\.)*"'
ATTRS = rf'\[(?:[^\]"]|{Q})*\]'
def dq(s): return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'
def label_of(lines): return '"' + "\\n".join(x.replace("\\", "\\\\").replace('"', '\\"') for x in lines) + '"'

# 1) box labels corrected by the audit
def node_stmt(i):
    return re.compile(rf'(?<![\w>-])({re.escape(i)})(\s*)({ATTRS})')
nfix = 0
for i, n in AN.items():
    if i.startswith("n_"): continue
    m = node_stmt(i).search(src)
    assert m, i
    attrs = m.group(3)
    lm = re.search(rf'label=({Q})', attrs)
    want = label_of(n["lines"])
    if lm and lm.group(1) != want:
        attrs2 = attrs[:lm.start(1)] + want + attrs[lm.end(1):]
        src = src[:m.start(3)] + attrs2 + src[m.end(3):]; nfix += 1
print("labels corrected", nfix)

# 2) links: rewrite every drawn link from the audited data, keeping the hand-made layout hints
KSTYLE = {
    "based": 'color="#6b7f8c"',
    "same": 'color="#8fa8ff", arrowhead=empty, penwidth=1.8',
    "clone": 'style=dashed, color="#e0a05a", arrowhead=vee, penwidth=1.4',
    "shared": 'style=dashed, color="#4fb3a9", arrowhead=odiamond, penwidth=1.6',
    "inspired": 'style=dashed, color="#6b7f8c"',
    "eco": 'style=dotted, color="#d9b85c", arrowhead=dot, penwidth=1.5',
    "succeeded": 'color="#c08ab8", arrowhead=onormal, penwidth=1.6',
}
LABC = {"eco": "#e6cf8a"}
def edge_stmt(e, keep=""):
    a = [KSTYLE[e["k"]]]
    if e.get("l"): a.append(f'label={dq(" " + e["l"])}, fontsize=13, fontcolor="{LABC.get(e["k"], "#9fb0bb")}"')
    if keep: a.append(keep)
    return f'{e["t"]} -> {e["h"]} [{", ".join(a)}];'
used = set(); kept = dropped = 0
def sub_edge(m):
    global kept, dropped
    t, h, attrs = m.group(1), m.group(2), m.group(3) or ""
    if t.startswith("lg") or "invis" in attrs:
        return m.group(0)
    hints = ", ".join(x for x in re.findall(r'\b(?:constraint|minlen|weight)=\w+', attrs))
    for key in ((t, h), (h, t)):
        if key in AE and key not in used:
            used.add(key); kept += 1
            return edge_stmt(AE[key], hints)
    dropped += 1
    return ""
src = re.sub(rf'\b(\w+)\s*->\s*(\w+)\s*({ATTRS})?\s*;?', sub_edge, src)
new_edges = [e for key, e in AE.items() if key not in used]
print("links kept", kept, "removed", dropped, "added", len(new_edges))

# legend line for the new "succeeded" link kind
lg = '    lgP5 -> lgQ5 [style=dotted'
assert lg in src
src = src.replace(lg, '    lgP6 [label="", shape=point, width=0.05]; lgQ6 [label="", shape=point, width=0.05];\n'
                  '    lgP6 -> lgQ6 [color="#c08ab8", arrowhead=onormal, penwidth=1.6, label=" succeeded: next product, no code inheritance documented", fontcolor="#e6edf3", fontsize=14];\n' + lg, 1)

# 3) new systems, inside their group's box
FAMCOL = {"genetic": ("#1f3b57", "#5b8fc4"), "bsd": ("#1f4733", "#5fae7f"), "linux": ("#4d3420", "#c98a4b"),
          "otherunix": ("#3b2a4d", "#9b7bc4"), "yours": ("#9eb9cb", "#ffffff"), "other": ("#2b3238", "#8a96a0")}
cl_pos = {m.group(1): m for m in re.finditer(r'subgraph cluster_\w+ \{ label="([^"]*)"[^\n]*\n(\s*node \[[^\n]*\]\s*;?\n)?', src)}
ins = {}
tail = []
for i, n in AN.items():
    if not i.startswith("n_"): continue
    f, c = FAMCOL.get(n["fam"], FAMCOL["other"])
    st = ', style="rounded,filled,dashed"' if n.get("indep") else ""
    stmt = f'  {i} [label={label_of(n["lines"])}{st}'
    if n["group"]:
        g = cl_pos[n["group"]]
        own = re.search(r'fillcolor="(#\w+)", color="(#\w+)"', g.group(2) or "")
        if not own: stmt += f', fillcolor="{f}", color="{c}"'
        ins.setdefault(g.end(), []).append(stmt + "];")
    else:
        tail.append(stmt + f', fillcolor="{f}", color="{c}"];')
for pos in sorted(ins, reverse=True):
    src = src[:pos] + "\n".join(ins[pos]) + "\n" + src[pos:]
# 3b) sub-families: rule-based, from the data. A system joins a sub-family when it sits in the parent group (group "" = BSD,
#     same family) and descends from the sub-family's root through based/same links; the nearest root wins.
#     Entry: (label, roots[, ids kept out]); a root list may also be a plain id list for groups whose members have no links.
#     Parent "" is the BSD family: its sub-families are top-level boxes.
SUBFAMILIES = {
    "Debian family": [("Ubuntu family", ["ubuntu"]), ("Knoppix family", ["knoppix"]), ("Devuan family", ["devuan"]), ("antiX and MX family", ["antix"])],
    "Red Hat family": [("Fedora family", ["fedora"]), ("RHEL rebuilds and clones", ["rhel"])],
    "Arch family": [("Manjaro family", ["manjaro"]), ("Arch derivatives", ["arch"], ["arch"])],
    "Slackware family": [("Slax family", ["slax"])],
    "SUSE family": [("openSUSE family", ["opensuse"]), ("SUSE Linux Enterprise family", ["sles"])],
    "Gentoo family": [("ChromiumOS family", ["chromiumos", "chromeos"]), ("Sabayon family", ["sabayon"])],
    "Independent Linux": [("Sorcerer and source-based", ["sorcerer"]), ("SmoothWall and IPCop", ["n_smoothwall"])],
    "Android family (Linux kernel, not GNU)": [("LineageOS and CyanogenMod family", ["cyanogenmod"]), ("Android-x86 family", ["androidx86"]),
        ("GrapheneOS family", ["copperhead"]), ("Vendor Android skins", ["miui", "oneui", "coloros", "oxygenos", "emui", "n_funtouch", "hyperos"])],
    "Routers, media centres and retro gaming": [("OpenWrt family", ["openwrt"]), ("Tomato family", ["tomato"]), ("OpenELEC and LibreELEC family", ["openelec"]), ("Recalbox and Batocera", ["recalbox"])],
    "Microsoft": [("MS-DOS and DOS-based Windows", ["dos86", "win1"]), ("Windows NT line", ["nt31"]), ("Windows CE, embedded and phone", ["wince"])],
    "Windows codenames and cancelled projects": [("Windows Core OS and 10X", ["wcos"]), ("Blackcomb and Vienna", ["blackcomb"])],
    "Apple, before Mac OS X": [("Apple II line", ["appledos", "applesos", "prodos", "gsos", "n_prodos16"]), ("Classic Mac OS", ["macsys"])],
    "IBM": [("OS/360, MVS and z/OS", ["os360"]), ("DOS/360 and VSE", ["dos360"]), ("CP/CMS and VM", ["cp67", "n_cp40"]), ("OS/400 and IBM i", ["n_cpf"]), ("OS/2", ["os2"])],
    "DEC": [("PDP-10: TOPS-10, TOPS-20, TENEX", ["n_pdp6monitor", "tenex"]), ("PDP-11: RSX, RT-11, RSTS", ["n_rsx15", "rt11", "rsts"]), ("VMS and OpenVMS", ["vms"]), ("OSF/1 and Tru64", ["osf1"])],
    "Mobile": [("Symbian and EPOC", ["epoc"]), ("Palm OS and webOS", ["palmos", "webos"]), ("BlackBerry", ["bbos", "bbtablet"]),
        ("MeeGo, Sailfish and Tizen", ["n_moblin", "tizen"]), ("OpenHarmony and HarmonyOS", ["openharmony"]), ("Firefox OS and KaiOS", ["firefoxos"])],
    "Real-time and embedded": [("QNX", ["qnx4"]), ("VxWorks", ["vxworks"]), ("uC/OS and Micrium", ["n_ucos"]), ("TI DSP/BIOS and TI-RTOS", ["n_spox"]), ("FreeRTOS family", ["freertos"]),
        ("INTEGRITY", ["integrity"]), ("LynxOS", ["lynxos"]), ("Contiki family", ["contiki"]), ("TRON line", ["n_xITRON", "n_xTKernel"])],
    "Other personal-computer systems": [("CP/M and Concurrent DOS", ["cpm"]), ("DR-DOS and DOS clones", ["drdos", "ptsdos", "rxdos", "freedos"]),
        ("Atari: GEM, TOS and MiNT", ["cpm68k", "gem", "freemint"]), ("Amiga line", ["n_tripos", "aros", "morphos", "warpos", "classicwb"]), ("BeOS and Haiku", ["beos", "haiku", "n_newos"]),
        ("GEOS", ["geos64", "pcgeos"]), ("Acorn systems", ["acornmos", "arthur", "atomos", "riscix"]), ("OS/2 successors", ["ecomstation", "arcaos"]), ("MenuetOS and KolibriOS", ["menuetos"]),
        ("8-bit disk operating systems", ["n_xTRSDOS", "n_xLDOS", "n_xFLEX", "n_xHDOS", "n_xSpartaDOS", "n_xAtariDOS", "n_xMSXDOS", "n_xQDOS", "n_xTRDOS", "n_xAmsDOS"]),
        ("DOS-era shells and multitaskers", ["n_xDESQview", "n_xTopView", "n_xVisiOn", "n_xDeskMate", "n_xPCMOS", "n_xROMDOS"]),
        ("Hobby and from-scratch systems", ["visopsys", "mikeos", "toaruos", "sortix", "ghostos", "dexos", "symbos", "n_xEssence", "n_xSkiftOS", "n_xLemonOS", "n_xUnununium", "n_xZealOS", "n_xTinkerOS", "n_xShrine", "n_xCollapseOS", "n_xDuskOS", "n_xWindows93"])],
    "Research and experimental": [("Xerox PARC systems", ["alto", "star", "pilot", "cedar", "n_viewpoint", "n_xInterlispD"]), ("Lisp machines", ["lispm", "n_lmilambda"]),
        ("Oberon family", ["oberon", "a2"]), ("Capability systems", ["n_gnosis", "eros", "coyotos"]), ("Harvey and Jehanne", ["harvey"]), ("Singularity and Midori", ["singularity"])],
    "Mainframe and enterprise (non-IBM)": [("Control Data: SCOPE, KRONOS, NOS", ["scope", "kronos", "n_nosve"]), ("GECOS and GCOS", ["gecos", "n_gcos7"]),
        ("Tandem Guardian and NonStop", ["guardian"]), ("Unisys OS 2200 and MCP", ["os2200", "unisysmcp"])],
    "More Unix systems (commercial)": [("Cray UNICOS", ["n_cxos", "unicosmp"]), ("SINIX and Reliant UNIX", ["sinix"]), ("Sequent DYNIX", ["dynix"])],
    "Game consoles": [("Nintendo consoles", ["n64os", "gcnos", "wiiios", "wiiuos", "dsfw", "n3dsos", "n_dsisw"]), ("Xbox", ["xboxos", "x360os", "xboxoneos"]),
        ("PlayStation", ["pspos", "vitaos", "cellos", "n_xPS2OS", "n_xPS1OS", "n_ps2linux"]), ("Sega consoles", ["saturnos", "dcwince", "kallisti"])],
    "Microkernels and separation kernels": [("L4 family", ["l4", "pistachio", "fiasco", "n_nictaL4embedded", "l4linux", "okl4"])],
    "Hypervisors and virtualization": [("Xen family", ["xen"])],
    "": [("FreeBSD family", ["freebsd"]), ("NetBSD family", ["netbsd"]), ("OpenBSD family", ["openbsd"]),
         ("Historical BSD (Berkeley)", ["bsd"]), ("Darwin family (NeXT to macOS)", ["nextstep"]),
         ("Research Unix (Bell Labs)", ["unix"]), ("System V and vendor Unix", ["sysv"]), ("Solaris and illumos family", ["sunos"]), ("MINIX family", ["minix", "minix3"])],
}
_kids = {}
for (t_, h_), e_ in AE.items():
    if e_["k"] in ("based", "same") and t_ in AN and h_ in AN: _kids.setdefault(t_, []).append(h_)
SUB, SUBINFO = {}, {}          # system id -> sub-family label; label -> parent group
def _same_domain(a, b): return AN[a]["group"] == AN[b]["group"] and (AN[a]["group"] != "" or AN[a]["fam"] == AN[b]["fam"])
for parent, defs in SUBFAMILIES.items():
    best = {}
    for rank, d in enumerate(defs):
        label, roots, skip = d[0], d[1], set(d[2]) if len(d) > 2 else set()
        roots = [r for r in roots if r in AN]
        for r in roots: assert AN[r]["group"] == parent, (label, r)
        if not roots: continue
        seen = {r: 0 for r in roots}; q = list(roots)
        while q:
            x = q.pop(0)
            for c in _kids.get(x, []):
                if c not in seen and _same_domain(c, roots[0]): seen[c] = seen[x] + 1; q.append(c)
        for i, dist in seen.items():
            if i in skip: continue
            if i not in best or (dist, rank) < best[i][:2]: best[i] = (dist, rank, label)
    for i, (_, _, label) in best.items(): SUB[i] = label
    for d in defs:
        r0 = next((r for r in d[1] if r in AN), None)
        SUBINFO[d[0]] = parent or ("BSD family" if r0 and AN[r0]["fam"] == "bsd" else "Unix family")   # group-less sub-families: virtual parent
CLNAME = {m.group(2): (m.group(1), re.search(r'color="(#\w+)"', m.group(0)).group(1)) for m in re.finditer(r'subgraph (cluster_\w+) \{ label="([^"]*)"[^\n]*', src)}
sub_dot = []
for parent, defs in SUBFAMILIES.items():
    for d in defs:
        mem = sorted(i for i, l in SUB.items() if l == d[0])
        if len(mem) < 3:
            for i in mem: SUB.pop(i)
            continue
        slug = "cluster_sub_" + re.sub(r"\W+", "_", d[0]).strip("_").lower()
        body = "; ".join(mem) + ";"
        if parent:
            sub_dot.append(f'  subgraph {CLNAME[parent][0]} {{ subgraph {slug} {{ label={dq(d[0])}; fontsize=15; color="{CLNAME[parent][1]}"; style="rounded,dotted"; penwidth=1.5; margin=10;\n    {body} }} }}')
        else:
            sub_dot.append(f'  subgraph {slug} {{ label={dq(d[0])}; fontsize=18; color="#5fae7f"; style="rounded,dashed"; margin=14;\n    {body} }}')
SUBCOUNT = {l: sum(1 for v in SUB.values() if v == l) for l in dict.fromkeys(SUB.values())}
print("sub-families", len(SUBCOUNT), SUBCOUNT)

end = src.rstrip().rfind("}")
src = src[:end] + "  // ---------- added by the audit ----------\n" + "\n".join(tail) + "\n" + \
      "\n".join("  " + edge_stmt(e) for e in new_edges) + "\n  // ---------- sub-families ----------\n" + "\n".join(sub_dot) + "\n" + src[end:]

# Graphviz's classic ranking fails on this many links ("trouble in init_rank"); the newer ranking handles it and keeps the groups
assert "graph [rankdir=LR," in src
src = src.replace("graph [rankdir=LR,", "graph [rankdir=LR, newrank=true,", 1)

# 4) every colour to Carbon
DARK2LIGHT = {}
def recolour(m):
    d, l = retheme(m.group(0))
    DARK2LIGHT[d] = l
    return d
src = re.sub(r'#[0-9a-fA-F]{6}\b', recolour, src)
DOT = pathlib.Path(tempfile.gettempdir()) / "os-tree-build4.dot"
DOT.write_text(src)
(HERE / "os-family-tree-carbon.dot").write_text(src)

# ---------------------------------------------------------------- layout and drawing instructions
def gv(fmt):
    r = subprocess.run([DOTBIN, "-T" + fmt, str(DOT)], capture_output=True, text=True)
    for w in sorted(set(r.stderr.strip().splitlines())): print("graphviz:", w)   # a few edges can lose their route; the page still lists them
    if not r.stdout.strip(): raise SystemExit("graphviz produced nothing")
    return r.stdout
g = json.loads(gv("json"))
nsub = g["_subgraph_cnt"]; objs = g["objects"]
clusters = {}
for o in objs[:nsub]:
    if o["name"].startswith("cluster"):
        for n in o.get("nodes", []): clusters.setdefault(n, o["name"])

def lines(lbl, name):
    if lbl in (None, "", "\\N"): return [name]
    return [html.unescape(s) for s in lbl.replace("\\l", "\\n").split("\\n") if s != ""]

bbx = [float(v) for v in g["bb"].split(",")]
PAD = 36.0; GY0 = bbx[3] + PAD
W, H = bbx[2] + 2 * PAD, bbx[3] + 2 * PAD
r1 = lambda v: round(v, 1) if abs(v - round(v)) > 0.04 else int(round(v))
X = lambda x: r1(x + PAD); Y = lambda y: r1(GY0 - y)
def flat(pts): return [c for x, y in pts for c in (X(x), Y(y))]
def rounded(p):
    if len(p) != 25: return None
    xs = [a for a, b in p]; ys = [b for a, b in p]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys); r = abs(p[2][0] - p[5][0])
    ok = lambda vs, a, b: {round(v, 1) for v in vs} <= {round(v, 1) for v in (a, a + r / 2, a + r, b - r, b - r / 2, b)}
    if not (ok(xs, x0, x1) and ok(ys, y0, y1)): return None
    return [X(x0), Y(y1), r1(x1 - x0), r1(y1 - y0), r1(r)]
def conv(ops, edge):
    out = []
    for op in ops:
        o = op["op"]
        if o == "S":
            s = op["style"]
            if s.startswith("setlinewidth("): out.append(["w", float(s[13:-1])])
            elif s in ("dashed", "dotted", "solid"): out.append(["d", "" if s == "solid" else s])
            elif s == "bold": out.append(["w", 2])
        elif o == "c": out.append(["s", op["color"].lower()])
        elif o == "C": out.append(["f", op["color"].lower()])
        elif o in "Bb":
            if edge: out.append(["L", flat(op["points"])])
            else:
                rr = rounded(op["points"]); out.append(["R"] + rr if rr else ["B", flat(op["points"])])
        elif o in "Pp": out.append(["P", 1 if o == "P" else 0, flat(op["points"])])
        elif o in "Ee":
            x, y, rx, ry = op["rect"]; out.append(["E", 1 if o == "E" else 0, X(x), Y(y), r1(rx), r1(ry)])
        elif o == "F": out.append(["F", op["size"]])
        elif o == "T": out.append(["T", X(op["pt"][0]), Y(op["pt"][1]), op["align"], r1(op["width"]), op["text"]])
        else: raise SystemExit(f"unhandled xdot op {o}")
    return out
def draw_item(o, kind):
    d = []
    for key in ("_draw_", "_tdraw_", "_hdraw_"): d += conv(o.get(key, []), kind == "edge")
    t = []
    for key in ("_ldraw_", "_tldraw_", "_hldraw_", "_xldraw_"): t += conv(o.get(key, []), kind == "edge")
    return {"s": d, "t": t}

nodes, gv2id = [], {}
for o in objs[nsub:]:
    name = o["name"]; gv2id[o["_gvid"]] = name
    cl = clusters.get(o["_gvid"])
    a = AN.get(name, {})
    nodes.append({
        "id": name,
        "lines": lines(o.get("label"), name) if o.get("shape") != "point" else [],
        "fill": (o.get("fillcolor") or "#141619").lower(), "stroke": (o.get("color") or "#2a2c30").lower(),
        "fam": a.get("fam", "other"), "group": a.get("group", ""), **({"sub": SUB[name]} if name in SUB else {}), "indep": bool(a.get("indep")),
        "url": o.get("URL", ""), "legend": cl == "cluster_legend",
        "draw": draw_item(o, "node"),
    })
LOWERED = {"nodes": 0, "edges": 0}
edges = []
for e in g["edges"]:
    sty = e.get("style") or "solid"
    if sty == "invis": continue
    t, h = gv2id[e["tail"]], gv2id[e["head"]]
    a = AE.get((t, h))
    col = (e.get("color") or "").lower()
    if a: k = a["k"]
    else:   # legend
        ah = e.get("arrowhead") or "normal"
        k = ("same" if ah == "empty" else "succeeded" if ah == "onormal" else "shared" if ah == "odiamond" else
             "eco" if sty == "dotted" else "clone" if ah == "vee" else "inspired" if sty == "dashed" else "based")
    ed = {"t": t, "h": h, "k": k, "l": (a or {}).get("l", "") if a else " ".join(s.strip() for s in (e.get("label") or "").split("\\n") if s.strip()),
          "draw": draw_item(e, "edge")}
    if clusters.get(e["tail"]) == "cluster_legend": ed["lg"] = 1
    if a:
        ed["cf"] = a.get("confidence", "")
        if ed["cf"] == "high":      # same rule as for systems: 2+ sources, and no open question naming both ends
            why = []
            if len(a.get("sources") or []) < 2: why.append("only 1 source" if a.get("sources") else "no sources")
            both = {q[0] for q in OPENQ.get(t, [])} & {q[0] for q in OPENQ.get(h, [])}
            if both: why.append(f"{len(both)} open question" + ("s" if len(both) != 1 else "") + " on both ends")
            if why: ed["cf0"], ed["cf"], ed["cfw"] = "high", "medium", why; LOWERED["edges"] += 1
        ed["vd"] = a.get("verdict", "")
        if a.get("notes"): ed["no"] = a["notes"]
        if a.get("sources"): ed["src"] = [[s.get("title", ""), s.get("url", ""), s.get("publisher", ""), s.get("date", ""), s.get("supports", "")] for s in a["sources"]]
    edges.append(ed)
clusters_draw = []
for o in objs[:nsub]:
    if o["name"].startswith("cluster") and ("_draw_" in o or "_ldraw_" in o):
        x0, y0, x1, y1 = [float(v) for v in o["bb"].split(",")]
        clusters_draw.append({"b": [X(x0), Y(y1), X(x1), Y(y0)], **draw_item(o, "cluster")})
graph_draw = draw_item(g, "graph")

# ---------------------------------------------------------------- facts: Wikidata (licence, language, links) + the audit
sys.path.insert(0, str(HERE / "facts"))
from titles import T
F = HERE / "facts"
BAD = ("disambiguation", "family name", "mineral", "genus of", "given name", "surname")
rows = {}
for ln in (F / "wd_rows.txt").read_text().splitlines():
    p = ln.split("|")
    if len(p) < 5: continue
    t, q, sy, ey, d = p[0], p[1], p[2], p[3], "|".join(p[4:])
    if any(w in d.lower() for w in BAD): continue
    rows[t] = (q, int(sy) if sy else 0, int(ey) if ey else 0, d)
meta = {}
for ln in (F / "wd_meta.txt").read_text().splitlines():
    p = ln.split("|")
    if len(p) >= 4:
        sp = lambda s: [x for x in s.split(";") if x]
        meta[p[0]] = (sp(p[1]), sp(p[2]), sp(p[3]))
PROP = ("proprietary", "end-user licen", "eula", "shareware", "commercial", "non-disclosure", "client access",
        "software assurance", "volume licens", "freeware", "azure dev tools", "trade secret")
OPEN = ("gpl", "general public licen", "development and distribution licen", "aros public", "library general public", "bsd", "mit ", "mit license", "apache", "cddl", "mpl", "mozilla public", "isc", "lgpl", "lucent", "x11",
        "zlib", "ncsa", "apple public source", "creative commons", "free software", "ecos", "flora", "sun public",
        "public domain", "artistic", "eclipse public", "common public", "boost", "unlicense", "open source",
        "copyleft", "permissive", "beerware", "wtfpl", "openssl", "python software", "cecill", "eupl", "osl",
        "academic free", "microsoft public", "microsoft reciprocal", "sleepycat", "qt public", "affero")
def ltype(lics):
    lo = [l.lower() for l in lics]
    p = any(any(w in l for w in PROP) for l in lo); o = any(any(w in l for w in OPEN) for l in lo)
    return "b" if p and o else "p" if p else "o" if o else ("x" if lics else "")

stats = {"wd": 0, "src": 0, "y": 0}
for n in nodes:
    if n["legend"] or not n["lines"]: continue
    a = AN[n["id"]]
    t = T.get(n["id"], a.get("name") or n["lines"][0]) if n["id"] in T else (a.get("name") or n["lines"][0])
    linkonly = bool(t) and t.startswith("!")
    if t is None: n["wk"] = ""
    else:
        tt = t.lstrip("!"); r = rows.get(tt)
        if r: n["wk"] = tt
        else: n["wk"] = ""; n["ws"] = a.get("name") or n["lines"][0]
        if r and not linkonly:
            q, sy, ey, d = r
            n["q"], n["d"] = q, d; stats["wd"] += 1
            if q in meta:
                dv, lc, lg_ = meta[q]
                if dv: n["dev"] = dv[:6]
                if lc: n["lic"] = lc[:6]
                if lg_: n["lang"] = lg_[:6]
                lt = ltype(lc)
                if lt: n["lt"] = lt
        if linkonly: n["lo"] = 1
    # years and status: the audit is the source of truth
    if a.get("y"): n["y"] = a["y"]; stats["y"] += 1
    else: n["y"] = 0
    if a.get("e"): n["e"] = a["e"]
    n["ys"] = a.get("ys", 0); n["es"] = a.get("es", 0)
    n["fyk"] = a.get("first_year_kind", "unknown"); n["eyk"] = a.get("end_year_kind", "unknown")
    n["st"] = a.get("status", "uncertain")
    n["au"] = a.get("audit", ""); n["cf"] = a.get("confidence", "")
    n["cat"] = a.get("category", ""); n["kt"] = a.get("kernel_type", "")
    if a.get("name"): n["nm"] = a["name"]
    if a.get("aliases"): n["al"] = a["aliases"]
    if a.get("developer") and a["developer"] != "unknown": n["dv"] = a["developer"]
    if a.get("notes"): n["no"] = a["notes"]
    if a.get("website"): n["web"] = a["website"]   # the official website, when the data files give one
    if a.get("sources"):
        n["src"] = [[s.get("title", ""), s.get("url", ""), s.get("publisher", ""), s.get("date", ""), s.get("supports", "")] for s in a["sources"]]
        stats["src"] += 1
    if a.get("corrections"):
        n["cor"] = [[c.get("field", ""), c.get("old"), c.get("new"), c.get("why", "")] for c in a["corrections"]]
    if n["id"].startswith("n_"): n["new"] = 1
    if OPENQ.get(n["id"]): n["un"] = OPENQ[n["id"]]
    # owner's rule: "high" only with 2+ sources agreeing and no open questions
    if n["cf"] == "high" and n["id"] not in OWNER_HIGH:
        why = []
        if len(n.get("src") or []) < 2: why.append("only 1 source" if n.get("src") else "no sources")
        if n.get("un"): why.append(f'{len(n["un"])} open question' + ("s" if len(n["un"]) != 1 else ""))
        if why: n["cf0"], n["cf"], n["cfw"] = "high", "medium", why; LOWERED["nodes"] += 1
print("confidence rule: high lowered to medium on", LOWERED["nodes"], "systems (nodes) and", LOWERED["edges"], "links")
print("facts", stats, "systems with open questions", sum(1 for n in nodes if n.get("un")))

# ---------------------------------------------------------------- official-website evidence (tools/verify_sites.py)
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "tools"))
import site_checks
_sc = pathlib.Path(__file__).resolve().parent / "data" / "site-checks.json"
_dw = _sc.with_name("distrowatch.json")
_lv, _ep = _sc.with_name("levenez.json"), _sc.with_name("epocalc.json")
_ld = lambda p: json.loads(p.read_text()) if p.exists() else None
if any(p.exists() for p in (_sc, _dw, _lv, _ep)):
    _S = site_checks.apply({"nodes": nodes, "edges": edges}, json.loads(_sc.read_text()) if _sc.exists() else {}, _ld(_dw), _ld(_lv), _ld(_ep))
    print("official websites up", _S["up"], "· DistroWatch matches", _S["dw"], "· Lévénez", _S["lv"], "· Epocalc", _S["ep"], "· questions answered", len(_S["answered"]))
OUT.mkdir(exist_ok=True)
data = {"W": r1(W), "H": r1(H), "bg": retheme("#0f1418")[0], "light": DARK2LIGHT,
        "subs": [[l, SUBINFO[l], c] for l, c in SUBCOUNT.items()], "graph": graph_draw, "clusters": clusters_draw, "nodes": nodes, "edges": edges,
        "removed": [[e["t"], e["h"], e["k"], e.get("removal_reason") or e.get("notes", "")] for e in REMOVED]}
txt = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
(OUT / "data.json").write_text(txt)
real = [n for n in nodes if not n["legend"] and n["lines"]]
print("systems", len(real), "links", sum(1 for e in edges if not e.get("lg")), "clusters", len(clusters_draw), "data.json KB", len(txt.encode()) // 1024)

# ---------------------------------------------------------------- stats.json and the landing page's figures
n_links0 = sum(1 for e in edges if not e.get("lg"))
STATS = {"systems": len(real), "links": n_links0, "groups": len({n["group"] for n in real if n.get("group")}),
         "subfamilies": len(SUBCOUNT), "sources": sum(len(n.get("src") or []) for n in real),
         "active": sum(1 for n in real if n.get("st") in ("active_development", "maintained")),
         "earliest": min((n["y"] for n in real if n.get("y")), default=0), "audit": "Dec 2026"}
(OUT / "stats.json").write_text(json.dumps(STATS, separators=(",", ":")))
_land = (OUT / "index.html").read_text()
for _k, _v in STATS.items():   # the no-JS fallback: write the numbers into the landing page's data-stat spans
    _land = re.sub(r'(data-stat="%s">)[^<]*' % _k, lambda m: m.group(1) + (f"{_v:,}" if isinstance(_v, int) and _k != "earliest" else str(_v)), _land)
(OUT / "index.html").write_text(_land)

# ---------------------------------------------------------------- pictures and posters
svg = gv("svg")
(OUT / "tree.svg").write_text(svg)
import poster
n_links = sum(1 for e in edges if not e.get("lg"))
poster.make(svg, DARK2LIGHT, OUT, n_systems=len(real), n_links=n_links, stats=[
    (len(real), "systems"), (n_links, "links"),
    (sum(1 for n in real if n.get("new")), "added by the audit"), (sum(len(n.get("src") or []) for n in real), "sources cited"),
    (sum(1 for n in real if n.get("st") in ("active_development", "maintained")), "still active"), (min((n["y"] for n in real if n.get("y")), default=""), "earliest system")])
