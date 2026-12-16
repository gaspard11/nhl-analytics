"""Timeline of a game: a bar over the length of the game in the leading team's colour (or by manpower, or by momentum), cut by
period, with the scoring team's logo at each goal (home above the bar, away below)."""

import html
import json

import altair as alt
import pandas as pd
import streamlit as st

from game_details.labels import PERIOD_NAMES, event_time, icon_url, image, joined, parse_details
from game_details.momentum import LEVELS, POINTS, momentum_minutes
from game_details.penalties import penalty_outcomes, penalty_reason, penalty_type, resulting_segments, segment_strength
from shared.common import TIED_COLOR, game_colors, hex_to_rgb


OVERTIME_SECONDS = 300  # regular season: 5 minutes, then the shootout

# Sizes in pixels, all derived from the logo size so that changing it keeps everything in place
BAR_HEIGHT = 20
GOAL_LOGO_WIDTH = 100
GOAL_LOGO_HEIGHT = GOAL_LOGO_WIDTH * 2 / 3  # NHL logos are 3:2
GAP = 4  # between the bar, the logos and the period names
GOAL_LOGO_OFFSET = BAR_HEIGHT / 2 + GAP + GOAL_LOGO_HEIGHT / 2  # from the middle to a logo's centre
LABELS_OFFSET = GOAL_LOGO_OFFSET + GOAL_LOGO_HEIGHT / 2 + GAP + 6  # period names, under the away logos

# Coloured by manpower (fct_games_pp_segments) instead of by the leading team: grey at even
# strength, darker grey at 4 on 4 (and 3 on 3 in regulation), the colour of the team on the power
# play otherwise: its main colour at 5 on 4, the same with a white dashed line at 4 on 3, dimmed at
# 5 on 3. Same bar size as by leading team.
# The penalties are smaller logos between the bar and the goals, on the side of the team that took them
STRENGTH_4V4_COLOR = "#545454"
STRENGTH_5V3_TINT = 0.5  # share of the team's colour, mixed with white
PENALTY_LOGO_WIDTH = 36
PENALTY_LOGO_HEIGHT = PENALTY_LOGO_WIDTH * 2 / 3
PENALTY_LOGO_OFFSET = BAR_HEIGHT / 2 + GAP + PENALTY_LOGO_HEIGHT / 2
# How much further the goal logos go, to make room for the penalty logos
PENALTY_BAND = PENALTY_LOGO_HEIGHT + GAP
# Penalties of the same team at the same time, or so close that their logos would hide each other,
# are stacked away from the bar, over the goal logos if there are some
PENALTY_STACK_SECONDS = 30
# The furthest a penalty logo's centre can go without reaching the period names
PENALTY_MAX_OFFSET = LABELS_OFFSET + PENALTY_BAND - 10 - PENALTY_LOGO_HEIGHT / 2

# Coloured by momentum, the power plays are two stripes in the team's colour, above and below the bar, with
# a label on the team's side (home above, away below). The gap keeps them apart from a bar of the same colour
PP_STRIPE_GAP = 3
PP_STRIPE_HEIGHT = 6
PP_LABEL_OFFSET = BAR_HEIGHT / 2 + PP_STRIPE_GAP + PP_STRIPE_HEIGHT + 9  # from the middle to the label's centre

# For the pages with a timeline, in a <style> tag
TIMELINE_TOOLTIP_CSS = """
/* Streamlit's tooltip styles leave with the last chart of the page, which showed the old tooltip's
   pill after closing a game. This rule stays, so a tooltip not in use is always hidden */
#vg-tooltip-element:not(.visible) { display: none; }
/* Goal tooltips of the timeline: centred title, round headshot */
#vg-tooltip-element h2 { font-size: 14px; margin: 0 0 6px; text-align: center; }
#vg-tooltip-element img { display: block; width: 120px; height: 120px; margin: 0 auto 6px; border-radius: 50%; background: #f0f2f6; }
/* First row of the goal tooltip (the goal type) shown as a pill centred under the headshot. A table row
   can't be wider than its columns, so the row only keeps the height and the pill is centred on the
   whole tooltip */
#vg-tooltip-element tr:first-child { height: 30px; }
#vg-tooltip-element tr:first-child td.key { display: none; }
#vg-tooltip-element tr:first-child td.value { position: absolute; left: 50%; transform: translateX(-50%); white-space: nowrap; padding: 2px 10px; border-radius: 999px; background: #e8eefc; color: #1f3b8f; font-weight: 600; font-size: 12px; }
"""


# Streamlit's tooltips show one title, one image, then a table of plain text. The goal type must
# stay the first row: the CSS of the Games page turns that row into a pill
GOAL_TOOLTIP = [
    alt.Tooltip("GOAL_TIME:N", title="title"),
    alt.Tooltip("SCORER_HEADSHOT:N", title="image"),
    alt.Tooltip("GOAL_TYPE:N", title="Type"),
    alt.Tooltip("SCORER:N", title="Goal"),
    alt.Tooltip("ASSISTS:N", title="Assists"),
    alt.Tooltip("SCORE:N", title="Score"),
]

# Same rules as GOAL_TOOLTIP: the first row is the pill
STRENGTH_TOOLTIP = [
    alt.Tooltip("LABEL:N", title="title"),
    alt.Tooltip("TIMES:N", title="Time"),
]
# The image isn't shown: it tells the CSS which teams' logos to put next to the numbers (see
# momentum_tooltip_css, which also counts on the order of the rows)
MOMENTUM_TOOLTIP = [
    alt.Tooltip("TIMES:N", title="title"),
    alt.Tooltip("TEAMS:N", title="image"),
    alt.Tooltip("LABEL:N", title="Momentum"),
    alt.Tooltip("WINDOW:N", title="Counted from"),
    alt.Tooltip("SCORE:N", title="Points"),
    *(alt.Tooltip(f"{kind}:N", title=name) for kind, name, *_ in POINTS),
]
PENALTY_TOOLTIP = [
    alt.Tooltip("PEN_TIME:N", title="title"),
    alt.Tooltip("PEN_HEADSHOT:N", title="image"),
    alt.Tooltip("PEN_TYPE:N", title="Type"),
    alt.Tooltip("PEN_PLAYER:N", title="Penalty"),
    alt.Tooltip("PEN_REASON:N", title="Reason"),
    alt.Tooltip("PEN_DRAWN_BY:N", title="Drawn by"),
    alt.Tooltip("PEN_OUTCOME:N", title="Outcome"),
]


# The icon next to each kind of event of momentum.POINTS
MOMENTUM_ICONS = {
    "CLOSE": "close-attempt.svg", "FAR": "other-attempt.svg", "BLOCKED": "shot-blocked.svg",
    "PUCK": "puck-in-attacking-zone.svg",
}


def momentum_tooltip_css(games):
    """The logos of the momentum tooltip. A tooltip can only hold text and one image, so they are drawn
    by CSS: the home team's logo left of the numbers, the away team's right, the logo of the team
    pressing in the pill, and the icon of each kind of event. games: where the teams' logos are read."""
    tooltip = '#vg-tooltip-element:has(img[src*="#home-"])'
    logos = games.drop_duplicates("HOME_TEAM_ABBREVIATION").set_index("HOME_TEAM_ABBREVIATION")["HOME_TEAM_LOGO"]
    teams = "".join(
        f'#vg-tooltip-element:has(img[src*="{role}-{team}"]) {{ --{role}-logo: url("{logo}"); }}\n'
        for team, logo in logos.items() for role in ("home", "away", "pressing")
    )
    # Rows: the pill, the time counted from, the points, then the kinds of events
    icons = "".join(
        f'{tooltip} tr:nth-child({row}) td.key::after {{ background-image: url("{icon_url(MOMENTUM_ICONS[kind])}"); }}\n'
        for row, (kind, *_) in enumerate(POINTS, start=4)
    )
    return f"""
{teams}{icons}
{tooltip} img {{ display: none; }}
{tooltip} td {{ vertical-align: middle; }}
{tooltip} td::before, {tooltip} td::after {{ background: center / contain no-repeat; }}
{tooltip} tr:first-child td.value::before {{ content: ""; display: inline-block; width: 24px; height: 16px; margin-right: 5px; vertical-align: -3px; background-image: var(--pressing-logo); }}
{tooltip}:has(img[src$="pressing-"]) tr:first-child td.value::before {{ display: none; }}
{tooltip} tr:nth-child(n+3) td.value {{ position: relative; padding: 2px 34px; text-align: center; font-weight: 600; font-variant-numeric: tabular-nums; }}
{tooltip} tr:nth-child(n+3) td.value::before, {tooltip} tr:nth-child(n+3) td.value::after {{ content: ""; position: absolute; top: 50%; width: 24px; height: 16px; transform: translateY(-50%); }}
{tooltip} tr:nth-child(n+3) td.value::before {{ left: 6px; background-image: var(--home-logo); }}
{tooltip} tr:nth-child(n+3) td.value::after {{ right: 0; background-image: var(--away-logo); }}
{tooltip} tr:nth-child(2) td.value {{ text-align: center; padding-left: 6px; }}
{tooltip} tr:nth-child(n+4) td.key::after {{ content: ""; display: inline-block; width: 20px; height: 20px; margin-left: 5px; vertical-align: middle; }}
"""


def shootout_goal(game, game_length):
    """Shootout goals aren't in fct_goals, so the winner gets one virtual goal at the end of OT,
    with only the columns the timeline uses."""
    home_won = game["HOME_TEAM_FINAL_SCORE"] > game["AWAY_TEAM_FINAL_SCORE"]
    winner_logo = game["HOME_TEAM_LOGO"] if home_won else game["AWAY_TEAM_LOGO"]
    return {
        "ELAPSED": game_length,
        "SCORING_TEAM_SIDE": "HOME" if home_won else "AWAY",
        "SCORING_TEAM_LOGO": winner_logo,
        "GOAL_TIME": "Shootout",
        "SCORER_HEADSHOT": winner_logo,
        "GOAL_TYPE": "🎯 Shootout winner",
        "SCORER": game["HOME_TEAM"] if home_won else game["AWAY_TEAM"],
        "ASSISTS": "—",
        "SCORE": f'{game["HOME_TEAM"]} {game["HOME_TEAM_FINAL_SCORE"]} - {game["AWAY_TEAM_FINAL_SCORE"]} {game["AWAY_TEAM"]}',
    }


def timeline_periods(game, game_goals):
    """The periods of the game in seconds from its start, with its overtime if it had one. Shared by
    the timeline and the shift chart, which use the same x scale so they line up."""
    periods = pd.DataFrame({
        "PERIOD": ["1st", "2nd", "3rd"],
        "START": [0, 1200, 2400],
        "END": [1200, 2400, 3600],
    })
    if game["LAST_PERIOD_TYPE"] == "SO":
        periods.loc[len(periods)] = ["OT", 3600, 3600 + OVERTIME_SECONDS]
    elif game["LAST_PERIOD_TYPE"] == "OT":
        # The OT ends with the winning goal
        overtime_end = game_goals.loc[game_goals["PERIOD_NUMBER"] == 4, "ELAPSED"].max()
        periods.loc[len(periods)] = ["OT", 3600, overtime_end]
    return periods


def leading_pieces(game, game_length):
    """One piece of bar per stretch of fct_games_leading_segments, coloured by the team leading."""
    home_color, away_color = game_colors(game["HOME_TEAM"], game["AWAY_TEAM"])
    pieces = pd.DataFrame(json.loads(game["LEADING_SEGMENTS"]))
    pieces["COLOR"] = pieces["STATE"].map({"home_leads": home_color, "away_leads": away_color, "tied": TIED_COLOR})
    # The stretches of a game going to a shootout stop at the end of the 3rd: the last one, tied,
    # goes on through the OT
    pieces.loc[pieces.index[-1], "END"] = game_length
    return pieces.assign(DASHED=False)


def tint(hex_color, amount):
    """hex_color mixed with white: amount 1 keeps the colour, 0 is white. Mixed rather than see-through,
    so it looks the same whatever the page's background."""
    return "#" + "".join(f"{round(255 - (255 - c) * amount):02x}" for c in hex_to_rgb(hex_color))


def game_clock(seconds, is_end=False):
    """Seconds from the start of the game as "2nd 05:12". An end on a period's last second stays in
    that period ("1st 20:00", not "2nd 00:00")."""
    period = min(int((seconds - 1 if is_end and seconds > 0 else seconds) // 1200) + 1, 4)
    in_period = int(seconds - (period - 1) * 1200)
    return f"{PERIOD_NAMES[period]} {in_period // 60:02d}:{in_period % 60:02d}"


STRENGTH_EVEN_PIECE = {"LABEL": "Even strength", "COLOR": TIED_COLOR, "DASHED": False, "KIND": "even"}


def strength_piece(segment, game, home_color, away_color):
    """Label, colour and look of one segment of fct_games_pp_segments, and its KIND for the legend:
    "even", "4v4", or the side on the power play and the case ("HOME 5v4", "AWAY 5v3"...)."""
    label = segment_strength(segment, game)
    if pd.isna(segment["PP_TEAM_ID"]):
        if segment["START_PERIOD"] >= 4:  # 3 on 3 is the overtime's normal strength
            return STRENGTH_EVEN_PIECE
        return {"LABEL": label, "COLOR": STRENGTH_4V4_COLOR, "DASHED": False, "KIND": "4v4"}
    side, color = ("HOME", home_color) if segment["PP_TEAM_ID"] == game["HOME_TEAM_ID"] else ("AWAY", away_color)
    home, away = (int(skaters) for skaters in segment["STRENGTH"].split("v"))
    case = "5v3" if abs(home - away) >= 2 else "4v3" if min(home, away) <= 3 else "5v4"
    return {
        "LABEL": label, "COLOR": tint(color, STRENGTH_5V3_TINT) if case == "5v3" else color,
        "DASHED": case == "4v3", "KIND": f"{side} {case}",
    }


def strength_pieces(game, power_plays, game_length):
    """One piece of bar per segment of fct_games_pp_segments, and an even strength piece in each gap
    between them: power_plays only has the uneven segments and the 4 on 4 and 3 on 3 ones."""
    home_color, away_color = game_colors(game["HOME_TEAM"], game["AWAY_TEAM"])
    rows, cursor = [], 0.0
    if power_plays is not None:
        for _, segment in power_plays.sort_values("STARTING_TIME_SECONDS", kind="stable").iterrows():
            start = max(float(segment["STARTING_TIME_SECONDS"]), cursor)
            end = min(float(segment["ENDING_TIME_SECONDS"]), game_length)
            if end <= start:
                continue
            if start > cursor:
                rows.append({"START": cursor, "END": start, **STRENGTH_EVEN_PIECE})
            rows.append({"START": start, "END": end, **strength_piece(segment, game, home_color, away_color)})
            cursor = end
    if cursor < game_length:
        rows.append({"START": cursor, "END": float(game_length), **STRENGTH_EVEN_PIECE})

    pieces = pd.DataFrame(rows)
    return pieces.assign(
        TIMES=[f"{game_clock(start)} → {game_clock(end, is_end=True)}" for start, end in zip(pieces["START"], pieces["END"])],
    )


def momentum_pieces(game, periods, game_events):
    """One piece of bar per minute, in the colour of the team pressing, lighter when it is less ahead.
    A single grey one when the events aren't loaded."""
    if game_events is None:
        return pd.DataFrame([{"START": 0, "END": periods["END"].max(), "COLOR": TIED_COLOR, "DASHED": False, "KIND": "none"}])
    home, away = game["HOME_TEAM_ABBREVIATION"], game["AWAY_TEAM_ABBREVIATION"]
    home_color, away_color = game_colors(game["HOME_TEAM"], game["AWAY_TEAM"])
    teams = {"HOME": (home, home_color), "AWAY": (away, away_color)}
    shares = {level: share for _, level, share in LEVELS}

    def look(minute):
        if minute["LEVEL"] is None:
            return {"LABEL": "Even", "COLOR": TIED_COLOR, "KIND": "even"}
        team, color = teams[minute["SIDE"]]
        return {
            "LABEL": f"{team} · {minute['LEVEL']}", "COLOR": tint(color, shares[minute["LEVEL"]]),
            "KIND": f"{minute['SIDE']} {minute['LEVEL']}",
        }

    def both(minute, column):
        """The two teams' numbers, home first: "8 - 1", between their logos in the tooltip."""
        home_column, away_column = (f"{side} {column}".strip() for side in teams)
        return f"{minute[home_column]} - {minute[away_column]}"

    return pd.DataFrame([
        {
            "START": minute["START"], "END": minute["END"], "DASHED": False, **look(minute),
            "TIMES": f"{game_clock(minute['START'])} → {game_clock(minute['END'], is_end=True)}",
            "TEAMS": f"{game['HOME_TEAM_LOGO']}#home-{home}_away-{away}_pressing-{teams[minute['SIDE']][0] if minute['SIDE'] else ''}",
            "WINDOW": game_clock(minute["WINDOW_START"]),
            "SCORE": both(minute, ""),
            **{kind: both(minute, kind) for kind, *_ in POINTS},
        }
        for minute in momentum_minutes(periods, game_events).to_dict("records")
    ])


def power_play_layers(game, power_plays, game_length):
    """The power plays around the momentum bar: their stripes and labels, and the sides that had one."""
    segments = strength_pieces(game, power_plays, game_length)
    segments = segments[segments["KIND"].str.startswith(("HOME", "AWAY"))]
    if segments.empty:
        return alt.LayerChart(), set()
    home_color, away_color = game_colors(game["HOME_TEAM"], game["AWAY_TEAM"])
    side = segments["KIND"].str.split().str[0]
    segments = segments.assign(SIDE=side, COLOR=side.map({"HOME": home_color, "AWAY": away_color}))
    inner = BAR_HEIGHT / 2 + PP_STRIPE_GAP
    stripes = pd.concat([
        segments.assign(Y_IN=sign * inner, Y_OUT=sign * (inner + PP_STRIPE_HEIGHT)) for sign in (1, -1)
    ])
    # One label per power play, even when its strength changes (5 on 4 then 5 on 3)
    is_new = (side != side.shift()) | (segments["START"] != segments["END"].shift())
    labels = segments.groupby(is_new.cumsum()).agg(
        START=("START", "min"), END=("END", "max"), SIDE=("SIDE", "first"), COLOR=("COLOR", "first"),
    )
    labels = pd.DataFrame({
        "MIDDLE": (labels["START"] + labels["END"]) / 2,
        "LABEL_Y": labels["SIDE"].map({"HOME": PP_LABEL_OFFSET, "AWAY": -PP_LABEL_OFFSET}),
        "COLOR": labels["COLOR"],
    })
    color = alt.Color("COLOR:N", scale=None)
    layers = alt.Chart(stripes).mark_bar().encode(
        x="START:Q", x2="END:Q", y="Y_IN:Q", y2="Y_OUT:Q", color=color, tooltip=STRENGTH_TOOLTIP,
    ) + alt.Chart(labels).mark_text(fontSize=12, fontWeight="bold").encode(
        x="MIDDLE:Q", y="LABEL_Y:Q", text=alt.value("PP"), color=color, tooltip=alt.value(None),
    )
    return layers, set(side)


def penalty_logo_positions(penalties):
    """The vertical position of each penalty's logo, in pixels from the middle of the bar: home above,
    away below, each on the first level of its team's stack that is free at that time. A stack too
    high for the chart is squeezed, its logos overlapping. penalties: sorted by time."""
    levels = []
    last_times = {"HOME": [], "AWAY": []}  # time of the last penalty on each level
    for side, elapsed in zip(penalties["EVENT_TEAM_SIDE"], penalties["ELAPSED"]):
        times = last_times[side]
        level = next((i for i, last in enumerate(times) if elapsed - last > PENALTY_STACK_SECONDS), len(times))
        times[level:level + 1] = [elapsed]
        levels.append(level)
    step = min(PENALTY_LOGO_HEIGHT, (PENALTY_MAX_OFFSET - PENALTY_LOGO_OFFSET) / max(levels + [1]))
    return [
        (1 if side == "HOME" else -1) * (PENALTY_LOGO_OFFSET + level * step)
        for side, level in zip(penalties["EVENT_TEAM_SIDE"], levels)
    ]


def timeline_penalties(game, game_events, power_plays):
    """The penalties of the game (shootout aside) with their tooltip, outcome included as in the
    penalty log. Empty when the events aren't loaded."""
    if game_events is None:
        return pd.DataFrame()
    penalties = game_events[(game_events["EVENT_TYPE"] == "penalty") & (game_events["PERIOD_NUMBER"] <= 4)]
    if penalties.empty:
        return penalties
    penalties = penalties.sort_values("ELAPSED", kind="stable")
    segments = {index: resulting_segments(penalty, power_plays) for index, penalty in penalties.iterrows()}
    outcomes = penalty_outcomes(penalties, segments, game_events)
    details = penalties["DETAILS"].map(parse_details)

    def penalty_type_and_length(d):
        duration = d.get("duration")
        return joined(penalty_type(d), f"{int(duration)} min" if duration else None)

    return penalties.assign(
        PEN_TIME=event_time(penalties),
        # A bench minor has no player 1: its team's logo instead of a headshot
        PEN_HEADSHOT=penalties["PLAYER1_HEADSHOT"].fillna(penalties["EVENT_TEAM_LOGO"]),
        PEN_TYPE=details.map(penalty_type_and_length),
        PEN_PLAYER=penalties["PLAYER_1"].fillna("Bench"),
        PEN_REASON=details.map(lambda d: penalty_reason(d) or "—"),
        PEN_DRAWN_BY=penalties["PLAYER_2"].fillna("—"),
        PEN_OUTCOME=[outcomes[index] or "—" for index in penalties.index],
        PEN_Y=penalty_logo_positions(penalties),
    )


def edge_spacers(game_length, left_space):
    """Two invisible marks, left_space pixels left of the game's start and half a logo right of its
    end. Vega sizes a chart around everything it draws, names and goal logos sticking out of the
    plot included: with the same spacers, wider than anything else that sticks out, the timeline and
    the shift chart are laid out the same way, so their periods line up."""
    anchor = alt.Chart(pd.DataFrame({"X": [0]}))
    left = anchor.mark_rect(opacity=0, xOffset=-left_space).encode(
        x=alt.datum(0), x2=alt.datum(0), y=alt.datum(0), y2=alt.datum(0), tooltip=alt.value(None),
    )
    right = anchor.mark_rect(opacity=0, x2Offset=GOAL_LOGO_WIDTH / 2).encode(
        x=alt.datum(game_length), x2=alt.datum(game_length), y=alt.datum(0), y2=alt.datum(0), tooltip=alt.value(None),
    )
    return left + right


def game_timeline(game, game_goals, left_space=GOAL_LOGO_WIDTH / 2, power_plays=None, game_events=None,
                  color_by="Leading team", switchable=False, legend_on_left=False):
    """The timeline of a game, with its overtime if it had one. left_space: room on its left, as
    wide as the players' names while the shift chart is open under it, so the two line up.
    color_by: "Leading team", "Manpower" (power_plays: the game's rows of data.PP_SEGMENTS_SQL, None
    for a game without any) with the penalties (from game_events), or "Momentum" (from
    game_events) with the power plays around the bar.
    switchable: the colouring can be switched (Games page). Every colouring then has the same
    layout, the penalties' room included, and a legend of the same height under the chart, so
    nothing moves when switching.
    legend_on_left: the legend goes in left_space, next to the bar, instead of under the chart."""
    periods = timeline_periods(game, game_goals)
    game_length = int(periods["END"].max())

    penalties = pd.DataFrame()
    power_play_marks, power_play_sides = alt.LayerChart(), set()
    bar_tooltip = alt.value(None)  # Streamlit turns tooltips on for every mark by default
    if color_by == "Manpower":
        pieces = strength_pieces(game, power_plays, game_length)
        penalties = timeline_penalties(game, game_events, power_plays)
        bar_tooltip = STRENGTH_TOOLTIP
    elif color_by == "Momentum":
        pieces = momentum_pieces(game, periods, game_events)
        power_play_marks, power_play_sides = power_play_layers(game, power_plays, game_length)
        if game_events is not None:
            bar_tooltip = MOMENTUM_TOOLTIP
    else:
        pieces = leading_pieces(game, game_length)
    penalty_band = PENALTY_BAND if switchable else 0
    goal_logo_offset = GOAL_LOGO_OFFSET + penalty_band
    labels_offset = LABELS_OFFSET + penalty_band
    height = 2 * (labels_offset + 8)  # same room above the bar as below it

    if game["LAST_PERIOD_TYPE"] == "SO":
        game_goals = pd.concat([game_goals, pd.DataFrame([shootout_goal(game, game_length)])], ignore_index=True)
    game_goals = game_goals.assign(
        LOGO_Y=game_goals["SCORING_TEAM_SIDE"].map({"HOME": goal_logo_offset, "AWAY": -goal_logo_offset}),
    )

    x_scale = alt.Scale(domain=[0, game_length], nice=False)
    # Vertical positions in pixels from the middle of the chart (up is positive). With this scale one
    # unit is one pixel, so every layer is placed exactly whatever its mark type
    y_scale = alt.Scale(domain=[-height / 2, height / 2], nice=False)

    # Momentum has one piece per minute, often of the same colour as the next: 1 px longer, to hide the seams
    bar = alt.Chart(pieces.assign(Y_BOTTOM=-BAR_HEIGHT / 2, Y_TOP=BAR_HEIGHT / 2)).mark_bar(
        x2Offset=1 if color_by == "Momentum" else 0,
    ).encode(
        x=alt.X("START:Q", scale=x_scale, axis=None),
        x2="END:Q",
        y=alt.Y("Y_BOTTOM:Q", scale=y_scale, axis=None),
        y2="Y_TOP:Q",
        color=alt.Color("COLOR:N", scale=None),
        tooltip=bar_tooltip,
    )

    # 4 on 3: a white dashed line along the piece
    dashed = pieces[pieces["DASHED"]]
    dashes = alt.LayerChart() if dashed.empty else alt.Chart(dashed).mark_rule(
        color="white", strokeWidth=2, strokeDash=[5, 4],
    ).encode(x="START:Q", x2="END:Q", y=alt.datum(0), tooltip=bar_tooltip)

    # Black lines between periods, taller than the bar
    period_splits = alt.Chart(periods.iloc[1:]).mark_rule(color="black", strokeWidth=3).encode(
        x="START:Q",
        y=alt.datum(-BAR_HEIGHT),
        y2=alt.datum(BAR_HEIGHT),
        tooltip=alt.value(None),
    )

    # White line at each goal, across the bar, and the scoring team's logo: home above, away below
    goals = alt.Chart(game_goals).encode(x="ELAPSED:Q", tooltip=GOAL_TOOLTIP)
    goal_splits = goals.mark_rule(color="white", strokeWidth=3).encode(
        y=alt.datum(-BAR_HEIGHT / 2), y2=alt.datum(BAR_HEIGHT / 2),
    )
    goal_logos = goals.mark_image(width=GOAL_LOGO_WIDTH, height=GOAL_LOGO_HEIGHT).encode(
        y="LOGO_Y:Q", url="SCORING_TEAM_LOGO:N",
    )

    # The penalties: the logo of the team that took it, smaller than the goals', next to the bar
    penalty_logos = alt.LayerChart() if penalties.empty else alt.Chart(penalties).mark_image(
        width=PENALTY_LOGO_WIDTH, height=PENALTY_LOGO_HEIGHT,
    ).encode(x="ELAPSED:Q", y="PEN_Y:Q", url="EVENT_TEAM_LOGO:N", tooltip=PENALTY_TOOLTIP)

    period_labels = alt.Chart(periods).transform_calculate(
        MIDDLE="(datum.START + datum.END) / 2"
    ).mark_text(fontSize=20, color="black").encode(
        x="MIDDLE:Q",
        y=alt.datum(-labels_offset),
        text="PERIOD:N",
    )

    # The legend on the left is placed over the chart's empty left side, relative to this box (styles.py)
    box = st.container(key=f"timeline_box_{game['GAME_ID']}")
    box.altair_chart(
        (bar + dashes + power_play_marks + period_splits + goal_splits + goal_logos + penalty_logos + period_labels
         + edge_spacers(game_length, left_space)).properties(
            height=height,
            # Half a logo on each side, so a goal at the very start or end isn't cut off
            padding={"left": GOAL_LOGO_WIDTH / 2, "right": GOAL_LOGO_WIDTH / 2, "top": 0, "bottom": 0},
        ),
        width="stretch",
    )
    if switchable:
        groups = legend_groups(game, color_by, pieces, penalties, power_play_sides)
        if legend_on_left:
            box.container(key=f"timeline_side_legend_{game['GAME_ID']}").html(f'<div class="tl-side-legend">{groups}</div>')
        else:
            # Lined up with the bar: the chart's left padding, then the room left of the game's start
            indent = GOAL_LOGO_WIDTH / 2 + left_space
            box.html(f'<div class="tl-legend" style="margin-left: {indent}px;">{groups}</div>')


def legend_swatch(color, dashed=False):
    """A small rectangle of the bar's colour; with the white dashed line of a 4 on 3 when dashed."""
    dashes = "repeating-linear-gradient(90deg, #fff 0 4px, transparent 4px 7px) center / 100% 2px no-repeat, " if dashed else ""
    return f'<span class="tl-swatch" style="background: {dashes}{color};"></span>'


def legend_item(swatch, label):
    return f'<span class="tl-item">{swatch}{html.escape(label)}</span>'


def legend_groups(game, color_by, pieces, penalties, power_play_sides):
    """The HTML of the colours of the bar: only the cases the game had, from the pieces of bar and the
    penalties drawn."""
    home_color, away_color = game_colors(game["HOME_TEAM"], game["AWAY_TEAM"])
    teams = [
        ("HOME", game["HOME_TEAM_ABBREVIATION"], home_color, game["HOME_TEAM_LOGO"]),
        ("AWAY", game["AWAY_TEAM_ABBREVIATION"], away_color, game["AWAY_TEAM_LOGO"]),
    ]
    if color_by == "Manpower":
        kinds = set(pieces["KIND"])
        neutral = "".join(
            legend_item(legend_swatch(color), label)
            for kind, color, label in (("even", TIED_COLOR, "5 on 5"), ("4v4", STRENGTH_4V4_COLOR, "4 on 4 / 3 on 3"))
            if kind in kinds
        )
        groups = [neutral] if neutral else []
        for side, abbreviation, color, _ in teams:
            cases = "".join(
                legend_item(swatch, label)
                for case, swatch, label in (
                    ("5v4", legend_swatch(color), "5 on 4"),
                    ("4v3", legend_swatch(color, dashed=True), "4 on 3"),
                    ("5v3", legend_swatch(tint(color, STRENGTH_5V3_TINT)), "5 on 3"),
                )
                if f"{side} {case}" in kinds
            )
            if cases:
                groups.append(f'<span class="tl-team">⚡ PP {html.escape(abbreviation)}</span>{cases}')
        penalized = set(penalties["EVENT_TEAM_SIDE"]) if not penalties.empty else set()
        logos = "".join(image(logo, "tl-logo") for side, _, _, logo in teams if side in penalized)
        if logos:
            groups.append(legend_item(logos, "Small logos: penalties"))
    elif color_by == "Momentum":
        kinds = set(pieces["KIND"])
        groups = []
        for side, abbreviation, color, _ in teams:
            levels = "".join(
                legend_item(legend_swatch(tint(color, share)), level.capitalize())
                for _, level, share in LEVELS if f"{side} {level}" in kinds
            )
            if levels:
                groups.append(f'<span class="tl-team">{html.escape(abbreviation)} pressing</span>{levels}')
        if "even" in kinds:
            groups.append(legend_item(legend_swatch(TIED_COLOR), "Even"))
        for side, abbreviation, color, _ in teams:
            if side in power_play_sides:
                stripes = f"linear-gradient({color} 0 3px, transparent 3px 8px, {color} 8px)"
                groups.append(legend_item(legend_swatch(stripes), f"Power play {abbreviation}"))
        if "none" in kinds:
            groups.append("No play-by-play for this game yet.")
    else:
        states = set(pieces["STATE"])
        groups = [
            legend_item(legend_swatch(color), f"{abbreviation} leads")
            for side, abbreviation, color, _ in teams if f"{side.lower()}_leads" in states
        ]
        if "tied" in states:
            groups.append(legend_item(legend_swatch(TIED_COLOR), "Tied"))
    return "".join(f'<span class="tl-group">{group}</span>' for group in groups)
