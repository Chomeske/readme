"""
Правда или ложь.

Было: игрок A писал 3 факта, B называл номер, игра говорила «сверьтесь сами».
Теперь A после фактов приватно указывает номер лжи, и игра сама объявляет
результат. Потом раунд повторяется в обратную сторону — оба побывают в
обеих ролях.
"""

from app.games.base import GameStepResult, TextGame


class TruthOrLie(TextGame):
    id = "truth_or_lie_text"
    title = "Правда или ложь"
    description = "Каждый пишет 3 факта о себе, один — ложь. Второй должен угадать, какой."

    def start(self, players: list[int]) -> GameStepResult:
        state = {
            "players": players,
            "teller": players[0],
            "guesser": players[1],
            "facts": None,
            "lie_index": None,
            "phase": "collecting_facts",
            "round": 1,
            "score": {str(players[0]): 0, str(players[1]): 0},
        }
        return GameStepResult(
            state=state,
            reply=f"Раунд 1. {self.label(state, players[0])}, напиши 3 факта о себе через «;» — один из них должен быть ложью.",
            next_player_id=players[0],
        )

    def _score_meta(self, state: dict) -> dict:
        p = state["players"]
        return {"round": state["round"], "score": {self.label(state, p[0]): state["score"][str(p[0])],
                                                    self.label(state, p[1]): state["score"][str(p[1])]}}

    def step(self, state: dict, player_id: int, message: str) -> GameStepResult:
        phase = state["phase"]
        teller, guesser = state["teller"], state["guesser"]
        msg = message.strip()

        if phase == "collecting_facts":
            if player_id != teller:
                return GameStepResult(state=state, reply="Жди своей очереди — факты пишет другой игрок.", rejected=True)
            facts = [f.strip() for f in msg.split(";") if f.strip()]
            if len(facts) != 3:
                return GameStepResult(state=state, reply="Нужно ровно 3 факта через «;». Попробуй ещё раз.", rejected=True)
            if any(len(f) > 200 for f in facts):
                return GameStepResult(state=state, reply="Каждый факт — до 200 символов.", rejected=True)
            state["facts"] = facts
            state["phase"] = "marking_lie"
            return GameStepResult(
                state=state,
                reply=f"{self.label(state, teller)} написал(а) факты. Ждём, пока отметит, какой из них ложь…",
                private_reply="Теперь напиши номер (1, 2 или 3) того факта, который — ложь. Его увидишь только ты.",
                next_player_id=teller,
            )

        if phase == "marking_lie":
            if player_id != teller:
                return GameStepResult(state=state, reply="Жди — автор фактов ещё отмечает ложь.", rejected=True)
            if msg not in ("1", "2", "3"):
                return GameStepResult(state=state, reply="Напиши только номер: 1, 2 или 3.", rejected=True)
            state["lie_index"] = int(msg) - 1
            state["phase"] = "guessing"
            listed = "\n".join(f"{i + 1}. {f}" for i, f in enumerate(state["facts"]))
            return GameStepResult(
                state=state,
                reply=f"Факты от {self.label(state, teller)}:\n{listed}\n{self.label(state, guesser)}, какой номер — ложь?",
                next_player_id=guesser,
            )

        if phase == "guessing":
            if player_id != guesser:
                return GameStepResult(state=state, reply="Сейчас угадывает другой игрок.", rejected=True)
            if msg not in ("1", "2", "3"):
                return GameStepResult(state=state, reply="Напиши только номер: 1, 2 или 3.", rejected=True)
            guess = int(msg) - 1
            lie = state["lie_index"]
            if guess == lie:
                state["score"][str(guesser)] += 1
                verdict = f"Верно! Ложью был факт №{lie + 1}: «{state['facts'][lie]}»."
            else:
                state["score"][str(teller)] += 1
                verdict = f"Мимо. Ложью был факт №{lie + 1}: «{state['facts'][lie]}»."

            if state["round"] == 1:
                # меняемся ролями
                state.update(teller=guesser, guesser=teller, facts=None, lie_index=None,
                             phase="collecting_facts", round=2)
                return GameStepResult(
                    state=state,
                    reply=f"{verdict}\nРаунд 2. {self.label(state, state['teller'])}, теперь твои 3 факта через «;».",
                    next_player_id=state["teller"],
                    meta=self._score_meta(state),
                )

            state["phase"] = "finished"
            p = state["players"]
            s0, s1 = state["score"][str(p[0])], state["score"][str(p[1])]
            if s0 == s1:
                outcome = "Ничья."
            else:
                winner = p[0] if s0 > s1 else p[1]
                outcome = f"Победил(а) {self.label(state, winner)}."
            return GameStepResult(state=state, reply=f"{verdict}\nИгра окончена. {outcome}", finished=True,
                                  meta=self._score_meta(state))

        return GameStepResult(state=state, reply="Игра уже завершена.", finished=True)


GAME = TruthOrLie()
