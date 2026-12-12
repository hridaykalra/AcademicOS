"""Aggregate credited focus and learning evidence without UI dependencies."""

from datetime import datetime, timedelta
from functools import lru_cache

from ..domain.calendar import local_minute


@lru_cache(maxsize=2048)
def _midnight(day,zone):
    return local_minute(day,0,zone)*60


def split_focus(start, end, credited, zone):
    """Yield exact credited seconds per date, even for corrected wall durations."""
    if end <= start:
        if credited > 0:
            yield datetime.fromtimestamp(start,zone).date(), credited
        return
    cursor=start
    allocated=0
    while cursor<end:
        day=datetime.fromtimestamp(cursor,zone).date()
        boundary=_midnight(day+timedelta(days=1),zone)
        stop=min(end,boundary)
        if stop<=cursor:
            raise ValueError("The report range contains an unresolvable calendar boundary.")
        share=(credited*(stop-start))//(end-start)
        yield day,share-allocated
        cursor=stop
        allocated=share


def coverage_changes(events, start):
    """Count transitions using earlier evidence as context."""
    latest={}
    ever=set()
    counts={"first":0,"reopened":0,"again":0}
    for topic,when,state in events:
        old=latest.get(topic)
        if state=="covered":
            if old!="covered" and when>=start:
                counts["again" if topic in ever else "first"]+=1
            ever.add(topic)
        elif old=="covered" and when>=start:
            counts["reopened"]+=1
        latest[topic]=state
    return counts


def revision_consistency(cycles, first, last, today):
    """Evaluate completed and overdue cycles by their recorded due dates."""
    met=missed=0
    for due,next_review in cycles:
        if not first<=due<=last:
            continue
        if next_review is not None and next_review<=due:
            met+=1
        elif next_review is not None or due<today:
            missed+=1
    return met,missed
