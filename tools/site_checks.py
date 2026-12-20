#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Turn the official-website evidence in data/site-checks.json into answers on the cards.

For each system whose own website was read:
- A live site is added as a source ("Official website"), with what it showed.
- "Relationship A -[based]-> B is uncertain" is answered when B's site says it is based on A.
  If B's site names a different system instead, that is noted on the question.
- Questions about status, end years and first years get a hint with what the site shows
  (up and showing this year, or gone; "since 2015"), but stay open for a person to decide.
- Confidence is checked again with the owner's rule: "high" needs 2+ sources and no open questions.

build4.py calls apply() before it writes web3/data.json. On its own, this script patches
web3/data.json, stats.json and the landing page's figures in place, without Graphviz:
  python3 tools/site_checks.py
"""
import json, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OURS = ("Official website", "DistroWatch page check")
REL = re.compile(r"Relationship (\S+) -\[(\w+)\]-> (\S+) is uncertain")
STATUS = re.compile(r"activ|discontinu|dormant|maintain|abandon|still|end year|ended|last release|dead|status", re.I)
FIRST = re.compile(r"first|start|found|began|release year|launch|years", re.I)
DROP = {"linux", "gnu", "os", "the", "edition", "distribution", "distro", "project"}


def norm(s):
    s = re.sub(r"\(\s*\d{4}[^)]*\)", " ", s or "").lower()
    s = re.sub(r"[^a-z0-9+! ]+", " ", s)
    return " ".join(s.split())


def name_index(nodes):
    idx = {}
    for n in nodes:
        if n.get("legend") or not n.get("lines"): continue
        for nm in [n["lines"][0], n.get("nm"), n.get("wk"), *(n.get("al") or [])]:
            k = norm(nm)
            if not k: continue
            idx.setdefault(k, n["id"])
            short = " ".join(w for w in k.split() if w not in DROP)
            if short and short != k and len(short) > 2: idx.setdefault(short, n["id"])
    return idx


def match_name(phrase, idx):
    toks = norm(phrase).split()
    for L in range(min(4, len(toks)), 0, -1):
        k = " ".join(toks[:L])
        if k in idx: return idx[k]
        s = " ".join(w for w in toks[:L] if w not in DROP)
        if s in idx: return idx[s]
    return None


def recheck(x):
    """The owner's confidence rule, run again after sources were added or questions answered."""
    if x.get("cf0") != "high": return False
    if len(x.get("src") or []) >= 2 and not x.get("un"):
        x["cfs"] = [x.get("cf"), x.get("cfw")]   # kept so reset() can undo it
        x["cf"] = "high"; x.pop("cf0", None); x.pop("cfw", None); return True
    why = []
    if len(x.get("src") or []) < 2: why.append("only 1 source" if x.get("src") else "no sources")
    if x.get("un"): why.append(f'{len(x["un"])} open question' + ("s" if len(x["un"]) != 1 else ""))
    x["cfw"] = why
    return False


def reset(D):
    """Undo an earlier apply(), so it can run again on the same data.json."""
    for x in D["nodes"] + D["edges"]:
        if x.get("src"):
            x["src"] = [s for s in x["src"] if s[2] not in OURS]
            if not x["src"]: x.pop("src")
        if x.get("cfs"): x["cf0"], x["cf"], x["cfw"] = "high", x["cfs"][0], x["cfs"][1]; x.pop("cfs")
        if x.get("vds"): x["vd"] = x.pop("vds")
        if x.get("cfl"): x["cf"] = x.pop("cfl")
        x.pop("site", None); x.pop("dw", None)
        back = [[i[0], i[3] if len(i) > 3 else ""] for i in x.pop("sa", [])]
        un = [i[:2] for i in x.get("un") or []] + back
        if un: x["un"] = un
        else: x.pop("un", None)


def apply(D, checks, dw=None):
    """Mutates the data.json dict D. Returns a summary for the report."""
    reset(D)
    sites = checks.get("sites", {}) if checks else {}
    nodes = D["nodes"]; by = {n["id"]: n for n in nodes}
    idx = name_index(nodes)
    edge = {(e["t"], e["h"]): e for e in D["edges"] if not e.get("lg")}
    par = {}
    for e in D["edges"]:
        if not e.get("lg") and e["k"] in ("based", "same", "fork", "remaster"): par.setdefault(e["h"], set()).add(e["t"])
    def descends(p, a, depth=4):   # is p the same as a, or a later system in a's line?
        seen, front = {p}, {p}
        for _ in range(depth):
            if a in front: return True
            front = {t for x in front for t in par.get(x, ()) if t not in seen}; seen |= front
        return a in front
    S = {"sites": len(sites), "up": 0, "down": 0, "sources_added": 0, "answered": [], "conflicts": [], "hints": 0, "restored_high": 0, "based_seen": 0}
    says = {}   # system id -> [(parent id, quote, who, url, date)]
    for nid, r in sites.items():
        n = by.get(nid)
        if not n: continue
        n["site"] = {"u": r.get("final") or r["url"], "ok": bool(r.get("ok")), "ck": r.get("checked", ""), "from": r.get("from", "")}
        if r.get("ok"):
            S["up"] += 1
            if r.get("latest_year"): n["site"]["ly"] = r["latest_year"]
            b = []
            for phrase, q in r.get("based") or []:
                pid = match_name(phrase, idx)
                if pid and pid != nid and (pid, q) not in b: b.append((pid, q))
            says[nid] = [(p, q, "its official website", n["site"]["u"], r.get("checked", "")) for p, q in b]; S["based_seen"] += bool(b)
            if b: n["site"]["bo"] = [[p, q] for p, q in b[:3]]
            what = [f"site is up (checked {r.get('checked', '')})"]
            if r.get("latest_year"): what.append(f"latest year shown {r['latest_year']}")
            if b: what.append("says “" + b[0][1][:160] + "”")
            src = n.setdefault("src", [])
            u = n["site"]["u"]
            if not any(s[1].rstrip("/") == u.rstrip("/") for s in src):
                src.append([r.get("title") or "Official website", u, "Official website", r.get("checked", ""), "; ".join(what)])
                S["sources_added"] += 1
        else:
            S["down"] += 1
            n["site"]["err"] = r.get("error", "")
            if r.get("gone"): n["site"]["gone"] = 1
    # DistroWatch pages (tools/distrowatch.py): a second source, and its "Based on" line
    S["dw"] = 0
    for slug, r in ((dw or {}).get("entries") or {}).items():
        n = by.get(r.get("tree_id") or "")
        if not n: continue
        S["dw"] += 1
        n["dw"] = {"u": r["url"], "st": r.get("status", ""), "bo": r.get("based_on", []), "fd": r.get("first_date", ""), "ck": dw.get("checked", "")}
        src = n.setdefault("src", [])
        if not any(s[1].rstrip("/") == r["url"].rstrip("/") for s in src):
            src.append([f"DistroWatch: {r.get('name', slug)}", r["url"], "DistroWatch page check", dw.get("checked", ""),
                        "; ".join(x for x in [r.get("based_on") and "based on " + ", ".join(r["based_on"]), r.get("status") and "status " + r["status"], r.get("first_date") and "earliest date on the page " + r["first_date"]] if x)])
            S["sources_added"] += 1
        for b in r.get("based_on") or []:
            pid = match_name(b, idx)
            if pid and pid != n["id"]: says.setdefault(n["id"], []).append((pid, f"Based on: {b}", "DistroWatch", r["url"], dw.get("checked", "")))
    # answer the open questions, wherever they are filed
    for n in nodes:
        if not n.get("un"): continue
        keep, done = [], []
        for item in n["un"]:
            q, ev = item[0], item[1] if len(item) > 1 else ""
            m = REL.search(q)
            if m:
                a, k, b = m.groups()
                said = says.get(b)
                if said is not None and k in ("based", "same", "fork", "remaster") :
                    hit = [h for h in said if descends(h[0], a)]
                    if hit:
                        _, qq, who, hu, hd = hit[0]
                        who_t = f"{name_of(by.get(b))}'s official website" if who == "its official website" else who
                        why = f"Answered by {who_t} ({hd}): “{qq[:200]}”"
                        done.append([q, why, hu, ev]); S["answered"].append([n["id"], q, why])
                        e = edge.get((a, b))
                        if e is not None:
                            es = e.setdefault("src", [])
                            if not any(s[1] == hu for s in es):
                                es.append([who_t, hu, "Official website" if who != "DistroWatch" else "DistroWatch page check", hd, qq[:200]])
                            if e.get("vd") == "uncertain": e["vds"], e["vd"] = "uncertain", "verified"
                            if e.get("cf") == "low": e["cfl"], e["cf"] = "low", "medium"   # its own site or DistroWatch confirms it
                            if recheck(e): S["restored_high"] += 1
                        continue
                    if said:
                        other = ", ".join(sorted({name_of(by.get(h[0])) for h in said}))
                        item = [q, ev, f"{said[0][2][0].upper() + said[0][2][1:]} names {other} instead: “{said[0][1][:160]}”", said[0][3]]
                        S["conflicts"].append([n["id"], q, item[2]]); keep.append(item); S["hints"] += 1; continue
            st = n.get("site")
            if st and (STATUS.search(q) or FIRST.search(q)):
                r = sites.get(n["id"], {})
                if st["ok"] and STATUS.search(q) and st.get("ly"):
                    keep.append([q, ev, f"Its official website is up and shows {st['ly']}" + (" — it looks active." if st["ly"] >= int(st["ck"][:4] or 0) - 1 else "."), st["u"]]); S["hints"] += 1; continue
                if not st["ok"] and STATUS.search(q):
                    keep.append([q, ev, f"Its official website no longer works ({st.get('err', '')}).", st["u"]]); S["hints"] += 1; continue
                if st["ok"] and FIRST.search(q) and (r.get("since") or r.get("copyright")):
                    t = f"Its official website says: “{r['since'][0][1][:160]}”" if r.get("since") else f"Its official website's copyright starts in {r['copyright'][0]}."
                    keep.append([q, ev, t, st["u"]]); S["hints"] += 1; continue
            d = n.get("dw")
            if d and STATUS.search(q) and d.get("st"):
                keep.append([q, ev, f"DistroWatch lists it as {d['st'].lower()}.", d["u"]]); S["hints"] += 1; continue
            if d and FIRST.search(q) and d.get("fd"):
                keep.append([q, ev, f"The earliest date on its DistroWatch page is {d['fd']}.", d["u"]]); S["hints"] += 1; continue
            keep.append(item)
        if done: n["sa"] = done
        if keep: n["un"] = keep
        else: n.pop("un", None)
    for n in nodes:
        if recheck(n): S["restored_high"] += 1
    return S


def name_of(n):
    return (n.get("nm") or (n.get("lines") or ["?"])[0]) if n else "?"


def report(S, checks):
    L = [f"## Official website check, {checks.get('checked', '')}", "",
         f"- Websites found: {S['sites']} · up: {S['up']} · not working: {S['down']}",
         f"- Added as a source: {S['sources_added']}",
         f"- Open questions answered: {len(S['answered'])}",
         f"- Questions given a hint (left open for a person): {S['hints']}",
         f"- Sites naming a different parent than the tree: {len(S['conflicts'])}",
         f"- Systems matched to a DistroWatch page: {S.get('dw', 0)}",
         f"- Systems back to high confidence: {S['restored_high']}", ""]
    if S["answered"]:
        L += ["### Answered", ""] + [f"- `{i}`: {q} — {w}" for i, q, w in S["answered"][:150]] + [""]
    if S["conflicts"]:
        L += ["### To look at: the site names another parent", ""] + [f"- `{i}`: {q} — {w}" for i, q, w in S["conflicts"][:150]] + [""]
    down = [(i, r.get("url"), r.get("error")) for i, r in checks.get("sites", {}).items() if not r.get("ok")]
    if down:
        L += ["### Sites not working", ""] + [f"- `{i}` {u}: {e}" for i, u, e in down[:200]] + [""]
    L += ["Nothing is changed in the data files. The build reads data/site-checks.json and shows this on the cards."]
    return "\n".join(L) + "\n"


def main():
    W = ROOT / "web3"; cpath = ROOT / "data" / "site-checks.json"
    dpath = ROOT / "data" / "distrowatch.json"
    if not cpath.exists() and not dpath.exists(): sys.exit("no data/site-checks.json or data/distrowatch.json yet")
    D = json.loads((W / "data.json").read_text())
    S = apply(D, json.loads(cpath.read_text()) if cpath.exists() else {}, json.loads(dpath.read_text()) if dpath.exists() else None)
    (W / "data.json").write_text(json.dumps(D, ensure_ascii=False, separators=(",", ":")))
    st = json.loads((W / "stats.json").read_text())
    real = [n for n in D["nodes"] if not n.get("legend") and n.get("lines")]
    st["sources"] = sum(len(n.get("src") or []) for n in real)
    (W / "stats.json").write_text(json.dumps(st, separators=(",", ":")))
    land = (W / "index.html").read_text()
    land = re.sub(r'(data-stat="sources">)[^<]*', lambda m: m.group(1) + f"{st['sources']:,}", land)
    (W / "index.html").write_text(land)
    print({k: (len(v) if isinstance(v, list) else v) for k, v in S.items()})


if __name__ == "__main__":
    main()
