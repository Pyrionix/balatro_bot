import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import balatro_bot as B

# Простая тестовая «состояние»: 4 пики + пара двоек + 2 чужих
class S:
    def __init__(self, hand, jokers=()):
        self.hand, self.jokers = hand, list(jokers)

c = B.Card  # Card(rank, suit)
SUIT = B.SUITS[0]  # пики
H, D, C = B.SUITS[1], B.SUITS[2], B.SUITS[3]
hand = [c(13,SUIT), c(12,SUIT), c(9,SUIT), c(5,SUIT),  # 4 пики
        c(2,H), c(2,H),                                # пара двоек
        c(7,D), c(11,C)]
s = S(hand)
a = B._greedy_discard(s, ('play', [4, 5]))
print('case1:', a[0], sorted(str(hand[i]) for i in a[1]))
assert a[0] == 'discard', 'должен быть сброс'
assert set(a[1]) == {6, 7}, 'сбрасываем только 7D и JC'

# КОНФЛИКТ ЩИТОВ (новое правило юзера 08.12): 4 пики + две пары K/Q —
# оба щита закрывают всю руку, сбрасывать нечего. Рыбачим ОДИН план по EV:
# флеш (P≈0.61 × 140) бьёт фулл-хаус (P≈0.40 × 160) -> сбрасываем две пары,
# держим 4 пики. (Раньше здесь играли две пары — это и был баг.)
hand2 = [c(13,H), c(13,C), c(12,H), c(12,C),   # две пары (5-карточная игра)
         c(5,SUIT), c(3,SUIT), c(2,SUIT), c(14,SUIT)]
s2 = S(hand2)
a2 = B._greedy_discard(s2, ('play', [0, 1, 2, 3, 4]))
print('case2:', a2[0], sorted(str(hand2[i]) for i in a2[1]))
assert a2[0] == 'discard', 'конфликт щитов -> рыбачим флеш (EV выше)'
assert set(a2[1]) == {0, 1, 2, 3}, 'сбрасываем две пары K/Q, держим 4 пики'

# 3 карты масти — защиты нет, сбрасываем как обычно (до 5 мусорных)
hand3 = [c(13,SUIT), c(12,SUIT), c(9,SUIT), c(2,H), c(2,H),
         c(7,D), c(11,C), c(3,C)]
s3 = S(hand3)
a3 = B._greedy_discard(s3, ('play', [3, 4]))
print('case3:', a3[0], sorted(str(hand3[i]) for i in a3[1]))
assert a3[0] == 'discard' and len(a3[1]) == 5, '3 пики — обычная рыбалка'
assert 3 not in a3[1] and 4 not in a3[1], 'пару не трогаем'

# 5 пик в руке = флеш — сильная рука, ветка сброса вообще не вызывается;
# но проверим сам детектор:
assert B._flush4_suits(s) == {SUIT}
assert B._flush4_suits(S(hand3)) == set()
print('FLUSH-DISCARD TESTS OK')