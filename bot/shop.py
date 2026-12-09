# -*- coding: utf-8 -*-
"""
Магазин: оценка и политика покупок (v2 — двухфазная стратегия).

Стратегия юзера (08.12), две фазы, переключаются по кошельку:
  Фаза 1 «Выжить и накопить» (деньги < $25):
    - реболлы запрещены; копим на интерес ($1 за $5 при кэшауте, макс $5);
    - боевые джокеры покупаем ТОЛЬКО под угрозой: боевая сила ниже нормы
      анты (COMBAT_NEED); иначе теряем блайнд — и экономика не важна;
    - ослабленные пороги (eff >= 3, eff/$ >= 0.5) — жизнь дороже накоплений.
  Фаза 2 «Исследовать магазин» (деньги >= $25):
    - реболлим, пока после реболла остаётся >= REROLL_AGGRO_KEEP ($30),
    - приоритет покупок: синергии > xmult > бой > экономика;
    - экономика: не больше MAX_ECON_JOKERS (план юзера — 1-2 экон джокера
      к середине игры); покупки могут опускать кошелёк ниже $25.

Синергии (eff партнёра × SYNERGY_BONUS):
  Hanging Chad + Photograph / Sock and Buskin + Photograph /
  Sock and Buskin + Chad / Mime + Baron. (Blueprint не учитываем:
  порядок слотов через API не управляется.)

Планеты: каждая планета качает свою руку (точная таблица из enums.lua
мода). Ценность = прирост уровня × частота игры рукой, + бонус, если OUR
джокер триггерится на этой руке (ассоциация джокер↔планета, идея юзера:
j_jolly → Mercury). Уровни рук берём из gs['hands'] (gamestate.hands).

Каждое решение (и оценка ВСЕХ товаров) возвращается в bot_live и пишется
в bot_memory.json — это датасет для будущей value-функции.

Ключи джокеров/планет — точные, из исходников мода
(_mods_tmp/.../src/lua/utils/enums.lua), включая игровые опечатки.
"""

RESERVE = 4                # минимальная денежная подушка после покупки ($)
ECON_STABLE_MONEY = 25     # порог фазы 2 (экономика юзера)
REROLL_KEEP = 25           # фаза 2: реболлим только если после останется >=
REROLL_AGGRO_KEEP = 30     # фаза 2: агрессивный реболл, пока после реролла
                           # остаётся >= $30 (правило юзера 09.12: копить
                           # $50+ — неэффективно). С купленным Seed Money
                           # порог поднимается до $55 (бот передаёт
                           # aggro_keep=55 в decide — юзер, 08.12).
# Запрещённые к покупке ваучеры (правило юзера): Director's Cut сложен в
# применении — пока не трогаем.
BAN_VOUCHERS = {'v_directors_cut'}
MAX_ECON_JOKERS = 2        # мягкий лимит экономических джокеров
# Decay-джокеры (правило юзера 09.12): теряют ценность со временем.
# Полноценного джокера НЕ меняем на decay; берём только при свободном слоте;
# умирающий продаём заранее — вернуть деньги вместо бесплатного исчезновения.
DECAY_JOKERS = ('j_popcorn', 'j_ice_cream')
POPCORN_START, POPCORN_DECAY = 20, 4    # +20 mult, −4 за раунд
POPCORN_SELL_ROUND = 4                  # 20−4*4=4 mult осталось — умирает след. раунд
SYNERGY_BONUS = 1.75       # множитель eff для синергист-партнёра
THREAT_MIN_EFF = 3         # фаза 1 под угрозой: ослабленный порог eff
THREAT_MIN_VALUE = 0.5     # фаза 1 под угрозой: ослабленный порог eff/$
# Аварийный реролл (пересчёт после серии 407-416: 26 аварийных рероллов
# сожгли $130). Старая формула: threat() (сила < нормы анты) + остаток >= $2 —
# срабатывала в каждом магазине фазы 1 с анты 3 и выкашивала кошелёк.
# Новая: реролл только если отставание от нормы анты ощутимое (>= GAP) и
# после реролла остаётся достаточно на боевого джокера (>= FLOOR).
EMERG_REROLL_GAP = 6       # норма анты - боевая сила >= 6, иначе копить
EMERG_REROLL_FLOOR = 6     # минимум денег ПОСЛЕ реролла (джокер стоит $4-6)

# требуемая боевая сила (Σ eff боевых джокеров) по антам — модель угрозы.
# калибровка по серии v6: все поражения пришли с 0-1 боевым джокером.
COMBAT_NEED = {1: 4, 2: 8, 3: 14, 4: 20, 5: 26, 6: 30, 7: 34, 8: 40}

# синергист-пары (ключи джокеров)
SYNERGIES = [
    ('j_hanging_chad', 'j_photograph'),
    ('j_sock_and_buskin', 'j_photograph'),
    ('j_sock_and_buskin', 'j_hanging_chad'),
    ('j_mime', 'j_baron'),
    # v9 (юзер: синергии):
    ('j_mime', 'j_shoot_the_moon'),        # ретриггер фигурок в руке
    ('j_sock_and_buskin', 'j_smiley'),     # ретриггер фигурок + м за фигурку
    ('j_sock_and_buskin', 'j_scary_face'),
    ('j_smeared', 'j_greedy_joker'),       # ♥=♦: greedy срабатывает вдвое
    ('j_smeared', 'j_lusty_joker'),
    ('j_flash', 'j_chaos'),                # бесплатные реболлы -> растёт Flash
    ('j_astronomer', 'j_constellation'),   # бесплатные планеты -> растёт
    ('j_four_fingers', 'j_droll'),         # флеш по 4 картам
    ('j_four_fingers', 'j_tribe'),
    ('j_shortcut', 'j_crazy'),             # стриты легче -> Crazy стреляет
]

# v15.1: целевые таро, применимые в начале блайнда (plan_hand_modifiers,
# bot_live) — из Arcana-пака берём в слот консьюмбла
TARGETABLE_TAROT = [
    ('c_lovers', 'Lovers: wild на сильнейшую карту'),
    ('c_star', 'The Star: 3 карты -> бубны'),
    ('c_moon', 'The Moon: 3 карты -> трефы'),
    ('c_sun', 'The Sun: 3 карты -> черви'),
    ('c_world', 'The World: 3 карты -> пики'),
    ('c_hanged_man', 'Hanged Man: истончение (2 младшие карты)'),
]
# v15.1: спектральные карты, которые реально используем (приоритет выбора
# из Spectral-пака). Растящие/целевые -> слот, сработают в начале блайнда;
# soul -> слот джокера; black_hole -> активируется сразу.
SPECTRAL_USEFUL = [
    ('c_soul', 'Soul: легендарный джокер'),
    ('c_black_hole', 'Black Hole: +1 уровень всем рукам'),
    ('c_familiar', 'Familiar: жечь 1 + 3 улучшенных (рука растёт)'),
    ('c_grim', 'Grim: жечь 1 + улучшенные фигурки'),
    ('c_incantation', 'Incantation: жечь 1 + 2 улучшенных'),
    ('c_sigil', 'Sigil: вся рука -> 1 масть (флеш-база)'),
    ('c_immolate', 'Immolate: $20 + сжечь 5 карт'),
]
SPECTRAL_KEYS = {k for k, _ in SPECTRAL_USEFUL}

# планета -> рука (и прирост +mult, +chips за уровень) — из enums.lua мода
PLANET_HANDS = {'c_mercury': 'Pair', 'c_venus': 'Three of a Kind',
                'c_earth': 'Full House', 'c_mars': 'Four of a Kind',
                'c_jupiter': 'Flush', 'c_saturn': 'Straight',
                'c_uranus': 'Two Pair', 'c_neptune': 'Straight Flush',
                'c_pluto': 'High Card', 'c_ceres': 'Flush House',
                'c_eris': 'Flush Five', 'c_planet_x': 'Five of a Kind'}
PLANET_GAIN = {'c_mercury': (1, 15), 'c_venus': (2, 20), 'c_earth': (2, 25),
               'c_mars': (3, 30), 'c_jupiter': (2, 15), 'c_saturn': (3, 30),
               'c_uranus': (1, 20), 'c_neptune': (4, 40), 'c_pluto': (1, 10),
               'c_ceres': (4, 40), 'c_eris': (3, 50), 'c_planet_x': (3, 35)}
# на какую руку «заточен» боевой джокер (ассоциация с планетами)
JOKER_HANDS = {'j_jolly': 'Pair', 'j_sly': 'Pair', 'j_duo': 'Pair',
               'j_zany': 'Three of a Kind', 'j_wily': 'Three of a Kind',
               'j_trio': 'Three of a Kind', 'j_mad': 'Two Pair',
               'j_clever': 'Two Pair', 'j_crazy': 'Straight',
               'j_devious': 'Straight', 'j_order': 'Straight',
               'j_droll': 'Flush', 'j_crafty': 'Flush', 'j_tribe': 'Flush',
               'j_family': 'Four of a Kind'}
# примерная доля играющих рук (частота для ценности планет)
# High Card — НЕ 0.20: его играются только когда больше нечего (мусорная
# рука-вынужденное); иначе планета Pluto выглядела «выгодной» (ран 503:
# $3 на High Card вместо качающихся флеш/фулл-хаусов).
HAND_FREQ = {'Pair': 0.45, 'Two Pair': 0.25, 'Three of a Kind': 0.15,
             'Straight': 0.10, 'Flush': 0.12, 'Full House': 0.06,
             'Four of a Kind': 0.03, 'High Card': 0.03,
             'Straight Flush': 0.01, 'Five of a Kind': 0.005,
             'Flush House': 0.005, 'Flush Five': 0.002}
# руки, которые сложно собрать — НЕ считаем своими (правило юзера)
RARE_HANDS = {'Straight Flush', 'Flush Five', 'Flush House'}
# «рука СОДЕРЖИТ X» (механика Balatro): каре содержит пару и тройку, но НЕ две
# пары; фулл-хаус содержит пару, две пары и тройку; стрит-флеш — стрит и флеш.
# Урок рана 403: без этого Wily «не видел» тройку внутри фулл-хауса/каре.
HAND_CONTAINS = {
    'Pair': {'Pair'},
    'Two Pair': {'Pair', 'Two Pair'},
    'Three of a Kind': {'Pair', 'Three of a Kind'},
    'Straight': {'Straight'},
    'Flush': {'Flush'},
    'Full House': {'Pair', 'Two Pair', 'Three of a Kind', 'Full House'},
    'Four of a Kind': {'Pair', 'Three of a Kind', 'Four of a Kind'},
    'Five of a Kind': {'Pair', 'Three of a Kind', 'Five of a Kind'},
    'Straight Flush': {'Straight', 'Flush', 'Straight Flush'},
    'Flush House': {'Pair', 'Two Pair', 'Three of a Kind', 'Full House', 'Flush'},
    'Flush Five': {'Pair', 'Three of a Kind', 'Five of a Kind'},
}
def hand_contains(name, need):
    """Содержит ли рука `name` рука-триггер `need` (для 'содержит'-жокеров)."""
    return need in HAND_CONTAINS.get(name, set())

def hand_value(name, h, owned_keys):
    """Оценка силы руки: (чипсы + ~карты) × (мульти + бонусы наших джокеров).

    Уровни и базовые chips/mult — динамически из gs['hands'] (run info).
    Джокеры, заточенные под руку (JOKER_HANDS), добавляют свой eff к mult —
    поэтому пара с Jolly перестаёт быть мусорной рукой (идея юзера).
    """
    chips = (h or {}).get('chips', 0) or 0
    mult = (h or {}).get('mult', 0) or 0
    bonus = 0
    for k in owned_keys:
        if hand_contains(name, JOKER_HANDS.get(k)):
            info = JOKER_DB.get(k)
            if info and info[1] in ('mult', 'xmult'):
                bonus += info[2]
    return (chips + 30) * (mult + bonus)

def top_hand(hands_data, owned_keys):
    """Топовая («своя») рука: максимум сила×частота среди собираемых рук."""
    best = None
    for name, h in (hands_data or {}).items():
        if name in RARE_HANDS:
            continue
        v = hand_value(name, h, owned_keys) * HAND_FREQ.get(name, 0.05)
        if best is None or v > best[1]:
            best = (name, v)
    return best[0] if best else None

# key -> (название, категория, eff)
# категории: mult / xmult / chips / scaling / econ / util / bad
JOKER_DB = {
    # --- базовые/common ---
    'j_joker':            ('Joker', 'mult', 4),
    'j_greedy_joker':     ('Greedy Joker (+3м за ♦)', 'mult', 3),
    'j_lusty_joker':      ('Lusty Joker (+3м за ♥)', 'mult', 3),
    'j_wrathful_joker':   ('Wrathful Joker (+3м за ♠)', 'mult', 3),
    'j_gluttenous_joker': ('Gluttonous Joker (+3м за ♣)', 'mult', 3),
    'j_jolly':            ('Jolly Joker (+8м пара)', 'mult', 5),
    'j_zany':             ('Zany Joker (+12м тройка)', 'mult', 3),
    'j_mad':              ('Mad Joker (+10м две пары)', 'mult', 3),
    'j_crazy':            ('Crazy Joker (+12м стрит)', 'mult', 2),
    'j_droll':            ('Droll Joker (+10м флеш)', 'mult', 2),
    'j_sly':              ('Sly Joker (+50ч пара)', 'chips', 3),
    'j_wily':             ('Wily Joker (+100ч тройка)', 'chips', 4),
    'j_clever':           ('Clever Joker (+80ч две пары)', 'chips', 3),
    'j_devious':          ('Devious Joker (+100ч стрит)', 'chips', 2),
    'j_crafty':           ('Crafty Joker (+80ч флеш)', 'chips', 2),
    'j_half':             ('Half Joker (+20м <=3 карт)', 'mult', 2),
    'j_banner':           ('Banner (+30ч за сброс)', 'chips', 4),
    'j_mystic_summit':    ('Mystic Summit (+15м при 0 сбросов)', 'mult', 5),
    'j_misprint':         ('Misprint (+0-23м)', 'mult', 5),
    'j_raised_fist':      ('Raised Fist (х2 ранг мин. карты)', 'mult', 3),
    'j_fibonacci':        ('Fibonacci (+8м A,2,3,5,8)', 'mult', 5),
    'j_scary_face':       ('Scary Face (+30ч фигурки)', 'chips', 2),
    'j_abstract':         ('Abstract Joker (+3м за джокера)', 'scaling', 4),
    'j_even_steven':      ('Even Steven (+4м чётные)', 'mult', 3),
    'j_odd_todd':         ('Odd Todd (+31ч нечётные)', 'chips', 2),
    'j_scholar':          ('Scholar (A: +20ч +4м)', 'mult', 2),
    'j_smiley':           ('Smiley (+5м фигурки)', 'mult', 4),
    'j_walkie_talkie':    ('Walkie Talkie (10/4: +10ч +4м)', 'mult', 3),
    'j_arrowhead':        ('Arrowhead (♠ +50ч)', 'chips', 3),
    'j_onyx_agate':       ('Onyx Agate (♣ +7м)', 'mult', 3),
    # --- xmult ---
    'j_duo':              ('Duo (x2 пара)', 'xmult', 6),
    'j_trio':             ('Trio (x3 тройка)', 'xmult', 8),
    'j_family':           ('Family (x4 quadruple)', 'xmult', 5),
    'j_order':            ('Order (x3 стрит)', 'xmult', 5),
    'j_tribe':            ('Tribe (x2 флеш)', 'xmult', 4),
    'j_cavendish':        ('Cavendish (x3)', 'xmult', 10),
    'j_blackboard':       ('Blackboard (x3 всё ♠/♣)', 'xmult', 5),
    'j_photograph':       ('Photograph (первая фигурка x2)', 'xmult', 4),
    'j_seeing_double':    ('Seeing Double (x2 ♣+другая масть)', 'xmult', 4),
    'j_ancient':          ('Ancient (масть x1.5)', 'xmult', 6),
    # Ramen: x2 ТАЕТ (−0.01м за сброшенную карту, −0.1 за руку). eff 8 вёл
    # бота к сделке «Ramen вместо растущего Ride the Bus» — смертельный кейс
    # рана 401. Честная цена — после таяния это x1.3-хвост.
    'j_ramen':            ('Ramen (x2, быстро тает!)', 'xmult', 3),
    'j_triboulet':        ('Triboulet (K/Q x2)', 'xmult', 6),
    'j_flower_pot':       ('Flower Pot (x3 все 4 масти)', 'xmult', 3),
    'j_acrobat':          ('Acrobat (x3 последняя рука)', 'xmult', 4),
    'j_card_sharp':       ('Card Sharp (x3 та же рука)', 'xmult', 4),
    # --- растущие движки ---
    'j_green_joker':      ('Green Joker (+1м/рука)', 'scaling', 6),
    'j_ride_the_bus':     ('Ride the Bus (растёт)', 'scaling', 4),
    'j_popcorn':          ('Popcorn (+20м, −4/раунд)', 'scaling', 6),
    'j_ice_cream':        ('Ice Cream (+100ч, −5ч/рука)', 'scaling', 3),
    'j_blue_joker':       ('Blue Joker (+2ч за карту колоды)', 'scaling', 4),
    'j_runner':           ('Runner (растёт на стритах)', 'scaling', 3),
    'j_trousers':         ('Trousers (+2м две пары, растёт)', 'scaling', 3),
    'j_castle':           ('Castle (растёт на масти)', 'scaling', 2),
    'j_square':           ('Square (+4ч за 4 карты)', 'scaling', 2),
    'j_wee':              ('Wee Joker (растёт на 2ках)', 'scaling', 2),
    'j_obelisk':          ('Obelisk (x0.2 без частой руки)', 'scaling', 3),
    'j_campfire':         ('Campfire (x0.25 за продажу)', 'scaling', 4),
    'j_constellation':    ('Constellation (x0.1 за планету)', 'scaling', 3),
    'j_hologram':         ('Hologram (x0.25 за карту в колоде)', 'scaling', 3),
    'j_ceremonial':       ('Ceremonial (съедает соседа)', 'scaling', 3),
    'j_bull':             ('Bull (+2ч за $1)', 'scaling', 2),
    'j_bootstraps':       ('Bootstraps (+2м за $5)', 'scaling', 3),
    'j_erosion':          ('Erosion (+4м за минус карту)', 'scaling', 3),
    'j_stencil':          ('Joker Stencil (x1 за пустой слот)', 'scaling', 4),
    # --- экономика ---
    'j_golden':           ('Golden Joker (+$4/раунд)', 'econ', 4),
    'j_rocket':           ('Rocket (+$1, растёт)', 'econ', 3),
    'j_egg':              ('Egg (растёт цена продажи)', 'econ', 2),
    'j_to_the_moon':      ('To the Moon (проценты)', 'econ', 3),
    'j_delayed_grat':     ('Delayed Gratification ($2/сброс)', 'econ', 3),
    'j_faceless':         ('Faceless ($5 за 3 фигурки)', 'econ', 3),
    'j_business':         ('Business (fig 1/2 $2)', 'econ', 2),
    'j_reserved_parking': ('Reserved Parking ($ за фигурки)', 'econ', 2),
    'j_rough_gem':        ('Rough Gem (♦ $1)', 'econ', 2),
    'j_matador':          ('Matador ($8 на боссе)', 'econ', 2),
    'j_trading':          ('Trading Card ($3)', 'econ', 2),
    'j_flash':            ('Flash (+2м за реболл)', 'econ', 2),
    # --- утилиты ---
    'j_juggler':          ('Juggler (+1 рука)', 'util', 3),
    'j_drunkard':         ('Drunkard (+1 сброс)', 'util', 3),
    'j_four_fingers':     ('Four Fingers (флеш/стрит по 4)', 'util', 4),
    'j_shortcut':         ('Shortcut (стрит с пропусками)', 'util', 2),
    'j_splash':           ('Splash (считаются все карты)', 'util', 3),
    'j_mime':             ('Mime (ретриггер в руке)', 'util', 3),
    'j_hack':             ('Hack (ретриггер 2-5)', 'util', 4),
    'j_sock_and_buskin':  ('Sock and Buskin (ретриггер фигурок)', 'util', 5),
    'j_selzer':           ('Selzer (ретриггер 10 рук)', 'util', 5),
    'j_hanging_chad':     ('Hanging Chad (ретриггер 1-й карты)', 'util', 4),
    'j_mr_bones':         ('Mr. Bones (страховка)', 'util', 3),
    'j_chicot':           ('Chicot (отмена босса)', 'util', 4),
    'j_luchador':         ('Luchador (выключить босса)', 'util', 3),
    'j_burglar':          ('Burglar (+3 руки, -сбросы)', 'util', 2),
    'j_riff_raff':        ('Riff-Raff (2 бесплатных джокера)', 'util', 5),
    'j_burnt':            ('Burnt (качает сброшенную руку)', 'util', 3),
    'j_baron':            ('Baron (K в руке x1.5)', 'util', 4),
    'j_shoot_the_moon':   ('Shoot the Moon (Q в руке +13м)', 'util', 5),
    'j_blueprint':        ('Blueprint (копия правого)', 'util', 3),
    'j_brainstorm':       ('Brainstorm (копия левого)', 'util', 3),
    'j_astronomer':       ('Astronomer (планеты бесплатно)', 'util', 2),
    # --- добор из полного enums-списка (v9, юзер: слепота к джокерам) ---
    'j_space':            ('Space (1/4: уровень руки!)', 'util', 5),
    'j_dusk':             ('Dusk (ретриггер последней руки)', 'util', 4),
    'j_hiker':            ('Hiker (+5ч за карту, навсегда)', 'scaling', 4),
    'j_vagabond':         ('Vagabond (Таро при игре <= $4)', 'econ', 4),
    'j_stuntman':         ('Stuntman (+250ч, -2 руки)', 'chips', 4),
    'j_smeared':          ('Smeared (♥=♦, ♠=♣ для мастей)', 'util', 4),
    'j_baseball':         ('Baseball (Uncommon x1.5)', 'xmult', 3),
    'j_throwback':        ('Throwback (x0.25 за пропуск бллайнда)', 'xmult', 3),
    'j_lucky_cat':        ('Lucky Cat (x0.25 за Lucky)', 'scaling', 3),
    'j_todo_list':        ('To Do List ($4 за нужную руку)', 'econ', 3),
    'j_chaos':            ('Chaos (бесплатный реболл)', 'econ', 2),
    'j_8_ball':           ('8 Ball (1/4: Таро за 8ку)', 'econ', 2),
    'j_superposition':    ('Superposition (Таро за стрит с A)', 'econ', 2),
    'j_cloud_9':          ('Cloud 9 ($ за 9ки в колоде)', 'econ', 2),
    'j_satellite':        ('Satellite ($ за уникальные планеты)', 'econ', 2),
    'j_gift':             ('Gift (+$1 цены продажи всего)', 'econ', 2),
    'j_mail':             ('Mail ($5 за ранг, ротация)', 'econ', 3),
    'j_ticket':           ('Ticket ($4 за Gold)', 'econ', 2),
    'j_hallucination':    ('Hallucination (1/2: Таро из пака)', 'econ', 3),
    'j_cartomancer':      ('Cartomancer (Таро за бллайнд)', 'econ', 3),
    'j_vampire':          ('Vampire (x0.1 за Enhancement)', 'scaling', 2),
    'j_fortune_teller':   ('Fortune Teller (+1м за Таро)', 'scaling', 2),
    'j_glass':            ('Glass (x0.75 за разбитое стекло)', 'scaling', 3),
    'j_hit_the_road':     ('Hit the Road (x0.5 за сброшенных J)', 'scaling', 2),
    'j_steel_joker':      ('Steel Joker (x0.2 за Steel)', 'scaling', 2),
    'j_red_card':         ('Red Card (+3м за пропуск пака)', 'scaling', 2),
    'j_caino':            ('Caino (x1 за сожжённую фигурку)', 'scaling', 2),
    'j_yorick':           ('Yorick (x1 за 23 сброшенных J)', 'scaling', 2),
    'j_swashbuckler':     ('Swashbuckler (+м за продажу других)', 'scaling', 3),
    'j_supernova':        ('Supernova (+м за игру той же руки)', 'scaling', 2),
    'j_idol':             ('Idol (конкретная карта x2)', 'xmult', 2),
    'j_loyalty_card':     ('Loyalty Card (x4 каждые 6 рук)', 'xmult', 2),
    'j_bloodstone':       ('Bloodstone (♥ x1.5, шанс 1/2)', 'xmult', 2),
    'j_drivers_license':  ("Driver's License (x3 если 16+ Enh)", 'xmult', 3),
    'j_pareidolia':       ('Pareidolia (все карты — фигурки)', 'util', 3),
    'j_merry_andy':       ('Merry Andy (+3 сброса, -1 рука)', 'util', 2),
    'j_ring_master':      ('Ring Master (дубли в магазине)', 'util', 2),
    'j_oops':             ('Oops (шансы x2)', 'util', 3),
    'j_perkeo':           ('Perkeo (negative-копия консьюмабла)', 'util', 3),
    'j_dna':              ('DNA (копия первой карты руки)', 'util', 3),
    'j_stone':            ('Stone (+25ч за Stone-карты)', 'chips', 1),
    'j_troubadour':       ('Troubadour (+2 руки, -1/раунд)', 'util', 1),
    'j_invisible':        ('Invisible (копия джокера через 2 р.)', 'util', 2),
    'j_midas_mask':       ('Midas Mask (фигурки -> Gold)', 'util', 1),
    'j_certificate':      ('Certificate (случайная запечатанная)', 'util', 1),
    'j_marble':           ('Marble (Stone-карта за бллайнд)', 'util', 1),
    'j_seance':           ('Seance (Spectral за стрит-флеш)', 'util', 1),
    'j_sixth_sense':      ('Sixth Sense (6 -> Spectral)', 'util', 1),
    # --- заведомо плохо/[op] для нашей стратегии ---
    'j_credit_card':      ('Credit Card (долг)', 'bad', -5),
    'j_madness':          ('Madness (уничтожает джокера)', 'bad', -5),
    'j_diet_cola':        ('Diet Cola (продажа->тег)', 'bad', -5),
    'j_turtle_bean':      ('Turtle Bean (тает)', 'bad', -5),
    'j_gros_michel':      ('Gros Michel (+15м, 1/6 умрёт)', 'mult', 8),
}

def joker_info(key):
    """(название, категория, eff) или None."""
    return JOKER_DB.get(key)

def shop_items(gs):
    """Упорядоченный список [(позиция, карточка), ...] секции магазина.

    В JSON карты могут прийти списком или dict с числовыми ключами —
    на всякий случай сортируем по ключу.
    """
    return _items_of(gs.get('shop'))

def _items_of(area_data):
    area = area_data or {}
    cards = area.get('cards')
    if isinstance(cards, dict):
        cards = [cards[k] for k in sorted(cards, key=lambda x: int(x))]
    return list(enumerate(cards or []))

# ---- ваучеры: ключ -> (название, eff). eff в той же шкале, что у джокеров. ----
VOUCHERS = {
    'v_telescope':       ('Telescope: Celestial -> планеты топ-руки', 8),
    'v_hieroglyph':      ('Hieroglyph: -1 ante, -1 рука/раунд', 8),
    'v_grabber':         ('Grabber: +1 рука за раунд', 7),
    'v_overstock_plus':  ('Overstock Plus: +1 слот магазина', 6),
    'v_liquidation':     ('Liquidation: -50% цены', 6),
    'v_overstock_norm':  ('Overstock: +1 слот магазина', 5),
    'v_crystal_ball':    ('Crystal Ball: +1 слот консьюмбла', 5),
    'v_wasteful':        ('Wasteful: +1 сброс за раунд', 5),
    'v_seed_money':      ('Seed Money: кэп интереса $10', 5),
    'v_clearance_sale':  ('Clearance Sale: -25% цены', 4),
    'v_planet_merchant': ('Planet Merchant: планеты 2x', 4),
    'v_reroll_glut':     ('Reroll Glut: реболл -$2', 4),
    'v_directors_cut':   ("Director's Cut: реболл босса $10", 4),
    'v_reroll_surplus':  ('Reroll Surplus: реболл -$2', 3),
    'v_tarot_merchant':  ('Tarot Merchant: таро 2x', 3),
    'v_paint_brush':     ('Paint Brush: +1 карта руки', 3),
    'v_magic_trick':     ('Magic Trick: карты в магазине', 3),
    'v_glow_up':         ('Glow Up: фольга 4x', 3),
    'v_omen_globe':      ('Omen Globe: спектральные в Arcana', 2),
    'v_hone':            ('Hone: фольга 2x', 2),
    'v_blank':           ('Blank', 0),
}

def synergy_partner(key, owned_keys):
    """Партнёр ли джокер к синергии с кем-то из НАШИХ (по ключам)."""
    for a, b in SYNERGIES:
        if (key == a and b in owned_keys) or (key == b and a in owned_keys):
            return True
    return False

def xmult_scale(owned_keys):
    """Коэффициент ценности xmult-джокеров (правило юзера 09.12).

    Формула очков: чипсы × mult × Π(xmult) — множитель стоит тем дороже,
    чем сильнее аддитивная сборка. Коэффициент = 1 + (боевая мощь НЕ-xmult
    джокеров сборки)/30, кэп ×2.5. Без джокеров в слотах коэффициент 1.

    Если в сборке уже ЕСТЬ +mult-джокеры — базовый мультипликатор руки мал,
    и xmult способен тащить ран соло: дополнительный множитель ×1.5 (кэп
    остаётся 2.5)."""
    cp = 0
    has_add_mult = False
    for k in owned_keys:
        info = JOKER_DB.get(k)
        if (info and info[1] in ('mult', 'chips', 'scaling')
                and info[2] > 0):
            cp += info[2]
        if info and info[1] == 'mult' and info[2] > 0:
            has_add_mult = True
    f = min(2.5, 1.0 + cp / 30.0)
    if has_add_mult:
        f = min(2.5, f * 1.5)
    return f

def planet_value(key, owned_keys, hands_data, top=None):
    """Ценность планеты (eff): прирост руки × частота (+ бонусы за контекст)."""
    hand = PLANET_HANDS.get(key)
    if not hand:
        return 0, ''
    if hand in RARE_HANDS:
        return 0, hand    # редкие руки не качаем (правило юзера)
    dm, dc = PLANET_GAIN.get(key, (1, 10))
    freq = HAND_FREQ.get(hand, 0.05)
    lvl = (hands_data.get(hand) or {}).get('level', 1)
    e = (dm * 6 + dc * 0.4) * freq * (1.5 if lvl <= 2 else 1.0)
    syn = any(hand_contains(hand, JOKER_HANDS.get(k)) for k in owned_keys)
    if syn:
        e += 3    # ассоциация джокер↔планета: рука — наша играющая
    if top == hand:
        e += 3    # рука — наша топ-комбинация этого рана
    return round(e), hand

# j_oops множит только СУЩЕСТВУЮЩИЕ вероятности (1/4 -> 1/2 и т.п.).
# Без источника вероятностей в колоде это мёртвый слот (урок рана 402:
# купил Oops при нуле вероятностных джокеров — ноль пользы за $4).
PROB_JOKERS = {'j_8_ball', 'j_bloodstone', 'j_lucky_cat', 'j_hallucination'}

def evaluate_card(card, owned_keys=(), hands_data=None, top=None):
    """Оценка одной карточки магазина: (eff, категория, причина)."""
    hands_data = hands_data or {}
    key = card.get('key', '')
    info = joker_info(key)
    if info is not None:
        name, tag, eff = info
        if key == 'j_oops' and not (PROB_JOKERS & set(owned_keys)):
            eff = 1   # нечего множительить — не берём
        if tag == 'xmult' and owned_keys:
            # xmult дорожает вместе со сборкой (юзер 09.12)
            f = xmult_scale(owned_keys)
            if f > 1.01:
                eff = round(eff * f)
                name = f'{name} [сборка ×{f:.1f}]'
        return eff, tag, f'{name}: eff≈{eff}'
    if key in PLANET_HANDS:
        e, hand = planet_value(key, owned_keys, hands_data, top)
        return e, 'planet', f'планета {key}: {hand} lvl+1 (eff≈{e})'
    if key.startswith('j_'):
        return 1, 'unknown', f'неизвестный джокер {key} — не берём'
    return 0, 'other', 'не джокер/планета — в v2 не покупаем'

def joker_reorder(keys):
    """Порядок джокеров для скоринга (правило юзера 09.12).

    Джокеры применяются слева направо, поэтому аддитивные эффекты
    (+mult/+chips/скалинг) должны стоять ДО умножающих: (x+5)*2 всегда
    больше, чем x*2+5 (пример: Smiley Face до Photograph). Возвращает
    список текущих индексов в новом порядке либо None, если порядок уже
    верный."""
    def rk(i):
        info = JOKER_DB.get(keys[i])
        return (1 if info and info[1] == 'xmult' else 0, i)
    order = sorted(range(len(keys)), key=rk)
    return order if order != list(range(len(keys))) else None

def combat_power(owned_keys):
    """Σ eff боевых джокеров (mult/xmult/chips/scaling) — оценка силы."""
    s = 0
    for k in owned_keys:
        info = JOKER_DB.get(k)
        if info and info[1] in ('mult', 'xmult', 'chips', 'scaling'):
            s += info[2]
    return s

def threat(gs, owned_keys):
    """Угроза потерять ближайший блайнд: боевая сила ниже нормы анты."""
    ante = gs.get('ante_num', 1)
    return combat_power(owned_keys) < COMBAT_NEED.get(ante, 40)

def pack_buy_plan(gs, buffoons_bought=0):
    """Покупать ли пак (v2). Приоритет:
      1) Buffoon (джокеры) — ПЕРВЫЙ пак (после первого блайнда) покупаем
         ВСЕГДА (правило юзера); последующие — как обычные джокеры: фаза 2
         (после покупки >= $25) либо опасная ситуация (угроза блайнда);
      2) Celestial (планеты) — только фаза 2, с запасом money-price >= $25.

    Возвращает {'idx','key','price','why'} или None. Не больше одного
    пака за визит (следит bot_live).
    """
    money = gs.get('money', 0) or 0
    jok = gs.get('jokers') or {}
    owned = jok.get('cards') or []
    slots_free = (jok.get('limit', 5) or 5) - len(owned)
    packs = gs.get('packs') or {}
    cards = packs.get('cards')
    if isinstance(cards, dict):
        cards = [cards[k] for k in sorted(cards, key=lambda x: int(x))]
    cards = cards or []
    for pos, c in enumerate(cards):
        key = c.get('key', '')
        price = ((c.get('cost') or {}).get('buy')) or 0
        if key.startswith('p_buffoon') and slots_free > 0:
            if buffoons_bought == 0:
                # первый Buffoon-пак за ран — обязательная покупка
                if money >= price:
                    return {'idx': pos, 'key': key, 'price': price,
                            'why': 'Buffoon-пак: ПЕРВЫЙ — обязательная покупка '
                                   '(правило юзера)'}
            elif money - price >= REROLL_KEEP:
                return {'idx': pos, 'key': key, 'price': price,
                        'why': 'Buffoon-пак: фаза 2 (после покупки >= $25)'}
            elif (threat(gs, [c.get('key') for c in owned])
                    and money - price >= RESERVE):
                return {'idx': pos, 'key': key, 'price': price,
                        'why': 'Buffoon-пак: угроза блайнда — как боевой джокер'}
    if money >= ECON_STABLE_MONEY:
        for pos, c in enumerate(cards):
            key = c.get('key', '')
            price = ((c.get('cost') or {}).get('buy')) or 0
            if key.startswith('p_celestial') and money - price >= REROLL_KEEP:
                return {'idx': pos, 'key': key, 'price': price,
                        'why': 'Celestial-пак: шанс на планету для наших рук'}
        # v15.1 (ошибка юзера 10.12: «не открываешь спектрал паки»):
        # Spectral-пак в фазе 2 — Familiar/Grim/Incantation растят руку,
        # Black Hole качает уровни, Soul даёт легендарку. Нужно хотя бы
        # одно действие: свободный слот консьюмбла ИЛИ джокера.
        cons_area = gs.get('consumables') or {}
        ccards = cons_area.get('cards')
        if isinstance(ccards, dict):
            ccards = [ccards[k] for k in sorted(ccards, key=lambda x: int(x))]
        cons_free = len(ccards or []) < (cons_area.get('limit', 2) or 2)
        if cons_free or slots_free > 0:
            for pos, c in enumerate(cards):
                key = c.get('key', '')
                price = ((c.get('cost') or {}).get('buy')) or 0
                if (key.startswith('p_spectral')
                        and money - price >= REROLL_KEEP):
                    return {'idx': pos, 'key': key, 'price': price,
                            'why': 'Spectral-пак: растящие карты/Black Hole/Soul'}
        # Arcana-пак (таро) — фаза 2: годные таро (слот джокера, планеты
        # через High Priestess, удвоение денег через Hermit)
        for pos, c in enumerate(cards):
            key = c.get('key', '')
            price = ((c.get('cost') or {}).get('buy')) or 0
            if key.startswith('p_arcana') and money - price >= REROLL_KEEP:
                return {'idx': pos, 'key': key, 'price': price,
                        'why': 'Arcana-пак: годные таро (слот/планеты/деньги)'}
    else:
        # v14.1 (серии 511-517: три смерти с недобором при уровнях рук
        # 1-2 — планет не хватало, т.к. Celestial-пак только фаза 2, а
        # фаза 2 в начале рана не наступает после Buffoon/Arcana): под
        # угрозой блайнда Celestial берём как боевой джокер — планета
        # поднимает уровень топ-руки, это прямое усиление боя.
        thr_owned = threat(gs, [c.get('key') for c in owned])
        if thr_owned:
            for pos, c in enumerate(cards):
                key = c.get('key', '')
                price = ((c.get('cost') or {}).get('buy')) or 0
                if key.startswith('p_celestial') and money - price >= RESERVE:
                    return {'idx': pos, 'key': key, 'price': price,
                            'why': 'Celestial-пак: угроза блайнда — '
                                   'планета для уровня топ-руки'}
    return None

def pick_from_pack(gs, exclude=frozenset()):
    """Что выбрать из открытого пака. Возвращает (idx|None, why).

    Buffoon: джокер с максимальным eff (если есть слот и eff >= 3).
    Celestial: планета с лучшим eff для НАШИХ рук (топ-рука, ассоциации);
    редкие руки (SF/FF/FH) не рассматриваем.
    Arcana: «простые» таро + v15.1 целевые (Lovers/масти/Hanged Man) —
    в слот консьюмбла, сработают в начале блайнда (plan_hand_modifiers).
    Spectral (v15.1): Familiar/Grim/Incantation/Sigil/Immolate в слот,
    Soul — при слоте джокера, Black Hole — сразу.
    exclude: индексы карт, которые уже пробовали взять и не вышли
    (бот добавляет при «пак ещё открыт» и пробует следующую карту).
    """
    pack = gs.get('pack') or {}
    cards = pack.get('cards')
    if isinstance(cards, dict):
        cards = [cards[k] for k in sorted(cards, key=lambda x: int(x))]
    cards = cards or []
    owned_keys = [c.get('key') for c in (gs.get('jokers') or {}).get('cards') or []]
    jok = gs.get('jokers') or {}
    slots_free = (jok.get('limit', 5) or 5) - len(owned_keys)
    # джокер-пак?
    if any(c.get('set') == 'JOKER' or c.get('key', '').startswith('j_')
           for c in cards):
        if slots_free <= 0:
            return None, 'нет свободных слотов джокера'
        best = None
        for i, c in enumerate(cards):
            if i in exclude:
                continue
            info = JOKER_DB.get(c.get('key'))
            if info and (best is None or info[2] > best[0]):
                best = (info[2], i)
        if best and best[0] >= 3:
            return best[1], f'джокер {cards[best[1]].get("key")}: eff≈{best[0]}'
        return None, 'в паке нет годных джокеров'
    # celestial-пак (планеты)
    if any(c.get('key') in PLANET_HANDS for c in cards):
        hands_data = gs.get('hands') or {}
        top = top_hand(hands_data, owned_keys)
        best = None
        for i, c in enumerate(cards):
            if i in exclude:
                continue
            if c.get('key') in PLANET_HANDS:
                e, hand = planet_value(c['key'], owned_keys, hands_data, top)
                if best is None or e > best[0]:
                    best = (e, i, hand)
        if best and best[0] >= 3:
            return best[1], f"планета {cards[best[1]].get('key')}: {best[2]} (eff≈{best[0]})"
        return None, 'нет годной планеты в паке'
    # v15.1 (ошибка юзера 10.12: «не открываешь спектрал паки»): спектральные
    # карты, которые мы реально используем. Растящие (Familiar/Grim/
    # Incantation) и целевые (Sigil/Immolate) доезжают в слот и срабатывают
    # в начале блайнда (plan_hand_modifiers); Soul — если есть слот джокера;
    # Black Hole активируется сразу (use_consumables).
    if any(c.get('key') in SPECTRAL_KEYS for c in cards):
        cons = gs.get('consumables') or {}
        ccards = cons.get('cards')
        if isinstance(ccards, dict):
            ccards = [ccards[k] for k in sorted(ccards, key=lambda x: int(x))]
        cons_cnt = len(ccards or [])
        cons_lim = cons.get('limit', 2) or 2
        free_cons = cons_cnt < cons_lim
        for key, why in SPECTRAL_USEFUL:
            i = next((i for i, c in enumerate(cards)
                      if c.get('key') == key and i not in exclude), None)
            if i is None:
                continue
            if key == 'c_soul':
                if slots_free > 0:
                    return i, why
                continue
            if key != 'c_black_hole' and not free_cons:
                continue
            return i, why
        return None, 'в Spectral-паке нет годных карт для нас'
    # v15.1 (ошибка юзера 10.12: «открыл таро пак и не использовал ни одной
    # карты»): берём и целевые таро — они доезжают в слот и срабатывают
    # в начале блайнда (plan_hand_modifiers в bot_live)
    money = gs.get('money', 0) or 0
    area = gs.get('consumables') or {}
    cons_cnt = len(area.get('cards') or [])
    cons_limit = area.get('limit', 2) or 2
    keys = [c.get('key') for c in cards]
    # Hermit удваивывает деньги (прибавка до $20) — выгодно ВСЕГДА,
    # а не только при деньгах < $10 (баг рана 407: пакет куплен, а Hermit
    # при $26 пропущен — юзер поймал). Берём при любых деньгах >= $2.
    if 'c_hermit' in keys and money >= 2 \
            and keys.index('c_hermit') not in exclude:
        return keys.index('c_hermit'), f'Hermit: удвоить деньги (+${min(money, 20)})'
    # Temperance (юзер 09.12): деньги = суммарная цена
    # продажи наших джокеров. Берём всегда — активация
    # бесплатна, деньги сверху (use_consumables активирует автоматически)
    if 'c_temperance' in keys \
            and keys.index('c_temperance') not in exclude:
        return keys.index('c_temperance'), 'Temperance: деньги за продажу джокеров'
    if 'c_high_priestess' in keys and cons_cnt < cons_limit \
            and keys.index('c_high_priestess') not in exclude:
        return keys.index('c_high_priestess'), 'High Priestess: 2 случайные планеты'
    if 'c_joker' in keys and money >= 14 \
            and keys.index('c_joker') not in exclude:
        return keys.index('c_joker'), 'The Joker: +1 слот джокера навсегда'
    # v15.1 (ошибка юзера 10.12: «открыл таро пак и не использовал ни одной
    # карты»): целевые таро, которые plan_hand_modifiers (bot_live) применит
    # в начале блайнда — берём в слот, если он свободен
    if cons_cnt < cons_limit:
        for k, why in TARGETABLE_TAROT:
            if k in keys and keys.index(k) not in exclude:
                return keys.index(k), f'{why} -> слот, сработает в начале блайнда'
    return None, 'в Arcana-паке нет используемых нами таро'

def decide(gs, rerolls_done=0, bought_run=0, aggro_keep=None):
    """Решение для фазы SHOP (v2: двухфазная стратегия).

    Возвращает dict:
      {'action': 'buy'|'reroll'|'sell'|'leave', 'why': str, 'phase': 1|2,
       'threat': bool, 'combat_eff': int, ..., 'evals': [оценки всех товаров]}
    bought_run — для совместимости/датасета (сколько джокеров куплено за ран);
    на решение больше не влияет (жёсткий лимит v1 снят — юзер: все слоты).
    aggro_keep — переопределение порога агрессивного реболла (фазы 2);
    бот передаёт 55 при купленном Seed Money (правило юзера).
    """
    money = gs.get('money', 0) or 0
    reroll_cost = gs.get('reroll_cost', 5) or 5
    jok = gs.get('jokers') or {}
    owned = jok.get('cards') or []
    owned_keys = [c.get('key') for c in owned]
    slots_free = (jok.get('limit', 5) or 5) - len(owned)
    cons_cnt = len((gs.get('consumables') or {}).get('cards') or [])
    hands_data = gs.get('hands') or {}

    phase = 2 if money >= ECON_STABLE_MONEY else 1
    c_eff = combat_power(owned_keys)
    thr = threat(gs, owned_keys)
    top = top_hand(hands_data, owned_keys)
    econ_cnt = sum(1 for k in owned_keys
                   if (JOKER_DB.get(k) or ('', '', 0))[1] == 'econ')
    # --- ВАРИАНТ Б (юзер, 08.12): аварийный режим ---
    # фаза 1 + есть угроза + наша боевая мощь НЕ дотягивает до нормы анты
    # -> можно тратить резерв (кроме последнего $1) на комбат. Без угрозы
    # копить по-прежнему строго.
    need = COMBAT_NEED.get(gs.get('ante_num', 1), 40)
    emergency = bool(thr and phase == 1 and c_eff < need)
    reserve_now = 1 if emergency else RESERVE
    # под угрозой В ЛЮБОЙ фазе — ослабленные пороги покупки (раны 505/508/
    # 509: в фазе 2 бот держал $25-35 при боевой мощи ниже нормы анты и
    # уходил из магазина, «брать нечего» — мёртвый кэш перед смертью)
    min_eff, min_value = ((THREAT_MIN_EFF, THREAT_MIN_VALUE)
                          if (phase == 1 or (thr and c_eff < need))
                          else (4, 0.7))
    combat_cats = ('mult', 'xmult', 'chips', 'scaling')

    meta = {'phase': phase, 'threat': thr, 'combat_eff': c_eff,
            'top_hand': top}
    evals, best, best_cand = [], None, None
    for pos, c in shop_items(gs):
        key = c.get('key', '')
        price = ((c.get('cost') or {}).get('buy')) or 0
        eff, tag, why = evaluate_card(c, owned_keys, hands_data, top)
        syn = synergy_partner(key, owned_keys)
        if syn:
            eff = round(eff * SYNERGY_BONUS)
            why += ' | СИНЕРГИЯ!'
        e_info = JOKER_DB.get(key)
        e_cat = e_info[1] if e_info else tag
        on_top = bool(top) and hand_contains(top, JOKER_HANDS.get(key))
        if on_top and e_cat in combat_cats:
            eff = round(eff * 1.25)
            why += f' | ПОД ТОП-РУКУ ({top})'
        if key in DECAY_JOKERS and phase == 2:
            # decay силён в начале и слабеет к середине (правило юзера 09.12)
            eff = round(eff * 0.6)
            why += ' | DECAY: во второй половине слабее'
        evals.append({'pos': pos, 'key': key, 'price': price,
                      'eff': eff, 'tag': tag, 'syn': syn, 'top': on_top})
        # v14.3 (ран 543: два раза отдан c_hermit по $3 при $30-44 в магазине;
        # use_consumables активирует Hermit бесплатно -> +min(money,20)):
        # покупка Hermit — печатный станок денег. Фаза 1 — только под угрозой
        # (правило юзера «копим на интерес»); нужен свободный слот консьюмабла.
        if key == 'c_hermit' and cons_cnt < 2 and money >= 15:
            gain = min(money, 20) - price
            if gain >= 8 and (phase == 2 or thr):
                cand = {'action': 'buy', 'idx': pos, 'key': key,
                        'cat': 'econ', 'price': price, 'eff': gain,
                        'value': round(gain / max(price, 1), 2),
                        'why': (f'Hermit: +${min(money, 20)} за ${price} '
                                f'(печатный станок денег)'),
                        'tag': 'hermit'}
                if (best is None
                        or (gain, gain / max(price, 1))
                        > (best['eff'], best['value'])):
                    best = dict(cand)
        if tag in ('bad', 'other', 'unknown'):
            continue
        # аварийный режим ослабляет лимит только для комбата/планет;
        # экономика по-прежнему строго фаза 2
        aff = reserve_now if (emergency and tag in combat_cats
                              + ('planet',)) else RESERVE
        affordable = price <= money - aff
        if tag == 'econ':
            # NPV: ~4 раунда до конца анты; эконом окупается?
            # (эконом-джокер тоже занимает слот — баг рана 403: покупали
            # при полных слотах и gamestate отдавал BAD_REQUEST)
            ok = (slots_free > 0 and econ_cnt < MAX_ECON_JOKERS and affordable
                  and phase == 2 and eff * 4 >= 1.2 * max(price, 1))
        elif tag == 'planet':
            # планета не занимает слот джокера, но занимает слот консьюмабла;
            # фаза 1 — только если рука «наша» (есть наш джокер под неё)
            our_hand = any(hand_contains(PLANET_HANDS.get(key), JOKER_HANDS.get(k))
                           for k in owned_keys)
            ok = (affordable and cons_cnt < 2 and eff >= 3
                  and (phase == 2 or our_hand)
                  and eff / max(price, 1) >= 0.8)
        else:
            # боевой/иной джокер
            if phase == 1 and not thr:
                continue    # фаза 1 без угрозы: копить, джокеров не берём
            mv = (THREAT_MIN_VALUE if syn else
                  (0.6 if e_cat == 'xmult' else min_value))
            me = THREAT_MIN_EFF if syn else min_eff
            value = eff / max(price, 1)
            cand = {'action': 'buy', 'idx': pos, 'key': key, 'cat': e_cat,
                    'price': price, 'eff': eff, 'value': round(value, 2),
                    'why': f'{why} | eff/$ = {value:.2f}', 'tag': tag}
            best_cand = cand    # кандидат без учёта слотов (для замены)
            ok = (slots_free > 0 and affordable
                  and eff >= me and value >= mv)
        if ok and (best is None or (eff, eff / max(price, 1))
                   > (best['eff'], best['value'])):
            best = {'action': 'buy', 'idx': pos, 'key': key, 'tag': tag,
                    'price': price, 'eff': eff,
                    'value': round(eff / max(price, 1), 2),
                    'why': f'{why} | eff/$ = {eff / max(price, 1):.2f}'}

    # --- замена слабого джокера (правило юзера, фаза 2) ---
    # если в магазине есть явно более эффективный боевой джокер, а наш боевой
    # слабый и не скован синергией — продаём старого, покупаем нового.
    # Decay-джокера НЕ кандидаты замены (правило юзера 09.12: не
    # меняем полноценный джокер на временнольный).
    if (phase == 2 and best_cand and best_cand['cat'] in combat_cats
            and best_cand['key'] not in DECAY_JOKERS):
        weakest = None
        for i, c in enumerate(owned):
            k = c.get('key')
            info = JOKER_DB.get(k)
            if not info or info[1] not in combat_cats:
                continue
            if synergy_partner(k, owned_keys):
                continue    # партнёр синергии — не продаём
            if info[2] > 4:
                continue    # сильных не меняем
            sell_v = ((c.get('cost') or {}).get('sell')) or 0
            if weakest is None or info[2] < weakest['eff']:
                weakest = {'idx': i, 'key': k, 'eff': info[2], 'sell': sell_v}
        if (weakest
                and best_cand['eff'] >= weakest['eff'] + 3
                and best_cand['value'] >= (0.6 if best_cand['cat'] == 'xmult'
                                           else min_value)
                and money + weakest['sell'] - best_cand['price'] >= RESERVE):
            best_cand['why'] += (f" | ЗАМЕНА: продаём {weakest['key']} "
                                 f"(eff {weakest['eff']}, +${weakest['sell']})")
            best_cand['sell'] = weakest
            best = best_cand

    # --- ваучеры (новое, юзер п.3): permanente усиление ---
    # большие (eff>=7) конкурируют с джокерами, малые — берём только когда
    # покупать джокеров нечего. Фаза 2: остаётся >= REROLL_KEEP.
    vbest = None
    for pos, c in _items_of(gs.get('vouchers')):
        key = c.get('key', '')
        v = VOUCHERS.get(key)
        if not v:
            continue
        if key in BAN_VOUCHERS:      # Director's Cut — пока не покупаем (юзер)
            continue
        price = ((c.get('cost') or {}).get('buy')) or 0
        if money - price < REROLL_KEEP:
            continue
        # Hieroglyph отнимает руку/раунд — в середине рана это приговор
        # (ран 403: куплен на анте 3, смерть на анте 4). Берём только под
        # конец рана, когда анты уже «дешевые».
        if key == 'v_hieroglyph' and gs.get('ante_num', 1) < 6:
            continue
        if v[1] < 6 and best is not None:
            continue
        # под угрозой (мощь < нормы анты) малые ваучеры — расточительство,
        # ЕСТЬ В ИСТОРИИ БОЯ: деньги лучше в реболл боевого джокера (ран 511:
        # куплен v_tarot_merchant за $10 при боевой силе 13/26 — не спасло).
        # Пустая витрина -> реболлить нечего, ваучер берём (правило юзера
        # Seed Money: _test_rules).
        if (v[1] < 6 and thr and c_eff < need and shop_items(gs)):
            continue
        cand = {'action': 'buy', 'kind': 'voucher', 'idx': pos, 'key': key,
                'tag': 'voucher', 'price': price, 'eff': v[1],
                'value': round(v[1] / max(price, 1), 2),
                'why': f'{v[0]} | ваучер, eff {v[1]}'}
        if vbest is None or v[1] > vbest['eff']:
            vbest = cand
    if vbest and (best is None or vbest['eff'] >= 7):
        best = vbest

    if best:
        best['evals'] = evals
        best.update(meta)
        best['emergency'] = emergency
        return best

    # реболл: фаза 2 по классике (правило юзера 09.12: БЕЗ лимита счётчика —
    # реболлим, пока после реролла остаётся >= порога ($30, с Seed Money $55);
    # стоимость реболла растёт, так что кошелёк сам ограничивает серию);
    # в аварийном режиме — пересчитанная формула (отставание от нормы анты >=
    # EMERG_REROLL_GAP и остаток >= EMERG_REROLL_FLOOR, чтобы на найденного
    # джокера ещё хватило)
    aggro_thr = REROLL_AGGRO_KEEP if aggro_keep is None else aggro_keep
    if ((phase == 2 and shop_items(gs)
            and money - reroll_cost >= aggro_thr)
            or (emergency and rerolls_done < 1
                and need - c_eff >= EMERG_REROLL_GAP
                and money - reroll_cost >= EMERG_REROLL_FLOOR)):
        return {'action': 'reroll', 'cost': reroll_cost, 'evals': evals,
                'why': ('авария: реболл за $%d (отставание %d, после '
                        'останется $%d)' % (reroll_cost, need - c_eff,
                                            money - reroll_cost)
                        if emergency and phase == 1 else
                        'нечего брать, реболл за $%d (останется $%d)'
                        % (reroll_cost, money - reroll_cost)),
                **meta}

    # трюк юзера 09.12: умирающий decay-джокер продаём ЗАРАНЕЕ — вернуть
    # деньги вместо бесплатного исчезновения. bot_live ведёт счёт раундов
    # «жизни» джокера в gs['_decay_rounds'].
    drounds = gs.get('_decay_rounds') or {}
    for i, c in enumerate(owned):
        k = c.get('key')
        if k == 'j_popcorn' and drounds.get(k, 0) >= POPCORN_SELL_ROUND:
            sv = ((c.get('cost') or {}).get('sell')) or 0
            left = max(0, POPCORN_START - POPCORN_DECAY * drounds[k])
            return {'action': 'sell', 'idx': i, 'key': k, 'sell_val': sv,
                    'evals': evals,
                    'why': (f'decay: popcorn пережил {drounds[k]} раунда(ов), '
                            f'осталось ~{left} mult — продаем за ${sv} '
                            f'до исчезновения'),
                    **meta}

    if phase == 1:
        why = (f'фаза 1 (${money} < ${ECON_STABLE_MONEY}): '
               + ('угроза есть, но брать нечего' if thr
                  else 'угрозы нет — копим на интерес'))
    else:
        why = (f'нет выгодных покупок и реболл ('
               f'после него ${money - reroll_cost} < ${aggro_thr})')
    return {'action': 'leave', 'evals': evals, 'why': why, **meta}

# ----------------------------------------------------------------------
# Демо на синтетическом gamestate (без живой игры)
# ----------------------------------------------------------------------
if __name__ == '__main__':
    # --- кейс 1: фаза 1, угрозa (0 боевых джокеров, ante 1) ---
    gs = {
        'money': 12, 'ante_num': 1, 'reroll_cost': 5,
        'jokers': {'cards': [], 'limit': 5},
        'shop': {'cards': [
            {'key': 'j_joker', 'set': 'JOKER', 'cost': {'buy': 3}},
            {'key': 'j_greedy_joker', 'set': 'JOKER', 'cost': {'buy': 5}},
            {'key': 'c_star', 'set': 'TAROT', 'cost': {'buy': 3}},
        ]},
    }
    d = decide(gs)
    print('кейс 1 (фаза?):', d['phase'], 'угроза:', d['threat'], '->',
          d['action'], '-', d['why'])

    # --- кейс 2: фаза 2, мусор в магазине -> реболл, потом синергия ---
    gs2 = {
        'money': 30, 'ante_num': 2, 'reroll_cost': 5,
        'jokers': {'cards': [{'key': 'j_photograph'}], 'limit': 5,
                   'count': 1},
        'consumables': {'cards': []},
        'hands': {'Pair': {'level': 1, 'chips': 10, 'mult': 2}},
        'shop': {'cards': [
            {'key': 'j_banner', 'set': 'JOKER', 'cost': {'buy': 5}},
        ]},
    }
    d2 = decide(gs2)
    print('кейс 2:', d2['phase'], d2['threat'], '->', d2['action'], '-', d2['why'])
    gs2['shop']['cards'][0] = {'key': 'j_sock_and_buskin', 'set': 'JOKER',
                               'cost': {'buy': 6}}
    d2b = decide(gs2)
    print('кейс 2b (партнёр Photograph):', d2b['action'], '-', d2b['why'])

    # --- кейс 3: планета + ассоциация с джокером (j_jolly -> Pair) ---
    gs3 = {
        'money': 8, 'ante_num': 1, 'reroll_cost': 5,
        'jokers': {'cards': [{'key': 'j_jolly'}], 'limit': 5},
        'consumables': {'cards': []},
        'hands': {'Pair': {'level': 1, 'chips': 10, 'mult': 2}},
        'shop': {'cards': [
            {'key': 'c_mercury', 'set': 'PLANET', 'cost': {'buy': 3}},
            {'key': 'c_neptune', 'set': 'PLANET', 'cost': {'buy': 3}},
        ]},
    }
    d3 = decide(gs3)
    print('кейс 3 (планеты, фаза 1, our_hand):', d3['action'], '-', d3['why'])
    print('оценки:', d3['evals'])

    # --- кейс 4: паки ---
    gs4 = {'money': 33, 'packs': {'cards': [
        {'key': 'p_celestial_mega_1', 'cost': {'buy': 8}}]}}
    print('кейс 4 (pack plan celestial):', pack_buy_plan(gs4))
    gs4b = {'money': 12, 'jokers': {'cards': [], 'limit': 5}, 'packs': {'cards': [
        {'key': 'p_buffoon_1', 'cost': {'buy': 5}}]}}
    print('кейс 4b (buffoon в фазе 1):', pack_buy_plan(gs4b))
    gs5 = {'pack': {'cards': [{'key': 'c_mercury'}, {'key': 'c_pluto'}]},
           'jokers': {'cards': [{'key': 'j_jolly'}]},
           'hands': {'Pair': {'level': 1, 'chips': 10, 'mult': 2}}}
    print('кейс 5 (pick):', pick_from_pack(gs5))
    gs5b = {'pack': {'cards': [{'key': 'j_joker'}, {'key': 'j_cavendish'},
                               {'key': 'j_banner'}]},
            'jokers': {'cards': [], 'limit': 5}}
    print('кейс 5b (buffoon pick):', pick_from_pack(gs5b))

    # --- кейс 6: замена слабого джокера в фазе 2 ---
    gs6 = {
        'money': 15, 'ante_num': 2, 'reroll_cost': 5,
        'jokers': {'cards': [{'key': 'j_banner', 'cost': {'sell': 2}}],
                   'limit': 5},
        'consumables': {'cards': []},
        'hands': {'Pair': {'level': 1, 'chips': 10, 'mult': 2}},
        'shop': {'cards': [
            {'key': 'j_trio', 'set': 'JOKER', 'cost': {'buy': 7}},
        ]},
    }
    # слоты есть, но проверим сценарий «слот занят»: добавим 5-го джокера
    d6 = decide(gs6)
    print('кейс 6 (слоты свободны):', d6['action'], '-', d6['why'])
    gs6['money'] = 28    # фаза 2 для проверки замены
    gs6['jokers']['cards'] = [{'key': 'j_banner', 'cost': {'sell': 2}},
                              {'key': 'j_half', 'cost': {'sell': 2}},
                              {'key': 'j_odd_todd', 'cost': {'sell': 2}},
                              {'key': 'j_scary_face', 'cost': {'sell': 2}},
                              {'key': 'j_scholar', 'cost': {'sell': 2}}]
    d6b = decide(gs6)
    print('кейс 6b (слоты заняты):', d6b['action'], '-', d6b.get('sell'), '-', d6b['why'])