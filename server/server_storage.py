"""Локальное хранилище: папка на свайп data/{номер}/.

В папке лежат swipe.json (результат, поведение, вся анкета) и фото анкеты.
Наличие swipe.json значит «свайп сохранён»: его пишут последним.
"""

import asyncio
import io
import json
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from PIL import Image
from tqdm import tqdm

# 1. Настройки
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
RECORD_NAME = "swipe.json"
NUMBER_WIDTH = 5  # 00001, 00002, ...
PHOTOS_TIMEOUT = 20  # общий предел на фото, с: Chrome ждёт ответ ≤ 30 с
# Сжатие фото: без потерь для модели вплоть до 1280/q80 (замер 28.11 на
# 1921 анкете), 2048 — запас для энкодеров высокого разрешения
PHOTO_MAX_SIDE = 2048
PHOTO_QUALITY = 85


class SwipeStore:
    """Выдаёт номера папок, сохраняет свайпы и отсеивает повторы по id."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._seen_ids: set[str] = set()
        self._last_number = 0

    def load(self) -> None:
        """Читает уже сохранённые свайпы: последний номер и их id."""
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        folders = [p for p in DATA_DIR.iterdir() if p.name.isdigit()]
        for folder in tqdm(folders, desc="Чтение журнала", unit="папок"):
            self._last_number = max(self._last_number, int(folder.name))
            path = folder / RECORD_NAME
            if not path.exists():  # недописанная папка, в датасет не идёт
                continue
            try:
                self._seen_ids.add(
                    json.loads(path.read_text(encoding="utf-8"))["id"]
                )
            except (ValueError, KeyError) as error:
                raise RuntimeError(f"Повреждён {path}") from error
        print(
            f"Сохранено свайпов: {len(self._seen_ids)}, последняя папка: "
            f"{self._last_number:0{NUMBER_WIDTH}d}"
        )

    async def save(
        self, client: httpx.AsyncClient, record: dict
    ) -> tuple[str, list[str | None]] | None:
        """Сохраняет свайп. Возвращает (папка, файлы фото) или None, если
        свайп с таким id уже сохранён."""
        # Под одной блокировкой: повторная доставка того же id не должна
        # создать вторую папку, пока первая ещё качает фото
        async with self._lock:
            # 1. Повторная доставка
            if record["id"] in self._seen_ids:
                return None

            # 2. Папка с новым номером
            folder = self._reserve_folder()

            # 3. Фото качаем сразу: подписанные ссылки Tinder истекают
            data = dict(record)
            rec = data.pop("rec")
            photos = await _save_photos(client=client, folder=folder, rec=rec)

            # 4. swipe.json пишем последним: через .part, чтобы не оставить
            #    обрывок
            path = folder / RECORD_NAME
            part = path.with_name(path.name + ".part")
            part.write_text(
                json.dumps(
                    obj={**data, "photos": photos, "rec": rec},
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            part.replace(path)
            self._seen_ids.add(record["id"])
            return folder.name, photos

    def _reserve_folder(self) -> Path:
        """Создаёт папку со следующим номером."""
        while True:
            self._last_number += 1
            folder = DATA_DIR / f"{self._last_number:0{NUMBER_WIDTH}d}"
            try:
                folder.mkdir()
            except FileExistsError:
                continue
            return folder


async def _save_photos(
    client: httpx.AsyncClient, folder: Path, rec: dict | None
) -> list[str | None]:
    """Качает все фото анкеты в folder/{n}.{ext}.

    Возвращает по одному элементу на фото анкеты: имя файла или None, если
    не скачалось (битая ссылка, истёк срок, не уложились в таймаут).
    """
    photos = ((rec or {}).get("user") or {}).get("photos") or []
    tasks = [
        asyncio.create_task(
            _download(client=client, folder=folder, n=n, url=photo.get("url"))
        )
        for n, photo in enumerate(photos, start=1)
    ]
    if not tasks:
        return []
    _, pending = await asyncio.wait(tasks, timeout=PHOTOS_TIMEOUT)
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    return [
        task.result() if task not in pending else None for task in tasks
    ]


async def _download(
    client: httpx.AsyncClient, folder: Path, n: int, url: str | None
) -> str | None:
    """Скачивает одно фото. Возвращает имя файла или None."""
    if not url:
        return None

    # 1. Загрузка через .part; обрывок убираем при любой неудаче. Битый URL
    #    (InvalidURL, ValueError) — такое же нескачанное фото, а не 500
    part = folder / f"{n}.part"
    try:
        suffix = Path(urlsplit(url=url).path).suffix or ".jpg"
        response = await client.get(url=url)
        response.raise_for_status()
        if not response.headers.get("content-type", "").startswith("image/"):
            raise httpx.HTTPError(message="ответ не картинка")

        # 2. Сжатие в отдельном потоке: не держит event loop, пока качаются
        #    соседние фото
        content = await asyncio.to_thread(compress_photo, response.content)
        name = f"{n}{'.jpg' if content is not response.content else suffix}"
        part.write_bytes(content)
        part.replace(folder / name)
    except (
        httpx.HTTPError,
        httpx.InvalidURL,
        ValueError,
        asyncio.CancelledError,
    ) as error:
        part.unlink(missing_ok=True)
        if isinstance(error, asyncio.CancelledError):
            raise
        print(f"Фото не скачано ({error!r}): {folder.name}/{n}")
        return None
    return name


def compress_photo(content: bytes) -> bytes:
    """JPEG не больше PHOTO_MAX_SIDE по длинной стороне, качество
    PHOTO_QUALITY. Возвращает исходные байты (тот же объект), если сжатое
    легче меньше чем на 10 % (уже сжатое фото не пережимаем повторно) или
    картинка не читается: битое фото сохраняем как есть."""
    # 1. Декодирование и уменьшение; цветовой профиль сохраняем, чтобы
    #    не поплыли цвета фото с iPhone (Display P3)
    try:
        image = Image.open(io.BytesIO(content))
        icc_profile = image.info.get("icc_profile")
        image = image.convert("RGB")
        image.thumbnail(
            size=(PHOTO_MAX_SIDE, PHOTO_MAX_SIDE),
            resample=Image.Resampling.LANCZOS,
        )

        # 2. Кодирование в JPEG
        buffer = io.BytesIO()
        image.save(
            fp=buffer,
            format="JPEG",
            quality=PHOTO_QUALITY,
            optimize=True,
            icc_profile=icc_profile,
        )
    except (OSError, ValueError, Image.DecompressionBombError):
        return content
    compressed = buffer.getvalue()
    return compressed if len(compressed) < 0.9 * len(content) else content
