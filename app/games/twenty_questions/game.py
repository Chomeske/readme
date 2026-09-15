"""
20 вопросов.

Было: загадавший никогда не отвечал — угадывающий просто слал 20 сообщений
в пустоту. Теперь ход чередуется: вопрос → ответ да/нет → вопрос...
Угадывающий может в любой свой ход написать «ответ: <слово>» — попытка угадать.
(Не «это <слово>»: русские вопросы «да/нет» сами начинаются с «Это …?».)
"""

from app.games.base import GameStepResult, TextGame

YES = {"да", "yes", "+", "ага", "угу"}
NO = {"нет", "no", "-", "неа"}
GUESS_PREFIXES = ("ответ:", "ответ ", "!")


class TwentyQuestions(TextGame):
    id = "twenty_questions"
    title = "20 вопросов"
    description = "Один загадывает слово, второй пытается угадать за 20 вопросов «да/нет»."

    def start(self, players: list[int]) -> GameStepResult:
        keeper, guesser = players[0], players[1]
        state = {
            "players": players,
            "keeper_id": keeper,
            "guesser_id": guesser,
            "secret": None,
            "questions_left": 20,
            "pending_question": None,
            "phase": "waiting_for_secret",
        }
        return GameStepResult(
            state=state,
            reply=f"{self.label(state, keeper)} загадывает слово. {self.label(state, guesser)} — жди.",
            next_player_id=keeper,
            meta={"questions_left": 20},
        )

    def step(self, state: dict, player_id: int, message: str) -> GameStepResult:
        phase = state["phase"]
        keeper, guesser = state["keeper_id"], state["guesser_id"]
        msg = message.strip()

        if phase == "waiting_for_secret":
            if player_id != keeper:
                return GameStepResult(state=state, reply="Сейчас не твой ход — загадывает другой игрок.", rejected=True)
            if len(msg) > 60:
                return GameStepResult(state=state, reply="Слово слишком длинное (до 60 символов).", rejected=True)
            state["secret"] = msg
            state["phase"] = "asking"
            return GameStepResult(
                state=state,
                reply=f"Слово загадано! {self.label(state, guesser)}, задавай вопросы «да/нет». "
                      f"Чтобы назвать ответ — напиши «ответ: <слово>».",
                private_reply=f"Ты загадал(а): «{msg}». Никто кроме тебя его не видит.",
                next_player_id=guesser,
                meta={"questions_left": state["questions_left"]},
            )

        if phase == "asking":
            if player_id != guesser:
                return GameStepResult(state=state, reply="Сейчас очередь угадывающего.", rejected=True)

            lowered = msg.lower()
            for prefix in GUESS_PREFIXES:
                if lowered.startswith(prefix):
                    guess = msg[len(prefix):].strip().strip("«»\"'")
                    if guess.lower() == state["secret"].lower():
                        state["phase"] = "finished"
                        return GameStepResult(state=state, reply=f"«{guess}» — верно! {self.label(state, guesser)} угадал(а) 🎉", finished=True)
                    state["questions_left"] -= 1
                    if state["questions_left"] <= 0:
                        state["phase"] = "finished"
                        return GameStepResult(state=state, reply=f"«{guess}» — нет. Попытки кончились. Слово было: «{state['secret']}»", finished=True)
                    return GameStepResult(
                        state=state,
                        reply=f"«{guess}» — нет. Осталось попыток: {state['questions_left']}",
                        next_player_id=guesser,
                        meta={"questions_left": state["questions_left"]},
                    )

            state["pending_question"] = msg
            state["phase"] = "answering"
            return GameStepResult(
                state=state,
                reply=f"Вопрос: {msg}",
                next_player_id=keeper,
                meta={"questions_left": state["questions_left"]},
            )

        if phase == "answering":
            if player_id != keeper:
                return GameStepResult(state=state, reply="Сейчас отвечает загадавший.", rejected=True)
            lowered = msg.lower().rstrip(".!")
            if lowered in YES:
                answer = "Да"
            elif lowered in NO:
                answer = "Нет"
            else:
                return GameStepResult(state=state, reply="Ответь «да» или «нет».", rejected=True)

            state["questions_left"] -= 1
            state["pending_question"] = None
            if state["questions_left"] <= 0:
                state["phase"] = "finished"
                return GameStepResult(state=state, reply=f"{answer}. Вопросы кончились. Слово было: «{state['secret']}»", finished=True)
            state["phase"] = "asking"
            return GameStepResult(
                state=state,
                reply=f"{answer}. Осталось вопросов: {state['questions_left']}",
                next_player_id=guesser,
                meta={"questions_left": state["questions_left"]},
            )

        return GameStepResult(state=state, reply="Игра уже завершена.", finished=True)


GAME = TwentyQuestions()
