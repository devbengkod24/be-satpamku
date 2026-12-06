import logging
import uuid
from typing import Protocol

logger = logging.getLogger(__name__)


class WorkerProvisioner(Protocol):
    async def start_instance(self, worker_id: uuid.UUID, worker_name: str) -> None:
        ...

    async def stop_instance(self, worker_id: uuid.UUID, worker_name: str) -> None:
        ...


class NoopLocalProvisioner:
    def __init__(self) -> None:
        self.started: list[str] = []
        self.stopped: list[str] = []

    async def start_instance(self, worker_id: uuid.UUID, worker_name: str) -> None:
        self.started.append(worker_name)
        logger.info("[Provisioner] start_instance(%s, %s)", worker_id, worker_name)

    async def stop_instance(self, worker_id: uuid.UUID, worker_name: str) -> None:
        self.stopped.append(worker_name)
        logger.info("[Provisioner] stop_instance(%s, %s)", worker_id, worker_name)
