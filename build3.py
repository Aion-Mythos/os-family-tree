#!/usr/bin/env python3
"""Build the interactive OS family tree page.
Run: python3 build3.py [file.dot]   (needs Graphviz `dot`; default: os-family-tree-extended.dot)
Writes web3/data.json (structure, drawing instructions, and facts from Wikidata with links
to English Wikipedia, from the facts/ folder) next to web3/index.html, plus web3/tree.svg (the whole tree as a
picture). The page draws the tree with WebGL from these instructions."""
import json, re, subprocess, pathlib, html, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
DOT = HERE / (sys.argv[1] if len(sys.argv) > 1 else "os-family-tree-extended.dot")
# Aion asked (Dec 18) for his own group to read "Aion products" rather than "Your projects", since he may publish the page.
_src = DOT.read_text()
assert 'label="Your projects"' in _src
_src = _src.replace('label="Your projects"', 'label="Aion products"')
# Aion (Dec 18): "remove wifos as its just a thought". Drop the WIFOS box and its mentions; keep Wernix OS.
_wif = '''  subgraph cluster_wifos { label=""; color="#0f1418"; margin=40;
  wifos [label="WIFOS / WernixBSD\\nplanned architecture\\n(open wifos-architecture.svg)", URL="wifos-architecture.svg", target="_blank", fillcolor="#9eb9cb", color="#ffffff", fontcolor="#0f1418", penwidth=3, fontsize=18];
  }
  lgYours -> wifos [style=invis, minlen=1];
'''
assert _wif in _src; _src = _src.replace(_wif, "")
# Aion (Dec 18): "Wernixbsd remove for now". Drop the WernixBSD box, its link from FreeBSD, and the mention on Wernix OS.
_wb = """  // ---------- Your BSD project ----------
  wernixbsd [URL="wifos-architecture.svg", target="_blank", label="WernixBSD\\ncodename WIFOS\\nBSD port of Wernix OS\\n+ Hyprland desktop", fillcolor="#9eb9cb", color="#ffffff", fontcolor="#0f1418", penwidth=3, fontsize=20];
  freebsd -> wernixbsd [color="#9eb9cb", penwidth=2.5];
"""
assert _wb in _src; _src = _src.replace(_wb, "")
assert '\\nBSD port: WernixBSD"' in _src; _src = _src.replace('\\nBSD port: WernixBSD"', '"')
assert "wernixbsd" not in _src.lower()
assert "wifos" not in _src.lower()
_tmp = pathlib.Path(tempfile.gettempdir()) / "os-tree-build3.dot"; _tmp.write_text(_src)
DOT = _tmp
OUT = HERE / "web3"

g = json.loads(subprocess.run(["dot", "-Tjson", str(DOT)], check=True, capture_output=True, text=True).stdout)

nsub = g["_subgraph_cnt"]
objs = g["objects"]
clusters = {}
for o in objs[:nsub]:
    if o["name"].startswith("cluster"):
        for n in o.get("nodes", []):
            clusters.setdefault(n, o["name"])
clabel = {o["name"]: o.get("label", "") for o in objs[:nsub]}

FAMS = {"#1f3b57": "genetic", "#1f4733": "bsd", "#4d3420": "linux", "#3b2a4d": "otherunix", "#9eb9cb": "yours"}

def lines(lbl, name):
    if lbl in (None, "", "\\N"):
        return [name]
    return [html.unescape(s) for s in lbl.replace("\\l", "\\n").split("\\n") if s != ""]


# ---- drawing instructions (same coordinates as Graphviz's SVG output) ----
GX0, GY0 = 36.0, None  # set below from the graph's bounding box
bbx = [float(v) for v in g["bb"].split(",")]
PAD = 36.0
GY0 = bbx[3] + PAD     # svg: X = x + pad, Y = (height + pad) - y
W, H = bbx[2] + 2 * PAD, bbx[3] + 2 * PAD
r1 = lambda v: round(v, 1) if abs(v - round(v)) > 0.04 else int(round(v))
X = lambda x: r1(x + PAD)
Y = lambda y: r1(GY0 - y)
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
                rr = rounded(op["points"])
                out.append(["R"] + rr if rr else ["B", flat(op["points"])])
        elif o in "Pp": out.append(["P", 1 if o == "P" else 0, flat(op["points"])])
        elif o in "Ee":
            x, y, rx, ry = op["rect"]; out.append(["E", 1 if o == "E" else 0, X(x), Y(y), r1(rx), r1(ry)])
        elif o == "F": out.append(["F", op["size"]])
        elif o == "T":
            out.append(["T", X(op["pt"][0]), Y(op["pt"][1]), op["align"], r1(op["width"]), op["text"]])
        else:
            raise SystemExit(f"unhandled xdot op {o}")
    return out

def draw_item(o, kind):
    d = []
    for key in ("_draw_", "_tdraw_", "_hdraw_"): d += conv(o.get(key, []), kind == "edge")
    t = []
    for key in ("_ldraw_", "_tldraw_", "_hldraw_", "_xldraw_"): t += conv(o.get(key, []), kind == "edge")
    return {"s": d, "t": t}

nodes = []
gv2id = {}
for o in objs[nsub:]:
    name = o["name"]
    gv2id[o["_gvid"]] = name
    cl = clusters.get(o["_gvid"])
    legend = cl == "cluster_legend"
    fill = (o.get("fillcolor") or "#1c252c").lower()
    nodes.append({
        "id": name,
        "lines": lines(o.get("label"), name) if o.get("shape") != "point" else [],
        "fill": fill,
        "stroke": (o.get("color") or "#3a4a55").lower(),
        "fam": FAMS.get(fill, "other"),
        "group": (clabel.get(cl) or "") if cl and cl not in ("cluster_legend", "cluster_wifos") else "",
        "indep": "dashed" in (o.get("style") or ""),
        "url": o.get("URL", ""),
        "legend": legend,
        "draw": draw_item(o, "node"),
    })

def kind(e):
    col, sty, ah = (e.get("color") or "").lower(), e.get("style") or "solid", e.get("arrowhead") or "normal"
    if sty == "invis": return None
    if col == "#8fa8ff": return "same"
    if ah == "odiamond": return "shared"
    if sty == "dotted": return "eco"
    if sty == "dashed" and col == "#e0a05a": return "clone"
    if sty == "dashed": return "inspired"
    return "based"

edges = []
for e in g["edges"]:
    k = kind(e)
    if k is None: continue
    t, h = gv2id[e["tail"]], gv2id[e["head"]]
    lab = " ".join(s.strip() for s in (e.get("label") or "").split("\\n") if s.strip())
    ed = {"t": t, "h": h, "k": k, "l": lab, "draw": draw_item(e, "edge")}
    if clusters.get(e["tail"]) == "cluster_legend": ed["lg"] = 1
    edges.append(ed)


clusters_draw = []
for o in objs[:nsub]:
    if o["name"].startswith("cluster") and ("_draw_" in o or "_ldraw_" in o):
        x0, y0, x1, y1 = [float(v) for v in o["bb"].split(",")]
        clusters_draw.append({"b": [X(x0), Y(y1), X(x1), Y(y0)], **draw_item(o, "cluster")})
graph_draw = draw_item(g, "graph")

# ---- facts from Wikidata (CC0) and links to English Wikipedia ----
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
VY = {}
for ln in (F / "wd_vyears.txt").read_text().splitlines():
    if ln.startswith("Q"): q_, y_ = ln.split(); VY[q_] = int(y_)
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
CUT = 2026
stats = {"art": 0, "search": 0, "none": 0, "wd": 0, "yw": 0, "yl": 0, "yv": 0, "y0": 0}
for n in nodes:
    if n["legend"] or not n["lines"]: continue
    lab = " ".join(n["lines"])
    t = T.get(n["id"], n["lines"][0]) if n["id"] in T else n["lines"][0]
    linkonly = bool(t) and t.startswith("!")
    if t is None:
        n["wk"] = ""; stats["none"] += 1
    else:
        tt = t.lstrip("!")
        r = rows.get(tt)
        if r: n["wk"] = tt; stats["art"] += 1
        else: n["wk"] = ""; n["ws"] = n["lines"][0]; stats["search"] += 1
        if r and not linkonly:
            q, sy, ey, d = r
            n["q"], n["d"] = q, d; stats["wd"] += 1
            if sy: n["y"], n["ys"] = sy, "w"
            if ey: n["e"], n["es"] = ey, "w"
            if q in meta:
                dv, lc, lg = meta[q]
                if dv: n["dev"] = dv[:6]
                if lc: n["lic"] = lc[:6]
                if lg: n["lang"] = lg[:6]
                lt = ltype(lc)
                if lt: n["lt"] = lt
        if linkonly: n["lo"] = 1
    # his own tree's label as the fallback for the years
    m = re.search(r"\b(19[4-9]\d|20[0-3]\d)\b", re.sub(r"(ended|killed|revived)\s+\d{4}", "", lab))
    if "y" in n and m and int(m.group(1)) != n["y"]: n["yl"] = int(m.group(1))
    if "y" not in n:
        if m: n["y"], n["ys"] = int(m.group(1)), "l"
        elif n.get("q") in VY: n["y"], n["ys"] = VY[n["q"]], "v"
        else: n["y"], n["ys"] = 0, ""
    if "e" not in n:
        m2 = re.search(r"\((?:\D*?)(19\d\d|20\d\d)\s*-\s*(\d{2,4})\)", lab) or re.search(r"(?:killed|ended)\s+(\d{4})()", lab)
        if m2 and m2.group(2):
            a_, b_ = m2.group(1), m2.group(2); n["e"], n["es"] = int(a_[:4 - len(b_)] + b_), "l"
        elif m2: n["e"], n["es"] = int(m2.group(1)), "l"
    # status: ended = an end year up to this year; open = an item with no end (or a future end of support); unknown otherwise
    e = n.get("e", 0)
    n["st"] = "ended" if e and e <= CUT else ("open" if ("q" in n or e) else "unknown")
    stats["y" + (n["ys"] or "0")] += 1
print("facts", stats)

OUT.mkdir(exist_ok=True)
(OUT / "tree.svg").write_bytes(subprocess.run(["dot", "-Tsvg", str(DOT)], check=True, capture_output=True).stdout)
data = {"W": r1(W), "H": r1(H), "bg": (g.get("bgcolor") or "#0f1418").lower(),
        "graph": graph_draw, "clusters": clusters_draw, "nodes": nodes, "edges": edges}
txt = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
(OUT / "data.json").write_text(txt)
print("nodes", len(nodes), "edges", len(edges), "clusters", len(clusters_draw), "data.json bytes", len(txt))
