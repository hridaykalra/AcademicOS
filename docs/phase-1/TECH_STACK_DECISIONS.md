# Technology decisions

These are design commitments for the Linux release. Numerical budgets in the testing strategy are acceptance targets. Memory, startup and package size require measurements on the target laptop.

| Candidate | Trade-off for AcademicOS | Decision |
|---|---|---|
| Python, PySide6, Qt Widgets | Mature model/view, accessible standard controls, good parser ecosystem and a single application language. Interpreter and Qt carry startup cost. Heavy parsing needs process isolation. | Select. Customise a small collection of delegates, typography and spacing. |
| C++ and Qt Quick | Good Omarchy fit, native distribution and rich transitions. QML and C++ introduce a language boundary and document processing needs more integration. | Revisit if Widgets fails a demonstrated interaction or resource requirement. |
| Rust and GTK4 | Native toolkit, checked ownership and efficient core. Requires GTK model binding and Rust parser integration. Higher expected iteration cost for this small product. | Credible alternative for a team already maintaining GTK/Rust. [gtk-rs](https://gtk-rs.org/) |
| Rust and Tauri | System webview plus Rust commands gives strong CSS layout and reusable web skills. Adds IPC contracts, JS tooling and a Linux webview dependency. Bundle size alone cannot predict process-tree memory. | Defer. [Tauri architecture](https://v2.tauri.app/concept/architecture/) |
| SQLite, DuckDB, server database | SQLite matches small transactional edits and indexed range reads. DuckDB emphasises analytical workloads. A separate DB server adds service lifecycle and backup work. | Choose Python sqlite3 with handwritten parameterised SQL and numbered migrations. [SQLite WAL](https://sqlite.org/wal.html) · [DuckDB concurrency](https://duckdb.org/docs/stable/connect/concurrency) |

Qt for Python provides Widgets, model/view and platform integration. Ship only the modules used and verify the Arch package’s plugin availability on Wayland. Trial font scaling, focus traversal, fresh-start PSS and compositor compatibility in the foundation milestone. [Qt for Python](https://doc.qt.io/qtforpython-6/)

## Document feasibility

Use standard text decoding for TXT, python-docx paragraph styles and tables in document order for DOCX, and pypdf text extraction page by page for digital PDFs. Style names, numbering and indentation are hints. Tables can interleave distinct units and pages may lack meaningful reading order. For image-only or encrypted input, explain the limitation and offer paste/manual entry. Poppler’s layout text is a plausible fallback if a licensed fixture corpus shows a repeatable advantage. An embedded PDF reader or OCR adds rendering, packaging and quality-assurance work. Opening an explicitly selected local PDF externally meets the reading requirement. [pypdf extraction limitations](https://pypdf.readthedocs.io/en/stable/user/extract-text.html) · [python-docx document API](https://python-docx.readthedocs.io/en/latest/api/document.html)

## Charts, reminders and distribution

Use two small QPainter views for aggregated bars and a time-series line, backed by the same accessible data tables. Matplotlib offers export-rich scientific charts at extra import and rendering cost. Qt Graphs offers interactive series but expands module and licensing obligations. Revisit only when reports need richer interaction. [Qt Graphs](https://doc.qt.io/qt-6/qtgraphs-index.html)

Use QtDBus with the freedesktop notification service while the app is open. Delivery depends on the desktop service. In-app reminders and launch catch-up always work. Export selected exam/class events to ICS on demand. Sync and background services add permissions and conflict handling. [Desktop Notifications](https://specifications.freedesktop.org/notification/latest/) · [iCalendar](https://www.rfc-editor.org/rfc/rfc5545)

Ship an Arch PKGBUILD with a desktop entry and icon. Use system Python and Qt packages to receive distro fixes. Test dependencies in a clean Arch build root and a fresh Wayland user session. A source checkout with a virtual environment is the development path. Flatpak is a later cross-distro option requiring portal-aware external references. AppImage would shift Qt/plugin bundling and updates to the maintainer. [PKGBUILD](https://man.archlinux.org/man/PKGBUILD.5.en) · [Flatpak sandbox](https://docs.flatpak.org/en/latest/sandbox-permissions.html)

Propose GPL-3.0-or-later for the application subject to owner approval before publication. Inventory actual Qt modules, Python packages, fonts, icons and fixtures with their own notices, including binary redistribution obligations. Use installed fonts and original icons where possible. [Qt licensing](https://doc.qt.io/qt-6/licensing.html)

## Backup formats

Use a versioned ZIP, JSON manifest, SQLite online snapshot and optional immutable managed blobs. ZIP enables inspection and recovery with ordinary tools. SHA-256 detects accidental corruption but provides no sender authentication. For an encrypted portable copy, support wrapping the finished archive with the established age passphrase tool as an optional user-controlled step. Require decryption to a private local location before import in v1. Avoid building a cryptographic format or storing passphrases. [SQLite backup API](https://sqlite.org/backup.html) · [age](https://age-encryption.org/)
