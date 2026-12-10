# -*- coding: utf-8 -*-
"""v15.4r: The Mouth лочит тип ПЕРВОЙ СЫГРАННОЙ руки — после первой игры
подменяем mouth_type на фактический тип. Прогон 17, ран 912: MCTS вынужденно
сыграл High Card (флеш не наловили, сбросов 0), игра залокировала High Card,
а бот продолжал играть пары/два-пары/флеш — все в ноль, смерть 1442/1600.
После фикса остальные 3 хода играются типом High Card и приносят очки."""
import io

P = r'C:\Users\Maxim\Documents\Strata\Workspace\bot\bot_live_flush.py'
src = io.open(P, encoding='utf-8').read()

# 1) сброс фактического типа при новом раунде
old = "            eye_played = set()   # раунд начался — счётчик типов обнулён\n            mouth_type = None    # новый раунд — тип The Mouth выбирается заново\n"
new = ("            eye_played = set()   # раунд начался — счётчик типов обнулён\n"
       "            mouth_type = None    # новый раунд — тип The Mouth выбирается заново\n"
       "            mouth_first_type = None  # v15.4r: фактический лок = первая сыгранная\n")
assert src.count(old) == 1
src = src.replace(old, new)

# 2) после первой игры подменяем mouth_type
old2 = """            if kind == 'play' and eye_active and len(idxs) == 5:
"""
new2 = """            # v15.4r: The Mouth в этой игре лочит тип ПЕРВОЙ сыгранной руки
            # (не анонсированный коммит). После первой игры — MCTS предлагает
            # только фактический тип: ран 912 — три хода в ноль после High Card.
            if kind == 'play' and mouth_active and mouth_first_type is None:
                try:
                    hmap2 = {c['key']: _bb_card(c)
                             for c in _area_cards(gs.get('hand'))}
                    played2 = [hmap2.get(k) or bb.Card(*parse_card(k))
                               for k in cards]
                    ft = bb.classify(played2)[0]
                    mouth_first_type = ft
                    if ft != mouth_type:
                        log(f'[босс] THE MOUTH: фактический лок \\'{ft}\\' '
                            f'(первая сыгранная) — дальше только этот тип')
                    mouth_type = ft
                except Exception:
                    pass
            if kind == 'play' and eye_active and len(idxs) == 5:
"""
assert src.count(old2) == 1
src = src.replace(old2, new2)

io.open(P, 'w', encoding='utf-8', newline='').write(src)
print('OK v15.4r')