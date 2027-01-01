# FretFlow

Хаб FretFlow — социальная и веб-обвязка с процедурным MIDI-генератором (его
ядро — часть бэкенда: `backend/app/services/generator/core/`), импортом MIDI и
практикой; все три — нативные страницы SPA, отдельных сборок нет. Хаб хранит
пользователей, сессии, сгенерированные и импортированные треки и SoundFonts.

Один репозиторий: хаб в корне, API и SPA.
Раскладка, статика SPA и SoundFonts — [`docs/packages.md`](./docs/packages.md).

Сейчас работают: регистрация/вход, генератор с нативной веб-формой и
предпросмотром, который сохраняется в библиотеку, каталог сгенерированных
треков с фильтрами, прослушиванием с перемоткой и кнопкой «Забрать» (копия
трека в свою библиотеку), библиотека, переименование/удаление/скачивание
MIDI, MusicXML и Guitar Pro, лайки со счётчиком на карточке, вкладка
«Понравившиеся» в библиотеке, импорт своих MIDI, практика на странице хаба с
сохранением настроек, публичные профили с лентой событий и SoundFont-банки
([`docs/product.md`](./docs/product.md)).

Документация: [`AGENTS.md`](./AGENTS.md) — правила и карта файлов;
[`docs/architecture.md`](./docs/architecture.md) — устройство и потоки;
[`docs/api.md`](./docs/api.md) — HTTP API и маршруты;
[`docs/exports.md`](./docs/exports.md) — форматы выгрузок и имя файла;
[`docs/ui.md`](./docs/ui.md) — дизайн-система и плеер;
[`docs/contracts.md`](./docs/contracts.md) — контракт B (A, C, D и E сняты);
[`docs/generator/architecture.md`](./docs/generator/architecture.md) — устройство генератора;
[`docs/packages.md`](./docs/packages.md) — общий пакет, статика и SoundFonts;
[`docs/data-model.md`](./docs/data-model.md) — БД и хранение MIDI;
[`docs/bots.md`](./docs/bots.md) — dev-рой;
[`docs/product.md`](./docs/product.md) — решения и дорожная карта;
[`docs/stack.md`](./docs/stack.md) — стек;
[`docs/changelog.md`](./docs/changelog.md) — свежая история;
[`docs/history.md`](./docs/history.md) — свёрнутая история (вехи).

## Требования

- Python 3.12+ и `pip`;
- Node.js 20+ и npm (проверено на Node 22);
- для E2E-прогона — Chromium из Playwright: `npx playwright install chromium`
  один раз после `npm ci` в корне.

## Быстрый старт

`./run.sh` (Windows: `run.cmd`) — одна команда для всего хаба: создаёт `.env` из
`.env.example`, применяет миграции, собирает SPA при необходимости и запускает
API + статику на <http://127.0.0.1:8000>.

```bash
./run.sh                 # API + SPA на :8000, autoreload
./run.sh --dev           # API :8000 + Vite dev server :5173
./run.sh --api-only      # только JSON API
./run.sh --no-reload     # один процесс без autoreload
./run.sh --build         # принудительно пересобрать SPA
./run.sh --help          # --host, --port, --no-install, --no-migrate
```

Autoreload делает сам `scripts/run.py`: он следит за `.py`-файлами в `backend/` и
перезапускает API. `uvicorn --reload` намеренно не используется — на Windows его
релоадер зависает и оставляет старый сервер отдавать устаревший код (подробности
в docstring скрипта).

### Запуск с иконкой в трее

`run-tray.cmd` (Windows) и `./run-tray.sh` (Linux) запускают тот же
`scripts/run.py`, но без консольного окна: сервер уходит иконкой в системный
трей, логи хранятся только в памяти, двойной клик по иконке открывает окно
логов (текст можно выделять и копировать). В меню иконки — открыть в браузере, перезапустить сервер и выход
(останавливает сервер). Аргументы пробрасываются в `scripts/run.py`
(`run-tray.cmd --port 8001`).

```bash
pip install -e "./backend[dev,tray]"   # extra tray нужен на Linux
```

На Windows сторонние пакеты не нужны (трей на WinAPI и встроенном Tkinter). На
Linux нужны `pystray` + `Pillow` (extra `tray`), системные `python3-tk`,
`python3-gi` и поддержка индикатора трея в рабочем столе (в GNOME — расширение
AppIndicator); без них лаунчер покажет сообщение с подсказкой. На Linux левая
кнопка открывает меню, поэтому «Показать / скрыть логи» — пункт меню; на Windows
логи открываются двойным кликом по иконке.

## Ручная установка и запуск

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate

pip install -e "./backend[dev]"
cp .env.example .env

# из корня репозитория: относительные пути считаются от cwd
alembic -c backend/alembic.ini upgrade head
```

Бэкенд и фронтенд по отдельности:

```bash
# API на :8000 с autoreload (обёртка сама ставит и мигрирует)
./run.sh --api-only

# SPA на :5173; Vite проксирует /api
cd frontend && npm install && npm run dev
```

`/soundfont` Vite не проксирует: в `--dev` банки доступны только на порту API
(:8000). Это известное ограничение dev-режима, не боевой сборки.

## Проверки

`./check.sh` (Windows: `check.cmd`) прогоняет всё из корня: формат Python
(`ruff check` + `ruff format --check`), границы импортов JS (`eslint`), pytest
бэкенда (включая инварианты генератора `backend/tests/generator/`), свежесть
констант, типы и тесты SPA (включая логику формы генератора и импорт MIDI) и
сборку SPA. Останавливается на первой ошибке; тот же скрипт запускает CI
(`.github/workflows/checks.yml`).

```bash
./check.sh               # всё
./check.sh --fast        # без сборки: линт, pytest, константы, типы и тесты SPA
./check.sh --install     # сначала npm ci в корне и в frontend
./check.sh --jobs 1      # pytest хаба последовательно (по умолчанию -n auto)
```

## Сборка SPA

Хаб отдаёт собранный бандл из `backend/app/static`; отдельной страницы или
сборки импортёра нет.

| Что | Команда | Артефакт по умолчанию |
|---|---|---|
| SPA хаба | `cd frontend && npm run build` | `backend/app/static` |

Корневой `npm ci` ставит инструменты линта и e2e (eslint, Playwright); `frontend`
остаётся автономным npm-проектом со своими `node_modules` и `package-lock.json`.

Статика SPA, env-переменные и SoundFonts — [`docs/packages.md`](./docs/packages.md).

## SoundFont

Хаб — единственный источник банков для импорта, практики и плеера; бинарники в git не
лежат. Полные банки лежат библиотекой в `data/soundfonts/banks/`, звучит один —
его выбирает `FRETFLOW_SOUNDFONT_BANK` (дефолт `ChaosBank.sf2`). Один раз после
клонирования:

```bash
python scripts/fetch_soundfonts.py              # оба закреплённых банка, сверка размера и SHA-256
python scripts/fetch_soundfonts.py --only chaos # только 12 MB (CC0) — этого достаточно
```

Из выбранного файла сервер сам собирает обрезанную версию для сгенерированных
треков; импортированные файлы получают банк целиком. Любой другой
полный GM-банк можно просто положить в `banks/` и назвать его в настройке.
Правила раздачи (какие треки получают `full`, какие `gen`) —
[`docs/soundfonts.md`](./docs/soundfonts.md), env и монтирование —
[`docs/packages.md`](./docs/packages.md).

## Обслуживание данных

MIDI-файл принадлежит строке трека: `data/midi/{id}.mid` создаётся при
генерации или импорте и удаляется вместе с треком, отдельной чистки не нужно.
Схема БД ставится ревизиями Alembic (`alembic -c backend/alembic.ini upgrade
head`; голова — `0003_extra_instruments_choice`, цепочка —
[`docs/data-model.md`](./docs/data-model.md)). Старые `data/fretflow.db`
и `data/midi/*` не переносятся: если ревизия меняет формат данных, удалите их
и запустите хаб заново.

Базу, которая существовала до появления `tracks.bytes`, один раз чинит скрипт
(идемпотентный, коммитит сам):

```bash
python scripts/backfill_track_bytes.py            # размеры из data/midi/{id}.mid
python scripts/backfill_track_bytes.py --dry-run  # только отчёт, без записи
```

## Настройки

Все переменные — с префиксом `FRETFLOW_`; значения по умолчанию рассчитаны на
dev. Полный список с комментариями — в [`.env.example`](./.env.example);
назначение путей, сборок и банков — в [`docs/packages.md`](./docs/packages.md).

## Боты-обходчики

Отдельный процесс, который наполняет живой хаб: аккаунты раз в 5–15 секунд
генерируют треки и ставят лайки. Общение — только HTTP API, поэтому проверяется
ровно то, что видит SPA.

```bash
./run.sh --api-only                       # терминал 1
python -m scripts.bots                    # терминал 2; Ctrl+C — стоп
python -m scripts.bots --once --count 5   # одна попытка на бота, exit 1 при ошибке
python -m scripts.bots.purge --dry-run    # отчёт, затем --yes — удалить всё
```

Действия, логи, env, флаги и удаление роя — [`docs/bots.md`](./docs/bots.md).

## Навигация по коду

Файлы читаются не целиком, а по скелету: `scripts/outline.py` печатает классы,
функции, методы и FastAPI-роуты с номерами строк. Python парсится через `ast`
(сигнатуры, декораторы и вложенность точные), TypeScript/JavaScript/Vue —
регулярными выражениями, у Vue — только блок `<script>`.

```bash
python scripts/outline.py                            # весь репозиторий
python scripts/outline.py backend/app                # поддерево или файл
python scripts/outline.py backend/app/api -g like    # только имена по regex
python scripts/outline.py frontend/src/stores/player.ts
```

Строка вывода — адрес для чтения: `   42  def load(...)` значит, что тело
начинается с 42-й строки, и его можно читать окном, а не файлом. Размер
скелета — `python scripts/outline.py backend/app | wc -l`. `data/`, `dist/`,
`node_modules/`, `generated/` и `__pycache__/` пропускаются, тесты — нет.

Точки входа по областям (первые файлы любой задачи) — раздел «Точки входа» в
[`AGENTS.md`](./AGENTS.md). Тот же рецепт для сессии pi оформлен скиллом
`.agents/skills/fretflow-orientation/`: в системный промпт попадает только его
описание, текст читается по требованию.

## Тесты и проверки

```bash
cd backend
../.venv/Scripts/python -m pytest        # Linux/macOS: ../.venv/bin/python -m pytest

cd ../frontend
npm run test                             # vitest: форма генератора, импорт, сторы
npm run build                            # vue-tsc --noEmit + vite build
```

Тесты подменяют `FRETFLOW_DB_URL` и `FRETFLOW_DATA_DIR` на временный каталог и
не трогают боевые `data/`; схема тестовой БД строится через
`alembic upgrade head`.

### E2E-прогон браузером

`npm run e2e` из корня поднимает настоящий хаб и прогоняет его в Chromium.
Сервер — `scripts/run.py` на порту 8007 (API и собранная SPA на одном
origin), БД и `data/` — свежие, в `.e2e_tmp/run-<метка>/` (каталог в
`.gitignore`, база создаётся миграциями при старте). Тесты лежат в `e2e/`,
настройки — `playwright.config.ts`; первый прогон на новой машине требует
скачанного браузера (`npx playwright install chromium`).

Бандл SPA прогон собирает сам (`scripts/run.py --build`): иначе тесты гоняли бы
`backend/app/static` от прошлой сборки и проходили бы на коде, которого уже
нет.

В `./check.sh` шаг не входит: прогон браузера медленнее линта и Python-тестов и
запускается отдельно. CI вызывает его своим шагом (`.github/workflows/checks.yml`).

```bash
npm run e2e                      # весь набор
npx playwright test e2e/shell.e2e.ts   # один файл
npx playwright test --ui         # отладка с таймлайном
```
