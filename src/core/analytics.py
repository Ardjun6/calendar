"""
Analytics Service
Provides time tracking, insights, and statistics for calendar events.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, List, Dict, Any
from dataclasses import dataclass
from collections import defaultdict
from enum import Enum

from sqlalchemy import select, func, and_, extract
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)


class TimeRange(str, Enum):
    """Predefined time ranges for analytics."""
    TODAY = "today"
    YESTERDAY = "yesterday"
    THIS_WEEK = "this_week"
    LAST_WEEK = "last_week"
    THIS_MONTH = "this_month"
    LAST_MONTH = "last_month"
    THIS_YEAR = "this_year"
    LAST_30_DAYS = "last_30_days"
    LAST_90_DAYS = "last_90_days"
    CUSTOM = "custom"


@dataclass
class TimeStats:
    """Time statistics for a period."""
    total_events: int
    total_hours: float
    avg_event_duration_minutes: float
    busiest_day: Optional[str]
    busiest_hour: Optional[int]
    events_by_day: Dict[str, int]
    events_by_hour: Dict[int, int]
    hours_by_category: Dict[str, float]
    completion_rate: float  # For events with completion tracking


@dataclass 
class ProductivityScore:
    """Productivity metrics."""
    score: int  # 0-100
    trend: str  # "up", "down", "stable"
    trend_percentage: float
    factors: Dict[str, Any]


@dataclass
class InsightItem:
    """A single insight or recommendation."""
    type: str  # "tip", "warning", "achievement"
    title: str
    description: str
    icon: str
    priority: int


def _now_utc() -> datetime:
    """Get current UTC time."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def get_time_range_dates(time_range: TimeRange, start: Optional[datetime] = None, end: Optional[datetime] = None) -> tuple:
    """Get start and end dates for a time range."""
    now = _now_utc()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    
    if time_range == TimeRange.TODAY:
        return today, now
    elif time_range == TimeRange.YESTERDAY:
        return today - timedelta(days=1), today
    elif time_range == TimeRange.THIS_WEEK:
        start_of_week = today - timedelta(days=today.weekday())
        return start_of_week, now
    elif time_range == TimeRange.LAST_WEEK:
        start_of_week = today - timedelta(days=today.weekday())
        return start_of_week - timedelta(days=7), start_of_week
    elif time_range == TimeRange.THIS_MONTH:
        start_of_month = today.replace(day=1)
        return start_of_month, now
    elif time_range == TimeRange.LAST_MONTH:
        start_of_month = today.replace(day=1)
        prev_month = start_of_month - timedelta(days=1)
        start_of_prev_month = prev_month.replace(day=1)
        return start_of_prev_month, start_of_month
    elif time_range == TimeRange.THIS_YEAR:
        start_of_year = today.replace(month=1, day=1)
        return start_of_year, now
    elif time_range == TimeRange.LAST_30_DAYS:
        return today - timedelta(days=30), now
    elif time_range == TimeRange.LAST_90_DAYS:
        return today - timedelta(days=90), now
    elif time_range == TimeRange.CUSTOM and start and end:
        return start, end
    else:
        return today - timedelta(days=7), now


class AnalyticsService:
    """Service for calendar analytics and time tracking."""
    
    def __init__(self, session: AsyncSession):
        self.session = session
    
    async def get_time_stats(
        self,
        owner_id: str,
        time_range: TimeRange = TimeRange.THIS_WEEK,
        start: Optional[datetime] = None,
        end: Optional[datetime] = None,
    ) -> TimeStats:
        """Get time statistics for a period."""
        from src.database.models import Event, Calendar
        
        range_start, range_end = get_time_range_dates(time_range, start, end)
        
        # Get all events in range
        result = await self.session.execute(
            select(Event)
            .join(Calendar)
            .where(
                and_(
                    Calendar.owner_id == owner_id,
                    Event.start_time >= range_start,
                    Event.start_time < range_end,
                )
            )
            .order_by(Event.start_time)
        )
        events = result.scalars().all()
        
        # Calculate statistics
        total_events = len(events)
        total_minutes = 0
        events_by_day = defaultdict(int)
        events_by_hour = defaultdict(int)
        hours_by_category = defaultdict(float)
        
        day_names = ['Maandag', 'Dinsdag', 'Woensdag', 'Donderdag', 'Vrijdag', 'Zaterdag', 'Zondag']
        
        for event in events:
            # Duration
            if event.end_time and event.start_time:
                duration = (event.end_time - event.start_time).total_seconds() / 60
                total_minutes += duration
                
                # Category hours
                category = event.tags[0] if event.tags else 'Overig'
                hours_by_category[category] += duration / 60
            
            # Day distribution
            day_name = day_names[event.start_time.weekday()]
            events_by_day[day_name] += 1
            
            # Hour distribution
            hour = event.start_time.hour
            events_by_hour[hour] += 1
        
        # Find busiest day and hour
        busiest_day = max(events_by_day.items(), key=lambda x: x[1])[0] if events_by_day else None
        busiest_hour = max(events_by_hour.items(), key=lambda x: x[1])[0] if events_by_hour else None
        
        return TimeStats(
            total_events=total_events,
            total_hours=total_minutes / 60,
            avg_event_duration_minutes=total_minutes / total_events if total_events > 0 else 0,
            busiest_day=busiest_day,
            busiest_hour=busiest_hour,
            events_by_day=dict(events_by_day),
            events_by_hour=dict(events_by_hour),
            hours_by_category=dict(hours_by_category),
            completion_rate=0.0,  # Would need completion tracking
        )
    
    async def get_productivity_score(
        self,
        owner_id: str,
        time_range: TimeRange = TimeRange.THIS_WEEK,
    ) -> ProductivityScore:
        """Calculate productivity score based on various factors."""
        
        # Get current period stats
        current_stats = await self.get_time_stats(owner_id, time_range)
        
        # Get previous period for comparison
        if time_range == TimeRange.THIS_WEEK:
            prev_range = TimeRange.LAST_WEEK
        elif time_range == TimeRange.THIS_MONTH:
            prev_range = TimeRange.LAST_MONTH
        else:
            prev_range = TimeRange.LAST_30_DAYS
        
        prev_stats = await self.get_time_stats(owner_id, prev_range)
        
        # Calculate score components
        score = 50  # Base score
        factors = {}
        
        # Event consistency (regular scheduling)
        if current_stats.total_events > 0:
            day_variance = len(set(current_stats.events_by_day.values()))
            consistency_bonus = min(20, day_variance * 3)
            score += consistency_bonus
            factors['consistency'] = {'score': consistency_bonus, 'label': 'Consistentie'}
        
        # Time utilization (not too few, not too many events)
        if 10 <= current_stats.total_events <= 50:
            utilization_bonus = 15
        elif current_stats.total_events > 50:
            utilization_bonus = 5  # Too busy might mean overcommitted
        else:
            utilization_bonus = current_stats.total_events
        score += utilization_bonus
        factors['utilization'] = {'score': utilization_bonus, 'label': 'Tijdsbenutting'}
        
        # Balance (events spread across day)
        work_hours = sum(current_stats.events_by_hour.get(h, 0) for h in range(9, 18))
        total_hour_events = sum(current_stats.events_by_hour.values())
        if total_hour_events > 0:
            work_ratio = work_hours / total_hour_events
            balance_bonus = int(work_ratio * 15)
            score += balance_bonus
            factors['balance'] = {'score': balance_bonus, 'label': 'Werk-privé balans'}
        
        # Cap score at 100
        score = min(100, max(0, score))
        
        # Calculate trend
        if prev_stats.total_events > 0:
            change = (current_stats.total_events - prev_stats.total_events) / prev_stats.total_events
            if change > 0.1:
                trend = "up"
            elif change < -0.1:
                trend = "down"
            else:
                trend = "stable"
            trend_percentage = change * 100
        else:
            trend = "stable"
            trend_percentage = 0
        
        return ProductivityScore(
            score=score,
            trend=trend,
            trend_percentage=trend_percentage,
            factors=factors,
        )
    
    async def get_insights(
        self,
        owner_id: str,
        time_range: TimeRange = TimeRange.THIS_WEEK,
    ) -> List[InsightItem]:
        """Generate insights and recommendations."""
        stats = await self.get_time_stats(owner_id, time_range)
        insights = []
        
        # Check for patterns and generate insights
        
        # Busiest day insight
        if stats.busiest_day:
            insights.append(InsightItem(
                type="tip",
                title=f"Drukste dag: {stats.busiest_day}",
                description=f"Je hebt de meeste events op {stats.busiest_day}. Overweeg om taken te spreiden.",
                icon="📊",
                priority=2,
            ))
        
        # Early morning events
        early_events = sum(stats.events_by_hour.get(h, 0) for h in range(6, 9))
        if early_events > 5:
            insights.append(InsightItem(
                type="tip",
                title="Vroege vogel",
                description=f"Je hebt {early_events} events gepland voor 9:00. Zorg voor voldoende rust!",
                icon="🌅",
                priority=3,
            ))
        
        # Evening events
        evening_events = sum(stats.events_by_hour.get(h, 0) for h in range(18, 23))
        if evening_events > 10:
            insights.append(InsightItem(
                type="warning",
                title="Veel avondafspraken",
                description=f"Je hebt {evening_events} events na 18:00. Vergeet niet te ontspannen!",
                icon="🌙",
                priority=2,
            ))
        
        # Achievement for many events
        if stats.total_events >= 20:
            insights.append(InsightItem(
                type="achievement",
                title="Drukke week!",
                description=f"Je hebt {stats.total_events} events gehad. Goed bezig met plannen!",
                icon="🏆",
                priority=1,
            ))
        
        # Recommendation for few events
        if stats.total_events < 5:
            insights.append(InsightItem(
                type="tip",
                title="Meer structuur?",
                description="Overweeg om meer vaste momenten in te plannen voor productiviteit.",
                icon="💡",
                priority=3,
            ))
        
        # Category insights
        if stats.hours_by_category:
            top_category = max(stats.hours_by_category.items(), key=lambda x: x[1])
            insights.append(InsightItem(
                type="tip",
                title=f"Meeste tijd aan: {top_category[0]}",
                description=f"Je besteedt {top_category[1]:.1f} uur aan {top_category[0]} events.",
                icon="⏱️",
                priority=2,
            ))
        
        # Sort by priority
        insights.sort(key=lambda x: x.priority)
        
        return insights
    
    async def get_comparison_data(
        self,
        owner_id: str,
        periods: int = 4,
        period_type: str = "week",
    ) -> List[Dict[str, Any]]:
        """Get comparison data for multiple periods."""
        data = []
        now = _now_utc()
        
        for i in range(periods):
            if period_type == "week":
                start = now - timedelta(weeks=i+1)
                end = now - timedelta(weeks=i)
                label = f"Week {periods - i}"
            elif period_type == "month":
                # Approximate month calculation
                start = now - timedelta(days=30*(i+1))
                end = now - timedelta(days=30*i)
                label = f"Maand {periods - i}"
            else:
                start = now - timedelta(days=i+1)
                end = now - timedelta(days=i)
                label = f"Dag {periods - i}"
            
            stats = await self.get_time_stats(
                owner_id,
                TimeRange.CUSTOM,
                start=start,
                end=end,
            )
            
            data.append({
                "label": label,
                "events": stats.total_events,
                "hours": round(stats.total_hours, 1),
                "avg_duration": round(stats.avg_event_duration_minutes, 0),
            })
        
        return list(reversed(data))
    
    async def get_heatmap_data(
        self,
        owner_id: str,
        weeks: int = 12,
    ) -> List[Dict[str, Any]]:
        """Get activity heatmap data (like GitHub contributions)."""
        from src.database.models import Event, Calendar
        
        now = _now_utc()
        start = now - timedelta(weeks=weeks)
        
        result = await self.session.execute(
            select(
                func.date(Event.start_time).label('date'),
                func.count(Event.id).label('count')
            )
            .join(Calendar)
            .where(
                and_(
                    Calendar.owner_id == owner_id,
                    Event.start_time >= start,
                    Event.start_time < now,
                )
            )
            .group_by(func.date(Event.start_time))
        )
        
        # Create dict for easy lookup
        event_counts = {str(row.date): row.count for row in result}
        
        # Generate all dates in range
        heatmap = []
        current = start.date()
        end_date = now.date()
        
        while current <= end_date:
            date_str = str(current)
            count = event_counts.get(date_str, 0)
            
            # Calculate intensity (0-4)
            if count == 0:
                intensity = 0
            elif count <= 2:
                intensity = 1
            elif count <= 5:
                intensity = 2
            elif count <= 10:
                intensity = 3
            else:
                intensity = 4
            
            heatmap.append({
                "date": date_str,
                "count": count,
                "intensity": intensity,
                "weekday": current.weekday(),
            })
            
            current += timedelta(days=1)
        
        return heatmap
    
    async def get_summary(self, owner_id: str) -> Dict[str, Any]:
        """Get a complete analytics summary."""
        stats = await self.get_time_stats(owner_id, TimeRange.THIS_WEEK)
        productivity = await self.get_productivity_score(owner_id, TimeRange.THIS_WEEK)
        insights = await self.get_insights(owner_id, TimeRange.THIS_WEEK)
        comparison = await self.get_comparison_data(owner_id, 4, "week")
        heatmap = await self.get_heatmap_data(owner_id, 12)
        
        return {
            "stats": {
                "total_events": stats.total_events,
                "total_hours": round(stats.total_hours, 1),
                "avg_duration": round(stats.avg_event_duration_minutes, 0),
                "busiest_day": stats.busiest_day,
                "busiest_hour": stats.busiest_hour,
                "events_by_day": stats.events_by_day,
                "events_by_hour": stats.events_by_hour,
                "hours_by_category": {k: round(v, 1) for k, v in stats.hours_by_category.items()},
            },
            "productivity": {
                "score": productivity.score,
                "trend": productivity.trend,
                "trend_percentage": round(productivity.trend_percentage, 1),
                "factors": productivity.factors,
            },
            "insights": [
                {
                    "type": i.type,
                    "title": i.title,
                    "description": i.description,
                    "icon": i.icon,
                }
                for i in insights[:5]  # Top 5 insights
            ],
            "comparison": comparison,
            "heatmap": heatmap,
        }
