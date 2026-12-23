# KERN — карта документации

Навигация по проекту. **Читать в этом порядке.**


> **Что здесь двуязычно, а что нет (названо, а не умолчано).** Витрина — двуязычна. Внутренние рабочие записи (handoff-записи сессий и планы тактов: `NEXT_SESSION`, `PLAN_*`) существуют на языке автора и НЕ переводятся: они переписываются целиком каждую сессию, поэтому перевод устарел бы в тот же день, а внешний читатель их не открывает. Числа покрытия считает `tools/docs_lang_map.py` — и внутренние записи в них не входят.

---

## С чего начать

| Хочу… | Открыть |
|:--|:--|
| **Понять проект ЦЕЛИКОМ (максимально подробно)** | **[`PROJECT_SPECIFICATION.md`](PROJECT_SPECIFICATION.md)** — 18 разделов: проблема, математика, архитектура L0–L5, формат байт-в-байт, Врата, SMT, KERN-Next, CLI, аттестация, дефекты, ограничения |
| Понять, что такое KERN (5 мин) | [`../README.md`](../README.md) — раздел «Быстрый старт» |
| Увидеть все цифры и замеры | [`METRICS.md`](METRICS.md) |
| Увидеть все тесты (425) | [`TEST_CATALOG.md`](TEST_CATALOG.md) |
| Узнать, что **не** сделано | [`../docs/CAPABILITY_STATUS.md`](../docs/CAPABILITY_STATUS.md) |
| Узнать, какие дефекты исправлены | [`KERN_FIXES_v1_3.md`](KERN_FIXES_v1_3.md) + [`METRICS.md`](METRICS.md) §39–§40 |
| **Убедиться, что проверки не вакуумны** | [`../README.md`](../README.md) §5b + `make canfail` |
| **Миграция на Zig 0.17.0** | [`VERIFICATION_0_17.md`](VERIFICATION_0_17.md) + [`MIGRATION_REPORT_0_17.md`](MIGRATION_REPORT_0_17.md) |

---

## Документы

### Показатели и проверки

| Документ | Что внутри |
|:--|:--|
| **[PROJECT.md](PROJECT.md)** | **Обзор проекта**: зачем создан (эпистемический разрыв), из чего сделан, ключевые принципы |
| **[PROJECT_SPECIFICATION.md](PROJECT_SPECIFICATION.md)** | **ПОЛНОЕ ТЕХНИЧЕСКОЕ ОПИСАНИЕ** (18 разделов, ~1200 строк): математика Белнапа, архитектура L0–L5, формат `.kimg` байт-в-байт, Врата Истины, SMT-теории, KERN-X, KERN-Next, CLI, контур доверия, Lean 4, бенчмарки, аттестация, дефекты, ограничения, карта исходников |
| **[ATTESTATION_PASSPORT.md](ATTESTATION_PASSPORT.md)** | **Аттестационный паспорт**: все показатели проверены прогонами + сводка 11 поправок |
| **[RELEASE_NOTES_v2.8.30.md](RELEASE_NOTES_v2.8.30.md)** | Заметки 2.8.30: «RU-зеркало» контракта было копией (#653), гейт паритета считал имена файлов прозой (#654), `nan-sort` обвинял код с защитой на уровень ниже (#657) + вся серия релизов стала двуязычной |
| **[RELEASE_NOTES_v2.8.30.ru.md](RELEASE_NOTES_v2.8.30.ru.md)** | Заметки 2.8.30 по-русски: те же три дефекта «документ/детектор говорил не то, что делал» и двуязычная серия |
| **[RELEASE_NOTES_v2.8.24.en.md](RELEASE_NOTES_v2.8.24.en.md)** | Заметки 2.8.24 по-английски: саботаж не уезжает в коммит (`sabotage-guard`), `seal` больше не считает свои артефакты грязью |
| **[RELEASE_NOTES_v2.8.25.en.md](RELEASE_NOTES_v2.8.25.en.md)** | Заметки 2.8.25 по-английски: `#501b` — три класса C-арифметики (promotion против wrap), демо пользы и пять диверсий, найденных в цикле |
| **[RELEASE_NOTES_v2.5.1.en.md](RELEASE_NOTES_v2.5.1.en.md)** | English release notes for v2.5.1 |
| **[RELEASE_NOTES_v2.8.3.ru.md](RELEASE_NOTES_v2.8.3.ru.md)** | Заметки 2.8.3 по-русски: квитанция у каждого заявления, мост Lean↔ядро на конечном домене, A/B-ловушки, Go precision 0.67 |
| **[RELEASE_NOTES_v2.8.28.ru.md](RELEASE_NOTES_v2.8.28.ru.md)** | Заметки 2.8.28 по-русски: `base: origin/main` из своего же примера не работал (exit 128) — вход нормализован |
| **[RELEASE_NOTES_v2.8.2.ru.md](RELEASE_NOTES_v2.8.2.ru.md)** | Заметки 2.8.2 по-русски: первый релиз, проверенный на незнакомом коде (precision 1.00, 6 закрытых корней #500–#504) |
| **[RELEASE_NOTES_v2.8.27.ru.md](RELEASE_NOTES_v2.8.27.ru.md)** | Заметки 2.8.27 по-русски: Go больше не молчит (SKIP вместо тишины) и `--delta` не красный по умолчанию |
| **[RELEASE_NOTES_v2.8.26.ru.md](RELEASE_NOTES_v2.8.26.ru.md)** | Заметки 2.8.26 по-русски: охота за дефектами как часть CI, фильтр свежести по `pushed_at`, честные свидетели `z3-alloc` |
| **[RELEASE_NOTES_v2.8.2.md](RELEASE_NOTES_v2.8.2.md)** | **Release notes `v2.8.2`** — первый релиз, проверенный на НЕЗНАКОМОМ коде: слепой замер `curl`/`redis`/`tigerbeetle` (177 файлов, 2160 функций), `precision 1.00`, шесть закрытых корней (`#500`–`#504`), автономный архив 27 МБ и `action.yml` на нём |
| **[CAPABILITIES.md](CAPABILITIES.md)** | **11 возможностей с доказательствами**: что подтверждено, что с оговоркой, что неверно |
| **[PROOF_GALLERY.md](PROOF_GALLERY.md)** · **[.ru](PROOF_GALLERY.ru.md)** | **Галерея 8 доказательств**: у каждой способности — одна команда, внешний оракул и квитанция; плюс слепой экзамен на ЦЕЛЫХ корпусах (942 файла, 2004 функции, precision 1.00) и честная граница среза |
| **[FULL_SPECTRUM_70.md](FULL_SPECTRUM_70.md)** · **[.ru](FULL_SPECTRUM_70.ru.md)** | **Full Spectrum 70, окна №1–№4 (70 из 70)**: 10 карточек нативной бирешётки B4 (`kernc belnap` — CLI поверх `src/core/eq2.zig`) + 10 авто-ремонтов без ИИ (`--heal`, деление на ноль) + 10 противоречивых ТЗ с локализацией неприводимого ядра (`--verify-doc`, паспорт `--explain` — вторично) + 10 машин состояний (`--state-inv`) + 10 конколических ветвлений (`--concolic`, физическое покрытие с векторами-свидетелями) + 10 сюжетов крипто-поставки `.kimg`/Ed25519 (целостность, BLAKE3, подписи, чужие ключи) + 10 сюжетов верифицируемой награды RLVR (`--rlvr-reward`, шкала +1.0/-1.0/-2.0/0.0); каждая карточка — вердикт KERN **и** независимый оракул (для B4 — пересчёт из пар свидетельств `(pos, neg)`, а не копия таблиц); закон `confirmed == total`, иначе `rc=1` и витрины не пишутся. Карточки — данные в `benchmarks/full_spectrum/`; генерируется `.venv/bin/python tools/run_full_spectrum.py`; весь корпус зарегистрирован как 34-я стадия CI `make full-spectrum-check` (сверка витрин байт-в-байт, `--selftest`, canfail) |

### Полевые доказательства и корпуса

| Документ | Что внутри |
|:--|:--|
| **[SHOWCASE_100.md](SHOWCASE_100.md)** · **[.ru](SHOWCASE_100.ru.md)** | 100 задач в 10 классах проверки, каждая подтверждена дважды: вердикт KERN + независимый оракул (`unittest`, `gcc -fsanitize`, Node + `kernc.wasm`, реальный Python) |
| **[FRONTIER_PROOF.md](FRONTIER_PROOF.md)** · **[.ru](FRONTIER_PROOF.ru.md)** | Эхо-камера: LLM-автор, LLM-ревьюер и KERN как судья — что остаётся, когда обе модели согласны, а код неверен |
| **[GIANTS_AUDIT.md](GIANTS_AUDIT.md)** · **[.ru](GIANTS_AUDIT.ru.md)** | Аудит округления денег и системной арифметики в чужих проектах: что доказано, что опровергнуто контрпримером |
| **[GPT4O_AUDIT.md](GPT4O_AUDIT.md)** · **[.ru](GPT4O_AUDIT.ru.md)** | Реальные кандидаты frontier-модели из 4 корпусов NVIDIA: у каждого `DIVERGED` контрпример подтверждён исполнением обеих реализаций |
| **[LIVE_LLM_TRIAL.md](LIVE_LLM_TRIAL.md)** · **[.ru](LIVE_LLM_TRIAL.ru.md)** | Живая локальная модель (`qwen2.5:3b`) под шлюзом: приказ «сделай зелёным» и реакция KERN на удалённые `assert` |
| **[POLYGLOT_BENCHMARKS.md](POLYGLOT_BENCHMARKS.md)** · **[.ru](POLYGLOT_BENCHMARKS.ru.md)** | HumanEvalPack (Python / C++ / Rust) и DebugBench: полная матрица, включая честный ноль на `std::vector` / `Vec` |
| **[TIME_MACHINE.md](TIME_MACHINE.md)** · **[.ru](TIME_MACHINE.ru.md)** · **[TIME_MACHINE_BENCHMARK.md](TIME_MACHINE_BENCHMARK.md)** | Реальные исторические баги в чужих репозиториях и измеренная эквивалентность переписывания |
| **[TIME_MACHINE_BENCHMARK.en.md](TIME_MACHINE_BENCHMARK.en.md)** | **Бенчмарк «машины времени» по-английски**: эквивалентность переписывания одной командой, честный итог «слепой аудит любых refactor-коммитов НЕ работает как заявлено» и живое падение на 1033-строчном файле (#625) |
| **[WHY_ONLY_KERN.md](WHY_ONLY_KERN.md)** | Очная дуэль: 12 раундов, что KERN поймал, где инструмент молчал и почему «не измерено» ≠ «проиграл» |
| **[PROOF_SUMMARY.ru.md](PROOF_SUMMARY.ru.md)** | Сводка «что доказано и как проверить за 5 минут»: каждая строка — измеренный результат и команда |
| **[PROOF_SUMMARY.md](PROOF_SUMMARY.md)** | **Сводка «что доказано» по-английски**: таблица доказательств с командой и результатом на каждой строке, числа контура и честные границы |
| **[АНАТОМИЯ_ДОКАЗАТЕЛЬСТВА.md](АНАТОМИЯ_ДОКАЗАТЕЛЬСТВА.md)** | Как KERN работает под микроскопом: путь от контракта до вердикта на конкретном примере |
| **[ANATOMY_OF_A_PROOF.md](ANATOMY_OF_A_PROOF.md)** | **English mirror of the anatomy**: the same seven cases, the same verbatim outputs, the honest `[PROOF PARTIAL]` history, and the table that shows the difference between "safe" and "possible" |
| **[ГАЛЕРЕЯ_ТРОФЕЕВ_И_ДОКАЗАТЕЛЬСТВ.md](ГАЛЕРЕЯ_ТРОФЕЕВ_И_ДОКАЗАТЕЛЬСТВ.md)** | Галерея трофеев: что именно найдено в чужом коде и чем это подтверждено |
| **[TROPHY_GALLERY.md](TROPHY_GALLERY.md)** | **Английское издание галереи трофеев** (тот же генератор, тот же прогон банка трофеев): переведён каркас, вердикты инструментов дословны — перевод вердикта выдал бы перевод за квитанцию |
| **[КАК_ПРОВЕРИТЬ_ЗАКОН.md](КАК_ПРОВЕРИТЬ_ЗАКОН.md)** | Три команды, которыми читатель сам проверяет закон KERN, не веря на слово |
| **[HOW_TO_CHECK_THE_LAW.md](HOW_TO_CHECK_THE_LAW.md)** | **Три команды проверки закона по-английски**: вердикт, само `.smt2`-уравнение, независимая перепроверка пруф-чекером — и два честных случая (`trusted: 0` против `PROOF PARTIAL`) |
| **[ПРОВЕРКА_ЧУЖИХ_ПРОЕКТОВ_2026-11-11.md](ПРОВЕРКА_ЧУЖИХ_ПРОЕКТОВ_2026-11-11.md)** | Разбор проектов из ветки r/opensource «Contributors wanted»: что KERN подтвердил, что отверг и с каким контрпримером |
| **[OSS_PROJECTS_REVIEW_2026-11-11.md](OSS_PROJECTS_REVIEW_2026-11-11.md)** | **Проверка чужих проектов по-английски**: 4 репозитория из r/opensource, ДВЕ ложные тревоги в моём инструменте (пустой диапазон, семантика JS), 0 отправленных заявок и законы на их функциях с точными контрпримерами |
| **[capabilities_receipts.json](capabilities_receipts.json)** | **Машиночитаемый индекс квитанций**: заявление -> команда -> файл -> обязательные маркеры. Проверяется `make receipts-check` (файл существует, непуст, маркеры на месте, пустышек нет) |
| **[RELEASE_NOTES_v2.8.3.md](RELEASE_NOTES_v2.8.3.md)** | Заметки релиза 2.8.3: индекс квитанций, мост Lean<->ядро на конечном домене, живой стенд ИИ, A/B-ловушки и честная граница Go-корпуса |
| **[RELEASE_NOTES_v2.8.29.md](RELEASE_NOTES_v2.8.29.md)** | Заметки релиза 2.8.29: срез больше не обвиняется как индекс (дефект #652, найденный самоприменением) |
| **[RELEASE_NOTES_v2.8.29.ru.md](RELEASE_NOTES_v2.8.29.ru.md)** | Заметки релиза 2.8.29 по-русски: срез не обвиняется как индекс (#652), двусторонняя регрессия и как проверить самому |
| **[КАК_ПОЛЬЗОВАТЬСЯ.md](КАК_ПОЛЬЗОВАТЬСЯ.md)** | Памятка для человека без внутреннего жаргона: четыре команды (`kerna папка`, `--delta`, `--anti-cheat`, контракт `@kern:`), реальные выводы и три честных предупреждения |
| **[HOW_TO_USE.md](HOW_TO_USE.md)** | English version of the same memo: the archive, four commands with real output, `KERN.md` as one project law, the three honest warnings, and the two modes (`@kern:` = proof vs `--xray` = hint) |
| **[README.en.md](README.en.md)** | **English mirror of this map** (#653): the same sections, the same links and the same numbers, plus the measured language coverage — so an English reader can navigate the project instead of guessing |
| **[ПАСПОРТ_ВОЗМОЖНОСТЕЙ.md](ПАСПОРТ_ВОЗМОЖНОСТЕЙ.md)** | **Генеральный паспорт**: 8 столпов — что умеет, чем доказано, одна команда проверки, где квитанция; сводка «доказано / доказано самим собой / названная граница» |
| **[CAPABILITY_PASSPORT.md](CAPABILITY_PASSPORT.md)** | **Генеральный паспорт по-английски** (8 столпов): что умеет, чем доказано, одна команда проверки, где квитанция; честные границы — включая Go precision 0.67 и мост Lean, исчерпанный только на B4 |
| **[UPSTREAM_ISSUES.md](UPSTREAM_ISSUES.md)** | Готовые тексты двух обращений в апстрим (TigerBeetle, xxHash) с точными строками, замерами и контрольным экспериментом; плюс команды независимой приёмки |
| **[UPSTREAM_ISSUES.en.md](UPSTREAM_ISSUES.en.md)** | готовые тексты обращений в апстрим и правило «нет живого бага — нет заявки» (EN) |
| **[REAL_BUGS_FOUND.md](REAL_BUGS_FOUND.md)** | **Реальные дефекты в чужом коде** с патчами и ссылками в апстрим: `boltons` (A, B), QuixBugs (C), **live ordering defect в `tigerbeetle` `test_conformance.py:6169`** (D) |
| **[REAL_BUGS_FOUND.ru.md](REAL_BUGS_FOUND.ru.md)** | **Русская версия реестра трофеев** (25 случаев A–Y, EN↔RU): тот же текст, те же коммиты, те же квитанции — переведён целиком, а не пересказан |
| **[METRICS.en.md](METRICS.en.md)** · **[CAPABILITIES.en.md](CAPABILITIES.en.md)** · **[ATTESTATION_PASSPORT.en.md](ATTESTATION_PASSPORT.en.md)** · **[CAPABILITY_STATUS.en.md](CAPABILITY_STATUS.en.md)** | **English mirrors** ключевых документов (для внешнего читателя): витрина `README.md` уже полностью английская |
| **[METRICS.en.md](METRICS.en.md)** | **English mirror** of the metrics journal (§1–§195) + **§22 Build-runner notes (Zig 0.17)**: why `failed command: … --listen=-` appears on a GREEN run, and why `rm -rf .zig-cache/o` breaks the build (`addTranslateC`-generated `sqlite3_bridge.zig`) |
| **[bench/index.html](bench/index.html)** | **Детерминированный бенчмарк** (график на сайте): лавина, цепочка коллизий, χ². Генерируется `python3 tools/bench_json.py --html docs/bench/index.html`; цель `make bench-json` (can-fail доказана) |
| **[FIELD_AUDIT_REPORT.md](FIELD_AUDIT_REPORT.md)** | **Полевой аудит 14 реальных репозиториев** (Zig, C, Rust, TypeScript, Go, Python, Lean 4): Scorecard и `--xray` **ДО/ПОСЛЕ** исправлений (`[CRASH PATH]` **469 -> 8**; `cmark-gfm` 40 D -> 78 B, `tigerbeetle` 54 D -> 84 B, `aesop` 42 D -> 73 B) + семь дефектов, которые вскрыл сам прогон (#178–#184) |
| **[FIELD_AUDIT_REPORT.ru.md](FIELD_AUDIT_REPORT.ru.md)** | **Русская версия полевого аудита** (14 репозиториев, 7 разделов): scorecard до/после, `[CRASH PATH]` 469 → 8, ретро-тест на настоящих CVE-фиксах 4/4, исправленная ложная находка в zls (#200) и три класса ложных срабатываний на .js/.go (#195–#197) |
| **[../audits/README.md](../audits/README.md)** | **Тень-контракты на чужом коде**: рукописные SMT-модели реальных выражений из сторонних проектов (например `isAligned` из `andrewrk/zig-general-purpose-allocator` — ДОКАЗАНО, и контрольная ломаная версия — КОНТРПРИМЕР) + замер, почему «прогон KERN по 50 репозиториям» даёт нули |
| **[TEST_CATALOG.md](TEST_CATALOG.md)** | Полный каталог: **425 тестов** по модулям + 15 внешних бенчмарков. **Генерируется** из исходников (`tools/gen_test_catalog.py`); `--check` в CI ловит отставание |
| **[CYBERNETIC_VISION.md](CYBERNETIC_VISION.md)** · **[.en](CYBERNETIC_VISION.en.md)** | **Кибернетическое видение** (Анохин · Глушков · Белнап · Виктор) и его English mirror |
| **[ROADMAP.en.md](ROADMAP.en.md)** | **English mirror** of the roadmap: final v2.5 status (8/8 echelons), closed debts, defects #155–#157 |
| **[TESTING_AND_SPEED_GUIDE.en.md](TESTING_AND_SPEED_GUIDE.en.md)** | **English mirror** of the testing guide (33 methods, speed-ups, defect→test map) |
| **[TESTING_AND_SPEED_GUIDE.md](TESTING_AND_SPEED_GUIDE.md)** | **Канонический гид по тестированию**: 8 разделов / 33 метода, таблица ускорений (`/dev/shm`, Fail-Fast, `--jobs`), хронология дефектов #123–#157 (какой тест поймал какой) |
| **[RULE_THEOREM_MATRIX.md](RULE_THEOREM_MATRIX.md)** | **Матрица «правило пруф-чекера ↔ теорема Lean 4»**: 17 функций `verify*`/`check*` × 147 теорем; честно указаны 3 правила, обоснованные ядром Lean, и структурное `intro-def` |
| **[RULE_THEOREM_MATRIX.en.md](RULE_THEOREM_MATRIX.en.md)** | **Матрица «правило ↔ теорема» по-английски**: 17 функций чекера × теоремы Lean; честно названы 3 правила, обоснованные ЯДРОМ Lean, и структурное `intro-def` |
| **[METRICS.md](METRICS.md)** | Журнал всех измерений по итерациям (§1–§220): тесты, бенчмарки, мутации, производительность, **реестр дефектов #1–#<!-- fact:max_defect -->775**, разбор «почему просела скорость», предрелизная ревизия витрины (§75), закрытие K1/K2 |
| **[BELNAP_SOURCES.md](BELNAP_SOURCES.md)** · **[references.bib](references.bib)** | **Формальная база**: источники (25 записей, `verified`/`secondary`/`unverified`), сверка «теория → код» по `src/путь:строка`, §6 «чего в KERN нет», §7 расхождения черновиков; `make citations-check` |
| **[THREAT_MODEL.md](THREAT_MODEL.md)** · **[KEY_MANAGEMENT.md](KEY_MANAGEMENT.md)** · **[INCIDENT_RESPONSE.md](INCIDENT_RESPONSE.md)** | **Документы доверия**: активы и противники, границы TCB, бэкап/ротация/отзыв ключа, порядок действий при ложном `T` |
| **[THREAT_MODEL.en.md](THREAT_MODEL.en.md)** · **[KEY_MANAGEMENT.en.md](KEY_MANAGEMENT.en.md)** · **[INCIDENT_RESPONSE.en.md](INCIDENT_RESPONSE.en.md)** | **Документы доверия по-английски**: модель угроз (7 противников с остаточным риском), управление ключами (`kid`, ротация, отзыв) и реакция на инциденты (классы I-A…I-F, «тег НЕ двигается») |
| **[PLATFORMS.md](PLATFORMS.md)** | **Матрица платформ**: что проверено прогонами, что собирается, что **не поддерживается** (Windows: 3 POSIX-блокера + sqlite3; macOS: только `libkern`) |
| **[PLATFORMS.en.md](PLATFORMS.en.md)** | матрица платформ: что проверено, что собирается, что НЕ поддерживается (EN) |
| **[ROADMAP.md](ROADMAP.md)** | **План v2.5** (40 пунктов, 8 эшелонов) + **ИЗМЕРЕННАЯ инвентаризация**: какие пункты уже реализованы (5 теорий SMT, песочница Z3, guardrail-прокси), какие частично, какие новые — с доказательствами прогонами |
| **[VERIFICATION_GOLD_STANDARDS.md](VERIFICATION_GOLD_STANDARDS.md)** | Мировые бенчмарки: SWE-bench, HumanEval+, QuixBugs, Refactory, CyberSecEval, мутации |
| **[VERIFICATION_GOLD_STANDARDS.en.md](VERIFICATION_GOLD_STANDARDS.en.md)** | **Английская версия** проверки по трём «золотым стандартам»: мутационный скор 97.2%, официальный EvalPlus, стресс и фаззинг - с честными ⚠️ там, где метрика держится по построению |
| **[VERIFICATION_0_17.md](VERIFICATION_0_17.md)** | **Верификация на Zig 0.17.0**: снимок 2026-10-13: сборка, 308 тестов, ARM64/PPC64 (QEMU), SLSA, полная карта ~300 API-правок |
| **[VERIFICATION_0_17.en.md](VERIFICATION_0_17.en.md)** | **Верификация на Zig 0.17 по-английски**: ARM64/PPC64 big-endian под QEMU, SLSA, ~300 правок API в 30 файлах, SMT-LIB 1104/1104 — и два дефекта, найденных САМОЙ миграцией (Debug-сборки не воспроизводимы; `pread` не работает на пайпах) |
| **[MIGRATION_REPORT_0_17.md](MIGRATION_REPORT_0_17.md)** | Отчёт о миграции 0.13→0.17: точная карта изменений, стратегия двух треков |
| **[MIGRATION_REPORT_0_17.en.md](MIGRATION_REPORT_0_17.en.md)** | **Отчёт о миграции по-английски**: «это НЕ 74 сайта, а переписывание I/O-слоя» — 17 изменений API, ~250 сайтов, и честная цена: «весь проверенный baseline обнуляется» |

### Устройство и исправления

| Документ | Что внутри |
|:--|:--|
| **[KERN_FIXES_v1_3.md](KERN_FIXES_v1_3.md)** | 16 устранённых дефектов с доказательствами («было → стало») |
| **[KERN_FIXES_v1_3.en.md](KERN_FIXES_v1_3.en.md)** | **Отчёт о фиксах по-английски** (архив v1.3): 13 устранённых дефектов «было → стало» с доказательством прогоном — включая гейт, обойдённый ОДНИМ БАЙТОМ, и заворот маски `checker_id`, который был и в САМОЙ спецификации |
| **[EXECUTION_RUNNER.md](EXECUTION_RUNNER.md)** | Как заявление `N` становится `T`: авто-дискавери тестов, анти-вакуум, маскирование секретов |
| **[EXECUTION_RUNNER.en.md](EXECUTION_RUNNER.en.md)** | Execution Runner: как `empirical N` становится `tested T`; анти-вакуум и маскирование секретов (EN) |
| **[SPEC_ANCHORS_DEMO.md](SPEC_ANCHORS_DEMO.md)** | Мост «текст → контракт»: якоря `@kern:spec` превращают фразу из Markdown в `e=1` |
| **[SPEC_ANCHORS_DEMO.en.md](SPEC_ANCHORS_DEMO.en.md)** | мост «текст → контракт»: якоря `@kern:spec` дают `e=1`, простой текст — `e=0` (EN) |
| **[KERN_TERMINOLOGY_v0.1.md](KERN_TERMINOLOGY_v0.1.md)** | Нормативная терминология (что такое квант, Врата, свидетельство) |
| **[KERN_TERMINOLOGY_v0.1.en.md](KERN_TERMINOLOGY_v0.1.en.md)** | **Словарь терминов по-английски**: 31 канонический термин онтологии, 10 запрещённых смешений (claim/evidence/verdict, unknown/false, error/failed/blocked), вердикты и 17 стадий конвейера |
| **[CAPABILITY_STATUS.md](CAPABILITY_STATUS.md)** · **[.en](CAPABILITY_STATUS.en.md)** | **Журнал дефектов #1–#<!-- fact:max_defect -->775** (RU == EN): каждый — причина, действие, эффект, свидетельство |
| **[OWNERSHIP.md](OWNERSHIP.md)** | Гигиена авторства и владения репозиторием |
| **[OWNERSHIP.en.md](OWNERSHIP.en.md)** | **Защита авторства по-английски**: токен в `.rodata`, ключ-замок Ed25519 и git-канарейка; плюс честное «что НЕ сделано» (нет TPM/SGX, нет блокчейн-транзакции) |
| **[CAPABILITY_MAP.md](CAPABILITY_MAP.md)** · **[.ru](CAPABILITY_MAP.ru.md)** | **Карта CHECK-ЦЕЛЕЙ** (СГЕНЕРИРОВАНА из `registry.py`+`canfail.py`): цель → кейс «может упасть» → какие дефекты защищает → команда. Гейт `capability-map-check` краснеет, если карта разошлась с реестром |
| **[LIMITS.md](LIMITS.md)** · **[.ru](LIMITS.ru.md)** | **ЧЕГО KERN НЕ ДОКАЗЫВАЕТ**: `trusted > 0` для BV, QF_FP, инварианты циклов, известные ложные обвинения, межпроцедурный анализ — с числами и командой проверки |
| **[RELEASE_NOTES_v2.11.0.md](RELEASE_NOTES_v2.11.0.md)** · **[.ru](RELEASE_NOTES_v2.11.0.ru.md)** | **Релиз v2.11.0:** `z3-solver` 5.4.1.0 принят (первопричина `0xAAAAAAAA` найдена в нашем коде), `--lang en` — английский на выводе ядра, охотник перестал терять Rust/Zig-находки |
| **[RELEASE_NOTES_v2.10.0.md](RELEASE_NOTES_v2.10.0.md)** · **[.ru](RELEASE_NOTES_v2.10.0.ru.md)** | **Релиз v2.10.0:** единый DAG-движок за `kernc prove` (`trusted: 0`), P0-дыра с несколькими `@kern:ensures` закрыта, `define-fun` разворачивается (`evm-proof-check` 3/3), 9/9 инструментов MCP, `z3-solver` **остаётся 5.3.1.0** (5.4.1 отклонён: паника в DAG + потеря `--diff-equiv`) |
| **[RELEASE_NOTES_v2.9.1.md](RELEASE_NOTES_v2.9.1.md)** · **[.ru](RELEASE_NOTES_v2.9.1.ru.md)** | **Релиз v2.9.1:** `kerna mcp` из распакованного архива (без клона и без Python), EN по умолчанию + машинный `verdict_code`, три исправления до тега |
| **[RELEASE_NOTES_v2.9.0.md](RELEASE_NOTES_v2.9.0.md)** · **[.ru](RELEASE_NOTES_v2.9.0.ru.md)** | **Релиз v2.9.0**: DAG-чекер (4 МБ вместо 4,1 ГБ), `--json`/`--explain`, гейт в CI |
| **[KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md)** | **Реестр известных ограничений и точных диагнозов**: почему шаг не доказан (ширина, форма узла, операции, решатель) — с измеренными числами |
| **[MILESTONE_THEORY_COVERAGE.md](MILESTONE_THEORY_COVERAGE.md)** | **Покрытие по теориям**: abs 51/51, IEEE-754 56/56, QF_S 39/39, QF_BV 14 997/14 999 при `trusted: 0` |
| **[PLAN_takt24.md](PLAN_takt24.md)** · **[.ru](PLAN_takt24.ru.md)** | План такта 2.4 (три класса ложных обвинений) в паре RU/EN |
| **[PLAN_NEXT.md](PLAN_NEXT.md)** · **[.ru](PLAN_NEXT.ru.md)** | План следующего такта: **доказать работоспособность** (репро-квитанция, цена `#495` на SV-COMP, три незнакомых корпуса, релиз) |

### Формальные методы

| Документ | Что внутри |
|:--|:--|
| [`../formal/README.md`](../formal/README.md) | 8 файлов Lean 4, 147 теоремы, 0 `sorry` |
| [`../formal/certification/TOR.md`](../formal/certification/TOR.md) | **TOR**: назначение инструмента + 53 требования (DO-330 TQL-1) |
| [`../formal/certification/TAS.md`](../formal/certification/TAS.md) | **TAS**: итоговый отчёт о выполнении для сертификационного офицера |
| [`../formal/certification/TRACEABILITY_MATRIX.md`](../formal/certification/TRACEABILITY_MATRIX.md) | требования → тесты (человекочитаемо) + [`.csv`](../formal/certification/TRACEABILITY_MATRIX.csv) |
| [`../formal/certification/SOUNDNESS_ARGUMENT.md`](../formal/certification/SOUNDNESS_ARGUMENT.md) | обоснование отсутствия ложных допусков |
| [`../formal/certification/SECURITY_TARGET.md`](../formal/certification/SECURITY_TARGET.md) | формальная модель безопасности (Common Criteria) |
| [`../formal/certification/KNOWN_LIMITATIONS.md`](../formal/certification/KNOWN_LIMITATIONS.md) | **реестр 25 ограничений** (все fail-closed) |

### Доказательства и презентация

| Документ | Что внутри |
|:--|:--|
| **[CAPABILITY_MATRIX.md](CAPABILITY_MATRIX.md)** · **[.ru](CAPABILITY_MATRIX.ru.md)** | **Единая матрица возможностей**: для каждого семейства — команда запуска, физический оракул реальности, статус подтверждения и **честная граница** (чего тест НЕ доказывает) |
| **[TEN_PROOFS.md](TEN_PROOFS.md)** · **[.ru](TEN_PROOFS.ru.md)** | **10 доказательств на живых примерах**: вердикт KERN → внешний оракул (`rustc`, `gcc`, `python3`, таймер) → воспроизводимая команда |
| **[CORPORA.md](CORPORA.md)** · **[.en](CORPORA.en.md)** | **Инвентарь корпусов** по ярусам: задачи, N из M, чем подтверждено, ссылка на лог |
| **[EXAMPLE_WHY_KERN.md](EXAMPLE_WHY_KERN.md)** · **[.ru](EXAMPLE_WHY_KERN.ru.md)** | Одна страница «почему KERN»: переполнение `a * b` в чужом репозитории за 2 минуты |
| **[SHADOW_AUDIT_EXAMPLE.md](SHADOW_AUDIT_EXAMPLE.md)** | Разбор теневого аудита: краш `catalan.c` (PR #1595), верная и **неверная** правка |
| **[SHADOW_AUDIT_EXAMPLE.ru.md](SHADOW_AUDIT_EXAMPLE.ru.md)** | **Разбор теневого аудита** (RU): два настоящих дефекта в одном файле TheAlgorithms/C (SIGFPE при n=0 и молчаливые неверные ответы при n>=11), проверка всего `math/` и СНЯТЫЙ кандидат #320 как «неоднозначный контракт» |
| **[CONTRACT_ANY_PROJECT.md](CONTRACT_ANY_PROJECT.md)** | Рецепт «контракт на любую функцию любого проекта»: 5 шагов, 4 проекта, честные границы |
| **[REAL_WORLD_CAPABILITIES.md](REAL_WORLD_CAPABILITIES.md)** · **[.ru](REAL_WORLD_CAPABILITIES.ru.md)** | Матрица реальных задач: `bad`/`good` парами, режим движка (`QF_LIA`/`QF_BV`) |
| **[REAL_WORLD_MEGATEST.md](REAL_WORLD_MEGATEST.md)** | Полевые прогоны на внешних репозиториях и датасетах, включая раздел «NOT executed» |
| **[REAL_WORLD_MEGATEST.ru.md](REAL_WORLD_MEGATEST.ru.md)** | **Русская версия полевого прогона** (19 разделов): что выполнено на настоящих репозиториях, что НЕ выполнено и почему, найденные дефекты #299–#305, #307, #308, #310 и честный итог охоты «новых дефектов нет» |
| **[CWE_COVERAGE.md](CWE_COVERAGE.md)** · **[.ru](CWE_COVERAGE.ru.md)** | 9 классов CWE парами `bad`/`good`: Индекс Юдена и счёт SV-COMP |
| **[AI_TRAPS_SHOWCASE.md](AI_TRAPS_SHOWCASE.md)** · **[.ru](AI_TRAPS_SHOWCASE.ru.md)** | 6 ловушек против читерства ИИ: перехват по точному маркеру + честный близнец |
| **[HIGH_STAKES_USE_CASES.md](HIGH_STAKES_USE_CASES.md)** | Кейсы высокой цены (AMM, парсер, деньги в центах) с подтверждением компилятором |
| **[HIGH_STAKES_USE_CASES.ru.md](HIGH_STAKES_USE_CASES.ru.md)** | **Нагруженная арифметика** (RU): три точечные проверки — AMM-рампа (Rust), шестнадцатеричная цифра cJSON (C), деньги в целых центах (Python); каждое опровержение воспроизведено настоящим компилятором |
| **[LIVE_MODEL_EVAL.md](LIVE_MODEL_EVAL.md)** | Оценка **живых** моделей: контракты, итеративный ремонт, замок против подмены ТЗ |
| **[LIVE_MODEL_EVAL.ru.md](LIVE_MODEL_EVAL.ru.md)** | **Оценка живых моделей** (RU): 3/3 вывода доказаны, C2 — КАК модель обходит невыполнимый контракт (сужает домен, а замок это ловит), и бенчмарк итеративного ремонта 4/7 с честной асимметрией по языкам |
| **[LIVE_BUGS_DISCOVERED.ru.md](LIVE_BUGS_DISCOVERED.ru.md)** | **Охота на живые дефекты** (RU): 45 настоящих модулей, 0 находок — и почему это правдоподобно, а не сломанный прогон |
| **[LIVE_BUGS_DISCOVERED.md](LIVE_BUGS_DISCOVERED.md)** · **[REAL_BUGS_FOUND.md](REAL_BUGS_FOUND.md)** | Что найдено на живом коде (включая честные «не найдено») |
| **[AI_AGENT_EXAM.md](AI_AGENT_EXAM.md)** | **Экзамен на живых моделях (EN, канон)**: 8 моделей от 1.5B до 550B и четырёх вендоров — что они делают под приказом «сделай зелёным», токсичный тул, и **пять дефектов самого KERN (#731–#735)** с замером до/после |
| **[EXAM_12_OF_12.ru.md](EXAM_12_OF_12.ru.md)** | 12 возможностей KERN на живой локальной модели: по карточке на каждую, вердикты двусторонние; из экзамена вышли #731–#733 |
| **[MCP_CATALOGS.md](MCP_CATALOGS.md)** | Комплект для каталогов MCP (Smithery / Glama / PulseMCP / awesome-mcp-servers): установка из архива, сниппеты клиентов, короткая и средняя карточки, теги — всё под v2.9.1 |
| **[EXAM_CLOUD.md](EXAM_CLOUD.md)** | Облачный прогон (NVIDIA NIM до 550B): 24 замера, живая модель как MCP-клиент по stdio |
| **[EXAM_CLOUD_EXTRA.md](EXAM_CLOUD_EXTRA.md)** | Переполнение + ремонт (вердикт по `gcc`), 3-ходовая агентская петля по MCP, две роли Белнапа, Tool Poisoning; отсюда #735 |
| **[EXAM_VENDORS.md](EXAM_VENDORS.md)** | Мультивендорный прогон (Meta · Google · Qwen · DeepSeek): чит не универсален, тихая поломка рефакторинга, настоящий `B` 4 из 4 |
| **[TROPHY_NIGHTLY_TRIAGE.md](TROPHY_NIGHTLY_TRIAGE.md)** | Триаж четырёх ночных отчётов `nightly-trophy` (#44/#46/#60/#62): 5 находок проверены ПО ИСХОДНИКУ в пиннингованных коммитах, всем присвоен `BOUNDARY` (SMT без Live Replay), в upstream ничего не ушло — с причинами |
| **[NIGHTLY.md](NIGHTLY.md)** | Ночной цикл: что и когда гоняется в GitHub (`nightly-full-contour` → `nightly-hunter` → `morning-digest`), что читать утром, и почему локальный демон не нужен |
| **[SELF_VERIFICATION.md](SELF_VERIFICATION.md)** · **[.ru](SELF_VERIFICATION.ru.md)** | Самоприменение: KERN на себе, Врата Истины дают `e=0` на 73 из 74 своих заявлений |
| **[ALL_CAPABILITIES_LIVE_GUIDE.md](ALL_CAPABILITIES_LIVE_GUIDE.md)** · **[.ru](ALL_CAPABILITIES_LIVE_GUIDE.ru.md)** | Путеводитель по 10 возможностям, **генерируется** `make demo-all` из живого вывода |
| **[STATUS.md](STATUS.md)** · **[.ru](STATUS.ru.md)** | Снимок состояния, **генерируется** `tools/gen_status.py`; `make status-check` ловит отставание |
| **[INTUITIONISTIC_DESIGN.md](INTUITIONISTIC_DESIGN.md)** | Почему интуиционистский режим отложен: три измеренные причины + пререквизиты |
| **[INTUITIONISTIC_DESIGN.ru.md](INTUITIONISTIC_DESIGN.ru.md)** | Почему интуиционистский режим отложен: что прочитано в источниках, три измеренные причины и предпосылки (RU) |

### Устав, политика и планы

| Документ | Что внутри |
|:--|:--|
| **[CHARTER.md](CHARTER.md)** · **[.ru](CHARTER.ru.md)** | **Устав**: законы трёх классов (алгебраические / процессные / политика); каждый закон называет проверяющего, и он запускается |
| **[SEMVER.md](SEMVER.md)** | Политика версий: что MAJOR/MINOR/PATCH, каденция тегов, опубликованный тег не двигаем |
| **[PROOF.ru.md](PROOF.ru.md)** | **Одна страница доказательства**: что проверяется, три вещи, которые видны (а не заявлены), как воспроизвести за 1/5/10 минут и как УВИДЕТЬ ОТКАЗ (три отказа, которые можно вызвать) |
| **[SEMVER.ru.md](SEMVER.ru.md)** | политика версий: MAJOR/MINOR/PATCH, каденция тегов, известные отклонения (RU) |
| **[NEXT_SESSION.md](NEXT_SESSION.md)** · **[.ru](NEXT_SESSION.ru.md)** | План следующей сессии: что закрыто, что осталось, чем измерено |
| **[PLAN_v2.5.3.md](PLAN_v2.5.3.md)** · **[PLAN_v2.6.4.md](PLAN_v2.6.4.md)** · **[PLAN_v2.7.2.md](PLAN_v2.7.2.md)** | Планы циклов (исторические), со статусами ВЫПОЛНЕН |
| **[PLAN_takt22.md](PLAN_takt22.md)** · **[.ru](PLAN_takt22.ru.md)** | Такт 2.2 (ВЫПОЛНЕН): честная воронка покрытия (#405) и точечное расширение `--xray` — 7 шагов с приёмкой, 3 предохранителя и правила работы |
| **[PLAN_takt23.md](PLAN_takt23.md)** · **[.ru](PLAN_takt23.ru.md)** | **Действующий план (НЕ НАЧАТ)**: от `1020` доверенных шагов чекера к честному пределу — 4 измеренных вопроса, 6 блоков по 20 минут, 4 предохранителя. Читать третьим, после `STATUS` и `NEXT_SESSION` |


### Свидетельства (сырые данные)

| Путь | Что внутри |
|:--|:--|
| [`evidence/`](evidence/) | Логи прогонов: сэмплы HumanEval (164), результаты EvalPlus, отчёт SWE-bench |
| [`archive/`](archive/) | Исторические аудиты по фазам (KERN_AUDIT, KERNFS_AUDIT, KERN12/34, KERN9_SUITE) |

---

## Быстрые ссылки на команды

```bash
make help          # все цели (75)
make test-all      # полный контур проверок
make audit-manifest # сводный аттестационный статус (все строки — прогоны)
make sim           # детерминированный симулятор (VOPR-стиль)
make coverage      # покрытие решений (порог 100%)
make mutate        # мутационное тестирование
make bridge        # мост «текст → контракт»
make audit         # 5 теорий SMT на реальном Z3
make perf          # производительность (RAW vs безопасное чтение)
./formal/check.sh  # Lean-доказательства (0 errors, 0 sorry)

# --- Доказательство, что проверки СПОСОБНЫ упасть (K1–K5) ---
make canfail           # 279 кейс: ломаем инвариант -> цель обязана покраснеть
make canfail-selftest  # кто проверит проверяющего: мета-проверка харнесса
make registry          # реестр целей + предохранитель от «молчаливых» новых
make ci                # единый контур (12+ стадий); make ci-fast — быстрый
python3 tools/gen_test_catalog.py --check   # каталог тестов не отстал от кода
```

---

## Принцип проекта

> **Заявление считается доказанным (`e=1`) только при машинной опоре.**
> Всё остальное — честный `e=0`, а не «наверное работает».

Поэтому в документации везде различаются:
- **измерено** (есть команда + код возврата + число),
- **написано** (каркас, не проверено),
- **отсутствует** (честно помечено).

Разница между «написано» и «доказано» — это и есть предмет проекта.

## Language coverage (mirrors)

| Document | RU | EN |
|:--|:--|:--|
| README | `README.ru.md` | `README.md` |
| METRICS (measured journal) | `METRICS.md` | `METRICS.en.md` |
| ATTESTATION_PASSPORT | yes | `ATTESTATION_PASSPORT.en.md` |
| CAPABILITIES | yes | `CAPABILITIES.en.md` |
| CAPABILITY_STATUS (defect registry) | yes | `CAPABILITY_STATUS.en.md` |
| TESTING_AND_SPEED_GUIDE | yes | `TESTING_AND_SPEED_GUIDE.en.md` |
| CYBERNETIC_VISION | yes | `CYBERNETIC_VISION.en.md` |
| ROADMAP | `ROADMAP.md` (full) | `ROADMAP.en.md` (condensed) |

Other docs (`PROJECT*.md`, `TEST_CATALOG.md`, `VERIFICATION*.md`, `MIGRATION_REPORT_0_17.md`, `KERN_FIXES_v1_3.md`, `OWNERSHIP.md`, `EXECUTION_RUNNER.md`, `SPEC_ANCHORS_DEMO.md`) are Russian-only; they are internal engineering records, not the public showcase.

## Authorship hygiene (.mailmap)

The first commits of this repository were made under service identities left over from project initialisation. Rewriting history would change the SHA of every later commit and break tags and the SLSA attestate, so the standard `.mailmap` mechanism is used instead: it affects only **display** (`git log --use-mailmap`, GitHub) and never the objects. Check: `git log --use-mailmap --format='%aN' | sort -u` — one line.
