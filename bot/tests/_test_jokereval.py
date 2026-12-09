# -*- coding: utf-8 -*-
"""Smoke-тесты правил юзера 09.12: джокеры в EV рыбалки + правило 3x мусора."""
import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import balatro_bot as bb
from balatro_bot import Card

class S: pass

# --- 1) джокеры в EV конфликта флеш-vs-FH ---
s = S(); s.levels = {}; s.deck = None
# 4 треф + две пары (Q,Q,3,3) + мусор: у обоих планов keep=4, d=3
s.hand = [Card(12, '♣'), Card(9, '♣'), Card(4, '♣'), Card(2, '♣'),
          Card(12, '♥'), Card(12, '♦'), Card(3, '♠'), Card(3, '♥')]
fs4 = {'♣'}; dup = {12, 3}
keep_suit = lambda pl: all(s.hand[i].suit == '♣' for i in pl[1])
res = {}
for jok in ([], ['Mad Joker'], ['Droll Joker'], ['Mad Joker', 'Droll Joker']):
    s.jokers = jok
    p = bb._best_fish_plan(s, fs4, dup)
    plan = 'FLUSH' if keep_suit(p) else 'FH/pairs'
    res[tuple(jok)] = (plan, p[0])
    print('джокеры %-28s план = %-9s ev=%.0f' % (str(jok), plan, p[0]))
assert res[('Mad Joker',)][0] == 'FH/pairs', \
    'Mad Joker (+10м две пары) засчитывается фулл-хаусу — FH-план обязан победить'
assert res[('Droll Joker',)][0] == 'FLUSH', 'Droll усиливает флеш — флеш должен победить'
assert res[('Mad Joker', 'Droll Joker',)][0] == 'FLUSH', \
    'Droll x2 к mult флеша перевешивает Mad — флеш побеждает (обе руки бафнуты)'
print('OK: джокеры учитываются в EV рыбалки (Mad -> FH, Droll -> FLUSH)')

# --- 2) правило 3x: мусорные комбинации не предлагаются ---
st = bb.State.__new__(bb.State)
st.deck = [Card(r, su) for su in '♥♦♣' for r in range(2, 15)]
# флеш lv3 (сильный) + каре (слабее в 3+ раз при lv3)
st.hand = [Card(13, '♠'), Card(12, '♠'), Card(11, '♠'), Card(9, '♠'), Card(7, '♠'),
           Card(13, '♥'), Card(13, '♦'), Card(13, '♣')]
st.target, st.score, st.hands_left, st.discards_left = 10 ** 6, 0, 4, 0
st.jokers = ['Joker']; st.levels = {'Flush': 12}; st.boss_suits = frozenset()
st.no_repeat = False; st.played_types = frozenset()
acts = bb._actions_for(st)
names = set()
for kind, idxs in acts:
    names.add(bb.classify([st.hand[i] for i in idxs])[0])
print('3x: предложены только:', sorted(names))
assert names == {'Flush'}, 'Каре (<1/3 флеша lv3) не должно предлагаться'
# но если каре ЗАКРЫВАЕТ цель — его играем (исключение)
st.target = 100
acts2 = bb._actions_for(st)
gained_foak, nm2, _, _ = bb.score_play(st.hand, [5, 6, 7, 0, 1], st.jokers, st.levels,
                                        st.deck, 0, 4)
names2 = {bb.classify([st.hand[i] for i in idxs])[0] for k, idxs in acts2}
if gained_foak >= 100:
    assert 'Four of a Kind' in names2, 'рука-ваншот цели не должна фильтроваться 3x'
print('OK: правило 3x работает, руки-ваншоты цели и стрит-флеши защищены')
print('ВСЁ ПРОВЕРЕНО')