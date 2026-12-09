# -*- coding: utf-8 -*-
r"""v15.0: план модификаторов руки (plan_hand_modifiers) — юнит-тесты.

Механики подтверждены живыми зондами 09.12 (_exp_probe1-4.py):
  * Lovers/Star/Death/Hanged Man/Strength/etc. — targets (индексы руки),
    только SELECTING_HAND;
  * Immolate: $20, сжигает 5 карт руки БЕЗ пополнения (7->2);
  * Familiar/Grim/Incantation: рука растёт (+улучшенные карты);
  * Sigil/Ouija: вся рука -> 1 масть/ранг.

Запуск: py bot\tests\_test_modcards.py
"""
import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import bot_live as bl


def mk(keys, cons=(), money=10):
    return {'money': money,
            'consumables': {'limit': 2,
                            'cards': [{'key': k} for k in cons]},
            'hand': {'limit': 8, 'cards': [{'key': k} for k in keys]}}


ok = True

def check(name, cond):
    global ok
    print(('✔' if cond else '✘'), name)
    ok = ok and cond


# 1) пустая рука — пустой план
check('пустая рука: пустой план', bl.plan_hand_modifiers(mk([])) == [])

# 2) familiar всегда в плане (чистая выгода: рука растёт)
plan = bl.plan_hand_modifiers(mk(['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J'],
                                 cons=['c_familiar']))
check('familiar в плане всегда', any(k == 'c_familiar' for k, _, _ in plan))

# 3) sigil при слабой руке без пары (макс масть < 4, нет пары)
plan = bl.plan_hand_modifiers(mk(['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J'],
                                 cons=['c_sigil']))
check('sigil при руке без пары', any(k == 'c_sigil' for k, _, _ in plan))

# 4) sigil НЕ берётся при готовой паре (не ломаем комбинации)
plan = bl.plan_hand_modifiers(mk(['H_2', 'D_2', 'C_5', 'S_7', 'H_9', 'D_J'],
                                 cons=['c_sigil']))
check('sigil не ломает пару', not any(k == 'c_sigil' for k, _, _ in plan))

# 5) sigil при 5+ одной масти (усиливаем готовый флеш-дро)
plan = bl.plan_hand_modifiers(mk(['H_2', 'H_3', 'H_5', 'H_7', 'H_9', 'D_J'],
                                 cons=['c_sigil']))
check('sigil при 5 одной масти', any(k == 'c_sigil' for k, _, _ in plan))

# 6) ouija только при 4+ одинаковых рангов
plan = bl.plan_hand_modifiers(mk(['H_5', 'D_5', 'C_5', 'S_5', 'H_9', 'D_J'],
                                 cons=['c_ouija']))
check('ouija при 4 одинаковых', any(k == 'c_ouija' for k, _, _ in plan))
plan = bl.plan_hand_modifiers(mk(['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J'],
                                 cons=['c_ouija']))
check('ouija не при 3 одинаковых', not any(k == 'c_ouija' for k, _, _ in plan))

# 7) immolate при руке без пары и деньгах < 12; hanged_man — альтернатива
plan = bl.plan_hand_modifiers(mk(['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J'],
                                 cons=['c_immolate', 'c_hanged_man'], money=5))
keys_plan = [k for k, _, _ in plan]
check('immolate при нет-пары и деньгах<12', 'c_immolate' in keys_plan)
check('immolate и hanged_man не вместе',
      not ('c_immolate' in keys_plan and 'c_hanged_man' in keys_plan))
plan = bl.plan_hand_modifiers(mk(['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J'],
                                 cons=['c_immolate', 'c_hanged_man'], money=30))
hm = [p for p in plan if p[0] == 'c_hanged_man']
check('hanged_man при деньгах>=12: цели = 2 младших',
      len(hm) == 1 and sorted(hm[0][1]) == [0, 1]
      and hm[0][1] is not None)
plan = bl.plan_hand_modifiers(mk(['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J'],
                                 cons=['c_immolate'], money=30))
check('hanged_man отсутствует — immolate не берётся при деньгах>=12',
      not any(k == 'c_immolate' for k, _, _ in plan))

# 8) при наличии пары ни истончение, ни sigil
plan = bl.plan_hand_modifiers(mk(['H_2', 'D_2', 'C_5', 'S_7', 'H_9', 'D_J'],
                                 cons=['c_immolate', 'c_hanged_man', 'c_sigil'],
                                 money=2))
keys_plan = [k for k, _, _ in plan]
check('пара в руке: без истончения/sigil',
      not any(k in keys_plan for k in ('c_immolate', 'c_hanged_man', 'c_sigil')))

# 9) star: 3+ бубны — цели 3 НЕ-бубны
keys = ['D_2', 'D_5', 'D_9', 'H_3', 'C_4', 'S_7']
plan = bl.plan_hand_modifiers(mk(keys, cons=['c_star']))
st = [p for p in plan if p[0] == 'c_star']
check('star: 3 цели не-бубны',
      len(st) == 1 and all(keys[i].split('_')[0] != 'D' for i in st[0][1])
      and len(st[0][1]) == 3)

# 10) star НЕ берётся при 2 картах масти (недобор)
plan = bl.plan_hand_modifiers(mk(['D_2', 'D_5', 'H_3', 'C_4', 'S_7', 'H_9'],
                                 cons=['c_star']))
check('star не при 2 масти', not any(k == 'c_star' for k, _, _ in plan))

# 11) lovers: wild на сильнейшую карту доминантной масти
keys = ['H_2', 'D_5', 'D_9', 'H_3', 'C_4', 'S_7']   # H=2,D=2,C=1,S=1; при
# равенстве Counter.most_common отдаёт ране добавленную масть -> доминанта H
plan = bl.plan_hand_modifiers(mk(keys, cons=['c_lovers'], money=30))
lv = [p for p in plan if p[0] == 'c_lovers']
check('lovers: wild на старшей карте доминантной масти',
      len(lv) == 1 and keys[lv[0][1][0]] == 'H_3')

# 12) sigil в плане — масть-таро и lovers пропускаются (конфликт)
keys = ['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J']
plan = bl.plan_hand_modifiers(mk(keys,
                                 cons=['c_sigil', 'c_star', 'c_lovers'], money=30))
keys_plan = [k for k, _, _ in plan]
check('sigil вытесняет star/lovers',
      'c_sigil' in keys_plan and 'c_star' not in keys_plan
      and 'c_lovers' not in keys_plan)

# 13) если карты нет в слоте консьюмбла — в план не попадает
plan = bl.plan_hand_modifiers(mk(['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J'],
                                 cons=['c_emperor']))
check('чужих карт в план нет', plan == [])

print('ИТОГ:', 'ЗЕЛЁНО' if ok else 'ПРОВАЛ')
sys.exit(0 if ok else 1)