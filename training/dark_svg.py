"""Тёмные копии SVG для README: та же картинка, тёмная палитра включена
всегда.

iPhone не переключает тему внутри SVG, вставленного картинкой, поэтому
тему выбирает README: <source media="(prefers-color-scheme: dark)"> с
файлом <имя>-dark.svg.
"""

from pathlib import Path

DARK_QUERY = '@media (prefers-color-scheme: dark)'


def write_dark(path: Path) -> None:
    """Пишет рядом с path копию <имя>-dark.svg с тёмной палитрой."""
    text = path.read_text(encoding='utf-8')
    if DARK_QUERY not in text:
        raise ValueError(f'В {path} нет тёмной палитры: {DARK_QUERY}')
    dark = path.with_name(f'{path.stem}-dark{path.suffix}')
    dark.write_text(text.replace(DARK_QUERY, '@media all'),
                    encoding='utf-8')
