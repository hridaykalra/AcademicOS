# AcademicOS 0.2.1 development candidate

The per-user launcher installation supports update and removal without taking ownership of the academic profile. The Arch package uses the same application entry point.

## Release checks

- Automated regressions cover calendar exceptions, planner capacity, attendance, report aggregation, DST, backup and migration.
- The timetable export was parsed by the independent Python `icalendar` reader with timed and all-day events, Unicode text and stable class occurrence identifiers across moves.
- The installer was exercised with a temporary XDG directory, including installation, migration from schema 8 to 10, launcher validation, a pre-migration backup and removal with the academic record left in place.
- The 0.2.1 Arch package built with dependency checks enabled. The extracted package and the updated Omarchy launcher both passed Wayland smoke tests. A disposable fakeroot package database also completed pacman install, upgrade and removal, with a profile sentinel preserved. Signature, package dependency, and system hook checks remain specific to a clean system install.
- All ten schema generations restored from generated backups, including legacy format 1. A simulated full disk before publication preserved the previous backup and it restored successfully.
- Twenty labelled synthetic syllabi matched their expected outlines. They cover single-column PDF numbering, unassigned year-prefixed lines, and DOCX heading styles with numbered titles. A representative user-supplied corpus remains open.
- Thirty populated Wayland plan-cancellation trials measured 6.2 ms p95 for synthetic input dispatch and 52.4 ms p95 from click to cancellation. The maximum click-to-cancellation time was 92.2 ms.
- Qt exposes accessible names for the workspace, focus history, material search, timetable, and report tables. Keyboard operation and compact layout remain covered by the desktop tests. The desktop AT-SPI registry was unavailable during the live probe, so a screen-reader walkthrough remains open.
- The populated reports query uses indexed joins for planned-session credit and interruption counts. Reports count only credited focus from finished sessions and preserve revised or archived history in date filters.

![Synthetic AcademicOS report with a focused-time chart and its daily values](images/reports.png)

## Open release gates

The development install is ready for local use. The remaining checks depend on these inputs or approvals.

| Gate | Input or approval |
|---|---|
| Public distribution | Approve a license, supply the release repository or destination, and decide whether artifacts will be signed and by whom. There is currently no Git remote configured. |
| Clean Arch installation and driver checks | Provide a fresh Arch/Omarchy account or VM with package-install privileges. For real suspend and controlled cold startup, approve a test window or use a disposable machine. |
| Screen-reader and usability validation | Provide a screen-reader test setup or reviewer and two independent student volunteers for the first-plan walkthrough. |
| Representative PDF/DOCX import | Provide de-identified syllabi shared with permission so the review workflow can be checked against genuine layouts. |

Calendar export is a snapshot. Re-export after schedule changes and use the destination calendar's duplicate handling when importing. Reports use the system academic calendar zone. Revision consistency uses stored due decisions and excludes cycles that are still open on their due date.
