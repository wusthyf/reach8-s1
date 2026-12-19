"""Check rebuilt inputs and rederive sensitivity and amortization from stored cycles (Python 3.10+)."""
import argparse
import csv
from fractions import Fraction
from hashlib import sha256
import io
import json
from math import ceil
from pathlib import Path
from statistics import median
from zipfile import ZipFile

GRAPH = 'BerkStan512'
FROZEN = 'dee8734b1ed77787b584a752df21dc382c5887e35a88c8503635069144eec76c'
SW = ('direct', 'queue', 'dense', 'bitmap', 'pull')
LAYOUTS = ('flat', 'dense', 'sparse')


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def digest(x):
    return sha256(x).hexdigest()


def rows(z, path):
    return list(csv.DictReader(io.StringIO(z.read(path).decode('utf-8'))))


def rank_summary(group):
    vals = []
    for r in group:
        e, s, f = [int(r[c+'_cycles']) for c in ('E', 'S', 'F')]
        sw = min(int(r[k+'_cycles']) for k in SW)
        idx = [r['static_'+k+'_cycles'] for k in LAYOUTS]
        eligible = min([sw] + [int(c) for c in idx if c])
        vals.append((e, s, f, sw, eligible))
    return {
        'n':len(vals),
        'S_faster_than_E':sum(s < e for e,s,f,sw,h in vals),
        'median_E_over_S':float(median(Fraction(e,s) for e,s,f,sw,h in vals)),
        'median_ondemand_over_F':float(median(Fraction(sw,f) for e,s,f,sw,h in vals)),
        'median_static_eligible_over_F':float(median(Fraction(h,f) for e,s,f,sw,h in vals)),
        'strict_ondemand_reversals':sum(s < sw < e for e,s,f,sw,h in vals),
        'F_beats_ondemand':sum(f < sw for e,s,f,sw,h in vals),
        'static_eligible_SW_wins':sum(h < f for e,s,f,sw,h in vals)}


def analyse(z, graph_dir):
    lines = z.read('SHA256SUMS.txt').decode('ascii').splitlines()
    ledger = {path:h for h,path in (line.split('  ',1) for line in lines)}
    names = z.namelist()
    check(len(names)==len(set(names))==len(lines)+1 and set(ledger)==set(names)-{'SHA256SUMS.txt'}, 'Member list')
    for path, h in ledger.items():
        check(digest(z.read(path)) == h, 'Checksum: '+path)
    csr = graph_dir / 'BerkStan512.csr.json'
    mapping = graph_dir / 'BerkStan512.snap-ids.json'
    check(csr.is_file() and mapping.is_file(), 'Run scripts/rebuild_berkstan.py first, or set --graph-dir.')
    raw = csr.read_bytes()
    check(digest(raw)=='6f1aecea402091bd6854173700469f109519ffee45a16e7c048003544eb2002f', 'CSR file checksum')
    check(digest(mapping.read_bytes())=='52ea2bc14d0f35b79bbdba9439fa1d536c25bf22a9d91cbf350093425cb432c4',
          'Local-to-SNAP ID list checksum')
    obj = json.loads(raw)
    off, dst = obj['offset'], obj['target']
    check(len(off)==513 and off[0]==0 and off[-1]==len(dst)==5938 and
          all(0<=a<=b for a,b in zip(off,off[1:])) and all(0<=v<512 for v in dst), 'CSR shape')
    adj = [dst[a:b] for a,b in zip(off,off[1:])]
    h = digest(json.dumps(adj,separators=(',',':')).encode('ascii'))
    check(h==FROZEN==obj['sha256_csr_rows'], 'Frozen adjacency digest')
    reach = []
    for u, row in enumerate(adj):
        ans = {u, *row}
        for mid in row:
            ans.update(adj[mid])
        reach.append(ans)
    flat_entries = sum(map(len,reach))
    check(flat_entries==32550, 'Flat index size')
    data = rows(z,'data/primary_cycles.csv')
    graphs = sorted({r['graph'] for r in data})
    primary = {(r['graph'], r['batch']): r for r in data}
    check(len(primary)==len(data)==704 and len(graphs)==11 and
          set(primary)=={(g,f'uniform-{i:02d}') for g in graphs for i in range(64)}, 'Primary keys')
    batches = rows(z,'inputs/BerkStan512.batches.csv')
    check(len(batches)==64, 'Expected 64 ordered batches')
    seen=set()
    for i,rec in enumerate(batches):
        batch = f'uniform-{i:02d}'
        check(rec['batch']==batch, 'Batch order')
        src = [int(rec[f'source_{k}']) for k in range(8)]
        prefix = f'formal8-20261126:{GRAPH}:uniform:{i}:0:'
        ranked = sorted(range(512), key=lambda v: digest((prefix+str(v)).encode()))[:8]
        check(src==ranked and tuple(sorted(src)) not in seen, 'Ordered sources: '+batch)
        seen.add(tuple(sorted(src)))
        mask=bytearray(512)
        for k,u in enumerate(src):
            for v in reach[u]:
                mask[v] |= 1<<k
        check(digest(mask)==rec['mask_sha256'], 'Result masks: '+batch)
        row=primary[GRAPH,batch]
        mids=[v for u in src for v in adj[u]]
        expanded=sum(len(adj[v]) for v in mids)
        check(len(mids)==int(row['S_commands']) and
              sum(max(1,len(adj[v])) for v in mids)==int(row['E_commands']) and
              all(expanded==int(row[x+'_'+y]) for x in ('E','S')
                  for y in ('engine_adj_reads','engine_dest_reads','engine_dest_writes')), 'Traffic: '+batch)
    layouts=rows(z,'data/fixed_index.csv')
    check(len(layouts)==33 and {(r['graph'],r['layout']) for r in layouts}==
          {(g,k) for g in graphs for k in LAYOUTS}, 'Graph/layout keys')
    positive=[]; fitting=0
    for a in layouts:
        g,k=a['graph'],a['layout']
        col='static_'+k+'_cycles'
        group=[r for r in data if r['graph']==g]
        check(a['fits'] in ('0','1') and all(bool(r[col])==(a['fits']=='1') for r in group), 'Capacity: '+g+'/'+k)
        if a['fits']=='0':
            continue
        fitting+=1
        savings=[int(r['F_cycles'])-int(r[col]) for r in group]
        total=sum(savings); n=len(group); avg=Fraction(total,n)
        wins=sum(d>0 for d in savings)
        check(avg==Fraction(a['mean_saving']) and wins==int(a['fixed_index_wins']), 'Fixed statistics: '+g+'/'+k)
        if avg<=0:
            check(not a['break_even'], 'Nonpositive mean')
            continue
        build=int(a['build_cycles']); be=ceil(build/avg)
        check(all(total>d for d in savings), 'Nonpositive leave-one-out mean')
        loo=[ceil(Fraction(build*(n-1),total-d)) for d in savings]
        check([be,min(loo),max(loo)]==[int(a[k]) for k in ('break_even','leave_one_out_min','leave_one_out_max')], 'Payback: '+g+'/'+k)
        positive.append({'graph':g,'layout':k,'queries':n,'wins':wins,'build_cycles':build,'mean_saving':float(avg),
                         'break_even':be,'leave_one_out':[min(loo),max(loo)]})
    return {'BerkStan512':{'vertices':len(adj),'adjacency_entries':len(dst),'max_degree':max(map(len,adj)),
            'sha256_csr_rows':h,'batches_checked':len(batches),'mask_bytes_checked':512*len(batches),
            'flat_entries':flat_entries,'flat_payload_bytes':4*len(off)+2*flat_entries},
            'primary':rank_summary(data),'without_BerkStan512':rank_summary([r for r in data if r['graph']!=GRAPH]),
            'without_LesMis_and_BerkStan512':rank_summary([r for r in data if r['graph'] not in (GRAPH,'LesMis')]),
            'BerkStan512_only':rank_summary([r for r in data if r['graph']==GRAPH]),
            'eligible_layouts':fitting,'layouts_with_positive_mean':positive}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('bundle',type=Path)
    parser.add_argument('--out',type=Path)
    parser.add_argument('--graph-dir',type=Path,default=Path('build'),help='Output directory of rebuild_berkstan.py')
    args=parser.parse_args()
    with ZipFile(args.bundle) as z:
        result=analyse(z,args.graph_dir)
        check(result==json.loads(z.read('expected/inputs-and-index.json')), 'Reference summary mismatch')
    text=json.dumps(result,indent=2)+'\n'
    if args.out:
        args.out.write_bytes(text.encode())
    else:
        print(text,end='')
