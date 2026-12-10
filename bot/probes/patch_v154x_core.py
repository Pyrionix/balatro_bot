# -*- coding: utf-8 -*-
"""v15.4x (v2): debc в оставшиеся вызовы score_play — через regex."""
import io
import re

P = 'bot/balatro_bot.py'
t = io.open(P, encoding='utf-8').read()

# 1) однострочные: deb=getattr(X, 'boss_suits', frozenset()))  -> +debc
pat1 = re.compile(r"(\n( +))deb=getattr\((state|s), 'boss_suits', frozenset\(\)\)\)")
t, n1 = pat1.subn(lambda m: (f"{m.group(1)}deb=getattr({m.group(3)}, 'boss_suits', frozenset()),"
                             f"\n{m.group(2)}debc=getattr({m.group(3)}, 'boss_cards', frozenset()))"), t)

# 2) двухстрочный (best_play): 'boss_suits',\n<sp>frozenset()))[0])
pat2 = re.compile(r"(deb=getattr\((state|s), 'boss_suits',\n( +))frozenset\(\)\)\)\[0\]\)")
t, n2 = pat2.subn(lambda m: (f"{m.group(1)}frozenset()),"
                             f"\n{len(m.group(3)) * ' '}debc=getattr({m.group(2)}, 'boss_cards',"
                             f"\n{(len(m.group(3)) + 23) * ' '}frozenset()))[0])"), t)

print('однострочных:', n1, 'двухстрочных:', n2)
assert n1 == 4 and n2 == 1, 'неожиданное число замен'
io.open(P, 'w', encoding='utf-8', newline='').write(t)

import ast
ast.parse(t)
print('OK + syntax OK; debc-вхождений в файле:', t.count('debc'))