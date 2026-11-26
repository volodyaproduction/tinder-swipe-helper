"""Оценка версии: повторная кросс-валидация и метрики."""

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

from pipeline import N_SPLITS, fit_model, predict_model

N_REPEATS = 5
TARGET_RECALL = 0.9
REPORT_RECALLS = (0.9, 0.8)  # уровни recall для метрик Precision/PPR


def recall_threshold(y: np.ndarray, proba: np.ndarray,
                     recall: float = TARGET_RECALL) -> float:
    """Порог, при котором показывается доля recall всех лайков."""
    liked = np.sort(proba[y == 1])
    # Поправка 1e-9: (1 - 0.9) * 10 в float чуть меньше 1
    n_below = int(np.floor((1 - recall) * len(liked) + 1e-9))
    return float(liked[n_below])


def metrics(y: np.ndarray, proba: np.ndarray) -> dict[str, float]:
    """Метрики в процентах. R90 (R80) — порог, ловящий 90 % (80 %) лайков:
    Precision — доля лайков среди показанных, PPR — доля показанных."""
    # 1. Метрики ранжирования
    scores = {'ROC-AUC': roc_auc_score(y, proba) * 100,
              'PR-AUC': average_precision_score(y, proba) * 100}

    # 2. Precision и PPR на каждом уровне recall
    for recall in REPORT_RECALLS:
        shown = proba >= recall_threshold(y, proba, recall=recall)
        tag = f'R{round(recall * 100)}'
        scores[f'Precision@{tag}'] = y[shown].mean() * 100
        scores[f'PPR@{tag}'] = shown.mean() * 100
    return scores


def cv_predict(X: pd.DataFrame | None, E: np.ndarray | None, y: np.ndarray,
               groups: np.ndarray, seed: int) -> tuple[np.ndarray, list]:
    """Внешняя CV. Возвращает предсказания на всех анкетах (каждую оценивает
    модель, которая её не видела) и метрики каждой модели на её трейне."""
    oof, train_scores = np.zeros(len(y)), []
    cv = StratifiedGroupKFold(n_splits=N_SPLITS, shuffle=True,
                              random_state=seed)
    for tr, te in cv.split(X=np.zeros(len(y)), y=y, groups=groups):
        # 1. Входы версии на трейне и тесте фолда
        X_tr, X_te = (None, None) if X is None else (X.iloc[tr], X.iloc[te])
        E_tr, E_te = (None, None) if E is None else (E[tr], E[te])

        # 2. Обучение, предсказания на тесте и метрики на трейне
        models = fit_model(X=X_tr, E=E_tr, y=y[tr], groups=groups[tr],
                           seed=seed)
        oof[te] = predict_model(models, X=X_te, E=E_te)
        train_scores.append(
            metrics(y[tr], predict_model(models, X=X_tr, E=E_tr)))
    return oof, train_scores


def _summary(scores: list[dict]) -> dict:
    df = pd.DataFrame(scores)
    return {col: {'mean': round(df[col].mean(), 2),
                  'std': round(df[col].std(), 2)}
            for col in df.columns}


def cross_validate(X: pd.DataFrame | None, E: np.ndarray | None,
                   y: np.ndarray, groups: np.ndarray) -> tuple[dict, float]:
    """N_REPEATS повторов CV. Возвращает метрики и рабочий порог R90.

    Метрики: test — на невиденных анкетах (разброс по повторам), train —
    те же модели на своём трейне (разброс по всем фолдам). Порог — среднее
    порогов R90 повторов.
    """
    # 1. Повторы CV
    test, train, thresholds = [], [], []
    for seed in range(N_REPEATS):
        oof, fold_train = cv_predict(X=X, E=E, y=y, groups=groups,
                                     seed=seed)
        test.append(metrics(y, oof))
        train += fold_train
        thresholds.append(recall_threshold(y, oof))

    # 2. Сводка
    return ({'test': _summary(test), 'train': _summary(train)},
            float(np.mean(thresholds)))
