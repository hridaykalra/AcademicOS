# Desktop interaction specification

## Navigation sized to a laptop

Open to Today in the last active semester. Permanent destinations are Today, Subjects, Plan, FocusForge and Reports. Settings lives at the rail foot. The semester switcher sits at the top. Inside Plan, tabs switch between agenda, exams, coursework and classes. Inside a subject, tabs expose syllabus, materials and history. Every due item opens its subject or planned block and restores the previous filter on Back.

At 1366×768 use a 176 px navigation rail, flexible main column and optional 300 px inspector. At widths below 1120 px open details on demand as an overlay. Below 900 px collapse the rail to labelled accessible icons with tooltips. At 800×600 keep the main action and footer reachable by scrolling. At 200% scale use the compact layout and scrollable forms. Lists virtualise rows; avoid a horizontally scrolling dashboard.

## Screens and interactions

| Surface | Layout, primary action and feedback |
|---|---|
| Welcome | Single setup column: programme, year/period, zone and first subject. Let students defer syllabus or exam entry. With no availability, Plan prompts “Add study hours” and previews zero capacity. |
| Today | Date and semester, one next block with topic/time/reason and Start, then a vertical agenda. Adjacent column lists due reviews and upcoming exam shortfalls. Secondary strip shows weekly focused minutes alongside coverage events. Compact/standard presets plus toggles for optional summaries. |
| Subject syllabus | Left outline expands units/topics. Rows show explicit coverage and separate review/difficulty symbols with text. Inspector shows history, estimate, importance, notes, scoped exams and Study/Request review actions. Multi-select applies only an explicit bulk operation with a count preview. |
| Import review | Source text and draft tree side by side, stacked on small screens. Highlight source span when selecting a proposed node. Keyboard actions split, indent, outdent, reorder or discard. Unassigned text remains visible. Footer names subject and counts leaves to be added; cancel discards the draft. |
| Plan | Week agenda with a keyboard-accessible day list. Fixed commitments, pins and suggestions have distinct labels. Preview shows added, moved, retained and unscheduled work, with deadline and minute deficit. Apply is disabled while conflicts require a choice. Offer change hours, move pin or accept a shortfall. |
| Exams | Date-grouped list and calendar view share selection. Detail shows scope, time until exam, remaining leaves and review load. “View plan” filters the agenda. Unknown scope has an edit action. |
| FocusForge | Primary surface shows goal, leaf, focused timer, smaller elapsed time and pause/finish. Optional interval ends with a quiet break prompt. Taking a break pauses; resuming requires an action. Compact view uses the same session ID. Interruption action pauses with optional label. |
| Finish | Finish opens sheet with context and optional recall buttons, “Mark covered” checkbox initially off and Save. Save immediately works. Expand for confidence, difficulty, observation and accomplished text. “Review again” requests an early review. Correction screen previews affected totals and due date. |
| Reports | Pick date range/subject. Bars show focused time by day or subject; line shows counts of coverage events over time. Table toggle uses identical aggregates. Click a day/point to inspect contributing records. Clearly label seconds/minutes, sample counts and empty denominators. |
| Coursework/materials | Subject-filtered lists. New work asks title, subject and kind; due date, reminder and supporting resources optional. File chooser offers Reference (default) or Copy into library, with size preview. Broken references offer Locate. |
| Classes/attendance | Weekly rows, date exceptions and quick present/absent/excused marks. Show denominator and unrecorded sessions next to warnings. Calendar export previews selected period and target. |
| Settings/recovery | Group time/availability, appearance, optional modules, notifications and data. Backup page previews managed sizes and external references. Restore shows counts, source version, rollback availability and explicit replacement confirmation. Interrupted session prompt shows last durable checkpoint and correction controls. |

## Visual language and accessibility

Use a charcoal canvas (#15181B), raised surfaces (#20252A), pale text (#EDF1F2), muted text (#B4BEC5) and a restrained teal accent (#77D7C3). Amber (#F2C079) marks time pressure with a text label. Borrow the rhythm of a printed syllabus: left-aligned subject titles, ruled lists and tabular numerals. Use installed Inter or platform sans fallback; 14–16 px body, 20–24 px page titles, 12–13 px metadata at default scale. Use 4/8 px spacing increments, 16–24 px page gutters, 4–6 px radii and standard desktop control hit areas (at least 32 px high). Subject colour is supplemental. Respect system light/high-contrast preferences and reduced motion. Limit animation to short opacity/selection changes under 150 ms.

Tab order follows reading order. Space activates the focused button, Escape cancels a sheet, Ctrl+K opens local navigation/search, and keyboard move commands duplicate drag operations. Preserve standard text editing shortcuts. Restore focus to the initiating row on close. Supply accessible names for charts and icons, visible focus outlines, table alternatives, and screen-reader announcements for state changes without announcing timer ticks.

## Empty, stale and failure states

“No topics yet” offers manual entry and import. “No study time before this exam” links to availability and leaves the deficit visible. “No recall recorded” offers a review session. A missing attachment retains its title and notes. Disk-full finish keeps the form open with Retry; a stale plan provides Refresh preview. Optional desktop notification failure leaves an in-app reminder. Archive confirmation states affected future blocks and preserves access to history.
