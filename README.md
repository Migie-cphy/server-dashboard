# HPC Job Dashboard

A lightweight local web dashboard for monitoring HPC jobs across multiple servers (SLURM / PBS / LSF) in one place.

No software needs to be installed on remote servers — the dashboard connects via SSH using your existing keys and runs scheduler commands (`squeue`, `qstat`, `bjobs`) to collect job data.

## Quick Start

```bash
# 1. Install dependencies (only 3 packages)
pip install -r requirements.txt

# 2. Create your config file
cp config.example.toml config.toml

# 3. Edit config.toml with your server details (see below)

# 4. Run
python app.py
```

Open http://localhost:8050 in your browser.

## Configuration

Edit `config.toml`:

```toml
[dashboard]
port = 8050           # local web server port
poll_interval = 30    # seconds between polling cycles
ssh_timeout = 15      # SSH connection timeout in seconds

[[servers]]
name = "Cluster-A"
host = "login.cluster-a.edu"
user = "jsmith"
scheduler = "slurm"           # slurm | pbs | lsf

[[servers]]
name = "Cluster-B"
host = "login.cluster-b.edu"
user = "jsmith"
scheduler = "pbs"
```

Add as many `[[servers]]` blocks as you need — one per cluster.

### SSH Authentication

The dashboard reads your `~/.ssh/config` automatically, including:
- HostName aliases
- IdentityFile (key paths)
- ProxyCommand / jump hosts
- Custom ports

Make sure you can `ssh <host>` without a password prompt (use ssh-agent or key-based auth).

## Features

- **Unified view** — jobs from all servers in a single table
- **Auto-refresh** — SSE (Server-Sent Events) pushes updates to the browser, no manual reload needed
- **Sort** — click any column header to sort
- **Filter** — by server, by status, or free-text search
- **Status colors** — green (running), yellow (pending), orange (held), red (error), grey (completed)
- **Copy working directory** — click a path to copy it to clipboard
- **Offline detection** — if a server is unreachable, it shows as offline without affecting others

## Supported Schedulers

| Scheduler | Command Used | Tested Versions |
|-----------|-------------|-----------------|
| SLURM | `squeue --me --json` | 21.08+ |
| PBS/Torque | `qstat -u $USER -f -F json` | PBS Pro 19+, OpenPBS |
| LSF | `bjobs -json` | LSF 10.1+ |

## Requirements

- Python 3.11+
- SSH access to your HPC clusters (key-based, no password prompts)
- Remote servers must have JSON output support in their scheduler commands

## Troubleshooting

**"Command failed" errors in the log**
Your scheduler may not support JSON output. Check by running the command manually on the server (e.g., `squeue --me --json`).

**Connection timeouts**
Increase `ssh_timeout` in `config.toml`. If you use a jump host, make sure it's configured in `~/.ssh/config`.

**No jobs shown but server is online**
The dashboard only shows your own jobs. Verify that the `user` in `config.toml` matches your account on the cluster.
