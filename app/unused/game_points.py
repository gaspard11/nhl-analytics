"""Points of the players in a game: one bar per player (goals, then assists in a lighter shade), headshot at the
end. Was part of the game details; not shown for now."""

import altair as alt
import pandas as pd
import streamlit as st

from shared.common import game_colors


HEADSHOT_SIZE = 50  # pixels
POINTS_ROW_HEIGHT = HEADSHOT_SIZE + 10  # pixels per player


def player_points(game_goals):
    """One row per player, team and type (Goals / Assists), with the amount."""
    involvements = pd.concat([
        pd.DataFrame({"player_name": game_goals["SCORER"], "headshot_url": game_goals["SCORER_HEADSHOT"], "type": "Goals", "team": game_goals["SCORING_TEAM"]}),
        pd.DataFrame({"player_name": game_goals["ASSIST1"], "headshot_url": game_goals["ASSIST1_HEADSHOT"], "type": "Assists", "team": game_goals["SCORING_TEAM"]}),
        pd.DataFrame({"player_name": game_goals["ASSIST2"], "headshot_url": game_goals["ASSIST2_HEADSHOT"], "type": "Assists", "team": game_goals["SCORING_TEAM"]}),
    ]).dropna(subset=["player_name"])  # no row for the missing assists of a goal
    return (
        involvements
        .groupby(["player_name", "headshot_url", "type", "team"], as_index=False)
        .size()
        .rename(columns={"size": "amount"})
    )


def points_chart(points, home_team, away_team):
    # Most points first, then most goals. Sorted here as a list because the headshot layer only has
    # the total, not the amount per type, so Altair couldn't sort both layers the same way
    totals = (
        points
        .assign(goals=points["amount"].where(points["type"] == "Goals", 0))
        .groupby("player_name")[["amount", "goals"]].sum()
    )
    player_order = totals.sort_values(["amount", "goals"], ascending=False).index.tolist()

    bars = alt.Chart(points).mark_bar().encode(
        y=alt.Y("player_name:N", title=None, sort=player_order),
        x=alt.X("amount:Q", title=None, axis=alt.Axis(format="d", tickMinStep=1)),
        color=alt.Color(
            "team:N",
            scale=alt.Scale(domain=[home_team, away_team], range=list(game_colors(home_team, away_team))),
            legend=None,
        ),
        opacity=alt.Opacity("type:N", scale=alt.Scale(domain=["Goals", "Assists"], range=[1, 0.45]), legend=None),
        order=alt.Order("type:N", sort="descending"),  # goals first, then assists
        tooltip=[
            alt.Tooltip("headshot_url:N", title="image"),
            alt.Tooltip("player_name:N", title="Player"),
            alt.Tooltip("type:N", title="Type"),
            alt.Tooltip("amount:Q", title="Amount"),
        ],
    )

    # One headshot per player at the end of the bar, shifted by half its width to sit after it
    headshots = alt.Chart(points).transform_aggregate(
        total="sum(amount)", groupby=["player_name", "headshot_url"]
    ).mark_image(
        width=HEADSHOT_SIZE, height=HEADSHOT_SIZE, xOffset=HEADSHOT_SIZE / 2 + 2
    ).encode(
        y=alt.Y("player_name:N", sort=player_order),
        x="total:Q",
        url="headshot_url:N",
        tooltip=[
            alt.Tooltip("headshot_url:N", title="image"),
            alt.Tooltip("player_name:N", title="Player"),
            alt.Tooltip("total:Q", title="Points"),
        ],
    )

    st.altair_chart(
        (bars + headshots).properties(
            height=len(player_order) * POINTS_ROW_HEIGHT,
            padding={"top": 5, "left": 5, "right": HEADSHOT_SIZE + 5, "bottom": 5},  # room for the last headshot
        ),
        width="stretch",
    )
