"""Update web3/data.json from the data files without Graphviz.

build4.py needs Graphviz 9+ to redraw the tree. When only audit facts changed (confidence, sources, open questions,
status, notes, years), this script copies those facts into the existing web3/data.json for the systems named in the
given data files, applies the same "high needs 2+ sources and no open questions" rule, and re-runs the site checks.
Drawn labels and positions are not redrawn: run build4.py later for that (for example after a year correction).

    python3 tools/patch_confidence.py data/os-family-tree-zz-raised-2026-12-26.txt
"""
import json, pathlib, sys, re
HERE = pathlib.Path(__file__).resolve().parent.parent
src = (HERE / "build4.py").read_text()
top = src[:src.index("# ---------------------------------------------------------------- colour")]
g = {"__file__": str(HERE / "build4.py")}
exec(compile(top, "build4.py(top)", "exec"), g)          # loads AN, OPENQ, OWNER_HIGH exactly as build4.py does
AN, OPENQ, OWNER_HIGH, load_audited = g["AN"], g["OPENQ"], g["OWNER_HIGH"], g["load_audited"]
ids = set()
for f in sys.argv[1:]:
    d = load_audited(f)
    ids |= {n["id"] for n in d["nodes"]} | {o["id"] for o in d.get("owner_overrides", [])}
D = json.loads((HERE / "web3" / "data.json").read_text())
changed = lowered = 0
for n in D["nodes"]:
    if n["id"] not in ids or n.get("legend"): continue
    a = AN[n["id"]]
    for k in ("e", "cf0", "cfw", "src", "cor", "un", "dv", "no"): n.pop(k, None)
    n["y"] = a.get("y") or 0
    if a.get("e"): n["e"] = a["e"]
    n["ys"] = a.get("ys", 0); n["es"] = a.get("es", 0)
    n["fyk"] = a.get("first_year_kind", "unknown"); n["eyk"] = a.get("end_year_kind", "unknown")
    n["st"] = a.get("status", "uncertain"); n["au"] = a.get("audit", ""); n["cf"] = a.get("confidence", "")
    n["cat"] = a.get("category", ""); n["kt"] = a.get("kernel_type", "")
    if a.get("name"): n["nm"] = a["name"]
    if a.get("developer") and a["developer"] != "unknown": n["dv"] = a["developer"]
    if a.get("notes"): n["no"] = a["notes"]
    if a.get("sources"): n["src"] = [[s.get("title", ""), s.get("url", ""), s.get("publisher", ""), s.get("date", ""), s.get("supports", "")] for s in a["sources"]]
    if a.get("corrections"): n["cor"] = [[c.get("field", ""), c.get("old"), c.get("new"), c.get("why", "")] for c in a["corrections"]]
    if OPENQ.get(n["id"]): n["un"] = OPENQ[n["id"]]
    if n["cf"] == "high" and n["id"] not in OWNER_HIGH:
        why = []
        if len(n.get("src") or []) < 2: why.append("only 1 source" if n.get("src") else "no sources")
        if n.get("un"): why.append(f'{len(n["un"])} open question' + ("s" if len(n["un"]) != 1 else ""))
        if why: n["cf0"], n["cf"], n["cfw"] = "high", "medium", why; lowered += 1
    changed += 1
# open questions on other systems can change too (a resolved question may name two systems)
for n in D["nodes"]:
    if n["id"] in ids or "cf" not in n: continue
    new = OPENQ.get(n["id"]) or None
    if (n.get("un") or None) != new:
        if new: n["un"] = new
        else: n.pop("un", None)
sys.path.insert(0, str(HERE / "tools")); import site_checks
ld = lambda p: json.loads(p.read_text()) if p.exists() else None
d = HERE / "data"
S = site_checks.apply(D, ld(d / "site-checks.json") or {}, ld(d / "distrowatch.json"), ld(d / "levenez.json"), ld(d / "epocalc.json"))
(HERE / "web3" / "data.json").write_text(json.dumps(D, ensure_ascii=False, separators=(",", ":")))
from collections import Counter
print("patched", changed, "systems; lowered by the rule", lowered, "; confidence now", dict(Counter(n["cf"] for n in D["nodes"] if "cf" in n)))
