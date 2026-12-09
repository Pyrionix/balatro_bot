# -*- coding: utf-8 -*-
r"""Зонд 5 (10.12): семантика rearrange.

Вопрос: params {'hand': perm} — это «позиция i получает карту с текущего
индекса perm[i]» или обратное? Проверяем перестановкой [1,0,2,...] на живой
руке. Если игра не в SELECTING_HAND — стартуем пилотный ран (EXPCARD5).
"""
import json
import time
import urllib.request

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

def keys(gs):
    return [c.get('key') for c in gs['hand']['cards']]

gs = call('gamestate')
print('state:', gs.get('state'))
if gs.get('state') != 'SELECTING_HAND':
    call('menu')
    time.sleep(1.5)
    call('start', {'deck': 'RED', 'stake': 'WHITE'})
    time.sleep(2.5)
    for _ in range(30):
        gs = call('gamestate')
        if gs.get('state') == 'BLIND_SELECT':
            call('select', {'blind': 'small'})
            break
        time.sleep(0.5)
    for _ in range(20):
        gs = call('gamestate')
        if gs.get('state') == 'SELECTING_HAND':
            break
        if gs.get('state') in ('SHOP', 'ROUND_EVAL'):
            # редкий путь: сразу в магазин? выходим
            print('неожиданный state:', gs.get('state'))
            raise SystemExit(1)
        time.sleep(0.5)

print('рука до:', keys(gs))
n = len(gs['hand']['cards'])
if n < 3:
    print('рука мала — нечего проверять')
    raise SystemExit(0)

perm = [1, 0] + list(range(2, n))
gs2 = call('rearrange', {'hand': perm})
after = keys(gs2)
print('perm   :', perm)
print('рука после:', after)
old = None
# реконструируем «до» из последнего полного снимка руки
# (gs был перечитан, держим в памяти через keys(gs) выше — повторный запрос)
gs_now = call('gamestate')
print('state после rearrange:', gs_now.get('state'))

# Интерпретация: если после [1,0,2,...] первые две карты ПОМЕНЯЛИСЬ МЕСТами —
# и та и другая интерпретация дают одно и то же (инволюция). Нужна 3-цикл:
perm2 = [1, 2, 0] + list(range(3, n))
before2 = keys(call('gamestate'))
gs3 = call('rearrange', {'hand': perm2})
after2 = keys(gs3)
print('before2:', before2)
print('perm2  :', perm2)
print('after2 :', after2)
# гипотеза A: new[i] = old[perm[i]]
a = [before2[p] for p in perm2]
# гипотеза B: old[perm[i]] уходит на позицию i (т.е. new[perm[i]] = old[i])
b = [None] * len(before2)
for i, p in enumerate(perm2):
    if p < len(b):
        b[p] = before2[i]
print('A (new[i]=old[perm[i]]):', a, '=>', 'СОВПАДАЕТ' if a == after2 else 'нет')
print('B (inverse)            :', b, '=>', 'СОВПАДАЕТ' if b == after2 else 'нет')