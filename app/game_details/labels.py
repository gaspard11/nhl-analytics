"""Names and small helpers shared by the parts of the game details."""

import base64
import html
import json
from pathlib import Path


PERIOD_NAMES = {1: "1st", 2: "2nd", 3: "3rd", 4: "OT"}

# strength_situation and net_situation of fct_goals, shared by the goal log and the play-by-play log
STRENGTH_LABELS = {
    "PS": "🎯 Penalty shot",
    "PP": "⚡ Power play",
    "SH": "🛡️ Short-handed",
    "EV": "🟰 Even strength",
}
NET_LABELS = {"EN": "🥅 Empty net", "EA": "➕ Extra attacker"}

PBP_PERIOD_NAMES = {1: "1st period", 2: "2nd period", 3: "3rd period", 4: "Overtime", 5: "Shootout"}
ZONES = {"O": "Offensive zone", "D": "Defensive zone", "N": "Neutral zone"}
POSITION_NAMES = {"C": "C", "L": "LW", "R": "RW", "D": "D", "G": "G"}

# The SVG icons of the events, in hockey-event-icons-svg at the root of the repository
ICONS_DIR = Path(__file__).resolve().parents[2] / "hockey-event-icons-svg"


def text(value):
    """The value escaped for HTML, or None when it's missing (Snowflake nulls come as None or NaN)."""
    return html.escape(value) if isinstance(value, str) and value else None


def readable(code):
    """API codes like "wide-of-net" as "Wide of net"."""
    return code.replace("-", " ").capitalize() if isinstance(code, str) else None


def joined(*parts):
    return " · ".join(part for part in parts if part)


def image(url, css_class):
    """An <img>, or an empty box of the same size so the columns stay aligned."""
    return f'<img class="{css_class}" src="{html.escape(url)}">' if isinstance(url, str) else f'<span class="{css_class}"></span>'


def icon_url(file_name):
    """The icon as a data URL, for a chart or CSS: embedded in it, nothing to host."""
    return "data:image/svg+xml;base64," + base64.b64encode((ICONS_DIR / file_name).read_bytes()).decode()


def parse_details(details):
    """The DETAILS JSON of an event as a dict, empty when it has none."""
    return json.loads(details) if isinstance(details, str) else {}


def period_title(period):
    return PBP_PERIOD_NAMES.get(period, f"Period {period}")


def event_time(events):
    """When each event (or goal) happened: "2nd 05:12"."""
    return events["PERIOD_NUMBER"].map(PERIOD_NAMES) + " " + events["TIME_IN_PERIOD"]


def elapsed_seconds(period, time_in_period):
    """Columns of periods and of times in the period ("05:12"), as seconds since the start of the game."""
    minutes_seconds = time_in_period.str.split(":", expand=True).astype(int)
    # Snowflake returns the period as an int8: (period - 1) * 1200 would overflow
    return (period.astype(int) - 1) * 1200 + minutes_seconds[0] * 60 + minutes_seconds[1]
