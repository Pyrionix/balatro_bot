# -*- coding: utf-8 -*-
"""Зонд 4: карты, требующие РУКУ, в SELECTING_HAND:
immolate, sigil, ouija, familiar, grim, incantation, seals, cryptid, strength, soul.
Плюс: добирает ли руку после уничтожения (familiar/immolate), что видит MCTS."""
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
        print(f"[пропуск] {key} нет: {keys}")
        return gs
    if gs['state'] != 'SELECTING_HAND':
        print(f"[пропуск] {key}: не SELECTING_HAND ({gs['state']})")
        return gs
    p = {'consumable': keys.index(key)}
    if targets is not None:
        p['cards'] = targets
    try:
        gs2 = call('use', p)
    except RuntimeError as e:
        print(f"[use] {key} {note}: ОШИБКА {e}")
        return gs
    print(f"[use] {key} {note}: OK | money={gs2.get('money')} "
          f"рука({len(cards_of(gs2.get('hand')))}): {hand_desc(gs2)} "
          f"| cons={cons_keys(gs2)}")
    return gs2

def main():
    gs = call('gamestate')
    # довести до SELECTING_HAND
    guard = 0
    while gs['state'] != 'SELECTING_HAND' and guard < 15:
        guard += 1
        st = gs['state']
        acted = False
        if st == 'SHOP':
            gs = call('next_round'); acted = True
        elif st == 'BLIND_SELECT':
            gs = call('select'); acted = True
        elif st == 'ROUND_EVAL':
            try: gs = call('cash_out'); acted = True
            except RuntimeError:
                try: gs = call('next_round'); acted = True
                except RuntimeError: pass
        if not acted:
            print("затык в", st); break
    print("состояние:", gs['state'], "ante", gs.get('ante_num'),
          "money", gs.get('money'))
    print("рука ДО:", hand_desc(gs))

    print("\n=== A. Immolate: $20, что с рукой? ===")
    gs = add_con('c_immolate', gs)
    gs = use_key('c_immolate', None, 'immolate', gs)

    print("\n=== B. Sigil: вся рука в 1 масть ===")
    gs = add_con('c_sigil', gs)
    gs = use_key('c_sigil', None, 'sigil', gs)

    print("\n=== C. Ouija: вся рука в 1 ранг ===")
    gs = add_con('c_ouija', gs)
    gs = use_key('c_ouija', None, 'ouija', gs)

    print("\n=== D. Familiar/Grim/Incantation: рука пополняется? ===")
    for k, note in [('c_familiar', 'familiar'), ('c_grim', 'grim'),
                    ('c_incantation', 'incantation')]:
        gs = add_con(k, gs)
        gs = use_key(k, None, note, gs)

    print("\n=== E. Seals + cryptid + strength ===")
    n = len(cards_of(gs.get('hand')))
    print("размер руки:", n)
    if n >= 3:
        gs = add_con('c_talisman', gs);  gs = use_key('c_talisman', [0], 'talisman', gs)
        gs = add_con('c_deja_vu', gs);   gs = use_key('c_deja_vu', [1], 'deja_vu', gs)
        gs = add_con('c_cryptid', gs);   gs = use_key('c_cryptid', [2], 'cryptid', gs)
        gs = add_con('c_strength', gs);  gs = use_key('c_strength', [0, 1], 'strength', gs)

    print("\n=== F. Soul (легендарный джокер) ===")
    print("джокеры ДО:", joker_keys(gs))
    gs = add_con('c_soul', gs)
    gs = use_key('c_soul', None, 'soul', gs)
    print("джокеры ПОСЛЕ:", joker_keys(gs))

    print("\n=== G. Hand size после всех опытов ===")
    lim = (gs.get('hand') or {}).get('limit')
    print("hand.limit:", lim, "карт в руке:", len(cards_of(gs.get('hand'))))

    print("\nИТОГ:", gs['state'], "money", gs.get('money'))

if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print("ФАТАЛ:", type(e).__name__, e)
        sys.exit(1)