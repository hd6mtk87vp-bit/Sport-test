"""Notification systeme native (ne leve jamais d'exception)."""
from __future__ import annotations

import platform
import shutil
import subprocess


def send_notification(title: str, message: str) -> bool:
    system = platform.system()
    try:
        if system == "Darwin":
            script = (
                f'display notification {message!r} with title {title!r} '
                'sound name "Glass"'
            )
            return subprocess.run(
                ["osascript", "-e", script], capture_output=True
            ).returncode == 0
        if system == "Linux":
            if shutil.which("notify-send"):
                return subprocess.run(
                    ["notify-send", title, message], capture_output=True
                ).returncode == 0
            return False
        if system == "Windows":
            ps = (
                "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, "
                "ContentType = WindowsRuntime] > $null; "
                "$t = [Windows.UI.Notifications.ToastTemplateType]::ToastText02; "
                f"$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent($t); "
                f"$x.SelectSingleNode('//text[@id=\"1\"]').AppendChild($x.CreateTextNode({title!r})) > $null; "
                f"$x.SelectSingleNode('//text[@id=\"2\"]').AppendChild($x.CreateTextNode({message!r})) > $null; "
                "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('Health Sync').Show($x)"
            )
            return subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps], capture_output=True
            ).returncode == 0
    except Exception:
        return False
    return False
