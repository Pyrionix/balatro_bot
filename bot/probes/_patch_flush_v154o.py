# -*- coding: utf-8 -*-
"""v15.4o: Chariot → Steel на масть РУКИ (коммит/мягкая/доминанта руки).
Прогон 12-14, ран 912: Steel ушёл на C_8 (доминанта колоды), а флеш
игрался ДАМИ (D_A H_K D_Q D_J) — усиление потрачено впустую, Mouth
недобрал 158. Steel работает когда КАРТА В РУКЕ во время флеша."""
import io

P = r'C:\Users\Maxim\Documents\Strata\Workspace\bot\bot_live_flush.py'
src = io.open(P, encoding='utf-8').read()

old = """    if 'c_chariot' in cons and not any(kk == 'c_sigil' for kk, _, _ in plan):
        cands = [i for i, kk in enumerate(keys) if kk.split('_')[0] == target]
        if not cands:
            cands = list(range(len(keys)))
"""
new = """    if 'c_chariot' in cons and not any(kk == 'c_sigil' for kk, _, _ in plan):
        # v15.4o: приоритет масти — коммит, затем мягкая доминанта (30%),
        # затем доминанта РУКИ (её флеш реально играем сейчас). Ран 912:
        # Steel ушёл на C_8 (доминада колоды), флеш игрался дамами.
        cands = []
        for _suit in (_COMMITTED_SUIT,
                      target if (_t2 and _t2_share[1] >= FLUSH_COMMIT_SHARE) else None,
                      max_suit):
            if _suit:
                cands = [i for i, kk in enumerate(keys)
                         if kk.split('_')[0] == _suit]
                if cands:
                    break
        if not cands:
            cands = list(range(len(keys)))
"""
assert src.count(old) == 1, src.count(old)
src = src.replace(old, new)

# вычисляем мягкую доминанту рядом с _t/dom_share
old2 = "    _t, dom_share = deck_suit_share(gs)\n"
new2 = ("    _t, dom_share = deck_suit_share(gs)\n"
        "    _t2, _t2_share = (deck_suit_share(gs) if not _COMMITTED_SUIT\n"
        "                      else (None, (None, 0.0)))\n")
assert src.count(old2) == 1, src.count(old2)
src = src.replace(old2, new2)

io.open(P, 'w', encoding='utf-8', newline='').write(src)
print('OK v15.4o')