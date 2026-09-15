"""
Базовый интерфейс для текстовых игр-плагинов.

Каждая игра лежит в своей папке внутри app/games/<game_id>/
и содержит файл game.py с переменной GAME — экземпляром класса,
унаследованного от TextGame.

Контракт
--------
* `start(players)` — инициализация. players — внутренние user_id (их нельзя
  показывать в тексте: используй метки "Игрок 1"/"Игрок 2" через `label()`).
* `step(state, player_id, message)` — обработать ход. Игра САМА решает, чей
  сейчас ход, и возвращает `next_player_id` — по нему бэкенд говорит фронту
  `my_turn`. Сообщение от «не того» игрока игра отклоняет через `rejected=True`
  (бэкенд вернёт 409 и не изменит состояние).
* `reply` попадает в общий лог, который видят ОБА игрока.
  `private_reply` видит только отправитель хода (например «слово принято»).
  Секреты (загаданное слово, номер лжи) храни в state — state наружу никогда
  не отдаётся, только лог и meta.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class GameStepResult:
    state: dict[str, Any]                 # новое состояние (хранится в Redis, наружу не отдаётся)
    reply: str                             # публичная реплика игры — видят оба игрока
    finished: bool = False
    next_player_id: int | None = None      # чей ход дальше (None — если finished)
    private_reply: str | None = None       # только отправителю текущего хода
    rejected: bool = False                 # ход не принят (не твоя очередь / формат) — состояние не меняется
    meta: dict[str, Any] = field(default_factory=dict)  # публичные доп. данные для фронта


class TextGame(ABC):
    id: str
    title: str
    description: str
    min_players: int = 2
    max_players: int = 2

    @staticmethod
    def label(state: dict[str, Any], player_id: int) -> str:
        """Публичная метка игрока без утечки внутренних id."""
        players: list[int] = state["players"]
        return f"Игрок {players.index(player_id) + 1}"

    @abstractmethod
    def start(self, players: list[int]) -> GameStepResult:
        raise NotImplementedError

    @abstractmethod
    def step(self, state: dict[str, Any], player_id: int, message: str) -> GameStepResult:
        raise NotImplementedError

    def to_meta(self) -> dict[str, Any]:
        return {"id": self.id, "title": self.title, "description": self.description,
                "min_players": self.min_players, "max_players": self.max_players}
