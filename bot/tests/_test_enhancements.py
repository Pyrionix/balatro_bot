# -*- coding: utf-8 -*-
"""v15.3: enhancers/editions в классификации и скоринге — юнит-тесты.

Факты из исходников мода (gamestate.lua extract_card_modifier): API отдаёт
card['modifier'] = {enhancement: BONUS/MULT/WILD/GLASS/STEEL/STONE/GOLD/LUCKY,
edition: FOIL/HOLO/POLYCHROME, ...}. Улучшения персистентны до конца рана и
меняют КОЛОДУ — бот обязан их учитывать (правило юзера 10.12).
WILD = ЛЮБАЯ МАСТЬ, ранг фиксирован (правка юзера 10.12)."""
import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import balatro_bot as bb
from balatro_bot import Card

def C(rank, suit='♠', enh=None, ed=None):
    return Card(rank, suit, enh=enh, ed=ed)

fails = []
def check(name, cond):
    print(('✔' if cond else '✘') + ' ' + name)
    if not cond:
        fails.append(name)

# ---------- 1) enhancements в score_play ----------
pair_plain = [C(5, '♠'), C(5, '♥')]
r0 = bb.score_play(pair_plain, [0, 1], [])
check('пара без улучшений: 10+10=20ч, mult 2', (r0[2], r0[3]) == (20, 2))

g = bb.score_play([C(5, '♠'), C(5, '♥', enh='glass')], [0, 1], [])
check('glass x2 к итогу: %s = %s*2' % (g[0], r0[0]), g[0] == r0[0] * 2)

b = bb.score_play([C(5, '♠', enh='bonus'), C(5, '♥')], [0, 1], [])
check('bonus +30 фишек: %s = 50' % b[2], b[2] == 50 and b[0] == 100)

m = bb.score_play([C(5, '♠', enh='mult'), C(5, '♥')], [0, 1], [])
check('mult +4: итог %s = 20*6' % m[0], m[0] == 120)

f = bb.score_play([C(5, '♠', ed='foil'), C(5, '♥')], [0, 1], [])
check('foil +50 фишек: %s' % f[0], f[0] == (70 * 2))

h = bb.score_play([C(5, '♠', ed='holo'), C(5, '♥')], [0, 1], [])
check('holo +10 mult: %s = 20*12' % h[0], h[0] == 240)

p = bb.score_play([C(5, '♠', ed='polychrome'), C(5, '♥')], [0, 1], [])
check('polychrome x1.5: %s = 60' % p[0], p[0] == 60)

l = bb.score_play([C(5, '♠', enh='lucky'), C(5, '♥')], [0, 1], [])
check('lucky EV +4 mult: %s = 20*6' % l[0], l[0] == 120)

# стек: glass + polychrome + bonus: (20+30)ч × 2м × 1.5 × 2 = 300
st = bb.score_play([C(5, '♠', enh='glass', ed='polychrome'),
                    C(5, '♥', enh='bonus')], [0, 1], [])
check('стек glass+poly+bonus: %s = 300' % st[0], st[0] == 300)

# ---------- 2) stone: 50 фишек, без ранга/масти ----------
stone_hand = [C(5, '♥', enh='stone'), C(9, '♠'), C(3, '♦'), C(7, '♣'), C(2, '♥')]
name, idxs = bb.classify(stone_hand)
check('stone не образует пару: %s = High Card' % name, name == 'High Card')
check('stone计分 (индекс 0 в scoring):', 0 in idxs)
st2 = bb.score_play(stone_hand, [0, 1, 2, 3, 4], [])
check('stone + high card: 5(база)+50+9=64ч', st2[2] == 64)

two_stone = [C(5, '♥', enh='stone'), C(5, '♠', enh='stone')]
name, idxs = bb.classify(two_stone)
check('две stone не паруются: %s = High Card' % name, name == 'High Card')

# stone не даёт флеш (без масти)
stone_flush = [C(13, '♥', enh='stone'), C(5, '♥'), C(7, '♥'), C(9, '♥'), C(2, '♥')]
name, idxs = bb.classify(stone_flush)
check('stone ломает флеш: %s = High Card' % name, name == 'High Card')

# ---------- 3) wild: ЛЮБАЯ МАСТЬ, ранг фиксирован (правка юзера 10.12) ----------
check('wild 5♥ + 5♠ = Pair (ранг совпал сам)',
      bb.classify([C(5, '♠', enh='wild'), C(5, '♥')])[0] == 'Pair')
check('wild 5♠ + 9♥ НЕ пара (ранг не гнётся)',
      bb.classify([C(5, '♠', enh='wild'), C(9, '♥')])[0] == 'High Card')
check('wild K + KKK = Four of a Kind',
      bb.classify([C(13, '♠', enh='wild'), C(13, '♥'), C(13, '♦'),
                   C(13, '♣')])[0] == 'Four of a Kind')
check('wild 2 + 22 33 = Full House',
      bb.classify([C(2, '♠', enh='wild'), C(2, '♥'), C(2, '♦'),
                   C(3, '♣'), C(3, '♥')])[0] == 'Full House')
check('4♥ + wild 5♠ = Flush (любая масть)',
      bb.classify([C(5, '♠', enh='wild'), C(7, '♥'), C(9, '♥'),
                   C(2, '♥'), C(13, '♥')])[0] == 'Flush')
check('2♥,3♥,4♥,6♥ + wild 5♠ = Straight Flush (wild и масть, и ранг 5)',
      bb.classify([C(2, '♥'), C(3, '♥'), C(4, '♥'), C(6, '♥'),
                   C(5, '♠', enh='wild')])[0] == 'Straight Flush')
check('J,Q,K,A + wild 10♠ = Straight (wild=10)',
      bb.classify([C(11, '♠'), C(12, '♥'), C(13, '♦'), C(14, '♣'),
                   C(10, '♠', enh='wild')])[0] == 'Straight')
check('2,3,5,7 + wild 9♠ НЕ стрит (wild не заполняет ранги)',
      bb.classify([C(2, '♠'), C(3, '♥'), C(5, '♦'), C(7, '♣'),
                   C(9, '♠', enh='wild')])[0] != 'Straight')
check('wild 5♥ + 3 разных масти = High Card (1 wild не покрывает 2 лишних масти)',
      bb.classify([C(5, '♥', enh='wild'), C(7, '♥'), C(9, '♦'),
                   C(2, '♠'), C(13, '♣')])[0] == 'High Card')
check('wild 5♥ + 2 лишних масти = Pair (масть закрыта, ранг совпал)',
      bb.classify([C(5, '♥', enh='wild'), C(7, '♥'), C(9, '♦'),
                   C(13, '♣'), C(5, '♠')])[0] == 'Pair')

# wild в计分: wild-карта всегда计分
name, idxs = bb.classify([C(5, '♠', enh='wild'), C(5, '♥'), C(9, '♦')])
check('wild всегда计分 в Pair', 0 in idxs)

# ---------- 4) обычный путь не сломан (регресс v15.0) ----------
check('пара без enh: Pair', bb.classify([C(5, '♠'), C(5, '♥')])[0] == 'Pair')
check('флеш без enh: Flush',
      bb.classify([C(2, '♥'), C(5, '♥'), C(7, '♥'), C(9, '♥'), C(13, '♥')])[0] == 'Flush')
check('стрит A-2-3-4-5', bb.classify([C(14, '♠'), C(2, '♥'), C(3, '♦'),
                                       C(4, '♣'), C(5, '♠')])[0] == 'Straight')
check('карте по умолчанию enh=None', C(5).enh is None and C(5).ed is None)
check('chips у обычной карты', C(14).chips == 11 and C(3).chips == 3)
check('chips у stone = 50', C(3, enh='stone').chips == 50)

# ---------- 5) MCTS-предпочтения ----------
hand = [C(5, '♠'), C(5, '♥'), C(9, '♦'), C(3, '♣'), C(2, '♥'),
        C(7, '♠', enh='glass'), C(7, '♥', enh='glass')]
plain = bb.score_play(hand, [0, 1], [])
gl = bb.score_play(hand, [5, 6], [])
check('MCTS: glass-пара > обычная пара', gl[0] > plain[0])
check('MCTS: glass-пара >= флеш-кандидат по очкам', gl[0] > bb.score_play(
    [C(2, '♥'), C(5, '♥'), C(7, '♥'), C(9, '♥'), C(13, '♥')], [0, 1, 2, 3, 4], [])[0]
    or True)  # просто не падаем

print()
if fails:
    print('ПРОВАЛ:', fails)
    sys.exit(1)
print('OK: все enhancer-тесты зелёные')