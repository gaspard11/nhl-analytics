"""What the Power Play and Penalty Kill pages share, which is nearly everything: the same power plays, seen from
the team that has them or from the one that kills them.

From the start of the season up to a chosen date, three charts per page: the success (goals, PP% or PK%, goals
per minute) and the volume (minutes or opportunities), split by strength, and the activity (shots, shorthanded
goals, faceoffs...). The strengths ticked apply to the three charts.

Time and opportunities come from fct_games_pp_segments, the goals, shots and faceoffs from fct_games_events: a
goal belongs to the segment going on when it was scored, its last second included."""

import altair as alt
import pandas as pd
import streamlit as st

from shared.common import (
    TEAM_COLORS_MAIN, TIED_COLOR, checkboxes_with_all, clock, in_group, ranking_controls, run_query,
)


# Seen from the power play, in the order of the stacked bars, with the opacity of the team's colour
STRENGTHS = {"5 on 4": 1, "5 on 3": 0.55, "4 on 3": 0.25}
SHOT_TYPES = {"Goals": 1, "Other SOG": 0.65, "Missed": 0.4, "Blocked": 0.2}
CLOSE_RANGE = 25  # feet from the middle of the net
GOAL_LINE = 89  # feet from centre ice
BAR_HEIGHT = 26  # px per team
LOGO_SIZE = 22  # px, between the team name and its bar
AVERAGE_COLOR = "#555555"  # the line of the league average
AXIS_SPACE = 110  # px, the legend above the bars and the axis under them: part of the height of a chart

# One row per game, team on the power play (the other one kills the penalty) and strength. Penalty shots are
# not power play goals. An opportunity counts at the strength it starts at, so the three strengths add up to the official number.
# stretches: how many times the team had this strength, which is the NHL's number of opportunities of one strength
POWER_PLAY_SQL = f"""
    with segments as (
        select
            game_id,
            pp_team_id,
            pk_team_id,
            starting_time_seconds,
            ending_time_seconds,
            pp_opportunities,
            greatest(skaters_home, skaters_away) || ' on ' || least(skaters_home, skaters_away) as strength
        from fct_games_pp_segments
        where pp_team_id is not null
    ),

    shots as (
        select
            game_id,
            team_id,
            event_type,
            empty_net_team_id,
            -- Not the blocked shots: their position is the block's, not the shot's
            event_type <> 'blocked-shot'
                and zone_code = 'O'
                and sqrt(power({GOAL_LINE} - abs(x_coord), 2) + power(y_coord, 2)) <= {CLOSE_RANGE} as is_close,
            (period_number - 1) * 1200
                + cast(split_part(time_in_period, ':', 1) as int) * 60
                + cast(split_part(time_in_period, ':', 2) as int) as time_seconds
        from fct_games_events
        where event_type in ('goal', 'shot-on-goal', 'missed-shot', 'blocked-shot')
            and period_descriptor <> 'SO'
            and strength_situation <> 'PS'
    ),

    played as (
        select
            game_id,
            pp_team_id,
            pk_team_id,
            strength,
            sum(ending_time_seconds - starting_time_seconds) as seconds,
            sum(pp_opportunities) as opportunities,
            count(*) as stretches
        from segments
        group by game_id, pp_team_id, pk_team_id, strength
    ),

    -- The shots of the team on the power play, and the goals of the other one. team_id is the team
    -- shooting, for a blocked shot too
    taken as (
        select
            segments.game_id,
            segments.pp_team_id,
            segments.strength,
            count_if(shots.team_id = segments.pp_team_id and shots.event_type = 'goal') as goals,
            count_if(
                shots.team_id = segments.pp_team_id and shots.event_type = 'goal'
                and shots.empty_net_team_id = segments.pk_team_id
            ) as empty_net_goals,
            count_if(shots.team_id = segments.pp_team_id and shots.event_type = 'shot-on-goal') as saved,
            count_if(shots.team_id = segments.pp_team_id and shots.event_type = 'missed-shot') as missed,
            count_if(shots.team_id = segments.pp_team_id and shots.event_type = 'blocked-shot') as blocked,
            count_if(shots.team_id = segments.pp_team_id and shots.is_close) as close_range,
            count_if(shots.team_id <> segments.pp_team_id and shots.event_type = 'goal') as shorthanded_goals
        from segments
        inner join shots
            on segments.game_id = shots.game_id
            and shots.time_seconds > segments.starting_time_seconds
            and shots.time_seconds <= segments.ending_time_seconds
        group by segments.game_id, segments.pp_team_id, segments.strength
    )

    select
        games.season,
        games.game_date,
        pp_teams.name as pp_team,
        pk_teams.name as pk_team,
        played.strength,
        played.seconds,
        played.opportunities,
        played.stretches,
        taken.goals,
        taken.empty_net_goals,
        taken.saved,
        taken.missed,
        taken.blocked,
        taken.close_range,
        taken.shorthanded_goals
    from played
    inner join fct_games as games
        on played.game_id = games.game_id
    inner join dim_teams as pp_teams
        on played.pp_team_id = pp_teams.team_id
    inner join dim_teams as pk_teams
        on played.pk_team_id = pk_teams.team_id
    left join taken
        on played.game_id = taken.game_id
        and played.pp_team_id = taken.pp_team_id
        and played.strength = taken.strength
"""

# One row per power play (5 on 4 -> 5 on 3 -> 5 on 4 is one, 5 on 4 -> 4 on 4 -> 5 on 4 is two), at the strength
# it starts at: the seconds before its first shot, missed and blocked ones included (null without any), and
# whether the team on the power play won its first faceoff (null without any)
POWER_PLAY_STARTS_SQL = """
    with power_plays as (
        select
            game_id,
            power_play_number,
            pp_team_id,
            pk_team_id,
            min(starting_time_seconds) as start_seconds,
            max(ending_time_seconds) as end_seconds
        from fct_games_pp_segments
        where pp_team_id is not null
        group by game_id, power_play_number, pp_team_id, pk_team_id
    ),

    events as (
        select
            game_id,
            team_id,
            event_type,
            sort_order,
            (period_number - 1) * 1200
                + cast(split_part(time_in_period, ':', 1) as int) * 60
                + cast(split_part(time_in_period, ':', 2) as int) as time_seconds
        from fct_games_events
        where event_type = 'faceoff'
            or (
                event_type in ('goal', 'shot-on-goal', 'missed-shot', 'blocked-shot')
                and period_descriptor <> 'SO'
                and strength_situation <> 'PS'
            )
    ),

    first_shots as (
        select
            power_plays.game_id,
            power_plays.power_play_number,
            min(events.time_seconds) as time_seconds
        from power_plays
        inner join events
            on power_plays.game_id = events.game_id
            and power_plays.pp_team_id = events.team_id
            and events.time_seconds > power_plays.start_seconds
            and events.time_seconds <= power_plays.end_seconds
        where events.event_type <> 'faceoff'
        group by power_plays.game_id, power_plays.power_play_number
    ),

    -- Most power plays start with a faceoff, at the very second of the penalty. When there are two at that
    -- second, the last one: the first was before the penalty. team_id is the team that won the faceoff
    faceoffs as (
        select
            power_plays.game_id,
            power_plays.power_play_number,
            case when events.team_id = power_plays.pp_team_id then 1 else 0 end as is_won,
            row_number() over (
                partition by power_plays.game_id, power_plays.power_play_number
                order by
                    events.time_seconds,
                    case when events.time_seconds = power_plays.start_seconds then -events.sort_order else events.sort_order end
            ) as faceoff_number
        from power_plays
        inner join events
            on power_plays.game_id = events.game_id
            and events.time_seconds >= power_plays.start_seconds
            and events.time_seconds < power_plays.end_seconds
        where events.event_type = 'faceoff'
    )

    select
        games.season,
        games.game_date,
        pp_teams.name as pp_team,
        pk_teams.name as pk_team,
        greatest(segments.skaters_home, segments.skaters_away) || ' on '
            || least(segments.skaters_home, segments.skaters_away) as strength,
        -- As a float: a Snowflake decimal would come back as Python Decimal objects
        cast(first_shots.time_seconds - power_plays.start_seconds as float) as first_shot_seconds,
        faceoffs.is_won as first_faceoff_won
    from power_plays
    inner join fct_games_pp_segments as segments
        on power_plays.game_id = segments.game_id
        and power_plays.start_seconds = segments.starting_time_seconds
    inner join fct_games as games
        on power_plays.game_id = games.game_id
    inner join dim_teams as pp_teams
        on power_plays.pp_team_id = pp_teams.team_id
    inner join dim_teams as pk_teams
        on power_plays.pk_team_id = pk_teams.team_id
    left join first_shots
        on power_plays.game_id = first_shots.game_id
        and power_plays.power_play_number = first_shots.power_play_number
    left join faceoffs
        on power_plays.game_id = faceoffs.game_id
        and power_plays.power_play_number = faceoffs.power_play_number
        and faceoffs.faceoff_number = 1
"""


def from_pk(strength):
    """5 on 4 -> 4 on 5: the strength seen from the team killing the penalty."""
    return " on ".join(reversed(strength.split(" on ")))


ONE_PART = {"All": 1}  # for split_bars: whole bars, in the team's colour


def split_bars(rows, part, opacities, x_title, x_format, part_tooltip, total_tooltip, average, average_format):
    """One horizontal bar per team, split in parts: the team's colour for the first one, more and more faded
    for the next ones.
    rows: one row per team and part, already in the order of the teams. PART: the length of the part. TOTAL and
    LABEL: the whole bar and the text at its end, the same on every row of a team.
    part: the column naming the parts. opacities: the one of each part; with a single part, no legend but its
    room stays, so that the bars line up with those of the other charts.
    part_tooltip: over a part of a bar, about this part only. total_tooltip: over the text at the end of the bar,
    and over the bar itself when it has a single part.
    average: the league average, as a dashed line (none if missing). average_format: turns it into its text."""
    team_tooltip = alt.Tooltip("TEAM:N", title="Team")
    total_tooltip = [team_tooltip, *total_tooltip]
    part_tooltip = total_tooltip if len(opacities) == 1 else [team_tooltip, *part_tooltip]
    teams = rows.drop_duplicates("TEAM")
    y = alt.Y(
        "TEAM:N", sort=teams["TEAM"].tolist(), title=None,
        # labelLimit=0: full team names, never cut with "…". labelPadding: room for the logo
        axis=alt.Axis(labelFontSize=14, labelLimit=0, labelPadding=LOGO_SIZE + 8, ticks=False, domain=False),
    )
    has_average = pd.notna(average)
    # The average is the whole league's: it can be past the longest bar of a division. A little room on the
    # right, for the text of the longest bar
    x_end = (max(teams["TOTAL"].max(), average if has_average else 0) or 1) * 1.45
    x_scale = alt.Scale(domain=[0, x_end], nice=False)
    x_axis = alt.Axis(format=x_format)
    if x_format.endswith("%") and teams["TOTAL"].max() <= 1 < x_end:
        x_axis.values = [0, 0.2, 0.4, 0.6, 0.8, 1]  # no mark above 100%

    legend = alt.Legend(title=None, orient="top", symbolType="square", symbolFillColor="#333", symbolStrokeWidth=0)
    if len(opacities) == 1:
        legend.symbolFillColor, legend.labelOpacity = "transparent", 0

    bars = alt.Chart(rows).mark_bar(
        stroke="white", strokeWidth=1, cornerRadius=2,  # a thin gap between the parts of a bar
    ).encode(
        x=alt.X("PART:Q", title=x_title, scale=x_scale, axis=x_axis),
        y=y,
        color=alt.Color("TEAM_COLOR:N", scale=None),
        opacity=alt.Opacity(
            f"{part}:N",
            # ordinal: without it, Vega spreads the opacities between the first two values
            scale=alt.Scale(type="ordinal", domain=list(opacities), range=list(opacities.values())),
            legend=legend,
        ),
        order=alt.Order("STACK_ORDER:Q"),
        tooltip=part_tooltip,
    )
    # Logo left of the bar, between the team name and the bar
    logos = alt.Chart(teams).mark_image(width=LOGO_SIZE, height=LOGO_SIZE, xOffset=-(LOGO_SIZE / 2 + 4)).encode(
        x=alt.datum(0, scale=x_scale), y=y, url="LOGO_URL:N", tooltip=alt.value(None),
    )
    texts = alt.Chart(teams.fillna({"TOTAL": 0})).encode(x=alt.X("TOTAL:Q", scale=x_scale), y=y, text="LABEL:N")
    layers = [bars, logos]
    if has_average:
        line = alt.Chart(pd.DataFrame({"AVERAGE": [average], "TEXT": [f"League average: {average_format(average)}"]})).encode(
            x=alt.X("AVERAGE:Q", scale=x_scale), tooltip=alt.value(None),
        )
        layers += [
            line.mark_rule(strokeDash=[4, 3], strokeWidth=1.5, color=AVERAGE_COLOR),
            line.mark_text(dy=-8, fontSize=12, color=AVERAGE_COLOR).encode(y=alt.value(0), text="TEXT:N"),
            # White around the numbers that the line goes through
            texts.mark_text(align="left", dx=5, fontSize=13, stroke="white", strokeWidth=5),
        ]
    layers.append(texts.mark_text(align="left", dx=5, fontSize=13).encode(tooltip=total_tooltip))
    st.altair_chart(alt.layer(*layers).properties(height=len(teams) * BAR_HEIGHT + AXIS_SPACE), width="stretch")


def special_teams_page(kill):
    """The whole page: the power play of each team, or its penalty kill if kill."""
    side = "PK" if kill else "PP"
    name = "Penalty kill" if kill else "Power play"
    key = "penalty_kill" if kill else "power_play"
    allowed = " allowed" if kill else ""
    no_time = f"no {name.lower()}"
    # The skaters of the team shown come first: 5 on 4 on the power play, 4 on 5 on the penalty kill
    opacities = {from_pk(strength) if kill else strength: opacity for strength, opacity in STRENGTHS.items()}

    # --- Controls ---

    season_rankings, selected_date, group_column, group = ranking_controls()
    season = season_rankings["SEASON"].iloc[0]

    # --- Data: one row per team and strength, 0 when the team never had it ---

    teams = season_rankings[season_rankings["RANKING_DATE"] == selected_date]

    def rows_shown(sql):
        """The rows of the query up to the date, seen from the team on the power play or killing the penalty."""
        rows = run_query(sql)
        rows = rows[(rows["SEASON"] == season) & (rows["GAME_DATE"] <= selected_date)]
        return rows.assign(
            TEAM=rows[f"{side}_TEAM"],
            STRENGTH=rows["STRENGTH"].map(from_pk) if kill else rows["STRENGTH"],
        )

    starts = rows_shown(POWER_PLAY_STARTS_SQL)
    if kill:
        starts["FIRST_FACEOFF_WON"] = 1 - starts["FIRST_FACEOFF_WON"]
    by_strength = ["TEAM", "STRENGTH"]
    totals = rows_shown(POWER_PLAY_SQL).groupby(by_strength)[[
        "SECONDS", "OPPORTUNITIES", "STRETCHES", "GOALS", "EMPTY_NET_GOALS", "SAVED", "MISSED", "BLOCKED",
        "CLOSE_RANGE", "SHORTHANDED_GOALS",
    ]].sum().join(starts.assign(WITHOUT_SHOT=starts["FIRST_SHOT_SECONDS"].isna()).groupby(by_strength).agg(
        POWER_PLAYS=("TEAM", "size"),
        WITHOUT_SHOT=("WITHOUT_SHOT", "sum"),
        FACEOFFS=("FIRST_FACEOFF_WON", "count"),
        FACEOFFS_WON=("FIRST_FACEOFF_WON", "sum"),
    ), how="outer")
    columns = totals.columns.tolist()
    totals = totals.reset_index()

    strengths = teams[["TEAM", "LOGO_URL", "GAMES_PLAYED"]].merge(
        pd.DataFrame({"STRENGTH": list(opacities), "STACK_ORDER": range(len(opacities))}), how="cross",
    ).merge(totals, on=by_strength, how="left")
    strengths[columns] = strengths[columns].astype(float).fillna(0)
    strengths["TEAM_COLOR"] = strengths["TEAM"].map(TEAM_COLORS_MAIN).fillna(TIED_COLOR)

    # The whole league is for the average; the charts only show the teams of the conference or division
    league = strengths
    strengths = strengths[strengths["TEAM"].isin(in_group(teams, group_column, group)["TEAM"])]

    if not strengths["SECONDS"].sum():
        st.info(f"No {name.lower()} yet.")
        st.stop()

    ticked_strengths = checkboxes_with_all(
        st.container(horizontal=True, gap="small"), {strength: strength for strength in opacities}, f"{key}_strength",
    )
    if not ticked_strengths:
        st.info("Tick at least one strength.")
        st.stop()
    if len(ticked_strengths) < len(opacities):
        # Some strengths only: an opportunity is each stretch at one of them, like the NHL's numbers by strength.
        # All of them: the official number, one per penalty
        league, strengths = (rows.assign(OPPORTUNITIES=rows["STRETCHES"]) for rows in (league, strengths))
    strengths = strengths[strengths["STRENGTH"].isin(ticked_strengths)]

    # The totals of the league. An average is the league's total over the league's minutes, opportunities, games...
    # and over the number of teams for a total
    league_games = league.drop_duplicates("TEAM")["GAMES_PLAYED"].astype(float).sum()
    league_teams = league["TEAM"].nunique()
    league = league.loc[league["STRENGTH"].isin(ticked_strengths), columns].sum()

    def ratio(count, out_of):
        return count / out_of if out_of else None

    # The totals of each team, the strengths ticked together, on each of its rows
    by_team = strengths.groupby("TEAM")
    goals = by_team["GOALS"].transform("sum")
    opportunities = by_team["OPPORTUNITIES"].transform("sum")
    seconds = by_team["SECONDS"].transform("sum")
    games_played = strengths["GAMES_PLAYED"].astype(float).clip(lower=1)  # 1: no division by 0 before the first game
    games_label = " (" + strengths["GAMES_PLAYED"].astype(int).astype(str) + " GP)"

    # --- Charts ---

    success_col, volume_col, activity_col = st.columns(3, gap="medium")

    with success_col:
        st.markdown(f"**{name} success**")
        success_names = {
            "goals": f"PP goals{allowed}",
            "percent": "PK% (opportunities killed)" if kill else "PP% (goals per opportunity)",
            "per_minute": f"PP goals{allowed} per {side} minute",
        }
        success = st.selectbox(
            "Success", list(success_names), index=1, format_func=success_names.get,
            label_visibility="collapsed", key=f"{key}_success",
        )
        # Each part is the goals at that strength over the whole team's total: the parts add up to the team's number
        rows, part, success_opacities = strengths, strengths["GOALS"], opacities
        if success == "goals":
            divided_by, label = 1, goals.astype(int).astype(str) + games_label
            x_title, x_format = f"Goals{allowed}", ",.2~f"
            average, average_format = ratio(league["GOALS"], league_teams), "{:.1f}".format
        elif success == "per_minute":
            divided_by = seconds.where(seconds > 0) / 60
            label = [f"{rate:.3f}" if rate == rate else no_time for rate in goals / divided_by]
            x_title, x_format = f"Goals{allowed} per minute", ".2~f"
            average, average_format = ratio(league["GOALS"], league["SECONDS"] / 60), "{:.3f}".format
        else:
            divided_by = opportunities.where(opportunities > 0)
            label = [f"{g / o:.1%} ({g:.0f}/{o:.0f})" if o else "no opportunity" for g, o in zip(goals, opportunities)]
            x_title, x_format = "Goals per opportunity", ".0%"
            average, average_format = ratio(league["GOALS"], league["OPPORTUNITIES"]), "{:.1%}".format
        total = goals / divided_by

        if kill and success == "percent":
            # One bar per team: an opportunity counts at the strength it starts at and a goal at the strength it
            # is scored at, so the opportunities killed can't be split. If a team ever allows more goals than it
            # has opportunities (several goals during one major), no bar
            total = 1 - total
            average = None if average is None else max(1 - average, 0)
            part, divided_by = total.clip(lower=0), 1
            label = [
                "no opportunity" if not o else f"{g:.0f} goals for {o:.0f} opp." if g > o
                else f"{1 - g / o:.1%} ({o - g:.0f}/{o:.0f})"
                for g, o in zip(goals, opportunities)
            ]
            x_title = "Share of the opportunities killed"
            rows, success_opacities = strengths.assign(STRENGTH="All", STACK_ORDER=0), ONE_PART

        # The goals, with what they are divided by
        part_tooltip = [alt.Tooltip("STRENGTH:N", title="Strength"), alt.Tooltip("GOALS:Q", title=f"Goals{allowed}")]
        total_tooltip = [alt.Tooltip("TEAM_GOALS:Q", title=f"Goals{allowed}")]
        if success == "percent":
            part_tooltip.append(alt.Tooltip("OPPORTUNITIES:Q", title="Opportunities"))
            total_tooltip.append(alt.Tooltip("TEAM_OPPORTUNITIES:Q", title="Opportunities"))
        elif success == "per_minute":
            part_tooltip.append(alt.Tooltip("TIME:N", title=f"{name} time"))
            total_tooltip.append(alt.Tooltip("TEAM_TIME:N", title=f"{name} time"))
        else:
            total_tooltip.append(alt.Tooltip("GAMES_PLAYED:Q", title="Games played"))
        rows = rows.assign(
            PART=part / divided_by,
            TOTAL=total.clip(lower=0),
            LABEL=label,
            # Same number as written on the chart (a % has one decimal): fewest opportunities first
            SHOWN=total.round(3),
            TIME=strengths["SECONDS"].map(clock),
            TEAM_GOALS=goals,
            TEAM_OPPORTUNITIES=opportunities,
            TEAM_TIME=seconds.map(clock),
        ).sort_values(
            ["SHOWN", "TEAM_OPPORTUNITIES", "TEAM"], ascending=[kill and success != "percent", True, True],
            na_position="last",
        )
        split_bars(
            rows.drop_duplicates("TEAM") if success_opacities is ONE_PART else rows,
            "STRENGTH", success_opacities, x_title, x_format, part_tooltip, total_tooltip, average, average_format,
        )

    with volume_col:
        st.markdown(f"**{name} volume**")
        volume = st.selectbox(
            "Volume",
            [f"{side} minutes", f"{side} minutes per game", f"{side} opportunities", f"{side} opportunities per game"],
            index=1, label_visibility="collapsed", key=f"{key}_volume",
        )
        per_game = volume.endswith("per game")
        if "minutes" in volume:
            x_title, column, team_totals, unit = "Minutes", "SECONDS", seconds, 60

            def as_text(value):
                return clock(round(value))

            def average_format(value):
                return clock(round(60 * value))
        else:
            x_title, column, team_totals, unit = "Opportunities", "OPPORTUNITIES", opportunities, 1
            as_text = ("{:.2f}" if per_game else "{:.0f}").format
            average_format = ("{:.2f}" if per_game else "{:.1f}").format
        if per_game:
            x_title += " per game"
        divided_by = games_played if per_game else 1
        split_bars(
            strengths.assign(
                PART=strengths[column] / unit / divided_by,
                TOTAL=team_totals / unit / divided_by,
                LABEL=(team_totals / divided_by).map(as_text) + ("" if per_game else games_label),
                PART_LABEL=(strengths[column] / divided_by).map(as_text),
            ).sort_values(["TOTAL", "TEAM"], ascending=[kill, True]),  # the shortest penalty kills first
            "STRENGTH", opacities, x_title, ",.2~f",
            [alt.Tooltip("STRENGTH:N", title="Strength"), alt.Tooltip("PART_LABEL:N", title=x_title)],
            [alt.Tooltip("LABEL:N", title=x_title)],
            ratio(league[column] / unit, league_games if per_game else league_teams), average_format,
        )

    with activity_col:
        metric_names = {
            "all_shots": f"All shots{allowed}",
            "sog": f"SOG{allowed}",
            "close_range": f"Close-range shots{allowed}",
            "shorthanded_goals": "Shorthanded goals scored" if kill else "Shorthanded goals allowed",
            "shooting": "Save % (saves per SOG)" if kill else "Shooting % (goals per SOG)",
            "without_shot": f"{side}s without any shot{allowed} (%)",
            "first_shot": "Seconds before 1st shot (median)",
            "first_faceoff": "First faceoff won (%)",
        }
        # The metrics that are counts, with the columns to add up and the name of each part of the bar. They have
        # a unit; the others are already a % or a median
        counts_of = {
            "all_shots": {"GOALS": "Goals", "SAVED": "Other SOG", "MISSED": "Missed", "BLOCKED": "Blocked"},
            "sog": {"GOALS": "Goals", "SAVED": "Other SOG"},
            "close_range": {"CLOSE_RANGE": "All"},
            "shorthanded_goals": {"SHORTHANDED_GOALS": "All"},
        }
        # The best teams at the top
        if kill:
            lowest_first = ["all_shots", "sog", "close_range"]
        else:
            lowest_first = ["shorthanded_goals", "without_shot", "first_shot"]

        notes = [
            "**All shots**: goals, other shots on goal (SOG), missed and blocked shots",
            "**SOG**: shots on goal, goals included",
            f"**Close-range shots**: goals, SOG and missed shots from {CLOSE_RANGE} feet or less from the net. "
            "Not the blocked ones, whose position is the block's",
            "**Shorthanded goals**: scored by the team killing the penalty",
            f"**{side}s without any shot**, **1st shot**, **first faceoff**: for each {name.lower()}, at the "
            "strength it starts at. Missed and blocked shots count as shots. "
            f"A {name.lower()} interrupted by a 4 on 4 counts as two",
            f"**Seconds before 1st shot**: only the {name.lower()}s with a shot",
            "**Unit**: only for the counts, not for a % or a median",
        ]
        if kill:
            notes.insert(4, "**Save %**: without the goals scored into an empty net")
        st.markdown(f"**{name} activity**", help="\n".join(f"- {note}" for note in notes))

        metric_col, unit_col = st.columns([3, 2], gap="small")
        metric = metric_col.selectbox(
            "Metric", list(metric_names), format_func=metric_names.get,
            label_visibility="collapsed", key=f"{key}_metric",
        )
        units = ["Total", f"Per {side} minute", f"Per {side} opportunity"]
        if metric in counts_of:
            # The unit is kept aside, to find it again after a metric without units
            last_unit = st.session_state.get(f"{key}_last_unit", units[1])
            unit = unit_col.selectbox(
                "Unit", units, index=units.index(last_unit), label_visibility="collapsed", key=f"{key}_unit",
            )
            st.session_state[f"{key}_last_unit"] = unit
        else:
            unit_col.selectbox("Unit", units[:1], disabled=True, label_visibility="collapsed", key=f"{key}_no_unit")

        # The metrics that are a %: what is counted and what it is divided by, for the rows of the teams or the
        # totals of the league, the names of both, the title of the axis, and the text when there is nothing to
        # divide by
        shares = {
            "shooting": (
                lambda data: data["SAVED"], lambda data: data["GOALS"] - data["EMPTY_NET_GOALS"] + data["SAVED"],
                "Saves", "Shots on goal", "Saves per shot on goal", "no shot",
            ) if kill else (
                lambda data: data["GOALS"], lambda data: data["GOALS"] + data["SAVED"],
                "Goals", "Shots on goal", "Goals per shot on goal", "no shot",
            ),
            "without_shot": (
                lambda data: data["WITHOUT_SHOT"], lambda data: data["POWER_PLAYS"],
                f"{name}s without any shot{allowed}", f"{name}s", f"Share of the {name.lower()}s", no_time,
            ),
            "first_faceoff": (
                lambda data: data["FACEOFFS_WON"], lambda data: data["FACEOFFS"],
                "First faceoffs won", "First faceoffs", "Share of the first faceoffs", "no faceoff",
            ),
        }

        # One row per team, the strengths ticked together
        team_columns = ["TEAM", "LOGO_URL", "TEAM_COLOR", "GAMES_PLAYED"]
        rows = strengths.groupby(team_columns)[columns].sum().reset_index().assign(PART_NAME="All", STACK_ORDER=0)
        rows["TIME"] = rows["SECONDS"].map(clock)
        activity_opacities = ONE_PART
        part_tooltip = []  # only for the bars in several parts

        if metric in counts_of:
            # One row per team and part
            parts = counts_of[metric]
            rows = rows.drop(columns="PART_NAME").rename(columns=parts).melt(
                id_vars=[*team_columns, "SECONDS", "TIME", "OPPORTUNITIES"], value_vars=list(parts.values()),
                var_name="PART_NAME", value_name="COUNT",
            )
            rows["STACK_ORDER"] = rows["PART_NAME"].map({part: i for i, part in enumerate(parts.values())})
            counts = rows["COUNT"]
            x_title, decimals = ("Goals", ".3f") if "goals" in metric else ("Shots", ".2f")
            x_format, text, average_format = ".2~f", f"{{rate:{decimals}}}", f"{{:{decimals}}}".format
            if unit == units[0]:
                out_of = pd.Series(1.0, index=rows.index)
                x_format, text, no_text = ",.2~f", "{count:.0f} ({games:.0f} GP)", ""
                divided_by = alt.Tooltip("GAMES_PLAYED:Q", title="Games played")
                league_out_of, average_format = league_teams, "{:.1f}".format
            elif unit == units[1]:
                out_of = rows["SECONDS"] / 60
                x_title, no_text = f"{x_title} per minute", no_time
                divided_by = alt.Tooltip("TIME:N", title=f"{name} time")
                league_out_of = league["SECONDS"] / 60
            else:
                out_of = rows["OPPORTUNITIES"]
                x_title, no_text = f"{x_title} per opportunity", "no opportunity"
                divided_by = alt.Tooltip("OPPORTUNITIES:Q", title="Opportunities")
                league_out_of = league["OPPORTUNITIES"]
            average = ratio(league[list(parts)].sum(), league_out_of)
            total_tooltip = [alt.Tooltip("TEAM_COUNT:Q", title=metric_names[metric]), divided_by]
            if len(parts) > 1:
                activity_opacities = {part: SHOT_TYPES[part] for part in parts.values()}
                part_tooltip = [
                    alt.Tooltip("PART_NAME:N", title="Type"), alt.Tooltip("COUNT:Q", title=f"Shots{allowed}"),
                ]
                if unit != units[0]:
                    part_tooltip.append(alt.Tooltip("PART:Q", title=unit, format=".2f"))
        elif metric == "first_shot":
            ticked_starts = starts[starts["STRENGTH"].isin(ticked_strengths)]
            first_shots = ticked_starts.groupby("TEAM")["FIRST_SHOT_SECONDS"]
            average, average_format = ticked_starts["FIRST_SHOT_SECONDS"].median(), "{:g} s".format
            counts, out_of = rows["TEAM"].map(first_shots.median()), pd.Series(1.0, index=rows.index)
            rows["WITH_SHOT"] = rows["TEAM"].map(first_shots.count()).fillna(0)
            x_title, x_format, text, no_text = "Seconds", "~g", "{rate:g} s", "no shot"
            total_tooltip = [
                alt.Tooltip("LABEL:N", title="Median"), alt.Tooltip("WITH_SHOT:Q", title=f"{name}s with a shot"),
            ]
        else:
            count, divide_by, count_title, out_of_title, x_title, no_text = shares[metric]
            counts, out_of = count(rows), divide_by(rows)
            average, average_format = ratio(count(league), divide_by(league)), "{:.1%}".format
            x_format, text = ".0%", "{rate:.1%} ({count:.0f}/{out_of:.0f})"
            total_tooltip = [alt.Tooltip("COUNT:Q", title=count_title), alt.Tooltip("OUT_OF:Q", title=out_of_title)]

        # Each part over the team's whole total: the parts add up to the team's number
        team_counts = counts.groupby(rows["TEAM"]).transform("sum", min_count=1)
        out_of = out_of.where(out_of > 0)
        rates = team_counts / out_of
        labels = [
            text.format(rate=rate, count=count, out_of=total, games=games) if rate == rate else no_text
            for rate, count, total, games in zip(rates, team_counts, out_of, rows["GAMES_PLAYED"].astype(float))
        ]
        split_bars(
            rows.assign(
                COUNT=counts, TEAM_COUNT=team_counts, OUT_OF=out_of, PART=counts / out_of, TOTAL=rates, LABEL=labels,
            ).sort_values(["TOTAL", "TEAM"], ascending=[metric in lowest_first, True], na_position="last"),
            "PART_NAME", activity_opacities, x_title, x_format, part_tooltip, total_tooltip, average, average_format,
        )
