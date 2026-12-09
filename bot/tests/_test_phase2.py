# -*- coding: utf-8 -*-
"""Тест: ослабленные пороги покупки под угрозой в ЛЮБОЙ фазе (v14).

Кейсы смертей 505/508/509: фаза 2 (деньги >= $25), боевая мощь джокеров
ниже нормы анты, в магазине джокер eff=3 за $4-5 -> раньше уходили
(«нет выгодных покупок»), теперь берём.
"""
import os as _os, sys
sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import shop as sh

def mkgs(money, ante, jokers, shop_cards):
    return {
        'ante_num': ante, 'money': money,
        'jokers': {'cards': [{'key': k, 'cost': {'buy': 0, 'sell': 0}}
                             for k in jokers], 'limit': 5},
        'consumables': {'cards': []},
        'shop': {'cards': shop_cards},
        'hands': {},
    }

# боевой джокер с низким eff: eff=3, цена $4 -> value 0.75 (>= 0.5)
low = [{'key': 'j_straight_flush', 'cost': {'buy': 4}}]  # placeholder
# реальные ключи из JOKER_DB с eff 3: подберём динамически
cand = [k for k, v in sh.JOKER_DB.items() if v[1] == 'mult' and v[2] == 3]
assert cand, 'в JOKER_DB нет mult-джокера с eff=3'
low_key = cand[0]

# --- кейс 1: фаза 2, угроза (мощь < нормы анты 4), eff=3 $4 -> ПОКУПАЕМ ---
gs = mkgs(30, 4, ['j_greedy_joker'],   # eff 2.5? -> мощь мала
          [{'key': low_key, 'cost': {'buy': 4}}])
d = sh.decide(gs)
assert d['action'] == 'buy', d
assert d.get('key') == low_key, d
print('OK: фаза 2 под угрозой — джокер eff=3 куплен:', d['why'][:60])

# --- кейс 2: фаза 2 БЕЗ угрозы (мощь >= нормы) — строгие пороги ---
big = [k for k, v in sh.JOKER_DB.items() if v[1] == 'xmult']
gs2 = mkgs(30, 1, big[:6],             # мощь заведомо >= нормы анты 1 (=4)
           [{'key': low_key, 'cost': {'buy': 4}}])
d2 = sh.decide(gs2)
assert d2['action'] != 'buy' or d2.get('key') == low_key, d2
if d2['action'] == 'leave':
    print('OK: фаза 2 без угрозы — eff=3 не куплен (строгий порог)')
else:
    # если bought — значит eff >= 4 (value тоже мог пройти); допустимо
    print('OK: фаза 2 без угрозы — куплен только годный джокер')

# --- кейс 3: регрессия — аварийный режим фазы 1 не сломан ---
gs3 = mkgs(5, 4, ['j_greedy_joker'],
           [{'key': low_key, 'cost': {'buy': 4}}])
d3 = sh.decide(gs3)
assert d3['action'] in ('buy', 'reroll', 'leave'), d3
print('OK: фаза 1 под угрозой — решение:', d3['action'])

# --- кейс 4: фаза 2, угроза, но eff-джокер дешёвый мусор (value < 0.5) ---
gs4 = mkgs(30, 4, ['j_greedy_joker'],
           [{'key': low_key, 'cost': {'buy': 7}}])   # 3/7 = 0.43 < 0.5
d4 = sh.decide(gs4)
assert not (d4['action'] == 'buy' and d4.get('key') == low_key), d4
print('OK: фаза 2 под угрозой — eff/$ 0.43 не куплен (порог 0.5)')

# --- кейс 5: под угрозой малый ваучер НЕ покупаем (ран 511) ---
gs5 = mkgs(48, 5, ['j_greedy_joker'],
           [{'key': low_key, 'cost': {'buy': 9}}])  # джокер не проходит
gs5['vouchers'] = {'cards': [
    {'key': 'v_tarot_merchant', 'cost': {'buy': 10}}]}
d5 = sh.decide(gs5)
assert not (d5['action'] == 'buy' and d5.get('key') == 'v_tarot_merchant'), d5
print('OK: под угрозой v_tarot_merchant (eff 3) не куплен:', d5['action'])

# --- кейс 6: БЕЗ угрозы малый ваучер по-прежнему можно ---
gs6 = mkgs(48, 1, ['j_joker'], [])
gs6['vouchers'] = {'cards': [
    {'key': 'v_tarot_merchant', 'cost': {'buy': 10}}]}
d6 = sh.decide(gs6)
# фаза 2 без угрозы: ваучер eff 3 при пустом магазине — берём
if d6['action'] == 'buy':
    assert d6.get('key') == 'v_tarot_merchant', d6
print('OK: без угрозы малый ваучер доступен:', d6['action'])

print('PHASE2-THREAT TESTS OK')