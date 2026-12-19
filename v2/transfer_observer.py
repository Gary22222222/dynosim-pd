"""Opt-in wrappers around existing TP=PP=1 NIXL calls; completion is polled, not assumed."""
import functools,inspect,json,os,threading,time
from pathlib import Path
_pending={};_lock=threading.Lock()
def emit(row):
    root=Path(os.environ['DYNOSIM_TRANSFER_DIR']);root.mkdir(parents=True,exist_ok=True)
    row.update(pid=os.getpid(),wall_ns=time.time_ns())
    with (root/f'transfer-{os.getpid()}.jsonl').open('a') as f:f.write(json.dumps(row)+'\n')
def install(module):
    cls=module.NixlKVManager
    if getattr(cls,'_dynosim_transfer_observed',False):return
    orig_init=cls.__init__
    @functools.wraps(orig_init)
    def init(self,*args,**kwargs):
        orig_init(self,*args,**kwargs);agent_cls=type(self.agent)
        if not getattr(agent_cls.check_xfer_state,'_dynosim_observed',False):
            original=agent_cls.check_xfer_state
            @functools.wraps(original)
            def check(agent,handle):
                t=time.perf_counter_ns();state=original(agent,handle);observed_end=time.perf_counter_ns();key=(id(agent),str(handle))
                with _lock:
                    record=_pending.get(key)
                    if record:
                        if state in ['DONE','ERR']:
                            finished=_pending.pop(key);finished.update(event='completion_poll',state=state,done_polled_ns=observed_end,done_call_start_ns=t,completion_observation='first DONE call return; includes progress/poll delay' );emit(finished)
                        else:record['last_not_done_ns']=t
                return state
            check._dynosim_observed=True;agent_cls.check_xfer_state=check
    cls.__init__=init
    for name,kind in [('_send_kvcache_generic','attention_or_other_state'),('_send_mamba_state','recurrent')]:
        original=getattr(cls,name);signature=inspect.signature(original)
        def factory(original,signature,kind):
            @functools.wraps(original)
            def send(self,*args,**kwargs):
                bound=signature.bind(self,*args,**kwargs);bound.apply_defaults();a=bound.arguments
                row={'event':'submit','kind':kind,'start_ns':time.perf_counter_ns(),'notif':a['notif'],'peer':a['peer_name'],'tp_pp_requirement':'1/1'}
                try:
                    if kind=='recurrent':
                        if a['src_layer_ids']!=a['dst_layer_ids']:raise ValueError('Layer mapping requires descriptor-level audit')
                        lengths=a['src_state_item_lens'];src=a['src_state_data_ptrs'];dst=a['dst_state_data_ptrs'];count=len(a['prefill_state_indices'])
                    else:lengths=a['item_lens'];src=a['src_data_ptrs'];dst=a['dst_data_ptrs'];count=len(a['prefill_data_indices']);row['state_type']=str(a['state_type'])
                    if not len(lengths)==len(src)==len(dst):raise ValueError('Descriptor mapping lengths differ')
                    row['bytes']=count*sum(n for n,x,y in zip(lengths,src,dst) if n and x and y)
                    row['byte_source']='actual TP1 transfer item lengths/indices; not tensor-count formula'
                except Exception as exc:row['bytes']=None;row['byte_error']=repr(exc)
                handle=original(self,*args,**kwargs);row['post_return_ns']=time.perf_counter_ns();row['handle']=str(handle)
                if handle:
                    with _lock:_pending[(id(self.agent),str(handle))]=row
                emit(dict(row));return handle
            return send
        setattr(cls,name,factory(original,signature,kind))
    original=cls.add_transfer_request;signature=inspect.signature(original)
    @functools.wraps(original)
    def enqueue(self,*args,**kwargs):
        b=signature.bind(self,*args,**kwargs);b.apply_defaults();a=b.arguments
        emit({'event':'enqueue','time_ns':time.perf_counter_ns(),'room':a['bootstrap_room'],'chunk_id':a['chunk_id'],'is_last_chunk':a['is_last_chunk'],'kv_indices':len(a['kv_indices'])})
        return original(self,*args,**kwargs)
    cls.add_transfer_request=enqueue;cls._dynosim_transfer_observed=True
