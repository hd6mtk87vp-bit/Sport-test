"""Installation du lancement automatique natif, par OS :

- macOS : launchd (~/Library/LaunchAgents) — une tache calendrier a l'heure
  choisie + une tache RunAtLoad (ouverture de session / reveil) ; la garde
  "un seul passage reussi par jour" du runner evite les doublons.
- Linux : timer systemd utilisateur avec Persistent=true (rattrape le passage
  apres une mise en veille) + declenchement a l'ouverture de session.
- Windows : Planificateur de taches, declencheur DAILY + ONLOGON.
"""
from __future__ import annotations

import os
import platform
import shutil
import subprocess
import sys
from pathlib import Path

APP_ID = "com.healthsync.daily"


def _cmd(config) -> list[str]:
    return [sys.executable, "-m", "health_sync", "daily"]


def _env(config) -> dict:
    env = dict(os.environ)
    env["HEALTH_SYNC_CONFIG"] = str(config.code_dir / "config.yaml")
    env["PYTHONPATH"] = str(config.code_dir) + os.pathsep + env.get("PYTHONPATH", "")
    return env


def _launchd_plist_calendar(config) -> str:
    env = _env(config)
    env_lines = "\n".join(
        f"    <key>{k}</key>\n    <string>{v}</string>" for k, v in env.items()
        if k in ("HEALTH_SYNC_CONFIG", "PYTHONPATH"))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{APP_ID}</string>
  <key>ProgramArguments</key>
  <array>
    <string>{sys.executable}</string>
    <string>-m</string>
    <string>health_sync</string>
    <string>daily</string>
  </array>
  <key>WorkingDirectory</key><string>{config.code_dir}</string>
  <key>EnvironmentVariables</key>
  <dict>
{env_lines}
  </dict>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key><integer>{config.run_hour}</integer>
    <key>Minute</key><integer>{config.run_minute}</integer>
  </dict>
  <key>StandardOutPath</key><string>{config.code_dir}/logs/health-sync.log</string>
  <key>StandardErrorPath</key><string>{config.code_dir}/logs/health-sync.err.log</string>
</dict>
</plist>
"""


def _launchd_plist_login(config) -> str:
    env = _env(config)
    env_lines = "\n".join(
        f"    <key>{k}</key>\n    <string>{v}</string>" for k, v in env.items()
        if k in ("HEALTH_SYNC_CONFIG", "PYTHONPATH"))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>{APP_ID}.login</string>
  <key>ProgramArguments</key>
  <array>
    <string>{sys.executable}</string>
    <string>-m</string>
    <string>health_sync</string>
    <string>daily</string>
  </array>
  <key>WorkingDirectory</key><string>{config.code_dir}</string>
  <key>EnvironmentVariables</key>
  <dict>
{env_lines}
  </dict>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>{config.code_dir}/logs/health-sync.log</string>
  <key>StandardErrorPath</key><string>{config.code_dir}/logs/health-sync.err.log</string>
</dict>
</plist>
"""


def _systemd_service(config) -> str:
    env = _env(config)
    env_lines = "\n".join(f"Environment={k}={v}" for k, v in env.items()
                          if k in ("HEALTH_SYNC_CONFIG", "PYTHONPATH"))
    return f"""[Unit]
Description=Health Sync - collecte quotidienne des donnees de sante

[Service]
Type=oneshot
WorkingDirectory={config.code_dir}
ExecStart={sys.executable} -m health_sync daily
{env_lines}
"""


def _systemd_timer(config) -> str:
    return f"""[Unit]
Description=Collecte quotidienne Health Sync a {config.run_hour:02d}:{config.run_minute:02d}

[Timer]
OnCalendar=*-*-* {config.run_hour:02d}:{config.run_minute:02d}:00
Persistent=true
Unit=health-sync.service

[Install]
WantedBy=timers.target
"""


def _schtasks_commands(config) -> list[list[str]]:
    tr = f'"{sys.executable}" -m health_sync daily'
    env_note = f' set HEALTH_SYNC_CONFIG={config.code_dir}\\config.yaml &&'
    return [
        ["schtasks", "/Create", "/F", "/TN", "HealthSync Daily",
         "/SC", "DAILY", "/ST", f"{config.run_hour:02d}:{config.run_minute:02d}",
         "/TR", f'cmd /c "set HEALTH_SYNC_CONFIG={config.code_dir}\\config.yaml&& {tr}"'],
        ["schtasks", "/Create", "/F", "/TN", "HealthSync Login",
         "/SC", "ONLOGON", "/TR", f'cmd /c "set HEALTH_SYNC_CONFIG={config.code_dir}\\config.yaml&& {tr}"'],
    ]


def render(config, system: str | None = None) -> dict[str, str]:
    system = system or platform.system()
    if system == "Darwin":
        return {
            f"~/Library/LaunchAgents/{APP_ID}.plist": _launchd_plist_calendar(config),
            f"~/Library/LaunchAgents/{APP_ID}.login.plist": _launchd_plist_login(config),
        }
    if system == "Linux":
        return {
            "~/.config/systemd/user/health-sync.service": _systemd_service(config),
            "~/.config/systemd/user/health-sync.timer": _systemd_timer(config),
        }
    if system == "Windows":
        return {f"schtasks[{i}]": " ".join(c) for i, c in enumerate(_schtasks_commands(config))}
    raise RuntimeError(f"OS non pris en charge: {system}")


def install_scheduler(config, dry_run: bool = False) -> dict:
    system = platform.system()
    files = render(config, system)
    (config.code_dir / "logs").mkdir(parents=True, exist_ok=True)
    written = []
    if not dry_run:
        if system == "Darwin":
            for rel, content in files.items():
                p = Path(rel.replace("~", str(Path.home())))
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")
                written.append(str(p))
            for p in written:
                subprocess.run(["launchctl", "unload", p], capture_output=True)
                subprocess.run(["launchctl", "load", "-w", p], capture_output=True)
        elif system == "Linux":
            for rel, content in files.items():
                p = Path(rel.replace("~", str(Path.home())))
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")
                written.append(str(p))
            subprocess.run(["systemctl", "--user", "daemon-reload"], capture_output=True)
            subprocess.run(["systemctl", "--user", "enable", "--now", "health-sync.timer"],
                           capture_output=True)
        elif system == "Windows":
            for c in _schtasks_commands(config):
                subprocess.run(c, capture_output=True)
            written = ["schtasks:HealthSync Daily", "schtasks:HealthSync Login"]
    return {"system": system, "files": written or list(files.keys()), "dry_run": dry_run}


def uninstall_scheduler(config, dry_run: bool = False) -> dict:
    system = platform.system()
    removed = []
    if not dry_run:
        if system == "Darwin":
            for label in (APP_ID, f"{APP_ID}.login"):
                p = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
                if p.exists():
                    subprocess.run(["launchctl", "unload", str(p)], capture_output=True)
                    p.unlink()
                    removed.append(str(p))
        elif system == "Linux":
            subprocess.run(["systemctl", "--user", "disable", "--now", "health-sync.timer"],
                           capture_output=True)
            for name in ("health-sync.timer", "health-sync.service"):
                p = Path.home() / ".config" / "systemd" / "user" / name
                if p.exists():
                    p.unlink()
                    removed.append(str(p))
        elif system == "Windows":
            for tn in ("HealthSync Daily", "HealthSync Login"):
                subprocess.run(["schtasks", "/Delete", "/F", "/TN", tn], capture_output=True)
                removed.append(f"schtasks:{tn}")
    return {"system": system, "removed": removed, "dry_run": dry_run}
