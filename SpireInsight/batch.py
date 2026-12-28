"""Resumable local analysis. Each stage is bound to the trace, runtime and source."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import gzip
import hashlib
import json
import os
from pathlib import Path
import tempfile

from . import timeline as t

HERE = Path(__file__).resolve().parent
CACHE = HERE/'private'/'analysis'
STAGES = ('paired', 'decisions', 'attribution', 'strategy')
CHUNK = 55


def encode(data):
    return json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':')).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def signature(stage, trace):
    files = ['batch.py','timeline.py','capture.py',stage+'.py']
    return digest(encode(trace)+b''.join((HERE/f).read_bytes().replace(b'\r\n',b'\n') for f in files))


def atomic(path, data):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(data)
    os.replace(f.name,path)


def target(stage, key, start):
    return CACHE/stage/key/f'{start}.json'


def read_chunk(path):
    record=json.loads(path.read_bytes())
    if digest(encode(record['rows']))!=record['checksum']:
        raise ValueError('analysis checkpoint damaged')
    return record['rows']


def process(stage,key,start,stop,path):
    trace = json.loads(path.read_bytes())
    if key!=signature(stage,trace):
        raise ValueError('inputs changed while running')
    ep = t.replay(start,trace)
    rows = []
    cache = {}
    if stage=='strategy':
        from .strategy import summarize
        rows.append(summarize(trace))
    else:
        for i in range(start,stop):
            node=trace['nodes'][i]
            t._check_node(ep,i,node)
            if stage=='paired':
                from .paired import run
                preferred,opts=t._policy(ep,ep.observation(),node['kind'])
                if preferred!=node['preferred'] or opts!=node['options']:
                    raise ValueError(f'policy mismatch at step {i}')
                result=run(ep,node,cache=cache)
            elif stage=='decisions':
                from .decisions import explain
                result=explain(ep.copy(),node)
            else:
                from .attribution import analyze
                result=analyze(ep.copy(),node)
            rows.append(dict(index=i,result=result))
            if bool(ep.step(node['chosen']))!=(i==trace['steps']-1):
                raise ValueError(f'unexpected terminal at step {i}')
            if ep.done and t._finish(ep,node['act']) != (trace['terminal'],None,trace['win']):
                raise ValueError('terminal differs from trace')
    atomic(target(stage,key,start),encode(dict(checksum=digest(encode(rows)),rows=rows)))
    return start


def assemble(path, stage, workers):
    trace=json.loads(path.read_bytes())
    key=signature(stage,trace)
    count=1 if stage=='strategy' else trace['steps']
    starts=range(0,count,CHUNK)
    jobs=[]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        for start in starts:
            output=target(stage,key,start)
            if output.exists():
                try:
                    read_chunk(output)
                    continue
                except (ValueError, KeyError):
                    pass
            jobs.append(pool.submit(process,stage,key,start,min(count,start+CHUNK),path))
        print(stage,'cached',len(starts)-len(jobs),'of',len(starts),flush=True)
        for i,job in enumerate(as_completed(jobs)):
            print(stage,i+1,'/',len(jobs),'chunk',job.result(),flush=True)
    records=[r for start in starts for r in read_chunk(target(stage,key,start))]
    if len(records)!=count or (stage!='strategy' and any(r['index']!=i for i,r in enumerate(records))):
        raise ValueError('incomplete analysis')
    return records[0] if stage=='strategy' else [r['result'] for r in records]


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--stage',choices=STAGES)
    parser.add_argument('--workers',type=int,default=4)
    parser.add_argument('--trace',type=Path,default=t.TRACE)
    parser.add_argument('--output',type=Path,default=HERE/'coach.json.gz')
    args=parser.parse_args()
    if args.stage:
        assemble(args.trace,args.stage,args.workers)
    else:
        from .coach import build
        build(args.trace,args.output,args.workers)
