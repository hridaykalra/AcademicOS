# Development status

## Implemented

- Foundation window, profile lock and activation, schema migration ledger, development Arch recipe.
- Academic setup and editing, archival, active period, Today summary and database-only backup/restore.

- Syllabus units, topics and subtopics, editable text review, append-only import, leaf coverage and topic history.

## Verified

- Wayland startup to window shown took 344 ms for the foundation and 578 ms for the workspace build, one run each on the 8 GB development host. A separate foundation sample measured 63,489 KiB PSS and zero scheduler ticks over five idle seconds.
- A second Wayland launch exited successfully while the primary remained running. Window focus depends on compositor activation policy.
- Local Arch package built with dependency checks skipped. Clean installation and upgrade through pacman remain release checks.
- Eleven automated checks cover persistence, failed migration rollback, archive round trip, old-schema restore and academic setup, syllabus review and coverage through the visible Qt controls.

## Pending

- Finish the syllabus milestone with editing and reordering of saved nodes, structural change previews, topic notes and per-unit and term coverage. Then implement FocusForge, revision and planning.
- Backup rollback currently retains the previous database in the profile. An in-app rollback chooser and managed-file coverage remain pending.
- Run full laptop performance and accessibility gates with populated data. License, clean Arch install, screenshots and public release metadata remain open.
