"""Momentum of a game, for its timeline: which team is pressing, minute by minute, from the points its
attempts and its pucks in the attacking zone are worth. The rules are at the top, and the explanation
shown on the page (momentum_help) is written from them."""

from collections import Counter

import pandas as pd

from shared.common import CLOSE_RANGE


WINDOW_MINUTES = 3  # each minute of the bar looks at the last 3 minutes, itself included

# What gives points, in the order of the tooltip: column, name in the tooltip, name in the explanation, points.
# Shots go in about 3 times as often from close range (11%) as from further out (3.5%)
POINTS = [
    ("CLOSE", "Close attempts", f"Goal, shot on goal or missed shot from {CLOSE_RANGE} feet or less from the net", 3),
    ("FAR", "Other attempts", "The same from further out", 2),
    ("BLOCKED", "Blocked attempts", "Shot blocked by the other team", 1),
    ("PUCK", "Puck in attacking zone", "Puck in the attacking zone: faceoff won or takeaway there, or opponent hit "
     "or giving the puck away in its own zone", 1),
]

# How far ahead a team is, in points: the name of the level and the share of the team's colour, the
# rest being white. Under the first one, neither team is pressing
LEVELS = [(2, "slight", 0.35), (5, "clear", 0.65), (10, "strong", 1)]


def pressure_events(game_events):
    """The events worth points, with the SIDE that gets them and their KIND (a column of POINTS).
    Penalty shots are left out, and so is the shootout."""
    events = game_events[(game_events["PERIOD_NUMBER"] <= 4) & (game_events["STRENGTH_SITUATION"] != "PS")]
    event_type, zone = events["EVENT_TYPE"], events["ZONE_CODE"]
    unblocked = event_type.isin(["goal", "shot-on-goal", "missed-shot"])
    # The zone is seen from the team of the event: the winner of the faceoff, the team hitting or giving
    # the puck away. A hit or a giveaway in its own zone means the puck is there for the other team
    won_there = event_type.isin(["faceoff", "takeaway"]) & (zone == "O")
    for_opponent = event_type.isin(["hit", "giveaway"]) & (zone == "D")

    kind = pd.Series(index=events.index, dtype=object)
    kind[unblocked] = "FAR"
    kind[unblocked & events["IS_CLOSE"]] = "CLOSE"
    kind[event_type == "blocked-shot"] = "BLOCKED"  # the team of a blocked shot is the one shooting
    kind[won_there | for_opponent] = "PUCK"
    side = events["EVENT_TEAM_SIDE"]
    side = side.mask(for_opponent, side.map({"HOME": "AWAY", "AWAY": "HOME"}))
    return events.assign(KIND=kind, SIDE=side).dropna(subset="KIND")


def momentum_minutes(periods, game_events):
    """One dict per minute of the game: START and END in seconds, WINDOW_START, the points of each team
    (HOME, AWAY), the count of each kind of event ("HOME CLOSE"...), and the LEVEL of the team ahead
    with its SIDE, both None when neither is pressing. periods: timeline.timeline_periods.
    Not a DataFrame: pandas 3 would turn the None into NaN."""
    events = pressure_events(game_events)
    rows = []
    for number, period in enumerate(periods.itertuples(), start=1):
        # By period, not only by time: 20:00 of the 1st and 00:00 of the 2nd are the same second
        in_period = events.loc[events["PERIOD_NUMBER"] == number, ["ELAPSED", "SIDE", "KIND"]]
        period_events = list(in_period.itertuples(index=False, name=None))
        period_end = int(period.END)
        for start in range(int(period.START), period_end, 60):
            end = min(start + 60, period_end)
            window_start = max(start + 60 - WINDOW_MINUTES * 60, int(period.START))
            # An event on the first second of the window belongs to the minute before, except at the
            # start of the period
            counts = Counter(
                f"{side} {kind}" for elapsed, side, kind in period_events
                if (elapsed > window_start or window_start == period.START) and elapsed <= end
            )
            row = {"START": start, "END": end, "WINDOW_START": window_start}
            for side in ("HOME", "AWAY"):
                row |= {f"{side} {kind}": counts[f"{side} {kind}"] for kind, *_ in POINTS}
                row[side] = sum(row[f"{side} {kind}"] * points for kind, _, _, points in POINTS)
            gap = abs(row["HOME"] - row["AWAY"])
            row["LEVEL"] = next((name for least, name, _ in reversed(LEVELS) if gap >= least), None)
            row["SIDE"] = None if row["LEVEL"] is None else "HOME" if row["HOME"] > row["AWAY"] else "AWAY"
            rows.append(row)
    return rows


def momentum_help():
    """The explanation of the metric, in markdown."""
    table = "\n".join(f"| {description} | **{points}** |" for _, _, description, points in POINTS)
    slight, clear, strong = (least for least, _, _ in LEVELS)
    return f"""
**Which team is pressing?** Each minute of the bar looks at the **last {WINDOW_MINUTES} minutes** and counts points
for each team:

| What the team did | Points |
|:--|:-:|
{table}

**The colour** is the team with more points, darker when it is further ahead:
- **Grey**: less than {slight} points apart, neither team is pressing
- **Slight**: {slight} to {clear - 1} points ahead
- **Clear**: {clear} to {strong - 1} points ahead
- **Strong**: {strong} points ahead or more

**Example**: in {WINDOW_MINUTES} minutes, a team has 1 close shot, 2 from further out and wins 1 faceoff in the attacking
zone: 3 + 2 × 2 + 1 = **8 points**. The other team has 1 blocked shot: **1 point**. The first one is 7 points
ahead: a clear momentum.

**Good to know**
- Each period starts from zero, so its first minutes count less than {WINDOW_MINUTES} minutes.
- Power plays count like the rest of the game, and the team with the extra skater usually has the momentum.
  They are the stripes above and below the bar, in the colour of the team on the power play.
- Penalty shots and shootouts are left out.
- It shows who has been pressing, not who will score next: over all the games, the team with the momentum
  gets the next goal only about half the time.
"""
