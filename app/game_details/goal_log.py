"""Goal log of a game: goal by goal, grouped by period."""

import streamlit as st

from game_details.labels import PERIOD_NAMES


LOG_LOGO_WIDTH = 44  # pixels
LOG_HEADSHOT_WIDTH = 44  # pixels


def goal_log(game_goals):
    if game_goals.empty:
        st.info("No goals in this game.")
        return
    for period, period_goals in game_goals.sort_values("ELAPSED").groupby("PERIOD_NUMBER"):
        st.markdown(f"**{PERIOD_NAMES.get(period, f'Period {period}')}" + (" period**" if period <= 3 else "**"))
        for _, goal in period_goals.iterrows():
            logo_col, headshot_col, names_col, score_col, time_col, type_col = st.columns(
                [0.6, 0.7, 4, 1.2, 1, 3], vertical_alignment="center", gap="small"
            )
            logo_col.image(goal["SCORING_TEAM_LOGO"], width=LOG_LOGO_WIDTH)
            headshot_col.image(goal["SCORER_HEADSHOT"], width=LOG_HEADSHOT_WIDTH)
            names_col.markdown(f"**{goal['SCORER']}**  \n:gray[<small>{goal['ASSISTS']}</small>]", unsafe_allow_html=True)
            # Score after the goal, the scoring team's number in bold
            home_score, away_score = goal["HOME_SCORE"], goal["AWAY_SCORE"]
            score_col.markdown(
                f"**{home_score}** - {away_score}" if goal["SCORING_TEAM_SIDE"] == "HOME"
                else f"{home_score} - **{away_score}**"
            )
            time_col.markdown(f":gray[{goal['TIME_IN_PERIOD']}]")
            type_col.badge(goal["GOAL_TYPE"], color="blue")
