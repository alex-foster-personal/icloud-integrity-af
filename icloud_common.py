"""Config file, process sampling and logging shared by the watcher and the throttle."""
from __future__ import annotations

import configparser
import math
import os
import subprocess
from datetime import datetime
from pathlib import Path

LABEL = "io.github.alex-foster-personal.icloud-integrity-af"
DAEMONS = ("bird", "fileproviderd")
CONFIG_ENV = "ICLOUD_INTEGRITY_AF_CONFIG"


class ConfigError(Exception):
    pass


def config_path(cli_value: str | None) -> Path:
    chosen = cli_value or os.environ.get(CONFIG_ENV) or "~/.config/icloud-integrity-af/config.ini"
    return Path(chosen).expanduser().resolve()


class Config:
    def __init__(self, path: Path):
        self.path = path
        self._ini = configparser.ConfigParser(interpolation=None)
        try:
            with path.open(encoding="utf-8") as fh:
                self._ini.read_file(fh)
        except FileNotFoundError:
            raise ConfigError(f"no config file at {path} (copy config.example.ini there)") from None
        except (OSError, UnicodeError, configparser.Error) as exc:
            raise ConfigError(f"cannot read {path}: {exc}") from None

    def text(self, section: str, key: str) -> str:
        value = self._ini.get(section, key, fallback="").strip()
        if not value:
            raise ConfigError(f"{self.path}: missing setting '{key}' in [{section}]")
        return value

    def number(self, section: str, key: str, allow_zero: bool = False) -> float:
        raw = self.text(section, key)
        try:
            value = float(raw)
        except ValueError:
            value = math.nan
        if not math.isfinite(value) or value < 0 or (value == 0 and not allow_zero):
            need = "zero or more" if allow_zero else "above zero"
            raise ConfigError(f"{self.path}: '{key}' in [{section}] must be a number {need}, got '{raw}'")
        return value

    def file(self, section: str, key: str) -> Path:
        value = Path(self.text(section, key)).expanduser()
        if not value.is_absolute():
            raise ConfigError(f"{self.path}: '{key}' in [{section}] must be absolute or start with ~")
        return value


def parse_cputime(text: str) -> float:
    """Seconds from the TIME column of ps: [days-][hours:]minutes:seconds."""
    days, _, clock = text.rpartition("-")
    seconds = 0.0
    for part in clock.split(":"):
        seconds = seconds * 60 + float(part)
    return (float(days) if days else 0.0) * 86400 + seconds


def daemon_cpu_seconds(names: tuple[str, ...] = DAEMONS) -> dict[int, float]:
    """CPU seconds used so far by each matching process owned by the current user."""
    out = subprocess.run(
        ["/bin/ps", "-Ao", "pid=,uid=,time=,comm="], capture_output=True, text=True, errors="replace", check=True
    ).stdout
    cpu: dict[int, float] = {}
    for line in out.splitlines():
        fields = line.split(None, 3)
        if len(fields) == 4 and int(fields[1]) == os.getuid() and Path(fields[3]).name in names:
            cpu[int(fields[0])] = parse_cputime(fields[2])
    return cpu


def append_log(path: Path, message: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(f"{datetime.now().isoformat(timespec='seconds')} {message}\n")
