# -*- coding: utf-8 -*-
r"""v15.1: паки и перестановка руки — юнит-тесты.

Баги юзера 10.12:
  1) «открыл таро пак и не использовал ни одной карты» — arcana-пак
     выбирал только hermit/temperance/hp/joker; целевые таро (Lovers,
     масти, Hanged Man) теперь берутся в слот и срабатывают в начале
     блайнда (plan_hand_modifiers);
  2) «не открываешь спектрал паки» — Spectral-пак добавлен в фазе 2;
  3) rearrange: лучшая карта — в начало разыгрываемой руки при
     Hanging Chad (ретриггер 1-й) / Photograph (x2 первой фигурке).

Запуск: py bot\tests\_test_packs.py
"""
import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import shop as sh
import bot_live as bl

ok = True

def check(name, cond):
    global ok
    print(('✔' if cond else '✘'), name)
    ok = ok and cond


def gs_open(keys, money=30, cons=(), jokers=(), ante=3, packs=()):
    return {'money': money, 'ante_num': ante,
            'consumables': {'limit': 2, 'cards': [{'key': k} for k in cons]},
            'jokers': {'limit': 5, 'cards': [{'key': k} for k in jokers]},
            'hands': {},
            'pack': {'cards': [{'key': k} for k in keys]},
            'packs': {'cards': list(packs)}}


# ---- 1) arcana-пак: целевые таро ----
g = gs_open(['c_lovers', 'c_magician'])
idx, why = sh.pick_from_pack(g)
check('arcana: Lovers взят в слот', idx == 0 and 'Lovers' in why)

g = gs_open(['c_lovers', 'c_star'], cons=('c_fool', 'c_justice'))
idx, why = sh.pick_from_pack(g)
check('arcana: слоты полны — Lovers всё равно берём (выбор немедленный)',
      idx == 0)

g = gs_open(['c_lovers', 'c_star'], cons=('c_fool',))
idx, why = sh.pick_from_pack(g)
check('arcana: один свободный слот — берём Lovers (приоритет)', idx == 0)

g = gs_open(['c_star', 'c_world'])
idx, why = sh.pick_from_pack(g)
check('arcana: Star в приоритете над World', idx == 0)

g = gs_open(['c_world'])
idx, why = sh.pick_from_pack(g, exclude={0})
check('arcana: exclude пропускает карту', idx is None)

# hermit по-прежнему в приоритете над целевыми таро
g = gs_open(['c_lovers', 'c_hermit'], money=10)
idx, why = sh.pick_from_pack(g)
check('arcana: Hermit приоритетнее Lovers', idx == 1 and 'Hermit' in why)

# ---- 2) spectral-пак ----
g = gs_open(['c_deja_vu', 'c_familiar'])
idx, why = sh.pick_from_pack(g)
check('spectral: Familiar взят', idx == 1 and 'Familiar' in why)

g = gs_open(['c_black_hole', 'c_familiar'], cons=('c_fool', 'c_justice'))
idx, why = sh.pick_from_pack(g)
check('spectral: Black Hole берётся (выбор немедленный)', idx == 0)

g = gs_open(['c_soul'], jokers=('j_a', 'j_b', 'j_c', 'j_d', 'j_e'))
idx, why = sh.pick_from_pack(g)
check('spectral: Soul без слота джокера — пропускаем', idx is None)

g = gs_open(['c_soul', 'c_hex'], jokers=('j_a',))
idx, why = sh.pick_from_pack(g)
check('spectral: Soul приоритетнее Hex (Hex не берём)', idx == 0)

g = gs_open(['c_ankh', 'c_wraith'])
idx, why = sh.pick_from_pack(g)
check('spectral: Ankh/Wraith — не берём', idx is None)

# ---- 3) покупка spectral-пака ----
def pcard(key, price):
    return {'key': key, 'cost': {'buy': price}}

g = gs_open([], money=40, packs=[pcard('p_spectral_normal_1', 8)])
d = sh.pack_buy_plan(g)
check('pack_buy: spectral в фазе 2 — Покупаем ($40-8>=25)',
      d is not None and d['key'].startswith('p_spectral'))

g = gs_open([], money=10, packs=[pcard('p_spectral_normal_1', 8)])
d = sh.pack_buy_plan(g)
check('pack_buy: spectral в фазе 1 — не Покупаем', d is None)

g = gs_open([], money=40,
            cons=('c_fool', 'c_justice'),
            packs=[pcard('p_spectral_normal_1', 8)])
d = sh.pack_buy_plan(g)
check('pack_buy: слоты полны — spectral Покупаем (v15.2)', d is not None)

g = gs_open([], money=40, jokers=('j_a', 'j_b', 'j_c', 'j_d', 'j_e'),
            packs=[pcard('p_spectral_normal_1', 8)])
d = sh.pack_buy_plan(g)
check('pack_buy: слот джокера свободен — spectral Покупаем',
      d is not None)

# ---- 4) перестановка руки (reorder_for_first_card) ----
def hgs(jokers, hand):
    return {'jokers': {'limit': 5, 'cards': [{'key': k} for k in jokers]},
            'hand': {'limit': 8, 'cards': [{'key': k, 'id': i,
                                            'value': {'rank': k.split('_')[1],
                                                      'suit': k[0]}}
                                           for i, k in enumerate(hand)]}}

# без чад/фотограф — None (лишний API-вызов не делаем)
g = hgs(['j_joker'], ['S_2', 'H_K', 'D_5'])
check('reorder: без Chad/Photograph — None',
      bl.reorder_for_first_card(g, [0, 1, 2]) is None)

# hanging chad: лучшая карта (K=10) в начало
g = hgs(['j_hanging_chad'], ['S_2', 'H_K', 'D_5'])
ro = bl.reorder_for_first_card(g, [0, 1, 2])
check('reorder: Chad — K в начало',
      ro is not None and ro[0][0] == 1 and ro[1] == [1, 0, 2]
      and 'H_K' in ro[2])

# photograph: фигурка в приоритете над не-фигуркой (A — НЕ фигурка в Balatro!)
g = hgs(['j_photograph'], ['S_2', 'H_A', 'D_Q'])
# A=11 чипсами выше Q=10, но фигурок только одна — D_Q (idx 2) -> она в начало
ro = bl.reorder_for_first_card(g, [0, 1, 2])
check('reorder: Photograph — единственная фигурка (Q) в начало',
      ro is not None and ro[0][0] == 2 and ro[1] == [1, 2, 0])

# photograph: если фигурок нет — обычная старшая карта
g = hgs(['j_photograph'], ['S_2', 'H_K', 'D_5'])
ro = bl.reorder_for_first_card(g, [0, 1, 2])
check('reorder: Photograph без фигурок — старшая по чипсам',
      ro is not None and ro[0][0] == 1)

# лучшая уже в начале — None (не дёргаем API зря)
g = hgs(['j_hanging_chad'], ['H_K', 'S_2', 'D_5'])
check('reorder: лучшая уже первая — None',
      bl.reorder_for_first_card(g, [0, 1, 2]) is None)

# perm — корректная перестановка: новая рука = [K, 2, 5], new_idxs пересчитан
g = hgs(['j_hanging_chad'], ['S_2', 'H_K', 'D_5'])
perm, new_idxs, _ = bl.reorder_for_first_card(g, [0, 1, 2])
hand = g['hand']['cards']
new_hand = [hand[p]['key'] for p in perm]
check('reorder: perm даёт [K, 2, 5], new_idxs=[1,0,2]',
      new_hand == ['H_K', 'S_2', 'D_5'] and new_idxs == [1, 0, 2]
      and sorted(perm) == [0, 1, 2])

# glass/mult enhancement поднимает приоритет
g = hgs(['j_hanging_chad'], ['S_2', 'H_5', 'D_9'])
g['hand']['cards'][2]['modifier'] = {'enhancement': 'glass'}
ro = bl.reorder_for_first_card(g, [0, 1, 2])
check('reorder: glass 9 приоритетнее King? нет — King 10 < glass 9x2=18',
      ro is not None and ro[0][0] == 2)

# ---- 5) цели таро из пака (v15.2, pack.lua требует targets сразу) ----
def hgs2(keys):
    return {'hand': {'limit': 8, 'cards': [{'key': k, 'id': i}
                                           for i, k in enumerate(keys)]}}

g = hgs2(['S_2', 'H_K', 'D_5', 'C_9'])
check('targets: lovers — сильнейшая карта', bl.pack_targets_for(g, 'c_lovers') == [1])
check('targets: hanged_man — 2 младшие',
      bl.pack_targets_for(g, 'c_hanged_man') == sorted([0, 2]))  # 2,5
check('targets: sun (черви) — 3 не-червовых',
      bl.pack_targets_for(g, 'c_sun') == [0, 2, 3])
g = hgs2(['H_2', 'H_5', 'H_9', 'H_K', 'S_3'])
check('targets: moon (clubs) — первые 3 не-club',
      bl.pack_targets_for(g, 'c_moon') == [0, 1, 2])
check('targets: пустая рука — None',
      bl.pack_targets_for({'hand': {'cards': []}}, 'c_sun') is None)
check('targets: не таро — []', bl.pack_targets_for(g, 'c_familiar') == [])

print('ИТОГ:', 'ЗЕЛЁНО' if ok else 'ПРОВАЛ')
sys.exit(0 if ok else 1)