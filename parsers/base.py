"""Unified Job dataclass and dispatcher for scheduler-specific parsers."""

from __future__ import annotations

from dataclasses import asdict, dataclass

from .lsf import parse_lsf
from .pbs import parse_pbs
from .slurm import parse_slurm

# Canonical status values
STATUS_RUNNING = "running"
STATUS_PENDING = "pending"
STATUS_HELD = "held"
STATUS_ERROR = "error"
STATUS_COMPLETED = "completed"
STATUS_UNKNOWN = "unknown"


@dataclass
class Job:
    job_id: str
    name: str
    status: str        # one of the STATUS_* constants
    queue: str
    node_list: str
    cores: int
    wall_time: str
    working_dir: str
    submit_time: str
    server: str
    scheduler: str
    raw_status: str

    def to_dict(self) -> dict:
        return asdict(self)


_PARSERS = {
    "slurm": parse_slurm,
    "pbs": parse_pbs,
    "lsf": parse_lsf,
}


def parse_jobs(scheduler: str, raw: str, server_name: str) -> list[dict]:
    """Parse raw command output and return a list of Job dicts."""
    parser = _PARSERS.get(scheduler)
    if parser is None:
        raise ValueError(f"Unknown scheduler: {scheduler}")
    return parser(raw, server_name)
