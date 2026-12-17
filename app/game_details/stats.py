"""Team stats of a game: the two teams face to face, one bar per stat."""

import altair as alt
import pandas as pd
import streamlit as st

from shared.common import game_colors


# Sizes of the game stats chart, in pixels
STAT_ROW_HEIGHT = 44  # a line of text and its bar
STAT_BAR_HEIGHT = 10
STAT_LOGO_WIDTH = 48
STAT_LINE_OFFSET = 9  # from the middle of a row, up to the text and down to the bar


STAT_NAMES = [
    "Shots On Goal", "Faceoffs", "Power Play %", "Penalty Minutes", "Hits", "Blocked Shots", "Giveaways", "Takeaways",
]


def stats_charts(game, game_stats):
    """The logo and name of each team, then one row per stat: a line with the away value on the left,
    the name of the stat in the middle and the home value on the right, above a bar split by each
    team's share of the stat (away on the left, as in the score row: away @ home). Both teams at 0
    are shown as an even split."""
    home_team, away_team = game["HOME_TEAM"], game["AWAY_TEAM"]
    away_col, home_col = st.columns(2)
    away_side = away_col.container(horizontal=True, horizontal_alignment="left", vertical_alignment="center", gap="small")
    away_side.image(game["AWAY_TEAM_LOGO"], width=STAT_LOGO_WIDTH)
    away_side.markdown(f"**{away_team}**", width="content")
    home_side = home_col.container(horizontal=True, horizontal_alignment="right", vertical_alignment="center", gap="small")
    home_side.markdown(f"**{home_team}**", width="content")
    home_side.image(game["HOME_TEAM_LOGO"], width=STAT_LOGO_WIDTH)

    values = game_stats.set_index(["TEAM_ID", "STAT_NAME"])["STAT_VALUE"].to_dict()

    def value(side, stat):
        return values.get((game[f"{side}_TEAM_ID"], stat), 0)

    def label(side, stat, share, total):
        if stat == "Faceoffs":  # share won, then the count: 47% (27/57)
            return f"{share:.0%} ({value(side, stat):.0f}/{total:.0f})"
        if stat == "Power Play %":
            goals, opportunities = value(side, "Power Play Goals"), value(side, "Power Play Opportunities")
            return f"{value(side, stat):.0%} ({goals:.0f}/{opportunities:.0f})"
        return f"{value(side, stat):.0f}"

    bars, lines = [], []
    for stat in STAT_NAMES:
        total = value("HOME", stat) + value("AWAY", stat)
        home_share = value("HOME", stat) / total if total > 0 else 0.5
        bars += [
            {"category": stat, "part": away_team, "side": 0, "value": 1 - home_share},
            {"category": stat, "part": home_team, "side": 1, "value": home_share},
        ]
        lines.append({
            "category": stat,
            "home_label": label("HOME", stat, home_share, total),
            "away_label": label("AWAY", stat, 1 - home_share, total),
        })

    y = alt.Y("category:N", sort=None, axis=None)
    bar = alt.Chart(pd.DataFrame(bars)).mark_bar(size=STAT_BAR_HEIGHT, yOffset=STAT_LINE_OFFSET).encode(
        x=alt.X("value:Q", stack="zero", scale=alt.Scale(domain=[0, 1], nice=False), axis=None),
        y=y,
        color=alt.Color(
            "part:N",
            scale=alt.Scale(domain=[home_team, away_team], range=list(game_colors(home_team, away_team))),
            legend=None,
        ),
        order=alt.Order("side:Q"),  # away on the left, under its value
        tooltip=alt.value(None),
    )

    # The three texts of the line above each bar, at the two ends of the bar and in its middle
    line = alt.Chart(pd.DataFrame(lines)).encode(y=y, tooltip=alt.value(None))
    away_values = line.mark_text(align="left", dy=-STAT_LINE_OFFSET, fontWeight="bold").encode(x=alt.datum(0), text="away_label:N")
    stat_titles = line.mark_text(align="center", dy=-STAT_LINE_OFFSET).encode(x=alt.datum(0.5), text="category:N")
    home_values = line.mark_text(align="right", dy=-STAT_LINE_OFFSET, fontWeight="bold").encode(x=alt.datum(1), text="home_label:N")

    st.altair_chart(
        (bar + away_values + stat_titles + home_values)
        .properties(height=len(lines) * STAT_ROW_HEIGHT)
        .configure_view(stroke=None),
        width="stretch",
    )
