"""Discord integration package."""
from .bot import bot, CalendarBot
from .ui_components import (
    create_event_embed,
    create_event_list_embed,
    create_week_embed,
    create_success_embed,
    create_error_embed,
    create_info_embed,
    ConfirmView,
    DeleteConfirmView,
    UndoDeleteView,
    ReminderSnoozeView,
    AddEventModal,
    Colors,
)

__all__ = [
    "bot",
    "CalendarBot",
    "create_event_embed",
    "create_event_list_embed",
    "create_week_embed",
    "create_success_embed",
    "create_error_embed",
    "create_info_embed",
    "ConfirmView",
    "DeleteConfirmView",
    "UndoDeleteView",
    "ReminderSnoozeView",
    "AddEventModal",
    "Colors",
]
