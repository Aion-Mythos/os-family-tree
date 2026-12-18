# OS family tree

An interactive family tree of operating systems by Aion: 740 systems and 678 links, drawn with WebGL, with facts from Wikidata.

Open `web3/index.html` through a local web server (for example `python3 -m http.server` inside `web3/`), or open `web3/os-family-tree-wikipedia-offline.html` straight from disk. The offline file holds the whole page, its data and its fonts.

## What's in it

- 4 layouts (family tree, by year, radial, groups), a timeline, filters and search
- Cards with Wikidata facts and their sources, plus Wikipedia and Wikidata buttons
- Guided tours, compare two systems, a family-only view and stats
- Picture, CSV and JSON downloads, and an offline copy

## Files

- `os-family-tree.dot`: the original tree
- `os-family-tree-extended.dot`: the tree with more systems added
- `build3.py`: builds `web3/data.json` and `web3/tree.svg` from the extended tree and the facts in `facts/`. Needs Python 3 and Graphviz (`dot`)
- `build_offline3.py`: builds the single-file offline page
- `facts/`: the Wikidata queries and their answers
- `web3/`: the page

## Sources and credits

- Tree, systems, links, families and groups: Aion.
- Facts (years, status, developers, licences, languages): [Wikidata](https://www.wikidata.org/), read in December 2026, used under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).
- Wikipedia buttons only link to Wikipedia. No Wikipedia text is copied.
- Operating system names and trademarks belong to their owners and are used only to say which system each box is.
- Fonts: Arimo and Overpass, under the SIL Open Font License 1.1. See `web3/fonts/OFL-Arimo.txt` and `web3/fonts/OFL-Overpass.txt`.
