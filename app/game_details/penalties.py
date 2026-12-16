"""What each penalty of a game is and what it led to: its type, the strength it leaves the teams at, and whether
it was killed. Used by the penalty log and the timeline."""

import pandas as pd

from game_details.labels import STRENGTH_LABELS, parse_details, readable


# Label of each penalty type (typeCode in the event's details). A 4 minute minor is a double minor
PENALTY_TYPES = {
    "MIN": "Minor", "BEN": "Bench minor", "MAJ": "Major", "MAT": "Match", "MIS": "Misconduct",
    "GAM": "Game misconduct", "PS": "Penalty shot",
}


def penalty_kind(details):
    """'minor', 'double minor', 'major', or None when the penalty doesn't change the manpower
    (misconducts, penalty shots). Same rule as fct_games_pp_segments."""
    type_code, duration = details.get("typeCode"), details.get("duration")
    if type_code in ("MIN", "BEN"):
        return "double minor" if duration == 4 else "minor"
    if type_code in ("MAJ", "MAT"):
        return "major"
    return None


def penalty_type(details):
    if penalty_kind(details) == "double minor":
        return "Double minor"
    type_code = details.get("typeCode")
    return PENALTY_TYPES.get(type_code, type_code or "")


def penalty_reason(details):
    """What the penalty was for: "Tripping", or "Hooking on breakaway" for a penalty shot."""
    return readable((details.get("descKey") or "").removeprefix("ps-")) or ""


def is_penalty_shot(details):
    return (details.get("descKey") or "").startswith("ps-")


def segment_at(power_plays, elapsed):
    """The segment of fct_games_pp_segments going on at elapsed (the latest one started by then, so
    the one starting at elapsed when one does), or None at 5 on 5: power_plays only has the uneven
    segments and the 4 on 4 and 3 on 3 ones."""
    if power_plays is None or power_plays.empty:
        return None
    start, end = power_plays["STARTING_TIME_SECONDS"].astype(float), power_plays["ENDING_TIME_SECONDS"].astype(float)
    current = start[(start <= elapsed) & (end > elapsed)]
    return None if current.empty else power_plays.loc[current.idxmax()]


def gives_power_play(segment, penalty):
    """Whether the segment is a power play for the other team than the one that took the penalty."""
    return segment is not None and pd.notna(segment["PP_TEAM_ID"]) and segment["PP_TEAM_ID"] != penalty["EVENT_TEAM_ID"]


def resulting_segments(penalty, power_plays):
    """The segments the penalty leads to: the one going on right after it is called, then, when that
    one isn't a power play for the other team, the next one if it starts while the penalty is still
    running. A penalty taken by a team on the power play gives 4 on 4 until the first penalty ends,
    then a power play the other way for the rest of it. [] at 5 on 5."""
    first = segment_at(power_plays, penalty["ELAPSED"])
    if first is None:
        return []
    segments = [first]
    penalty_end = penalty["ELAPSED"] + 60 * (parse_details(penalty["DETAILS"]).get("duration") or 0)
    first_end = float(first["ENDING_TIME_SECONDS"])
    if not gives_power_play(first, penalty) and first_end < penalty_end:
        following = segment_at(power_plays, first_end)
        if gives_power_play(following, penalty) and float(following["STARTING_TIME_SECONDS"]) == first_end:
            segments.append(following)
    return segments


def resulting_strength(penalty, segments, game):
    """"⚡ PP TOR · 5 on 4", "4 on 4 → ⚡ PP TOR · 5 on 4", or "5 on 5" when the penalty changes
    nothing, e.g. coincidental minors."""
    if is_penalty_shot(parse_details(penalty["DETAILS"])):
        return STRENGTH_LABELS["PS"]
    if not segments:
        return "5 on 5"
    return " → ".join(segment_strength(segment, game) for segment in segments)


def segment_strength(segment, game):
    home, away = segment["STRENGTH"].split("v")
    if pd.isna(segment["PP_TEAM_ID"]):
        return f"{home} on {away}"
    if segment["PP_TEAM_ID"] == game["HOME_TEAM_ID"]:
        return f"⚡ PP {game['HOME_TEAM_ABBREVIATION']} · {home} on {away}"
    return f"⚡ PP {game['AWAY_TEAM_ABBREVIATION']} · {away} on {home}"


def penalty_shot_outcome(penalty, game_events):
    """"Goal" or "Missed" (saved, wide or no shot at all). The attempt is at the same second as the penalty."""
    scored = (
        (game_events["EVENT_TYPE"] == "goal") & (game_events["STRENGTH_SITUATION"] == "PS")
        & (game_events["PERIOD_NUMBER"] == penalty["PERIOD_NUMBER"]) & (game_events["ELAPSED"] == penalty["ELAPSED"])
        & (game_events["EVENT_TEAM_ID"] != penalty["EVENT_TEAM_ID"])
    )
    return "Goal" if scored.any() else "Missed"


def penalty_outcomes(penalties, segments, game_events):
    """"PP goal" (or "2 PP goals" for a major), "5v3 goal" or "Killed" for each penalty that gave
    the other team a power play, "Goal" or "Missed" for a penalty shot, "" for the others (coincidental,
    misconduct...), by the penalties' index.
    "5v3 goal": the penalty didn't get the goal but was running too when another one did.
    Each power play goal goes to the earliest penalty of the scored-on team still running, like
    the rule: it ends a minor, ends the first half of a double minor (the second starts at the goal),
    and doesn't end a major."""
    running = {}
    for index, penalty in penalties.iterrows():
        details = parse_details(penalty["DETAILS"])
        kind = penalty_kind(details)
        if kind and any(gives_power_play(segment, penalty) for segment in segments[index]):
            running[index] = {
                "team": penalty["EVENT_TEAM_ID"], "kind": kind,
                "start": penalty["ELAPSED"], "end": penalty["ELAPSED"] + 60 * (details.get("duration") or 0),
                "goals": 0, "two_men_short": False,  # running during another penalty's power play goal
            }

    goals = game_events[
        (game_events["EVENT_TYPE"] == "goal") & (game_events["STRENGTH_SITUATION"] == "PP")
        & (game_events["MAN_ADV_TEAM_ID"] == game_events["EVENT_TEAM_ID"])
    ].sort_values("ELAPSED", kind="stable")
    for scoring_team, elapsed in zip(goals["EVENT_TEAM_ID"], goals["ELAPSED"]):
        candidates = [
            penalty for penalty in running.values()
            if penalty["team"] != scoring_team and penalty["start"] < elapsed < penalty["end"]
        ]
        if not candidates:
            continue
        credited = min(candidates, key=lambda penalty: penalty["start"])
        for penalty in candidates:
            if penalty is not credited:
                penalty["two_men_short"] = True  # 5v3 or 4v3
        credited["goals"] += 1
        if credited["kind"] == "double minor" and elapsed < credited["start"] + 120:
            credited["kind"], credited["end"] = "minor", elapsed + 120  # the second minor starts now
        elif credited["kind"] != "major":
            credited["end"] = elapsed

    outcomes = {
        index: penalty_shot_outcome(penalty, game_events) if is_penalty_shot(parse_details(penalty["DETAILS"])) else ""
        for index, penalty in penalties.iterrows()
    }
    for index, penalty in running.items():
        if penalty["goals"] == 0:
            outcomes[index] = "5v3 goal" if penalty["two_men_short"] else "Killed"
        else:
            outcomes[index] = "PP goal" if penalty["goals"] == 1 else f"{penalty['goals']} PP goals"
    return outcomes
