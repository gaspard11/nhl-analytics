"""What the Games page shows under a game when it is opened: puts together the parts of this folder."""

import streamlit as st

from game_details.box_score import box_score_log
from game_details.goal_log import goal_log
from game_details.matrices import linemate_matrices
from game_details.momentum import momentum_help
from game_details.penalty_log import penalty_log
from game_details.play_by_play import pbp_log
from game_details.shift_chart import SHIFT_LABEL_WIDTH, shift_chart, shift_chart_options, shift_team_menu
from game_details.stats import stats_charts
from game_details.timeline import game_timeline


# A fragment: the log menu and the play-by-play filters only rerun this game's details, not the
# whole page
@st.fragment
def game_details(game, game_goals, game_data, open_part):
    """What the buttons of the card open, one at a time: the details (logs, stats) or the shift chart,
    both under the timeline, or the linemate / matchup matrices alone.
    game_data: the game's rows of each query of load_games and load_shifts, None when it has none.
    open_part: "details", "shifts" or "matrices"."""
    if open_part == "matrices":
        st.markdown("#### Linemates & matchups")
        linemate_matrices(game, game_data)
        return

    game_events = game_data["events"]
    header = st.container(horizontal=True, vertical_alignment="center", gap="medium", key=f"timeline_header_{game['GAME_ID']}")
    header.markdown("#### Timeline", width="content")
    # The colouring of the bar, a menu like the logs' below. No title: the menu says what it colours by
    color_by = header.segmented_control(
        "Color by", ["Leading team", "Manpower", "Momentum"], default="Leading team", required=True,
        key=f"timeline_color_{game['GAME_ID']}", label_visibility="collapsed",
    )
    if color_by == "Momentum":
        header.popover("How it works", icon=":material/help:", type="tertiary", width="content").markdown(momentum_help())
    timeline_options = {
        "power_plays": game_data["power_plays"], "game_events": game_events,
        "color_by": color_by, "switchable": True,
    }
    if open_part == "shifts":
        # Two rows of the same columns: the timeline and the shift chart keep the same width and line
        # up, and the checkboxes start next to the shift chart (nothing on the right of the timeline)
        columns = {"spec": [6, 1], "gap": "medium"}
        timeline_col, _ = st.columns(**columns)
        with timeline_col:
            game_timeline(game, game_goals, left_space=SHIFT_LABEL_WIDTH, legend_on_left=True, **timeline_options)
        chart_col, options_col = st.columns(**columns)
        # Read first: the chart depends on them
        with options_col:
            shown_markers, show_power_plays = shift_chart_options(game)
        with chart_col.container(key=f"shift_chart_{game['GAME_ID']}"):
            side = shift_team_menu(game)
            shift_chart(game, game_goals, game_data, side, shown_markers, show_power_plays)
        return

    game_timeline(game, game_goals, **timeline_options)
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
