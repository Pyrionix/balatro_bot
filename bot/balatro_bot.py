# -*- coding: utf-8 -*-
"""
Каркас Balatro-бота: симулятор ядра + MCTS поверх.

Архитектура:
  1. balatro_core  — карты, покерные руки, движок очков, жокеры (расширяемо)
  2. balatro_state — состояние раунда (рука, колода, цель, жетоны ходов)
  3. greedy        — быстрая эвристика: самый очковый ход (для rollouts)
  4. mcts          — поиск по деревьям действий поверх симулятора
"""
import math, random
from collections import Counter
from itertools import combinations

# ================= 1. ЯДРО: карты и правила =================

SUITS = ['♠', '♥', '♦', '♣']

class Card:
    # rank: 2..14 (11=J, 12=Q, 13=K, 14=A)
    # v15.3: enh — enhancement (нижний регистр: bonus/mult/wild/glass/steel/
    # stone/gold/lucky), ed — edition (foil/holo/polychrome). API мода отдаёт
    # их в card['modifier'] (gamestate.lua extract_card_modifier).
    def __init__(self, rank, suit, enh=None, ed=None):
        self.rank, self.suit = rank, suit
        self.enh, self.ed = enh, ed
    @property
    def chips(self):                      # ценность карты в фишках
        if self.enh == 'stone':           # stone: плоские 50, ранга нет
            return 50
        return 11 if self.rank == 14 else min(self.rank, 10)
    def __repr__(self):
        r = {11:'J',12:'Q',13:'K',14:'A'}.get(self.rank, str(self.rank))
        return f'{r}{self.suit}'

def make_deck(n=52, seed=None):
    rng = random.Random(seed)
    deck = [Card(r, s) for s in SUITS for r in range(2, 15)]
    rng.shuffle(deck)
    return deck[:n]

# Базовые значения рук Balatro: (название, фишки, множитель)
HANDS = {
    'High Card':       (5, 1),   'Pair':          (10, 2),
    'Two Pair':        (20, 2),  'Three of a Kind':(30, 3),
    'Straight':        (30, 4),  'Flush':         (35, 4),
    'Full House':      (40, 4),  'Four of a Kind':(60, 7),
    'Straight Flush':  (100, 8), 'Five of a Kind':(120, 12),
}

# Прирост руки ЗА УРОВЕНЬ планетой: (чипсы, мульти) — как PLANET_GAIN в shop.py.
# Без учёта уровней MCTS играл фулл-хаусы при Jupiter Lv5 вместо флешей!
HAND_GAIN = {'High Card': (10, 1), 'Pair': (15, 1), 'Two Pair': (20, 1),
             'Three of a Kind': (20, 2), 'Straight': (30, 3), 'Flush': (15, 2),
             'Full House': (25, 2), 'Four of a Kind': (30, 3),
             'Straight Flush': (40, 4), 'Five of a Kind': (35, 3)}

def hand_base(name, levels=None):
    """Базовые (чипсы, мульти) руки с учётом её уровня из run info."""
    chips, mult = HANDS[name]
    dc, dm = HAND_GAIN.get(name, (0, 0))
    lvl = ((levels or {}).get(name, 1) or 1) - 1
    return chips + dc * lvl, mult + dm * lvl

def classify(cards):
    """Определить покерную руку из 5 карт -> (название, [индексы计分 карт]).

    v15.3 — enhancers (персистентны до конца рана, модифицируют КОЛОДУ):
    wild = ЛЮБАЯ МАСТЬ (ранг фиксирован; правка юзера 10.12);
    stone = без ранга и масти, +50 фишек, всегда计分.
    """
    n = len(cards)
    wilds = [i for i, c in enumerate(cards) if c.enh == 'wild']
    stones = [i for i, c in enumerate(cards) if c.enh == 'stone']
    plain = [i for i, c in enumerate(cards)
             if c.enh not in ('wild', 'stone')]
    w, s = len(wilds), len(stones)
    if not w and not s:                   # обычный путь — байт-в-байт как раньше
        ranks = Counter(c.rank for c in cards)
        counts = sorted(ranks.values(), reverse=True)
        counts += [0] * (5 - len(counts))   # пэддинг: n<5 (колода иссякла) не должен ронять classify
        flush = n == 5 and len({c.suit for c in cards}) == 1
        uniq = sorted(ranks)
        # стрит (A может быть и старшим, и младшим)
        straight = n == 5 and len(set(uniq)) == 5 and (
            uniq[4] - uniq[0] == 4 or uniq == [2, 3, 4, 5, 14])
        if counts[0] == 5:                      return 'Five of a Kind', list(range(n))
        if straight and flush:                  return 'Straight Flush', list(range(n))
        if counts[0] == 4:                      return 'Four of a Kind', [i for i,c in enumerate(cards) if ranks[c.rank]==4]
        if counts[0] == 3 and counts[1] == 2:   return 'Full House', list(range(n))
        if flush:                               return 'Flush', list(range(n))
        if straight:                            return 'Straight', list(range(n))
        if counts[0] == 3:                      return 'Three of a Kind', [i for i,c in enumerate(cards) if ranks[c.rank]==3]
        if counts[0] == 2 and counts[1] == 2:   return 'Two Pair', [i for i,c in enumerate(cards) if ranks[c.rank]==2]
        if counts[0] == 2:                      return 'Pair', [i for i,c in enumerate(cards) if ranks[c.rank]==2]
        return 'High Card', [cards.index(max(cards, key=lambda c: c.rank))]

    # --- enhancer-путь ---
    def rank_name(counts):
        c = sorted(counts, reverse=True) + [0] * 5
        if c[0] == 5: return 'Five of a Kind'
        if c[0] == 4: return 'Four of a Kind'
        if c[0] == 3 and c[1] == 2: return 'Full House'
        if c[0] == 3: return 'Three of a Kind'
        if c[0] == 2 and c[1] == 2: return 'Two Pair'
        if c[0] == 2: return 'Pair'
        return 'High Card'

    base_ranks = Counter(cards[i].rank for i in plain + wilds)
    uniq = sorted(base_ranks)
    # флеш: у stone нет масти; WILD = ЛЮБАЯ МАСТЬ (правка юзера 10.12) —
    # каждая wild закрывает по одной «лишней» масти
    suits = {cards[i].suit for i in plain}
    flush = (n == 5 and not stones
             and (len(suits) <= 1 or w >= len(suits) - 1))
    # стрит: ранговая — wild НЕ заполняет ранги (её ранг фиксирован);
    # A может быть младшим; stone ранга не имеют
    straight = (n == 5 and not stones and len(uniq) == 5 and
                (uniq[4] - uniq[0] == 4 or uniq == [2, 3, 4, 5, 14]))

    # ранговая рука — напрямую по счётчикам (wild считается по своему рангу)
    cnt = dict(base_ranks)
    name = rank_name(cnt.values())
    brank = max(cnt, key=lambda r: (cnt[r], -r)) if cnt else None

    if straight and flush:
        name, scoring = 'Straight Flush', list(range(n))
    elif flush:
        name, scoring = 'Flush', list(range(n))
    elif straight:
        name, scoring = 'Straight', list(range(n))
    elif name in ('Pair', 'Two Pair', 'Three of a Kind', 'Full House',
                  'Four of a Kind', 'Five of a Kind'):
        if name == 'Two Pair':
            used = sorted([r for r, v in cnt.items() if v >= 2],
                          reverse=True)[:2]
        elif name == 'Full House':
            tri = sorted([r for r, v in cnt.items() if v >= 3], reverse=True)
            pr = sorted([r for r, v in cnt.items() if v == 2], reverse=True)
            used = tri[:1] + pr[:1]
        else:
            used = [brank] if brank is not None else []
        used_set = set(used)
        scoring = (stones
                   + [i for i in plain + wilds if cards[i].rank in used_set])
    else:                                # High Card (стрит/флеш не было)
        hi = max(plain + wilds, key=lambda i: cards[i].rank) \
            if (plain or wilds) else None
        scoring = stones + ([hi] if hi is not None else [])
    return name, scoring

# ================= 2. Жокеры (расширяемый реестр) =================
# Каждый жокер: fn(ctx) -> (chips, mult_delta). ctx — данные о руке.

class ctx_:  # контекст для подсчёта
    def __init__(self, hand, scoring):
        self.hand, self.scoring = hand, scoring      # вся рука /计分 карты
        # v15.3: stone-карты не имеют ранга и масти — в счётчики джокеров не
        # считаем (иначе «K»-stone давал бы Scholar/Smiley и т.п.)
        sc = [c for c in scoring if c.enh != 'stone']
        self.suits = Counter(c.suit for c in sc)
        self.ranks = Counter(c.rank for c in sc)
        self.counts = Counter(c.rank for c in hand   # все сыгранные ранги
                              if c.enh != 'stone')
        self.deck = []          # остаток колоды (для Blue Joker и пр.)
        self.discards_left = 0  # для Banner / Mystic Summit
        self.hands_left = 1     # для Acrobat
        self.hand_name = ''     # имя текущей руки (для Jolly/Droll/...)

FACE = (11, 12, 13, 14)   # J Q K A — «фигурки»

def _cnt_hand(c, *names):
    # Семантика «рука СОДЕРЖИТ X» (Balatro): каре содержит пару и тройку, но не
    # две пары; фулл-хаус — пару, две пары и тройку; стрит-флеш — стрит и флеш.
    # Иначе MCTS недооценивал каре/фулл-хаусы (Wily «не видел» в них тройку).
    cnts = sorted(c.counts.values(), reverse=True)
    for w in names:
        if w == 'Pair' and cnts[0] >= 2: return 1
        if w == 'Two Pair' and len(cnts) > 1 and cnts[1] >= 2: return 1
        if w == 'Three of a Kind' and cnts[0] >= 3: return 1
        if w == 'Straight' and c.hand_name in ('Straight', 'Straight Flush'): return 1
        if w == 'Flush' and c.hand_name in ('Flush', 'Straight Flush'): return 1
    return 0

JOKERS = {
    'Joker':         lambda c: (0, 4),               # +4 mult
    'Greedy Joker':  lambda c: (0, 3 * c.suits['♦']),# +3 mult за каждую ♦
    'Lusty Joker':   lambda c: (0, 3 * c.suits['♥']),
    'Wrathful Joker':lambda c: (0, 3 * c.suits['♠']),
    'Gluttonous Joker': lambda c: (0, 3 * c.suits['♣']),  # в игре опечатка gluttenous
    'Jolly Joker':   lambda c: (0, 8) if max(c.ranks.values(), default=0) >= 2 else (0, 0),
    'Zany Joker':    lambda c: (0, 12) if max(c.ranks.values(), default=0) >= 3 else (0, 0),
    # ВАЖНО: (0, 10) * n при n=0 даёт () — умножаем только скаляр!
    'Mad Joker':     lambda c: (0, 10 * _cnt_hand(c, 'Two Pair')),      # +10м две пары
    'Crazy Joker':   lambda c: (0, 12 * _cnt_hand(c, 'Straight')),      # +12м стрит
    'Droll Joker':   lambda c: (0, 10 * _cnt_hand(c, 'Flush')),         # +10м флеш
    'Sly Joker':     lambda c: (50 * _cnt_hand(c, 'Pair'), 0),          # +50ч пара
    'Wily Joker':    lambda c: (100 * _cnt_hand(c, 'Three of a Kind'), 0),
    'Clever Joker':  lambda c: (80 * _cnt_hand(c, 'Two Pair'), 0),
    'Devious Joker': lambda c: (100 * _cnt_hand(c, 'Straight'), 0),
    'Crafty Joker':  lambda c: (80 * _cnt_hand(c, 'Flush'), 0),
    'Mystic Summit': lambda c: (0, 15) if c.discards_left == 0 else (0, 0),
    'Gros Michel':   lambda c: (0, 15),              # +15м (иногда умирает)
    'Popcorn':       lambda c: (0, 20),              # +20м (таеет, но ранняя игра)
    'Ice Cream':     lambda c: (100, 0),             # +100ч (таеет)
    'Smiley':        lambda c: (0, 5 * sum(c.ranks[r] for r in FACE if r in c.ranks)),
    'Scary Face':    lambda c: (30 * sum(c.ranks[r] for r in FACE if r in c.ranks), 0),
    'Fibonacci':     lambda c: (0, 8 * sum(c.ranks[r] for r in (14, 2, 3, 5, 8)
                                           if r in c.ranks)),
    'Walkie Talkie': lambda c: (10 * (c.ranks[10] + c.ranks[4]),
                                4 * (c.ranks[10] + c.ranks[4])),
    'Arrowhead':     lambda c: (50 * c.suits['♠'], 0),
    'Onyx Agate':    lambda c: (0, 7 * c.suits['♣']),
    'Scholar':       lambda c: (20 * c.ranks[14], 4 * c.ranks[14]),   # за каждую A
    'Even Steven':   lambda c: (0, 4 * sum(v for r, v in c.ranks.items()
                                           if r <= 10 and r % 2 == 0)),
    'Odd Todd':      lambda c: (31 * sum(v for r, v in c.ranks.items()
                                         if r in (3, 5, 7, 9, 14)), 0),
    'Banner':        lambda c: (30 * c.discards_left, 0),  # +30ч за каждый сброс
    'Blue Joker':    lambda c: (0, len(c.deck or [])),     # +1 mult за карту в колоде
}

# Мультипликативные джокеры: fn(ctx) -> множитель итога.
def _dup(ctx_, k):
    return any(v >= k for v in ctx_.counts.values())

XMULTS = {
    'The Duo':       lambda c: 2 if _dup(c, 2) else 1,   # пара в руке -> x2
    'The Trio':      lambda c: 3 if _dup(c, 3) else 1,   # тройка -> x3
    'The Family':    lambda c: 4 if _dup(c, 3) else 1,   # семейство -> x4
    'The Order':     lambda c: 3 if _cnt_hand(c, 'Straight') else 1,   # стрит (вкл. стрит-флеш)
    'The Tribe':     lambda c: 2 if c.hand_name in ('Flush', 'Straight Flush') else 1,   # x2 флеш (вкл. стрит-флеш)
    'Blackboard':    lambda c: 3 if all(x.suit in '♠♣' for x in c.scoring) else 1,
    'Seeing Double': lambda c: 2 if (c.suits['♣'] and len(c.suits) > 1) else 1,
    'Triboulet':     lambda c: 2 ** (c.ranks[13] + c.ranks[12]),  # K/Q: x2 каждый
    'Photograph':    lambda c: 2 if any(r in FACE for r in c.ranks) else 1,
    'Acrobat':       lambda c: 3 if c.hands_left <= 1 else 1,  # последняя рука
    'Cavendish':     lambda c: 3,                        # x3 (иногда отключается)
    'Misprint':      lambda c: 1.5,                      # ожидание x0..x3 ~ x1.5
}

# Джокеры-«мастоды»: их масть — ценная, при сбросах бережём её
AFFINITY = {'Greedy Joker': '♦', 'Lusty Joker': '♥',
            'Wrathful Joker': '♠', 'Gluttonous Joker': '♣'}

def affinity_suits(joker_names):
    return {AFFINITY[j] for j in joker_names if j in AFFINITY}

def score_play(hand, idxs, joker_names, levels=None, deck=None, discards_left=0,
               hands_left=1, deb=None, debc=None):
    """Подсчёт очков за розыгрыш: (итог, имя руки, chips, mult).

    levels — уровни рук из run info (планеты), deck/discards_left/hands_left —
    для динамических джокеров (Blue Joker, Banner, Mystic Summit, Acrobat).
    xmult-джокеры перемножают.
    deb (v15.4v) — дебафнутые боссом масти: карты этой масти НЕ дают чипсов и
    эффектов (ран 914: The Window ♦ — MCTS играл D_A D_T, считая дамы计分).
    Тип руки определяется по-прежнему по всем картам (как в игре).
    debc (v15.4x) — дебафнутые КАРТЫ: set/tuple (rank, suit). The Pillar —
    «Cards played previously this Ante are debuffed» (ран 911 ante 6: ранее
    сыгранные ♠-контрибьюторы флеша гасли, MCTS об этом не знал).
    """
    cards = [hand[i] for i in idxs]
    name, scoring = classify(cards)
    chips, mult = hand_base(name, levels)
    chips += sum(cards[i].chips for i in scoring
                 if not (deb and cards[i].suit in deb)
                 and not (debc and (cards[i].rank, cards[i].suit) in debc))
    # фишки计分 карт
    # v15.3: enhancers и editions СЧИТЫВАЮТСЯ (персистентны до конца рана)
    mul = 1.0
    for i in scoring:
        c = cards[i]
        if (deb and c.suit in deb) or \
                (debc and (c.rank, c.suit) in debc):
            continue                               # дебафф: эффект гаснет
        if c.enh == 'bonus':       chips += 30       # +30 фишек
        elif c.enh == 'mult':      mult += 4         # +4 mult
        elif c.enh == 'glass':     mul *= 2          # x2 (риск 25%: игнорируем)
        elif c.enh == 'lucky':     mult += 4         # EV: 1/5 на +20 mult
        if c.ed == 'foil':         chips += 50
        elif c.ed == 'holo':       mult += 10
        elif c.ed == 'polychrome': mul *= 1.5
    c = ctx_(cards, [cards[i] for i in scoring])    # counts — по СЫГРАННЫМ, не по всей руке
    c.deck = deck or []
    c.discards_left = discards_left
    c.hands_left = hands_left
    c.hand_name = name
    for jn in joker_names:
        if jn in JOKERS:
            dc, dm = JOKERS[jn](c)
            chips += dc; mult += dm
    for jn in joker_names:
        if jn in XMULTS:
            mul *= XMULTS[jn](c)
    # ВАЖНО: очки = чипсы × mult × xmult. Баг: mult выпадал — MCTS сравнивал
    # руки только по чипсам и предпочитал «тройки с Wily» флешам и фулл-хаусам.
    return int(chips * mult * mul), name, chips, mult

# ================= 3. СОСТОЯНИЕ раунда =================

class State:
    def __init__(self, deck, hand_size=8, target=300, hands=4, discards=3,
                 jokers=('Joker',), levels=None):
        self.deck = list(deck)
        self.hand = [self.deck.pop() for _ in range(hand_size)]
        self.target, self.hands_left, self.discards_left = target, hands, discards
        self.discards_total = discards          # сколько сбросов было на раунд
        self.jokers = list(jokers)
        self.levels = levels or {}              # уровень каждой руки (планеты)
        self.score = 0
        self.boss_suits = frozenset()           # дебафф босса: масти «в отпад»
        self.boss_cards = frozenset()           # v15.4x: The Pillar — дебафнутые КАРТЫ (rank, suit)
        self.no_repeat = False                  # The Eye: руки-типы не повторять
        self.played_types = frozenset()         # типы рук, сыгранные в раунде
        self.mouth_type = None                  # The Mouth: единственный тип руки
        self.arm_active = False                 # v15.4y: The Arm — снижает уровень руки
        self.round_counts = {}                  # v15.4y: сколько раз тип руки сыгран в раунде

    def clone(self):
        s = State.__new__(State)
        s.deck, s.hand = list(self.deck), list(self.hand)
        s.target, s.hands_left, s.discards_left = self.target, self.hands_left, self.discards_left
        s.discards_total = getattr(self, 'discards_total', 3)
        s.jokers, s.score = list(self.jokers), self.score
        s.levels = getattr(self, 'levels', {})
        s.boss_suits = getattr(self, 'boss_suits', frozenset())
        s.boss_cards = getattr(self, 'boss_cards', frozenset())
        s.no_repeat = getattr(self, 'no_repeat', False)
        s.played_types = getattr(self, 'played_types', frozenset())
        s.mouth_type = getattr(self, 'mouth_type', None)
        s.arm_active = getattr(self, 'arm_active', False)
        s.round_counts = dict(getattr(self, 'round_counts', {}))
        return s

    def apply(self, action):
        """action = ('play', idxs) | ('discard', idxs) -> (новое состояние, gained)"""
        s = self.clone()
        kind, idxs = action
        if kind == 'play':
            if getattr(s, 'arm_active', False):
                # v15.4y The Arm: каждый ПОВТОРНЫЙ тип руки в раунде скорится
                # на сниженный уровень (уровень не падает ниже 1)
                lv = {k: max(1, v - s.round_counts.get(k, 0))
                      for k, v in s.levels.items()}
            else:
                lv = s.levels
            gained, name, *_ = score_play(s.hand, idxs, s.jokers, lv,
                                        s.deck, s.discards_left, s.hands_left,
                                        deb=getattr(s, 'boss_suits', frozenset()),
                                        debc=getattr(s, 'boss_cards', frozenset()))
            s.score += gained
            s.hands_left -= 1
            if getattr(s, 'arm_active', False) and name:
                s.round_counts = dict(s.round_counts)
                s.round_counts[name] = s.round_counts.get(name, 0) + 1
            if getattr(s, 'no_repeat', False) and name:
                # The Eye (правило юзера 09.12): тип руки закрыт на весь раунд
                s.played_types = s.played_types | {name}
        else:
            s.discards_left -= 1
            gained = 0
        for i in sorted(idxs, reverse=True):
            card = s.hand.pop(i)
            if kind == 'play':
                pass                                  # сыгранные карты уходят
            else:
                pass                                  # сброшенные уходят в discard-
                                                      # кучу и НЕ возвращаются в
                                                      # колоду (в рамках блайнда
                                                      # тасовки кучи не бывает)
        while len(s.hand) < 8 and s.deck:             # добор до 8 карт
            s.hand.append(s.deck.pop())
        return s, gained

    def done(self):
        return self.score >= self.target or self.hands_left <= 0

# ================= 4. Greedy-эвристика (для rollouts) =================

def all_plays(hand):
    n = len(hand)
    if n < 5:                       # колода иссякла: играем чем есть (до 5)
        return [('play', list(range(n)))]
    return [('play', list(c)) for c in combinations(range(n), 5)]

def best_play(state):
    """Самый очковый ход из текущей руки."""
    return max(all_plays(state.hand),
               key=lambda a: score_play(state.hand, a[1], state.jokers,
                                        getattr(state, 'levels', {}),
                                        state.deck, state.discards_left,
                                        state.hands_left,
                                        deb=getattr(state, 'boss_suits',
                                                    frozenset()),
                                                    debc=getattr(state, 'boss_cards',
                                                                           frozenset()))[0])

# Ранги, которые «баффает» джокер ПРИ ИГРЕ: при сбросах их бережём, чтобы
# потом сыграть пару/тройку с ними и получить эффект джокера (урок рана 402:
# бот купил Walkie Talkie и сразу сбросил 4 и 10 — баффнутые карты).
JOKER_KEEP_RANKS = {
    'Walkie Talkie': (10, 4),           # +10ч+4м за каждую计分 10/4
    'Fibonacci':     (14, 2, 3, 5, 8),  # +8м за A,2,3,5,8
    'Even Steven':   (10, 8, 6, 4, 2),  # +4м за чётные
    'Odd Todd':      (14, 9, 7, 5, 3),  # +31ч за нечётные
    'Scholar':       (14,),             # +20ч+4м за туза
    'Wee Joker':     (2,),              # +8ч за каждую计分 2ку
}

def _kept_ranks(joker_names):
    ranks = set()
    for j in joker_names:
        ranks.update(JOKER_KEEP_RANKS.get(j, ()))
    return ranks

def _flush4_suits(s):
    """Масти, которых в руке >= 4 — кандидат во флеш (одна карта до флеша).
    Правило юзера: рыбачим ФЛЕШ, даже если цель-фулл-хаус ближе: флеш собирается
    из 4 карт одной масти гораздо чаще, чем фулл-хаус из разноранговых пар, а
    по очкам база почти не уступает (флеш 35×4 против фулл-хауса 40×4)."""
    cnt = Counter(c.suit for c in s.hand)
    return {su for su, n in cnt.items() if n >= 4}

def _p_at_least_one(s, deck_pred, est_left, d):
    """P(хотя бы одна целевая карта из d тянущих карт). deck_pred(c) — предикат
    целевых карт; est_left — оценка остатка целевых карт, если колода неизвестна
    (всего минус карты в руке). Гипергеометрия, без возвращения."""
    deck = getattr(s, 'deck', None)
    if deck is not None:
        n, t = len(deck), sum(1 for c in deck if deck_pred(c))
    else:
        n, t = 52 - len(s.hand), est_left
    if n <= 0 or t <= 0 or d <= 0:
        return 0.0
    d = min(d, n)
    miss = 1.0
    for i in range(d):
        miss *= (n - t - i) / (n - i)
    return 1.0 - miss

def _plan_joker_bonus(s, cards, name):
    """Джокерный бонус (чипсы, мульти) для руки-плана (правило юзера 09.12:
    динамическая оценка учитывает НЕ только планеты, но и джокеров).
    Считаем по РЕАЛЬНЫМ картам этой комбинации из руки: Mad Joker (+10м две
    пары) засчитается и плану «две пары», и фулл-хаусу (контент-семантика
    _cnt_hand), Droll/Crafty — только флеш-плану. Только аддитивные джокеры;
    xmult и rank-специфику намеренно грубо аппроксимируем — EV и так оценка."""
    if not cards:
        return 0, 0
    c = ctx_(cards, cards)
    c.hand_name = name
    dc = dm = 0
    for jn in getattr(s, 'jokers', ()):
        f = JOKERS.get(jn)
        if f is not None:
            a, b = f(c)
            dc += a
            dm += b
    return dc, dm

def _best_fish_plan(s, fs4, dup):
    """Правило юзера (баг 08.12): если в руке ЕСТЬ И 4 одной масти, И дубли
    рангов, оба щита закрывают почти всю руку — сбрасывать оставалась 0–1 карта,
    рыбалка бессмысленна. Вместо защиты обоих планов выбираем ОДИН по EV =
    P(собрать за d тянущих карт) × базовые очки: флешу нужна ещё 1 карта масти,
    фулл-хаусу (из двух пар) — 1 карта одного из спаренных рангов.
    С 09.12: к базовым очкам плана добавляется бонус джокеров (_plan_joker_bonus)
    и уровень планеты — иначе Mad Joker ломал выбор в пользу флеша.
    Возвращает (ev, keep_indices) лучшего плана или None."""
    levels = getattr(s, 'levels', {})
    n = len(s.hand)
    best = None
    for suit in fs4:
        keep = {i for i, c in enumerate(s.hand) if c.suit == suit}
        ch, ml = hand_base('Flush', levels)
        dc, dm = _plan_joker_bonus(s, [s.hand[i] for i in sorted(keep)], 'Flush')
        p = _p_at_least_one(s, lambda c, su=suit: c.suit == su,
                            13 - len(keep), n - len(keep))
        ev = p * (ch + dc) * (ml + dm)
        if best is None or ev > best[0]:
            best = (ev, keep)
    if dup:
        keep = {i for i, c in enumerate(s.hand) if c.rank in dup}
        # Из двух пар 1 подходящая карта закрывает фулл-хаус; из ОДНОЙ пары
        # первая карта даёт лишь тройку — для одиночной пары берём базу тройки.
        name = 'Full House' if len(dup) >= 2 else 'Three of a Kind'
        ch, ml = hand_base(name, levels)
        dc, dm = _plan_joker_bonus(s, [s.hand[i] for i in sorted(keep)], name)
        cnt = Counter(c.rank for c in s.hand)
        est = sum(max(4 - cnt[r], 0) for r in dup)
        p = _p_at_least_one(s, lambda c, rs=dup: c.rank in rs,
                            est, n - len(keep))
        ev = p * (ch + dc) * (ml + dm)
        if best is None or ev > best[0]:
            best = (ev, keep)
    return best

def _discard_sort_key(s, aff):
    """Сбрасываем НЕ-мастовых и НЕ-баффнутых карт первыми, затем самых дешёвых.
    Масть джокера (Greedy ♦ и т.п.) и ранги под баффами (Walkie: 10/4 и т.п.)
    бережём — это «утилизация джокера»."""
    keep = _kept_ranks(getattr(s, 'jokers', ()))
    return lambda i: (1 if (s.hand[i].suit in aff or s.hand[i].rank in keep)
                      else 0, s.hand[i].chips)

def _junk_for_discard(s, keep):
    """Кандидаты на сброс: всё вне лучшей руки. Два «строительных» щита:
      1) карты с 4+ одной масти — рыбачим флеш (правило юзера);
      2) ЛЮБОЙ дубль ранга в руке (пара+) — никогда не сбрасываем ни одну его
         карту: пара — база для пары/две пары/тройки/фулл-хауса. Урок рана 406:
         со Scholar «голый туз» (155) оценивался выше пары девяток (36),
         best-рука = High Card со计分-картой лишь {A}, и пара 9-ток улетала в сброс.
    Если защищать нечего — сбрасывать нечего, вызывающий играет лучшую руку.
    КОНФЛИКТ ЩИТОВ (баг юзера 08.12: 4 одной масти + две пары): если после
    защиты на сброс осталось меньше 2 карт, рыбалка бесполезна — выбираем
    ОДИН план по EV (_best_fish_plan) и рыбачим только его, а карты второй
    комбинации отправляем в сброс."""
    fs4 = _flush4_suits(s)
    deb = getattr(s, 'boss_suits', frozenset())
    if deb:
        # флеш из дебафнутых карт не scoring-ится — план рыбалки мимо
        fs4 = [su for su in fs4 if su not in deb]
    dup = {r for r, n in Counter(c.rank for c in s.hand).items() if n >= 2}
    junk = [i for i in range(len(s.hand)) if i not in keep]
    if deb:
        # правило юзера 09.12: карты дебафнутой масти босса НЕ приносят очков —
        # если они не входят в комбинацию, сбрасываем их первыми и вне щитов
        bad = [i for i in junk if s.hand[i].suit in deb]
        if bad:
            return bad
    free = [i for i in junk
            if s.hand[i].suit not in fs4 and s.hand[i].rank not in dup]
    if len(free) < 2 and fs4 and dup:
        plan = _best_fish_plan(s, fs4, dup)
        if plan is not None:
            return [i for i in range(len(s.hand)) if i not in plan[1]]
    return free

def _greedy_discard(s, act):
    """Выбросить до 5 худших карт, НЕ входящих в саму комбинацию.
    Важно: для пары храним только пару, а не 5-карточную комбинацию с кикерами —
    иначе сброс менял бы лишь 2–3 карты и рыбалка была бы бесполезной.
    Карты масти джокера сбрасываем в последнюю очередь (AFFINITY).
    4 карты одной масти не сбрасываем вовсе — рыбачим флеш (правило юзера)."""
    aff = affinity_suits(s.jokers)
    cards = [s.hand[i] for i in act[1]]
    _, scoring = classify(cards)
    keep = {act[1][i] for i in scoring}
    junk = _junk_for_discard(s, keep)
    if not junk:
        return ('play', act[1])          # сбрасывать нечем — играем
    junk.sort(key=_discard_sort_key(s, aff))
    return ('discard', junk[:5])

# Руки-«мусор», которые меняем сбросом в поисках лучшей комбинации.
# Two Pair и Three of a Kind теперь тоже мусор: редко тянут цель, а сбросы
# бесплатны — лучше нарыбачить флеш/стрит/фулл-хаус.
# ВАЖНО: если рука берёт цель одним розыгрышем — её всегда играем (проверяет
# вызывающая сторона). Стрит-флеш / флеш-рояль целью рыбалки НЕ ставим (слишком
# редкие), но если попали в руку — играем без промедления (их в мусоре нет).
# Всё остальное (Straight, Flush, Full House и выше) — играем.
_WEAK_HANDS = ('High Card', 'Pair', 'Two Pair', 'Three of a Kind')

def _best_play_av(s):
    """Лучшая игра С УЧЁТОМ The Eye (правило юзера 09.12): если включён
    no_repeat, из plays исключаются уже сыгранные типы (played_types).
    Если всех типов не осталось — фолбэк на обычный best (играем что есть).
    Возвращает (idxs, gained) выбранного хода — gained для решения о сбросе."""
    pt = getattr(s, 'played_types', frozenset()) if getattr(s, 'no_repeat', False) else frozenset()
    mouth = getattr(s, 'mouth_type', None)
    best_a = best_g = None
    alt_a = alt_g = None
    for a in all_plays(s.hand):
        gained, nm, _, _ = score_play(s.hand, a[1], s.jokers,
                                      getattr(s, 'levels', {}),
                                      s.deck, s.discards_left, s.hands_left,
                                      deb=getattr(s, 'boss_suits', frozenset()),
                                      debc=getattr(s, 'boss_cards', frozenset()))
        if mouth and nm != mouth:
            # The Mouth (правило 09.12): чужой тип — обнулённые очки и сожжённая
            # рука; в роллаутах такие игры не рассматриваем вовсе
            continue
        if best_g is None or gained > best_g:
            best_a, best_g = a[1], gained
        if (pt and nm not in pt) and (alt_g is None or gained > alt_g):
            alt_a, alt_g = a[1], gained
    if alt_a is not None:
        return alt_a, alt_g
    return best_a, (best_g or 0)

def _rollout_action(s):
    """Политика прокрутки: играть лучшую руку; сбрасывать только если рука
    мусорная (high card / пара / две пары / тройка), цель одним ходом не
    берётся и ещё есть дискорды. Иначе играем, даже если рука не дотягивает
    до «ваншота»."""
    if not s.hand:
        # колода пуста: жжём сброс без карт, чтобы роллаут не завис
        return ('discard', [])
    act_idxs, gained = _best_play_av(s)
    if act_idxs is None:
        # The Mouth: сыгрываемого типа нет — рыбачим сбросом (или вынужденно
        # играем, если сбросов не осталось)
        plays = all_plays(s.hand)
        if s.discards_left > 0:
            junk = _junk_for_discard(s, set())
            if junk:
                junk.sort(key=_discard_sort_key(s, affinity_suits(s.jokers)))
                return ('discard', junk[:5])
        return ('play', plays[0][1]) if plays else ('discard', [0])
    act = ('play', act_idxs)
    nm = classify([s.hand[i] for i in act_idxs])[0]
    if (nm in _WEAK_HANDS and gained < s.target - s.score
            and s.discards_left > 0):
        return _greedy_discard(s, act)
    return act

def greedy_rollout(state):
    """Докрутить раунд жадной игрой. Вернуть True, если цель взята."""
    s = state.clone()
    while not s.done():
        s, _ = s.apply(_rollout_action(s))
    return s.score >= s.target

# --- Награда: закрыть цель за МИНИМУМ рук ---
EFFICIENCY_BONUS = 0.10   # за каждую НЕСЫГРАННУЮ руку при закрытии цели
# Бонус за использование сбросов ОТКЛЮЧЁН: с 0.03 MCTS начинал предпочитать линии
# «сыграть слабую (две пары/тройку) -> рыбачить сбросами -> всё равно выиграть»
# поверх «сыграть сильную сразу»: +0.03..0.12 к награде перевешивали разницу в
# очках, и в логах появлялись сыгранные тройки/две пары при живых сбросах.
# Сбросы по-прежнему используются там, где помогают: правило слабых рук в
# _actions_for/_rollout_action принудительно сбрасывает мусор.
DISCARD_USE_BONUS = 0.0

def efficiency_reward(s):
    """Итоговая награда за раунд.
    Закрыли цель = 1.0 + EFFICIENCY_BONUS*(несыгранные руки)
                    (+ DISCARD_USE_BONUS*(использованные сбросы) — отключено, =0).
      -> руки: чем меньше рук потрачено, тем выше (сбросы вытянули сильную руку).
      -> сбросы: бонус ОТКЛЮЧЁН — с ним MCTS предпочитал «слабая рука + рыбалка»
         «сильная рука сразу» (см. комментарий у DISCARD_USE_BONUS).
    Не закрыли   = 0.9 * доля собранных очков (всегда ниже любой «закрыл»)."""
    if s.score >= s.target:
        discards_used = getattr(s, 'discards_total', 3) - s.discards_left
        return (1.0 + EFFICIENCY_BONUS * s.hands_left
                + DISCARD_USE_BONUS * discards_used)
    return 0.9 * min(1.0, s.score / s.target)

def greedy_rollout_value(state):
    """Докрутить раунд жадной игрой -> награда efficiency_reward."""
    s = state.clone()
    while not s.done():
        s, _ = s.apply(_rollout_action(s))
    return efficiency_reward(s)

# ================= 5. MCTS поверх симулятора =================

def _actions_for(state, top_plays=8):
    """Сокращённое пространство действий: топ-N игр + разумные сбросы.
    Сбросы — подмножества мусора (карт вне лучшей комбинации), до 5 за раз."""
    plays = all_plays(state.hand)
    ev = [(score_play(state.hand, a[1], state.jokers,
                      getattr(state, 'levels', {}),
                      state.deck, state.discards_left,
                      state.hands_left,
                      deb=getattr(state, 'boss_suits', frozenset()),
                      debc=getattr(state, 'boss_cards', frozenset())), a) for a in plays]
    ev.sort(key=lambda t: t[0][0], reverse=True)
    # The Eye (правило юзера 09.12): сыгранные в раунде типы рук запрещены —
    # исключаем их из предложений, MCTS рыбачит на новый тип. Если всех типов
    # не осталось (крайний случай) — оставляем всё, лучше сожечь руку.
    pt = (getattr(state, 'played_types', frozenset())
          if getattr(state, 'no_repeat', False) else frozenset())
    if pt:
        ev2 = [t for t in ev if t[0][1] not in pt]
        if ev2:
            ev = ev2
    # The Mouth (правило юзера 09.12): за раунд играется ТОЛЬКО один тип руки —
    # чужие розыгрыши игра обнуляет (баг рана 501: стрит -> флеш -> пара при
    # The Mouth, три сожжённые руки в ноль). Предлагаем только игры выбранного
    # типа; если его комбинации нет — только сброс (рыбалка на этот тип).
    mouth = getattr(state, 'mouth_type', None)
    if mouth:
        ev_m = [t for t in ev if t[0][1] == mouth]
        if ev_m:
            ev = ev_m
        elif state.discards_left > 0:
            # сыгрываемого типа нет: сбрасываем одиночки (дубли ранга бережём —
            # из них рыбачим коммит-тип). v15.4q: аффинити-масти тоже бережём
            # (ран 912: дамы D_4/D_J ушли в сброс при рыбалке на флеш)
            aff = affinity_suits(getattr(state, 'jokers', ()))
            cnts = Counter(c.rank for c in state.hand)
            order = sorted(range(len(state.hand)),
                           key=lambda i: (state.hand[i].suit in aff,
                                          cnts[state.hand[i].rank] >= 2,
                                          state.hand[i].rank))
            return [('discard', order[:5])]
        # нет сбросов и нет сыгрываемого типа — вынужденная игра (лучшая из
        # чужих; очки обнулятся, но ходы тратить всё равно придётся)
        return [a for _, a in ev[:1]] if plays else []
    keeps = [a for _, a in ev[:top_plays]]
    if not keeps:
        return []
    (best_gained, best_name, _, _), _ = ev[0]
    # Мусорная рука (high card / пара / две пары / тройка), цель одним ходом
    # не берётся и есть дискорды -> предлагаем ТОЛЬКО сброс. Дискорды бесплатны
    # и не тратят руки, поэтому рыбалка на мусоре всегда не хуже, чем сжечь
    # руку на слабую игру.
    if (state.discards_left > 0 and best_name in _WEAK_HANDS
            and best_gained < state.target - state.score):
        best_cards = [state.hand[i] for i in keeps[0][1]]
        _, scoring = classify(best_cards)
        keep = {keeps[0][1][i] for i in scoring}     # только сами карты руки
        junk = _junk_for_discard(state, keep)   # 4 одной масти бережём (флеш)
        if junk:
            # не-мастовые карты сбрасываем первыми, масть джокера бережём
            junk.sort(key=_discard_sort_key(state, affinity_suits(state.jokers)))
            return [('discard', junk[:5])]
        # сбрасывать нечем (весь мусор — флеш-кандидаты) -> ниже играем лучшую
    # Есть сильная рука (стрит/флеш и выше) -> предлагаем ТОЛЬКО не-слабые игры.
    # Иначе MCTS по шуму наград иногда выбирает «слабую + рыбалка» вместо сильной
    # (оба варианта могут выиграть цель и получаться близкими по ценности) —
    # именно это давало сыгранные тройки/две пары при живых сбросах.
    if best_name not in _WEAK_HANDS:
        # Правило «3× мусор» (юзер 09.12): комбинация, приносящая в 3+ раз
        # меньше очков, чем топовая, — мусорная и НЕ предлагается MCTS
        # (иначе игрались две пары поверх флеша и т.п.). Исключения:
        # стрит-флеш/рояль (редкие — не маргинализируем) и руки, которыми
        # МОЖНО ЗАКРЫТЬ ЦЕЛЬ одним розыгрышем (их играем всегда).
        need = state.target - state.score
        strong = [a for (g, nm, c, m), a in ev
                  if nm not in _WEAK_HANDS
                  and (nm == 'Straight Flush' or g >= need
                       or 3 * g >= best_gained)]
        return strong[:top_plays]
    # Мусорная рука-ваншот, или сбросов нет, или сбрасывать нечем — играем лучшую.
    return keeps

# --- The Mouth (правило юзера 09.12): один тип руки на весь раунд ---
# Синтетические 5-карточные руки для оценки типов, которых СЕЙЧАС нет в руке
# (рыбалка на коммит-тип): score_play по ним учитывает планет-уровни и
# аддитивных джокеров — например, Droll Joker поднимает пол флеша.
_SYNTH_HANDS = {
    'High Card':       [(2, '♠'), (4, '♥'), (6, '♦'), (8, '♣'), (10, '♠')],
    'Pair':            [(9, '♠'), (9, '♥'), (5, '♦'), (3, '♣'), (2, '♥')],
    'Two Pair':        [(9, '♠'), (9, '♥'), (5, '♦'), (5, '♣'), (2, '♥')],
    'Three of a Kind': [(9, '♠'), (9, '♥'), (9, '♦'), (5, '♣'), (2, '♥')],
    'Straight':        [(9, '♠'), (8, '♥'), (7, '♦'), (6, '♣'), (5, '♥')],
    'Flush':           [(13, '♠'), (11, '♠'), (9, '♠'), (6, '♠'), (4, '♠')],
    'Full House':      [(9, '♠'), (9, '♥'), (9, '♦'), (5, '♣'), (5, '♥')],
    'Four of a Kind':  [(9, '♠'), (9, '♥'), (9, '♦'), (9, '♣'), (2, '♥')],
    'Straight Flush':  [(9, '♠'), (8, '♠'), (7, '♠'), (6, '♠'), (5, '♠')],
}

def _synth_power(state, name):
    """Оценка руки-типа по синтетической комбинации (джокеры + уровни)."""
    cards = [Card(r, su) for r, su in _SYNTH_HANDS[name]]
    g, _, _, _ = score_play(cards, list(range(len(cards))), state.jokers,
                            getattr(state, 'levels', {}), state.deck,
                            state.discards_left, state.hands_left,
                            deb=getattr(state, 'boss_suits', frozenset()),
                            debc=getattr(state, 'boss_cards', frozenset()))
    return g

def pick_mouth_type(state):
    """The Mouth: выбрать тип руки, на который коммитимся на весь раунд.
    Критерий: лучший реальный счёт score_play по этой руке; типы, которых в
    руке НЕТ, оцениваем синтетикой с понижением ×0.3 (шанс нарыбачить не
    равен силе в вакууме). Пять-одинаковых не коммитим (недостижимо)."""
    levels = getattr(state, 'levels', {})
    by_name = {}
    for a in all_plays(state.hand):
        g, nm, _, _ = score_play(state.hand, a[1], state.jokers, levels,
                                 state.deck, state.discards_left,
                                 state.hands_left,
                                 deb=getattr(state, 'boss_suits', frozenset()),
                                 debc=getattr(state, 'boss_cards', frozenset()))
        if nm not in by_name or g > by_name[nm]:
            by_name[nm] = g
    best, best_p = None, -1.0
    for name in HANDS:
        if name == 'Five of a Kind':
            continue
        if name in by_name:
            p = float(by_name[name])
        else:
            # стрит-флеш — редчайшая рука: коммит на неё почти всегда ошибка
            p = _synth_power(state, name) * (0.15 if name == 'Straight Flush'
                                             else 0.3)
        if p > best_p:
            best, best_p = name, p
    return best

class MNode:
    def __init__(self, state, parent=None, action=None):
        self.state, self.parent, self.action = state, parent, action
        self.children, self.visits, self.wins = [], 0, 0
        self._actions = None   # лениво: считаем только при раскрытии узла

    @property
    def actions(self):
        if self._actions is None:
            self._actions = _actions_for(self.state)
        return self._actions

    def uct(self, c=1.0):
        if self.visits == 0:                 # ещё не исследован — всегда пробуем
            return float('inf')
        return self.wins / self.visits + c * math.sqrt(math.log(self.parent.visits) / self.visits)

def choose_action(state, **kw):
    """MCTS: вернуть лучшее первое действие + корень дерева (для отчёта).
    value=True -> непрерывная награда (доля цели), иначе бинарная."""
    value = kw.get('value', False)
    root = MNode(state)
    for _ in range(kw.get('iterations', 3000)):
        node = root
        depth = 0
        while node.children and depth < kw.get('depth_limit', 3) and not node.state.done():
            node = max(node.children, key=lambda n: n.uct()); depth += 1
        if value:
            # greedy_rollout_value корректно обрабатывает и уже выигранные
            # состояния (возвращает efficiency_reward с бонусом за руки/дискорды)
            won = greedy_rollout_value(node.state)
        elif node.state.score >= node.state.target:
            won = 1.0
        else:
            won = 1.0 if greedy_rollout(node.state) else 0.0
        n = node
        while n:
            n.visits += 1; n.wins += won
            if n is not root and not value:
                won = 1.0 if won > 0.5 else 0.0
            n = n.parent
        if not node.children and not node.state.done() and depth < kw.get('depth_limit', 3):
            for act in node.actions:
                ns, _ = node.state.apply(act)
                node.children.append(MNode(ns, node, act))
    # value-режим: выбираем действие с максимальной СРЕДНЕЙ наградой
    # (tie-break — число посещений); бинарный режим — классически по посещениям.
    if value:
        best = max(root.children, key=lambda n: (n.wins / n.visits, n.visits))
    else:
        best = max(root.children, key=lambda n: n.visits)
    return best.action, best

# ================= 6. Цель — весь ante 1 (3 раунда) =================

ANTE1_BLINDS = [('Small Blind', 300), ('Big Blind', 450), ('Boss Blind', 600)]

def play_ante(policy, jokers=('Joker',), seed=7, verbose=False):
    """Сыграть весь ante 1: три блайнда подряд (300/450/600), руки/дискорды
    обновляются каждый раунд, жокеры переходят. Возвращает
    (ante_closed, sum_reward, report) где report = список по раундам."""
    total_reward, report, ante_closed = 0.0, [], True
    for i, (name, target) in enumerate(ANTE1_BLINDS):
        st = State(make_deck(seed=seed + i), target=target, jokers=jokers)
        hands0, disc0 = st.hands_left, st.discards_left
        while not st.done():
            st, _ = st.apply(policy(st))
        r = efficiency_reward(st)
        total_reward += r
        used, disc_used = hands0 - st.hands_left, disc0 - st.discards_left
        closed = st.score >= target
        ante_closed = ante_closed and closed
        report.append(dict(name=name, target=target, score=st.score,
                           hands_used=used, discards_used=disc_used,
                           reward=r, closed=closed))
        if verbose:
            print(f'   {name:<12} цель {target:>3} -> {st.score:>4} | '
                  f'рук: {used} | сбросов: {disc_used} | '
                  f'награда {r:.2f} | {"OK" if closed else "FAIL"}')
    return ante_closed, total_reward, report

# ================= 7. Демо =================

if __name__ == '__main__':
    random.seed(7)

    # ---- sanity: MCTS находит флеш-дро ----
    st = State(make_deck(seed=7), target=300, jokers=('Joker', 'Greedy Joker'))
    st.hand = [Card(10,'♦'), Card(9,'♦'), Card(4,'♦'), Card(7,'♦'), Card(2,'♦'),
               Card(13,'♠'), Card(12,'♥'), Card(3,'♣')]
    act, _ = choose_action(st, iterations=600, depth_limit=2, value=True)
    print(f'[sanity] MCTS над флеш-дро выбрал: {act[0]} '
          f'{" ".join(str(st.hand[i]) for i in act[1])}')

    # ---- ГЛАВНОЕ: цель — закрыть весь ante 1 (3 раунда), за минимум рук ----
    print('\n' + '=' * 64)
    print('ЦЕЛЬ: закрыть весь ante 1 (Small 300 / Big 450 / Boss 600),')
    print('      тратя минимум рук (активно используя дискорды).')
    print('=' * 64)

    # Работаем только с MCTS (greedy оставлен лишь как внутренняя эвристика
    # для роллаутов, как соперник он больше не сравнивается).
    mcts = lambda s: choose_action(s, iterations=600, depth_limit=2, value=True)[0]
    print('\n>>> MCTS (награда: минимум рук; бонус за сбросы отключён)')
    closed, total, report = play_ante(mcts, jokers=('Joker',), seed=7, verbose=True)
    hands_total = sum(r['hands_used'] for r in report)
    disc_total = sum(r['discards_used'] for r in report)
    print(f'   ИТОГ ante: {"ЗАКРЫТ ✔" if closed else "НЕ ЗАКРЫТ ✘"} | '
          f'награда {total:.2f} | рук: {hands_total} | сбросов: {disc_total}')