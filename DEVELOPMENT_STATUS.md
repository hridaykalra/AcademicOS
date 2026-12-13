# Development status

## Implemented

- Foundation, academic structure and database-only portable backup and restore.
- Reviewed text outlines, saved syllabus renaming and sibling reordering, child insertion and archival, topic notes, leaf coverage and history.
- FocusForge subject and leaf sessions, durable checkpoints, restart-to-paused recovery, optional outcomes and audited corrections.
- Revision ladder, manual requests, repeated-difficulty reasons, historical replay after corrections and a Today queue.
- Whole or selected-scope exams, recurring availability and calendar exceptions, deterministic 14-day plan previews, pinning and moves, shortfalls, missed-block catch-up and direct start from a planned block.

- Materials with subject and topic links, search, tags, referenced files and deduplicated managed attachments. Portable backups include managed copies.

- Reviewed PDF and DOCX syllabus drafts with source labels, bounded extraction and editable preview.

- Coursework for assignments and practicals with deadlines, notes, linked materials, distinct finished and submitted states, and opt-in reminders while the application is open.

- Weekly timetable with dated moves and cancellations, attendance thresholds, planner commitments and iCalendar export.

- Reports for daily and subject-level focus, session drilldowns, coverage transitions, revision cycles, plan adherence and attendance.

- The sidebar contains the workspace selector, Today, Subjects, PDFs, Assignments, Study Plan, and FocusForge. Today shows the next planned block or the open focus session. Creation actions sit beside the relevant content. The first-use flow offers **Create workspace** on pages that need a year.

- Workspaces are separate academic years with editable syllabus previews, stored original text, a daily checklist with up to three syllabus suggestions, topic-based coverage, and subject PDF folders.

## Verified

### 0.12.0 student workflow review

- **Product pass.** Exercised first use, two years with shared subject names, unit-wise paste and edit, local-date tasks, explicit coverage and PDF storage. Added regression checks for pasting more topics into an existing unit, cancelling and retrying that paste, duplicate PDF names, and deleting an assignment during an edit.
- **Interface pass.** Inspected the six sidebar pages, subject and folder details, backup, and the paste and task dialogs with disposable profiles at 1366 × 768 and 800 × 600. Rechecked compact pages with 150% application text. Year actions are available throughout the app. Wrapped cards, checklist buttons and empty Study Plan layouts now accommodate their content. [Unit paste preview](docs/images/paste-unit-topics.png) · [Compact PDF folder](docs/images/pdf-folder-compact.png)
- **Fresh review.** Removed the original handout, reopened its stored copy and read its text through the AcademicOS Qt preview on Wayland. A crash during preview destruction led to a document lifetime fix. Six consecutive opens and closes passed. Restoring a different profile with reused year IDs cleared the earlier assignment draft and returned to the restored Today screen.
- **Release.** All 65 tests passed. Verified the Arch package contents against all 47 source modules, validated the desktop entry, updated the Omarchy user installation and opened the installed launcher with a temporary populated profile. The native viewer check used an unencrypted PDF. Password-protected PDFs and installations without Qt PDF use the external desktop handler.

- The 0.11.0 functional pass checked fresh setup, syllabus creation and editing, coverage and task independence, PDF upload and opening, and workspace isolation. A failed coverage write now reverts the checkbox and reports the error beside the syllabus.
- The visual and fresh-review passes used temporary profiles at 1366 × 768 and 800 × 600, with empty screens and a long-name fixture containing six units and 144 topics. They identified overlapping unit progress text and a PDF action below the fold. The revised screens show one progress value per unit and keep the open action visible for a single PDF at 800 × 600.
- The 0.11.0 Arch package built, and the installed Omarchy launcher opened on Wayland with a temporary populated profile.

- The 0.10.0 returning-student fixture used two academic years and 21 subjects, including a subject name shared by both years. Checks covered filtering subject cards, finding a nested PDF from its subject page after the source file was removed, retaining an unsaved assignment edit across year switches while the app was open, and editing a task linked to an archived subject. The Arch build and installed Wayland smoke test passed.

- The 0.9.0 first-use walkthrough covered an empty profile, a year with no subjects, and populated libraries at laptop and compact widths. Local actions replace the shared Add menu. The Arch package built, and the installed Omarchy launcher opened on Wayland with a fresh profile.

- The desktop acceptance workflow covers workspace creation, syllabus paste and corrections, task completion and explicit coverage, PDF upload and reopening, and workspace switching at 1366 × 768. Compact checks run at 800 × 600. The study workflow verifies plan preview and save, starting a block from Today, workspace switching during a session, and explicit coverage on finish.
- The integrated build reached window shown in 580 ms in a single Wayland smoke test. An earlier foundation sample measured 63,489 KiB PSS and no measurable CPU use over five idle seconds.
- The pure planner generated a 14-day preview for 500 synthetic leaves in roughly 0.20 s in a single sample. The database and UI were outside that measurement.
- The 0.8.0 Arch package built with dependency checks enabled. The updated Omarchy launcher opened on Wayland. On a temporary schema 11 profile, it preserved the existing academic year, advanced to schema 12, and wrote a valid pre-migration backup.
- All 59 tests passed. Release checks included matching Subject and PDF libraries with eight subject cards, keyboard navigation into a PDF subject, distinct stored copies for identical filenames, and opening PDFs after the original files were removed.
- Reviewed populated layouts at 1366 × 768 and 800 × 600, including a 150% font check at 800 × 600. Verified the assignment checklist across two years and restored both years, a completed study task, a completed assignment, its syllabus topic ID, a PDF folder, and the stored PDF bytes into a disposable profile.

- [MVP qualification](docs/MVP_QUALIFICATION.md) records the populated-profile performance and recovery results.

## Pending qualification

- Finish the manual accessibility, real suspend, independent student and clean package-install gates. The populated-profile and automated recovery results are documented above. Current planner limits include system-zone calendar settings, an approximate capacity calculation and user-confirmed repair through preview. FocusForge uses timer and clock-gap detection for suspend recovery. Real suspend and resume remain unverified.
- The 0.2.1 development candidate includes the roadmap features through reports. See the release checklist for publishing prerequisites and the remaining representative document corpus.
