# -*- coding: utf-8 -*-
r"""Зонд 6 (10.12): живой тест reorder_for_first_card + rearrange.

Инъекруем j_hanging_chad через add (SELECTING_HAND), строим игру, ставим
лучшую карту в начало и ПРОВЕРЯЕМ порядок руки в gamestate после rearrange.
"""
import json
import sys
import time
import urllib.request
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import bot_live as bl

API = 'http://127.0.0.1:12346'

def call(method, params=None, timeout=10):
    body = json.dumps({'jsonrpc': '2.0', 'method': method,
                       'params': params or {}, 'id': 1}).encode()
    req = urllib.request.Request(API, data=body,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        resp = json.loads(r.read().decode())
    if 'error' in resp:
        raise RuntimeError(f"{method}: {resp['error']}")
    return resp['result']

gs = call('gamestate')
print('state:', gs.get('state'))
if gs.get('state') != 'SELECTING_HAND':
    print('нужен SELECTING_HAND — сначала played-ход? выхожу')
    raise SystemExit(1)

# инъекция Hanging Chad
try:
    gs = call('add', {'key': 'j_hanging_chad'})
    print('add j_hanging_chad: OK')
except RuntimeError as e:
    print('add не удался:', e)
    raise SystemExit(1)

owned = [c.get('key') for c in bl._area_cards(gs.get('jokers'))]
print('джокеры:', owned)
assert 'j_hanging_chad' in owned

hand = bl._area_cards(gs.get('hand'))
keys = [c.get('key') for c in hand]
print('рука:', keys)
idxs = list(range(len(hand)))
ro = bl.reorder_for_first_card(gs, idxs)
if ro is None:
    print('reorder вернул None (лучшая уже в начале) — сжимаем проверку')
    # форсируем: переставим реверсом и сверим
    perm = list(reversed(idxs))
    gs2 = call('rearrange', {'hand': perm})
    after = [c.get('key') for c in bl._area_cards(gs2.get('hand'))]
    expect = [keys[i] for i in perm]
    print('реверс-проверка:', after, '==', expect, '=>',
          'СОВПАДАЕТ' if after == expect else 'РАСХОЖДЕНИЕ!')
    raise SystemExit(0 if after == expect else 1)

perm, new_idxs, why = ro
print('план:', why, '| perm:', perm, '| new_idxs:', new_idxs)
gs2 = call('rearrange', {'hand': perm})
after = [c.get('key') for c in bl._area_cards(gs2.get('hand'))]
expect = [keys[i] for i in perm]
print('рука после:', after)
print('ожидали   :', expect)
ok = after == expect and all(
    bl._card_first_score(hand[i]) == bl._card_first_score(
        bl._area_cards(gs2.get('hand'))[new_idxs[k]])
    for i, k in [(orig, new_idxs[j]) for j, orig in enumerate(idxs)])
print('ИТОГ:', 'СОВПАДАЕТ' if ok else 'РАСХОЖДЕНИЕ!')
raise SystemExit(0 if ok else 1)