# -*- coding: utf-8 -*-
"""Серия из 10 живых ранов на разных сидах.

Каждый ран ботает в том же процессе: bot_live.main() в начале читает
bot_memory.json (результаты предыдущих ранов) и адаптирует параметры
(итерации MCTS, EFFICIENCY_BONUS), а в конце записывает свой исход.
"""
import sys
import sys
import os as _os; sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), '..'))
import bot_live

_args = sys.argv[1:]
_max_ante = 5
if '--ante' in _args:
    _i = _args.index('--ante')
    _max_ante = int(_args[_i + 1])
    del _args[_i:_i + 2]   # убрать '--ante N' целиком, не только '--ante'
SEEDS = _args or [str(s) for s in range(101, 111)]
# правило юзера 09.12: сид 414 не гоняем (детерминированный баг таймаута
# при покупке пака, к стратегии отношения не имеет)
SEEDS = [s for s in SEEDS if s != '414']

def main():
    for i, seed in enumerate(SEEDS, 1):
        print(f"\n{'='*60}\nРАН {i}/{len(SEEDS)} | seed {seed} "
              f"(до анте {_max_ante - 1})\n{'='*60}", flush=True)
        try:
            bot_live.main(seed, _max_ante)
        except Exception as e:
            print(f"[серия] ран {seed} прерван: {e}", flush=True)
    print(f"\n=== СЕРИЯ ИЗ {len(SEEDS)} РАНОВ ЗАВЕРШЕНА ===", flush=True)

if __name__ == '__main__':
    main()