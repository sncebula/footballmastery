"""Players, attributes, tactics, formations and squad generation."""
import math
import random
from collections import defaultdict
from dataclasses import dataclass
from .config import *
from .physics import clamp

OUTFIELD_ATTRS = ('pace', 'acceleration', 'stamina', 'strength', 'agility',
                  'passing', 'vision', 'crossing', 'dribbling', 'first_touch',
                  'shooting', 'finishing', 'long_shots', 'heading',
                  'tackling', 'marking', 'positioning', 'anticipation',
                  'aggression', 'composure', 'work_rate', 'set_pieces')
GK_ATTRS = ('gk_reflexes', 'gk_handling', 'gk_diving', 'gk_positioning', 'gk_kicking', 'gk_command')
ATTR_NAMES = OUTFIELD_ATTRS + GK_ATTRS


class Attributes:
    __slots__ = ATTR_NAMES

    def __init__(self, **kw):
        for n in ATTR_NAMES:
            setattr(self, n, kw.get(n, 50.0))

    def overall(self):
        return sum(getattr(self, n) for n in OUTFIELD_ATTRS) / len(OUTFIELD_ATTRS)


ROLE_BIAS = {
    'GK': dict(pace=-15, acceleration=-10, shooting=-30, finishing=-35, dribbling=-30, long_shots=-30,
               crossing=-30, tackling=-30, marking=-20, aggression=-25, work_rate=-10),
    'CB': dict(tackling=12, marking=12, heading=12, strength=10, positioning=8, pace=-4, dribbling=-12,
               shooting=-20, finishing=-25, crossing=-15, vision=-8, passing=-5),
    'LB': dict(pace=5, stamina=8, crossing=6, tackling=5, marking=4, work_rate=8, shooting=-15, finishing=-20, heading=-6),
    'RB': dict(pace=5, stamina=8, crossing=6, tackling=5, marking=4, work_rate=8, shooting=-15, finishing=-20, heading=-6),
    'DM': dict(tackling=10, marking=6, passing=3, positioning=8, stamina=6, work_rate=6, shooting=-8, finishing=-15, pace=-4),
    'CM': dict(passing=8, vision=6, stamina=8, work_rate=6, first_touch=4, finishing=-8),
    'LM': dict(pace=6, crossing=8, dribbling=7, stamina=5, tackling=-8, marking=-8, heading=-8, strength=-4),
    'RM': dict(pace=6, crossing=8, dribbling=7, stamina=5, tackling=-8, marking=-8, heading=-8, strength=-4),
    'AM': dict(vision=10, passing=8, dribbling=8, first_touch=8, shooting=3, finishing=2, tackling=-12, marking=-12, strength=-6),
    'LW': dict(pace=10, acceleration=8, dribbling=10, crossing=6, finishing=2, tackling=-15, marking=-15, heading=-10, strength=-6),
    'RW': dict(pace=10, acceleration=8, dribbling=10, crossing=6, finishing=2, tackling=-15, marking=-15, heading=-10, strength=-6),
    'ST': dict(finishing=14, shooting=10, heading=5, strength=6, positioning=8, first_touch=4, pace=3, tackling=-18, marking=-18, passing=-4),
}
GROUP = {'GK': 'GK', 'CB': 'DEF', 'LB': 'DEF', 'RB': 'DEF', 'DM': 'MID', 'CM': 'MID', 'LM': 'MID',
         'RM': 'MID', 'AM': 'MID', 'LW': 'ATT', 'RW': 'ATT', 'ST': 'ATT'}


def make_attributes(role, quality, rng):
    bias = ROLE_BIAS.get(role, {})
    kw = {}
    for n in OUTFIELD_ATTRS:
        kw[n] = clamp(quality + bias.get(n, 0) + rng.gauss(0, 5), 15, 96)
    for n in GK_ATTRS:
        kw[n] = clamp(quality + 8 + rng.gauss(0, 5), 30, 96) if role == 'GK' else clamp(rng.gauss(14, 3), 5, 25)
    return Attributes(**kw)


@dataclass
class Tactics:
    formation: str = '4-4-2'
    mentality: float = 0.5        # 0 defensive .. 1 attacking
    tempo: float = 0.5            # speed of decisions / circulation
    pressing: float = 0.5         # 0 low block .. 1 gegenpress
    defensive_line: float = 0.5   # 0 deep .. 1 high
    width: float = 0.5
    risk: float = 0.5             # willingness to try risky passes
    marking: float = 0.5          # 0 zonal .. 1 tight man marking
    shoot_bias: float = 1.0


# (role, nx along own-goal->opp-goal, ny across)
FORMATIONS = {
    '4-4-2': [('GK', .04, .5), ('RB', .23, .88), ('CB', .20, .63), ('CB', .20, .37), ('LB', .23, .12),
              ('RM', .48, .88), ('CM', .45, .62), ('CM', .45, .38), ('LM', .48, .12), ('ST', .72, .62), ('ST', .72, .38)],
    '4-3-3': [('GK', .04, .5), ('RB', .24, .88), ('CB', .20, .63), ('CB', .20, .37), ('LB', .24, .12),
              ('DM', .40, .5), ('CM', .52, .68), ('CM', .52, .32), ('RW', .76, .85), ('ST', .80, .5), ('LW', .76, .15)],
    '4-2-3-1': [('GK', .04, .5), ('RB', .24, .88), ('CB', .20, .63), ('CB', .20, .37), ('LB', .24, .12),
                ('DM', .40, .62), ('DM', .40, .38), ('RW', .62, .85), ('AM', .64, .5), ('LW', .62, .15), ('ST', .80, .5)],
    '3-5-2': [('GK', .04, .5), ('CB', .19, .72), ('CB', .17, .5), ('CB', .19, .28), ('RM', .46, .92),
              ('DM', .38, .5), ('CM', .50, .68), ('CM', .50, .32), ('LM', .46, .08), ('ST', .74, .62), ('ST', .74, .38)],
    '5-3-2': [('GK', .04, .5), ('RB', .28, .92), ('CB', .20, .72), ('CB', .18, .5), ('CB', .20, .28), ('LB', .28, .08),
              ('CM', .45, .68), ('CM', .42, .5), ('CM', .45, .32), ('ST', .72, .6), ('ST', .72, .4)],
}


class Player:
    def __init__(self, pid, name, number, role, attrs):
        self.pid, self.name, self.number, self.role, self.a = pid, name, number, role, attrs
        self.team = None
        self.slot_nx = None
        self.slot_ny = None
        self.x, self.y = CX, CY
        self.vx = self.vy = 0.0
        self.facing = 0.0
        self.stamina = 1.0
        self.tx, self.ty = CX, CY
        self.mode = 'jog'
        self.touch_cd = self.tackle_cd = self.stun = self.hold = 0.0
        self.yellow = 0
        self.sent_off = False
        self.support = None
        self.support_until = 0
        self.run_until = 0
        self.off_noise = 0.0
        self.int_t, self.int_x, self.int_y = 99.0, CX, CY
        self.next_decision = 0
        self.dive_until = 0
        self.dive_guess = 1
        self.stats = defaultdict(float)
        pace = attrs.pace
        self.top_speed = 6.4 + 3.1 * pace / 100.0
        self.accel = 3.4 + 3.6 * attrs.acceleration / 100.0
        self.turn_rate = 6.0 + 6.0 * attrs.agility / 100.0
        self.reach = 0.80 + 0.15 * attrs.agility / 100.0
        self.dive_speed = 4.0 + 4.0 * attrs.gk_diving / 100.0

    def fatigue(self):
        return 0.80 + 0.20 * self.stamina ** 0.7

    def speed_cap(self, mode):
        if mode == 'dive':
            return self.dive_speed
        return self.top_speed * MODE_F[mode] * self.fatigue()


MODE_F = {'sprint': 1.0, 'run': 0.80, 'jog': 0.55, 'walk': 0.30, 'stop': 0.0}


class Team:
    def __init__(self, name, side, tactics, starters, bench):
        self.name, self.side, self.tactics = name, side, tactics
        self.players = list(starters)
        self.bench = list(bench)
        self.all = self.players + self.bench
        self.on_pitch = list(starters)
        self.dir = 1 if side == 0 else -1     # +1: attacks towards x = PITCH_L
        self.opp = None
        self.score = 0
        self.subs_used = 0
        self.stats = defaultdict(float)
        for p in self.all:
            p.team = self
        nx = [p.slot_nx for p in starters if p.role != 'GK']
        self.min_nx, self.max_nx = min(nx), max(nx)

    # u = distance from own goal line along the attacking direction, v = lateral (mirrored for the other side)
    def to_uv(self, x, y):
        return (x, y) if self.dir > 0 else (PITCH_L - x, PITCH_W - y)

    def world(self, u, v):
        return (u, v) if self.dir > 0 else (PITCH_L - u, PITCH_W - v)

    def x_to_u(self, x):
        return x if self.dir > 0 else PITCH_L - x

    @property
    def own_goal_x(self):
        return 0.0 if self.dir > 0 else PITCH_L

    @property
    def opp_goal_x(self):
        return PITCH_L if self.dir > 0 else 0.0

    def gk(self):
        for p in self.on_pitch:
            if p.role == 'GK':
                return p
        return None


def build_team(name, side, tactics=None, quality=70.0, rng=None, short=None):
    rng = rng or random.Random()
    tactics = tactics or Tactics()
    short = short or name[:3].upper()
    base = side * 30
    starters = []
    for i, (role, nx, ny) in enumerate(FORMATIONS[tactics.formation]):
        p = Player(base + i, f'{short}{i + 1}', i + 1, role, make_attributes(role, quality + rng.gauss(0, 4), rng))
        p.slot_nx, p.slot_ny = nx, ny
        starters.append(p)
    bench = []
    for j, role in enumerate(['GK', 'CB', 'RB', 'CM', 'LW', 'ST', 'DM']):
        bench.append(Player(base + 11 + j, f'{short}{12 + j}', 12 + j, role,
                            make_attributes(role, quality - 8 + rng.gauss(0, 4), rng)))
    return Team(name, side, tactics, starters, bench)
