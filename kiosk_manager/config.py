"""Configuration + state paths for kiosk-manager."""

import copy
import json
import os
import tempfile
import uuid

APP = "kiosk-manager"

CONFIG_DIR = os.path.join(
    os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), APP
)
DATA_DIR = os.path.join(
    os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), APP
)
STATE_DIR = os.path.join(
    os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), APP
)
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
PROFILE_DIR = os.path.join(DATA_DIR, "firefox-profile")
# Logs belong in the state directory, not alongside the Firefox profile.
LOG_DIR = os.path.join(STATE_DIR, "logs")
LOG_PATH = os.path.join(LOG_DIR, "daemon.log")


def runtime_dir():
    # The service always has XDG_RUNTIME_DIR; a desktop session started
    # without logind may not. Both must land on the same sockets, or a copy
    # started from the desktop cannot find the running one and starts a
    # second settings window.
    base = os.environ.get("XDG_RUNTIME_DIR")
    if not base:
        user_run = "/run/user/%d" % os.getuid()
        if os.path.isdir(user_run) and os.access(user_run, os.W_OK):
            base = user_run
        else:
            base = os.path.join(tempfile.gettempdir(), "kiosk-manager-%d" % os.getuid())
    d = os.path.join(base, APP)
    os.makedirs(d, exist_ok=True)
    return d


def daemon_socket():
    return os.path.join(runtime_dir(), "daemon.sock")


def gui_socket():
    return os.path.join(runtime_dir(), "gui.sock")


# The shop touchscreen page on the CGW website (unlinked from the rest of the
# site); ?kiosk turns on its touchscreen layout.
DEFAULT_URL = "https://columbiagadgetworks.org/kiosk/?kiosk"

# URLs older installs wrote (the old startup.sh page, the installer
# placeholder, and the fundbot sheet the kiosk used before the page moved to
# the website). They are upgraded to DEFAULT_URL; any other URL is left
# exactly as configured.
LEGACY_URLS = {
    "https://fundbot.adman.casa/",
    "https://fundbot.adman.casa",
    "https://fundbot.adman.casa/?kiosk",
    "https://fundbot.adman.casa/?kiosk=1",
    "https://example.com/",
}

DEFAULTS = {
    "url": DEFAULT_URL,
    "browser": {
        "command": "/usr/bin/firefox",
        "kiosk": True,
        "private_window": False,
        "extra_args": [],
        "use_managed_profile": True,
    },
    "boot": {
        "launch_on_boot": True,
        "delay_seconds": 15,
        "restart_if_closed": True,
        "restart_grace_seconds": 20,
    },
    "schedule": {
        "enabled": True,
        "entries": [],
    },
    "screen": {
        "manage_timeout": True,
        # minutes; 0 == never blank / never power off
        "blank_after_minutes": 0,
        "dpms_off_after_minutes": 0,
        "disable_lock": True,
        # Blank the panel ourselves if it is still on a minute after the
        # blank time (something holding the desktop awake).
        "enforce_blank": True,
    },
    "gui": {
        # Daemon starts the settings window at boot (behind the kiosk page)
        # and restarts it if it dies.
        "keep_running": True,
    },
    "watchdog": {
        # Every few minutes: the browser is fullscreen in kiosk mode on the
        # right page, and the settings window is running behind it.
        "enabled": True,
        "interval_minutes": 5,
        # The kiosk page counts as correct while the window title contains
        # this. Empty turns the page check off.
        "expected_title": "Shop Fund",
        # After someone presses Minimize or uses the settings window, the
        # watchdog leaves the screen alone for this long.
        "operator_grace_minutes": 10,
    },
    "logging": {
        # Debug logging records every window decision: what was asked for,
        # which backend ran, and what was actually on screen afterwards.
        "debug": False,
        "max_bytes": 1000000,
        "keep_files": 3,
    },
    "update": {
        "enabled": False,
        "time": "03:00",
        "days": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
        "repo": "https://github.com/ColumbiaGadgetWorks/kiosk-manager.git",
        "branch": "main",
    },
}


def new_schedule_entry():
    return {
        "id": uuid.uuid4().hex[:8],
        "enabled": True,
        "time": "08:00",
        "days": ["mon", "tue", "wed", "thu", "fri"],
        "wake_screen": True,
        "blank_screen": False,
        "open_browser": True,
        "return_to_home": True,
    }


def _merge(defaults, loaded):
    out = copy.deepcopy(defaults)
    if not isinstance(loaded, dict):
        return out
    for key, val in loaded.items():
        if key in out and isinstance(out[key], dict) and isinstance(val, dict):
            out[key] = _merge(out[key], val)
        else:
            out[key] = copy.deepcopy(val)
    return out


def load():
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as fh:
            raw = json.load(fh)
    except (OSError, ValueError):
        raw = {}
    cfg = _merge(DEFAULTS, raw)
    if str(cfg.get("url", "")).strip() in LEGACY_URLS:
        cfg["url"] = DEFAULT_URL
    # Repair schedule entries so a hand-edited file can't crash the daemon.
    fixed = []
    for entry in cfg.get("schedule", {}).get("entries", []) or []:
        if not isinstance(entry, dict):
            continue
        merged = _merge(new_schedule_entry(), entry)
        merged["id"] = str(merged.get("id") or uuid.uuid4().hex[:8])
        fixed.append(merged)
    cfg["schedule"]["entries"] = fixed
    # The window no longer starts minimised; drop the old switch.
    cfg["gui"].pop("start_minimized", None)
    return cfg


def save(cfg):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=2, sort_keys=False)
        fh.write("\n")
    os.replace(tmp, CONFIG_PATH)
    return cfg
