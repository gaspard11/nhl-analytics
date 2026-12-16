"""The data of the Games page: its queries, and their results by game id, kept until the next refresh.
The goals, events, box scores and stats of every game are loaded once a day (load_goals, load_games); the
shifts, power plays, linemates and matchups only for the days shown (load_shifts)."""

import streamlit as st

from game_details.labels import NET_LABELS, PERIOD_NAMES, STRENGTH_LABELS, elapsed_seconds
from shared.common import CLOSE_SHOT_SQL, fetch_query


# The stretches of the timeline come along as one JSON column, repeated on each goal like the other
# columns of the game, which saves a query of their own
GOALS_SQL = """
    with leading_segments as (
        select
            game_id,
            to_json(
                array_agg(object_construct('STATE', state, 'START', start_s, 'END', end_s))
                    within group (order by start_s, end_s)
            ) as leading_segments
        from nhl_analytics.marts.fct_games_leading_segments
        group by game_id
    )

    select
        games.game_id,
        games.game_date,
        games.season,
        games.last_period_type,
        home_teams.name as home_team,
        away_teams.name as away_team,
        games.home_team_id,
        games.away_team_id,
        home_teams.logo_url as home_team_logo,
        away_teams.logo_url as away_team_logo,
        home_teams.abbreviation as home_team_abbreviation,
        away_teams.abbreviation as away_team_abbreviation,
        games.home_team_score as home_team_final_score,
        games.away_team_score as away_team_final_score,
        scorers.first_name || ' ' || scorers.last_name || coalesce(' #' || scorer_rosters.sweater_number, '') as scorer,
        assist1.first_name || ' ' || assist1.last_name || coalesce(' #' || assist1_rosters.sweater_number, '') as assist1,
        assist2.first_name || ' ' || assist2.last_name || coalesce(' #' || assist2_rosters.sweater_number, '') as assist2,
        scorers.headshot_url as scorer_headshot,
        assist1.headshot_url as assist1_headshot,
        assist2.headshot_url as assist2_headshot,
        goals.home_score,
        goals.away_score,
        goals.team_id as scoring_team_id,
        goals.period_number,
        goals.time_in_period,
        goals.strength_situation,
        goals.net_situation,
        goals.strength,
        leading_segments.leading_segments
    from nhl_analytics.marts.fct_games as games
    inner join nhl_analytics.marts.dim_teams as home_teams
        on games.home_team_id = home_teams.team_id
    inner join nhl_analytics.marts.dim_teams as away_teams
        on games.away_team_id = away_teams.team_id
    inner join leading_segments
        on games.game_id = leading_segments.game_id
    -- Left joins: a game without a goal (0-0 until a shootout) keeps one row, its goal columns empty
    left join nhl_analytics.marts.fct_goals as goals
        on games.game_id = goals.game_id
    left join nhl_analytics.marts.dim_players as scorers
        on goals.scoring_player_id = scorers.player_id
    left join nhl_analytics.marts.dim_players as assist1
        on goals.assist1_player_id = assist1.player_id
    left join nhl_analytics.marts.dim_players as assist2
        on goals.assist2_player_id = assist2.player_id
    -- Sweater numbers worn in this game, shown next to the names
    left join nhl_analytics.marts.fct_game_rosters as scorer_rosters
        on goals.game_id = scorer_rosters.game_id and goals.scoring_player_id = scorer_rosters.player_id
    left join nhl_analytics.marts.fct_game_rosters as assist1_rosters
        on goals.game_id = assist1_rosters.game_id and goals.assist1_player_id = assist1_rosters.player_id
    left join nhl_analytics.marts.fct_game_rosters as assist2_rosters
        on goals.game_id = assist2_rosters.game_id and goals.assist2_player_id = assist2_rosters.player_id
    order by games.game_date, games.game_id, goals.period_number, goals.time_in_period
"""


def goal_label(strength_situation, net_situation, strength):
    """Label shown for a goal, e.g. "⚡ Power play · 5 on 4" or "⚡ Power play · 🥅 Empty net · 5 on 5". A
    penalty shot has no skaters, and "Even strength" isn't worth saying next to an empty net."""
    if strength_situation == "PS":
        return STRENGTH_LABELS["PS"]
    net_label = NET_LABELS.get(net_situation)
    if net_label and strength_situation == "EV":
        return f"{net_label} · {strength}"
    labels = [STRENGTH_LABELS[strength_situation], net_label, strength]
    return " · ".join(label for label in labels if label)


def prepare_goals(goals):
    """Adds the columns used by the game details. Done once a day for every goal, not game by game."""
    goals = goals.assign(
        PERIOD_NUMBER=goals["PERIOD_NUMBER"].astype(int),  # Snowflake returns a small int type
        # Floats, because of the empty row of the games without a goal
        HOME_SCORE=goals["HOME_SCORE"].astype(int),
        AWAY_SCORE=goals["AWAY_SCORE"].astype(int),
    )
    is_home_goal = goals["SCORING_TEAM_ID"] == goals["HOME_TEAM_ID"]
    return goals.assign(
        ELAPSED=elapsed_seconds(goals["PERIOD_NUMBER"], goals["TIME_IN_PERIOD"]),
        SCORING_TEAM_SIDE=is_home_goal.map({True: "HOME", False: "AWAY"}),
        SCORING_TEAM=goals["HOME_TEAM"].where(is_home_goal, goals["AWAY_TEAM"]),
        SCORING_TEAM_LOGO=goals["HOME_TEAM_LOGO"].where(is_home_goal, goals["AWAY_TEAM_LOGO"]),
        GOAL_TYPE=[
            goal_label(*situations)
            for situations in zip(goals["STRENGTH_SITUATION"], goals["NET_SITUATION"], goals["STRENGTH"])
        ],
        GOAL_TIME=goals["PERIOD_NUMBER"].map(PERIOD_NAMES) + " period · " + goals["TIME_IN_PERIOD"],
        ASSISTS=goals[["ASSIST1", "ASSIST2"]].apply(lambda names: ", ".join(names.dropna()) or "Unassisted", axis=1),
        SCORE=goals["HOME_TEAM"] + " " + goals["HOME_SCORE"].astype(str)
            + " - " + goals["AWAY_SCORE"].astype(str) + " " + goals["AWAY_TEAM"],
    )


def by_game(rows):
    """{game id: its rows}."""
    return dict(tuple(rows.groupby("GAME_ID")))


@st.cache_resource(max_entries=1, show_spinner="Loading data...")
def load_goals(version):
    """One row per game, the goals of each game by game id, and an empty goals table for the games
    without a goal. `version` is unused in the body: a new day is a new cache entry (see
    data_version), so Snowflake is only queried once a day. cache_resource doesn't copy the data on
    every rerun like cache_data, but every user shares the same objects, so they must never be
    modified."""
    rows = fetch_query(GOALS_SQL)
    goals = prepare_goals(rows.dropna(subset=["TIME_IN_PERIOD"]))
    return rows.drop_duplicates(subset=["GAME_ID"]), by_game(goals), goals.iloc[:0]


EVENTS_SQL = f"""
    select
        games.game_id,
        games.home_team_id,
        home_teams.logo_url as home_team_logo,
        away_teams.logo_url as away_team_logo,
        events.team_id as event_team_id,
        events.event_type,
        player1.first_name || ' ' || player1.last_name || coalesce(' #' || player1_rosters.sweater_number, '') as player_1,
        player2.first_name || ' ' || player2.last_name || coalesce(' #' || player2_rosters.sweater_number, '') as player_2,
        player3.first_name || ' ' || player3.last_name || coalesce(' #' || player3_rosters.sweater_number, '') as player_3,
        goalie.first_name || ' ' || goalie.last_name || coalesce(' #' || goalie_rosters.sweater_number, '') as goalie,
        player1.headshot_url as player1_headshot,
        player2.headshot_url as player2_headshot,
        player3.headshot_url as player3_headshot,
        events.home_score,
        events.away_score,
        events.period_number,
        events.time_in_period,
        events.zone_code,
        coalesce({CLOSE_SHOT_SQL}, false) as is_close,
        events.strength_situation,
        events.net_situation,
        events.empty_net_team_id,
        events.strength_adv_team,
        events.details,
        events.man_adv_team_id,
        events.player_1_id,
        events.player_2_id,
        events.player_3_id,
        events.goalie_in_net_id
    from nhl_analytics.marts.fct_games as games
    inner join nhl_analytics.marts.dim_teams as home_teams
        on games.home_team_id = home_teams.team_id
    inner join nhl_analytics.marts.dim_teams as away_teams
        on games.away_team_id = away_teams.team_id
    inner join nhl_analytics.marts.fct_games_events as events
        on games.game_id = events.game_id
    left join nhl_analytics.marts.dim_players as player1
        on events.player_1_id = player1.player_id
    left join nhl_analytics.marts.dim_players as player2
        on events.player_2_id = player2.player_id
    left join nhl_analytics.marts.dim_players as player3
        on events.player_3_id = player3.player_id
    left join nhl_analytics.marts.dim_players as goalie
        on events.goalie_in_net_id = goalie.player_id
    -- Sweater numbers worn in this game, shown next to the names
    left join nhl_analytics.marts.fct_game_rosters as player1_rosters
        on events.game_id = player1_rosters.game_id and events.player_1_id = player1_rosters.player_id
    left join nhl_analytics.marts.fct_game_rosters as player2_rosters
        on events.game_id = player2_rosters.game_id and events.player_2_id = player2_rosters.player_id
    left join nhl_analytics.marts.fct_game_rosters as player3_rosters
        on events.game_id = player3_rosters.game_id and events.player_3_id = player3_rosters.player_id
    left join nhl_analytics.marts.fct_game_rosters as goalie_rosters
        on events.game_id = goalie_rosters.game_id and events.goalie_in_net_id = goalie_rosters.player_id
    order by games.game_date, games.game_id, events.period_number, events.time_in_period, events.sort_order
"""

# Box score: one row per player who dressed, per game, with the sweater number they wore in that
# game (its own column, so not added to the name like in the goals and events) and their stats.
# The two box score marts are long (one row per stat): pivoted here, one column per stat. A stat
# with no row is null: the app shows it as 0. Left join: a player with no stat at all still shows
BOX_SCORE_SQL = """
    with stats as (
        select game_id, player_id, stat_name, stat_value from nhl_analytics.marts.fct_games_box_score_skaters
        union all
        select game_id, player_id, stat_name, stat_value from nhl_analytics.marts.fct_games_box_score_goalies
    ),

    pivoted as (
        select
            game_id,
            player_id,
            sum(iff(stat_name = 'goals', stat_value, null))             as goals,
            sum(iff(stat_name = 'assists', stat_value, null))           as assists,
            sum(iff(stat_name = 'plus_minus', stat_value, null))        as plus_minus,
            sum(iff(stat_name = 'penalty_minutes', stat_value, null))   as penalty_minutes,
            sum(iff(stat_name = 'pp_goals', stat_value, null))          as pp_goals,
            sum(iff(stat_name = 'shots', stat_value, null))             as shots,
            sum(iff(stat_name = 'hits', stat_value, null))              as hits,
            sum(iff(stat_name = 'blocked-shots', stat_value, null))     as blocked_shots,
            sum(iff(stat_name = 'giveaways', stat_value, null))         as giveaways,
            sum(iff(stat_name = 'takeaways', stat_value, null))         as takeaways,
            sum(iff(stat_name = 'faceoffs_won', stat_value, null))      as faceoffs_won,
            sum(iff(stat_name = 'faceoffs_lost', stat_value, null))     as faceoffs_lost,
            sum(iff(stat_name = 'number_of_shifts', stat_value, null))  as number_of_shifts,
            sum(iff(stat_name = 'toi_seconds', stat_value, null))       as toi_seconds,
            sum(iff(stat_name = 'saves', stat_value, null))             as saves,
            sum(iff(stat_name = 'goals_against', stat_value, null))     as goals_against,
            sum(iff(stat_name = 'ev_goal_against', stat_value, null))   as ev_goals_against,
            sum(iff(stat_name = 'pp_goal_against', stat_value, null))   as pp_goals_against,
            sum(iff(stat_name = 'sh_goal_against', stat_value, null))   as sh_goals_against,
            sum(iff(stat_name = 'ps_goal_against', stat_value, null))   as ps_goals_against
        from stats
        group by game_id, player_id
    )

    select
        rosters.game_id,
        rosters.team_id,
        rosters.position,
        players.first_name || ' ' || players.last_name as player,
        rosters.sweater_number,
        players.headshot_url,
        pivoted.* exclude (game_id, player_id)
    from nhl_analytics.marts.fct_game_rosters as rosters
    inner join nhl_analytics.marts.dim_players as players
        on rosters.player_id = players.player_id
    left join pivoted
        on rosters.game_id = pivoted.game_id
       and rosters.player_id = pivoted.player_id
"""

STATS_SQL = """
    select
        stats.game_id,
        stats.team_id,
        stats.stat_name,
        stats.stat_value
    from nhl_analytics.marts.fct_games_stats as stats
"""

# Shifts of the games of a date range, with the sweater number and position each player had in that
# game. Only the days shown are loaded (see load_shifts): every shift of the season would be too many
SHIFTS_SQL = """
    select
        shifts.game_id,
        shifts.player_id,
        shifts.team_id,
        shifts.shift_number,
        shifts.period,
        shifts.start_time,
        shifts.end_time,
        shifts.duration,
        rosters.position,
        rosters.sweater_number,
        players.first_name || ' ' || players.last_name as player
    from nhl_analytics.marts.fct_games_shifts as shifts
    inner join nhl_analytics.marts.fct_games as games
        on shifts.game_id = games.game_id
    inner join nhl_analytics.marts.fct_game_rosters as rosters
        on shifts.game_id = rosters.game_id
       and shifts.player_id = rosters.player_id
    inner join nhl_analytics.marts.dim_players as players
        on shifts.player_id = players.player_id
    where games.game_date between '{first_date}' and '{last_date}'
      and shifts.period <= 4
"""


# Power plays of the games of a date range: the uneven segments of fct_games_pp_segments (a team
# with more skaters), and the 4 on 4 and 3 on 3 ones, shown on top of the shift chart. Same days as
# the shifts
PP_SEGMENTS_SQL = """
    select
        segments.game_id,
        segments.pp_team_id,
        segments.strength,
        segments.starting_time_seconds,
        segments.ending_time_seconds,
        segments.start_period,
        segments.start_time_in_period,
        segments.end_period,
        segments.end_time_in_period
    from nhl_analytics.marts.fct_games_pp_segments as segments
    inner join nhl_analytics.marts.fct_games as games
        on segments.game_id = games.game_id
    where games.game_date between '{first_date}' and '{last_date}'
      and (segments.pp_team_id is not null or segments.strength in ('4v4', '3v3'))
"""


# Time on ice together per pair of skaters, period (4: all the overtime) and situation (even, pp home,
# pp away), filtered on the page: teammates (fct_games_skater_linemates) and opponents
# (fct_games_skater_matchups, turned home player / away player). Same days as the shifts
LINEMATES_SQL = """
    select
        linemates.game_id,
        linemates.team_id,
        linemates.player_1_id,
        linemates.player_2_id,
        least(linemates.period, 4) as period,
        linemates.situation,
        sum(linemates.toi_seconds) as toi_seconds
    from nhl_analytics.marts.fct_games_skater_linemates as linemates
    inner join nhl_analytics.marts.fct_games as games
        on linemates.game_id = games.game_id
    where games.game_date between '{first_date}' and '{last_date}'
    group by all
"""

MATCHUPS_SQL = """
    select
        matchups.game_id,
        iff(matchups.player_1_team_id = games.home_team_id, matchups.player_1_id, matchups.player_2_id) as home_player_id,
        iff(matchups.player_1_team_id = games.home_team_id, matchups.player_2_id, matchups.player_1_id) as away_player_id,
        least(matchups.period, 4) as period,
        matchups.situation,
        sum(matchups.toi_seconds) as toi_seconds
    from nhl_analytics.marts.fct_games_skater_matchups as matchups
    inner join nhl_analytics.marts.fct_games as games
        on matchups.game_id = games.game_id
    where games.game_date between '{first_date}' and '{last_date}'
    group by all
"""


def team_logo(events, team_id):
    """Logo of the team in team_id on each event, None when the event has no team (e.g. a whistle)."""
    logos = events["HOME_TEAM_LOGO"].where(team_id == events["HOME_TEAM_ID"], events["AWAY_TEAM_LOGO"])
    return logos.where(team_id.notna(), None)


def prepare_events(events):
    """Adds the columns used by the play-by-play log. Done once a day for every event, not game by game."""
    events = events.assign(PERIOD_NUMBER=events["PERIOD_NUMBER"].astype(int))  # Snowflake returns a small int type
    return events.assign(
        ELAPSED=elapsed_seconds(events["PERIOD_NUMBER"], events["TIME_IN_PERIOD"]),
        EVENT_TEAM_SIDE=(events["EVENT_TEAM_ID"] == events["HOME_TEAM_ID"]).map({True: "HOME", False: "AWAY"}),
        EVENT_TEAM_LOGO=team_logo(events, events["EVENT_TEAM_ID"]),
        MAN_ADV_LOGO=team_logo(events, events["MAN_ADV_TEAM_ID"]),
        EMPTY_NET_LOGO=team_logo(events, events["EMPTY_NET_TEAM_ID"]),
    )


@st.cache_resource(max_entries=1, show_spinner="Loading data...")
def load_games(version):
    """The events, box scores and stats, each by game id. Cached like load_goals: never modified."""
    return {
        "events": by_game(prepare_events(fetch_query(EVENTS_SQL))),
        "box_score": by_game(fetch_query(BOX_SCORE_SQL)),
        "stats": by_game(fetch_query(STATS_SQL)),
    }


@st.cache_resource(max_entries=3, show_spinner="Loading shifts...")
def load_shifts(first_date, last_date, version):
    """The shifts, power plays, linemates and matchups, each by game id, of the games from first_date to
    last_date only: the days shown on the page. Load more asks for a longer range, so new queries.
    Cached like load_goals: never modified."""
    queries = {
        "shifts": SHIFTS_SQL, "power_plays": PP_SEGMENTS_SQL, "linemates": LINEMATES_SQL, "matchups": MATCHUPS_SQL,
    }
    return {
        name: by_game(fetch_query(sql.format(first_date=first_date, last_date=last_date)))
        for name, sql in queries.items()
    }
