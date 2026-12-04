"""Сводка и история переобучений для models/README.md и главного README."""

import json
from pathlib import Path

from dark_svg import dark_path, write_dark
from importance_svg import write_importance_svg
from metrics_svg import write_metrics_svg
from versions import VERSIONS, WORKING

ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = ROOT / 'models'
# Картинки README: широкая и узкая для телефона (<picture> в README)
METRICS_SVG = ROOT / 'docs' / 'metrics.svg'
METRICS_MOBILE_SVG = ROOT / 'docs' / 'metrics-mobile.svg'
# Важность признаков рабочей модели → график в главном README
IMPORTANCE_CSV = MODELS_DIR / WORKING / 'feature_importance.csv'
IMPORTANCE_SVG = ROOT / 'docs' / 'feature-importance.svg'
IMPORTANCE_MOBILE_SVG = ROOT / 'docs' / 'feature-importance-mobile.svg'
METRICS = ['ROC-AUC', 'PR-AUC', 'Precision@R90', 'PPR@R90',
           'Precision@R80', 'PPR@R80']
HEADER = """# Модели

Метрики в процентах, кросс-валидация 5 фолдов × 5 повторов. В ячейке \
**test / train**: test — на анкетах, которых модель не видела; train — те \
же модели на своём трейне. Чем больше разрыв, тем сильнее модель запоминает \
данные (переобучение).

R90 (R80) — порог, при котором показываются 90 % (80 %) лайков: Precision — \
доля лайков среди показанных, PPR — доля показанных анкет. Рабочий порог \
кнопок модели — R90. Порог подбирается в каждом повторе CV, поэтому на \
новых свайпах фактический recall поплывёт на пару п.п.

Оговорка: параметры CatBoost выбраны на тех же данных, так что test слегка \
оптимистичен.
"""
HISTORY_NOTE = """Каждый запуск `training/train.py` добавляет строку: видно, \
как меняются метрики версии по мере накопления свайпов и смены параметров. \
Только test; прочерк — метрики тогда ещё не считались. До 04.12.2026 в \
колонке «Анкет» — все свайпы с повторными показами, с 04.12.2026 — анкеты: \
у повторно показанной берётся последнее решение."""


def _row(cells: list) -> str:
    return '| ' + ' | '.join(str(c) for c in cells) + ' |'


def _table(head: list[str], rows: list[list]) -> list[str]:
    return [_row(head), _row(['---'] * len(head)), *map(_row, rows)]


def _cells(cv: dict) -> list[str]:
    return [f'{cv["test"][m]["mean"]:.2f} / {cv["train"][m]["mean"]:.2f}'
            for m in METRICS]


def _history_cells(test: dict) -> list[str]:
    """Метрики записи истории; у старых записей части метрик нет."""
    return [f'{test[m]:.2f}' if m in test else '—' for m in METRICS]


def _datasets(infos: list[dict]) -> list[str]:
    """Строка на каждый датасет; версии перечисляются, если датасетов
    несколько (версию переобучили отдельно)."""
    groups: dict[tuple, list[str]] = {}
    for i in infos:
        d = i['dataset']
        key = (d['swipes'], d['likes'], d['folders'])
        groups.setdefault(key, []).append(i['version'])
    lines = []
    for (swipes, likes, folders), versions in groups.items():
        text = (f'Датасет: анкет {swipes}, лайков {likes} '
                f'(like rate {likes / swipes * 100:.2f} %), '
                f'папки {folders}')
        if len(groups) > 1:
            text = f'- {", ".join(versions)}: {text[0].lower()}{text[1:]}'
        lines.append(text)
    return lines


def _n_features(features: dict) -> str:
    """Число признаков с расшифровкой вклада фото."""
    n_tab = (features['n_numeric'] + features['n_categorical']
             + features.get('n_text', 0))
    n_photo = features['n_photo']
    if not n_photo:
        return str(n_tab)
    if not n_tab:
        return f'{n_photo} (эмбеддинг фото)'
    return f'{n_tab + n_photo} ({n_tab} + {n_photo} фото)'


def _params(info: dict, snapshot: dict) -> str:
    """Коротко параметры CatBoost из записи истории; без CatBoost — прочерк."""
    if not info['features']['numeric'] + info['features']['categorical']:
        return '—'
    p = snapshot.get('params', {}).get('catboost')
    if not p:
        return '300 дер., глуб. 4, Balanced'
    # Незаданное — дефолты CatBoost
    weights = p.get('auto_class_weights') or (
        'свои веса' if 'class_weights' in p else 'без весов')
    return (f'{p.get("iterations", 1000)} дер., глуб. {p.get("depth", 6)}, '
            f'{weights}')


def _history(version: str) -> list[dict]:
    """Записи истории версии; битые строки пропускаются."""
    path = MODELS_DIR / version / 'history.jsonl'
    snapshots = []
    for line in path.read_text().splitlines() if path.exists() else []:
        try:
            snapshots.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return snapshots


def write_summary() -> str:
    """Собирает сводку моделей и SVG для главного README."""
    # 1. Текущие метрики версий: test / train
    infos = [json.loads(path.read_text()) for name in VERSIONS
             if (path := MODELS_DIR / name / 'metrics.json').exists()]
    rows = [[i['version'], _n_features(i['features']), *_cells(i['cv'])]
            for i in infos]
    lines = [HEADER, '## Версии', '', *_datasets(infos), '']
    lines += _table(['Версия', 'Признаков', *METRICS], rows)
    lines += [''] + [f'- **{i["version"]}** — {i["description"]}'
                     for i in infos]

    # 2. История переобучений
    rows = [[i['version'], s['date'][:16].replace('T', ' '),
             s['dataset']['swipes'], s['dataset']['likes'], _params(i, s),
             *_history_cells(s["cv"]["test"])]
            for i in infos for s in _history(i['version'])]
    lines += ['', '## История переобучений', '', HISTORY_NOTE, '']
    lines += _table(['Версия', 'Дата', 'Анкет', 'Лайков', 'CatBoost',
                     *METRICS], rows)

    text = '\n'.join(lines) + '\n'
    (MODELS_DIR / 'README.md').write_text(text)
    write_metrics_svg(infos=infos, output=METRICS_SVG,
                      mobile_output=METRICS_MOBILE_SVG)
    # У рабочей версии без CatBoost важности нет: старый график не оставляем
    if IMPORTANCE_CSV.exists():
        working = next((i for i in infos if i['version'] == WORKING), {})
        write_importance_svg(
            source=IMPORTANCE_CSV, output=IMPORTANCE_SVG,
            mobile_output=IMPORTANCE_MOBILE_SVG,
            noise=working.get('noise_level'),
            top_values=working.get('features', {}).get('top_values', {}))
    else:
        for path in (IMPORTANCE_SVG, IMPORTANCE_MOBILE_SVG):
            path.unlink(missing_ok=True)
            dark_path(path=path).unlink(missing_ok=True)
    # Тёмные копии для iPhone: тему выбирает <picture> в README
    for path in (METRICS_SVG, METRICS_MOBILE_SVG, IMPORTANCE_SVG,
                 IMPORTANCE_MOBILE_SVG):
        if path.exists():
            write_dark(path=path)
    return text


if __name__ == '__main__':
    print(write_summary())
