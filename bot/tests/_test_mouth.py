# -*- coding: utf-8 -*-
"""Тесты правила юзера 09.12: The Mouth — один тип руки за раунд.

Баг рана 501: бот играл при The Mouth стрит -> флеш -> пару; игра обнуляет
чужие типы, три руки сгорели в ноль (2403/4000 — смерть анте 3)."""
import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import balatro_bot as bb
from balatro_bot import Card

def make_state(hand, **kw):
    s = bb.State.__new__(bb.State)
    s.hand = list(hand)
    s.deck = list(kw.get('deck', []) or [])
    s.target = kw.get('target', 4000)
    s.hands_left = kw.get('hands', 4)
    s.discards_left = kw.get('discards', 3)
    s.discards_total = kw.get('discards', 3)
    s.jokers = kw.get('jokers', [])
    s.levels = kw.get('levels', {})
    s.score = kw.get('score', 0)
    s.boss_suits = frozenset()
    s.no_repeat = False
    s.played_types = frozenset()
    s.mouth_type = kw.get('mouth_type')
    return s

def types_of(s, acts):
    out = set()
    for kind, idxs in acts:
        if kind == 'play':
            out.add(bb.classify([s.hand[i] for i in idxs])[0])
    return out

# --- 1) коммит на флеш: предлагаются ТОЛЬКО флеш-игры (+ сбросы) ---
hand = [Card(13, '♠'), Card(11, '♠'), Card(9, '♠'), Card(6, '♠'), Card(4, '♠'),
        Card(12, '♥'), Card(12, '♦'), Card(3, '♣')]
s = make_state(hand, mouth_type='Flush')
acts = bb._actions_for(s, top_plays=8)
assert acts, 'действия не пустые'
kinds = {k for k, _ in acts}
assert kinds <= {'play', 'discard'}, kinds
plays = types_of(s, acts)
assert plays <= {'Flush'}, f'при коммите на флеш предложен чужой тип: {plays}'
assert 'Flush' in plays, 'флеш из руки обязан предлагаться'
print(f'OK 1: коммит Flush -> предложены только флеш-игры: {sorted(plays)}')

# --- 2) коммит на тип, которого нет в руке: только сброс (рыбалка) ---
s2 = make_state(hand, mouth_type='Four of a Kind', discards=3)
acts2 = bb._actions_for(s2, top_plays=8)
assert acts2 and all(k == 'discard' for k, _ in acts2), \
    f'без комбо типа при живых сбросах предлагаться должен только сброс: {acts2}'
print('OK 2: нет комбо типа + сбросы живы -> только сброс')

# --- 3) нет сбросов и нет комбо типа — вынужденная игра (лучшая) ---
s3 = make_state(hand, mouth_type='Four of a Kind', discards=0)
acts3 = bb._actions_for(s3, top_plays=8)
assert acts3 and all(k == 'play' for k, _ in acts3), \
    f'без сбросов вынужденная игра: {acts3}'
print('OK 3: нет сбросов -> вынужденная игра (не падает, ход есть)')

# --- 4) без mouth_type поведение прежнее: сильные руки не фильтруются ---
s4 = make_state(hand)
acts4 = bb._actions_for(s4, top_plays=8)
assert acts4, 'обычные состояния работают'
print(f'OK 4: без The Mouth фильтр не мешает: {sorted(types_of(s4, acts4))}')

# --- 5) pick_mouth_type: коммитимся на реально сильную руку ---
s5 = make_state(hand, mouth_type=None)
t5 = bb.pick_mouth_type(s5)
assert t5 == 'Flush', f'готовый флеш в руке -> коммит Flush, получили {t5}'
print(f'OK 5: pick_mouth_type(флеш в руке) = {t5}')

# --- 6) pick_mouth_type: стрит из руки при 4 одну масти -> не флеш ---
hand6 = [Card(9, '♠'), Card(9, '♥'), Card(5, '♦'), Card(3, '♣'), Card(2, '♥'),
         Card(7, '♠'), Card(4, '♠'), Card(6, '♠')]   # 3-4-5-6-7 = стрит
s6 = make_state(hand6, mouth_type=None)
t6 = bb.pick_mouth_type(s6)
assert t6 == 'Straight', f'стрит из руки -> коммит Straight, получили {t6}'
print(f'OK 6: pick_mouth_type(стрит+4♠) = {t6}')

# --- 7) роллаут-политика не играет чужие типы при The Mouth ---
deck7 = bb.make_deck(52, seed=7)
s7 = make_state(list(hand6), mouth_type='Straight', target=10 ** 6, deck=deck7)
seen = set()
s7c = s7
for _ in range(12):
    if not s7c.hand or (s7c.hands_left <= 0 and s7c.discards_left <= 0):
        break
    a = bb._rollout_action(s7c)
    if a[0] == 'play':
        nm = bb.classify([s7c.hand[i] for i in a[1]])[0]
        seen.add(nm)
        if nm != 'Straight':
            # вынужденная игра допустима ТОЛЬКО когда сбросов нет и стрита в
            # руке нет вовсе (иначе политика обязана рыбачить сбросом)
            has_straight = any(
                bb.classify([s7c.hand[i] for i in p[1]])[0] == 'Straight'
                for p in bb.all_plays(s7c.hand))
            assert s7c.discards_left <= 0 and not has_straight, \
                f'роллаут白白 сыграл чужой тип {nm} при живых сбросах'
    s7c, _ = s7c.apply(a)
assert True  # вынужденные чужие игры проверены инлайн-assert-ом выше
print(f'OK 7: роллаут при коммите Straight играет только: {sorted(seen)}')

# --- 8) MCTS не падает при mouth_type и возвращает легальные ходы ---
s8 = make_state(list(hand), mouth_type='Flush', target=4000, discards=2,
                deck=bb.make_deck(52, seed=8))
act, _ = bb.choose_action(s8, iterations=300, depth_limit=2)
kind, idxs = act
assert kind in ('play', 'discard')
assert all(0 <= i < len(s8.hand) for i in idxs), idxs
if kind == 'play':
    nm = bb.classify([s8.hand[i] for i in idxs])[0]
    assert nm == 'Flush', f'MCTS предложил чужой тип при коммите: {nm}'
print(f'OK 8: MCTS при The Mouth вернул легальный ход: {act[0]}')

print('ВСЁ ПРОВЕРЕНО')