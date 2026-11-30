"""Реестр версий модели: всё, чем версии отличаются. Новая версия — одна
строка в VERSIONS, рабочая (её берут сервер и график важности в README) —
WORKING.

Параметры обученной версии не меняются: новые параметры — новая версия,
например logreg={**LOGREG, 'C': 0.003}. Так метрики каждой версии всегда
можно воспроизвести.
"""

from dataclasses import dataclass

# Фото: LogReg на среднем эмбеддинге SigLIP 2. C выбран сеткой 0,0001–1
# (29.11.2026, 1921 свайп): плато test 0,0003–0,01, взята середина. 768 чисел
# эмбеддинга на ~60 лайков трейна: при C=0,05 LogReg запоминал трейн
# (ROC-AUC 99,85), а test был на 2,4 п.п. ниже
LOGREG = {'C': 0.001, 'class_weight': 'balanced', 'max_iter': 5000}
# Признаки анкеты: CatBoost. Выбраны сеткой 3 пресета × 3 варианта весов
# (21.11.2026, 1427 свайпов): мельче деревья и сильнее l2 против
# запоминания, лайки весят ×√(пасы/лайки)
CATBOOST = {
    'iterations': 150, 'depth': 3, 'learning_rate': 0.05,
    'l2_leaf_reg': 10, 'auto_class_weights': 'SqrtBalanced',
    # Текстовые признаки (языки, интересы, ориентация): флаг на каждое
    # значение, встреченное ≥ 5 раз. Без биграмм: на редких наборах
    # (ориентация) их словарь в фолде пуст, и CatBoost падает
    'dictionaries': [{'dictionary_id': 'Word',
                      'occurrence_lower_bound': '5'}],
    'feature_calcers': ['BoW'],
}


@dataclass(frozen=True)
class Version:
    description: str
    title: str        # строка в таблице метрик README
    method: str = ''  # подпись под title
    logreg: dict | None = None    # фото-модель; None — версия без фото
    catboost: dict | None = None  # признаки анкеты; None — без них

    @property
    def photo(self) -> bool:
        return self.logreg is not None

    @property
    def features(self) -> bool:
        return self.catboost is not None


VERSIONS = {
    'profile-only': Version(
        description='CatBoost на признаках анкеты без фото '
                    '(из фото только их количество)',
        title='Только анкета', method='CatBoost(profile)', catboost=CATBOOST),
    'photo-only': Version(
        description='Только фото: LogReg на среднем эмбеддинге SigLIP 2 '
                    'всех фото анкеты, без признаков анкеты',
        title='Только фото', method='LogReg(фото)', logreg=LOGREG),
    'model-1': Version(
        description='profile-only + фото-вероятность от LogReg из photo-only, '
                    'стекинг в CatBoost',
        title='Фото + анкета', method='CatBoost(profile + LogReg(фото))',
        logreg=LOGREG, catboost=CATBOOST),
}
WORKING = 'model-1'
