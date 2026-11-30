"""Важность признаков и уровень шума для графика (идея метода Boruta).

Отдельная модель: те же данные и параметры, что у рабочей, плюс копия
каждого признака с перемешанными между анкетами значениями — те же
значения, но без связи с лайком. Важность самой сильной копии и есть
уровень шума. Столбцы и черта на графике — из этой одной модели, поэтому
они согласованы. Рабочая модель обучается без копий.
"""

import numpy as np
import pandas as pd

from features import CAT_FEATURES, TEXT_FEATURES
from pipeline import catboost_inputs, make_catboost
from versions import Version

SHADOW = 'shadow_'


def shadow_importance(version: Version, X: pd.DataFrame,
                      E: np.ndarray | None, y: np.ndarray, w: np.ndarray,
                      groups: np.ndarray,
                      seed: int) -> tuple[pd.DataFrame | None, float | None]:
    """Важность признаков (%, в сумме 100) и уровень шума в тех же
    процентах. (None, None) — вся важность ушла копиям (крошечные данные):
    нормировать нечего, графика не будет."""
    # 1. Признаки как у рабочей модели и их перемешанные копии
    X = catboost_inputs(version=version, X=X, E=E, y=y, w=w, groups=groups,
                        seed=seed)
    rng = np.random.default_rng(seed)
    copies = pd.DataFrame(
        {SHADOW + c: rng.permutation(X[c].to_numpy()) for c in X},
        index=X.index)
    both = X.join(copies)

    # 2. Модель на признаках вместе с копиями
    model = make_catboost(params=version.catboost, seed=seed).fit(
        X=both, y=y, sample_weight=w,
        cat_features=[c for c in both
                      if c.removeprefix(SHADOW) in CAT_FEATURES],
        text_features=[c for c in both
                       if c.removeprefix(SHADOW) in TEXT_FEATURES])
    importance = pd.Series(model.get_feature_importance(),
                           index=model.feature_names_)

    # 3. Важности признаков в сумме 100 %, шум в тех же единицах
    total = importance[X.columns].sum()
    if not total:
        return None, None
    scale = 100 / total
    table = (importance[X.columns] * scale).round(2).rename_axis(
        'Feature Id').reset_index(name='Importances')
    noise = round(float(importance[copies.columns].max() * scale), 2)
    return table, noise
