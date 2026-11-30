"""Граница шума для графика важности признаков (метод Boruta).

Отдельно от обучения рабочей модели: вспомогательные модели нужны только
для пунктира на графике (importance_svg.py) и не сохраняются.
"""

import numpy as np
import pandas as pd

from features import CAT_FEATURES, TEXT_FEATURES
from pipeline import catboost_inputs, make_catboost
from versions import Version

N_SEEDS = 5  # сколько раз перемешивать копии
SHADOW = 'shadow_'


def noise_hits(version: Version, X: pd.DataFrame, E: np.ndarray | None,
               y: np.ndarray, w: np.ndarray, groups: np.ndarray,
               seed: int) -> dict[str, float]:
    """Доля прогонов, где признак важнее самой сильной перемешанной копии.

    Каждый признак копируется с перемешанными по строкам значениями: те же
    значения, но без связи с лайком. Вспомогательный CatBoost учится на
    признаках вместе с копиями, и внутри этого же прогона признак
    сравнивается с лучшей копией. Признак, который побеждает реже чем в
    половине из N_SEEDS прогонов, не отличить от случайного."""
    # 1. Входы как у рабочей модели
    X = catboost_inputs(version=version, X=X, E=E, y=y, w=w, groups=groups,
                        seed=seed)
    shadow = [SHADOW + c for c in X.columns]
    cat = [c for c in [*X.columns, *shadow]
           if c.removeprefix(SHADOW) in CAT_FEATURES]
    text = [c for c in [*X.columns, *shadow]
            if c.removeprefix(SHADOW) in TEXT_FEATURES]

    # 2. Прогоны: признаки против лучшей копии того же прогона
    wins = pd.Series(0, index=X.columns)
    for s in range(N_SEEDS):
        rng = np.random.default_rng(seed + s)
        copies = pd.DataFrame(
            {SHADOW + c: rng.permutation(X[c].to_numpy()) for c in X},
            index=X.index)
        model = make_catboost(version.catboost, seed).fit(
            X=X.join(copies), y=y, sample_weight=w, cat_features=cat,
            text_features=text)
        importance = pd.Series(model.get_feature_importance(),
                               index=model.feature_names_)
        wins += importance[X.columns] > importance[shadow].max()
    return (wins / N_SEEDS).round(2).to_dict()
