"""CSS of the game details, put once on the Games page. The timeline's tooltips have theirs in timeline.py."""


GAME_DETAILS_CSS = """
/* Legend under the timeline (timeline.timeline_legend). A fixed height, room for two lines, the same
   whichever colouring is shown */
.tl-legend { display: flex; flex-wrap: wrap; align-content: flex-start; column-gap: 22px; row-gap: 4px; height: 48px; overflow: hidden; font-size: 13px; color: rgba(128, 128, 128, 0.95); }
.tl-group { display: inline-flex; align-items: center; gap: 10px; white-space: nowrap; }
.tl-item { display: inline-flex; align-items: center; gap: 5px; }
.tl-team { font-weight: 600; }
.tl-swatch { display: inline-block; width: 22px; height: 11px; border-radius: 2px; }
.tl-logo { width: 21px; height: 14px; object-fit: contain; }
/* No fullscreen button over logos and headshots */
[data-testid="stElementContainer"]:has([data-testid="stImage"]) [data-testid="stElementToolbar"] { display: none; }
/* Play-by-play log (play_by_play.py): one grid row per event, thin centred lines for whistles
   and period ends. Greys are see-through so they work on light and dark themes */
.pbp-period { font-weight: 600; margin: 14px 0 4px; }
.pbp-period:first-child { margin-top: 0; }
.pbp-row { display: grid; grid-template-columns: 40px 36px 32px 1fr auto; align-items: center; gap: 8px; padding: 5px 6px; border-bottom: 1px solid rgba(128, 128, 128, 0.15); font-size: 14px; }
.pbp-goal { background: rgba(33, 163, 90, 0.10); border-radius: 6px; }
.pbp-time { color: rgba(128, 128, 128, 0.9); font-size: 12px; font-variant-numeric: tabular-nums; }
.pbp-logo { width: 36px; }
.pbp-headshot { width: 32px; height: 32px; border-radius: 50%; background: rgba(128, 128, 128, 0.15); object-fit: cover; }
.pbp-pill { display: inline-block; margin-right: 6px; padding: 1px 8px; border-radius: 999px; font-size: 11px; font-weight: 600; white-space: nowrap; }
.pbp-sub { color: rgba(128, 128, 128, 0.9); font-size: 12px; }
.pbp-right { display: flex; align-items: center; gap: 8px; white-space: nowrap; }
.pbp-tag { display: inline-flex; align-items: center; gap: 4px; padding: 1px 8px; border-radius: 999px; background: rgba(128, 128, 128, 0.12); font-size: 11px; }
.pbp-tag-logo { width: 18px; }
.pbp-goal-tag { background: rgba(33, 163, 90, 0.18); font-weight: 600; }
/* Penalty log (penalty_log.py): same look as the play-by-play log, one column per field */
.pen-row { display: grid; grid-template-columns: 40px 36px 32px minmax(0, 1.3fr) minmax(0, 0.8fr) minmax(0, 0.6fr) minmax(0, 1.1fr) minmax(0, 1.3fr) minmax(0, 1.3fr) minmax(0, 1.2fr) minmax(0, 0.8fr); align-items: center; gap: 8px; padding: 5px 6px; border-bottom: 1px solid rgba(128, 128, 128, 0.15); font-size: 14px; }
.pen-header { color: rgba(128, 128, 128, 0.9); font-size: 11px; font-weight: 600; text-transform: uppercase; }
.pen-player { display: inline-flex; align-items: center; gap: 6px; }
.pen-small-headshot { width: 24px; height: 24px; flex: none; border-radius: 50%; background: rgba(128, 128, 128, 0.15); object-fit: cover; }
.pen-none { color: rgba(128, 128, 128, 0.6); }
.pen-pp-goal { background: rgba(214, 69, 69, 0.18); font-weight: 600; }
.pen-killed { background: rgba(33, 163, 90, 0.18); }
.pen-5v3-goal { background: rgba(230, 150, 30, 0.2); }
.pbp-line { display: flex; align-items: center; gap: 8px; margin: 4px 0; color: rgba(128, 128, 128, 0.9); font-size: 11px; }
.pbp-line::before, .pbp-line::after { content: ""; flex: 1; border-top: 1px dashed rgba(128, 128, 128, 0.3); }
"""
