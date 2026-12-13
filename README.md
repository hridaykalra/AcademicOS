# AcademicOS

AcademicOS is an offline desktop app for students. Give each academic year its own workspace, paste your syllabus, and pick topics for today’s checklist. Your assignments, focus sessions, and subject PDFs stay together on your computer.

## Clone and install on Omarchy or Arch Linux

Open a terminal and run these commands. The first line installs the system dependencies. The last line installs AcademicOS and adds it to your app launcher for your user account.

```sh
sudo pacman -S --needed git python pyside6
git clone https://github.com/hridaykalra/AcademicOS.git
cd AcademicOS
/usr/bin/python packaging/arch/install-user
```

**Open your app launcher, search for AcademicOS, and press Enter.** On Omarchy, **Super + Alt + Space** opens Apps.

## Your first study session

1. Choose **Create workspace**, name your academic year, and add your first subject.
2. Open the subject and choose **Paste syllabus**. Paste your units, choose **Review paste**, edit the topics, and save. Commas, full stops, semicolons, and line breaks separate topics. Put a phrase in double quotes to keep it together, such as “Demand, supply and prices”.
3. Choose **Add to Today** on a topic. Open **Study Tasks** to see your checklist, or start a timed session in **FocusForge**.

**Today** shows your workspace statistics. Use **PDFs** to store handouts by subject and folder, **Assignments** for deadlines, and **Study Plan** to plan around your availability and exams.

## Settings and backups

Click **AcademicOS** in the sidebar to change themes, fonts, layout, or shortcuts. Open **⋯** beside the academic year and choose **Backup and restore** to export your academic data and uploaded PDFs.

## Update or uninstall

To update, open a terminal in the cloned `AcademicOS` folder and run the following commands.

```sh
git pull --ff-only
/usr/bin/python packaging/arch/install-user
```

Reopen AcademicOS from the launcher. To uninstall, run the following from the same folder. Your workspaces and files stay on your computer.

```sh
/usr/bin/python packaging/arch/install-user --uninstall
```

<details>
<summary>Developer commands and theme file format</summary>

With the system dependencies installed, run the app from the checkout or run its tests with the following commands.

```sh
PYTHONPATH=src /usr/bin/python -m academicos
PYTHONPATH=src /usr/bin/python -m unittest discover -s tests -v
```

To build the Arch development package, run `python packaging/arch/prepare-source`, then run `makepkg -s` in `packaging/arch`.

The theme editor imports Base16 YAML or AcademicOS JSON. An AcademicOS theme is a UTF-8 JSON file up to 128 KB. Colors use six-digit hex values.

```json
{"format":"academicos-theme","version":1,"name":"Evening","colors":{"base":"#172022","ink":"#e6eeee","accent":"#89d4bc"}}
```

Additional color keys are `sidebar`, `panel`, `control`, `mute`, `border`, `hero`, and `marker`. When sharing community palettes, include the original attribution and license.

</details>

[Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Performance checks](docs/MVP_QUALIFICATION.md)
