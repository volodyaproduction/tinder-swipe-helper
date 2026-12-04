"""Таблица test и train для главного README из сохранённых метрик."""

from html import escape
from pathlib import Path

from versions import VERSIONS, WORKING

# Группы метрик над скобками: жирная часть подписи и обычная
QUALITY = ('Качество модели', ', %')
THRESHOLD = ('Качество модели', ' при пороге R90, %')
# Раскладка: ширина, полуширина колонки (концы скобки) и таблицы из групп
# (подпись, колонки с центрами). На компьютере одна таблица, на телефоне
# те же строки двумя таблицами по группе; колонки сдвинуты вправо,
# чтобы формула модели не наезжала на значения
DESKTOP = (900, 68, (((QUALITY, (('ROC-AUC', 333), ('PR-AUC', 490))),
                      (THRESHOLD, (('Precision@R90', 647),
                                   ('PPR@R90', 804)))),))
MOBILE = (488, 52, (((QUALITY, (('ROC-AUC', 308), ('PR-AUC', 416))),),
                    ((THRESHOLD, (('Precision@R90', 308),
                                  ('PPR@R90', 416))),)))
TABLE_GAP, GROUP_BAND, BRACE = 24, 44, 8
STYLE = """  <style>
    svg {
      --page: #FFFFFF;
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
        --page: #0D1117;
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
    .page-bg { fill: var(--page); }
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
    .brace { fill: none; stroke: var(--muted); stroke-width: 1.5; }
    .test-key { fill: var(--test-fill); stroke: var(--test-border); }
    .train-key { fill: var(--train-fill); stroke: var(--train-border); }
  </style>"""


def _count(value: int) -> str:
    return f'{value:,}'.replace(',', ' ')


def _value(result: dict) -> str:
    mean = f'{result["mean"]:.2f}'
    return f'{mean} ± {result["std"]:.2f}' if 'std' in result else mean


def _groups(groups: tuple, top: int, half: int) -> list[str]:
    """Подписи групп метрик и фигурные скобки над их колонками."""
    lines, b, r = [], top + GROUP_BAND - 6, BRACE
    for (strong, rest), columns in groups:
        left = columns[0][1] - half
        right = columns[-1][1] + half
        mid = (left + right) // 2
        lines += [
            (f'  <text x="{mid}" y="{top + 16}" text-anchor="middle" '
             f'class="heading">{strong}<tspan font-weight="400">{rest}'
             f'</tspan></text>'),
            (f'  <path class="brace" d="M{left} {b} q0 -{r} {r} -{r} '
             f'H{mid - r} q{r} 0 {r} -{r} q0 {r} {r} {r} H{right - r} '
             f'q{r} 0 {r} {r}"/>'),
        ]
    return lines


def _table(models: list, baseline: tuple, groups: tuple, top: int,
           width: int, half: int, index: int) -> tuple[list[str], int]:
    """Одна таблица: скобки групп, шапка, «Без модели» и строки моделей.
    Возвращает строки SVG и нижнюю границу таблицы."""
    # 1. Скобки групп, рамка и шапка
    label, caption, values = baseline
    columns = [column for _, group in groups for column in group]
    lines = _groups(groups=groups, top=top, half=half)
    top += GROUP_BAND
    bottom = top + 88 + 64 * len(models)
    inner = width - 36
    lines += [
        '  <defs>',
        f'    <clipPath id="table{index}"><rect x="18" y="{top}" width="{inner}" height="{bottom - top}" rx="10"/></clipPath>',
        '  </defs>',
        f'  <g clip-path="url(#table{index})">',
        f'    <rect class="header-bg" x="18" y="{top}" width="{inner}" height="40"/>',
        f'    <text x="38" y="{top + 25}" class="heading">Модель</text>',
    ]
    lines.extend(f'    <text x="{x}" y="{top + 25}" text-anchor="middle" class="heading">{name}</text>'
                 for name, x in columns)

    # 2. Базовый ориентир без модели
    lines.append(f'    <text x="38" y="{top + (61 if caption else 69)}">{label}</text>')
    if caption:
        lines.append(f'    <text x="38" y="{top + 78}" class="caption">{escape(caption)}</text>')
    lines.extend(
        f'    <text x="{x}" y="{top + 69}" text-anchor="middle" class="metric">{values[name]}</text>'
        for name, x in columns
    )

    # 3. Модели: test и train одной метрики в одной ячейке
    for row, (key, name, method, cells) in enumerate(models):
        y = top + 88 + row * 64
        # Части рабочей модели бледные: они для сравнения, а не для выбора
        if key == WORKING:
            lines.append(f'    <rect class="main-row" x="18" y="{y}" width="{inner}" height="64"/>')
            lines.append('    <g>')
        else:
            lines.append('    <g class="aside">')
        # Ключ версии — к названию, под ним формула: что над чем обучено
        lines.append(f'    <text x="38" y="{y + 27}" class="strong">'
                     f'{escape(name)}<tspan class="caption"> · '
                     f'{escape(key)}</tspan></text>')
        lines.append(f'    <text x="38" y="{y + 48}" class="caption">{escape(method)}</text>')
        for metric, x in columns:
            test, train = cells[metric]
            lines.extend([
                f'    <text x="{x}" y="{y + 27}" text-anchor="middle" class="metric test">{test}</text>',
                f'    <text x="{x}" y="{y + 48}" text-anchor="middle" class="metric train">{train}</text>',
            ])
        lines.append('    </g>')

    # 4. Разделители строк и внешняя рамка
    separators = [top + 40, *(top + 88 + row * 64 for row in range(len(models)))]
    rules = ' '.join(f'M18 {y}H{width - 18}' for y in separators)
    lines.extend([
        f'    <path class="border" d="{rules}"/>',
        '  </g>',
        f'  <rect class="border" x="18" y="{top}" width="{inner}" height="{bottom - top}" rx="10"/>',
    ])
    return lines, bottom


def _svg(layout: tuple, sample: str, models: list, baseline: tuple,
         description: list[str]) -> str:
    """Файл SVG: подпись выборки, таблицы раскладки layout и легенда."""
    # 1. Таблицы друг под другом
    width, half, tables = layout
    lines = [f'  <text x="20" y="26" class="caption">{escape(sample)}</text>']
    bottom = 44 - TABLE_GAP
    for index, groups in enumerate(tables):
        table, bottom = _table(models=models, baseline=baseline,
                               groups=groups, top=bottom + TABLE_GAP,
                               width=width, half=half, index=index)
        lines.extend(table)

    # 2. Легенда: на узкой картинке пояснение строкой ниже
    note_x, note_y = (182, bottom + 36) if width > 600 else (20, bottom + 60)
    height = note_y + 18
    lines.extend([
        f'  <rect class="test-key" x="20" y="{bottom + 25}" width="14" height="14" rx="3"/>',
        f'  <text x="43" y="{bottom + 36}" class="test legend">test</text>',
        f'  <rect class="train-key" x="94" y="{bottom + 25}" width="14" height="14" rx="3"/>',
        f'  <text x="117" y="{bottom + 36}" class="train legend">train</text>',
        (f'  <text x="{note_x}" y="{note_y}" class="caption">'
         f'Бледные строки — модели для сравнения</text>'),
        '</svg>',
    ])
    header = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}"',
        f'     viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc"',
        '     font-family="-apple-system, Segoe UI, Helvetica, Arial, sans-serif">',
        '  <title id="title">Метрики моделей</title>',
        f'  <desc id="desc">{" ".join(map(escape, description))}</desc>',
        STYLE,
        # Свой фон: iPhone рисует SVG светлым и на тёмном GitHub
        '  <rect class="page-bg" width="100%" height="100%" rx="12"/>',
    ]
    return '\n'.join(header + lines) + '\n'


def write_metrics_svg(infos: list[dict], output: Path,
                      mobile_output: Path) -> None:
    """Выводит метрики и состав датасета с поправкой для базового ориентира:
    в output для компьютера, в mobile_output узкую копию для телефона."""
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
    sample = (f'Анкет {_count(swipes)} · лайков {_count(likes)} '
              f'({like_pct}), суперлайки учтены как лайки')
    if mixed:
        sample = ('Выборки версий разные, размеры в строках. '
                  'Суперлайки учтены как лайки')
    prior = dataset.get('weighted_like_rate_pct')
    baseline = f'{prior:.2f}' if prior is not None else '—'
    metrics = [name for _, columns in DESKTOP[2][0] for name, _ in columns]
    # Без модели: случайный порядок (ROC-AUC 50), лента целиком (PR-AUC и
    # Precision — доля лайков), 90 % ленты ради 90 % лайков
    values = {'ROC-AUC': '50.00', 'PR-AUC': baseline,
              'Precision@R90': baseline, 'PPR@R90': '90.00'}
    caption = f'Выборка «{working[1]}»' if mixed else ''

    # 2. Строки моделей: test и train каждой метрики
    label = 'Без модели'
    description = [
        sample,
        f'{label}{f" · {caption}" if caption else ""}. '
        + ', '.join(f'{name} {values[name]}' for name in metrics) + '.',
    ]
    rows = []
    for key, name, method, info in models:
        if mixed:
            d = info['dataset']
            method = f'Анкет {_count(d["swipes"])} · лайков {_count(d["likes"])}'
        cells = {metric: (_value(info['cv']['test'][metric]),
                          _value(info['cv']['train'][metric]))
                 for metric in metrics}
        rows.append((key, name, method, cells))
        description.append(f'{name}.')
        description.extend(f'{metric}. Test {test}, train {train}.'
                           for metric, (test, train) in cells.items())

    # 3. Компьютер и телефон: одни строки, разная раскладка колонок
    for path, layout in ((output, DESKTOP), (mobile_output, MOBILE)):
        path.write_text(_svg(layout=layout, sample=sample, models=rows,
                             baseline=(label, caption, values),
                             description=description), encoding='utf-8')
