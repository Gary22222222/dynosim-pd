import argparse,collections,json,sys
from pathlib import Path
sys.path.insert(0,'/u/jsun20/dynosim_pd/v2')
from capacity import extract_limits,check
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('output',type=Path);a=p.parse_args();limits=extract_limits(json.loads((a.root/'server-info.json').read_text()));points=json.loads((a.root/'calibration/requested_points.json').read_text());observed=collections.defaultdict(lambda:collections.defaultdict(set));free=collections.defaultdict(list)
 for path in (a.root/'forward').glob('*.jsonl'):
  for line in path.open():
   row=json.loads(line);s=row['scenario']
   if s['phase']!='measurement':continue
   pid=s['point_id'];kind='prefill' if row.get('extend_seq_lens') else 'decode';observed[pid][kind].add(row['batch_size']);free[pid].append(row['occupancy'])
 rows=[]
 for i,point in enumerate(points):
  pid=f'point{i:03d}';assessment=check(point,limits);kinds={k:sorted(v) for k,v in observed[pid].items()};target=kinds.get(point['kind'],[])
  rows.append({'point_id':pid,'requested':point,'capacity':assessment,'observed_batches_by_forward_kind':kinds,'requested_batch_observed_in_target_kind':point['batch'] in target})
 result={'limits':limits,'points':rows,'capacity_infeasible':[x['point_id'] for x in rows if not x['capacity']['feasible_lower_bound']],'feasible_but_target_batch_missing':[x['point_id'] for x in rows if x['capacity']['feasible_lower_bound'] and not x['requested_batch_observed_in_target_kind']],'note':'Target decode batch coverage is separate from auxiliary prefill chunks. Capacity violation proves the independent requested prompts cannot all be resident; no OOM is implied.'}
 a.output.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k!='points'}))
