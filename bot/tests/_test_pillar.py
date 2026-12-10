# -*- coding: utf-8 -*-
r"""v15.4x: The Pillar — «Cards played previously this Ante are debuffed».
Дебафф ПО КАРТОЧНЫМ ключам (rank, suit): ранее сыгранные в этом анте карты
не计分 (чипсы/эффекты гасятся), но тип руки определяется по-прежнему.

Запуск: py bot\tests\_test_pillar.py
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

# пара семёрок: (7,♦)(7,♦) дебафнуты — чипсы гасятся, тип сохраняется
hand = [c(7, D), c(7, D), c(13, H), c(12, S), c(4, C)]
r0, n0, ch0, mu0 = bb.score_play(hand, [0, 1], [], levels={'Pair': 1})
debc = frozenset({(7, D)})
r1, n1, ch1, mu1 = bb.score_play(hand, [0, 1], [], levels={'Pair': 1}, debc=debc)
check('пара: тип сохранился', n0 == n1 == 'Pair')
check('пара: очки дебафнутой пары гасятся', r1 < r0 and ch1 < ch0)

# флеш из 5♠: одна карта (A♠) ранее сыграна — тип Flush, чипсы A гасятся
hand_f = [c(14, S), c(13, S), c(11, S), c(9, S), c(5, S)]
f0, nf0, ch0f, mu0f = bb.score_play(hand_f, [0, 1, 2, 3, 4], [], levels={'Flush': 2})
f1, nf1, ch1f, mu1f = bb.score_play(hand_f, [0, 1, 2, 3, 4], [], levels={'Flush': 2},
                                     debc=frozenset({(14, S)}))
check('флеш: тип сохранился', nf0 == nf1 == 'Flush')
check('флеш: дебафнутый A гасит чипсы', ch1f < ch0f and f1 < f0)

# debc=None / пустой — поведение базовое
f2, _, ch2f, _ = bb.score_play(hand_f, [0, 1, 2, 3, 4], [], levels={'Flush': 2})
check('debc=None базовое поведение', ch2f == ch0f and f2 == f0)

# deb (масть) + debc (карты) вместе
f3, _, ch3f, _ = bb.score_play(hand_f, [0, 1, 2, 3, 4], [], levels={'Flush': 2},
                               deb=frozenset({S}), debc=debc)
check('deb+debc: оба фильтра работают', ch3f < ch1f)

print('\n' + ('PILLAR TESTS OK' if ok else 'PILLAR TESTS FAILED'))
sys.exit(0 if ok else 1)