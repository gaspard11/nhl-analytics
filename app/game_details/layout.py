"""What the Games page shows under a game when it is opened: puts together the parts of this folder."""

import streamlit as st

from game_details.box_score import box_score_log
from game_details.goal_log import goal_log
from game_details.matrices import linemate_matrices
from game_details.penalty_log import penalty_log
from game_details.play_by_play import pbp_log
from game_details.shift_chart import SHIFT_LABEL_WIDTH, shift_chart, shift_chart_options
from game_details.stats import stats_charts
from game_details.timeline import game_timeline


# A fragment: the log menu and the play-by-play filters only rerun this game's details, not the
# whole page
@st.fragment
def game_details(game, game_goals, game_data, open_parts):
    """What the buttons of the card open: the details (timeline, logs, stats), the shift chart and
    the linemate / matchup matrices. The timeline is on top with any: the shift chart goes right
    under it, lined up with it, then the matrices, then the details.
    game_data: the game's rows of each query of load_games and load_shifts, None when it has none.
    open_parts: "details", "shifts" and "matrices", those that are open."""
    game_events = game_data["events"]
    header = st.container(horizontal=True, vertical_alignment="center", gap="medium")
    header.markdown("#### Timeline", width="content")
    # The colouring of the bar, a menu like the logs' below. No title: the menu says what it colours by
    color_by = header.segmented_control(
        "Color by", ["Leading team", "Manpower"], default="Leading team", required=True,
        key=f"timeline_color_{game['GAME_ID']}", label_visibility="collapsed",
    )
    timeline_options = {
        "power_plays": game_data["power_plays"], "game_events": game_events,
        "by_strength": color_by == "Manpower", "switchable": True,
    }
    if "shifts" in open_parts:
        # The timeline and the shift chart in the same column, so they keep the same width and line
        # up; the checkboxes on their right, read first since the chart depends on them
        charts_col, options_col = st.columns([6, 1], gap="medium")
        with options_col:
            shown_markers, show_power_plays = shift_chart_options(game)
        with charts_col:
            game_timeline(game, game_goals, left_space=SHIFT_LABEL_WIDTH, **timeline_options)
            shift_chart(game, game_goals, game_data, shown_markers, show_power_plays)
    else:
        game_timeline(game, game_goals, **timeline_options)
    if "matrices" in open_parts:
        st.markdown("#### Linemates & matchups")
        linemate_matrices(game, game_data)
    if "details" not in open_parts:
        return

    # The game's logs on the left (70%), its team stats always on the right (30%)
    log_col, stats_col = st.columns([7, 3], gap="large")
    with log_col:
        # The menu to switch log, on the left. No title: the menu shows which log is open
        log = st.segmented_control(
            "Log", ["Goals summary", "Penalties summary", "Play-by-play", "Box score"], default="Goals summary", required=True,
            key=f"log_{game['GAME_ID']}", label_visibility="collapsed",
        )
        if log == "Goals summary":
            goal_log(game_goals)
        elif log == "Box score":
            if game_data["box_score"] is None:
                st.info("No box score for this game yet.")
            else:
                box_score_log(game, game_data["box_score"])
        elif game_events is None:
            st.info("No play-by-play for this game yet.")
        elif log == "Penalties summary":
            penalty_log(game, game_events, game_data["power_plays"])
        else:
            pbp_log(game, game_events)
    with stats_col:
        st.markdown("#### Stats")
        if game_data["stats"] is None:
            st.info("No stats for this game yet.")
        else:
            stats_charts(game, game_data["stats"])
