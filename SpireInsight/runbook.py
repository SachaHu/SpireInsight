"""Compile another offline A20H run or a complete, user-supplied 1.8.1 action log."""
import argparse
import json
from pathlib import Path
from . import timeline as t
from .batch import encode,atomic
from .capture import observation_digest


def reconstruct(seed, actions=None):
    if type(seed) is not int or not 0<=seed<2**63:
        raise ValueError('expected a nonnegative 63-bit seed')
    if actions is not None and (type(actions) is not list or not actions or len(actions)>10000):
        raise ValueError('expected a complete action list of 1–10000 steps')
    loaded=t.runtime()[0]
    ep=loaded.episode(t.CONFIG,seed)
    nodes=[]
    for index in range(10000):
        if actions is not None and index>=len(actions):
            raise ValueError(f'incomplete action log at step {index}')
        obs=ep.observation()
        kind=t._kind(obs)
        preferred,options=t._policy(ep,obs,kind)
        chosen=preferred if actions is None else actions[index]
        if type(chosen) is not int or chosen not in {row['action'] for row in options}:
            if type(chosen) is int and chosen in dict(ep.engine_actions()):
                raise ValueError(f'step {index}: engine action {chosen} outside supported pi3c10 action mask')
            raise ValueError(f'illegal action at step {index}')
        reason=t._reason(obs) or ('no_alternative' if len(options)==1 else None)
        node=dict(index=index,kind=kind,**t._scalars(obs,t.RESOURCES),chosen=chosen,
                  preferred=preferred,options=options,replayable=True,branchable=reason is None,
                  reason=reason,observation=observation_digest(obs),
                  preference_disagreement=chosen!=preferred,value=dict(status='missing',reason='not_recorded'))
        if kind=='campfire':
            node['deck']=ep.deck()
        nodes.append(node)
        if ep.step(chosen):
            terminal,cut,win=t._finish(ep,node['act'])
            if cut or (actions is not None and len(nodes)!=len(actions)):
                raise ValueError(f'{cut or "extra actions"} after step {index}')
            return dict(schema=1,source=t.SOURCE,actor='model' if actions is None else 'supplied_actions',
                        model=t.MODEL,engine=t.ENGINE,runtime=loaded.versions,seed=seed,config=t.CONFIG,
                        terminal=terminal,win=win,steps=len(nodes),nodes=nodes)
    raise ValueError('run exceeded step budget')


def main():
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--seed',type=int)
    group.add_argument('--input',type=Path)
    group.add_argument('--resume',action='store_true')
    parser.add_argument('--directory',type=Path,required=True)
    parser.add_argument('--workers',type=int,default=4)
    args=parser.parse_args()
    directory=args.directory.resolve()
    if not directory.is_relative_to((t.HERE.parent/'private').resolve()):
        parser.error('choose a new directory inside private/')
    path=directory/'timeline.json'
    if not args.resume:
        if directory.exists():
            parser.error('use --resume or choose a fresh directory')
        if args.input:
            log=json.loads(args.input.read_text(encoding='utf-8-sig'))
            if type(log) is not dict or set(log)!={'seed','actions'} or type(log['actions']) is not list:
                parser.error('expected only seed and actions')
            trace=reconstruct(log['seed'],log['actions'])
        else:
            trace=reconstruct(args.seed)
        directory.mkdir(parents=True,exist_ok=False)
        atomic(path,encode(trace))
    from .coach import build
    build(path,directory/'coach.json.gz',args.workers)
    from .import_guide import prepare
    prepare(directory)


if __name__=='__main__':
    main()
