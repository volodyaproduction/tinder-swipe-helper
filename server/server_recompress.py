"""Пережатие уже сохранённых фото data/ так же, как сервер сжимает новые
(compress_photo: PHOTO_MAX_SIDE, PHOTO_QUALITY). Необратимо: перед запуском
сделать копию data/.

Имена файлов не меняются, swipe.json не трогается. Пережимаются только
JPEG (.jpg, .jpeg); уже сжатые фото пропускаются, поэтому повторный запуск
безопасен. Запуск: cd server && .venv/bin/python server_recompress.py
"""

from tqdm import tqdm

from server_storage import DATA_DIR, compress_photo

PHOTO_SUFFIXES = {".jpg", ".jpeg"}


def main() -> None:
    # 1. Фото во всех папках свайпов
    photos = sorted(
        path
        for path in DATA_DIR.glob("*/*")
        if path.parent.name.isdigit() and path.suffix in PHOTO_SUFFIXES
    )

    # 2. Пережатие через .part: обрыв не оставит битого фото
    before = after = 0
    for path in tqdm(photos, desc="Пережатие фото", unit="фото"):
        content = path.read_bytes()
        compressed = compress_photo(content=content)
        before += len(content)
        after += len(compressed)
        if compressed is content:
            continue
        part = path.with_name(path.name + ".part")
        part.write_bytes(compressed)
        part.replace(path)

    # 3. Итог
    print(
        f"Фото: {len(photos)}, было {before / 1e9:.2f} ГБ, "
        f"стало {after / 1e9:.2f} ГБ"
    )


if __name__ == "__main__":
    main()
