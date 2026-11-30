"""График важности признаков рабочей модели для главного README."""

import csv
import math
from html import escape
from pathlib import Path

from features import CAT_FEATURES, TEXT_FEATURES

TOP = 15  # отдельные столбцы; остальные признаки — одной строкой
HITS = 0.5  # выше пунктира — признак сильнее шума в большинстве прогонов
CAPTION_LINE = 3  # значений набора в первой строке подписи
YES_NO = 'да / нет'
# Признак → подпись и примеры ответов (у категориальных и да / нет). У
# наборов примеры — самые частые значения из metrics.json
LABELS = {
    'photo_proba': ('Оценка по фото', ''),
    'n_photos': ('Количество фото', ''),
    'bio_len': ('Длина описания', ''),
    'n_descriptors': ('Число характеристик анкеты', ''),
    'n_prompts': ('Число ответов на вопросы', ''),
    'has_job': ('Указана работа', YES_NO),
    'has_school': ('Указано место учёбы', YES_NO),
    'verified': ('Фото подтверждено селфи', YES_NO),
    'height': ('Рост', ''),
    'distance_mi': ('Расстояние', ''),
    'age': ('Возраст', ''),
    'intent': ('Цель знакомства',
               'долгие отношения / пока не знаю / друзья / …'),
    'smoking': ('Курение', 'не курю / курю / курю в компании / …'),
    'education': ('Образование', 'школа / бакалавр / магистр / …'),
    'workout': ('Частота тренировок', 'иногда / часто / каждый день / …'),
    'pets': ('Домашние животные', 'кошка / собака / нет, но люблю / …'),
    'love_style': ('Стиль выражения любви',
                   'комплименты / подарки / время вместе / …'),
    'zodiac': ('Знак зодиака', 'лев / рыбы / овен / …'),
    'communication': ('Стиль общения',
                      'лучше вживую / много пишу / звоню / …'),
    'drinking': ('Алкоголь', 'по праздникам / в компании / не пью / …'),
    'family_plans': ('Планы на детей', 'пока не знаю / хочу / не хочу / …'),
    'social_media': ('Соцсети', 'активно / листаю / инфлюенсер / …'),
    'languages': ('Языки', ''),
    'interests': ('Интересы', ''),
    'orientation': ('Ориентация', ''),
}
# Геометрия: подписи справа до LABEL_X, столбцы от PLOT_X
WIDTH, LABEL_X, PLOT_X, PLOT_WIDTH = 900, 290, 306, 500
TOP_Y, ROW, BAR, OTHER_GAP = 44, 40, 22, 12
STYLE = """  <style>
    svg {
      --ink: #24292F;
      --muted: #57606A;
      --grid: #D8DEE4;
      --numeric: #287DA3;
      --category: #AC641D;
      --other: #798392;
    }
    @media (prefers-color-scheme: dark) {
      svg {
        --ink: #E6EDF3;
        --muted: #B4C0CD;
        --grid: #343D48;
        --numeric: #68B6D3;
        --category: #E6A15F;
        --other: #9BA6B5;
      }
    }
    text { fill: var(--ink); font-size: 15px; }
    .strong { font-weight: 700; }
    .caption { fill: var(--muted); font-size: 12px; }
    .tick { fill: var(--muted); font-size: 13px; }
    .value { font-size: 14px; font-variant-numeric: tabular-nums; }
    .grid { stroke: var(--grid); }
    .noise { stroke: var(--muted); stroke-width: 1.5; stroke-dasharray: 6 4; }
    .numeric { fill: var(--numeric); }
    .category { fill: var(--category); }
    .other { fill: var(--other); }
  </style>"""


def _percent(value: float) -> str:
    return f'{value:.2f} %'.replace('.', ',')


def _kind(feature: str) -> str:
    return ('category' if feature in CAT_FEATURES + TEXT_FEATURES
            else 'numeric')


def _examples(name: str, top_values: dict[str, list[str]]) -> list[str]:
    """Строки примеров под подписью: у наборов — частые значения в две
    строки, у остальных — из LABELS."""
    values = top_values.get(name)
    if not values:
        examples = LABELS.get(name, (name, ''))[1]
        return [examples] if examples else []
    head, tail = values[:CAPTION_LINE], values[CAPTION_LINE:]
    if not tail:
        return [', '.join(head) + ', …']
    return [', '.join(head) + ',', ', '.join(tail) + ', …']


def write_importance_svg(source: Path, output: Path,
                         hits: dict[str, float] | None = None,
                         top_values: dict[str, list[str]] | None = None
                         ) -> None:
    """Топ-15 признаков CatBoost по важности, хвост — строкой «Остальные».

    hits — доля прогонов, где признак сильнее шума (importance_noise.py).
    Признаки сильнее шума идут первыми, под ними пунктир; внутри групп —
    по важности. top_values — частые значения наборов для подписей.

    Цвет — тип признака: численные (в том числе да / нет) синие,
    категориальные и наборы значений (языки, интересы) оранжевые."""
    # 1. Сначала признаки сильнее шума, внутри групп — по важности; топ
    # отдельными столбцами, хвост суммой
    def beats_noise(name: str) -> bool:
        return hits is not None and hits.get(name, 0) > HITS

    with source.open(encoding='utf-8') as f:
        rows = sorted(((r['Feature Id'], float(r['Importances']))
                       for r in csv.DictReader(f)),
                      key=lambda row: (beats_noise(row[0]), row[1]),
                      reverse=True)
    bars = [(LABELS.get(name, (name, ''))[0],
             _examples(name, top_values or {}), value, _kind(name),
             name == 'photo_proba') for name, value in rows[:TOP]]
    rest = rows[TOP:]
    if rest:
        bars.append(('Остальные', [f'признаков: {len(rest)}'],
                     sum(value for _, value in rest), 'other', False))

    # 2. Шкала с круглым максимумом, чтобы самый длинный столбец влез
    # вместе с подписью
    scale = max(10, math.ceil(max(bar[2] for bar in bars) / 10) * 10)
    bottom = TOP_Y + ROW * len(bars) + (OTHER_GAP if rest else 0)
    lines = []
    for tick in range(0, scale + 1, 10):
        x = PLOT_X + tick / scale * PLOT_WIDTH
        lines += [
            f'  <path class="grid" d="M{x:.1f} {TOP_Y}V{bottom}"/>',
            f'  <text x="{x:.1f}" y="{TOP_Y - 14}" text-anchor="middle" '
            f'class="tick">{tick} %</text>',
        ]

    # 3. Строки: подпись, примеры ответов, столбец и значение
    description = ['Численные признаки показаны синим, категориальные и '
                   'наборы значений — оранжевым.']
    for index, (label, examples, value, kind, strong) in enumerate(bars):
        gap = OTHER_GAP if kind == 'other' else 0
        y = TOP_Y + ROW * index + ROW / 2 + gap
        end = PLOT_X + value / scale * PLOT_WIDTH
        label_y = {0: y + 5, 1: y - 3}.get(len(examples), y - 9)
        css = ' class="strong"' if strong else ''
        lines += [
            f'  <text x="{LABEL_X}" y="{label_y:.0f}" text-anchor="end"'
            f'{css}>{escape(label)}</text>',
            f'  <rect class="{kind}" x="{PLOT_X}" y="{y - BAR / 2:.0f}" '
            f'width="{end - PLOT_X:.1f}" height="{BAR}" rx="2"/>',
            f'  <text x="{end + 8:.1f}" y="{y + 5:.0f}" class="value">'
            f'{_percent(value)}</text>',
        ]
        for i, example in enumerate(examples):
            caption_y = y + (13 if len(examples) == 1 else 5) + 13 * i
            lines.append(f'  <text x="{LABEL_X}" y="{caption_y:.0f}" '
                         f'text-anchor="end" class="caption">'
                         f'{escape(example)}</text>')
        description.append(f'{label}: {_percent(value)}.')

    # 4. Пунктир под признаками сильнее шума. Нет таких или все такие —
    # без пунктира; больше TOP — пунктир перед «Остальными»
    above = sum(beats_noise(name) for name, _ in rows)
    if hits is not None and 0 < above < len(rows):
        row = min(above, TOP)
        y = TOP_Y + ROW * row + (OTHER_GAP / 2 if row == TOP else 0)
        lines += [
            (f'  <path class="noise" d="M{PLOT_X - 270} {y:.0f}'
             f'H{PLOT_X + PLOT_WIDTH}"/>'),
            (f'  <text x="{PLOT_X + PLOT_WIDTH}" y="{y - 6:.0f}" '
             f'text-anchor="end" class="caption">граница шума</text>'),
        ]
        description.append(f'Сильнее шума признаков: {above}.')

    # 5. Легенда и сборка файла
    legend_y = bottom + 30
    lines += [
        f'  <rect class="numeric" x="{PLOT_X}" y="{legend_y - 11}" '
        f'width="14" height="14" rx="2"/>',
        f'  <text x="{PLOT_X + 22}" y="{legend_y}" class="tick">'
        f'Численные (в том числе да / нет)</text>',
        f'  <rect class="category" x="{PLOT_X + 270}" y="{legend_y - 11}" '
        f'width="14" height="14" rx="2"/>',
        f'  <text x="{PLOT_X + 292}" y="{legend_y}" class="tick">'
        f'Категориальные и наборы</text>',
        '</svg>',
    ]
    height = legend_y + 24
    header = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}" '
        f'height="{height}"',
        f'     viewBox="0 0 {WIDTH} {height}" role="img" '
        f'aria-labelledby="title desc"',
        '     font-family="-apple-system, Segoe UI, Helvetica, Arial, '
        'sans-serif">',
        '  <title id="title">Важность признаков CatBoost</title>',
        f'  <desc id="desc">{escape(" ".join(description))}</desc>',
        STYLE,
    ]
    output.write_text('\n'.join(header + lines) + '\n', encoding='utf-8')
