# AcademicOS

AcademicOS is an offline academic workspace. Keep each academic year's subjects, syllabus, daily checklist, assignments, study plan, focus sessions, and PDFs together.

On Omarchy, open Apps with **Super + Alt + Space** and search for **AcademicOS** after installation.

Use the action beside the list you are working on. Add subjects from **Subjects**, upload PDFs inside a subject’s PDF folder, and add assignments next to the title field. Switch academic years using the selector in the sidebar.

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

1. Choose **Create workspace** and enter your academic year's name.
2. Add your first subject. Choose **Paste syllabus**, paste all your units, and choose **Review paste**. Correct unit and topic names in the preview before saving.
3. On **Today**, pick a suggested topic, add one from the syllabus, or create your own task. Use **Complete & mark topic covered** if you also want to update syllabus coverage.
4. Open **PDFs**, choose a subject, and upload files directly or create a folder first. Choose **Open PDF** to preview a stored copy. Uploaded copies are included in backups.
5. In **Study Plan**, set the hours you can study, preview the next 14 days, and save the plan. Optional exam dates help prioritize topics.
6. Start the next block from **Today** or start a session in **FocusForge** for any subject. A syllabus topic or linked task can open FocusForge with the topic selected. FocusForge keeps one session open at a time.
7. Open **Assignments** to keep a separate checklist of assignments for this year.
8. Open **⋯** beside the academic year on any page to create or rename a workspace, or choose **Backup and restore**.

The profile lives in `$XDG_DATA_HOME/academicos` or `~/.local/share/academicos`. The ZIP contains readable academic data. Keep it somewhere private.

## Personalize the desktop app

Click **AcademicOS** in the sidebar, or press **Ctrl+,**, to open settings. Changes preview in the running app. **Save** keeps them for every workspace on this profile. **Cancel** discards the preview. The curved arrow resets one control. **Restore defaults** keeps your saved theme library.

In **Themes**, choose a palette or change individual colors. **Save as new theme** makes a named copy. **Update saved theme** applies edits to the selected custom palette. Follow system uses Qt's light/dark preference. Follow Omarchy reads the active local theme and falls back to the system palette when it is unavailable.

Import AcademicOS JSON or a Base16 YAML scheme from the [Tinted Theming collection](https://github.com/tinted-theming/schemes). The importer reads literal color values offline. The bundled palettes are original interpretations. When sharing an imported community palette, keep its author's credit and license with the export. An AcademicOS theme is UTF-8 JSON, up to 128 KB. It has this structure:

```json
{"format":"academicos-theme","version":1,"name":"Evening","colors":{"base":"#172022","ink":"#e6eeee","accent":"#89d4bc"}}
```

Optional color keys are `sidebar`, `panel`, `control`, `mute`, `border`, `hero`, and `marker`. Values are six-digit hex colors. Export includes the full palette. Typography, layout, and shortcuts are profile preferences.

In **Layout customization**, move Today sections up or down and uncheck optional sections to hide them. Today keeps first-time setup visible until you have a syllabus. **Ctrl+Shift+Z** toggles Zen mode and **Ctrl+Shift+B** collapses the sidebar. The AcademicOS menu remains accessible when the sidebar is hidden and includes page navigation. Set animation duration to **Off** for instant transitions.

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
