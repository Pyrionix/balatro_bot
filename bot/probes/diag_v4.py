# -*- coding: utf-8 -*-
"""Разбор run_series_v4.txt: поиск аномальных ходов.

Аномалии:
  A) сыграна мусорная рука (Pair/Two Pair/Three of a Kind/High Card), когда
     нужно ещё очков больше, чем рука могла дать, и при этом ПОЗЖЕ в том же
     блайнде ещё были сбросы (значит, сбросы точно были доступны);
  B) первый ход блайнда: в исходной руке (8 карт) была комбинация сильнее,
     чем сыгранная.
"""
import os, re, sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import bot_live as bl
from itertools import combinations

WEAK = {'High Card', 'Pair', 'Two Pair', 'Three of a Kind'}
RANK = {'High Card': 0, 'Pair': 1, 'Two Pair': 2, 'Three of a Kind': 3,
        'Straight': 4, 'Flush': 5, 'Full House': 6, 'Four of a Kind': 7,
        'Straight Flush': 8, 'Five of a Kind': 9}

def parse_keys(s):
    return [bl.parse_card(k) for k in s.split()]

def name_of(cards):
    return bl.classify([c[0] for c in cards], [c[1] for c in cards])[0]

text = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                         '..', 'logs', 'run_series_v4.txt'), encoding='utf-8').read()
parts = re.split(r'РАН \d+/10 \| seed (\d+)', text)
runs = [(parts[i], parts[i + 1]) for i in range(1, len(parts), 2)]

anomalies = 0
for seed, body in runs:
    blinds = re.split(r'--- Blind: (.+?) \| цель (\d+) \| ante \d+ ---', body)
    for i in range(1, len(blinds), 3):
        tag, target, bbody = blinds[i], int(blinds[i + 1]), blinds[i + 2]
        discards = 0
        init_hand = None
        events = []          # (kind, name_or_None, cards_s, need, discards_so_far)
        for ln in bbody.splitlines():
            m = re.match(r'Исходная рука блайнда: (.+)', ln)
            if m:
                init_hand = parse_keys(m.group(1)); continue
            m = re.match(r'MCTS (\w+): (.+?) \(нужно ещё (\d+)\)', ln)
            if not m:
                continue
            kind, cards_s, need = m.group(1), m.group(2), int(m.group(3))
            if kind == 'discard':
                discards += 1
                events.append(('discard', None, cards_s, need, discards))
            else:
                events.append(('play', name_of(parse_keys(cards_s)), cards_s, need, discards))
        # сколько сбросов всего было в блайнде (по логу) и были ли сбросы ПОСЛЕ каждой игры
        total_disc = sum(1 for e in events if e[0] == 'discard')
        for pos, e in enumerate(events):
            if e[0] != 'play':
                continue
            _, nm, cards_s, need, dsof = e
            disc_after = sum(1 for e2 in events[pos + 1:] if e2[0] == 'discard')
            if nm in WEAK and need > 0 and disc_after > 0:
                anomalies += 1
                print(f'[A] seed {seed} | {tag} (цель {target}): сыграно «{nm}», '
                      f'нужно ещё {need}, сбросов израсходовано {dsof} всего {total_disc}, '
                      f'ПОСЛЕ этой игры ещё {disc_after} сброс(ов) -> сбросы были доступны!')
                print(f'    карты: {cards_s}')
            # B: первый ход — сравнение с лучшей комбинацией в исходной руке
            if pos == 0 and init_hand and len(init_hand) >= 5:
                best = max((name_of(list(c)) for c in combinations(init_hand, 5)),
                           key=lambda n: RANK[n])
                if RANK[best] > RANK[nm]:
                    anomalies += 1
                    print(f'[B] seed {seed} | {tag} (цель {target}): сыграно «{nm}», '
                          f'но в исходной руке была «{best}»!')
                    print(f'    исходная рука: {" ".join(str(k) for k in init_hand)}')
                    print(f'    сыграно: {cards_s}')

print(f'\nВсего аномалий: {anomalies}')

# Краткая сводка по боссам проигравших ранов
print('\n--- Последовательности боссов seed 102 и 103 ---')
for seed, body in runs:
    if seed not in ('102', '103'):
        continue
    blinds = re.split(r'--- Blind: (.+?) \| цель (\d+) \| ante \d+ ---', body)
    for i in range(1, len(blinds), 3):
        if blinds[i] != 'БОСС':
            continue
        print(f'seed {seed}, цель {blinds[i+1]}:')
        for ln in blinds[i + 2].splitlines():
            if ln.startswith(('MCTS', 'Исходная', 'Раунд', '=== РАН')):
                print('   ', ln)