# AcademicOS

AcademicOS is an offline academic workspace for university students. Organize subjects and syllabi, plan study around exams, and record focused sessions and revision outcomes with FocusForge.

![AcademicOS Today with a scheduled study block and revision queue from a synthetic profile](docs/images/today.png)

On Omarchy, open Apps with **Super + Alt + Space** and search for **AcademicOS** after installation.

Use the left sidebar to move between study, academic work and workspace tools. Press **Ctrl+K** to find a page by name or by a task such as “attendance” or “backup”. Today shows your next study block, due revisions and coursework.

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

## Use the workspace

1. Open **Workspace** and add a programme.
2. Select the programme and add an academic year. Select that year and add a teaching period within its dates.
3. Select the period and add subjects. Choose **Set active period** to show it on Today.
4. Open **Subjects**, choose the subject and select **Add or import outline**. Review the indented text and tree preview before saving. Select a leaf to update coverage or inspect its history.
5. In **Plan**, add exams and study hours. Generate a preview, check unscheduled work, then apply it. Start a saved block from Today or the agenda.
6. Record an optional outcome in **FocusForge**. The revision queue appears on Today.
7. In **Materials**, add a web link, reference an existing file, or keep a managed copy. Use **Subjects → Add or import outline** to review PDF, DOCX, or text syllabi. Digital PDF import requires Poppler. For scanned PDFs, paste OCR text into the review editor.
8. In **Coursework**, add an assignment or practical. Set a deadline and an optional reminder. Link a supporting file from the **Materials** editor.
9. In **Timetable**, schedule recurring classes, move or cancel individual meetings, and mark attendance. Classes reserve study time in Plan. Use **Export calendar** for a dated snapshot of selected classes, exams, deadlines or planned study.
10. In **Reports**, select dates, a teaching period or a subject. Activate a day or topic row to see its sessions. Progress covers coverage transitions, revision cycles and plan adherence.
11. Use **Data → Export backup** to save a ZIP. To replace the current workspace, use **Restore backup**, review the record counts and confirm. Managed copies travel with the backup. External file references may need to be relinked. The prior database is retained locally.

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
- **A referenced file moved.** Open Materials, select the entry and use **Edit or relink**. A managed copy is independent of the original.
- **A preview is stale.** Generate it again after editing classes, exams, or availability. Resolve pin conflicts before applying it.

[Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Release verification](docs/RELEASE_CANDIDATE.md)
