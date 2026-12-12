# AcademicOS product specification

**Primary job.** A university student opening their laptop between classes should be able to choose a feasible next study task, start it, and later see what changed. AcademicOS owns the academic workspace. FocusForge is the name on its study-session experience. One local profile, one calendar zone and one shared history serve both.

## The first successful afternoon

Create a course of study, year, named teaching period and subject. Paste a syllabus, edit its outline, then commit it. Add an exam and specify two free evenings. Preview the proposed work and its shortfall, accept it, and start the first topic directly from Today. Finish with “covered” and “hard recall.” Coverage increases, the topic stays visible for revision, and tomorrow’s planning preview explains the follow-up. This is the MVP release journey.

## Product contracts

| Area | Student actions and visible result |
|---|---|
| Workspace | Name courses, academic years and periods freely. Set inclusive date ranges and calendar zone. Allow overlapping periods, optional credits/code, custom term length and an active period filter. Archive completed terms and still browse their history. |
| Syllabus | Add units, topics and optional child subtopics, reorder siblings, edit titles and estimates. Store optional importance, notes and difficulty. Record a first pass explicitly. Show pending leaves, active learning, coverage counts, due revisions and dated changes. Editing structure previews the changed denominator. |
| Import | MVP supports paste/UTF-8 text and manual entry. Version 1 adds text-layer PDF and DOCX. Every route opens the same editable outline. Show ambiguous lines and their source, allow split, merge, promote, demote, discard and undo before saving. Append reviewed units to one subject in one transaction. |
| Exams | Record multiple exams per subject, date or time and explicit portion or whole syllabus. Show next exam, available minutes, scoped coverage, due reviews, effort remaining and infeasible demand. Empty scope and unknown estimates have visible labels. |
| Plan | Accept recurring availability, exceptions, busy time, session length, deadlines and pins. Offer a chronological plan with reasons and unscheduled work. Drag or keyboard-move a block, pin edits, skip or reschedule. Preserve past attempts. Confirm the diff before replacing future suggestions. |
| FocusForge | Start a planned or ad hoc session with a subject and optional leaf, goal and interval. Pause, log interruption, resume, finish or discard. Show elapsed and focused time separately. Allow later corrections. A quick finish saves time even when recall or coverage is unknown. |
| Revision | Record retrieval as Again, Hard, Good or Easy. Show the next due date, reason and prior evidence. Support “needs revision” manually. Weakness indicators distinguish reported difficulty, missing evidence and scheduling friction. |
| Today | Show the next actionable block first, then due revisions, tasks and exams. Optional summaries cover weekly focus, recent completions, subjects needing attention and term coverage. Persist section visibility and order within a few presets. |
| Reports | Daily, weekly and monthly ranges, subject distribution, topic history, plan adherence and revision consistency. Show sample sizes and unknowns. Pair time with reported outcomes. |
| Materials | Enter local references, managed attachments, HTTPS/HTTP links and plain notes. Link to subject, topic or coursework, tag and search titles, notes and tags. Open PDFs in the student’s viewer. Offer relink for missing paths. |
| Coursework | Track assignments and practicals with subject, due date/time, status, notes, attachments and optional reminders. Distinguish finished work from submitted work. Show overdue open items in Today. |
| Classes | Optional weekly timetable, exceptions and attendance per occurrence. Configure threshold per subject. Show numerator, denominator and unknown classes. Class meetings reserve planning capacity even if attendance tracking is off. |
| Portability | Export and restore a local profile including managed files, preview versions and counts, and report external files that require relinking. Support local manual backups from the first usable release. |

## Release boundaries

MVP includes the first-afternoon journey, local recovery/backup, simple availability and one-off commitments, a minimal Today page and topic history. Version 1 adds document extraction, reports, resources, coursework, optional classes/attendance, desktop reminders and one-way calendar export. Defer OCR, grade prediction, sync, accounts, multi-user administration, closed-app reminders, phone clients, automatic course-site access and AI-generated plans. Students can work offline through every release journey.

## Success measures

On a fresh profile, a student with supplied syllabus text and dates should reach a first plan in five minutes in a moderated task. Once setup is complete, Today to a planned session takes one activation. A routine finish takes at most three activations from the running screen. In usability testing ask students to explain why a covered topic can be due tomorrow and identify any work that will miss an exam. Record these observations locally in the study protocol. The product needs no telemetry.
