# Знакомства без фото — бэкенд (FastAPI)

## Стек (бесплатно, без карты, вне РФ-юрисдикции)
- **API**: Zeabur — реальный Docker-деплой, $5/мес кредита без привязки карты
- **БД**: Supabase (Postgres) — 500 MB, бессрочно, без карты
- **Redis**: Upstash — 256 MB, бессрочно, без карты (игровые сессии)

## Что уже есть
- Анкеты: свой пол / кого ищешь / текст о себе / внешность словами / теги
- Вопросы на совместимость (стартовый сид в `app/seed_questions.py`)
- Лента с фильтрами по тегам и ключевым словам (`GET /feed`)
- Лайки → взаимный лайк = матч; обмен @username требует отдельного явного
  согласия обеих сторон (`POST /matches/consent-share-username`)
- Жалобы «неверно заполнена анкета» — ручная модерация, скрытие анкеты
  (не бан), возврат в ленту после правки автором
- Микроблог (`/blog`)
- Система плагинов для текстовых игр (`app/games/`)
- Игровые сессии — в `app/session_store.py`: Redis в проде (Upstash),
  in-memory fallback для тестов/локальной разработки без Redis
- Автотесты (`tests/test_api.py`) — 11 сценариев, гоняются локально без деплоя

## Как добавить новую текстовую игру
1. `mkdir app/games/my_game_id`
2. `touch app/games/my_game_id/__init__.py` — **обязательно**, без него Python
   не увидит папку как пакет и игра тихо не загрузится (ловится в логах
   загрузчика — см. предупреждение "нет __init__.py")
3. `app/games/my_game_id/game.py`:
   ```python
   from app.games.base import TextGame, GameStepResult

   class MyGame(TextGame):
       id = "my_game_id"
       title = "Моя игра"
       description = "..."

       def start(self, players): ...
       def step(self, state, player_id, message): ...

   GAME = MyGame()
   ```
4. Готово — игра появится в `GET /games` без правок где-либо ещё.

## Локальный запуск
```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload
# http://localhost:8000/docs — интерактивная документация API
```
Без переменных окружения локально используется SQLite (файл) и in-memory
хранилище игровых сессий — Postgres/Redis не нужны для разработки.

## Тесты
```bash
pytest tests/ -v
```

## Деплой (бесплатно, без карты)

### 1. Supabase — база данных
1. Зарегистрируйся на supabase.com (можно через GitHub, без карты)
2. New Project → задай пароль для БД → дождись создания (~2 минуты)
3. Settings → Database → скопируй Connection string (URI), режим
   **Session pooler** (важно для serverless/множества коротких соединений)
4. Замени `postgresql://` на `postgresql+psycopg2://` в начале строки —
   это формат, который ждёт SQLAlchemy с драйвером psycopg2

### 2. Upstash — Redis
1. Зарегистрируйся на upstash.com (можно через GitHub, без карты)
2. Create Database → выбери регион ближе к региону Zeabur
3. Скопируй **Redis URL** в формате `rediss://...` (с двумя "s" — это TLS)

### 3. Zeabur — сам сервис
1. Зарегистрируйся на zeabur.com (можно через GitHub, без карты)
2. Create Project → Deploy New Service → Git (подключи репозиторий с
   нашим кодом) или Docker Image, если пушишь образ сам
3. Zeabur увидит `Dockerfile` в `backend/` и соберёт его автоматически
4. В настройках сервиса → Environment Variables добавь:
   - `DATABASE_URL` — строка из Supabase (шаг 1)
   - `REDIS_URL` — строка из Upstash (шаг 2)
5. Deploy. Zeabur выдаст публичный URL с HTTPS из коробки.

### Проверка
Открой `https://<твой-домен>.zeabur.app/health` — должно вернуться
`{"status": "ok"}`. Документация API — на `/docs`.

## Ограничения бесплатного стека (честно)
- Zeabur free/serverless: до 1 vCPU / 2GB RAM в рамках $5 кредита/мес —
  для старта без нагрузки достаточно с большим запасом
- Supabase free: проект уходит в паузу после недели полного бездействия —
  разбудить можно из дашборда, либо настроить бесплатный пинг health-чека
  (например, UptimeRobot раз в несколько дней) чтобы этого не происходило
- Upstash free: 256 MB и 500 000 команд/мес — для игровых сессий с лихвой

Когда появится реальная нагрузка (и деньги от неё) — апгрейд в рамках тех
же трёх сервисов, без миграции с нуля: Zeabur Developer ($5/мес, 2 vCPU/4GB),
Supabase Pro, Upstash Pay-as-you-go.
