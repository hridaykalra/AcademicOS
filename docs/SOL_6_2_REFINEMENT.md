# AcademicOS refinement handoff to Sol 6.2

**Start from 04104af, version 0.6.0.** Build the next iteration around one everyday journey. Choose a year, see its subjects, open one, turn pasted units into a usable syllabus checklist, pick a few items for Today, and study one. A student should be able to stop after any step and pick up in the same year later.

## What the current build does to that journey

I opened the Qt build at 1366 × 768 with eight subjects in a temporary workspace. On entering Subjects, the first subject was already selected and two units were open. The eight-subject picker was 145 pixels tall, enough for three rows. The heading “Subjects” appeared twice. The selected subject’s name, count, percentage and progress bar appeared twice. A student looking for the eighth subject has to discover a scrollbar inside a page that also scrolls. Most of the available space has already been given to a choice they have yet to make.

![Subjects on entry, with eight subjects in the year](images/subjects-audit-0.6.png)

I also ran the local parser with a unit heading and the line `Membranes, transport. Signalling; Osmosis`. It produced two topics. The first contained three independently learnable items. One coverage tick would credit all three, and a suggestion or planned session would inherit the same oversized title. Improving how a topic enters the system fixes all three surfaces together.

The screenshot and parser probe were taken for this audit. The other observations below come from the current code, existing desktop workflow tests, and prior screenshots of Today, Study Plan, FocusForge and the PDF browser. The 0.6.0 release recorded 56 passing tests. Those establish a functional baseline. First-time comprehension, keyboard-only use with assistive technology, and behavior on a student's actual syllabus still need direct evaluation.

## Subjects should open as a library

**User requirement.** Show all subjects in the selected year. Open only the chosen subject’s syllabus when the student clicks it. “Particular app” is interpreted as the chosen subject.

- Give Subjects two explicit views. The index uses the full content area for subject cards with one page scrollbar. Aim to fit eight typical subjects at laptop size using a wrapping grid. Use a single readable column at narrow widths. Allow long names to wrap and large years to scroll naturally.
- Each card has a subject name, a compact count and progress bar, or “Add syllabus” for an empty subject. Make the whole card clickable. Enter activates the focused card. Arrow-key focus alone must leave the index open.
- The detail header has **All subjects**, the subject name and its progress once. Show **Syllabus** and **PDFs** in that subject’s context. Put **Paste syllabus** in the empty syllabus and **Add to Today** on a selectable topic. Give unit headings a disclosure control, a meaningful name and a count. Hide the detached “Selected entry” panel until there is a useful action.
- Returning to the library restores scroll and focus to the card. Clicking the sidebar’s Subjects entry while already in a detail view also returns to the library. Switching years clears the subject detail. New subject creation may land directly in its empty detail because the user explicitly created it.
- Implementation seam: `ui/syllabus.py` currently ties card selection to loading and caps the height in `SyllabusPage.refresh`. `application/syllabus.py::read_syllabus` falls back to the first subject. Use a separate index query and an explicit workspace-scoped detail lookup. A stale subject ID should return to the index. Preserve the legacy fallback for callers that still need it. Check `ui/navigation.py` for repeat activation of the currently selected page.

## Turn pasted subtopics into checkable items

**User requirement.** Split comma- and period-separated subtopics into individual checklist entries. Use the unit as their group. Keep Today opt-in. A student can check syllabus coverage without scheduling a task, or finish a task without claiming coverage.

| Input within a pasted syllabus | Expected editable preview |
| --- | --- |
| `UNIT II: Processes` followed by `Processes, threads. CPU scheduling; deadlocks.` | One unit and four checkable rows in source order. No empty trailing row. |
| `UNIT I: Memory, files and I/O` | One heading with its punctuation intact. Recognize headings before splitting body text. |
| `IPv4 vs. IPv6, version 2.1, e.g. loopback.` | Preserve abbreviation and decimal periods. Offer three rows. |
| `Scheduling (FCFS, SJF), starvation.` | Two rows. Keep the parenthesized examples together. |
| `1. System calls` followed by `2. Signals` | Two topics. Treat leading numbers as list markers. |
| Preamble without a unit, repeated delimiters, or prose with ambiguous commas | Preserve the original paste. Put unassigned text in a named group. Allow split, merge and rename before saving. |

In the preview, render units and editable topic rows. Let Enter insert a sibling, provide a visible **Merge with previous** action, and allow moving a row to another unit. Re-reviewing changed source should warn before replacing manual corrections. The current second text box asks the student to encode hierarchy using two-space indentation. Keep the existing outline format available internally and commit the reviewed result in one transaction through `accept_outline`. Preserve the raw source separately.

**Existing syllabi need a deliberate path.** Add **Split topic…** on a saved compound row and show its proposed children before writing. Keep the original topic ID as the parent so prior notes, task links and focus history remain traceable. New children begin uncovered. Explain the resulting change to the coverage denominator before confirmation. Existing parent-linked tasks must remain editable and reopenable. Give the student a way to choose a child for future study. Reuse the existing leaf rules for planning and suggestions. Renaming a unit or an unchanged leaf must preserve coverage. Avoid reparsing every stored syllabus on upgrade.

## Today should make the next action obvious

- Put overdue and today’s unchecked tasks first, with explicit headings and readable due dates. Keep upcoming and completed groups compact. Show subject and unit as secondary text on linked items so identical topic names can be distinguished. A general task needs only a title.
- The current suggestions table preselects its first row and puts **Add to Today** in the panel header. Put **Add** beside each of the existing three suggestions. Adding one should confirm the exact topic, refresh the suggestions, and leave keyboard focus in a predictable place. Repeated activation must create only one open task for that topic and date.
- **Right-click editing is required.** Right-clicking a real task must first target the row under the pointer, even if another row was selected. Offer **Edit task…**, **Complete** or **Reopen**, and **Delete…**. For an eligible link, also offer **Mark topic covered**. Reuse the existing task dialog for title, date, subject and topic. Editing the task title changes its label only. On the syllabus checklist, offer **Rename topic…** and **Split topic…** against the syllabus ID. Suggestions can link to the syllabus editor until accepted as tasks.
- Keep a visible row actions button for discoverability. Support F2 and the keyboard context-menu key or Shift+F10. Right-clicking a header, a group or empty space must never edit the previously selected task. Cancel preserves the prior value. Save retains selection by ID across refresh. Verify completed and overdue rows as well as ordinary rows.
- Today currently gives the longest visual block to the year, progress and planning controls before the daily list. Lead with the date and checklist. Keep coverage on one line and surface the next block or active timer as a compact action. Size a one-item list to its contents so the three suggestions fit comfortably at laptop height.
- Implementation seams are `ui/today.py::TodayPage`, `TaskDialog`, and `application/tasks.py`. Today currently opens editing via item activation or a separate menu. Bind the new entry points to the same commands. Keep the independent task completion and coverage transactions consistent with the explicit combined action.

## Remaining interface audit

| Surface | Friction in the current experience | Refinement and acceptance check |
| --- | --- | --- |
| Workspace and navigation | At compact width the sidebar becomes icons and the selected year can be clipped to a couple of characters. A year switch lands on Today even during browsing. | Give the selector a readable compact treatment. Keep the current top-level page when switching years where possible, reset its detail and announce the new year. Test two similarly named years with different subjects. |
| Header and **+ Add** | Actions started from a general screen can require choosing a subject. Missing prerequisites currently send the user into another creation flow. | Carry the original intent through setup. Starting **Upload PDFs** in an empty year should lead through subject creation and then back to the upload destination. Cancel must never create placeholder items. Keep a single header Add menu. |
| Subject coverage | The tree gives units both a percentage string and a dedicated “Progress bar” column. Long topic names compete with these columns. | Put count and a short bar on the unit header, a Covered checkbox beside each leaf, and give titles the remaining width. Verify weighted workspace totals with subjects of unequal size and a subject with zero topics. |
| PDF browser | Root folders support selection and a separate **Open selected folder** button. Within a subject, navigation is distributed across back buttons, a breadcrumb label and a separate folder list. | Use the same card activation as Subjects and clickable breadcrumbs. Display folders and files together. Show upload destination and per-batch results. Verify root versus Notes, duplicate file names, cancelled uploads and reopening after the source file moves. Reuse managed file copies and the existing viewer handoff. |
| Study Plan | Several consecutive blocks can have identical titles. Dates repeat on every row and the reason is often clipped. A new user must understand preview versus save. | Group by day, display subject, topic and duration, and reveal the full reason in details. Show an unmistakable preview state with **Save plan** and **Discard preview** together. Check navigation away from an unsaved preview and resuming a started block. |
| FocusForge | The ready screen puts **Start focus session** above its subject and topic controls and then repeats the heading below. | Put the selected subject/topic immediately beside or above Start. During a session prioritize timer, Pause and Finish. Keep coverage unchecked on finish. Test switching years mid-session and returning via the existing shortcut without starting a second timer. |
| Backup and recovery | Backup is reached via **Workspace options**, although a backup covers the whole profile. The apparent scope can mislead someone restoring one year. | Label the action **Back up all workspaces** and explain restore scope before confirmation. Test restoration of two years, topic IDs, completed tasks, PDF folders and PDF bytes in a disposable profile. |
| Feedback and keyboard use | The shell disables navigation during queued work and reports many results through a short-lived status message. Selection-dependent buttons can appear only after a click. | Put validation beside the field or row and retain input on failure. Show busy feedback at the affected surface. Check focus order, visible focus, long labels, checkbox names and keyboard access to each menu. Use text as well as color for due, completed and covered states. |

## Implementation roadmap and release gates

| Order | Deliverable for Sol | Evidence required before committing |
| --- | --- | --- |
| 1 | Build the subject index/detail flow and a shared convention for entering, leaving and restoring selection. Start with existing PySide6 components and scoped SQLite queries. | With 0, 1, 8 and 20 subjects, the index opens first. Click subject B and see only B. Return, switch years and repeat with identical subject names. Keyboard and mouse both work. |
| 2 | Build the punctuation-aware draft parser and row-based review. Then add explicit splitting for saved entries. | Test the fixture table above, malformed input, cancellation, repeated save and reopening the original paste. On a copied older profile, split a covered topic with a linked task and session. Inspect parent history, child coverage and weighted totals after restart. |
| 3 | Refine Today, right-click editing and row-level suggestions. | Select A, right-click B, rename B and verify A is untouched. Repeat via keyboard. Reschedule, complete, reopen and delete a linked task. Coverage changes only on an explicit coverage action. Verify task and suggestion isolation across years. |
| 4 | Align PDF navigation, planning, focus, global Add and backup language with the new subject detail. | From B upload two PDFs into Notes, reopen from both entry points, plan B, start its block from Today and finish in FocusForge. Return to B and verify the chosen coverage outcome. Exercise cancelled and failed operations. |
| 5 | Qualify and ship the desktop update. | Run the full suite, inspect populated and empty screens at 1366 × 768 and 800 × 600, then at enlarged text size. Use keyboard alone for the core journey. Ask a first-time student to find a subject, split a pasted list and edit a task without prompting. Record observed friction. Build the Arch package and smoke-test the installed Omarchy launcher on a temporary profile. |

Commit each verified milestone separately. Keep existing workspace, subject, topic, task and resource IDs as the foundation. Extend the schema only where the proposed interaction actually needs new persisted state. Capture before/after screenshots from the same fixture and record which manual checks were performed. The first milestone should deliver a materially better Subjects page even if the remaining milestones ship later.
