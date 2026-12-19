"""Independent GPU->GPU NIXL/LIBFABRIC calibration. No simulator extension.
Two spawned GPU processes, manual progress on both peers, registered buffers reused.
Measurement is post-start to observed DONE, with polling bounds; not pure wire time.
"""
import argparse,hashlib,importlib.metadata,json,multiprocessing as mp,os,time,traceback
from pathlib import Path
STREAMS=32;ITEM=2048;CONV=2949120;TEMPORAL=150994944;STATE=CONV+TEMPORAL

def parts(case,slot,stride,max_tokens):
 base=slot*stride
 att=[(base+i*max_tokens*ITEM,case['tokens']*ITEM) for i in range(STREAMS)]
 state=[(base+STREAMS*max_tokens*ITEM,CONV),(base+STREAMS*max_tokens*ITEM+CONV,TEMPORAL)]
 return {'attention':att,**({'recurrent':state} if case['mixed_state'] else {})}
def receive(conn,timeout=120):
 if not conn.poll(timeout):raise TimeoutError('Peer/parent IPC deadline exceeded')
 r=conn.recv()
 if isinstance(r,dict) and 'error' in r:raise RuntimeError(r['error'])
 return r

def agent_identity(value):
 if isinstance(value,bytes):return value.decode('utf-8',errors='strict')
 if isinstance(value,str):return value
 raise TypeError(f'Unexpected agent identity type: {type(value).__name__}')

def consume_notifications(notif_map,remote_name,remaining,seen):
 expected=agent_identity(remote_name)
 for name,messages in notif_map.items():
  for msg in list(messages):
   seen.append({'peer':agent_identity(name),'message':repr(msg)})
   if agent_identity(name)!=expected or msg not in remaining:
    raise RuntimeError(f'Unexpected notification: peer={name!r}, expected_peer={remote_name!r}, message={msg!r}, remaining={remaining!r}')
   remaining.remove(msg);messages.remove(msg)

def peer(role,conn,max_tokens,slots):
 os.environ['CUDA_VISIBLE_DEVICES']='0' if role=='sender' else '1'
 try:
  import torch
  from nixl._api import nixl_agent,nixl_agent_config,nixl_thread_sync_t
  torch.cuda.set_device(0);stride=STREAMS*max_tokens*ITEM+STATE;buffer=torch.empty(stride*slots,dtype=torch.uint8,device='cuda:0');buffer.zero_();torch.cuda.synchronize()
  config=nixl_agent_config(enable_prog_thread=False,backends=[],num_threads=0,sync_mode=nixl_thread_sync_t.NIXL_THREAD_SYNC_STRICT)
  agent=nixl_agent('transfer-'+role,config);agent.create_backend('LIBFABRIC',{});reg=agent.register_memory(buffer,backends=['LIBFABRIC'])
  conn.send({'metadata':agent.get_agent_metadata(),'ptr':buffer.data_ptr(),'capacity_bytes':buffer.numel(),'device':torch.cuda.get_device_name(0)})
  remote=receive(conn);remote_name=agent.add_remote_agent(remote['metadata']);agent.make_connection(remote_name,['LIBFABRIC']);conn.send({'connected':True})
  while True:
   # Do not leave manual progress stalled while waiting for the next control message.
   while not conn.poll(.001):agent.update_notifs(backends=['LIBFABRIC'])
   command=conn.recv()
   if command['op']=='stop':break
   case=command['case'];value=command['value'];tag=command['tag'];q=case['concurrency'];buffer.fill_(value if role=='sender' else 0);torch.cuda.synchronize()
   if role=='receiver':
    conn.send({'ready':True});seen_notifications=[];next_report=time.monotonic()+5;remaining={f'{tag}-{slot}-{kind}'.encode() for slot in range(q) for kind in parts(case,slot,stride,max_tokens)};deadline=time.monotonic()+120
    while remaining:
     if time.monotonic()>deadline:raise TimeoutError(f'Receiver notifications timed out: peer={remote_name!r}, remaining={remaining!r}, seen={seen_notifications!r}')
     notif_map=agent.update_notifs()
     consume_notifications(notif_map,remote_name,remaining,seen_notifications)
     if time.monotonic()>next_report:
      print(json.dumps({'diagnostic':'receiver_wait','remote':str(remote_name),'remaining':[repr(k) for k in remaining],'seen':seen_notifications}),flush=True);next_report=time.monotonic()+30
    torch.cuda.synchronize()
    for slot in range(q):
     for segments in parts(case,slot,stride,max_tokens).values():
      for offset,length in segments:
       if not torch.all(buffer[offset:offset+length]==value).item():raise RuntimeError('GPU data verification failed')
    conn.send({'verified':True,'notifications':q*(2 if case['mixed_state'] else 1)})
   else:
    handles=[]
    for slot in range(q):
     for kind,segments in parts(case,slot,stride,max_tokens).items():
      local=agent.get_xfer_descs([(buffer.data_ptr()+off,n,0) for off,n in segments],'VRAM')
      dest=agent.get_xfer_descs([(remote['ptr']+off,n,0) for off,n in segments],'VRAM')
      key=f'{tag}-{slot}-{kind}'.encode();t=time.perf_counter_ns();h=agent.initialize_xfer('WRITE',local,dest,remote_name,key,backends=['LIBFABRIC'])
      handles.append({'slot':slot,'kind':kind,'bytes':sum(n for _,n in segments),'descriptors':len(segments),'handle':h,'notification_tag':key.decode(),'prepare_ns':time.perf_counter_ns()-t})
    conn.send({'ready':True});assert receive(conn)['op']=='go';first=None;pending=[];done=[]
    for row in handles:
     row['start_ns']=time.perf_counter_ns();first=first or row['start_ns'];state=agent.transfer(row['handle'],notif_msg=row['notification_tag'].encode());row['post_return_ns']=time.perf_counter_ns()
     if state=='ERR':raise RuntimeError('NIXL post failed')
     if state=='DONE':row['done_polled_ns']=row['post_return_ns'];row['completion_mode']='completed_in_post';done.append(row)
     else:row['last_not_done_ns']=row['post_return_ns'];pending.append(row)
    deadline=time.monotonic()+120
    while pending:
     if time.monotonic()>deadline:raise TimeoutError('Sender completion timed out')
     for row in list(pending):
      beg=time.perf_counter_ns();state=agent.check_xfer_state(row['handle']);end=time.perf_counter_ns()
      if state=='ERR':raise RuntimeError('NIXL transfer failed')
      if state=='DONE':row['done_polled_ns']=end;row['done_call_start_ns']=beg;row['completion_mode']='observed_poll';done.append(row);pending.remove(row)
      else:row['last_not_done_ns']=beg
    rows=[]
    for row in done:
     agent.release_xfer_handle(row.pop('handle'));row['elapsed_ms']=(row['done_polled_ns']-row['start_ns'])/1e6;row['poll_interval_ms']=(row['done_polled_ns']-row.get('last_not_done_ns',row['start_ns']))/1e6;rows.append(row)
    conn.send({'transfers':rows,'burst_start_ns':first,'burst_end_ns':max(r['done_polled_ns'] for r in rows)})
  agent.remove_remote_agent(remote_name);agent.deregister_memory(reg);del agent;conn.send({'shutdown':'clean'})
 except BaseException:
  try:conn.send({'error':traceback.format_exc()})
  except Exception:pass
  raise

def run(plan_path,phase,out):
 plan=json.loads(plan_path.read_text())
 for name,digest in plan['source_sha256'].items():
  if hashlib.sha256((Path(__file__).parent/name).read_bytes()).hexdigest()!=digest:raise ValueError('Frozen benchmark source changed: '+name)
 out.mkdir(parents=True,exist_ok=False);ctx=mp.get_context('spawn');cases=plan[phase];max_tokens=max(c['tokens'] for c in cases);slots=max(c['concurrency'] for c in cases);children=[];conns={};count=0
 try:
  for role in ['sender','receiver']:
   parent,child=ctx.Pipe();proc=ctx.Process(target=peer,args=(role,child,max_tokens,slots),name='nixl-'+role);proc.start();children.append(proc);conns[role]=parent
  infos={role:receive(c) for role,c in conns.items()};conns['sender'].send(infos['receiver']);conns['receiver'].send(infos['sender'])
  for c in conns.values():assert receive(c)['connected']
  metadata={'versions':{n:importlib.metadata.version(n) for n in ['torch','sglang','nixl-cu13']},'state_layout':'byte-matched two contiguous surrogate regions; not actual48-layer state-pool striding', 'phase':phase,'case_count':len(cases),'warmup':plan['warmup'],'measurements':plan['measurements'],'plan_sha256':hashlib.sha256(plan_path.read_bytes()).hexdigest(),'job_id':os.environ.get('SLURM_JOB_ID'),'clock':'Linux perf_counter_ns, sender-only timings','timing_boundary':'before postXferReq to observed DONE; includes post, manual progress and polling, excludes buffer prep/registration/initialize_xfer','source_layout':'32 layer-contiguous BF16 streams,2048 bytes/token each; pagefragmentation not represented','state_bytes':STATE,'devices':{k:{a:b for a,b in v.items() if a!='metadata'} for k,v in infos.items()},'backend':'LIBFABRIC/CXI','manual_progress':True,'max_tokens':max_tokens,'max_concurrency':slots}
  (out/'metadata.json').write_text(json.dumps(metadata,indent=2)+'\n')
  with (out/'trials.jsonl').open('x') as journal:
   for case_index,case in enumerate(cases):
    for sample in range(plan['warmup']+plan['measurements']):
     command={'op':'prepare','case':case,'value':1+(case_index*43+sample*17)%253,'tag':f'{phase}-{case_index}-{sample}'}
     for c in conns.values():c.send(command)
     for c in conns.values():assert receive(c)['ready']
     conns['sender'].send({'op':'go'});sent=receive(conns['sender']);received=receive(conns['receiver']);assert received['verified']
     row={'case_index':case_index,'case':case,'sample':sample,'split':'warmup' if sample<plan['warmup'] else 'measurement',**sent,**received};journal.write(json.dumps(row)+'\n');journal.flush();count+=1
    print(json.dumps({'phase':phase,'case_complete':case_index,'case':case}),flush=True)
  for c in conns.values():c.send({'op':'stop'})
  for c in conns.values():assert receive(c)['shutdown']=='clean'
  for p in children:p.join(30);assert p.exitcode==0,'Peer exit failure'
  (out/'complete.json').write_text(json.dumps({'status':'complete','trials':count,'phase':phase,'plan_sha256':metadata['plan_sha256']},indent=2)+'\n')
 finally:
  for p in children:
   if p.is_alive():p.terminate();p.join(5)
   if p.is_alive():p.kill();p.join()
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--plan',type=Path,required=True);p.add_argument('--phase',choices=['calibration','validation'],required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.plan,a.phase,a.output)
