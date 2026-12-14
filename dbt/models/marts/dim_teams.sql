-- The 32 NHL teams, from the nhl_teams seed.

select
    team_id,
    conference_name,
    division_name,
    logo_url,
    name,
    abbreviation,
    arena_name,
    arena_longitude,
    arena_latitude
from {{ ref('nhl_teams') }}
