# -*- coding: utf-8 -*-
r"""v14.3: покупка c_hermit в магазине — печатный станок денег.

Сценарий рана 543: магазин дважды показывал c_hermit по $3 при $30-44,
политика уходила «брать нечего» — деньги мёртвым кэшем. Hermit удваивает
деньги (+до $20) и активируется бесплатно (use_consumables).

Запуск: py bot\tests\_test_hermit.py
"""
import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import shop as sh


def gs(money, ante=4, shop_cards=(), cons=(), jokers=()):
    return {
        'money': money,
        'ante_num': ante,
        'reroll_cost': 5,
        'jokers': {'limit': 5, 'cards': list(jokers)},
        'shop': {'cards': list(shop_cards)},
        'consumables': {'cards': list(cons), 'limit': 2},
        'hands': {},
    }


def item(key, price):
    return {'key': key, 'cost': {'buy': price}}


ok = True

def check(name, cond):
    global ok
    print(('✔' if cond else '✘'), name)
    ok = ok and cond


# 1) фаза 2 ($34), Hermit $3 — купить: gain = 20 - 3 = 17 >= 8
g = gs(34, shop_cards=[item('c_hermit', 3), item('j_sly', 3)],
       jokers=[{'key': 'j_joker'}])
d = sh.decide(g)
check('фаза 2: Hermit куплен',
      d['action'] == 'buy' and d['key'] == 'c_hermit')

# 2) фаза 1 без угрозы ($20 < $25, анте 1 — норма покрывается j_joker) —
#    не bought (правило юзера «копим на интерес»)
g = gs(20, ante=1, shop_cards=[item('c_hermit', 3)],
       jokers=[{'key': 'j_joker'}])
d = sh.decide(g)
check('фаза 1 без угрозы: Hermit не куплен', d['action'] != 'buy')

# 3) фаза 1 под угрозой ($20, анте 4: норма 64 >> мощь 4) — купить
g = gs(20, ante=4, shop_cards=[item('c_hermit', 3)],
       jokers=[{'key': 'j_joker'}])
d = sh.decide(g)
check('фаза 1 под угрозой: Hermit куплен',
      d['action'] == 'buy' and d['key'] == 'c_hermit')

# 4) оба слота консьюмабла заняты — не bought (Hermit не влезет)
g = gs(34, shop_cards=[item('c_hermit', 3)],
       cons=[{'key': 'c_fool'}, {'key': 'c_empress'}],
       jokers=[{'key': 'j_joker'}])
d = sh.decide(g)
check('слот консьюмабла занят: Hermit не куплен',
      not (d['action'] == 'buy' and d['key'] == 'c_hermit'))

# 5) денег мало ($10 < 15): gain впритык — не bought
g = gs(10, ante=4, shop_cards=[item('c_hermit', 3)],
       jokers=[{'key': 'j_joker'}])
d = sh.decide(g)
check('деньги < $15: Hermit не куплен', d['action'] != 'buy')

# 6) регрессия: боевой xmult в фазе 2 под угрозой — Hermit его НЕ вытесняет
#    (у xmult value-порог 0.6, eff больше gain'а Hermit)
g = gs(30, shop_cards=[item('j_card_sharp', 6)],
       jokers=[{'key': 'j_joker'}, {'key': 'j_duo'}])
d = sh.decide(g)
check('регрессия: xmult предпочтительнее Hermit',
      d['action'] == 'buy' and d['key'] == 'j_card_sharp')

print('ИТОГ:', 'ЗЕЛЁНО' if ok else 'ПРОВАЛ')
sys.exit(0 if ok else 1)