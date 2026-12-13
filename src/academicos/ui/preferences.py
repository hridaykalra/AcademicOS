"""Validated, profile-local appearance settings and portable theme files."""

from dataclasses import dataclass, field, replace
import json
import os
from pathlib import Path
import re
from tempfile import NamedTemporaryFile
import tomllib


COLOR_NAMES = {
    "base": "Window background", "sidebar": "Sidebar", "panel": "Cards and fields",
    "control": "Buttons and alternate rows", "ink": "Text", "mute": "Secondary text",
    "accent": "Accent", "border": "Borders", "hero": "Dashboard summary", "marker": "Syllabus highlight",
}

# Original AcademicOS palettes inspired by the named color families.
PRESETS = {
    "AcademicOS Dark": ("151d1d", "101716", "1a2423", "202b29", "edf4ef", "a9bdb5", "a5e0ca", "32423e", "233d35"),
    "AcademicOS Light": ("f4f6f4", "e9eeeb", "ffffff", "f8faf8", "182b27", "516b64", "176a56", "cbd7d0", "deeee6"),
    "Catppuccin inspired · Dark": ("191924", "141421", "222233", "29293d", "e6e3fa", "b7b0d0", "c5aeef", "404058", "302742"),
    "Catppuccin inspired · Light": ("f1eff8", "e8e4f2", "fdfbff", "f3f0fa", "302642", "665774", "69459d", "cfc3e2", "eae2f8"),
    "Tokyo Night inspired · Dark": ("151824", "111420", "1d2231", "232b40", "e1e9fb", "a3b1d0", "8eb8ff", "35425d", "232e4a"),
    "Nord inspired · Dark": ("252c36", "202733", "2f3947", "374353", "e8eff5", "bbc9d9", "9dd5e2", "4b5b6c", "344a57"),
    "Nord inspired · Light": ("e9eff4", "dbe4ec", "f7f9fc", "edf2f7", "242f3e", "465569", "2c6478", "b7c7d4", "dce9f0"),
    "Gruvbox inspired · Dark": ("221f1b", "1b1816", "2b2720", "373027", "f2e4c6", "cab694", "f0bd75", "514433", "3c3023"),
    "Gruvbox inspired · Light": ("f7efd8", "efe4ca", "fff8e7", "f6ecd3", "3a3026", "685541", "835302", "d6c39b", "f1e2c0"),
    "Rosé Pine inspired · Dark": ("1b1823", "15131e", "24202f", "2d273b", "f0e5ef", "c5afc8", "ebabc1", "493b53", "382c40"),
    "Rosé Pine inspired · Light": ("f9f0ec", "f1e5e2", "fffbfa", "f8edea", "3d2d3c", "715b70", "924961", "dcc4ce", "f4e0e4"),
    "Dracula inspired · Dark": ("23212d", "1c1b25", "2a2837", "343145", "f4edf9", "c4b9d6", "c6a3f7", "49435b", "3b2f50"),
    "Everforest inspired · Dark": ("252d29", "1f2723", "2e3831", "354239", "e6e9cf", "b9c6a6", "bad894", "465647", "384a39"),
    "Everforest inspired · Light": ("f3f2e6", "e7e9d9", "fdfcf2", "efefe1", "2f3c30", "526348", "3f682e", "c7cfb4", "e5ecd8"),
    "One Dark inspired · Dark": ("21252c", "1b1f26", "292e38", "303744", "e3e9f0", "adbaca", "84bdf9", "414b59", "293c50"),
    "Monochrome · Dark": ("191919", "121212", "222222", "2d2d2d", "f1f1f1", "b8b8b8", "dedede", "464646", "2d2d2d"),
    "Monochrome · Light": ("f4f4f4", "e9e9e9", "ffffff", "f1f1f1", "222222", "545454", "333333", "cbcbcb", "ebebeb"),
    "Omarchy inspired · Dark": ("141416", "101012", "1d1d20", "27272b", "e8e8ec", "b8b8c0", "adc6e0", "3c3c42", "242b34"),
}
PRESETS = {name: dict(zip(COLOR_NAMES, ["#" + value for value in values] + ["#f1d782"]))
           for name, values in PRESETS.items()}
SYSTEM = "Follow system"
OMARCHY = "Follow Omarchy"
DASHBOARD = {"overview": "Workspace overview", "checklist": "Study checklist",
             "suggestions": "Syllabus suggestions"}
SHORTCUTS = {
    "settings": ("Settings", "Ctrl+,"),
    "today": ("Today", "Alt+1"),
    "subjects": ("Subjects", "Alt+2"),
    "pdfs": ("PDFs", "Alt+3"),
    "assignments": ("Assignments", "Alt+4"),
    "plan": ("Study Plan", "Alt+5"),
    "focus": ("FocusForge", "Alt+6"),
    "zen": ("Toggle Zen mode", "Ctrl+Shift+Z"),
    "sidebar": ("Collapse or expand sidebar", "Ctrl+Shift+B"),
    "new_task": ("Add study task", "Ctrl+Shift+T"),
}
NUMBER_OPTIONS = {
    "font_size": (10, 9, 18), "font_weight": (400, 300, 700),
    "sidebar_width": (218, 190, 340), "radius": (7, 0, 18),
    "border_width": (1, 0, 3), "spacing": (12, 6, 20), "padding": (10, 5, 16),
    "icon_size": (20, 16, 28), "animation": (100, 0, 200),
}
CHOICES = {
    "density": ("Comfortable", "Compact", "Spacious"),
    "buttons": ("Filled", "Outline", "Flat"),
    "cards": ("Outlined", "Filled", "Plain"),
    "sidebar": ("Expanded", "Icons only", "Hidden"),
    "window": ("Normal", "Maximized", "Full screen"),
}
COLOR = re.compile(r"#[0-9a-fA-F]{6}\Z")
MAX_FILE_BYTES = 128 * 1024


@dataclass
class Preferences:
    theme: str = SYSTEM
    font_family: str = "Inter"
    font_size: int = 10
    font_weight: int = 400
    sidebar_width: int = 218
    radius: int = 7
    border_width: int = 1
    spacing: int = 12
    padding: int = 10
    icon_size: int = 20
    animation: int = 100
    density: str = "Comfortable"
    buttons: str = "Filled"
    cards: str = "Outlined"
    sidebar: str = "Expanded"
    window: str = "Normal"
    study_tools: bool = True
    dashboard: list = field(default_factory=lambda: list(DASHBOARD))
    hidden: list = field(default_factory=list)
    overrides: dict = field(default_factory=dict)
    custom: dict = field(default_factory=dict)
    shortcuts: dict = field(default_factory=dict)


def valid_colors(values, *, strict=False):
    if not isinstance(values, dict):
        raise ValueError("A theme needs a color map.")
    valid = {key: value.lower() for key, value in values.items()
             if key in COLOR_NAMES and isinstance(value, str) and COLOR.fullmatch(value)}
    if strict and (not valid or len(valid) != len(values)):
        raise ValueError("Use supported color names and six-digit hex colors such as #225588.")
    return valid


def theme_name(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 64:
        raise ValueError("Enter a theme name from 1 to 64 characters.")
    return value.strip()


def read_text(path):
    with Path(path).open("rb") as source:
        data = source.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise ValueError("This file exceeds 128 KB.")
    return data.decode("utf-8-sig")


def write_json(path, value):
    path = Path(path)
    with NamedTemporaryFile(dir=path.parent, prefix=".academicos-", mode="w", encoding="utf-8", delete=False) as temp:
        staging = Path(temp.name)
        try:
            content = json.dumps(value, ensure_ascii=False, indent=2)
            if len(content.encode("utf-8")) + 1 > MAX_FILE_BYTES:
                raise ValueError("Settings exceed the 128 KB file limit.")
            temp.write(content)
            temp.write("\n")
            temp.close()
            os.replace(staging, path)
        finally:
            staging.unlink(missing_ok=True)


def read_preferences(path):
    default = Preferences()
    try:
        raw = json.loads(read_text(path))
        if not isinstance(raw, dict):
            raise ValueError("Invalid preferences.")
    except (OSError, ValueError, RecursionError):
        return default
    numbers = {key: raw[key] for key, (_, low, high) in NUMBER_OPTIONS.items()
               if type(raw.get(key)) is int and low <= raw[key] <= high}
    choices = {key: raw[key] for key, options in CHOICES.items() if raw.get(key) in options}
    custom = {}
    for name, colors in (raw["custom"].items() if isinstance(raw.get("custom"), dict) else ()):
        if 0 < len(name) <= 64 and name not in {*PRESETS, SYSTEM, OMARCHY} and isinstance(colors, dict):
            custom[name] = valid_colors(colors)
    selection = raw.get("theme")
    family = raw.get("font_family")
    overrides = raw.get("overrides")
    shortcuts = raw.get("shortcuts")
    order = raw.get("dashboard")
    hidden = raw.get("hidden")
    return replace(default, **numbers, **choices, custom=custom,
                   theme=selection if isinstance(selection, str) and selection in {*PRESETS, SYSTEM, OMARCHY, *custom} else SYSTEM,
                   font_family=family if isinstance(family, str) and 0 < len(family) <= 96 else default.font_family,
                   overrides=valid_colors(overrides) if isinstance(overrides, dict) else {},
                   shortcuts={k: v for k, v in shortcuts.items() if k in SHORTCUTS and isinstance(v, str)
                              and len(v) <= 70} if isinstance(shortcuts, dict) else {},
                   dashboard=order if isinstance(order, list) and len(order) == len(DASHBOARD)
                   and all(isinstance(key, str) and key in DASHBOARD for key in order)
                   and len(set(order)) == len(DASHBOARD) else list(DASHBOARD),
                   hidden=[key for key in hidden if key in ("overview", "suggestions")] if isinstance(hidden, list) else [],
                   study_tools=raw.get("study_tools") is not False)


def import_theme(path):
    source = read_text(path)
    if Path(path).suffix.lower() == ".json":
        data = json.loads(source)
        if not isinstance(data, dict) or data.get("format") != "academicos-theme" or data.get("version") != 1:
            raise ValueError("Choose an AcademicOS theme file using format version 1.")
        return theme_name(data.get("name")), valid_colors(data.get("colors"), strict=True)
    # Read only literal scalar colors from the legacy and current Base16 layouts.
    colors = {}
    for key, value in re.findall(r"(?mi)^\s*(base0[0-9a-f]):[ \t]*['\"]?#?([0-9a-f]{6})['\"]?[ \t]*(?:#.*)?$", source):
        colors[key.lower()] = "#" + value.lower()
    if len(colors) != 16:
        raise ValueError("Choose a Base16 YAML file containing all 16 literal colors.")
    mapping = {"base": "base00", "panel": "base01", "sidebar": "base00", "control": "base02",
               "border": "base03", "mute": "base04", "ink": "base05", "accent": "base0d", "marker": "base0a"}
    name = re.search(r'''(?m)^(?:name|scheme):[ \t]*["']?([^"'\r\n]+)''', source)
    return theme_name((name[1] if name else Path(path).stem).strip()), {key: colors[value] for key, value in mapping.items()}


def omarchy_theme_file():
    relative = Path("omarchy/current/theme/colors.toml")
    current = Path(os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state") / relative
    legacy = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / relative
    return legacy if legacy.exists() and not current.exists() else current


def omarchy_colors(path):
    try:
        data = tomllib.loads(read_text(path))
    except (OSError, ValueError, RecursionError):
        return {}
    mapping = {"base": "background", "ink": "foreground", "accent": "accent", "marker": "yellow",
               "panel": "lighter_background", "sidebar": "dark_background", "control": "selection",
               "border": "muted", "mute": "light_foreground"}
    colors = valid_colors({key: data.get(value) for key, value in mapping.items()})
    # A foreground/background pair keeps the rest of the palette coherent.
    if {"base", "ink"} <= colors.keys():
        return colors
    return {}
