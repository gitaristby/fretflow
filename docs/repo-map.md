# Карта репозитория

Дерево каталогов и назначение файлов. Устройство и потоки — [`architecture.md`](./architecture.md),
раскладка пакетов, сборка и монтирование — [`packages.md`](./packages.md), схема
БД — [`data-model.md`](./data-model.md).

```text
fretflow/
  AGENTS.md, README.md
  .agents/skills/                 навыки pi: рецепт навигации по коду
  .env.example
  .github/workflows/checks.yml    CI: линтеры, тесты и сборки на push/PR
  package.json                    зависимости линта и e2e
  eslint.config.js                ESLint: JS/TS/Vue (корень и frontend)
  ruff.toml                       линтер и формат Python
  playwright.config.ts            E2E: настоящий хаб на 8007, свежая БД в .e2e_tmp/
  run.cmd, run.sh                 запуск всего хаба (обёртки)
  run-tray.cmd, run-tray.sh       запуск хаба иконкой в трее (обёртки)
  check.cmd, check.sh             единый прогон проверок (обёртки)
  e2e/                            Playwright: auth, shell, locale, generator, import, practice, helpers
  scripts/
    run.py                        env, миграции, uvicorn, vite
    tray.py                       лаунчер в трее: окно логов, меню, остановка
    check.py                      единый прогон проверок
    outline.py                    скелет кода: символы и роуты с номерами строк
    export_ui_constants.py        генерация доменов формы из ядра (--check)
    build_chord_data.py           компактный словарь аппликатур из экспорта
    fetch_soundfonts.py           провижининг закреплённых банков (chaos, magic)
    backfill_track_bytes.py       заполнение tracks.bytes для строк до миграции
    soundfont_paths.py            пути библиотеки банков и производных
    bots/                         dev-рой: генерация треков и лайки
      __main__.py, runner.py      вход, provisioning, цикл
      actions.py                  нормальный трафик
      bot.py, checks.py           сессия бота, проверки ответов
      config.py, domain.py        env/аргументы, параметры генератора
      errors.py                   Failure и StartupError
      purge.py                    удаление роя и его треков из базы
  backend/
    pyproject.toml, alembic.ini, alembic/
    app/
      main.py                     приложение: проводка роутеров и SPA
      static_site.py              раздача SPA, cache-policy
      startup.py                  lifespan: стартовые свипы и отчёт о банках
      core/                       config, db, time, middleware,
                                  errors, error_codes, rate_limit, admin
      models/                     track (базовая строка), track_common (миксин
                                  общих колонок), user, session,
                                  generated_track, imported_track, like,
                                  import_draft, app_settings,
                                  generation_event, visibility
      schemas/                    pydantic-схемы запросов/ответов (URL и
                                  `import` — в track.py; chords — аппликатуры)
      data/chords.json            компактный словарь гитарных аппликатур
      api/                        auth, deps, users, imports, soundfonts, chords,
                                  panel, health, serializers
        tracks/                   __init__ (router), _router, http, reads,
                                  lifecycle, social, files
      services/                   accounts, access, storage, feed, likes,
                                  publishing, midi_guard, musicxml, chords,
                                  fretboard, layout, layout_cache, guitarpro,
                                  soundfonts
        soundfonts/build.py       сборка gen из выбранного полного банка
        generator/                __init__ (реэкспорт), registry, run
          core/                   ядро генератора: theory,
                                  harmony, patterns, pitch, forms, rhythm,
                                  cadence, periods, section, intro, outro,
                                  piano, guitar, score, render, generator,
                                  params, errors, rng, tuning, compose;
                                  patterns/ — пакет: __init__ (реэкспорт),
                                  weights, progressions, borrowed, cadences,
                                  piano_figures, cells, contours, intro
        tracks/                   __init__ (реэкспорт), reads, previews, naming
        midi_score/               __init__ (реэкспорт), models, reader, notation
                                  (значения и их коды для MusicXML/GP), rewrite
                                  (копия MIDI с очищенными именами)
        imports/                  __init__ (реэкспорт), parse, assemble, drafts,
                                  publish, identity
        limits/                   __init__, window, bots, generation, disk,
                                  imports, report
        app_settings.py           белый список панели и наложение строк на env
      static/                     сборка SPA (артефакт)
    tests/                        pytest (схема — alembic upgrade head)
      generator/                  инварианты генератора (golden, hypothesis)
  frontend/
    index.html, vite.config.ts
    tests/                        vitest (хуки, сторы, модель практики, prefill, params)
    src/
      main.ts, App.vue
      router/                     маршруты и guard
      stores/                     auth, tracks, ui, player, trainerSettings,
                                  practice, chords
      api/                        client, types, imports, errorMessage
      views/                      Home, Generator, Catalog, Profile, Library,
                                  Practice, Upload, Import, Login, Register,
                                  Admin, NotFound
      components/                 TopBar, TrackCard, TrackTable, ViewToggle,
                                  TrackInfoPopover, LikeButton, DownloadMenu,
                                  MidiPlayer, PlayerDock, PlayerMini, ToastHost,
                                  NumberSlider
      components/generator/       GeneratorForm (нативная форма)
      components/practice/        PracticeStage, PracticeBarRuler,
                                  PracticeTransport, PracticeRampPanel,
                                  PracticeSettingsPanel, PracticeHintBar,
                                  PracticeChordPopover, ChordDiagram
      constants/                  generator.ts, importer.ts, player.ts,
                                  catalog.ts, profile.ts
      generator/                  constants.ts, constants.generated.ts,
                                  form.ts, codec.ts, prefill.ts,
                                  useGeneratorForm.ts
      trainer/                    model/, audio/, time/, stage/ (renderer,
                                  notes), labels.ts, keys.ts, gestures.ts,
                                  dom.ts, overlays.ts, wakeLock.ts
      importer/                   midi.ts, selection.ts, preview.ts, format.ts
      audio/                      midiPlayer.ts, soundfont.ts, exclusive.ts
      utils/                      infoCard.ts, validation.ts, mediaQuery.ts,
                                  takenTracks.ts, trackView.ts
      locales/                    ru.json, en.json, index.ts, params.ts
      styles/                     tokens, base, primitives, top-bar, track-card,
                                  track-table, player, profile, pages, generator,
                                  importer, admin, practice/ (CSS практики под `.practice`)
  docs/                           architecture, repo-map, api, exports, bots,
                                  contracts, data-model, packages, product,
                                  stack, ui, changelog, history, soundfonts,
                                  NN-task-*.md (активные задания)
    generator/                    architecture, music, midi, pitfalls, checks
  data/                           БД, MIDI и SoundFont-банки (артефакт;
                                  словарь аккордов лежит в backend/app/data и в git)
```

Всё живёт в одном репозитории; отдельных встроенных сборок нет. Поставка и
границы — [`packages.md`](./packages.md), контракт трека на странице
практики — [`contracts.md`](./contracts.md).
