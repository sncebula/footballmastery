"""Math helpers and ball physics.

Ball model: gravity, quadratic air drag, Magnus curl, bounce (restitution) and rolling resistance.
Lookup tables answer "how hard must a ground pass be hit to arrive at speed v after d metres?"
without simulating.
"""
import math
from .config import *


def clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def sigmoid(x):
    if x > 30.0:
        return 1.0
    if x < -30.0:
        return 0.0
    return 1.0 / (1.0 + math.exp(-x))


def unit(dx, dy):
    d = math.hypot(dx, dy)
    if d < 1e-9:
        return 0.0, 0.0
    return dx / d, dy / d


def seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    if l2 < 1e-12:
        return math.hypot(px - ax, py - ay)
    t = clamp(((px - ax) * dx + (py - ay) * dy) / l2, 0.0, 1.0)
    return math.hypot(px - (ax + dx * t), py - (ay + dy * t))


# ---------------------------------------------------------------- ground roll tables
def roll_decel(v):
    return 0.6 + 0.03 * v + K_DRAG * v * v


_STEP = 0.25
_VMAX = 50.0
_N = int(_VMAX / _STEP) + 1
_D = [0.0] * _N   # distance to stop from speed i*_STEP
_T = [0.0] * _N   # time to stop
for _i in range(1, _N):
    _vm = (_i - 0.5) * _STEP
    _a = roll_decel(_vm)
    _D[_i] = _D[_i - 1] + _vm / _a * _STEP
    _T[_i] = _T[_i - 1] + _STEP / _a


def _interp(tab, v):
    v = clamp(v, 0.0, _VMAX - 1e-6)
    i = int(v / _STEP)
    f = v / _STEP - i
    return tab[i] + (tab[i + 1] - tab[i]) * f


def _invert(tab, target):
    if target >= tab[-1]:
        return _VMAX
    if target <= 0.0:
        return 0.0
    lo, hi = 0, _N - 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if tab[mid] < target:
            lo = mid
        else:
            hi = mid
    f = (target - tab[lo]) / max(1e-9, tab[hi] - tab[lo])
    return (lo + f) * _STEP


def roll_distance(v):
    return _interp(_D, v)


def roll_time_stop(v):
    return _interp(_T, v)


def ground_speed_for(dist, arrival):
    """Initial speed so a rolling ball covers `dist` and arrives with speed `arrival`."""
    return _invert(_D, dist + roll_distance(arrival))


def ground_travel_time(v0, dist):
    rem = roll_distance(v0) - dist
    if rem <= 0.0:
        return roll_time_stop(v0)
    vf = _invert(_D, rem)
    return roll_time_stop(v0) - roll_time_stop(vf)


# ---------------------------------------------------------------- integration
def ball_integrate(x, y, z, vx, vy, vz, spin, dt):
    if z <= 0.0 and vz <= 0.0:                      # rolling
        s = math.hypot(vx, vy)
        if s > 1e-6:
            a = roll_decel(s) * dt
            if a >= s:
                vx = vy = 0.0
            else:
                f = (s - a) / s
                vx *= f
                vy *= f
        x += vx * dt
        y += vy * dt
        return x, y, 0.0, vx, vy, 0.0, spin * (1.0 - 2.0 * dt)
    sp = math.sqrt(vx * vx + vy * vy + vz * vz)
    kd = K_DRAG * sp
    vx += (-kd * vx - spin * vy) * dt                # Magnus: rotates velocity, a = spin*|v|
    vy += (-kd * vy + spin * vx) * dt
    vz += (-G - kd * vz) * dt
    x += vx * dt
    y += vy * dt
    z += vz * dt
    if z <= 0.0:
        z = 0.0
        if vz < -1.2:                                # bounce
            vz = -vz * 0.62
            vx *= 0.82
            vy *= 0.82
            spin *= 0.5
        else:
            vz = 0.0
    return x, y, z, vx, vy, vz, spin


class Ball:
    def __init__(self):
        self.x, self.y, self.z = CX, CY, 0.0
        self.vx = self.vy = self.vz = 0.0
        self.spin = 0.0
        self.px, self.py, self.pz = self.x, self.y, 0.0
        self.owner = None
        self.last_player = None
        self.prev_player = None
        self.last_team = None
        self.kind = None             # 'ground','through','air','cross','shot','clear','block',...
        self.kick_player = None
        self.kick_team = None
        self.kick_tick = 0
        self.pass_target = None
        self.offside_set = frozenset()
        self.indirect_pending = False
        self.indirect_player = None
        self.save_plan = None
        self.shooter = None
        self.shot_xg = 0.0
        self._pred = None
        self._pred_tick = -99

    def place(self, x, y):
        self.x, self.y, self.z = x, y, 0.0
        self.px, self.py, self.pz = x, y, 0.0
        self.vx = self.vy = self.vz = 0.0
        self.spin = 0.0
        self.owner = None
        self.kind = None
        self.pass_target = None
        self.offside_set = frozenset()
        self.save_plan = None
        self.shooter = None
        self._pred = None

    def kick(self, player, vx, vy, vz, spin=0.0, kind='ground', target=None, tick=0):
        self.owner = None
        self.vx, self.vy, self.vz = vx, vy, vz
        self.spin = spin
        self.prev_player = self.last_player
        self.last_player = player
        self.last_team = player.team
        self.kick_player = player
        self.kick_team = player.team
        self.kick_tick = tick
        self.kind = kind
        self.pass_target = target
        self.save_plan = None
        self._pred = None
        player.touch_cd = 0.45

    def speed(self):
        return math.sqrt(self.vx * self.vx + self.vy * self.vy + self.vz * self.vz)

    def step(self, dt):
        self.x, self.y, self.z, self.vx, self.vy, self.vz, self.spin = ball_integrate(
            self.x, self.y, self.z, self.vx, self.vy, self.vz, self.spin, dt)

    def predict(self, tick, horizon=3.0, step=0.1):
        """Coarse trajectory [(t, x, y, z)], cached for a few ticks."""
        if self._pred is not None and tick - self._pred_tick <= 2:
            return self._pred
        x, y, z, vx, vy, vz, sp = self.x, self.y, self.z, self.vx, self.vy, self.vz, self.spin
        out = []
        h = step / 2.0
        for i in range(1, int(horizon / step) + 1):
            x, y, z, vx, vy, vz, sp = ball_integrate(x, y, z, vx, vy, vz, sp, h)
            x, y, z, vx, vy, vz, sp = ball_integrate(x, y, z, vx, vy, vz, sp, h)
            out.append((i * step, x, y, z))
        self._pred = out
        self._pred_tick = tick
        return out
