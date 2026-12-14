{{ config(materialized='incremental', incremental_strategy='delete+insert', unique_key='game_id') }}

-- Time two opposing skaters spent on the ice at the same time, per game, period and situation
-- (even, pp home, pp away: fct_games_pp_segments, from the home / away point of view).
-- Goalies excluded. One row per pair: player_1_id < player_2_id.
-- Incremental: a game with newly loaded shifts or events (so new segments) is recomputed whole,
-- delete+insert on game_id.

with skater_shifts as (

    -- Times in seconds since the start of the game, like the segments (period 2 starts at 1200)
    select
        s.game_id,
        s.period,
        s.team_id,
        s.player_id,
        (s.period - 1) * 1200
            + split_part(s.start_time, ':', 1)::int * 60 + split_part(s.start_time, ':', 2)::int as start_s,
        (s.period - 1) * 1200
            + split_part(s.end_time, ':', 1)::int * 60 + split_part(s.end_time, ':', 2)::int     as end_s,
        s.fetched_at
    from {{ ref('fct_games_shifts') }} s
    join {{ ref('fct_game_rosters') }} r
        on r.game_id = s.game_id
       and r.player_id = s.player_id
    where r.position <> 'G'
    {% if is_incremental() %}
      and s.game_id in (
          select game_id from {{ ref('fct_games_shifts') }}
          where fetched_at > (select max(fetched_at) from {{ this }})
          union
          select game_id from {{ ref('fct_games_pp_segments') }}
          where fetched_at > (select max(fetched_at) from {{ this }})
      )
    {% endif %}

),

-- Each shift cut by the segments it overlaps: one piece per segment, with the segment's situation
shift_pieces as (

    select
        sh.game_id,
        sh.period,
        sh.team_id,
        sh.player_id,
        seg.segment_number,
        lower(seg.strength_situation)                    as situation,
        greatest(sh.start_s, seg.starting_time_seconds)  as start_s,
        least(sh.end_s, seg.ending_time_seconds)         as end_s,
        greatest(sh.fetched_at, seg.fetched_at)          as fetched_at
    from skater_shifts sh
    join {{ ref('fct_games_pp_segments') }} seg
        on seg.game_id = sh.game_id
       and seg.starting_time_seconds < sh.end_s
       and sh.start_s < seg.ending_time_seconds

)

select
    a.game_id,
    a.period,
    a.situation,
    a.player_id                                                   as player_1_id,
    a.team_id                                                     as player_1_team_id,
    b.player_id                                                   as player_2_id,
    b.team_id                                                     as player_2_team_id,
    sum(least(a.end_s, b.end_s) - greatest(a.start_s, b.start_s)) as toi_seconds,
    max(greatest(a.fetched_at, b.fetched_at))                     as fetched_at
from shift_pieces a
join shift_pieces b
    on b.game_id = a.game_id
   and b.segment_number = a.segment_number  -- same segment: same situation, and same period
   and b.team_id <> a.team_id
   and a.player_id < b.player_id
   -- the two pieces overlap: each starts before the other ends
   and b.start_s < a.end_s
   and a.start_s < b.end_s
group by all