# Development status

## Implemented

- Foundation window, profile lock and activation, schema migration ledger, development Arch recipe.
- Academic setup and editing, archival, active period, Today summary and database-only backup/restore.

## Verified

- Wayland startup to window shown took 344 ms for the foundation and 578 ms for the workspace build, one run each on the 8 GB development host. A separate foundation sample measured 63,489 KiB PSS and zero scheduler ticks over five idle seconds.
- A second Wayland launch exited successfully while the primary remained running. Window focus depends on compositor activation policy.
- Local Arch package built with dependency checks skipped. Clean installation and upgrade through pacman remain release checks.
- Ten automated checks cover persistence, failed migration rollback, archive round trip, old-schema restore and academic setup through the visible Qt controls.

## Pending

- Syllabus tree, reviewed text import, leaf coverage and topic history are the next milestone. FocusForge, revision, planning and the rest of the MVP follow.
- Backup rollback currently retains the previous database in the profile. An in-app rollback chooser and managed-file coverage remain pending.
- Run full laptop performance and accessibility gates with populated data. License, clean Arch install, screenshots and public release metadata remain open.
