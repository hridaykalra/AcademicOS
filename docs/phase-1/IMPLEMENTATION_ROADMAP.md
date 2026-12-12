# Implementation roadmap for Sol 6

Each row is a mergeable milestone with a user-visible exit test. Estimates are engineering days for one experienced implementer with review and a working Linux test machine. Re-estimate after the foundation and planner milestones. The critical path runs through storage, learning evidence and plan repair.

| Phase / effort | Scope and principal files (under src/academicos unless specified) | Dependencies and database delta | Required proof / definition of done | Main risk |
|---|---|---|---|---|
| 1. Foundation, 3–5d | Entry point, XDG profile, single instance, accessible shell, error surface, Arch/Wayland smoke. bootstrap.py, ui/shell, storage/migrate, packaging/arch. | None. Migration ledger, settings, revision counter and receipts. | Clean install opens offline; second launch activates existing window; migration fault rolls back. Capture 8 GB baseline before more imports. | Qt plugin mismatch or expensive startup. |
| 2. Academic structure and safety, 5–8d | CRUD/archive, active term, generation-based backup/restore. application/workspace, storage/backup, ui/settings. | 1. Course, year, semester, subject. | Restore into clean profile and preserve IDs; interrupted swap and newer schema leave original usable. | Backup appears valid but omits required files. |
| 3. Syllabus, 4–7d | Units, leaf tree, manual/text import, review sheet, coverage, inspector notes/history. domain/syllabus, workers/text, ui/subjects. | 2. Unit, topic, topic_event, note. | Cancel writes zero rows; accepted draft replays once. Uneven tree, archive and split denominator tests pass. | Container and child double-counting. |
| 4. FocusForge, 5–8d | Timer segments, subject selection, optional leaf, pause, restore-to-paused, outcome sheet and audited edits. application/study, adapters/clock, ui/focus. | 3. Session, segments, interruptions, outcomes and edits. Defer optional block FK until 6. | Crash, suspend and restart retain only confirmed time. Finish retry records one outcome. Keyboard-only finish accepted. | Miscrediting sleep or pauses. |
| 5. Revision and Today, 3–5d | Due-date ladder, evidence reasons, review queue, Today lists. engines/revision, engines/weakness, ui/today. | 4. Revision projection and dated decision history. | Again/Good example and late correction replay pass. A covered topic can appear due. | Showing a self-report as a mastery score. |
| 6. Exams and planner, 7–12d | Exam scope/calendar, weekly availability and exceptions, preview, pins, capacity, misses and repair, launch from block. engines/planner, application/plans, ui/plan. | 2–5. Exams/links, availability, exceptions, plan versions, blocks and membership; rebuild sessions/events as needed for new FKs. | First-afternoon journey works after restart. Golden allocations deterministic. Deficit visible, pins preserved, stale apply rejected and obsolete blocks excluded. | Hidden overbooking or duplicate work. |
| 7. MVP qualification, 3–5d | Synthetic sample fixture, onboarding copy, keyboard/scale audit, test packaging and recovery. tests/integration, tests/performance, docs/. | 1–6. No new tables. | MVP gates in testing strategy pass on target hardware; downloadable test build includes working backup. | Benchmarks measured on developer workstation only. |
| 8. Materials, documents and work, 5–9d | Digital PDF/DOCX reviewed import, resource references/managed copies, tags, search, coursework and optional reminders. workers/documents, application/library, ui/coursework, adapters/notifications. | 2,3,6. Coursework, resources/links, tags/joins and reminder deliveries. | Corpus imports reviewed correctly, managed blob round trip and cancellation pass. Broken paths can be relinked. | Parser memory spikes and dangling blobs. |
| 9. Classes and attendance, 4–6d | Weekly rules, moved/cancelled occurrences, attendance thresholds, calendar export and planner capacity integration. application/calendar, ui/classes, adapters/ical. | 6,8. Class rules/exceptions and attendance. | Moving a class invalidates capacity; unknown/excused excluded from percentage. ICS round trip in an independent reader. | DST and recurrence identity. |
| 10. Reports and release, 5–8d | Aggregates, accessible charts and drilldown, clean package, notices, screenshots, upgrade/restore rehearsal. engines/analytics, ui/reports, packaging/arch, docs/. | 1–9. Add measured indexes only. | Full v1 gates pass; release candidate install, launch, upgrade and uninstall exercised from published instructions. | Misleading aggregates or packaging regressions. |

MVP spans milestones 1–7 (30–50 engineering days). Version 1 spans 8–10 (14–23 more days). Hardware access, independent user testing and public release approvals can add calendar time. Add fixtures and narrowly scoped migration tests within each milestone. Do not leave recovery work until packaging.

## Public repository and release

Use a short README opening with the student journey and a real screenshot of Today. Follow with supported Linux environments, installation, launch, a 2-minute sample walkthrough, offline storage/backup location, known limitations and links to guides. Keep build prerequisites in packaging metadata and developer setup in CONTRIBUTING. Document schema ownership, scheduling examples, accessibility, bug reporting with scrubbed logs and reproducible perf fixtures. Capture Today, outline review and plan shortfall on synthetic data at laptop resolution. Include alt text and the tested version.

Release engineering should make the following README commands true and test them in a clean Arch environment before publishing. After cloning the published release and entering its repository root, a shell block should contain these standalone lines:

    cd packaging/arch
    makepkg -si
    academicos

The release recipe must resolve the matching source tarball and verified digest. Supply a separate copy-paste clone/checkout block with the actual repository URL and release tag once assigned. For development the planned contract from a checkout is:

    python -m venv .venv
    . .venv/bin/activate
    python -m pip install -e '.[dev]'
    python -m pytest
    python -m academicos

Use semantic release tags, independent monotonic DB schema versions, changelog, checksums and migration/rollback notes. Run unit/DB/UI checks on PRs, build from a clean Arch environment for release, publish artifacts only after a human release decision. Start private test builds at 0.x; label 1.0 after the full gate. Postpone OCR, multi-device synchronization, automatic timetable feeds, embedded reading/annotations and solver-based optimisation until a documented student need and measured limit justify them.
