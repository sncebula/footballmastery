"""python -m football2d.run [--headless] [--home 4-3-3] [--away 4-4-2] [--seed N] [--half-minutes 45]"""
import argparse
import random
from .entities import Tactics, build_team, FORMATIONS
from .match import Match


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--home', default='4-3-3', choices=FORMATIONS)
    ap.add_argument('--away', default='4-4-2', choices=FORMATIONS)
    ap.add_argument('--seed', type=int, default=1)
    ap.add_argument('--half-minutes', type=float, default=45.0)
    ap.add_argument('--headless', action='store_true')
    ap.add_argument('--speed', type=float, default=1.0)
    ap.add_argument('--events', action='store_true', help='print event log (headless)')
    a = ap.parse_args()
    rng = random.Random(a.seed)
    home = build_team('Home', 0, Tactics(a.home, mentality=0.55, pressing=0.6), 74, rng, 'HOM')
    away = build_team('Away', 1, Tactics(a.away), 70, rng, 'AWY')
    m = Match(home, away, seed=a.seed, half_minutes=a.half_minutes)
    if a.headless:
        m.run()
        print(m.summary())
        if a.events:
            for c, k, t, p, x in m.events:
                print(f"{int(c // 60):3d}' {k:<14}{t:<6}{p:<8}{x}")
    else:
        from .render import Viewer
        Viewer(m, speed=a.speed).run()
        print(m.summary())


if __name__ == '__main__':
    main()
