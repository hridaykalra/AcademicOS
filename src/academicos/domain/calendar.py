"""Convert local calendar boundaries to epoch minutes."""

from datetime import datetime, time, timedelta


def local_minute(day, wall, zone):
    naive = datetime.combine(day, time()) + timedelta(minutes=wall)
    for offset in range(1441):
        candidate = naive + timedelta(minutes=offset)
        value = candidate.replace(tzinfo=zone, fold=0)
        epoch = int(value.timestamp())
        if datetime.fromtimestamp(epoch, zone).replace(tzinfo=None) == candidate:
            return epoch // 60
    raise ValueError("This local date cannot be represented in the selected time zone.")
