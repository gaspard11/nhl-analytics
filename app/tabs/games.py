"""Games page: the last days of games up to a chosen date, newest first, with a button to load older
ones. Opening a game shows its timeline, its goals, play-by-play or box score, and its stats
(see the game_details folder)."""

from datetime import timedelta

import streamlit as st

from game_details.data import load_games, load_goals, load_shifts
from game_details.layout import game_details
from game_details.styles import GAME_DETAILS_CSS
from game_details.timeline import TIMELINE_TOOLTIP_CSS, momentum_tooltip_css
from shared.common import data_version, date_picker, display_season, season_picker


SCORE_ROW_LOGO_WIDTH = 100  # pixels
DAYS_PER_LOAD = 7  # days of games shown at first, and added by the Load more button

# The parts of a card opened by its buttons: (part, name on the button, icon)
CARD_PARTS = [
    ("details", "details", ":material/expand_more:"),
    ("shifts", "shift chart", ":material/view_timeline:"),
    ("matrices", "linemate/matchup matrix", ":material/grid_on:"),
]
# Session state: the (game, part) open, None when all are closed. A single one for the whole page, so
# opening a part closes the one that was open, in the same game or another
OPEN_PART_KEY = "games_open_part"
# Session state: the game just opened, for one run, to keep it in view (see keep_in_view)
JUST_OPENED_KEY = "games_just_opened"

games, goals_by_game, no_goals = load_goals(data_version())

st.html(f"<style>{TIMELINE_TOOLTIP_CSS}{momentum_tooltip_css(games)}{GAME_DETAILS_CSS}</style>")


# ---------------------------------------------------------------------------
# Controls
# ---------------------------------------------------------------------------

season_col, team_col, date_col = st.columns([2, 3, 2], vertical_alignment="bottom")

selected_season = season_picker(season_col, games["SEASON"].unique())
season_games = games[games["SEASON"] == selected_season]

teams = sorted(set(games["HOME_TEAM"]) | set(games["AWAY_TEAM"]))
selected_team = team_col.selectbox("Team", ["All teams"] + teams)
if selected_team != "All teams":
    season_games = season_games[(season_games["HOME_TEAM"] == selected_team) | (season_games["AWAY_TEAM"] == selected_team)]

available_dates = sorted(season_games["GAME_DATE"].unique())
if not available_dates:
    st.info(f"No game for the {selected_team} in {display_season(selected_season)} yet.")
    st.stop()
selected_date = date_picker(date_col, available_dates, key=f"games_date_{selected_season}")


# ---------------------------------------------------------------------------
# Page: one card per game
# ---------------------------------------------------------------------------

# The filters are in the key, so that changing one goes back to the first days
shown_days_key = f"shown_days_{selected_season}_{selected_team}_{selected_date}"
shown_days = st.session_state.get(shown_days_key, DAYS_PER_LOAD)
first_shown_date = selected_date - timedelta(days=shown_days - 1)

games_to_date = season_games[season_games["GAME_DATE"] <= selected_date]
older_games = games_to_date[games_to_date["GAME_DATE"] < first_shown_date]
data_by_game = load_games(data_version()) | load_shifts(first_shown_date, selected_date, data_version())
# Newest date first. A stable sort keeps the games of a day in their original order
shown_games = (
    games_to_date[games_to_date["GAME_DATE"] >= first_shown_date]
    .sort_values("GAME_DATE", ascending=False, kind="stable")
)


def score_row(game):
    """Away team, logo, score @ score, logo, home team. The winner's score is in bold, with how the
    game ended when it went past regulation (OT / SO)."""
    columns = st.columns(7, vertical_alignment="center")
    columns[3].text("@", text_alignment="center", width="stretch")
    for side, other_side, (score_col, logo_col, team_col) in (("AWAY", "HOME", columns[:3]), ("HOME", "AWAY", columns[4:])):
        score = str(game[f"{side}_TEAM_FINAL_SCORE"])
        if game[f"{side}_TEAM_FINAL_SCORE"] > game[f"{other_side}_TEAM_FINAL_SCORE"]:
            score = f"**{score}**"
            if game["LAST_PERIOD_TYPE"] != "REG":
                score += f" (**{game['LAST_PERIOD_TYPE']}**)"
        # width="stretch": by default text is only as wide as itself, so centring it would do nothing
        score_col.markdown(score, text_alignment="center", width="stretch")
        logo_col.container(horizontal_alignment="center").image(game[f"{side}_TEAM_LOGO"], width=SCORE_ROW_LOGO_WIDTH)
        team_col.text(game[f"{side}_TEAM"], text_alignment="center", width="stretch")


def toggle_open(game_id, part):
    """Opens a part of a card, or closes it if it is the one open."""
    is_open = st.session_state.get(OPEN_PART_KEY) == (game_id, part)
    st.session_state[OPEN_PART_KEY] = None if is_open else (game_id, part)
    if not is_open:
        st.session_state[JUST_OPENED_KEY] = game_id


def keep_in_view(game_id):
    """Opening a game closes the one open above it, which moves the page up: the card just opened could
    end up above the screen. For 2 seconds, the time for the page to settle, scrolls back to its top
    when that happens, unless the user scrolls. 60: the height in pixels of the navigation bar."""
    st.html(f"""<script>
    (() => {{
        const end = performance.now() + 2000;
        let scrolled = false;
        for (const event of ["wheel", "touchmove", "keydown", "mousedown"])
            window.addEventListener(event, () => {{ scrolled = true; }}, {{ once: true, passive: true }});
        const check = () => {{
            const card = document.querySelector(".st-key-game_card_{game_id}");
            if (scrolled || !card) return;
            if (card.getBoundingClientRect().top < 60) card.scrollIntoView({{ block: "start" }});
            if (performance.now() < end) requestAnimationFrame(check);
        }};
        check();
    }})();
    </script>""", unsafe_allow_javascript=True)


def open_buttons(game_id):
    """A "Show <part>" / "Hide <part>" button per part of the card, side by side. Returns the part
    that is open, if any. on_click runs before the rerun, so the labels already follow the new state."""
    buttons = st.container(horizontal=True, gap="small")
    open_part = None
    for part, label, icon in CARD_PARTS:
        is_open = st.session_state.get(OPEN_PART_KEY) == (game_id, part)
        buttons.button(
            f"{'Hide' if is_open else 'Show'} {label}", key=f"{part}_button_{game_id}", icon=icon, type="tertiary",
            on_click=toggle_open, args=(game_id, part),
        )
        if is_open:
            open_part = part
    return open_part


for date, day_games in shown_games.groupby("GAME_DATE", sort=False):
    st.subheader(date)
    for _, game in day_games.iterrows():
        game_id = game["GAME_ID"]
        with st.container(border=True, gap="small", key=f"game_card_{game_id}"):
            score_row(game)
            # Only the open game builds its details on a rerun
            if open_part := open_buttons(game_id):
                game_data = {name: rows_by_game.get(game_id) for name, rows_by_game in data_by_game.items()}
                game_details(game, goals_by_game.get(game_id, no_goals), game_data, open_part)

if not older_games.empty and st.button("Load more", width="stretch"):
    # At least as far as the next game, so that a long break doesn't make a click show nothing
    days_to_next_game = (selected_date - older_games["GAME_DATE"].max()).days + 1
    st.session_state[shown_days_key] = max(shown_days + DAYS_PER_LOAD, days_to_next_game)
    st.rerun()

if just_opened := st.session_state.pop(JUST_OPENED_KEY, None):
    keep_in_view(just_opened)
