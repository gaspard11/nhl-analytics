-- The segments of fct_games_pp_segments cover each game from its first second to its last: the first one
-- starts at 0, each one starts when the previous one ends, and the last one ends with the game, at 60
-- minutes in regulation, at 65 for a shootout, and at the winning goal in overtime (between the two).
-- Catches a game cut too short, like the shootout games whose overtime was missing, and a game without
-- any segment.
-- Returns the games that break the rule.

with segments as (

    select
        game_id,
        starting_time_seconds,
        ending_time_seconds,
        lag(ending_time_seconds, 1, 0) over (
            partition by game_id order by segment_number
        ) as previous_end
    from {{ ref('fct_games_pp_segments') }}

),

per_game as (

    select
        game_id,
        count_if(starting_time_seconds <> previous_end) as gaps_or_overlaps,
        max(ending_time_seconds)                        as last_second
    from segments
    group by game_id

)

select
    g.game_id,
    g.last_period_type,
    p.gaps_or_overlaps,
    p.last_second
from {{ ref('fct_games') }} g
left join per_game p
    on p.game_id = g.game_id
where p.game_id is null
   or p.gaps_or_overlaps > 0
   or (g.last_period_type = 'REG' and p.last_second <> 3600)
   or (g.last_period_type = 'SO' and p.last_second <> 3900)
   or (g.last_period_type = 'OT' and (p.last_second <= 3600 or p.last_second > 3900))
