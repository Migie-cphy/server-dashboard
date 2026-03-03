"""Parser for PBS/Torque qstat output.

Supports both:
- PBS Pro: qstat -f -F json  (JSON output)
- Torque:  qstat -u $USER -f (text output, no JSON support)

The command tries JSON first; if it fails, falls back to text parsing.
"""

from __future__ import annotations

import json
import logging
import re

log = logging.getLogger(__name__)

# Try JSON first (PBS Pro), fall back to plain text (Torque)
COMMAND = "qstat -u $USER -f -F json 2>/dev/null || qstat -u $USER -f"

_STATUS_MAP = {
    "R": "running",
    "Q": "pending",
    "H": "held",
    "S": "held",
    "E": "error",
    "C": "completed",
    "F": "completed",
    "W": "pending",
    "T": "running",
    "M": "running",
    "B": "running",
}


def parse_pbs(raw: str, server_name: str) -> list[dict]:
    """Return list of job dicts from qstat output (JSON or text)."""
    raw = raw.strip()
    if not raw:
        return []

    # Try JSON first (PBS Pro)
    try:
        data = json.loads(raw)
        return _parse_json(data, server_name)
    except (json.JSONDecodeError, ValueError):
        pass

    # Fall back to text parsing (Torque)
    return _parse_text(raw, server_name)


# ------------------------------------------------------------------
# PBS Pro JSON format
# ------------------------------------------------------------------

def _parse_json(data: dict, server_name: str) -> list[dict]:
    jobs_section = data.get("Jobs", {})
    if not jobs_section:
        return []

    results = []
    for full_id, j in jobs_section.items():
        job_id = full_id.split(".")[0]
        raw_state = j.get("job_state", "?")

        wall = j.get("resources_used", {}).get("walltime", "")

        node_list, cores = _parse_exec_host_pbs(j.get("exec_host", ""))
        rl = j.get("Resource_List", {})
        if not cores:
            cores = _cores_from_nodes_spec(rl.get("nodes", ""))

        results.append(dict(
            job_id=job_id,
            name=j.get("Job_Name", ""),
            status=_STATUS_MAP.get(raw_state, "unknown"),
            queue=j.get("queue", ""),
            node_list=node_list,
            cores=cores,
            wall_time=wall,
            working_dir=j.get("Variable_List", {}).get("PBS_O_WORKDIR", "")
                        if isinstance(j.get("Variable_List"), dict)
                        else _extract_workdir_from_str(j.get("Variable_List", "")),
            submit_time=j.get("ctime", ""),
            server=server_name,
            scheduler="pbs",
            raw_status=raw_state,
        ))
    return results


# ------------------------------------------------------------------
# Torque text format
# ------------------------------------------------------------------

def _parse_text(raw: str, server_name: str) -> list[dict]:
    """Parse Torque ``qstat -f`` text output.

    Each job block starts with ``Job Id: <id>`` and contains indented
    ``key = value`` lines.  Continuation lines start with extra whitespace.
    """
    results = []

    # Split into per-job blocks
    blocks = re.split(r"^Job Id:\s*", raw, flags=re.MULTILINE)
    for block in blocks:
        block = block.strip()
        if not block:
            continue

        # First line is the job id
        lines = block.splitlines()
        full_id = lines[0].strip()
        job_id = full_id.split(".")[0]

        attrs = _parse_attrs(lines[1:])

        raw_state = attrs.get("job_state", "?")

        wall = attrs.get("resources_used.walltime", "")

        node_list, cores = _parse_exec_host_pbs(attrs.get("exec_host", ""))
        if not cores:
            cores = _cores_from_nodes_spec(attrs.get("resource_list.nodes", ""))

        workdir = _extract_workdir_from_str(attrs.get("variable_list", ""))

        results.append(dict(
            job_id=job_id,
            name=attrs.get("job_name", ""),
            status=_STATUS_MAP.get(raw_state, "unknown"),
            queue=attrs.get("queue", ""),
            node_list=node_list,
            cores=cores,
            wall_time=wall,
            working_dir=workdir,
            submit_time=attrs.get("ctime", ""),
            server=server_name,
            scheduler="pbs",
            raw_status=raw_state,
        ))
    return results


def _parse_attrs(lines: list[str]) -> dict[str, str]:
    """Parse indented ``key = value`` lines into a flat dict.

    Key lines look like ``    Job_Name = afm_O`` (key `` = `` value with
    spaces around ``=``).  Continuation lines have the same indentation but
    do NOT match that pattern (e.g. ``    +node5/71+...`` or
    ``    PBS_O_LOGNAME=mjwang,``).
    """
    # Regex for key lines: 4+ spaces, then word-like key, then " = ", then value.
    _KEY_RE = re.compile(r"\s{4}(\w[\w.]*)\s+=\s+(.*)")

    attrs: dict[str, str] = {}
    current_key = ""
    for line in lines:
        if not line.strip():
            continue
        m = _KEY_RE.match(line)
        if m:
            current_key = m.group(1).lower()
            attrs[current_key] = m.group(2).strip()
        elif current_key:
            # Continuation line — append to previous key's value
            attrs[current_key] = attrs.get(current_key, "") + line.strip()
    return attrs


def _parse_exec_host_pbs(exec_host: str) -> tuple[str, int]:
    """Parse PBS exec_host like ``node4/0+node4/1+node1/32+node1/33``.

    Returns (comma-separated unique node names, total core count).
    """
    if not exec_host:
        return "", 0
    slots = exec_host.split("+")
    cores = len(slots)
    # Extract unique node names (part before /)
    nodes = []
    seen = set()
    for s in slots:
        name = s.split("/")[0]
        if name not in seen:
            seen.add(name)
            nodes.append(name)
    return ", ".join(nodes), cores


def _cores_from_nodes_spec(spec: str) -> int:
    """Parse PBS nodes spec like ``2:ppn=32`` → 64 cores."""
    if not spec:
        return 0
    try:
        parts = spec.split(":")
        num_nodes = int(parts[0])
        ppn = 1
        for p in parts[1:]:
            if p.startswith("ppn="):
                ppn = int(p.split("=")[1])
        return num_nodes * ppn
    except (ValueError, IndexError):
        return 0


def _extract_workdir_from_str(var_list: str) -> str:
    """Extract PBS_O_WORKDIR from a comma-separated Variable_List string."""
    for part in var_list.split(","):
        if "PBS_O_WORKDIR=" in part:
            return part.strip().split("PBS_O_WORKDIR=", 1)[1]
    return ""
