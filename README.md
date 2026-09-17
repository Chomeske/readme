# Знакомства без фото — бэкенд (FastAPI)

## Безопасность — как устроено

**Личность запроса берётся ТОЛЬКО из подписи Telegram.** Ни один эндпоинт не
принимает `telegram_id` в теле — старая схема позволяла кому угодно назваться
кем угодно (перезаписать чужую анкету, поставить лайк/согласие от чужого имени,
раскрыть чужой контакт, скрывать любые анкеты через модераторские ручки).

Фронт (Telegram Mini App) должен слать в **каждом** запросе:

```
Authorization: tma <window.Telegram.WebApp.initData>
```

Сервер проверяет HMAC-SHA256 по токену бота, свежесть `auth_date` и берёт
`user.id` из проверенных данных. Подделать нельзя: токен знаем только мы и
Telegram. Реализация — `app/auth.py`, алгоритм официальный:
https://core.telegram.org/bots/webapps#validating-data-received-via-the-mini-app

Что ещё:
- Модерация (`/reports/pending`, `hide-profile`, `dismiss`, `/reports/profile/{id}`) —
  только для `ADMIN_TELEGRAM_IDS`; остальным отдаёт 404, как будто ручек нет.
- Чужие объекты (матч, игровая сессия, пост) → 404, а не 403 — не подтверждаем существование.
- `@username` хранится, но раскрывается **только** участнику матча и **только**
  когда согласились оба. До этого — всегда `null`.
- Скрытая по жалобе анкета недоступна никому, кроме автора и модератора.
- Rate-limit на действия (лайки, жалобы, посты, ходы в играх) — `app/rate_limit.py`.
- Одна жалоба на анкету от одного человека (unique в БД).
- Экранирование `%`/`_` в поиске, лимиты на длину/количество тегов и ключевых слов,
  очистка управляющих символов, валидация пагинации.
- `/docs` скрыт в проде, CORS по списку доменов, security-заголовки, SQL-ошибки
  не отдаются наружу.
- Контейнер не от root; порт из `$PORT` (Render).
- В проде без `BOT_TOKEN` сервис **не стартует** — лучше упасть громко, чем
  работать без авторизации.

## Продуктовые правила
- Пола ровно два: `female` / `male`. Третьего варианта нет намеренно.
- Искать можно **кого угодно** через явный `gender=` в `/feed`. Но по умолчанию
  (`mutual_interest=true`) анкета не показывается тем, кого её `seeking_gender`
  явно не ищет — если девушка ищет только девушек, парни её в ленте не увидят,
  даже без явного `gender=` с их стороны. `seeking_gender=None` — открыта всем.
  Отключить фильтр можно через `mutual_interest=false` (например, если анкеты
  пока не заполнены). Фильтр требует заполненной СВОЕЙ анкеты (нужен `own_gender`
  зрителя) — без неё просто не применяется.
- Скрытие по жалобе — не бан: автор правит анкету (`PUT /profiles/me`) и она
  возвращается в ленту.
- Игры — только между людьми с матчем (иначе это канал для спама).

## API (кратко)

| Метод | Путь | Что |
|---|---|---|
| GET/PUT/DELETE | `/profiles/me` | своя анкета |
| GET | `/profiles/{id}` | чужая анкета (публичный вид + ответы на вопросы) |
| GET | `/profiles/questions/list` | вопросы совместимости |
| GET/PUT | `/profiles/me/answers` | свои ответы; `DELETE /profiles/me/answers/{question_id}` |
| GET | `/feed?gender=&tags=&keywords=&exclude_liked=&mutual_interest=&limit=&offset=` | лента |
| POST | `/matches/like` `{target_profile_id}` | лайк; `DELETE /matches/like/{profile_id}` |
| GET | `/matches`, `/matches/{id}` | мои матчи |
| POST | `/matches/consent-share-username` `{match_id}` | согласие; `DELETE .../{match_id}` — отозвать |
| POST | `/reports` `{target_profile_id, reason}` | жалоба |
| GET/POST | `/reports/pending`, `/reports/{id}/hide-profile`, `/reports/{id}/dismiss`, `/reports/profile/{id}` | **модератор** |
| GET/POST | `/blog`, `DELETE /blog/{id}` | микроблог |
| GET | `/games` | список игр |
| POST | `/games/{game_id}/start` `{opponent_profile_id}` | начать игру с матчем |
| GET | `/games/session/{session_id}` | состояние (для второго игрока / после перезагрузки) |
| POST | `/games/message` `{session_id, message}` | ход; 409 — не твоя очередь / формат |

Ответ игр: `{session_id, game_id, finished, my_turn, log[], meta{}}`.
`meta.private_reply` — только отправителю хода (например, загаданное слово).

## Локальный запуск
```bash
cd backend
pip install -r requirements.txt
cp .env.example .env   # и заполни
uvicorn app.main:app --reload
```
Без бота локально: `DEV_AUTH_BYPASS=1` и заголовок `X-Dev-Telegram-Id: 123`.
В проде (`ENV=production`) этот режим игнорируется всегда.

## Тесты
```bash
pytest tests/ -v
```
`tests/test_security.py` — каждый тест это конкретная атака из аудита.

## Деплой на Render
1. New → Web Service → Docker, корень `backend/`.
2. Environment: `ENV=production`, `BOT_TOKEN`, `ADMIN_TELEGRAM_IDS`,
   `ALLOWED_ORIGINS=https://<домен фронта>`, `DATABASE_URL`, `REDIS_URL`.
   `PORT` Render выставляет сам.
3. `https://<сервис>.onrender.com/health` → `{"status":"ok"}`.

**Миграция схемы**: в моделях появились `users.username`, `users.is_banned`,
`profiles.seeking_gender` стал nullable, `reports.status` стал enum, добавлен
unique `(reporter_user_id, target_profile_id)`, убран `Gender.other`. Также
добавлены `profiles.name`, `profiles.city`, `profiles.age` (все nullable).
`create_all` новые колонки в существующие таблицы **не добавит** — на проде либо
пересоздать таблицы (данных пока нет — самый простой путь), либо выполнить ALTER
вручную / подключить Alembic. Для новых полей вручную это:
```sql
ALTER TABLE profiles ADD COLUMN name VARCHAR(80);
ALTER TABLE profiles ADD COLUMN city VARCHAR(80);
ALTER TABLE profiles ADD COLUMN age INTEGER;
```

## Известная ловушка: CORS "пропадает" на необработанных ошибках

Если где-то в обработчике возникает исключение, для которого нет
зарегистрированного `@app.exception_handler(...)`, его ловит внешний
`ServerErrorMiddleware` из Starlette — а он стоит СНАРУЖИ от `CORSMiddleware`.
В ответе не будет `Access-Control-Allow-Origin`, браузер заблокирует такой
ответ, и `fetch()` на фронте упадёт с обычной сетевой ошибкой — неотличимо
от разрыва соединения, хотя сервер на самом деле ответил 500. Это **не**
чинится через `allow_origins=["*"]` — там дело не в списке разрешённых
доменов, а в том, что заголовки вообще не выставляются на этом пути.

Правильный фикс — держать в `main.py` catch-all `@app.exception_handler(Exception)`
(см. `_unhandled_error_handler`), чтобы ответ на любую ошибку всегда проходил
через `CORSMiddleware` как обычный ответ, а не как необработанное исключение.
Проверить руками: временно брось `raise RuntimeError("test")` внутри любого
эндпоинта и посмотри в DevTools → Network, есть ли `access-control-allow-origin`
в заголовках ответа 500.

## Как добавить новую текстовую игру
1. `mkdir app/games/my_game_id && touch app/games/my_game_id/__init__.py`
2. `app/games/my_game_id/game.py` — класс от `TextGame`, `GAME = MyGame()`.
   Контракт (кто ходит, приватные реплики, отклонение хода) описан в `app/games/base.py`.
   Внутренние id игроков в текст не выводить — используй `self.label(state, player_id)`.
3. Готово — игра появится в `GET /games`.
