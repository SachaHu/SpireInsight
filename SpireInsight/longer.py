"""Spend a bounded second-stage budget on contested strategic choices."""
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
import json
from . import timeline as t
from .batch import CACHE, encode, digest, atomic, signature
from .paired import alternative

KINDS=('map','card_reward','campfire','boss_relic','shop','event','deck_select')
WORLDS=3


def select(trace):
    best={}
    for node in trace['nodes']:
        if node['kind'] not in KINDS or not node['branchable']:
            continue
        b=alternative(node)
        options={o['action']:o for o in node['options']}
        if options[b]['label']==options[node['chosen']]['label']:
            continue
        score=options[b]['probability']
        k=(node['act'],node['kind'])
        if k not in best or score>best[k][0]:
            best[k]=(score,node['index'],b)
    return sorted(best.values(),key=lambda entry:entry[1])


def one(path,index,b,score):
    t.TRACE=path
    n=t.timeline()['nodes'][index]
    result=t.compare(index,n['chosen'],b,WORLDS,short=True)
    result['alternative_probability']=score
    return result


def compile_cases(path,workers):
    path=Path(path).resolve()
    trace=json.loads(path.read_bytes())
    version=signature('paired',trace)
    upstream=t.UPSTREAM
    files=[upstream/'models'/model/file for model in ('w_p3c10','v_c10') for file in ('agent.json','agent.npz')]
    versions={str(p.relative_to(upstream)):digest(p.read_bytes()) if p.is_file() else None for p in files}
    code=b''.join(p.read_bytes().replace(b'\r\n',b'\n') for p in
                  (Path(__file__),Path(__file__).with_name('alignment.py')))
    key=digest(encode(versions)+version.encode()+code)
    directory=CACHE/'longer'/key
    cases=select(trace)
    with ProcessPoolExecutor(max_workers=workers) as pool:
        jobs={}
        for score,index,b in cases:
            p=directory/f'{index}.json'
            if not p.exists():
                jobs[pool.submit(one,path,index,b,score)]=p
        for i,job in enumerate(as_completed(jobs),1):
            result=job.result()
            atomic(jobs[job],encode(result))
            print('strategic',i,'/',len(jobs),result['index'],flush=True)
    return dict(critics=versions,worlds=WORLDS,
                results=[json.loads((directory/f'{i}.json').read_bytes()) for _,i,_ in cases])


if __name__=='__main__':
    print(len(compile_cases(t.TRACE,5)['results']))
