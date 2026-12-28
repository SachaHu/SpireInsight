"""One schema for archived and freshly recomputed campfire experiments."""
import hashlib
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
REPO = ROOT / 'Apotheosis-1.8.1'
SHA = 'c2013b6a9f78f9ae303b4f5d781064c20a7915caa0cbe88c8f6d22eff7f91a65'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def archive():
    d = read(ROOT / 'experiment.json')
    return dict(source='archive', model=d['model'], engine=d['engine'], seed=d['seed'],
                state=d['state'], deck=d['deck'], curves=read(HERE / "curves.json"), pairs=d['pairs'],
                full=read(ROOT / 'full-pair.json'), sha256=SHA)


def scan(card=None):
    os.environ['OPENBLAS_NUM_THREADS'] = '1'
    sys.path.insert(0, str(REPO / 'python'))
    import numpy as np
    from importlib.metadata import version
    from sts_bridge.net import Net, greedy_action
    from sts_env._native import EnvEpisode
    d = read(ROOT / 'experiment.json')
    model = REPO / 'models/pi3c10'
    if version('self-sts-engine') != '1.8.1' or hashlib.sha256(
            (model / 'agent.npz').read_bytes()).hexdigest() != SHA:
        raise ValueError('引擎或权重与基线不符')
    net = Net.load(model)
    env = EnvEpisode(d['config'], d['seed'])
    for i, action in enumerate(d['prefix']):
        if not env.observation()['mask'].ravel()[action] or env.step(action):
            raise ValueError(f'前缀分歧 #{i}')
    if env.deck() != d['deck'] or list(env.observation()['scalars'][0, :6]) != d['state']:
        raise ValueError('篝火状态不符')
    t = env.copy()
    key = 'base'
    if card is not None:
        if type(card) is not int or not 0 <= card < len(d['deck']) or not d['deck'][card]['can_upgrade']:
            raise ValueError('无效的升级目标')
        t.upgrade_card(card)
        key = d['deck'][card]['id']
    points = []
    for hp in range(1, d['state'][5]+1):
        t.set_hp(hp)
        obs = t.observation()
        if list(np.flatnonzero(obs['mask'])) != [207, 208, 209]:
            raise ValueError('合法动作与基线不符')
        x = net.logits(obs)
        w = np.exp(x.astype(float)-x.max())
        p = w/w.sum()
        points.append([hp, int(greedy_action(x)), float(p[207]), float(p[208]), float(p[209])])
    return dict(source='live', model=d['model'], engine=d['engine'], seed=d['seed'],
                state=d['state'], deck=d['deck'], curves={key: points}, card=card, sha256=SHA)


def static():
    html = (HERE/'index.html').read_text(encoding='utf-8').replace('<script src="lessons.js"></script>', '')
    html = html.replace('<script src="coach-panel.js"></script>', '')
    html = html.replace('<link rel="stylesheet" href="coach-panel.css">', '')
    for name in ['style.css', 'app.js']:
        body = (HERE/name).read_text(encoding='utf-8')
        if name.endswith('css'):
            html = html.replace('<link rel="stylesheet" href="style.css">', f'<style>{body}</style>')
        else:
            data = json.dumps(archive()).replace('<', r'\u003c')
            html = html.replace('<script src="app.js"></script>',
                                f'<script>window.archive={data}</script><script>{body}</script>')
    path = ROOT/'private'/'camp.html'
    path.parent.mkdir(exist_ok=True)
    path.write_text(html, encoding='utf-8')
    print(path)


if __name__ == '__main__':
    static()
