"""Кривая обучения рабочей версии: Precision@R90 и PPR@R90 (test) от числа
анкет. Модель учится на первых N анкетах по времени свайпов, как если бы её
обучили в тот день. models/ не меняет, кроме learning_curve.json.

Запуск вручную, ~10 минут: python training/learning_curve.py
Только перерисовать график: python training/learning_curve.py --plot
"""

import argparse
import json
from pathlib import Path

import numpy as np
from dark_svg import write_dark
from dataset import last_decisions, load_dataset, make_groups
from evaluation import cross_validate
from learning_curve_svg import write_learning_curve_svg
from photo_encoder import update_cache
from pipeline import N_SPLITS
from tqdm import tqdm
from train import MODELS_DIR, version_inputs
from versions import VERSIONS, WORKING

ROOT = Path(__file__).resolve().parent.parent
POINTS_JSON = MODELS_DIR / 'learning_curve.json'
CURVE_SVG = ROOT / 'docs' / 'learning-curve.svg'
CURVE_MOBILE_SVG = ROOT / 'docs' / 'learning-curve-mobile.svg'
STEP = 500  # анкет между точками до первой модели
# Самая первая модель (21.11.2026) училась на папках до этой включительно
FIRST_MODEL = (1241, 'первая модель · 21.11')
METRICS = ('Precision@R90', 'PPR@R90')


def _sizes(meta) -> list[tuple[int, str]]:
    """Сколько первых показов взять для каждой точки и её подпись.

    Точки через STEP анкет, ближайшую к первой модели заменяет она сама,
    последняя — все данные."""
    # 1. Число разных анкет среди первых k показов
    distinct = (~meta['user_id'].duplicated()).cumsum().to_numpy()
    folders = meta['folder'].astype(int).to_numpy()
    first_k = int((folders <= FIRST_MODEL[0]).sum())
    first_n = int(distinct[first_k - 1])

    # 2. Первый показ, на котором набралось n анкет
    points = [(int(np.searchsorted(distinct, n)) + 1, '')
              for n in range(STEP, first_n - STEP // 2, STEP)]
    return points + [(first_k, FIRST_MODEL[1]), (len(meta), 'сейчас')]


def compute() -> list[dict]:
    """CV рабочей версии на каждом снимке данных."""
    # 1. Все показы по времени и эмбеддинги их фото
    X_all, meta_all = load_dataset(last_only=False)
    embeddings = update_cache(meta_all)
    version = VERSIONS[WORKING]

    # 2. Снимок на момент точки: первые k показов, у анкеты — последнее
    # решение к тому дню
    points = []
    for k, label in tqdm(_sizes(meta_all), desc='Точки кривой'):
        X, meta = last_decisions(X=X_all.iloc[:k], meta=meta_all.iloc[:k])
        groups = make_groups(meta=meta, embeddings=embeddings)
        if meta['y'].groupby(groups).max().sum() < N_SPLITS:
            continue  # лайки меньше чем у N_SPLITS людей: CV не собрать
        X, E, y, w = version_inputs(version=version, X=X, meta=meta,
                                    embeddings=embeddings)
        cv, _ = cross_validate(version=version, X=X, E=E, y=y, w=w,
                               groups=groups)
        points.append({
            'profiles': len(meta), 'likes': int(y.sum()),
            'last_folder': meta['folder'].iloc[-1], 'label': label,
            **{m: cv['test'][m] for m in METRICS},
        })
    return points


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--plot', action='store_true',
                        help='только перерисовать график из '
                             'learning_curve.json')
    args = parser.parse_args()

    # 1. Точки: пересчёт или сохранённые
    if args.plot:
        points = json.loads(POINTS_JSON.read_text())
    else:
        points = compute()
        POINTS_JSON.write_text(json.dumps(points, ensure_ascii=False,
                                          indent=2))

    # 2. График для компьютера и телефона, тёмные копии для iPhone
    write_learning_curve_svg(points=points, version=WORKING,
                             output=CURVE_SVG, mobile_output=CURVE_MOBILE_SVG)
    for path in (CURVE_SVG, CURVE_MOBILE_SVG):
        write_dark(path=path)
    for p in points:
        print(f'{p["profiles"]:>5} анкет, {p["likes"]:>3} лайков: ' + ', '.join(
            f'{m} {p[m]["mean"]:.2f} ± {p[m]["std"]:.2f}' for m in METRICS))


if __name__ == '__main__':
    main()
