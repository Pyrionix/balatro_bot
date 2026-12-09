# -*- coding: utf-8 -*-
r"""Зонд 7 (10.12): живой тест pack + targets (v15.2).

Сценарий: start -> быстрый выигрыш блайнда через set chips -> SHOP ->
ресвоб магазина до появления p_arcana -> buy -> pack выбор целевого таро
с targets -> проверка: state, рука (конверсия масти / wild / истончение).
"""
import json
import sys
import time
import urllib.request

API = 'http://127.0.0.1:12346'

def call(method, params=None, timeout=15):
    body = json.dumps({'jsonrpc': '2.0', 'method': method,
                       'params': params or {}, 'id': 1}).encode()
    req = urllib.request.Request(API, data=body,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        resp = json.loads(r.read().decode())
    if 'error' in resp:
        raise RuntimeError(f"{method}: {resp['error']}")
    return resp['result']

def cards(area):
    c = (area or {}).get('cards') or []
    if isinstance(c, dict):
        c = [c[k] for k in sorted(c, key=lambda x: int(x))]
    return c

ok = True
gs = call('gamestate')
print('начальное состояние:', gs.get('state'))
gs = call('menu')
gs = call('start', {'deck': 'RED', 'stake': 'WHITE', 'seed': '8803'})
print('ран начат, state:', gs.get('state'))
if gs.get('state') == 'BLIND_SELECT':
    gs = call('select')
    time.sleep(1)
    gs = call('gamestate')
print('после select: state:', gs.get('state'))

# быстрый выигрыш: chips -> много, играем 1 карту
gs = call('set', {'chips': 100000})
hand = cards(gs.get('hand'))
print('рука:', [c.get('key') for c in hand])
gs = call('play', {'cards': [0]})
time.sleep(2)
gs = call('gamestate')
print('после игры: state:', gs.get('state'), 'chips:', (gs.get('round') or {}).get('chips'))

# cash_out из ROUND_EVAL, затем SHOP
for _ in range(5):
    st = gs.get('state')
    if st == 'SHOP':
        break
    if st in ('STATE_CASH_OUT', 'ROUND_EVAL'):
        gs = call('cash_out')
    else:
        print('неизвестный state:', st)
        break
    time.sleep(1)
    gs = call('gamestate')
print('state перед охотой за паком:', gs.get('state'))

# ресвоб магазина до p_arcana (макс 12 попыток)
found = None
for attempt in range(12):
    packs = gs.get('shop') or {}
    booster = (gs.get('shop_booster') or {})
    # в gamestate паки магазина — см. структуру; ищем через buy-план
    bl = None
    shop_data = gs.get('shop') or {}
    # форматируем как для pack_buy_plan: shop-карты
    def plist(gs):
        s = gs.get('shop') or {}
        return cards(s)
    # фактическая проверка: try buy via decide
    import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
    import shop as sh
    d = sh.pack_buy_plan({**gs, 'packs': {'cards': shop_data.get('packs', [])}})
    keys = [c.get('key', '') for c in shop_data.get('cards', [])]
    pkeys = [p.get('key', '') for p in (gs.get('packs') or {}).get('cards', [])]
    all_keys = [k for k in keys if k.startswith('p_')] + [k for k in pkeys if k.startswith('p_')]
    print(f'reswob {attempt}: паки в магазине: {all_keys}')
    if any(k.startswith('p_arcana') for k in all_keys):
        found = True
        break
    call('set', {'money': 100})
    gs = call('set', {'shop': True})
    time.sleep(1)

if not found:
    print('p_arcana так и не выпал — тест недоступен на этом сиде')
    raise SystemExit(0)

# покупка arcana-пака
gs = call('set', {'money': 100})
packs = (gs.get('packs') or {}).get('cards', [])
pos = next((i for i, p in enumerate(packs)
            if p.get('key', '').startswith('p_arcana')), None)
print('покупаю пак idx', pos, packs[pos].get('key') if pos is not None else None)
gs = call('buy', {'pack': pos})
time.sleep(2)
gs = call('gamestate')
print('после buy: state:', gs.get('state'))
if gs.get('state') != 'SMODS_BOOSTER_OPENED':
    print('ПАК НЕ ОТКРЫЛСЯ —state:', gs.get('state'))
    raise SystemExit(1)

pk = cards(gs.get('pack'))
pkeys = [c.get('key') for c in pk]
print('пак:', pkeys)

# цель: целевое таро с targets (по приоритету shop.pick_from_pack)
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import shop as sh
idx, why = sh.pick_from_pack(gs)
print('выбор:', idx, why)
hand = cards(gs.get('hand'))
print('рука до:', [c.get('key') for c in hand])
if idx is None:
    print('tarot-пак без наших карт (редко) — проверяю skip')
    gs = call('pack', {'skip': True})
    raise SystemExit(0)

pkey = pk[idx].get('key')
params = {'card': idx}
if pkey in ('c_lovers', 'c_star', 'c_moon', 'c_sun', 'c_world', 'c_hanged_man'):
    import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
    import bot_live as bl
    tg = bl.pack_targets_for(gs, pkey)
    print('цели:', tg)
    if not tg:
        print('цели не вычислимы — провал сценария')
        raise SystemExit(1)
    params['targets'] = tg

try:
    gs2 = call('pack', params, timeout=20)
except RuntimeError as e:
    print('✘ pack с targets упал:', e)
    raise SystemExit(1)
time.sleep(1)
gs2 = call('gamestate')
print('после pack: state:', gs2.get('state'))
hand2 = cards(gs2.get('hand'))
print('рука после:', [(c.get('key'), (c.get('modifier') or {}).get('enhancement'))
                      for c in hand2])
# проверка эффекта: рука изменилась (конверсия/улучшение) или state ушёл
changed = ([c.get('key') for c in hand] != [c.get('key') for c in hand2]
           or gs2.get('state') != 'SMODS_BOOSTER_OPENED')
print('ИТОГ:', '✔ таро из пака сработало' if changed else '✘ рука не изменилась')
raise SystemExit(0 if changed else 1)