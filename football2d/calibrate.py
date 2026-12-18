"""python -m football2d.calibrate : 8 short matches, stats normalised to 90 min (compare with REAL below)."""
import sys, random
from .entities import Tactics, build_team
from .match import Match
tot={}
for seed in range(1,9):
    rng=random.Random(seed)
    h=build_team('Home',0,Tactics('4-3-3',mentality=.55,pressing=.6),74,rng,'HOM')
    a=build_team('Away',1,Tactics('4-4-2'),70,rng,'AWY')
    m=Match(h,a,seed=seed,half_minutes=5); m.run()
    pm=m.play_time/60
    for k,v in [('goals',h.score+a.score),('shots',h.stats['shots']+a.stats['shots']),('on_t',h.stats['on_target']+a.stats['on_target']),('xg',h.stats['xg']+a.stats['xg']),('fouls',h.stats['fouls']+a.stats['fouls']),('pens',sum(1 for e in m.events if e[1]=='PENALTY_TAKEN')),('passes',h.stats['passes']+a.stats['passes']),('pass_ok',h.stats['passes_ok']+a.stats['passes_ok']),('tackles',h.stats['tackles']+a.stats['tackles']),('corners',h.stats['corners']+a.stats['corners']),('offs',h.stats['offsides']+a.stats['offsides']),('cards',h.stats['yellow']+a.stats['yellow']),('reds',h.stats['red']+a.stats['red']),('play_min',pm)]:
        tot[k]=tot.get(k,0)+v
# normalise to a 90-min game with ~58 min ball in play, both teams
f=58/ tot['play_min']
print({k:round(v*f/ (1 if k!='play_min' else 1),1) for k,v in tot.items() if k!='play_min'})

print('REAL (approx, both teams / 90 min): goals 2.7, shots 26, on_t 9, xg 2.7, fouls 24, pens 0.3, passes ~1000, pass_ok ~800, tackles ~35-40, corners 10, offs 4, cards 3.5, reds 0.1')
