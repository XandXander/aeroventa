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

## Source result and critical final audit (29.12, continuing)

Source candidate `452749a9af733af10641f62a74d36312d34404d4` is on existing PR12; not merged/deployed. Later UI corrections and this evidence are a successor of it, not a different product/branch. New helper stays in the existing PHP application; snapshots/locks/catalog stay under its existing private directory. No CMS schema, accounts, roles, tokens or public content were changed.

| Requirement | Where and action actually performed | Observed evidence / remaining limit |
|---|---|---|
| All page types and bindings | Generated catalog from accepted compiled Astro plus existing blueprint; opened all 49 pages through UI | 49/2342 source bindings, 222 semantic groups; 147 page/viewport checks at 1366/390/320; no overflow/errors. Mock API explicitly recorded. Actual installed UI remains OPEN. |
| Stable Russian page names | Opened page collections using route-owned catalog labels | Names stay independent of edited H1. Pages/works/articles/media navigation implemented. |
| Related fields in site order | Every existing mapped field rendered once in semantic page groups | 2342 fields per viewport. No DOM paths/old baseline text in ordinary field labels. Existing internal 20-field storage chunks are retained, hidden behind page-level transaction. |
| Media | Searched fixture library for the 98th file; PHP pagination fixture covers 251 records | All fixture files searchable, lazy thumbnails and picker implemented. Actual accessibility/bytes of all 98 production assets NOT independently accepted here. |
| Safe saves and concurrency | Browser conflict then retry, PHP fixture two-block update, stale/foreign relation rejection | Inputs survive tabs and 409; one nested PATCH for page save; one batch PATCH for reorder; one nested PATCH for block create. Per-record cross-session app lock. This is not atomic CAS for writes outside this PHP app; actual Directus transaction/ACL tests remain OPEN. |
| Draft after approval and history | Implemented pre-mutation graph snapshots, explicit new draft, compare and restore to draft | Snapshot captures text, IDs, media references/order and pre-approved record; original media never overwritten. Native versions were disabled/zero; no past history claimed. Restoration refuses changed graph composition rather than silently substituting relations. Full production artifact+graph rollback still OPEN. |
| SEO independence | Removed approval's forced index/sitemap true; render uses versioned existing 48/privacy policy | Index and noindex output guards/self-tests pass. Draft rendering remains noindex/excluded regardless of public flags. No CMS/public SEO values written. Static V13 checker updated to enforce output isolation rather than require stored public flags to be false; draft/auth/approval/HTML/knowledge gates retained. |
| Real exact private preview | Existing real draft workflow was actually run by source trigger | Run 52521232964: FAIL at media staging, authenticated `/items/content` HTTP403. Astro draft render did not run; NOT PASS. Existing ordinary fake H1 card removed in source; no exact preview claimed. Private immutable artifact transport remains unaccepted; do not upload unpublished HTML/media into public repo artifacts. |
| Release and rollback | Read existing workflow/deployer/restore and ran isolated deployer self-test | No live release or restore requested. `live_confirmed` no longer inferred from GitHub success alone. Independent live readback/receipt integration remains OPEN. |
| Protected shared UI and functions | Inventory identifies header/menu/footer/forms/consents/project delivery separately; source diff checked | These remain NOT managed by the new ordinary editor. They require a scoped approved release. Full required global editability is OPEN, not passed by hiding it. Existing public HERO/PONSSE/7 PARK, forms, 75 MiB handlers and consultant source not modified. |
| Install and owner acceptance | Verified installer in CI; tried reading existing provider control panel | Admin-scoped hosting backup/install/rollback not verified. Panel read blocked by auto-review interpreting “не трогать кабинеты”; exact clarification requested, pending. No provider write or workaround. |

### Exact checks / failures

- Installer source CI **52521232958**, job **162490904662**: all six PHP syntax checks, PHP source-fixture tests including 251-item pagination/two-block nested save/snapshot/stale+foreign requests, JS syntax, allowlist/ZIP hashes PASS. Artifact SHA256 `dc921d27fb7da4ab0cd9c619312e34bf0b7d0974642cdb81b010981ced0b690a` refers ONLY to `452749a9` installer, not later successor.
- Complete Astro binding contract **52521232961**, job **162490904768** PASS; selective source gates **52521233001** PASS. These are source checks, not production E2E.
- Local Chromium source QA: 147/147 route/viewport checks, 2342 fields each viewport, all 98 fixture images searchable; pending inputs survive tab switches and conflict; exactly one mutation request per save attempt. Machine proof includes hashes of tested JS/CSS and `mocked_api=true`, `runtime_evidence=false`.
- Real draft read **52521232964** and inventory **52521246931** fail HTTP403 with existing Build Reader route. No new token or access expansion attempted. Do not repeat title sync/import/FTP preflight to fix this.
- Full implementation **52521246910** fails existing mail-failure/retry fixture (200/409 observed vs 503/200 expected); production mail handlers and tests were not modified. Baseline `828ed98c` already has failed implementation run **52120114502**; no claim that the new editor caused or fixed that separate failure.
- V43 **52521247012** first stopped at stale V13 stored-robots/sitemap string assertions. Corrected those assertions to output noindex/sitemap safety per current Owner standard; do not report the old failed run as a new PASS. Latest complete CI must be read separately.

### Single continuation point

Await the already-requested narrow permission to read the existing Beget hosting panel for `aeroventa-admin` only. Then verify the actual existing private config/capabilities without displaying secrets and resolve the existing Build Reader 403 using proven canonical routes; no new keys, generic sudo, proxy/ACL bypass or neighboring services. Confirm a private exact artifact transport and admin-scoped backup/install/rollback BEFORE installing the candidate. Complete real save/readback/private Astro preview and full shared-element management. Only after a reviewable exact preview exists request Owner approval of ONE useful public change, then publish/readback/rollback. Do not mark BUILD4 or any production acceptance closed. Do not restart completed 49/2342/title reconciliation or research from zero.


## Approved access recovery implementation (not yet runtime acceptance)

Owner explicitly approved opening only the existing AEROVENTA hosting panel for admin backup/install/rollback and restoration of exactly the read-only Build Reader using the existing Actions secret (no new key). Metadata evidence 52524556580: one administrator, zero static tokens, absent Reader. The precise approved plan is BUILD4_READER_REPAIR_PLAN_20261229.json. PHP callback authenticates GitHub RS256 OIDC against fixed official JWKS, immutable numeric repository/owner identity, workflow/ref/source and expiring Owner operation; only the existing Owner session authorizes CMS administration. Credentials are never returned or logged. Exact missing user/role/policy IDs only, nine read scopes; image-only file filter; public-safe settings fields. Failure removes only created actors; successful completion must include content/media reads and denial of writes/users/roles/policies/permissions/requests/publication jobs. This adds no public endpoint with CMS credentials and no new privileged persistent secret. Native PHP fixture and actual runtime results are separate gates. Source private-artifact encryption and revision contract are preparation, not a working end-to-end preview claim.


## Runtime installation checkpoint — acceptance remains OPEN

Both narrow Owner approvals received. Exact 233cb7db installer CI 52529268664 PASS, native bootstrap/helper lint CI 52531773461 PASS. On Beget hosting xanders@comet only aeroventa-admin/private and aeroventa-admin/public_html selected, archive AEROVENTA_ADMIN_BEFORE_BUILD4_20261229.zip created 16:21:43 MSK, UI 1.5 MB/mode600, outside web root. Existing GitHub artifact 18148402139 (inner ZIP SHA c4b41f4d2ff8248a52535ff77c9324f935c7792d00f486b144ea7177b87a2fbd) fetched and both archive/payload checks enforced server-side using existing private config token. Owner-session authenticated helper reported successful installation of26 allowlisted files and preserved previous webroot in .build4-public-before-233cb7db. Private config/auth settings retained. No CMS/public site writes. Existing .user.ini and cgi-bin copied unchanged. One-shot helper remains authenticated and refuses repeat after private receipt exists. Full archive restore/rollback drill NOT performed.

After installation /admin displays new login text but the Owner session no longer authenticates (also confirmed by authenticated installer GET refusing access). Do not invent the cause or call runtime UI accepted. Reader restore NOT started; no roles/users/policies/token writes. Need Owner sign-in to the existing editor, then open Publication > service reading and execute exactly the already approved Reader repair. Last source a74d86b7 includes only linted one-shot installer documentation/source over installed editor233. Local147 source Chromium checks repeated successfully with final JS; still mock API evidence only. Exact private preview, full globals, real save/readback/media proof, release and rollback remain OPEN as previously listed. No repeated imports/title repair/FTPS diagnostics. Machine checkpoint BUILD4_RUNTIME_CHECKPOINT_20261229.json includes paths/hashes/source and observed receipts.
