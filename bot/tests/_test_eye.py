import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import balatro_bot as bb

C = bb.Card
hand = [C(5,'S'), C(6,'H'), C(7,'D'), C(8,'C'), C(9,'S'), C(2,'H'), C(3,'C'), C(10,'D')]
deck = [C(r,'H') for r in range(2,15)][:40]
s = bb.State(deck, hand_size=8, jokers=())
s.hand = list(hand); s.deck = list(deck)

# 1) clone копирует новые поля
s2 = s.clone()
assert s2.no_repeat is False and s2.played_types == frozenset()

# 2) apply с no_repeat закрывает тип руки
s.no_repeat = True
s2, gained = s.apply(('play', [0,1,2,3,4]))   # Straight
print('play1 gained:', gained, 'played_types:', s2.played_types)
assert s2.played_types == frozenset({'Straight'})

# 3) _best_play_av не предлагает закрытый тип
s.no_repeat = True; s.played_types = frozenset({'Straight'})
idxs, g = bb._best_play_av(s2)
name = bb.classify([s2.hand[i] for i in idxs])[0]
print('best без Straights ->', name, g)
assert name != 'Straight'

# 4) если все типы закрыты — фолбэк на лучшую
s3 = s2.clone(); s3.played_types = frozenset({'Straight','Flush','High Card','Pair'})
idxs, g = bb._best_play_av(s3)
print('фолбэк ок:', bb.classify([s3.hand[i] for i in idxs])[0], g)

# 5) rollout-действие в MCTS использует тот же фильтр
act = bb._rollout_action(s3)
print('rollout action:', act[0], len(act[1]))
print('EYE SMOKE TESTS OK')

