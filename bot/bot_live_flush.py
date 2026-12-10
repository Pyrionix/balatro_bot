# -*- coding: utf-8 -*-
"""
Экспериментальный бот «ФЛЕШ-СТЕК» (клон bot_live.py, 10.12, правило юзера).

Стратегия:
  1. Масть-стек: таро-масти + Sigil переводят карты руки в ОДНУ масть
     (доминанту колоды / ту, что выпадает в паках) — больше половины колоды
     одной масти -> флеш собирается постоянно;
  2. Enhanced-стек: Familiar/Grim/Incantation кладут улучшенные карты
     (glass/bonus/mult/lucky), масть-таро затем перекрашивает их в целевую
     масть (enhancement сохраняется);
  3. Джокеры-флешеры в приоритете покупки: j_droll (+10м), j_crafty (+80ч),
     j_tribe (x2м), j_four_fingers (флеш по 4) + джокеры масти
     (greedy/lusty/wrathful/gluttonous) — но обычные боевые джокеры НЕ
     пропускаем: в начале рана они нужны для выживания;
  4. Планета Юпитер (качает Flush) — максимальный приоритет покупки;
  5. Всё остальное (MCTS, боссы, экономика) — как в основном боте.

Память ранов изолирована: data/bot_memory_flush.json.
"""
import json, os, sys, time, urllib.request
from collections import Counter
from itertools import combinations

import balatro_bot as bb   # ядро: Card, State, choose_action, greedy
import shop as sh          # магазин: оценка джокеров и политика покупок

# ================== СТРАТЕГИЯ ФЛЕШ-СТЕК ==================
FLUSH_JOKERS = {'j_droll', 'j_crafty', 'j_tribe', 'j_four_fingers',
                'j_seance'}          # прямая поддержка флеша
SUIT_JOKERS = {'j_greedy_joker', 'j_lusty_joker', 'j_wrathful_joker',
               'j_gluttenous_joker'}  # +3м за карту масти (у флеша 5 карт)
FLUSH_BOOST = 6     # прибавка eff флешеру в оценке магазина
JUPITER_BOOST = 8   # прибавка eff Юпитеру
_orig_evaluate_card = sh.evaluate_card

# ---- v15.4i: биас MCTS на флеш ----
_orig_score_play = bb.score_play

def _score_play_flush(*args, **kw):
    total, name, chips, mult = _orig_score_play(*args, **kw)
    if name == 'Flush':
        levels = kw.get('levels') or (args[3] if len(args) > 3 else None) or {}
        lv = levels.get('Flush', 1) or 1
        total = int(total * (1.0 + 0.10 * lv))
    return total, name, chips, mult

bb.score_play = _score_play_flush

# ---- v15.4j: пороги под угрозой (только для флеш-клона) ----
# Прогон 9: при силе 0-4 на ante 1-2 бот пропускал j_square $4 /
# j_ice_cream $5 (eff 2 < THREAT_MIN_EFF 3) и умирал на The Mouth/BB.
sh.THREAT_MIN_EFF = 2     # боевой джокер за $4-5 лучше нуля
sh.EMERG_REROLL_GAP = 6   # v15.4k: откат — прогон 10: реболлы жгли кэш
                           # (6x до ) вместо покупок, Flint 9%->56%

_CUR_GS = {}

def _evaluate_card_flush(card, owned_keys=(), hands_data=None, top=None):
    """Оценка карточки с приоритетом флеш-стека (обёртка shop.evaluate_card).

    v15.4c: deck-модифицирующие консьюмаблы (suit-таро, Sigil) — shop.py
    даёт им eff=0 («в v2 не покупаем»), поэтому оцениваем их сами:
    второстепенная цель юзера 10.12 — чаще брать таро изменения колоды."""
    key = card.get('key', '')
    if key == 'c_chariot':
        # v15.4d: Steel —enhanced-карта для флеш-стека (вторичная цель юзера)
        gs = _CUR_GS
        if gs and (gs.get('hand') or gs.get('cards')):
            n_enh = sum(1 for c in (_area_cards(gs.get('hand'))
                                    + _area_cards(gs.get('cards')))
                        if isinstance(c, dict)
                        and ((c.get('modifier') or {}).get('enhancement')))
            if n_enh < 6:
                return (6, 'stack',
                        f'[стек] Chariot: Steel-карта (enhanced×{n_enh})')
        return 0, 'other', 'Chariot: enhanced уже хватает'
    if key in TARGET_TAROT.values() or key == 'c_sigil':
        gs = _CUR_GS
        if gs and (gs.get('hand') or gs.get('cards')):
            if key == 'c_sigil':
                _, share = deck_suit_share(gs)
                if share < FLUSH_SIGIL_SHARE:
                    return (10, 'stack',
                            f'[стек] Sigil: доминанты нет ({share:.0%}) '
                            f'— вся рука в 1 масть')
                return 0, 'other', 'Sigil: доминанта есть — риск, не берём'
            tgt = deck_target_suit(gs)
            suit = SUIT_TAROT.get(key)
            if suit == tgt:
                # v15.4f: фиксируем цель СЕЙЧАС — иначе к активации из слота
                # доминанта дрейфует и таро никогда не используется
                global _COMMITTED_SUIT
                if not _COMMITTED_SUIT:
                    _COMMITTED_SUIT = tgt
                return 9, 'stack', f'[стек] {key}: 3 карты -> {tgt} (масть)'
            return 0, 'other', f'{key}: чужая масть — не для стека'
    e, tag, why = _orig_evaluate_card(card, owned_keys, hands_data, top)
    if not e:
        return e, tag, why
    if key in FLUSH_JOKERS:
        # v15.4g: eff уже забучен в JOKER_DB — только метка
        why += ' [флеш-стек]'
    elif key in SUIT_JOKERS:
        why += ' [масть-стек]'
    elif key == 'c_jupiter':
        e += JUPITER_BOOST
        why += f' [ЮПИТЕР: ядро флеш-стека +{JUPITER_BOOST}]'
    elif tag == 'planet':
        # v15.4h: приоритет Юпитера (правило юзера) — прочие планеты вниз,
        # но ТОЛЬКО без угрозы (прогон 7: урезание в фазе угрозы убило
        # левелинг и ран 913 умер на ante3 вместо ante5)
        ante = _CUR_GS.get('ante_num') or 1
        threatened = sh.combat_power(owned_keys) < sh.COMBAT_NEED.get(ante, 40)
        if not threatened:
            e = max(1, e // 2)
            why += ' [не Юпитер — приоритет ниже]'
    return e, tag, why

sh.evaluate_card = _evaluate_card_flush
# v15.4aa: Paint Brush (+1 карта руки) — ядро флеш-стека: 9-10 карт в руке
# делают флеш в разы достижимее. В базовой оценке eff=3 — ваучер не покупался
# НИ РАЗУ за 26 ранов. Поднимаем до конкурентного уровня (7).
sh.VOUCHERS['v_paint_brush'] = ('Paint Brush: +1 карта руки', 7)

# v15.4g: буст eff флеш-джокеров В БД — иначе логика ЗАМЕНЫ (shop.decide)
# сравнивает базовый eff и продаёт, например, j_crafty (+6 флеш-стек)
# ради Mystic Summit (eff 5). combat_power тоже видит честную силу.
for _bk in FLUSH_JOKERS:
    _bi = sh.JOKER_DB.get(_bk)
    if _bi:
        sh.JOKER_DB[_bk] = (_bi[0], _bi[1], _bi[2] + FLUSH_BOOST)
for _bk in SUIT_JOKERS:
    _bi = sh.JOKER_DB.get(_bk)
    if _bi:
        sh.JOKER_DB[_bk] = (_bi[0], _bi[1], _bi[2] + FLUSH_BOOST // 2)
# Частоты рук для выбора планет/топ-руки: флеш станет основной рукой
sh.HAND_FREQ = dict(sh.HAND_FREQ)
sh.HAND_FREQ.update({'Pair': 0.25, 'Two Pair': 0.12, 'Three of a Kind': 0.08,
                     'Flush': 0.35, 'Straight': 0.06, 'Full House': 0.04,
                     'Four of a Kind': 0.02})

# Своя память ранов (не смешиваем со статистикой основного бота)
MEMORY_FILE = os.path.normpath(os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'data',
    'bot_memory_flush.json'))

# ---- Память между ранами: результаты прошлых запусков influencing будущих ----

def load_memory():
    try:
        with open(MEMORY_FILE, encoding='utf-8') as f:
            return json.load(f)
    except (OSError, ValueError):
        return {'runs': []}

def save_memory(mem):
    with open(MEMORY_FILE, 'w', encoding='utf-8') as f:
        json.dump(mem, f, ensure_ascii=False, indent=1)

def adapt_params(mem):
    """Параметры текущего ранга на основе результатов предыдущих."""
    runs = mem['runs'][-5:]                       # смотрим последние 5 ранов
    boss_losses = sum(1 for r in runs
                      if r.get('blinds', {}).get('boss') == 'loss')
    iters = 800 + 200 * boss_losses               # боссы не даются -> глубже поиск
    iters = min(iters, 1600)
    bb.EFFICIENCY_BONUS = min(0.10 + 0.02 * boss_losses, 0.20)
    return iters, boss_losses, len(runs)

API = 'http://127.0.0.1:12346'
RANK_MAP = {**{str(r): r for r in range(2, 10)}, 'T': 10, 'J': 11, 'Q': 12, 'K': 13, 'A': 14}
# известные жокеры -> эффекты (ключ игры -> функция +chips/+mult по suit-счётчикам)
JOKER_EFFECTS = {
    'j_joker':         (0, 4),
    'j_greedy_joker':  ('D', 3),   # +3 mult за ♦
    'j_lusty_joker':   ('H', 3),
    'j_jolly':         None,       # +8 mult за пару — пока не смоделирован
    'j_zany':          None,       # +12 mult за тройку — пока не смоделирован
}

_id = 0
def call(method, params=None):
    global _id; _id += 1
    body = json.dumps({'jsonrpc': '2.0', 'method': method,
                       'params': params or {}, 'id': _id}).encode()
    req = urllib.request.Request(API, body, {'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            resp = json.loads(r.read())
    except (TimeoutError, OSError) as e:
        # v14.2b (рана 531/541: таймаут API убивал глубокие раны):
        # таймаут НЕ означает, что действие не выполнилось — НЕ повторяем
        # action (риск двойного хода/покупки), вместо этого перечитываем
        # фактическое gamestate и продолжаем по нему.
        log(f"[call] {method}: таймаут ({e}) — перечитываю gamestate")
        time.sleep(1.5)
        for _ in range(3):
            try:
                gbody = json.dumps({'jsonrpc': '2.0', 'method': 'gamestate',
                                    'params': {}, 'id': _id}).encode()
                greq = urllib.request.Request(API, gbody,
                                              {'Content-Type': 'application/json'})
                with urllib.request.urlopen(greq, timeout=10) as r2:
                    gresp = json.loads(r2.read())
                if 'error' in gresp:
                    raise RuntimeError(f"gamestate: {gresp['error']}")
                return gresp['result']
            except (TimeoutError, OSError):
                time.sleep(1.5)
        raise
    if 'error' in resp:
        raise RuntimeError(f"{method}: {resp['error']}")
    if method == 'gamestate':
        _CUR_GS.clear()
        _CUR_GS.update(resp['result'] or {})
    elif isinstance(resp.get('result'), dict) and (
            'hand' in resp['result'] or 'state' in resp['result']):
        # v15.4t: ответы действий (select/play/discard/...) тоже содержат
        # состояние — синхронизируем _CUR_GS, иначе аффинити-обёртка видела
        # устаревший hand=[] из gamestate раунда-оценки (баг: affinity
        # wrapper никогда не видел живую руку, все фиксы 15.4m-s были
        # иллюзией в лайве — ран 912 дамы гибали в сбросах)
        _CUR_GS.update(resp['result'])
    return resp['result']

def parse_card(key):
    """'S_K' -> (rank:int, suit:str)"""
    suit, rank = key.split('_')
    return RANK_MAP[rank], suit

def card_chips(rank):
    return 11 if rank == 14 else min(rank, 10)

def classify(ranks, suits):
    """Как в balatro_bot, но по кортежам (rank, suit)."""
    from collections import Counter
    n = len(ranks)
    rc = Counter(ranks); counts = sorted(rc.values(), reverse=True)
    flush = len(set(suits)) == 1
    uniq = sorted(rc)
    straight = n == 5 and len(set(uniq)) == 5 and (
        uniq[4] - uniq[0] == 4 or uniq == [2, 3, 4, 5, 14])
    if counts[0] == 5: return 'Five of a Kind', list(range(n))
    if straight and flush: return 'Straight Flush', list(range(n))
    if counts[0] == 4: return 'Four of a Kind', [i for i, r in enumerate(ranks) if rc[r] == 4]
    if counts[0] == 3 and counts[1] == 2: return 'Full House', list(range(n))
    if flush: return 'Flush', list(range(n))
    if straight: return 'Straight', list(range(n))
    if counts[0] == 3: return 'Three of a Kind', [i for i, r in enumerate(ranks) if rc[r] == 3]
    if counts[0] == 2 and counts[1] == 2: return 'Two Pair', [i for i, r in enumerate(ranks) if rc[r] == 2]
    if counts[0] == 2: return 'Pair', [i for i, r in enumerate(ranks) if rc[r] == 2]
    best = max(range(n), key=lambda i: ranks[i])
    return 'High Card', [best]

def score(hand, idxs, levels, joker_keys):
    """Оценка по РЕАЛЬНЫМ уровням рук из игры + упрощённые жокеры."""
    cards = [hand[i] for i in idxs]
    name, scoring = classify([c[0] for c in cards], [c[1] for c in cards])
    lvl = levels.get(name, {'chips': 5, 'mult': 1})
    chips = lvl['chips'] + sum(card_chips(cards[i][0]) for i in scoring)
    mult = lvl['mult']
    suits = [cards[i][1] for i in scoring]
    for jk in joker_keys:
        eff = JOKER_EFFECTS.get(jk)
        if not eff: continue
        dc, dm = eff
        if dm and dc:                       # suit-joker
            mult += dm * suits.count(dc)
        else:
            mult += dm
    return chips * mult, name

def best_play(state):
    hand = [(parse_card(c['key'])) for c in state['hand']['cards']]
    levels = {k: {'chips': v['chips'], 'mult': v['mult']} for k, v in state['hands'].items()}
    jokers = [c['key'] for c in state.get('jokers', {}).get('cards', [])]
    plays = [(score(hand, list(c), levels, jokers)[0], list(c))
             for c in combinations(range(len(hand)), min(5, len(hand)))]
    pts, idxs = max(plays)
    return pts, idxs, hand

def log(msg): print(msg, flush=True)

# ---- мост к ядру balatro_bot для MCTS ----
SUIT_MAP = {'S': '♠', 'H': '♥', 'D': '♦', 'C': '♣'}
JOKER_MAP = {'j_joker': 'Joker', 'j_greedy_joker': 'Greedy Joker',
             'j_lusty_joker': 'Lusty Joker', 'j_wrathful_joker': 'Wrathful Joker',
             'j_gluttenous_joker': 'Gluttonous Joker',   # опечатка игры
             'j_jolly': 'Jolly Joker', 'j_zany': 'Zany Joker',
             'j_mad': 'Mad Joker', 'j_crazy': 'Crazy Joker',
             'j_droll': 'Droll Joker', 'j_sly': 'Sly Joker',
             'j_wily': 'Wily Joker', 'j_clever': 'Clever Joker',
             'j_devious': 'Devious Joker', 'j_crafty': 'Crafty Joker',
             'j_mystic_summit': 'Mystic Summit', 'j_gros_michel': 'Gros Michel',
             'j_popcorn': 'Popcorn', 'j_ice_cream': 'Ice Cream',
             'j_smiley': 'Smiley', 'j_scary_face': 'Scary Face',
             'j_fibonacci': 'Fibonacci', 'j_walkie_talkie': 'Walkie Talkie',
             'j_arrowhead': 'Arrowhead', 'j_onyx_agate': 'Onyx Agate',
             'j_scholar': 'Scholar', 'j_even_steven': 'Even Steven',
             'j_odd_todd': 'Odd Todd', 'j_banner': 'Banner',
             'j_blue_joker': 'Blue Joker', 'j_duo': 'The Duo',
             'j_trio': 'The Trio', 'j_family': 'The Family',
             'j_order': 'The Order', 'j_tribe': 'The Tribe',
             'j_blackboard': 'Blackboard', 'j_seeing_double': 'Seeing Double',
             'j_triboulet': 'Triboulet', 'j_photograph': 'Photograph',
             'j_acrobat': 'Acrobat', 'j_cavendish': 'Cavendish',
             'j_misprint': 'Misprint'}

def _area_cards(area):
    """Список карточек из area (dict или list) — универсально для hand/deck."""
    if not area:
        return []
    cards = area.get('cards')
    if isinstance(cards, dict):
        return list(cards.values())
    return list(cards or [])

# дебафф-масти боссов: текст эффекта локализации -> символ масти
_DEBUFF_SUITS = (('heart', '♥'), ('diamond', '♦'), ('club', '♣'), ('spade', '♠'))

def parse_boss_debuff(effect):
    """Правило юзера 09.12: из текста эффекта босса достаём дебафнутые масти.
    'Diamond cards are debuffed' -> {'♦'}. Неизвестный эффект -> пустое
    множество (поведение как раньше)."""
    t = (effect or '').lower()
    return frozenset(su for word, su in _DEBUFF_SUITS if word in t)

def _state_from_gs(gs, boss_suits=frozenset(), no_repeat=False,
                   played_types=frozenset(), mouth_type=None,
                   boss_cards=frozenset(), arm_active=False):
    """Собрать локальное состояние из gamestate (общий код для MCTS и выбора
    типа The Mouth)."""
    hand = [_bb_card(c) for c in _area_cards(gs.get('hand'))]
    # Реальный остаток колоды из API (поле `cards` = G.deck). Если игра его
    # отдала — используем как есть (точный порядок тасовки, роллауты честные);
    # иначе — запасной синтетический остаток.
    real = _area_cards(gs.get('cards'))
    if real:
        if not getattr(mcts_action, '_deck_logged', False):
            mcts_action._deck_logged = True
            log(f"[колода] использую РЕАЛЬНЫЙ остаток из API: {len(real)} карт")
        deck = [_bb_card(c) for c in real]
    else:
        if not getattr(mcts_action, '_deck_logged', False):
            mcts_action._deck_logged = True
            log('[колода] WARNING: API не отдал остаток — синтетическая колода')
        in_hand = {(c.rank, c.suit) for c in hand}
        deck = [bb.Card(r, su) for su in '♠♥♦♣' for r in range(2, 15)
                if (r, su) not in in_hand]
        import random as _r
        _r.Random(0).shuffle(deck)
    s = bb.State.__new__(bb.State)
    s.deck, s.hand = deck, hand
    s.target = 0                    # mcts_action выставляет need после сборки
    s.hands_left = gs['round']['hands_left']
    s.discards_left = gs['round']['discards_left']
    s.discards_total = gs['round'].get('discards_total', 3)   # для бонуса за сбросы
    s.jokers = [JOKER_MAP[c['key']] for c in gs.get('jokers', {}).get('cards', [])
                if c['key'] in JOKER_MAP]
    # УРОВНИ рук из run info: планета качает руку — MCTS обязан это учитывать
    # (Jupiter Lv5 = флеш сильнее фулл-хауса на базовом уровне!)
    s.levels = {name: (h or {}).get('level', 1)
                for name, h in (gs.get('hands') or {}).items()}
    s.score = 0
    s.boss_suits = boss_suits        # дебафнутые масти босса (правило 09.12)
    s.boss_cards = boss_cards        # v15.4x: The Pillar — дебафнутые карты
    s.arm_active = arm_active        # v15.4y: The Arm — снижение уровня руки
    s.no_repeat = no_repeat          # The Eye: типы рук не повторять (09.12)
    s.played_types = played_types    # уже сыгранные типы этого раунда
    s.mouth_type = mouth_type        # The Mouth: единственный тип руки (09.12)
    return s

def mcts_action(gs, need, iterations=800, boss_suits=frozenset(),
                no_repeat=False, played_types=frozenset(), mouth_type=None,
                boss_cards=frozenset(), arm_active=False):
    """Собрать локальное состояние из gamestate и вернуть решение MCTS."""
    s = _state_from_gs(gs, boss_suits=boss_suits, no_repeat=no_repeat,
                       played_types=played_types, mouth_type=mouth_type,
                       boss_cards=boss_cards, arm_active=arm_active)
    s.target = need
    act, _ = bb.choose_action(s, iterations=iterations, depth_limit=2, value=True)
    return act

def pick_mouth_type_live(gs):
    """The Mouth: выбрать тип руки-коммита на весь раунд (один раз за раунд)."""
    s = _state_from_gs(gs)
    return bb.pick_mouth_type(s)

# ---- v15.4m: сбросы берегут целевую масть ----
# Прогон 12: раны 914/912 — MCTS сбрасывал карты целевой масти, флеш-
# потенциал колоды не рос. Ядро (AFFINITY) бережёт только масти suit-
# джокеров; добавляем зафиксированную целевую масть.
_orig_affinity_suits = bb.affinity_suits

def _affinity_suits_flush(joker_names):
    aff = set(_orig_affinity_suits(joker_names))
    if _COMMITTED_SUIT:
        # жёсткий коммит — единственная цель (v15.4m)
        aff.add(SUIT_MAP[_COMMITTED_SUIT])
        return aff
    # v15.4u: ОДНА целевая масть — взвешенный выбор «рука vs колода».
    # Прогон 19/912: union v15.4s защищал 3 масти (aff={♠,♣,♥}) — защита
    # обессмысленная, бот рыбачил врасплох. Веса: рука count*10 против
    # колода share*20; рука ≥3 карты предпочитается колоде 30-40%.
    cands = {}
    t, share = (None, 0.0)
    if _CUR_GS:
        hand = _area_cards(_CUR_GS.get('hand'))
        hc = Counter()
        for c in hand:
            k = c.get('key') if isinstance(c, dict) else c
            k = str(k or '')
            if '_' in k:
                hc[k.split('_')[0]] += 1
        for s_, n_ in hc.items():
            if n_ >= 3:
                cands[s_] = n_ * 10
        t, share = deck_suit_share(_CUR_GS)
        if t and share >= FLUSH_COMMIT_SHARE:
            cands[t] = max(cands.get(t, 0), share * 20)
    if cands:
        suit = max(cands, key=lambda k: cands[k])
        aff.add(SUIT_MAP[suit])
    return aff

bb.affinity_suits = _affinity_suits_flush

# ---- v15.4l: The Mouth коммитит флеш ----
# Ран 912: оригинал взял 'Straight' (lv1) — флеш-стратегия умерла на 16%.
# Флеш — идентичность стека: коммитимся на него, если он не сильно слабее.
_orig_pick_mouth_type = bb.pick_mouth_type

def _pick_mouth_type_flush(state):
    t = _orig_pick_mouth_type(state)
    if t == 'Flush':
        return t
    levels = getattr(state, 'levels', {}) or {}
    lv_f = levels.get('Flush', 1) or 1
    lv_t = levels.get(t, 1) or 1
    if lv_f >= lv_t - 1:
        return 'Flush'
    return t

bb.pick_mouth_type = _pick_mouth_type_flush

def _area_cards(area):
    """Область gamestate (dict/None) -> список карт."""
    c = (area or {}).get('cards')
    if isinstance(c, dict):
        c = [c[k] for k in sorted(c, key=lambda x: int(x))]
    return c or []

def _bb_card(gc):
    """Карта gamestate (dict) -> bb.Card.

    v15.3: тянем enhancement/edition из card['modifier'] (API мода отдаёт их
    в верхнем регистре: 'BONUS', 'POLYCHROME'; нормализуем в нижний).
    Таро/спектрал-карты меняют карты НАВСЕГДА до конца рана — MCTS должен
    видеть улучшенную колоду, иначе недооценивает флеш/glass-стек.
    """
    r, s = parse_card(gc['key'])
    m = gc.get('modifier') or {}
    enh = (m.get('enhancement') or '').lower() or None
    ed = (m.get('edition') or '').lower() or None
    return bb.Card(r, SUIT_MAP[s], enh=enh, ed=ed)

def use_consumables(gs):
    """Активировать консьюмаблы: ВСЕ планеты (без use бонусов не дают!)
    и простые таро/спектральные по правилам:
      c_hermit   — удвоить деньги (макс $20): активировать ВСЕГДА (выгодно всегда)
      c_joker    — +1 слот джокера навсегда: берём когда денег хватает (>= $14)
      c_high_priestess — 2 случайные планеты: только если есть слот консьюмбла
    v15.0 (эксперимент по модифицирующим картам, зонды 1-4 09.12):
      c_black_hole — ВСЕГДА (+1 уровень всем рукам; работает и в SHOP, и в раунде)
      c_soul/c_judgement — если есть свободный слот джокера
      c_emperor — 2 случайных таро, если есть свободный слот консьюмбла
      c_wheel_of_fortune — если есть джокер (1/4 шанс edition)
      c_fool — копия последней таро/планеты, если есть свободный слот
    Ошибки больше не обрывают цикл: сбойная карта добавляется в failed и
    пропускается (иначе одна карта блокировала все остальные).
    Остальные таро требуют целей руки — см. use_hand_modifiers (v15.0)."""
    used = 0
    failed = set()
    while used < 12:
        area = gs.get('consumables') or {}
        cards = _area_cards(area)
        money = gs.get('money', 0) or 0
        limit = area.get('limit', 2) or 2
        jokers = _area_cards(gs.get('jokers'))
        jlim = (gs.get('jokers') or {}).get('limit', 5) or 5
        free_cons = len(cards) < limit
        free_jok = len(jokers) < jlim

        def find(keys):
            return next((i for i, c in enumerate(cards)
                         if c.get('key') in keys and c.get('key') not in failed),
                        None)

        idx = find(sh.PLANET_HANDS)
        # Hermit выгоден всегда (удвоение, прибавка до $20) — раньше
        # стояло money < 10 и карта пропадала (баг рана 407)
        if idx is None:
            idx = find(('c_hermit',))
        # Temperance (правило юзера 09.12): даёт деньги = суммарная
        # цена продажи наших джокеров; активация бесплатна — всегда берём
        if idx is None:
            idx = find(('c_temperance',))
        if idx is None and money >= 14:
            idx = find(('c_joker',))
        if idx is None and free_cons:
            idx = find(('c_high_priestess',))
        # ---- v15.0: безцелые модификаторы ----
        if idx is None:
            idx = find(('c_black_hole',))       # +1 ур. всем рукам, всегда
        if idx is None and free_jok:
            idx = find(('c_soul', 'c_judgement'))  # легендарный/случайный джокер
        if idx is None and free_cons:
            idx = find(('c_emperor',))          # 2 случайных таро
        if idx is None and jokers:
            idx = find(('c_wheel_of_fortune',)) # 1/4 edition случайному джокеру
        if idx is None and free_cons:
            idx = find(('c_fool',))             # копия последней таро/планеты
        if idx is None:
            return used, gs
        key = cards[idx].get('key')
        try:
            gs = call('use', {'consumable': idx})
            used += 1
            log(f"[консьюмабл] активирован {key}")
            try:
                # свежий стейт: ответ use может отставать (анимация) —
                # иначе следующий виток попробует использовать ту же карту
                gs = call('gamestate')
            except (RuntimeError, TimeoutError, OSError):
                pass
        except RuntimeError as e:
            log(f"[консьюмабл] не удалось активировать {key}: {e} — пропускаю")
            failed.add(key)
        except (TimeoutError, OSError):
            log(f"[консьюмабл] {key}: таймаут — ресинхронизируюсь")
            try:
                gs = call('gamestate')
            except (RuntimeError, TimeoutError, OSError):
                pass
            failed.add(key)
    return used, gs

# ---------------- v15.0: модификаторы руки в начале блайнда ----------------
# Зонды 09.12 (_exp_probe*.py) подтвердили:
#  * таро-энхансменты и «ручные» spectral (Sigil/Ouija/Immolate/Familiar/Grim/
#    Incantation) работают ТОЛЬКО в SELECTING_HAND (нужна рука);
#  * use принимает targets: 0-based индексы карт руки;
#  * Immolate: $20 и сжигает 5 КАРТ РУКИ без пополнения (рука 7->2!);
#  * Familiar/Grim/Incantation: жгут 1 карту, кладут 2-4 УЛУЧШЕННЫХ (рука РASTЁТ,
#    лимит 8 можно превысить — cryptid показал 10);
#  * Black Hole/Ankh/Ectoplasm/Soul работают и в SHOP (безцелые).

SUIT_TAROT = {'c_star': 'D', 'c_moon': 'C', 'c_sun': 'H', 'c_world': 'S'}
# v15.2: таро, требующие targets при выборе из пака (pack.lua валидирует
# число целей: lovers=1, suit-таро=3, hanged_man=2). Выбор из пака —
# немедленное использование, цели — индексы текущей руки.
PACK_TAROT_TARGETS = {'c_lovers': 1, 'c_star': 3, 'c_moon': 3,
                      'c_sun': 3, 'c_world': 3, 'c_hanged_man': 2,
                      # v15.4: Sigil — цели = ВСЯ рука в одну масть
                      'c_sigil': -1,
                      # v15.4d: Chariot — enhance 1 карту в Steel
                      'c_chariot': 1}

# v15.4: таро -> его фиксированная масть (игра НЕ даёт выбрать масть:
# Moon всегда трефы и т.д.) — брать из пака только если масть = целевой
TARGET_TAROT = {'C': 'c_moon', 'D': 'c_star', 'H': 'c_sun', 'S': 'c_world'}

def pack_targets_for(gs, key):
    """Чистая функция: цели (0-based индексы руки) для таро, выбранного из
    пака. None — цели не вычислимы (пустая рука / мало чужих карт)."""
    hand = _area_cards(gs.get('hand'))
    keys = [c.get('key') for c in hand]
    if not keys:
        return None
    ranks = [RANK_MAP.get(k.split('_', 1)[1], 0) for k in keys]
    if key == 'c_lovers':
        # wild на сильнейшую карту руки
        return [max(range(len(keys)), key=lambda i: ranks[i])]
    if key == 'c_hanged_man':
        # истончение: 2 младшие карты
        order = sorted(range(len(keys)), key=lambda i: ranks[i])
        return order[:2]
    if key == 'c_sigil':
        # v15.4: вся рука -> одна масть (берём только без доминанты)
        return list(range(len(keys)))
    if key == 'c_chariot':
        # v15.4d: Steel на сильнейшую карту ЦЕЛЕВОЙ масти (иначе — общую)
        tgt = deck_target_suit(gs)
        cands = [i for i, kk in enumerate(keys) if kk.split('_')[0] == tgt]
        if not cands:
            cands = list(range(len(keys)))
        return [max(cands, key=lambda i: ranks[i])]
    suit = SUIT_TAROT.get(key)
    if suit:
        # v15.4: масть таро ФИКСИРОВАНА игрой — перекраска имеет смысл
        # только если она совпадает с целевой мастью колоды; иначе None
        # (вызывающий пробует следующую карту пака)
        tgt = deck_target_suit(gs)
        if suit != tgt:
            return None
        # конвертим 3 НЕ-целевые карт в целевую (даже при <3 таких —
        # после конверсии доминанта усилится)
        # конвертим 3 НЕ-целевые карты; если их <3 — добираем уже целевыми
        # (игре нужен ровно 3 таргета, перекрас своих не вредит)
        others = [i for i, kk in enumerate(keys) if kk.split('_')[0] != tgt]
        rest = [i for i in range(len(keys)) if i not in others]
        tg = (others + rest)[:3]
        return tg if len(tg) == 3 else None
    return []

# ---- v15.4: приоритет выбора из паков под флеш-стек ----
# 1) без доминантной масти (<35%) — Sigil первой очереди в Spectral-паке;
# 2) в Arcana-паке — suit-таро, ЧЬЯ масть совпадает с целевой мастью колоды
#    (масть таро фиксирована игрой; перекраска в чужую масть размывает стек);
# 3) остальное — базовая логика shop.pick_from_pack.
_orig_pick_from_pack = sh.pick_from_pack

def _pick_from_pack_flush(gs, exclude=()):
    global _COMMITTED_SUIT
    cards = ((gs.get('pack') or {}).get('cards')) or []
    if isinstance(cards, dict):
        cards = [cards[k] for k in sorted(cards, key=lambda x: int(x))]
    keys = [(c or {}).get('key') for c in cards]
    _, share = deck_suit_share(gs)
    if share < FLUSH_SIGIL_SHARE and 'c_sigil' in keys:
        i = next((i for i, kk in enumerate(keys)
                  if kk == 'c_sigil' and i not in exclude), None)
        if i is not None:
            return i, 'Sigil: доминанты нет — вся рука в одну масть'
    # v15.4h: Юпитер из пака — выше таро (ядро флеш-стека, правило юзера)
    if 'c_jupiter' in keys:
        i = next((i for i, kk in enumerate(keys)
                  if kk == 'c_jupiter' and i not in exclude), None)
        if i is not None:
            return i, 'c_jupiter: Flush lvl+1 (ядро флеш-стека)'
    # v15.4z: доминанты нет — КОММИТИМСЯ на масть suit-таро, которая выпала
    # в паке (стратегия юзера: «какая выпадет в паках» — та и строится).
    # Берём таро масти, которой в колоде БОЛЬШЕ всего (минимум конверсий).
    if share < FLUSH_SIGIL_SHARE:
        deck = _area_cards(gs.get('cards')) or _area_cards(gs.get('hand'))
        cnt = Counter()
        for c0 in deck:
            k0 = c0.get('key') if isinstance(c0, dict) else c0
            if '_' in str(k0 or ''):
                cnt[str(k0).split('_')[0]] += 1
        cands = [(kk, next(s for s, t in TARGET_TAROT.items() if t == kk))
                 for kk in keys
                 if kk in TARGET_TAROT.values() and kk not in exclude]
        if cands:
            kk, su = max(cands, key=lambda p: cnt.get(p[1], 0))
            i = keys.index(kk)
            _COMMITTED_SUIT = su
            return i, f'{kk}: старт флеш-стека — коммит на масть {su}'
    tgt = deck_target_suit(gs)
    tk = TARGET_TAROT.get(tgt)
    if tk and tk in keys:
        i = next((i for i, kk in enumerate(keys)
                  if kk == tk and i not in exclude), None)
        if i is not None:
            return i, f'{tk}: 3 карты -> {tgt} (масть-доминанта колоды)'
    return _orig_pick_from_pack(gs, exclude=exclude)

sh.pick_from_pack = _pick_from_pack_flush

# ---- v15.1: перестановка руки (rearrange API) под «первую карту» ----
# юзер 10.12: «карты, которые ты разыгрываешь можно переставлять…
# hanging chad бафает первую карту… photograph + hanging chad — на первый
# слот хочется face card». Семантику perm подтвердил зонд 5 (_exp_probe5):
# rearrange {'hand': perm} -> позиция i получает карту с текущего индекса
# perm[i] (гипотеза A совпала с живым экспериментом).
RANK_CHIPS = {'T': 10, 'J': 10, 'Q': 10, 'K': 10, 'A': 11}
FACE_RANKS = ('J', 'Q', 'K')          # фигурки для Photograph (A — не фигурка)
FIRST_TRIGGER_JOKERS = ('j_hanging_chad', 'j_photograph')

def _card_first_score(card):
    """Грубая ценность карты как ПЕРВОЙ scored-карты (ретриггер/x2 фигурке)."""
    v = card.get('value') or {}
    rank = v.get('rank') or ''
    base = RANK_CHIPS.get(rank)
    if base is None:
        try:
            base = int(rank)
        except ValueError:
            base = 0
    enh = ((card.get('modifier') or {}).get('enhancement') or '').lower()
    ed = ((card.get('modifier') or {}).get('edition') or '').lower()
    # API мода отдаёт enhancement/edition ВЕРХНИМ регистром ('BONUS') — с 10.12
    if enh == 'mult':
        base += 6          # +4 mult пересчитывается при ретриггере
    elif enh == 'bonus':
        base += 5          # +30 chips
    elif enh == 'glass':
        base *= 2          # x2 mult
    elif enh == 'stone':
        base = 40          # плоские 50 chips без ранга
    if ed == 'polychrome':
        base = int(base * 1.5)
    return base

def reorder_for_first_card(gs, idxs):
    """Чистая функция: порядок, ставящий лучшую карту в начало разыгрываемой
    руки. Нужен только при j_hanging_chad (ретриггер первой карты) или
    j_photograph (x2 первой фигурке); иначе None — лишний API-вызов не делаем.
    Возвращает (perm, new_idxs, note) или None. Тестируется без API."""
    owned = {c.get('key') for c in _area_cards(gs.get('jokers'))}
    if not owned.intersection(FIRST_TRIGGER_JOKERS):
        return None
    hand = _area_cards(gs.get('hand'))
    sel = list(idxs)
    if len(sel) < 2:
        return None
    scored = sorted(sel, key=lambda i: -_card_first_score(hand[i]))
    if 'j_photograph' in owned:
        face = [i for i in scored
                if (hand[i].get('value') or {}).get('rank') in FACE_RANKS]
        if face:
            scored = face + [i for i in scored if i not in face]
    best = scored[0]
    if best == min(sel):
        return None                      # лучшая уже в начале руки
    n = len(hand)
    perm = ([best] + [i for i in sel if i != best]
            + [j for j in range(n) if j not in sel])
    new_idxs = [perm.index(i) for i in sel]
    note = (f"{hand[best].get('key')} -> первая позиция"
            + (' (Photograph: x2 фигурке)' if 'j_photograph' in owned
               else ' (Hanging Chad: ретриггер)'))
    return perm, new_idxs, note

FLUSH_SIGIL_SHARE = 0.35   # правило юзера 10.12: см. plan_hand_modifiers
FLUSH_COMMIT_SHARE = 0.30  # v15.4n: коммит целевой масти для аффинити-сбросов

def deck_suit_share(gs):
    """(масть-доминанта, её доля) по остатку КОЛОДЫ из API.
    Источник: gs['cards'] (реальный остаток — как в _state_from_gs), затем
    gs['deck'], затем рука. Элементы могут быть dict с 'key' ИЛИ строками
    'MAST_RANK' (раны 911-915: 'str' object has no attribute 'get' ронял
    ВЕСЬ план модификаторов — обрабатываем оба формата)."""
    src = (_area_cards(gs.get('cards'))
           or _area_cards(gs.get('deck'))
           or _area_cards(gs.get('hand')))
    suits = Counter()
    for c in src:
        k = c.get('key') if isinstance(c, dict) else c
        k = str(k or '')
        if '_' in k:
            suits[k.split('_')[0]] += 1
    if not suits:
        return None, 0.0
    s, n = suits.most_common(1)[0]
    return s, n / sum(suits.values())

_COMMITTED_SUIT = None  # v15.4e: целевая масть фиксируется на весь ран


def deck_target_suit(gs):
    """Целевая масть флеш-стека: доминанта КОЛОДЫ (что уже накопилось через
    Sigil/таро/улучшенные карты); если колода не видна — доминанта руки.
    v15.4e: как только доля масти >= 35% — ФИКСИРУЕМ на весь ран (без
    коммита цель «дрейфует» между блайндами и suit-таро не активируется)."""
    global _COMMITTED_SUIT
    if _COMMITTED_SUIT:
        return _COMMITTED_SUIT
    target, share = deck_suit_share(gs)
    if target and share >= FLUSH_SIGIL_SHARE:
        _COMMITTED_SUIT = target
    return target or 'H'

def plan_hand_modifiers(gs):
    """План модификаторов руки — ФЛЕШ-СТЕК (клон bot_live.py, 10.12).
    Возвращает [(key, targets|None, note), ...]; targets — индексы карт руки.
    Отличия от основного бота:
      * Sigil ТОЛЬКО пока доминанты нет (доля масти < 35%): API не даёт
        выбрать масть, при готовом стеке Sigil перекрасил бы в случайную
        и размал его (правило юзера 10.12);
      * масть-таро красит в масть доминанты КОЛОДЫ (порог 2, а не 3);
      * Ouija отключён (ранги не наш путь);
      * enhanced-карты (Familiar/Grim/Incantation) — по-прежнему всегда."""
    cons = {c.get('key') for c in _area_cards(gs.get('consumables'))}
    hand = _area_cards(gs.get('hand'))
    keys = [c.get('key') for c in hand]
    plan = []
    if not keys:
        return plan
    suits = Counter(k.split('_')[0] for k in keys)
    ranks = Counter(k.split('_', 1)[1] for k in keys)
    max_suit, max_suit_n = suits.most_common(1)[0]
    max_rank, max_rank_n = ranks.most_common(1)[0]
    has_pair = max_rank_n >= 2
    money = gs.get('money', 0) or 0
    _t, dom_share = deck_suit_share(gs)
    _t2, _t2_share = (deck_suit_share(gs) if not _COMMITTED_SUIT
                      else (None, 0.0))
    target = deck_target_suit(gs)  # v15.4e: с фиксацией на весь ран
    target_n = suits.get(target, 0)

    # 1) spectral с чистой выгодой: жгут 1 карту, кладут улучшенные (рука растёт)
    for k, note in (('c_familiar', 'жечь 1 + 3 улучшенных face'),
                    ('c_grim', 'жечь 1 + 2 улучшенных туза'),
                    ('c_incantation', 'жечь 1 + 4 улучшенных числовых')):
        if k in cons:
            plan.append((k, None, note))

    # 2) Sigil: вся рука в одну масть. ПРАВИЛО ЮЗЕРА 10.12: API не даёт
    #    выбрать масть — игра перекрашивает в СЛУЧАЙНУЮ. Пока доминанты нет
    #    (доля < 35%) — Sigil это шанс ЗАЛОЖИТЬ стек; когда доминанта уже
    #    35%+ — Sigil риск РАЗМЫТЬ стек случайной мастью: НЕ берём.
    if 'c_sigil' in cons and dom_share < FLUSH_SIGIL_SHARE:
        plan.append(('c_sigil', None,
                     f'вся рука -> 1 масть (доминанты нет: {target} '
                     f'{dom_share:.0%} < 35%)'))

    # 3) Ouija в флеш-стеке НЕ используем (ранги не наш путь).

    # 3b) v15.4d: Chariot — enhanced Steel на сильнейшую карту целевой масти
    if 'c_chariot' in cons and not any(kk == 'c_sigil' for kk, _, _ in plan):
        # v15.4o: приоритет масти — коммит, затем мягкая доминанта (30%),
        # затем доминанта РУКИ (её флеш реально играем сейчас). Ран 912:
        # Steel ушёл на C_8 (доминада колоды), флеш игрался дамами.
        cands = []
        for _suit in (_COMMITTED_SUIT,
                      target if (_t2 and _t2_share >= FLUSH_COMMIT_SHARE) else None,
                      max_suit):
            if _suit:
                cands = [i for i, kk in enumerate(keys)
                         if kk.split('_')[0] == _suit]
                if cands:
                    break
        if not cands:
            cands = list(range(len(keys)))
        best = max(cands,
                     key=lambda i: RANK_MAP.get(keys[i].split('_', 1)[1], 0))
        plan.append(('c_chariot', [best], f'Steel на {keys[best]}'))

    sigil_planned = any(k == 'c_sigil' for k, _, _ in plan)

    # 4) Истончение колоды когда руки нет (нет пары): Immolate даёт $20,
    #    Hanged Man просто жжёт 2 младшие карты. Взаимоисключающие — одно.
    if not has_pair and len(keys) >= 6:
        if money < 12 and 'c_immolate' in cons:
            plan.append(('c_immolate', None, 'нет пары: $20 + сжечь 5 карт'))
        elif 'c_hanged_man' in cons:
            order = sorted(range(len(keys)),
                           key=lambda i: RANK_MAP.get(keys[i].split('_', 1)[1], 0))
            plan.append(('c_hanged_man', order[:2], 'нет пары: сжечь 2 младших'))

    # 5) Масть-таро: перекрасить 3 НЕ-целевые карты в целевую масть колоды
    #    (порог 2: даже издалека копаем стек; enhancement сохраняется).
    #    Sigil уже конвертил всю руку — пропускаем, чтобы не тратить зря.
    if not sigil_planned:
        for k, suit in SUIT_TAROT.items():
            if suit == target:
                tg = pack_targets_for(gs, k)
                if tg and len(tg) == 3:
                    plan.append((k, tg,
                                 f'3 карты -> {target} (стек: {target_n}+3)'))
                break

    # 6) Lovers: wild на сильнейшую карту ЦЕЛЕВОЙ масти
    if 'c_lovers' in cons and not sigil_planned:
        cands = [i for i, kk in enumerate(keys) if kk.split('_')[0] == target]
        if cands:
            best = max(cands, key=lambda i: RANK_MAP.get(keys[i].split('_', 1)[1], 0))
            plan.append(('c_lovers', [best], f'wild на {keys[best]}'))
    return plan

def dump_final_deck(gs):
    """Итог рана в лог: полная видимая колода (рука + остаток G.deck) —
    количество, масти, улучшения/издания (правило юзера 10.10: выгружать
    при GAME_OVER — победа или поражение)."""
    allc = _area_cards(gs.get('hand')) + _area_cards(gs.get('cards'))
    if not allc:
        log('[колода-итог] API не отдал карты (рука+остаток пусты)')
        return
    suits, mods = Counter(), Counter()
    items = []
    for c in allc:
        if isinstance(c, dict):
            k = c.get('key') or '?'
            m = c.get('modifier') or {}
        else:
            k, m = str(c), {}
        su = k.split('_')[0] if '_' in k else '?'
        suits[su] += 1
        e = (m.get('enhancement') or '').lower()
        ed = (m.get('edition') or '').lower()
        if e:
            mods[e] += 1
        if ed:
            mods['изд.: ' + ed] += 1
        tag = ('+' + e) if e else ''
        if ed:
            tag += '/' + ed
        items.append(k + tag)
    suit_txt = ' '.join(f'{s}:{n}' for s, n in suits.most_common())
    mod_txt = ' '.join(f'{k}×{n}' for k, n in mods.most_common()) or 'нет'
    log(f'[колода-итог] карт: {len(allc)} | масти: {suit_txt} | '
        f'улучшения: {mod_txt} | (сброс не виден: API мода его не отдаёт)')
    log('[колода-итог] состав: ' + ' '.join(sorted(items)))

def use_hand_modifiers(gs):
    """Выполнить план в начале блайнда (SELECTING_HAND). Целевые шаги
    пропускаются, если рука изменилась с момента планирования (индексы
    устарели), кроме Hanged Man — его цели пересчитываются на месте."""
    try:
        plan = plan_hand_modifiers(gs)
    except Exception as e:
        log(f"[модификатор] сбой плана: {e}")
        return gs
    n_plan = len(_area_cards(gs.get('hand')))
    for key, targets, note in plan:
        cons = _area_cards(gs.get('consumables'))
        idx = next((i for i, c in enumerate(cons) if c.get('key') == key), None)
        if idx is None:
            continue
        hand_now = _area_cards(gs.get('hand'))
        if key == 'c_hanged_man':
            keys_now = [c.get('key') for c in hand_now]
            order = sorted(range(len(keys_now)),
                           key=lambda i: RANK_MAP.get(keys_now[i].split('_', 1)[1], 0))
            targets = order[:2]
        elif targets is not None:
            if len(hand_now) != n_plan:
                log(f"[модификатор] {key}: рука изменилась ({n_plan}->"
                    f"{len(hand_now)}) — цели устарели, пропускаю")
                continue
            n = len(hand_now)
            targets = [t for t in targets if 0 <= t < n]
            if not targets:
                continue
        try:
            params = {'consumable': idx}
            if targets is not None:
                params['cards'] = targets
            hand_b = ' '.join(c.get('key', '?') for c in hand_now)
            gs = call('use', params)
            hand_a = ' '.join(c.get('key', '?') for c in _area_cards(gs.get('hand')))
            log(f"[модификатор] {key}: {note}"
                + (f" | цели {targets}" if targets else "")
                + f" | рука: [{hand_b}] -> [{hand_a}]")
        except RuntimeError as e:
            log(f"[модификатор] {key}: не удалось ({e})")
        except (TimeoutError, OSError):
            log(f"[модификатор] {key}: таймаут — ресинхронизируюсь")
            try:
                gs = call('gamestate')
            except (RuntimeError, TimeoutError, OSError):
                pass
    return gs

def main(seed=None, max_ante=9):   # 9 = «до анте 8» (правило юзера 10.12)
    mem = load_memory()
    iters, boss_losses, n_prev = adapt_params(mem)
    log(f"[адаптация] предыдущих ранов: {n_prev}, поражений боссов (посл.5): "
        f"{boss_losses} -> итераций MCTS: {iters}, "
        f"EFFICIENCY_BONUS={bb.EFFICIENCY_BONUS:.2f}")

    gs = call('gamestate')
    if gs['state'] != 'MENU':          # всегда начинаем с чистого листа
        gs = call('menu')
    if gs['state'] == 'MENU':
        params = {'deck': 'RED', 'stake': 'WHITE'}
        if seed: params['seed'] = seed
        gs = call('start', params)
        log("=== НОВЫЙ РАН [MCTS]" + (f", seed {seed}" if seed else "") + " ===")
    steps = 0
    target = 300
    blind_results = {}                 # 'small'/'big'/'boss' -> 'win'/'loss'
    blind_details = {}                 # Rich-информация по блайндам (датасет)
    shop_visits = []                   # посещённые магазины (датасет)
    blind_start = {'hands_left': 4, 'discards_left': 3}
    current_blind = None
    blind_ante = None           # анта на МОМЕНТ выбора блайнда (после победы
                                # над боссом игра сразу двигает ante_num —
                                # баг рана 405: побеждённый босс записывался
                                # под следующей антой и терял ключ)
    death_blind = None        # на каком блайнде умерли (для сводки 'boss')
    boss_info = None          # диагностика: имя/эффект Текущего босса
    boss_debuff = frozenset() # дебафнутые масти босса (правило 09.12)
    # v15.4x: The Pillar — «Cards played previously this Ante are debuffed»
    pillar_active = False     # дебафф ПО КАРТАМ (ран 911: ante 6, The Pillar)
    arm_active = False        # v15.4y: The Arm — снижение уровня руки
    played_ante = set()       # (rank, suit-символ) сыгранных карт ТЕКУЩЕЙ анты
    last_ante_seen = None
    eye_active = False        # босс The Eye: типы рук не повторять (09.12)
    mouth_active = False      # босс The Mouth: один тип руки за раунд (09.12)
    mouth_type = None         # тип руки-коммита, выбран в начале раунда
    eye_played = set()        # типы рук, сыгранные в раунде The Eye
    pending_hand_log = False
    visit_log = []          # решения магазина текущего визита (датасет)
    shop_rerolls = 0        # реболлов сделано в этом визите
    shop_bought_run = 0     # джокеров куплено за ВЕСЬ ран (датасет)
    shop_pack_bought = False  # пак куплен в этом визите (не больше одного)
    shop_buffoons = 0       # Buffoon-паков куплено за ран (первый — всегда)
    seed_money = False      # ваучер Seed Money куплен -> порог фазы 2 $55 (юзер)
    decay_rounds = {}       # key джокера -> сколько раундов «прожил» (decay, юзер 09.12)
    last_jokers = []        # джокеры прошлого раунда (для диффа в логе)
    while steps < 250:
        steps += 1
        st, rnd = gs['state'], gs['round']
        # v15.4x: новая анта — счётчик сыгранных карт The Pillar обнулён
        if gs.get('ante_num') != last_ante_seen:
            last_ante_seen = gs.get('ante_num')
            played_ante = set()
        if st == 'MENU':
            gs = call('start', {'deck': 'RED', 'stake': 'WHITE'})
            log('=== перезапуск ранга из MENU ===')
            continue
        if st == 'BLIND_SELECT':
            # Глубина рана: max_ante-1 анте закрывается и ран останавливается.
            if gs['ante_num'] >= max_ante + 1:
                log(f"\n=== ANTE {max_ante - 1} ЗАКРЫТ ✔ | деньги ${gs['money']} ===")
                break
            blind = next((gs['blinds'][k] for k in ('small', 'big', 'boss')
                          if gs['blinds'].get(k, {}).get('status') == 'SELECT'),
                         gs['blinds'].get('small', {}))
            target = blind.get('score', target)
            tag = 'БОСС' if blind.get('type') == 'BOSS' else blind.get('name', '?')
            if blind.get('type') == 'BOSS':
                # диагностика: API отдаёт имя босса и его дебафф-эффект
                boss_info = {'name': blind.get('name') or '?',
                             'effect': blind.get('effect') or ''}
                log(f"[босс] имя: {boss_info['name']} | эффект: "
                    f"{boss_info['effect'] or 'неизвестен'}")
                if boss_info['name'] not in ('Boss Blind', '?'):
                    tag = f"БОСС {boss_info['name']}"
                # правило юзера 09.12: дебафнутую масть сбрасываем приоритетно
                boss_debuff = parse_boss_debuff(boss_info['effect'])
                if boss_debuff:
                    log(f"[босс] дебафф масти: {' '.join(sorted(boss_debuff))}"
                        f" — карты этой масти вне комбинаций уходят в сброс")
                # v15.4x: The Pillar — дебафф ранее сыгранных в анте КАРТ
                pillar_active = ('played previously'
                                 in boss_info['effect'].lower()
                                 or boss_info['name'] == 'The Pillar')
                if pillar_active:
                    log(f"[босс] THE PILLAR: дебафф {len(played_ante)} карт, "
                        'сыгранных в этой анте ранее — MCTS их избегает')
                # v15.4y: The Arm — каждый повтор типа руки в раунде на -1 уровень
                arm_active = ('decrease level' in boss_info['effect'].lower()
                              or boss_info['name'] == 'The Arm')
                if arm_active:
                    log('[босс] THE ARM: повтор руки снижает её уровень — '
                        'MCTS чередует типы')
                # правило юзера 09.12: The Eye — каждый тип руки один раз
                eff = boss_info['effect'].lower()
                eye_active = (boss_info['name'] == 'The Eye'
                              or 'no repeat' in eff)
                if eye_active:
                    log('[босс] THE EYE: типы рук не повторяются — MCTS '
                        'рыбачит на новый тип руки')
                # правило юзера 09.12: The Mouth — один тип руки за раунд;
                # чужие розыгрыши игра обнуляет (баг рана 501)
                mouth_active = (boss_info['name'] == 'The Mouth'
                                or ('only' in eff and 'hand type' in eff))
                if mouth_active:
                    log('[босс] THE MOUTH: один тип руки за раунд — '
                        'коммитимся на сильнейший тип')
                if not mouth_active:
                    mouth_type = None
            else:
                boss_info = None
                boss_debuff = frozenset()
                pillar_active = False   # v15.4x: не-босс — дебаффа карт нет
                arm_active = False      # v15.4y: не-босс — снижения уровня нет
                eye_active = False
                mouth_active = False
                mouth_type = None
            eye_played = set()   # раунд начался — счётчик типов обнулён
            mouth_type = None    # новый раунд — тип The Mouth выбирается заново
            mouth_first_type = None  # v15.4r: фактический лок = первая сыгранная
            current_blind = ('boss' if blind.get('type') == 'BOSS'
                             else blind.get('name', '?').lower())
            blind_ante = gs['ante_num']     # запоминаем анту ДО select
            log(f"\n--- Blind: {tag} | цель {target} | ante {gs['ante_num']} ---")
            gs = call('select')
            # Еераундовый синк джокеров (правило юзера): Gros Michel может
            # умереть, Riff-Raff при выборе блайнда СОЗДАЁТ джокера. MCTS/шоп
            # читают gamestate заново и всегда видят актуальный список, но
            # изменения фиксируем явно, чтобы планирование было осознанным.
            jok_now = [c['key'] for c in (gs.get('jokers') or {}).get('cards', [])]
            gone = [k for k in last_jokers if k not in jok_now]
            new = [k for k in jok_now if k not in last_jokers]
            if gone:
                log(f"[жокеры] ПОТЕРЯН(Ы): {', '.join(gone)}")
            if new:
                log(f"[жокеры] ДОБАВЛЕН(Ы): {', '.join(new)}")
            last_jokers = jok_now
            pending_hand_log = True    # следующая рука — исходная для блайнда
            blind_start['hands_left'] = rnd['hands_left']
            blind_start['discards_left'] = rnd['discards_left']
        elif st == 'SELECTING_HAND':
            if pending_hand_log:
                pending_hand_log = False
                hand_keys = ' '.join(c['key'] for c in gs['hand']['cards'])
                log(f"Исходная рука блайнда: {hand_keys}")
                # v15.0: модификаторы колоды в начале блайнда — spectral/таро,
                # действующие на руку (Sigil, Immolate, Familiar, Lovers и т.д.)
                gs = use_hand_modifiers(gs)
            need = target - rnd['chips']
            # The Mouth: в начале раунда один раз выбираем тип-коммит (правило
            # юзера 09.12); дальше MCTS предлагает только игры этого типа
            if mouth_active and mouth_type is None:
                try:
                    mouth_type = pick_mouth_type_live(gs)
                    log(f"[босс] THE MOUTH: коммит на тип '{mouth_type}' "
                        'на весь раунд')
                except Exception as e:
                    log(f'[босс] THE MOUTH: не удалось выбрать тип ({e}) — '
                        'играем без коммита')
                    mouth_active = False
            # Работаем только с MCTS (greedy-эвристика убрана из сравнений).
            kind, idxs = mcts_action(gs, need, iterations=iters,
                                     boss_suits=boss_debuff,
                                     boss_cards=(frozenset(played_ante)
                                                 if pillar_active
                                                 else frozenset()),
                                     arm_active=arm_active,
                                     no_repeat=eye_active,
                                     played_types=frozenset(eye_played),
                                     mouth_type=mouth_type)
            cards = [gs['hand']['cards'][i]['key'] for i in idxs]
            # v15.4x: The Pillar — фиксируем сыгранные карты текущей анты
            if kind == 'play':
                for k in cards:
                    try:
                        rk, su = parse_card(k)
                        played_ante.add((rk, SUIT_MAP[su]))
                    except Exception:
                        pass
            # уровни рук (планеты) — видно по логам, учитывал ли MCTS прокачку
            lv = {n: (h or {}).get('level', 1)
                  for n, h in (gs.get('hands') or {}).items()}
            lv_s = ' '.join(f'{n} lv{v}' for n, v in sorted(lv.items())
                            if v > 1) or 'уровни 1'
            log(f"MCTS {kind}: {' '.join(cards)} "
                f"(нужно ещё {need}, сбросов: {rnd['discards_left']}) "
                f"[уровни: {lv_s}]")
            # v15.4r: The Mouth в этой игре лочит тип ПЕРВОЙ сыгранной руки
            # (не анонсированный коммит). После первой игры — MCTS предлагает
            # только фактический тип: ран 912 — три хода в ноль после High Card.
            if kind == 'play' and mouth_active and mouth_first_type is None:
                try:
                    hmap2 = {c['key']: _bb_card(c)
                             for c in _area_cards(gs.get('hand'))}
                    played2 = [hmap2.get(k) or bb.Card(*parse_card(k))
                               for k in cards]
                    ft = bb.classify(played2)[0]
                    mouth_first_type = ft
                    if ft != mouth_type:
                        log(f'[босс] THE MOUTH: фактический лок \'{ft}\' '
                            f'(первая сыгранная) — дальше только этот тип')
                    mouth_type = ft
                except Exception:
                    pass
            if kind == 'play' and eye_active and len(idxs) == 5:
                # фиксируем тип руки для The Eye: MCTS не предложит его снова
                try:
                    hmap = {c['key']: _bb_card(c)
                            for c in _area_cards(gs.get('hand'))}
                    played = [hmap.get(k) or bb.Card(*parse_card(k))
                              for k in cards]
                    eye_played.add(bb.classify(played)[0])
                except Exception:
                    pass
            # v15.1: переставить лучшую карту в начало руки (Hanging Chad /
            # Photograph — баффают ПЕРВУЮ scored-карту; правило юзера 10.12)
            if kind == 'play':
                ro = reorder_for_first_card(gs, idxs)
                if ro:
                    perm, new_idxs, why = ro
                    sel_ids = [(gs['hand']['cards'][i] or {}).get('id')
                               for i in idxs]
                    try:
                        gs = call('rearrange', {'hand': perm})
                        idxs = new_idxs
                        log(f"[порядок] {why}")
                    except RuntimeError as e:
                        log(f'[порядок] перестановка не удалась: {e} — '
                            'играю в исходном порядке')
                    except (TimeoutError, OSError):
                        # таймаут: перестановка могла пройти — ресинк и
                        # переопределяем выбранные карты по стабильным id
                        log('[порядок] таймаут rearrange — ресинхронизируюсь')
                        try:
                            gs = call('gamestate')
                            pos = {}
                            for j, c in enumerate(_area_cards(gs.get('hand'))):
                                if c.get('id') is not None:
                                    pos.setdefault(c.get('id'), j)
                            if all(i in pos for i in sel_ids):
                                idxs = [pos[i] for i in sel_ids]
                                log(f'[порядок] карты переопознаны по id: {idxs}')
                        except (RuntimeError, TimeoutError, OSError):
                            pass
            try:
                gs = call(kind, {'cards': idxs})
            except (TimeoutError, OSError) as e:
                # v14.2 (ран 531: таймаут API на play убил глубокий ран):
                # таймаут НЕ означает, что сервер не выполнил действие —
                # НЕ повторяем play/discard (риск двойного хода), а просто
                # перезабираем состояние и продолжаем цикл по факту.
                log(f"[таймаут] {kind} не подтверждён ({e}) — "
                    'перечитываю состояние')
                gs = call('gamestate')
            # рука после хода (правило юзера 09.12): видно, что пришло на добор
            try:
                nh = ' '.join(c['key'] for c in _area_cards(gs.get('hand')))
                log(f"рука после {'игры' if kind == 'play' else 'сброса'}: {nh}")
            except Exception:
                pass
            time.sleep(0.6)     # даём анимации сыграть
        elif st == 'ROUND_EVAL':
            hp = gs['round'].get('hands_played', '?')
            log(f"Раунд взят! Очки: {gs['round']['chips']} | рук потрачено: {hp}")
            if current_blind:
                # ключ с антой ВЫБОРА блайнда: после победы над боссом игра
                # двигает ante_num раньше, чем мы запишем результат (ран 405)
                bkey = f"a{blind_ante} {current_blind}"
                blind_results[bkey] = 'win'
                blind_details[bkey] = {
                    'target': target, 'score': gs['round']['chips'],
                    'hands_used': blind_start['hands_left'] - gs['round']['hands_left'],
                    'discards_used': blind_start['discards_left'] - gs['round']['discards_left'],
                    'result': 'win',
                }
            money_before = gs['money']
            gs = call('cash_out')
            cash_key = f"a{blind_ante} {current_blind}"
            if current_blind and cash_key in blind_details:
                blind_details[cash_key]['cash'] = gs['money'] - money_before
        elif st == 'SHOP':
            items = [f"{c.get('key', '?')} ${((c.get('cost') or {}).get('buy', '?'))}"
                     for _, c in sh.shop_items(gs)]
            log(f"Магазин (${gs['money']}): {', '.join(items) or 'пусто'}")
            # страховка: активировать всё полезное в слотах консьюмаблов
            # (карта из пака могла доехать в слот после ответа API)
            use_consumables(gs)
            # порядок джокеров: аддитивные (+mult/+chips) ДО xmult —
            # (x+5)*2 > x*2+5 (правило юзера 09.12)
            jc = (gs.get('jokers') or {}).get('cards') or []
            if isinstance(jc, dict):
                jc = [jc[k] for k in sorted(jc, key=lambda x: int(x))]
            jorder = sh.joker_reorder([c.get('key', '') for c in jc])
            if jorder is not None:
                try:
                    call('rearrange', {'jokers': jorder})
                    gs = call('gamestate')
                    log('[порядок] переставил джокеров: '
                        + ' -> '.join(jc[i].get('key', '?') for i in jorder)
                        + ' (+mult раньше xmult)')
                except (RuntimeError, TimeoutError, OSError) as e:
                    log(f'[порядок] не вышло: {e} — продолжаю как есть')
            # 1) пак: Buffoon (джокеры) / Celestial (планеты), ≤1 за визит
            if not shop_pack_bought:
                pp = sh.pack_buy_plan(gs, buffoons_bought=shop_buffoons)
                if pp is not None:
                    log(f"[pack] ПОКУПКА пака #{pp['idx']} {pp['key']} "
                        f"за ${pp['price']} — {pp['why']}")
                    money_before = gs.get('money', 0) or 0
                    try:
                        gs = call('buy', {'pack': pp['idx']})
                        gs = call('gamestate')
                        shop_pack_bought = True
                        if pp['key'].startswith('p_buffoon'):
                            shop_buffoons += 1
                        visit_log.append({'ante': gs['ante_num'],
                                          'money_after': gs['money'],
                                          'action': 'buy_pack',
                                          'key': pp['key'], 'price': pp['price']})
                        continue
                    except RuntimeError as e:
                        log(f"[pack] покупка не удалась: {e}")
                    except (TimeoutError, OSError) as e:
                        # таймаут API при покупке пака (ран 414: воспроизводится
                        # на обоих прогонах серии): ресинхронизируемся и
                        # выясняем, прошла ли покупка на самом деле
                        log(f"[pack] таймаут при покупке пака: {e} — "
                            f"ресинхронизация")
                        gs_new = None
                        for _ in range(3):
                            time.sleep(1)
                            try:
                                gs_new = call('gamestate')
                                break
                            except (TimeoutError, OSError):
                                continue
                        if gs_new is None:
                            raise RuntimeError('игра не отвечает после '
                                               'покупки пака — ран потерян')
                        packs_before = (gs.get('packs') or {}).get('cards') or []
                        packs_after = (gs_new.get('packs') or {}).get('cards') or []
                        if (isinstance(packs_after, dict)
                                or isinstance(packs_before, dict)):
                            packs_before = list(packs_before)
                            packs_after = list(packs_after)
                        if (len(packs_after) < len(packs_before)
                                or (gs_new.get('money', 0) or 0) < money_before):
                            log('[pack] покупка прошла (ресинк) — продолжаю')
                            gs = gs_new
                            shop_pack_bought = True
                            if pp['key'].startswith('p_buffoon'):
                                shop_buffoons += 1
                            continue
                        log('[pack] покупка НЕ прошла — пропускаю пак, '
                            'работаю с магазином')
                        gs = gs_new
            # 2) джокеры/планеты: двухфазная политика
            # счётчик «жизни» decay-джокеров (правило юзера 09.12): сколько
            # раундов джокер прожил; умирающий sells заранее вместо исчезновения
            jcards = [(c or {}).get('key')
                      for c in ((gs.get('jokers') or {}).get('cards') or [])
                      if isinstance(c, dict)]
            for k in jcards:
                if k in sh.DECAY_JOKERS:
                    decay_rounds[k] = (decay_rounds[k] + 1
                                       if k in decay_rounds else 0)
            for k in list(decay_rounds):
                if k not in jcards:
                    decay_rounds.pop(k)     # джокер ушёл — забыли счётчик
            gs['_decay_rounds'] = decay_rounds
            d = sh.decide(gs, shop_rerolls, shop_bought_run,
                          aggro_keep=55 if seed_money else None)
            log(f"[shop] фаза {d['phase']}"
                + (", УГРОЗА" if d['threat'] else "")
                + f" (боевая сила {d['combat_eff']}, "
                + f"топ-рука: {d.get('top_hand')})")
            if d['action'] == 'buy':
                log(f"[shop] ПОКУПКА {d['key']} за ${d['price']} — {d['why']}")
                try:
                    if d.get('sell'):
                        s = d['sell']
                        log(f"[shop] ПРОДАЖА {s['key']} (+${s['sell']}) — замена")
                        gs = call('sell', {'joker': s['idx']})
                        gs = call('gamestate')
                    # ваучер — отдельный параметр buy!
                    if d.get('kind') == 'voucher':
                        gs = call('buy', {'voucher': d['idx']})
                    else:
                        gs = call('buy', {'card': d['idx']})
                    gs = call('gamestate')
                    if d.get('tag') == 'planet' or d.get('key') == 'c_hermit':
                        # планету — сразу на руку; Hermit — сразу удвоить
                        # (иначе слот консьюмабла занят впустую)
                        use_consumables(gs)
                        # v14.4: активация МЕНЯЕТ деньги/уровни — gs устарел.
                        # Ран 550: удвоение Hermit не попало в решение
                        # (ушли с $20 на столе) + фантомный повтор use().
                        gs = call('gamestate')
                    if d.get('key') == 'v_seed_money':
                        seed_money = True
                        log('[правило] Seed Money куплен: порог фазы 2 '
                            'для реболла поднят с $30 до $55 до конца рана')
                except RuntimeError as e:
                    log(f"[shop] покупка не удалась: {e} — ухожу дальше")
                    gs = call('next_round')
                    visit_log, shop_rerolls = [], 0
                    continue
                shop_bought_run += 1
                visit_log.append({'ante': gs['ante_num'],
                                  'money_after': gs['money'], 'action': 'buy',
                                  'key': d['key'], 'price': d['price'],
                                  'eff': d['eff'], 'value': d['value'],
                                  'why': d['why'], 'phase': d['phase'],
                                  'threat': d['threat'],
                                  'sell': d.get('sell'),
                                  'top_hand': d.get('top_hand')})
                time.sleep(0.8)
            elif d['action'] == 'reroll':
                log(f"[shop] РЕБОЛЛ за ${d['cost']} — {d['why']}")
                try:
                    gs = call('reroll')
                    gs = call('gamestate')
                except RuntimeError as e:
                    log(f"[shop] реболл не удался: {e} — ухожу дальше")
                    gs = call('next_round')
                    visit_log, shop_rerolls = [], 0
                    continue
                shop_rerolls += 1
                visit_log.append({'ante': gs['ante_num'],
                                  'money_after': gs['money'], 'action': 'reroll',
                                  'cost': d['cost'], 'why': d['why'],
                                  'phase': d['phase'],
                                  'evals': d['evals']})
                time.sleep(0.8)
            elif d['action'] == 'sell':
                log(f"[shop] ПРОДАЖА {d['key']} (+${d['sell_val']}) — {d['why']}")
                try:
                    gs = call('sell', {'joker': d['idx']})
                    gs = call('gamestate')
                    decay_rounds.pop(d['key'], None)
                    visit_log.append({'ante': gs['ante_num'],
                                      'money_after': gs['money'],
                                      'action': 'sell_decay',
                                      'key': d['key'], 'price': d['sell_val']})
                except RuntimeError as e:
                    log(f"[shop] продажа не удалась: {e}")
                except (TimeoutError, OSError) as e:
                    log(f"[shop] таймаут при продаже: {e} — ресинхронизация")
                    gs = call('gamestate')
                time.sleep(0.8)
                continue     # состояние ещё SHOP — перепримем решение (слот свободен)
            else:
                log(f"[shop] ухожу дальше: {d['why']}")
                shop_visits.append({
                    'ante': gs['ante_num'], 'money': gs['money'],
                    'items': items,
                    'jokers': [c['key'] for c in (gs.get('jokers') or {}).get('cards', [])],
                    'decisions': visit_log + [{'action': 'leave', 'why': d['why'],
                                               'phase': d['phase'],
                                               'threat': d['threat'],
                                               'evals': d['evals']}],
                })
                visit_log, shop_rerolls = [], 0
                shop_pack_bought = False
                gs = call('next_round')
        elif st == 'SMODS_BOOSTER_OPENED':
            # пакет открыт (купили в магазине): выбрать карту или пропустить
            guard = 0
            failed_picks = set()   # v15.1: карты, которые не вышли из пака
            while gs['state'] == 'SMODS_BOOSTER_OPENED' and guard < 5:
                guard += 1
                idx, why = sh.pick_from_pack(gs, exclude=failed_picks)
                # v15.2: таро с целями — pack.lua требует targets сразу
                # (выбор из пака = немедленный use_card)
                if idx is not None:
                    pk = ((gs.get('pack') or {}).get('cards')) or []
                    if isinstance(pk, dict):
                        pk = [pk[k] for k in sorted(pk, key=lambda x: int(x))]
                    pkey = (pk[idx] or {}).get('key') if idx < len(pk) else None
                    if pkey in PACK_TAROT_TARGETS:
                        tg = pack_targets_for(gs, pkey)
                        if tg:
                            why += f' | цели {tg}'
                        else:
                            log(f'[pack] {pkey}: цели не вычислимы — пробую '
                                'следующую карту')
                            failed_picks.add(idx)
                            continue
                if idx is not None:
                    log(f"[pack] выбираю #{idx} — {why}")
                    params = {'card': idx}
                    if pkey in PACK_TAROT_TARGETS:
                        params['targets'] = tg
                else:
                    log(f"[pack] пропускаю — {why}")
                    params = {'skip': True}
                money_b = gs.get('money', 0) or 0
                try:
                    gs = call('pack', params)
                    if idx is not None and gs['state'] == 'SMODS_BOOSTER_OPENED':
                        # выбор не закрыл пак (слот занят и т.п.) — v15.1:
                        # не пропускаем пак целиком, пробуем следующую карту
                        failed_picks.add(idx)
                        cons = ((gs.get('consumables') or {}).get('cards')) or []
                        if isinstance(cons, dict):
                            cons = [cons[k] for k in sorted(cons, key=lambda x: int(x))]
                        log('[pack] выбор не сработал (пак ещё открыт) — '
                            f'консьюмаблы: {[c.get("key") for c in cons]} — '
                            'пробую следующую карту')
                except RuntimeError as e:
                    log(f"[pack] ошибка: {e} — пропускаю пак")
                    gs = call('pack', {'skip': True})
                # диагностика: куда делась выбранная карта (деньги/слоты)
                if idx is not None:
                    cons = ((gs.get('consumables') or {}).get('cards')) or []
                    if isinstance(cons, dict):
                        cons = [cons[k] for k in sorted(cons, key=lambda x: int(x))]
                    log(f"[pack] после выбора: state={gs.get('state')}, "
                        f"деньги {money_b}->${gs.get('money')}, "
                        f"консьюмаблы: {[c.get('key') for c in cons]}")
                time.sleep(0.5)
            # если из пака взяли планету/таро — сразу активируем; карта из
            # пака доезжает в слот с анимацией, поэтому ретраим с задержкой
            use_consumables(gs)
            for _retry in range(3):
                cons = ((gs.get('consumables') or {}).get('cards')) or []
                if isinstance(cons, dict):
                    cons = [cons[k] for k in sorted(cons, key=lambda x: int(x))]
                if not any(c.get('key') in ('c_hermit', 'c_temperance')
                           for c in cons):
                    break
                time.sleep(1.0)
                try:
                    gs = call('gamestate')
                except (RuntimeError, TimeoutError, OSError):
                    break
                use_consumables(gs)
            time.sleep(0.3)
        elif st == 'GAME_OVER':
            won = gs.get('won')
            log(f"\n=== РАН ОКОНЧЕН: {'ПОБЕДА!' if won else 'поражение'} "
                f"| ante {gs['ante_num']}, round {gs['round_num']} ===")
            # правило юзера 10.10: итоговая колода (enhanced/масти/количество)
            try:
                dump_final_deck(gs)
            except Exception as e:
                log(f'[колода-итог] сбой дампа: {e}')
            if not won and current_blind:
                # смерть всегда фиксируется (уникальный ключ — см. выше)
                bkey = f"a{blind_ante or gs['ante_num']} {current_blind}"
                blind_results[bkey] = 'loss'
                r = gs.get('round') or {}
                score = r.get('chips', 0)
                gap = max(target - score, 0)
                # диагностика: узкая смерть или разгром?
                log(f"[смерть] блайнде: {tag} | цель {target}, "
                    f"набрано {score}, отставание {gap} "
                    f"({gap * 100 // max(target, 1)}%)")
                blind_details[bkey] = {
                    'target': target, 'score': score,
                    'hands_used': blind_start['hands_left'] - r.get('hands_left', blind_start['hands_left']),
                    'discards_used': blind_start['discards_left'] - r.get('discards_left', blind_start['discards_left']),
                    'result': 'loss',
                    'gap': gap,                      # диагностика: недобор
                    'boss': boss_info,               # диагностика: имя/эффект
                    'money': gs.get('money'),        # диагностика: резерв на смерти
                }
            death_blind = None if won else current_blind
            break
        else:
            log(f'[{st}] — не поддерживается стратегией v2, выхожу')
            break
        time.sleep(0.2)

    # ---- сохраняем результат рана в память для следующих запусков ----
    mem['runs'].append({
        'seed': seed,
        'time': time.strftime('%Y-%m-%d %H:%M:%S'),
        'antes_cleared': gs.get('ante_num', 1) - 1,
        # простая сводка для adapt_params: 'boss' = 'loss' только если
        # умерли именно на боссе (детали — в blind_details с ключами aN)
        'blinds': {'boss': ('loss' if death_blind == 'boss' else 'win')},
        'ante_reached': gs.get('ante_num', 1),
        'money': gs.get('money'),
        'jokers': [c['key'] for c in (gs.get('jokers') or {}).get('cards', [])],
        'blind_details': blind_details,   # rich: цель/очки/руки/сбросы/кэш по блайнду
        'shop_visits': shop_visits,       # rich: что предлагал магазин и сколько денег
        'jokers_bought_run': shop_bought_run,  # куплено джокеров за ран
        'econ_goal': {'money_target': 25, 'max_econ_jokers': 2,
                      'met': (gs.get('money') or 0) >= 25},
    })
    save_memory(mem)
    econ_ok = '✔' if (gs.get('money') or 0) >= 25 else '✘'
    log(f"[память] результат записан: {blind_results} | ante {gs.get('ante_num')}, "
        f"${gs.get('money')}, джокеров куплено: {shop_bought_run}, "
        f"магазинов: {len(shop_visits)}, цель $25: {econ_ok}")

if __name__ == '__main__':
    seed = (sys.argv[1] if len(sys.argv) > 1
            and not sys.argv[1].startswith('--') else None)
    max_ante = (int(sys.argv[sys.argv.index('--ante') + 1])
                if '--ante' in sys.argv else 5)
    main(seed, max_ante)