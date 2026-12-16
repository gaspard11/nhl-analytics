"""Penalty log of a game: penalty by penalty, grouped by period, with the strength it leaves the teams at.
One HTML block, like the play-by-play log (pen-* classes in styles.py)."""

import html

import streamlit as st

from game_details.labels import image, parse_details, period_title, text
from game_details.penalties import (
    penalty_outcomes, penalty_reason, penalty_type, resulting_segments, resulting_strength,
)


def penalty_player(name, headshot):
    """Headshot and name of the player who drew or served the penalty, or nothing."""
    if not isinstance(name, str):
        return '<span class="pen-none">—</span>'
    return f'<span class="pen-player">{image(headshot, "pen-small-headshot")}{html.escape(name)}</span>'


def outcome_tag(outcome):
    if not outcome:
        return '<span class="pen-none">—</span>'
    css_class = {"Killed": "pen-killed", "Missed": "pen-killed", "5v3 goal": "pen-5v3-goal"}.get(outcome, "pen-pp-goal")
    return f'<span><span class="pbp-tag {css_class}">{outcome}</span></span>'


def penalty_log(game, game_events, power_plays):
    """game_events as prepared by data.prepare_events, power_plays the game's rows of
    data.PP_SEGMENTS_SQL (None when not loaded)."""
    penalties = game_events[game_events["EVENT_TYPE"] == "penalty"]
    if penalties.empty:
        st.info("No penalties in this game.")
        return
    # Stable sort: the penalties of the same second keep the order of the query
    penalties = penalties.sort_values("ELAPSED", kind="stable")
    segments = {index: resulting_segments(penalty, power_plays) for index, penalty in penalties.iterrows()}
    outcomes = penalty_outcomes(penalties, segments, game_events)

    parts = [
        '<div class="pen-row pen-header"><span>Time</span><span></span><span></span><span>Player</span>'
        '<span>Type</span><span>Duration</span><span>Reason</span><span>Drawn by</span><span>Served by</span>'
        '<span>Resulting manpower</span><span>Outcome</span></div>'
    ]
    for period, period_penalties in penalties.groupby("PERIOD_NUMBER"):
        parts.append(f'<div class="pbp-period">{period_title(period)}</div>')
        for index, penalty in period_penalties.iterrows():
            details = parse_details(penalty["DETAILS"])
            duration = details.get("duration")
            # A bench minor has no player 1: the team takes it, a player serves it
            player = text(penalty["PLAYER_1"]) or "Bench"
            parts.append(
                '<div class="pen-row">'
                f'<span class="pbp-time">{penalty["TIME_IN_PERIOD"]}</span>'
                f'{image(penalty["EVENT_TEAM_LOGO"], "pbp-logo")}'
                f'{image(penalty["PLAYER1_HEADSHOT"], "pbp-headshot")}'
                f'<b>{player}</b>'
                f'<span>{html.escape(penalty_type(details))}</span>'
                f'<span>{f"{int(duration)} min" if duration else "—"}</span>'
                f'<span>{html.escape(penalty_reason(details))}</span>'
                f'{penalty_player(penalty["PLAYER_2"], penalty["PLAYER2_HEADSHOT"])}'
                f'{penalty_player(penalty["PLAYER_3"], penalty["PLAYER3_HEADSHOT"])}'
                f'<span><span class="pbp-tag">{html.escape(resulting_strength(penalty, segments[index], game))}</span></span>'
                f'{outcome_tag(outcomes[index])}'
                '</div>'
            )
    st.html("".join(parts))
