"""Executable football actions with skill-, fatigue- and pressure-dependent execution error."""
import math
from .config import *
from .physics import *

PASS_KINDS = ('ground', 'through', 'air', 'cross', 'throw', 'head')


# ------------------------------------------------------------------ value models
def xg_at(u, v):
    """Expected-goal model: logistic in distance and the angle the goal subtends."""
    dx = PITCH_L - u
    if dx < 0.3:
        return 0.0
    dy = v - CY
    d = math.hypot(dx, dy)
    if d > 38.0:
        return 0.0
    th = abs(math.atan2(CY + GOAL_W / 2 - v, dx) - math.atan2(CY - GOAL_W / 2 - v, dx))
    return sigmoid(-0.5 + 1.6 * th - 0.12 * d)


def value_at(u, v):
    """Value of having the ball at (u, v) in own attacking coordinates (~ P(goal) soon)."""
    return 0.004 + 0.07 * (max(0.0, u) / PITCH_L) ** 2.5 + 0.9 * xg_at(u, v)


def pressure_on(m, p):
    s = 0.0
    for o in p.team.opp.on_pitch:
        d = math.hypot(o.x - p.x, o.y - p.y)
        if d < 5.0:
            s += (1.0 - d / 5.0) ** 1.5
    return min(1.0, s)


# ------------------------------------------------------------------ ballistics
def launch_for_time(x0, y0, z0, tx, ty, tz, T):
    dx, dy = tx - x0, ty - y0
    d = math.hypot(dx, dy)
    T = max(T, 0.15)
    vh = d / T
    vh += 0.5 * K_DRAG * vh * vh * T            # drag compensation
    ux, uy = (dx / d, dy / d) if d > 1e-6 else (1.0, 0.0)
    vz = (tz - z0 + 0.5 * G * T * T) / T
    return ux * vh, uy * vh, vz


def launch_for_speed(x0, y0, z0, tx, ty, tz, v):
    d = max(0.5, math.hypot(tx - x0, ty - y0))
    v = max(v, 6.0)
    vavg = max(4.0, v - 0.5 * K_DRAG * v * v * (d / v))
    return launch_for_time(x0, y0, z0, tx, ty, tz, d / vavg)


def pass_sigma(p, d, pr, aerial):
    a = p.a
    if aerial:
        skill = (0.45 * a.passing + 0.35 * a.crossing + 0.2 * a.composure) / 100.0
    else:
        skill = (0.6 * a.passing + 0.2 * a.vision + 0.2 * a.composure) / 100.0
    s = (0.3 + 0.02 * d) * (1.7 - skill) * (1.0 + 0.7 * pr) * (1.0 + 0.3 * (1.0 - p.stamina))
    return s * (1.6 if aerial else 1.0)


# ------------------------------------------------------------------ passing
def execute_pass(m, p, q, kind, tx, ty, exempt=False, sigma_mult=1.0):
    b, rng, team = m.ball, m.rng, p.team
    pr = pressure_on(m, p)
    sx, sy = b.x, b.y
    d0 = math.hypot(tx - sx, ty - sy)
    aerial = kind in ('air', 'cross', 'clear')
    sig = pass_sigma(p, d0, pr, aerial) * sigma_mult
    tx = clamp(tx + rng.gauss(0, sig), 0.5, PITCH_L - 0.5)
    ty = clamp(ty + rng.gauss(0, sig), 0.5, PITCH_W - 0.5)
    dx, dy = tx - sx, ty - sy
    d = max(0.5, math.hypot(dx, dy))
    if kind in ('ground', 'through', 'throw', 'head'):
        arr = {'ground': 7.5, 'through': 5.5, 'throw': 5.0, 'head': 6.0}[kind]
        v0 = min(ground_speed_for(d, arr), 34.0)
        vx, vy, vz = dx / d * v0, dy / d * v0, (1.5 if kind == 'head' else 0.0)
    else:
        T = (0.95 + 0.030 * d) if kind == 'cross' else (0.85 + 0.036 * d)
        if kind == 'clear':
            T = 1.0 + 0.04 * d
        tz = 1.7 if kind == 'cross' else 0.0
        vx, vy, vz = launch_for_time(sx, sy, max(b.z, 0.11), tx, ty, tz, T)
    b.kick(p, vx, vy, vz, kind=kind, target=q, tick=m.tick)
    if kind != 'clear':
        team.stats['passes'] += 1
        p.stats['passes'] += 1
        if kind == 'cross':
            team.stats['crosses'] += 1
        team.stats['n_' + kind] += 1
    if exempt:
        b.offside_set = frozenset()
    else:
        m.set_offside(p)


# ------------------------------------------------------------------ shooting
def execute_shot(m, p, kind='shot', penalty=False, curl=0.0):
    team, rng, b, a = p.team, m.rng, m.ball, p.a
    gx = team.opp_goal_x
    u, v = team.to_uv(b.x, b.y)
    d = math.hypot(PITCH_L - u, v - CY)
    pr = 0.0 if penalty else pressure_on(m, p)
    gk = team.opp.gk()
    if kind == 'header':
        skill = (0.5 * a.heading + 0.3 * a.finishing + 0.2 * a.composure) / 100.0
    elif d <= 20.0:
        skill = (0.5 * a.finishing + 0.25 * a.shooting + 0.25 * a.composure) / 100.0
    else:
        skill = (0.5 * a.long_shots + 0.25 * a.shooting + 0.25 * a.composure) / 100.0
    ang = math.radians((5.0 + 0.11 * d) * (1.9 - 1.25 * skill) * (1 + 1.5 * pr) * (1 + 0.35 * (1 - p.stamina)))
    if penalty:
        ang *= 0.4
    if kind == 'header':
        ang *= 1.3
    gy = gk.y if gk else CY
    side = (-1 if gy > CY else 1) if abs(gy - CY) > 0.8 else rng.choice((-1, 1))
    placed = rng.random() < 0.25 + 0.55 * skill - 0.25 * pr          # clinical corner placement or just hit it
    if placed:
        ty = CY + side * (GOAL_W / 2 - 0.55 - rng.random() * 0.55)
        tz = rng.choice((0.4, 1.2)) if kind == 'header' else rng.choice((0.35, 0.6, 1.7))
    else:
        ty = CY + rng.uniform(-1.0, 1.0) * (GOAL_W / 2 - 0.4)
        tz = rng.uniform(0.2, 1.5)
    ty += rng.gauss(0, d * ang)
    tz = max(0.05, tz + rng.gauss(0, d * ang * 0.9))
    if kind == 'header':
        v0 = 11.0 + 9.0 * a.heading / 100.0
    else:
        v0 = 17.0 + 14.5 * (a.shooting if d <= 20 else a.long_shots) / 100.0
        if d < 9.0:
            v0 *= 0.9
    v0 *= 0.92 + 0.08 * p.stamina
    if penalty:
        v0 = 24.0
    aim_x, aim_y = gx, ty
    if curl:                                  # aim off-line to let the Magnus curve bring it back
        dd = max(1.0, math.hypot(gx - b.x, ty - b.y))
        ux, uy = (gx - b.x) / dd, (ty - b.y) / dd
        disp = 0.5 * curl * v0 * (dd / v0) ** 2
        aim_x, aim_y = gx + uy * disp, ty - ux * disp
    z0 = max(b.z, 0.11)
    vx, vy, vz = launch_for_speed(b.x, b.y, z0, aim_x, aim_y, tz, v0)
    xg = 0.76 if penalty else xg_at(u, v)
    team.stats['shots'] += 1
    team.stats['xg'] += xg
    p.stats['shots'] += 1
    if abs(ty - CY) < GOAL_W / 2 and tz < GOAL_H:
        team.stats['on_target'] += 1
    b.kick(p, vx, vy, vz, spin=curl, kind='shot', tick=m.tick)
    b.shooter = p
    b.shot_xg = xg
    b.offside_set = frozenset() if penalty else b.offside_set
    m.set_offside(p)
    plan_save(m, p, penalty)
    m.log('SHOT', team, p, f'xG {xg:.2f}')


def plan_save(m, shooter, penalty=False):
    b, rng = m.ball, m.rng
    team = shooter.team
    gk = team.opp.gk()
    if gk is None:
        return
    gx = team.opp_goal_x
    prev = (0.0, b.x, b.y, b.z)
    cross = None
    for s in b.predict(m.tick, 2.5):
        if prev[1] != s[1] and (prev[1] - gx) * (s[1] - gx) <= 0:
            f = (gx - prev[1]) / (s[1] - prev[1])
            cross = (prev[0] + (s[0] - prev[0]) * f, prev[2] + (s[2] - prev[2]) * f, prev[3] + (s[3] - prev[3]) * f)
            break
        prev = s
    if cross is None:
        return
    t, y, z = cross
    if y < GOAL_Y0 - 0.3 or y > GOAL_Y1 + 0.3 or z > GOAL_H + 0.3:
        return
    speed = b.speed()
    a = gk.a
    react = 0.32 - 0.12 * a.gk_reflexes / 100.0
    tavail = max(0.10, t - 0.7 * react)
    stand = 1.2 + 0.8 * a.gk_diving / 100.0
    if penalty:
        gk.dive_guess = rng.choice((-1, 1))
        gy = CY + gk.dive_guess * 2.2
    else:
        gy = gk.y
    reach = stand + gk.dive_speed * tavail
    gap = abs(y - gy)
    margin = (reach - gap) / max(reach, 1e-6)
    ref = (0.5 * a.gk_reflexes + 0.3 * a.gk_handling + 0.2 * a.gk_positioning) / 100.0
    spd_pen = clamp((speed - 14.0) / 18.0, 0.0, 1.0)
    if margin <= 0.0:
        pr_save = 0.0
    else:
        pr_save = clamp(1.25 * margin ** 0.6 * (0.6 + 0.45 * ref) - 0.22 * spd_pen * (1.0 - ref), 0.0, 0.96)
    if penalty:
        pr_save *= 0.5
    catch = clamp(0.30 + 0.6 * a.gk_handling / 100.0 - 0.55 * spd_pen, 0.05, 0.9)
    b.save_plan = dict(gk=gk, gx=gx, y=y, z=z, p=pr_save, catch=catch, shooter=shooter)
    gk.tx = gk.x
    gk.ty = clamp(gy + clamp(y - gy, -reach, reach), GOAL_Y0 - 1.5, GOAL_Y1 + 1.5)
    gk.mode = 'dive'
    gk.dive_until = m.tick + int(t * 30) + 8


# ------------------------------------------------------------------ clearance / header
def execute_clearance(m, p, header=False):
    team, rng = p.team, m.rng
    u, v = team.to_uv(p.x, p.y)
    tv = PITCH_W - 8.0 if v > CY else 8.0
    tu = min(PITCH_L - 12.0, u + 32.0 + 12.0 * rng.random())
    tx, ty = team.world(tu, tv)
    execute_pass(m, p, None, 'clear', tx, ty, sigma_mult=2.0 if header else 1.4)
    m.ball.kind = 'clear'


def execute_header(m, p):
    from . import ai
    team = p.team
    u, v = team.to_uv(p.x, p.y)
    dgoal = math.hypot(PITCH_L - u, v - CY)
    pr = pressure_on(m, p)
    if dgoal < 15.0 and abs(v - CY) < 15.0 and m.rng.random() < 0.8:
        return execute_shot(m, p, kind='header')
    if u < 30.0 and (pr > 0.15 or u < 18.0):
        return execute_clearance(m, p, header=True)
    opt = ai.best_option(p, m, ('ground', 'air'), 3.0, 28.0)
    if opt is not None:
        ev, q, kind, tx, ty, P = opt
        return execute_pass(m, p, q, 'head' if kind == 'ground' else 'air', tx, ty, sigma_mult=1.4)
    return execute_clearance(m, p, header=True)


# ------------------------------------------------------------------ tackling
def attempt_tackle(m, d, c):
    rng, b = m.rng, m.ball
    a, ca = d.a, c.a
    off = 0.45 * ca.dribbling + 0.20 * ca.strength + 0.20 * ca.agility + 0.15 * ca.composure
    spd = math.hypot(c.vx, c.vy)
    de = (0.5 * a.tackling + 0.2 * a.strength + 0.15 * a.anticipation + 0.15 * a.agility) * (0.9 + 0.1 * d.stamina)
    rx, ry = d.x - c.x, d.y - c.y
    rn = math.hypot(rx, ry) or 1.0
    front = (rx * math.cos(c.facing) + ry * math.sin(c.facing)) / rn      # +1 in front of carrier, -1 behind
    pw = sigmoid((de - off - 2.0 * spd) / 12.0 + 0.15 + 0.35 * front)
    d.stats['tackles'] += 1
    d.team.stats['tackles'] += 1
    if rng.random() < pw:
        d.stats['tackles_won'] += 1
        d.team.stats['tackles_won'] += 1
        c.stun = 0.4
        c.touch_cd = 0.5
        if rng.random() < 0.4:
            m.gain_control(d)
        else:
            b.owner = None
            ang = rng.uniform(0, 2 * math.pi)
            sp = rng.uniform(2.5, 6.0)
            b.vx, b.vy, b.vz = math.cos(ang) * sp, math.sin(ang) * sp, 0.0
            b.last_player, b.last_team = d, d.team
            b.kind = None
            b.pass_target = None
            b._pred = None
        return 'won'
    in_box = d.team.x_to_u(d.x) < BOX_L and BOX_Y0 < d.y < BOX_Y1
    pf = clamp((0.05 if not in_box else 0.02) + 0.20 * a.aggression / 100.0 + 0.20 * max(0.0, -front) - 0.08 * a.tackling / 100.0, 0.02, 0.6)
    pf = min(0.6, pf * 1.8)
    if rng.random() < pf:
        m.call_foul(d, c, c.x, c.y)
        return 'foul'
    d.stun = 0.5
    return 'miss'
