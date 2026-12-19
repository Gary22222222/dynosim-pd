"""Per-PID RSS samples including descendants; not unique physical memory."""
import json,signal,sys,time
from pathlib import Path
import psutil
running=True
def stop(*args):
 global running
 running=False
signal.signal(signal.SIGTERM,stop);signal.signal(signal.SIGINT,stop)
path=Path(sys.argv[1]);roots=[int(x) for x in sys.argv[2:]]
with path.open('x') as f:
 while running:
  sample={'wall_ns':time.time_ns(),'monotonic_ns':time.perf_counter_ns(),'processes':[]};seen=set()
  for root in roots:
   try:processes=[psutil.Process(root)]+psutil.Process(root).children(recursive=True)
   except psutil.Error:continue
   for process in processes:
    try:
     if process.pid not in seen:sample['processes'].append({'pid':process.pid,'root_pid':root,'rss_bytes':process.memory_info().rss});seen.add(process.pid)
    except psutil.Error:pass
  f.write(json.dumps(sample)+'\n');f.flush();time.sleep(.1)
