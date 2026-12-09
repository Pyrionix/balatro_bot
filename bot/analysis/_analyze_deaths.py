# -*- coding: utf-8 -*-
r"""Разбор серии: по каждому рану — глубина, недобор, состав джокеров на
смерть, мёртвый кэш в последних магазинах. Запуск: py bot\analysis\_analyze_deaths.py <лог>
"""
import io
import re
import sys


def analyze(path):
    t = io.open(path, encoding='utf-8', errors='replace').read()
    # режем на раны
    runs = re.split(r'РАН \d+/\d+ \| seed ', t)[1:]
    for sec in runs:
        seed = sec.split()[0]
        died = re.search(r'блайнде: ([^|]+) \| цель (\d+), набрано (\d+), отставание (\d+) \((\d+)%\)', sec)
        depth = re.findall(r'--- Blind.*?ante (\d)', sec)
        last_money = re.findall(r'Магазин \(\$?(\d+)\)', sec)
        # состав джокеров на момент смерти: последняя строка [memory]/итог
        jokers = re.findall(r"'(j_[a-z_0-9]+)'", sec[-4000:])
        xmult = [k for k in set(jokers) if 'duo' in k or 'shoot' in k or 'moon' in k
                 or 'bloodstone' in k or 'hologram' in k or 'ice_cream' in k]
        lvl = re.findall(r'уровни: ([^\]]+)', sec)
        print(f'seed {seed}:')
        if died:
            print(f'  смерть: {died.group(1).strip()} | цель {died.group(2)}, '
                  f'набрано {died.group(3)}, недобор {died.group(4)} ({died.group(5)}%)')
        else:
            print('  ран завершён (победа?)' if 'победа' in sec else '  статус неизвестен')
        print(f'  глубина: анте {max(map(int, depth)) if depth else "?"}')
        print(f'  деньги в посл. магазинах: {last_money[-4:]}')
        print(f'  уровни рук (последн.): {lvl[-1] if lvl else "?"}')
        print(f'  xmult-кандидаты в логе: {sorted(xmult) if xmult else "нет"}')
        print()


if __name__ == '__main__':
    analyze(sys.argv[1])