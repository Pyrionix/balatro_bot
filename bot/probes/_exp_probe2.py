# -*- coding: utf-8 -*-
"""Зонд 2: black_hole (уровни рук) + магазинные безцелые (immolate, sigil, fool,
emperor, judgement, wheel). Продолжает после зонда 1 (текущий ран жив)."""
import json, sys, urllib.request

URL = 'http://127.0.0.1:12346'

def call(method, params=None):
    body = json.dumps({'jsonrpc': '2.0', 'method': method,
                       'params': params or {}, 'id': 1}).encode()
    req = urllib.request.Request(URL, data=body,
                                 headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=10) as r:
        resp = json.loads(r.read())
    if 'error' in resp:
        raise RuntimeError(str(resp['error']['message']) + ' / '
                           + str(resp['error'].get('data')))
    return resp['result']

def cards_of(area):
    c = (area or {}).get('cards')
    if isinstance(c, dict):
        c = [c[k] for k in sorted(c, key=lambda x: int(x))]
    return c or []

def cons_keys(gs):
    return [c.get('key') for c in cards_of(gs.get('consumables'))]

def hand_desc(gs):
    def one(c):
        e = (c.get('modifier') or {}).get('enhancement')
        return c.get('key') + ('/' + e if e else '')
    return [one(c) for c in cards_of(gs.get('hand'))]

def hand_levels(gs):
    h = gs.get('hands') or {}
    if isinstance(h, dict):
        items = sorted(h.items(), key=lambda kv: (kv[1].get('order') or 0))
    else:
        items = [(str(i), x) for i, x in enumerate(h)]
    return {k: (v.get('level'), v.get('chips'), v.get('mult'))
            for k, v in items if isinstance(v, dict)}

def lv_delta(a, b):
    return {k: (a.get(k), b.get(k)) for k in b if a.get(k) != b.get(k)}

def try_use(idx, targets, tag):
    p = {'consumable': idx}
    if targets is not None:
        p['cards'] = targets
    try:
        gs = call('use', p)
        print(f"[use] {tag}: OK")
        return gs
    except RuntimeError as e:
        print(f"[use] {tag}: ОШИБКА {e}")
        return None

def add_con(key, gs):
    """Добавить консьюмабл, при заполненности слотов продать первый."""
    lim = (gs.get('consumables') or {}).get('limit', 2) or 2
    if key in cons_keys(gs):
        return gs
    while len(cards_of(gs.get('consumables'))) >= lim:
        gs = call('sell', {'consumable': 0})
    try:
        return call('add', {'key': key})
    except RuntimeError as e:
        print(f"[add] {key}: ОШИБКА {e}")
        return gs

def use_key(key, targets, note, gs):
    keys = cons_keys(gs)
    if key not in keys:
        return gs
    lv_b = hand_levels(gs)
    gs2 = try_use(keys.index(key), targets, note)
    if not gs2:
        return gs
    lv_a = hand_levels(gs2)
    d = lv_delta(lv_b, lv_a)
    extra = f", Δуровни={d}" if d else ""
    print(f"  после {key}: money={gs2.get('money')} cons={cons_keys(gs2)} "
          f"hand={hand_desc(gs2)}{extra}")
    return gs2

def main():
    gs = call('gamestate')
    print("вход:", gs['state'], "ante", gs.get('ante_num'), "money", gs.get('money'))

    # если мы в ROUND_EVAL — сначала cash_out
    guard = 0
    while gs['state'] not in ('SHOP', 'GAME_OVER') and guard < 10:
        guard += 1
        st = gs['state']
        for m in ('cash_out', 'next_round'):
            try:
                gs = call(m)
                print(f"{m}: {st} -> {gs['state']}")
                break
            except RuntimeError:
                continue
        else:
            print("не могу выйти из", st)
            break
    if gs['state'] != 'SHOP':
        print("не в магазине, конец"); return

    # === Black Hole: уровни рук (пробуем в магазине) ===
    print("\n=== Black Hole в SHOP ===")
    lv_b = hand_levels(gs)
    gs = add_con('c_black_hole', gs)
    gs = use_key('c_black_hole', None, 'black_hole(+1 ур всем)', gs)

    # === Magician (целевой, в магазине рука пуста — ждём ошибку?) ===
    print("\n=== Целевые в SHOP (рука пуста) ===")
    gs = add_con('c_magician', gs)
    if 'c_magician' in cons_keys(gs):
        gs2 = try_use(cons_keys(gs).index('c_magician'), [0, 1], 'magician в SHOP')
        if gs2:
            gs = gs2
            print("  рука после:", hand_desc(gs))

    # === Безцелые в SHOP ===
    print("\n=== Безцелые в SHOP ===")
    for key, note in [
            ('c_immolate', 'immolate: $20, сжечь 5 рандом карт'),
            ('c_sigil', 'sigil: вся рука в 1 масть'),
            ('c_ouija', 'ouija: вся рука в 1 ранг'),
            ('c_emperor', 'emperor: 2 рандом таро'),
            ('c_judgement', 'judgement: рандом джокер'),
            ('c_wheel_of_fortune', 'wheel: 1/4 edition джокеру'),
            ('c_fool', 'fool: копия последней таро/планеты')]:
        gs = add_con(key, gs)
        if key in cons_keys(gs):
            gs = use_key(key, None, note, gs)
            if gs['state'] != 'SHOP':
                print("  состояние сменилось на", gs['state']); break

    # === Fool: проверить, что скопировал (последняя использованная = emperor/judgement?) ===
    print("cons сейчас:", cons_keys(gs))

    # === Играть следующий blind и использовать целевые в руке ===
    print("\n=== Blind 2: Strength/Tower/Devil в руке ===")
    guard = 0
    while gs['state'] in ('BLIND_SELECT',) and guard < 5:
        guard += 1
        gs = call('select')
    print("state:", gs['state'], "рука:", hand_desc(gs))
    for key, tg, note in [
            ('c_strength', [0], 'strength: +1 ранг'),
            ('c_tower', [0], 'tower: stone'),
            ('c_devil', [0], 'devil: gold'),
            ('c_chariot', [1], 'chariot: steel'),
            ('c_empress', [2, 3], 'empress: mult x2'),
            ('c_heirophant', [4, 5], 'hierophant: bonus x2'),
            ('c_magician', [6, 7], 'magician: lucky x2'),
            ('c_talisman', [0], 'talisman: gold seal'),
            ('c_cryptid', [0], 'cryptid: 2 копии карты')]:
        gs = add_con(key, gs)
        if key in cons_keys(gs) and gs['state'] == 'SELECTING_HAND':
            n = len(cards_of(gs.get('hand')))
            tg2 = [i for i in tg if i < n]
            gs = use_key(key, tg2, note, gs)

    print("\nИТОГ:", gs['state'], "money", gs.get('money'),
          "уровни:", hand_levels(gs))

if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print("ФАТАЛ:", type(e).__name__, e)
        sys.exit(1)