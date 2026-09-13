from app.games.base import TextGame, GameStepResult


class TruthOrLie(TextGame):
    id = "truth_or_lie_text"
    title = "Правда или ложь"
    description = "Каждый пишет 3 факта о себе, один — ложь. Второй должен угадать, какой."

    def start(self, players: list[int]) -> GameStepResult:
        state = {
            "player_a": players[0],
            "player_b": players[1],
            "facts_a": None,
            "phase": "collecting_facts_a",
        }
        return GameStepResult(
            state=state,
            reply=f"Игрок {players[0]}, напиши 3 факта о себе через точку с запятой, один — неправда.",
        )

    def step(self, state: dict, player_id: int, message: str) -> GameStepResult:
        if state["phase"] == "collecting_facts_a":
            if player_id != state["player_a"]:
                return GameStepResult(state=state, reply="Жди своей очереди.")
            facts = [f.strip() for f in message.split(";") if f.strip()]
            if len(facts) != 3:
                return GameStepResult(state=state, reply="Нужно ровно 3 факта через ';'. Попробуй ещё раз.")
            state["facts_a"] = facts
            state["phase"] = "guessing_b"
            listed = "\n".join(f"{i+1}. {f}" for i, f in enumerate(facts))
            return GameStepResult(state=state, reply=f"Факты приняты:\n{listed}\nИгрок {state['player_b']}, какой номер — ложь?")

        if state["phase"] == "guessing_b":
            if player_id != state["player_b"]:
                return GameStepResult(state=state, reply="Сейчас угадывает другой игрок.")
            return GameStepResult(
                state=state,
                reply=f"Принято: твой вариант — {message.strip()}. Раунд завершён, сверьтесь сами 🙂",
                finished=True,
            )

        return GameStepResult(state=state, reply="Игра уже завершена.", finished=True)


GAME = TruthOrLie()
