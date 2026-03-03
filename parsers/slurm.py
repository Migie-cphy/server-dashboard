"""Parser for SLURM squeue output.

Supports both:
- Modern SLURM (21.08+): squeue --me --json
- Older SLURM: squeue --me -o pipe-delimited text
"""

from __future__ import annotations

import json
import logging

log = logging.getLogger(__name__)

# Try JSON first, fall back to pipe-delimited text
COMMAND = 'squeue --me --json 2>/dev/null || squeue --me -o "%i|%j|%t|%P|%N|%C|%M|%Z|%V"'

_STATUS_MAP = {
    "RUNNING": "running",
    "PENDING": "pending",
    "HELD": "held",
    "SUSPENDED": "held",
    "COMPLETING": "running",
    "COMPLETED": "completed",
    "FAILED": "error",
    "CANCELLED": "error",
    "TIMEOUT": "error",
    "NODE_FAIL": "error",
    "PREEMPTED": "error",
    "OUT_OF_MEMORY": "error",
}

# Short status codes used by squeue -o %t
_SHORT_STATUS_MAP = {
    "R": "running",
    "PD": "pending",
    "S": "held",
    "CG": "running",
    "CD": "completed",
    "F": "error",
    "CA": "error",
    "TO": "error",
    "NF": "error",
    "OOM": "error",
    "PR": "error",
}


def parse_slurm(raw: str, server_name: str) -> list[dict]:
    """Return list of job dicts from squeue output (JSON or text)."""
    raw = raw.strip()
    if not raw:
        return []

    # Try JSON first
    try:
        data = json.loads(raw)
        return _parse_json(data, server_name)
    except (json.JSONDecodeError, ValueError):
        pass

    # Fall back to pipe-delimited text
    return _parse_text(raw, server_name)


# ------------------------------------------------------------------
# JSON format (modern SLURM)
# ------------------------------------------------------------------

def _parse_json(data: dict, server_name: str) -> list[dict]:
    jobs_data = data.get("jobs", [])
    results = []
    for j in jobs_data:
        raw_state = j.get("job_state", ["UNKNOWN"])
        if isinstance(raw_state, list):
            raw_state = raw_state[0] if raw_state else "UNKNOWN"
        raw_state = str(raw_state)

        wall = ""
        time_info = j.get("time", {})
        if isinstance(time_info, dict):
            elapsed = time_info.get("elapsed", 0)
            if elapsed:
                h, rem = divmod(int(elapsed), 3600)
                m, s = divmod(rem, 60)
                wall = f"{h}:{m:02d}:{s:02d}"
        if not wall:
            elapsed = j.get("run_time", 0)
            if elapsed:
                h, rem = divmod(int(elapsed), 3600)
                m, s = divmod(rem, 60)
                wall = f"{h}:{m:02d}:{s:02d}"

        # Node list
        node_list = j.get("nodes", "")
        # CPUs/cores
        cores = 0
        cpus = j.get("cpus", {})
        if isinstance(cpus, dict):
            cores = cpus.get("number", 0)
        elif isinstance(cpus, (int, float)):
            cores = int(cpus)

        submit_time = ""
        st = j.get("submit_time", {})
        if isinstance(st, dict):
            submit_time = str(st.get("number", ""))
        elif st:
            submit_time = str(st)

        results.append(dict(
            job_id=str(j.get("job_id", "")),
            name=j.get("name", ""),
            status=_STATUS_MAP.get(raw_state, "unknown"),
            queue=j.get("partition", ""),
            node_list=node_list,
            cores=cores,
            wall_time=wall,
            working_dir=j.get("current_working_directory", ""),
            submit_time=submit_time,
            server=server_name,
            scheduler="slurm",
            raw_status=raw_state,
        ))
    return results


# ------------------------------------------------------------------
# Text format (older SLURM)
# squeue --me -o "%i|%j|%t|%P|%N|%C|%M|%Z|%V"
# JOBID|NAME|ST|PARTITION|NODELIST|CPUS|TIME|WORK_DIR|SUBMIT_TIME
# ------------------------------------------------------------------

def _parse_text(raw: str, server_name: str) -> list[dict]:
    lines = raw.strip().splitlines()
    if len(lines) < 2:
        return []

    # Skip header line
    results = []
    for line in lines[1:]:
        line = line.strip()
        if not line:
            continue
        parts = line.split("|")
        if len(parts) < 9:
            continue

        job_id, name, st, partition, nodelist, cpus_str, time_str, work_dir, submit_time = parts[:9]
        raw_state = st.strip()

        try:
            cores = int(cpus_str.strip())
        except (ValueError, TypeError):
            cores = 0

        results.append(dict(
            job_id=job_id.strip(),
            name=name.strip(),
            status=_SHORT_STATUS_MAP.get(raw_state, _STATUS_MAP.get(raw_state, "unknown")),
            queue=partition.strip(),
            node_list=nodelist.strip(),
            cores=cores,
            wall_time=time_str.strip(),
            working_dir=work_dir.strip(),
            submit_time=submit_time.strip(),
            server=server_name,
            scheduler="slurm",
            raw_status=raw_state,
        ))
    return results
