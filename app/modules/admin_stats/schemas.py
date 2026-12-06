from decimal import Decimal

from pydantic import BaseModel


class AdminStatsResponse(BaseModel):
    total_users: int
    active_users: int
    cameras_by_status: dict[str, int]
    total_revenue_paid: Decimal
    unpaid_invoices_count: int
    events_today: int
    events_false_alarm: int
    workers_by_status: dict[str, int]
