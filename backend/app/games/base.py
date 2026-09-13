"""
Базовый интерфейс для текстовых игр-плагинов.

Каждая игра лежит в своей папке внутри app/games/<game_id>/
и содержит файл game.py с переменной GAME — экземпляром класса,
унаследованного от TextGame.

Никакой другой код трогать не нужно: новая папка = новая игра,
она подхватится автоматически загрузчиком (см. __init__.py).
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class GameStepResult:
    """Результат одного шага игры."""
    state: dict[str, Any]           # новое состояние сессии (сохраняется между сообщениями)
    reply: str                       # что игра отвечает пользователю
    finished: bool = False           # игра завершена?
    meta: dict[str, Any] = field(default_factory=dict)  # доп. данные для фронта (например, счёт)


class TextGame(ABC):
    """Наследуйся от этого класса, чтобы создать новую текстовую игру."""

    id: str            # уникальный slug, например "twenty_questions"
    title: str          # название для UI, например "20 вопросов"
    description: str    # короткое описание для карточки игры в списке
    min_players: int = 2
    max_players: int = 2

    @abstractmethod
    def start(self, players: list[int]) -> GameStepResult:
        """Инициализация новой игровой сессии. players — список user_id участников."""
        raise NotImplementedError

    @abstractmethod
    def step(self, state: dict[str, Any], player_id: int, message: str) -> GameStepResult:
        """Обработать сообщение игрока и вернуть новое состояние + ответ игры."""
        raise NotImplementedError

    def to_meta(self) -> dict[str, str]:
        return {"id": self.id, "title": self.title, "description": self.description}
