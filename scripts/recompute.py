"""Reanalyse the processed Reach8 evidence using only Python 3.10+ standard library."""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
from statistics import median, mean
from zipfile import ZipFile

SW = ('direct_cycles','queue_cycles','dense_cycles','bitmap_cycles','pull_cycles')
IX = ('static_flat_cycles','static_dense_cycles','static_sparse_cycles')
CAT = ('entry_wins', 'row_only_wins', 'full_only_wins', 'software_wins', 'boundary_tie')


def require(x, message):
    if not x:
        raise ValueError(message)


def rank(e,s,f,b):
    require(f <= s < e, 'Expected strictly faster whole-row simple and F no slower than S')
    if b in (e,s,f):
        return CAT[4]
    return CAT[0] if e < b else CAT[1] if s < b else CAT[2] if f < b else CAT[3]


def analyse(z):
    def records(path):
        f=z.open('data/'+path)
        with io.TextIOWrapper(gzip.GzipFile(fileobj=f) if path.endswith('.gz') else f, encoding='utf-8', newline='') as t:
            yield from csv.DictReader(t)

    ledger = dict(line.split('  ',1)[::-1] for line in z.read('SHA256SUMS.txt').decode().splitlines())
    require(len(z.namelist()) == len(set(z.namelist())) and set(z.namelist()) - {'SHA256SUMS.txt'} == set(ledger),
            'ZIP has untracked or duplicate members')
    for member,digest in ledger.items():
        require(hashlib.sha256(z.read(member)).hexdigest()==digest, 'SHA-256 mismatch: '+member)

    counts=[Counter(),Counter()]
    t=defaultdict(list)
    reversal_graphs=Counter()
    tx=Counter()
    keys={}
    original_crossovers=Counter()
    primary=[]
    for r in records('primary_cycles.csv'):
        k=(r['graph'], r['batch'])
        require(k not in keys, f'Duplicate key {k}')
        e,s,f=[int(r[a+'_cycles']) for a in ('E','S','F')]
        require(f>0, f'Nonpositive cycles: {k}')
        keys[k]=(s,f)
        sw=min(int(r[n]) for n in SW)
        fitting=r['eligible_layouts'].split('|') if r['eligible_layouts'] else []
        require(set(fitting)=={n.split('_')[1] for n in IX if r[n]}, f'Eligibility mismatch: {k}')
        eligible=min([sw,*[int(r[n]) for n in IX if r[n]]])
        a,b=rank(e,s,f,sw),rank(e,s,f,eligible)
        counts[0][a]+=1
        counts[1][b]+=1
        if a==CAT[1]:
            reversal_graphs[k[0]]+=1
            original_crossovers[b]+=1
        t[k[0]].append(Fraction(e,s))
        primary.append((k, Fraction(sw,f), Fraction(eligible,f)))
        require(int(r['pis_cycles'])==f and r['pis_counters_and_masks_match']=='1', f'PIS mismatch: {k}')
        for col in ('engine_adj_reads','engine_dest_reads','engine_dest_writes'):
            require(r['E_'+col]==r['S_'+col], f'Granularity control mismatch: {k}/{col}')
        for col in ('commands','insn_tx'):
            for p in ('E','S'): tx[p+'_'+col]+=int(r[p+'_'+col])
    require(len(t)==11 and all(len(v)==64 for v in t.values()), 'Expected 11 graphs × 64 primary batches')
    observed = [{k:c[k] for k in CAT} for c in counts]

    errors=0
    fact_n=0
    fact_keys=set()
    wsum=hsum=0
    p_counts={}
    for r in records('factorial_cycles.csv'):
        diff=int(r['always_cycles'])-int(r['buffer_cycles'])
        w=int(r['always_mask_stores'])-int(r['buffer_mask_stores'])
        h=int(r['always_adj_reads'])-int(r['buffer_adj_reads'])
        errors+=diff!=3*w+2*h
        fact_n+=1
        if r['split']=='formal' and r['family']=='uniform':
            k=(r['graph'],r['batch'])
            require(k not in fact_keys and keys.get(k)==(int(r['always_cycles']),int(r['buffer_cycles'])),
                    f'Misaligned factorial times: {k}')
            fact_keys.add(k)
            wsum+=w
            hsum+=h
            p_counts[k]=int(r['buffer_mask_loads']),w
    require(fact_keys == set(keys), 'Factorial inputs missing')
    static_winners_high=sum(
        rt_static<1 and p_counts[k][0]>500 and 2*p_counts[k][1]>p_counts[k][0]
        for k,_,rt_static in primary)

    waits=(0,1,4)
    margins=defaultdict(list)
    transitions=[]
    nwait=0
    for r in records('wait_cycles.csv.gz'):
        ds=[]
        for i in waits:
            f=int(r[f'wait{i}_buffer_cycles'])
            d=min(int(r[f'wait{i}_{j}']) for j in SW)-f
            ds.append(d)
            margins[i].append(d)
        if len(set((x>0)-(x<0) for x in ds))!=1:
            transitions.append({'graph':r['graph'],'batch':r['batch'],'round':int(r['round']),
                 'rows':int(r['rows']),'empty_rows':int(r['empty']),'second_hop_entries':int(r['second_hop']),
                 'software_minus_full_cycles':dict(zip(map(str,waits),ds))})
        nwait+=1

    dispatcher=defaultdict(list)
    for r in records('resident_dispatch.csv'):
        h,i,h0,T=(int(r[x]) for x in ('forced_full','forced_flat','standalone_full','selector'))
        choose_flat=int(r['I'])<=8+2*int(r['D'])
        require(r['chosen']==('flat' if choose_flat else 'full'),'Route-rule mismatch')
        R=i if choose_flat else h
        oracle=h-min(h,i)
        regret=R-min(h,i)
        check=T-R
        image_gap=h-h0
        require(h0-T == oracle-regret-check-image_gap, 'Dispatch difference does not reconcile')
        dispatcher[r['graph']].append((int(R<max(h,i)),int(h==i),oracle,regret,check,h0-T))
    dsumm={g:dict(n=len(v),strictly_faster=sum(x[0] for x in v),ties=sum(x[1] for x in v),
                  mean_hindsight_saving=mean(x[2] for x in v),mean_regret=mean(x[3] for x in v),
                  mean_dispatch=mean(x[4] for x in v),mean_net_vs_standalone=mean(x[5] for x in v))
           for g,v in dispatcher.items()}
    positive=[(r['graph'],r['layout'],r['break_even']) for r in records('fixed_index.csv')
              if r['fits']=='1' and Decimal(r['mean_saving'])>0]
    return {
        'primary_batches':len(primary),'zero_added_wait_rankings':dict(zip(('on_demand','static_eligible'),observed)),
        'on_demand_70_under_static_policy':dict(sorted(original_crossovers.items())),
        'median_on_demand_over_F':float(median(d for _,d,_ in primary)),
        'median_static_eligible_over_F':float(median(i for _,_,i in primary)),
        'median_E_over_S':float(median(v for g in t.values() for v in g)),
        'median_E_over_S_without_LesMis_and_BerkStan512':float(median(v for g in t if g not in ('LesMis','BerkStan512') for v in t[g])),
        'on_demand_reversals_by_graph':dict(sorted(reversal_graphs.items())),
        'E_S_count_sums':dict(sorted(tx.items())),
        'static_software_wins_high_expansion_high_unchanged':static_winners_high,
        'primary_PIS_matches':len(primary),'factorial_batches':fact_n,'factorial_residual_nonzero':errors,
        'primary_avoided_writes':wsum,'primary_avoided_reads':hsum,
        'wait_sweep_batches':nwait,
        'wait_software_wins':{str(i):sum(d<0 for d in margins[i]) for i in waits},
        'wait_rank_changes':transitions,'resident_dispatch':dsumm,'fixed_layouts_positive_mean':positive}


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('bundle',type=Path)
    p.add_argument('--out',type=Path,help='write JSON to this file (default: stdout)')
    a=p.parse_args()
    with ZipFile(a.bundle) as z:
        result=analyse(z)
    text=json.dumps(result,indent=2,ensure_ascii=False)+'\n'
    if a.out:
        a.out.write_bytes(text.encode('utf-8'))
    else:
        print(text,end='')
