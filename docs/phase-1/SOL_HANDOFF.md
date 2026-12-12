# Sol 6 implementation handoff

Start implementation only in a separately authorised development phase. The project workspace exposed no inspectable source tree or usable Git metadata during planning. Paths in the architecture and roadmap are proposed. Check the actual checkout and instructions again before creating the first files.

## Build the first vertical slice

1. Read PRODUCT_SPECIFICATION for the first-afternoon journey, then ARCHITECTURE and DATABASE_SCHEMA for persistence and command ownership. TECH_STACK_DECISIONS records the selected Linux stack. Use UI_UX_SPECIFICATION, ALGORITHMS and TESTING_STRATEGY as behavioural contracts. IMPLEMENTATION_ROADMAP determines delivery order; OPEN_QUESTIONS records remaining release decisions.
2. Begin with roadmap milestone 1 only. Establish an offline PySide6 Widgets entry point, temporary-testable XDG paths, single writer, startup lock and migration ledger. Build a runnable shell with one useful empty state. Capture the first resource baseline. Do not install parsers, analytics packages or a web runtime in this milestone.
3. Deliver each later milestone through a normal entry point. Include a narrow schema migration, command, visible success/failure paths and tests for its stated gate. Show the working student journey at each review. An unconnected timer or stand-alone demo planner does not satisfy the integrated milestones.
4. Before the MVP tag, demonstrate setup → text syllabus review → exam → available hours → plan preview and apply → FocusForge → explicit coverage and recall → changed Today/revision → portable restore. Disclose the hardware used and any failed budget.
5. At version 1, repeat with PDF/DOCX, managed files, assignments and moved classes. Rehearse an upgrade from a genuine MVP snapshot before publishing.

## Contracts implementation reviews should enforce

| Command | Inputs | Durable success / retry behaviour |
|---|---|---|
| AcceptOutline | Subject, validated ordered draft, command key | One atomic insert, stable IDs, return counts and initial selection. Old history untouched. |
| GeneratePreview / ApplyPlan | As-of, term, snapshot revision, horizon, policy version; apply includes preview identity and command key | Preview has no side effects. Apply verifies revision and effective time (reject if first proposed start has passed), reconciles future membership and records version once. |
| StartStudy / Pause / Resume | Subject or block, optional topic and purpose, clock pair, command key | A single active or paused session across windows. Transition and durable checkpoint together. |
| FinishStudy | Session, final segment, optional outcome/coverage/request, command key | One transaction returns session ID, focused seconds, leaf state, due date and block status. Reopening shows the same values. |
| CorrectStudy | Session, expected revision, revised intervals/outcome, reason | Validate intervals, audit before/after, reconcile old and new affected projections and plan credit. Show changed totals before commit. |
| ArchiveSubject | Subject, affected items preview, confirmation | Require resolution of any active session; remove mutable future opportunities, preserve historical links. |
| RestoreProfile | Local archive, validated preview, confirmation | Replace via staged generation; return counts and relink list. Failure keeps last valid profile available. |

## Example to use in implementation reviews

One subject has a single unit with two leaves. Link an exam to only the second. Study that leaf for 10 minutes, pause for 5, resume for 5 and finish with coverage checked and Again. The session shows 20 minutes elapsed and 15 focused. The subject shows 1/2 covered, exam scope shows 1/1 covered, and a due review survives. Restore on another machine and verify the same values and history. Reopen the leaf manually and verify coverage falls while the prior session remains visible.

Keep release-facing decisions in short architecture decision records when an assumption changes. If changing a calculation, update the worked fixture, schema policy version where relevant, migration/replay decision and UI explanation together. No public repository, signing credential or release approval is assumed.
