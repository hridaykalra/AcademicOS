# SQLite data contract

One database per profile. The following is a logical schema for migration authors. Each named entity is a table unless described as a view. Use integer primary key id unless a different key is given. An arrow target in the descriptions or an entity name in a field list denotes a required foreign key to that entity’s id. A question mark permits NULL. Use INTEGER for IDs, boolean 0/1, minutes, positions and UTC epoch seconds, REAL for credits, TEXT for names, enums, ISO local dates, IANA zones and JSON. Wall times are integer minutes from midnight. Trim required titles and reject empty strings. Date ranges below use inclusive local dates and half-open instant ranges. Validate calendar dates and zone names at command boundaries.

## Academic structure

| Entity | Columns and rules |
|---|---|
| course | name, archived (default false). A student’s degree or programme. |
| academic_year | course, label, from_date, to_date. Unique (course,label), ordered dates. |
| semester | academic_year, name, from_date, to_date, archived. Within year dates, unique (academic_year,name). |
| subject | semester, name, code?, credits?, colour_token?, attendance_threshold?, archived. Credits ≥0, threshold 0..100. Unique non-null code per semester. |
| unit | subject, title, position, archived. Order by position then id. |
| topic | unit, parent_topic?, title, position, estimate_min?, importance?, difficulty?, archived. Positive estimate, importance/difficulty ordinal 1..3. A root topic may have child subtopics. Enforce same unit, maximum one parent level and acyclicity on insert/move. |
| topic_event | topic, at_utc, kind, coverage?, difficulty?, session?, detail?, command_key. Kinds include coverage, difficulty, request_review, structural and correction. Coverage values pending/active/covered. Unique (command_key,topic,kind). Current coverage is latest effective coverage by (at_utc,id), default pending. |
| exam | subject, title, exam_date, wall_min?, zone, scope_mode (whole/selected), archived. Date-only cutoff is local midnight starting exam day. |
| exam_topic | (exam,topic) primary key. Selected scope uses active leaves and requires same subject. |
| note | subject, topic?, body, updated_utc. Plain text, same subject for topic. |

Container rows never contribute learning minutes or coverage to children. When splitting an existing leaf, retain its historical evidence on the former leaf, create pending children, retire its review and preview replacement of selected exam scope with those children. Reverse conversion archives children and requests explicit confirmation of the parent’s new coverage. Historical reports label retired nodes. Moving a node across subjects with evidence is prohibited. Archive a subject as one operation, suppress future work/reminders and preserve evidence, including exam/attendance history.

## Planning, execution and outcomes

| Entity | Columns and rules |
|---|---|
| availability | semester, weekday (1..7), start_min, end_min. Split overnight ranges, 0 ≤ start < end ≤1440. |
| calendar_exception | semester, local_date, start_min, end_min, kind (add_free/busy). Same bounds. |
| study_plan | semester, made_utc, as_of_utc, horizon_end_date, input_revision, algorithm_version, state (current/superseded), cause. Unique current plan per semester via partial index. |
| plan_block | subject, topic?, start_utc, end_utc, purpose (learn/review), pinned, status (scheduled/started/fulfilled/partial/missed/skipped/superseded), reason_json, supersedes_block?, due_exam?. Positive duration. |
| plan_member | (study_plan,plan_block) primary key. Stable block IDs can belong to successive versions. Old version membership is retained. |
| study_session | subject, topic?, plan_block?, start_utc, end_utc?, state (running/paused/finished/discarded), purpose (learn/review), goal?, accomplishment?, last_checkpoint_utc, zone. Unique expression index on constant 1 where running or paused. An ad hoc session may omit topic. |
| focus_segment | study_session, start_utc, end_utc?, focused_seconds. Nonnegative monotonic accumulated seconds persisted on checkpoints/closure. Unique open segment per session. No overlap within or between credited study intervals. |
| interruption | study_session, at_utc, reason?. Optional label, no device monitoring. |
| outcome | study_session unique, recall? (again/hard/good/easy), confidence? (low/medium/high), experienced_difficulty? (1..3), observations?. One session serves at most one leaf. Coverage commands are topic_events. |
| session_edit | study_session, edited_utc, reason, before_json, after_json. Correct the canonical record and append audit entry atomically. |
| revision_schedule | topic primary key, stage, due_date, last_evidence_utc?, reason, policy_version. Rebuildable projection of eligible sessions, outcomes and topic events. |
| revision_decision | topic, decided_utc, source_key, stage, base_due_date, effective_due_date, policy_version, replaces_id?, active. Append dated decisions on evidence or exam overrides. Maintain one effective decision per source key via partial unique index; corrections retain prior decision for audit. Derive cycle boundaries from graded evidence; exam-date adjustments within a cycle do not create an extra review obligation. |
| profile_state | singleton id=1, data_revision. Increment once per planning-relevant committed command. |
| command_receipt | command_key TEXT primary key, kind, result_id?, at_utc. Used by retryable write commands. |

Check subject/semester consistency across all optional references including session → block → topic; a started planned session inherits block identity. Validate inside the write transaction with composite FKs or triggers, including updates. Enforce active-leaf eligibility on new learning writes. A closed session has an end and closed segments, and each segment lies inside its session. Separate running monotonic duration from wall-clock changes using the recovery rules. Multiple sessions may contribute to one block. End-of-session completion, event, projection and block updates share one receipt.

## Materials and student work

| Entity | Columns and rules |
|---|---|
| coursework | subject, kind (assignment/practical), title, due_date?, wall_min?, zone, status (open/in_progress/finished/submitted), detail?, reminder_lead_min?. Date-only items are due at the end of the local day. |
| resource | title, kind (managed/path/web), locator, byte_count?, digest?, created_utc. Managed locator is a verified SHA-256 content key, path is absolute, web uses HTTP(S). |
| resource_link | resource, subject, topic?, coursework?. At most one optional target, which must belong to subject. Unique normalised target per resource including NULL cases. |
| tag | label, normalised_label unique. |
| resource_tag | (resource,tag) primary key. |
| class_rule | subject, title, location?, weekday, start_min, end_min, from_date, to_date, zone. Positive same-day interval, inclusive effective dates. |
| class_exception | class_rule, original_date, kind (cancel/move), replacement_date?, start_min?, end_min?. Unique (class_rule,original_date). Move requires complete replacement interval. |
| attendance | class_rule, original_date, mark (present/absent/excused), updated_utc. Unique (class_rule,original_date). Validate occurrence. Missing row means unknown. |
| reminder_delivery | key TEXT primary key, scheduled_utc, delivered_utc. Key includes entity, occurrence/deadline, lead and channel. |
| setting | key TEXT primary key, value_json. Typed whitelist for zone, active period, week start, focus/break preferences, panel preset, attendance, reminder/privacy preferences. Defaults on missing keys. |
| schema_migration | version INTEGER primary key, applied_utc, checksum. Migrate forward in order. |

Use restrictive deletes on academic and historical records. Cascade only owned join rows on confirmed removal of disposable records. Immutable objects stay referenced during backup. Remove orphaned blobs only after successful reconciliation and when no backup is active. Academic records and raw evidence remain until user-requested deletion of a profile. Discarded sessions remain excluded from all metrics.

## Access paths and evolution

Index all FK child lookup paths unless covered by a leading key. Add (unit,parent_topic,position), (topic,at_utc,id) for events, (subject,start_utc) and (topic,start_utc) for sessions, (status,start_utc) for blocks, (due_date,topic) for reviews, (subject,exam_date), (status,due_date) for coursework, and reverse plan membership (plan_block,study_plan). Use current-plan membership for future queries. Page history by descending time and id. Preaggregate by entity before joining many-to-many resources. Search term-filtered subject libraries with parameterised text matching initially. Add FTS only after profiling.

Use foreign_keys=ON on every connection, WAL on a local filesystem, synchronous=FULL on writes and a bounded busy timeout. Serialize writes. Migrate under an exclusive application lock after a verified snapshot, in a transaction per version including its checksum row. Block normal writes until the entire upgrade succeeds. Restore the pre-upgrade generation on failure, retain diagnostics and reject newer schemas without mutation. Validate foreign_key_check and integrity_check before activation. Never copy a lone live WAL database file. [SQLite WAL](https://sqlite.org/wal.html) · [SQLite online backup](https://sqlite.org/backup.html)
