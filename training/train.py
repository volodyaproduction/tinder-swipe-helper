"""Обучение версий на текущих данных: CV-метрики + финальная модель.

Результаты каждой версии → models/<версия>/. Сводка попадает в
models/README.md и docs/metrics.svg.
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from compare import write_summary
from dataset import load_dataset, make_groups
from evaluation import N_REPEATS, cross_validate
from features import CAT_FEATURES, TEXT_FEATURES
from importance_noise import shadow_importance
from photo_encoder import ENCODER, REVISION, update_cache
from pipeline import N_SPLITS, fit_model, photo_matrix
from versions import VERSIONS, Version

MODELS_DIR = Path(__file__).resolve().parent.parent / 'models'
SEED = 0
TOP_VALUES = 5  # сколько частых значений набора показывать на графике
PHOTO_FEATURE = 'LogReg на среднем эмбеддинге всех фото (SigLIP 2)'


def version_inputs(version: Version, X: pd.DataFrame, meta: pd.DataFrame,
                   embeddings: dict) -> tuple:
    """Входы версии: признаки анкеты, фото-матрица (None — версия без
    них), метки и веса."""
    return (X if version.features else None,
            photo_matrix(meta, embeddings) if version.photo else None,
            meta['y'].to_numpy(), meta['w'].to_numpy())


def train_version(version: Version, X: pd.DataFrame, meta: pd.DataFrame,
                  embeddings: dict, groups: np.ndarray) -> tuple:
    """CV-метрики, пороги R90 и R80, финальная модель на всех данных и
    важность признаков с уровнем шума (None — версия без CatBoost)."""
    # 1. Входы версии
    X, E, y, w = version_inputs(version=version, X=X, meta=meta,
                                embeddings=embeddings)

    # 2. Метрики и пороги
    cv, thresholds = cross_validate(version=version, X=X, E=E, y=y, w=w,
                                    groups=groups)

    # 3. Финальная модель на всех данных
    models, _ = fit_model(version=version, X=X, E=E, y=y, w=w, groups=groups,
                          seed=SEED)

    # 4. Важность признаков и уровень шума — по модели с копиями
    importance = (shadow_importance(version=version, X=X, E=E, y=y, w=w,
                                    groups=groups, seed=SEED)
                  if version.features else (None, None))
    return models, cv, thresholds, importance


def feature_info(version: Version, X: pd.DataFrame, photo_dim: int) -> dict:
    """Какие признаки входят в версию. n_photo — сколько признаков дают
    фото: в стекинге одна фото-вероятность, без признаков анкеты — весь
    эмбеддинг."""
    columns = list(X.columns) if version.features else []
    numeric = [c for c in columns
               if c not in CAT_FEATURES + TEXT_FEATURES]
    categorical = [c for c in columns if c in CAT_FEATURES]
    text = [c for c in columns if c in TEXT_FEATURES]
    # Самые частые значения наборов — подписи на графике важности
    top_values = {
        c: [v.replace('_', ' ') for v in
            X[c].str.split().explode().value_counts().index[:TOP_VALUES]]
        for c in text}
    n_photo = 0
    if version.photo:
        n_photo = 1 if version.features else photo_dim
    return {'n_numeric': len(numeric), 'n_categorical': len(categorical),
            'n_text': len(text), 'n_photo': n_photo,
            'photo': PHOTO_FEATURE if version.photo else None,
            'numeric': numeric, 'categorical': categorical, 'text': text,
            'top_values': top_values}


def _means(scores: dict) -> dict:
    """Метрики без разброса — для истории."""
    return {metric: s['mean'] for metric, s in scores.items()}


def save_version(name: str, version: Version, models: tuple, info: dict,
                 importance: pd.DataFrame | None) -> None:
    """Модель, метрики, важность признаков, README и строка истории."""
    out = MODELS_DIR / name
    out.mkdir(parents=True, exist_ok=True)
    photo, catboost = models

    # 1. Модель: для предсказания нужны ещё training/ (признаки, PhotoModel)
    # и энкодер той же ревизии
    joblib.dump(value={
        'photo_model': photo, 'catboost': catboost,
        'features': info['features'], 'photo': version.photo,
        'encoder': ENCODER, 'encoder_revision': REVISION,
        'thresholds': info['thresholds'],
    }, filename=out / 'model.joblib')

    # 2. Метрики, важность признаков, описание
    (out / 'metrics.json').write_text(
        json.dumps(info, ensure_ascii=False, indent=2))
    # Нет важности (версия без CatBoost) — старый CSV не оставляем
    csv_path = out / 'feature_importance.csv'
    if importance is not None:
        importance.to_csv(csv_path, index=False)
    else:
        csv_path.unlink(missing_ok=True)
    (out / 'README.md').write_text(f'# {name}\n\n{version.description}\n')

    # 3. Снимок для истории переобучений
    snapshot = {k: info[k] for k in ('date', 'dataset', 'params')}
    snapshot['cv'] = {part: _means(scores)
                      for part, scores in info['cv'].items()}
    with (out / 'history.jsonl').open('a') as f:
        f.write(json.dumps(snapshot, ensure_ascii=False) + '\n')


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('versions', nargs='*', default=list(VERSIONS),
                        help='какие версии обучить (по умолчанию все)')
    parser.add_argument('--until', type=int,
                        help='учить только на папках до этого номера '
                             'включительно, например 1240')
    args = parser.parse_args()

    # 1. Данные
    X, meta = load_dataset(until=args.until)
    if meta.empty:
        raise SystemExit('Нет свайпов для обучения')

    # 2. Эмбеддинги фото (досчитываются новые) нужны и v1: по ним
    # склеиваются группы CV. Лайки нужны хотя бы у N_SPLITS людей, иначе
    # в каком-то фолде трейн без лайков
    embeddings = update_cache(meta)
    groups = make_groups(meta, embeddings)
    liked = meta['y'].groupby(groups).max().sum()
    if liked < N_SPLITS:
        raise SystemExit(f'Мало данных: лайки нужны хотя бы у {N_SPLITS} '
                         f'разных людей, сейчас у {liked}')
    # swipes — число анкет (повторные показы схлопнуты в load_dataset);
    # ключ прежний, чтобы история переобучений читалась одинаково
    dataset = {
        'swipes': len(meta), 'likes': int(meta['y'].sum()),
        'groups': int(groups.max() + 1),
        'folders': f'{meta["folder"].iloc[0]}–{meta["folder"].iloc[-1]}',
        'weighted_like_rate_pct': round(float(np.average(meta['y'], weights=meta['w'])) * 100, 2),
    }
    print(f'Анкет: {dataset["swipes"]}, лайков: {dataset["likes"]}, '
          f'групп: {dataset["groups"]}, папки {dataset["folders"]}')

    # 3. Каждая версия на одних и тех же данных и разбиениях
    photo_dim = (next(iter(embeddings.values())).shape[1] if embeddings
                 else 0)
    for name in args.versions:
        version = VERSIONS[name]
        print(f'Обучаю {name}: {version.description}')
        models, cv, thresholds, (importance, noise) = train_version(
            version, X, meta, embeddings, groups)
        save_version(name, version, models, info={
            'version': name, 'description': version.description,
            'date': datetime.now().isoformat(timespec='seconds'),
            'dataset': dataset,
            'features': feature_info(version, X, photo_dim),
            'cv': cv, 'thresholds': thresholds, 'noise_level': noise,
            'params': {
                'cv': f'{N_SPLITS} фолдов × {N_REPEATS} повторов',
                'catboost': version.catboost, 'logreg': version.logreg,
                'encoder': f'{ENCODER}@{REVISION}',
            },
        }, importance=importance)

    # 4. Сводная таблица
    print(write_summary())


if __name__ == '__main__':
    main()
