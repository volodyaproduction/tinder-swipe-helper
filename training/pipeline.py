"""Модели версий: фото-модель (LogReg), CatBoost и стекинг между ними."""

import numpy as np
import pandas as pd
from catboost import CatBoostClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from features import CAT_FEATURES, TEXT_FEATURES
from versions import Version

N_SPLITS = 5


class PhotoModel:
    """LogReg на эмбеддингах фото. Анкета без фото (или трейн без обоих
    классов) → доля лайков трейна. params — параметры LogReg версии."""

    def __init__(self, params: dict) -> None:
        self.params = params

    def fit(self, E: np.ndarray, y: np.ndarray,
            w: np.ndarray) -> 'PhotoModel':
        ok = ~np.isnan(E).any(axis=1)
        self.prior = np.average(y, weights=w)
        self.logreg = None
        if len(np.unique(y[ok])) == 2:
            self.logreg = make_pipeline(
                StandardScaler(), LogisticRegression(**self.params),
            ).fit(E[ok], y[ok], standardscaler__sample_weight=w[ok],
                  logisticregression__sample_weight=w[ok])
        return self

    def predict(self, E: np.ndarray) -> np.ndarray:
        ok = ~np.isnan(E).any(axis=1)
        proba = np.full(len(E), self.prior)
        if self.logreg is not None and ok.any():
            proba[ok] = self.logreg.predict_proba(E[ok])[:, 1]
        return proba


def make_catboost(params: dict, seed: int) -> CatBoostClassifier:
    """Параметры версии, без подбора на каждом обучении."""
    return CatBoostClassifier(
        **params, random_seed=seed, verbose=0,
        allow_writing_files=False, thread_count=-1)


def photo_matrix(meta: pd.DataFrame,
                 embeddings: dict[str, np.ndarray]) -> np.ndarray:
    """Средний эмбеддинг скачанных фото анкеты; нет фото → строка NaN."""
    # 1. Размерность берём из любой посчитанной анкеты
    if not embeddings:
        raise RuntimeError('Нет эмбеддингов фото: кэш пуст')
    dim = next(iter(embeddings.values())).shape[1]

    # 2. Среднее по позициям, где фото скачалось
    rows = []
    for folder in meta['folder']:
        embs = embeddings.get(folder, np.full((1, dim), np.nan))
        present = embs[~np.isnan(embs).any(axis=1)]
        rows.append(present.mean(axis=0) if len(present)
                    else np.full(dim, np.nan))
    return np.stack(rows)


def _inner_photo_proba(E: np.ndarray, y: np.ndarray, w: np.ndarray,
                       groups: np.ndarray, seed: int,
                       params: dict) -> np.ndarray:
    """Фото-вероятность для трейна: каждую анкету оценивает LogReg,
    который её не видел (внутренняя CV)."""
    proba = np.zeros(len(y))
    cv = StratifiedGroupKFold(n_splits=N_SPLITS, shuffle=True,
                              random_state=seed)
    for tr, te in cv.split(X=E, y=y, groups=groups):
        proba[te] = PhotoModel(params).fit(E[tr], y[tr], w[tr]).predict(
            E[te])
    return proba


def fit_model(version: Version, X: pd.DataFrame | None,
              E: np.ndarray | None, y: np.ndarray, w: np.ndarray,
              groups: np.ndarray, seed: int) -> tuple[tuple, np.ndarray]:
    """Обучение версии с её параметрами: X — признаки анкеты, E — эмбеддинги
    фото; что-то из них может быть None. w — веса анкет (случайно показанная
    слабая анкета весит за всех, которых модель пропустила). Возвращает
    ((фото-модель, CatBoost), вероятности на трейне), где отсутствующая
    часть — None. Вероятности на трейне — на тех же входах, на которых
    модель училась: в стекинге с фото-вероятностью из внутренней CV."""
    # 1. Фото-модель на всём переданном трейне (для предсказаний на новых)
    photo = (PhotoModel(version.logreg).fit(E, y, w) if E is not None
             else None)
    if X is None:
        return (photo, None), photo.predict(E)

    # 2. CatBoost учится на честной фото-вероятности из внутренней CV
    X = catboost_inputs(version=version, X=X, E=E, y=y, w=w, groups=groups,
                        seed=seed)
    catboost = make_catboost(version.catboost, seed).fit(
        X=X, y=y, sample_weight=w, cat_features=CAT_FEATURES,
        text_features=[c for c in TEXT_FEATURES if c in X])
    return (photo, catboost), catboost.predict_proba(X)[:, 1]


def catboost_inputs(version: Version, X: pd.DataFrame,
                     E: np.ndarray | None, y: np.ndarray, w: np.ndarray,
                     groups: np.ndarray, seed: int) -> pd.DataFrame:
    """Признаки анкеты + фото-вероятность из внутренней CV (в стекинге).

    Набор (языки, интересы, …), где ни одно значение не встречается
    occurrence_lower_bound раз, не подаётся: словарь CatBoost на нём пуст,
    и обучение падает. Так бывает на малых данных и в отдельных фолдах."""
    # 1. Наборы без частых значений
    min_count = int(version.catboost['dictionaries'][0]
                    ['occurrence_lower_bound'])
    rare = [c for c in TEXT_FEATURES
            if not (X[c].str.split().explode().value_counts()
                    >= min_count).any()]
    X = X.drop(columns=rare)

    # 2. Фото-вероятность
    if E is None:
        return X
    return X.assign(photo_proba=_inner_photo_proba(
        E, y, w, groups, seed, params=version.logreg))


def predict_model(models: tuple, X: pd.DataFrame | None,
                  E: np.ndarray | None) -> np.ndarray:
    """Вероятность лайка по обученным моделям версии."""
    photo, catboost = models
    if catboost is None:
        return photo.predict(E)
    if photo is not None:
        X = X.assign(photo_proba=photo.predict(E))
    return catboost.predict_proba(X[catboost.feature_names_])[:, 1]
