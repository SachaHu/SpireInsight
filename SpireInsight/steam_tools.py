"""Read-only game research. Keep native episodes and raw samples in the worker."""

from collections import Counter
from math import isfinite
from statistics import mean
from time import perf_counter
from types import SimpleNamespace

from . import capture, journal, live_combat, live_pairs, steam_branches
from .decisions import CARD_RULES


def _tool(name, description, fields):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": {field: {"type": "integer"} for field in fields},
                "required": list(fields),
                "additionalProperties": False,
            },
        },
    }


TOOLS = [
    _tool("compare_actions", "比较两个合法战斗动作 ID。两组共享重采样的局面，由同一策略模型续走。返回终点资源和可核验的首回合出牌前缀。", ("a", "b")),
    _tool("probe_block", "仅修改模型看到的当前格挡，固定其他输入及可选动作，验证首选是否改变。", ("block",)),
    _tool("scan_block", "围绕可见来袭量，自动测试若干格挡输入，寻找策略首选的反例。仅观察策略，不模拟实际掉血。", ()),
    _tool("probe_hp", "仅限营火。把副本改为指定生命值，核对可选动作，再比较模型偏好。", ("hp",)),
    _tool("inspect_deck", "统计当前可见的主牌组与升级，并提供已收录的简要机制。输出按牌名排序。", ()),
]
_PARAMS = {
    tool["function"]["name"]: set(tool["function"]["parameters"]["required"]) for tool in TOOLS
}


def _text(value, limit=80):
    if not isinstance(value, str):
        raise ValueError("名称缺失")
    return "".join(c for c in value if c.isprintable())[:limit]


def _apportioned(a, b):
    differences = [left - right for left, right in zip(a, b, strict=True)]
    return {
        "a": mean(a), "b": mean(b), "a_minus_b": mean(differences),
        "a_higher": sum(delta > 0 for delta in differences),
        "equal": sum(delta == 0 for delta in differences),
        "b_higher": sum(delta < 0 for delta in differences),
    }


def _resource_pairs(pairs):
    return {
        key: _apportioned([p["a"]["end"][key] for p in pairs],
                          [p["b"]["end"][key] for p in pairs])
        for key in ("hp", "potions", "max_hp", "gold")
    }


def _route_text(trace, end):
    """Bind each card to its original target and separate the verified survivors."""
    if not trace['complete'] or not trace['steps']:
        return None
    hp = (trace.get('next_turn') or {}).get('surviving_original_hp')
    if not hp or len(hp) != len(end['foes']) or sum(hp.values()) != end['enemy']:
        return None
    plays = ' → '.join(card + (f'打{target}号' if target else '')
                       for card, target, *_ in trace['steps'])
    survivors = '、'.join(f'{slot}号{value}血' for slot,value in hp.items())
    return f'{plays}。下回合存活敌人仅有{survivors}'


def _traces(pairs):
    if any("trace" not in p[side] for p in pairs for side in ("a", "b")):
        return {}
    result = dict(columns=live_pairs.TRACE_COLUMNS,
                  scope="仅展示本回合可核验的出牌。complete 为 false 时只显示前缀。目标编号对应初始敌阵。步后敌血仅列仍能对应原槽位的敌人，缺项不等于击杀。跨回合或战斗结束时步后资源为空。playable_after_opening 为首手后策略可选牌名，去重且不区分目标。缺字段表示未知。")
    shared = None
    all_complete = True
    for side in ("a", "b"):
        groups = []
        for number,pair in enumerate(pairs,1):
            trace = pair[side]["trace"]
            route = _route_text(trace, pair[side]['end'])
            same = next((g for g in groups if g["steps"] == trace["steps"]
                         and g.get("route") == route
                         and g.get("playable_after_opening")==trace.get("playable_after_opening")
                         and g.get("next_turn")==trace.get("next_turn")
                         and g["complete"] == trace["complete"]), None)
            if same is None:
                groups.append(dict(**trace, samples=1, pairs=[number]))
                if route:
                    groups[-1]['route'] = route
            else:
                same["samples"] += 1
                same["pairs"].append(number)
            cards = Counter(step[0] for step in trace["steps"])
            shared = cards if shared is None else shared & cards
            all_complete &= trace["complete"]
        result[side] = groups
    if shared and all_complete:
        result["shared_cards"] = dict(sorted(shared.items()))
    return dict(trace=result)


def _summary(pairs, a, b):
    answer = dict(
        evidence="paired_simulation", status="insufficient", a=a, b=b,
        worlds_requested=live_pairs.WORLDS,
        worlds_matched=sum(not p["reason"] for p in pairs),
        limitations="仅两组短程模拟，由策略模型续走。实战抽牌与整局胜率未知。",
    )
    if len(pairs) != live_pairs.WORLDS:
        return answer
    if answer["worlds_matched"] != live_pairs.WORLDS:
        finish = live_pairs._finish_rows(pairs, ("A", "B"), None)
        if finish:
            # Only a same-turn win vs live continuation is comparable across boundaries.
            winner = "a" if pairs[0]["a"]["stop"] == "combat_end" else "b"
            return dict(answer, status="comparable", horizon="combat_exit_vs_next_turn",
                        same_turn_winner=winner, worlds_with_same_turn_win=len(pairs), **_traces(pairs))
        return answer
    horizons = {p["a"]["stop"] for p in pairs}
    if len(horizons) != 1:
        return answer
    resources = _resource_pairs(pairs)
    resources["enemies_alive"] = _apportioned(
        [len(p["a"]["end"]["foes"]) for p in pairs],
        [len(p["b"]["end"]["foes"]) for p in pairs],
    )
    if all(p["a"]["end"]["foes"] == p["b"]["end"]["foes"] for p in pairs):
        resources["enemy_hp"] = _apportioned(
            [p["a"]["end"]["enemy"] for p in pairs], [p["b"]["end"]["enemy"] for p in pairs],
        )
    return dict(answer, status="comparable", horizon=horizons.pop(), resources=resources, **_traces(pairs))


class Research:
    """Runs on the thread that reconstructed the mirror and owns its episode."""

    def __init__(self, sh, net, gs, rec, cands, eng):
        from sts_bridge.advisor import probabilities
        from sts_env import _native

        if (gs.get("class") != "IRONCLAD" or (gs.get("selfsts") or {}).get("language") != "ZHS"
                or net is None):
            raise ValueError("当前局面不支持研究")
        self.sh, self.net, self.gs, self.rec = sh, net, gs, rec
        self.visible = journal.visible_state({"game_state": gs})
        self.obs = sh.observation()
        if list(map(int,self.obs["scalars"][0,2:6])) != [
            gs["act"], gs["floor"], gs["current_hp"], gs["max_hp"]
        ]:
            raise ValueError("镜像资源不同步")
        steam_branches.compare_wire(sh.env, SimpleNamespace(native=_native), self.visible)
        self.mask = sh.mask().copy()
        self.cap = {int(action): move for action,move in cands}
        legal = dict(sh.env.engine_actions())
        if (not self.cap or rec["top"] not in self.cap or
                any(not 0 <= a < len(self.mask) or not self.mask[a] or legal.get(a) != move
                    for a,move in self.cap.items())):
            raise ValueError("可选动作不同步")
        self.labels = {a: _text(live_pairs._label(move, gs, rec["kind"], eng))
                       for a,move in self.cap.items()}
        self.logits = net.logits(self.obs, self.mask)
        self.prob = probabilities(self.logits, self.mask)
        if not all(isfinite(self.prob[a]) for a in self.cap):
            raise ValueError("策略权重无效")
        self.combat = self.visible.get("combat")
        # Require complete visible intent before simulating or probing a fight. Dome always fails.
        self.clear_intent = self.combat and live_combat._threat(gs, gs["combat_state"]["monsters"]) is not None
        self.tools = ["inspect_deck"]
        if rec["kind"] == "COMBAT_TURN" and self.clear_intent and len(self.cap) > 1:
            self.tools.extend(("compare_actions", "probe_block", "scan_block"))
        if rec["kind"] == "CAMPFIRE" and not self.combat and len(self.cap) > 1:
            self.tools.append("probe_hp")
        self.TOOLS = [tool for tool in TOOLS if tool["function"]["name"] in self.tools]

    def _check_index(self, index):
        if type(index) is not int or index != self.rec["decision"]:
            raise ValueError("决策已更换")

    def _choice(self, action):
        return dict(action=action,label=self.labels[action])

    def context(self, index):
        self._check_index(index)
        available = sorted(self.cap, key=lambda a: (a != self.rec["top"], -self.prob[a], a))
        state = {
            "index": index,
            "kind": self.rec["kind"],
            **{k: self.visible[k] for k in ("act","floor","current_hp","max_hp","gold")},
            "deck_size": len(self.visible["deck"]),
            "preferred": self.rec["top"],
            "tactical_override": bool(self.rec.get("free_kill")),
            "options": [dict(self._choice(a), probability=round(float(self.prob[a]),8))
                        for a in available],
            "available_tools": list(self.tools),
        }
        if self.combat:
            monsters = []
            for slot, m in enumerate(self.combat["monsters"], 1):
                if m.get("is_gone"):
                    continue
                monster = dict(slot=slot, name=_text(m["name"]), hp=m["current_hp"], block=m["block"])
                intent = m.get("intent")
                if self.clear_intent and m["current_hp"] > 0 and isinstance(intent, str):
                    monster["intent"] = intent
                    if intent.startswith("ATTACK"):
                        for field in ("move_adjusted_damage", "move_hits"):
                            if type(m.get(field)) is int:
                                monster[field] = m[field]
                monsters.append(monster)
            state["combat"] = {
                "turn": self.combat["turn"],
                "energy": self.combat["player"]["energy"],
                "block": self.combat["player"]["block"],
                "hand": [dict(name=_text(c["name"]), upgrades=c["upgrades"],
                              **({"cost": c["cost"]} if type(c.get("cost")) is int else {}))
                         for c in self.combat["hand"]],
                "monsters": monsters,
            }
        return state

    def call(self, index, name, args):
        self._check_index(index)
        if name not in self.tools:
            raise ValueError("本局面不可调用这个工具")
        if (type(args) is not dict or args.keys() != _PARAMS[name]
                or any(type(v) is not int for v in args.values())):
            raise ValueError("工具参数无效")
        if name == "compare_actions":
            return self._compare(args["a"], args["b"])
        if name == "probe_block":
            return self._probe("block", args["block"])
        if name == "scan_block":
            return self._scan_block()
        if name == "probe_hp":
            return self._probe("hp", args["hp"])
        return self._deck()

    def _compare(self, a, b):
        from sts_bridge.winif import world_seeds

        if a == b or a not in self.cap or b not in self.cap:
            raise ValueError("请选择不同的合法动作")
        digest = capture.observation_digest(self.obs)
        hand = [_text(card["name"], 24) for card in self.combat["hand"]]
        deadline = perf_counter() + 1.2
        pairs, cache = [], {}
        for seed in world_seeds(231571,self.rec["decision"],live_pairs.WORLDS):
            sampled = self.sh.env.copy()
            sampled.determinize(seed)
            if capture.live_observation_digest(sampled) != digest:
                break
            try:
                left, right = (live_pairs._branch(sampled.copy(), action, self.net, cache, deadline,
                                                {}, lambda: False, trace_names=hand) for action in (a,b))
            except TimeoutError:
                break
            pairs.append(dict(a=left,b=right,reason=live_pairs._match(left,right,True)))
        return _summary(pairs,self._choice(a),self._choice(b))

    def _scan_block(self):
        # A few targeted, independent policy queries. Do not infer monotonicity.
        current = live_pairs._value(self.obs,"block")
        threat = live_combat._threat(self.gs,self.gs["combat_state"]["monsters"])
        from sts_bridge.net import greedy_action
        before = int(greedy_action(self.logits))
        if before not in self.cap or not 0 <= current <= 999:
            return dict(status="insufficient")
        original = self._choice(before)
        points = []
        for value in sorted({0,current-1,current,current+1,threat//2,threat-1,threat,threat+1}):
            if not 0 <= value <= 999:
                continue
            if value == current:
                points.append(dict(block=value,choice=original))
                continue
            result = self._probe("block",value)
            if result.get("status") != "comparable":
                return dict(status="insufficient")
            points.append(dict(block=value,choice=result["choice_after"]))
        return dict(status="comparable", evidence="policy_intervention", field="block",
                    current=current, threat=threat, baseline=original, points=points,
                    changed_at=[p["block"] for p in points if p["choice"] != original],
                    limitations="固定可选动作，仅测试策略输入。未模拟掉血，不能推断未测点或全局阈值。")

    def _probe(self, field, value):
        from sts_bridge.net import greedy_action

        original = live_pairs._value(self.obs,field)
        low, high = (0,999) if field == "block" else (1,self.gs["max_hp"])
        if not low <= value <= high or value == original:
            raise ValueError("请选择不同的有效测试值")
        if field == "block":
            obs = dict(self.obs, scalars=self.obs["scalars"].copy())
            obs["scalars"][0,steam_branches.schema().col("scalars","block")] = value
            mask = self.mask
        else:
            copy = self.sh.env.copy()
            copy.set_hp(value)
            obs = copy.observation()
            mask = obs["mask"][0]
        if live_pairs._value(obs, field) != value or not (mask == self.mask).all():
            return dict(evidence="policy_intervention",status="insufficient")
        before = int(greedy_action(self.logits))
        after = int(greedy_action(self.net.logits(obs,mask)))
        if before not in self.cap or after not in self.cap:
            return dict(evidence="policy_intervention",status="insufficient")
        return dict(evidence="policy_intervention",status="comparable",field=field,
                    value_before=original,value_after=value,choice_before=self._choice(before),
                    choice_after=self._choice(after),
                    limitations="固定可选动作的单点偏好试算，用于观察模型首选是否变化。")

    def _deck(self):
        counts = Counter((_text(c["id"]), _text(c["name"]), c["upgrades"]) for c in self.visible["deck"])
        items = [
            dict(name=name,upgrades=upgrades,count=count,**({"rule": CARD_RULES[card]}
                 if card in CARD_RULES else {}))
            for (card,name,upgrades),count in sorted(counts.items(),key=lambda row: row[0][1:])
        ]
        return dict(evidence="visible_deck",status="comparable",total=counts.total(),
                    upgraded=sum(n for (_,_,upgrades),n in counts.items() if upgrades),
                    cards=items[:60],omitted_groups=max(0,len(items)-60))
