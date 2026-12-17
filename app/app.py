"""NHL app. Run with `streamlit run app.py` from app/.

- tabs/: the pages, one file each
- game_details/: what the Games page shows when a game is opened, one file per part (timeline, shift chart,
  matrices, logs, box score, stats), put together by layout.py
- shared/: what several pages use (team colours, Snowflake access, season and date controls in common.py)
- unused/: pages and charts not shown for now
"""

import streamlit as st

# Set once here for every page: wide layout, so the charts use the whole width
st.set_page_config(page_title="NHL", layout="wide")

# The page starts just under the menu, instead of Streamlit's large empty space at the top
st.html("""<style>
[data-testid="stMainBlockContainer"] { padding-top: 4rem; }
</style>""")

pages = [
    st.Page("tabs/games.py", title="Games", icon=":material/sports_hockey:", default=True),
    st.Page("tabs/standings.py", title="Standings", icon=":material/format_list_numbered:"),
    st.Page("tabs/evolution.py", title="Evolution", icon=":material/show_chart:"),
    st.Page("tabs/player_stats.py", title="Player stats", icon=":material/badge:"),
    st.Page("tabs/lead_retention.py", title="Lead retention", icon=":material/shield:"),
    st.Page("tabs/power_play.py", title="Power Play", icon=":material/bolt:"),
    st.Page("tabs/penalty_kill.py", title="Penalty Kill", icon=":material/block:"),
    # Hidden for now, to finish later
    # st.Page("unused/manpower.py", title="Manpower", icon=":material/groups:"),
    # st.Page("unused/stupid_penalties.py", title="Stupid penalties", icon=":material/sentiment_dissatisfied:"),
]
st.navigation(pages, position="top").run()
