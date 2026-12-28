"""Rule-based explanations of a single verified offline decision."""

from __future__ import annotations

from collections import Counter
from functools import cache

from . import timeline


KINDS = {
    "combat_turn": "战斗", "hand_select": "手牌选择", "grid_select": "战斗牌堆选择",
    "card_choice": "战斗中选牌", "neow": "涅奥祝福", "map": "地图路线", "event": "事件",
    "match_game": "翻牌配对", "combat_reward": "结算奖励", "card_reward": "卡牌奖励",
    "boss_relic": "首领遗物", "shop": "商店", "campfire": "篝火",
    "deck_select": "主牌组选牌", "chest": "宝箱",
}
CARDS = {
    "Anger": "愤怒", "Armaments": "武装", "AscendersBane": "进阶之灾", "Bandage Up": "包扎",
    "Barricade": "壁垒", "Bash": "痛击", "Battle Trance": "战斗专注", "Blood for Blood": "以血还血",
    "Bloodletting": "放血", "Bludgeon": "重锤", "Body Slam": "全身撞击", "Brutality": "残暴",
    "Burn": "灼伤", "Burning Pact": "燃烧契约", "Carnage": "狂怒", "Clash": "交锋",
    "Cleave": "顺劈斩", "Clothesline": "金刚臂", "Combust": "自燃", "Dark Embrace": "黑暗之拥",
    "Dazed": "晕眩", "Defend_R": "防御", "Disarm": "缴械", "Double Tap": "双发",
    "Dropkick": "飞身踢", "Dual Wield": "双持", "Evolve": "进化", "Exhume": "发掘",
    "Feed": "狂宴", "Feel No Pain": "无惧疼痛", "Fiend Fire": "恶魔之焰", "Finesse": "妙计",
    "Fire Breathing": "火焰吐息", "Flame Barrier": "火焰屏障", "Flex": "活动肌肉",
    "Good Instincts": "本能反应", "Havoc": "破灭", "Headbutt": "头槌", "Heavy Blade": "重刃",
    "Hemokinesis": "御血术", "Immolate": "浴火焚身", "Impatience": "急躁", "Impervious": "坚不可摧",
    "Infernal Blade": "炼狱之刃", "Inflame": "燃烧", "Intimidate": "威吓", "Iron Wave": "铁斩波",
    "Master of Strategy": "战略大师", "Metallicize": "金属化", "Panache": "华丽收场",
    "Perfected Strike": "完美打击", "Pommel Strike": "剑柄打击", "Power Through": "硬撑",
    "Pummel": "连续拳", "Purity": "纯洁", "Rampage": "暴走", "Reaper": "死亡收割",
    "Reckless Charge": "鲁莽冲锋", "Regret": "悔恨", "Rupture": "撕裂", "Searing Blow": "灼热攻击",
    "Second Wind": "重振精神", "Seeing Red": "怒火中烧", "Sentinel": "哨卫", "Sever Soul": "断魂斩",
    "Shockwave": "震荡波", "Shrug It Off": "耸肩无视", "Slimed": "黏液",
    "Spot Weakness": "观察弱点", "Strike_R": "打击", "Swift Strike": "迅捷打击",
    "Sword Boomerang": "飞剑回旋镖", "The Bomb": "炸弹", "Thinking Ahead": "深谋远虑",
    "Thunderclap": "雷霆一击", "Transmutation": "转化", "Trip": "绊倒", "True Grit": "坚毅",
    "Twin Strike": "双重打击", "Uppercut": "上勾拳", "Void": "虚空", "Warcry": "战吼",
    "Whirlwind": "旋风斩", "Wild Strike": "狂野打击", "Wound": "伤口",
}
CARD_RULES = {
    "Anger": "向弃牌堆加入愤怒的复制品", "Armaments": "获得格挡并升级手牌",
    "Barricade": "在回合间保留格挡", "Bash": "攻击单体并施加易伤",
    "Battle Trance": "立即抽牌，并在本回合禁止后续抽牌", "Blood for Blood": "本场失去生命时降低费用",
    "Bloodletting": "以生命换取能量", "Body Slam": "按当前格挡计算伤害", "Brutality": "每回合用生命换抽牌",
    "Burning Pact": "消耗一张手牌并抽牌", "Carnage": "提供单体伤害，留到回合结束会因虚无而消耗",
    "Cleave": "同时攻击所有敌人", "Clothesline": "攻击单体并施加虚弱",
    "Combust": "每回合结束失去生命并伤害全体敌人", "Dark Embrace": "每次消耗牌时抽牌",
    "Disarm": "降低单个敌人的力量，对多段攻击尤其有效", "Double Tap": "让后续攻击牌额外打出",
    "Dropkick": "目标易伤时返还能量并抽牌", "Dual Wield": "复制手中的攻击牌或能力牌",
    "Evolve": "抽到状态牌时额外抽牌", "Exhume": "从消耗堆回收一张牌",
    "Feed": "击杀合格目标时增加生命上限", "Feel No Pain": "每次消耗牌时获得格挡",
    "Fiend Fire": "消耗其余手牌，每消耗一张再打出一段伤害",
    "Fire Breathing": "抽到状态牌或诅咒时伤害全体敌人", "Flame Barrier": "获得格挡，并在回合内受到攻击时反伤",
    "Flex": "获得本回合的临时力量", "Havoc": "打出并消耗抽牌堆顶的一张牌",
    "Headbutt": "攻击后把弃牌堆中的一张牌置于抽牌堆顶", "Heavy Blade": "从力量获得额外伤害收益",
    "Hemokinesis": "以生命换取单体伤害", "Immolate": "重击全体敌人，并向弃牌堆加入灼伤",
    "Impatience": "手牌没有攻击牌时抽牌", "Infernal Blade": "生成一张本回合零费的攻击牌",
    "Inflame": "为本场战斗增加力量", "Intimidate": "对全体敌人施加虚弱",
    "Metallicize": "每回合结束获得格挡", "Panache": "每打出五张牌伤害全体敌人",
    "Perfected Strike": "牌组中的打击类牌越多，伤害越高", "Pommel Strike": "攻击后抽牌",
    "Power Through": "获得格挡，同时向手牌加入伤口", "Pummel": "对同一目标造成多段伤害",
    "Rampage": "同一张牌在本场战斗反复打出时增加伤害", "Reaper": "攻击全体并按未被格挡的伤害回血",
    "Reckless Charge": "零费攻击，同时向抽牌堆加入晕眩", "Rupture": "因牌失去生命时获得力量",
    "Second Wind": "消耗其余非攻击手牌，按消耗张数获得格挡",
    "Seeing Red": "把这张牌转换为当回合能量", "Sentinel": "可直接提供格挡，若被消耗则提供能量",
    "Sever Soul": "消耗其余非攻击手牌并造成单体伤害",
    "Shockwave": "对全体敌人施加虚弱和易伤", "Shrug It Off": "获得格挡并抽牌",
    "Slimed": "支付能量将这张状态牌从本场战斗消耗掉", "Spot Weakness": "目标准备攻击时获得力量",
    "Sword Boomerang": "多次攻击随机敌人", "The Bomb": "延迟数回合后伤害全体敌人",
    "Thinking Ahead": "抽牌后把一张手牌放到抽牌堆顶", "Thunderclap": "攻击全体并施加易伤",
    "Transmutation": "消耗剩余能量生成无色牌", "Trip": "施加易伤",
    "True Grit": "获得格挡并消耗一张手牌，升级后可指定", "Twin Strike": "对同一目标打两次",
    "Uppercut": "攻击后同时施加虚弱和易伤", "Warcry": "抽牌后选择一张手牌置于抽牌堆顶",
    "Whirlwind": "按投入能量对全体敌人重复攻击", "Wild Strike": "攻击后往抽牌堆加入伤口",
}
UPGRADE_MAGIC = {
    "Bash": "易伤层数", "Battle Trance": "抽牌数", "Disarm": "降力量数值",
    "Feel No Pain": "每次消耗获得的格挡", "Inflame": "力量", "Pummel": "伤害段数",
    "Shockwave": "虚弱和易伤层数", "True Grit": "可指定消耗的手牌",
}
MONSTERS = {
    "AcidSlime_M": "酸液史莱姆（中）", "AcidSlime_S": "酸液史莱姆（小）", "AwakenedOne": "觉醒者",
    "BookOfStabbing": "扎人书", "BronzeAutomaton": "铜制机械人偶", "BronzeOrb": "铜球",
    "Centurion": "百夫长", "Chosen": "异教徒选中者", "CorruptHeart": "腐化之心", "Cultist": "邪教徒",
    "Dagger": "匕首", "Darkling": "黑暗之子", "Deca": "八体", "Donu": "甜圈", "Exploder": "爆炸机",
    "FungiBeast": "真菌兽", "GiantHead": "大头", "GremlinNob": "地精大块头", "Healer": "神秘术士",
    "Hexaghost": "六火亡魂", "JawWorm": "大颚虫", "Orb Walker": "圆球行者", "Reptomancer": "蛇女",
    "Repulsor": "尖啸机", "Sentry": "哨卫", "Shelled Parasite": "带壳寄生怪",
    "SlaverBlue": "蓝衣奴隶贩子", "SlaverBoss": "奴隶头子", "SlaverRed": "红衣奴隶贩子",
    "SphericGuardian": "球形守护者", "SpikeSlime_L": "尖刺史莱姆（大）", "SpikeSlime_M": "尖刺史莱姆（中）",
    "Spiker": "尖刺机", "SpireShield": "尖塔之盾", "SpireSpear": "尖塔之矛", "WrithingMass": "扭曲团块",
}
POTIONS = {
    "Ancient Potion": "古老药水", "AttackPotion": "攻击药水", "BlessingOfTheForge": "锻造祝福",
    "Block Potion": "格挡药水", "BloodPotion": "鲜血药水", "ColorlessPotion": "无色药水",
    "CultistPotion": "邪教徒药水", "Dexterity Potion": "敏捷药水", "Energy Potion": "能量药水",
    "EssenceOfSteel": "钢铁精华", "FearPotion": "恐惧药水", "Fire Potion": "火焰药水",
    "LiquidMemories": "液态记忆", "PowerPotion": "能力药水", "Regen Potion": "再生药水",
    "SkillPotion": "技能药水", "SpeedPotion": "速度药水", "Strength Potion": "力量药水",
}
POTION_RULES = {
    "Ancient Potion": "获得人工制品以抵挡后续负面效果", "AttackPotion": "生成一张临时零费攻击牌",
    "BlessingOfTheForge": "升级本场战斗中的当前手牌", "Block Potion": "立即增加格挡",
    "BloodPotion": "按生命上限的比例回血", "ColorlessPotion": "从无色卡牌中选一张临时零费牌",
    "CultistPotion": "获得仪式，随回合推进积累力量", "Dexterity Potion": "提高本场的敏捷",
    "Energy Potion": "增加本回合能量", "EssenceOfSteel": "获得多层护甲",
    "FearPotion": "对单个敌人施加易伤", "Fire Potion": "对单个敌人造成直接伤害",
    "LiquidMemories": "把弃牌堆中的一张牌拿回手牌并令其本回合零费",
    "PowerPotion": "生成一张临时零费能力牌", "Regen Potion": "在后续回合逐渐恢复生命",
    "SkillPotion": "生成一张临时零费技能牌", "SpeedPotion": "提高本回合的敏捷",
    "Strength Potion": "提高本场的力量",
}
RELICS = {
    "Akabeko": "赤牛", "Anchor": "船锚", "Ancient Tea Set": "古茶具", "Blood Vial": "血瓶",
    "Burning Blood": "燃烧之血", "Busted Crown": "破碎金冠", "Chemical X": "化学物X",
    "Coffee Dripper": "咖啡滤杯", "DollysMirror": "多利之镜", "FossilizedHelix": "化石螺旋",
    "Frozen Eye": "冰冻之眼", "HornCleat": "系船夹板", "Lantern": "灯笼", "Magic Flower": "魔法花",
    "MealTicket": "餐券", "Medical Kit": "医疗箱", "Mummified Hand": "木乃伊之手",
    "OrangePellets": "橙色药丸", "Orichalcum": "奥利哈钢", "Ornamental Fan": "精致折扇",
    "Orrery": "星盘", "Pandora's Box": "潘多拉魔盒", "PreservedInsect": "昆虫标本",
    "Red Skull": "红头骨", "Regal Pillow": "皇家枕头", "Runic Cube": "符文立方体",
    "SacredBark": "神圣树皮", "Singing Bowl": "唱碗", "Snecko Eye": "蛇眼",
    "Tiny Chest": "小宝箱", "Vajra": "金刚杵", "White Beast Statue": "白兽雕像",
}
RELIC_RULES = {
    "Akabeko": "每场战斗的第一次攻击增伤", "Anchor": "首回合获得格挡",
    "Ancient Tea Set": "经过篝火后提高下一场开局能量", "Blood Vial": "每场战斗开始时回血",
    "Busted Crown": "每回合多一点能量，卡牌奖励会少两个选项",
    "Chemical X": "X 费牌的 X 额外增加 2", "Coffee Dripper": "每回合多一点能量，篝火不能休息",
    "DollysMirror": "复制主牌组中选定的一张牌", "FossilizedHelix": "每场第一次失去生命会被缓冲抵消",
    "Frozen Eye": "允许查看抽牌堆顺序", "HornCleat": "第二回合开始时获得格挡",
    "Lantern": "提高每场战斗的开局能量", "Magic Flower": "提高战斗中的治疗量",
    "MealTicket": "进入商店时回血", "Medical Kit": "允许打出并消耗原本不能打出的状态牌",
    "Mummified Hand": "打出能力牌时，手中随机一张牌本回合归零费",
    "OrangePellets": "同回合打出攻击、技能、能力三类牌后清除减益",
    "Orichalcum": "回合结束无格挡时提供格挡", "Ornamental Fan": "每回合每打三张攻击牌获得格挡",
    "Orrery": "立刻提供五份卡牌奖励", "Pandora's Box": "随机转化主牌组内所有打击与防御",
    "PreservedInsect": "降低精英战中敌人的初始生命", "Red Skull": "低血量时增加力量",
    "Regal Pillow": "篝火休息可额外回血", "Runic Cube": "每次失去生命时抽牌",
    "SacredBark": "药水效果翻倍", "Singing Bowl": "选牌奖励可以改选提高生命上限",
    "Snecko Eye": "每回合多抽两张牌，抽牌时费用随机变化",
    "Tiny Chest": "每第四个未知房间变成宝箱", "Vajra": "每场战斗初始获得力量",
    "White Beast Statue": "战斗奖励会出现药水",
}
EVENTS = {"Neow": "涅奥", "Big Fish": "大鱼", "Golden Shrine": "黄金神龛",
          "Upgrade Shrine": "升级神龛", "Spire Heart": "尖塔之心"}
NAMES = {"card": CARDS, "monster": MONSTERS, "potion": POTIONS, "relic": RELICS, "event": EVENTS}
ENTITY_LABELS = {"card": "卡牌", "monster": "敌人", "potion": "药水", "relic": "遗物",
                 "event": "事件", "encounter": "遭遇", "power": "效果"}
INTENTS = {
    "ATTACK": "攻击", "ATTACK_BUFF": "攻击并强化", "ATTACK_DEBUFF": "攻击并施加减益",
    "ATTACK_DEFEND": "攻击并防御", "BUFF": "强化", "DEBUFF": "施加减益",
    "STRONG_DEBUFF": "施加强力减益", "DEFEND": "防御", "DEFEND_DEBUFF": "防御并施加减益",
    "DEFEND_BUFF": "防御并强化", "ESCAPE": "逃跑", "MAGIC": "特殊行动",
    "NONE": "暂无行动", "SLEEP": "休眠", "STUN": "眩晕", "UNKNOWN": "特殊意图（问号）",
    "HIDDEN": "意图不可见", "NONE_ROW": "意图未显示",
}
PURPOSE = {
    "NONE": "选择", "DISCARD": "弃置", "EXHAUST": "消耗", "UPGRADE": "升级",
    "REMOVE": "移除", "TRANSFORM": "转化", "TO_HAND": "拿回手牌", "TO_DRAW_TOP": "置于抽牌堆顶",
    "RETAIN": "保留", "DUPLICATE": "复制", "BOTTLE": "装瓶", "CHOOSE": "选择",
    "TO_DRAW_BOTTOM": "置于抽牌堆底", "PLAY": "打出", "SCRY": "预见后弃置",
}
NEOW_REWARDS = {
    "RANDOM_COLORLESS_2": "从无色稀有牌中选一张", "THREE_CARDS": "从三张牌中选一张",
    "ONE_RANDOM_RARE_CARD": "获得一张随机稀有牌", "REMOVE_CARD": "移除一张牌", "UPGRADE_CARD": "升级一张牌",
    "RANDOM_COLORLESS": "从无色牌中选一张", "TRANSFORM_CARD": "转化一张牌",
    "THREE_SMALL_POTIONS": "获得三瓶随机药水", "RANDOM_COMMON_RELIC": "获得一个随机普通遗物",
    "TEN_PERCENT_HP_BONUS": "提高 {amount} 点生命上限", "HUNDRED_GOLD": "获得 {amount} 金币",
    "THREE_ENEMY_KILL": "前三场战斗中的敌人初始生命降为 1", "REMOVE_TWO": "移除两张牌",
    "TRANSFORM_TWO_CARDS": "转化两张牌", "ONE_RARE_RELIC": "获得一个随机稀有遗物",
    "THREE_RARE_CARDS": "从三张稀有牌中选一张", "TWO_FIFTY_GOLD": "获得 {amount} 金币",
    "TWENTY_PERCENT_HP_BONUS": "提高 {amount} 点生命上限", "BOSS_RELIC": "初始遗物换随机首领遗物",
}
NEOW_COSTS = {"NONE": "", "TEN_PERCENT_HP_LOSS": "失去 {amount} 点生命上限", "NO_GOLD": "失去所有金币",
              "CURSE": "获得一张诅咒", "PERCENT_DAMAGE": "承受 {amount} 点伤害"}
KEYS = {"ruby_key": "红宝石钥匙", "emerald_key": "翡翠钥匙", "sapphire_key": "蓝宝石钥匙"}
STATS = (*timeline.RESOURCES, "turn", "energy", "block", "hand_size", "draw_size", "discard_size",
         "exhaust_size", "cards_played_this_turn", "potion_slots", "runic_dome", "room_kind",
         "event_id", "event_screen", "final_act", *KEYS)


def _name(category: str, identifier: str, upgrades: int = 0) -> str:
    label = NAMES.get(category, {}).get(identifier)
    if label is None:
        label = f"{ENTITY_LABELS[category]}（{identifier}）"
    return label + "+" * max(0, upgrades)


@cache
def _schema_data():
    from sts_env import VecEnv

    _, schema, layout, names = timeline.runtime()
    static = VecEnv(1, num_threads=1).static_tables()
    columns = {name: {col.name: col.offset for col in table.columns}
               for tables in (schema.tables, schema.static_tables) for name, table in tables.items()}
    return schema, layout, names, static, columns


class PublicState:
    """Named access to the released observation tables and the visible master deck."""

    def __init__(self, obs, deck):
        self.obs = obs
        self.deck = Counter((row["id"], row["upgrades"]) for row in deck)
        self.upgradeable = sum(row["can_upgrade"] for row in deck)
        self.schema, self.layout, self.names, self.static, self.columns = _schema_data()
        self.stats = self.row("scalars", None, STATS)
        self.kind = self.enum("decision_kind", self.cell("scalars", None, "decision_kind")).lower()
        self.monsters = self._visible_monsters()
        self.relics = self._inventory("relics", "relic")
        self.potions = self._inventory("potions", "potion")
        power_cols = self.columns["powers"]
        self.powers = {(int(row[power_cols["owner"]]), self.identifier("power", row[power_cols["power_id"]])):
                       int(row[power_cols["amount"]]) for row in self.obs["powers"][0] if row[power_cols["power_id"]]}

    def row(self, table, index, fields):
        cells = self.obs[table][0] if index is None else self.obs[table][0, index]
        return {field: int(cells[self.columns[table][field]]) for field in fields}

    def cell(self, table, index, field):
        return self.row(table, index, (field,))[field]

    def enum(self, category, identifier):
        return self.schema.enums[category][identifier]

    def identifier(self, category, code):
        return self.names[category][code - 1] if code else ""

    def label(self, category, code, upgrades=0):
        return _name(category, self.identifier(category, code), upgrades)

    def _inventory(self, table, category):
        identifiers = self.obs[table][0, :, self.columns[table][f"{category}_id"]]
        return {slot: self.identifier(category, code) for slot, code in enumerate(identifiers) if code}

    def _visible_monsters(self):
        fields = ("monster_id", "list_pos", "hp", "max_hp", "block", "intent", "intent_dmg", "intent_hits",
                  "half_dead", "dying", "escaping", "card_targetable")
        monsters = {}
        for slot, code in enumerate(self.obs["monsters"][0, :, self.columns["monsters"]["monster_id"]]):
            if code:
                m = self.row("monsters", slot, fields)
                m["id"] = self.identifier("monster", code)
                m["slot"] = slot
                m["name"] = f"{self.label('monster', code)}（{slot + 1}号位）"
                m["intent"] = self.enum("intent", m["intent"])
                m["shown_damage"] = m["intent_dmg"] * m["intent_hits"]
                monsters[slot] = m
        return monsters

    def card(self, index):
        fields = ("card_id", "loc", "pos", "count", "upgrades", "cost_for_turn", "damage", "block", "magic", "price")
        card = self.row("cards", index, fields)
        code = card["card_id"]
        card.update(id=self.identifier("card", code), name=self.label("card", code, card["upgrades"]),
                    loc=self.enum("loc", card["loc"]))
        meta = self.static["card_meta"][code]
        col = self.columns["card_meta"]
        card["type"] = self.enum("card_type", int(meta[col["type"]]))
        card["target_type"] = self.enum("card_target", int(meta[col["target"]]))
        card["free"] = bool(self.cell("cards_b", index, "free_to_play_once"))
        card["exhausts"] = bool(self.cell("cards_b", index, "exhaust"))
        card["same_deck_count"] = sum(count for (identifier, _), count in self.deck.items()
                                      if identifier == card["id"])
        card["rule"] = CARD_RULES.get(card["id"], "")
        card["upgrade"] = self._upgrade_stats(card, meta, col)
        return card

    @staticmethod
    def _upgrade_stats(card, meta, col):
        if card["upgrades"]:
            return []
        cost, upgraded_cost = (int(meta[col[field]]) for field in ("cost", "cost_upgraded"))
        changes = [f"基础费用 {cost}→{upgraded_cost}"] if cost >= 0 and cost != upgraded_cost else []
        for key, label in (("damage", "基础伤害"), ("block", "基础格挡")):
            base, delta = (int(meta[col[field]]) for field in (key, f"{key}_upgrade_delta"))
            if base >= 0 and delta:
                changes.append(f"{label} {base}→{base + delta}")
        base, delta = (int(meta[col[field]]) for field in ("magic", "magic_upgrade_delta"))
        if card["id"] == "True Grit":
            changes.append(UPGRADE_MAGIC[card["id"]])
        elif base >= 0 and delta and card["id"] in UPGRADE_MAGIC:
            changes.append(f"{UPGRADE_MAGIC[card['id']]} {base}→{base + delta}")
        return changes


def _event_text(event, label, quantity):
    if event == "Big Fish":
        return {0: f"吃香蕉，回复 {quantity} 点生命", 2: f"吃甜甜圈，增加 {quantity} 点生命上限",
                4: "打开盒子，得随机遗物并获得悔恨", 5: "离开大鱼事件"}.get(label)
    if event == "Golden Shrine":
        return {0: f"祈祷，领取 {quantity} 金币", 2: "亵渎神龛，领取 275 金币并获得悔恨",
                3: "离开黄金神龛"}.get(label)
    if event == "Upgrade Shrine":
        return {0: "借神龛升级一张牌", 1: "离开升级神龛"}.get(label)
    if event == "Spire Heart":
        return {0: "继续尖塔之心对话", 1: "继续尖塔之心对话", 3: "开启通往终幕的门"}.get(label)
    return "继续事件" if label == 23 else None


def _option(state, index):
    fields = ("kind", "content_id", *(f"p{i}" for i in range(7)))
    code, content, p0, p1, p2, p3, p4, p5, p6 = state.row("options", index, fields).values()
    kind = state.enum("option_kind", code)
    data = dict(kind=kind, content_id=content)
    if kind == "MAP":
        symbol = state.enum("room_symbol", p2)
        room = timeline.ROOMS[symbol]
        path = state.row("paths", index + 1, ("end_monster_min", "end_monster_max", "end_elite_min",
                         "end_elite_max", "next_rest_min", "green_key", "needs_wing"))
        data.update(room=symbol, path=path, x=p0, y=p1,
                    label=room if symbol == "BOSS" else f"{room} · 第 {p0 + 1} 列")
    elif kind == "NEOW":
        if content:
            reward = NEOW_REWARDS[state.identifier("neow_type", content)].format(amount=p3)
            cost = NEOW_COSTS[state.identifier("neow_drawback", p0)].format(amount=p2)
            data.update(reward=reward, cost=cost, label=f"{reward}（{cost}）" if cost else reward)
        else:
            data["label"] = "继续与涅奥对话"
    elif kind == "EVENT":
        event = state.identifier("event", content)
        name = _name("event", event)
        entity_kind = state.enum("option_entity", p4).lower()
        entity = state.label(entity_kind, p5, p6 if entity_kind == "card" else 0) if p5 else ""
        label = _event_text(event, p0, p1) or f"{name} · 第 {index + 1} 项"
        data.update(event=event, event_label=name, label=f"{label}（{entity}）" if entity else label,
                    text_index=p0, visible_values=[p1, p2, p3], entity=entity)
    elif kind == "CAMPFIRE":
        data.update(label=timeline.CAMPFIRE[content], heal=p0)
    elif kind in ("BOSS_RELIC", "SHOP_RELIC", "SHOP_POTION"):
        category = "potion" if kind == "SHOP_POTION" else "relic"
        item = state.identifier(category, content)
        label = _name(category, item)
        if kind != "BOSS_RELIC":
            data["price"] = p0
            label = f"购买{label}（{p0} 金币）"
        rules = POTION_RULES if category == "potion" else RELIC_RULES
        data.update(label=label, item=item, rule=rules.get(item, ""))
    elif kind == "REWARD":
        labels = {1: "打开卡牌奖励", 2: f"领取 {p0} 金币", 5: f"取回 {p0} 金币",
                  6: "领取翡翠钥匙", 7: "领取蓝宝石钥匙"}
        label = labels.get(content, "领取奖励")
        if content == 3:
            label = f"领取{state.label('relic', p1)}"
        if content == 4:
            label = f"领取{state.label('potion', p2)}"
        data.update(label=label, gold=p0 if content in (2, 5) else 0, linked_index=p3 - 1)
    elif kind == "SHOP":
        data.update(label="查看商品", purge_price=p0)
    elif kind == "SHOP_PURGE":
        data.update(label=f"移除一张牌（{p0} 金币）", price=p0)
    elif kind == "CHEST":
        data["label"] = "打开宝箱"
    elif kind == "SINGING_BOWL":
        data.update(label=f"提高 {p0} 点生命上限", max_hp=p0)
    elif kind == "MATCH_SLOT":
        shown = state.label("card", content, p1) if content else "未见过"
        data["label"] = f"翻开第 {index + 1} 张牌（{shown}）"
    else:
        data["label"] = f"选择第 {index + 1} 项"
    return data


def _action(state, action, selection):
    from sts_env.layout import VERBS

    verb = VERBS[state.layout["verb"][action]]
    row = int(state.layout["src_row"][action])
    target = int(state.layout["tgt_row"][action])
    data = dict(id=action, verb=verb)
    if target >= 0:
        data["target"] = state.monsters[target]
    target_label = f" → {data['target']['name']}" if target >= 0 else ""
    if verb in ("PLAY", "SELECT_CARD"):
        card = state.card(row)
        data["card"] = card
        if verb == "PLAY":
            data["label"] = f"打出{card['name']}（手牌 {card['pos'] + 1}）{target_label}"
            if card["id"] == "Sword Boomerang":
                data["label"] += " → 每段随机目标"
            elif card["target_type"] == "ALL_ENEMY":
                data["label"] += " → 全体敌人"
            if card["type"] == "ATTACK":
                targets = (target,) if target >= 0 else state.monsters
                data["damage"] = {str(i): int(state.obs["hand_dmg"][0, row, i]) for i in targets
                                  if state.obs["hand_dmg"][0, row, i] >= 0}
        elif state.kind == "shop":
            data["label"] = f"购买{card['name']}（{card['price']} 金币）"
        else:
            prefix = selection["purpose_label"] if selection else "选取"
            copies = f"（相同条件 {card['count']} 张）" if card["count"] > 1 else ""
            position = f"（第 {card['pos'] + 1} 格）" if card["pos"] >= 0 else ""
            data["label"] = f"{prefix}{card['name']}{copies or position}"
    elif verb in ("USE_POTION", "DISCARD_POTION"):
        identifier = state.potions[row]
        data["potion"] = dict(id=identifier, slot=row, potency=state.cell("potions", row, "potency"),
                              rule=POTION_RULES.get(identifier, ""))
        prefix = "使用" if verb == "USE_POTION" else "丢弃"
        data["label"] = f"{prefix}{_name('potion', identifier)}（第 {row + 1} 格）{target_label}"
    elif verb == "CHOOSE_OPTION":
        data["option"] = _option(state, row)
        data["label"] = data["option"]["label"]
    elif verb == "END_TURN":
        data["label"] = "结束回合"
    elif verb == "CONFIRM":
        data["label"] = "确认选择" if selection else "继续"
    else:
        data["label"] = {"card_reward": "跳过选牌", "boss_relic": "跳过首领遗物",
                         "shop": "离开商店", "card_choice": "跳过战斗选牌",
                         "combat_reward": "离开奖励界面"}.get(state.kind, "取消选择")
    return data


def _selection(state):
    if state.kind not in ("hand_select", "grid_select", "deck_select", "card_choice"):
        return None
    fields = ("select_source_kind", "select_source_id", "select_purpose", "select_min", "select_max",
              "select_picked", "select_any_number")
    data = state.row("scalars", None, fields)
    source = state.enum("select_source_kind", data["select_source_kind"]).lower()
    identifier = data["select_source_id"]
    purpose = state.enum("select_purpose", data["select_purpose"])
    if source in ENTITY_LABELS and identifier:
        opened_by = state.label(source, identifier)
    elif source == "shop":
        opened_by = "商店移除服务"
    elif source == "campfire":
        opened_by = "篝火"
    elif source == "neow":
        opened_by = "涅奥祝福"
    else:
        opened_by = KINDS[state.kind]
    data.update(source=source, opened_by=opened_by, purpose=purpose, purpose_label=PURPOSE[purpose])
    return data


def _resources(state):
    sc = state.stats
    return f"第 {sc['act']} 幕 · 第 {sc['floor']} 层，生命 {sc['hp']}/{sc['max_hp']}，{sc['gold']} 金币，主牌组 {sc['deck_size']} 张"


def _intent(m):
    description = INTENTS[m["intent"]]
    if m["intent_hits"] > 1:
        return f"{description} {m['intent_dmg']}×{m['intent_hits']}"
    if m["intent_hits"] == 1:
        return f"{description} {m['intent_dmg']}"
    return description


def _combat_context(state, danger):
    sc = state.stats
    enemies = "、".join(f"{m['name']} {m['hp']}/{m['max_hp']} 血"
                        + (f"、{m['block']} 格挡" if m["block"] else "")
                        + f"、{_intent(m)}" for m in state.monsters.values() if not (m["dying"] or m["escaping"]))
    context = (f"第 {sc['turn']} 回合，生命 {sc['hp']}/{sc['max_hp']}，"
               f"能量 {sc['energy']}，格挡 {sc['block']}，手牌 {sc['hand_size']} 张。")
    if enemies:
        context += f"敌方可见信息：{enemies}。"
    if danger["shown_damage"]:
        context += f"已显示的敌方攻击合计 {danger['shown_damage']} 点。"
    return context


def _combat_risk(state, chosen, danger):
    act = chosen["verb"]
    powers = state.powers
    cautions = []
    if danger["hidden"]:
        cautions.append("有敌方意图不可见，无法据此计算完整来袭伤害")
    if act == "PLAY" and danger["beat"]:
        cautions.append(f"腐化之心的死亡律动在出牌时造成 {danger['beat']} 点伤害，可由格挡抵挡")
    target = chosen.get("target")
    slots = [target["slot"]] if target else list(state.monsters)
    for slot in slots:
        for power, description in (("Invincible", "每回合可损失的生命受无敌限制"),
                                   ("Intangible", "无实体可压低每段伤害"),
                                   ("Thorns", "荆棘会反伤攻击")):
            if chosen.get("damage") and (slot + 1, power) in powers and description not in cautions:
                cautions.append(description)
    return cautions


def _cost(card, energy):
    if card["free"]:
        return "本次免费"
    cost = card["cost_for_turn"]
    if cost == -1:
        return f"X 费，当前有 {energy} 能量"
    return f"本回合费用 {cost}" if cost >= 0 else "由当前效果允许打出"


def _combat_text(state, chosen, options, danger):
    sc = state.stats
    verb = chosen["verb"]
    caution = _combat_risk(state, chosen, danger)
    if verb == "END_TURN":
        damage = danger["shown_damage"]
        usable = list(dict.fromkeys(o["card"]["name"] for o in options if o["verb"] == "PLAY"))
        if damage > sc["block"]:
            reason = f"结束回合会交给敌方行动。已有 {sc['block']} 格挡，比已显示的 {damage} 点攻击少 {damage - sc['block']} 点。"
        elif damage:
            reason = f"当前 {sc['block']} 格挡与已显示的 {damage} 点攻击直接对照，账面上可覆盖。"
        else:
            reason = "结束回合会让敌方按各自意图行动，再进入下一次可操作时点。"
        if usable:
            caution.append(f"还可打出{'、'.join(usable[:4])}，结束回合会放弃此时直接出牌")
        elif sc["energy"]:
            caution.append(f"余下 {sc['energy']} 能量通常在回合推进时失去")
        else:
            caution.append("回合末效果、敌方行动顺序和多段伤害可能改变实际失血")
    elif verb == "PLAY":
        card = chosen["card"]
        details = [_cost(card, sc["energy"])]
        if card["rule"]:
            details.append(card["rule"])
        if chosen.get("damage"):
            damage = "、".join(f"{state.monsters[int(slot)]['name']} {value}"
                              for slot, value in chosen["damage"].items())
            details.append(f"当前每段牌面伤害读数为 {damage} 点")
        if chosen.get("target") and chosen.get("damage"):
            target = chosen["target"]
            details.append(f"目标有 {target['hp']} 血、{target['block']} 格挡，意图为{_intent(target)}")
        if card["id"] == "Second Wind":
            hand = (state.card(i) for i in range(sc["hand_size"]) if i != card["pos"])
            count = sum(c["type"] != "ATTACK" for c in hand)
            details.append(f"目前其余非攻击手牌有 {count} 张")
        if card["id"] == "Pummel" and card["magic"] > 0:
            details.append(f"牌面上共 {card['magic']} 段")
        if card["id"] == "Spot Weakness" and chosen.get("target"):
            details.append(f"当前目标意图为{_intent(chosen['target'])}")
        if card["block"] > 0:
            details.append(f"当前牌面格挡读数 {card['block']}")
            gap = danger["shown_damage"] - sc["block"]
            if gap > 0:
                details.append(f"已显示的来袭数字比现有格挡高 {gap} 点")
        reason = "。".join(details) + "。"
        if card["exhausts"]:
            caution.append("牌面标有消耗，本次打出通常在该场少一张可循环的同牌")
        if card["id"] in ("Bloodletting", "Hemokinesis", "Brutality", "Combust"):
            caution.append("此牌有生命代价，低血量时须核对能否承受")
        if card["id"] == "Battle Trance":
            caution.append("先打会限制同回合其余抽牌效果，次序会影响过牌")
        if card["id"] in ("Fiend Fire", "Second Wind", "Sever Soul", "Burning Pact", "True Grit"):
            caution.append("消耗会改变本场后续可以再次抽到的牌")
        if chosen.get("damage") and not caution:
            caution.append("牌面读数还要经过敌人格挡和相关能力，击杀取决于完整结算")
        if not caution:
            cost_for_turn = max(0, card["cost_for_turn"]) if not card["free"] else 0
            if card["cost_for_turn"] == -1 and not card["free"]:
                caution.append(f"投入此时的 {sc['energy']} 能量，可能挤掉同回合其他牌")
            elif cost_for_turn:
                caution.append(f"按当前费用，打出后预留 {max(0, sc['energy'] - cost_for_turn)} 能量给后续牌")
            else:
                caution.append("零费牌仍会计入出牌次数，抽牌或回合触发效果取决于出牌顺序")
    else:
        potion = chosen["potion"]
        reason = ("腾出一个药水格，可用于后续奖励或补给。" if verb == "DISCARD_POTION"
                  else f"{potion['rule'] or '使用此槽位的战斗道具'}。当前药效读数 {potion['potency']}。")
        caution.append("耗掉这一瓶会减少后续战斗的药水储备")
    return reason, "；".join(caution) + "。"


def _chosen_comparison(chosen, alternatives):
    """Compare mechanically distinct choices and omit identical physical copies."""
    def identity(option):
        card = option.get("card", {})
        potion = option.get("potion", {})
        target = option.get("target", {})
        return (option["verb"], card.get("id", option["label"]), card.get("upgrades"),
                card.get("cost_for_turn"), card.get("free"), card.get("damage"), card.get("block"),
                potion.get("slot"), target.get("slot"))

    key = identity(chosen)
    seen = {key}
    unique = []
    for option in alternatives:
        signature = identity(option)
        if signature not in seen:
            unique.append(option)
            seen.add(signature)
    return unique


def _route(option):
    path = option["path"]
    rest = f"下一处篝火最快 {path['next_rest_min']} 步" if path["next_rest_min"] else "无后续篝火"
    low, high = path["end_elite_min"], path["end_elite_max"]
    elite = f"{low} 至 {high}" if low != high else str(low)
    return f"含目的地的后续路线有 {elite} 个精英节点，{rest}"


def _selection_text(state, chosen, selection):
    source, purpose, label = (selection[key] for key in ("opened_by", "purpose", "purpose_label"))
    count = (f"已选 {selection['select_picked']} 张，数量可自定" if selection["select_any_number"] else
             f"已选 {selection['select_picked']} 张，上限 {selection['select_max']} 张")
    if chosen["verb"] == "CONFIRM" and not selection["select_picked"] and selection["select_min"]:
        # The master-deck confirmation overlay does not expose its pending pick here.
        return (f"{source}的{label}窗口已开放确认。",
                f"确认先前选择，交由{source}执行{label}。", "确认时才结算对主牌组的改变。")
    context = f"{source}开启{label}窗口，{count}。"
    if chosen["verb"] == "CONFIRM":
        return context, f"提交窗口里已选的 {selection['select_picked']} 张牌，交由{source}结算。", "提交后进入下一步结算。"
    if chosen["verb"] == "SKIP":
        return context, f"结束{label}窗口，保留当前未选择的牌。", "跳过会放弃本窗口的选牌效果。"
    card = chosen["card"]
    decisions = {
        "UPGRADE": (f"可核对的升级变化为{'、'.join(card['upgrade'])}" if card["upgrade"] else
                    f"升级{card['name']}，后续可按牌面复核费用、数值或效果变化"),
        "EXHAUST": f"把{card['name']}从本场的牌循环中移出",
        "REMOVE": f"从主牌组删去一张{card['name']}，总牌数减少后牌组中其余牌更容易抽到",
        "TO_HAND": f"把{card['name']}移回手牌，重新提供这一张牌的出手机会",
        "TO_DRAW_TOP": f"将{card['name']}放到抽牌堆顶，安排下一次抽牌",
        "DUPLICATE": f"增加一张{card['name']}的复制品",
    }
    reason = decisions.get(purpose, card["rule"] or f"{label}{card['name']}，基础牌面费用为{_cost(card, state.stats['energy'])}")
    risks = {
        "UPGRADE": "这次机会给了所选牌，其他可升级牌留待下次",
        "EXHAUST": "本场之后的普通抽牌无法再抽到被消耗的这一张",
        "REMOVE": f"移除后失去这张牌的牌面功能，主牌组当前共有 {card['same_deck_count']} 张同种牌",
        "TO_HAND": "选择占用了本次取回机会，回手后的可用性仍取决于能量和牌面限制",
        "TO_DRAW_TOP": "下一次抽牌通常先抽这张牌，其余抽牌被往后推",
        "DUPLICATE": "复制会让这张牌占据更多抽牌位置，也重复其费用与获益条件",
    }
    caution = risks.get(purpose, f"这次选牌名额给了{card['name']}，其他选项留在本次选择之外")
    if state.kind == "card_choice":
        caution = "战斗中生成的牌只用于当前战斗，生成后还要考虑当回合出牌次序"
    if state.kind == "deck_select" and purpose == "CHOOSE":
        reason = f"把{card['name']}加入主牌组。{card['rule']}" if card["rule"] else f"把{card['name']}加入主牌组"
        caution = "新增牌会占据后续抽牌的位置"
        if card["id"] in ("AscendersBane", "Burn", "Dazed", "Regret", "Void", "Wound"):
            caution += "，状态或诅咒可能妨碍抽牌"
    return context, reason.rstrip("。") + "。", caution + "。"


def _card_reward(state, chosen):
    deck_size = state.stats["deck_size"]
    card = chosen.get("card")
    if card:
        stats = []
        if card["damage"] >= 0:
            stats.append(f"{card['damage']} 伤害")
        if card["block"] >= 0:
            stats.append(f"{card['block']} 格挡")
        role = "，".join(stats)
        uses = card["rule"] or role or "提供一个新的可抽牌选项"
        return (f"{card['name']}加入主牌组后提供这一作用：{uses}。"
                f"当前主牌组已有 {card['same_deck_count']} 张同种牌。",
                f"主牌组现为 {deck_size} 张，加入后会分走原有牌的抽牌位置；费用和启动条件要在后续战斗兑现。")
    if chosen.get("option", {}).get("kind") == "SINGING_BOWL":
        amount = chosen["option"]["max_hp"]
        return f"唱碗将此次选牌机会换成 {amount} 点生命上限。", "这次可选牌会随奖励关闭。"
    return (f"跳过可以保留 {deck_size} 张的原有牌组与抽牌密度。",
            "本次奖励的牌全部放弃，后面出现同一张牌取决于之后的奖励。")


def _outside_text(state, chosen, options):
    k = state.kind
    sc = state.stats
    verb = chosen["verb"]
    opt = chosen.get("option", {})
    label = chosen["label"]
    if k == "neow":
        if "reward" in opt:
            cost = f"；公开代价为{opt['cost']}" if opt["cost"] else ""
            return f"开局资源将按涅奥祝福改变，奖励为{opt['reward']}{cost}。", "随机牌或遗物的具体结果须在领取后确认。"
        return "推进涅奥对话，进入下一阶段。", "这一步是对话推进，祝福的取舍发生在选项页。"
    if k == "map":
        if verb == "CONFIRM":
            return "结束当前房间的流程，返回可选路线。", "具体前往的房间将在随后出现的地图选项中决定。"
        path = opt["path"]
        reason = f"进入{label}。{_route(opt)}。"
        caution = {
            "ELITE": "精英战通常比普通战斗更消耗血量和药水",
            "EMERALD": "燃烧精英带额外强化，翡翠钥匙须在胜利后的奖励界面领取",
            "EVENT": "未知房间的实际落点进入时揭晓",
            "SHOP": f"当前 {sc['gold']} 金币，实际商品与价格进入商店后揭晓",
            "REST": "篝火可用选项由遗物、钥匙和当前牌组决定",
            "BOSS": "进入当幕首领战，战斗资源来自当前对局",
        }.get(opt["room"], "普通战斗可获得补牌机会，也会消耗生命或药水")
        if path["green_key"] == 1:
            caution += "；此路线仍通往本幕燃烧精英"
        if path["green_key"] == 2 and any(o.get("option", {}).get("path", {}).get("green_key") == 1 for o in options):
            caution += "；此分岔会失去本幕燃烧精英的路线"
        if path["needs_wing"]:
            caution += "；此步消耗一次飞翼之靴充能"
        return reason, caution + "。"
    if k == "campfire":
        rest = next((o["option"]["heal"] for o in options if o.get("option", {}).get("content_id") == 1), None)
        missing = sc["max_hp"] - sc["hp"]
        heal = f"休息按钮显示回复 {rest} 点，当前距满血差 {missing} 点" if rest is not None else "本节点无休息选项"
        reason = {
            1: f"{heal}，休息可在下次战斗前恢复生命",
            2: f"当前可升级 {state.upgradeable} 张牌。先打开升级界面，下一节点才指定升级对象",
            3: "在之后的战斗中获得额外起始力量",
            4: "用篝火机会移除一张主牌组中的卡",
            5: "用篝火机会领取一个随机遗物",
            6: "取得进入终幕所需的红宝石钥匙",
        }.get(opt.get("content_id"), "继续前往下一房间")
        caution = f"{heal}；同一次篝火只能执行一个项目" if opt.get("content_id") != 1 else "休息会用掉本次升级或取钥匙的机会"
        return reason.rstrip("。") + "。", caution + "。"
    if k == "card_reward":
        return _card_reward(state, chosen)
    if k == "event":
        if opt.get("event") == "Spire Heart":
            held = sum(sc[key] for key in KEYS)
            return f"推进尖塔之心的终幕入口，当前三色钥匙持有 {held}/3。", "进入终幕后会面对新的商店、精英和首领。"
        if opt.get("event") == "Big Fish":
            risks = {0: "回血受生命上限限制；另可换取生命上限或承担诅咒换随机遗物",
                     2: "本次放弃大鱼提供的较大幅度即时治疗或随机遗物",
                     4: "遗物具体身份领取后揭晓；悔恨会干扰后续抽牌"}
            return f"{label}。当前生命 {sc['hp']}/{sc['max_hp']}。", risks.get(opt["text_index"], "此步将离开事件") + "。"
        if opt.get("event") == "Golden Shrine":
            caution = ("祈祷可领取较少的金币；亵渎的高额金币会附带悔恨。"
                       if len(options) > 1 else "完成交易或放弃后，此步回到路线。")
            return f"{label}。目前有 {sc['gold']} 金币。", caution
        if opt.get("event") == "Upgrade Shrine":
            return f"{label}。当前有 {state.upgradeable} 张牌可以升级。", "若打开升级窗口，具体受益牌要在下一步确定。"
        return f"{label}。", "只采用事件按钮上已知的信息，随机奖励与后续遭遇留待结果页。"
    if k == "shop":
        if verb in ("CONFIRM", "SKIP"):
            return f"带着当前 {sc['gold']} 金币离开当前商店阶段。", "现有报价可能随离店而失去。"
        if opt.get("kind") == "SHOP":
            return "打开商店可见商品、价格和删牌服务。", f"当前有 {sc['gold']} 金币，移除服务标价 {opt['purge_price']} 金币。"
        entry = chosen.get("card") or opt
        price = entry["price"]
        budget = f"标价 {price} 金币，按当前余额计算购买后剩 {sc['gold'] - price}。"
        if opt.get("kind") == "SHOP_PURGE":
            return f"{budget}此步打开主牌组移除窗口，下一步指定牌。", "删牌预算无法同时用于其他商品。"
        return budget + (entry["rule"] + "。" if entry.get("rule") else ""), "支出会减少本店与后续商店的选择。"
    if k == "boss_relic":
        if verb == "SKIP":
            return "保留现有遗物和打法，跳过这一批首领遗物。", "本次遗物与其持久收益一起放弃。"
        return (f"{opt['rule']}。" if opt.get("rule") else f"领取{label}，将其加入遗物栏。",
                "这次只能从同一批首领遗物中领取一个；若遗物有公开副作用，也会持续生效。")
    if k == "combat_reward":
        if verb in ("CONFIRM", "SKIP"):
            outstanding = sum(o["verb"] == "CHOOSE_OPTION" for o in options)
            return "结束奖励阶段并推进到下一界面。", (f"仍有 {outstanding} 项可领取，继续会放弃这些选项。"
                                                     if outstanding else "当前没有待领的可选项目。")
        content = opt.get("content_id")
        if content in (2, 5):
            return f"领取奖励余额中的 {opt['gold']} 金币，当前持有 {sc['gold']}。", "金币的换牌或补给价值取决于后续是否经过商店。"
        if content == 1:
            return "打开卡牌奖励，下一节点再决定拿牌或跳过。", "查看候选牌仅推进奖励界面。"
        if content == 4:
            return (f"{label}，当前占用 {len(state.potions)}/{sc['potion_slots']} 个药水格。",
                    "新药水会占一个格子，剩余容量影响之后的领取。")
        if content in (6, 7):
            caution = "蓝宝石钥匙与宝箱中相连的遗物互斥。" if content == 7 else "凑齐三色钥匙才能打开终幕入口。"
            return f"{label}，增加进入终幕所需的一枚钥匙。", caution
        if opt.get("linked_index", -1) >= 0:
            return f"{label}，将该遗物加入遗物栏。", "界面中相连的蓝宝石钥匙同时放弃。"
        return f"{label}，将奖励纳入持有资源。", "领取后的持续收益由遗物效果与后续打法决定。"
    if k == "chest":
        return "进入宝箱的奖励界面。", "开启之前无法从观察中得知宝箱的具体内容。"
    return f"{label}。", "只有曾翻开的牌面可用于配对判断。"


def _contrast(state, chosen, alternatives, danger):
    if not alternatives:
        return ""
    if state.kind == "map":
        routes = [f"{o['label']}（{_route(o['option'])}）" for o in alternatives
                  if o.get("option", {}).get("kind") == "MAP"]
        return f" 另可去{'、'.join(routes[:3])}。" if routes else ""
    if state.stats["turn"] and state.kind == "combat_turn":
        if chosen["verb"] == "END_TURN":
            return ""
        plays = [o for o in alternatives if o["verb"] == "PLAY"]
        target = chosen.get("target")
        same_card = [o for o in plays if target and o.get("target")
                     and o["target"]["slot"] != target["slot"] and
                     o["card"]["id"] == chosen.get("card", {}).get("id")]
        if same_card:
            other = same_card[0]
            enemy = other["target"]
            damage = other.get("damage", {}).get(str(enemy["slot"]))
            number = f"，当前每段牌面读数 {damage}" if damage is not None else ""
            return f" 同牌也可指向{enemy['name']}，其有 {enemy['hp']} 血、{enemy['block']} 格挡、{_intent(enemy)}{number}。"
        guards = [o for o in plays if o["card"]["block"] > 0 and
                  o["card"]["id"] != chosen.get("card", {}).get("id")]
        if guards and danger["shown_damage"] > state.stats["block"]:
            other = max(guards, key=lambda o: o["card"]["block"])
            return f" 同回合也可用{other['label']}，牌面格挡读数 {other['card']['block']}。"
        if chosen.get("card", {}).get("block", 0) > 0:
            attacks = [o for o in plays if o.get("damage")]
            if attacks:
                other = max(attacks, key=lambda o: max(o["damage"].values()))
                return f" 若把能量转去输出，此时也可{other['label']}。"
        if not plays:
            return " 另一时序选择是直接结束回合。"
        return f" 此时也可{plays[0]['label']}。"
    if state.kind == "boss_relic":
        descriptions = [f"{o['label']}（{o['option']['rule']}）" if o.get("option", {}).get("rule") else o["label"]
                        for o in alternatives]
        return f" 同批还有{'、'.join(descriptions[:3])}。"
    if state.kind == "card_reward":
        descriptions = [f"{o['label']}（{o['card']['rule']}）" if o.get("card", {}).get("rule") else o["label"]
                        for o in alternatives]
        return f" 同批可选{'、'.join(descriptions[:3])}。"
    return f" 此时也可{'、'.join(o['label'] for o in alternatives[:3])}。"


def _inventory_changes(before, after, category):
    counts_before, counts_after = Counter(before.values()), Counter(after.values())
    gained = [_name(category, identifier) for identifier in (counts_after - counts_before).elements()]
    lost = [_name(category, identifier) for identifier in (counts_before - counts_after).elements()]
    return gained, lost


def _power_changes(before, after, same_monsters):
    labels = {
        "BeatOfDeath": "死亡律动", "Intangible": "无实体", "IntangiblePlayer": "无实体", "Invincible": "无敌",
        "Metallicize": "金属化", "Plated Armor": "多层护甲", "Thorns": "荆棘", "Vulnerable": "易伤",
        "Weakened": "虚弱", "Strength": "力量", "Dexterity": "敏捷", "Frail": "脆弱",
        "Feel No Pain": "无惧疼痛", "Dark Embrace": "黑暗之拥", "Evolve": "进化",
        "Ritual": "仪式", "No Draw": "禁止抽牌", "Artifact": "人工制品", "Buffer": "缓冲",
    }
    for key in sorted(before.powers.keys() | after.powers.keys()):
        owner, power = key
        delta = after.powers.get(key, 0) - before.powers.get(key, 0)
        if not delta or (owner and owner - 1 not in same_monsters):
            continue
        entity = before.monsters[owner - 1]["name"] if owner else "玩家"
        yield f"{entity}·{labels.get(power) or _name('power', power)} {delta:+d}"


def _after(ep, state, action):
    child = ep.copy()
    if child.step(action):
        terminal, cut, win = timeline._finish(child, state.stats["act"])
        change = ("本局通关" if win else "本局结束") if cut is None else "重演在此截断"
        if terminal == "DEATH":
            change = "玩家死亡"
        return dict(status="terminal" if cut is None else "truncated", next_kind=None, terminal=terminal,
                    delta={}, changes=[change], cut=cut)
    after = PublicState(child.observation(), child.deck())
    delta = {key: after.stats[key] - state.stats[key] for key in (*timeline.RESOURCES, *KEYS)
             if after.stats[key] != state.stats[key]}
    changes = []
    for key, label in (("hp", "生命净变化"), ("max_hp", "生命上限"), ("gold", "金币")):
        if key in delta:
            changes.append(f"{label} {delta[key]:+d}")
    for key in KEYS:
        if delta.get(key, 0) > 0:
            changes.append(f"获得{KEYS[key]}")
    gained_cards, lost_cards = after.deck - state.deck, state.deck - after.deck
    if gained_cards and lost_cards:
        for identifier, old_level in list(lost_cards):
            new_level = old_level + 1
            upgraded = min(gained_cards[identifier, new_level], lost_cards[identifier, old_level])
            if upgraded:
                gained_cards[identifier, new_level] -= upgraded
                lost_cards[identifier, old_level] -= upgraded
                changes.append(f"主牌组{_name('card', identifier, old_level)}升级为{_name('card', identifier, new_level)}"
                               + (f"（{upgraded} 张）" if upgraded > 1 else ""))
    if gained_cards or lost_cards:
        for operation, diff in (("获得", gained_cards), ("移出", lost_cards)):
            items = [f"{_name('card', identifier, upgrades)}×{count}" if count > 1 else _name("card", identifier, upgrades)
                     for (identifier, upgrades), count in sorted(diff.items()) if count]
            if items:
                changes.append(f"主牌组{operation}{'、'.join(items)}")
    for category, before_items, after_items in (("relic", state.relics, after.relics),
                                                 ("potion", state.potions, after.potions)):
        gained, lost = _inventory_changes(before_items, after_items, category)
        changes.extend(f"获得{name}" for name in gained)
        changes.extend(f"失去{name}" for name in lost)
    same_combat = (state.stats["act"], state.stats["floor"]) == (after.stats["act"], after.stats["floor"])
    if state.stats["turn"] and after.stats["turn"] and same_combat:
        if after.stats["turn"] != state.stats["turn"]:
            changes.append(f"推进至第 {after.stats['turn']} 回合，以下战斗资源包含回合结算")
        for key, label in (("energy", "能量"), ("block", "格挡"), ("hand_size", "手牌数"),
                           ("discard_size", "弃牌堆张数"), ("exhaust_size", "消耗堆张数")):
            if after.stats[key] != state.stats[key]:
                delta[key] = after.stats[key] - state.stats[key]
                changes.append(f"{label} {state.stats[key]}→{after.stats[key]}")
        comparable = {slot for slot, m in state.monsters.items()
                      if slot in after.monsters and
                      (m["id"], m["list_pos"]) == (after.monsters[slot]["id"], after.monsters[slot]["list_pos"])}
        for slot in sorted(comparable):
            before_m, after_m = state.monsters[slot], after.monsters[slot]
            for key, label in (("hp", "生命"), ("block", "格挡")):
                if before_m[key] != after_m[key]:
                    changes.append(f"{before_m['name']}{label} {before_m[key]}→{after_m[key]}")
        if {(m["list_pos"], m["id"]) for m in state.monsters.values()} != {
                (m["list_pos"], m["id"]) for m in after.monsters.values()}:
            changes.append("敌方阵列发生变化")
        changes.extend(_power_changes(state, after, comparable))
    elif state.stats["turn"] and not after.stats["turn"]:
        changes.append("离开当前战斗界面")
    if "act" in delta:
        changes.append(f"进入第 {after.stats['act']} 幕")
    if "floor" in delta:
        changes.append(f"到达第 {after.stats['floor']} 层")
    selection = _selection(after)
    if selection and state.kind == after.kind:
        original = _selection(state)
        if original["select_picked"] != selection["select_picked"]:
            changes.append(f"选牌窗口累计选中 {selection['select_picked']} 张")
        elif state.kind == "deck_select" and original["select_min"]:
            from sts_env.layout import CONFIRM

            if not state.obs["mask"][0, CONFIRM] and after.obs["mask"][0, CONFIRM]:
                changes.append("已进入待确认的选牌界面")
    if state.kind != after.kind:
        changes.append(f"进入{KINDS[after.kind]}界面")
    elif after.kind == "shop":
        if any(row[0] == after.schema.code("option_kind", "SHOP") for row in state.obs["options"][0]) and any(
                row[0] == after.schema.code("option_kind", "SHOP_PURGE") for row in after.obs["options"][0]):
            changes.append("打开货架，商品和价格已显示")
    elif after.kind == "neow" and state.stats["event_screen"] != after.stats["event_screen"]:
        changes.append("涅奥对话进入下一页")
    elif after.kind == "map" and not state.obs["options"].any() and after.obs["options"].any():
        changes.append("地图已显示下一步可选房间")
    if after.kind == "combat_turn" and (not state.stats["turn"] or not same_combat):
        enemies = "、".join(m["name"] for m in after.monsters.values())
        if enemies:
            changes.append(f"遇到{enemies}")
    return dict(status="observed", next_kind=after.kind, terminal=None, delta=delta, changes=changes)


def explain(ep, node: dict) -> dict:
    """Explain the observed action, then measure one actual step on a private copy.

    The caller supplies an episode at the verified pre-action observation. No model
    inference, hidden-state inspection, use of the policy's logits, or alternatives
    involving future rolls is required to explain the local tradeoffs.
    """
    state = PublicState(ep.observation(), ep.deck())
    if node["kind"] != state.kind:
        raise ValueError("decision kind differs from the current episode")
    selection = _selection(state)
    options = {row["action"]: _action(state, row["action"], selection) for row in node["options"]}
    chosen = options[node["chosen"]]
    other = [option for action, option in options.items() if action != node["chosen"]]
    alternatives = _chosen_comparison(chosen, other)
    before = state.stats.copy()
    danger = dict(beat=sum(state.powers.get((slot+1, "BeatOfDeath"), 0)
                           for slot,m in state.monsters.items() if not (m["escaping"] or m["half_dead"] or m["dying"])),
                  shown_damage=sum(m["shown_damage"] for m in state.monsters.values()),
                  hidden=any(m["intent"] == "HIDDEN" and not (m["escaping"] or m["half_dead"] or m["dying"])
                             for m in state.monsters.values()))
    context = _resources(state) + "。"
    if state.stats["turn"]:
        context = _combat_context(state, danger)
    if state.kind == "combat_turn" or chosen["verb"] in ("DISCARD_POTION", "USE_POTION"):
        reason, caution = _combat_text(state, chosen, list(options.values()), danger)
    elif selection:
        extra, reason, caution = _selection_text(state, chosen, selection)
        context += extra
    else:
        reason, caution = _outside_text(state, chosen, list(options.values()))
    if not other:
        reason += " 这是该节点记录的唯一可用操作。"
    caution += _contrast(state, chosen, alternatives, danger)
    after = _after(ep, state, node["chosen"])
    effect = "事后重演 · " + ("；".join(after["changes"][:8]) if after["changes"] else
                              "引擎完成此步，所核对的可见资源和决策类型没有变化") + "。"
    return dict(title=chosen["label"], context=context, reason=reason, effect=effect, caution=caution,
                labels={str(action): option["label"] for action, option in options.items()},
                evidence=dict(before=before, action=chosen, alternatives=alternatives, after=after,
                              monsters=list(state.monsters.values()), danger=danger, selection=selection))
