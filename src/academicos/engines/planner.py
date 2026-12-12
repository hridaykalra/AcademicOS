"""Deterministic study allocation. All times are integer epoch minutes."""

from dataclasses import dataclass, replace


class PlanningCancelled(RuntimeError):
    """The user discarded a preview before it was ready."""


@dataclass(frozen=True)
class Work:
    topic: int
    subject: int
    title: str
    purpose: str
    demand: int
    order: int
    cutoff: int | None = None
    exam: int | None = None
    eligible: int = 0
    importance: int = 2
    difficulty: int = 1
    attention: bool = False
    overdue: bool = False
    excluded: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class Allocation:
    work: Work
    start: int
    end: int
    reason: str


def union(windows):
    merged = []
    for start, end in sorted(windows):
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def subtract(free, busy):
    result = list(free)
    for a, b in union(busy):
        adjusted = []
        for start, end in result:
            if a >= end or b <= start:
                adjusted.append((start, end))
            else:
                if start < a:
                    adjusted.append((start, a))
                if b < end:
                    adjusted.append((b, end))
        result = adjusted
    return result


def allocate(windows, candidates, preferred, local_day, pinned=(), horizon_end=None,
             *, cancelled=None):
    work = {(w.topic, w.purpose): w for w in candidates}
    used = {}
    for topic, purpose, subject, start, end in pinned:
        key = (topic, purpose)
        if key in work:
            work[key] = replace(work[key], demand=max(0, work[key].demand - end + start))
        day_key = (local_day(start), subject)
        used[day_key] = used.get(day_key, 0) + end - start

    windows = [(start + (-start % 5), end - end % 5) for start, end in union(windows)]
    allocations = []
    horizon_end = horizon_end if horizon_end is not None else (windows[-1][1] if windows else 0)
    for index, (start, end) in enumerate(windows):
        while start + 10 <= end:
            if cancelled is not None and cancelled():
                raise PlanningCancelled("Plan preview cancelled.")
            remaining = [(start, end), *windows[index + 1:]]
            demand_by_deadline = {}
            for w in work.values():
                if w.demand and w.cutoff is not None and start < w.cutoff <= horizon_end:
                    demand_by_deadline[w.cutoff] = demand_by_deadline.get(w.cutoff, 0) + w.demand
            deadlines = sorted(demand_by_deadline)
            urgent_cutoff = None
            slack = {}
            demand = 0
            for deadline in deadlines:
                capacity = sum(max(0, min(b, deadline) - a) for a, b in remaining)
                demand += demand_by_deadline[deadline]
                slack[deadline] = (capacity, demand)
                if urgent_cutoff is None and capacity <= demand:
                    urgent_cutoff = deadline

            day = local_day(start)

            def ranking(w):
                exam = w.cutoff is not None and w.cutoff in slack
                urgent = exam and urgent_cutoff is not None and w.cutoff <= urgent_cutoff
                tier = 0 if urgent else 1 if w.overdue else 2 if exam else 3
                return (tier, w.cutoff if w.cutoff is not None else float("inf"),
                        w.eligible if w.overdue else 0, not w.attention,
                        used.get((day, w.subject), 0),
                        -w.importance, -w.difficulty, w.order, w.topic, w.purpose != "review")

            selected = None
            best_rank = None
            for w in work.values():
                if not w.demand or w.eligible > start or (w.cutoff is not None and w.cutoff < start + 10):
                    continue
                length = max(10, min(preferred, w.demand))
                limit = min(end, w.cutoff) if w.cutoff is not None else end
                if any(a <= start < b for a, b in w.excluded):
                    continue
                limit = min([limit, *(a for a, _ in w.excluded if start < a)])
                length = min(length, limit - start)
                length -= length % 5
                if length >= 10:
                    rank = ranking(w)
                    if best_rank is None or rank < best_rank:
                        best_rank = rank
                        selected = (w, length)
            if selected is None:
                start += 5
                continue
            w, length = selected
            if w.cutoff in slack:
                capacity, demand = slack[w.cutoff]
                reason = f"Exam deadline · {demand} min of work, about {capacity} min free before it"
            elif w.purpose == "review":
                reason = "Overdue revision" if w.overdue else "Revision is due"
            else:
                reason = "Pending syllabus · subject balance"
            if length > w.demand:
                reason += f" · {length - w.demand} min buffer"
            allocations.append(Allocation(w, start, start + length, reason))
            key = (w.topic, w.purpose)
            work[key] = replace(w, demand=max(0, w.demand - length))
            day_key = (day, w.subject)
            used[day_key] = used.get(day_key, 0) + length
            start += length + 5
    return tuple(allocations), tuple(sorted(
        (w for w in work.values() if w.demand), key=lambda w: (w.order, w.topic, w.purpose)
    ))
