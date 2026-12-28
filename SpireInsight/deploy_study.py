"""Fresh combat continuations after a large short-horizon resource difference."""
from concurrent.futures import ProcessPoolExecutor
import json
from pathlib import Path
from . import batch, coach, timeline as t

OUT=batch.HERE/'deploy_study.json'


def selected(report):
    for row in report['rows']:
        action=row['description']['evidence']['action']
        if action['verb']!='PLAY' or action['card']['type']!='POWER':
            continue
        exp=row['experiment']
        delta=[p['a']['end']['hp']-p['b']['end']['hp'] for p in exp['pairs'] if p['matched']]
        if max(map(abs,delta),default=0)>=18:
            yield row['index'],exp['a'],exp['b'],delta


def simulate(job):
    i,a,b,delta=job
    ep=t.replay(i)
    from sts_bridge.winif import world_seeds
    worlds=world_seeds(91643,i,8)
    pairs=[t._world(ep,w,a,b,True,t.SHORT_STEPS) for w in worlds]
    return dict(index=i,a=a,b=b,short=delta,pairs=pairs)


def main():
    trace,report=coach.load(batch.HERE)
    source=batch.digest(batch.encode([report['checksum'],batch.digest(Path(__file__).read_bytes())]))
    directory=batch.CACHE/'deploy'/source
    jobs=list(selected(report))
    def path(i):
        return directory/f'{i}.json'
    with ProcessPoolExecutor(max_workers=3) as pool:
        for result in pool.map(simulate,[j for j in jobs if not path(j[0]).exists()]):
            batch.atomic(path(result['index']),batch.encode(result))
    rows=[json.loads(path(j[0]).read_bytes()) for j in jobs]
    batch.atomic(OUT,batch.encode(dict(trace=report['trace_sha256'],runtime=trace['runtime'],
                                       report_checksum=report['checksum'],rows=rows)))


if __name__=='__main__':
    main()
