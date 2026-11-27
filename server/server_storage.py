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
    """Качает все фото анкеты, сжимает и пишет в folder/{n}.{ext}.

    Возвращает по одному элементу на фото анкеты: имя файла или None, если
    не скачалось (битая ссылка, истёк срок, не уложились в таймаут).
    """
    # 1. Скачивание параллельно; таймаут — только на сеть
    photos = ((rec or {}).get("user") or {}).get("photos") or []
    urls = [photo.get("url") for photo in photos]
    tasks = [
        asyncio.create_task(_fetch(client=client, label=f"{folder.name}/{n}",
                                   url=url))
        for n, url in enumerate(urls, start=1)
    ]
    if not tasks:
        return []
    _, pending = await asyncio.wait(tasks, timeout=PHOTOS_TIMEOUT)
    for task in pending:
        task.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    contents = [None if task in pending else task.result() for task in tasks]

    # 2. Сжатие и запись всех фото одним потоком: не держит event loop и
    #    не занимает пул потоков скоринга
    return await asyncio.to_thread(
        _write_photos, folder=folder, urls=urls, contents=contents
    )


async def _fetch(
    client: httpx.AsyncClient, label: str, url: str | None
) -> bytes | None:
    """Скачивает одно фото в память. Битый URL (InvalidURL, ValueError) —
    такое же нескачанное фото, а не 500."""
    if not url:
        return None
    try:
        response = await client.get(url=url)
        response.raise_for_status()
        if not response.headers.get("content-type", "").startswith("image/"):
            raise httpx.HTTPError(message="ответ не картинка")
    except (httpx.HTTPError, httpx.InvalidURL, ValueError) as error:
        print(f"Фото не скачано ({error!r}): {label}")
        return None
    return response.content


def _write_photos(
    folder: Path, urls: list[str | None], contents: list[bytes | None]
) -> list[str | None]:
    """Сжимает и пишет скачанные фото через .part. Сжатое — всегда .jpg,
    несжатое сохраняет расширение из URL."""
    names = []
    for n, (url, content) in enumerate(zip(urls, contents), start=1):
        if content is None:
            names.append(None)
            continue
        compressed = compress_photo(content=content)
        suffix = Path(urlsplit(url=url).path).suffix or ".jpg"
        name = f"{n}{'.jpg' if compressed is not content else suffix}"
        part = folder / f"{n}.part"
        part.write_bytes(compressed)
        part.replace(target=folder / name)
        names.append(name)
    return names


def _own_quantization() -> dict:
    """Таблицы квантования, которые даёт JPEG с PHOTO_QUALITY: по ним
    видно, что фото уже сжато нами."""
    buffer = io.BytesIO()
    Image.new(mode="RGB", size=(8, 8)).save(
        fp=buffer, format="JPEG", quality=PHOTO_QUALITY
    )
    return Image.open(fp=buffer).quantization


OWN_QUANTIZATION = _own_quantization()


def compress_photo(content: bytes) -> bytes:
    """JPEG не больше PHOTO_MAX_SIDE по длинной стороне, качество
    PHOTO_QUALITY. Возвращает исходные байты (тот же объект), если:
    - это не JPEG (PNG и прочее: прозрачность не теряем);
    - фото уже сжато нами (влезает в размер, наши таблицы квантования) —
      повторный запуск ничего не пережимает;
    - уменьшать не нужно, а пережатие облегчает меньше чем на 10 %;
    - картинка не читается: битое фото сохраняем как есть.
    MPO (JPEG с доп. кадрами) сжимается до первого кадра.
    """
    # 1. Что за фото и нужно ли его трогать
    try:
        image = Image.open(fp=io.BytesIO(content))
        if image.format not in ("JPEG", "MPO"):
            return content
        too_big = max(image.size) > PHOTO_MAX_SIDE
        if not too_big and image.quantization == OWN_QUANTIZATION:
            return content

        # 2. Уменьшение. Цветовой профиль сохраняем только у RGB, чтобы не
        #    поплыли цвета фото с iPhone (Display P3): профиль CMYK или
        #    серого к RGB-результату не подходит
        icc_profile = (
            image.info.get("icc_profile") if image.mode == "RGB" else None
        )
        image = image.convert(mode="RGB")
        image.thumbnail(
            size=(PHOTO_MAX_SIDE, PHOTO_MAX_SIDE),
            resample=Image.Resampling.LANCZOS,
        )

        # 3. Кодирование в JPEG
        buffer = io.BytesIO()
        image.save(
            fp=buffer,
            format="JPEG",
            quality=PHOTO_QUALITY,
            optimize=True,
            icc_profile=icc_profile,
        )
    # Pillow на битых файлах бросает что угодно, вплоть до SyntaxError
    except Exception:  # noqa: BLE001
        return content

    # 4. Без уменьшения пережимаем, только если это заметно облегчает
    compressed = buffer.getvalue()
    if too_big or len(compressed) < 0.9 * len(content):
        return compressed
    return content
