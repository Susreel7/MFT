#!/usr/bin/env python3
"""
MFT Trading System - Economic Calendar
=======================================
Track important market events:
- RBI policy announcements
- Expiry dates (monthly, weekly)
- US Fed events
- Corporate earnings
- Public holidays
"""

import os
import json
import logging
from datetime import datetime, date, timedelta
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field, asdict
from enum import Enum
import calendar

logger = logging.getLogger(__name__)


# =============================================================================
# Event Types
# =============================================================================

class EventType(str, Enum):
    RBI_POLICY = "RBI_POLICY"
    US_FED = "US_FED"
    MONTHLY_EXPIRY = "MONTHLY_EXPIRY"
    WEEKLY_EXPIRY = "WEEKLY_EXPIRY"
    EARNINGS = "EARNINGS"
    HOLIDAY = "HOLIDAY"
    ECONOMIC_DATA = "ECONOMIC_DATA"
    OTHER = "OTHER"


class EventImpact(str, Enum):
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


@dataclass
class CalendarEvent:
    """Single calendar event."""
    date: str
    time: str
    event_type: EventType
    title: str
    description: str = ""
    impact: EventImpact = EventImpact.MEDIUM
    country: str = "IN"
    symbol: str = ""  # For earnings
    
    def to_dict(self) -> Dict:
        return {
            'date': self.date,
            'time': self.time,
            'event_type': self.event_type.value,
            'title': self.title,
            'description': self.description,
            'impact': self.impact.value,
            'country': self.country,
            'symbol': self.symbol
        }


# =============================================================================
# Economic Calendar
# =============================================================================

class EconomicCalendar:
    """Track and manage economic calendar events."""
    
    # Fixed holidays for 2024-2026
    NSE_HOLIDAYS = {
        2024: [
            "2024-01-26",  # Republic Day
            "2024-03-08",  # Mahashivratri
            "2024-03-25",  # Holi
            "2024-03-29",  # Good Friday
            "2024-04-11",  # Id-Ul-Fitr
            "2024-04-14",  # Dr. Ambedkar Jayanti
            "2024-04-17",  # Ram Navami
            "2024-04-21",  # Mahavir Jayanti
            "2024-05-01",  # Maharashtra Day
            "2024-05-23",  # Buddha Purnima
            "2024-06-17",  # Eid ul-Adha
            "2024-07-17",  # Muharram
            "2024-08-15",  # Independence Day
            "2024-10-02",  # Mahatma Gandhi Jayanti
            "2024-11-01",  # Diwali
            "2024-11-15",  # Guru Nanak Jayanti
            "2024-12-25",  # Christmas
        ],
        2025: [
            "2025-01-26",  # Republic Day
            "2025-02-26",  # Mahashivratri
            "2025-03-14",  # Holi
            "2025-03-31",  # Id-Ul-Fitr
            "2025-04-06",  # Ram Navami
            "2025-04-10",  # Mahavir Jayanti
            "2025-04-14",  # Dr. Ambedkar Jayanti
            "2025-04-18",  # Good Friday
            "2025-05-01",  # Maharashtra Day
            "2025-05-12",  # Buddha Purnima
            "2025-06-07",  # Eid ul-Adha
            "2025-07-06",  # Muharram
            "2025-08-15",  # Independence Day
            "2025-08-16",  # Janmashtami
            "2025-10-02",  # Mahatma Gandhi Jayanti
            "2025-10-20",  # Diwali
            "2025-11-05",  # Guru Nanak Jayanti
            "2025-12-25",  # Christmas
        ],
        2026: [
            "2026-01-26",  # Republic Day
            "2026-02-17",  # Mahashivratri
            "2026-03-03",  # Holi
            "2026-03-20",  # Id-Ul-Fitr
            "2026-03-27",  # Ram Navami
            "2026-03-31",  # Mahavir Jayanti
            "2026-04-03",  # Good Friday
            "2026-04-14",  # Dr. Ambedkar Jayanti
            "2026-05-01",  # Maharashtra Day/Buddha Purnima
            "2026-05-27",  # Eid ul-Adha
            "2026-06-26",  # Muharram
            "2026-08-05",  # Janmashtami
            "2026-08-15",  # Independence Day
            "2026-10-02",  # Mahatma Gandhi Jayanti
            "2026-10-09",  # Diwali (Laxmi Pujan)
            "2026-10-25",  # Guru Nanak Jayanti
            "2026-12-25",  # Christmas
        ]
    }
    
    # Approximate RBI policy dates (2024-2026)
    RBI_POLICY_DATES = {
        2024: ["2024-02-08", "2024-04-05", "2024-06-07", "2024-08-08", "2024-10-09", "2024-12-06"],
        2025: ["2025-02-07", "2025-04-04", "2025-06-06", "2025-08-07", "2025-10-08", "2025-12-05"],
        2026: ["2026-02-06", "2026-04-03", "2026-06-05", "2026-08-06", "2026-10-08", "2026-12-04"],
    }
    
    # US Fed FOMC dates (approximate)
    US_FED_DATES = {
        2024: ["2024-01-31", "2024-03-20", "2024-05-01", "2024-06-12", "2024-07-31", 
               "2024-09-18", "2024-11-07", "2024-12-18"],
        2025: ["2025-01-29", "2025-03-19", "2025-05-07", "2025-06-18", "2025-07-30",
               "2025-09-17", "2025-11-05", "2025-12-17"],
        2026: ["2026-01-28", "2026-03-18", "2026-05-06", "2026-06-17", "2026-07-29",
               "2026-09-16", "2026-11-04", "2026-12-16"],
    }
    
    def __init__(self):
        self._custom_events: List[CalendarEvent] = []
    
    # =========================================================================
    # Expiry Calculations
    # =========================================================================
    
    def get_monthly_expiry(self, year: int, month: int) -> date:
        """Get monthly expiry date (last Thursday of month)."""
        # Find last day of month
        last_day = calendar.monthrange(year, month)[1]
        
        # Find last Thursday
        d = date(year, month, last_day)
        while d.weekday() != 3:  # Thursday = 3
            d -= timedelta(days=1)
        
        # Adjust for holidays
        while d.isoformat() in self.NSE_HOLIDAYS.get(year, []):
            d -= timedelta(days=1)
        
        return d
    
    def get_weekly_expiry(self, target_date: date) -> date:
        """Get weekly expiry (Thursday of the week)."""
        # Find Thursday of the week
        days_until_thursday = (3 - target_date.weekday()) % 7
        if days_until_thursday == 0 and target_date.weekday() > 3:
            days_until_thursday = 7
        
        expiry = target_date + timedelta(days=days_until_thursday)
        
        # Check if it's a holiday
        year = expiry.year
        while expiry.isoformat() in self.NSE_HOLIDAYS.get(year, []):
            expiry -= timedelta(days=1)
        
        return expiry
    
    def get_next_expiry(self, current_date: date = None) -> date:
        """Get next expiry date from current date."""
        if current_date is None:
            current_date = date.today()
        
        expiry = self.get_weekly_expiry(current_date)
        
        # If today is past weekly expiry, get next week's
        if expiry <= current_date:
            expiry = self.get_weekly_expiry(current_date + timedelta(days=7))
        
        return expiry
    
    def is_monthly_expiry(self, target_date: date) -> bool:
        """Check if given date is monthly expiry."""
        monthly = self.get_monthly_expiry(target_date.year, target_date.month)
        return target_date == monthly
    
    def days_to_expiry(self, current_date: date = None) -> int:
        """Get days to next expiry."""
        if current_date is None:
            current_date = date.today()
        
        next_exp = self.get_next_expiry(current_date)
        return (next_exp - current_date).days
    
    # =========================================================================
    # Holiday Functions
    # =========================================================================
    
    def is_holiday(self, target_date: date) -> bool:
        """Check if date is a market holiday."""
        if target_date.weekday() >= 5:  # Weekend
            return True
        
        return target_date.isoformat() in self.NSE_HOLIDAYS.get(target_date.year, [])
    
    def is_trading_day(self, target_date: date) -> bool:
        """Check if date is a trading day."""
        return not self.is_holiday(target_date)
    
    def get_next_trading_day(self, current_date: date = None) -> date:
        """Get next trading day."""
        if current_date is None:
            current_date = date.today()
        
        next_day = current_date + timedelta(days=1)
        while self.is_holiday(next_day):
            next_day += timedelta(days=1)
        
        return next_day
    
    def get_holidays(self, year: int = None) -> List[str]:
        """Get list of holidays for a year."""
        if year is None:
            year = date.today().year
        return self.NSE_HOLIDAYS.get(year, [])
    
    # =========================================================================
    # Event Functions
    # =========================================================================
    
    def get_events(self, start_date: date = None, end_date: date = None,
                   event_types: List[EventType] = None) -> List[CalendarEvent]:
        """Get calendar events for date range."""
        if start_date is None:
            start_date = date.today()
        if end_date is None:
            end_date = start_date + timedelta(days=30)
        
        events = []
        
        year = start_date.year
        
        # Add holiday events
        for holiday_date in self.NSE_HOLIDAYS.get(year, []):
            hd = date.fromisoformat(holiday_date)
            if start_date <= hd <= end_date:
                events.append(CalendarEvent(
                    date=holiday_date,
                    time="00:00",
                    event_type=EventType.HOLIDAY,
                    title="NSE Holiday",
                    impact=EventImpact.HIGH
                ))
        
        # Add RBI policy events
        for rbi_date in self.RBI_POLICY_DATES.get(year, []):
            rd = date.fromisoformat(rbi_date)
            if start_date <= rd <= end_date:
                events.append(CalendarEvent(
                    date=rbi_date,
                    time="10:00",
                    event_type=EventType.RBI_POLICY,
                    title="RBI Monetary Policy Decision",
                    description="RBI MPC meeting outcome",
                    impact=EventImpact.HIGH,
                    country="IN"
                ))
        
        # Add US Fed events
        for fed_date in self.US_FED_DATES.get(year, []):
            fd = date.fromisoformat(fed_date)
            if start_date <= fd <= end_date:
                events.append(CalendarEvent(
                    date=fed_date,
                    time="18:30",  # IST (2pm ET)
                    event_type=EventType.US_FED,
                    title="US Federal Reserve FOMC Decision",
                    description="Federal Reserve interest rate decision",
                    impact=EventImpact.HIGH,
                    country="US"
                ))
        
        # Add expiry events
        current = start_date
        while current <= end_date:
            # Weekly expiry
            weekly_exp = self.get_weekly_expiry(current)
            if start_date <= weekly_exp <= end_date:
                if self.is_monthly_expiry(weekly_exp):
                    events.append(CalendarEvent(
                        date=weekly_exp.isoformat(),
                        time="15:30",
                        event_type=EventType.MONTHLY_EXPIRY,
                        title="Monthly F&O Expiry",
                        description="Monthly futures and options expiry",
                        impact=EventImpact.HIGH
                    ))
                else:
                    events.append(CalendarEvent(
                        date=weekly_exp.isoformat(),
                        time="15:30",
                        event_type=EventType.WEEKLY_EXPIRY,
                        title="Weekly Options Expiry",
                        description="Weekly index options expiry",
                        impact=EventImpact.MEDIUM
                    ))
            
            current += timedelta(days=7)
        
        # Add custom events
        for event in self._custom_events:
            ed = date.fromisoformat(event.date)
            if start_date <= ed <= end_date:
                if event_types is None or event.event_type in event_types:
                    events.append(event)
        
        # Filter by event types
        if event_types:
            events = [e for e in events if e.event_type in event_types]
        
        # Sort by date
        events.sort(key=lambda e: (e.date, e.time))
        
        # Remove duplicates
        seen = set()
        unique_events = []
        for e in events:
            key = (e.date, e.event_type, e.title)
            if key not in seen:
                seen.add(key)
                unique_events.append(e)
        
        return unique_events
    
    def get_upcoming_events(self, days: int = 7) -> List[CalendarEvent]:
        """Get events for next N days."""
        today = date.today()
        return self.get_events(today, today + timedelta(days=days))
    
    def get_today_events(self) -> List[CalendarEvent]:
        """Get today's events."""
        today = date.today()
        return self.get_events(today, today)
    
    def add_custom_event(self, event: CalendarEvent):
        """Add a custom event."""
        self._custom_events.append(event)
    
    # =========================================================================
    # Summary Functions
    # =========================================================================
    
    def get_market_summary(self, target_date: date = None) -> Dict:
        """Get market summary for a date."""
        if target_date is None:
            target_date = date.today()
        
        return {
            'date': target_date.isoformat(),
            'is_trading_day': self.is_trading_day(target_date),
            'is_holiday': self.is_holiday(target_date),
            'days_to_expiry': self.days_to_expiry(target_date),
            'next_expiry': self.get_next_expiry(target_date).isoformat(),
            'is_monthly_expiry_week': self.is_monthly_expiry(self.get_next_expiry(target_date)),
            'events_today': [e.to_dict() for e in self.get_today_events()],
            'upcoming_events': [e.to_dict() for e in self.get_upcoming_events(7)]
        }


# =============================================================================
# Convenience Functions
# =============================================================================

def is_trading_day(target_date: date = None) -> bool:
    """Quick check if date is trading day."""
    cal = EconomicCalendar()
    return cal.is_trading_day(target_date or date.today())


def get_days_to_expiry() -> int:
    """Quick function to get days to next expiry."""
    cal = EconomicCalendar()
    return cal.days_to_expiry()


def get_upcoming_events(days: int = 7) -> List[Dict]:
    """Quick function to get upcoming events."""
    cal = EconomicCalendar()
    return [e.to_dict() for e in cal.get_upcoming_events(days)]

