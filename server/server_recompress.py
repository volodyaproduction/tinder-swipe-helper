"""Сжатая копия журнала: data/ → data_compressed/ с теми же папками и
именами файлов. Фото сжимаются так же, как сервер сжимает новые
(compress_photo), остальное (swipe.json, PNG) копируется как есть.
Оригиналы не трогаются.

Повторный запуск докопирует только то, чего в копии ещё нет. Порядок:
запустить, проверить копию, остановить сервер, запустить ещё раз (доберёт
свежие свайпы), поменять папки местами.
Запуск: cd server && ../.venv/bin/python server_recompress.py
"""

import shutil

from tqdm import tqdm

from server_storage import DATA_DIR, compress_photo

TARGET_DIR = DATA_DIR.with_name("data_compressed")
PHOTO_SUFFIXES = {".jpg", ".jpeg"}


def main() -> None:
    # 1. Файлы журнала, которых ещё нет в копии (обрывки .part — мимо)
    files = sorted(
        path
        for path in DATA_DIR.glob("*/*")
        if path.parent.name.isdigit() and path.suffix != ".part"
    )
    todo = [
        path
        for path in files
        if not (TARGET_DIR / path.relative_to(DATA_DIR)).exists()
    ]

    # 2. Фото сжимаем, остальное копируем; запись через .part, чтобы
    #    обрыв не оставил битого файла
    before = after = 0
    for path in tqdm(todo, desc="Сжатая копия", unit="файлов"):
        target = TARGET_DIR / path.relative_to(DATA_DIR)
        target.parent.mkdir(parents=True, exist_ok=True)
        part = target.with_name(target.name + ".part")
        if path.suffix in PHOTO_SUFFIXES:
            content = path.read_bytes()
            compressed = compress_photo(content=content)
            part.write_bytes(compressed)
            before += len(content)
            after += len(compressed)
        else:
            shutil.copy2(src=path, dst=part)
        part.replace(target=target)

    # 3. Итог
    print(
        f"Скопировано файлов: {len(todo)} из {len(files)}, фото было "
        f"{before / 1e9:.2f} ГБ, стало {after / 1e9:.2f} ГБ"
    )


if __name__ == "__main__":
    main()
