"""Seasons (design.md §8). A season is the Christmas year; it rolls over on January 15."""

from datetime import date

from .config import Settings, get_settings

ROLLOVER = (1, 15)  # (month, day): from this day on, the new year's season has started


def today_for(settings: Settings | None = None) -> date:
    """Today, or `WISHLISTS_TODAY` (YYYY-MM-DD) when set."""
    settings = settings or get_settings()
    return date.fromisoformat(settings.today) if settings.today else date.today()


def current_season(today: date | None = None, settings: Settings | None = None) -> int:
    """The year of `today` from January 15 on, else the previous year. `today` defaults to `today_for(settings)`."""
    d = today or today_for(settings)
    return d.year if (d.month, d.day) >= ROLLOVER else d.year - 1
