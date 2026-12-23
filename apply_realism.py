"""저장소 루트(football2d/ 가 있는 곳)에서 실행: python apply_realism.py
모든 대상 코드가 정확히 한 번씩 발견될 때만 파일을 수정합니다."""
from pathlib import Path

E = []
def sub(f, old, new):
    E.append((f, old, new))

# 1) 관전 기본 배속 4x -> 1x
sub('run.py', "'--speed', type=float, default=4.0", "'--speed', type=float, default=1.0")

# 2) 이동: 최고속도에 가까울수록 가속이 줄어듦, run/jog 속도 하향
sub('entities.py', "self.accel = 3.4 + 3.6 *", "self.accel = 5.5 + 3.6 *")
sub('entities.py', "'run': 0.70, 'jog': 0.40", "'run': 0.62, 'jog': 0.36")
sub('match.py', "(1.5 if math.hypot(dvx, dvy)", "(1.0 if math.hypot(dvx, dvy)")
sub('match.py', """                    ax, ay = ax * amax / dv, ay * amax / dv
""", """                    ax, ay = ax * amax / dv, ay * amax / dv
                v_now = math.hypot(p.vx, p.vy)
                if v_now > 0.5:
                    ux, uy = p.vx / v_now, p.vy / v_now
                    along = ax * ux + ay * uy
                    if along > 0:                        # speeding up gets harder near top speed
                        cut = along * min(0.9, v_now / p.top_speed)
                        ax -= cut * ux
                        ay -= cut * uy
""")
sub('ai.py', "over = 0.3 * sp / p.accel", "over = 0.7 * sp / p.accel")

# 3) 패스 선택: 성공 가능성이 낮은 패스는 실수할 때만 시도
sub('ai.py', """    for ev, q, kind, tx, ty, P in eval_passes(p, m, ctx, ('ground', 'through', 'air', 'cross'), pr):
        opts.append((ev, 'pass', (q, kind, tx, ty)))
""", """    mind = (p.a.vision + p.a.composure) / 200.0 * (0.7 + 0.3 * p.stamina)
    blunder = rng.random() < 0.01 + 0.06 * (1.0 - mind) * (1.0 + pr)
    floor = {'ground': 0.45 + 0.25 * mind, 'through': 0.20 + 0.20 * mind,
             'air': 0.30 + 0.20 * mind, 'cross': 0.12}
    for ev, q, kind, tx, ty, P in eval_passes(p, m, ctx, ('ground', 'through', 'air', 'cross'), pr):
        if blunder or P >= floor[kind] - 0.15 * (t.risk - 0.5):
            opts.append((ev, 'pass', (q, kind, tx, ty)))
""")
sub('ai.py', "noise = 0.004 + 0.010 * pr * (1.0 - comp)",
    "noise = (0.0008 + 0.009 * (1.0 - mind) * (1.0 + pr)) * (4.0 if blunder else 1.0)")

# 4) 루스볼: 가까운 선수는 함께 경합, 지치고 활동량 낮은 선수만 덜 뜀
sub('ai.py', """    if ch and ch[0] is p and p.int_t < 6.0:
        go(p, p.int_x, p.int_y, 'sprint')
        return
    if len(ch) > 1 and ch[1] is p and p.int_t < 4.0:
        ob = min(q.int_t for q in team.opp.on_pitch)
        if ob < ch[0].int_t + 0.3:
            go(p, p.int_x, p.int_y, 'sprint')
            return
""", """    if ch and ch[0] is p:
        go(p, p.int_x, p.int_y, 'sprint')
        return
    if p in ch:
        effort = 0.5 * p.a.work_rate / 100.0 + 0.5 * p.stamina
        near = math.hypot(b.x - p.x, b.y - p.y) < 8.0 and p.int_t < 2.0
        if effort > 0.4 and (near or (p is ch[1] and p.int_t < 4.0)):
            go(p, p.int_x, p.int_y, 'sprint')
            return
""")

# 태클 시도 빈도 대폭 하향
sub('ai.py', "                prob *= 0.6                                    # defenders are careful inside their own box\n",
    "                prob *= 0.6                                    # defenders are careful inside their own box\n"
    "            prob *= 0.15                                       # pick the moment instead of lunging\n")

# 5) 퍼스트 터치: 압박의 영향이 능력치에 따라 달라짐
sub('match.py', "- 0.35 * A.pressure_on(self, p)", "- 0.35 * (1.4 - skill) * A.pressure_on(self, p)")

files, skipped = {}, []
for f, old, new in E:
    path = Path('football2d') / f
    s = files.get(path) or path.read_text(encoding='utf-8')
    if 'def free_ball' not in old and 'if ch and ch[0] is p' in old and s.count(old) != 1:
        skipped.append(path)
        continue
    if s.count(old) != 1:
        raise SystemExit(f'중단(수정 없음): {f} 에서 대상 코드가 {s.count(old)}번 발견됨: {old[:50]!r}')
    files[path] = s.replace(old, new)
for path, s in files.items():
    path.write_text(s, encoding='utf-8')
    print('수정:', path)
for path in skipped:
    s = path.read_text(encoding='utf-8')
    i = s.find('def free_ball_logic')
    j = s.find('\ndef ', i + 1)
    print('\n[루스볼 수정은 건너뜀] 아래 함수를 그대로 복사해서 보내주세요:\n')
    print(s[i:j] if i >= 0 else 'free_ball_logic 함수를 찾지 못함')
