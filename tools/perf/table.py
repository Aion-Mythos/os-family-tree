import json,sys,glob,os
SC=os.environ.get('OUT_DIR', '/tmp/os-family-tree/perf')
tags=sys.argv[1:]
print('%-34s %7s %6s | %-22s %-22s %-22s | %-8s %-9s %-9s' % ('run','load ms','heap','frame fit mean/p95','mid','in','search','burst','filter'))
for tag in tags:
  for d in ['real','3x']:
    for r in ['gl','canvas']:
      for dev in ['desktop','phone']:
        p=f'{SC}/{tag}-{d}-{r}-{dev}.json'
        if not os.path.exists(p): continue
        j=json.load(open(p)); f=j['frames']
        fm=lambda x:'%5.1f/%5.1f max%5.0f'%(x['mean'],x['p95'],x['max'])
        b=j['searchBurstMs']
        print('%-34s %7d %6.1f | %s | %s | %s | %5.1f   %4d/%4d  %6.1f  %s'%(f'{tag} {d} {r} {dev}',j['loadMs'],j['heapEndMB'],fm(f['fit']),fm(f['mid']),fm(f['in']),j['searchMs']['mean'],b['typingMs'],b['lastResultMs'],j['filterMs']['mean'],'ERR' if j['errors'] else ''))
