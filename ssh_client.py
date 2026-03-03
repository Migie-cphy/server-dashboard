"""SSH client wrapper around Paramiko with connection pooling and ~/.ssh/config integration."""

import logging
import os
import threading

import paramiko

log = logging.getLogger(__name__)


class SSHClient:
    """Manages persistent SSH connections to remote servers."""

    def __init__(self, timeout: int = 15):
        self.timeout = timeout
        self._connections: dict[str, paramiko.SSHClient] = {}
        self._lock = threading.Lock()
        self._ssh_config = self._load_ssh_config()

    # ------------------------------------------------------------------
    @staticmethod
    def _load_ssh_config() -> paramiko.SSHConfig:
        config = paramiko.SSHConfig()
        config_path = os.path.expanduser("~/.ssh/config")
        if os.path.exists(config_path):
            with open(config_path) as f:
                config.parse(f)
        return config

    # ------------------------------------------------------------------
    def _make_key(self, host: str, user: str | None) -> str:
        return f"{user or '_'}@{host}"

    # ------------------------------------------------------------------
    def _connect(self, host: str, user: str | None) -> paramiko.SSHClient:
        """Create a new SSH connection, applying ~/.ssh/config overrides."""
        cfg = self._ssh_config.lookup(host)

        actual_host = cfg.get("hostname", host)
        actual_user = cfg.get("user") or user or os.getlogin()
        port = int(cfg.get("port", 22))

        client = paramiko.SSHClient()
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())

        # Collect identity files from ssh config
        key_filename = cfg.get("identityfile")

        connect_kwargs: dict = dict(
            hostname=actual_host,
            port=port,
            username=actual_user,
            timeout=self.timeout,
            allow_agent=True,
            look_for_keys=True,
        )
        if key_filename:
            # paramiko accepts a list of key filenames
            connect_kwargs["key_filename"] = [
                os.path.expanduser(k) for k in key_filename
            ]

        proxy_command = cfg.get("proxycommand")
        if proxy_command:
            connect_kwargs["sock"] = paramiko.ProxyCommand(proxy_command)

        client.connect(**connect_kwargs)
        return client

    # ------------------------------------------------------------------
    def get_connection(self, host: str, user: str | None) -> paramiko.SSHClient:
        """Return a cached connection or create a new one."""
        key = self._make_key(host, user)
        with self._lock:
            client = self._connections.get(key)
            if client is not None:
                # Check if the connection is still alive
                transport = client.get_transport()
                if transport is not None and transport.is_active():
                    return client
                # Dead connection – clean up
                try:
                    client.close()
                except Exception:
                    pass

            # Create new connection
            client = self._connect(host, user)
            self._connections[key] = client
            return client

    # ------------------------------------------------------------------
    def run_command(self, host: str, user: str | None, command: str) -> str:
        """Execute *command* on the remote host and return stdout.

        Raises ``RuntimeError`` on non-zero exit or timeout.
        Returns stdout even on non-zero exit if stdout has data
        (some tools like bjobs return 255 when there are no jobs).
        """
        client = self.get_connection(host, user)
        # Wrap in 'bash -l' via heredoc so PATH is loaded from profile,
        # and quotes inside the command are preserved without escaping issues.
        wrapped = f"bash -l <<DASHEOF\n{command}\nDASHEOF"
        _, stdout, stderr = client.exec_command(wrapped, timeout=self.timeout)
        exit_code = stdout.channel.recv_exit_status()
        out = stdout.read().decode(errors="replace")
        if exit_code != 0:
            # If we got stdout data, return it — let the parser handle it
            if out.strip():
                return out
            err = stderr.read().decode(errors="replace")
            raise RuntimeError(
                f"Command failed (exit {exit_code}) on {host}: {err.strip()}"
            )
        return out

    # ------------------------------------------------------------------
    def close_all(self) -> None:
        with self._lock:
            for client in self._connections.values():
                try:
                    client.close()
                except Exception:
                    pass
            self._connections.clear()
