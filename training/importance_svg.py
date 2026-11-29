"""График важности признаков рабочей модели для главного README."""

import csv
import math
from html import escape
from pathlib import Path

from features import CAT_FEATURES

TOP = 15  # отдельные столбцы; остальные признаки — одной строкой
YES_NO = 'да / нет'
# Признак → подпись и примеры ответов (у категориальных и да / нет)
LABELS = {
    'photo_proba': ('Оценка по фото', ''),
    'n_photos': ('Количество фото', ''),
    'bio_len': ('Длина описания', ''),
    'n_descriptors': ('Число характеристик анкеты', ''),
    'n_prompts': ('Число ответов на вопросы', ''),
    'has_job': ('Указана работа', YES_NO),
    'has_school': ('Указано место учёбы', YES_NO),
    'explore': ('Анкета из вкладки Explore', YES_NO),
    'verified': ('Фото подтверждено селфи', YES_NO),
    'height': ('Рост', ''),
    'distance_mi': ('Расстояние', ''),
    'age': ('Возраст', ''),
    'lang_ru': ('Знает русский', YES_NO),
    'lang_en': ('Знает английский', YES_NO),
    'lang_hy': ('Знает армянский', YES_NO),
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
    .numeric { fill: var(--numeric); }
    .category { fill: var(--category); }
    .other { fill: var(--other); }
  </style>"""


def _percent(value: float) -> str:
    return f'{value:.2f} %'.replace('.', ',')


def _kind(feature: str) -> str:
    return 'category' if feature in CAT_FEATURES else 'numeric'


def write_importance_svg(source: Path, output: Path) -> None:
    """Топ-15 признаков CatBoost по важности, хвост — строкой «Остальные».

    Цвет — тип признака: численные (в том числе да / нет) синие,
    категориальные оранжевые."""
    # 1. Важности по убыванию: топ отдельными столбцами, хвост суммой
    with source.open(encoding='utf-8') as f:
        rows = sorted(((r['Feature Id'], float(r['Importances']))
                       for r in csv.DictReader(f)),
                      key=lambda row: row[1], reverse=True)
    bars = [(*LABELS.get(name, (name, '')), value, _kind(name),
             name == 'photo_proba') for name, value in rows[:TOP]]
    rest = rows[TOP:]
    if rest:
        bars.append(('Остальные', f'признаков: {len(rest)}',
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
    description = ['Численные признаки показаны синим, категориальные — '
                   'оранжевым.']
    for index, (label, examples, value, kind, strong) in enumerate(bars):
        gap = OTHER_GAP if kind == 'other' else 0
        y = TOP_Y + ROW * index + ROW / 2 + gap
        end = PLOT_X + value / scale * PLOT_WIDTH
        label_y = y - 3 if examples else y + 5
        css = ' class="strong"' if strong else ''
        lines += [
            f'  <text x="{LABEL_X}" y="{label_y:.0f}" text-anchor="end"'
            f'{css}>{escape(label)}</text>',
            f'  <rect class="{kind}" x="{PLOT_X}" y="{y - BAR / 2:.0f}" '
            f'width="{end - PLOT_X:.1f}" height="{BAR}" rx="2"/>',
            f'  <text x="{end + 8:.1f}" y="{y + 5:.0f}" class="value">'
            f'{_percent(value)}</text>',
        ]
        if examples:
            lines.append(f'  <text x="{LABEL_X}" y="{y + 13:.0f}" '
                         f'text-anchor="end" class="caption">'
                         f'{escape(examples)}</text>')
        description.append(f'{label}: {_percent(value)}.')

    # 4. Легенда и сборка файла
    legend_y = bottom + 30
    lines += [
        f'  <rect class="numeric" x="{PLOT_X}" y="{legend_y - 11}" '
        f'width="14" height="14" rx="2"/>',
        f'  <text x="{PLOT_X + 22}" y="{legend_y}" class="tick">'
        f'Численные (в том числе да / нет)</text>',
        f'  <rect class="category" x="{PLOT_X + 270}" y="{legend_y - 11}" '
        f'width="14" height="14" rx="2"/>',
        f'  <text x="{PLOT_X + 292}" y="{legend_y}" class="tick">'
        f'Категориальные</text>',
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
