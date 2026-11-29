"""Эмбеддинги фото энкодером SigLIP 2: кэш на диск и замер скорости."""

import hashlib
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from PIL import Image
from tqdm import tqdm
from transformers import AutoModel, AutoProcessor

from dataset import load_dataset

ENCODER = 'google/siglip2-base-patch16-224'
REVISION = '75de2d55ec2d0b4efc50b3e9ad70dba96a7b2fa2'
CACHE_PATH = Path(__file__).resolve().parent / 'cache' / 'siglip2.npz'
DEVICE = 'mps' if torch.backends.mps.is_available() else 'cpu'
# Энкодер смотрит на 224×224, поэтому JPEG сразу декодируем уменьшенным
DRAFT_SIZE = (448, 448)
LATENCY_PROFILES = 50


def load_encoder() -> tuple:
    """Процессор и модель SigLIP 2 зафиксированной ревизии."""
    processor = AutoProcessor.from_pretrained(ENCODER, revision=REVISION)
    model = AutoModel.from_pretrained(ENCODER, revision=REVISION)
    return processor, model.to(DEVICE).eval()


def read_image(path: Path) -> Image.Image:
    """Быстрое чтение фото: JPEG декодируется сразу в уменьшенном размере.

    Процессор SigLIP потом сплющивает фото в 224×224 без сохранения
    пропорций — осознанно: паддинг и обрезка до квадрата хуже (README)."""
    image = Image.open(path)
    image.draft(mode='RGB', size=DRAFT_SIZE)
    return image.convert('RGB')


@torch.inference_mode()
def embed_images(encoder: tuple, images: list[Image.Image]) -> np.ndarray:
    """Эмбеддинги фото (n, 768), нормированные на единичную длину."""
    processor, model = encoder
    inputs = processor(images=images, return_tensors='pt').to(DEVICE)
    out = model.get_image_features(**inputs)
    if not isinstance(out, torch.Tensor):
        out = out.pooler_output
    out = torch.nn.functional.normalize(out, dim=-1)
    return out.float().cpu().numpy()


def embed_profile(encoder: tuple,
                  photos: list[Path | None]) -> np.ndarray | None:
    """Эмбеддинги фото анкеты по позициям; нескачанное или битое фото —
    строка NaN. Ни одного читаемого фото → None."""
    # 1. Читаем фото; битые пропускаем, как сервер
    present = {}
    for i, path in enumerate(photos):
        try:
            if path is not None:
                present[i] = read_image(path)
        except (OSError, ValueError):
            continue
    if not present:
        return None

    # 2. Эмбеддинги на свои позиции
    embs = embed_images(encoder, list(present.values()))
    out = np.full((len(photos), embs.shape[1]), np.nan, dtype=np.float32)
    out[list(present)] = embs
    return out


def profile_key(photos: list[Path | None]) -> str:
    """Ключ кэша: путь, размер и время изменения каждого фото по позициям
    плюс ревизия энкодера. Замена, перестановка или удаление фото дают
    новый ключ, и эмбеддинги пересчитываются; файлы при этом не читаются."""
    digest = hashlib.md5(f'{ENCODER}@{REVISION}'.encode())
    for path in photos:
        stat = path.stat() if path is not None else None
        digest.update(f'{path}:{stat.st_size}:{stat.st_mtime_ns};'.encode()
                      if stat else b'none;')
    return digest.hexdigest()


def update_cache(meta: pd.DataFrame) -> dict[str, np.ndarray]:
    """Досчитывает недостающие эмбеддинги. Возвращает папка → эмбеддинги."""
    # 1. Старый кэш и ключи текущих анкет
    cache = {}
    if CACHE_PATH.exists():
        with np.load(CACHE_PATH) as stored:
            cache = {k: stored[k] for k in stored.files}
    keys = [profile_key(photos) for photos in meta['photos']]

    # 2. Считаем только новые анкеты с фото (энкодер грузим лишь при нужде)
    todo = [(k, photos) for k, photos in zip(keys, meta['photos'])
            if k not in cache and any(p is not None for p in photos)]
    if todo:
        encoder = load_encoder()
        for key, photos in tqdm(todo, desc='Эмбеддинги фото'):
            embs = embed_profile(encoder, photos)
            if embs is not None:
                cache[key] = embs

    # 3. Атомарно сохраняем весь кэш (срез --until не выкидывает свежие
    # анкеты)
    if todo:
        CACHE_PATH.parent.mkdir(exist_ok=True)
        tmp = CACHE_PATH.with_suffix('.tmp')
        with tmp.open('wb') as f:
            np.savez(f, **cache)
        os.replace(tmp, CACHE_PATH)
    return {folder: cache[k] for folder, k in zip(meta['folder'], keys)
            if k in cache}


def measure_latency(photo_lists: list[list[Path]]) -> None:
    """p95 времени на анкету: чтение фото + эмбеддинг (без скачивания)."""
    # 1. Прогрев: первые вызовы на MPS заметно медленнее
    encoder = load_encoder()
    embed_images(encoder, [read_image(photo_lists[0][0])])

    # 2. Первое фото и все фото анкеты
    first, every = [], []
    for photos in tqdm(photo_lists, desc='Замер скорости'):
        start = time.perf_counter()
        embed_images(encoder, [read_image(photos[0])])
        first.append(time.perf_counter() - start)
        start = time.perf_counter()
        embed_images(encoder, [read_image(p) for p in photos])
        every.append(time.perf_counter() - start)
    first_ms, every_ms = (np.percentile(s, 95) * 1000 for s in (first, every))
    print(f'Скорость на анкету (p95, {DEVICE}): первое фото '
          f'{first_ms:.0f} мс, все фото {every_ms:.0f} мс')


if __name__ == '__main__':
    _, meta = load_dataset()
    complete = [p for p in meta['photos'] if p and None not in p]
    rng = np.random.default_rng(seed=0)
    picked = rng.choice(len(complete), size=LATENCY_PROFILES, replace=False)
    measure_latency([complete[i] for i in picked])
