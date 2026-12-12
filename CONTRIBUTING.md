# Contributing to AcademicOS

Use Python 3.11 or newer and PySide6. The desktop target is Arch Linux with Omarchy on Wayland. Poppler supports PDF extraction and libnotify supports desktop reminders.

From the checkout, create a virtual environment and run the suite:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
python -m unittest discover -s tests -v
```

Keep interface logic in UI modules, transactions in application services, and policy calculations in engines. Add a new numbered migration when persisted tables change. For filesystem, plan or backup changes, exercise both the successful path and a failed write or stale input.

Use temporary XDG profiles and synthetic student data in tests, screenshots and bug reports. When reporting a problem, include the version, Qt platform, steps to reproduce, and a redacted error message.

License selection is pending maintainer approval. The development build and documentation do not state a public redistribution license.
