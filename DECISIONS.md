# Decisions

- **Use the Phase 1 stack.** Python and Qt Widgets preserve the handoff's architecture and support native, offline deployment on Omarchy.
- **Use Linux file locking for ownership and Qt local sockets for activation.** The kernel releases ownership on process exit. The secondary launcher requests activation without opening the database.
- **Roll back pending schema changes as a group.** Contiguous, checksummed migrations are applied in one SQL transaction. A failed upgrade preserves the previous committed database and ledger.
- **Use generation files for the database-only archive.** Restore stages and validates an independent database, then atomically switches a small pointer. Version 1 materials work must extend that generation to include managed files.
- **Stage local package sources.** The package recipe uses an archive of the current source tree. A public release needs a versioned source URL, verified digest and approved project license.
