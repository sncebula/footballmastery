"""저장소 루트에서 한 번만 실행: python patch3.py  (찾지 못한 항목은 건너뛰고 알려줌)"""
from pathlib import Path

def sub(name, f, old, new):
    path = Path('football2d') / f
    s = path.read_text(encoding='utf-8')
    if new in s:
        print('이미 적용됨:', name)
    elif s.count(old) != 1:
        print('건너뜀(코드가 다름):', name)
    else:
        path.write_text(s.replace(old, new), encoding='utf-8')
        print('적용:', name)

sub('수비 좌우 간격 좁히기', 'ai.py', "wf, bs = 0.62 + 0.30 * t.width, 0.30", "wf, bs = 0.50 + 0.30 * t.width, 0.34")
sub('수비 라인 간격 좁히기', 'ai.py', "front = back + 30.0 + 10.0 * t.mentality", "front = back + 24.0 + 10.0 * t.mentality")
sub('낮은 확률 슈팅 억제', 'ai.py', "if xg > 0.015:", "if xg > 0.05:")
sub('슈팅 우선순위 낮추기', 'ai.py', "t.shoot_bias + 0.008, 'shoot'", "t.shoot_bias - 0.004, 'shoot'")
sub('수비수 슈팅 차단 범위 확대', 'match.py',
    "                if d <= r:\n",
    "                if b.kind == 'shot' and p.team is not b.kick_team and p.role != 'GK':\n"
    "                    r += 0.35\n"
    "                if d <= r:\n")
