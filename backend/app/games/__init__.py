"""
Автозагрузка игр-плагинов.

Чтобы добавить новую игру:
1. Создай папку app/games/<my_game_id>/
2. Положи туда game.py с переменной GAME = MyGameClass()
3. Всё. Игра появится в реестре GAMES и в GET /games без правок где-либо ещё.

Если папка не содержит game.py или GAME в ней не найден/не подходящего типа —
игра просто пропускается с предупреждением в лог, приложение не падает.
Так новые (потенциально кривые) игры не могут уронить всё остальное.
"""

import importlib
import logging
import pkgutil
from pathlib import Path

from app.games.base import TextGame

logger = logging.getLogger("games.loader")

GAMES: dict[str, TextGame] = {}


def _warn_about_folders_without_init(games_dir: Path, seen_names: set[str]) -> None:
    """pkgutil молча игнорирует папки без __init__.py — ловим это явно,
    иначе новая игра просто "не появляется" без единой строчки в логах."""
    for entry in games_dir.iterdir():
        if not entry.is_dir() or entry.name.startswith("_") or entry.name == "__pycache__":
            continue
        if entry.name in seen_names:
            continue
        if (entry / "game.py").exists() and not (entry / "__init__.py").exists():
            logger.warning(
                "Папка игры '%s' содержит game.py, но в ней нет __init__.py — "
                "Python не видит её как пакет, игра не загрузится. Добавь пустой __init__.py.",
                entry.name,
            )


def _load_all() -> None:
    games_dir = Path(__file__).parent
    seen_names: set[str] = set()
    for finder, name, ispkg in pkgutil.iter_modules([str(games_dir)]):
        seen_names.add(name)
        if not ispkg:
            continue  # пропускаем сами base.py/__init__.py — это не игры, а инфраструктура
        module_path = f"app.games.{name}.game"
        try:
            module = importlib.import_module(module_path)
        except ModuleNotFoundError:
            logger.warning("Папка игры '%s' не содержит game.py — пропускаю", name)
            continue
        except Exception:
            logger.exception("Не удалось загрузить игру '%s' — пропускаю, чтобы не уронить приложение", name)
            continue

        game_instance = getattr(module, "GAME", None)
        if not isinstance(game_instance, TextGame):
            logger.warning("В '%s' нет валидного GAME (экземпляра TextGame) — пропускаю", name)
            continue

        GAMES[game_instance.id] = game_instance
        logger.info("Игра загружена: %s (%s)", game_instance.id, game_instance.title)

    _warn_about_folders_without_init(games_dir, seen_names)


_load_all()
