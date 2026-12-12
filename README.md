# AcademicOS

AcademicOS is an offline academic workspace for university students. The current development build lets you create programmes, academic years, teaching periods and subjects, choose an active period, review a text syllabus, record topic coverage and move those records with a ZIP backup.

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
5. Use **Data → Export backup** to save a ZIP. To replace the current workspace, use **Restore backup**, review the record counts and confirm. The prior database is retained locally.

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
