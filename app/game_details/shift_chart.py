"""Shift chart of a game: one line per player, coloured in the team's colour during each of their shifts and
white the rest of the time, the player's number, position and name on its left. Same x scale as the timeline
above, and the same spacers (see edge_spacers), so the two line up."""

import base64
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from game_details.labels import (
    PERIOD_NAMES, POSITION_NAMES, ZONES, elapsed_seconds, event_time, parse_details, readable,
)
from game_details.penalties import penalty_reason
from game_details.timeline import GOAL_LOGO_WIDTH, edge_spacers, timeline_periods
from shared.common import game_colors


SHIFT_LABEL_WIDTH = 270  # pixels left of the bars, for the number, position and name
SHIFT_BAR_HEIGHT = 24
SHIFT_ROW_HEIGHT = SHIFT_BAR_HEIGHT + 6
SHIFT_ICON_HALO_SIZE = 400  # area in square pixels of the circle behind each event icon: about the bar's height
SHIFT_ICON_HALO_COLOR = "#e8e8e8"
SHIFT_ICON_HALO_OPACITY = 0.55
SHIFT_TEAM_HEIGHT = 30  # the team's name, above its players
SHIFT_GOAL_LOGO_WIDTH = 48  # the scoring team's logo at each goal: in a band at the top, between the teams and at the bottom
SHIFT_GOAL_LOGO_HEIGHT = SHIFT_GOAL_LOGO_WIDTH * 2 / 3  # NHL logos are 3:2
SHIFT_GOAL_BAND = SHIFT_GOAL_LOGO_HEIGHT + 8
SHIFT_GOAL_LINE_COLOR = "#9e9e9e"
# During a power play, the section of each team is tinted: green for the team with more skaters,
# red for the team killing the penalty. 4 on 4 (and 3 on 3 before the overtime): blue over both teams
SHIFT_PP_COLORS = {"Power play": "#2e9e5b", "Penalty kill": "#d64545", "Even": "#3b7dd8"}
SHIFT_PP_OPACITY = 0.2
SHIFT_GROUP_ORDER = {"C": 0, "L": 0, "R": 0, "D": 1, "G": 2}  # forwards, defense, goalies
# Left edge of each text of a line, in pixels from the start of the bars (negative: on their left)
SHIFT_NUMBER_RIGHT = -SHIFT_LABEL_WIDTH + 38  # numbers aligned on their right
SHIFT_POSITION_LEFT = -SHIFT_LABEL_WIDTH + 48
SHIFT_NAME_LEFT = -SHIFT_LABEL_WIDTH + 90
SHIFT_NAME_MAX_WIDTH = -SHIFT_NAME_LEFT - 10  # a longer name is cut with an ellipsis


def event_reason(events):
    """The reason in the details of each event (wide of net, high stick...), readable."""
    return events["DETAILS"].map(lambda details: readable(parse_details(details).get("reason"))).fillna("")


def event_zone(events):
    return events["ZONE_CODE"].map(ZONES).fillna("")


def penalty_name(details):
    """The penalty and its length from an event's details: "Tripping (2 min)". A penalty shot
    ("ps-hooking-on-breakaway") has no length: no time in the box."""
    details = parse_details(details)
    reason = penalty_reason(details) or "Penalty"
    if (details.get("descKey") or "").startswith("ps-"):
        return f"Penalty shot: {reason.lower()}"
    return f"{reason} ({int(details.get('duration') or 0)} min)"


def penalty_description(events):
    """The penalty and its length, then who drew it: "Tripping (2 min), drawn by Name #97". Shared by
    the ⛔ icon and the penalty box zone, so the two have the same tooltip."""
    return events["DETAILS"].map(penalty_name) + (", drawn by " + events["PLAYER_2"]).fillna("")


def other_player(prefix, column, missing=""):
    """The details of an icon naming the other player of the event: "Hit by Name #97"."""
    return lambda events: (prefix + " " + events[column]).fillna(missing)


def goal_assists(events):
    assists = events[["PLAYER_2", "PLAYER_3"]].apply(lambda row: ", ".join(row.dropna()), axis=1)
    return ("Assisted by " + assists).where(assists != "", "Unassisted")


# The SVG icons of the events, in hockey-event-icons-svg at the root of the repository
ICONS_DIR = Path(__file__).resolve().parents[2] / "hockey-event-icons-svg"
SHIFT_ICON_SIZE = 18  # pixels, on a 24 pixel bar


def icon_svg(file_name):
    """The SVG markup of an icon, for the checkboxes (st.image draws SVG markup)."""
    return (ICONS_DIR / file_name).read_text(encoding="utf-8")


def icon_url(file_name):
    """The icon as a data URL, for the chart: embedded in it, nothing to host."""
    return "data:image/svg+xml;base64," + base64.b64encode((ICONS_DIR / file_name).read_bytes()).decode()


# The events shown as icons on the lines of the shift chart, each with the checkbox that shows it:
# label: (icon file in ICONS_DIR, event in its tooltip, [(event type, column of the player whose line gets
# the icon, details of its tooltip)], checked at first). The player columns are those of
# stg_nhl_api__pbp: player 1 is the scorer, shooter, blocker, hitter, faceoff winner or the player who
# took the penalty, player 2 the first assist, shooter of a blocked shot, player hit, faceoff loser or
# the player who drew it
SHIFT_MARKERS = {
    "Goals": ("goal.svg", "Goal", [("goal", "PLAYER_1_ID", goal_assists)], True),
    "Assists": ("assist.svg", "Assist", [("goal", "PLAYER_2_ID", other_player("Goal by", "PLAYER_1")),
                                         ("goal", "PLAYER_3_ID", other_player("Goal by", "PLAYER_1"))], True),
    "Shots on goal": ("shot-on-goal.svg", "Shot on goal",
                      [("shot-on-goal", "PLAYER_1_ID", other_player("Saved by", "GOALIE", "On an empty net"))], False),
    "Missed shots": ("missed-shot.svg", "Missed shot", [("missed-shot", "PLAYER_1_ID", event_reason)], False),
    "Blocked shots": ("blocked-shot.svg", "Blocked shot", [("blocked-shot", "PLAYER_1_ID", other_player("Shot by", "PLAYER_2"))], False),
    "Shots blocked": ("shot-blocked.svg", "Shot blocked", [("blocked-shot", "PLAYER_2_ID", other_player("Blocked by", "PLAYER_1"))], False),
    "Hits": ("hit.svg", "Hit", [("hit", "PLAYER_1_ID", other_player("Hit", "PLAYER_2"))], False),
    "Hits taken": ("hit-taken.svg", "Hit taken", [("hit", "PLAYER_2_ID", other_player("Hit by", "PLAYER_1"))], False),
    "Faceoffs won": ("faceoff-won.svg", "Faceoff won", [("faceoff", "PLAYER_1_ID", other_player("Won against", "PLAYER_2"))], False),
    "Faceoffs lost": ("faceoff-lost.svg", "Faceoff lost", [("faceoff", "PLAYER_2_ID", other_player("Lost against", "PLAYER_1"))], False),
    "Giveaways": ("giveaway.svg", "Giveaway", [("giveaway", "PLAYER_1_ID", event_zone)], False),
    "Takeaways": ("takeaway.svg", "Takeaway", [("takeaway", "PLAYER_1_ID", event_zone)], False),
    "Penalties": ("penalty.svg", "Penalty", [("penalty", "PLAYER_1_ID", penalty_description)], True),
    "Saves": ("save.svg", "Save", [("shot-on-goal", "GOALIE_IN_NET_ID", other_player("Shot by", "PLAYER_1"))], False),
}

# One template for every tooltip of the shift chart: the event as the title ("Shift #12", "Hit",
# "Power play"), then the player, or the team for a power play or a 4 on 4 (the first row: the pill
# of the Games page CSS), the time and the details. Each layer fills the four TT_ columns
SHIFT_TOOLTIP = [
    alt.Tooltip("TT_TITLE:N", title="title"),
    alt.Tooltip("TT_PILL:N", title="Who"),
    alt.Tooltip("TT_TIME:N", title="Time"),
    alt.Tooltip("TT_DETAILS:N", title="Details"),
]


def shift_markers(events, shown):
    """One row per icon to draw: the player whose line gets it, the time, the icon and its tooltip,
    for the labels of SHIFT_MARKERS in shown."""
    markers = []
    for label in shown:
        icon_file, event, sources, _ = SHIFT_MARKERS[label]
        for event_type, player_column, details in sources:
            matching = events[(events["EVENT_TYPE"] == event_type) & events[player_column].notna()]
            if not matching.empty:
                markers.append(pd.DataFrame({
                    "PLAYER_ID": matching[player_column].astype(int),
                    "ELAPSED": matching["ELAPSED"],
                    "ICON": icon_url(icon_file),
                    "TT_TITLE": event,
                    "TT_TIME": event_time(matching),
                    "TT_DETAILS": details(matching),
                }))
    return pd.concat(markers, ignore_index=True) if markers else pd.DataFrame(columns=["PLAYER_ID"], dtype=int)


def penalty_box(events):
    """One row per penalty: the player who sits in the box (the one serving it, or the one who took
    it), from when to when, in seconds from the start of the game, for the length of the penalty
    (its duration in the event's details). A minor cut short by a power play goal still shows whole."""
    penalties = events[events["EVENT_TYPE"] == "penalty"]
    player = penalties["PLAYER_3_ID"].fillna(penalties["PLAYER_1_ID"])  # served by, else committed by
    minutes = penalties["DETAILS"].map(lambda details: parse_details(details).get("duration") or 0).astype(float)
    boxes = pd.DataFrame({
        "PLAYER_ID": player,
        "START": penalties["ELAPSED"].astype(float),
        "END": penalties["ELAPSED"].astype(float) + 60 * minutes,
        "TT_TITLE": "Penalty",
        "TT_TIME": event_time(penalties),
        "TT_DETAILS": penalty_description(penalties),
    })
    boxes = boxes[player.notna() & (minutes > 0)]
    return boxes.assign(PLAYER_ID=boxes["PLAYER_ID"].astype(int))


def manpower_tints(power_plays, teams, game_length):
    """One row per team and segment of fct_games_pp_segments (but not the 3 on 3 of the overtime, its
    normal strength): when, the team's section to tint, the colour and the tooltip. teams: see shift_rows."""
    is_overtime = (power_plays["STRENGTH"] == "3v3") & (power_plays["START_PERIOD"] >= 4)
    tints = power_plays[~is_overtime].merge(teams, how="cross")
    is_even = tints["PP_TEAM_ID"].isna()
    role = (tints["PP_TEAM_ID"] == tints["TEAM_ID"]).map({True: "Power play", False: "Penalty kill"}).mask(is_even, "Even")
    # The strength ("4v5", home team first) from each team's side: "5 on 4" for the away team
    strength = tints["STRENGTH"].where(tints["IS_HOME"], tints["STRENGTH"].str[::-1]).str.replace("v", " on ")
    return tints.assign(
        START=tints["STARTING_TIME_SECONDS"].astype(float),
        END=tints["ENDING_TIME_SECONDS"].astype(float).clip(upper=game_length),
        TINT=role.map(SHIFT_PP_COLORS),
        TT_TITLE=role.mask(is_even, strength),
        TT_PILL=tints["LABEL"],
        TT_TIME=tints["START_PERIOD"].map(PERIOD_NAMES) + " " + tints["START_TIME_IN_PERIOD"]
            + " → " + tints["END_PERIOD"].map(PERIOD_NAMES) + " " + tints["END_TIME_IN_PERIOD"],
        TT_DETAILS=strength.mask(is_even, "Both teams short-handed"),
    )


def shift_rows(game, shifts):
    """The vertical place of every line, in pixels from the top: home team first (above, as on the
    timeline), then away, with a band of goal logos above, between and below the teams. Each team
    also gets the top and bottom of its players' section, tinted during the power plays. In each team, its name, then its skaters by
    their first shift, so the starters are on top (forwards first when they went on together, then
    by number), then its goalies at the bottom."""
    players = shifts.groupby("PLAYER_ID", as_index=False).agg(
        TEAM_ID=("TEAM_ID", "first"),
        POSITION=("POSITION", "first"),
        SWEATER_NUMBER=("SWEATER_NUMBER", "first"),
        PLAYER=("PLAYER", "first"),
        FIRST_SHIFT=("START", "min"),
    )
    players = players.assign(
        IS_HOME=players["TEAM_ID"] == game["HOME_TEAM_ID"],
        IS_GOALIE=players["POSITION"] == "G",
        GROUP=players["POSITION"].map(SHIFT_GROUP_ORDER).fillna(3),
    ).sort_values(
        ["IS_HOME", "IS_GOALIE", "FIRST_SHIFT", "GROUP", "SWEATER_NUMBER"], ascending=[False, True, True, True, True],
    )

    # The middle of each band of goal logos: the first one at the top, one more after each team
    teams, rows, bands, top = [], [], [SHIFT_GOAL_BAND / 2], SHIFT_GOAL_BAND
    for is_home in (True, False):
        team_players = players[players["IS_HOME"] == is_home]
        if team_players.empty:
            continue
        team = {
            "IS_HOME": is_home,
            "TEAM_ID": game["HOME_TEAM_ID"] if is_home else game["AWAY_TEAM_ID"],
            "LABEL": game["HOME_TEAM"] if is_home else game["AWAY_TEAM"],
            "LABEL_Y": top + SHIFT_TEAM_HEIGHT - 6,
        }
        top += SHIFT_TEAM_HEIGHT
        team["SECTION_TOP"] = top - 3
        for _, player in team_players.iterrows():
            rows.append({
                "PLAYER_ID": player["PLAYER_ID"],
                "IS_HOME": is_home,
                "NUMBER": f"#{int(player['SWEATER_NUMBER'])}" if pd.notna(player["SWEATER_NUMBER"]) else "",
                "POSITION_NAME": POSITION_NAMES.get(player["POSITION"], ""),
                "TT_PILL": player["PLAYER"],  # the name, also in the tooltips
                "MIDDLE": top + SHIFT_BAR_HEIGHT / 2,
                "BAR_TOP": top,
                "BAR_BOTTOM": top + SHIFT_BAR_HEIGHT,
            })
            top += SHIFT_ROW_HEIGHT
        team["SECTION_BOTTOM"] = top - 3
        teams.append(team)
        bands.append(top + SHIFT_GOAL_BAND / 2)
        top += SHIFT_GOAL_BAND
    return pd.DataFrame(teams), pd.DataFrame(rows), bands, top


def shift_chart(game, game_goals, game_data, shown_markers, show_power_plays):
    """The shift chart, with the icons and power plays picked in shift_chart_options."""
    if game_data["shifts"] is None:
        st.info("No shifts for this game yet.")
        return
    periods = timeline_periods(game, game_goals)
    game_length = int(periods["END"].max())
    home_color, away_color = game_colors(game["HOME_TEAM"], game["AWAY_TEAM"])

    shifts = game_data["shifts"]
    shifts = shifts.assign(
        START=elapsed_seconds(shifts["PERIOD"], shifts["START_TIME"]),
        END=elapsed_seconds(shifts["PERIOD"], shifts["END_TIME"]).clip(upper=game_length),
        TT_TITLE=("Shift #" + shifts["SHIFT_NUMBER"].astype("Int64").astype(str)).where(shifts["SHIFT_NUMBER"].notna(), "Shift"),
        TT_PILL=shifts["PLAYER"],
        TT_TIME=shifts["PERIOD"].map(PERIOD_NAMES) + " " + shifts["START_TIME"] + " → " + shifts["END_TIME"],
        TT_DETAILS="Length " + shifts["DURATION"],
    )
    teams, rows, bands, height = shift_rows(game, shifts)
    shifts = shifts.merge(rows[["PLAYER_ID", "IS_HOME", "BAR_TOP", "BAR_BOTTOM"]], on="PLAYER_ID")
    shifts = shifts.assign(TEAM_COLOR=shifts["IS_HOME"].map({True: home_color, False: away_color}))

    # Pixels from the top: one unit is one pixel, as on the timeline. The scales and the hidden axes
    # are set on the first layer only: setting them again on another makes Vega-Lite fail to merge
    # the axes, and the whole chart doesn't show
    x = alt.X("START:Q", scale=alt.Scale(domain=[0, game_length], nice=False), axis=None)
    y = alt.Y("BAR_TOP:Q", scale=alt.Scale(domain=[0, height], nice=False, reverse=True), axis=None)

    # The line of each player: an empty box with a thin grey border, white on the page, tinted
    # during the power plays (drawn behind it)
    tracks = alt.Chart(rows.assign(START=0, END=game_length)).mark_rect(
        fillOpacity=0, stroke="#d0d0d0", strokeWidth=0.5,
    ).encode(x=x, x2="END:Q", y=y, y2="BAR_BOTTOM:Q", tooltip=alt.value(None))

    shift_rects = alt.Chart(shifts).encode(x="START:Q", x2="END:Q", y="BAR_TOP:Q", y2="BAR_BOTTOM:Q")
    bars = shift_rects.mark_rect().encode(color=alt.Color("TEAM_COLOR:N", scale=None), tooltip=alt.value(None))
    # The same shifts, invisible, drawn above the power plays: the mouse finds them first, so their
    # tooltip still shows under the tint
    bar_tooltips = shift_rects.mark_rect(opacity=0).encode(tooltip=SHIFT_TOOLTIP)

    # Number, position and name, on the left of the line, placed in pixels from the start of the bars
    labels = alt.Chart(rows).encode(x=alt.datum(0), y="MIDDLE:Q", tooltip=alt.value(None))
    numbers = labels.mark_text(align="right", baseline="middle", dx=SHIFT_NUMBER_RIGHT, fontSize=14, color="#888").encode(
        text="NUMBER:N",
    )
    positions = labels.mark_text(align="left", baseline="middle", dx=SHIFT_POSITION_LEFT, fontSize=14, color="#888").encode(
        text="POSITION_NAME:N",
    )
    names = labels.mark_text(
        align="left", baseline="middle", dx=SHIFT_NAME_LEFT, fontSize=15, color="#333", limit=SHIFT_NAME_MAX_WIDTH,
    ).encode(text="TT_PILL:N")

    team_names = alt.Chart(teams).mark_text(
        align="left", baseline="bottom", dx=-SHIFT_LABEL_WIDTH, fontSize=17, fontWeight="bold",
    ).encode(
        x=alt.datum(0),
        y="LABEL_Y:Q",
        text="LABEL:N",
        tooltip=alt.value(None),
    )

    # Black lines between periods, as on the timeline, over the whole chart
    period_splits = alt.Chart(periods.iloc[1:]).mark_rule(color="black", strokeWidth=2).encode(
        x="START:Q",
        y=alt.datum(0),
        y2=alt.datum(height),
        tooltip=alt.value(None),
    )

    # These layers stay empty when the game has nothing to show in them
    goal_layer = tint_layer = penalty_layer = marker_layer = alt.LayerChart()

    if not game_goals.empty:
        # Each goal: the scoring team's logo in every band (top, between the teams, bottom), joined by a
        # grey line that stops at each logo. One row per goal and band for the logos, per goal and
        # stretch between two logos for the lines
        goals = game_goals.assign(
            TT_TITLE="Goal",
            TT_PILL=game_goals["SCORER"].str.replace(r" #\d+$", "", regex=True),  # the name alone, like the other pills
            TT_TIME=event_time(game_goals),
            # The score alone, without the team names
            TT_DETAILS=game_goals["GOAL_TYPE"] + " · " + game_goals["HOME_SCORE"].astype(str) + " - "
                + game_goals["AWAY_SCORE"].astype(str) + " · Assists: " + game_goals["ASSISTS"],
        )
        half_logo = SHIFT_GOAL_LOGO_HEIGHT / 2
        stretches = pd.DataFrame({
            "LINE_TOP": [0] + [middle + half_logo for middle in bands],
            "LINE_BOTTOM": [middle - half_logo for middle in bands] + [height],
        })
        goal_lines = alt.Chart(goals[["ELAPSED"]].merge(stretches, how="cross")).mark_rule(
            color=SHIFT_GOAL_LINE_COLOR, strokeWidth=1,
        ).encode(x="ELAPSED:Q", y="LINE_TOP:Q", y2="LINE_BOTTOM:Q", tooltip=alt.value(None))
        goal_logos = alt.Chart(goals.merge(pd.DataFrame({"BAND_MIDDLE": bands}), how="cross")).mark_image(
            width=SHIFT_GOAL_LOGO_WIDTH, height=SHIFT_GOAL_LOGO_HEIGHT,
        ).encode(x="ELAPSED:Q", y="BAND_MIDDLE:Q", url="SCORING_TEAM_LOGO:N", tooltip=SHIFT_TOOLTIP)
        goal_layer = goal_lines + goal_logos

    if show_power_plays and game_data["power_plays"] is not None:
        # A see-through rectangle over each team's section for as long as the power play lasts. Drawn
        # over the shifts (their tooltips come from bar_tooltips, above it)
        tints = manpower_tints(game_data["power_plays"], teams, game_length)
        if not tints.empty:
            tint_layer = alt.Chart(tints).mark_rect(opacity=SHIFT_PP_OPACITY).encode(
                x="START:Q",
                x2="END:Q",
                y="SECTION_TOP:Q",
                y2="SECTION_BOTTOM:Q",
                color=alt.Color("TINT:N", scale=None),
                tooltip=SHIFT_TOOLTIP,
            )

    if game_data["events"] is not None:
        # Not the shootout: its attempts have no place in time
        events = game_data["events"][game_data["events"]["PERIOD_NUMBER"] <= 4]

        # Penalty box: a greyed red zone on the player's line for the length of the penalty, its border
        # dashed. Under the event icons, so the ⛔ of the penalty stays visible
        penalties = penalty_box(events).merge(rows, on="PLAYER_ID")
        if not penalties.empty:
            penalty_layer = alt.Chart(penalties.assign(END=penalties["END"].clip(upper=game_length))).mark_rect(
                fill="#c98b8b", fillOpacity=0.55, stroke="#a94444", strokeDash=[3, 2], strokeWidth=1,
            ).encode(x="START:Q", x2="END:Q", y="BAR_TOP:Q", y2="BAR_BOTTOM:Q", tooltip=SHIFT_TOOLTIP)

        # The event icons (see SHIFT_MARKERS), on the line of the player, at the time of the event
        markers = shift_markers(events, shown_markers).merge(rows, on="PLAYER_ID")
        if not markers.empty:
            icons = alt.Chart(markers).encode(x="ELAPSED:Q", y="MIDDLE:Q", tooltip=SHIFT_TOOLTIP)
            # A light, see-through grey circle behind each icon, so it stands out on a bar of a close colour
            halos = icons.mark_circle(size=SHIFT_ICON_HALO_SIZE, color=SHIFT_ICON_HALO_COLOR, opacity=SHIFT_ICON_HALO_OPACITY)
            marker_layer = halos + icons.mark_image(width=SHIFT_ICON_SIZE, height=SHIFT_ICON_SIZE).encode(url="ICON:N")

    st.altair_chart(
        (tracks + bars + tint_layer + penalty_layer + bar_tooltips + period_splits + goal_layer + marker_layer
         + team_names + numbers + positions + names
         + edge_spacers(game_length, SHIFT_LABEL_WIDTH)).properties(
            height=height,
            # Same padding as the timeline, so the periods line up
            padding={"left": GOAL_LOGO_WIDTH / 2, "right": GOAL_LOGO_WIDTH / 2, "top": 0, "bottom": 0},
        ),
        width="stretch",
    )


def shift_chart_options(game):
    """The checkboxes of the shift chart, one under the other: the event icons, then the power plays.
    Returns the labels of SHIFT_MARKERS checked, and whether the power plays are shown."""
    st.markdown("**Show on the chart**")
    shown_markers = []
    for label, (icon_file, _, _, default) in SHIFT_MARKERS.items():
        line = st.container(horizontal=True, vertical_alignment="center", gap="small")
        line.image(icon_svg(icon_file), width=SHIFT_ICON_SIZE)
        if line.checkbox(label, value=default, key=f"shift_marker_{game['GAME_ID']}_{label}"):
            shown_markers.append(label)
    show_power_plays = st.checkbox(
        ":green-background[PP] / :red-background[PK] / :blue-background[4v4]", value=True,
        key=f"shift_pp_{game['GAME_ID']}",
        help="Power plays: green over the team with more skaters, red over the team killing the penalty. "
             "4 on 4 (and 3 on 3 before the overtime): blue over both teams",
    )
    return shown_markers, show_power_plays
