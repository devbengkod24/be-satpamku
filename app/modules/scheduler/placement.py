import uuid
from datetime import datetime, time

from app.modules.workers.models import Worker, WorkerStatus


def _parse_hhmm(value: str) -> time | None:
    parts = value.strip().split(":")
    if len(parts) != 2:
        return None
    try:
        return time(hour=int(parts[0]), minute=int(parts[1]))
    except ValueError:
        return None


def is_within_schedule(schedule: dict | None, now: datetime) -> bool:
    if not schedule:
        return True
    hours_str = schedule.get("hours")
    if not hours_str or "-" not in str(hours_str):
        return True

    start_s, end_s = str(hours_str).split("-", 1)
    start_t = _parse_hhmm(start_s)
    end_t = _parse_hhmm(end_s)
    if start_t is None or end_t is None:
        return True

    current_t = now.timetz().replace(tzinfo=None)
    if start_t <= end_t:
        return start_t <= current_t <= end_t
    return current_t >= start_t or current_t <= end_t


def select_fill_first_worker(
    workers: list[Worker],
    active_counts: dict[uuid.UUID, int],
    live_vram_used: dict[uuid.UUID, int],
    required_vram_mb: int,
) -> Worker | None:
    eligible: list[Worker] = []
    for worker in workers:
        if worker.status not in (WorkerStatus.ONLINE, WorkerStatus.IDLE):
            continue
        if active_counts.get(worker.id, 0) >= worker.max_cameras:
            continue
        if required_vram_mb > 0 and worker.vram_total_mb > 0:
            used = live_vram_used.get(worker.id, 0)
            if (used + required_vram_mb) >= (0.85 * worker.vram_total_mb):
                continue
        eligible.append(worker)

    if not eligible:
        return None

    eligible.sort(key=lambda w: (w.priority, w.name))
    return eligible[0]
