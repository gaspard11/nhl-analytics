"""Box score of a game: the players who dressed for each team with their stats in the game, from
fct_games_box_score_skaters / _goalies. Forwards, defense and goalies in separate tables, sortable like the
tables of the Player stats page (see sortable_table). One team at a time: the columns don't fit two teams side
by side."""

import streamlit as st

from game_details.labels import POSITION_NAMES
from shared.sortable_table import (
    NUMBER_COLUMN, PERCENT_FORMAT, PLUS_MINUS_FORMAT, SAVE_PCT_FORMAT, TEXT_COLUMN, TOI_FORMAT,
    image_column, sortable_table, stat_column,
)


POSITION_GROUPS = {"Forwards": ["C", "L", "R"], "Defense": ["D"], "Goalies": ["G"]}
BOX_SCORE_ROW_HEIGHT = 44  # pixels, for a readable headshot

# The stats the tables show, as queried in data.BOX_SCORE_SQL. A stat with no row is null: 0 here
SKATER_STATS = [
    "GOALS", "ASSISTS", "PLUS_MINUS", "PENALTY_MINUTES", "TOI_SECONDS", "NUMBER_OF_SHIFTS", "PP_GOALS",
    "SHOTS", "BLOCKED_SHOTS", "HITS", "GIVEAWAYS", "TAKEAWAYS", "FACEOFFS_WON", "FACEOFFS_LOST",
]
GOALIE_STATS = [
    "SAVES", "GOALS_AGAINST", "EV_GOALS_AGAINST", "PP_GOALS_AGAINST", "SH_GOALS_AGAINST", "PS_GOALS_AGAINST",
    "TOI_SECONDS",
]


def box_score_player_columns(group):
    """Number, headshot, name (its header is the position group) and position."""
    return [
        {"field": "SWEATER_NUMBER", "headerName": "#", "headerTooltip": "Sweater number",
         **NUMBER_COLUMN, "sortingOrder": ["asc", "desc"], "sort": "asc", "flex": 0, "width": 60, "minWidth": 60},
        {"field": "HEADSHOT_URL", "headerName": "", **image_column(56, 36)},
        {"field": "PLAYER", "headerName": group, **TEXT_COLUMN, "minWidth": 150},
        {"field": "POSITION_NAME", "headerName": "Pos", "headerTooltip": "Position",
         **TEXT_COLUMN, "flex": 0, "width": 64, "minWidth": 64},
    ]


SKATER_STAT_COLUMNS = [
    stat_column("GOALS", "G", "Goals"),
    stat_column("ASSISTS", "A", "Assists"),
    stat_column("POINTS", "P", "Points: goals + assists"),
    stat_column("PLUS_MINUS", "+/-", "Plus/minus", valueFormatter=PLUS_MINUS_FORMAT),
    stat_column("PENALTY_MINUTES", "PIM", "Penalty minutes"),
    stat_column("TOI_SECONDS", "TOI", "Time on ice, minutes:seconds", valueFormatter=TOI_FORMAT, minWidth=66),
    stat_column("NUMBER_OF_SHIFTS", "SHIFT", "Shifts", minWidth=66),
    stat_column("PP_GOALS", "PPG", "Power play goals"),
    stat_column("SHOTS", "S", "Shots on goal"),
    stat_column("BLOCKED_SHOTS", "BLK", "Shots blocked"),
    stat_column("HITS", "HITS", "Hits", minWidth=62),
    stat_column("GIVEAWAYS", "GV", "Giveaways"),
    stat_column("TAKEAWAYS", "TK", "Takeaways"),
    stat_column(
        "FACEOFF_WIN_PCT", "FOW%", "Faceoff win percentage. Empty for a player who took none",
        valueFormatter=PERCENT_FORMAT, minWidth=70,
    ),
]

GOALIE_STAT_COLUMNS = [
    stat_column("SHOTS_AGAINST", "SA", "Shots against: saves + goals against"),
    stat_column("SAVES", "SV", "Saves"),
    stat_column("GOALS_AGAINST", "GA", "Goals against, shootout and empty net excluded"),
    stat_column("EV_GOALS_AGAINST", "EV GA", "Even strength goals against", minWidth=68),
    stat_column(
        "PP_GOALS_AGAINST", "PP GA", "Power play goals against: scored while the goalie's team was short-handed",
        minWidth=68,
    ),
    stat_column(
        "SH_GOALS_AGAINST", "SH GA", "Short-handed goals against: scored while the goalie's team was on the power play",
        minWidth=68,
    ),
    stat_column("PS_GOALS_AGAINST", "PS GA", "Penalty shot goals against", minWidth=68),
    stat_column("SAVE_PCT", "SV%", "Save percentage: saves / shots against", valueFormatter=SAVE_PCT_FORMAT),
    stat_column("TOI_SECONDS", "TOI", "Time on ice, minutes:seconds", valueFormatter=TOI_FORMAT, minWidth=66),
]


def skater_rows(players):
    stats = players[SKATER_STATS].fillna(0)
    faceoffs = stats["FACEOFFS_WON"] + stats["FACEOFFS_LOST"]
    return players.assign(
        **stats,
        POINTS=stats["GOALS"] + stats["ASSISTS"],
        FACEOFF_WIN_PCT=(stats["FACEOFFS_WON"] / faceoffs).where(faceoffs > 0),  # null: empty cell
    )


def goalie_rows(players):
    # A goalie who dressed but didn't play (the backup) keeps empty cells rather than a line of zeros
    played = players["TOI_SECONDS"].fillna(0) > 0
    stats = players[GOALIE_STATS].fillna(0).where(played, axis=0)
    shots_against = stats["SAVES"] + stats["GOALS_AGAINST"]
    return players.assign(
        **stats,
        SHOTS_AGAINST=shots_against,
        SAVE_PCT=(stats["SAVES"] / shots_against).where(shots_against > 0),
    )


def box_score_log(game, game_players):
    team = st.segmented_control(
        "Team", [game["HOME_TEAM"], game["AWAY_TEAM"]], default=game["HOME_TEAM"], required=True,
        key=f"box_score_team_{game['GAME_ID']}", label_visibility="collapsed",
    )
    team_id = game["HOME_TEAM_ID"] if team == game["HOME_TEAM"] else game["AWAY_TEAM_ID"]
    team_players = game_players[game_players["TEAM_ID"] == team_id]
    if team_players.empty:
        st.info("No player for this team.")
        return
    team_players = team_players.assign(POSITION_NAME=team_players["POSITION"].map(POSITION_NAMES))
    for group, positions in POSITION_GROUPS.items():
        group_players = team_players[team_players["POSITION"].isin(positions)]
        if group_players.empty:
            continue
        if group == "Goalies":
            rows, stat_columns = goalie_rows(group_players), GOALIE_STAT_COLUMNS
        else:
            rows, stat_columns = skater_rows(group_players), SKATER_STAT_COLUMNS
        sortable_table(
            rows,
            box_score_player_columns(group) + stat_columns,
            BOX_SCORE_ROW_HEIGHT,
            key=f"box_score_{game['GAME_ID']}_{team}_{group}",
        )
