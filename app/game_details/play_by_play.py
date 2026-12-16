"""Play-by-play log of a game: every event, grouped by period. Drawn as one HTML block per game: a game has a few
hundred events, too many for one row of Streamlit columns each (pbp-* classes in styles.py)."""

import pandas as pd
import streamlit as st

from game_details.labels import (
    NET_LABELS, STRENGTH_LABELS, ZONES, image, joined, parse_details, period_title, readable, text,
)


PBP_LOG_HEIGHT = 600  # pixels, the log scrolls past that

# Label and colour of each event type the filter offers, in the filter's order
EVENT_TYPES = {
    "goal": ("Goal", "#21a35a"),
    "shot-on-goal": ("Shot", "#3b7dd8"),
    "missed-shot": ("Missed shot", "#8a94a6"),
    "blocked-shot": ("Blocked shot", "#8a94a6"),
    "failed-shot-attempt": ("Failed attempt", "#8a94a6"),  # shootout only
    "penalty": ("Penalty", "#d64545"),
    "delayed-penalty": ("Delayed penalty", "#d64545"),
    "hit": ("Hit", "#e07b28"),
    "faceoff": ("Faceoff", "#8e6bd6"),
    "giveaway": ("Giveaway", "#d6a21e"),
    "takeaway": ("Takeaway", "#1fa3a3"),
    "stoppage": ("Stoppage", "#8a94a6"),
}
# Shown whatever the filter, as a thin line rather than a row (period-start is the period's title)
STRUCTURE_EVENTS = {"period-start", "period-end", "game-end", "shootout-complete"}


def event_text(event, details):
    """Main line (the event's player in bold) and grey second line of an event."""
    player_1, player_2, player_3 = text(event["PLAYER_1"]), text(event["PLAYER_2"]), text(event["PLAYER_3"])
    goalie = text(event["GOALIE"])
    shot_type = readable(details.get("shotType"))
    shot_type = shot_type and f"{shot_type} shot"
    zone = ZONES.get(event["ZONE_CODE"])

    match event["EVENT_TYPE"]:
        case "goal":
            assists = ", ".join(name for name in (player_2, player_3) if name)
            return f"<b>{player_1}</b>", joined(shot_type, f"Assists: {assists}" if assists else "Unassisted")
        case "shot-on-goal":
            return f"<b>{player_1}</b>", joined(shot_type, f"saved by {goalie}" if goalie else None)
        case "missed-shot" | "failed-shot-attempt":
            return f"<b>{player_1}</b>", joined(shot_type, readable(details.get("reason")))
        case "blocked-shot":  # player 1 is the blocker, player 2 the shooter
            return f"<b>{player_1}</b> blocks {player_2}", zone
        case "faceoff":
            return f"<b>{player_1}</b> wins against {player_2}", zone
        case "hit":
            return f"<b>{player_1}</b> hits {player_2}", zone
        case "giveaway" | "takeaway":
            return f"<b>{player_1}</b>", zone
        case "penalty":  # player 2 drew it, player 3 serves it (a bench minor has no player 1)
            duration = details.get("duration")
            return f"<b>{player_1 or 'Bench'}</b>", joined(
                f"{duration} min" if duration else None,
                readable(details.get("descKey")),
                f"drawn by {player_2}" if player_2 else None,
                f"served by {player_3}" if player_3 else None,
            )
        case "delayed-penalty":
            return "Delayed penalty call", None
        case _:
            return readable(event["EVENT_TYPE"]), None


def structure_line(event, details):
    """Thin centred line for the period ends, the end of the game and the whistles."""
    match event["EVENT_TYPE"]:
        case "period-end":
            label = f"End of {period_title(event['PERIOD_NUMBER']).lower()}"
        case "game-end" | "shootout-complete":
            label = "End of the game"
        case _:  # stoppage
            label = joined("Whistle", readable(details.get("reason")), readable(details.get("secondaryReason")))
    return f'<div class="pbp-line"><span>{event["TIME_IN_PERIOD"]} · {label}</span></div>'


def goal_types(event):
    """Tags of a goal: its strength and its net, which can both apply, like a power play goal into an
    empty net. fct_games_events is from the game's side, so the scoring team is compared with the team
    on the power play and with the team that pulled its goalie."""
    if event["STRENGTH_SITUATION"] == "PS":
        return [STRENGTH_LABELS["PS"]]
    tags = []
    if event["STRENGTH_SITUATION"] == "PP":
        strength = "PP" if event["MAN_ADV_TEAM_ID"] == event["EVENT_TEAM_ID"] else "SH"
        tags.append(f"{STRENGTH_LABELS[strength]} · {event['STRENGTH_ADV_TEAM']}")
    if event["NET_SITUATION"] == "PULLED":
        tags.append(NET_LABELS["EA" if event["EMPTY_NET_TEAM_ID"] == event["EVENT_TEAM_ID"] else "EN"])
    return tags


def situation_tags(event):
    """Tags of a play other than a goal, with the logo of the team concerned. The skaters are only
    shown once when a team on the power play faces a pulled goalie."""
    if event["STRENGTH_SITUATION"] == "PS":
        return '<span class="pbp-tag">Penalty shot</span>'
    tags = ""
    skaters = f' · {event["STRENGTH_ADV_TEAM"]}'
    if event["STRENGTH_SITUATION"] == "PP":
        tags += f'<span class="pbp-tag">{image(event["MAN_ADV_LOGO"], "pbp-tag-logo")}Power play{skaters}</span>'
        skaters = ""
    if event["NET_SITUATION"] == "PULLED":
        tags += f'<span class="pbp-tag">{image(event["EMPTY_NET_LOGO"], "pbp-tag-logo")}Extra attacker{skaters}</span>'
    return tags


def event_row(event, details):
    """Time, team logo, player headshot, event pill and text, then the score and situation on the right."""
    label, color = EVENT_TYPES.get(event["EVENT_TYPE"], (readable(event["EVENT_TYPE"]), "#8a94a6"))
    main, sub = event_text(event, details)

    # Score after a goal, the scoring team's number in bold, then the goal type or the situation
    # when the teams aren't at even strength
    right = ""
    if event["EVENT_TYPE"] == "goal" and pd.notna(event["HOME_SCORE"]):
        home_score, away_score = int(event["HOME_SCORE"]), int(event["AWAY_SCORE"])
        right += (f"<b>{home_score}</b> - {away_score}" if event["EVENT_TEAM_SIDE"] == "HOME"
                  else f"{home_score} - <b>{away_score}</b>")
    goal_tags = goal_types(event) if event["EVENT_TYPE"] == "goal" else []
    right += (
        "".join(f'<span class="pbp-tag pbp-goal-tag">{tag}</span>' for tag in goal_tags) or situation_tags(event)
    )

    return (
        f'<div class="pbp-row{" pbp-goal" if event["EVENT_TYPE"] == "goal" else ""}">'
        f'<span class="pbp-time">{event["TIME_IN_PERIOD"]}</span>'
        f'{image(event["EVENT_TEAM_LOGO"], "pbp-logo")}'
        f'{image(event["PLAYER1_HEADSHOT"], "pbp-headshot")}'
        f'<div><span class="pbp-pill" style="color: {color}; background: {color}22">{label}</span>{main}'
        + (f'<div class="pbp-sub">{sub}</div>' if sub else "")
        + f'</div><div class="pbp-right">{right}</div></div>'
    )


def pbp_log(game, game_events):
    game_id = game["GAME_ID"]
    present_types = [event_type for event_type in EVENT_TYPES if event_type in set(game_events["EVENT_TYPE"])]
    teams = {"BOTH": "Both teams", "HOME": game["HOME_TEAM"], "AWAY": game["AWAY_TEAM"]}
    periods = sorted(game_events["PERIOD_NUMBER"].unique())

    type_col, team_col, period_col = st.columns([3, 2, 2], vertical_alignment="center", gap="small")
    selected_types = type_col.multiselect(
        "Event types", present_types, format_func=lambda event_type: EVENT_TYPES[event_type][0],
        placeholder="All events", key=f"pbp_types_{game_id}", label_visibility="collapsed",
    ) or present_types  # nothing picked: every event
    selected_team = team_col.selectbox(
        "Team", list(teams), format_func=teams.get, key=f"pbp_team_{game_id}", label_visibility="collapsed",
    )
    selected_period = period_col.selectbox(
        "Period", ["ALL"] + periods, key=f"pbp_period_{game_id}", label_visibility="collapsed",
        format_func=lambda period: "All periods" if period == "ALL" else period_title(period),
    )

    # The period ends stay whatever the event types and team picked (whistles have no team, so
    # they go when one team is picked)
    keep = game_events["EVENT_TYPE"].isin(selected_types)
    if selected_team != "BOTH":
        keep &= game_events["EVENT_TEAM_ID"].notna() & (game_events["EVENT_TEAM_SIDE"] == selected_team)
    keep |= game_events["EVENT_TYPE"].isin(STRUCTURE_EVENTS)
    if selected_period != "ALL":
        keep &= game_events["PERIOD_NUMBER"] == selected_period
    shown = game_events[keep]
    parts = []
    # Stable sort: the events of the same second keep the order of the query
    for period, period_events in shown.sort_values("ELAPSED", kind="stable").groupby("PERIOD_NUMBER"):
        if period_events["EVENT_TYPE"].isin(STRUCTURE_EVENTS).all():
            continue  # nothing left in this period after the filter
        parts.append(f'<div class="pbp-period">{period_title(period)}</div>')
        for _, event in period_events.iterrows():
            if event["EVENT_TYPE"] == "period-start":
                continue
            details = parse_details(event["DETAILS"])
            if event["EVENT_TYPE"] in STRUCTURE_EVENTS or event["EVENT_TYPE"] == "stoppage":
                parts.append(structure_line(event, details))
            else:
                parts.append(event_row(event, details))

    with st.container(height=PBP_LOG_HEIGHT, border=False):
        st.html("".join(parts) or "<i>No event of these types.</i>")
