# Пакеты и общие ассеты

Раскладка репозитория, проверки и раздача статики.
Поведенческие интерфейсы — [`contracts.md`](./contracts.md), устройство и
потоки — [`architecture.md`](./architecture.md).

## Раскладка

```text
fretflow/                     хаб: backend/, frontend/, scripts/, docs/
  package.json                только инструменты линта (eslint, playwright)
```

Хаб живёт в корне и владеет API, БД, хранилищем, ядром генератора
(`backend/app/services/generator/core/`) и всеми страницами SPA — генератором,
импортом MIDI и практикой. Отдельных встроенных сборок нет.

## Общие правила

- Один репозиторий, один коммит на сквозную правку: изменение поведения и его
  потребителей оформляется вместе.
- Весь пользовательский интерфейс — одна SPA: сборка `cd frontend && npm run
  build` пишет бандл в `backend/app/static`, хаб отдаёт его сам. Рантайм хаба
  ничего не собирает.
- Общий прогон проверок — `./check.sh` (`scripts/check.py`): линт, pytest
  (включая инварианты генератора), константы формы, типы и тесты SPA (включая
  импорт) и сборка SPA.
- Артефакты (`dist/`, `node_modules/`, `build/`, `generated/`, `__pycache__/`)
  в git не попадают: корневой `.gitignore` их дополняет.

## Общий код страниц SPA

- Все страницы SPA — генератор, импорт MIDI, практика и хаб — одна сборка, поэтому
  общий код лежит прямо в `frontend/src/` и не выносится в отдельный пакет:
  язык и его нормализация — `locales/index.ts`, загрузка worklet-процессора и
  банка SoundFont — `audio/soundfont.ts`, дизайн-токены, сброс и контролы —
  `styles/tokens.css`, `styles/base.css` и `styles/primitives.css`
  ([`ui.md`](./ui.md)).
- `spessasynth_lib` и `@tonejs/midi` — зависимости `frontend`. Приложение
  передаёт в `audio/soundfont.ts` класс synth и URL worklet, собранный Vite
  (`?url`), а модуль делает `addModule`, ждёт `isReady`, качает банк с общим
  fetch-кэшем и копирует буфер перед `addSoundBank`.
- Установка: `npm ci` в корне (только eslint и playwright) и в `frontend`;
  `./check.sh --install` делает это сам.

## Линтер и границы импортов

Границы слоёв держатся не только на договорённости: импорт внутренностей
ловится линтером.

- Python — корневой `ruff.toml`: включены только `F` и `E9`, стилевые правила
  не выбраны, а форматирование обязательно — `ruff format --check` (настройки
  ruff по умолчанию, 88 колонок) запускается в том же шаге `scripts/check.py`
  сразу после `ruff check`, то есть и в `./check.sh`, и в CI.
  Переформатировать точечно: `ruff format <файл>` из корня.
- JavaScript — корневой `package.json` (`private`, devDependencies `eslint`,
  `@typescript-eslint/parser`, `vue-eslint-parser`, скрипт `npm run lint`) и
  один `eslint.config.js` (flat). Плагинов нет. Проверяются `.js`, `.mjs`,
  `.cjs`, `.ts` и `.vue` — для TypeScript и `<script lang="ts">` подключены
  парсеры.
- Подавления (`# noqa`, `eslint-disable-next-line`) — только с причиной в
  комментарии, чтобы каждое было видно в диффе.
- Запуск: `npm run lint` и `ruff check .` вручную либо `./check.sh` — шаг
  `lint` идёт первым, до pytest и сборок, и входит в `--fast`. CI ставит
  `ruff` вместе с `backend[dev]` и `eslint` корневым `npm ci`, затем вызывает
  `scripts/check.py`.

## Раздача статики SPA

- `mount_spa(app)` в `app/static_site.py` отдаёт собранный бандл из
  `backend/app/static` и подменяет неизвестные клиентские пути на `index.html`.
  Нет `index.html` — SPA не раздаётся, JSON API продолжает работать.
- `reserved_prefixes()` = `("api", "soundfont")`: catch-all SPA не отвечает
  HTML-ом на API и банки. Все страницы — часть SPA.
- SPA отдаётся с явными заголовками (`cache_control_for` в
  `app/static_site.py`): входной документ (`/`, `index.html`) —
  `Cache-Control: no-cache`, то есть браузер обязан ревалидировать его, а ETag
  отвечает `304`, пока файл не менялся; файлы из `assets/` с контент-хэшем —
  `public, max-age=31536000, immutable`: после пересборки старый `index.html`
  не переиспользуется и не ссылается на удалённые ассеты.
- `scripts/run.py` при запуске готовит `.env`, миграции и банк SoundFont; в
  `--dev` он поднимает API и Vite dev-сервер SPA, который проксирует `/api`.
  `/soundfont` не проксируется: в dev-режиме банки доступны только на порту
  API. `run.cmd`/`run.sh` — тонкие обёртки над `scripts/run.py`; оба запускают
  всё из корня репозитория, чтобы относительные пути оставались валидными.
  `run-tray.cmd`/`run-tray.sh` запускают `scripts/tray.py` — тот же
  `scripts/run.py` без консольного окна, с иконкой в трее и окном логов
  (логи только в памяти); Linux-бэкенду нужен extra `tray` (`pystray`,
  `Pillow`) и системные `python3-gi`/`python3-tk`, Windows обходится WinAPI и
  встроенным Tkinter.
- Инварианты статики — `backend/tests/test_static_site.py` (API не перехвачен
  SPA, маршруты SPA отдают документ с `no-cache`, заголовки ассетов).

## Генератор (часть бэкенда)

- Ядро генератора лежит в `backend/app/services/generator/core/`, белый
  список параметров — `services/generator/registry.py`, запуск —
  `services/generator/run.py`.
- Устройство ядра и правила — [`generator/architecture.md`](./generator/architecture.md)
  (рядом `music.md`, `midi.md`, `pitfalls.md`, `checks.md`).
- Зависимость — `mido` (объявлена в `backend/pyproject.toml`).
- Инварианты генератора — `backend/tests/generator/` (входят в общий прогон
  `pytest backend/tests`); обновить эталоны:
  `MELODYGEN_UPDATE_GOLDEN=1 pytest backend/tests/generator`.
- Новый параметр — запись в `PARAM_SPEC` белого списка плюс колонка
  `generated_tracks` с миграцией и поле формы; правки в `core` — без
  отдельной упаковки.
- Форма генератора — страница SPA `/generator`
  (`frontend/src/components/generator/GeneratorForm.vue`,
  `frontend/src/generator/`). Домены формы
  (`frontend/src/generator/constants.generated.ts`) генерируются из ядра:
  `python scripts/export_ui_constants.py`; проверка свежести входит в
  `scripts/check.py`. Подписи — общие локали SPA, тесты формы —
  `frontend/tests/generator/` (`npm run test` в `frontend`).

## SoundFonts (общие ассеты)

Поставка и раздача; устройство библиотеки, правила `full`/`gen`, сборка
производной и лицензии — [`soundfonts.md`](./soundfonts.md).

- Переменные: `FRETFLOW_SOUNDFONT_DIR` (по умолчанию `data/soundfonts/`,
  внутри `banks/` и `derived/`) и `FRETFLOW_SOUNDFONT_BANK` (env-дефолт
  настройки `soundfont_bank`; ключ правится в админке, раздел «Общие»).
- В git бинарников нет; провижининг закреплённых банков —
  `scripts/fetch_soundfonts.py` (`--only chaos|magic`, `--from <path|url>`,
  `--out`, `--force`, сверка размера и SHA-256), остальные файлы кладутся в
  `banks/` вручную.
- Раздача — `/soundfont/{name}-{sha8}.sf2` (`full`/`gen`) с
  `Cache-Control: immutable` (`backend/app/api/soundfonts.py`), выбор имени по
  содержимому — `services/soundfonts.bank_url_for`; потребители —
  [`exports.md`](./exports.md#банк-прослушивания).
