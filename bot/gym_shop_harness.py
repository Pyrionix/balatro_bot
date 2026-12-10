# -*- coding: utf-8 -*-
"""
gym_shop_harness.py — Balatro-Gym как массовый стенд для обучения магазина.

Идея (юзер 10.12): MCTS останется задачей расчёта комбинаций; политику
магазина учит/оптимизируем на быстрых симуляциях Balatro-Gym (Lua-движок,
~92k расчётов/сек, 1:1 верификация против реального Balatro).

Здесь:
  * snapshot(env)        — состояние Lua-движка в Python-словарь;
  * shop_policy(snap, P) — ПАРАМЕТРИЗОВАННАЯ политика магазина (учим P);
  * play_policy(snap)    — базовая игра (перебор подмножеств + score_play
                           из balatro_bot), позже заменяется на MCTS;
  * run_episode(seed, P) — один ран; метрики: ante, победа, очки;
  * CLI: smoke / bench / tune.

Ограничения движка (важно для честных выводов):
  * магазин ОДИН раз за анту (после босса), не после каждого блайнда;
  * из паков select_pack забирает только джокеры (таро/планеты не забрать);
  * бустер покупается только boosters[1] (SHOP_ACTION 3).

Запуск:
  py bot/gym_shop_harness.py smoke            # 5 ранов, проверка живости
  py bot/gym_shop_harness.py bench --seeds 100
  py bot/gym_shop_harness.py tune --seeds 60 --rounds 20
"""
from __future__ import annotations

import argparse
import itertools
import json
import os
import random
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
_GYM = os.path.normpath(os.path.join(_HERE, '..', 'third_party', 'Balatro-Gym'))
if _GYM not in sys.path:
    sys.path.insert(0, _GYM)

import balatro_gym  # noqa: E402
import shop as sh   # noqa: E402
from balatro_bot import Card, score_play  # noqa: E402

SIM = balatro_gym._get_lua()

# БАГ Balatro-Gym: src/12_env.lua вызывает Sim.Tag.trigger, которого не
# существует (реальный API — Sim.Tag.apply(state, context_type, ctx)).
# Чиним рантайм-shim'ом, файлы трогаем не трогаем.
if SIM.Tag.trigger is None:
    balatro_gym._LUA_RUNTIME.execute(
        'function Sim.Tag.trigger(state, ctx)\n'
        '    if not ctx then return nil end\n'
        '    return Sim.Tag.apply(state, ctx.type, ctx)\n'
        'end\n')
# БАГ #2: src/12_env.lua вызывает Sim.Blind.get_def (не существует).
# ctx.blind никто из джокеров не читает — возвращаем заглушку.
if SIM.Blind.get_def is None:
    balatro_gym._LUA_RUNTIME.execute(
        'function Sim.Blind.get_def(state, btype)\n'
        '    return { type = btype }\n'
        'end\n')
# БАГ #3: Riff-raff / rare-tag вызывают Sim.CardFactory.get_joker_pool(st,
# rarity) — функции нет; есть get_current_pool. Шим поверх JOKER_RARITY_POOLS.
if SIM.CardFactory.get_joker_pool is None:
    balatro_gym._LUA_RUNTIME.execute(
        'function Sim.CardFactory.get_joker_pool(st, rarity)\n'
        '    return Sim.JOKER_RARITY_POOLS[rarity] or {}\n'
        'end\n')
E = SIM.ENUMS
PH = {k: int(PHASE) for k, PHASE in (
    ('SELECT', E.PHASE.SELECTING_HAND), ('SHOP', E.PHASE.SHOP),
    ('PACK', E.PHASE.PACK_OPEN), ('BLIND', E.PHASE.BLIND_SELECT),
    ('OVER', E.PHASE.GAME_OVER), ('WIN', E.PHASE.WIN))}
A = {k: int(v) for k, v in (
    ('SELECT', E.ACTION.SELECT_CARDS), ('PLAY', E.ACTION.PLAY_DISCARD),
    ('SHOP', E.ACTION.SHOP_ACTION), ('USE', E.ACTION.USE_CONSUMABLE),
    ('PHASE', E.ACTION.PHASE_ACTION))}

# suit: gym number -> Our suit character
SUIT_NUM = {1: '♠', 2: '♥', 3: '♣', 4: '♦'}
# enhancement: gym number -> bot enh string
ENH_NUM = {1: 'bonus', 2: 'mult', 3: 'wild', 4: 'glass',
           5: 'steel', 6: 'stone', 7: 'gold', 8: 'lucky'}
# HAND_TYPE enum value -> bot hand name
HAND_NAME = {12: 'High Card', 11: 'Pair', 10: 'Two Pair',
             9: 'Three of a Kind', 8: 'Straight', 7: 'Flush',
             6: 'Full House', 5: 'Four of a Kind',
             4: 'Straight Flush', 3: 'Five of a Kind'}

# suit tarot (our strategy) + deck-changing keys
SUIT_TAROT = {'c_star': '♠', 'c_moon': '♣', 'c_sun': '♥', 'c_world': '♠'}
PLANET_KEYS = {f'c_{p}' for p in
               ('mercury', 'venus', 'earth', 'mars', 'jupiter', 'saturn',
                'uranus', 'neptune', 'pluto', 'planet_x', 'ceres')}


def _key_of(table_by_id, cid):
    d = table_by_id[int(cid)]
    return str(d.key) if d is not None else '?'


# ---------------------------------------------------------------------------
# snapshot
# ---------------------------------------------------------------------------

def _pairs(t):
    """lupa-итерация по ЗНАЧЕНИЯМ таблицы (для массивов 1..n)."""
    if not t:
        return []
    try:
        return [v for _, v in t.items()]
    except Exception:
        try:
            return [t[k] for k in t.keys()]
        except Exception:
            return []


def snapshot(env):
    s = env._lua_state
    snap = {
        'phase': int(s.phase), 'ante': int(s.ante), 'round': int(s.round),
        'dollars': int(s.dollars), 'chips': int(s.chips),
        'blind_chips': int(s.blind_chips),
        'hands_left': int(s.hands_left), 'discards_left': int(s.discards_left),
        'blind_type': str(s.blind_type),
        'beaten': bool(s.blind_beaten),
        'boss_suit': (SUIT_NUM[int(s._boss_debuff_suit)]
                      if s._boss_debuff_suit else None),
        'jokers': [_key_of(SIM._JOKER_BY_ID, j.id) for j in _pairs(s.jokers)],
        'cons': [_key_of(SIM._CONS_BY_ID, c.id) for c in _pairs(s.consumables)],
        'levels': {},
        'hand': [],
        'deck': [],
        'shop': None,
        'pack': None,
    }
    for c in _pairs(s.deck):
        snap['deck'].append(Card(int(c.rank), SUIT_NUM[int(c.suit)],
                                 enh=ENH_NUM.get(int(c.enhancement or 0))))
    for i in range(1, 13):
        v = s.hand_levels[i]
        name = HAND_NAME.get(i)
        if name:
            # движок отдаёт 0/nil для не-качанных рук; MCTS ждёт уровень >= 1
            snap['levels'][name] = max(1, int(v or 0))
    for c in _pairs(s.hand):
        snap['hand'].append(Card(int(c.rank), SUIT_NUM[int(c.suit)],
                                 enh=ENH_NUM.get(int(c.enhancement or 0))))
    if s.shop is not None:
        shop = s.shop
        items = []
        # ОСТОРОЖНО: shop.items — конфликт имени с методом .items() у lupa,
        # только скобочный доступ!
        for i, it in enumerate(_pairs(shop['items']), start=1):
            if str(it.type) == 'joker':
                items.append({'kind': 'joker', 'idx': i,
                              'slot': int(it.slot),
                              'key': _key_of(SIM._JOKER_BY_ID, it.joker_id),
                              'cost': int(it.cost)})
            else:
                items.append({'kind': 'cons', 'idx': i,
                              'slot': int(it.slot),
                              'key': _key_of(SIM._CONS_BY_ID, it.cons_id),
                              'card_type': str(it.card_type),
                              'cost': int(it.cost)})
        boosters = []
        for b in _pairs(shop.boosters):
            boosters.append({'pack': str(b.pack_type), 'cost': int(b.cost)})
        snap['shop'] = {
            'items': items, 'boosters': boosters,
            'voucher': str(shop.voucher) if shop.voucher else None,
            'reroll_cost': int(SIM.Shop.calculate_reroll_cost(s)),
        }
    if getattr(s, 'pack_cards', None):
        cards = []
        for c in _pairs(s.pack_cards):
            jdef = SIM._JOKER_BY_ID[c.id]
            cdef = SIM._CONS_BY_ID[c.id]
            cards.append({'joker': str(jdef.key) if jdef else None,
                          'cons': str(cdef.key) if cdef else None})
        snap['pack'] = cards
    return snap


# ---------------------------------------------------------------------------
# shop policy (parameterised — this is what we optimise)
# ---------------------------------------------------------------------------

DEFAULT_P = {
    'reserve': 4,            # minimum cash to keep after purchases
    'planet_eff': 0,         # buy planets if eff >= planet_eff (0 = any)
    'tarot': True,           # buy suit tarots / chariot / sigil
    'joker_eff': 5,          # buy jokers with evaluate_card eff >= this
    'booster': True,         # buy boosters[1] if affordable
    'booster_max': 8,        # max booster cost
    'voucher_eff': 7,        # buy voucher if eff >= this
    'reroll_money': 30,      # reroll only if dollars >= this
    'reroll_max_cost': 5,    # and reroll cost <= this
    'interest': True,        # keep $ for interest up to cap while poor
}


def shop_actions(snap, P):
    """Return the LIST of (atype, value) actions to perform in the shop,
    in order. Caller executes them one by one (state changes between)."""
    acts = []
    shop = snap['shop']
    if not shop:
        return acts
    dollars = snap['dollars']

    def _spend(cost):
        return dollars - cost >= P['reserve']

    # 1) планеты первыми (ядро флеш-стратегии), затем suit-таро/chariot/sigil.
    #    Возвращаем маркер ('buy_cons', idx): SHOP_ACTION 4 в движке сломан
    #    (buy_consumable вызывается без индекса) — покупаем напрямую через Lua.
    for it in shop['items']:
        if it['kind'] != 'cons':
            continue
        key = it['key']
        if key in PLANET_KEYS or (P['tarot'] and (
                key in ('c_chariot', 'c_sigil') or key in SUIT_TAROT)):
            if _spend(it['cost']) and len(snap['cons']) < 2:
                acts.append(('buy_cons', it['idx']))
                dollars -= it['cost']
    # 3) jokers by evaluate_card eff
    jokers = [it for it in shop['items'] if it['kind'] == 'joker']
    for it in sorted(jokers, key=lambda x: -x['cost']):
        ev = sh.evaluate_card({'key': it['key']},
                              owned_keys=snap['jokers'])
        eff = ev[0] if ev else 0
        if eff >= P['joker_eff'] and _spend(it['cost']) \
                and len(snap['jokers']) < 5:
            acts.append((A['SHOP'], 1 if it['slot'] == 1 else 2))
            dollars -= it['cost']
    # 4) booster[1]
    if P['booster'] and shop['boosters']:
        b = shop['boosters'][0]
        if b['cost'] <= P['booster_max'] and _spend(b['cost']):
            acts.append((A['SHOP'], 3))
            dollars -= b['cost']
    # 5) voucher
    v = shop.get('voucher')
    if v and v in sh.VOUCHERS and sh.VOUCHERS[v][1] >= P['voucher_eff']:
        # NOTE: env has no voucher purchase action — skipped for now.
        pass
    # 6) reroll: если покупать нечего и денег много — крутим (правило юзера:
    #    порог reroll_money, обычно >= 30; движок сам отклонит нехватку денег).
    #    Маркер (A['SHOP'], 0): после reroll план пересчитается на новом магазине;
    #    повторный reroll гасится blocked-фильтром в run_episode.
    if P.get('reroll_money') and dollars >= P['reroll_money'] and not acts:
        acts.append((A['SHOP'], 0))
    return acts


# ---------------------------------------------------------------------------
# play policy
# ---------------------------------------------------------------------------

def _best_play(snap):
    hand = snap['hand']
    best, best_i = None, None
    n = len(hand)
    if n == 0:
        return None, None
    sizes = [5, 4, 3, 2, 1]
    for k in sizes:
        if k > n:
            continue
        for idxs in itertools.combinations(range(n), k):
            try:
                sc, *_ = score_play(hand, list(idxs), snap['jokers'],
                                    levels=snap['levels'],
                                    deck=snap.get('deck'),
                                    hands_left=snap['hands_left'],
                                    deb=(frozenset([snap['boss_suit']])
                                         if snap.get('boss_suit')
                                         else frozenset()))
            except Exception:
                continue
            if best is None or sc > best:
                best, best_i = sc, idxs
        break  # best-size subsets are enough for the baseline
    return best, best_i


def _joker_map():
    """gym-ключ джокера -> имя бота (JOKER_MAP живёт в bot_live_flush)."""
    global _JOKER_MAP
    if _JOKER_MAP is None:
        try:
            from bot_live_flush import JOKER_MAP as _m
            _JOKER_MAP = dict(_m)
        except Exception:
            _JOKER_MAP = {}
    return _JOKER_MAP


_JOKER_MAP = None


def make_state(snap):
    """bb.State из снапшота (для choose_action / greedy_rollout)."""
    import balatro_bot as bb
    jm = _joker_map()
    s = bb.State.__new__(bb.State)
    hand = list(snap['hand'])
    # Реальный остаток колоды из движка; если пуст — синтетический фолбэк
    # (пустая колода зацикливает роллауты).
    deck = [bb.Card(c.rank, c.suit, enh=c.enh) for c in snap.get('deck', [])]
    if not deck:
        in_hand = {(c.rank, c.suit) for c in hand}
        deck = [bb.Card(r, su) for su in '♠♥♦♣' for r in range(2, 15)
                if (r, su) not in in_hand]
    s.deck, s.hand = deck, hand
    s.target = max(1, snap['blind_chips'] - snap['chips'])
    s.hands_left = snap['hands_left']
    s.discards_left = snap['discards_left']
    s.discards_total = snap['discards_left']
    s.jokers = [jm.get(k, k) for k in snap['jokers']]
    s.levels = dict(snap['levels'])
    s.score = 0
    s.boss_suits = frozenset([snap['boss_suit']]) if snap.get('boss_suit') else frozenset()
    s.boss_cards = frozenset()
    s.no_repeat = False
    s.played_types = frozenset()
    s.mouth_type = None
    s.arm_active = False
    s.round_counts = {}
    return s


def play_action(snap, mcts_iters=250):
    """Гибрид: если лучшая рука сразу берёт цель — играем без MCTS (быстро);
    иначе (нужен сброс) — MCTS из balatro_bot с урезанным числом итераций."""
    import balatro_bot as bb
    need = snap['blind_chips'] - snap['chips']
    score, idxs = _best_play(snap)
    if idxs is not None and score >= need:
        mask = sum(1 << i for i in idxs)
        return (A['PLAY'], 1), mask
    s = make_state(snap)
    act = None
    try:
        # как лайв-бот: depth_limit=2, непрерывная награда (value=True)
        act, _ = bb.choose_action(s, iterations=mcts_iters,
                                  depth_limit=2, value=True)
    except Exception:
        act = None
    if act and act[0] in ('play', 'discard') and act[1]:
        av = 1 if act[0] == 'play' else 2
        mask = sum(1 << i for i in act[1])
        return (A['PLAY'], av), mask
    # фолбэк: простая эвристика
    if idxs is None:
        return (A['PHASE'], 0)
    if snap['discards_left'] <= 0:
        mask = sum(1 << i for i in idxs)
        return (A['PLAY'], 1), mask
    junk = [i for i in range(len(snap['hand'])) if i not in idxs]
    if junk:
        mask = sum(1 << i for i in junk[:5])
        return (A['PLAY'], 2), mask
    mask = sum(1 << i for i in idxs)
    return (A['PLAY'], 1), mask


# ---------------------------------------------------------------------------
# episode
# ---------------------------------------------------------------------------

def run_episode(seed, P, max_steps=8000, use_cons_planets=True):
    env = balatro_gym.BalatroEnv()
    env.reset(seed=str(seed))
    steps = 0
    prev_phase = None
    blocked = set()      # неудачные действия — не повторяем в этом же визите
    done = False
    last_sig = None
    stuck = 0
    last_act = None

    def st(act):
        nonlocal done, last_act
        last_act = act
        r = env.step(act)
        if len(r) > 2 and r[2]:
            done = True

    while steps < max_steps:
        steps += 1
        snap = snapshot(env)
        ph = snap['phase']
        if ph != prev_phase:
            prev_phase, blocked = ph, set()
        # детектор зацикливания: одинаковое состояние 60 шагов подряд — стоп
        sig = (ph, snap['ante'], snap['blind_type'], snap['chips'],
               snap['hands_left'], snap['discards_left'], snap['dollars'],
               tuple(snap['jokers']), tuple(snap['cons']))
        if sig == last_sig:
            stuck += 1
            if stuck >= 60:
                return {'seed': seed, 'won': False, 'ante': snap['ante'],
                        'chips': snap['chips'], 'blind': snap['blind_chips'],
                        'dollars': snap['dollars'],
                        'stuck': f'phase={ph} blind={snap["blind_type"]} '
                                 f'hands={snap["hands_left"]} '
                                 f'discards={snap["discards_left"]} '
                                 f'last_act={last_act} blocked={sorted(blocked)} '
                                 f'shop={snap["shop"] is not None}',
                        'jokers': snap['jokers']}
        else:
            last_sig, stuck = sig, 0
        if os.environ.get('GYM_DEBUG') and stuck >= 5:
            print('DBG', seed, 'stuck', stuck, 'ph', ph, 'last_act', last_act,
                  'blocked', sorted(blocked), flush=True)
        if ph in (PH['OVER'], PH['WIN']) or (done and ph != PH['WIN']):
            won = ph == PH['WIN']
            return {'seed': seed, 'won': won, 'ante': snap['ante'],
                    'chips': snap['chips'], 'blind': snap['blind_chips'],
                    'dollars': snap['dollars'], 'jokers': snap['jokers']}
        try:
            if ph == PH['SHOP']:
                if os.environ.get('GYM_DEBUG') and stuck >= 3:
                    print('DBG shop', seed, 'PH_SHOP', PH['SHOP'], 'ph', ph,
                          'cons', snap['cons'],
                          'acts', shop_actions(snap, P),
                          'blocked', sorted(blocked), flush=True)
                # сначала используем имеющиеся планеты
                did = False
                if use_cons_planets:
                    for ci, key in enumerate(snap['cons']):
                        if key in PLANET_KEYS and ('use', ci) not in blocked:
                            before_cons = snap['cons']
                            st((A['USE'], ci + 1))
                            if snapshot(env)['cons'] == before_cons:
                                blocked.add(('use', ci))  # не сработало
                            did = True
                            break
                if not did:
                    acts = [(k, a) for k, a in shop_actions(snap, P)
                            if (k, a) not in blocked]
                    if acts:
                        kind, arg = acts[0]
                        s = env._lua_state
                        if kind == 'buy_cons':
                            if not SIM.Shop.buy_consumable(s, arg):
                                blocked.add(('buy_cons', arg))
                        else:
                            # kind — уже atype движка (A['SHOP']); единый repr
                            # для blocked (иначе фильтр никогда не срабатывает)
                            before = s.dollars
                            st((kind, arg))
                            if s.dollars == before and s.phase == PH['SHOP']:
                                blocked.add((kind, arg))
                        continue
                # больше покупок нет — закрываем магазин
                st((A['PHASE'], 0))
                continue
            if ph == PH['PACK']:
                # only jokers can be picked; take first joker card if any
                picked = False
                if snap['pack']:
                    for i, pc in enumerate(snap['pack']):
                        if pc['joker'] and len(snap['jokers']) < 5:
                            st((A['SELECT'], 1 << i))
                            picked = True
                            break
                if not picked:
                    st((A['PHASE'], 0))
                continue
            if ph == PH['BLIND']:
                # в этом движке блайнд-селект авто-стартует PHASE_ACTION 3
                st((A['PHASE'], 3))
                continue
            if ph == PH['SELECT']:
                # блайнд побит — продвигаемся к следующему (или в магазин)
                if snap['beaten']:
                    st((A['PHASE'], 3))
                    continue
            # SELECTING_HAND
            act = play_action(snap, P.get('mcts_iters', 250))
            if isinstance(act, tuple):
                (at, av), mask = act
                if av == 1 or av == 2:
                    st((A['SELECT'], mask))
                st((at, av))
            else:
                st(act)
        except Exception as ex:  # pragma: no cover
            return {'seed': seed, 'won': False, 'ante': snap['ante'],
                    'chips': snap['chips'], 'blind': snap['blind_chips'],
                    'error': str(ex)}
    return {'seed': seed, 'won': False, 'ante': snapshot(env)['ante'],
            'chips': snapshot(env)['chips'],
            'blind': snapshot(env)['blind_chips'], 'timeout': True}


# ---------------------------------------------------------------------------
# bench / tune
# ---------------------------------------------------------------------------

def _worker(args):
    seed, P = args
    try:
        return run_episode(seed, P)
    except Exception as ex:  # pragma: no cover
        return {'seed': seed, 'won': False, 'ante': -1,
                'error': repr(ex)}


def bench(seeds, P, verbose=False, workers=None):
    seeds = list(seeds)
    if workers is None:
        workers = min(8, max(1, (os.cpu_count() or 4) // 2))
    if workers > 1 and len(seeds) > 1:
        import multiprocessing as mp
        with mp.Pool(workers) as pool:
            res = pool.map(_worker, [(s, P) for s in seeds])
    else:
        res = [_worker((s, P)) for s in seeds]
    won = sum(1 for r in res if r.get('won'))
    antes = [r['ante'] for r in res]
    errs = [r for r in res if 'error' in r or 'timeout' in r or 'stuck' in r]
    if verbose:
        for r in res:
            print(r)
    return {'n': len(res), 'wins': won, 'avg_ante': sum(antes) / len(antes),
            'max_ante': max(antes), 'errors': len(errs), 'res': res}


def tune(seeds, rounds=10, seed0=0):
    """Random-restart coordinate search over DEFAULT_P knobs."""
    rng = random.Random(seed0)
    best_stats = None
    best_p = dict(DEFAULT_P)
    for rnd in range(rounds):
        p = dict(DEFAULT_P)
        # jitter
        p['reserve'] = rng.choice([0, 2, 4, 6, 10])
        p['joker_eff'] = rng.choice([3, 4, 5, 6, 7])
        p['reroll_money'] = rng.choice([0, 10, 20, 30, 50])
        p['booster_max'] = rng.choice([4, 6, 8, 10])
        p['voucher_eff'] = rng.choice([4, 6, 7])
        st = bench(seeds, p)
        key = (st['wins'], st['avg_ante'])
        print(f'round {rnd}: wins={st["wins"]} avg_ante={st["avg_ante"]:.2f} '
              f'max={st["max_ante"]} {p}')
        if best_stats is None or key > (best_stats['wins'],
                                        best_stats['avg_ante']):
            best_stats, best_p = st, p
    print('BEST:', best_stats['wins'], 'wins, avg',
          round(best_stats['avg_ante'], 2), best_p)
    return best_p, best_stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=('smoke', 'bench', 'tune'))
    ap.add_argument('--seeds', type=int, default=50)
    ap.add_argument('--rounds', type=int, default=10)
    ap.add_argument('--params', type=str, default='')
    ap.add_argument('--verbose', action='store_true')
    args = ap.parse_args()

    P = dict(DEFAULT_P)
    if args.params:
        P.update(json.loads(args.params))

    t0 = time.time()
    if args.cmd == 'smoke':
        for s in range(1, 6):
            r = run_episode(s, P)
            print(r)
    elif args.cmd == 'bench':
        st = bench(range(1, args.seeds + 1), P, verbose=args.verbose)
        print(json.dumps({k: v for k, v in st.items() if k != 'res'},
                         ensure_ascii=False, indent=1))
    else:
        tune(range(1, args.seeds + 1), rounds=args.rounds)
    print(f'elapsed {time.time() - t0:.1f}s')


if __name__ == '__main__':
    main()