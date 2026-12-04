"""График кривой обучения для раздела «Метрики» главного README: широкий
для компьютера (900, как остальные картинки) и узкий для телефона."""

import math
from html import escape
from pathlib import Path

# Раскладка: ширина картинки, правый край и низ области графика. Справа
# запас под подпись последней точки «♥ 77 · 5,8 %»
DESKTOP, MOBILE = (900, 836, 320), (520, 464, 300)
# Левый край и верх области графика; PAD — отступ первой точки от оси,
# чтобы её значения не наезжали на подписи шкалы
LEFT, TOP, PAD = 56, 70, 36
# Метрика → CSS-класс линии и подпись в легенде
LINES = {
    'Precision@R90': ('precision',
                      'доля лайков среди показанных, выше — лучше'),
    'PPR@R90': ('ppr', 'доля ленты, которую смотришь, ниже — лучше'),
}
STYLE = """  <style>
    svg {
      --page: #FFFFFF;
      --ink: #24292F;
      --muted: #57606A;
      --grid: #D8DEE4;
      --precision: #287DA3;
      --ppr: #AC641D;
    }
    @media (prefers-color-scheme: dark) {
      svg {
        --page: #0D1117;
        --ink: #E6EDF3;
        --muted: #B4C0CD;
        --grid: #343D48;
        --precision: #68B6D3;
        --ppr: #E6A15F;
      }
    }
    .page-bg { fill: var(--page); }
    text { fill: var(--ink); font-size: 13px; }
    .caption { fill: var(--muted); font-size: 12px; }
    .value { font-size: 12px; font-weight: 700;
             font-variant-numeric: tabular-nums; }
    .grid { stroke: var(--grid); }
    .first { stroke: var(--muted); stroke-dasharray: 5 4; }
    .precision { stroke: var(--precision); fill: var(--precision); }
    .ppr { stroke: var(--ppr); fill: var(--ppr); }
    text.precision, text.ppr { stroke: none; }
    .line { fill: none; stroke-width: 2.5; }
    .band { stroke: none; opacity: 0.15; }
  </style>"""


def _pct(value: float) -> str:
    return f'{value:.1f}'.replace('.', ',')


def _svg(points: list[dict], version: str, layout: tuple) -> str:
    """Две линии по точкам с полосой ± разброс по повторам CV, отметка
    первой модели, под осью — анкеты и лайки каждой точки."""
    # 1. Шкалы: X — анкеты от первой точки до последней, Y — проценты с
    # круглым максимумом
    width, right, bottom = layout
    lo, hi = points[0]['profiles'], points[-1]['profiles']
    top = max(p[m]['mean'] + p[m]['std'] for p in points for m in LINES)
    scale = max(10, math.ceil(top / 10) * 10)

    def x(p: dict) -> float:
        return (LEFT + PAD
                + (p['profiles'] - lo) / (hi - lo) * (right - LEFT - PAD))

    def y(value: float) -> float:
        return bottom - value / scale * (bottom - TOP)

    # 2. Подпись, сетка и отметка первой модели
    lines = [(f'  <text x="20" y="26" class="caption">{escape(version)} · '
             f'test, % · полоса — разброс по повторам CV</text>')]
    for tick in range(0, scale + 1, 10):
        lines += [
            (f'  <path class="grid" d="M{LEFT} {y(tick):.1f}'
             f'H{right}"/>'),
            (f'  <text x="{LEFT - 8}" y="{y(tick) + 4:.1f}" '
             f'text-anchor="end" class="caption">{tick}</text>'),
        ]
    for p in points:
        if p['label'] and p['label'] != 'сейчас':
            lines += [
                (f'  <path class="first" d="M{x(p):.1f} {TOP - 18}'
                 f'V{bottom}"/>'),
                (f'  <text x="{x(p):.1f}" y="{TOP - 24}" '
                 f'text-anchor="middle" class="caption">'
                 f'{escape(p["label"])}</text>'),
            ]

    # 3. Линии: полоса ± разброс, линия, точки и значения. Подпись
    # значения у верхней в точке линии — над ней, у нижней — под ней
    for metric, (css, _) in LINES.items():
        upper = [f'{x(p):.1f},{y(p[metric]["mean"] + p[metric]["std"]):.1f}'
                 for p in points]
        lower = [f'{x(p):.1f},'
                 f'{y(max(0, p[metric]["mean"] - p[metric]["std"])):.1f}'
                 for p in reversed(points)]
        middle = [f'{x(p):.1f},{y(p[metric]["mean"]):.1f}' for p in points]
        lines += [
            (f'  <polygon class="{css} band" '
             f'points="{" ".join(upper + lower)}"/>'),
            (f'  <polyline class="{css} line" '
             f'points="{" ".join(middle)}"/>'),
        ]
        for p in points:
            cy = y(p[metric]['mean'])
            highest = max(LINES, key=lambda m, p=p: p[m]['mean'])
            dy = -10 if metric == highest else 20
            lines += [
                f'  <circle class="{css}" cx="{x(p):.1f}" cy="{cy:.1f}" r="4"/>',
                (f'  <text x="{x(p):.1f}" y="{cy + dy:.1f}" '
                 f'text-anchor="middle" class="{css} value">'
                 f'{_pct(p[metric]["mean"])}</text>'),
            ]

    # 4. Ось X: анкеты и лайки каждой точки
    for p in points:
        lines += [
            (f'  <text x="{x(p):.1f}" y="{bottom + 20}" '
             f'text-anchor="middle">{p["profiles"]:,}</text>'
             .replace(',', ' ')),
            (f'  <text x="{x(p):.1f}" y="{bottom + 36}" '
             f'text-anchor="middle" class="caption">♥ {p["likes"]} · '
             f'{_pct(p["likes"] / p["profiles"] * 100)} %</text>'),
        ]
    lines.append(f'  <text x="{(LEFT + right) / 2:.0f}" y="{bottom + 58}" '
                 f'text-anchor="middle" class="caption">анкет в обучении '
                 f'(♥ — лайков и их доля)</text>')

    # 5. Легенда: по строке на метрику
    legend_y = bottom + 86
    for i, (metric, (css, note)) in enumerate(LINES.items()):
        ly = legend_y + 20 * i
        lines += [
            (f'  <path class="{css} line" d="M20 {ly - 4}h22"/>'),
            (f'  <text x="50" y="{ly}"><tspan font-weight="700">{metric}'
             f'</tspan><tspan class="caption"> — {escape(note)}</tspan>'
             f'</text>'),
        ]
    height = legend_y + 20 * (len(LINES) - 1) + 16

    # 6. Сборка файла
    description = ' '.join(
        f'{p["profiles"]} анкет, {p["likes"]} лайков: '
        + ', '.join(f'{m} {_pct(p[m]["mean"])} %' for m in LINES) + '.'
        for p in points)
    header = [
        (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
         f'height="{height}"'),
        (f'     viewBox="0 0 {width} {height}" role="img" '
         f'aria-labelledby="title desc"'),
        ('     font-family="-apple-system, Segoe UI, Helvetica, Arial, '
         'sans-serif">'),
        '  <title id="title">Качество модели от числа анкет</title>',
        f'  <desc id="desc">{escape(description)}</desc>',
        STYLE,
        '  <rect class="page-bg" width="100%" height="100%" rx="12"/>',
    ]
    return '\n'.join(header + lines + ['</svg>']) + '\n'


def write_learning_curve_svg(points: list[dict], version: str,
                             output: Path, mobile_output: Path) -> None:
    """В output — широкий график для компьютера, в mobile_output — узкий
    для телефона."""
    for path, layout in ((output, DESKTOP), (mobile_output, MOBILE)):
        path.write_text(_svg(points=points, version=version, layout=layout),
                        encoding='utf-8')
