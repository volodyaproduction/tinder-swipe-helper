"""Оценка версии: повторная кросс-валидация и метрики."""

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

from pipeline import N_SPLITS, fit_model, predict_model
from versions import Version

N_REPEATS = 5
REPORT_RECALLS = (0.9, 0.8)  # уровни recall для метрик Precision/PPR


def recall_tag(recall: float) -> str:
    return f'R{round(recall * 100)}'


def recall_threshold(y: np.ndarray, proba: np.ndarray, w: np.ndarray,
                     recall: float) -> float:
    """Порог, при котором показывается доля recall всех лайков (с учётом
    весов: случайно показанная слабая анкета весит за всех пропущенных)."""
    # 1. Лайки по возрастанию вероятности и вес лайков ниже каждого из них
    liked = y == 1
    order = np.argsort(proba[liked], kind='stable')
    p, weights = proba[liked][order], w[liked][order]
    below = np.cumsum(weights) - weights

    # 2. Самый высокий порог, под которым теряется не больше 1 - recall
    # веса лайков. Поправка 1e-9: (1 - 0.9) * 10 в float чуть меньше 1
    budget = (1 - recall) * weights.sum() + 1e-9
    return float(p[np.nonzero(below <= budget)[0][-1]])


def metrics(y: np.ndarray, proba: np.ndarray,
            w: np.ndarray) -> dict[str, float]:
    """Метрики в процентах с весами анкет. R90 (R80) — порог, ловящий 90 %
    (80 %) лайков: Precision — доля лайков среди показанных, PPR — доля
    показанных."""
    # 1. Метрики ранжирования
    scores = {
        'ROC-AUC': roc_auc_score(
            y_true=y, y_score=proba, sample_weight=w) * 100,
        'PR-AUC': average_precision_score(
            y_true=y, y_score=proba, sample_weight=w) * 100,
    }

    # 2. Precision и PPR на каждом уровне recall
    for recall in REPORT_RECALLS:
        shown = proba >= recall_threshold(y, proba, w, recall=recall)
        tag = recall_tag(recall)
        scores[f'Precision@{tag}'] = np.average(y[shown],
                                                weights=w[shown]) * 100
        scores[f'PPR@{tag}'] = w[shown].sum() / w.sum() * 100
    return scores


def cv_predict(version: Version, X: pd.DataFrame | None,
               E: np.ndarray | None, y: np.ndarray, w: np.ndarray,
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
        models, train_proba = fit_model(version=version, X=X_tr, E=E_tr,
                                        y=y[tr], w=w[tr], groups=groups[tr],
                                        seed=seed)
        oof[te] = predict_model(models, X=X_te, E=E_te)
        train_scores.append(metrics(y[tr], train_proba, w[tr]))
    return oof, train_scores


def _summary(scores: list[dict]) -> dict:
    df = pd.DataFrame(scores)
    return {col: {'mean': round(df[col].mean(), 2),
                  'std': round(df[col].std(), 2)}
            for col in df.columns}


def cross_validate(version: Version, X: pd.DataFrame | None,
                   E: np.ndarray | None, y: np.ndarray, w: np.ndarray,
                   groups: np.ndarray) -> tuple[dict, dict]:
    """N_REPEATS повторов CV. Возвращает метрики и пороги R90, R80.

    Метрики: test — на невиденных анкетах (разброс по повторам), train —
    те же модели на своём трейне (разброс по всем фолдам). Порог — среднее
    порогов повторов.
    """
    # 1. Повторы CV
    test, train = [], []
    thresholds = {recall_tag(r): [] for r in REPORT_RECALLS}
    for seed in range(N_REPEATS):
        oof, fold_train = cv_predict(version=version, X=X, E=E, y=y, w=w,
                                     groups=groups, seed=seed)
        test.append(metrics(y, oof, w))
        train += fold_train
        for recall in REPORT_RECALLS:
            thresholds[recall_tag(recall)].append(
                recall_threshold(y, oof, w, recall=recall))

    # 2. Сводка
    return ({'test': _summary(test), 'train': _summary(train)},
            {tag: float(np.mean(t)) for tag, t in thresholds.items()})
