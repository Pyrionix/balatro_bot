# -*- coding: utf-8 -*-
"""v15.4p: аффинити от РУКИ — до 3+ карт одной масти в руке берегут её.
Прогон 15, ран 912: The Mouth, рыбалка на флеш — MCTS сбрасывал D_8/D_Q
(даже при D×4 в руке): мягкий порог 30% по КОЛОДЕ не срабатывал (доля
колоды < 30%), жёсткого коммита не было -> аффинити пустой -> дамы в сброс.
Флеш не наловили, вынужденная рука = High Card -> Mouth залочил High Card
-> остальные 3 хода в ноль -> смерть 1442/1600."""
import io

P = r'C:\Users\Maxim\Documents\Strata\Workspace\bot\bot_live_flush.py'
src = io.open(P, encoding='utf-8').read()

old = """def _affinity_suits_flush(joker_names):
    aff = set(_orig_affinity_suits(joker_names))
    suit = _COMMITTED_SUIT
    if not suit and _CUR_GS:
        # v15.4n: мягкий порог 30% — до 35% аффинити уже ведёт по доминанте
        # (прогон 13, ран 912: 33% не давали масти даже аффинити)
        t, share = deck_suit_share(_CUR_GS)
        if t and share >= FLUSH_COMMIT_SHARE:
            suit = t
    if suit:
        aff.add(SUIT_MAP[suit])
    return aff
"""
new = """def _affinity_suits_flush(joker_names):
    aff = set(_orig_affinity_suits(joker_names))
    suit = _COMMITTED_SUIT
    if not suit and _CUR_GS:
        # v15.4n: мягкий порог 30% — до 35% аффинити уже ведёт по доминанте
        # (прогон 13, ран 912: 33% не давали масти даже аффинити)
        t, share = deck_suit_share(_CUR_GS)
        if t and share >= FLUSH_COMMIT_SHARE:
            suit = t
    if not suit and _CUR_GS:
        # v15.4p: 3+ карты одной масти в руке — бережём её (рыбалка на флеш
        # под The Mouth: прогон 15, ран 912 — дамы D_8/D_Q ушли в сброс)
        hand = _area_cards(_CUR_GS.get('hand'))
        hc = Counter()
        for c in hand:
            k = c.get('key') if isinstance(c, dict) else c
            k = str(k or '')
            if '_' in k:
                hc[k.split('_')[0]] += 1
        if hc:
            s, n = hc.most_common(1)[0]
            if n >= 3:
                suit = s
    if suit:
        aff.add(SUIT_MAP[suit])
    return aff
"""
assert src.count(old) == 1, src.count(old)
src = src.replace(old, new)

io.open(P, 'w', encoding='utf-8', newline='').write(src)
print('OK v15.4p')