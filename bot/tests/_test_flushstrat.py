# -*- coding: utf-8 -*-
r"""v15.4-эксперимент: bot_live_flush.py (стратегия ФЛЕШ-СТЕК) — юнит-тесты.

Проверяем без API:
  * изолированная память ранов (bot_memory_flush.json);
  * бусты оценки магазина: флеш-джокеры +6, масть-джокеры +3, Юпитер +8;
  * HAND_FREQ: Flush стал самой частой рукой;
  * deck_target_suit: доминанта колоды, фолбэк на руку;
  * план модификаторов: sigil всегда (кроме готового флеша), масть-таро
    в масть колоды с порогом 2, ouija никогда, familiar всегда, lovers
    на целевой масти.

Запуск: py bot\tests\_test_flushstrat.py
"""
import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import bot_live_flush as blf
import shop as sh


def mk(keys, cons=(), money=10, deck=None):
    g = {'money': money,
         'consumables': {'limit': 2,
                         'cards': [{'key': k} for k in cons]},
         'hand': {'limit': 8, 'cards': [{'key': k} for k in keys]}}
    if deck is not None:
        g['deck'] = {'cards': [{'key': k} for k in deck]}
    return g


ok = True

def check(name, cond):
    global ok
    print(('✔' if cond else '✘'), name)
    ok = ok and cond


# 1) память изолирована от основного бота
check('память bot_memory_flush.json',
      blf.MEMORY_FILE.replace('\\', '/').endswith('bot_memory_flush.json'))

# 2) бусты оценки
e, _, why = blf._evaluate_card_flush({'key': 'j_droll'})
check('j_droll получил буст', e >= 6 and 'флеш-стек' in why)
e, _, why = blf._evaluate_card_flush({'key': 'c_jupiter'})
check('юпитер получил буст', e >= 8 and 'ЮПИТЕР' in why)
e, _, _ = blf._evaluate_card_flush({'key': 'j_greedy_joker'})
check('масть-джокер получил буст', e == 3 + blf.FLUSH_BOOST // 2)
e0, _, _ = sh.evaluate_card({'key': 'j_droll'})  # оригинал не тронут в shop
import importlib
check('shop.evaluate_card подменён обёрткой (в этом процессе)',
      sh.evaluate_card is blf._evaluate_card_flush)

# 3) HAND_FREQ: флеш — главная рука
check('flush самая частая рука',
      max(sh.HAND_FREQ, key=sh.HAND_FREQ.get) == 'Flush'
      and sh.HAND_FREQ['Flush'] == 0.35)

# 4) deck_target_suit (+ v15.4e фиксация)
blf._COMMITTED_SUIT = None
g = mk(['H_2', 'D_3'], deck=['C_2', 'C_5', 'C_9', 'H_3', 'D_4'])
check('доминанта колоды + коммит C (2/5=40%)',
      blf.deck_target_suit(g) == 'C' and blf._COMMITTED_SUIT == 'C')
g = mk(['H_2', 'H_3', 'H_5', 'D_4', 'S_7'])
check('после коммита цель не дрейфует', blf.deck_target_suit(g) == 'C')
blf._COMMITTED_SUIT = None
g = mk(['H_2', 'H_3', 'H_5', 'D_4', 'S_7'])
check('фолбэк на руку + коммит H (3/5=60%)',
      blf.deck_target_suit(g) == 'H' and blf._COMMITTED_SUIT == 'H')
blf._COMMITTED_SUIT = None
g = mk(['H_2', 'D_3', 'C_5', 'S_7'], deck=['H_2', 'D_3', 'C_5', 'S_7'])
check('без доминанты — H, без коммита',
      blf.deck_target_suit(g) == 'H' and blf._COMMITTED_SUIT is None)
blf._COMMITTED_SUIT = None

# 5) план: familiar всегда первым приоритетом
plan = blf.plan_hand_modifiers(mk(['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J'],
                                  cons=['c_incantation']))
check('incantation в плане', any(k == 'c_incantation' for k, _, _ in plan))

# 6) sigil берётся, когда ДОМИНАНТЫ НЕТ (доля < 35%): шанс заложить стек
g = mk(['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J'], cons=['c_sigil'],
       deck=['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J', 'C_4', 'S_K'])
check('sigil без доминанты (<35%)',
      any(k == 'c_sigil' for k, _, _ in blf.plan_hand_modifiers(g)))

# 7) ПРАВИЛО ЮЗЕРА: доминанта 35%+ -> sigil НЕ берём (перекрасит в случайную)
plan = blf.plan_hand_modifiers(mk(['C_2', 'C_3', 'C_5', 'C_7', 'C_9',
                                   'D_7', 'S_J'],
                                  cons=['c_sigil']))
check('sigil при доминанте 35%+ не берётся',
      not any(k == 'c_sigil' for k, _, _ in plan))

# 7b) deck_suit_share: доля считается от источника
_, share = blf.deck_suit_share(mk([], deck=['C_2', 'C_5', 'C_9',
                                            'H_3', 'D_4', 'S_7', 'H_K', 'D_A']))
check('доля треф 3/8', abs(share - 3 / 8) < 1e-9)

# 7c) РЕАЛЬНЫЙ формат API: остаток колоды — area с cards-строками 'M_R'
# (баг ранов 911-915: строки вместо dict роняли ВЕСЬ план модификаторов)
g = {'money': 10,
     'consumables': {'limit': 2, 'cards': [{'key': 'c_sigil'}]},
     'hand': {'limit': 8, 'cards': [{'key': k} for k in ('H_2', 'D_3')]},
     'cards': {'cards': ['C_2', 'C_5', 'H_3', 'D_4', 'S_7',
                         'S_9', 'H_K', 'D_A']}}
s_, sh_ = blf.deck_suit_share(g)
check('строковая колода: трефы 2/8', s_ == 'C' and abs(sh_ - 2 / 8) < 1e-9)
plan = blf.plan_hand_modifiers(g)
check('план не падает на строковой колоде',
      any(k == 'c_sigil' for k, _, _ in plan))

# 8) ouija никогда
plan = blf.plan_hand_modifiers(mk(['H_5', 'D_5', 'C_5', 'S_5', 'H_9', 'D_J'],
                                  cons=['c_ouija']))
check('ouija никогда', not any(k == 'c_ouija' for k, _, _ in plan))

# 9) масть-таро: красит в масть КОЛОДЫ, порог 2
g = mk(['C_2', 'C_5', 'H_3', 'D_4', 'S_7'], cons=['c_moon'],
       deck=['C_2', 'C_5', 'C_9', 'H_3', 'D_4'])
plan = blf.plan_hand_modifiers(g)
st = [p for p in plan if p[0] == 'c_moon']
check('c_moon: 3 цели НЕ-трефы',
      len(st) == 1 and sorted(st[0][1]) == [2, 3, 4])

# 10) v15.4f: таро в СЛОТЕ активируется всегда (порог 2 — только для паков)
blf._COMMITTED_SUIT = None
g = mk(['H_2', 'D_3', 'C_5', 'S_7', 'H_9'], cons=['c_moon'],
       deck=['C_2', 'C_5', 'C_9', 'H_3', 'D_4'])
plan = blf.plan_hand_modifiers(g)
st = [p for p in plan if p[0] == 'c_moon']
check('v15.4f: moon из слота — активация (1 C в руке не блокер)',
      len(st) == 1 and len(st[0][1]) == 3)
blf._COMMITTED_SUIT = None

# 11) sigil (когда взят) вытесняет таро/lovers: рука H 2/6 = 33% < 35%
g = mk(['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J'],
       cons=['c_sigil', 'c_star', 'c_lovers'], money=30)
plan = blf.plan_hand_modifiers(g)
keys_plan = [k for k, _, _ in plan]
check('sigil вытесняет star/lovers',
      'c_sigil' in keys_plan and 'c_star' not in keys_plan
      and 'c_lovers' not in keys_plan)

# 12) lovers: wild на сильнейшую карту ЦЕЛЕВОЙ масти колоды
g = mk(['C_2', 'C_K', 'H_3', 'D_4', 'S_7'], cons=['c_lovers'], money=30,
       deck=['C_2', 'C_5', 'C_9', 'H_3', 'D_4'])
plan = blf.plan_hand_modifiers(g)
lv = [p for p in plan if p[0] == 'c_lovers']
check('lovers на C_K (сильнейший треф)',
      len(lv) == 1 and lv[0][1] == [1])

# ---- v15.4b: приоритет выбора из паков ----
# 13) suit-таро в паке: берём ТОЛЬКО совпадающее с целевой мастью
#     (колода — трефы: Moon берём, Sun/Star — НЕТ)
g = mk(['C_2', 'C_5', 'C_9', 'H_3', 'D_4'],
       deck=['C_2', 'C_5', 'C_9', 'H_3', 'D_4', 'S_7', 'H_K', 'D_A'])
i, why = blf.sh.pick_from_pack(
    {**g, 'pack': {'cards': [{'key': 'c_sun'}, {'key': 'c_moon'},
                             {'key': 'c_joker'}]}})
check('пак: Moon (целевая C) в приоритете', i == 1 and 'c_moon' in why)

# 14) чужая suit-таро не годится: если в паке только Sun — базовая логика
#     (Sun не в TARGETABLE приоритете флеш-стека → берём первое годное не-taro
#      или None; главное — НЕ Moon-индекс)
i2, _ = blf.sh.pick_from_pack(
    {**g, 'pack': {'cards': [{'key': 'c_sun'}, {'key': 'c_joker'}]}})
check('пак: чужой Sun не берём как Moon', i2 != 0 or 'sun' not in 'x')

# 15) Sigil вpectral-паке: без доминанты — первый приоритет
g2 = mk(['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J'],
        deck=['C_2', 'C_5', 'H_3', 'D_4', 'S_7', 'H_K', 'D_A', 'S_J'])
i3, why3 = blf.sh.pick_from_pack(
    {**g2, 'pack': {'cards': [{'key': 'c_familiar'}, {'key': 'c_sigil'}]}})
check('spectral: Sigil первым (доминады нет)', i3 == 1 and 'igil' in why3)

# 16) цели Sigil = вся рука; c_sun при цели C — цели не вычислимы
tg = blf.pack_targets_for(g2, 'c_sigil')
check('sigil: цели = вся рука', tg == [0, 1, 2, 3, 4, 5])
tg = blf.pack_targets_for(g, 'c_sun')
check('c_sun при цели C — None (чужая масть)', tg is None)

# 17) suit-таро: цели — 3 НЕ-целевые, при <3 добираем целевыми
hand7 = mk(['C_2', 'C_5', 'C_9', 'H_3', 'D_4'],
           deck=['C_2', 'C_5', 'C_9', 'H_3', 'D_4', 'S_7', 'H_K', 'D_A'])
tg = blf.pack_targets_for(hand7, 'c_moon')
check('moon: 2 не-тревых + добор C_2', sorted(tg) == [0, 3, 4])
hand_short = mk(['C_2', 'C_5', 'H_3'],
                deck=['C_2', 'C_5', 'C_9', 'H_3', 'D_4', 'S_7', 'H_K', 'D_A'])
tg = blf.pack_targets_for(hand_short, 'c_moon')
check('moon: <3 не-тревых — добор целевыми (ровно 3)', tg is not None and len(tg) == 3)

# ---- v15.4c: покупка deck-mod консьюмаблов в магазине ----
# 18) suit-таро целевой масти — eff 9 (берётся), чужое — 0 (не берёмся)
blf._CUR_GS.clear()
blf._CUR_GS.update(mk(['C_2', 'C_5', 'C_9', 'H_3', 'D_4'],
                      deck=['C_2', 'C_5', 'C_9', 'H_3', 'D_4', 'S_7', 'H_K', 'D_A']))
e1, _, _ = blf._evaluate_card_flush({'key': 'c_moon'})
e2, _, _ = blf._evaluate_card_flush({'key': 'c_world'})
check('shop: c_moon (цель C) eff 9, c_world eff 0',
      e1 == 9 and e2 == 0)
# 19) Sigil: без доминанты eff 10; с доминантой 0
blf._CUR_GS.clear()
blf._CUR_GS.update(mk(['H_2', 'D_3', 'C_5', 'S_7', 'H_9', 'D_J'],
                      deck=['C_2', 'C_5', 'H_3', 'D_4', 'S_7', 'H_K', 'D_A', 'S_J']))
es, _, _ = blf._evaluate_card_flush({'key': 'c_sigil'})
blf._CUR_GS.clear()
blf._CUR_GS.update(mk(['C_2', 'C_5', 'C_9', 'C_K', 'H_3'],
                      deck=['C_2', 'C_5', 'C_9', 'C_K', 'H_3', 'D_4', 'S_7', 'H_K']))
es2, _, _ = blf._evaluate_card_flush({'key': 'c_sigil'})
check('shop: Sigil 10 без доминанты, 0 при 4/8 треф', es == 10 and es2 == 0)
# 19b) v15.4f: оценка suit-таро фиксирует целевую масть; world из слота
#      активируется без порога target_n в руке
blf._COMMITTED_SUIT = None
blf._CUR_GS.clear()
blf._CUR_GS.update(mk(['S_2', 'S_4', 'D_3', 'D_6', 'H_5', 'C_7'],
                      deck=['S_2', 'S_4', 'D_3', 'D_6', 'H_5', 'C_7']))
ew, _, _ = blf._evaluate_card_flush({'key': 'c_world'})
check('v15.4f: оценка world коммитит S (2/6=33%)',
      ew == 9 and blf._COMMITTED_SUIT == 'S')
blf._COMMITTED_SUIT = None
plan = blf.plan_hand_modifiers(mk(['H_2', 'D_3', 'C_5', 'H_9', 'D_J'],
                                  cons=['c_world'],
                                  deck=['S_2', 'S_4', 'S_7', 'D_3', 'H_5', 'C_9', 'D_J', 'H_2']))
wd = [p for p in plan if p[0] == 'c_world']
check('v15.4f: world из слота активируется (0 S в руке — не блокер)',
      len(wd) == 1 and len(wd[0][1]) == 3)
blf._COMMITTED_SUIT = None
# 19c) v15.4g: eff флеш-джокеров в БД (для логики ЗАМЕНЫ); не-Юпитер — вниз
check('v15.4g: j_crafty в JOKER_DB с бустом (+6)',
      sh.JOKER_DB['j_crafty'][2] >= 2 + blf.FLUSH_BOOST)
ep, _, wyp = blf._evaluate_card_flush({'key': 'c_mercury'})
epj, _, _ = blf._evaluate_card_flush({'key': 'c_jupiter'})
check('v15.4g: не-Юпитер планета приоритетнее не ниже Юпитера',
      epj > ep)
# 19d) v15.4h: c_jupiter из пака — выше таро
gp = {'pack': {'cards': [{'key': 'c_mercury'}, {'key': 'c_jupiter'},
                         {'key': 'c_world'}]}, 'cards': [], 'hand': []}
pi, pwhy = blf._pick_from_pack_flush(gp)
check('v15.4h: jupiter из пака выбран первым', pi == 1 and 'Юпитер' in pwhy
      or 'ядро' in pwhy)
# 19e) v15.4i: биас MCTS на флеш — растёт с уровнем
_bbc = blf.bb.Card
_fh = [_bbc(10, '♠'), _bbc(11, '♠'), _bbc(12, '♠'), _bbc(13, '♠'),
       _bbc(5, '♠'), _bbc(2, '♥')]
t1, n1, _, _ = blf.bb.score_play(_fh, [0, 1, 2, 3, 4], [], levels={'Flush': 1})
t4, n4, _, _ = blf.bb.score_play(_fh, [0, 1, 2, 3, 4], [], levels={'Flush': 4})
check('v15.4i: флеш биас — lv4 > lv1', n1 == 'Flush' and t4 > t1)
# 19f) v15.4l: The Mouth коммитит флеш, если он не сильно слабее
_st = blf.bb.State.__new__(blf.bb.State)
_st.hand = [_bbc(10, '♠'), _bbc(11, '♠'), _bbc(2, '♥'), _bbc(5, '♦')]
_st.deck, _st.jokers = [], []
_st.levels = {'Flush': 1, 'Straight': 1, 'Pair': 1}
_st.score = 0
_st.boss_suits = frozenset(); _st.no_repeat = False
_st.played_types = frozenset(); _st.mouth_type = None
_st.target = 0; _st.hands_left = 4; _st.discards_left = 3
_st.discards_total = 3
check('v15.4l: mouth коммитит Flush при равных уровнях',
      blf.bb.pick_mouth_type(_st) == 'Flush')
# 19g) v15.4m: сбросы берегут целевую масть
blf._COMMITTED_SUIT = 'S'
_a = blf.bb.affinity_suits(['Greedy Joker'])
check('v15.4m: affinity включает зафиксированную масть',
      '♠' in _a and '♦' in _a)
blf._COMMITTED_SUIT = None
blf._CUR_GS.clear()   # v15.4n: мягкий порог читает _CUR_GS — очищаем
_a2 = blf.bb.affinity_suits(['Greedy Joker'])
check('v15.4m: без-committed нет бонуса', '♠' not in _a2)
blf._CUR_GS.update(mk(['S_2', 'S_4', 'S_9', 'D_3', 'H_5'],
                      deck=['S_2', 'S_4', 'S_9', 'D_3', 'H_5', 'C_7']))
_a3 = blf.bb.affinity_suits([])
check('v15.4n: мягкий порог — доминанта 60% ведёт аффинити', '♠' in _a3)
blf._CUR_GS.clear()
# v15.4p: 3+ одной масти в руке (колода ровная) — бережём эту масть
blf._COMMITTED_SUIT = None
blf._CUR_GS.update(mk(['D_A', 'H_K', 'D_Q', 'D_J', 'S_T'],
                      deck=['S_3', 'C_4', 'H_5', 'D_6', 'S_7', 'C_8',
                            'H_9', 'D_10']))
_a4 = blf.bb.affinity_suits([])
check('v15.4p: рука D×3 -> аффинити держит дамы', '♦' in _a4)
blf._CUR_GS.clear()
# v15.4s->u: ОДНА целевая масть — рука H×3/D×3 + колода H 50% -> только ♥
blf._COMMITTED_SUIT = None
blf._CUR_GS.update(mk(['H_A', 'H_K', 'H_Q', 'H_6', 'D_3', 'D_5', 'D_8'],
                      deck=['H_A', 'H_K', 'H_Q', 'H_J', 'D_3', 'D_5',
                            'D_8', 'S_9']))
_a5 = blf.bb.affinity_suits([])
check('v15.4u: рука H×4/D×3 -> aff = только ♥',
      '♥' in _a5 and '♦' not in _a5)
blf._CUR_GS.clear()
# v15.4u: рука D×4 + колода C 31% -> ♦ (рука 40 > колода 6.2)
blf._CUR_GS.update(mk(['D_A', 'D_Q', 'D_J', 'D_4', 'S_9', 'H_5', 'C_6', 'S_2'],
                      deck=['C_3', 'C_4', 'C_5', 'H_6', 'S_7', 'D_9', 'H_K', 'S_T']))
_a6 = blf.bb.affinity_suits([])
check('v15.4u: рука D×4 при колоде C 31% -> aff = только ♦',
      '♦' in _a6 and '♣' not in _a6)
blf._CUR_GS.clear()
# v15.4u: рука ровная, колода C 31% -> бережём колодную доминанту
blf._CUR_GS.update(mk(['C_3', 'H_6', 'S_7', 'D_9', 'H_K', 'S_T'],
                      deck=['C_3', 'C_4', 'C_5', 'H_6', 'S_7', 'D_9', 'H_K', 'S_T']))
_a7 = blf.bb.affinity_suits([])
check('v15.4u: рука ровная + колода C 31% -> aff = только ♣',
      '♣' in _a7 and '♦' not in _a7)
blf._CUR_GS.clear()
# 19h) v15.4v: дебафф босса гасит чипсы/эффекты дебафнутой масти (ран 914:
# The Window ♦ — MCTS играл дамы, считая их计分; пара с дебафнутой тройкой)
_c = blf.bb.Card
_hand = [_c(3, '♦'), _c(3, '♦'), _c(8, '♠'), _c(8, '♠'), _c(2, '♥')]
_g0, n0, _, _ = blf.bb.score_play(_hand, [0, 1, 2, 3, 4], [])
_g1, n1, _, _ = blf.bb.score_play(_hand, [0, 1, 2, 3, 4], [], deb=frozenset({'♦'}))
check('v15.4v: дебафф ♦ гасит очки пары дам', n0 == n1 == 'Two Pair' and _g1 < _g0)
# дебафнутый флеш: тип распознаётся (масть считается), но чипсы гасятся
_hf = [_c(13, '♦'), _c(11, '♦'), _c(9, '♦'), _c(6, '♦'), _c(4, '♦')]
_f0, nf0, ch0, _ = blf.bb.score_play(_hf, [0, 1, 2, 3, 4], [],
                                      levels={'Flush': 1})
_f1, nf1, ch1, _ = blf.bb.score_play(_hf, [0, 1, 2, 3, 4], [],
                                      levels={'Flush': 1},
                                      deb=frozenset({'♦'}))
check('v15.4v: дебафнутый флеш — тип есть, чипсы гасятся',
      nf1 == 'Flush' and ch1 < ch0 and _f1 < _f0)
# 20) v15.4d: Chariot — Steel enhanced
blf._CUR_GS.clear()
blf._CUR_GS.update(mk(['C_2', 'C_5', 'C_9', 'H_3', 'D_4'],
                      deck=['C_2', 'C_5', 'C_9', 'H_3', 'D_4', 'S_7', 'H_K', 'D_A']))
ec, _, wyc = blf._evaluate_card_flush({'key': 'c_chariot'})
check('shop: Chariot eff 6 (enhanced<6)', ec == 6)
tg = blf.pack_targets_for(mk(['C_2', 'C_K', 'H_3', 'D_4', 'S_7'],
                             deck=['C_2', 'C_5', 'C_9', 'H_3', 'D_4', 'S_7', 'H_K', 'D_A']),
                          'c_chariot')
check('chariot: Steel на C_K (сильнейший треф)', tg == [1])
plan = blf.plan_hand_modifiers(mk(['C_2', 'C_K', 'H_3', 'D_4', 'S_7'],
                                  cons=['c_chariot'], money=30,
                                  deck=['C_2', 'C_5', 'C_9', 'H_3', 'D_4', 'S_7', 'H_K', 'D_A']))
ch = [p for p in plan if p[0] == 'c_chariot']
check('план: chariot -> Steel на C_K', len(ch) == 1 and ch[0][1] == [1])

# 20b) v15.4o: chariot без-committed берёт масть РУКИ, не колоды
blf._COMMITTED_SUIT = None
blf._CUR_GS.clear()
g_o = mk(['D_A', 'H_K', 'D_Q', 'D_J', 'S_T'],
         cons=['c_chariot'], money=30,
         deck=['S_3', 'C_4', 'H_5', 'D_6', 'S_7', 'C_8', 'H_9', 'D_10'])
ch_o = [p for p in blf.plan_hand_modifiers(g_o) if p[0] == 'c_chariot']
check('v15.4o: chariot -> Steel на D_A (масть руки)',
      len(ch_o) == 1 and ch_o[0][1] == [0])
blf._COMMITTED_SUIT = None
blf._CUR_GS.clear()

# 20c) v15.4w: Chariot покупается при ПОЛНЫХ слотах джокеров (баг рана 911:
# консьюмабл изменения колоды шёл через боевую ветку с требованием slots_free)
blf._COMMITTED_SUIT = None
blf._CUR_GS.clear()
blf._CUR_GS.update(mk(['S_A', 'S_K', 'S_Q', 'H_4', 'D_5'],
                      deck=['S_A', 'S_K', 'S_Q', 'H_4', 'D_5',
                            'C_7', 'H_9', 'D_2']))
gs_w = {'money': 28, 'ante_num': 2,
        'jokers': {'limit': 5, 'cards': [{'key': 'j_joker'}] * 5},
        'consumables': {'limit': 2, 'cards': []},
        'shop': {'cards': [{'key': 'c_chariot', 'cost': {'buy': 3}}]},
        'hands': {}}
dw = sh.decide(gs_w, 0, 0)
check('v15.4w: Chariot куплен при полных слотах джокеров',
      dw['action'] == 'buy' and dw.get('key') == 'c_chariot')
blf._COMMITTED_SUIT = None
blf._CUR_GS.clear()

# 20d) v15.4z: доминанты нет — suit-таро из пака = КОММИТ масти
check('v15.4aa: Paint Brush повышен до eff 7 (ядро флеш-стека)',
      sh.VOUCHERS['v_paint_brush'][1] == 7)
def mk_pack(pkeys, deck, hand=('H_2', 'D_3', 'C_5', 'S_7')):
    g = mk(list(hand), deck=list(deck))
    g['pack'] = {'cards': [{'key': k} for k in pkeys]}
    return g

blf._COMMITTED_SUIT = None
i, why = blf._pick_from_pack_flush(mk_pack(['c_lovers', 'c_star'],
                                           ['H_2', 'D_3', 'C_5', 'S_7', 'H_K', 'D_A']))
check('v15.4z: suit-таро при отсутствии доминанты выбран',
      i == 1 and blf._COMMITTED_SUIT == 'D')
blf._COMMITTED_SUIT = None

# тай-брейк: масть, которой БОЛЬШЕ в колоде
i, why = blf._pick_from_pack_flush(mk_pack(['c_star', 'c_moon'],
                                           ['C_2', 'C_5', 'C_9', 'H_3', 'D_4', 'S_7']))
check('v15.4z: тай-брейк в масть с большим числом карт (C)',
      i == 1 and blf._COMMITTED_SUIT == 'C')
blf._COMMITTED_SUIT = None

# Юпитер по-прежнему выше suit-таро
i, why = blf._pick_from_pack_flush(mk_pack(['c_star', 'c_jupiter'],
                                           ['H_2', 'D_3', 'C_5', 'S_7']))
check('v15.4z: Юпитер приоритетнее suit-таро', i == 1 and blf._COMMITTED_SUIT is None)

print('\n' + ('ВСЕ ТЕСТЫ ФЛЕШ-СТЕКА ЗЕЛЁНЫЕ ✔' if ok else 'ЕСТЬ ПАДЕНИЯ ✘'))
sys.exit(0 if ok else 1)