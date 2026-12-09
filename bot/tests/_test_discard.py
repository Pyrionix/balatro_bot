# -*- coding: utf-8 -*-
"""Тесты выбора ОДНОГО плана рыбалки при конфликте щитов (баг юзера 08.12):
4 одной масти + дубли рангов закрывали почти всю руку — в сброс попадала
0-1 карта, рыбалка была бесполезной. Теперь: EV = P(собрать за тянущие карты)
× базовые очки, рыбачим план с лучшим EV."""
import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import balatro_bot as B

class S:
    def __init__(self, hand, deck=None, jokers=()):
        self.hand, self.deck, self.jokers = hand, deck, list(jokers)

c = B.Card  # Card(rank, suit)
SP, HE, DI, CL = B.SUITS  # пики, черви, бубны, трефы

# --- 1. Базовый конфликт (колода неизвестна): 4 пик + пара девяток + 1 мусор.
# Свободна 1 карта -> конфликт. EV: флеш P(≥1 пика за 3 тянущих)≈0.50×140≈70
# против фулл-хауса P(≥1 девятки за 5 тянущих)≈0.39×160≈62 -> рыбачим флеш,
# сбрасываем ОБЕ девятки и мусор (раньше сбросилась бы только 3♣).
hand = [c(14, SP), c(13, SP), c(12, SP), c(11, SP),   # 4 пик
        c(9, HE), c(9, DI),                            # пара девяток
        c(3, CL)]                                      # 1 мусор
s = S(hand)
junk = B._junk_for_discard(s, keep=set())
print('case1:', sorted(str(hand[i]) for i in junk))
assert 0 not in junk and 1 not in junk and 2 not in junk and 3 not in junk, \
    'пиковый план победил — 4 пик не сбрасываем'
assert set(junk) == {4, 5, 6}, 'сбрасываем пару 9 и мусор — 3 карты, не 1'

# --- 2. Флеш-масть «мертва» (колода известна, пик почти не осталось):
# EV флеша рушится, план фулл-хауса выигрывает -> держим пару, сбрасываем пики.
deck = [c(r, su) for su in B.SUITS[1:] for r in range(2, 15)]  # без пик вообще
deck += [c(7, SP)]                                              # 1 пик
hand2 = [c(14, SP), c(13, SP), c(12, SP), c(11, SP),
         c(9, HE), c(9, DI), c(3, CL)]                  # свободна 1 карта
s2 = S(hand2, deck=deck)
a2 = B._greedy_discard(s2, ('play', [0, 1, 2, 3]))     # High Card -> сброс
print('case2:', a2[0], sorted(str(hand2[i]) for i in a2[1]))
assert a2[0] == 'discard'
assert 4 not in a2[1] and 5 not in a2[1], 'план ФХ победил — пару 9 держим'
assert any(hand2[i].suit == SP for i in a2[1]), 'пики уходят в сброс'
assert len(a2[1]) >= 3, 'сбрасываем хотя бы 3 карты, а не 1'

# --- 3. Нет конфликта: 4 пик + пара + 2 свободных мусора -> старый режим,
# сбрасываем только свободный мусор, оба щита целы.
hand3 = [c(13, SP), c(12, SP), c(9, SP), c(5, SP),
         c(2, HE), c(2, HE), c(7, DI), c(11, CL)]
s3 = S(hand3)
junk3 = B._junk_for_discard(s3, keep={4, 5})
print('case3:', sorted(str(hand3[i]) for i in junk3))
assert set(junk3) == {6, 7}, 'свободных 2 >= 2 -> конфликт не включается'

# --- 4. Одиночная пара: EV флеша vs EV тройки (база 30×3) — при живой
# колоде флеш обычно выигрывает; проверяем, что план вообще выбирается.
hand4 = [c(14, SP), c(13, SP), c(12, SP), c(11, SP), c(9, HE), c(9, DI)]
plan = B._best_fish_plan(S(hand4), {SP}, {9})
assert plan is not None and set(plan[1]) == {0, 1, 2, 3}, \
    'лучший план = флеш (4 пик), пара — разменная монета'

# --- 5. Смоук MCTS: конфликтная рука через полный State + choose_action —
# MCTS должен предложить сброс БОЛЬШЕ 1 карты (раньше — 0-1, баг).
import random
deck0 = B.make_deck(52, seed=7)
st = B.State(deck0, target=300)
hand5 = [c(14, SP), c(13, SP), c(12, SP), c(11, SP),
         c(9, HE), c(9, DI), c(3, CL), c(7, DI)]
used = {(x.rank, x.suit) for x in hand5}
st.hand = hand5
st.deck = [c(r, su) for su in B.SUITS for r in range(2, 15)
           if (r, su) not in used]
out = B.choose_action(st, value=True)
act = out[0] if isinstance(out, tuple) else out
print('case5:', act)
if act[0] == 'discard':
    assert len(act[1]) >= 2, 'MCTS-сброс не должен быть 0-1 картой при конфликте'
else:
    raise AssertionError('ожидали сброс на мусорной руке с живыми дискордами')

print('DISCARD-PLAN TESTS OK (base)')

# --- 6. Дебафф масти босса (правило 09.12): 4 пик + пара девяток, босс
# дебафит пики. Пиковый флеш-план теперь БЕСПолезен (не scoring-ится) —
# пики вне.keep уходят в сброс первыми, даже под щитом рыбалки.
class S6(S):
    pass
hand6 = [c(14, SP), c(13, SP), c(12, SP), c(11, SP),
         c(9, HE), c(9, DI), c(3, CL)]
s6 = S6(hand6)
s6.boss_suits = frozenset({SP})
junk6 = B._junk_for_discard(s6, keep={4, 5})
print('case6:', sorted(str(hand6[i]) for i in junk6))
assert set(junk6) == {0, 1, 2, 3}, '4 дебафнутых пикa — первоочередной сброс'

# --- 7. Дебафнутая масть В КОМБИНАЦИИ: карты в keep не трогаем. 9♥ в keep,
# 9♦ под щитом пары (ранг не дебафнут) — сбрасываем только свободный 3♣.
junk7 = B._junk_for_discard(s6, keep={0, 1, 2, 3, 4})
print('case7:', sorted(str(hand6[i]) for i in junk7))
assert set(junk7) == {6}, 'дебаф в keep — обычный режим, пара 9♦ под щитом'

# --- 8. Флеш-план дебафнутой масти не спасает: 4 пик в keep (комбинация) —
# карты в keep не трогаем, остальной мусор сбрасывается обычным режимом.
junk8 = B._junk_for_discard(s6, keep={0, 1, 2, 3})
print('case8:', sorted(str(hand6[i]) for i in junk8))
assert set(junk8) == {6}, \
    'пики в keep; пара 9 под щитом (не дебафнута) — сбрасываем только 3♣'

# --- 9. Смоук: MCTS c дебаффом пик на конфликтной руке — сброс есть и >= 2.
st9 = B.State(deck0, target=300)
st9.hand = hand6 + [c(7, DI)]
st9.boss_suits = frozenset({SP})
used9 = {(x.rank, x.suit) for x in st9.hand}
st9.deck = [c(r, su) for su in B.SUITS for r in range(2, 15)
            if (r, su) not in used9]
out9 = B.choose_action(st9, value=True)
act9 = out9[0] if isinstance(out9, tuple) else out9
print('case9:', act9)
assert act9[0] == 'discard' and len(act9[1]) >= 2, \
    'MCTS с дебаффом пик сбрасывает >= 2 карт'

print('BOSS-DEBUFF TESTS OK')