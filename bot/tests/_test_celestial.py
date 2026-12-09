# -*- coding: utf-8 -*-
r"""v14.1: Celestial-пак под угрозой блайнда (фаза 1) — новая проверка.

Запуск: py bot\tests\_test_celestial.py
"""
import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import shop as sh


def gs(money, ante=3, packs=(), jokers=(), hands=None):
    return {
        'money': money,
        'ante_num': ante,
        'reroll_cost': 5,
        'jokers': {'limit': 5, 'cards': list(jokers)},
        'packs': {'cards': list(packs)},
        'hands': hands or {},
    }


def pack(key, price):
    return {'key': key, 'cost': {'buy': price}}


ok = True

def check(name, cond):
    global ok
    print(('✔' if cond else '✘'), name)
    ok = ok and cond


# 1) фаза 1, БЕЗ угрозы (анте 1: норма 4, наш j_joker её даёт) — Celestial
# не берём
g = gs(12, ante=1, packs=[pack('p_celestial_normal_1', 4)],
       jokers=[{'key': 'j_joker'}])
check('без угрозы Celestial не куплен', sh.pack_buy_plan(g) is None)

# 2) фаза 1, под угрозой (мощь мала) — Celestial берём (остаток $8 >= $4)
g = gs(12, ante=3, packs=[pack('p_celestial_normal_1', 4)],
       jokers=[{'key': 'j_joker'}])
r = sh.pack_buy_plan(g)
check('под угрозой Celestial куплен', r is not None and r['key'] == 'p_celestial_normal_1')

# 3) под угрозой, но денег впритык (остаток < RESERVE) — не берём
g = gs(6, ante=3, packs=[pack('p_celestial_normal_1', 4)],
       jokers=[{'key': 'j_joker'}])
r = sh.pack_buy_plan(g)
check('под угрозой без резерва Celestial не куплен', r is None)

# 4) регрессия: фаза 2 ($25+) — Celestial по-прежнему доступен без угрозы
# (после покупки остаётся >= REROLL_KEEP: 33-8=25)
g = gs(33, ante=6, packs=[pack('p_celestial_normal_2', 8)],
       jokers=[{'key': 'j_duo'}, {'key': 'j_hologram'}])
r = sh.pack_buy_plan(g)
check('фаза 2: Celestial доступен', r is not None and r['key'] == 'p_celestial_normal_2')

# 5) регрессия: фаза 1 без угрозы, Arcana-пак — по-прежнему не берём
g = gs(12, ante=3, packs=[pack('p_arcana_normal_1', 4)],
       jokers=[{'key': 'j_joker'}])
check('фаза 1 без угрозы: Arcana не куплен', sh.pack_buy_plan(g) is None)

print('ИТОГ:', 'ЗЕЛЁНО' if ok else 'ПРОВАЛ')
sys.exit(0 if ok else 1)