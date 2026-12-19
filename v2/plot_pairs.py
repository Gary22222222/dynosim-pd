"""Publication-style figures from actual paired CSVs; refuses missing real/sim data."""
import argparse,csv,collections,math
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

def main(args):
    rows=list(csv.DictReader(args.input.open()))
    if not rows:raise ValueError('No paired results')
    groups=collections.defaultdict(list)
    for r in rows:
        a,b=float(r['real']),float(r['sim'])
        if not all(math.isfinite(x) and x>=0 for x in [a,b]):raise ValueError('Invalid real/sim pair')
        r['_a'],r['_b']=a,b;groups[(r['metric'],r['statistic'],r['unit'])].append(r)
    args.output.mkdir(parents=True,exist_ok=False)
    for (metric,stat,unit),data in groups.items():
        safe=''.join(c if c.isalnum() or c in '-_' else '_' for c in metric+'_'+stat)
        fig,axes=plt.subplots(1,3,figsize=(12,3.4),constrained_layout=True)
        hi=max([r['_a'] for r in data]+[r['_b'] for r in data]);hi=hi*1.05 or 1
        for track in sorted({r['track'] for r in data}):
            subset=[r for r in data if r['track']==track]
            axes[0].scatter([r['_a'] for r in subset],[r['_b'] for r in subset],label=track)
            errors=[100*(r['_b']-r['_a'])/r['_a'] for r in subset if r['_a']>0]
            if errors:axes[1].hist(errors,bins=min(10,max(1,len(errors))),alpha=.5,label=track)
            by_c=collections.defaultdict(list)
            for r in subset:by_c[int(r['concurrency'])].append(r)
            xs=sorted(by_c)
            axes[2].plot(xs,[sum(r['_a'] for r in by_c[x])/len(by_c[x]) for x in xs],marker='o',label=track+' measured')
            axes[2].plot(xs,[sum(r['_b'] for r in by_c[x])/len(by_c[x]) for x in xs],marker='x',linestyle='--',label=track+' simulated')
        axes[0].plot([0,hi],[0,hi],color='gray',linestyle='--');axes[0].set(xlabel='Measured ('+unit+')',ylabel='Simulated ('+unit+')')
        axes[1].set(xlabel='Signed error (%)',ylabel='Paired configurations');axes[2].set(xlabel='Session concurrency',ylabel=metric+' ('+unit+')')
        for ax in axes:ax.grid(alpha=.2);ax.legend(fontsize=7)
        fig.suptitle(metric+' / '+stat);fig.savefig(args.output/(safe+'.png'),dpi=200);fig.savefig(args.output/(safe+'.pdf'));plt.close(fig)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('input',type=Path);p.add_argument('output',type=Path);main(p.parse_args())
