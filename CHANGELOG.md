# Changelog

## 0.14.1

- Count comma- and sentence-separated topics in new and existing syllabi. Subject cards and the syllabus view show the same total.

## 0.14.0

- Give Today a visual task completion summary and a grid of workspace statistics.
- Remove syllabus coverage controls, summaries and history from the interface. Text highlights stay independent of task and study outcomes.
- Use session history for study planning and elapsed focus time for plan completion. Retain legacy records for backup compatibility.

## 0.13.1

- Keep the settings editor in place during theme previews and restyle hidden pages on their next visit.
- Batch syllabus tree updates, coalesce card sizing during window drags, and load library summaries independently of subject details.
- Show the PDF preview window immediately and load the document on the profile worker. Closing a pending preview discards the result.

## 0.13.0

- Open the AcademicOS menu to preview themes, tune appearance, arrange Today, or edit keyboard shortcuts. Save your choices or cancel to restore the previous appearance.
- Follow the system or Omarchy palette, import Base16 schemes, and share custom palettes as JSON.
- Use Zen mode or an icon sidebar, restore window geometry, and reuse subject library cards during syllabus edits.

## 0.12.3 development build

- Save highlights for the exact text selected, including individual words and selections across topic lines. Remove a selected portion while keeping the remaining highlights.
- Keep existing syllabus coverage when upgrading. Older highlights were stored as topic coverage, so exact word ranges begin with this version.

## 0.12.2 development build

- Drag across syllabus text to highlight or remove highlights from multiple topics. Use Ctrl-click and Entry actions to highlight nonadjacent topics.
- Keep the overall coverage summary above the syllabus and remove the progress column from individual rows.

## 0.12.1 development build

- Select a syllabus topic to open Highlight, Add to Today, and FocusForge actions. A highlight counts toward syllabus coverage and can be removed from the same menu.
- Keep the current screen visually steady while loading and saving.

## 0.12.0 development build

- Manage workspaces beside the year selector on every page. Switching years in FocusForge keeps the session location visible.
- Paste more topics into an existing unit, review the checklist and keep its original text. Today preserves custom task titles and shows their linked syllabus context.
- See file counts on subject folders. Repeated PDF uploads are identified within each folder, and different files sharing a name receive distinct titles.
- Preview uploaded PDFs in AcademicOS using the native Qt reader. Assignment edits close when their assignment is deleted, and failed checkbox changes restore the saved state.

## 0.11.0 development build

- Open PDFs directly from any subject and use its local **+ Add** menu for units and outline imports.
- Keep long syllabi scannable with concise unit progress. Show the local checklist date and linked subjects and units on Today.
- Restore the checkbox after a failed coverage save. Offer clearer file recovery actions and keep file actions reachable in compact windows.

## 0.10.0 development build

- Show a readable year selector beside the page title in compact windows.
- Filter subject libraries by name and find PDFs across folders from a subject’s PDF page.
- Keep unsaved assignment edits with their year while the app is open, and keep existing subject links when editing tasks from archived subjects.

## 0.9.0 development build

- Put creation actions beside each page’s content instead of in a shared header menu.
- Guide a new student through creating a year, adding a subject, and opening its PDF library.
- Show empty syllabus, PDF, and assignment states with a clear next action.

## 0.8.0 development build

- Browse PDFs using subject cards and open folders alongside files.
- Keep a simple assignment checklist for each academic year.
- Group planned blocks by day and keep an unsaved preview when navigating within its workspace.
- Choose a subject or topic before starting FocusForge. Resume Add actions after workspace and subject setup.
- Review the scope of an all-workspace backup before restoring.

## 0.7.0 development build

- Browse the full subject library and open a single syllabus on demand.
- Review pasted topics as editable rows. Separate lists on commas, full stops and semicolons, and split previously saved topics while retaining their history.
- Right-click a checklist item to edit or change its status. Add each Today suggestion directly from its row.

## 0.6.0 development build

- Open Study Plan and FocusForge directly from the workspace sidebar.
- Preview and save a syllabus-based schedule, prioritize exams, and start the next block from Today.
- Open FocusForge from a syllabus topic or linked task. The timer keeps running when you browse another workspace, with a shortcut back to the open session.

## 0.5.0 development build

- Organize the sidebar around Today, Subjects, and PDFs, with the academic-year selector below the app name and **+ Add** in the page header.
- Paste multiple syllabus units at once, correct the outline before saving, and view the original paste later.
- Choose from up to three unfinished topics on Today. Mark tasks done independently of topic coverage.
- Create subject PDF folders and open, download, rename, or delete stored copies.

## 0.4.0 development build

- Create a workspace year in one step and add subjects directly to it.
- Replace sidebar page search with Add for workspaces, subjects, syllabus units, PDFs, and to-dos.
- Paste a syllabus unit without manual indentation, and see coverage on Today.
- Browse subject folders and add several PDFs at once.
- Set study hours once, build a plan, or start FocusForge directly. Less-used tools are under More tools.

## 0.3.1 development build

- Make subject coverage visible and put topic actions beside the selected syllabus entry.
- Filter coursework by status, update a task from its details panel, and open its linked materials directly.
- Put class creation, week navigation, attendance marking and calendar export in context.
- Search materials as you type and clarify which files are referenced, copied or linked.
- Add report date presets and separate focused time, completed sessions and unfocused time at a glance.

## 0.3.0 development build

- Group the main pages in a left sidebar with a teaching-period switcher and keyboard page search.
- Surface the next action, revision queue and upcoming coursework on Today, with direct study and review buttons.
- Give FocusForge a dedicated timer and show study-plan editing actions in context.
- Use a compact icon rail and scrollable content for smaller windows.

## 0.2.1 development candidate

- Cancel a study-plan preview during generation without publishing a partial result.
- Honor DOCX heading styles when titles contain similar-looking numbers, and leave year-prefixed PDF text in the review pane.
- Verify archived schema generations, disk-full backup behavior, and Qt accessibility names.

## 0.2.0 development candidate

- Store subject and topic materials as web links, file references or deduplicated managed copies. Managed files travel with portable backups.
- Review and edit extracted digital PDF and DOCX syllabus outlines before adopting them.
- Track assignments and practicals with deadlines, supporting materials and opt-in reminders.
- Schedule recurring classes and move or cancel individual occurrences. Mark attendance and use class commitments when planning study.
- Export classes, exams, coursework deadlines and planned study to iCalendar.
- Review focused time, session history, syllabus progress, recall cycles, study-plan adherence and attendance.
- Install, update or remove the Omarchy launcher app for the current user.

## 0.1.0 development build

- Local academic workspace, reviewed text syllabus import, FocusForge, revision queue, exam-aware planning and portable database backups.
