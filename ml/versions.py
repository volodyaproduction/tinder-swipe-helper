"""Реестр версий модели: что входит в каждую. Новая версия — одна строка."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Version:
    description: str
    features: bool  # признаки анкеты (CatBoost)
    photo: bool     # фото: LogReg на среднем эмбеддинге SigLIP 2


VERSIONS = {
    'baseline-1': Version(
        description='CatBoost на признаках анкеты без фото '
                    '(из фото только их количество)',
        features=True, photo=False),
    'baseline-2': Version(
        description='Только фото: LogReg на среднем эмбеддинге SigLIP 2 '
                    'всех фото анкеты, без признаков анкеты',
        features=False, photo=True),
    'model-1': Version(
        description='baseline-1 + фото-вероятность от LogReg из baseline-2, '
                    'стекинг в CatBoost',
        features=True, photo=True),
}
