from app.games.base import TextGame, GameStepResult


class TwentyQuestions(TextGame):
    id = "twenty_questions"
    title = "20 вопросов"
    description = "Один загадывает слово, второй пытается угадать за 20 вопросов «да/нет»."

    def start(self, players: list[int]) -> GameStepResult:
        keeper, guesser = players[0], players[1]
        state = {
            "keeper_id": keeper,
            "guesser_id": guesser,
            "secret": None,
            "questions_left": 20,
            "phase": "waiting_for_secret",
        }
        return GameStepResult(
            state=state,
            reply=f"Игрок {keeper}, загадай слово в личном сообщении мне (боту), никто его не увидит.",
        )

    def step(self, state: dict, player_id: int, message: str) -> GameStepResult:
        if state["phase"] == "waiting_for_secret":
            if player_id != state["keeper_id"]:
                return GameStepResult(state=state, reply="Жди, сейчас не твой ход загадывать.")
            state["secret"] = message.strip()
            state["phase"] = "guessing"
            return GameStepResult(state=state, reply="Слово загадано! Игрок-угадывающий, задавай вопросы.")

        if state["phase"] == "guessing":
            if player_id != state["guesser_id"]:
                return GameStepResult(state=state, reply="Сейчас очередь угадывающего.")

            state["questions_left"] -= 1

            if message.strip().lower() == state["secret"].lower():
                return GameStepResult(state=state, reply="Угадал! 🎉", finished=True)

            if state["questions_left"] <= 0:
                return GameStepResult(
                    state=state,
                    reply=f"Вопросы кончились. Слово было: «{state['secret']}»",
                    finished=True,
                )

            return GameStepResult(
                state=state,
                reply=f"Записал. Осталось вопросов: {state['questions_left']}",
                meta={"questions_left": state["questions_left"]},
            )

        return GameStepResult(state=state, reply="Игра уже завершена.", finished=True)


GAME = TwentyQuestions()
