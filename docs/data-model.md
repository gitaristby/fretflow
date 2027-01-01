# Данные и хранение

Схема БД и правила хранения файлов. HTTP API и маршруты SPA — [`api.md`](./api.md),
форматы выгрузок — [`exports.md`](./exports.md), контракты с пакетами —
[`contracts.md`](./contracts.md), сборка, банки и пути — [`packages.md`](./packages.md).

## Модель данных

```text
users     id, username, username_lower (unique, case-insensitive),
          email (unique), password_hash, role = 'user' | 'admin', created_at
          (роль не выдаётся через API и не назначается кодом: первого админа
          прописывают в БД вручную, `UPDATE users SET role='admin' WHERE
          username_lower='…'`)

sessions  id (случайный токен), user_id, created_at, expires_at

общие колонки треков (`models/track_common.py: TrackColumnsMixin`)
          id (uuid, PK, он же имя файла на диске),
          owner_id → users (ON DELETE CASCADE),
          title (meta, переименовывается),
          visibility = 'public' (трек в библиотеке) | 'draft'
          (предпросмотр генерации), notes_count, secs, bytes, created_at
          (bytes — размер MIDI-файла на диске, его суммирует квота)

tracks    id (uuid, PK), kind 'generated'|'imported' (CHECK ck_tracks_kind),
          общие колонки выше, config_hash (NULL у импортированных),
          import_hash (NULL у сгенерированных),
          UNIQUE(owner_id, config_hash), UNIQUE(owner_id, import_hash)

          Детали вида наследуются joined inheritance: `id` детали — это FK
          на `tracks.id` (ON DELETE CASCADE) и её PK.

generated_tracks  id → tracks (cascade), seed,
          bpm, key, mode, form, bars, strings, borrowed, n16,
          extra_instruments, total_bars, lo, hi, extra_instruments_json

imported_tracks   id → tracks (cascade), original_name, sha256,
          selection_json {include, display},
          display_index (голос для грифа в итоговом файле), source_voices,
          bpm (float — темп файла бывает дробным), time_signature

likes     id (PK), user_id → users, track_id → tracks (cascade), created_at,
          UNIQUE(user_id, track_id)

app_settings  key (PK, env-имя настройки: generation_max_per_hour, …),
              value (JSON-скаляр), updated_at, updated_by → users
              (ON DELETE SET NULL). Только изменённые админом ключи: нет
              строки — действует значение из env. Белый список, единицы и
              границы — services/app_settings.py, поэтому строка с чужим
              ключом или вне границ игнорируется при загрузке.

import_drafts  id (uuid, PK), owner_id → users, stem, original_name,
               sha256, bytes, state 'draft'|'used'|'expired', created_at

generation_events  id (PK), owner_id → users (cascade), created_at
          (журнал созданных треков: окна 1 час / 1 сутки для лимита
          генераций; чистится от записей старше суток при старте и при
          каждой записи. Строки треков историей быть не могут: предпросмотр
          заменяется следующей генерацией, а треки удаляются)
```

Источник схемы — ревизии в `backend/alembic/versions/` (`0001_initial`,
`0002_extra_instruments`, `0003_extra_instruments_choice`). Каждое изменение схемы — новая ревизия, применять её
надо через `alembic upgrade head`; данные сбрасываются, поэтому миграций
совместимости для старых файлов нет. Тесты поднимают БД через
`alembic upgrade head`, поэтому расхождение моделей и миграций ловится
`backend/tests/test_track_common_columns.py`
(`test_schema_matches_the_migrations_after_upgrade`), а не падением `./run.sh`
на существующей базе.

Решение по устройству таблиц: выбран **вариант A** — базовая
`tracks` + типизированные таблицы-детали (joined inheritance). Вариант B
(одна таблица с `data_json`) отклонён: фильтры каталога (`key`, `mode`, `bpm`,
`strings`) работают по индексируемым колонкам и размылись бы в JSON; «оставить
как есть» отклонено — union и две пары FK в `likes` дорожают с каждым новым
видом контента.

Правила:

- Базовая строка трека — одна (`tracks`), вид задаёт `kind`. Модель —
  joined inheritance: `Track` (`models/track.py`) с `polymorphic_on=kind`,
  `GeneratedTrack(Track)` и `ImportedTrack(Track)` только добавляют своё,
  `id` детали — PK и FK на `tracks.id` с `ON DELETE CASCADE`. `db.get(Track,
  id)` сразу отдаёт нужный класс, а `row.kind` — вид.
- Общие колонки объявлены один раз — `TrackColumnsMixin` в
  `backend/app/models/track_common.py`: `id, owner_id, title,
  visibility, notes_count, secs, created_at` и свойство `saved` (не
  `visibility='draft'`). URL скачивания здесь не живут: пути API собирает
  `TrackBaseOut` (`schemas/track.py`) из `id`, API — [`api.md`](./api.md).
  Миксин наследует
  только базовая модель, детали его колонок не повторяют, поэтому новое общее
  поле — одна правка (миграция всё равно нужна:
  `test_schema_matches_the_migrations_after_upgrade`).
  `bpm` в миксин не входит: у сгенерированного он `Integer`, у импортированного
  `Float`.
- Библиотека и профиль читают `tracks` без union
  (`services/tracks/reads.py: list_mine/find_any`); порядок — `created_at DESC,
  id DESC` (новые сверху, id разрывает ничьи). Пагинация — `limit` (1…100, по
  умолчанию 20) и `offset`, keyset-курсор не нужен.
- Каталог (`scope=catalog`) — отдельная случайная выборка только из
  сгенерированных треков с `visibility='public'`: фильтры по `key`, `mode`,
  диапазону `bpm` и набору `strings` (колонки `generated_tracks`, чтение —
  join с базовой), `ORDER BY random()`, `limit` по
  умолчанию 20. Страниц нет: `offset` всегда `0`, ненулевой — `400
  unsupported_offset`; SPA заменяет выборку кнопкой «Показать другие».
  `total` — число треков под фильтрами. Значения фильтров для UI отдаёт
  `GET /api/tracks/catalog/facets` (`DISTINCT` по публичным сгенерированным
  трекам), поэтому пустых вариантов в списках нет.
- `extra_instruments_json` (`generated_tracks`, Text) — JSON-список
  канонических ключей пула дополнительных дорожек в порядке MIDI
  (`["nylon_guitar", "nylon_guitar", "flute"]`), `server_default '[]'`
  для старых строк; в API (`GeneratedTrackOut.extra_instruments`) отдаётся
  разобранным списком, битый JSON даёт `[]`. Список пишется при генерации из
  `Score.accompaniments`, а не пересчитывается из seed на чтении, поэтому
  совпадает с сохранённым MIDI; базовые гитара и пианино в него не входят, а
  дополнительная дорожка с программой 0 или 25 входит как `piano` или
  `steel_guitar`. Копия `take` наследует колонку как все прочие.
- `extra_instruments` (`generated_tracks`, Text, nullable) — параметр запроса
  из prefill-ссылки и `config_hash`: JSON-список выбранных ключей или `NULL`
  для авто-режима (у старых строк `NULL` = авто); `[]` — ручной выбор «только
  база». Не путать с `extra_instruments_json`: та колонка — фактически
  построенные дорожки (в авто-режиме их 2–4, в ручном — ровно выбранные). В
  API она отдаётся как `extra_instruments_selected`. Копия `take` наследует
  обе колонки.
- Параметры генератора хранятся только колонками `generated_tracks`: они
  обслуживают карточку, prefill-ссылку и `config_hash`, который
  считается из тех же колонок. Отдельного JSON-снимка параметров нет. Набор полей задаёт
  белый список генератора: сейчас это `bpm, key, mode, form, bars, strings,
  borrowed, n16, extra_instruments, seed`; новая настройка генератора добавляется колонкой с
  миграцией. Колонка `seed` — `INTEGER` (знаковое 64-битное), а в JSON API и
  она сама, и `TrackGenerateIn.seed` — десятичная строка: `2^63−1` больше,
  чем точный `Number` в браузере.
- `TrackOut` — дискриминированный union по `kind`: `"generated"` отдаёт
  параметры генератора, `"imported"` — сводку под ключом `import`
  (`original_name`, `source_voices`, `included_voices`, `display_index`,
  `time_signature`). В Python поле называется `import_info` (ключевое слово) и
  сериализуется алиасом. Собирается оно в `ImportedTrackOut`
  (`schemas/track.py`) из колонок и `selection_json`: `included_voices` —
  число голосов в сохранённом выборе, поэтому второй колонки, которая могла бы
  разойтись с ним, нет; повреждённый JSON даёт `included_voices: 0`, а не
  ошибку ответа. Модель JSON не разбирает. `kind` берётся из базовой строки,
  поэтому один и тот же id не может быть двумя видами сразу.
- У обоих видов есть социальные поля `likes_count` (публичный агрегат) и
  `liked` (лайкнул ли текущий зритель; у анонима всегда `false`). Счётчик
  считается `COUNT` по `likes`, без денормализованной колонки.
- `display_index` — позиция голоса для грифа в итоговом файле, считая
  дирижёрскую дорожку за 0. Сборка держит один `program_change` на голос и
  ставит его первым (контракт B), поэтому странице практики достаётся
  `display_index - 1`.
- `likes` — единственная социальная таблица: один `track_id` → `tracks`
  (`ON DELETE CASCADE`) и `UNIQUE(user_id, track_id)`. Третий вид контента
  получит деталь и ленту без новых колонок здесь. Лайк ставится и снимается
  через API, счётчик и сердце показываются на карточке; вкладка
  «Понравившиеся» читает те же строки (`scope=liked`) и сортирует по
  `likes.created_at`, а не по времени трека.
- Лента событий профиля — не таблица, а read-model: «создал» — строки
  `tracks` владельца, «лайкнул» — его строки `likes` с JOIN на `tracks`.
  Отсюда бесплатно выполняется правило «удалили трек —
  исчезли его события»: удаление строки каскадит лайки, а сами события читаются
  из тех же таблиц. Снятый лайк тоже убирает запись «лайкнул» — лента
  показывает текущее состояние, истории снятых действий нет. Порядок — по
  времени события (`created_at` трека для создания, `likes.created_at` для
  лайка), новые сверху.
- `config_hash` = sha256 от нормализованных параметров + seed. Повторная
  генерация тех же параметров тем же пользователем не создаёт дубль, а
  возвращает существующий трек; `bpm` входит в хэш (два темпа — два трека,
  байты различаются только `set_tempo`). Ключ дедупликации лежит в `tracks` рядом с
  `owner_id`: правило — `UNIQUE(owner_id, hash)`, а SQLite не может поставить
  такой constraint через две таблицы; у другой стороны колонка `NULL`, а NULL
  в unique не конфликтуют. Тот же ключ вместе с `UNIQUE(owner_id,
  config_hash)` делает идемпотентной кнопку «Забрать»: копия чужого трека —
  обычная строка этого же вида со своим владельцем и названием.
- `bpm` — темп файла: сгенерированный MIDI записан в `bpm` трека (целое),
  `secs` считается по нему же. У импортированных `bpm` — темп файла (float).
  Файл отдаётся как хранится, без подстановки ([`exports.md`](./exports.md)).
- MIDI-файл трека: `data/midi/{id}.mid` — плоское хранилище, имя которого
  равно id строки (`services/storage.py`). Файл принадлежит строке: копия
  («Забрать», импорт) получает свой файл, удаление трека удаляет и файл, в том
  числе при каскадном удалении пользователя (`after_delete` регистрируется
  импортом `services/storage.py`). Путь строится только из UUID, а
  внешний ввод в него не попадает. Ошибка `unlink` пишется в лог: строка уже
  удалена, и превращать это в `500` незачем. Отдельной чистки-скрипта нет.
- Генерация пишет **предпросмотр**: обычная строка `tracks` +
  `generated_tracks` и файл на диске, но `visibility='draft'`. Значения
  видимости — `models/visibility.py`: `public` (в библиотеке; каталог, лента,
  `scope=mine`, `tracks_count` читают только его) и `draft` (только владельцу;
  чужие запросы получают `404`). Предпросмотр не социальный: лайк и `take`
  его отказываются, а `POST /api/tracks/{id}/save` меняет `visibility` на
  `public` и ставит `created_at` на момент сохранения — файл остаётся тем же.
  Хранится только последний черновик пользователя: следующая генерация
  удаляет прежний (`services/tracks/previews.py:discard_drafts`), а несохранённые
  старше `DRAFT_TTL` (3 часа) сметаются с файлами при старте
  (`cleanup_drafts`, как у черновиков импорта). Поэтому миграции под это
  поведение не нужно: значение живёт в уже существующей колонке.
- `title` по умолчанию — `{тональность} - {форма} - {темп}`, где тональность уже
  с суффиксом лада: `Am - aa - 96 BPM`. Переименование файл не трогает.
- Импортированный трек — публичная строка `tracks` (`kind='imported'`) и
  деталь `imported_tracks`; файл содержит
  только выбранные голоса (один MIDI-трек на голос), имя — исходное имя файла
  без расширения. Черновик загрузки в библиотеку не попадает: файл живёт 24 ч,
  строка `import_drafts` — 7 дней (лимит загрузок не сбрасывается отменой).
- Настройки тренажёра `{volume, labelMode, showChords}` хранятся в браузере
  (`localStorage`, [`ui.md`](./ui.md)); таблицы `trainer_settings` в схеме нет.
  Остальные настройки тренажёра (`speed`, `ramp`, `muted`, `melodyMuted`,
  `metronomeMode`) сессионные и не сохраняются.

