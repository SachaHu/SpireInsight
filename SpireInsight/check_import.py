"""Local acceptance fixture. Deliberate deviations, never a human run."""
from . import timeline as t, paired
from pathlib import Path
import json


def actions(seed=7249):
    ep=t.runtime()[0].episode(t.CONFIG,seed)
    moves=[]
    changed=set()
    while len(moves)<2000:
        obs=ep.observation()
        kind=t._kind(obs)
        top,options=t._policy(ep,obs,kind)
        alt=paired.alternative(dict(chosen=top,preferred=top,options=options))
        move=top
        if kind=='combat_turn' and t._scalars(obs,('floor',))['floor']>=6:
            if 0 in {o['action'] for o in options}:
                move=0
        elif kind in ('combat_turn','card_reward','map') and kind not in changed and alt is not None:
            move=alt
            changed.add(kind)
        moves.append(move)
        if ep.step(move):
            return dict(seed=seed,actions=moves)
    raise ValueError('No terminal')


def exercise(directory):
    import gzip
    from threading import Thread
    from http.client import HTTPConnection
    from time import perf_counter
    from . import server
    start=perf_counter()
    with server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler) as app:
        app.directory=directory.resolve()
        app.identity,app.report=server.review_payload(app.directory)
        load=perf_counter()-start
        thread=Thread(target=app.serve_forever,daemon=True)
        thread.start()
        def fetch(url,params=None,expected=200):
            con=HTTPConnection('127.0.0.1',app.server_port,timeout=300)
            try:
                con.request('GET' if params is None else 'POST',url,
                            json.dumps(params) if params is not None else None,{'Content-Type':'application/json'})
                res=con.getresponse()
                body=res.read()
                if res.status!=expected:
                    raise ValueError((url,res.status,body[:150]))
                return json.loads(gzip.decompress(body) if res.getheader('Content-Encoding')=='gzip' else body)
            finally:
                con.close()
        try:
            payload=fetch('/coach')
            trace,report,guide=[payload[k] for k in ('trace','report','guide')]
            assert not payload['notes'] and 'power_check' not in guide
            assert 'holdout' not in guide['even'] and 'warning' not in guide
            assert not any(x.get('deep') or x.get('shop') or x.get('even',{}).get('long') for x in guide['items'])
            assert fetch('/timeline.json')==trace
            for n,x,row in zip(trace['nodes'],guide['items'],report['rows'],strict=True):
                assert x['source']==n['observation']
                if n['preference_disagreement'] and n['branchable']:
                    assert row['experiment']['b']==n['preferred']
                assert (x['level']=='flat')==('even' in x)
            i=guide['reading'][0]['index']
            node=trace['nodes'][i]
            exp=report['rows'][i]['experiment']
            params=dict(index=i,trace_sha256=report['trace_sha256'])
            started=perf_counter()
            verify=fetch('/review-verify',params)
            assert verify['verified'] and verify['observation']==node['observation']
            result=fetch('/review-compare',dict(params,a=exp['a'],b=exp['b'],n=2,short=True))
            assert result['preferred']==node['preferred']
            assert result['alignment']['strict'] and result['alignment']['hp']==result['summary']['endpoint_hp']
            long=guide['extended'].get(str(i))
            if long:
                assert long['pairs'][:2]==result['alignment']['pairs']
            for p,q in zip(result['pairs'],exp['pairs'],strict=True):
                assert p['seed']==q['seed']
                for k in 'ab':
                    assert p[k]['actions'][0]==q[k]['actions'][0]==exp[k]
            fetch('/review-verify',dict(params,trace_sha256='stale'),422)
            print(json.dumps(dict(seed=trace['seed'],actor=trace['actor'],steps=trace['steps'],
                coverage=report['summary'],levels=guide['even'],reading=guide['reading'],
                index=i,actions=[exp['a'],exp['b']],worlds=result['seeds'],
                ends=[[p[k]['end']['hp'] if p[k]['end'] else p[k]['terminal'] or p[k]['cut']
                       for k in 'ab'] for p in result['pairs']],gzip_bytes=len(app.report),
                load_s=round(load,3),verification_s=round(perf_counter()-started,3)),ensure_ascii=False))
        finally:
            app.shutdown()
            thread.join()


if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    task=p.add_mutually_exclusive_group(required=True)
    task.add_argument('--directory',type=Path)
    task.add_argument('--fixture',type=Path)
    args=p.parse_args()
    if args.fixture:
        if not args.fixture.resolve().is_relative_to((t.HERE.parent/'private').resolve()):
            p.error('write fixtures under private/')
        with args.fixture.open('x',encoding='utf8') as f:
            json.dump(actions(),f)
    else:
        exercise(args.directory)
