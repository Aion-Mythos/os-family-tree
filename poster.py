# SPDX-License-Identifier: AGPL-3.0-or-later
"""Posters of the whole tree in the Carbon theme: an A0 page (portrait) with a title band, the tree and a credits line.
Writes poster-dark.svg / poster-light.svg (fonts inside, open in any browser) and, when cairosvg is installed,
poster-dark.pdf / poster-light.pdf for printing, plus small PNG thumbnails for the page's save dialog."""
import base64, pathlib, re

A0 = (2384, 3370)                      # points, 841 x 1189 mm
THEMES = {
    "dark": dict(bg="#08090c", sheet="#0f1118", ink="#e8e9eb", muted="#b2b4b8", faint="#7e8084", accent="#b5b3d5", edge="#202225"),
    "light": dict(bg="#f1f2f5", sheet="#fafbfd", ink="#1b1d20", muted="#585b5f", faint="#8a8c90", accent="#5c5979", edge="#d7d9dd"),
}

# the same families and link kinds as the page (dark colours; the light ones come from the build's dark-to-light map)
FAMS = [("Genetic Unix", "#0b1b2a", "#81a1c2"), ("BSD family", "#0a2015", "#80ae90"), ("Linux / Unix-like", "#24170c", "#c09874"),
        ("Other Unix-like", "#1c1226", "#a794c1"), ("Aion products", "#a9a6c9", "#e4e3ee"), ("Outside the Unix legend", "#13171a", "#99a1a7")]
KINDS = [("Based on / forked from", "#8f9ca4", "", 3), ("Same product", "#93a4d9", "", 4), ("Succeeded by", "#b896b2", "", 3),
         ("Clone / reimplementation", "#c59e76", "10,4", 3), ("Shared component", "#78afa8", "10,4", 3.6),
         ("Inspired / same designers", "#8f9ca4", "10,4", 3), ("Ecosystem", "#bba874", "2,8", 3.6)]

def _legend(t, x0, y0, w, h, recol, stats):
    col = w / 3; out = [f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" rx="24" fill="{t["sheet"]}" stroke="{t["edge"]}" stroke-width="2"/>']
    hd = lambda x, txt: f'<text x="{x}" y="{y0 + 70}" font-family="Space Grotesk, Inter, sans-serif" font-weight="500" font-size="40" fill="{t["ink"]}">{txt}</text>'
    lab = lambda x, y, txt, c=None: f'<text x="{x}" y="{y}" font-family="Inter, sans-serif" font-size="28" fill="{c or t["muted"]}">{txt}</text>'
    x = x0 + 48; out.append(hd(x, "Families"))
    for i, (n, f, st) in enumerate(FAMS):
        y = y0 + 120 + i * 52
        out.append(f'<rect x="{x}" y="{y - 26}" width="56" height="34" rx="8" fill="{recol(f)}" stroke="{recol(st)}" stroke-width="3"/>' + lab(x + 76, y, n))
    x = x0 + col + 24; out.append(hd(x, "Links"))
    for i, (n, c, d, sw) in enumerate(KINDS):
        y = y0 + 120 + i * 46
        out.append(f'<line x1="{x}" y1="{y - 9}" x2="{x + 90}" y2="{y - 9}" stroke="{recol(c)}" stroke-width="{sw}" stroke-dasharray="{d}" stroke-linecap="{"round" if d == "2,8" else "butt"}"/>' + lab(x + 110, y, n))
    x = x0 + 2 * col; out.append(hd(x, "In numbers"))
    for i, (v, n) in enumerate(stats):
        cx, cy = x + (i % 2) * (col / 2 - 20), y0 + 112 + (i // 2) * 116
        out.append(f'<text x="{cx}" y="{cy + 44}" font-family="Space Grotesk, Inter, sans-serif" font-weight="500" font-size="60" fill="{t["accent"]}">{v}</text>' + lab(cx, cy + 82, n))
    return "".join(out)

def _font(fonts, fam, file, weight):
    b = base64.b64encode((fonts / file).read_bytes()).decode()
    return f"@font-face{{font-family:'{fam}';src:url(data:font/woff2;base64,{b}) format('woff2');font-weight:{weight}}}"

def make(tree_svg, dark2light, out, n_systems, n_links, stats=()):
    out = pathlib.Path(out); fonts = out / "fonts"
    vb = re.search(r'viewBox="([\d.\s-]+)"', tree_svg).group(1).split()
    tw, th = float(vb[2]), float(vb[3])
    body = tree_svg[tree_svg.index("<g id=\"graph0\""):tree_svg.rindex("</svg>")]
    body = body.replace('font-family="Helvetica,sans-Serif"', 'font-family="Arimo, Helvetica, Arial, sans-serif"')
    W, H = A0
    margin, head, foot, leg = 96, 300, 120, 440
    stats = list(stats) or [(n_systems, "systems"), (n_links, "links")]
    room = H - head - foot - margin
    s = min((W - 2 * margin) / tw, (room - leg - 40) / th)
    gy = head + max(0, (room - leg - 40 - th * s) / 2)
    gx = (W - tw * s) / 2
    ly = gy + th * s + 40 + max(0, (room - leg - 40 - th * s) / 2)
    css = "".join([_font(fonts, "Arimo", "arimo.woff2", "400 700"), _font(fonts, "Space Grotesk", "space-grotesk.woff2", "300 700"),
                   _font(fonts, "Inter", "inter.woff2", "100 900")])
    made = {}
    for name, t in THEMES.items():
        b = body
        recol = (lambda c: dark2light.get(c.lower(), c)) if name == "light" else (lambda c: c)
        if name == "light":
            b = re.sub(r'#[0-9a-fA-F]{6}\b', lambda m: recol(m.group(0)), b)
        legend = _legend(t, margin, ly, W - 2 * margin, leg, recol, stats[:6])
        svg = f'''<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="841mm" height="1189mm" viewBox="0 0 {W} {H}">
<title>Operating System Genealogy, poster ({name})</title>
<style>{css}</style>
<rect width="{W}" height="{H}" fill="{t['bg']}"/>
<rect x="{margin / 2}" y="{margin / 2}" width="{W - margin}" height="{H - margin}" rx="28" fill="none" stroke="{t['edge']}" stroke-width="2"/>
<text x="{margin + 8}" y="{margin + 96}" font-family="Space Grotesk, Inter, sans-serif" font-weight="500" font-size="104" fill="{t['ink']}">Operating System Genealogy</text>
<text x="{margin + 10}" y="{margin + 158}" font-family="Inter, sans-serif" font-size="34" fill="{t['muted']}">From the 1950s to today, with the Unix family in focus. {n_systems} systems and {n_links} links.</text>
<text x="{W - margin - 8}" y="{margin + 96}" text-anchor="end" font-family="Space Grotesk, Inter, sans-serif" font-weight="600" font-size="30" fill="{t['accent']}" letter-spacing="3">CARBON · {name.upper()}</text>
<text x="{W - margin - 8}" y="{margin + 158}" text-anchor="end" font-family="Inter, sans-serif" font-size="34" fill="{t['muted']}">{n_systems:,} systems · audited Dec 2026</text>
<line x1="{margin + 8}" y1="{head - 40}" x2="{W - margin - 8}" y2="{head - 40}" stroke="{t['edge']}" stroke-width="2"/>
<g transform="translate({gx:.2f} {gy:.2f}) scale({s:.6f})">{b}</g>
{legend}
<text x="{margin + 8}" y="{H - margin - 16}" font-family="Inter, sans-serif" font-size="22" fill="{t['faint']}">Systems, links, families and groups: this database. Facts: Wikidata (CC0), read December 2026, and the December 2026 audit with its cited sources. Names and trademarks belong to their owners. Data and poster: CC BY-SA 4.0, OS family tree by Aion.</text>
</svg>'''
        p = out / f"poster-{name}.svg"; p.write_text(svg); made[name] = p
    try:
        import cairosvg
        for name, p in made.items():
            cairosvg.svg2pdf(url=str(p), write_to=str(out / f"poster-{name}.pdf"))
            cairosvg.svg2png(url=str(p), write_to=str(out / f"poster-{name}-thumb.png"), output_width=420)
        print("posters: svg + pdf + thumbnails")
    except ImportError:
        print("posters: svg only (pip install cairosvg for the PDFs)")
