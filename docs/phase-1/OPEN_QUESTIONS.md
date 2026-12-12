# Open questions, defaults and decision owners

Sol can start the foundation with these defaults. Decisions that require a student, maintainer, target machine or release owner have a named checkpoint.

| Question / risk | Working assumption | How and when to resolve | Effect if assumption fails |
|---|---|---|---|
| What distributions must the first release support? | Arch-based Omarchy on Wayland, one local user profile. | Owner confirms supported environments before release candidate; smoke-test target compositor and scaling in milestone 1. | Add tested platform adapters/package targets with their own QA budget. |
| Will representative syllabi have usable text? | MVP manual/text works for all students; v1 extracts digital PDF/DOCX on a best-effort basis. | Obtain consented, redistributable or synthetic examples across departments before milestone 8. Report precision and unassigned lines by format. | Narrow supported layouts, preserve paste/manual flow, consider OCR separately. |
| Are estimates and revision intervals understandable? | Use editable 45-minute fallback and the documented ladder. These are product defaults. | Run the two-exam and hard-recall walkthroughs with students at milestone 6. Compare estimates to recorded effort with consent. | Adjust versioned defaults and explanations; preserve historical decisions. |
| Is memory/latency acceptable on 8 GB? | Native Widgets and short-lived workers should fit the proposed budgets. No measurements yet. | Benchmark at milestones 1, 7 and 10 on named hardware; profile cold imports and parser peaks. | Optimise the measured query/model/worker before reconsidering stack. |
| Do students need attendance policies beyond simple ratios? | Present/absent with excused and unmarked excluded, threshold set by student. | Check actual student use before milestone 9. | Label unsupported policy and disable threshold warning until a distinct configuration is designed. |
| How often must reminders work with the app closed? | Launch catch-up and open-app notifications satisfy v1. | Validate openly in onboarding/user sessions at milestone 8. | Consider an opt-in platform scheduler later, with explicit lifecycle and packaging work. |
| Who owns public identity and licensing? | Proposed package/command academicos, product AcademicOS and GPL-3.0-or-later application license. | Repository owner supplies URL, confirms name availability, license, third-party notices and signing arrangements before first public tag. | Update public metadata, build recipe and README examples together. |
| What archive sizes and portability needs occur in practice? | Managed copies opt-in, external links may need relinking, ZIP limits shown before export/restore. | Test large genuine-size synthetic libraries and cross-home restore in milestone 8. | Tune limits, add disk-space guidance or managed-file workflows without weakening validation. |

## Deliberate assumptions

“Semester” represents a configurable teaching period, including quarters. Time budgets and deadlines use the selected academic calendar zone. Confidence and difficulty come from the student. No automatic understanding score, attendance prediction, GPA formula or institution-wide schema is necessary. Subject-only study is legitimate and remains visible in totals. The proposed engineering-day ranges exclude recruiting study participants and waiting for release decisions.

## Phase 1 evidence limits

The stack comparison uses upstream documentation and the algorithms include reproducible worked cases. No parser corpus, implementation benchmark, usability session or installation test was run during planning. Their acceptance criteria and owners appear in TESTING_STRATEGY and the roadmap.
