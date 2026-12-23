"""저장소 루트에서 실행: python diag.py  (calibrate 와 같은 설정, 코드는 수정하지 않음)"""
import random
from collections import Counter
from football2d.entities import Tactics, build_team
from football2d.match import Match

tot, xg = Counter(), Counter()
for seed in range(1, 9):
    rng = random.Random(seed)
    h = build_team('Home', 0, Tactics('4-3-3', mentality=.55, pressing=.6), 74, rng, 'HOM')
    a = build_team('Away', 1, Tactics('4-4-2'), 70, rng, 'AWY')
    m = Match(h, a, seed=seed, half_minutes=5)
    m.run()
    for t in (h, a):
        for k, v in t.stats.items():
            tot[k] += v
    for e in m.events:
        if e[1] == 'SHOT':
            v = float(e[4].split()[-1])
            xg['<0.05' if v < .05 else '0.05-0.15' if v < .15 else '0.15-0.30' if v < .3 else '0.30+'] += 1

print('패스 종류별 성공률')
for k in ('ground', 'through', 'air', 'cross', 'throw', 'head'):
    n = tot['n_' + k]
    if n:
        print(f"  {k:<8} 시도 {n:5.0f}  성공 {100 * tot['ok_' + k] / n:5.1f}%")
print(f"전체 {tot['passes']:.0f}, 성공 {tot['passes_ok']:.0f}, 인터셉트 {tot['interceptions']:.0f}, 블록 {tot['blocks']:.0f}")
print('슈팅 xG 분포', dict(xg))
