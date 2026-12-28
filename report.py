from pathlib import Path
import json
base=Path(__file__).resolve().parent
d=json.loads((base/'experiment.json').read_text())
pair=json.loads((base/'full-pair.json').read_text())
assert d['switches']==[41] and all(x['terminal']=='VICTORY' for x in pair['outcomes'].values())
assert all(pair['outcomes'][k]['actions'][:len(d['pairs'][0][k]['actions'])]==d['pairs'][0][k]['actions'] for k in ['rest','smith'])
html="""<!doctype html><html lang="zh-CN"><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>篝火决策实验 · Apotheosis</title>
<style>
*{box-sizing:border-box}body{margin:auto;background:#101c22;color:#eaf2ec;font:16px/1.75 system-ui,'Microsoft YaHei',sans-serif;max-width:960px;padding:5vw 4vw}h1{font-size:clamp(26px,4vw,42px);line-height:1.35;margin:14px 0}h2{font-size:22px;margin:0 0 12px}small,p,footer{color:#bbcbcd}small{letter-spacing:1px}section{border-top:1px solid #38505a;margin:26px 0;padding-top:22px}.box{background:#1a3038;padding:22px;border-radius:14px}b,em{color:#ffca7e;font-style:normal}strong{color:#7cdecc}.row{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}input{width:100%;accent-color:#f7c578;margin:20px 0}button{background:#2a454d;color:white;border:1px solid #51727a;padding:7px 12px;border-radius:6px;cursor:pointer}button:hover{background:#40626b}#bar{height:17px;border-radius:6px;background:#7cdecc;overflow:hidden;margin:10px 0}#fill{background:#ffca7e;height:100%}table{border-collapse:collapse;width:100%;text-align:right;font-variant-numeric:tabular-nums}td,th{border-bottom:1px solid #355059;padding:6px}th:first-child,td:first-child{text-align:left}a{color:#9addd4}summary{cursor:pointer}footer{font-size:14px}output{font-size:24px}</style>
<small>APOTHEOSIS　/　铁甲战士　·　A20H　·　种子 42　·　第 7 层</small>
<h1>差一点血，AI 就会改选升级吗？</h1>
<p>原局面有 73 / 75 点生命，牌组 16 张。复制篝火存档，只改当前生命值，用同一个 pi3c10 网络逐点重算。下方滑块读取本机实测数据。</p>
<div class=box><div class=row><output id=hp></output><span><button onclick="show(40)">40 血</button> <button onclick="show(41)">41 血</button> <button onclick="show(73)">原局面</button></span></div>
<input type=range min=1 max=75 value=40 aria-label="当前生命值" id=slider oninput="show(this.value)">
<div class=row><b id=rest></b><strong id=smith></strong></div><div id=bar><div id=fill></div></div>
<small>策略概率来自合法动作的 softmax，图中仅显示休息和升级。它表示模型的选择偏好，不能用作击心率。</small></div>
<section><h2>同为 40 血，换一张牌会怎样？</h2>
<table><tr><th>对「震荡波」的处理</th><th>休息偏好</th><th>升级偏好</th></tr>VARIANTS</table>
<p>实战分支选择升级时，模型会强化震荡波。提前升级、移除或再加一张都会降低此处升级的吸引力。移除和添加也改变了牌组厚度，不能把差异全部归因于单卡效果。</p></section>
<section><h2>预先升级别的牌，分界点也会变吗？</h2><p>每次从原牌组出发，只提前升级一张牌，再测 1 至 75 血。按首次选择升级的血量排序。每组只发生一次翻转。</p><table><tr><th>预先升级</th><th>开始选升级</th><th>40 血选休息的偏好</th></tr>CONTROL</table><p>预先升级防御时，38 血就开始选升级；预先升级震荡波时要等到 44 血。两者牌组厚度相同。仅凭一个“已经升级过”的标记，无法概括这两种变化。</p></section>
<section><h2>固定 40 血，强制走两条路线</h2>
<p>每组先重采样隐藏状态，再从同一副本分出两条路线。模型接管后续操作，记录第 8 层战斗结束进入奖励界面的血量。</p>
<table><tr><th>路线</th><th>开战</th><th>战后均值</th><th>净变化</th></tr>MEANS</table>
<p>休息即时回复 22 点。战后平均优势为 21.56 点，其中 13 组仍相差 22 点。短期样本不足以说明升级对后续战斗的长期价值。</p>
<details><summary>展开 16 组配对数据</summary><table><tr><th>采样种子</th><th>休息</th><th>升级</th><th>差值</th></tr>ROWS</table></details></section>
<section><h2>继续到终局，两条路线都赢了</h2><p>仅续跑第一组（101）。休息线和升级线在第 8 层战后分别剩 57、41 血，到第 15 层均为 75 血。两条路线均在第 56 层击心。单组结果无法估计胜率差，也无法证明两者等价。</p></section>
<footer>本地离线模拟 · v1.8.1 · NumPy 贪心策略 · 未启用完整搜索。所有结论限于此局面。<br><a href="experiment.json">逐点输出</a>　<a href="full-pair.json">终局轨迹</a>　<a href="https://github.com/StS-Apotheosis/Apotheosis/tree/v1.8.1">上游版本</a></footer>
<script>const data=DATA;const el=id=>document.getElementById(id);function show(h){el('slider').value=h;const [a,r,s]=data[h];el('hp').textContent=h+' / 75　→ '+(a===207?'休息':'升级');el('rest').textContent='休息 '+(r*100).toFixed(2)+'%';el('smith').textContent='升级 '+(s*100).toFixed(2)+'%';el('fill').style.width=(r*100)+'%'}show(40)</script></html>"""
def row(*items):
    return '<tr>'+''.join(f'<td>{x}</td>' for x in items)+'</tr>'
vs=[('原局面',d['sweep']['40'])]+[(name,d['variants'][op][1]) for name,op in [('提前升级','upgrade'),('移除','remove'),('再加一张','add')]]
rows=''; means=''
for x in d['pairs']:
    r,u=x['rest']['hp'],x['smith']['hp']
    rows+=row(x['seed'],r,u,r-u)
for k,label in [('rest','休息'),('smith','升级震荡波')]:
    v=sum(x[k]['hp'] for x in d['pairs'])/len(d['pairs'])
    e=d['pairs'][0][k]['entry']
    means+=row(label,e,f'{v:.4f}'.rstrip('0'),f'{v-e:+.4f}'.rstrip('0'))
control=json.loads((base/'upgrades.json').read_text())
names={'Strike_R':'打击','Defend_R':'防御','Bash':'痛击','Shockwave':'震荡波','Feel No Pain':'无惧疼痛','Infernal Blade':'地狱之刃','Battle Trance':'战斗专注','Cleave':'顺劈斩','Inflame':'燃烧'}
table=[(41,'原局面',d['sweep']['40'][1])]
for name,v in control.items():
    assert len(v)==75 and [x[1] for x in v]==sorted(x[1] for x in v) and {x[1] for x in v}=={207,208}
    table.append((next(x[0] for x in v if x[1]==208),names[name],v[39][2]))
html=html.replace('CONTROL',''.join(row(name,h,f'{p:.2%}') for h,name,p in sorted(table)))
html=html.replace('DATA',json.dumps(d['sweep'])).replace('ROWS',rows).replace('MEANS',means).replace('VARIANTS',''.join(row(name,f'{r:.2%}',f'{s:.2%}') for name,(_,r,s) in vs))
(base/'campfire.html').write_text(html,encoding='utf8')
