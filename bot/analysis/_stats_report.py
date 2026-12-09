# -*- coding: utf-8 -*-
"""Статистика по ВСЕМ задокументированным ранам из logs\\*.txt.
Парсит запуски серий и одиночных ранов: результат, анте смерти, деньги,
жокеры, магазины, рероллы, тип блайнда смерти. Печатает таблицы + JSON."""
import json, re, sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent.parent
LOGS = _ROOT / 'logs'
SKIP = {'diag_v4_out.txt', 'diag_repro_out.txt', 'test_policy_v4.txt',
        'jokers_enums.txt', 'run_series_v3_err.txt', 'run_v2_test_err.txt'}

RE_START = re.compile(r'РАН (\d+)(?:/(\d+))? \| seed (\S+)')
RE_END   = re.compile(r'РАН ОКОНЧЕН: (\S+) \| ante (\d+), round (\d+)')
RE_MEM   = re.compile(r'\[память\].*?\| ante (\d+), \$(\d+), джокеров куплено: (\d+), магазинов: (\d+)')
RE_REROLL= re.compile(r'РЕБОЛЛ за \$')
RE_BLIND = re.compile(r"'((?:a\d+ )?)(small blind|big blind|boss)': '(win|loss)'")

def read_log(path):
    """Логи писались по-разному: UTF-8 и UTF-16 (перенаправление PowerShell).
    Определяем по BOM."""
    b = path.read_bytes()
    if b[:2] in (b'\xff\xfe', b'\xfe\xff'):
        return b.decode('utf-16', errors='replace')
    return b.decode('utf-8', errors='replace')

def parse_log(path):
    runs, cur = [], None
    for line in read_log(path).splitlines():
        m = RE_START.search(line)
        if m:
            if cur: runs.append(cur)
            cur = {'log': path.name, 'idx': int(m.group(1)), 'seed': m.group(3)}
            continue
        if cur is None:
            # одиночный лог без заголовка серии
            m2 = re.search(r'=== НОВЫЙ РАН \[\w+\], seed (\S+) ===', line)
            if m2:
                cur = {'log': path.name, 'idx': 1, 'seed': m2.group(1)}
            continue
        m = RE_END.search(line)
        if m:
            cur['result'] = m.group(1)
            cur['ante'], cur['round'] = int(m.group(2)), int(m.group(3))
            continue
        m = RE_MEM.search(line)
        if m:
            cur['money'], cur['jokers'], cur['shops'] = \
                int(m.group(2)), int(m.group(3)), int(m.group(4))
            cur['blinds'] = RE_BLIND.findall(line)
            continue
        if RE_REROLL.search(line):
            cur['rerolls'] = cur.get('rerolls', 0) + 1
    if cur: runs.append(cur)
    for r in runs:
        r.setdefault('result', 'прерван')
        r.setdefault('ante', 0)
        r.setdefault('rerolls', 0)
        losses = [(a.strip(), b) for a, b, res in r.get('blinds', []) if res == 'loss']
        r['death_blind'] = f'a{losses[-1][0][1:]} {losses[-1][1]}' if losses else '?'
    return runs

def main():
    all_runs = []
    for p in sorted(LOGS.glob('*.txt')):
        if p.name in SKIP:
            continue
        txt = read_log(p)
        if 'РАН ОКОНЧЕН' in txt or 'НОВЫЙ РАН' in txt:
            all_runs += parse_log(p)
    # доводка результатов: маркер мог потеряться при обрыве серии,
    # но [память] пишется ТОЛЬКО в конце рана -> ран с памятью доигран.
    for r in all_runs:
        if r['result'] == 'прерван':
            r['result'] = 'поражение†' if 'money' in r else 'прерван'
    # группировка по логам (эпохам)
    logs = {}
    for r in all_runs:
        logs.setdefault(r['log'], []).append(r)
    print(f'ВСЕГО РАНОВ: {len(all_runs)}  (лог-файлов: {len(logs)})')
    wins = [r for r in all_runs if r['result'] == 'победа']
    print(f'ПОБЕД: {len(wins)}')
    print()
    print('=== ПО ЛОГАМ (эпохам) ===')
    print(f"{'лог':<28}{'раны':>5}{'сиды':>14}{'ante смерти':>22}"
          f"{'$смерти(ср)':>12}{'жок(ср)':>9}{'рероллы':>9}")
    def seed_key(s):
        return int(s) if s.isdigit() else 10**6
    for name, rs in logs.items():
        antes = ','.join(str(r['ante']) for r in rs)
        money = [r['money'] for r in rs if 'money' in r]
        jk = [r['jokers'] for r in rs if 'jokers' in r]
        print(f"{name:<28}{len(rs):>5}"
              f"{min(rs, key=lambda r: seed_key(r['seed']))['seed']:>7}"
              f"{'-'+max(rs, key=lambda r: seed_key(r['seed']))['seed'] if len(rs)>1 else '':>7}"
              f"{antes:>22}"
              f"{(sum(money)/len(money) if money else 0):>12.1f}"
              f"{(sum(jk)/len(jk) if jk else 0):>9.1f}"
              f"{sum(r['rerolls'] for r in rs):>9}")
    print()
    print('=== РАСПРЕДЕЛЕНИЕ СМЕРТЕЙ ПО АНТЕ (все логи) ===')
    dist = {}
    for r in all_runs:
        dist[r['ante']] = dist.get(r['ante'], 0) + 1
    for a in sorted(dist):
        print(f'  ante {a}: {"█" * dist[a]} {dist[a]}')
    print()
    print('=== СМЕРТИ ПО ТИПУ БЛАЙНА (где именно дохли) ===')
    db = {}
    for r in all_runs:
        db[r.get('death_blind', '?')] = db.get(r.get('death_blind', '?'), 0) + 1
    for k, v in sorted(db.items()):
        print(f'  {k}: {v}')
    print()
    print('=== ДЕТАЛЬНО ПО РАНУ ===')
    print(f"{'лог':<26}{'#':>3}{'seed':>7}{'итог':>10}{'ante':>5}"
          f"{'round':>6}{'$':>5}{'жок':>5}{'маг':>5}{'рер':>5}  смерть")
    for r in all_runs:
        print(f"{r['log']:<26}{r['idx']:>3}{r['seed']:>7}{r['result']:>10}"
              f"{r['ante']:>5}{r.get('round', 0):>6}{r.get('money', -1):>5}"
              f"{r.get('jokers', -1):>5}{r.get('shops', -1):>5}"
              f"{r['rerolls']:>5}  {r.get('death_blind', '?')}")
    # сравнение двух серий на одинаковых сидах 407-416
    a = logs.get('run_v9_407_416.txt', [])
    b = logs.get('run_v9fix_407_416.txt', [])
    if a and b:
        print()
        print('=== СРАВНЕНИЕ ФОРМУЛ РЕРОЛЛА (сиды 407-416) ===')
        print(f"{'seed':>6}{'ante стар':>11}{'ante新':>8}{'$стар':>7}{'$新':>6}"
              f"{'рерстар':>9}{'рер新':>7}")
        for ra, rb in zip(a, b):
            print(f"{ra['seed']:>6}{ra['ante']:>11}{rb['ante']:>8}"
                  f"{ra.get('money', -1):>7}{rb.get('money', -1):>6}"
                  f"{ra['rerolls']:>9}{rb['rerolls']:>7}")
    out = (_ROOT / 'reports') / 'runs_stats.json'
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(all_runs, ensure_ascii=False, indent=1),
                   encoding='utf-8')
    print(f'\nJSON: {out}')

if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()