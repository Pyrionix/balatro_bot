# -*- coding: utf-8 -*-
"""Экспериментальный зонд: как работают модифицирующие карты (таро/спектральные).
Проверки:
  1. В каких состояниях доступен `add` для консьюмаблов.
  2. Можно ли `use` с целями (cards) во время рана (SELECTING_HAND) и в магазине.
  3. Эффекты безцелых: black_hole (уровни рук), immolate ($, колода), fool, emperor.
  4. Эффекты целевых: lovers/star/death/empress/hanged_man.
Только для экспериментов — на живой игре, серию не трогает.
"""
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
        items = sorted(h.items(), key=lambda kv: kv[1].get('order', 0))
    else:
        items = [(str(i), x) for i, x in enumerate(h)]
    return {k: v.get('level') for k, v in items if isinstance(v, dict)}

def suit_counts(keys):
    from collections import Counter
    return dict(Counter(k.split('_')[0] for k in keys if '_' in k))

def enh_desc(gs):
    out = []
    for c in cards_of(gs.get('hand')):
        m = c.get('modifier') or {}
        if m.get('enhancement'):
            out.append(c.get('key') + '=' + m['enhancement'])
    return out

def show(tag, gs):
    print(f"--- {tag}: state={gs['state']} money={gs.get('money')} "
          f"cons={cons_keys(gs)} hand={hand_desc(gs)} enh={enh_desc(gs)}")

def try_add(key, gs_state):
    try:
        gs = call('add', {'key': key})
        print(f"[add] {key} в {gs_state}: OK -> cons={cons_keys(gs)}")
        return gs
    except RuntimeError as e:
        print(f"[add] {key} в {gs_state}: ОШИБКА {e}")
        return None

def try_use(idx, targets, tag):
    p = {'consumable': idx}
    if targets is not None:
        p['cards'] = targets
    try:
        gs = call('use', p)
        print(f"[use] {tag} targets={targets}: OK")
        return gs
    except RuntimeError as e:
        print(f"[use] {tag} targets={targets}: ОШИБКА {e}")
        return None

def free_slots(gs):
    lim = (gs.get('consumables') or {}).get('limit', 2) or 2
    while len(cards_of(gs.get('consumables'))) >= lim:
        gs = call('sell', {'consumable': 0})
        print(f"[sell] освободили слот консьюмбла")
    return gs

def main():
    print("=== 1. Меню и старт рана ===")
    gs = call('gamestate')
    if gs['state'] != 'MENU':
        gs = call('menu')
    gs = call('start', {'deck': 'RED', 'stake': 'WHITE', 'seed': 'EXPCARD1'})
    print("после start:", gs['state'], "ante", gs.get('ante_num'),
          "money", gs.get('money'))
    show('старт', gs)

    print("\n=== 2. add консьюмабла в каком состоянии работает? ===")
    st = gs['state']
    gs2 = try_add('c_lovers', st)
    if gs2:
        gs = gs2
    # если BLIND_SELECT не даёт — проба в раунде и магазине позже

    print("\n=== 3. Выбираем blind и пробуем целевые use в руке ===")
    if gs['state'] in ('BLIND_SELECT', 'SELECTING_HAND'):
        try:
            gs = call('select')
        except RuntimeError as e:
            print("select:", e)
    print("состояние:", gs['state'], "рука:", hand_desc(gs))

    # добавимlove-если не получилось раньше
    if 'c_lovers' not in cons_keys(gs):
        gs2 = try_add('c_lovers', gs['state'])
        if gs2:
            gs = gs2
    # если и тут нельзя — пропустим целевую пробу
    keys = cons_keys(gs)
    if 'c_lovers' in keys:
        lv_before = hand_levels(gs)
        show('до lovers', gs)
        gs2 = try_use(keys.index('c_lovers'), [0], 'lovers(1 карта->wild)')
        if gs2:
            gs = gs2
            show('после lovers', gs)
        enh = enh_desc(gs)
        print("enhancements после lovers:", enh)
    else:
        print("!!! c_lovers недоступен ни в одном состоянии — add ограничен")

    print("\n=== 4. Целевые use: star/death/hanged_man ===")
    for key, tg, note in [
            ('c_star', [0, 1, 2], '3 карты -> бубны'),
            ('c_death', [0, 1], 'копия карты 0 в карту 1'),
            ('c_hanged_man', [7, 6], 'уничтожить 2 карты (истончение)')]:
        if key not in cons_keys(gs):
            g2 = try_add(key, gs['state'])
            if g2:
                gs = free_slots(g2) if len(cards_of(gs.get('consumables'))) >= (gs.get('consumables') or {}).get('limit', 2) else g2
        keys = cons_keys(gs)
        if key in keys and gs['state'] == 'SELECTING_HAND':
            n_hand = len(cards_of(gs.get('hand')))
            tg = [i for i in tg if i < n_hand]
            before = hand_desc(gs)
            gs2 = try_use(keys.index(key), tg, note)
            if gs2:
                gs = gs2
                print("рука было:", before)
                show('после ' + key, gs)
                print("масти в руке:", suit_counts([c.get('key') for c in cards_of(gs.get('hand'))]))

    print("\n=== 5. Безцелые: black_hole (уровни рук) ===")
    if 'c_black_hole' not in cons_keys(gs):
        try_add('c_black_hole', gs['state'])
    keys = cons_keys(gs)
    if 'c_black_hole' in keys:
        lv_before = hand_levels(gs)
        gs2 = try_use(keys.index('c_black_hole'), None, 'black_hole(+1 ур всем рукам)')
        if gs2:
            gs = gs2
            lv_after = hand_levels(gs)
            diff = {k: (lv_before.get(k), lv_after.get(k))
                    for k in lv_after if lv_before.get(k) != lv_after.get(k)}
            print("изменение уровней рук:", diff)

    print("\n=== 6. Завершаем blind -> магазин: безцелые таро ===")
    # играем до конца blind (авто: жмём play пока можно), затем cash_out
    guard = 0
    while gs['state'] == 'SELECTING_HAND' and guard < 30:
        guard += 1
        try:
            gs = call('play', {'cards': [0, 1, 2, 3, 4]})
        except RuntimeError:
            try:
                gs = call('discard', {'cards': [0, 1]})
            except RuntimeError:
                break
    print("после игры:", gs['state'])
    if gs['state'] == 'CASH_OUT' or gs['state'] == 'ROUND_SUMMARY':
        try:
            gs = call('cash_out')
        except RuntimeError as e:
            print('cash_out:', e)
    print("состояние:", gs['state'])
    if gs['state'] != 'SHOP':
        # попробуем next_round
        try:
            gs = call('next_round')
        except RuntimeError as e:
            print('next_round:', e)
    print("состояние:", gs['state'])

    if gs['state'] == 'SHOP':
        print("\n=== 7. Магазин: immolate / sigil / fool ===")
        money0 = gs.get('money')
        for key, note in [('c_immolate', '$20 + сжечь 5 карт руки'),
                          ('c_sigil', 'вся рука -> 1 масть'),
                          ('c_fool', 'копия последней таро/планеты')]:
            if key not in cons_keys(gs):
                try_add(key, 'SHOP')
            keys = cons_keys(gs)
            if key in keys:
                lv_b = hand_levels(gs)
                gs2 = try_use(keys.index(key), None, note)
                if gs2:
                    gs = gs2
                    lv_a = hand_levels(gs)
                    lvdiff = {k: (lv_b.get(k), lv_a.get(k)) for k in lv_a
                              if lv_b.get(k) != lv_a.get(k)}
                    print(f"после {key}: money {money0}->{gs.get('money')}, "
                          f"уровни рук Δ={lvdiff}, cons={cons_keys(gs)}")
                    money0 = gs.get('money')

    print("\n=== ИТОГ ЗОНДА ===")
    print("состояние в конце:", gs['state'])

if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        print("ФАТАЛ:", type(e).__name__, e)
        sys.exit(1)