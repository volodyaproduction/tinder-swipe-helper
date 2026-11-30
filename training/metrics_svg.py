"""Таблица test и train для главного README из сохранённых метрик."""

from html import escape
from pathlib import Path

from versions import VERSIONS, WORKING

COLUMNS = (
    ('ROC-AUC', 333), ('PR-AUC', 490), ('Precision@R90', 647), ('PPR@R90', 804),
)
STYLE = """  <style>
    svg {
      --ink: #24292F;
      --muted: #57606A;
      --line: #D0D7DE;
      --header: #F6F8FA;
      --main-row: #F2F7FC;
      --test: #1B6549;
      --train: #825216;
      --test-fill: #BFEBD6;
      --train-fill: #FBEFB8;
      --test-border: #3B865F;
      --train-border: #AD772E;
    }
    @media (prefers-color-scheme: dark) {
      svg {
        --ink: #E6EDF3;
        --muted: #B4C0CD;
        --line: #3D444D;
        --header: #161B22;
        --main-row: #161F2A;
        --test: #8DE0B7;
        --train: #F1C681;
        --test-fill: #124331;
        --train-fill: #533910;
        --test-border: #59C798;
        --train-border: #D8A64C;
      }
    }
    text { fill: var(--ink); font-size: 15px; }
    .heading, .strong { font-weight: 700; }
    .caption { fill: var(--muted); font-size: 13px; font-weight: 400; }
    .metric { font-variant-numeric: tabular-nums; }
    .test { fill: var(--test); font-weight: 700; }
    .train { fill: var(--train); font-size: 14px; }
    .legend { font-size: 13px; }
    .aside { opacity: 0.5; }
    .header-bg { fill: var(--header); }
    .main-row { fill: var(--main-row); }
    .border { fill: none; stroke: var(--line); }
    .test-key { fill: var(--test-fill); stroke: var(--test-border); }
    .train-key { fill: var(--train-fill); stroke: var(--train-border); }
  </style>"""


def _count(value: int) -> str:
    return f'{value:,}'.replace(',', ' ')


def _value(result: dict) -> str:
    mean = f'{result["mean"]:.2f}'
    return f'{mean} ± {result["std"]:.2f}' if 'std' in result else mean


def write_metrics_svg(infos: list[dict], output: Path) -> None:
    """Выводит метрики и состав датасета с поправкой для базового ориентира."""
    # 1. Выборка рабочей модели задаёт базовый ориентир.
    by_version = {info['version']: info for info in infos}
    models = [(key, v.title, v.method, by_version[key])
              for key, v in VERSIONS.items() if key in by_version]
    if not models:
        return
    working = next((m for m in models if m[0] == WORKING), models[-1])
    dataset = working[3]['dataset']
    snapshots = {(info['dataset']['folders'], info['dataset']['swipes'],
                  info['dataset']['likes']) for _, _, _, info in models}
    mixed = len(snapshots) > 1
    swipes, likes = dataset['swipes'], dataset['likes']
    like_pct = f'{100 * likes / swipes:.2f} %'.replace('.', ',')
    sample = f'Свайпов {_count(swipes)} · лайков {_count(likes)} ({like_pct})'
    if mixed:
        sample = 'Версии обучены на разных выборках. Размеры указаны в строках.'
    prior = dataset.get('weighted_like_rate_pct')
    baseline = f'{prior:.2f}' if prior is not None else '—'

    # 2. У каждой метрики test и train находятся в одной ячейке.
    bottom = 132 + 64 * len(models)
    height = bottom + 54
    lines = [
        '  <defs>',
        f'    <clipPath id="table"><rect x="18" y="44" width="864" height="{bottom - 44}" rx="10"/></clipPath>',
        '  </defs>',
        f'  <text x="20" y="26" class="caption">{escape(sample)}</text>',
        '  <g clip-path="url(#table)">',
        '    <rect class="header-bg" x="18" y="44" width="864" height="40"/>',
        '    <text x="38" y="69" class="heading">Модель</text>',
    ]
    lines.extend(f'    <text x="{x}" y="69" text-anchor="middle" class="heading">{name}</text>'
                 for name, x in COLUMNS)
    baseline_label = 'Без модели'
    lines.append(f'    <text x="38" y="{105 if mixed else 113}">{baseline_label}</text>')
    if mixed:
        baseline_caption = f'Выборка «{working[1]}»'
        lines.append(f'    <text x="38" y="122" class="caption">{escape(baseline_caption)}</text>')
        baseline_label += f' · {baseline_caption}'
    lines.extend(
        f'    <text x="{x}" y="113" text-anchor="middle" class="metric">{value}</text>'
        for (_, x), value in zip(COLUMNS, ('50.00', baseline, baseline, '90.00'), strict=True)
    )
    description = [
        sample,
        f'{baseline_label}. ROC-AUC 50.00, PR-AUC {baseline}, Precision@R90 {baseline}, PPR@R90 90.00.',
    ]
    for index, (key, name, method, info) in enumerate(models):
        y = 132 + index * 64
        if mixed:
            d = info['dataset']
            method = f'Свайпов {_count(d["swipes"])} · лайков {_count(d["likes"])}'
        # Ключ версии — к названию, под ним формула: что над чем обучено
        caption = method
        # Части рабочей модели бледные: они для сравнения, а не для выбора
        if key == WORKING:
            lines.append(f'    <rect class="main-row" x="18" y="{y}" width="864" height="64"/>')
            lines.append('    <g>')
        else:
            lines.append('    <g class="aside">')
        lines.append(f'    <text x="38" y="{y + 27}" class="strong">'
                     f'{escape(name)}<tspan class="caption"> · '
                     f'{escape(key)}</tspan></text>')
        lines.append(f'    <text x="38" y="{y + 48}" class="caption">{escape(caption)}</text>')
        description.append(f'{name}.')
        for metric, x in COLUMNS:
            test = _value(info['cv']['test'][metric])
            train = _value(info['cv']['train'][metric])
            lines.extend([
                f'    <text x="{x}" y="{y + 27}" text-anchor="middle" class="metric test">{test}</text>',
                f'    <text x="{x}" y="{y + 48}" text-anchor="middle" class="metric train">{train}</text>',
            ])
            description.append(f'{metric}. Test {test}, train {train}.')
        lines.append('    </g>')
    separators = [84, *(132 + index * 64 for index in range(len(models)))]
    rules = ' '.join(f'M18 {y}H882' for y in separators)
    lines.extend([
        f'    <path class="border" d="{rules}"/>',
        '  </g>',
        f'  <rect class="border" x="18" y="44" width="864" height="{bottom - 44}" rx="10"/>',
        f'  <rect class="test-key" x="20" y="{bottom + 25}" width="14" height="14" rx="3"/>',
        f'  <text x="43" y="{bottom + 36}" class="test legend">test</text>',
        f'  <rect class="train-key" x="94" y="{bottom + 25}" width="14" height="14" rx="3"/>',
        f'  <text x="117" y="{bottom + 36}" class="train legend">train</text>',
        f'  <text x="182" y="{bottom + 36}" class="caption">'
        f'Бледные строки — модель по частям, для сравнения</text>',
        '</svg>',
    ])
    header = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="{height}"',
        f'     viewBox="0 0 900 {height}" role="img" aria-labelledby="title desc"',
        '     font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif">',
        '  <title id="title">Метрики моделей</title>',
        f'  <desc id="desc">{" ".join(map(escape, description))}</desc>',
        STYLE,
    ]
    output.write_text('\n'.join(header + lines) + '\n', encoding='utf-8')
