"""Build immutable dual-track and load-holdout inputs; never edit serving packages."""
import copy,hashlib,json
from pathlib import Path
from transformers import AutoTokenizer
P=Path('/u/jsun20/dynosim_pd');cfg=json.loads((P/'configs/formal_v2.json').read_text())
model=P/'.hf-cache/hub/models--Qwen--Qwen3.8-27B/snapshots'/cfg['revision']
tok=AutoTokenizer.from_pretrained(str(model),local_files_only=True)
trace=Path(cfg['trace_path']);data=json.loads(trace.read_text())
assert {x['instance_id'] for x in data['measurement']}.isdisjoint(x['instance_id'] for x in data['warmup'])
root=Path(cfg['results_root'])/'inputs';root.mkdir(parents=True,exist_ok=True)
if (root/'manifest.json').exists():raise RuntimeError('Input manifest already frozen; refusing overwrite')
files=[];maximum=0
cases=[]
for rep,order in enumerate(cfg['orders']):
    for c in order:
        for track in cfg['tracks']:cases.append((f'rep{rep}-c{c}-{track}',f'rep{rep}-c{c}',track,c,cfg['sessions'],0,'validation',rep))
for i,h in enumerate(cfg['holdout']):cases.append((f'holdout{i}',f'holdout{i}',h['track'],h['concurrency'],cfg['holdout_sessions'],h['tool_delay_ms'],'load_holdout',None))
for name,prefix,track,concurrency,sessions,delay,split,rep in cases:
    target=root/(name+'.jsonl');rows=[]
    for phase,count,turns in [('warmup',cfg['warmup_sessions'],cfg['warmup_turns']),('measurement',sessions,cfg['turns'])]:
        for i in range(count):
            issue=data[phase][i%len(data[phase])];selected=issue['turns'][-turns:] if phase=='warmup' else issue['turns'][:turns]
            for step,turn in enumerate(selected):
                messages=copy.deepcopy(turn['messages']);messages[0]['content']=f'Replay session v2-{prefix}-{phase}-{i}.\n'+messages[0]['content']
                encoded=tok.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,enable_thinking=False)
                ids=encoded['input_ids'] if hasattr(encoded,'keys') else encoded
                if ids and isinstance(ids[0],list):assert len(ids)==1;ids=ids[0]
                assert isinstance(ids,list) and all(isinstance(x,int) for x in ids)
                maximum=max(maximum,len(ids));out=cfg['tracks'][track]
                assert len(ids)+out['output_tokens']<=cfg['context_length']
                sid=f'v2-{name}-{phase}-{i}'
                rows.append({'rid':sid+f'-t{step}','session_id':sid,'phase':phase,'turn':step,'trace_turn':turn['turn'],'issue':issue['instance_id'],'input_ids':ids,'input_sha256':hashlib.sha256(json.dumps(ids,separators=(',',':')).encode()).hexdigest(),'track':track,'rep':rep,'split':split,'concurrency':concurrency,'tool_delay_ms':delay,**out})
    with target.open('x') as f:
        for row in rows:f.write(json.dumps(row,separators=(',',':'))+'\n')
    files.append({'file':str(target),'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'requests':len(rows),'track':track,'split':split,'concurrency':concurrency,'rep':rep})
manifest={'schema_version':2,'model':cfg['model'],'revision':cfg['revision'],'config_sha256':hashlib.sha256((P/'configs/formal_v2.json').read_bytes()).hexdigest(),'trace_sha256':hashlib.sha256(trace.read_bytes()).hexdigest(),'max_input_tokens':maximum,'files':files}
(root/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print(json.dumps({'files':len(files),'max_input_tokens':maximum,'root':str(root)}))
