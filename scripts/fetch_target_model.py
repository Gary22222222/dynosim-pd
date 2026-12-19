import argparse
from pathlib import Path
import json
from huggingface_hub import snapshot_download
p=Path('/u/jsun20/dynosim_pd')
v=json.loads((p/'configs/versions.json').read_text())
parser=argparse.ArgumentParser()
parser.add_argument('--local-only',action='store_true')
args=parser.parse_args()
path=snapshot_download(repo_id=v['model_id'],revision=v['model_revision'],cache_dir=str(p/'.hf-cache/hub'),allow_patterns=['*.json','*.safetensors','*.model','*.txt','*.tiktoken','*.jinja'],max_workers=4,local_files_only=args.local_only)
root=Path(path)
index=root/'model.safetensors.index.json'
if not index.is_file():raise RuntimeError('Missing weight index: '+str(root))
shards=sorted(set(json.loads(index.read_text())['weight_map'].values()))
missing=[name for name in shards if not (root/name).is_file() or (root/name).stat().st_size==0]
for name in ['config.json','tokenizer.json','tokenizer_config.json']:
    if not (root/name).is_file():missing.append(name)
if missing:raise RuntimeError('Incomplete snapshot: '+repr(missing))
print(path)
