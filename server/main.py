"""HTTP-сервер: принимает свайпы от расширения и сохраняет их локально.

Запуск: cd server && ../.venv/bin/python main.py
"""

import os
import shlex
import sys
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from scoring import MODEL_VERSION, RECALL, Scorer
from storage import SwipeStore

HOST = "127.0.0.1"
PORT = 8765
LOG_TZ = ZoneInfo("Asia/Yerevan")  # время в консоли
PROFILE_LABELS = {True: "да", False: "нет", None: "?"}


def launch_command() -> str:
    """Команда, которой запустили сервер: расширение покажет её, когда
    сервер упадёт. Python из .venv, поэтому activate не нужен."""
    cwd = Path.cwd()

    # 1. Путь короче: внутри папки запуска — относительный, в домашней — с ~
    def short(path: Path) -> str:
        for base, prefix in ((cwd, ""), (Path.home(), "~/")):
            if path.is_relative_to(base) and path != base:
                return prefix + shlex.quote(str(path.relative_to(base)))
        return shlex.quote(str(path))

    # 2. cd в папку запуска, затем python и скрипт относительно неё
    python = Path(os.path.abspath(sys.executable))
    script = Path(os.path.abspath(sys.argv[0]))
    return f"cd {short(cwd)} && {short(python)} {short(script)}"


LAUNCH_COMMAND = launch_command()


class SwipeRecord(BaseModel):
    """Запись, которую собирает content.js."""

    id: str  # uuid свайпа: по нему отсеиваются повторные доставки
    ts: str
    action: Literal["like", "pass", "superlike"]
    user_id: str
    source: str | None = None
    page: str | None = None  # вкладка Tinder в момент свайпа
    request: dict | None = None
    response: dict | None = None
    behavior: dict | None = None  # view_ms, photos_viewed, profile_opened
    inference: dict | None = None  # кто решил: user, model, explore; скор
    rec: dict | None = None


class ScoreRequest(BaseModel):
    """Анкета из ленты, которую ещё не показали."""

    rec: dict


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 1. Уже сохранённые свайпы: последний номер папки и id для дублей
    app.state.store = SwipeStore()
    app.state.store.load()

    # 2. Модель. Без неё сервер всё равно пишет свайпы, а кнопки модели
    #    в расширении не работают
    try:
        app.state.scorer = Scorer()
        print(f"Модель {MODEL_VERSION}, порог {RECALL}: "
              f"{app.state.scorer.threshold * 100:.2f} %")
    except Exception as error:  # любой сбой модели не должен мешать журналу
        app.state.scorer = None
        print(f"Модель не загружена. Только сбор данных: {error!r}")

    # 3. Один HTTP-клиент на всё время работы сервера
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        app.state.client = client
        print(f"Сервер работает: http://{HOST}:{PORT} (стоп — Ctrl+C)")
        yield


app = FastAPI(title="Tinder swipe logger", lifespan=lifespan)


@app.get(path="/health")
async def health() -> dict:
    # Расширение опрашивает раз в несколько секунд: жив ли сервер, есть ли
    # модель (без неё кнопки модели скрыты) и команда запуска для полосы
    return {
        "ok": True,
        "model": app.state.scorer is not None,
        "command": LAUNCH_COMMAND,
    }


@app.post(path="/score")
async def score(request: ScoreRequest) -> dict:
    # Вероятность лайка и порог: решение принимает расширение
    if app.state.scorer is None:
        raise HTTPException(status_code=503, detail="модель не загружена")
    proba = await app.state.scorer.score(
        client=app.state.client, rec=request.rec
    )
    return {
        "score": proba,
        "threshold": app.state.scorer.threshold,
        "model": MODEL_VERSION,
    }


@app.post(path="/swipe")
async def swipe(record: SwipeRecord) -> dict:
    # 1. Фото и swipe.json. Ответ 2xx уходит только после записи, а ошибка
    #    диска даст 5xx: свайп останется в очереди расширения
    saved = await app.state.store.save(
        client=app.state.client, record=record.model_dump()
    )
    if saved is None:
        return {"duplicate": True}
    folder, photos = saved

    # 2. Строка в консоль: что сделал и как смотрел анкету. Скор
    #    печатается уже после свайпа, на решение он не влияет
    behavior = record.behavior or {}
    inference = record.inference or {}
    swiped_at = datetime.fromisoformat(record.ts).astimezone(LOG_TZ)
    photos_ok = sum(name is not None for name in photos)
    score = inference.get("score")
    print(
        f"{swiped_at:%H:%M:%S} EVN {folder} {record.action:>5}"
        f"{' [модель]' if inference.get('by') == 'model' else ''}"
        f" фото: {photos_ok}/{len(photos)}"
        f" | {behavior.get('view_ms', 0) / 1000:.1f} с"
        f", долистал до {behavior.get('photos_viewed', '?')}/{len(photos)}"
        f", просмотр профиля: {PROFILE_LABELS[behavior.get('profile_opened')]}"
        + (f", скор {score * 100:.2f} %" if score is not None else "")
    )
    # 3. Номер анкеты для тоста на вкладке Tinder
    return {"folder": folder}


if __name__ == "__main__":
    # Только предупреждения и ошибки uvicorn: о запуске печатает lifespan
    uvicorn.run(
        app=app, host=HOST, port=PORT, access_log=False, log_level="warning"
    )
