# BUILD №4 — execution and acceptance, 29.12.2026

Owner's current task overrides the Dec27 assessment-only handoff. Existing PR12 branch baseline: 828ed98c8294d470ad7bfd975e8a5b26bcc1c1fa. No new CMS/repository/staging/service. This file is evidence; the integrated knowledge checkpoint remains the current operating authority.

## Verbatim requirements being implemented

> Понятная русская навигация по реальным разделам: страницы, работы/объекты, статьи, медиатека; названия страниц в редакторе не зависят от H1, типа записи или технического slug.

> Каждый смысловой блок расположен в порядке сайта. Заголовок, текст, фото/галерея, alt, подпись, кнопка, её название, назначение и ссылка находятся рядом. Не заставляй владельца искать связанные поля в «Исходном содержании», других вкладках, списках DOM-путей или технических таблицах.

> Медиатека: доступ ко ВСЕМ файлам, а не первым 50; миниатюры, поиск, понятный выбор и замена, загрузка, корректные alt и связи с материалом. Не удалять используемые файлы и не повреждать оригиналы. Проверить реальную доступность всех 98 существующих активов.

> Использовать те же Astro-шаблоны, содержимое, стили, медиа и ссылки, что и публичный сайт. Preview обычного редактора должен показывать реальное представление страницы с изменениями черновика в desktop/mobile, не карточку H1/описания. Не заставлять Owner вручную искать ID GitHub Actions.

> Черновик из действующей/последней утверждённой версии должен быть доступен для дальнейшей редакции без повреждения ранее принятой версии. Ясные состояния «Черновик», «Готов к утверждению», «На сайте», дата и что именно изменено. Статус «На сайте» только по фактическому readback.

> Защита от частичного сохранения, гонок, повторных запросов и случайной потери данных. Устрани известный риск двух PATCH при перемещении блока и другие подтверждённые проблемы из handoff. Используй штатное версионирование Directus, если применимо, или минимальный корректный существующий механизм сохранения редакций. Не выдумывай утраченную историю версий.

> Выпускать только согласованное содержание по неизменяемому проверенному preview-артефакту с точным перечнем URL и точкой отката. Не публиковать 49 накопленных черновиков массово. Для реальной боевой публикации согласовать с Owner одно конкретное полезное изменение и показать его preview. Не выполнять бессмысленных тестовых правок на сайте.

> Проверить покрытие всех фактических типов страниц и блоков, не нескольких выборочных карточек. Сделать матрицу соответствия CMS→Astro и доказать, что нет потерянных/неуправляемых элементов.

> Реальный сохранённый черновик → корректный readback из Directus → точный responsive preview → согласование владельца → release → реальное публичное изменение именно разрешённого URL → подтверждённый возврат предыдущей версии. Без влияния на остальные страницы и сервисы. Никаких искусственных PASS.

> Проверить ошибки и доступы, private preview, auth/CSRF, media, ссылки, меню, формы, согласия, 75 МБ отправку проекта, SEO-политику, сохранение принятых HERO, PONSSE, 7 PARK и всех остальных материалов.

> Не трогай AUNELA, LINO, консультантов, n8n, OSINT, Redis, DNS/TLS, Traefik, кабинеты, резервирование и посторонние сервисы. Никаких новых платных услуг или внешних вызовов без необходимости и согласования.

## Plan and critical pre-audit

1. Verify exact successor and runtime identity; reuse known runner once, no reimport/title sync/FTPS reconnect.
2. Derive semantic block presentation from the existing accepted Astro DOM bindings, never infer that groups of 20 fields are semantic blocks. Keep immutable selectors internal. Verify complete 49/2342 coverage, explicitly account for protected shared functionality.
3. Fix paginated media and ordinary editor integration, preserve inputs on errors/tab navigation. Keep all existing file IDs and data untouched.
4. Remove the two-request reorder using one transaction through Directus batch API. Serialize app mutations and guard stale inputs, document direct API limitations rather than invent CAS.
5. Separate existing public index map from draft status and owner approval. Validate both index and noindex routes.
6. Audit the actual private preview/release transport, immutable artifacts and rollback before any claim of operational completion. Public repo Actions artifacts must never contain unpublished HTML/private media. Do not bypass required reviewers or widen credentials.
7. Test source and browser behavior, install only through verified admin-scoped backup/install/rollback, then verify actual persisted draft and exact preview before requesting one specific Owner release approval.

Pre-audit corrections: native versioning is disabled on all three runtime collections, versions=0 (fresh run 52518132018); do not claim history exists. Public artifacts containing draft data are unsafe even if HTML has noindex. Runner route is proven for bounded reads, not Beget admin installation. Existing open browser file manager is VPS root, not shared-hosting admin. Public source and all existing site content remain protected.

## Evidence already obtained

- Exact PR12 metadata and local source read: HEAD 828ed98c; e5907bd predecessor with unchanged editor JS.
- Owner authenticated Chrome /about/ inspected directly: preview only H1 + «Описание отсутствует», explicit non-layout disclaimer. No browser writes.
- Private runner Actions 52518132018, job 162480437915: schema read-only, content=49, blocks=137, files=98, versions=0; content/content_blocks/content_block_map versioning=false. Media types 66 JPEG/25 WebP/7 PNG; content.path unique index exists. Existing guessed admin deploy paths were not readable/executable: this is not proof no other route exists.
- No content import, SEO repair, CMS schema mutation, public release, provider/security change or restart performed.

## Acceptance tracking

All implementation and runtime criteria remain OPEN until evidence below is filled. Source checks do not close live acceptance. Existing 49/2342 transfer and title reconciliation remain CLOSED by prior authoritative evidence and will not be repeated.
