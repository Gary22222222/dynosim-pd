"""Three-turn PD functional smoke; content-chunk timing is only a proxy."""
import asyncio,json,time,sys
from pathlib import Path
import aiohttp
async def main():
    out=Path(sys.argv[1]);base='http://127.0.0.1:30002/v1';records=[];messages=[]
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=600)) as session:
        async with session.get(base+'/models') as r:
            r.raise_for_status();models=json.loads(await r.text())['data'];model=models[0]['id']
        for i,prompt in enumerate(['Remember the identifier amber-42. What is 2+2? Answer briefly.','What identifier did I ask you to remember? Answer briefly.','Tool result: the count is 7. Add 3 and answer briefly.']):
            messages.append({'role':'user','content':prompt})
            payload={'model':model,'messages':messages,'stream':True,'max_tokens':128,'temperature':0,'chat_template_kwargs':{'enable_thinking':False},'stream_options':{'include_usage':True}}
            start=time.perf_counter_ns();first=last=done=None;content='';usage=None;chunks=[]
            async with session.post(base+'/chat/completions',json=payload) as r:
                r.raise_for_status()
                async for raw in r.content:
                    line=raw.decode().strip()
                    if not line.startswith('data:'):continue
                    data=line[5:].strip();now=time.perf_counter_ns()
                    if data=='[DONE]':done=now;break
                    obj=json.loads(data)
                    if obj.get('error'):raise RuntimeError(obj['error'])
                    if obj.get('usage'):usage=obj['usage']
                    choices=obj.get('choices') or []
                    text=choices[0].get('delta',{}).get('content') if choices else None
                    if text:
                        if first is None:first=now
                        last=now;content+=text;chunks.append({'time_ns':now,'content':text})
            row={'turn':i,'success':done is not None and first is not None,'content':content,'usage':usage,'start_ns':start,'first_content_ns':first,'last_content_chunk_ns':last,'done_ns':done,'content_chunks':chunks,'kind':'functional_smoke_not_benchmark'}
            records.append(row);(out/'functional_requests.json').write_text(json.dumps(records,indent=2)+'\n')
            if not row['success']:raise RuntimeError('Missing content or DONE: '+str(i))
            messages.append({'role':'assistant','content':content})
    print('Three PD turns returned content; semantic/state correctness requires output review.',flush=True)
if __name__=='__main__':asyncio.run(main())
