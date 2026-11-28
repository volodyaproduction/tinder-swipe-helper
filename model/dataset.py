"""Свайпы из data/ → признаки, метка и группы для кросс-валидации."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
from tqdm import tqdm

from features import build_features

DATA_DIR = Path(__file__).resolve().parent.parent / 'data'
LABELS = {'like': 1, 'superlike': 1, 'pass': 0}
# Косинусное сходство эмбеддингов, с которого фото считаем одним и тем же
# (перезалитая анкета, пережатое фото). На 0,98–0,99 плато, ниже резко
# растут ложные совпадения
DUPLICATE_SIMILARITY = 0.98


def load_dataset(until: int | None = None
                 ) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Признаки X и служебная таблица meta (папка, user_id, метка, вес,
    фото).

    Строки идут по порядку папок, то есть по времени свайпа. Берутся только
    дописанные свайпы с известным действием и анкетой (unknown — случайные).
    until — номер последней папки (включительно), чтобы учиться на
    фиксированном снимке данных.
    """
    # Номера папок сравниваем как числа: после 99999 будет 100000
    paths = sorted(DATA_DIR.glob('*/swipe.json'),
                   key=lambda p: int(p.parent.name))
    if until is not None:
        paths = [p for p in paths if int(p.parent.name) <= until]
    features, meta, skipped, by_model = [], [], 0, 0
    for path in tqdm(paths, desc='Свайпы'):
        # 1. Отсев неподходящих записей
        swipe = json.loads(path.read_text())
        if swipe.get('action') not in LABELS or not swipe.get('rec'):
            skipped += swipe.get('action') != 'unknown'
            continue

        # 2. Свайп модели — её решение, а не метка; ambiguous — неясно, кто
        # свайпнул; hidden — свайпнул вслепую, из-под шторки. Слабая анкета,
        # которую фильтр отдал тебе по жребию, весит за все пропущенные
        # моделью
        inference = swipe.get('inference') or {}
        if (inference.get('by') in ('model', 'ambiguous')
                or inference.get('hidden')):
            by_model += 1
            continue
        weight = 1.0
        if inference.get('by') == 'explore':
            weight = 1 / inference['explore_rate']

        # 3. Признаки и фото по позициям анкеты (None — не скачалось
        # или файл удалён)
        folder = path.parent
        photos = [folder / p if p and (folder / p).exists() else None
                  for p in swipe['photos']]
        features.append(build_features(
            rec=swipe['rec'], page=swipe.get('page'), ts=swipe['ts']))
        meta.append({
            'folder': folder.name,
            'user_id': swipe['user_id'],
            'y': LABELS[swipe['action']],
            'w': weight,
            'photos': photos,
        })
    if skipped:
        print(f'Пропущено записей без анкеты или с неизвестным действием: '
              f'{skipped}')
    if by_model:
        print(f'Пропущено свайпов модели, неясных и вслепую: {by_model}')
    return (pd.DataFrame(features),
            pd.DataFrame(meta,
                         columns=['folder', 'user_id', 'y', 'w', 'photos']))


def make_groups(meta: pd.DataFrame,
                embeddings: dict[str, np.ndarray]) -> np.ndarray:
    """Группа для CV: анкеты с общим user_id или почти одинаковым фото.

    Так один человек (повторный показ, перезалитая анкета) никогда не
    окажется одновременно в трейне и в тесте.
    """
    # 1. Система непересекающихся множеств над строками
    parent = list(range(len(meta)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        parent[find(i)] = find(j)

    # 2. Склеиваем повторные показы одного user_id
    first_row = {}
    for i, user_id in enumerate(meta['user_id']):
        union(i, first_row.setdefault(user_id, i))

    # 3. Склеиваем анкеты с почти одинаковыми фото
    rows, vectors = [], []
    for i, folder in enumerate(meta['folder']):
        embs = embeddings.get(folder, np.empty((0, 0)))
        for e in embs[~np.isnan(embs).any(axis=1)] if embs.size else []:
            rows.append(i)
            vectors.append(e)
    if vectors:
        sim = np.stack(vectors) @ np.stack(vectors).T
        for a, b in zip(*np.nonzero(np.triu(sim >= DUPLICATE_SIMILARITY,
                                            k=1))):
            union(rows[a], rows[b])

    # 4. Номер группы для каждой строки
    roots = [find(i) for i in range(len(meta))]
    index = {r: n for n, r in enumerate(dict.fromkeys(roots))}
    return np.array([index[r] for r in roots])
