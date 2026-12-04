"""Тёмные копии SVG для README: та же картинка, тёмная палитра включена
всегда.

iPhone не переключает тему внутри SVG, вставленного картинкой, поэтому
тему выбирает README: <source media="(prefers-color-scheme: dark)"> с
файлом <имя>-dark.svg.

Картинки, нарисованные вручную (docs/collect, interface, ux-*, stacking),
после правки: python training/dark_svg.py docs/<имя>.svg
"""

import sys
from pathlib import Path

DARK_QUERY = '@media (prefers-color-scheme: dark)'


def dark_path(path: Path) -> Path:
    """Путь тёмной копии: <имя>-dark.svg рядом с path."""
    return path.with_name(f'{path.stem}-dark{path.suffix}')


def write_dark(path: Path) -> None:
    """Пишет рядом с path копию <имя>-dark.svg с тёмной палитрой."""
    text = path.read_text(encoding='utf-8')
    if DARK_QUERY not in text:
        raise ValueError(f'В {path} нет тёмной палитры: {DARK_QUERY}')
    dark_path(path=path).write_text(
        text.replace(DARK_QUERY, '@media all'), encoding='utf-8')


if __name__ == '__main__':
    for arg in sys.argv[1:]:
        write_dark(path=Path(arg))
