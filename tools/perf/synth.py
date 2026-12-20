#!/usr/bin/env python3
"""Make a synthetic data.json about N times larger than web3/data.json, for performance tests.
Copies nodes, edges and clusters with new ids and offset coordinates; never touches the real file.
usage: synth.py [factor=3] [out=/tmp/data3x.json]"""
import json, sys, copy, math, os
src = os.path.join(os.path.dirname(__file__), '..', '..', 'web3', 'data.json')
f = int(sys.argv[1]) if len(sys.argv) > 1 else 3
out = sys.argv[2] if len(sys.argv) > 2 else '/tmp/data3x.json'
d = json.load(open(src))
W, H = d['W'], d['H']

def shift(draw, dx, dy):
    for op in draw['s']:
        t = op[0]
        if t == 'R': op[1] += dx; op[2] += dy
        elif t in ('B', 'L'):
            a = op[1]
            for i in range(0, len(a), 2): a[i] += dx; a[i + 1] += dy
        elif t == 'P':
            a = op[2]
            for i in range(0, len(a), 2): a[i] += dx; a[i + 1] += dy
        elif t == 'E': op[2] += dx; op[3] += dy
    for op in draw['t']:
        if op[0] == 'T': op[1] += dx; op[2] += dy

cols = math.ceil(math.sqrt(f))
real = [n for n in d['nodes'] if not n.get('legend')]
legend = [n for n in d['nodes'] if n.get('legend')]
ids = {n['id'] for n in real}
nodes = list(d['nodes']); edges = list(d['edges']); clusters = list(d['clusters'])
subs = list(d['subs'])
for c in range(1, f):
    dx, dy = (c % cols) * (W + 400), (c // cols) * (H + 400)
    sfx = f'__{c}'
    for n in real:
        m = copy.deepcopy(n); m['id'] += sfx; shift(m['draw'], dx, dy)
        if m.get('sub'): m['sub'] += sfx
        if m.get('group'): m['group'] += sfx
        m['lines'] = [m['lines'][0] + f' #{c}'] + m['lines'][1:]
        nodes.append(m)
    for e in d['edges']:
        if e.get('lg'): continue
        m = copy.deepcopy(e); m['t'] += sfx; m['h'] += sfx; shift(m['draw'], dx, dy); edges.append(m)
    for cl in d['clusters'][1:]:
        m = copy.deepcopy(cl); shift(m, dx, dy); m['b'] = [m['b'][0] + dx, m['b'][1] + dy, m['b'][2] + dx, m['b'][3] + dy]
        for op in m['t']:
            if op[0] == 'T': op[5] += f' {c}'
        clusters.append(m)
    for s in d['subs']: subs.append([s[0] + sfx, s[1] + sfx, s[2]])
d['nodes'], d['edges'], d['clusters'], d['subs'] = nodes, edges, clusters, subs
d['W'] = cols * (W + 400); d['H'] = math.ceil(f / cols) * (H + 400)
json.dump(d, open(out, 'w'), separators=(',', ':'))
print(out, len(nodes), 'nodes', len(edges), 'edges', len(clusters), 'clusters', round(os.path.getsize(out) / 1e6, 1), 'MB')
