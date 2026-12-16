"""Player stats page: skaters or goalies on a chosen date. Clicking a column header sorts the table
by that column, highlights it and recomputes the rank (see sortable_table)."""

import streamlit as st

from shared.common import date_picker, group_picker, in_group, run_query, season_picker, view_picker
from shared.sortable_table import (
    PERCENT_FORMAT, PLUS_MINUS_FORMAT, SAVE_PCT_FORMAT, TEXT_COLUMN, TOI_FORMAT, UNSORTABLE,
    image_column, sortable_table, stat_column, value_format,
)


ROW_HEIGHT = 70  # pixels, twice Streamlit's default, so the headshots are readable

TWO_DECIMALS_FORMAT = value_format("params.value.toFixed(2)")

PLAYER_COLUMN_DEFS = [
    {"field": "RANK", "headerName": "Rank", "type": "numericColumn", "width": 70, **UNSORTABLE,
     "headerTooltip": "Rank on the column the table is sorted by. Tied players share a rank"},
    {"field": "HEADSHOT_URL", "headerName": "", **image_column(80, 56)},
    {"field": "NAME", "headerName": "Name", **TEXT_COLUMN},
    {"field": "LOGO_URL", "headerName": "", **image_column(80, 56)},
    {"field": "TEAM", "headerName": "Team", "headerTooltip": "The player's current team", **TEXT_COLUMN},
]

# The columns of nhl.com's skater summary, this season up to the chosen date
SKATER_COLUMN_DEFS = PLAYER_COLUMN_DEFS + [
    stat_column("GAMES_PLAYED", "GP", "Games played: games with at least one shift"),
    stat_column("GOALS", "G", "Goals, shootout goals excluded"),
    stat_column("ASSISTS", "A", "Assists, first and second"),
    # sorted by points to start with
    stat_column("POINTS", "P", "Points: goals + assists", sort="desc"),
    stat_column(
        "PLUS_MINUS", "+/-",
        "Plus/minus: +1 for each even strength or short handed goal of the team with the skater on the ice, -1 for each one against",
        valueFormatter=PLUS_MINUS_FORMAT,
    ),
    stat_column("PENALTY_MINUTES", "PIM", "Penalty minutes"),
    stat_column("POINTS_PER_GAME", "P/GP", "Points per game played", valueFormatter=TWO_DECIMALS_FORMAT),
    stat_column("EV_GOALS", "EVG", "Even strength goals"),
    stat_column("EV_POINTS", "EVP", "Even strength points: goals + assists"),
    stat_column("PP_GOALS", "PPG", "Power play goals"),
    stat_column("PP_POINTS", "PPP", "Power play points: goals + assists"),
    stat_column("SH_GOALS", "SHG", "Short handed goals"),
    stat_column("SH_POINTS", "SHP", "Short handed points: goals + assists"),
    stat_column("OT_GOALS", "OTG", "Overtime goals, shootout excluded"),
    stat_column(
        "GW_GOALS", "GWG",
        "Game-winning goals: the goal that put the team ahead for good. None in a game decided in a shootout",
    ),
    stat_column("SHOTS", "S", "Shots on goal, shootout excluded"),
    stat_column("SHOOTING_PCT", "S%", "Shooting percentage: goals / shots", valueFormatter=PERCENT_FORMAT),
    stat_column(
        "TOI_PER_GAME", "TOI/GP", "Average time on ice per game, minutes:seconds",
        valueFormatter=TOI_FORMAT, minWidth=72,
    ),
    stat_column(
        "FACEOFF_WIN_PCT", "FOW%",
        "Faceoff win percentage: faceoffs won / faceoffs taken. Empty for a skater who hasn't taken one",
        valueFormatter=PERCENT_FORMAT, minWidth=66,
    ),
]

# The columns of nhl.com's goalie summary, this season up to the chosen date
GOALIE_COLUMN_DEFS = PLAYER_COLUMN_DEFS + [
    stat_column("GAMES_PLAYED", "GP", "Games played: games with at least one shift"),
    stat_column("GAMES_STARTED", "GS", "Games started: in net at the opening faceoff"),
    stat_column(
        "AWARDED_WINS", "W", "Wins: the goalie in net when the team scored the goal that put it ahead for good",
    ),
    stat_column("AWARDED_LOSSES", "L", "Losses in regulation"),
    stat_column("AWARDED_OT_LOSSES", "OT", "Losses in overtime or in a shootout"),
    stat_column("SHOTS_AGAINST", "SA", "Shots against: saves + goals against"),
    stat_column("SAVES", "Svs", "Saves: shots on goal stopped, shootout excluded"),
    stat_column("GOALS_AGAINST", "GA", "Goals against, shootout and empty net goals excluded"),
    stat_column("SAVE_PCT", "SV%", "Save percentage: saves / shots against", valueFormatter=SAVE_PCT_FORMAT),
    # Sorted by GAA to start with, lowest first
    stat_column(
        "GAA", "GAA", "Goals against average: goals against per 60 minutes",
        valueFormatter=TWO_DECIMALS_FORMAT, sortingOrder=["asc", "desc"], sort="asc",
    ),
    stat_column("SHUTOUTS", "SO", "Shutouts: full games without a goal against, shootout excluded"),
    stat_column(
        "TOI_SECONDS", "TOI", "Time on ice this season, minutes:seconds",
        valueFormatter=TOI_FORMAT, minWidth=80,
    ),
    stat_column("GOALS", "G", "Goals scored by the goalie"),
    stat_column("ASSISTS", "A", "Assists of the goalie"),
    stat_column("POINTS", "P", "Points: goals + assists"),
    stat_column("PENALTY_MINUTES", "PIM", "Penalty minutes"),
]


# One row per player and per day. The team is the player's current team (dim_players)
PLAYER_SELECT = """
        stats.ranking_date,
        stats.season,
        players.first_name || ' ' || players.last_name as name,
        players.headshot_url,
        teams.name as team,
        teams.division_name as division,
        teams.conference_name as conference,
        teams.logo_url,
"""
PLAYER_JOINS = """
    inner join nhl_analytics.marts.dim_players as players
        on stats.player_id = players.player_id
    inner join nhl_analytics.marts.dim_teams as teams
        on players.team_id = teams.team_id
"""


def load_skaters():
    return run_query(
        f"""
    select
        {PLAYER_SELECT}
        stats.games_played,
        stats.goals,
        stats.assists,
        stats.points,
        stats.plus_minus,
        stats.penalty_minutes,
        stats.ev_goals,
        stats.ev_points,
        stats.pp_goals,
        stats.pp_points,
        stats.sh_goals,
        stats.sh_points,
        stats.ot_goals,
        stats.gw_goals,
        stats.shots,
        -- ::float: Snowflake decimals would come back as Python Decimal objects, sorted as text
        stats.points_per_game::float                            as points_per_game,
        stats.shooting_pct::float                               as shooting_pct,
        stats.toi_per_game_seconds::float                       as toi_per_game,
        stats.faceoff_win_pct::float                            as faceoff_win_pct
    from nhl_analytics.marts.fct_skater_stats as stats
    {PLAYER_JOINS}
    """
    )


def load_goalies():
    return run_query(
        f"""
    select
        {PLAYER_SELECT}
        stats.games_played,
        stats.games_started,
        stats.awarded_wins,
        stats.awarded_losses,
        stats.awarded_ot_losses,
        stats.toi_seconds,
        stats.shots_against,
        stats.saves,
        stats.goals_against,
        -- ::float: Snowflake decimals would come back as Python Decimal objects, sorted as text
        stats.save_pct::float as save_pct,
        stats.gaa::float as gaa,
        stats.shutouts,
        stats.goals,
        stats.assists,
        stats.points,
        stats.penalty_minutes
    from nhl_analytics.marts.fct_goalie_stats as stats
    {PLAYER_JOINS}
    """
    )


# ---------------------------------------------------------------------------
# Controls
# ---------------------------------------------------------------------------

season_col, date_col, player_type_col, view_col, group_col = st.columns([2, 2, 3, 3, 4], vertical_alignment="bottom")

selected_type = player_type_col.segmented_control("Players", ["Skaters", "Goalies"], default="Skaters") or "Skaters"
# Only the chosen type is queried
if selected_type == "Skaters":
    players, column_defs = load_skaters(), SKATER_COLUMN_DEFS
else:
    players, column_defs = load_goalies(), GOALIE_COLUMN_DEFS

selected_season = season_picker(season_col, players["SEASON"].unique())
season_players = players[players["SEASON"] == selected_season]
available_dates = sorted(season_players["RANKING_DATE"].unique())
selected_date = date_picker(date_col, available_dates, key=f"date_{selected_season}")

group_column, group = group_picker(group_col, season_players, view_picker(view_col))
day_players = in_group(season_players[season_players["RANKING_DATE"] == selected_date], group_column, group)


# ---------------------------------------------------------------------------
# Page
# ---------------------------------------------------------------------------

sortable_table(
    day_players,
    column_defs,
    ROW_HEIGHT,
    # A new table for every choice of players, date and group, so the data is never stale
    key=f"players_{selected_type}_{selected_date}_{group}",
    rank_column=True,
)
