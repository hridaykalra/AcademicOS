# AcademicOS 0.2.0 development candidate

The per-user launcher installation supports update and removal without taking ownership of the academic profile. The Arch package uses the same application entry point.

## Release checks

- Automated regressions cover calendar exceptions, planner capacity, attendance, report aggregation, DST, backup and migration.
- The timetable export was parsed by the independent Python `icalendar` reader with timed and all-day events, Unicode text and stable class occurrence identifiers across moves.
- The installer was exercised with a temporary XDG directory, including installation, migration from schema 8 to 10, launcher validation, a pre-migration backup and removal with the academic record left in place.
- The 0.2.0 Arch package built with dependency checks enabled. The extracted package and the updated Omarchy launcher both passed Wayland smoke tests.
- The populated reports query uses indexed joins for planned-session credit and interruption counts. Reports count only credited focus from finished sessions and preserve revised or archived history in date filters.

![Synthetic AcademicOS report with a focused-time chart and its daily values](images/reports.png)

## Open release gates

Publishing requires a maintainer-approved project license, repository and artifact signing decision. The plan also calls for independent student walkthroughs, manual assistive-technology checks, real suspend and resume, a representative import corpus and an installation and upgrade through pacman on a clean user account. Current Wayland and package results refer to the development machine.

Calendar export is a snapshot. Re-export after schedule changes and use the destination calendar's duplicate handling when importing. Reports use the system academic calendar zone. Revision consistency uses stored due decisions and excludes cycles that are still open on their due date.
