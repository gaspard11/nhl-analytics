"""Manpower page: how the teams perform at each strength, from the start of the season up to a chosen date.
The League view compares the teams: a map of the power plays against the penalty kills, and a table. The
Team view is the profile of one team: its production at every strength against the league average (the
ladder), when its power plays strike (the clock), the result of each one (the tiles) and its overtimes.

The time at each strength and the official opportunities come from fct_games_pp_segments, the goals and
shots from fct_games_events. An event belongs to the segment going on when it happened, its last second
included: the goal that ends a power play is a power play goal. Penalty shots and shootouts are left out."""

import html
import math

import altair as alt
import pandas as pd
import streamlit as st

from shared.common import TEAM_COLORS_MAIN, TIED_COLOR, date_picker, run_query, season_picker
from shared.sortable_table import STAT_COLUMN, TEXT_COLUMN, JsCode, image_column, sortable_table


# ---------------------------------------------------------------------------
# Data
# ---------------------------------------------------------------------------

GAMES_SQL = """
    select
        games.game_id,
        games.season,
        games.game_date,
        games.home_team_id,
        games.away_team_id,
        games.home_team_score,
        games.away_team_score,
        games.last_period_type,
        home_teams.name as home_team,
        away_teams.name as away_team,
        home_teams.logo_url as home_logo,
        away_teams.logo_url as away_logo
    from fct_games as games
    inner join dim_teams as home_teams
        on games.home_team_id = home_teams.team_id
    inner join dim_teams as away_teams
        on games.away_team_id = away_teams.team_id
"""

SEGMENTS_SQL = """
    select
        game_id,
        home_team_id,
        away_team_id,
        skaters_home,
        skaters_away,
        starting_time_seconds,
        ending_time_seconds,
        pp_team_id,
        power_play_number,
        pp_opportunities
    from fct_games_pp_segments
"""

# The goals and shots, each with the segment it happened in. team_id is the team shooting, for a
# blocked shot too
ATTEMPTS_CTE = """
    with attempts as (
        select
            game_id,
            team_id,
            event_type,
            empty_net_team_id,
            (period_number - 1) * 1200
                + cast(split_part(time_in_period, ':', 1) as int) * 60
                + cast(split_part(time_in_period, ':', 2) as int) as time_seconds
        from fct_games_events
        where event_type in ('goal', 'shot-on-goal', 'missed-shot', 'blocked-shot')
            and period_descriptor <> 'SO'
            and strength_situation <> 'PS'
    ),

    placed as (
        select
            attempts.*,
            segments.skaters_home,
            segments.skaters_away,
            segments.pp_team_id,
            segments.power_play_number
        from attempts
        inner join fct_games_pp_segments as segments
            on attempts.game_id = segments.game_id
            and attempts.time_seconds > segments.starting_time_seconds
            and attempts.time_seconds <= segments.ending_time_seconds
    )
"""

# Counted per game, team and strength: one row per shot of the season would be too many
COUNTS_SQL = ATTEMPTS_CTE + """
    select game_id, team_id, skaters_home, skaters_away, empty_net_team_id, event_type, count(*) as events
    from placed
    group by game_id, team_id, skaters_home, skaters_away, empty_net_team_id, event_type
"""

# One row per goal or shot during a power play, by either team
PP_ATTEMPTS_SQL = ATTEMPTS_CTE + """
    select game_id, power_play_number, pp_team_id, team_id, event_type, time_seconds
    from placed
    where pp_team_id is not null
"""

# ---------------------------------------------------------------------------
# Look
# ---------------------------------------------------------------------------

LEAGUE, TEAM = "League", "Team"
MAP_HEIGHT = 620  # pixels, of the map and of the table
MAP_LOGO_SIZE = 44
TABLE_ROW_HEIGHT = 35

# The strengths of the ladder, from the team's side, most favourable first
SITUATIONS = {
    "5v3": "5 on 3", "4v3": "4 on 3", "5v4": "5 on 4",
    "5v5": "5 on 5", "4v4": "4 on 4", "3v3": "3 on 3 (OT)",
    "4v5": "4 on 5", "3v4": "3 on 4", "3v5": "3 on 5",
}
GROUPS = {"5v3": "Power play", "5v5": "Even strength", "4v5": "Penalty kill"}  # first row of each group
MEASURES = {"Goals": "GOALS", "Shots on goal": "SHOTS", "All attempts": "ATTEMPTS"}
MIN_SECONDS = 600  # under 10 minutes at a strength, a rate means little: faded, and no rank
MAX_INDEX = 2.0  # a bar is full at twice the league average

OPPONENT_COLOR = "#8a8f98"
INK, MUTED = "#31333f", "#808495"
LAP = 120  # seconds, a minor penalty: one lap of the clock
WEDGE = 15  # seconds

CSS = f"""<style>
.mp-note {{ font-size: 13px; color: {MUTED}; line-height: 1.4; }}
.mp-ladder {{ display: grid; grid-template-columns: 112px 92px 88px minmax(90px, 1fr) minmax(90px, 1fr) 88px; align-items: center; font-size: 14px; color: {INK}; }}
.mp-ladder > div {{ height: 34px; display: flex; align-items: center; box-sizing: border-box; }}
.mp-ladder .mp-head {{ font-size: 12px; color: {MUTED}; height: 24px; }}
.mp-ladder .mp-group {{ grid-column: 1 / -1; height: 28px; font-size: 12px; font-weight: 600; color: {MUTED}; align-items: flex-end; border-bottom: 1px solid #eaeaeb; padding-bottom: 3px; }}
.mp-name {{ font-weight: 600; }}
.mp-time {{ font-size: 12px; color: {MUTED}; line-height: 1.25; }}
.mp-ladder .mp-left {{ justify-content: flex-end; }}
.mp-value {{ gap: 6px; font-variant-numeric: tabular-nums; }}
.mp-rank {{ font-size: 11px; color: {MUTED}; white-space: nowrap; }}
.mp-track {{ position: relative; }}
.mp-ladder .mp-track.mp-left {{ border-right: 1px solid #b9bcc4; }}
.mp-bar {{ height: 16px; }}
.mp-left .mp-bar {{ border-radius: 4px 0 0 4px; }}
.mp-right .mp-bar {{ border-radius: 0 4px 4px 0; }}
.mp-average {{ position: absolute; top: 3px; bottom: 3px; width: 2px; background: {INK}; }}
.mp-faded {{ opacity: 0.35; }}
.mp-tiles {{ display: flex; flex-wrap: wrap; gap: 3px; margin: 8px 0; }}
.mp-tile {{ width: 18px; height: 18px; border-radius: 3px; display: inline-flex; align-items: center; justify-content: center; font-size: 11px; font-weight: 700; color: white; box-sizing: border-box; }}
.mp-legend {{ display: flex; flex-wrap: wrap; gap: 4px 16px; font-size: 13px; color: {INK}; }}
.mp-legend span {{ display: inline-flex; align-items: center; gap: 6px; }}
.mp-cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; }}
.mp-card {{ border: 1px solid #eaeaeb; border-radius: 8px; padding: 10px 14px; color: {INK}; }}
.mp-card b {{ display: block; font-size: 24px; font-weight: 600; line-height: 1.3; }}
.mp-card small {{ font-size: 12px; color: {MUTED}; }}
</style>"""


# ---------------------------------------------------------------------------
# Calculations
# ---------------------------------------------------------------------------

def load_manpower():
    """The four tables of the page, for every season. Snowflake returns small int types, which overflow
    once summed or multiplied: whole numbers are all turned into int64, with nulls allowed."""
    tables = []
    for sql in (GAMES_SQL, SEGMENTS_SQL, COUNTS_SQL, PP_ATTEMPTS_SQL):
        table = run_query(sql)
        numbers = {column: "Int64" for column in table.select_dtypes("number").columns}
        tables.append(table.astype(numbers))
    return tables


def team_sides(rows):
    """Each row twice, from the side of the home team then of the away team: TEAM_ID, OPPONENT_ID, and
    SITUATION with the skaters of TEAM_ID first."""
    sides = []
    for own, other in (("HOME", "AWAY"), ("AWAY", "HOME")):
        sides.append(rows.assign(
            SIDE_ID=rows[f"{own}_TEAM_ID"],
            OPPONENT_ID=rows[f"{other}_TEAM_ID"],
            SITUATION=rows[f"SKATERS_{own}"].astype(str) + "v" + rows[f"SKATERS_{other}"].astype(str),
        ))
    return pd.concat(sides, ignore_index=True)


def situation_stats(games, segments, counts):
    """One row per team and strength: SECONDS, TIMES (how many segments), and the GOALS, SHOTS (on goal)
    and ATTEMPTS of the team (_FOR) and of its opponents (_AGAINST).
    At even strength, what happens with a goalie pulled is left out: the segments don't know when the
    goalie left, and goals into an empty net would count as 5 on 5."""
    sides = team_sides(segments)
    sides["SECONDS"] = sides["ENDING_TIME_SECONDS"] - sides["STARTING_TIME_SECONDS"]
    stats = sides.groupby(["SIDE_ID", "SITUATION"]).agg(SECONDS=("SECONDS", "sum"), TIMES=("SECONDS", "size"))

    events = counts[counts["EMPTY_NET_TEAM_ID"].isna() | (counts["SKATERS_HOME"] != counts["SKATERS_AWAY"])]
    events = team_sides(events.merge(games[["GAME_ID", "HOME_TEAM_ID", "AWAY_TEAM_ID"]], on="GAME_ID"))
    events["SIDE"] = (events["TEAM_ID"] == events["SIDE_ID"]).map({True: "FOR", False: "AGAINST"})
    kinds = {"GOALS": ["goal"], "SHOTS": ["goal", "shot-on-goal"], "ATTEMPTS": None}
    for measure, types in kinds.items():
        rows = events if types is None else events[events["EVENT_TYPE"].isin(types)]
        for side in ("FOR", "AGAINST"):
            stats[f"{measure}_{side}"] = (
                rows[rows["SIDE"] == side].groupby(["SIDE_ID", "SITUATION"])["EVENTS"].sum()
            )
    return stats.fillna(0).astype("int64").reset_index().rename(columns={"SIDE_ID": "TEAM_ID"})


def add_rates(stats, measure):
    """The rates per 60 minutes of a measure, the league average of each strength, and the rank of each
    team among those with enough time at that strength. 1 is always the best: the most for, the fewest
    against."""
    stats = stats.copy()
    enough = stats["SECONDS"] >= MIN_SECONDS
    stats["ENOUGH"] = enough
    by_situation = stats.groupby("SITUATION")
    stats["RANKED"] = enough.groupby(stats["SITUATION"]).transform("sum")
    for side, ascending in (("FOR", False), ("AGAINST", True)):
        column = f"{measure}_{side}"
        stats[f"RATE_{side}"] = stats[column] / stats["SECONDS"] * 3600
        stats[f"AVERAGE_{side}"] = by_situation[column].transform("sum") / by_situation["SECONDS"].transform("sum") * 3600
        stats[f"RANK_{side}"] = (
            stats[f"RATE_{side}"].where(enough).groupby(stats["SITUATION"]).rank(method="min", ascending=ascending)
        )
    return stats


def power_plays(games, segments, pp_attempts):
    """One row per power play, in date order: consecutive segments with the same team on the power play,
    5 on 4 and 5 on 3 together. And its goals and shots, with SECOND, the time since it started."""
    uneven = segments[segments["PP_TEAM_ID"].notna()].copy()
    uneven["STRENGTH"] = (
        uneven[["SKATERS_HOME", "SKATERS_AWAY"]].max(axis=1).astype(str) + " on "
        + uneven[["SKATERS_HOME", "SKATERS_AWAY"]].min(axis=1).astype(str)
    )
    keys = ["GAME_ID", "POWER_PLAY_NUMBER"]
    plays = uneven.sort_values(["GAME_ID", "STARTING_TIME_SECONDS"]).groupby(keys).agg(
        PP_TEAM_ID=("PP_TEAM_ID", "first"),
        START=("STARTING_TIME_SECONDS", "min"),
        END=("ENDING_TIME_SECONDS", "max"),
        STRENGTH=("STRENGTH", lambda strengths: ", ".join(dict.fromkeys(strengths))),
    ).reset_index()
    plays = plays.merge(games, on="GAME_ID")
    plays["PK_TEAM_ID"] = plays["HOME_TEAM_ID"].where(plays["PP_TEAM_ID"] == plays["AWAY_TEAM_ID"], plays["AWAY_TEAM_ID"])

    attempts = pp_attempts.merge(plays[[*keys, "START"]], on=keys)
    attempts["SECOND"] = attempts["TIME_SECONDS"] - attempts["START"]
    attempts["BY_PP"] = attempts["TEAM_ID"] == attempts["PP_TEAM_ID"]
    attempts["IS_GOAL"] = attempts["EVENT_TYPE"] == "goal"
    for column, mask in {
        "PP_GOALS": attempts["BY_PP"] & attempts["IS_GOAL"],
        "SH_GOALS": ~attempts["BY_PP"] & attempts["IS_GOAL"],
        "PP_ATTEMPTS": attempts["BY_PP"],
    }.items():
        totals = attempts[mask].groupby(keys).size().rename(column).reset_index()
        plays = plays.merge(totals, on=keys, how="left")
        plays[column] = plays[column].fillna(0).astype("int64")
    return plays.sort_values(["GAME_DATE", "GAME_ID", "START"], ignore_index=True), attempts


def ratio(part, total):
    """part / total, empty when the total is 0."""
    return part.astype(float) / total.astype(float).where(total > 0)


def overtime_records(games):
    """One row per team: its games past 60 minutes, won and lost in overtime and in the shootout."""
    late = games[games["LAST_PERIOD_TYPE"].isin(["OT", "SO"])]
    home_won = late["HOME_TEAM_SCORE"] > late["AWAY_TEAM_SCORE"]
    rows = pd.concat([
        pd.DataFrame({"TEAM_ID": late["HOME_TEAM_ID"], "RESULT": late["LAST_PERIOD_TYPE"] + home_won.map({True: "_W", False: "_L"})}),
        pd.DataFrame({"TEAM_ID": late["AWAY_TEAM_ID"], "RESULT": late["LAST_PERIOD_TYPE"] + home_won.map({True: "_L", False: "_W"})}),
    ])
    records = pd.crosstab(rows["TEAM_ID"], rows["RESULT"])
    return records.reindex(columns=["OT_W", "OT_L", "SO_W", "SO_L"], fill_value=0)


def league_summary(games, segments, counts, stats, teams):
    """One row per team for the League view. PP% and PK% are the official ones: the power play goals
    (goalie pulled included) over the opportunities as the NHL counts them."""
    summary = teams.set_index("TEAM_ID")
    uneven = segments[segments["PP_TEAM_ID"].notna()]
    pk_team = uneven["HOME_TEAM_ID"].where(uneven["PP_TEAM_ID"] == uneven["AWAY_TEAM_ID"], uneven["AWAY_TEAM_ID"])
    summary["PP_OPPORTUNITIES"] = uneven.groupby("PP_TEAM_ID")["PP_OPPORTUNITIES"].sum()
    summary["PK_OPPORTUNITIES"] = uneven["PP_OPPORTUNITIES"].groupby(pk_team).sum()

    advantage = stats["SITUATION"].isin(["5v4", "5v3", "4v3"])
    shorthanded = stats["SITUATION"].isin(["4v5", "3v5", "3v4"])
    totals = {
        "PP_GOALS": stats[advantage].groupby("TEAM_ID")["GOALS_FOR"].sum(),
        "SH_GOALS_AGAINST": stats[advantage].groupby("TEAM_ID")["GOALS_AGAINST"].sum(),
        "PP_GOALS_AGAINST": stats[shorthanded].groupby("TEAM_ID")["GOALS_AGAINST"].sum(),
        "SH_GOALS": stats[shorthanded].groupby("TEAM_ID")["GOALS_FOR"].sum(),
    }
    five = stats[stats["SITUATION"] == "5v5"].set_index("TEAM_ID")
    for column, values in totals.items():
        summary[column] = values
    summary = summary.join(overtime_records(games))
    numbers = summary.columns.difference(["TEAM", "LOGO_URL"])
    summary[numbers] = summary[numbers].fillna(0).astype("int64")
    summary["PP_PCT"] = ratio(summary["PP_GOALS"], summary["PP_OPPORTUNITIES"])
    summary["PK_PCT"] = 1 - ratio(summary["PP_GOALS_AGAINST"], summary["PK_OPPORTUNITIES"])
    summary["GOAL_SHARE"] = ratio(five["GOALS_FOR"], five["GOALS_FOR"] + five["GOALS_AGAINST"])
    summary["OT_WINS"] = summary["OT_W"] + summary["SO_W"]
    summary["OT_RECORD"] = summary["OT_WINS"].astype(str) + "-" + (summary["OT_L"] + summary["SO_L"]).astype(str)
    return summary.reset_index()


# ---------------------------------------------------------------------------
# League view
# ---------------------------------------------------------------------------

def special_teams_map(summary):
    """One logo per team: PP% across, PK% up. The two lines are the league averages (the same number
    seen from both sides), and cut the map into four corners, each with its name."""
    shown = summary.dropna(subset=["PP_PCT", "PK_PCT"])
    average_pp = summary["PP_GOALS"].sum() / summary["PP_OPPORTUNITIES"].sum()
    average_pk = 1 - average_pp

    def domain(values, average):
        low, high = min(values.min(), average), max(values.max(), average)
        margin = max((high - low) * 0.1, 0.01)
        return [low - margin, high + margin]

    x_domain, y_domain = domain(shown["PP_PCT"], average_pp), domain(shown["PK_PCT"], average_pk)
    x_scale, y_scale = (alt.Scale(domain=limits, nice=False, zero=False) for limits in (x_domain, y_domain))
    x = alt.X("PP_PCT:Q", title="Power play %", scale=x_scale, axis=alt.Axis(format=".0%", grid=False))
    y = alt.Y("PK_PCT:Q", title="Penalty kill %", scale=y_scale, axis=alt.Axis(format=".0%", grid=False))

    lines = alt.layer(
        alt.Chart(pd.DataFrame({"V": [average_pp]})).mark_rule(color="#b9bcc4").encode(
            x=alt.X("V:Q", scale=x_scale), tooltip=alt.value(None)),
        alt.Chart(pd.DataFrame({"V": [average_pk]})).mark_rule(color="#b9bcc4").encode(
            y=alt.Y("V:Q", scale=y_scale), tooltip=alt.value(None)),
    )
    corners = []
    for label, right, top in (
        ("Good at both", True, True), ("Lives off its penalty kill", False, True),
        ("Lives off its power play", True, False), ("In trouble", False, False),
    ):
        corners.append(
            alt.Chart(pd.DataFrame({"X": [x_domain[right]], "Y": [y_domain[top]], "LABEL": [label]})).mark_text(
                align="right" if right else "left", baseline="top" if top else "bottom",
                dx=-8 if right else 8, dy=8 if top else -8, fontSize=14, fontWeight=600, color=MUTED,
            ).encode(x=alt.X("X:Q", scale=x_scale), y=alt.Y("Y:Q", scale=y_scale), text="LABEL:N", tooltip=alt.value(None))
        )
    logos = alt.Chart(shown).mark_image(width=MAP_LOGO_SIZE, height=MAP_LOGO_SIZE).encode(
        x=x, y=y, url="LOGO_URL:N",
        tooltip=[
            alt.Tooltip("TEAM:N", title="Team"),
            alt.Tooltip("PP_PCT:Q", title="PP%", format=".1%"),
            alt.Tooltip("PP_GOALS:Q", title="PP goals"),
            alt.Tooltip("PP_OPPORTUNITIES:Q", title="PP opportunities"),
            alt.Tooltip("PK_PCT:Q", title="PK%", format=".1%"),
            alt.Tooltip("PP_GOALS_AGAINST:Q", title="PP goals against"),
            alt.Tooltip("PK_OPPORTUNITIES:Q", title="Times shorthanded"),
        ],
    )
    st.altair_chart(alt.layer(lines, *corners, logos).properties(height=MAP_HEIGHT), width="stretch")
    st.caption(f"Lines: league averages, {average_pp:.1%} on the power play and {average_pk:.1%} on the penalty kill.")


PERCENT = JsCode("function(params) { return params.value == null ? '' : (100 * params.value).toFixed(1); }")
# The overtime column sorts by wins and shows the record
OT_RECORD = JsCode("function(params) { return params.data.OT_RECORD; }")


def league_table(summary, key):
    def stat(field, name, tooltip, **more):
        return {"field": field, "headerName": name, "headerTooltip": tooltip, **STAT_COLUMN, **more}

    sortable_table(
        summary.sort_values("PP_PCT", ascending=False),
        [
            {"field": "LOGO_URL", "headerName": "", **image_column(48, 27)},
            {"field": "TEAM", "headerName": "Team", **TEXT_COLUMN, "minWidth": 150},
            stat("PP_PCT", "PP%", "Power play goals per opportunity", valueFormatter=PERCENT, sort="desc", minWidth=68),
            stat("PP_GOALS", "PPG", "Power play goals"),
            stat("PP_OPPORTUNITIES", "Opp", "Power play opportunities"),
            stat("SH_GOALS_AGAINST", "SHA", "Shorthanded goals against: scored by the opponent during the team's power plays"),
            stat("PK_PCT", "PK%", "Penalties killed without a power play goal", valueFormatter=PERCENT),
            stat("PP_GOALS_AGAINST", "PPA", "Power play goals against"),
            stat("PK_OPPORTUNITIES", "TSH", "Times shorthanded"),
            stat("SH_GOALS", "SHG", "Shorthanded goals"),
            stat("GOAL_SHARE", "5v5%", "Share of the goals at 5 on 5 scored by the team, goalie pulled left out", valueFormatter=PERCENT),
            stat("OT_WINS", "OT", "Wins and losses past 60 minutes, shootouts included", valueFormatter=OT_RECORD),
            {"field": "OT_RECORD", "hide": True},
        ],
        TABLE_ROW_HEIGHT,
        key=key,
        max_height=MAP_HEIGHT,
    )


# ---------------------------------------------------------------------------
# Team view: the ladder
# ---------------------------------------------------------------------------

def minutes(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def ladder(rates, color):
    """One line per strength: what the team produces on the right, what it allows on the left, per 60
    minutes. Every bar is measured against the league average of its own strength and side, marked by
    the tick halfway: 5 on 3 gives ten times more goals than 5 on 5, so on one common scale the 5 on 5
    would not be readable."""
    def value_cell(row, side):
        rank = f"{int(row[f'RANK_{side}'])} / {int(row['RANKED'])}" if row["ENOUGH"] else "–"
        value, rank = f"<span>{row[f'RATE_{side}']:.1f}</span>", f'<span class="mp-rank">{rank}</span>'
        return rank + value if side == "AGAINST" else value + rank

    def bar(row, side):
        average = row[f"AVERAGE_{side}"]
        index = row[f"RATE_{side}"] / average if average > 0 else 0
        width = min(index / MAX_INDEX, 1) * 100
        edge = "right" if side == "AGAINST" else "left"
        fill = OPPONENT_COLOR if side == "AGAINST" else color
        tick = f'<span class="mp-average" style="{edge}: {100 / MAX_INDEX}%;"></span>' if average > 0 else ""
        return f'<span class="mp-bar" style="width: {width:.1f}%; background: {fill};"></span>{tick}'

    lines = [
        '<div class="mp-head">Strength</div><div class="mp-head">Times · time</div>'
        '<div class="mp-head mp-left">Rank · rate</div><div class="mp-head mp-left">Allowed&nbsp;&nbsp;</div>'
        '<div class="mp-head">&nbsp;&nbsp;Produced</div><div class="mp-head">&nbsp;&nbsp;Rate · rank</div>'
    ]
    for situation, name in SITUATIONS.items():
        if situation in GROUPS:
            lines.append(f'<div class="mp-group">{GROUPS[situation]}</div>')
        if situation not in rates.index:
            lines.append(f'<div class="mp-name mp-faded">{name}</div><div class="mp-time mp-faded">never</div>' + "<div></div>" * 4)
            continue
        row = rates.loc[situation]
        faded = "" if row["ENOUGH"] else " mp-faded"
        tooltip = html.escape(
            f"{name}. League average per 60 min: {row['AVERAGE_FOR']:.1f} produced, {row['AVERAGE_AGAINST']:.1f} allowed"
        )
        lines.append(
            f'<div class="mp-name{faded}" title="{tooltip}">{name}</div>'
            f'<div class="mp-time{faded}">{row["TIMES"]} ×<br>{minutes(row["SECONDS"])}</div>'
            f'<div class="mp-value mp-left{faded}" style="padding-right: 8px;">{value_cell(row, "AGAINST")}</div>'
            f'<div class="mp-track mp-left{faded}" title="{tooltip}">{bar(row, "AGAINST")}</div>'
            f'<div class="mp-track mp-right{faded}" title="{tooltip}">{bar(row, "FOR")}</div>'
            f'<div class="mp-value{faded}" style="padding-left: 8px;">{value_cell(row, "FOR")}</div>'
        )
    st.html(f'{CSS}<div class="mp-ladder">{"".join(lines)}</div>')


def empty_net_note(counts, team_id, games):
    """The goals at even strength with a goalie pulled, left out of the ladder."""
    goals = counts[
        counts["EMPTY_NET_TEAM_ID"].notna() & (counts["EVENT_TYPE"] == "goal")
        & (counts["SKATERS_HOME"] == counts["SKATERS_AWAY"])
    ].merge(games[["GAME_ID", "HOME_TEAM_ID", "AWAY_TEAM_ID"]], on="GAME_ID")
    goals = goals[(goals["HOME_TEAM_ID"] == team_id) | (goals["AWAY_TEAM_ID"] == team_id)]
    own_net_empty, scored = goals["EMPTY_NET_TEAM_ID"] == team_id, goals["TEAM_ID"] == team_id

    def total(mask):
        return int(goals.loc[mask, "EVENTS"].sum())
    return (
        f"Not in the 5 on 5, with a goalie pulled: {total(own_net_empty & scored)} goals scored with the extra attacker, "
        f"{total(own_net_empty & ~scored)} conceded into the empty net, {total(~own_net_empty & scored)} scored into the "
        f"opponent's, {total(~own_net_empty & ~scored)} conceded against an extra attacker."
    )


# ---------------------------------------------------------------------------
# Team view: the clock
# ---------------------------------------------------------------------------

CLOCK_SIZE = 370  # pixels
CLOCK_INNER, CLOCK_OUTER = 46, 122  # radius of the centre, and of the longest wedge
CLOCK_GOALS = 132  # radius of the first circle of goals


def wedge_rates(plays, attempts):
    """Attempts per 60 minutes of power play in each wedge of the first lap. The time of a wedge is the
    time really played in it: a power play ended after 20 seconds doesn't count in the next ones."""
    lengths = (plays["END"] - plays["START"]).astype(float)
    first_lap = attempts[attempts["BY_PP"] & (attempts["SECOND"] <= LAP)]
    by_wedge = ((first_lap["SECOND"] - 1) // WEDGE).value_counts()
    rates = []
    for wedge in range(LAP // WEDGE):
        played = (lengths - wedge * WEDGE).clip(0, WEDGE).sum()
        rates.append(float(by_wedge.get(wedge, 0)) / played * 3600 if played else 0)
    return rates


def clock(plays, attempts, league_rates, top_rate, color, percentage, goals_label):
    """A dial where one lap is a 2:00 power play: a wedge per 15 seconds, as long as the attempts are
    frequent, the league average as a dark line across each wedge, and a dot per goal outside."""
    def radius_of(rate):
        return CLOCK_INNER + (CLOCK_OUTER - CLOCK_INNER) * rate / top_rate

    def position(radius, second):
        angle = 2 * math.pi * second / LAP
        return {"X": radius * math.sin(angle), "Y": -radius * math.cos(angle)}  # pixels from the centre

    # Angles and lengths already computed: no scale, in radians and pixels
    wedges = pd.DataFrame([
        {
            "START": 2 * math.pi * wedge * WEDGE / LAP,
            "END": 2 * math.pi * (wedge + 1) * WEDGE / LAP,
            "OUTER": radius_of(rate),
            "LEAGUE_IN": radius_of(league_rate) - 0.8,
            "LEAGUE_OUT": radius_of(league_rate) + 0.8,
            "TIME": f"{minutes(wedge * WEDGE)} to {minutes((wedge + 1) * WEDGE)}",
            "RATE": rate,
            "LEAGUE_RATE": league_rate,
        }
        for wedge, (rate, league_rate) in enumerate(zip(wedge_rates(plays, attempts), league_rates))
    ])
    tooltip = [
        alt.Tooltip("TIME:N", title="Time"),
        alt.Tooltip("RATE:Q", title="Attempts per 60 min", format=".0f"),
        alt.Tooltip("LEAGUE_RATE:Q", title="League average", format=".0f"),
    ]
    sectors = alt.Chart(wedges).encode(
        theta=alt.Theta("START:Q", scale=None, stack=None), theta2="END:Q", tooltip=tooltip,
    )
    layers = [
        # The whole sector, pale: the mouse finds it even beyond a short wedge
        sectors.mark_arc(innerRadius=CLOCK_INNER, outerRadius=CLOCK_OUTER, color="#f7f8fa"),
        sectors.mark_arc(color=color, fillOpacity=0.5, stroke="white", strokeWidth=2).encode(
            radius=alt.Radius("OUTER:Q", scale=None), radius2=alt.datum(CLOCK_INNER),
        ),
        sectors.mark_arc(color=INK).encode(radius=alt.Radius("LEAGUE_OUT:Q", scale=None), radius2="LEAGUE_IN:Q"),
    ]

    def placed(rows):
        # From the centre of the plot, like the arcs: Streamlit draws it a little smaller than asked
        return alt.Chart(pd.DataFrame(rows)).encode(
            x=alt.value(alt.expr("width / 2 + datum.X")), y=alt.value(alt.expr("height / 2 + datum.Y")),
        )

    # Goals scored within the same 3 seconds are stacked outwards
    goals = attempts[attempts["BY_PP"] & attempts["IS_GOAL"]]
    dots, levels = [], {}
    for second in sorted(int(second) for second in goals["SECOND"] if second <= LAP):
        slot = (second - 1) // 3
        level = levels[slot] = levels.get(slot, -1) + 1
        dots.append({**position(CLOCK_GOALS + level * 8, slot * 3 + 1.5), "TIME": minutes(second)})
    if dots:
        layers.append(
            placed(dots).mark_circle(size=46, color=color, opacity=1, stroke="white", strokeWidth=0.8).encode(
                tooltip=alt.Tooltip("TIME:N", title="Goal after"),
            )
        )
    hours = [{**position(CLOCK_INNER - 12, second), "TEXT": minutes(second)} for second in (0, 30, 60, 90)]
    layers.append(placed(hours).mark_text(fontSize=10, color=MUTED).encode(text="TEXT:N", tooltip=alt.value(None)))
    layers.append(
        placed([{"X": 0, "Y": 0, "TEXT": percentage}]).mark_text(fontSize=16, fontWeight=600, color=INK)
        .encode(text="TEXT:N", tooltip=alt.value(None))
    )
    with st.container(horizontal_alignment="center"):
        st.altair_chart(
            alt.layer(*layers).properties(width=CLOCK_SIZE, height=CLOCK_SIZE, padding=0).configure_view(stroke=None),
            width="content",
        )
    late = int((goals["SECOND"] > LAP).sum())
    note = f"{len(goals)} {goals_label}" + (f", {late} of them after the first 2:00" if late else "")
    st.html(f'<div class="mp-note" style="text-align: center;">{note}</div>')


# ---------------------------------------------------------------------------
# Team view: the tiles
# ---------------------------------------------------------------------------

def tile_strip(plays, team_id, color, on_power_play):
    """One small square per power play, in date order. The colour is the one of the team that scored, with
    a sign so that it never relies on the colour alone: ● for this team, ✕ for its opponent."""
    own = ("PP_GOALS", "SH_GOALS") if on_power_play else ("SH_GOALS", "PP_GOALS")
    looks = {
        "own": (f"background: {color};", "●"),
        "opponent": (f"background: white; border: 2px solid {INK}; color: {INK};", "✕"),
        "attempts": ("background: #c9ccd3;", ""),
        "nothing": ("background: white; border: 1px solid #c9ccd3;", ""),
    }
    tiles, totals = [], dict.fromkeys(looks, 0)
    for play in plays.to_dict("records"):
        # The power play's goal wins when both teams scored
        sides = ["own", "opponent"] if on_power_play else ["opponent", "own"]
        by_side = {"own": play[own[0]], "opponent": play[own[1]]}
        result = next((side for side in sides if by_side[side]), "attempts" if play["PP_ATTEMPTS"] else "nothing")
        totals[result] += 1
        at_home = play["HOME_TEAM_ID"] == team_id
        opponent = f"vs {play['AWAY_TEAM']}" if at_home else f"@ {play['HOME_TEAM']}"
        tooltip = (
            f"{play['GAME_DATE']} {opponent} · {play['STRENGTH']} · {minutes(play['END'] - play['START'])} · "
            f"attempts: {play['PP_ATTEMPTS']} · PP goals: {play['PP_GOALS']} · shorthanded goals: {play['SH_GOALS']}"
        )
        style, sign = looks[result]
        tiles.append(f'<span class="mp-tile" style="{style}" title="{html.escape(tooltip)}">{sign}</span>')

    names = {
        "own": "Goal" if on_power_play else "Shorthanded goal",
        "opponent": "Shorthanded goal against" if on_power_play else "Goal against",
        "attempts": "Attempts, no goal",
        "nothing": "Not a single attempt",
    }
    legend = "".join(
        f'<span><i class="mp-tile" style="{looks[result][0]} font-style: normal;">{looks[result][1]}</i>{names[result]}: <b>{totals[result]}</b></span>'
        for result in names
    )
    return f'<div class="mp-legend">{legend}</div><div class="mp-tiles">{"".join(tiles)}</div>'


# ---------------------------------------------------------------------------
# Team view: the overtime
# ---------------------------------------------------------------------------

def overtime_cards(team, stats, segments, games):
    """The team's games past 60 minutes, and its 3 on 3."""
    def card(value, label, detail=""):
        return f'<div class="mp-card"><small>{label}</small><b>{value}</b><small>{detail}</small></div>'

    ot_games = games[games["LAST_PERIOD_TYPE"] == "OT"]
    lengths = segments[segments["GAME_ID"].isin(ot_games["GAME_ID"])].groupby("GAME_ID")["ENDING_TIME_SECONDS"].max() - 3600
    three = stats[stats["SITUATION"] == "3v3"]
    three = three.iloc[0] if len(three) else dict.fromkeys(stats.columns, 0)
    attempts = three["ATTEMPTS_FOR"] + three["ATTEMPTS_AGAINST"]
    in_overtime = segments[(segments["STARTING_TIME_SECONDS"] >= 3600) & segments["PP_TEAM_ID"].notna()]
    own_pp = int((in_overtime["PP_TEAM_ID"] == team["TEAM_ID"]).sum())
    played = int(team[["OT_W", "OT_L", "SO_W", "SO_L"]].sum())
    return '<div class="mp-cards">' + "".join([
        card(played, "Games past 60 minutes", f"{team['OT_RECORD']} in total"),
        card(f"{team['OT_W']}-{team['OT_L']}", "Decided in overtime", f"over in {minutes(lengths.mean())} on average" if len(lengths) else ""),
        card(f"{team['SO_W']}-{team['SO_L']}", "Decided in the shootout"),
        card(f"{three['GOALS_FOR']}-{three['GOALS_AGAINST']}", "Goals at 3 on 3", f"in {minutes(three['SECONDS'])}"),
        card(f"{three['ATTEMPTS_FOR'] / attempts:.0%}" if attempts else "–", "Share of the attempts at 3 on 3",
             f"{three['ATTEMPTS_FOR']} for, {three['ATTEMPTS_AGAINST']} against"),
        card(f"{own_pp}-{len(in_overtime) - own_pp}", "Power plays in overtime", "for - against"),
    ]) + "</div>"


def team_view(team, games, segments, counts, pp_attempts, stats):
    team_id, color = team["TEAM_ID"], TEAM_COLORS_MAIN.get(team["TEAM"], TIED_COLOR)

    title_col, measure_col = st.columns([3, 2], vertical_alignment="bottom")
    title_col.markdown("#### The manpower ladder")
    measure = measure_col.segmented_control("Per 60 minutes", list(MEASURES), default="Goals", required=True, key="manpower_measure")
    rates = add_rates(stats, MEASURES[measure])
    ladder(rates[rates["TEAM_ID"] == team_id].set_index("SITUATION"), color)
    st.html(
        '<div class="mp-note">The dark tick is the league average at that strength. Right of the middle, a bar past '
        "the tick is good; left of it, a bar past the tick is bad. Rank 1 is the best on both sides. Faded: less than "
        f"{MIN_SECONDS // 60} minutes played, too little to judge.<br>{empty_net_note(counts, team_id, games)}</div>"
    )

    plays, attempts = power_plays(games, segments, pp_attempts)
    league_rates = wedge_rates(plays, attempts)
    sides = {
        True: (plays[plays["PP_TEAM_ID"] == team_id], attempts[attempts["PP_TEAM_ID"] == team_id]),
        False: (plays[plays["PK_TEAM_ID"] == team_id], None),
    }
    killed = sides[False][0][["GAME_ID", "POWER_PLAY_NUMBER"]]
    sides[False] = (sides[False][0], attempts.merge(killed, on=["GAME_ID", "POWER_PLAY_NUMBER"]))
    # Both dials on the same scale
    top_rate = max([*league_rates, *(rate for side in sides.values() for rate in wedge_rates(*side))], default=0) or 1

    def percent(value):
        return "–" if pd.isna(value) else f"{value:.1%}"

    st.markdown("#### The two-minute clock")
    st.html(
        '<div class="mp-note">One lap is a 2:00 penalty. The longer a wedge, the more attempts in those 15 seconds; the '
        "dark line is the league average. Each dot is a goal, at the second it was scored.</div>"
    )
    for column, on_power_play, heading, percentage, label, dial_color in zip(
        st.columns(2), (True, False), ("Power play: the team attacks", "Penalty kill: the opponent attacks"),
        (percent(team["PP_PCT"]), percent(team["PK_PCT"])), ("goals", "goals against"), (color, OPPONENT_COLOR),
    ):
        with column:
            st.html(f'<div style="text-align: center; font-weight: 600; font-size: 14px;">{heading}</div>')
            clock(*sides[on_power_play], league_rates, top_rate, dial_color, percentage, label)

    st.markdown("#### Every power play of the season")
    for column, on_power_play, heading in zip(st.columns(2, gap="large"), (True, False), ("Power plays", "Penalty kills")):
        with column:
            team_plays = sides[on_power_play][0]
            st.html(
                f'<div style="font-weight: 600; font-size: 14px; margin-bottom: 6px;">{heading}: {len(team_plays)}</div>'
                + tile_strip(team_plays, team_id, color, on_power_play)
            )
    st.html(
        '<div class="mp-note">Oldest first. A square is one uninterrupted power play: it can be worth two official '
        "opportunities when a second penalty is called during it.</div>"
    )

    st.markdown("#### Overtime")
    own_games = games[(games["HOME_TEAM_ID"] == team_id) | (games["AWAY_TEAM_ID"] == team_id)]
    own_segments = segments[segments["GAME_ID"].isin(own_games["GAME_ID"])]
    st.html(overtime_cards(team, stats[stats["TEAM_ID"] == team_id], own_segments, own_games))


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

all_games, all_segments, all_counts, all_pp_attempts = load_manpower()

season_col, date_col, view_col, team_col = st.columns([2, 2, 2, 3], vertical_alignment="bottom")
selected_season = season_picker(season_col, all_games["SEASON"].unique())
season_games = all_games[all_games["SEASON"] == selected_season]
selected_date = date_picker(date_col, sorted(season_games["GAME_DATE"].unique()), key=f"manpower_date_{selected_season}")
selected_view = view_col.segmented_control("View", [LEAGUE, TEAM], default=LEAGUE, required=True, key="manpower_view")

season_games = season_games[season_games["GAME_DATE"] <= selected_date]
game_ids = season_games["GAME_ID"]
season_segments, season_counts, season_pp_attempts = (
    rows[rows["GAME_ID"].isin(game_ids)] for rows in (all_segments, all_counts, all_pp_attempts)
)
season_teams = pd.concat([
    season_games[[f"{side}_TEAM_ID", f"{side}_TEAM", f"{side}_LOGO"]].set_axis(["TEAM_ID", "TEAM", "LOGO_URL"], axis=1)
    for side in ("HOME", "AWAY")
]).drop_duplicates("TEAM_ID")

season_stats = situation_stats(season_games, season_segments, season_counts)
season_summary = league_summary(season_games, season_segments, season_counts, season_stats, season_teams)

# A game decided in the shootout lasts 65 minutes. When its segments stop before, the end of the game is
# missing from fct_games_pp_segments: the 3 on 3 looks shorter, so its rates look higher than they are
shootouts = season_games.loc[season_games["LAST_PERIOD_TYPE"] == "SO", "GAME_ID"]
last_seconds = season_segments[season_segments["GAME_ID"].isin(shootouts)].groupby("GAME_ID")["ENDING_TIME_SECONDS"].max()
cut_short = int((last_seconds < 3900).sum())
if cut_short:
    st.warning(
        f"The end of {cut_short} games decided in the shootout is missing from the manpower data. The 3 on 3 rates "
        "are too high, and a few power plays are not counted.",
        icon=":material/warning:",
    )

if selected_view == LEAGUE:
    map_col, table_col = st.columns([2, 3])  # the table needs its width to show every column
    with map_col:
        special_teams_map(season_summary)
    with table_col:
        league_table(season_summary, key=f"manpower_{selected_season}_{selected_date}")
else:
    names = sorted(season_summary["TEAM"])
    selected_team = team_col.selectbox("Team", names, key="manpower_team")
    team_view(
        season_summary[season_summary["TEAM"] == selected_team].iloc[0],
        season_games, season_segments, season_counts, season_pp_attempts, season_stats,
    )
