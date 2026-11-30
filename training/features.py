"""Признаки анкеты: только то, что известно до свайпа."""

import numpy as np

# Дескрипторы анкеты с выбором варианта → категориальные признаки
DESCRIPTOR_CATS = {
    'Smoking': 'smoking',
    'Education': 'education',
    'Workout': 'workout',
    'Pets': 'pets',
    'Love Style': 'love_style',
    'Zodiac': 'zodiac',
    'Communication Style': 'communication',
    'Drinking': 'drinking',
    'Family Plans': 'family_plans',
    'Social Media': 'social_media',
}
CAT_FEATURES = ['intent', *DESCRIPTOR_CATS.values()]
# Наборы с несколькими значениями (языки, интересы, ориентации) → текстовые
# признаки: CatBoost сам разбивает строку на значения и учит каждое
TEXT_FEATURES = ['languages', 'interests', 'orientation']


def _tokens(items: list[dict]) -> str:
    """Набор значений → строка через пробел; пробелы внутри значения
    заменяются на _, чтобы «Mandarin Chinese» осталось одним словом."""
    names = (i.get('name') for i in items)
    return ' '.join(str(n).replace(' ', '_') for n in names if n)


def build_features(rec: dict, ts: str) -> dict:
    """Признаки одной анкеты из сырого ответа API Tinder."""
    # 1. Дескрипторы по имени (у роста нет name, только section_name)
    user = rec['user']
    descriptors = user.get('selected_descriptors') or []
    by_name = {d.get('name') or d.get('section_name'): d for d in descriptors}

    def choice(name: str) -> str:
        selections = by_name.get(name, {}).get('choice_selections') or [{}]
        return selections[0].get('name') or 'none'

    height = by_name.get('Height', {}).get('measurable_selection', {})

    # 2. Числовые и бинарные признаки. Tinder отдаёт настоящим только год
    # рождения, поэтому возраст — разница годов
    birth = user.get('birth_date')
    features = {
        'bio_len': len(user.get('bio') or ''),
        'n_photos': len(user.get('photos') or []),
        'n_descriptors': len(descriptors),
        'n_prompts': len((user.get('user_prompts') or {}).get('prompts')
                         or []),
        'has_job': int(bool(user.get('jobs'))),
        'has_school': int(bool(user.get('schools'))),
        'verified': int(any(b.get('type') == 'selfie_verified'
                            for b in user.get('badges') or [])),
        'height': height.get('value', np.nan),
        'distance_mi': rec.get('distance_mi', np.nan),
        'age': int(ts[:4]) - int(birth[:4]) if birth else np.nan,
    }

    # 3. Категориальные признаки
    intent = user.get('relationship_intent') or {}
    features['intent'] = intent.get('body_text') or 'none'
    features.update({col: choice(name)
                     for name, col in DESCRIPTOR_CATS.items()})

    # 4. Текстовые признаки
    interests = (rec.get('experiment_info') or {}).get('user_interests') or {}
    features.update({
        'languages': _tokens(by_name.get('Languages I Know', {}).get(
            'choice_selections') or []),
        'interests': _tokens(interests.get('selected_interests') or []),
        'orientation': _tokens(user.get('sexual_orientations') or []),
    })
    return features
