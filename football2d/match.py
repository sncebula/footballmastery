"""Match controller: fixed-step simulation, ball/player contact resolution and the referee."""
import math
import random
from collections import defaultdict
from .config import *
from .physics import *
from .entities import GROUP
from . import ai, actions as A, setpieces as SP

PASS_KINDS = A.PASS_KINDS
DEAD_STATES = ('KICKOFF', 'THROW_IN', 'GOAL_KICK', 'CORNER', 'FREE_KICK', 'PENALTY')


class Match:
    def __init__(self, home, away, seed=None, half_minutes=45.0):
        self.rng = random.Random(seed)
        self.home, self.away = home, away
        self.teams = (home, away)
        home.opp, away.opp = away, home
        self.ball = Ball()
        self.ctx = {0: ai.TeamCtx(), 1: ai.TeamCtx()}
        self.tick = 0
        self.clock = 0.0
        self.period = 1
        self.half_len = half_minutes * 60.0
        self.stoppage = 0.0
        self.stoppage_set = False
        self.time_lost = 0.0
        self.state = 'KICKOFF'
        self.restart = None
        self.events = []
        self.finished = False
        self.goal_timer = 0.0
        self.pending_kickoff = None
        self.ht_timer = 0
        self.poss_time = [0.0, 0.0]
        self.play_time = 0.0
        self._sub_windows = [0, 0]
        self.extra_delay = 0.0
        for t in self.teams:
            for p in t.all:
                p.facing = 0.0 if t.dir > 0 else math.pi
        SP.setup_restart(self, 'KICKOFF', home, CX, CY, instant=True)

    # ------------------------------------------------------------ public helpers
    def log(self, kind, team=None, player=None, text=''):
        self.events.append((self.clock, kind, team.name if team else '', player.name if player else '', text))

    def clock_str(self):
        if self.clock >= self.period * self.half_len:
            extra = int((self.clock - self.period * self.half_len) // 60) + 1
            return f"{int(self.period * self.half_len // 60)}+{extra}'"
        return f"{int(self.clock // 60) + 1}'"

    def run(self, max_ticks=None):
        n = 0
        while not self.finished:
            self.step()
            n += 1
            if max_ticks and n >= max_ticks:
                break

    # ------------------------------------------------------------ main loop
    def step(self):
        if self.finished:
            return
        st = self.state
        if st == 'HALFTIME':
            self.ht_timer -= 1
            if self.ht_timer <= 0:
                self._start_second_half()
            return
        self.tick += 1
        self.clock += DT
        if st == 'PLAY':
            self._play()
        elif st == 'GOAL':
            self._goal_wait()
        else:
            self._deadball()
        if not self.finished:
            self._time_rules()

    def _play(self):
        if self.tick % AI_INTERVAL == 0:
            ai.refresh_ctx(self)
        ai.update_players(self)
        if self.state != 'PLAY':
            return
        self._move_players()
        self._update_ball()
        if self.state != 'PLAY':
            return
        self._check_bounds()
        b = self.ball
        pt = b.owner.team if b.owner else b.last_team
        if pt is not None:
            self.poss_time[pt.side] += DT
        self.play_time += DT

    def _deadball(self):
        r = self.restart
        r.timer += DT
        if self.tick % AI_INTERVAL == 0:
            SP.assign_targets(self)
        self._move_players()
        b = self.ball
        t = r.taker
        near = math.hypot(t.x - b.x, t.y - b.y) < 1.4
        if r.timer >= r.min_wait and (near or r.timer >= r.max_wait):
            SP.execute(self)

    def _goal_wait(self):
        self.goal_timer += DT
        for t in self.teams:
            for p in t.on_pitch:
                p.mode = 'walk'
                p.tx, p.ty = p.x + p.vx, p.y + p.vy
        self._move_players()
        if self.goal_timer > 8.0:                        # short celebration on screen
            self.clock += 22.0                           # celebration + walk back, deducted from the clock
            # everybody starts the kick-off standing in position, exactly like the start of the match
            SP.setup_restart(self, 'KICKOFF', self.pending_kickoff, CX, CY, instant=True)

    # ------------------------------------------------------------ movement
    def _move_players(self):
        dt = DT
        for team in self.teams:
            for p in team.on_pitch:
                if p.touch_cd > 0:
                    p.touch_cd -= dt
                if p.tackle_cd > 0:
                    p.tackle_cd -= dt
                if p.hold > 0:
                    p.hold -= dt
                stunned = p.stun > 0
                if stunned:
                    p.stun -= dt
                dx, dy = p.tx - p.x, p.ty - p.y
                d = math.hypot(dx, dy)
                if stunned or p.mode == 'stop' or d < 0.08:
                    dvx = dvy = 0.0
                else:
                    cap = p.speed_cap(p.mode)
                    if self.ball.owner is p:                 # running with the ball is slower
                        cap *= 0.88 + 0.10 * p.a.dribbling / 100.0
                    sp_des = min(cap, d * 2.8)
                    dvx, dvy = dx / d * sp_des, dy / d * sp_des
                ax, ay = dvx - p.vx, dvy - p.vy
                dv = math.hypot(ax, ay)
                amax = p.accel * dt * (1.0 if math.hypot(dvx, dvy) < math.hypot(p.vx, p.vy) else 1.0)
                if dv > amax:
                    ax, ay = ax * amax / dv, ay * amax / dv
                v_now = math.hypot(p.vx, p.vy)
                if v_now > 0.5:
                    ux, uy = p.vx / v_now, p.vy / v_now
                    along = ax * ux + ay * uy
                    if along > 0:                        # speeding up gets harder near top speed
                        cut = along * min(0.9, v_now / p.top_speed)
                        ax -= cut * ux
                        ay -= cut * uy
                p.vx += ax
                p.vy += ay
                p.x += p.vx * dt
                p.y += p.vy * dt
                sp = math.hypot(p.vx, p.vy)
                if sp > 0.8:
                    df = (math.atan2(p.vy, p.vx) - p.facing + math.pi) % (2 * math.pi) - math.pi
                    mr = p.turn_rate * dt
                    p.facing += clamp(df, -mr, mr)
                s = sp / p.top_speed
                drain = 0.0007 * s * s * (1.35 - 0.6 * p.a.stamina / 100.0)
                rec = 0.00005 * max(0.0, 0.3 - s) / 0.3
                p.stamina = clamp(p.stamina - (drain - rec) * dt, 0.05, 1.0)
                p.stats['dist'] += sp * dt
                p.x = clamp(p.x, -3.0, PITCH_L + 3.0)
                p.y = clamp(p.y, -3.0, PITCH_W + 3.0)
        if self.tick % 3 == 0:
            self._separate()

    def _separate(self):
        pl = [p for t in self.teams for p in t.on_pitch]
        n = len(pl)
        for i in range(n):
            a = pl[i]
            for j in range(i + 1, n):
                c = pl[j]
                dx = c.x - a.x
                if dx > 0.8 or dx < -0.8:
                    continue
                dy = c.y - a.y
                if dy > 0.8 or dy < -0.8:
                    continue
                d = math.hypot(dx, dy)
                if d < 0.7:
                    if d < 1e-6:
                        dx, dy, d = 0.01, 0.0, 0.01
                    k = (0.7 - d) * 0.5 / d
                    a.x -= dx * k
                    a.y -= dy * k
                    c.x += dx * k
                    c.y += dy * k

    # ------------------------------------------------------------ ball
    def _update_ball(self):
        b = self.ball
        b.px, b.py, b.pz = b.x, b.y, b.z
        o = b.owner
        if o is not None:
            sp = math.hypot(o.vx, o.vy)
            off = 0.45 + 0.035 * sp
            b.x = o.x + math.cos(o.facing) * off
            b.y = o.y + math.sin(o.facing) * off
            b.z = 0.0
            b.vx, b.vy, b.vz = o.vx, o.vy, 0.0
            return
        b.step(DT)
        self._ball_contacts()
        if self.state != 'PLAY':
            return
        plan = b.save_plan
        if plan is not None and (b.px - plan['gx']) * (b.x - plan['gx']) <= 0 and b.px != b.x:
            self._resolve_save(plan, contact=False)

    def _ball_contacts(self):
        b = self.ball
        if b.z > 3.0:
            return
        cands = []
        rng = self.rng
        for team in self.teams:
            for p in team.on_pitch:
                if p.touch_cd > 0 or p.stun > 0.25:
                    continue
                d = seg_dist(p.x, p.y, b.px, b.py, b.x, b.y)
                if b.kind in PASS_KINDS and p.team is not b.kick_team and p is not b.pass_target:
                    if self.tick - b.kick_tick < 9 and d > 0.45:      # opponents need time to react to a pass
                        continue
                    if rng.random() < 0.12:                             # ball slips through the legs
                        continue
                r = p.reach if b.z <= 1.0 else (p.reach * 0.9 if b.z <= 2.2 else p.reach * 0.75)
                if p.role == 'GK':
                    r += 0.5 + (0.4 if b.z > 1.0 else 0.0)
                if b.kind in PASS_KINDS and p.team is not b.kick_team and p is not b.pass_target:
                    r *= 0.75
                if d <= r:
                    cands.append((d - 0.003 * (p.a.anticipation + p.a.agility) + rng.gauss(0, 0.2), p))
        if not cands:
            return
        cands.sort(key=lambda c: c[0])
        p = cands[0][1]
        if b.z > 1.6:                                   # aerial duel
            rivals = [c[1] for c in cands if c[1].team is not p.team]
            if rivals:
                q = rivals[0]
                def sc(x):
                    a = x.a
                    return 0.5 * a.heading + 0.2 * a.strength + 0.1 * a.agility + 0.2 * a.anticipation + rng.gauss(0, 10)
                w, l = (p, q) if sc(p) >= sc(q) else (q, p)
                if p.role != 'GK' and q.role != 'GK' and rng.random() < 0.035:
                    self.call_foul(w if w.a.aggression > l.a.aggression else l, l if w.a.aggression > l.a.aggression else w, b.x, b.y)
                    return
                p = w
        self._play_ball(p)

    def _play_ball(self, p):
        b = self.ball
        speed = b.speed()
        plan = b.save_plan
        if plan is not None and p is plan['gk']:
            self._resolve_save(plan, contact=True)
            return
        if speed > 15.0 and p.role != 'GK' and b.kick_team is not None and p is not b.pass_target:
            if p.team is not b.kick_team:               # defender in the path of a hard-hit ball
                if self.rng.random() < 0.70:
                    self._block(p)
                return
            if b.kind == 'shot':
                return
        if b.z > 1.6 or (p.role == 'GK' and b.z > 1.0):
            if speed < 9.0 and b.z < 2.0 and p.role != 'GK':
                self._control(p)
            else:
                self._header(p)
        else:
            self._control(p)

    def _block(self, p):
        b = self.ball
        if not self._on_touch(p):
            return
        ang = math.atan2(b.vy, b.vx) + self.rng.gauss(0, 1.2)
        sp = max(3.0, math.hypot(b.vx, b.vy) * 0.35)
        b.vx, b.vy, b.vz = math.cos(ang) * sp, math.sin(ang) * sp, self.rng.uniform(0, 3.0)
        b.kind = 'block'
        b.save_plan = None
        b.pass_target = None
        b._pred = None
        b.kick_team = p.team
        p.team.stats['blocks'] += 1
        p.touch_cd = 0.3

    def _control(self, p):
        b, rng, a = self.ball, self.rng, p.a
        if not self._on_touch(p):
            return
        rel = math.hypot(b.vx - p.vx, b.vy - p.vy)
        skill = (0.7 * a.first_touch + 0.1 * a.composure + 0.2 * a.agility) / 100.0
        pc = 0.985 - 0.005 * rel * (1.6 - skill) - 0.35 * (1.4 - skill) * A.pressure_on(self, p)
        if b.z > 0.9:
            pc -= 0.12
        if p.role == 'GK':
            pc += 0.05
        if rng.random() < clamp(pc, 0.15, 0.985):
            self.gain_control(p)
        else:
            ang = math.atan2(b.vy, b.vx) + rng.gauss(0, 0.9)
            sp = max(2.0, math.hypot(b.vx, b.vy) * 0.45)
            b.vx, b.vy, b.vz = math.cos(ang) * sp, math.sin(ang) * sp, rng.uniform(0, 1.5)
            b.last_player, b.last_team = p, p.team
            b.kind = None
            b.pass_target = None
            b._pred = None
            p.touch_cd = 0.35

    def _header(self, p):
        b, rng = self.ball, self.rng
        if not self._on_touch(p):
            return
        if p.role == 'GK':
            crowd = sum(1 for o in p.team.opp.on_pitch if math.hypot(o.x - b.x, o.y - b.y) < 3.0)
            pc = 0.45 + 0.40 * p.a.gk_handling / 100.0 + 0.2 * p.a.gk_command / 100.0 - 0.18 * crowd - (0.25 if b.speed() > 18 else 0.0)
            if rng.random() < clamp(pc, 0.1, 0.97):
                self.gain_control(p)
            else:
                gs = 1.0 if p.team.own_goal_x == 0 else -1.0
                b.vx, b.vy, b.vz = gs * rng.uniform(6, 12), rng.gauss(0, 6), 3.0
                b.last_player, b.last_team = p, p.team
                b.kind = None
                b.pass_target = None
                b._pred = None
                p.touch_cd = 0.5
            return
        A.execute_header(self, p)

    def _on_touch(self, p):
        """Bookkeeping for any touch. Returns False if the touch is an offside offence."""
        b = self.ball
        if b.offside_set:
            if p.team is b.kick_team:
                if p.pid in b.offside_set:
                    self.call_offside(p)
                    return False
                b.offside_set = frozenset()
            else:
                b.offside_set = frozenset()
        if b.indirect_pending and p is not b.indirect_player:
            b.indirect_pending = False
        b.prev_player = b.last_player
        b.last_player, b.last_team = p, p.team
        return True

    def gain_control(self, p):
        b = self.ball
        if b.kind in PASS_KINDS and b.kick_player is not None and p is not b.kick_player:
            if p.team is b.kick_team:
                b.kick_team.stats['passes_ok'] += 1
                b.kick_team.stats['ok_' + b.kind] += 1
                b.kick_player.stats['passes_ok'] += 1
            else:
                p.team.stats['interceptions'] += 1
        p.recv_kind = b.kind
        b.owner = p
        b.prev_player = b.last_player
        b.last_player, b.last_team = p, p.team
        b.vx, b.vy, b.vz, b.z, b.spin = p.vx, p.vy, 0.0, 0.0, 0.0
        b.kind = None
        b.pass_target = None
        b.save_plan = None
        b.shooter = None
        b._pred = None
        a = p.a
        if p.role == 'GK':
            p.hold = 1.0 + self.rng.random() * 2.5
        else:
            h = 1.00 - 0.30 * a.composure / 100.0 - 0.20 * a.vision / 100.0 + 0.20 * (1 - a.first_touch / 100.0)
            pr = A.pressure_on(self, p)
            p.hold = max(0.08, h * (2.3 - 1.2 * p.team.tactics.tempo) * (1.0 - 0.8 * pr))
            u = p.team.x_to_u(p.x)
            if pr > 0.35 and u < 22.0 and p.role != 'GK':        # first-time clearance under pressure in the danger zone
                p.hold = 0.0
                p.next_decision = self.tick

    # ------------------------------------------------------------ saves
    def _resolve_save(self, plan, contact):
        b, rng = self.ball, self.rng
        gk = plan['gk']
        b.save_plan = None
        gs = 1.0 if gk.team.own_goal_x == 0 else -1.0
        if rng.random() < plan['p']:
            self._on_touch(gk)
            gk.team.stats['saves'] += 1
            gk.stats['saves'] += 1
            if rng.random() < plan['catch']:
                b.x, b.y = gk.x + gs * 0.3, gk.y
                self.gain_control(gk)
                self.log('SAVE', gk.team, gk, 'caught')
            else:
                if not contact:
                    b.x, b.y, b.z = plan['gx'] + gs * 0.6, clamp(plan['y'], GOAL_Y0, GOAL_Y1), plan['z']
                b.vx, b.vy, b.vz = gs * rng.uniform(3, 9), rng.gauss(0, 5), rng.uniform(0.5, 4.0)
                b.kind = None
                b.pass_target = None
                b.kick_team = gk.team
                b._pred = None
                gk.touch_cd = 0.5
                self.log('SAVE', gk.team, gk, 'parried')
        else:
            gk.touch_cd = 0.4

    # ------------------------------------------------------------ out of play / goals
    def _check_bounds(self):
        b = self.ball
        x, y = b.x, b.y
        if 0.0 <= x <= PITCH_L and 0.0 <= y <= PITCH_W:
            return
        last = b.last_team or self.home
        px, py = b.px, b.py
        if x < 0.0 or x > PITCH_L:
            gx = 0.0 if x < 0.0 else PITCH_L
            f = (gx - px) / (x - px) if x != px else 0.0
            yc = py + (y - py) * f
            zc = b.pz + (b.z - b.pz) * f
            inside = GOAL_Y0 <= yc <= GOAL_Y1
            hit_post = (abs(yc - GOAL_Y0) < 0.12 or abs(yc - GOAL_Y1) < 0.12) and zc < GOAL_H
            hit_bar = inside and abs(zc - GOAL_H) < 0.12
            if (hit_post or hit_bar) and b.owner is None:
                gs = 1.0 if gx == 0 else -1.0
                b.x, b.y = gx + gs * 0.2, yc
                b.vx = gs * abs(b.vx) * 0.5
                b.vy = b.vy * 0.4 + self.rng.gauss(0, 2.0)
                b.vz = abs(b.vz) * 0.3 if hit_bar else b.vz
                if hit_bar:
                    b.z = GOAL_H - 0.15
                    b.vz = -2.0
                b.save_plan = None
                b._pred = None
                last.stats['woodwork'] += 1
                self.log('WOODWORK', last, b.last_player, '')
                return
            if inside and zc < GOAL_H:
                self._goal(gx)
                return
            attacker_goal_team = self.home if self.home.opp_goal_x == gx else self.away   # team attacking this goal
            defender = attacker_goal_team.opp
            if last is defender:
                cy = 0.0 if yc < CY else PITCH_W
                SP.setup_restart(self, 'CORNER', attacker_goal_team, gx, cy)
            else:
                gs = 1.0 if gx == 0 else -1.0
                SP.setup_restart(self, 'GOAL_KICK', defender, gx + gs * SIX_L, CY + (7.0 if yc > CY else -7.0))
            self.time_lost += 4
            return
        edge = 0.0 if y < 0.0 else PITCH_W
        f = (edge - py) / (y - py) if y != py else 0.0
        xc = clamp(px + (x - px) * f, 0.5, PITCH_L - 0.5)
        SP.setup_restart(self, 'THROW_IN', last.opp, xc, edge)
        self.time_lost += 2

    def _goal(self, gx):
        b = self.ball
        scoring = self.home if self.home.opp_goal_x == gx else self.away
        last_p = b.last_player
        if last_p is not None and b.last_team is not scoring:
            scoring.stats['own_goals_for'] += 1
            self.log('GOAL', scoring, last_p, 'own goal')
        else:
            if b.indirect_pending:
                gs = 1.0 if gx == 0 else -1.0
                SP.setup_restart(self, 'GOAL_KICK', scoring.opp, gx + gs * SIX_L, CY)
                self.log('NO_GOAL', scoring, last_p, 'indirect free kick')
                return
            if last_p is not None:
                last_p.stats['goals'] += 1
            self.log('GOAL', scoring, last_p, f'xG {b.shot_xg:.2f}' if b.kind == 'shot' else '')
        scoring.score += 1
        gs = 1.0 if gx == 0 else -1.0
        b.owner = None
        b.x, b.y, b.z = gx + gs * 0.8, clamp(b.y, GOAL_Y0 + 0.3, GOAL_Y1 - 0.3), 0.2
        b.vx = b.vy = b.vz = 0.0
        b.save_plan = None
        b.kind = None
        self.state = 'GOAL'
        self.goal_timer = 0.0
        self.pending_kickoff = scoring.opp
        self.time_lost += 45

    # ------------------------------------------------------------ referee
    def set_offside(self, kicker):
        team, b = kicker.team, self.ball
        ou = team.x_to_u(b.x)
        us = sorted((team.x_to_u(o.x) for o in team.opp.on_pitch), reverse=True)
        line = max(us[1] if len(us) > 1 else PITCH_L, ou, CX)
        b.offside_set = frozenset(q.pid for q in team.on_pitch if q is not kicker and team.x_to_u(q.x) > line + 0.1)

    def call_offside(self, p):
        team = p.team
        team.stats['offsides'] += 1
        self.log('OFFSIDE', team, p, '')
        self.time_lost += 8
        SP.setup_restart(self, 'FREE_KICK', team.opp, clamp(p.x, 1.0, PITCH_L - 1.0), clamp(p.y, 1.0, PITCH_W - 1.0), indirect=True)

    def call_foul(self, off, vic, x, y):
        rng = self.rng
        to, tv = off.team, vic.team
        off.stats['fouls'] += 1
        to.stats['fouls'] += 1
        vic.stats['fouled'] += 1
        u, v = tv.to_uv(vic.x, vic.y)
        dogso = False
        if self.ball.owner is vic and u > PITCH_L - 30.0 and abs(v - CY) < 16.0:
            ahead = [o for o in to.on_pitch if o.role != 'GK' and tv.x_to_u(o.x) > u + 0.5
                     and abs(tv.to_uv(o.x, o.y)[1] - v) < 12.0]
            dogso = not ahead
        r = rng.random()
        card = None
        if dogso:
            card = 'red' if r < 0.30 else 'yellow'
        elif r < 0.004:
            card = 'red'
        elif r < 0.004 + 0.04 + 0.14 * off.a.aggression / 100.0:
            card = 'yellow'
        if card == 'yellow':
            off.yellow += 1
            if off.yellow >= 2:
                card = 'red2'
        self.time_lost += 8
        if card == 'yellow':
            to.stats['yellow'] += 1
            self.log('YELLOW', to, off, '')
            self.time_lost += 12
            self.extra_delay += 25.0
        elif card in ('red', 'red2'):
            to.stats['red'] += 1
            self.log('RED', to, off, 'second yellow' if card == 'red2' else 'straight red')
            self._send_off(off)
            self.time_lost += 25
            self.extra_delay += 50.0
        if rng.random() < 0.07:                           # injury treatment after a foul
            self.extra_delay += rng.uniform(40.0, 90.0)
            self.time_lost += 50
        px, py = clamp(x, 0.5, PITCH_L - 0.5), clamp(y, 0.5, PITCH_W - 0.5)
        fu, fv = tv.to_uv(px, py)
        self.log('FOUL', to, off, '')
        if fu > PITCH_L - BOX_L and BOX_Y0 <= fv <= BOX_Y1:
            sx = tv.opp_goal_x + (-PEN_SPOT if tv.opp_goal_x == PITCH_L else PEN_SPOT)
            self.time_lost += 30
            SP.setup_restart(self, 'PENALTY', tv, sx, CY)
        else:
            SP.setup_restart(self, 'FREE_KICK', tv, px, py)

    def _send_off(self, p):
        t = p.team
        p.sent_off = True
        if p in t.on_pitch:
            t.on_pitch.remove(p)
        if self.ball.owner is p:
            self.ball.owner = None
        if t.gk() is None and t.on_pitch:
            cb = min((q for q in t.on_pitch), key=lambda q: t.x_to_u(q.x))
            cb.role = 'GK'
            for n in ('gk_reflexes', 'gk_handling', 'gk_diving', 'gk_positioning', 'gk_kicking', 'gk_command'):
                setattr(cb.a, n, 38.0)
            cb.dive_speed = 4.0 + 4.0 * 0.38

    # ------------------------------------------------------------ substitutions & clock
    def substitute(self, team, out, inn):
        if team.subs_used >= 5 or out not in team.on_pitch or inn not in team.bench:
            return False
        team.on_pitch.remove(out)
        team.bench.remove(inn)
        team.on_pitch.append(inn)
        inn.slot_nx, inn.slot_ny = out.slot_nx, out.slot_ny
        inn.x, inn.y, inn.vx, inn.vy = out.x, out.y, 0.0, 0.0
        inn.facing = out.facing
        inn.stamina = 1.0
        team.subs_used += 1
        self.time_lost += 30
        self.extra_delay += 30.0
        self.log('SUB', team, inn, f'for {out.name}')
        return True

    def on_deadball(self):
        for team in self.teams:
            frac = self.clock / (2 * self.half_len)
            w = self._sub_windows[team.side]
            if team.subs_used >= 5 or w >= 3 or frac < 0.6 + 0.12 * w:
                continue
            n = 0
            for out in sorted((p for p in team.on_pitch if p.role != 'GK'), key=lambda p: p.stamina):
                if n >= 2 or out.stamina > 0.62:
                    break
                g = GROUP[out.role]
                pool = [b for b in team.bench if b.role != 'GK' and GROUP[b.role] == g] or [b for b in team.bench if b.role != 'GK']
                if not pool:
                    break
                if self.substitute(team, out, max(pool, key=lambda b: b.a.overall())):
                    n += 1
            if n:
                self._sub_windows[team.side] += 1

    def _time_rules(self):
        base = self.period * self.half_len
        if not self.stoppage_set and self.clock >= base:
            self.stoppage = clamp(round(self.time_lost * 0.75 / 60.0), 1, 7) * 60.0
            self.stoppage_set = True
            self.log('STOPPAGE', None, None, f'{int(self.stoppage // 60)} min')
        if not self.stoppage_set:
            return
        end = base + self.stoppage
        if self.clock < end or self.state in ('GOAL', 'PENALTY'):
            return
        if self.state == 'PLAY' and self.clock < end + 40.0:
            b = self.ball
            pt = b.owner.team if b.owner else b.last_team
            if pt is not None and pt.to_uv(b.x, b.y)[0] > PITCH_L - 30.0:
                return
        if self.period == 1:
            self.state = 'HALFTIME'
            self.ht_timer = 90
            self.log('HALFTIME', None, None, f'{self.home.score}-{self.away.score}')
        else:
            self.state = 'FULLTIME'
            self.finished = True
            self.log('FULLTIME', None, None, f'{self.home.score}-{self.away.score}')

    def _start_second_half(self):
        self.period = 2
        self.stoppage_set = False
        self.time_lost = 0.0
        self.clock = self.half_len
        for t in self.teams:
            t.dir *= -1
            for p in t.on_pitch:
                p.stamina = min(1.0, p.stamina + 0.12)
        SP.setup_restart(self, 'KICKOFF', self.away, CX, CY, instant=True)

    # ------------------------------------------------------------ reporting
    def summary(self):
        h, a = self.home, self.away
        tot = max(1e-6, sum(self.poss_time))
        def acc(t):
            return 100.0 * t.stats['passes_ok'] / max(1.0, t.stats['passes'])
        rows = [
            ('Possession %', f'{100 * self.poss_time[0] / tot:.0f}', f'{100 * self.poss_time[1] / tot:.0f}'),
            ('Shots (on target)', f"{h.stats['shots']:.0f} ({h.stats['on_target']:.0f})", f"{a.stats['shots']:.0f} ({a.stats['on_target']:.0f})"),
            ('xG', f"{h.stats['xg']:.2f}", f"{a.stats['xg']:.2f}"),
            ('Passes (acc %)', f"{h.stats['passes']:.0f} ({acc(h):.0f})", f"{a.stats['passes']:.0f} ({acc(a):.0f})"),
            ('Crosses', f"{h.stats['crosses']:.0f}", f"{a.stats['crosses']:.0f}"),
            ('Tackles (won)', f"{h.stats['tackles']:.0f} ({h.stats['tackles_won']:.0f})", f"{a.stats['tackles']:.0f} ({a.stats['tackles_won']:.0f})"),
            ('Interceptions', f"{h.stats['interceptions']:.0f}", f"{a.stats['interceptions']:.0f}"),
            ('Fouls', f"{h.stats['fouls']:.0f}", f"{a.stats['fouls']:.0f}"),
            ('Yellow / Red', f"{h.stats['yellow']:.0f} / {h.stats['red']:.0f}", f"{a.stats['yellow']:.0f} / {a.stats['red']:.0f}"),
            ('Corners', f"{h.stats['corners']:.0f}", f"{a.stats['corners']:.0f}"),
            ('Offsides', f"{h.stats['offsides']:.0f}", f"{a.stats['offsides']:.0f}"),
            ('Saves', f"{h.stats['saves']:.0f}", f"{a.stats['saves']:.0f}"),
            ('Distance (km, avg)', f"{sum(p.stats['dist'] for p in h.players) / 11000:.1f}", f"{sum(p.stats['dist'] for p in a.players) / 11000:.1f}"),
        ]
        out = [f'{h.name} {h.score} - {a.score} {a.name}   (ball in play {self.play_time / 60:.0f} min)']
        for k, x, y in rows:
            out.append(f'  {k:<22}{x:>12}{y:>12}')
        return '\n'.join(out)
