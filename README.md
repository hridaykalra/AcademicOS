# AcademicOS

AcademicOS is an offline academic workspace for university students. Organize subjects and syllabi, plan study around exams, and record focused sessions and revision outcomes with FocusForge.

![AcademicOS Today with a scheduled study block and revision queue from a synthetic profile](docs/images/today.png)

On Omarchy, open Apps with **Super + Alt + Space** and search for **AcademicOS** after installation.

Use **Add** at the top of the sidebar to create a workspace, add a subject, paste a syllabus unit, add PDFs, or create a to-do.

## Install on Omarchy without root

With system PySide6 installed, run this from the checkout:

```sh
python packaging/arch/install-user
```

Run the same command to update an existing user install. To remove the launcher and app, keeping your academic profile:

```sh
python packaging/arch/install-user --uninstall
```

## Run from a checkout

Use Python 3.11 or newer on Linux. If PySide6 is already installed, run the source entry point directly:

```sh
PYTHONPATH=src python -m academicos
```

For an isolated development environment:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
academicos
```

## Get started

1. Choose **Add → New workspace** and name the year. AcademicOS activates it for you.
2. Choose **Add → Subject**. Open that subject to paste a syllabus unit. Give the unit a title, then paste topics on separate lines or separated by semicolons.
3. Open **PDF folders**, choose a subject, and select **Add PDFs**. You can copy several PDFs at once. They are included in your backups.
4. Add a **To-do** and tick it off on Today. Today also shows syllabus coverage, due revisions, and your next planned study block.
5. Open **Study plan**, set your study hours, then build and save a plan. Add exam dates if you want the plan to prioritize deadlines. You can also start a session directly in **FocusForge**.
6. Use **Backup & data** to export a ZIP or preview a backup before restoring it.

Coursework, Timetable, and Reports are under **More tools**. For advanced setup, open **Detailed academic structure** in Workspace. **Import outline** still supports reviewed text, digital PDFs with Poppler installed, and DOCX.

The profile lives in `$XDG_DATA_HOME/academicos` or `~/.local/share/academicos`. The ZIP contains readable academic data. Keep it somewhere private.

## Build a development package on Arch

The project includes a local package recipe. The source archive must be regenerated after changes.

```sh
python packaging/arch/prepare-source
cd packaging/arch
makepkg -s
```

This is a development build. See the status document for checks completed on the target machine and for the current feature boundary.

## Test

```sh
PYTHONPATH=src python -m unittest discover -s tests -v
```

The tests use temporary profiles and Qt's offscreen platform. See `docs/phase-1/` for the product specification and roadmap.

## Reproduce the MVP performance fixture

Use a new temporary directory. The fixture contains synthetic records and never loads your existing academic profile.

```sh
fixture_dir=$(mktemp -d)
PYTHONPATH=src python tests/performance/qualify.py "$fixture_dir/academic.sqlite3" --seed
PYTHONPATH=src python tests/performance/qualify.py "$fixture_dir/academic.sqlite3"
```

See [the qualification results](docs/MVP_QUALIFICATION.md) for measured startup, planning, restore, and remaining checks.

## Troubleshooting

- **AcademicOS is absent from Apps.** Run the user installer again and reopen the launcher. Search for AcademicOS or FocusForge.
- **PDF extraction is unavailable.** Install Poppler to supply `pdfinfo` and `pdftotext`. For scanned or encrypted documents, use the manual review editor with text you can access.
- **A referenced file moved.** Open its subject folder, select the entry and use **Edit or relink**. A managed copy is independent of the original.
- **A preview is stale.** Generate it again after editing classes, exams, or availability. Resolve pin conflicts before applying it.

[Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Release verification](docs/RELEASE_CANDIDATE.md)
