# AGENTS.md — FretFlow Hub

Хаб FretFlow: социальная и веб-обвязка, процедурный MIDI-генератор в бэкенде
(`backend/app/services/generator/`) и импорт MIDI. В хабе — пользователи и
сессии, библиотека сгенерированных и импортированных треков, SoundFonts, JSON
API; генератор, импорт и практика — нативные страницы SPA.

## Карта документации

Один факт живёт в одном файле; остальные документы ссылаются на него, а не
пересказывают.

| Что нужно | Где читать |
|---|---|
| Продуктовые решения, дорожная карта, открытые вопросы | [`docs/product.md`](./docs/product.md) |
| Компоненты хаба, модули, потоки данных | [`docs/architecture.md`](./docs/architecture.md) |
| Дерево каталогов и назначение файлов | [`docs/repo-map.md`](./docs/repo-map.md) |
| Контракт B (A, C, D и E сняты): трек на странице практики, совместимость | [`docs/contracts.md`](./docs/contracts.md) |
| Статика SPA, проверки, SoundFonts | [`docs/packages.md`](./docs/packages.md) |
| Генератор (ядро в бэкенде): слои, музыка, MIDI, ловушки, проверки | [`docs/generator/architecture.md`](./docs/generator/architecture.md) (рядом `music.md`, `midi.md`, `pitfalls.md`, `checks.md`) |
| Таблицы БД, хранение MIDI | [`docs/data-model.md`](./docs/data-model.md) |
| HTTP API, коды ошибок, маршруты SPA | [`docs/api.md`](./docs/api.md) |
| Форматы выгрузок: MIDI, MusicXML, `.gp5`, раскладка, имя файла, банк прослушивания | [`docs/exports.md`](./docs/exports.md) |
| Интерфейс: дизайн-система, карточки, плеер, адаптивность | [`docs/ui.md`](./docs/ui.md) |
| Dev-рой: действия, статусы, логи, env | [`docs/bots.md`](./docs/bots.md) |
| Стек и технические ограничения | [`docs/stack.md`](./docs/stack.md) |
| История работ: дата, новое сверху | [`docs/changelog.md`](./docs/changelog.md) |
| Свёрнутая история: вехи по одной строке | [`docs/history.md`](./docs/history.md) |
| Быстрый старт для человека | [`README.md`](./README.md) |
| Банки SoundFont: источники, лицензия, хэши | [`docs/soundfonts.md`](./docs/soundfonts.md) |
| Активные задания (если есть) | `docs/00-task-*.md`, `docs/01-task-*.md`… |

Правило обновления: меняете поведение — `architecture.md`; протокол —
`contracts.md`; установку/сборку/путь пакета — `packages.md`; схему БД —
`data-model.md`; API — `api.md`; формат выгрузки или имя файла — `exports.md`;
интерфейс — `ui.md`; статус — `product.md` и запись в `changelog.md`. Нужный файл правится в том же коммите, что и код. `AGENTS.md` не разрастается: только
правила, нужные в каждой сессии.

Стек коротко: Python 3.12+, FastAPI, SQLAlchemy 2.0, SQLite; Vue 3 + TypeScript +
Vite; i18n RU/EN. Подробности — [`docs/stack.md`](./docs/stack.md).

## Точки входа

С чего начинать задачу — по строке на область, чтобы не читать файлы целиком:

- сборка API и список роутеров — `backend/app/main.py`, `backend/app/api/`;
- env и настройки — `backend/app/core/config.py` (сверять с `.env.example`);
- строки треков и схема — `backend/app/models/track.py`, `backend/app/models/track_common.py`, ревизии `backend/alembic/versions/`;
- генерация, хранение, лента, лимиты — `backend/app/services/generator/` (ядро — `core/`, белый список — `registry.py`, запуск — `run.py`), `backend/app/services/storage.py`, `backend/app/services/tracks/`, `backend/app/services/feed.py`, `backend/app/services/limits/`;
- импорт MIDI — `backend/app/services/imports/`, `backend/app/api/imports.py`, `frontend/src/views/ImportView.vue`, `frontend/src/importer/`;
- клиент и типы SPA — `frontend/src/api/client.ts`, `frontend/src/api/types.ts`;
- состояние и страницы — `frontend/src/stores/`, `frontend/src/views/`;
- тексты UI — `frontend/src/locales/ru.json` и `frontend/src/locales/en.json` (правятся вместе);
- запуск и проверки — `scripts/run.py`, `scripts/check.py`.

Скелет любого поддерева вместо чтения файлов целиком — `python scripts/outline.py <путь>`
([`README.md`](./README.md)); приёмы навигации — `.agents/skills/fretflow-orientation/`.

## Границы слоёв

Репозиторий один: хаб в корне (`backend/`, `frontend/`, `scripts/`, `docs/`).

- Отдельных встроенных сборок нет: импорт, форма генератора и практика —
  нативные страницы SPA; общий для них код лежит в `frontend/src/`.
- Границы слоёв держит корневой `npm run lint` (`eslint.config.js`).
- Поставка и раздача статики — [`docs/packages.md`](./docs/packages.md);
  `dist/`, `node_modules/`, `generated/`, `__pycache__/` в git не попадают.

## Файлы заданий

- Постановка задачи для новой сессии — `docs/task-*.md` в корневом `docs/`.
  Новая сессия открывается в каталоге задачи.
- Несколько задач, выстроенных в очередь, нумеруются префиксом в порядке
  выполнения: `docs/00-task-<тема>.md`, `docs/01-task-<тема>.md`… Номер — это
  порядок работы (следующая зависит от предыдущей), а не приоритет: каждая
  задача по-прежнему самодостаточна, а в шапке указано, от чего она зависит.
- Один файл — одна проверяемая задача; пока идёт работа, файл поддерживается
  актуальным (статус, решения, чек-лист).
- **Коммит — только с согласия пользователя.** Без явной просьбы («закоммить»,
  «сделай коммит») агент не коммитит и не пушит: правки остаются в рабочем
  дереве.
- **Результат обязательно коммитится.** Когда пользователь просит коммит,
  работа не считается сделанной, пока правки не закоммичены: история git —
  место хранения итога.
- **После выполнения файл задания удаляется в том же коммите.** В `docs/` не
  остаётся выполненных `NN-task-*.md`/`task-*.md`; итог живёт в git и
  [`docs/changelog.md`](./docs/changelog.md).

## Конвенции

Код:

- документация — **русский**; пользовательские тексты — русский и английский
  сразу: ни одной строки вне словаря локалей (`src/locales/*`), включая
  подписи, `title`/`aria-label`, тосты, предупреждения и сервисные сообщения;
  новая строка добавляется в RU и EN в одном коммите;
- комментарии в коде — **английский**; имена — английские;
- JS/TS/Vue: 2 пробела, двойные кавычки, точка с запятой, `const`/`let`;
- Python: PEP 8, 4 пробела, аннотации типов, двойные кавычки;
- валидация параметров — на бэкенде (белый список), фронтенд дублирует только UX;
- все изменяющие запросы идут через `api/`-клиент с заголовком `X-Requested-With: fetch`;
- `.env`, `data/`, `node_modules/`, `frontend/dist/`, `backend/app/static/` —
  в `.gitignore`; в репозитории только исходники и миграции.

Документация:

- статус описывается явно: «реализовано», «планируется», «устарело»; не
  выдавайте план за работающий код;
- команды и пути должны запускаться из корня репозитория как написаны;
- env-переменные сверяются с `backend/app/core/config.py` и `.env.example`;
- API/протокол (маршруты, поля, коды) — только в `api.md`/`contracts.md`,
  в остальных местах — ссылка.

## Журнал изменений

- Новая запись: `## YYYY-MM-DD — <что изменилось>` и 1–5 строк «что и
  почему» (причину — только если она неочевидна из кода).
- Запись входит в тот же коммит, что и изменение; отдельный
  `docs: changelog …` коммит не создаётся. Хэш в заголовке не нужен: полная
  история — `git log`.
- Новое сверху. Устаревшие записи разрешено удалять, оставляя вехи.

## Команды

Установка, запуск (`./run.sh`, `run.cmd`), проверки (`./check.sh`, `check.cmd`),
ручная установка, сборки и переменные окружения — в [`README.md`](./README.md).
Здесь только правило: `uvicorn --reload` не используем — на Windows его релоадер зависает и сервер
продолжает отдавать устаревший код; autoreload делает `scripts/run.py` (причина
в его docstring). После любой правки `frontend/` собираем SPA
(`cd frontend && npm run build`, либо `./check.sh`): хаб отдаёт готовый
`backend/app/static`, и без сборки правки не видны.
