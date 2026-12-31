"""Waybill departure dates.

Sheets give the date in many shapes ("31/12/2026 0000", "2026-12-31",
"9 Jul 2026", an Excel date cell...). Every waybill stores it the same
way, DD/MM/YY, with any time of day dropped.
"""
import datetime
import re

DISPLAY_FORMAT = '%d/%m/%y'

MONTHS = {
    name: number
    for number, names in enumerate([
        ('jan', 'january'), ('feb', 'february'), ('mar', 'march'), ('apr', 'april'),
        ('may',), ('jun', 'june'), ('jul', 'july'), ('aug', 'august'),
        ('sep', 'sept', 'september'), ('oct', 'october'), ('nov', 'november'), ('dec', 'december'),
    ], start=1)
    for name in names
}

_YMD = re.compile(r'^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?!\d)')
_DMY = re.compile(r'^(\d{1,2})[-/.](\d{1,2})[-/.](\d{4}|\d{2})(?!\d)')
_D_MON_Y = re.compile(r'^(\d{1,2})(?:st|nd|rd|th)?[\s\-/.]+([A-Za-z]{3,9})\.?,?[\s\-/.]+(\d{4}|\d{2})(?!\d)')
_MON_D_Y = re.compile(r'^([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4}|\d{2})(?!\d)')
# A time of day left at the end of a date we could not read, e.g. " 0000" or " 08:30".
_TRAILING_TIME = re.compile(r'\s+(?:\d{4}|\d{1,2}:\d{2}(?::\d{2})?(?:\s*[AaPp][Mm])?)$')


def _year(text):
    year = int(text)
    return year + 2000 if len(text) == 2 else year


def _make(year, month, day):
    try:
        return datetime.date(year, month, day)
    except ValueError:
        return None


def parse_waybill_date(value):
    """Return the date in `value` (a cell value or text), or None."""
    if value is None or value == '':
        return None
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    text = str(value).strip()

    m = _YMD.match(text)
    if m:
        return _make(int(m[1]), int(m[2]), int(m[3]))
    m = _DMY.match(text)
    if m:
        day, month, year = int(m[1]), int(m[2]), _year(m[3])
        # Day first, unless that cannot be right (e.g. 12/31/2026).
        if month > 12 >= day:
            day, month = month, day
        return _make(year, month, day)
    m = _D_MON_Y.match(text)
    if m and m[2].lower() in MONTHS:
        return _make(_year(m[3]), MONTHS[m[2].lower()], int(m[1]))
    m = _MON_D_Y.match(text)
    if m and m[1].lower() in MONTHS:
        return _make(_year(m[3]), MONTHS[m[1].lower()], int(m[2]))
    return None


def normalize_waybill_date(value):
    """The text to store: DD/MM/YY when the date can be read, otherwise the
    text as given with any time of day (such as "0000") taken off the end."""
    date = parse_waybill_date(value)
    if date is not None:
        return date.strftime(DISPLAY_FORMAT)
    if value is None:
        return ''
    return _TRAILING_TIME.sub('', str(value).strip())


def days_since_departure(value, today):
    """Whole days from the departure date in `value` to `today` (0 for a
    date in the future), or None when the date cannot be read."""
    date = parse_waybill_date(value)
    if date is None:
        return None
    return max((today - date).days, 0)
