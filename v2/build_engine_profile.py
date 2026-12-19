"""Build tables only from independently observed forward events. Never infer from request TTFT."""
import argparse,collections,hashlib,json,statistics
from pathlib import Path
from capacity import extract_limits,check

def build(root):
    groups=collections.defaultdict(lambda: {'warmup':[],'measurement':[]});inventories=[];count=0;excluded_events=0
    limits=extract_limits(json.loads((root.parent/'server-info.json').read_text()))
    requested=json.loads((root.parent/'calibration/requested_points.json').read_text())
    excluded={f'point{i:03d}':check(point,limits) for i,point in enumerate(requested) if not check(point,limits)['feasible_lower_bound']}
    for path in sorted(root.glob('forward-*.jsonl')):
        for line in path.open():
            row=json.loads(line);count+=1;s=row['scenario'];phase=s.get('phase')
            if 'storage_inventory' in row:inventories.append({'pid':row['pid'],'storage_inventory':row['storage_inventory'],'allocator':row['allocator'],'device_memory':row['device_memory']})
            if s.get('point_id') in excluded:
                excluded_events+=1;continue
            if phase not in ['warmup','measurement'] or row.get('error'):continue
            kind='prefill' if row.get('extend_seq_lens') else 'decode'
            new=sum(row['extend_seq_lens']) if kind=='prefill' else 0
            context=sum(row.get('prefix_lens',[])) if kind=='prefill' else sum(row['seq_lens'])
            key=(s['requested']['split'],kind,row['batch_size'],new,context)
            groups[key][phase].append(row)
    if not count:raise RuntimeError('No observed forward events; observer may not be loaded')
    manifest_path=root.parent/'manifest.json'
    if not manifest_path.is_file():raise RuntimeError('Missing hardware calibration manifest')
    provenance=json.loads(manifest_path.read_text())
    if provenance.get('stage')!='A' or not str(provenance.get('job_id','')).isdigit():raise RuntimeError('Invalid hardware provenance')
    points=[];incomplete=[]
    for (split,kind,batch,new,context),phases in groups.items():
        measured=phases['measurement'];warm=phases['warmup']
        entry={'split':split,'kind':kind,'features':[batch,new,context],'samples':len(measured),'warmup':len(warm)}
        if len(measured)<30 or len(warm)<10:incomplete.append(entry);continue
        entry.update(wall_ms=statistics.median(r['forward_wall_ms'] for r in measured),cuda_ms=statistics.median(r['forward_cuda_ms'] for r in measured),wall_samples_ms=[r['forward_wall_ms'] for r in measured],cuda_samples_ms=[r['forward_cuda_ms'] for r in measured])
        points.append(entry)
    return {'schema_version':2,'kind':'independent_forward_calibration','origin':'independent_hardware_calibration','source_job_ids':[provenance['job_id']],'calibration_manifest_sha256':hashlib.sha256(manifest_path.read_bytes()).hexdigest(),'forward_events':count,'excluded_capacity_points':excluded,'excluded_capacity_events':excluded_events,'points':points,'training_points':[p for p in points if p['split']=='calibration'],'shape_holdout_points':[p for p in points if p['split']=='shape_holdout'],'incomplete_shapes':incomplete,'storage_inventories':inventories,'qualified_for_validation':False,'qualification_note':'Requires requested-vs-observed coverage, shape-heldout checks, transfer/memory/host profiles and DynoSim event integration.'}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('events',type=Path);p.add_argument('output',type=Path);a=p.parse_args();d=build(a.events);d['raw_source_hashes']={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in a.events.glob('forward-*.jsonl')};a.output.write_text(json.dumps(d,indent=2)+'\n')
