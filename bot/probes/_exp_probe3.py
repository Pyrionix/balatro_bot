# -*- coding: utf-8 -*-
"""Зонд 3: все spectral/таро ЦЕЛЕМ во время раунда (SELECTING_HAND):
black_hole уровни, immolate $/рука, sigil/ouija масти, familiar/grim/incantation,
seal-карты, ectoplasm, cryptid, fool в руке. Плюс pack с targets."""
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
        m = c.get('modifier') or {}
        parts = [c.get('key') or '?']
        if m.get('enhancement'): parts.append(m['enhancement'])
        if m.get('seal'): parts.append('seal:' + m['seal'])
        return '/'.join(parts)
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

def joker_keys(gs):
    return [c.get('key') for c in cards_of(gs.get('jokers'))]

def add_con(key, gs):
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
        print(f"[пропуск] {key} нет в консьюмблах: {keys}")
        return gs
    lv_b = hand_levels(gs)
    p = {'consumable': keys.index(key)}
    if targets is not None:
        p['cards'] = targets
    try:
        gs2 = call('use', p)
    except RuntimeError as e:
        print(f"[use] {key} {note}: ОШИБКА {e}")
        return gs
    lv_a = hand_levels(gs2)
    d = lv_delta(lv_b, lv_a)
    extra = f" | Δур.рук={d}" if d else ""
    print(f"[use] {key} targets={targets} {note}: OK"
          f" | money={gs2.get('money')} cons={cons_keys(gs2)}"
          f" | рука({len(cards_of(gs2.get('hand')))}): {hand_desc(gs2)}"
          f" | джокеры={joker_keys(gs2)}{extra}")
    return gs2

def to_shop(gs):
    guard = 0
    while gs['state'] not in ('SHOP', 'GAME_OVER') and guard < 12:
        guard += 1
        st = gs['state']
        done = False
        for m in ('cash_out', 'next_round'):
            try:
                gs = call(m)
                done = True
                break
            except RuntimeError:
                continue
        if not done:
            print("затык в", st)
            break
    return gs

def main():
    gs = to_shop(call('gamestate'))
    print("в shop:", gs['state'], "ante", gs.get('ante_num'), "money", gs.get('money'))

    # --- в раунд: select blind ---
    guard = 0
    while gs['state'] in ('BLIND_SELECT',) and guard < 5:
        guard += 1
        gs = call('select')
    print("в раунде:", gs['state'], "рука:", hand_desc(gs))

    print("\n=== A. Безцелые spectral в руке ===")
    lv_b = hand_levels(gs)
    gs = add_con('c_black_hole', gs)
    gs = use_key('c_black_hole', None, 'black_hole', gs)
    gs = add_con('c_immolate', gs)
    gs = use_key('c_immolate', None, 'immolate $20', gs)
    gs = add_con('c_sigil', gs)
    gs = use_key('c_sigil', None, 'sigil 1 масть', gs)

    print("\n=== B. Familiar/Grim/Incantation (рука после?) ===")
    gs = add_con('c_familiar', gs)
    gs = use_key('c_familiar', None, 'familiar', gs)
    gs = add_con('c_grim', gs)
    gs = use_key('c_grim', None, 'grim', gs)
    gs = add_con('c_incantation', gs)
    gs = use_key('c_incantation', None, 'incantation', gs)

    print("\n=== C. Seal-карты (цели в руке) ===")
    n = len(cards_of(gs.get('hand')))
    if n:
        gs = add_con('c_talisman', gs)
        gs = use_key('c_talisman', [0], 'talisman gold seal', gs)
        gs = add_con('c_deja_vu', gs)
        gs = use_key('c_deja_vu', [0], 'deja_vu red seal', gs)
        gs = add_con('c_trance', gs)
        gs = use_key('c_trance', [1], 'trance blue seal', gs)
        gs = add_con('c_medium', gs)
        gs = use_key('c_medium', [2], 'medium purple seal', gs)

    print("\n=== D. Cryptid (2 копии) + Strength (рост ранга) ===")
    n = len(cards_of(gs.get('hand')))
    if n:
        gs = add_con('c_cryptid', gs)
        gs = use_key('c_cryptid', [0], 'cryptid копия', gs)
        gs = add_con('c_strength', gs)
        gs = use_key('c_strength', [0, 1], 'strength +1 ранг', gs)

    print("\n=== E. Ouija + Ectoplasm ===")
    gs = add_con('c_ouija', gs)
    gs = use_key('c_ouija', None, 'ouija 1 ранг', gs)
    gs = add_con('c_ectoplasm', gs)
    gs = use_key('c_ectoplasm', None, 'ectoplasm negative джокер', gs)

    print("\n=== F. Ankh/Hex/Soul — осторожно (уничтожают джокеров) ===")
    print("джокеры ДО:", joker_keys(gs))
    gs = add_con('c_ankh', gs)
    gs = use_key('c_ankh', None, 'ankh копия джокера', gs)
    print("джокеры ПОСЛЕ ankh:", joker_keys(gs))

    print("\n=== ИТОГ ===")
    print(gs['state'], "money", gs.get('money'), "ante", gs.get('ante_num'))
    print("уровни рук:", {k: v[0] for k, v in hand_levels(gs).items()})

if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print("ФАТАЛ:", type(e).__name__, e)
        sys.exit(1)