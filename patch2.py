"""저장소 루트에서 한 번만 실행: python patch2.py  (찾지 못한 항목은 건너뛰고 알려줌)"""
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

sub('패스 인터셉트 범위 축소', 'match.py',
    "                if d <= r:\n",
    "                if b.kind in PASS_KINDS and p.team is not b.kick_team and p is not b.pass_target:\n"
    "                    r *= 0.75\n"
    "                if d <= r:\n")
sub('퍼스트 터치 실수 감소', 'match.py', "0.007 * rel * (1.6 - skill)", "0.005 * rel * (1.6 - skill)")
sub('무리한 땅볼 패스 억제', 'ai.py', "'ground': 0.45 + 0.25 * mind", "'ground': 0.60 + 0.20 * mind")
sub('무리한 스루패스 억제', 'ai.py', "'through': 0.20 + 0.20 * mind", "'through': 0.40 + 0.20 * mind")
sub('태클 파울 증가', 'actions.py',
    "    if rng.random() < pf:\n",
    "    pf = min(0.6, pf * 1.8)\n    if rng.random() < pf:\n")
