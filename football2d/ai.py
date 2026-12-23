"""Decision making.

* TeamCtx      - per-team situational awareness (possession, block height, offside line, pressers, marks)
* shape_xy     - where a player should stand: formation slot x team block x ball position x phase
* carrier AI   - utility (expected value) over shoot / pass(ground, through, lofted, cross) / dribble / clear
* off-ball AI  - support runs, runs in behind (onside), pressing, cover, marking, loose-ball chasing, GK
"""
import math
from .config import *
from .physics import *
from . import actions as A

DEF_ROLES = ('CB', 'LB', 'RB')


class TeamCtx:
    def __init__(self):
        self.in_poss = False
        self.ball_u, self.ball_v = 0.0, CY
        self.back, self.front = 20.0, 60.0
        self.off_u = PITCH_L
        self.chase = []
        self.pressers = set()
        self.covers = set()
        self.marks = {}
        self.runner_marks = {}
        self.last_mark = -99
        self.lost_tick = -999


def go(p, x, y, mode):
    p.tx = clamp(x, -2.0, PITCH_L + 2.0)
    p.ty = clamp(y, -2.0, PITCH_W + 2.0)
    p.mode = mode


def mode_for(dist):
    return 'sprint' if dist > 32.0 else ('run' if dist > 18.0 else ('jog' if dist > 7.0 else 'walk'))


# ------------------------------------------------------------------ team shape
def team_block(team, ctx):
    t = team.tactics
    bu = ctx.ball_u
    if ctx.in_poss:
        back = clamp(bu - 24.0 + 12.0 * t.mentality, 14.0, 64.0)
        front = min(PITCH_L - 5.0, back + 40.0 + 16.0 * t.mentality)
    else:
        back = clamp(13.0 + 30.0 * t.defensive_line + 0.25 * (bu - 35.0), 11.0, 56.0)
        back = min(back, max(7.0, bu - 9.0))        # keep the line goalside of the ball
        front = back + 30.0 + 10.0 * t.mentality + 6.0 * t.pressing
    return back, front


def shape_xy(p, m, ctx, in_poss=None):
    team, t = p.team, p.team.tactics
    if in_poss is None:
        in_poss = ctx.in_poss
    span = (team.max_nx - team.min_nx) or 1.0
    ts = ((p.slot_nx if p.slot_nx is not None else team.min_nx) - team.min_nx) / span
    u = ctx.back + ts * (ctx.front - ctx.back)
    v0 = (p.slot_ny if p.slot_ny is not None else 0.5) * PITCH_W
    if in_poss:
        wf, bs = 0.80 + 0.30 * t.width, 0.12
        if p.role in ('LB', 'RB'):
            u += (6.0 + 10.0 * t.mentality) * clamp((ctx.ball_u - 45.0) / 30.0, 0.0, 1.0)
        elif p.role in ('LW', 'RW', 'LM', 'RM'):
            u += 3.0
        if p.role != 'CB':
            u = min(u, max(ctx.off_u, ctx.ball_u) - 0.6 + p.off_noise, PITCH_L - 15.0)
    else:
        wf, bs = 0.62 + 0.30 * t.width, 0.30
    if p.role == 'CB':
        wf *= 0.85
    v = CY + (v0 - CY) * wf + (ctx.ball_v - CY) * bs
    return team.world(clamp(u, 1.5, PITCH_L - 1.5), clamp(v, 2.5, PITCH_W - 2.5))


# ------------------------------------------------------------------ contexts
def compute_intercepts(m):
    b = m.ball
    traj = b.predict(m.tick, 3.0)
    for team in m.teams:
        for p in team.on_pitch:
            sp = max(2.0, p.top_speed * 0.92 * p.fatigue())
            over = 0.7 * sp / p.accel
            maxz = 2.9 if p.role == 'GK' else 2.3
            best = None
            for (t, x, y, z) in traj:
                if z > maxz:
                    continue
                dd = math.hypot(x - p.x, y - p.y)
                if 0.2 + dd / sp + (0.0 if dd < 1.5 else over) <= t:
                    best = (t, x, y)
                    break
            if best is None:
                t, x, y, z = traj[-1]
                dd = math.hypot(x - p.x, y - p.y)
                best = (0.2 + dd / sp + over + 0.5, x, y)
            if p.touch_cd > 0 or p.stun > 0:
                best = (best[0] + 2.0, best[1], best[2])
            p.int_t, p.int_x, p.int_y = best


def refresh_ctx(m, poss_team='auto', light=False):
    b = m.ball
    owner = b.owner
    if poss_team == 'auto':
        if owner is not None:
            pt = owner.team
        elif b.kind in ('ground', 'through', 'air', 'cross', 'throw', 'head', 'shot') and b.kick_team is not None:
            pt = b.kick_team
        else:
            pt = None
    else:
        pt = poss_team
    if owner is None and not light:
        compute_intercepts(m)
    for team in m.teams:
        ctx = m.ctx[team.side]
        was = ctx.in_poss
        ctx.in_poss = (pt is team)
        if was and pt is not None and pt is not team:
            ctx.lost_tick = m.tick
        ctx.ball_u, ctx.ball_v = team.to_uv(b.x, b.y)
        us = sorted((team.x_to_u(o.x) for o in team.opp.on_pitch), reverse=True)
        ctx.off_u = max(us[1] if len(us) > 1 else PITCH_L, CX)
        ctx.back, ctx.front = team_block(team, ctx)
        if light:
            continue
        ctx.chase = sorted((q for q in team.on_pitch if q.role != 'GK'), key=lambda q: q.int_t)[:3] if owner is None else []
        ctx.pressers, ctx.covers = set(), set()
        car = owner if (owner is not None and owner.team is not team) else None
        if car is not None:
            select_pressers(team, ctx, car, m)
        ctx.runner_marks = {}
        if not ctx.in_poss:
            detect_runners(team, ctx, car, m)
        if not ctx.in_poss and m.tick - ctx.last_mark >= 6:
            assign_marks(team, m, ctx, car)
            ctx.last_mark = m.tick
        elif ctx.in_poss:
            ctx.marks = {}


def detect_runners(team, ctx, car, m):
    """Attackers sprinting towards our goal (runs in behind): the back line drops goalside of them and the
    nearest free defender tracks each one immediately instead of waiting for the next marking round."""
    runners = []
    for o in team.opp.on_pitch:
        if o.role == 'GK' or o is car:
            continue
        ou = team.x_to_u(o.x)
        toward = -(o.vx if team.dir > 0 else -o.vx)           # speed towards our goal (m/s)
        if toward > 1.8 and ou < min(65.0, ctx.ball_u + 14.0) and ou < ctx.back + 16.0:
            runners.append((ou, o))
    if not runners:
        return
    runners.sort(key=lambda r: r[0])
    runners = runners[:3]
    ctx.back = max(7.0, min(ctx.back, runners[0][0] - 4.5))       # line stays goalside of the deepest runner
    ctx.front = max(ctx.front, ctx.back + 24.0)
    taken = set(ctx.pressers) | set(ctx.covers)
    for ou, o in runners:
        best, bd = None, 28.0
        for q in team.on_pitch:
            if q.role == 'GK' or q.pid in taken:
                continue
            d = math.hypot(q.x - o.x, q.y - o.y) - (4.0 if team.x_to_u(q.x) < ou + 2.0 else 0.0)
            if d < bd:
                best, bd = q, d
        if best is not None:
            ctx.runner_marks[best.pid] = o
            taken.add(best.pid)


def select_pressers(team, ctx, car, m):
    pr = team.tactics.pressing
    counter = (m.tick - ctx.lost_tick) < 120
    cu = team.x_to_u(car.x)

    def key(q):                      # prefer defenders that are goalside of the carrier
        return math.hypot(q.x - car.x, q.y - car.y) - (5.0 if team.x_to_u(q.x) < cu - 1.0 else 0.0)
    deep2 = {q.pid for q in sorted((p for p in team.on_pitch if p.role != 'GK'),
                                    key=lambda p: team.x_to_u(p.x))[:2]}

    def eligible(q):
        d = math.hypot(q.x - car.x, q.y - car.y)
        if q.pid in deep2 and d > 5.0:
            return False                       # last two defenders never leave the line to press
        return not ((q.role == 'CB' and d > 9.0) or (q.role in ('LB', 'RB') and d > 16.0))
    cand = sorted((p for p in team.on_pitch if p.role != 'GK' and eligible(p)), key=key)
    zone = ctx.ball_u <= PITCH_L * (0.35 + 0.65 * pr) or counter
    n = 1 + (1 if (pr > 0.4 or counter or ctx.ball_u < 30.0) else 0) + (1 if pr > 0.75 else 0)
    maxd = 7.0 + 14.0 * pr + (6.0 if counter else 0.0)
    if car.role == 'GK':
        return
    k = 0
    for q in cand:
        d = math.hypot(q.x - car.x, q.y - car.y)
        if k == 0:
            if (zone and d < 30.0) or d < 11.0:
                ctx.pressers.add(q.pid)
                k += 1
            else:
                break
        elif k < n and zone and d <= maxd:
            ctx.pressers.add(q.pid)
            k += 1
        else:
            break
    n_cover = 2 if ctx.ball_u < 55.0 else 1
    for q in sorted((p for p in team.on_pitch if p.role != 'GK'), key=key):
        if len(ctx.covers) >= n_cover:
            break
        if q.pid not in ctx.pressers and (q.role in DEF_ROLES or q.role in ('DM', 'CM')) \
                and math.hypot(q.x - car.x, q.y - car.y) < 20.0:
            ctx.covers.add(q.pid)


def assign_marks(team, m, ctx, car):
    ctx.marks = {}
    defenders = [p for p in team.on_pitch if p.role != 'GK' and p.pid not in ctx.pressers
                 and p.pid not in ctx.covers and p.pid not in ctx.runner_marks]
    ot = team.opp
    scored = []
    for o in ot.on_pitch:
        if o.role == 'GK' or o is car or o in ctx.runner_marks.values():
            continue
        ou, ov = ot.to_uv(o.x, o.y)
        scored.append((A.value_at(ou, ov), o))
    scored.sort(key=lambda s: -s[0])
    shapes = {p.pid: shape_xy(p, m, ctx, False) for p in defenders}
    free = list(defenders)
    for val, o in scored:
        if not free or val < 0.012:
            break
        best, bd = None, 18.0
        for p in free:
            sx, sy = shapes[p.pid]
            d = math.hypot(sx - o.x, sy - o.y)
            if d < bd:
                best, bd = p, d
        if best is not None:
            ctx.marks[best.pid] = o
            free.remove(best)


# ------------------------------------------------------------------ main entry
def update_players(m):
    b, tick = m.ball, m.tick
    for team in m.teams:
        for p in list(team.on_pitch):
            if m.state != 'PLAY':
                return
            if b.owner is p:
                if p.hold > 0:
                    go(p, p.x + math.cos(p.facing) * 3.0, p.y + math.sin(p.facing) * 3.0, 'jog')
                elif tick >= p.next_decision:
                    decide(p, m)
                    p.next_decision = tick + 3
            elif (tick + p.pid) % AI_INTERVAL == 0:
                decide(p, m)


def decide(p, m):
    if p.stun > 0:
        return
    b = m.ball
    ctx = m.ctx[p.team.side]
    if b.owner is p:
        carrier_decision(p, m, ctx)
    elif p.role == 'GK':
        gk_logic(p, m, ctx)
    elif b.owner is None:
        free_ball_logic(p, m, ctx)
    elif b.owner.team is p.team:
        attack_logic(p, m, ctx)
    else:
        defend_logic(p, m, ctx)


# ------------------------------------------------------------------ ball carrier
def lane_risk(team, sx, sy, tx, ty, avg_speed, aerial):
    d = math.hypot(tx - sx, ty - sy)
    if d < 1.0:
        return 0.0
    ux, uy = (tx - sx) / d, (ty - sy) / d
    surv = 1.0
    for o in team.opp.on_pitch:
        s = clamp((o.x - sx) * ux + (o.y - sy) * uy, 0.0, d)
        if aerial and s < 0.65 * d:
            continue
        dd = math.hypot(o.x - (sx + ux * s), o.y - (sy + uy * s))
        if dd > 16.0:
            continue
        margin = s / avg_speed - (0.30 + max(0.0, dd - 0.9) / (o.top_speed * 0.8))
        surv *= 1.0 - 0.8 * sigmoid(3.5 * margin - 1.5)
    return 1.0 - surv


def eval_passes(p, m, ctx, kinds, pr, min_dist=3.5, max_dist=70.0, backward_only=False):
    team, t, b = p.team, p.team.tactics, m.ball
    sx, sy = b.x, b.y
    u, v = team.to_uv(sx, sy)
    risk_w = 1.35 - 0.7 * t.risk
    out = []
    for q in team.on_pitch:
        if q is p:
            continue
        if q.role == 'GK' and p.role != 'GK' and u > 40.0:
            continue
        dq = math.hypot(q.x - sx, q.y - sy)
        if dq < min_dist or dq > max_dist:
            continue
        qu, qv = team.to_uv(q.x, q.y)
        if qu > ctx.off_u + 0.2 and qu > u:
            continue                                   # receiver is offside now
        if backward_only and qu > u:
            continue
        fwd = (q.vx if team.dir > 0 else -q.vx)
        for kind in kinds:
            if kind == 'ground':
                if dq > 45.0:
                    continue
                tx, ty = q.x + q.vx * 0.45, q.y + q.vy * 0.45
            elif kind == 'through':
                if fwd < 2.0 or dq > 42.0 or qu < 25.0:
                    continue
                lead = clamp(5.0 + 0.06 * dq, 4.0, 14.0)
                tu = min(qu + lead, ctx.off_u - 0.4)
                if tu - qu < 2.5:
                    continue
                tx, ty = team.world(tu, qv + (q.vy if team.dir > 0 else -q.vy) * 0.9)
            elif kind == 'air':
                if dq < 20.0:
                    continue
                tx, ty = q.x + q.vx * 0.9, q.y + q.vy * 0.9
            else:  # cross
                if not (u > PITCH_L - 38.0 and abs(v - CY) > 14.0 and qu > PITCH_L - 22.0 and abs(qv - CY) < 15.0):
                    continue
                tx, ty = q.x + q.vx * 0.7, q.y + q.vy * 0.7
            tx, ty = clamp(tx, 1.0, PITCH_L - 1.0), clamp(ty, 1.0, PITCH_W - 1.0)
            d = math.hypot(tx - sx, ty - sy)
            aerial = kind in ('air', 'cross')
            sig = A.pass_sigma(p, d, pr, aerial)
            R = 2.2 if aerial else 2.6
            acc = 1.0 - math.exp(-R * R / (2.0 * sig * sig))
            if aerial:
                tball = (0.95 + 0.030 * d) if kind == 'cross' else (0.85 + 0.036 * d)
                avg = d / tball
                ctrl = 0.82 if kind == 'cross' else 0.88
            else:
                arr = 7.5 if kind == 'ground' else 5.5
                v0 = min(ground_speed_for(d, arr), 34.0)
                tball = ground_travel_time(v0, d)
                avg = d / max(tball, 0.2)
                ctrl = 0.97 - 0.006 * arr
            risk = lane_risk(team, sx, sy, tx, ty, avg, aerial)
            trecv = 0.25 + math.hypot(q.x - tx, q.y - ty) / (q.top_speed * 0.85)
            slack = tball + 0.3 - trecv
            rf = 1.0 if slack >= 0 else max(0.05, 1.0 + 0.9 * slack)
            P = acc * (1.0 - risk) * rf * ctrl
            tu2, tv2 = team.to_uv(tx, ty)
            Vt = A.value_at(tu2, tv2)
            Vo = A.value_at(PITCH_L - tu2, PITCH_W - tv2)
            ev = P * (Vt + 0.05 * clamp((tu2 - u) / PITCH_L, -0.5, 1.0) + 0.004) - (1.0 - P) * Vo * risk_w
            out.append((ev, q, kind, tx, ty, P))
    return out


def best_option(p, m, kinds, min_dist=3.5, max_dist=45.0, backward_only=False):
    ctx = m.ctx[p.team.side]
    opts = eval_passes(p, m, ctx, kinds, A.pressure_on(m, p), min_dist, max_dist, backward_only)
    return max(opts, key=lambda o: o[0]) if opts else None


def carrier_decision(p, m, ctx):
    team, t, rng, b = p.team, p.team.tactics, m.rng, m.ball
    u, v = team.to_uv(p.x, p.y)
    pr = A.pressure_on(m, p)
    is_gk = p.role == 'GK'
    comp = p.a.composure / 100.0
    risk_w = 1.35 - 0.7 * t.risk
    opts = []
    if not is_gk:
        xg = A.xg_at(u, v)
        if xg > 0.015:
            fin = 0.55 + 0.9 * (p.a.finishing if math.hypot(PITCH_L - u, v - CY) <= 20 else p.a.long_shots) / 100.0
            opts.append((xg * fin * (1.0 - 0.40 * pr) * t.shoot_bias + 0.008, 'shoot', None))
    mind = (p.a.vision + p.a.composure) / 200.0 * (0.7 + 0.3 * p.stamina)
    blunder = rng.random() < 0.01 + 0.06 * (1.0 - mind) * (1.0 + pr)
    floor = {'ground': 0.60 + 0.20 * mind, 'through': 0.40 + 0.20 * mind,
             'air': 0.30 + 0.20 * mind, 'cross': 0.12}
    for ev, q, kind, tx, ty, P in eval_passes(p, m, ctx, ('ground', 'through', 'air', 'cross'), pr):
        if blunder or P >= floor[kind] - 0.15 * (t.risk - 0.5):
            opts.append((ev, 'pass', (q, kind, tx, ty)))
    if not is_gk:
        dsk = p.a.dribbling / 100.0
        opps = team.opp.on_pitch
        for ang in (-65, -35, 0, 35, 65):
            a = math.radians(ang)
            eu, ev_ = u + 7.0 * math.cos(a), v + 7.0 * math.sin(a)
            if not (1.0 < eu < PITCH_L - 1.5 and 1.5 < ev_ < PITCH_W - 1.5):
                continue
            ex, ey = team.world(eu, ev_)
            md = min(seg_dist(o.x, o.y, p.x, p.y, ex, ey) for o in opps)
            P = (1.0 - lane_risk(team, p.x, p.y, ex, ey, 6.0, False)) * (0.80 + 0.17 * dsk)
            for o in opps:                               # defenders already in contact range can still tackle during the carry
                dc = math.hypot(o.x - p.x, o.y - p.y)
                if dc < 2.5:
                    P *= 1.0 - 0.45 * (1.0 - dc / 2.5) * (1.0 - 0.4 * dsk)
            Vt, Vo = A.value_at(eu, ev_), A.value_at(PITCH_L - eu, PITCH_W - ev_)
            e = P * (0.7 * Vt + 0.05 * (eu - u) / PITCH_L + 0.004) - (1.0 - P) * Vo * risk_w - 0.002
            opts.append((e, 'dribble', (ex, ey, md)))
    if u < 24.0 and (pr > 0.3 or is_gk):
        opts.append((-0.012 * (1.0 + pr) if is_gk else 0.0 + 0.01 * (u < 14.0), 'clear', None))
    noise = (0.0008 + 0.009 * (1.0 - mind) * (1.0 + pr)) * (4.0 if blunder else 1.0)
    best = max(opts, key=lambda o: o[0] + rng.gauss(0.0, noise)) if opts else (0, 'clear', None)
    kind = best[1]
    if kind == 'shoot':
        A.execute_shot(m, p)
    elif kind == 'pass':
        q, k, tx, ty = best[2]
        A.execute_pass(m, p, q, k, tx, ty)
    elif kind == 'dribble':
        ex, ey, md = best[2]
        go(p, ex, ey, 'sprint' if md > 12.0 else 'run')
    else:
        A.execute_clearance(m, p)


# ------------------------------------------------------------------ off-ball behaviours
def track_runner(p, m, ctx):
    o = ctx.runner_marks.get(p.pid)
    if o is None:
        return False
    gx = p.team.own_goal_x
    ux, uy = unit(gx - o.x, CY - o.y)
    d = math.hypot(o.x - p.x, o.y - p.y)
    go(p, o.x + o.vx * 0.4 + ux * 1.6, o.y + o.vy * 0.4 + uy * 1.6, 'sprint' if d > 4.0 else 'run')
    return True


def free_ball_logic(p, m, ctx):
    b, team = m.ball, p.team
    ch = ctx.chase
    if b.pass_target is p and b.kick_team is team:
        go(p, p.int_x, p.int_y, 'sprint')
        return
    if ch and ch[0] is p and p.int_t < 6.0:
        go(p, p.int_x, p.int_y, 'sprint')
        return
    if len(ch) > 1 and ch[1] is p and p.int_t < 4.0:
        ob = min(q.int_t for q in team.opp.on_pitch)
        if ob < ch[0].int_t + 0.6:
            go(p, p.int_x, p.int_y, 'sprint')
            return
    if track_runner(p, m, ctx):
        return
    x, y = shape_xy(p, m, ctx)
    go(p, x, y, mode_for(math.hypot(x - p.x, y - p.y)))


def support_target(p, m, ctx):
    team, b, tick = p.team, m.ball, m.tick
    if p.support and tick < p.support_until:
        return p.support
    car = b.owner
    bx, by = shape_xy(p, m, ctx, True)
    opps = team.opp.on_pitch
    rng = m.rng
    carrier_u = team.x_to_u(car.x)
    if p.role in ('ST', 'LW', 'RW', 'AM') and carrier_u > 38.0 and rng.random() < 0.06:
        u = ctx.off_u - 0.4
        v = clamp(team.to_uv(bx, by)[1] + rng.gauss(0, 6.0), 8.0, PITCH_W - 8.0)
        p.support = team.world(u, v)
        p.run_until = p.support_until = tick + 40
        return p.support
    best, bs = (bx, by), -1e9
    for i in range(7):
        if i == 0:
            cx, cy = bx, by
        else:
            cx = bx + team.dir * rng.uniform(-6.0, 10.0)
            cy = by + rng.uniform(-10.0, 10.0)
        cx, cy = clamp(cx, 2.0, PITCH_L - 2.0), clamp(cy, 2.0, PITCH_W - 2.0)
        if team.x_to_u(cx) > PITCH_L - 16.0:
            cx = PITCH_L - 16.0 if team.dir > 0 else 16.0
        nd = min(math.hypot(cx - o.x, cy - o.y) for o in opps)
        lane = min(seg_dist(o.x, o.y, car.x, car.y, cx, cy) for o in opps)
        cu, cv = team.to_uv(cx, cy)
        dc = math.hypot(cx - car.x, cy - car.y)
        s = 0.5 * min(nd, 7.0) + 0.45 * min(lane, 4.0) + 28.0 * min(A.value_at(cu, cv), 0.12) \
            - 0.07 * abs(dc - 16.0) - 0.03 * math.hypot(cx - bx, cy - by)
        if cu > max(ctx.off_u, ctx.ball_u) - 0.3:
            s -= 5.0
        if s > bs:
            best, bs = (cx, cy), s
    p.support = best
    p.support_until = tick + int(rng.uniform(0.7, 1.6) * 30)
    return best


def attack_logic(p, m, ctx):
    if p.role == 'CB':
        x, y = shape_xy(p, m, ctx)
    else:
        x, y = support_target(p, m, ctx)
    d = math.hypot(x - p.x, y - p.y)
    go(p, x, y, 'sprint' if p.run_until > m.tick else mode_for(d))


def defend_logic(p, m, ctx):
    team, t, car, rng = p.team, p.team.tactics, m.ball.owner, m.rng
    gx = team.own_goal_x
    if p.pid in ctx.pressers:
        d = math.hypot(car.x - p.x, car.y - p.y)
        if d < 2.2 and p.tackle_cd <= 0 and p.stun <= 0:
            prob = 0.03 + 0.05 * p.a.aggression / 100.0 + 0.02 * t.pressing + (0.05 if car.hold > 0 else 0.0)
            if team.x_to_u(p.x) < BOX_L and BOX_Y0 < p.y < BOX_Y1:
                prob *= 0.6                                    # defenders are careful inside their own box
            prob *= 0.15                                       # pick the moment instead of lunging
            if rng.random() < prob:
                A.attempt_tackle(m, p, car)
                p.tackle_cd = 3.0 + 2.0 * rng.random()
                return
        if d < 3.5 and rng.random() < 0.5:                # jockey: stay goalside, delay
            ux, uy = unit(gx - car.x, CY - car.y)
            go(p, car.x + ux * 1.7, car.y + uy * 1.7, 'run')
        else:
            lead = min(0.6, d / 8.0)
            go(p, car.x + car.vx * lead, car.y + car.vy * lead, 'sprint' if d > 9.0 else 'run')
        return
    if p.pid in ctx.covers:
        ux, uy = unit(gx - car.x, CY - car.y)
        go(p, car.x + ux * 6.0, car.y + uy * 6.0, 'run')
        return
    if track_runner(p, m, ctx):
        return
    sx, sy = shape_xy(p, m, ctx)
    mark = ctx.marks.get(p.pid)
    if mark is not None:
        ux, uy = unit(gx - mark.x, CY - mark.y)
        dm = 1.6 + 1.6 * (1.0 - p.a.marking / 100.0)
        w = 0.35 + 0.45 * t.marking
        if team.x_to_u(mark.x) < 26.0:                  # tight marking in and around our own box
            dm = 0.9 + 1.0 * (1.0 - p.a.marking / 100.0)
            w = 0.92
        sx = sx * (1 - w) + (mark.x + ux * dm) * w
        sy = sy * (1 - w) + (mark.y + uy * dm) * w
    dd = math.hypot(sx - p.x, sy - p.y)
    go(p, sx, sy, 'sprint' if dd > 26.0 else ('run' if dd > 13.0 else ('jog' if dd > 5.0 else 'walk')))


def gk_logic(p, m, ctx):
    team, b = p.team, m.ball
    if p.mode == 'dive' and m.tick < p.dive_until:
        return
    gx = team.own_goal_x
    area = abs(b.x - gx) < BOX_L + 3 and BOX_Y0 - 3 < b.y < BOX_Y1 + 3
    others = [q.int_t for q in team.on_pitch if q is not p]
    if b.owner is None and area and others and p.int_t < min(others) - 0.1 and p.int_t < 3.5 and b.save_plan is None:
        go(p, p.int_x, p.int_y, 'sprint')
        return
    ux, uy = unit(b.x - gx, b.y - CY)
    dball = math.hypot(b.x - gx, b.y - CY)
    if dball < 22.0:
        out = 2.0 + (22.0 - dball) * 0.10
    else:
        out = 2.5
        if ctx.in_poss or team.tactics.defensive_line > 0.55:
            out = clamp(2.5 + 0.20 * (dball - 22.0) * (0.4 + team.tactics.defensive_line), 2.5, 13.0)
    gs = 1.0 if gx == 0 else -1.0
    tx = gx + gs * max(0.4, abs(ux) * out)
    ty = clamp(CY + uy * out, GOAL_Y0 - 0.5, GOAL_Y1 + 0.5)
    go(p, tx, ty, 'run' if math.hypot(tx - p.x, ty - p.y) > 3 else 'jog')
