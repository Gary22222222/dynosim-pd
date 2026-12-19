"""Opt-in project-local calibration observer; installed SGLang files are untouched."""
import functools,importlib.abc,importlib.machinery,json,os,sys,time
from pathlib import Path
TARGET='sglang.srt.model_executor.model_runner'
def install(module):
    cls=module.ModelRunner
    if getattr(cls.forward,'_dynosim_observed',False):return
    original=cls.forward
    inventory_written=False
    @functools.wraps(original)
    def observed(self,batch,*args,**kwargs):
        nonlocal inventory_written
        now=time.perf_counter()
        if now-getattr(self,'_dynosim_memory_last_sample',-1)<.1:return original(self,batch,*args,**kwargs)
        self._dynosim_memory_last_sample=now
        scenario={'phase':'observational_memory_only','role':os.environ.get('DYNOSIM_WORKER_ROLE','unknown'),'cuda_synchronization_added':False}
        import torch
        device=self.device
        def ints(x):
            if x is None:return []
            return [int(v) for v in (x.detach().cpu().tolist() if hasattr(x,'detach') else x)]
        row={'schema_version':2,'pid':os.getpid(),'wall_ns':time.time_ns(),'monotonic_ns':time.perf_counter_ns(),'scenario':scenario,'mode':str(batch.forward_mode),'batch_size':int(batch.batch_size)}
        if not inventory_written:
            seen=set();entries=[]
            def visit(value,path,depth=0):
                if isinstance(value,torch.Tensor):
                    store=value.untyped_storage();key=(str(value.device),store.data_ptr())
                    if key in seen:return
                    seen.add(key);entries.append({'path':path,'shape':list(value.shape),'dtype':str(value.dtype),'device':str(value.device),'storage_bytes':store.nbytes()})
                elif depth<5 and isinstance(value,(list,tuple)):
                    for i,item in enumerate(value):visit(item,path+'.'+str(i),depth+1)
                elif depth<5 and isinstance(value,dict):
                    for name,item in value.items():visit(item,path+'.'+str(name),depth+1)
                elif depth<4 and hasattr(value,'__dict__'):
                    for name,item in vars(value).items():
                        if not callable(item) and not name.startswith('__'):visit(item,path+'.'+name,depth+1)
            for name,tensor in self.model.named_parameters():visit(tensor,'weights.'+name)
            for name,tensor in self.model.named_buffers():visit(tensor,'model_buffers.'+name)
            pool=getattr(self,'token_to_kv_pool',None)
            visit(getattr(pool,'full_kv_pool',pool),'attention_pool')
            visit(getattr(pool,'mamba_pool',None),'recurrent_pool')
            req=getattr(self,'req_to_token_pool',None);visit(getattr(req,'req_to_token',None),'request_table')
            row['storage_inventory']=entries;inventory_written=True
        occupancy={}
        for name,allocator in [('attention',getattr(self,'token_to_kv_pool_allocator',None)),('recurrent',getattr(getattr(self,'req_to_token_pool',None),'mamba_allocator',None)),('requests',getattr(self,'req_to_token_pool',None))]:
            if allocator is None:continue
            entry={}
            for field in ['size','size_full','page_size','pre_alloc_size','_alloc_size']:
                value=getattr(allocator,field,None)
                if isinstance(value,(int,float)):entry[field]=value
            available=getattr(allocator,'available_size',None)
            if callable(available):
                try:entry['available']=int(available())
                except (TypeError,ValueError):entry['available']=None
            if name=='requests' and isinstance(getattr(allocator,'_alloc_size',None),int):
                entry['allocatable_capacity']=allocator._alloc_size-1
                entry['capacity_note']='includes decode preallocation; excludes padding slot zero'
            occupancy[name]=entry
        row['occupancy']=occupancy
        pool=getattr(self,'token_to_kv_pool',None);state_pool=getattr(pool,'mamba_pool',None)
        row['pool_capacities']={'attention_token_slots':getattr(pool,'size',None),'state_slots':getattr(state_pool,'size',None),'page_size':getattr(pool,'page_size',None)}
        import psutil
        row['host_process_rss_bytes']=psutil.Process().memory_info().rss
        t0=time.perf_counter_ns()
        try:result=original(self,batch,*args,**kwargs)
        except Exception as exc:row['error']=repr(exc);raise
        finally:
            row['observed_forward_host_return_ms_not_gpu_time']=(time.perf_counter_ns()-t0)/1e6
            row['allocator']={'allocated':torch.cuda.memory_allocated(device),'reserved':torch.cuda.memory_reserved(device),'peak_allocated':torch.cuda.max_memory_allocated(device),'peak_reserved':torch.cuda.max_memory_reserved(device)}
            free,total=torch.cuda.mem_get_info(device);row['device_memory']={'free':free,'total':total}
            dest=Path(os.environ['DYNOSIM_MEMORY_DIR']);dest.mkdir(parents=True,exist_ok=True)
            with (dest/f'memory-{os.getpid()}.jsonl').open('a') as stream:stream.write(json.dumps(row)+'\n')
        return result
    observed._dynosim_observed=True;cls.forward=observed
class Finder(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname!=TARGET:return None
        spec=importlib.machinery.PathFinder.find_spec(fullname,path)
        if spec is None:return None
        original=spec.loader
        class Loader(importlib.abc.Loader):
            def create_module(self,spec):
                fn=getattr(original,'create_module',None)
                return fn(spec) if fn else None
            def exec_module(self,module):original.exec_module(module);install(module)
        spec.loader=Loader();return spec
if os.environ.get('DYNOSIM_MEMORY_DIR'):sys.meta_path.insert(0,Finder())

if os.environ.get('DYNOSIM_TRANSFER_DIR'):
    class TransferFinder(importlib.abc.MetaPathFinder):
        def find_spec(self,fullname,path=None,target=None):
            if fullname!='sglang.srt.disaggregation.nixl.conn':return None
            spec=importlib.machinery.PathFinder.find_spec(fullname,path)
            if spec is None:return None
            original=spec.loader
            class Loader(importlib.abc.Loader):
                def create_module(self,spec):
                    fn=getattr(original,'create_module',None)
                    return fn(spec) if fn else None
                def exec_module(self,module):
                    original.exec_module(module)
                    from transfer_observer import install
                    install(module)
            spec.loader=Loader();return spec
    sys.meta_path.insert(0,TransferFinder())
