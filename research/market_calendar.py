"""Market calendar of Section IV-A: NYSE full-day closures, computed from the
published holiday rules, so a signal can know at today's close that tomorrow
is a holiday without reading any later bar.

Every row carries `available_at`. Holidays follow fixed public rules, so they
are known long in advance: available_at is the 16:00 New York close of the
first business day of the year before. Unscheduled closures (storms, state
funerals) are announced a few days ahead: available_at is the close of the
announcement day.

Macro release dates (FOMC, CPI, payrolls) are not built here yet: their
official sources (federalreserve.gov, bls.gov) are not reachable from the
research environment. See research/data.py write_calendar().
"""
from datetime import date, timedelta
import pandas as pd
from pandas.tseries.holiday import (AbstractHolidayCalendar, Holiday, GoodFriday,
                                    USMartinLutherKingJr, USPresidentsDay,
                                    USMemorialDay, USLaborDay, USThanksgivingDay,
                                    nearest_workday, sunday_to_monday)

# NYSE does not close on the Friday before a Saturday New Year's Day.
NewYear = Holiday("New Year's Day", month=1, day=1, observance=sunday_to_monday)
Juneteenth = Holiday("Juneteenth", month=6, day=19, start_date="2022-01-01",
                     observance=nearest_workday)
Independence = Holiday("Independence Day", month=7, day=4, observance=nearest_workday)
Christmas = Holiday("Christmas", month=12, day=25, observance=nearest_workday)


class NYSEHolidays(AbstractHolidayCalendar):
    rules = [NewYear, USMartinLutherKingJr, USPresidentsDay, GoodFriday,
             USMemorialDay, Juneteenth, Independence, USLaborDay,
             USThanksgivingDay, Christmas]


# Unscheduled full-day closures since 2006: (date, reason, announced on).
SPECIAL_CLOSURES = [
    ("2007-01-02", "National day of mourning, President Ford", "2006-12-28"),
    ("2012-10-29", "Hurricane Sandy", "2012-10-28"),
    ("2012-10-30", "Hurricane Sandy", "2012-10-29"),
    ("2018-12-05", "National day of mourning, President G.H.W. Bush", "2018-12-01"),
    ("2025-01-09", "National day of mourning, President Carter", "2024-12-30"),
]


def _close_utc(d):
    ts = pd.Timestamp(d) + pd.Timedelta(hours=16)
    return ts.tz_localize("America/New_York").tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def market_closures(start="2006-01-01", end=None):
    """DataFrame (date, event, detail, available_at) of NYSE full-day closures."""
    end = end or f"{date.today().year + 1}-12-31"
    rows = []
    for d in NYSEHolidays().holidays(start, end, return_name=True).items():
        day, name = d
        known = pd.bdate_range(f"{day.year - 1}-01-01", periods=1)[0]
        rows.append((day.date(), "market_holiday", name, _close_utc(known)))
    for d, why, ann in SPECIAL_CLOSURES:
        if pd.Timestamp(start) <= pd.Timestamp(d) <= pd.Timestamp(end):
            rows.append((pd.Timestamp(d).date(), "market_closure", why, _close_utc(ann)))
    df = pd.DataFrame(rows, columns=["date", "event", "detail", "available_at"])
    df = df[pd.to_datetime(df["date"]).dt.weekday < 5]       # weekend dates are not closures
    return df.sort_values("date").drop_duplicates("date").reset_index(drop=True)
