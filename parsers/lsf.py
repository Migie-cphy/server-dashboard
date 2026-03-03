"""Parser for LSF bjobs -json output."""

from __future__ import annotations

import json
import logging

log = logging.getLogger(__name__)

COMMAND = 'bjobs -o "jobid stat job_name queue exec_host nalloc_slot run_time submit_time sub_cwd" -json'

_STATUS_MAP = {
    "RUN": "running",
    "PEND": "pending",
    "PSUSP": "held",
    "USUSP": "held",
    "SSUSP": "held",
    "EXIT": "error",
    "DONE": "completed",
    "UNKWN": "unknown",
    "WAIT": "pending",
    "ZOMBI": "error",
}


def _parse_exec_host_lsf(exec_host: str) -> str:
    """Parse LSF EXEC_HOST like ``28*nxt002`` or ``2*hostA:4*hostB``.

    Returns comma-separated unique node names.
    """
    if not exec_host or exec_host == "-":
        return ""
    nodes = []
    for part in exec_host.replace(":", " ").split():
        # "28*nxt002" → "nxt002"
        if "*" in part:
            name = part.split("*", 1)[1]
        else:
            name = part
        if name and name not in nodes:
            nodes.append(name)
    return ", ".join(nodes)


def parse_lsf(raw: str, server_name: str) -> list[dict]:
    """Return list of job dicts from bjobs JSON output."""
    raw = raw.strip()
    if not raw:
        return []

    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        log.warning("Failed to parse LSF JSON from %s", server_name)
        return []

    records = data.get("RECORDS", [])
    results = []
    for j in records:
        raw_state = j.get("STAT", "?")

        # Run time – may be a string like "300 second(s)"
        wall = ""
        rt = j.get("RUN_TIME", "")
        if rt:
            rt_str = str(rt).split()[0]
            try:
                secs = int(float(rt_str))
                h, rem = divmod(secs, 3600)
                m, s = divmod(rem, 60)
                wall = f"{h}:{m:02d}:{s:02d}"
            except (ValueError, TypeError):
                wall = str(rt)

        # EXEC_HOST: "28*nxt002" or "host1:host2" — extract node names
        exec_host = j.get("EXEC_HOST", "")
        node_list = _parse_exec_host_lsf(exec_host)

        # Cores
        cores = 0
        try:
            cores = int(j.get("NALLOC_SLOT", 0))
        except (ValueError, TypeError):
            pass

        results.append(dict(
            job_id=str(j.get("JOBID", "")),
            name=j.get("JOB_NAME", ""),
            status=_STATUS_MAP.get(raw_state, "unknown"),
            queue=j.get("QUEUE", ""),
            node_list=node_list,
            cores=cores,
            wall_time=wall,
            working_dir=j.get("SUB_CWD", j.get("CWD", "")),
            submit_time=j.get("SUBMIT_TIME", ""),
            server=server_name,
            scheduler="lsf",
            raw_status=raw_state,
        ))
    return results
