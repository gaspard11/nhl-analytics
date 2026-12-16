"""Linemate and matchup matrices of a game: how long each pair of skaters was on the ice at the same
time, from fct_games_skater_linemates (teammates) and fct_games_skater_matchups (opponents), loaded
by the Games page. Goalies are left out, like in the marts.

Each matrix is coloured by density, normalised on its own: the cell with the most seconds gets the
full colour, the others a share of it. A player with himself (on the diagonal of a team's matrix) is
a cell like the others, with his ice time: the most used player has the full colour. Home and away teammates in their team's colour, the
matchups in the mix of the two (mix_colors).

Filters on top: the situation (all, even strength, one team's power play) and the periods, which also
set the players' ice time, and the order: by linemates (lines and pairs show up as blocks), by number
or by time on ice, forwards then defensemen. Only the players on the ice in the selection show."""

import json
import math

import altair as alt
import pandas as pd
import streamlit as st

from game_details.labels import PERIOD_NAMES, elapsed_seconds
from shared.common import checkboxes_with_all, clock, game_colors, hex_to_rgb


# Pixels. Every matrix is the same size, its cells larger when fewer players show: 18 players get
# 27-pixel cells. With the names, the three matrices need a window about 2050 pixels wide
MATRIX_SIZE = 486
MATRIX_LABEL_SPACE = 180  # for the names, left of the matrix and above it
MATRIX_LABEL_FONT_SIZE = 16
MATRIX_LOGO_HEIGHT = 40
MATRIX_EMPTY_COLOR = "#f2f2f2"  # never on the ice together
# Colours of the players' names, to tell forwards from defensemen (legend above the matrices)
FORWARD_COLOR = "#c2410c"
DEFENSEMAN_COLOR = "#1d4ed8"
MATCHUP_MAX_LIGHTNESS = 0.75  # OKLab lightness (orange is about 0.73): the mix of two light colours stays dark enough on the light grey of an empty cell
FORWARDS = {"C", "L", "R"}

# Same rules as the timeline's tooltips (TIMELINE_TOOLTIP_CSS): the first row is the pill
MATRIX_TOOLTIP = [
    alt.Tooltip("PAIR:N", title="title"),
    alt.Tooltip("TOGETHER:N", title="Together"),
    alt.Tooltip("SHARE_1:N", title="Row player"),
    alt.Tooltip("SHARE_2:N", title="Column player"),
]


# ---------------------------------------------------------------------------
# Matchup colour: the two teams' colours mixed in OKLCH (lightness, chroma, hue angle), a perceptual
# space where the halfway hue is the one the eye expects: yellow and red give orange, red and blue
# purple. Mixing the RGB values instead goes through grey (navy and gold give a dull brown)
# ---------------------------------------------------------------------------

def hex_to_oklch(hex_color):
    r, g, b = (c / 255 for c in hex_to_rgb(hex_color))
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b))  # linear sRGB
    l = (0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b) ** (1 / 3)
    m = (0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b) ** (1 / 3)
    s = (0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b) ** (1 / 3)
    lightness = 0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s
    a = 1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s
    b_ = 0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s
    return lightness, math.hypot(a, b_), math.atan2(b_, a)


def oklch_to_rgb(lightness, chroma, hue):
    """Linear-light conversion back; the channels may fall outside 0..1 (outside sRGB)."""
    a, b = chroma * math.cos(hue), chroma * math.sin(hue)
    l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (lightness - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (
        4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
        -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
        -0.0041960863 * l - 0.7034186147 * m + 1.7076127010 * s,
    )


def oklch_to_hex(lightness, chroma, hue):
    """Lowers the chroma until the colour fits in sRGB, keeping its lightness and hue."""
    for _ in range(30):
        rgb = oklch_to_rgb(lightness, chroma, hue)
        if all(-1e-4 <= c <= 1 + 1e-4 for c in rgb):
            break
        chroma *= 0.9
    rgb = [min(max(c, 0.0), 1.0) for c in rgb]
    rgb = [12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055 for c in rgb]
    return "#" + "".join(f"{round(c * 255):02x}" for c in rgb)


def mix_colors(first, second):
    """The colour halfway between two: average lightness and chroma, and the middle of the shorter
    arc between the hues. A greyish colour (black, white, silver) has no real hue: the hue is
    weighted by chroma, so it takes the other colour's."""
    (l1, c1, h1), (l2, c2, h2) = hex_to_oklch(first), hex_to_oklch(second)
    x = c1 * math.cos(h1) + c2 * math.cos(h2)
    y = c1 * math.sin(h1) + c2 * math.sin(h2)
    lightness = min((l1 + l2) / 2, MATCHUP_MAX_LIGHTNESS)
    return oklch_to_hex(lightness, (c1 + c2) / 2, math.atan2(y, x))


def skaters(game_shifts):
    """One row per skater who played: id, team, label ("34 Matthews"), name, number and forward or not,
    from the shifts. Their ice time depends on the filters: see player_seconds."""
    shifts = game_shifts[game_shifts["POSITION"] != "G"]
    players = shifts.groupby("PLAYER_ID", as_index=False).agg(
        TEAM_ID=("TEAM_ID", "first"), PLAYER=("PLAYER", "first"), POSITION=("POSITION", "first"),
        NUMBER=("SWEATER_NUMBER", "first"),
    )
    last_names = players["PLAYER"].str.split(" ", n=1).str[-1]
    numbers = players["NUMBER"].astype("Int64").astype(str).replace("<NA>", "")
    return players.assign(LABEL=(numbers + " " + last_names).str.strip(), IS_FORWARD=players["POSITION"].isin(FORWARDS))


def player_seconds(game_shifts, game, power_plays):
    """Ice time of each skater per period (4: overtime) and situation, cut like the marts: the part
    of each shift during a power play of fct_games_pp_segments is "pp home" or "pp away", the rest
    "even". power_plays: the game's uneven segments (and 4 on 4 ones), None when it had none."""
    shifts = game_shifts[game_shifts["POSITION"] != "G"]
    start, end = (elapsed_seconds(shifts["PERIOD"], shifts[column]) for column in ("START_TIME", "END_TIME"))
    pieces = pd.DataFrame({"PLAYER_ID": shifts["PLAYER_ID"], "PERIOD": shifts["PERIOD"], "even": end - start})
    for situation, side in (("pp home", "HOME"), ("pp away", "AWAY")):
        pieces[situation] = 0
        if power_plays is None:
            continue
        team_power_plays = power_plays[power_plays["PP_TEAM_ID"] == game[f"{side}_TEAM_ID"]]
        for segment_start, segment_end in zip(team_power_plays["STARTING_TIME_SECONDS"], team_power_plays["ENDING_TIME_SECONDS"]):
            overlap = end.clip(upper=float(segment_end)) - start.clip(lower=float(segment_start))
            pieces[situation] += overlap.clip(lower=0)
        pieces["even"] -= pieces[situation]
    return pieces.melt(
        id_vars=["PLAYER_ID", "PERIOD"], var_name="SITUATION", value_name="SECONDS",
    ).groupby(["PLAYER_ID", "PERIOD", "SITUATION"], as_index=False)["SECONDS"].sum()


def pair_seconds(pairs, first, second):
    """{(player, player): seconds}, both ways, summed over the rows left by the filters."""
    together = {}
    for (a, b), seconds in pairs.groupby([first, second])["TOI_SECONDS"].sum().items():
        together[(a, b)] = together[(b, a)] = float(seconds)
    return together


def line_order(player_ids, together):
    """The players of one group, given from the most ice time to the least: the first one, then each time
    the one who played the most with the last two placed, so lines come out as blocks. When nobody left
    played with them, the most used one left starts a new block."""
    placed, left = [], list(player_ids)
    while left:
        # max returns the first of equal values: the most used of them
        best = max(left, key=lambda player: sum(together.get((player, other), 0) for other in placed[-2:]))
        placed.append(best)
        left.remove(best)
    return placed


# The column each order sorts a group by, and whether it goes up. Linemates: then line_order
ORDERS = {"Linemates": ("TOI", False), "Number": ("NUMBER", True), "Time on ice": ("TOI", False)}


def player_order(players, together, order_by):
    """The players' ids, forwards then defensemen, each group in the order picked."""
    column, ascending = ORDERS[order_by]
    order = []
    for is_forward in (True, False):
        group = players[players["IS_FORWARD"] == is_forward].sort_values(column, ascending=ascending, kind="stable")
        order += line_order(group["PLAYER_ID"], together) if order_by == "Linemates" else list(group["PLAYER_ID"])
    return order


def matrix_cells(rows, columns, together, players, same_team):
    """One cell per (row player, column player), with its density and tooltip. On the diagonal of a
    team's matrix, a player with himself: his whole ice time, on the same colour scale as the
    pairs. The density is the share of the cell with the most seconds."""
    if not rows or not columns:
        return pd.DataFrame()
    info = players.set_index("PLAYER_ID")
    cells = pd.DataFrame([
        {"ROW_ID": r, "COLUMN_ID": c, "SECONDS": float(info.at[r, "TOI"]) if r == c else together.get((r, c), 0.0)}
        for r in rows for c in columns
    ])
    is_self = cells["ROW_ID"] == cells["COLUMN_ID"]
    top = cells["SECONDS"].max()
    row_names, column_names = cells["ROW_ID"].map(info["PLAYER"]), cells["COLUMN_ID"].map(info["PLAYER"])

    def share(player_ids, names):
        # No division by 0: every player shown has some ice time
        percent = (100 * cells["SECONDS"] / player_ids.map(info["TOI"])).round().astype(int)
        return (percent.astype(str) + "% of " + names + "'s ice time").where(~is_self, "—")

    return cells.assign(
        DENSITY=cells["SECONDS"] / top if top else 0.0,
        ROW=cells["ROW_ID"].map(info["LABEL"]),
        COLUMN=cells["COLUMN_ID"].map(info["LABEL"]),
        PAIR=(row_names + (" & " if same_team else " vs ") + column_names).where(~is_self, row_names + ": ice time"),
        TOGETHER=cells["SECONDS"].map(clock),
        SHARE_1=share(cells["ROW_ID"], row_names),
        SHARE_2=share(cells["COLUMN_ID"], column_names),
    )


def matrix_chart(cells, color, defensemen):
    """defensemen: the labels of the defensemen, whose names get DEFENSEMAN_COLOR."""
    # Two settings of Streamlit's theme are turned off. labelOverlap hides a label whose box overlaps
    # the next one's: the boxes of the tilted column labels always overlap (not their text), so
    # every other player was hidden. labelFlush moves the first and last labels inward to line them
    # up with the chart's edges, which shifted the first player's name.
    # Every matrix has the same size whatever its number of players: the cells share MATRIX_SIZE,
    # and the names get MATRIX_LABEL_SPACE on the left and on top whatever their length (min and max
    # extent), the longest cut by labelLimit
    is_defenseman = f"indexof({json.dumps(defensemen)}, datum.value) >= 0"
    axis = {
        "title": None, "domain": False, "ticks": False, "labelFontSize": MATRIX_LABEL_FONT_SIZE, "labelPadding": 4,
        "labelOverlap": False, "labelFlush": False, "labelLimit": MATRIX_LABEL_SPACE - 6,
        "minExtent": MATRIX_LABEL_SPACE, "maxExtent": MATRIX_LABEL_SPACE,
        "labelColor": {"condition": {"test": is_defenseman, "value": DEFENSEMAN_COLOR}, "value": FORWARD_COLOR},
    }
    # sort=None: the players stay in the order of the cells
    return alt.Chart(cells).mark_rect(stroke="white", strokeWidth=1).encode(
        x=alt.X("COLUMN:N", sort=None, axis=alt.Axis(orient="top", labelAngle=-60, **axis)),
        y=alt.Y("ROW:N", sort=None, axis=alt.Axis(**axis)),
        color=alt.Color("DENSITY:Q", scale=alt.Scale(domain=[0, 1], range=[MATRIX_EMPTY_COLOR, color]), legend=None),
        tooltip=MATRIX_TOOLTIP,
    ).properties(width=MATRIX_SIZE, height=MATRIX_SIZE)


def matrix_section(title, logos, cells, color, defensemen):
    """A matrix under its team logos and title. logos: the URLs of the logos to show (one or two)."""
    images = "".join(f'<img src="{logo}" style="height: {MATRIX_LOGO_HEIGHT}px;">' for logo in logos)
    st.html(
        f'<div style="display: flex; align-items: center; gap: 8px; height: {MATRIX_LOGO_HEIGHT}px;">'
        f'{images}<span style="font-weight: 600;">{title}</span></div>'
    )
    if cells.empty:
        st.info("No ice time in this selection.")
        return
    st.altair_chart(matrix_chart(cells, color, defensemen), width="content")


def matrix_filters(game):
    """Situation, periods and order of the matrices, on one line. Returns the situations (as in the
    marts), the periods (4: overtime) and the order picked."""
    game_id = game["GAME_ID"]
    home, away = game["HOME_TEAM_ABBREVIATION"], game["AWAY_TEAM_ABBREVIATION"]
    situations = {
        "All": ["even", "pp home", "pp away"], "Even strength": ["even"],
        f"PP {home}": ["pp home"], f"PP {away}": ["pp away"],
    }
    controls = st.container(horizontal=True, vertical_alignment="bottom", gap="large")
    situation = controls.segmented_control(
        "Situation", list(situations), default="Even strength", required=True, key=f"matrix_situation_{game_id}",
    )
    # The periods as checkboxes. OT only when the game went to overtime
    period_box = controls.container(gap=None, width="content")
    period_box.markdown("Periods")
    last_period = 3 if game["LAST_PERIOD_TYPE"] == "REG" else 4
    periods = checkboxes_with_all(
        period_box.container(horizontal=True, gap="small"),
        {period: name for period, name in PERIOD_NAMES.items() if period <= last_period},
        key=f"matrix_period_{game_id}",
    )
    order_by = controls.segmented_control(
        "Order by", list(ORDERS), default="Linemates", required=True, key=f"matrix_order_{game_id}",
    )
    return situations[situation], periods, order_by


def linemate_matrices(game, game_data):
    """The three matrices on one line, under their filters: each team's linemates, then the matchups
    (home players in rows, away in columns, in the same orders). Only the players on the ice in the
    selection show."""
    if game_data["shifts"] is None:
        st.info("No shifts for this game yet.")
        return
    if game_data["linemates"] is None or game_data["matchups"] is None:
        st.info("The linemates and matchups of this game aren't computed yet.")
        return
    situations, periods, order_by = matrix_filters(game)

    def selected(rows):
        return rows[rows["SITUATION"].isin(situations) & rows["PERIOD"].isin(periods)]

    times = selected(player_seconds(game_data["shifts"], game, game_data["power_plays"]))
    players = skaters(game_data["shifts"])
    players = players.assign(TOI=players["PLAYER_ID"].map(times.groupby("PLAYER_ID")["SECONDS"].sum()).fillna(0))
    players = players[players["TOI"] > 0]
    defensemen = sorted(players.loc[~players["IS_FORWARD"], "LABEL"])
    linemates = pair_seconds(selected(game_data["linemates"]), "PLAYER_1_ID", "PLAYER_2_ID")
    matchups = pair_seconds(selected(game_data["matchups"]), "HOME_PLAYER_ID", "AWAY_PLAYER_ID")
    home, away = (
        player_order(players[players["TEAM_ID"] == game[f"{side}_TEAM_ID"]], linemates, order_by)
        for side in ("HOME", "AWAY")
    )
    home_color, away_color = game_colors(game["HOME_TEAM"], game["AWAY_TEAM"])
    home_logo, away_logo = game["HOME_TEAM_LOGO"], game["AWAY_TEAM_LOGO"]

    st.html(
        f'<div style="font-size: 13px; font-weight: 600;"><span style="color: {FORWARD_COLOR};">Forwards</span>'
        f' &nbsp;·&nbsp; <span style="color: {DEFENSEMAN_COLOR};">Defensemen</span></div>'
    )
    # (title, logos, cells, colour) of each matrix
    matrices = [
        (f"{game['HOME_TEAM']}: linemates", [home_logo],
         matrix_cells(home, home, linemates, players, same_team=True), home_color),
        (f"{game['AWAY_TEAM']}: linemates", [away_logo],
         matrix_cells(away, away, linemates, players, same_team=True), away_color),
        (f"Matchups: {game['HOME_TEAM_ABBREVIATION']} (rows) vs {game['AWAY_TEAM_ABBREVIATION']} (columns)",
         [home_logo, away_logo],
         matrix_cells(home, away, matchups, players, same_team=False), mix_colors(home_color, away_color)),
    ]
    for column, matrix in zip(st.columns(3, gap="medium"), matrices):
        with column:
            matrix_section(*matrix, defensemen)
