"""График важности признаков рабочей модели для главного README."""

import csv
import math
from html import escape
from pathlib import Path

from features import CAT_FEATURES, TEXT_FEATURES

TOP = 15  # отдельные столбцы; остальные признаки — одной строкой
MIN_SHOWN = 0.01  # важность (%) ниже — без столбца, в «Остальных»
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
# Геометрия компьютера: подписи справа до LABEL_X, столбцы от PLOT_X
WIDTH, LABEL_X, PLOT_X, PLOT_WIDTH = 900, 290, 306, 500
TOP_Y, ROW, BAR, OTHER_GAP = 44, 40, 22, 12
# Телефон: подпись и примеры над столбцом, строка растёт с примерами
MOBILE_WIDTH, MOBILE_PLOT_X, MOBILE_PLOT_WIDTH = 460, 20, 360
MOBILE_TOP, LINE, MOBILE_PAD = 8, 14, 16
STYLE = """  <style>
    svg {
      --page: #FFFFFF;
      --ink: #24292F;
      --muted: #57606A;
      --grid: #D8DEE4;
      --numeric: #287DA3;
      --category: #AC641D;
      --other: #798392;
    }
    @media (prefers-color-scheme: dark) {
      svg {
        --page: #0D1117;
        --ink: #E6EDF3;
        --muted: #B4C0CD;
        --grid: #343D48;
        --numeric: #68B6D3;
        --category: #E6A15F;
        --other: #9BA6B5;
      }
    }
    .page-bg { fill: var(--page); }
    text { fill: var(--ink); font-size: 15px; }
    .strong { font-weight: 700; }
    .caption { fill: var(--muted); font-size: 12px; }
    .tick { fill: var(--muted); font-size: 13px; }
    .value { font-size: 14px; font-variant-numeric: tabular-nums; }
    .grid { stroke: var(--grid); }
    .threshold { stroke: var(--muted); stroke-dasharray: 6 4; }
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


def _tops(bars: list, mobile: bool) -> tuple[list[float], float]:
    """Верх каждой строки и низ графика. «Остальные» отделены отступом."""
    tops, y = [], MOBILE_TOP if mobile else TOP_Y
    for _, examples, _, kind, _ in bars:
        y += OTHER_GAP if kind == 'other' else 0
        tops.append(y)
        y += (LINE * (len(examples) + 1) + 8 + BAR + MOBILE_PAD if mobile
              else ROW)
    return tops, y


def _svg(bars: list, scale: int, noise: float | None, boundary: int | None,
         description: list[str], mobile: bool) -> str:
    """Файл SVG одной раскладки: на компьютере подписи слева от столбцов,
    на телефоне — над ними."""
    # 1. Сетка с подписями процентов. На телефоне её нет: линии шли бы
    # сквозь подписи над столбцами, а проценты и так у каждого столбца
    width, plot_x, plot_width = ((MOBILE_WIDTH, MOBILE_PLOT_X,
                                  MOBILE_PLOT_WIDTH) if mobile
                                 else (WIDTH, PLOT_X, PLOT_WIDTH))
    tops, bottom = _tops(bars=bars, mobile=mobile)
    lines = []
    for tick in range(0, scale + 1, 10) if not mobile else ():
        x = plot_x + tick / scale * plot_width
        lines += [
            f'  <path class="grid" d="M{x:.1f} {TOP_Y}V{bottom}"/>',
            (f'  <text x="{x:.1f}" y="{TOP_Y - 14}" text-anchor="middle" '
             f'class="tick">{tick} %</text>'),
        ]

    # 2. Строки: подпись, примеры ответов, столбец и значение
    for top, (label, examples, value, kind, strong) in zip(tops, bars):
        if mobile:
            label_x, anchor, label_y = plot_x, 'start', top + LINE
            caption_ys = [label_y + LINE * (i + 1)
                          for i in range(len(examples))]
            y = label_y + LINE * len(examples) + 8 + BAR / 2
        else:
            label_x, anchor, y = LABEL_X, 'end', top + ROW / 2
            label_y = {0: y + 5, 1: y - 3}.get(len(examples), y - 9)
            caption_ys = [y + (13 if len(examples) == 1 else 5) + 13 * i
                          for i in range(len(examples))]
        end = plot_x + value / scale * plot_width
        css = ' class="strong"' if strong else ''
        lines += [
            (f'  <text x="{label_x}" y="{label_y:.0f}" '
             f'text-anchor="{anchor}"{css}>{escape(label)}</text>'),
            (f'  <rect class="{kind}" x="{plot_x}" y="{y - BAR / 2:.0f}" '
             f'width="{end - plot_x:.1f}" height="{BAR}" rx="2"/>'),
            (f'  <text x="{end + 8:.1f}" y="{y + 5:.0f}" class="value">'
             f'{_percent(value)}</text>'),
        ]
        lines.extend(f'  <text x="{label_x}" y="{caption_y:.0f}" '
                     f'text-anchor="{anchor}" class="caption">'
                     f'{escape(example)}</text>'
                     for caption_y, example in zip(caption_ys, examples))

    # 3. Пунктир шума: между строками boundary - 1 и boundary
    if boundary is not None:
        y = tops[boundary] - (OTHER_GAP / 2 if bars[boundary][3] == 'other'
                              else 0)
        left = plot_x if mobile else plot_x - 270
        lines += [
            (f'  <path class="threshold" d="M{left} {y:.0f}'
              f'H{plot_x + plot_width}"/>'),
            (f'  <text x="{plot_x + plot_width}" y="{y - 6:.0f}" '
              f'text-anchor="end" class="caption">'
              f'уровень шума {_percent(noise)}</text>'),
        ]

    # 4. Легенда: на телефоне вторая метка строкой ниже
    legend_y = bottom + 30
    second_x, second_y = ((plot_x, legend_y + 24) if mobile
                          else (plot_x + 270, legend_y))
    lines += [
        (f'  <rect class="numeric" x="{plot_x}" y="{legend_y - 11}" '
         f'width="14" height="14" rx="2"/>'),
        (f'  <text x="{plot_x + 22}" y="{legend_y}" class="tick">'
         f'Численные (в том числе да / нет)</text>'),
        (f'  <rect class="category" x="{second_x}" y="{second_y - 11}" '
         f'width="14" height="14" rx="2"/>'),
        (f'  <text x="{second_x + 22}" y="{second_y}" class="tick">'
         f'Категориальные и наборы</text>'),
        '</svg>',
    ]
    height = second_y + 24
    header = [
        (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" '
         f'height="{height:.0f}"'),
        (f'     viewBox="0 0 {width} {height:.0f}" role="img" '
         f'aria-labelledby="title desc"'),
        ('     font-family="-apple-system, Segoe UI, Helvetica, Arial, '
         'sans-serif">'),
        '  <title id="title">Важность признаков CatBoost</title>',
        f'  <desc id="desc">{escape(" ".join(description))}</desc>',
        STYLE,
        # Свой фон: iPhone рисует SVG светлым и на тёмном GitHub
        '  <rect class="page-bg" width="100%" height="100%" rx="12"/>',
    ]
    return '\n'.join(header + lines) + '\n'


def write_importance_svg(source: Path, output: Path, mobile_output: Path,
                         noise: float | None = None,
                         top_values: dict[str, list[str]] | None = None
                         ) -> None:
    """Топ-15 признаков CatBoost по важности, хвост — строкой «Остальные».
    В output — для компьютера, в mobile_output — узкая копия для телефона.

    noise — уровень шума (importance_noise.py): пунктир под последним
    признаком важнее него. top_values — частые значения наборов для
    подписей.

    Цвет — тип признака: численные (в том числе да / нет) синие,
    категориальные и наборы значений (языки, интересы) оранжевые."""
    # 1. Важности по убыванию: топ без почти нулевых — отдельными
    # столбцами, хвост суммой
    with source.open(encoding='utf-8') as f:
        rows = sorted(((r['Feature Id'], float(r['Importances']))
                       for r in csv.DictReader(f)),
                      key=lambda row: row[1], reverse=True)
    shown = min(TOP, sum(value >= MIN_SHOWN for _, value in rows))
    bars = [(LABELS.get(name, (name, ''))[0],
             _examples(name, top_values or {}), value, _kind(name),
             name == 'photo_proba') for name, value in rows[:shown]]
    rest = rows[shown:]
    if rest:
        bars.append(('Остальные', [f'признаков: {len(rest)}'],
                     sum(value for _, value in rest), 'other', False))

    # 2. Шкала с круглым максимумом, чтобы самый длинный столбец влез
    # вместе с подписью
    scale = max(10, math.ceil(max(bar[2] for bar in bars) / 10) * 10)
    description = [('Численные признаки показаны синим, категориальные и '
                   'наборы значений — оранжевым.')]
    description += [f'{label}: {_percent(value)}.'
                    for label, _, value, _, _ in bars]

    # 3. Пунктир под последним признаком важнее шума; все выше или все
    # ниже — без пунктира, граница в хвосте — перед «Остальными»
    above = (sum(value > noise for _, value in rows) if noise is not None
             else 0)
    boundary = min(above, shown) if 0 < above < len(rows) else None
    if boundary is not None:
        description.append(f'Уровень шума: {_percent(noise)}.')

    # 4. Компьютер и телефон: одни данные, разная раскладка
    for path, mobile in ((output, False), (mobile_output, True)):
        path.write_text(_svg(bars=bars, scale=scale, noise=noise,
                             boundary=boundary, description=description,
                             mobile=mobile), encoding='utf-8')
