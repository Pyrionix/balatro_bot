# -*- coding: utf-8 -*-
"""Проверка dump_final_deck: масти, улучшения, состав; пустой gs."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import bot_live_flush as blf

lines = []
blf.log = lambda s: lines.append(s)

gs = {'hand': {'cards': [{'key': 'C_K', 'modifier': {'enhancement': 'BONUS'}},
                         {'key': 'H_3'},
                         {'key': 'C_5', 'modifier': {'enhancement': 'GLASS',
                                                     'edition': 'POLYCHROME'}}]},
      'cards': {'cards': [{'key': 'C_2'}, {'key': 'C_9'}, {'key': 'D_A',
                    'modifier': {'enhancement': 'MULT'}}]}}
blf.dump_final_deck(gs)
print('\n'.join(lines))
assert any('карт: 6' in l for l in lines), 'количество'
assert any('C:4' in l and 'H:1' in l and 'D:1' in l for l in lines), 'масти'
assert any('bonus' in l and 'glass' in l and 'polychrome' in l.lower() for l in lines), 'улучшения'

blf.log = lambda s: lines.append(s)
blf.dump_final_deck({})
assert any('не отдал' in l for l in lines), 'пустой gs'
print('\nDUMP OK')