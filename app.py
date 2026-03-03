#!/usr/bin/env python3
"""HPC Job Dashboard – lightweight local web panel for monitoring HPC jobs."""

from __future__ import annotations

import logging
import shutil
import sys
import tomllib
from pathlib import Path

from flask import Flask, jsonify, send_from_directory

from poller import Poller

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
CONFIG_PATH = BASE_DIR / "config.toml"
EXAMPLE_CONFIG_PATH = BASE_DIR / "config.example.toml"

app = Flask(__name__, static_folder="static")
poller: Poller | None = None


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

def load_config() -> dict:
    """Load config.toml and return parsed dict. Auto-create template if missing."""
    if not CONFIG_PATH.exists():
        if EXAMPLE_CONFIG_PATH.exists():
            shutil.copy(EXAMPLE_CONFIG_PATH, CONFIG_PATH)
            log.info("Created config.toml from config.example.toml")
        else:
            # Write a minimal template
            CONFIG_PATH.write_text(
                '[dashboard]\nport = 8050\npoll_interval = 30\nssh_timeout = 15\n\n'
                '[[servers]]\nname = "Example"\nhost = "login.example.edu"\n'
                'user = "youruser"\nscheduler = "slurm"\n'
            )
            log.info("Created config.toml template")

        print("\n" + "=" * 60)
        print("  config.toml has been created.")
        print("  Please edit it with your HPC server details, then re-run.")
        print("=" * 60 + "\n")
        sys.exit(0)

    with open(CONFIG_PATH, "rb") as f:
        return tomllib.load(f)


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/api/jobs")
def api_jobs():
    return jsonify(jobs=poller.jobs, last_update=poller.last_update)


@app.route("/api/servers")
def api_servers():
    return jsonify(servers=poller.server_status, last_update=poller.last_update)



# ---------------------------------------------------------------------------
# Startup
# ---------------------------------------------------------------------------

def main() -> None:
    global poller

    config = load_config()
    dashboard = config.get("dashboard", {})
    port = dashboard.get("port", 8050)
    poll_interval = dashboard.get("poll_interval", 30)
    ssh_timeout = dashboard.get("ssh_timeout", 15)
    servers = config.get("servers", [])

    if not servers:
        print("No servers configured in config.toml. Please add at least one [[servers]] block.")
        sys.exit(1)

    poller = Poller(servers, poll_interval=poll_interval, ssh_timeout=ssh_timeout)
    poller.start()

    print(f"\n  HPC Job Dashboard running at http://localhost:{port}\n")

    try:
        from waitress import serve
        serve(app, host="127.0.0.1", port=port)
    except ImportError:
        log.warning("waitress not installed, falling back to Flask dev server")
        app.run(host="127.0.0.1", port=port, threaded=True)


if __name__ == "__main__":
    main()
