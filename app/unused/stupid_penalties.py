"""Stupid penalties page: for a season, the teams ranked by how many "too many men on the ice" and
"puck over the glass" penalties they took. Neither one stops a scoring chance: they give a power play
for nothing."""

import altair as alt
import streamlit as st

from shared.common import TEAM_COLORS_MAIN, TIED_COLOR, run_query, season_picker


# descKey of each penalty -> its name on the chart, in the order of the stacked bar
STUPID_PENALTIES = {
    "too-many-men-on-the-ice": "Too many men on the ice",
    "delaying-game-puck-over-glass": "Puck over the glass",
}
# Both parts of a bar are in the team's colour: plain for the first penalty, faded for the second
PENALTY_OPACITIES = [1, 0.45]
BAR_HEIGHT = 26  # px per team
LOGO_SIZE = 22  # px, between the team name and its bar

# One row per team, season and penalty type. The team of a penalty event is the one that took it
desc_keys = ", ".join(f"'{key}'" for key in STUPID_PENALTIES)
STUPID_PENALTIES_SQL = f"""
    select
        games.season,
        teams.name as team,
        teams.logo_url,
        events.details:descKey::string as desc_key,
        count(*) as penalties
    from fct_games_events as events
    inner join fct_games as games
        on events.game_id = games.game_id
    inner join dim_teams as teams
        on events.team_id = teams.team_id
    where events.event_type = 'penalty'
        and events.details:descKey::string in ({desc_keys})
    group by all
"""


# ---------------------------------------------------------------------------
# Controls
# ---------------------------------------------------------------------------

penalties = run_query(STUPID_PENALTIES_SQL)

season_col, _ = st.columns([2, 5])
selected_season = season_picker(season_col, penalties["SEASON"].unique())


# ---------------------------------------------------------------------------
# Chart: one bar per team, split by penalty type, most penalties at the top
# ---------------------------------------------------------------------------

st.markdown("Hall of shame: stupid penalties")

season_penalties = penalties[penalties["SEASON"] == selected_season].copy()
if season_penalties.empty:
    st.info("No stupid penalty this season so far.")
    st.stop()

season_penalties["PENALTY"] = season_penalties["DESC_KEY"].map(STUPID_PENALTIES)
season_penalties["PENALTIES"] = season_penalties["PENALTIES"].astype(int)
totals = season_penalties.groupby("TEAM")["PENALTIES"].sum()
season_penalties["TOTAL"] = season_penalties["TEAM"].map(totals)
# Most first; ties in alphabetical order
team_order = totals.reset_index().sort_values(["PENALTIES", "TEAM"], ascending=[False, True])["TEAM"].tolist()
# Position in the stack, so that both bars are in the same order as the legend
season_penalties["STACK_ORDER"] = season_penalties["PENALTY"].map({name: i for i, name in enumerate(STUPID_PENALTIES.values())})

season_penalties["TEAM_COLOR"] = season_penalties["TEAM"].map(TEAM_COLORS_MAIN).fillna(TIED_COLOR)
# One row per team, for the logo and the total at the end of the bar
team_totals = season_penalties.drop_duplicates("TEAM")[["TEAM", "LOGO_URL", "TOTAL"]]

y = alt.Y(
    "TEAM:N", sort=team_order, title=None,
    # labelLimit=0: full team names, never cut with "…". labelPadding: room for the logo
    axis=alt.Axis(labelFontSize=14, labelLimit=0, labelPadding=LOGO_SIZE + 8, ticks=False, domain=False),
)
# A little room on the right, for the total of the longest bar
x_scale = alt.Scale(domain=[0, int(totals.max() * 1.1) + 1])

bars = alt.Chart(season_penalties).mark_bar(
    stroke="white", strokeWidth=2, cornerRadius=2,  # a thin gap between the two parts of a bar
).encode(
    x=alt.X("PENALTIES:Q", title="Penalties", scale=x_scale, axis=alt.Axis(tickMinStep=1, format="d")),
    y=y,
    color=alt.Color("TEAM_COLOR:N", scale=None),
    opacity=alt.Opacity(
        "PENALTY:N",
        scale=alt.Scale(domain=list(STUPID_PENALTIES.values()), range=PENALTY_OPACITIES),
        legend=alt.Legend(title=None, orient="top", symbolType="square", symbolFillColor="#555", symbolStrokeWidth=0),
    ),
    order=alt.Order("STACK_ORDER:Q"),
    tooltip=[
        alt.Tooltip("TEAM:N", title="Team"),
        alt.Tooltip("PENALTY:N", title="Penalty"),
        alt.Tooltip("PENALTIES:Q", title="Count"),
        alt.Tooltip("TOTAL:Q", title="Total"),
    ],
)

# Logo left of the bar, between the axis labels and the bars
logos = alt.Chart(team_totals).mark_image(width=LOGO_SIZE, height=LOGO_SIZE, xOffset=-(LOGO_SIZE / 2 + 4)).encode(
    x=alt.datum(0, scale=x_scale),
    y=y,
    url="LOGO_URL:N",
    tooltip=alt.value(None),
)

# Total just after the end of the bar
labels = alt.Chart(team_totals).mark_text(align="left", dx=5, fontSize=13).encode(
    x=alt.X("TOTAL:Q", scale=x_scale),
    y=y,
    text="TOTAL:Q",
    tooltip=alt.value(None),
)

chart = (bars + logos + labels).properties(height=len(team_order) * BAR_HEIGHT)

st.altair_chart(chart, width="stretch")
