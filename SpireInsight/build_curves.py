from SpireInsight.lab import *

d = read(ROOT / 'experiment.json')
curves = scan()['curves']
for i, c in enumerate(d['deck']):
    if c['can_upgrade'] and c['id'] not in curves:
        curves.update(scan(i)['curves'])
(HERE/'curves.json').write_text(json.dumps(curves, separators=(',', ':')), encoding='utf8')
