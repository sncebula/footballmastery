"""Dead-ball situations: kick-off, throw-in, goal kick, corner, free kick, penalty."""
import math
from .config import *
from .physics import *
from . import ai, actions as A


class Restart:
    def __init__(self, kind, team, x, y, taker, min_wait, max_wait, indirect=False):
        self.kind, self.team, self.x, self.y = kind, team, x, y
        self.taker, self.min_wait, self.max_wait, self.indirect = taker, min_wait, max_wait, indirect
        self.timer = 0.0
        self.nominal = 0.0


def _outfield(team):
    return [p for p in team.on_pitch if p.role != 'GK']


def pick_taker(m, kind, team, x, y):
    out = _outfield(team)
    if kind == 'GOAL_KICK':
        return team.gk() or min(out, key=lambda p: team.x_to_u(p.x))
    if kind == 'KICKOFF':
        fw = [p for p in out if p.role == 'ST'] or out
        return fw[0]
    if kind == 'PENALTY':
        return max(out, key=lambda p: p.a.finishing + p.a.composure)
    if kind == 'CORNER':
        return max(out, key=lambda p: p.a.crossing + p.a.set_pieces - 0.5 * math.hypot(p.x - x, p.y - y))
    if kind == 'FREE_KICK':
        u, v = team.to_uv(x, y)
        if PITCH_L - u < 34.0:
            return max(out, key=lambda p: p.a.set_pieces + p.a.shooting + p.a.long_shots - 2.0 * math.hypot(p.x - x, p.y - y))
        return min(out, key=lambda p: math.hypot(p.x - x, p.y - y))
    return min(out, key=lambda p: math.hypot(p.x - x, p.y - y))      # THROW_IN


def setup_restart(m, kind, team, x, y, indirect=False, instant=False):
    b = m.ball
    b.place(x, y)
    b.indirect_pending = indirect
    # Real-match dead-ball durations (nominal, seconds). The viewer only waits for the shorter
    # visible time; the difference is deducted from the match clock when the ball is played.
    nominal = {'KICKOFF': 8.0, 'THROW_IN': 9.0, 'GOAL_KICK': 14.0, 'CORNER': 26.0,
               'FREE_KICK': 20.0, 'PENALTY': 35.0}[kind]
    min_w, max_w = {'KICKOFF': (4.0, 8.0), 'THROW_IN': (3.0, 7.0), 'GOAL_KICK': (4.0, 9.0),
                    'CORNER': (7.0, 14.0), 'FREE_KICK': (6.0, 12.0), 'PENALTY': (9.0, 16.0)}[kind]
    if kind == 'FREE_KICK' and not indirect:
        u, _ = team.to_uv(x, y)
        if u < PITCH_L * 0.55:
            nominal, min_w, max_w = 6.0, 3.0, 7.0           # quick free kick in own half
    if instant:
        nominal = 0.0
    for t in m.teams:
        for p in t.on_pitch:
            p.stun = 0.0
    taker = pick_taker(m, kind, team, x, y)
    if not instant:
        m.on_deadball()
    extra, m.extra_delay = m.extra_delay, 0.0       # substitutions, injury treatment, cards
    vis = min(extra * 0.15, 8.0)                    # long stoppages are mostly skipped on screen
    m.restart = Restart(kind, team, x, y, taker, min_w + vis, max_w + vis, indirect)
    m.restart.nominal = nominal + extra
    b.indirect_player = taker
    m.state = kind
    assign_targets(m)
    if instant:
        for t in m.teams:
            for p in t.on_pitch:
                p.x, p.y, p.vx, p.vy = p.tx, p.ty, 0.0, 0.0
                p.facing = 0.0 if t.dir > 0 else math.pi
        m.restart.timer = min_w - 1.5


def _push_out(x, y, cx, cy, rad):
    d = math.hypot(x - cx, y - cy)
    if d < rad:
        if d < 1e-6:
            return cx + rad, cy
        return cx + (x - cx) / d * rad, cy + (y - cy) / d * rad
    return x, y


def _set_uv(team, p, u, v, mode='jog'):
    x, y = team.world(u, v)
    ai.go(p, x, y, mode)


def assign_targets(m):
    r, b = m.restart, m.ball
    team, opp, kind = r.team, r.team.opp, r.kind
    ai.refresh_ctx(m, poss_team=team, light=True)
    bx, by = b.x, b.y
    for t in m.teams:
        ctx = m.ctx[t.side]
        gs = 1.0 if t.own_goal_x == 0 else -1.0
        for p in t.on_pitch:
            if p.role == 'GK':
                ai.go(p, t.own_goal_x + gs * 2.5, CY + clamp((by - CY) * 0.12, -3.0, 3.0), 'jog')
            else:
                x, y = ai.shape_xy(p, m, ctx)
                ai.go(p, x, y, 'jog')
    taker = r.taker
    ai.go(taker, bx, by, 'jog')

    if kind == 'KICKOFF':
        for t in m.teams:
            for p in _outfield(t):
                if p is taker:
                    continue
                u, v = t.to_uv(p.tx, p.ty)
                u = min(u, CX - 0.6)
                x, y = t.world(u, v)
                if t is not team:
                    x, y = _push_out(x, y, CX, CY, CIRCLE_R + 0.6)
                ai.go(p, x, y, 'jog')
        others = sorted([p for p in _outfield(team) if p is not taker], key=lambda p: -(p.slot_nx or 0))
        if others:
            _set_uv(team, others[0], CX - 1.2, CY + 4.0)
        ai.go(taker, bx - team.dir * 0.7, by, 'jog')

    elif kind == 'GOAL_KICK':
        for p in _outfield(opp):
            u, v = team.to_uv(p.tx, p.ty)
            if u < BOX_L + 2.0:
                x, y = team.world(BOX_L + 2.0, v)
                ai.go(p, x, y, 'jog')

    elif kind == 'THROW_IN':
        mates = sorted([p for p in _outfield(team) if p is not taker], key=lambda p: math.hypot(p.x - bx, p.y - by))
        inward = 1.0 if by < CY else -1.0
        for i, p in enumerate(mates[:2]):
            ai.go(p, bx + (-6.0 if i == 0 else 6.0), by + inward * 7.0, 'jog')
        foes = sorted(_outfield(opp), key=lambda p: math.hypot(p.x - bx, p.y - by))
        for p, mate in zip(foes[:2], mates[:2]):
            ai.go(p, mate.tx + (opp.own_goal_x - mate.tx) * 0.04, mate.ty, 'jog')

    elif kind == 'CORNER':
        s = 1.0 if by > CY else -1.0
        spots = [(PITCH_L - 3.0, CY + s * 3.0), (PITCH_L - 6.5, CY + s * 1.5), (PITCH_L - 11.0, CY),
                 (PITCH_L - 6.0, CY - s * 4.0), (PITCH_L - 4.0, CY - s * 1.5), (PITCH_L - 18.0, CY + s * 7.0),
                 (PITCH_L - 17.0, CY - s * 8.0)]
        mates = sorted([p for p in _outfield(team) if p is not taker], key=lambda p: (p.slot_nx or 0))
        stay, rest = mates[:2], mates[2:]
        for i, p in enumerate(stay):
            _set_uv(team, p, 46.0, CY + (i * 2 - 1) * 12.0)
        rest.sort(key=lambda p: -p.a.heading)
        att_spots = []
        for p, sp in zip(rest, spots):
            _set_uv(team, p, sp[0], sp[1])
            att_spots.append(sp)
        gx = opp.own_goal_x
        gs = 1.0 if gx == 0 else -1.0
        foes = sorted(_outfield(opp), key=lambda p: -(p.a.marking + p.a.heading))
        foes_posts = foes[-2:]
        for p, yy in zip(foes_posts, (GOAL_Y0 + 0.5, GOAL_Y1 - 0.5)):
            ai.go(p, gx + gs * 0.6, yy, 'jog')
        for p, sp in zip(foes[:-2], att_spots):
            ax, ay = team.world(*sp)
            ux, uy = unit(gx - ax, CY - ay)
            ai.go(p, ax + ux * 1.0, ay + uy * 1.0, 'jog')
        for p in foes[len(att_spots):-2]:
            _set_uv(opp, p, 18.0, CY + (hash(p.pid) % 5 - 2) * 4.0)
        for p in _outfield(opp):
            x, y = _push_out(p.tx, p.ty, bx, by, CIRCLE_R + 0.3)
            ai.go(p, x, y, 'jog')
        ai.go(taker, bx, by, 'jog')

    elif kind == 'FREE_KICK':
        u, v = team.to_uv(bx, by)
        dg = math.hypot(PITCH_L - u, v - CY)
        gx = opp.own_goal_x
        gs = 1.0 if gx == 0 else -1.0
        if dg < 32.0:
            n = int(clamp(int((34.0 - dg) / 4.5) + 1, 1, 5))
            ux, uy = unit(gx - bx, CY - by)
            wcx, wcy = bx + ux * CIRCLE_R * 1.02, by + uy * CIRCLE_R * 1.02
            foes = sorted(_outfield(opp), key=lambda p: math.hypot(p.x - bx, p.y - by))
            wall = foes[:n]
            for i, p in enumerate(wall):
                off = (i - (n - 1) / 2.0) * 0.75
                ai.go(p, wcx - uy * off, wcy + ux * off, 'jog')
            spots = [(PITCH_L - 9.0, CY + 4.0), (PITCH_L - 11.0, CY - 4.0), (PITCH_L - 7.0, CY),
                     (PITCH_L - 14.0, CY + 8.0), (PITCH_L - 14.0, CY - 8.0)]
            mates = sorted([p for p in _outfield(team) if p is not taker], key=lambda p: -p.a.heading)
            for p, sp in zip(mates[:5], spots):
                _set_uv(team, p, sp[0], sp[1])
            rem = [p for p in _outfield(opp) if p not in wall]
            for p, sp in zip(sorted(rem, key=lambda p: -p.a.marking), spots):
                ax, ay = team.world(*sp)
                ux2, uy2 = unit(gx - ax, CY - ay)
                ai.go(p, ax + ux2, ay + uy2, 'jog')
            ogk = opp.gk()
            if ogk:
                ai.go(ogk, gx + gs * 1.5, CY + clamp((by - CY) * 0.12, -2.0, 2.0), 'jog')
        for p in _outfield(opp):
            if dg >= 32.0 or math.hypot(p.tx - bx, p.ty - by) < CIRCLE_R:
                x, y = _push_out(p.tx, p.ty, bx, by, CIRCLE_R + 0.3) if dg >= 32.0 else (p.tx, p.ty)
                ai.go(p, x, y, 'jog')
        ai.go(taker, bx, by, 'jog')

    elif kind == 'PENALTY':
        for t in m.teams:
            others = [p for p in _outfield(t) if p is not taker]
            n = len(others)
            for i, p in enumerate(others):
                _set_uv(team, p, PITCH_L - 21.0, CY + 3.0 * (i - (n - 1) / 2.0) + (1.5 if t is opp else 0.0))
        gk = opp.gk()
        if gk:
            ai.go(gk, opp.own_goal_x + (0.3 if opp.own_goal_x == 0 else -0.3), CY, 'jog')
        ai.go(taker, bx - team.dir * 0.8, by, 'jog')


def execute(m):
    r, b = m.restart, m.ball
    m.clock += max(0.0, r.nominal - r.timer)        # time the referee/teams really lose, skipped on screen
    kind, team, p = r.kind, r.team, r.taker
    p.x, p.y = b.x - team.dir * 0.5, b.y
    p.vx = p.vy = 0.0
    p.facing = 0.0 if team.dir > 0 else math.pi
    m.state = 'PLAY'
    m.restart = None
    ctx = m.ctx[team.side]
    ai.refresh_ctx(m, poss_team=team)
    u, v = team.to_uv(b.x, b.y)
    dg = math.hypot(PITCH_L - u, v - CY)
    p.stats['set_pieces'] += 1

    if kind == 'PENALTY':
        m.log('PENALTY_TAKEN', team, p, '')
        A.execute_shot(m, p, penalty=True)
        return
    if kind == 'KICKOFF':
        opt = ai.best_option(p, m, ('ground',), 3.0, 30.0, backward_only=True) or ai.best_option(p, m, ('ground',), 3.0, 30.0)
        if opt:
            A.execute_pass(m, p, opt[1], 'ground', opt[3], opt[4], exempt=True)
        else:
            q = min(_outfield(team), key=lambda q: math.hypot(q.x - b.x, q.y - b.y) if q is not p else 1e9)
            A.execute_pass(m, p, q, 'ground', q.x, q.y, exempt=True)
        return
    if kind == 'CORNER':
        team.stats['corners'] += 1
        rest = [q for q in _outfield(team) if q is not p and team.x_to_u(q.x) > PITCH_L - 22.0]
        if rest and m.rng.random() < 0.92:
            q = m.rng.choice(sorted(rest, key=lambda q: -q.a.heading)[:3])
            A.execute_pass(m, p, q, 'cross', q.tx, q.ty, exempt=True)
        else:
            opt = ai.best_option(p, m, ('ground',), 3.0, 25.0)
            if opt:
                A.execute_pass(m, p, opt[1], 'ground', opt[3], opt[4], exempt=True)
            else:
                A.execute_clearance(m, p)
        return
    if kind == 'FREE_KICK':
        if dg < 30.0 and not r.indirect and p.a.shooting + p.a.set_pieces > 80 and m.rng.random() < 0.65:
            A.execute_shot(m, p, kind='freekick', curl=m.rng.choice((-1, 1)) * 0.12)
            return
        if dg < 34.0 and u > PITCH_L - 34.0 and abs(v - CY) > 12.0:
            rest = [q for q in _outfield(team) if q is not p and team.x_to_u(q.x) > PITCH_L - 22.0]
            if rest:
                q = m.rng.choice(sorted(rest, key=lambda q: -q.a.heading)[:3])
                A.execute_pass(m, p, q, 'cross', q.tx, q.ty, exempt=True)
                return
    kinds = ('ground', 'air') if kind in ('GOAL_KICK', 'FREE_KICK') else ('ground',)
    maxd = 30.0 if kind == 'THROW_IN' else 65.0
    opt = ai.best_option(p, m, kinds, 3.0, maxd)
    if opt is None:
        q = min([q for q in _outfield(team) if q is not p] or [p],
                key=lambda q: math.hypot(q.x - b.x, q.y - b.y))
        A.execute_pass(m, p, q, 'ground', q.x, q.y, exempt=True)
    else:
        k = 'throw' if kind == 'THROW_IN' else opt[2]
        A.execute_pass(m, p, opt[1], k, opt[3], opt[4], exempt=True, sigma_mult=1.3 if kind == 'THROW_IN' else 1.0)
