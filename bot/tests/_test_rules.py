import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import shop as sh

base = {
    'money': 50, 'ante_num': 4, 'reroll_cost': 5,
    'jokers': {'cards': [], 'limit': 5},
    'hands': {},
    'shop': {'cards': []},
    'vouchers': {'cards': [
        {'key': 'v_directors_cut', 'cost': {'buy': 10}},
        {'key': 'v_seed_money', 'cost': {'buy': 10}},
    ]},
}
d = sh.decide(dict(base), 0, 0)
assert d['action'] == 'buy' and d.get('key') != 'v_directors_cut', d
assert d.get('key') == 'v_seed_money', d
print('Director\'s Cut запрещён, взят v_seed_money:', d['key'])

# с «пустым» (нечего покупать) магазином и $50: порог 30 -> реболл,
# порог 55 (Seed Money) -> уход. Товар в магазине обязателен: реболлить
# пустую витрину смысла нет, поэтому кладём неизвестный (не покупается).
shopfill = {'cards': [{'key': 'j_zzz_unknown', 'set': 'JOKER', 'cost': {'buy': 4}}]}
d2 = sh.decide({**base, 'vouchers': {'cards': []}, 'shop': shopfill}, 0, 0)
assert d2['action'] == 'reroll', d2
d3 = sh.decide({**base, 'vouchers': {'cards': []}, 'shop': shopfill}, 0, 0, aggro_keep=55)
assert d3['action'] == 'leave' and '$55' in d3['why'], d3
print('порог по умолчанию:', d2['action'], '| с aggro_keep=55:', d3['why'])

# после реболла (rerolls_done=1): $50-5=45 < 55 -> уход; с 30: 1<2 -> реболл
d4 = sh.decide({**base, 'vouchers': {'cards': []}, 'shop': shopfill}, 1, 0, aggro_keep=55)
assert d4['action'] == 'leave', d4
d5 = sh.decide({**base, 'vouchers': {'cards': []}, 'shop': shopfill}, 1, 0)
assert d5['action'] == 'reroll', d5
print('OK: все три правила магазина')

# --- аварийный реролл (пересчёт после серии 407-416) ---
# фаза 1 (деньги < 25), угроза (сила < нормы анты 3=14), витрина пуста.
emp = {'money': 13, 'ante_num': 3, 'reroll_cost': 5,
       'jokers': {'cards': [], 'limit': 5}, 'hands': {},
       'shop': shopfill, 'vouchers': {'cards': []}}
# отставание 14 >= 6, после рерола $8 >= 6 -> реболл
d6 = sh.decide(dict(emp), 0, 0)
assert d6['action'] == 'reroll' and 'авария' in d6['why'], d6
# денег мало: после рерола $5 < 6 -> копить, не рероллить
d7 = sh.decide({**emp, 'money': 10}, 0, 0)
assert d7['action'] == 'leave', d7
# малое отставание (сила 10-13 при норме 14): даже с деньгами не рероллим
mid = [k for k, v in sh.JOKER_DB.items()
       if v[1] in ('mult', 'xmult', 'chips', 'scaling')
       and sh.COMBAT_NEED[3] - 5 <= v[2] <= sh.COMBAT_NEED[3] - 1]
assert mid, 'не нашли джокера для теста малого отставания'
emp_mid = {**emp, 'money': 18,
           'jokers': {'cards': [{'key': mid[0]}], 'limit': 5}}
d8 = sh.decide(emp_mid, 0, 0)
assert d8['action'] == 'leave' and 'авария' not in d8['why'], d8
# большой кувалда + достаточно денег после рерола -> реболл (sanity)
assert sh.COMBAT_NEED[3] - sh.combat_power([mid[0]]) < sh.EMERG_REROLL_GAP
print('OK: аварийный реролл — отставание >= %d и остаток >= %d'
      % (sh.EMERG_REROLL_GAP, sh.EMERG_REROLL_FLOOR))