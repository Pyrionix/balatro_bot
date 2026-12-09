# -*- coding: utf-8 -*-
"""Проверка v9: уровни рук, xmult, мастоджокеры, сброс с аффинити."""
import random
import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
from balatro_bot import (Card, HANDS, hand_base, score_play, affinity_suits,
                         _discard_sort_key, make_deck)

random.seed(7)

# 1) уровни: Jupiter Lv5 флеш долженobgonять фулл-хаус Lv1
def C(r, s): return Card(r, s)
fh = [C(10,'S'),C(10,'H'),C(10,'D'),C(4,'S'),C(4,'H')]
fl = [C(13,'D'),C(12,'D'),C(9,'D'),C(6,'D'),C(3,'D')]
p0 = score_play(fl, range(5), (), {'Flush': 5})[0]
p1 = score_play(fh, range(5), (), {'Full House': 1})[0]
print(f'Flush Lv5 = {p0} vs FullHouse Lv1 = {p1} ->',
      'OK' if p0 > p1 else 'ПРОВАЛ')

# 2) xmult: The Duo удваивает пару с Joker
base = score_play([C(10,'S'),C(10,'H'),C(3,'S'),C(4,'D'),C(6,'C')], range(5),
                  ('Joker',))[0]
duo  = score_play([C(10,'S'),C(10,'H'),C(3,'S'),C(4,'D'),C(6,'C')], range(5),
                  ('Joker','The Duo'))[0]
print(f'Joker={base} Joker+Duo={duo} ->', 'OK' if duo == base * 2 else 'ПРОВАЛ')

# 3) Greedy Joker: сброс отдаёт не-♦ картами первыми
deck = make_deck()
hand = deck[:8]
jokers = ('Greedy Joker',)
aff = affinity_suits(jokers)
# синтетический «state»: мусорная рука из 6 не-♦ + 2 ♦ (масти как в игре!)
class S: pass
s = S()
s.hand = [C(2,'♠'),C(3,'♣'),C(5,'♥'),C(4,'♠'),C(7,'♣'),C(9,'♠'),
          C(6,'♦'),C(8,'♦')]
junk = [0,1,2,3,4,5]
junk.sort(key=_discard_sort_key(s, aff))
first5 = junk[:5]
disc = [s.hand[i].suit for i in first5]
print('сбрасываем масти:', disc, '->',
      'OK' if '♦' not in disc else 'ПРОВАЛ')

# 4) Blue Joker / Banner в контексте
deck2 = make_deck()[10:]
pb = score_play([C(10,'♠'),C(10,'♥'),C(3,'♠'),C(4,'♦'),C(6,'♣')], range(5),
                ('Blue Joker',), None, deck2, 2)
print(f'Blue Joker: mult={pb[3]} (2 + len(deck)={2+len(deck2)}) ->',
      'OK' if pb[3] == 2 + len(deck2) else 'ПРОВАЛ')
bn = score_play([C(10,'♠'),C(10,'♥'),C(3,'♠'),C(4,'♦'),C(6,'♣')], range(5),
                ('Banner',), None, None, 2)
# пара: база 10ч + 20ч (две 10-ки) + 30*2 за сбросы
print(f'Banner: chips={bn[2]} (10+20+60) ->',
      'OK' if bn[2] == 90 else 'ПРОВАЛ')

# 5) Wrathful/Gluttonous
w = score_play([C(14,'♠'),C(13,'♠'),C(11,'♠'),C(9,'♠'),C(7,'♠')], range(5),
               ('Wrathful Joker',))
print(f'Flush ♠ + Wrathful: mult={w[3]} (4 + 3*5=19) ->',
      'OK' if w[3] == 19 else 'ПРОВАЛ')

# 6) «СОДЕРЖИТ»: Wily/Sly в фулл-хаусе и каре; Mad НЕ в каре
def pts(hand, jokers):
    return score_play(hand, range(len(hand)), jokers)
# фулл-хаус: 10,10,10 + 4,4 — Wily даёт +100ч, Sly +50ч, mult не меняется
fh = [C(10,'S'),C(10,'H'),C(10,'D'),C(4,'S'),C(4,'H')]
b = pts(fh, ()); w = pts(fh, ('Wily Joker',)); s = pts(fh, ('Sly Joker',))
print(f'FH: Wily +{w[2]-b[2]}ч, Sly +{s[2]-b[2]}ч, mult {w[3]==b[3]==s[3]} ->',
      'OK' if w[2] == b[2] + 100 and s[2] == b[2] + 50 and w[3] == b[3] else 'ПРОВАЛ')
# каре: 7,7,7,7 + 3 — Wily работает, Mad/Clever (две пары) — НЕТ
qa = [C(7,'S'),C(7,'H'),C(7,'D'),C(7,'C'),C(3,'S')]
b = pts(qa, ()); w = pts(qa, ('Wily Joker',)); m = pts(qa, ('Mad Joker',))
cl = pts(qa, ('Clever Joker',))
print(f'каре: Wily +{w[2]-b[2]}ч, Mad +{m[2]-b[2]}ч/+{m[3]-b[3]}м, '
      f'Clever +{cl[2]-b[2]}ч ->',
      'OK' if w[2] == b[2] + 100 and m == b and cl == b else 'ПРОВАЛ')
# стрит-флеш: Droll +10м, Devious +100ч (стрит-флеш содержит стрит и флеш)
sf = [C(9,'♦'),C(8,'♦'),C(7,'♦'),C(6,'♦'),C(5,'♦')]
b = pts(sf, ()); d = pts(sf, ('Droll Joker',)); v = pts(sf, ('Devious Joker',))
print(f'стрит-флеш: Droll +{d[3]-b[3]}м, Devious +{v[2]-b[2]}ч ->',
      'OK' if d[3] == b[3] + 10 and v[2] == b[2] + 100 else 'ПРОВАЛ')
# mult теперь участвует: флеш должен бить пару с Jolly по очкам
fl2 = [C(13,'♦'),C(12,'♦'),C(9,'♦'),C(6,'♦'),C(3,'♦')]
pr2 = [C(10,'S'),C(10,'H'),C(3,'S'),C(4,'D'),C(6,'C')]
fl_p = pts(fl2, ('Joker',))[0]; pr_p = pts(pr2, ('Joker',))[0]
print(f'Flush+Joker={fl_p} vs Pair+Jolly...={pr_p} ->',
      'OK' if fl_p > pr_p else 'ПРОВАЛ')
# пара в НЕсыгранных картах не считается: The Duo не срабатывает
p = [C(3,'S'),C(5,'H'),C(7,'D'),C(9,'C'),C(11,'S')]
duo_p = pts(p, ('The Duo',))[0]
plain_p = pts(p, ())
print(f'The Duo вне сыгранных карт: base={plain_p[0]} duo={duo_p} ->',
      'OK' if duo_p == plain_p[0] else 'ПРОВАЛ')

import shop
ok = (shop.hand_contains('Full House', 'Three of a Kind')
      and shop.hand_contains('Full House', 'Two Pair')
      and shop.hand_contains('Four of a Kind', 'Pair')
      and not shop.hand_contains('Four of a Kind', 'Two Pair')
      and shop.hand_contains('Straight Flush', 'Flush')
      and not shop.hand_contains('Flush', 'Straight'))
print('shop.hand_contains ->', 'OK' if ok else 'ПРОВАЛ')
print('всё проверено')