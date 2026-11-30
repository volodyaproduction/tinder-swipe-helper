"""Инференс: вероятность лайка для анкеты из ленты, пока она ещё не на
экране. Признаки — из training/, модель — models/<версия>/
model.joblib."""

import asyncio
import io
import logging
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import httpx
import joblib
import numpy as np
import pandas as pd
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "training"))  # модули и классы в joblib

# Шум в консоли до импорта torch: предупреждение о distributed на macOS
logging.getLogger(
    "torch.distributed.elastic.multiprocessing.redirects"
).setLevel(logging.ERROR)

import transformers  # noqa: E402
from features import build_features  # noqa: E402
from photo_encoder import (  # noqa: E402
    REVISION,
    embed_images,
    load_encoder,
    read_image,
)
from pipeline import predict_model  # noqa: E402
from versions import WORKING  # noqa: E402

# 1. Настройки. Переменные окружения — из server/.env; заданные при
#    запуске важнее
load_dotenv(dotenv_path=Path(__file__).resolve().parent / ".env")
MODEL_VERSION = WORKING  # рабочая версия задаётся в training/versions.py
# Рабочий порог: R90 — показываются 90 % лайков, R80 — 80 %
RECALL = os.environ.get("TINDER_RECALL", "R90")
PHOTOS_TIMEOUT = 20  # общий предел на скачивание фото анкеты, с

# Без предупреждений о конфиге SigLIP 2 (текстовая часть нам не нужна)
# и прогресс-бара загрузки весов; ошибки transformers остаются
transformers.logging.set_verbosity_error()
transformers.logging.disable_progress_bar()


def _check_features(path: Path, catboost) -> None:
    """Модель от старого кода (model.joblib не в git) ждёт признаки,
    которых код больше не строит: падаем при запуске, а не на /score."""
    if catboost is None:
        return
    built = build_features(rec={"user": {}}, ts="2000-01-01")
    missing = set(catboost.feature_names_) - set(built) - {"photo_proba"}
    if missing:
        raise RuntimeError(
            f"{path}: модель ждёт признаки {', '.join(sorted(missing))}, "
            f"их больше нет в коде — переобучи: training/train.py"
        )


class Scorer:
    """Модель, энкодер фото и порог. Вызовы идут по одному: энкодер на
    MPS нельзя гонять из нескольких потоков сразу."""

    def __init__(self) -> None:
        # 1. Модель версии и её порог
        path = ROOT / "models" / MODEL_VERSION / "model.joblib"
        bundle = joblib.load(filename=path)
        if bundle["encoder_revision"] != REVISION:
            raise RuntimeError(f"{path}: модель обучена на другом энкодере")
        self.models = (bundle["photo_model"], bundle["catboost"])
        _check_features(path=path, catboost=bundle["catboost"])
        self.use_photo = bundle["photo"]
        if RECALL not in bundle["thresholds"]:
            raise RuntimeError(
                f"TINDER_RECALL={RECALL}: такого порога нет, есть "
                f"{', '.join(bundle['thresholds'])}"
            )
        self.threshold = bundle["thresholds"][RECALL]

        # 2. Энкодер фото грузим, только если версия смотрит на фото
        self.encoder = load_encoder() if self.use_photo else None
        self._lock = asyncio.Lock()

    async def score(
        self, client: httpx.AsyncClient, rec: dict
    ) -> float:
        """Вероятность лайка. Признаки — как при обучении, с текущим
        временем вместо времени свайпа."""
        # 1. Фото скачиваем параллельно со скорингом соседних анкет
        photos = []
        if self.use_photo:
            photos = await _fetch_photos(client=client, rec=rec)

        # 2. Эмбеддинги и модель — в отдельном потоке, по одной анкете
        ts = datetime.now(tz=timezone.utc).isoformat()
        async with self._lock:
            return await asyncio.to_thread(
                self._predict, rec=rec, ts=ts, photos=photos
            )

    def _predict(
        self, rec: dict, ts: str, photos: list[bytes]
    ) -> float:
        # 1. Признаки анкеты
        X = pd.DataFrame([build_features(rec=rec, ts=ts)])

        # 2. Средний эмбеддинг фото; битые пропускаем. Нет фото → строка
        # NaN, и фото-модель вернёт долю лайков трейна (как при обучении)
        E = None
        if self.use_photo:
            images = []
            for content in photos:
                try:
                    images.append(read_image(io.BytesIO(content)))
                except (OSError, ValueError):
                    continue
            E = (embed_images(self.encoder, images).mean(axis=0)[None, :]
                 if images else np.full((1, 1), np.nan))
        return float(predict_model(self.models, X=X, E=E)[0])


async def _fetch_photos(client: httpx.AsyncClient, rec: dict) -> list[bytes]:
    """Все фото анкеты в памяти; нескачанные пропускаются."""
    urls = [p.get("url") for p in rec["user"].get("photos") or []]
    tasks = [asyncio.create_task(client.get(url=u)) for u in urls if u]
    if not tasks:
        return []
    _, pending = await asyncio.wait(tasks, timeout=PHOTOS_TIMEOUT)
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    photos = []
    for task in tasks:
        if task in pending or task.exception() is not None:
            continue
        response = task.result()
        content_type = response.headers.get("content-type", "")
        if response.is_success and content_type.startswith("image/"):
            photos.append(response.content)
    return photos
