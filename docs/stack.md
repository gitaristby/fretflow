# Стек технологий

Короткий справочник по стеку и техническим ограничениям. Устройство —
[`architecture.md`](./architecture.md), API — [`api.md`](./api.md),
данные — [`data-model.md`](./data-model.md), поставка — [`packages.md`](./packages.md).

## Backend

- Python 3.12+ (локально проверено на 3.15), FastAPI, uvicorn.
- SQLAlchemy 2.0 + Alembic, SQLite (`sqlite:///./data/fretflow.db`). SQL в
  основном переносимый ради простого перехода на Postgres; исключение —
  `ORDER BY random()` в случайной выборке каталога.
- `mido` — разбор и запись MIDI: ядро генератора
  (`services/generator/core/render.py`), импорт пользовательских файлов
  (`midi_guard`, `imports`).
- `PyGuitarPro` (модуль `guitarpro`, LGPL-3.0) — запись `.gp5` для скачивания
  из карточки (`services/guitarpro.py`); тянет за собой `attrs`.
- Пароли: Argon2 (`argon2-cffi`, `argon2.PasswordHasher`).
- Сессии: серверные, идентификатор в httpOnly-cookie (`SameSite=Lax`), запись в
  БД с `expires_at`; срок — `session_ttl_days` (env-дефолт
  `FRETFLOW_SESSION_TTL_DAYS`, 30 дней; правится в админке).
  Просроченные строки не удаляются запросом (его транзакция откатилась бы),
  а сметаются при старте приложения (`services.accounts.purge_expired_sessions`).
- CSRF: `SameSite=Lax` + обязательный заголовок `X-Requested-With: fetch` для
  изменяющих запросов.
- Конфигурация: env (`FRETFLOW_*`) — источник дефолтов, путей и протокола;
  значения по умолчанию для dev — в `backend/app/core/config.py`, секреты — в
  `.env` (в git не попадает). Ключи из белого списка админки перекрываются
  таблицей `app_settings` ([`architecture.md`](./architecture.md)).
- Антиспам лайков — in-process sliding window (`core/rate_limit.py`): хаб
  работает одним процессом; при нескольких воркерах понадобится общий store.
- Боты-обходчики — пакет `scripts/bots/` на `httpx` + `faker` (dev-extra):
  отдельный процесс, только HTTP к запущенному хабу; фоновых задач и
  планировщика в API нет ([`bots.md`](./bots.md)).
- Лаунчер в трее — `scripts/tray.py` (обёртки `run-tray.cmd`/`run-tray.sh`):
  Tkinter-окно логов в отдельном потоке, логи только в памяти; Windows —
  WinAPI `Shell_NotifyIconW`, Linux — `pystray` + Pillow (extra `tray`) и
  системные `python3-gi`/`python3-tk` ([`packages.md`](./packages.md)).
- Тесты — `pytest` (`backend/tests/`). Схема тестовой БД строится не из
  моделей, а из миграций: один `alembic upgrade head` на прогон, между тестами
  удаляются строки; `test_schema_matches_the_migrations_after_upgrade`
  (`backend/tests/test_track_common_columns.py`) сверяет `Base.metadata` с
  мигрированной БД через `alembic.autogenerate.compare_metadata`.
- Прогон параллельный — `pytest-xdist`, `-n auto` (`scripts/check.py --jobs`):
  песочница (`test.db`, `data/`, `FRETFLOW_*`) создаётся в `conftest.py` на
  процесс, поэтому воркеры ничего не делят и изоляция тестов не меняется.
- Документация проверяется тем же прогоном (`backend/tests/test_doc_paths.py`):
  относительная markdown-ссылка или inline-путь с корнем репозитория
  (`backend/`, `docs/` и т. п.) должен вести на существующий файл;
  шаблоны, команды и артефакты (`backend/app/static/`, `*/dist/`, `data/`)
  пропускаются, отчёт — документ, строка и токен.

## Frontend

- Vue 3 (`<script setup lang="ts">`), Vue Router, Pinia, Vite, TypeScript;
  Node.js 20+ для сборки.
- i18n: `vue-i18n`, словари `src/locales/ru.json` и `en.json`; ни одна
  пользовательская строка не хардкодится в компонентах и не приходит с бэкенда
  готовым текстом (бэкенд отдаёт коды ошибок).
- Стили: обычный CSS с переменными (`--color-bg #080b10`,
  `--color-accent #8bf05f`), без UI-фреймворков; токены — единственный
  источник значений, файлы `src/styles/` идут от базы к раскладкам
  (см. [`ui.md`](./ui.md)); адаптивность от 360 px.
- Прослушивание MIDI в каталоге — `spessasynth_lib` (`WorkletSynthesizer` +
  `Sequencer`) с банком SoundFont хаба; движок подгружается динамически при
  первом нажатии «Прослушать», чтобы каталог не тянул worklet заранее.
- Тесты — `vitest` + `@vue/test-utils` в `happy-dom` (`frontend/tests/`,
  `npm run test`): логика формы генератора, импорт MIDI, сторы и чистые
  функции; компоненты не снапшотятся. Шаг входит в `scripts/check.py --fast`.
- E2E — `@playwright/test` в корне (`e2e/`, `playwright.config.ts`): живой хаб
  (FastAPI отдаёт собранную SPA и API на одном origin) и Chromium. Проверяются
  то, что юнит-тесты видят только через моки: гарды маршрутов, cookie-сессия
  после регистрации, переключение языка с сохранением, нативные страницы
  генератора, импорта и практики.
  Отдельная команда `npm run e2e`, в `./check.sh` не входит; поднимает сервер
  `scripts/run.py` на 8007 со свежей БД в `.e2e_tmp/` и с `--build`, то есть
  бандл SPA собирается перед каждым прогоном (иначе тесты проверяли бы
  `backend/app/static` от прошлой сборки).
- Сборка кладётся в `backend/app/static/` (не в git) и раздаётся FastAPI.
