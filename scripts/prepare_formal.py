"""Freeze tokenized requests using the existing serving environment."""
from pathlib import Path
import copy,hashlib,json
from transformers import AutoTokenizer
p=Path('/u/jsun20/dynosim_pd')
cfg=json.loads((p/'configs/formal_v1.json').read_text())
v=json.loads((p/'configs/versions.json').read_text())
model=p/'.hf-cache/hub/models--Qwen--Qwen3.8-27B/snapshots'/v['model_revision']
tok=AutoTokenizer.from_pretrained(str(model),local_files_only=True)
trace=Path(cfg['trace_path']);data=json.loads(trace.read_text())
assert set(x['instance_id'] for x in data['measurement']).isdisjoint(x['instance_id'] for x in data['warmup'])
root=Path(cfg['results_root'])/'inputs';root.mkdir(parents=True,exist_ok=True)
files=[];maxlen=0
for rep,order in enumerate(cfg['orders']):
 for concurrency in order:
  target=root/f'rep{rep}-c{concurrency}.jsonl'
  if target.exists():raise RuntimeError('Refusing to overwrite frozen inputs: '+str(target))
  rows=[]
  for phase,count,turns in [('warmup',cfg['warmup_sessions'],cfg['warmup_turns']),('measurement',cfg['measurement_sessions'],cfg['turns'])]:
   for i in range(count):
    issue=data[phase][i%len(data[phase])]
    selected=issue['turns'][-turns:] if phase=='warmup' else issue['turns'][:turns]
    assert len(selected)==turns
    sid=f'formal-v1-r{rep}-c{concurrency}-{phase}-{i:02d}'
    for step,turn in enumerate(selected):
     messages=copy.deepcopy(turn['messages'])
     messages[0]['content']=f'Replay session {sid}.\n'+messages[0]['content']
     encoded=tok.apply_chat_template(messages,tokenize=True,add_generation_prompt=True,enable_thinking=False)
     ids=encoded['input_ids'] if hasattr(encoded,'keys') else encoded
     if ids and isinstance(ids[0],list):
      assert len(ids)==1
      ids=ids[0]
     assert isinstance(ids,list) and all(isinstance(x,int) for x in ids)
     assert len(ids)+cfg['output_tokens']<=cfg['context_length'],(sid,step,len(ids))
     maxlen=max(maxlen,len(ids))
     rows.append({'rid':sid+f'-t{step:02d}','session_id':sid,'phase':phase,'turn':step,'trace_turn':turn['turn'],'issue':issue['instance_id'],'input_ids':ids,'input_sha256':hashlib.sha256(json.dumps(ids,separators=(',',':')).encode()).hexdigest(),'output_tokens':cfg['output_tokens']})
  with target.open('x') as f:
   for row in rows:f.write(json.dumps(row,separators=(',',':'))+'\n')
  files.append({'file':str(target),'sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'requests':len(rows)})
manifest={'series':cfg['series'],'model':v['model_id'],'revision':v['model_revision'],'trace_sha256':hashlib.sha256(trace.read_bytes()).hexdigest(),'config_sha256':hashlib.sha256((p/'configs/formal_v1.json').read_bytes()).hexdigest(),'max_input_tokens':maxlen,'files':files}
(root/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print(json.dumps({'files':len(files),'max_input_tokens':maxlen,'manifest':str(root/'manifest.json')}))
