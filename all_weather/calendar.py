"""Calendar helpers for month-end-labelled data."""

from calendar import monthrange
from datetime import date, timedelta


def month_end(day: date) -> date:
    return day.replace(day=monthrange(day.year, day.month)[1])


def prior_month_end(day: date) -> date:
    return day.replace(day=1) - timedelta(days=1)


def next_month_end(day: date) -> date:
    return month_end(month_end(day) + timedelta(days=1))


def months_between(first: date, last: date) -> int:
    return (last.year - first.year) * 12 + last.month - first.month


def month_range(first: date, last: date) -> list[date]:
    months = []
    while first <= last:
        months.append(first)
        first = next_month_end(first)
    return months


def cutoff_month(cutoff: str | None, today: date) -> date:
    complete = prior_month_end(today)
    if cutoff is None:
        return complete
    if len(cutoff) == 7:
        requested = month_end(date.fromisoformat(cutoff + "-01"))
    else:
        requested = date.fromisoformat(cutoff)
        if requested != month_end(requested):
            requested = prior_month_end(requested)
    return min(requested, complete)
