# HTTP API и маршруты SPA

Эндпоинты хаба, общие правила ответов и маршруты SPA. Схема БД, хранение MIDI и
правила данных — [`data-model.md`](./data-model.md); контракты с пакетами —
[`contracts.md`](./contracts.md); форматы выгрузок — [`exports.md`](./exports.md).

## API (реализовано)

```text
POST   /api/auth/register      {username, email, password} → пользователь + cookie
POST   /api/auth/login         {login, password} → cookie; login = e-mail или username
POST   /api/auth/logout; GET   /api/auth/me

POST   /api/tracks             {параметры генератора} → TrackOut: 201 новый
                               предпросмотр, 200 уже существующий
GET    /api/tracks             ?scope=mine&limit=&offset= → TrackPage
GET    /api/tracks             ?scope=liked&limit=&offset= → TrackPage
GET    /api/tracks             ?scope=catalog&key=&mode=&bpm_min=&bpm_max=
                               &strings=&limit= → TrackPage (случайные 20)
GET    /api/tracks/catalog/facets → {keys, modes, strings} публичного каталога
GET    /api/tracks/{id}        → TrackOut; `liked` — для текущего зрителя
PATCH  /api/tracks/{id}        {title}, только владелец (и у предпросмотра)
DELETE /api/tracks/{id}        только владелец; гаснет и MIDI-файл (204)
POST   /api/tracks/{id}/save   предпросмотр владельца → TrackOut (200, saved)
GET    /api/tracks/{id}/midi   application/octet-stream; сохранённый файл как есть
                               (источник для страницы практики)
GET    /api/tracks/{id}/midi/download  application/octet-stream, attachment;
                               пользовательская выгрузка с очищенным именем дорожки
GET    /api/tracks/{id}/musicxml  application/vnd.recordare.musicxml+xml
GET    /api/tracks/{id}/gp     application/x-guitar-pro
GET    /api/tracks/{id}/layout → JSON раскладки по грифу для страницы практики
POST   /api/tracks/{id}/take   копия публичного трека → TrackOut (201 | 200)
POST   /api/tracks/{id}/like   → {liked, likes_count}; 201 новый, 200 повторный
DELETE /api/tracks/{id}/like   → 205 без тела; идемпотентно

GET    /api/users/{username}   профиль {id, username, created_at,
                               tracks_count, usage}; имя без учёта регистра
GET    /api/users/{username}/tracks?limit=&offset= → TrackPage: generated и
                               imported, новые сверху; `liked` для зрителя
GET    /api/users/{username}/feed?limit=&offset=   → FeedPage: события
                               {id, action: created|liked, created_at, track}

GET    /api/chords                 ?symbols=Am,G7 → {chords: {symbol: [{frets,
                               fingers}]}}; только запрошенные символы,
                               неизвестные пропускаются; публичный ответ
                               с Cache-Control public, max-age=86400
GET    /api/trainer/settings      {metronome_volume}; только со входом (страница
                               практики закрыта авторизацией)
POST   /api/imports               multipart file → черновик {id, src, title, sf, …}
GET    /api/imports/{id}          черновик; GET /api/imports/{id}/midi — его
                               байты (только владелец)
POST   /api/imports/{id}/confirm  {include, display} → TrackOut (kind imported)
DELETE /api/imports/{id}          отменить черновик

GET    /soundfont/{name}-{sha8}.sf2  банки full/gen (immutable cache)

GET    /api/{token}/settings   {groups, values, defaults, overridden, bank_options,
                               readonly, changes}; `token` — сегмент адреса панели
PUT    /api/{token}/settings   частичное обновление: env-имена ключей
                               (`generation_max_per_hour`, …, `soundfont_bank`,
                               `trainer_*`, `generator_*`) и `reset: [key]` — вернуть ключ
                               к env; смена `soundfont_bank` пересобирает `gen`,
                               настройки генератора действуют на новые треки

GET    /api/health
```

Коды ошибок (тело — `{code, details?}`; HTTP-статус в таблице):

- `400` — `unsupported_scope`, `unsupported_filter`, `unsupported_kind`,
  `unsupported_offset` (у каталога нет страниц);
- `401` — `unauthorized` (нет сессии или она истекла), `invalid_credentials`;
- `403` — `forbidden` (чужой трек в `PATCH`/`DELETE`, не-админ на
  `/api/{token}/settings`), `import_quota` (лимит импортов), `disk_quota`
  (исчерпано место на диске);
- `404` — `track_not_found`, `user_not_found`, `midi_not_found`, `not_found`
  (неизвестный черновик импорта или банк SoundFont), `import_file_lost`
  (файл черновика пропал);
- `409` — `username_taken`, `email_taken`, `conflict` (строку изменили
  между чтением и записью);
- `410` — `import_expired`: черновик уже подтверждён, отменён или истёк
  (TTL 3 ч);
- `413` — `file_too_large` (загрузка больше 1 MB);
- `422` — `validation_error` (на каждое отклонённое поле
  `details[] = {field, reason}`, включая схема-уровневые Pydantic), `bad_midi`
  (не-MIDI, обрезанные чанки, пустой файл), `midi_format_unsupported` (формат 2),
  `midi_no_notes`, `too_many_notes` (> 200 000), `too_many_tracks` (> 64),
  `too_long` (> 2 ч), `tempo_map_variable`, `import_invalid_selection`;
- `429` — `like_rate_limited` (с `details.retry_after`), `import_rate_limited`
  (часовая квота, без `retry_after`) и `generation_rate_limited` (окно
  `details.window`: `hour` или `day`);
- `502` — `generator_failed` (ядро генератора — часть бэкенда);
- `500` `http_error`, `405` `method_not_allowed` — заглушки Starlette.

Имена кодов — `core/error_codes.py`; таблица и реестр сверяются тестом
`backend/tests/test_error_codes.py` (падает и на литерале, и на коде без него).

Общие правила API:

- `UserOut` (`/api/auth/register`, `/api/auth/login`, `/api/auth/me`) описывает
  только вызывающего: `role` (`user` | `admin`) и `admin_path` — случайный
  сегмент адреса админки, который сервер генерирует при старте
  (`core/admin.py`); у остальных `null`, публичный профиль роль не отдаёт;
- админка не имеет стабильного адреса и на API: `/api/{token}/settings`, где
  `token` — тот же сегмент, что у страницы. Неверный токен — как любой
  неизвестный `/api/...`: `404 not_found`, поэтому ручку нельзя нащупать
  перебором; верный токен без сессии — `401 unauthorized`, без роли `admin` —
  `403 forbidden` (`api/deps.py:get_admin_user`). В OpenAPI не попадают;
- все изменяющие запросы требуют `X-Requested-With: fetch`;
- ответы `/api` идут с `Cache-Control: no-store` (кроме маршрутов, где он
  задан явно: `/api/chords` — `public, max-age=86400`, `/layout` —
  `public`/`private` на сутки ([`exports.md`](./exports.md)), байты черновика
  импорта — `private, no-store`): `liked`/`likes_count` зависят от зрителя и
  меняются без смены URL;
- ответы сжимаются gzip при `Accept-Encoding: gzip` (уровень 6, порог 1 КБ;
  `audio/*`, `image/*`, `video/*`, zip и woff не трогаются) — ради `/layout` с
  повторяющимися ключами на каждую ноту: ~40 КБ JSON и ~4 КБ на проводе;
- ошибки — `{code, details?}`, готовых текстов бэкенд не отдаёт;
- `count` в генерации запрещён: его нет в контракте, один запрос — одна
  мелодия; `seed` — десятичная строка `"0"…"9223372036854775807"` и в
  запросе, и в ответе (в колонке SQLite — `INTEGER`);
- генерация создаёт **предпросмотр** (`visibility: "draft"`, `saved: false`):
  строка `tracks` и файл пишутся сразу, поэтому файловые ручки,
  `/api/tracks/{id}` (свой), переименование и удаление работают как у обычного
  трека, а списки, фасеты, треки и лента профиля и `tracks_count` его не
  видят. Чужой предпросмотр — `404 track_not_found`, лайк и `take`
  предпросмотра — тоже `404`. `/save` переводит строку в `public` с новым
  `created_at` (`saved: true`), файл не копируется, повтор — `200`; живёт
  только последний, TTL и свип — [`data-model.md`](./data-model.md);
- `POST /api/tracks` принимает необязательный `extra_instruments:
  list[str] | null`: `null` (умолчание) — авто-выбор 2–4 инструментов,
  список уникальных ключей пула — ровно эти дополнительные дорожки
  (`[]` — только базовые гитара и пианино). Дубликаты и чужие ключи — `422
  validation_error`; порядок ключей канонизируется по пулу и входит в
  `config_hash`. Сгенерированный `TrackOut` (ответы `POST /api/tracks` и
  `GET /api/tracks/{id}`, а также списки) несёт `extra_instruments:
  list[str]` — упорядоченный список канонических ключей дополнительных
  дорожек MIDI (`["nylon_guitar", "nylon_guitar", "flute"]`); базовые
  гитара и пианино в него не входят, повторы авто-режима сохраняются, у
  старых треков — `[]`. Рядом идёт `extra_instruments_selected: list[str] |
  null` — исходный параметр запроса для prefill-ссылки (`null` — авто).
  Хранение — [`data-model.md`](./data-model.md);
- выгрузки `/midi`, `/midi/download`, `/musicxml`, `/gp`, `/layout` и банк прослушивания
  (`soundfont_url`) описаны в [`exports.md`](./exports.md);
- `take` и `/save` принимают только сгенерированный трек (`400 unsupported_kind`
  для импортированного); `take` создаёт строку того же вида со своим
  `owner_id`, `id`, `created_at` и отдельной копией файла, а дедупликация,
  имя и повторный `take` — [`data-model.md`](./data-model.md). Файла источника
  нет — копия не создаётся (`404 midi_not_found`);
- `scope` по умолчанию `mine`, неизвестное значение — `400 unsupported_scope`;
  фильтры (`key`, `mode`, `bpm_min`, `bpm_max`, `strings`) есть только у
  каталога, у `mine`/`liked` — `400 unsupported_filter`;
- `scope=catalog` — фильтры по колонкам: неизвестная тональность или лад дают
  пустую выдачу, `bpm_min`/`bpm_max` проверяются в 40…160 и `min <= max`;
  выборка, домен и фасеты — [`data-model.md`](./data-model.md);
- `scope=catalog` доступен без сессии (гость видит треки и счётчики лайков);
  `scope=mine`, `scope=liked`, лайк и `take` — только со входом, иначе
  `401 unauthorized`; порядок выдачи, `total` и каскад удаления —
  [`data-model.md`](./data-model.md);
- антиспам лайков: `FRETFLOW_LIKE_MAX_PER_MINUTE` (30 по умолчанию) действий
  на пользователя; превышение — `429 like_rate_limited` с
  `details.retry_after`;
- лимиты пользователя — генерации за час и сутки и занятый диск: числа, env и
  перекрытие админкой — [`product.md`](./product.md),
  [`data-model.md`](./data-model.md). Лимит генераций проверяется **до** пуска
  генератора: `429` приходит и на уже существующую мелодию, а повтор с теми
  же параметрами и сидом генерацию не тратит. Диск проверяется перед записью:
  `403 disk_quota` в генерации, `take` и подтверждении импорта. Учёт —
  `services/limits/`, `bot_*` освобождены пока `FRETFLOW_LIMITS_EXEMPT_BOTS=true`;
- `/api/users/*` доступны без сессии, неизвестное имя — `404 user_not_found`;
  `usage` (`generations_hour`, `generations_day`, `disk_bytes` с лимитами и
  `exempt`) — только владельцу, остальным `null`; `tracks_count` считает оба
  вида; в ленте `action` — `created` (вид в `track.kind`) или `liked`, ключ
  записи — `action:track_id`.

## Планируется (не реализовано)

Список лайков пользователя в API профиля: `GET /api/users/{username}/likes`
(сейчас лайки видны в `feed` профиля); общей ленты по всем пользователям не
планируется — события только на `/u/{username}`.

## Маршруты SPA (реализовано)

`/` — лендинг; `/generator` — нативная страница генератора; `/catalog` —
публичный каталог (гостю доступен, практика в карточке неактивна); `/u/:username` — публичная страница пользователя
(профиль, лента событий, треки); `/library` — библиотека с вкладками «Мои
треки» и «Понравившиеся» (`/library?tab=liked`), `/liked` — редирект на вторую
вкладку; `/upload`; `/import/:id`; `/t/:id/practice`; `/login`; `/register`;
`*` — NotFound. Банки `/soundfont/*` — статика, не маршруты SPA
([`packages.md`](./packages.md)).

`/<админ-токен>` — страница админки: слева разделы (30 % ширины), справа
настройки выбранного. Раздел «Общие» (`app_settings`) — группы `limits`,
`imports`, `security`, `sound` и справочный блок read-only; раздел
«Генератор» — группа `generator`; раздел «Тренажёр» — группа `trainer`
(громкость метронома). Токен,
ссылка в шапке админа (`auth.user.admin_path`) и гейт 404/401/403 — правила
админки выше. Форма — [`architecture.md`](./architecture.md), вид — [`ui.md`](./ui.md).
