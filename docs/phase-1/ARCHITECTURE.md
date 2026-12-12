# Architecture and operational contracts

## One desktop process, one writer

Qt Widgets sends typed commands to application services. Services validate input, call pure scheduling/revision policies and use a SQLite unit of work. Commit first, then publish an in-process change signal carrying affected IDs and the data revision. Today, planner, topic inspector and reports requery their own read models. Closing a window never destroys an active session. FocusForge has no separate user, topic store, calendar or database.

| Boundary | Responsibilities and failure contract |
|---|---|
| Desktop/UI thread | Own widgets, selection, focus and lightweight formatting. Signals return immutable result records to the GUI. Ignore late results for obsolete view tokens. |
| Application services | Single serialized write queue with its own connection. Commands carry idempotency keys and expected revisions where stale edits matter. Roll back and expose actionable validation, disk-full or busy errors. |
| Read workers | Thread-local read connections, short snapshot transactions. Return paged results. Cancel on view close. Never hold a reader open while waiting for GUI input. |
| Planner | Read one consistent snapshot, compute away from GUI, preview diff. Apply on matching revision in one write transaction. If stale, re-preview. No hidden continuous regeneration. |
| Import worker | Short-lived child process, no DB handle, bounded CPU, memory and output, cancellation/timeout. Return source spans and draft outline only. Main process validates again on acceptance. |
| Platform adapters | Clock, suspend/resume, local file chooser, desktop opener, notifications and filesystem operations. Inject fakes for tests. |
| Storage | One OS user profile under XDG_DATA_HOME/academicos, private directory mode 0700 and files 0600. Keep rebuildable caches under XDG_CACHE_HOME. Keep settings in the profile for portability. |

## Critical transactions

**Study loop.** Start validates subject and optional topic, reserves the singleton session, creates its first segment and changes the linked block to started. A double click returns the original session. Pause closes the segment. Resume opens another. Finish closes active time, stores optional outcome and accomplishment, optionally records coverage, replays the leaf’s revision state and reconciles block credit. One commit updates all readers. If saving fails, keep finish inputs and allow the same command to retry. Corrections validate nonoverlap and replay affected projections in event order. Link session-generated events to their session and replace their effective values on correction with an audit trail. Manual independent topic events survive.

**Clock and recovery.** Use monotonic deltas while awake, civil instants for display. Checkpoint accumulated focus at most every 15 s during active study and immediately on pause, suspend and close. Listen to logind PrepareForSleep where available. After an unexpected heartbeat gap over 30 s, restart, backward wall jump or significant wall/monotonic divergence (>5 s), close at the last durable sample and pause. Offer to correct the uncertain interval. A clean close checkpoints and pauses. Launch never restarts credit automatically. Render elapsed as confirmed end minus start including pauses; flag clock anomalies for correction and ensure elapsed ≥ focused before reporting. Keep segment anchors consistent when repairing wall time. Use one second display ticks only while the running timer is visible.

**Import.** Check extension and actual container, 20 MiB input, 500 pages, 100 MiB expanded DOCX, 10,000 proposed nodes, 30 s worker timeout and 512 MiB worker address-space target (validate with fixtures). Reject encrypted archives, macro-enabled files, external entity resolution and unexpected embedded content. Never follow document links. Group DOCX styled headings, numbered unit markers and indented bullets; retain page/paragraph/table-cell spans and raw text beside suggestions. Unassigned lines go to a review tray. A draft is memory-only; cancel has zero academic side effects. A retry of the accepted command inserts once. New imports append, with title-collision warnings. Later imports never silently replace recorded learning.

## Files, privacy and recovery

Managed copies use chunked SHA-256, stage to a private temporary file, fsync and rename to an immutable content key, then commit the resource reference. Failed DB writes may leave an orphan safe for later collection. External files remain references unless the student chooses “include a managed copy.” Display destination before opening a link. Allow explicit HTTP(S) only and use desktop handlers without shell interpolation. For files, allow documents/images/text with recognised types, refuse executables/desktop launchers and offer reveal-in-folder for unknowns. No remote previews. Default notification text omits subject/topic names. No secrets needed for normal use. OS permissions and the user’s disk encryption protect different threats; a readable profile or plain backup exposes academic records.

**Portable backup protocol.** Hold the profile maintenance lock against restore, blob removal and other maintenance. Use SQLite online backup for a consistent standalone DB. Enumerate managed digests from that snapshot. Stream DB and matching blobs to a temporary ZIP; include format/schema/app versions, byte sizes, per-file hashes and counts in manifest.json. Check free space, stream-verify, fsync and rename in destination directory. External paths appear in a relink report. Cancellation never replaces an existing good backup. Keep user exports until explicit removal. Keep the last successful automatic pre-migration generation until the next verified upgrade.

**Restore protocol.** Pause study, drain writes, secure pre-restore snapshot, then validate in a sibling staging directory on the profile filesystem. Refuse absolute or traversing paths, links, duplicate/case-colliding entries, extra members, invalid schema shape, newer versions and checksum/size mismatches. Enforce streaming quotas (defaults 4 GiB expanded, 50,000 entries; preview and explicitly raise legitimate size limits). Open imported SQLite defensively with extensions disabled and trusted_schema off. Compare objects to the allowlisted schema for that version before performing migrations. Run integrity/FK checks, schema migrations, domain and blob verification. Show record counts and missing external paths before confirming replacement. Keep profile generations as sibling directories; switch a short CURRENT generation pointer by same-filesystem atomic rename with file and directory fsync, then reopen. Startup uses the last committed generation and can revert a failed reopen. Old generation stays available for rollback. Never merge by integer ID. [SQLite snapshot API](https://sqlite.org/backup.html)

## Repository map proposed for Sol

| Path | Ownership |
|---|---|
| src/academicos/__main__.py, bootstrap.py | CLI entry, application lock, migrations, clock and dependency wiring |
| src/academicos/domain/ | Immutable academic IDs, intervals, session states, enums and validation |
| src/academicos/application/ | Commands and transactions grouped by workspace, syllabus, study, planning, materials and calendar |
| src/academicos/engines/ | Pure planner, revision, weakness and analytics calculations |
| src/academicos/storage/ | Connection factory, migrations, SQL repositories, projections, snapshot reader |
| src/academicos/ui/ | Shell, Today, subject inspector, plan, focus, reports, settings and shared design tokens/delegates |
| src/academicos/workers/, adapters/ | Parsing, backup, clocks, timezone, notifications and external file handling |
| tests/{unit,db,integration,ui,fixtures,performance}/ | Policy examples, migration databases, synthetic histories, parser fixtures and GUI flows |
| docs/, packaging/arch/, assets/ | Decisions, user guides, original icons, distribution recipe and desktop metadata |

Domain and engines import no Qt, SQL or filesystem services. UI never emits SQL. Prefer explicit typed dataclasses and enum values; version persisted reason codes. Keep SQL next to the query owner. Use a single injected clock per operation, structured local logs without titles, note bodies or paths, and no network client in the core. A single next-deadline timer handles reminders, rearmed after mutations, clock changes and wake. At startup show one catch-up summary. Use grouped queries and lazy model pages (100 rows); refresh only affected IDs after a write.
