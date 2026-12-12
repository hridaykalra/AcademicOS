# Project context

AcademicOS is an offline student workspace. FocusForge records study against the same subject and syllabus model used by planning and revision.

- **Stack.** Python, PySide6 Qt Widgets and local SQLite, with an Arch package and Wayland desktop ID.
- **Boundaries.** Widgets submit commands to a serialized worker. Application commands own domain validation and commits. SQL migrations and portable backup live under storage. Scheduling and revision policies run in pure engines.
- **Profile.** Private XDG directory, WAL and enforced foreign keys. The migration ledger verifies checksums. Academic structure is programme → year → configurable teaching period → subject.
- **Portability.** Versioned ZIP with a hashed online SQLite snapshot. A verified staged restore publishes a generation pointer, retaining the previous file.
- **Current state.** Working academic structure, syllabus, FocusForge, revision queue, exam planning, materials, reviewed document import, coursework, timetable, attendance, calendar export, reports and backup/restore with managed attachments. The full product contract is in `docs/phase-1/`. Current evidence and gaps are in `DEVELOPMENT_STATUS.md`.
