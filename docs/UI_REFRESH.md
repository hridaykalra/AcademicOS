# AcademicOS 0.3.0 interface refresh

The sidebar groups study, academic work and workspace tools. The new layout takes cues from Todoist's Today view, Things' day-based organization and Linear's grouped sidebar. [Todoist Today](https://www.todoist.com/help/todoist/get-started/plan-your-day-with-the-today-view-UVUXaiSs) · [Things](https://culturedcode.com/things/) · [Linear sidebar](https://linear.app/changelog/2024-12-18-personalized-sidebar)

- Today guides new users to workspace setup, opens planning when there is no saved study block, and starts the next saved session when there is one.
- Start a due review from Today, or open coursework to act on approaching deadlines.
- Switch teaching periods from the sidebar. Press Ctrl+K to search for pages by name or common terms such as attendance, exams, and backup.
- At smaller window widths the sidebar collapses to an icon rail. Page labels remain available to assistive technology and as tooltips. Content can scroll when a form needs more room.
- FocusForge gives the timer and session controls a dedicated panel. The plan agenda exposes editing actions when a scheduled block is selected.

The data schema is unchanged. The screen captures use synthetic academic data. Automated checks cover compact navigation, keyboard page search, and launching a review directly from Today. Wayland verification uses disposable profiles.

## Subject and activity pages in 0.3.1

The five activity screens use a primary action in the toolbar, contextual actions near the selected row, and an overview that matches the screen's purpose. Subjects shows coverage, Coursework shows task counts, Timetable shows the week and attendance, Materials shows the selected library scope, and Reports shows three focus metrics with date presets. At compact widths, the detail panel moves below the list.

The laptop-size regression exercises topic coverage, status updates and scoped attachments, material search, attendance marking, and report drilldowns. It also checks that the five primary controls remain visible at 800×600. The screenshots use synthetic student data.

![Subjects with syllabus coverage and a selected-topic panel](images/subjects.png)

## Workspace-first setup in 0.4.0

Create one workspace year, add subjects, and paste syllabus units. Use Add for setup and new items. Each subject has a PDF folder, and Today shows coverage and checkable to-dos. FocusForge keeps optional session fields behind Session options. Study Plan can set a recurring study window from one dialog, and backup and restore each have a dedicated panel. More tools contains Coursework, Timetable, and Reports.

The end-to-end desktop test starts from an empty profile and exercises the new flow at 1366×768. It also checks the compact controls at 800×600. The main data tables remain compatible with existing profiles.

![AcademicOS subject PDF folders](images/pdf-folders.png)
