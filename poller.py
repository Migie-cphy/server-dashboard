"""Background polling engine – periodically fetches job data from all servers via SSH."""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

from parsers import parse_jobs
from parsers.slurm import COMMAND as SLURM_CMD
from parsers.pbs import COMMAND as PBS_CMD
from parsers.lsf import COMMAND as LSF_CMD
from ssh_client import SSHClient

log = logging.getLogger(__name__)

_SCHEDULER_COMMANDS = {
    "slurm": SLURM_CMD,
    "pbs": PBS_CMD,
    "lsf": LSF_CMD,
}


class Poller:
    """Polls HPC servers for job information on a background thread."""

    def __init__(self, servers: list[dict], poll_interval: int = 30, ssh_timeout: int = 15):
        self.servers = servers
        self.poll_interval = poll_interval
        self.ssh = SSHClient(timeout=ssh_timeout)

        self._jobs: list[dict] = []
        self._server_status: dict[str, dict] = {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._update_id = 0
        self._last_update: str = ""

    # -- public read access --------------------------------------------------
    @property
    def jobs(self) -> list[dict]:
        with self._lock:
            return list(self._jobs)

    @property
    def server_status(self) -> dict[str, dict]:
        with self._lock:
            return dict(self._server_status)

    @property
    def update_id(self) -> int:
        with self._lock:
            return self._update_id

    @property
    def last_update(self) -> str:
        with self._lock:
            return self._last_update

    # -- lifecycle ------------------------------------------------------------
    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        log.info("Poller started (interval=%ds, servers=%d)", self.poll_interval, len(self.servers))

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None
        self.ssh.close_all()

    # -- main loop ------------------------------------------------------------
    def _run(self) -> None:
        # First poll immediately
        self._poll_all()
        while not self._stop.is_set():
            self._stop.wait(self.poll_interval)
            if not self._stop.is_set():
                self._poll_all()

    def _poll_all(self) -> None:
        all_jobs: list[dict] = []
        statuses: dict[str, dict] = {}

        timeout = self.ssh.timeout + 10  # overall timeout with margin
        with ThreadPoolExecutor(max_workers=min(8, len(self.servers) or 1)) as pool:
            futures = {
                pool.submit(self._poll_server, srv): srv
                for srv in self.servers
            }
            try:
                for future in as_completed(futures, timeout=timeout):
                    srv = futures[future]
                    name = srv["name"]
                    try:
                        jobs = future.result()
                        all_jobs.extend(jobs)
                        statuses[name] = {
                            "online": True,
                            "scheduler": srv["scheduler"],
                            "job_count": len(jobs),
                            "error": None,
                        }
                        log.info("Polled %s: %d jobs", name, len(jobs))
                    except Exception as exc:
                        log.warning("Failed to poll %s: %s", name, exc)
                        statuses[name] = {
                            "online": False,
                            "scheduler": srv["scheduler"],
                            "job_count": 0,
                            "error": str(exc),
                        }
            except TimeoutError:
                log.warning("Poll cycle timed out after %ds", timeout)

        # Mark servers that didn't respond in time
        for srv in self.servers:
            if srv["name"] not in statuses:
                log.warning("Server %s timed out", srv["name"])
                statuses[srv["name"]] = {
                    "online": False,
                    "scheduler": srv["scheduler"],
                    "job_count": 0,
                    "error": "Timeout",
                }

        now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        with self._lock:
            self._jobs = all_jobs
            self._server_status = statuses
            self._update_id += 1
            self._last_update = now
        log.info("Poll complete: %d jobs from %d servers", len(all_jobs), len(self.servers))

    def _poll_server(self, srv: dict) -> list[dict]:
        scheduler = srv["scheduler"]
        cmd = _SCHEDULER_COMMANDS.get(scheduler)
        if cmd is None:
            raise ValueError(f"Unknown scheduler: {scheduler}")
        raw = self.ssh.run_command(srv["host"], srv.get("user"), cmd)
        return parse_jobs(scheduler, raw, srv["name"])
