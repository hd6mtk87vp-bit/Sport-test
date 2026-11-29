from health_sync.scheduler.install import render


def test_launchd_render(config):
    files = render(config, "Darwin")
    cal = files["~/Library/LaunchAgents/com.healthsync.daily.plist"]
    login = files["~/Library/LaunchAgents/com.healthsync.daily.login.plist"]
    assert "<key>Hour</key><integer>8</integer>" in cal
    assert "StartCalendarInterval" in cal
    assert "RunAtLoad" in login and "<true/>" in login
    assert "HEALTH_SYNC_CONFIG" in cal


def test_systemd_render(config):
    files = render(config, "Linux")
    timer = files["~/.config/systemd/user/health-sync.timer"]
    service = files["~/.config/systemd/user/health-sync.service"]
    assert "Persistent=true" in timer          # rattrape le passage apres veille
    assert "OnCalendar=*-*-* 08:00:00" in timer
    assert "Type=oneshot" in service
    assert "-m health_sync daily" in service


def test_windows_render(config):
    files = render(config, "Windows")
    joined = " ".join(files.values())
    assert "/SC DAILY" in joined and "/ST 08:00" in joined
    assert "/SC ONLOGON" in joined
