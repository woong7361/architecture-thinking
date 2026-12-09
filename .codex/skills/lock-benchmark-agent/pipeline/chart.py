"""스코어카드의 히스토그램을 누적 분포 그림으로 그린다.

표는 백분위를 몇 개만 보여 주므로 분포의 모양이 드러나지 않는다. p50 과 p95 가 같아도 그 사이가
어떻게 생겼는지, 그 위가 어디까지 뻗는지는 표에 없다. 누적 분포는 가로축이 지연이고 세로축이 그
지연 아래로 들어온 요청의 비율이어서, 백분위를 미리 고르지 않아도 전 구간을 읽을 수 있다.

히스토그램은 반복 실행을 모두 합친 것이므로 표의 백분위보다 표본이 많다. 표의 백분위는 실행마다
따로 구한 뒤 실행 사이 중앙값을 적은 값이고, 여기서 읽는 값은 합친 표본에서 구한 값이다. 두 값이
조금 다를 수 있고, 그래서 이 그림에서 되읽은 백분위에는 따로 표시를 붙인다.
"""

from __future__ import annotations

import math

# 전략 식별자를 사람이 읽는 이름으로 바꾼다. 그림에 범례를 넣으려면 짧은 이름이 필요하다.
LABELS = {
    "NONE": "전략 없음",
    "SYNCHRONIZED": "synchronized",
    "REENTRANT_LOCK": "ReentrantLock",
    "PESSIMISTIC": "비관적 락",
    "OPTIMISTIC": "낙관적 락",
    "REDIS": "Redis 락",
}

# 선 색. 기준선은 회색으로 빼 두고, 나머지는 서로 구별되는 색을 쓴다.
COLORS = {
    "NONE": "#9aa3b2",
    "SYNCHRONIZED": "#2563eb",
    "REENTRANT_LOCK": "#0891b2",
    "PESSIMISTIC": "#059669",
    "OPTIMISTIC": "#d97706",
    "REDIS": "#dc2626",
}

ORDER = ["NONE", "SYNCHRONIZED", "REENTRANT_LOCK", "PESSIMISTIC", "OPTIMISTIC", "REDIS"]


def cdf(histogram: dict) -> list[tuple[float, float]]:
    """(지연 경계, 그 아래로 들어온 비율) 목록. 경계 위로 남은 꼭대기 구간은 넣지 않는다.

    counts[i] 는 edges[i] 이상 edges[i+1] 미만의 개수이므로, 앞에서부터 더한 값이 edges[i+1]
    아래의 개수가 된다. 마지막 구간은 위쪽 경계가 없어 그릴 수 없으므로 뺀다.
    """
    edges = histogram["edges_ms"]
    counts = histogram["counts"]
    total = sum(counts)
    if total == 0:
        return []
    points = []
    acc = 0
    for i in range(len(edges) - 1):
        acc += counts[i]
        points.append((float(edges[i + 1]), acc / total))
    return points


def quantile(points: list[tuple[float, float]], p: float) -> float | None:
    """누적 분포에서 백분위를 되읽는다. p 는 0 과 1 사이다.

    구간 안의 값은 알 수 없으므로 두 경계 사이를 로그 축에서 비례로 나눈다. 지연 분포는 위로 갈수록
    드물어지므로 산술 비례보다 로그 비례가 실제에 가깝다. 되읽은 값이지 측정한 값이 아니다.
    """
    if not points or p <= 0:
        return None
    if p > points[-1][1]:
        return None  # 그릴 수 있는 경계 위에 있다. 되읽지 않는다
    prev_x, prev_c = 0.0, 0.0
    for x, c in points:
        if c >= p:
            if c == prev_c:
                return x
            ratio = (p - prev_c) / (c - prev_c)
            if prev_x <= 0:
                return x * ratio
            return prev_x * math.pow(x / prev_x, ratio)
        prev_x, prev_c = x, c
    return None


def _esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _log_x(value: float, lo: float, hi: float, left: float, right: float) -> float:
    span = math.log(hi) - math.log(lo)
    return left + (math.log(max(value, lo)) - math.log(lo)) / span * (right - left)


def svg(cells: list[dict], title: str, width: int = 940, height: int = 400) -> str:
    """한 조건의 전략들을 한 판에 겹쳐 그린다. 가로는 지연이고 로그 축이며, 세로는 누적 비율이다."""
    pad_l, pad_r, pad_t, pad_b = 56, 180, 44, 74
    left, right = pad_l, width - pad_r
    top, bottom = pad_t, height - pad_b

    series = []
    for cell in sorted(cells, key=lambda c: ORDER.index(c["cell"]["strategy"])
                       if c["cell"]["strategy"] in ORDER else 99):
        name = cell["cell"]["strategy"]
        points = cdf(cell["latency_ms"]["histogram"])
        if points:
            series.append((name, points))
    if not series:
        return ""

    lo, hi = 1.0, max(x for _, pts in series for x, _ in pts)
    ticks = [t for t in (1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000) if lo <= t <= hi]

    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
           f'width="{width}" height="{height}" font-family="Pretendard, \'Malgun Gothic\', sans-serif">',
           f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
           f'<text x="{left}" y="24" font-size="15" font-weight="700" fill="#1e293b">{_esc(title)}</text>']

    # 가로 눈금. 95% 와 99% 는 표에서 인용하는 자리라 점선으로 따로 긋는다.
    for value in (0, 20, 40, 60, 80, 100):
        y = bottom - value / 100 * (bottom - top)
        out.append(f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" stroke="#e8ecf2"/>')
        out.append(f'<text x="{left - 8}" y="{y + 4:.1f}" font-size="11" fill="#64748b" '
                   f'text-anchor="end">{value}%</text>')
    for value in (95, 99):
        y = bottom - value / 100 * (bottom - top)
        out.append(f'<line x1="{left}" y1="{y:.1f}" x2="{right}" y2="{y:.1f}" stroke="#cbd5e1" '
                   f'stroke-dasharray="3 3"/>')
        out.append(f'<text x="{right - 4}" y="{y - 4:.1f}" font-size="10" fill="#94a3b8" '
                   f'text-anchor="end">p{value}</text>')

    # 세로 눈금
    for tick in ticks:
        x = _log_x(tick, lo, hi, left, right)
        out.append(f'<line x1="{x:.1f}" y1="{top}" x2="{x:.1f}" y2="{bottom}" stroke="#f1f5f9"/>')
        out.append(f'<text x="{x:.1f}" y="{bottom + 17}" font-size="11" fill="#64748b" '
                   f'text-anchor="middle">{tick}</text>')
    out.append(f'<line x1="{left}" y1="{bottom}" x2="{right}" y2="{bottom}" stroke="#94a3b8"/>')
    out.append(f'<line x1="{left}" y1="{top}" x2="{left}" y2="{bottom}" stroke="#94a3b8"/>')
    out.append(f'<text x="{(left + right) / 2:.0f}" y="{bottom + 36}" font-size="11.5" fill="#475569" '
               f'text-anchor="middle">지연 (ms, 로그 축)</text>')
    out.append(f'<text x="14" y="{(top + bottom) / 2:.0f}" font-size="11.5" fill="#475569" '
               f'text-anchor="middle" transform="rotate(-90 14 {(top + bottom) / 2:.0f})">'
               f'이 지연 아래로 들어온 요청</text>')

    for name, points in series:
        color = COLORS.get(name, "#64748b")
        coords = []
        for x, c in points:
            if x < lo:
                continue
            coords.append(f"{_log_x(x, lo, hi, left, right):.1f},{bottom - c * (bottom - top):.1f}")
        if not coords:
            continue
        out.append(f'<polyline points="{" ".join(coords)}" fill="none" stroke="{color}" '
                   f'stroke-width="2.1" stroke-linejoin="round" stroke-linecap="round"/>')

    # 범례. 선 끝에 이름을 붙이면 겹치므로 오른쪽에 모아 둔다.
    for i, (name, _) in enumerate(series):
        y = top + 6 + i * 19
        color = COLORS.get(name, "#64748b")
        out.append(f'<line x1="{right + 34}" y1="{y}" x2="{right + 52}" y2="{y}" stroke="{color}" '
                   f'stroke-width="2.6" stroke-linecap="round"/>')
        out.append(f'<text x="{right + 58}" y="{y + 4}" font-size="11.5" fill="#334155">'
                   f'{_esc(LABELS.get(name, name))}</text>')

    out.append("</svg>")
    return "\n".join(out)


def condition_title(rate: int, group: int) -> str:
    return f"초당 {rate}건이 들어오고 한 자리에 {group}건씩 몰릴 때의 지연 분포"
