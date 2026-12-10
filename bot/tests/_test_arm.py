# -*- coding: utf-8 -*-
r"""v15.4y: The Arm — «Decrease level of played poker hand».
Каждый ПОВТОР одного и того же типа руки в раунде скорится на уровень ниже
(не ниже 1). Проверяем через State.apply: первая игра пары — lv2, вторая — lv1.

Запуск: py bot\tests\_test_arm.py
"""
import sys
import os as _os
sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import balatro_bot as bb

ok = True

def check(name, cond):
    global ok
    print(('OK' if cond else 'FAIL'), name)
    ok = ok and bool(cond)

def c(rank, suit):
    return bb.Card(rank, suit)

S, H, D, C = bb.SUITS[0], bb.SUITS[1], bb.SUITS[2], bb.SUITS[3]

def mk_state(arm, levels):
    st = bb.State.__new__(bb.State)
    st.deck = [c(r, s) for s in '♠♥♦♣' for r in range(2, 15)]
    st.hand = [c(7, D), c(7, H), c(13, S), c(12, S), c(4, C)]
    st.target, st.hands_left, st.discards_left = 0, 9, 3
    st.discards_total = 3
    st.jokers = []
    st.levels = dict(levels)
    st.score = 0
    st.boss_suits = frozenset()
    st.boss_cards = frozenset()
    st.no_repeat = False
    st.played_types = frozenset()
    st.mouth_type = None
    st.arm_active = arm
    st.round_counts = {}
    return st

# базовая оценка пары lv2 (без арма)
g_ref, nm0, _, _ = bb.score_play(mk_state(False, {'Pair': 2}).hand, [0, 1], [],
                                 levels={'Pair': 2})

# арм вкл: две пары в руке — вторая игра пары скорится на lv1 вместо lv2
st = mk_state(True, {'Pair': 2})
hand0 = [c(7, D), c(7, H), c(9, S), c(9, C), c(13, S)]
st.hand = list(hand0)
s1 = st.apply(('play', [0, 1]))[0]           # Pair lv2 (7,7)
check('первая игра скорилась полным lv2', s1.score == g_ref)
check('round_counts зафиксирован', s1.round_counts.get('Pair') == 1)
g_p1, _, _, _ = bb.score_play(s1.hand, [0, 1], [], levels={'Pair': 1})
g_p2, _, _, _ = bb.score_play(s1.hand, [0, 1], [], levels={'Pair': 2})
s2 = s1.apply(('play', [0, 1]))[0]           # (9,9): lv2 -> lv1 из-за арма
check('повтор типа снижает уровень (lv2 -> lv1)',
      abs((s2.score - s1.score) - g_p1) < 1e-9 and (s2.score - s1.score) < g_p2)
check('round_counts вырос до 2', s2.round_counts.get('Pair') == 2)

# арм вкл: пол — уровень не падает ниже 1 (третий повтор = второй)
st = mk_state(True, {'Pair': 1})
st.hand = [c(7, D), c(7, H), c(9, S), c(9, C), c(13, S)]
t1 = st.apply(('play', [0, 1]))[0]
t2 = t1.apply(('play', [0, 1]))[0]
t3 = t2.apply(('play', [0, 1]))[0]
g_p1b, _, _, _ = bb.score_play(t2.hand, [0, 1], [], levels={'Pair': 1})
check('третий повтор не падает ниже lv1',
      abs((t3.score - t2.score) - g_p1b) < 1e-9)

# арм вкл: РАЗНЫЕ типы не деградируют
st = mk_state(True, {'Pair': 2, 'Two Pair': 2})
a1 = st.apply(('play', [0, 1]))[0]           # Pair lv2 (7,7)
g_tp2, _, _, _ = bb.score_play(a1.hand, [2, 3], [], levels={'Two Pair': 2})
check('другой тип скорился полным lv2',
      abs((a1.apply(('play', [2, 3]))[0].score - a1.score) - g_tp2) < 1e-9)

# арм выкл: повтор полный уровень (базовое поведение не тронуто)
st = mk_state(False, {'Pair': 2})
b1 = st.apply(('play', [0, 1]))[0]
check('арм выкл: первая игра — базовая', b1.score == g_ref)

print('\n' + ('ARM TESTS OK' if ok else 'ARM TESTS FAILED'))
sys.exit(0 if ok else 1)