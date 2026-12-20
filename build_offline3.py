# SPDX-License-Identifier: AGPL-3.0-or-later
"""Makes web3/os-family-tree-wikipedia-offline.html: app.html with the data and the three fonts inside it,
so the one file works with no internet. Run after build4.py. The posters and tree.svg stay online only."""
import base64, pathlib, shutil
HERE = pathlib.Path(__file__).parent
W2 = HERE / "web3"
html = (W2 / "app.html").read_text()
for f in ("arimo", "inter", "space-grotesk"):
    b64 = base64.b64encode((W2 / "fonts" / f"{f}.woff2").read_bytes()).decode()
    html = html.replace(f"url(fonts/{f}.woff2)", f"url(data:font/woff2;base64,{b64})")
# The single file has no landing page next to it, so the logo opens the site's landing page online.
html = html.replace('<a class="home" href="index.html"', '<a class="home" href="https://aion-mythos.github.io/os-family-tree/"')
html = html.replace('<link rel="manifest" href="manifest.webmanifest">\n', "").replace('<link rel="icon" href="icon.svg" type="image/svg+xml">\n', "")
data = (W2 / "data.json").read_text().replace("</", "<\\/")
html = html.replace("<script>\n{", f'<script type="application/json" id="tree-data">{data}</script>\n<script>\n{{', 1)
assert 'id="tree-data"' in html and "url(fonts/" not in html and 'href="index.html"' not in html
out = W2 / "os-family-tree-wikipedia-offline.html"
out.write_text(html)
shutil.copy(out, HERE / "os-family-tree-wikipedia-offline.html")
print("offline bytes", out.stat().st_size)
