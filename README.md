# NHL Analytics

A daily data pipeline for the NHL regular season. Every morning it fetches the last two days of games from the NHL API, loads the raw JSON into Snowflake, turns it into standings and player stats with dbt, and shows the results in a Streamlit app.

The final app lives here: [https://nhl-app.streamlit.app/](https://nhl-app.streamlit.app/)

## Why this project exists

This is a learning project. I wanted hands on practice with Airflow, dbt, Snowflake and Streamlit, and I needed a subject with real data that changes every day. The NHL was a good fit: the data is public, it updates daily during the season, and the standings rules are complex enough to be interesting to model.

Furthermore, I am a hockey fan and it is a stat heavy sport, so there are plenty of fun things to build in terms of data visualisation.

I know the setup is overkill. The standings and player stats are already available on nhl.com, a single Python script on a cron could produce most of this, and the app could probably even call the NHL API directly without storing anything. The point was not the output but building the full chain the way it is done in a company: orchestration, a warehouse with raw and modelled layers, tested transformations, and a front end reading from the warehouse.

## Hockey 101

A few rules that help to follow the rest:

* **Game length.** Three periods of 20 minutes, five skaters and a goalie on each side: that is regulation time (`REG`). There are no ties. If the score is level after regulation, the teams play a 5 minute overtime (`OT`), three against three, where the first goal wins. If nobody scores, a shootout (`SO`) decides the winner.
* **Points.** A win is worth 2 points, however it was won. A loss in overtime or in the shootout is worth 1 point, a loss in regulation 0.
* **Penalties.** A player who commits a foul goes to the penalty box, and their team plays with one skater less for a few minutes. The team with more players is on a power play: a goal it scores is a power play goal (`PPG`). A goal by the team with fewer players is a short handed goal (`SHG`). A minor penalty lasts 2 minutes and ends early if the other team scores. A major lasts 5 minutes and is served in full. When both teams are penalised at the same time, the penalties can cancel out and nobody gets a power play.
* **Pulled goalie.** A team can replace its goalie with an extra skater: when it is losing near the end of a game, or during a delayed penalty (the referee has called a penalty on the other team but waits until that team touches the puck). A goal scored with that extra skater is an extra attacker goal (`EA`). A goal scored into the empty net by the other team is an empty net goal (`EN`).
* **Penalty shot.** After some fouls on a clear scoring chance, the player gets a one on one try against the goalie (`PS`).

## Tool choices and cost

I tried to keep the project as cheap as possible while still learning tools that are used in companies.

| Tool | Role | Cost |
|---|---|---|
| Airflow | Orchestration | Free (open source), but it needs a machine to run on |
| GCP VM | Runs Airflow every morning | Less than $5 a month: the VM is only up about an hour a day |
| dbt Cloud | Transformations | Free plan |
| Snowflake | Data warehouse | Free: a new free trial account every month |
| Streamlit Community Cloud | Hosts the app | Free |
| GitHub Actions | Keeps the app awake | Free: a few minutes a day, well within the 2,000 free minutes a month |
| Claude (Pro plan) | Teacher, debugging, code reviews, part of the code (see [Disclaimer on AI usage](#disclaimer-on-ai-usage)) | $20 a month |

**Airflow on GCP.** I could not leave my laptop on every morning, so Airflow runs on a GCP VM, which I set up with the help of Claude (see [Disclaimer on AI usage](#disclaimer-on-ai-usage)). A VM is not free, but Claude helped me find a way to keep it very cheap (see [Running Airflow on GCP for almost nothing](#running-airflow-on-gcp-for-almost-nothing)).

**Snowflake.** The warehouse is the hardest part to make cheap. As said above, a warehouse is not needed for a project this size, but learning one was the point. So I use Snowflake free trials and change account every month. I know it is clunky, but it saves money, and setting up the account and the connections again is a good repetition exercise.

**Keeping the app awake.** On the free plan, Streamlit puts an app to sleep after 12 hours without a visit. The next visitor then lands on a "this app has gone to sleep" page and has to wait a minute for it to start, which is not great when the link is in a CV. Waking up also empties the app's cache, so every page queries Snowflake again. A scheduled GitHub Actions workflow opens the pages of the app in a headless browser three times a day (00:10, 08:10 and 16:10 UTC), so it never reaches 12 hours without traffic. A simple ping would not be enough: Streamlit only counts a visit when a browser actually renders the page. The 08:10 run comes right after the daily cache refresh, so it also loads the day's data into the cache before the first real visitor.

## Disclaimer on AI usage

This project could almost entirely have been vibe coded. The DAG, the dbt models and the Streamlit app are plain code, and an AI assistant could have written nearly all of it, save perhaps the GCP setup and the connections between the tools. That is probably how many people would do it at work to save time, but my goal was to learn. I did use Claude Code, in a way that kept me learning:

* **dbt.** I wrote the first models, macros and tests entirely by myself. For the initial publication of the project, I asked Claude Code to audit it and recommend how to make it more professional and closer to dbt best practices, and I let it do the clean up: renaming files and columns to follow naming conventions, adding comments, and filling the YAML files with descriptions of the models and columns. I also wrote the more recent models myself, but with Claude as a guide, and I let Claude Code write the YAML and the tests that go with them.
* **Airflow.** I wrote the DAG myself, with Claude on the side as a teacher and to help me debug. Claude Code wrote two parts entirely. The first is `stop_vm`, the task that shuts down the VM Airflow runs on, which I knew very little about. The second is the fix for a recent change in the NHL API, which stopped filtering games by date or season: Claude Code solved the issue in a few seconds, by reading the games from the schedule instead.
* **Streamlit.** I started by making the first charts and tables myself: the first game timeline, coloured by the leading team, the first game stats and the standings tables. After that I relied heavily on Claude Code, for all the recent changes and the more complex visuals, like the shift chart, the linemate and matchup matrices and the Momentum option of the timeline, as well as for the styling and the organisation of the code. It saved me a lot of time. The advantage of building the app with Streamlit, Altair and AG Grid is that I can still change the code myself if I have to, whereas a raw HTML page would be trickier to handle by hand.
* **GCP VM setup.** I relied on Claude heavily here, as I had very little knowledge of it, and mostly ran the commands it recommended.
* **Keeping the app awake.** This part was written entirely by Claude Code: the GitHub Actions workflow and the Playwright script that visits the app to keep it awake.
* **README files.** I wrote most of the text in this README myself, but I let Claude Code write the lists describing the steps and models, the lineage diagrams, tables and the formatting. The [dbt README](dbt/README.md) was written entirely by Claude Code.

## Architecture

```
NHL API
   │   (Airflow DAG, every morning on a GCP VM)
   ▼
Snowflake  NHL_RAW.RAW          raw JSON, append only
   │   (dbt Cloud production job, triggered by Airflow)
   ▼
Snowflake  NHL_ANALYTICS.MARTS  standings, games, play by play, shifts, box scores, linemates, skater and goalie stats, team travel
   │
   ▼
Streamlit app                   games, standings, evolution, player stats, lead retention, power play, penalty kill
```

A normal day:

| Time (UTC) | What happens |
|---|---|
| 06:00 | A GCP instance schedule starts the VM. Docker brings Airflow up. |
| 06:15 | The `nhl_raw_pipeline` DAG runs for the previous day and the day before. |
| right after | The DAG loads the raw data, triggers the dbt Cloud job, waits for it, then shuts the VM down. The whole run takes less than half an hour. |
| 07:00 | Backup: the instance schedule stops the VM if it is still running. |
| 08:00 | The Streamlit app drops its cache and reads the new data. |
| 08:10 | GitHub Actions opens the pages of the app, which keeps it awake and loads the new data into its cache. It visits again at 16:10 and 00:10. |

## Airflow

The DAG lives in [`airflow/dags/nhl_pipeline.py`](airflow/dags/nhl_pipeline.py). Each run:

1. Reads the NHL schedule for the regular season games of each date to load, then calls the stats API for each of those games (one mapped task per date).
2. Fetches the play by play and the shift chart of every game (one mapped task per game).
3. Loads everything into `NHL_RAW.RAW`: `GAMES_RAW`, `GAMES_PBP_RAW` and `GAMES_SHIFTS_RAW`. The play by play also holds each game's rosters, which is where the player names and teams come from. The inserts only start once all the API calls are done, so the warehouse is up for a few seconds.
4. Triggers the dbt Cloud production job and waits for it to finish. On a day without games, dbt is skipped.
5. Stops the VM it runs on.

Each run loads the day before, plus the day before that again, so a game that was not finished at the previous run is picked up. Loading the same date twice does no harm, because dbt staging models only keep the latest load of each game.

Step 1 used to be a single call: the stats API gave all the games of a date. In December 2026 it stopped filtering games by date or by season, and now only answers for one game id at a time. So the DAG takes the game ids from the schedule, reads each game by its id, and puts the answers back together in the same format as before. Nothing had to change in `GAMES_RAW` or in dbt.

The NHL sometimes publishes a shift chart a while after the game ends. An empty shift chart isn't loaded, and since every run reloads the day before, it is picked up the next morning.

Snowflake and dbt Cloud are reached through two Airflow connections, created on the VM and not stored in the repo.

## Running Airflow on GCP for almost nothing

Airflow needs a machine that is on when the DAG runs. The job takes less than half an hour, so paying for a machine that runs all day would be a waste. Instead, the VM is only on for about an hour each morning:

* **A small, standard machine.** I started with a "spot" VM, which Google sells at a large discount with the catch that it can take the machine back at any time, or refuse to start it when it has no spare capacity. A run cut in the middle, or a morning without a VM, means a day of games that is not loaded. Since the VM is only on for about an hour a day, a standard e2-medium costs about a dollar a month, so the discount was not worth that risk.
* **It starts on a timer.** GCP starts the VM at 06:00 UTC, just before the DAG, and stops it at 07:00 UTC in case anything went wrong.
* **It turns itself off.** The last task of the DAG, `stop_vm`, shuts down the machine it runs on as soon as the work is done, even if an earlier task failed. That way a broken run never leaves the VM running (and billing) all day.
* **It can only turn itself off.** The VM has permission to stop itself and nothing else, so even if someone got into it, they could not touch the rest of the GCP project.

The VM also runs a lighter version of Airflow than the one I use on my laptop. The standard setup is built to share work across several machines, which is unnecessary for one small daily job, so the VM runs everything in a single place with fewer moving parts ([`docker-compose.vm.yaml`](airflow/docker-compose.vm.yaml)). The extra packages Airflow needs to talk to Snowflake and dbt Cloud are installed once, when the image is built ([`Dockerfile`](airflow/Dockerfile)), instead of every time the VM starts. This lets Airflow fit on a small, cheap machine and start faster each morning.

The Airflow web interface is not open to the internet. I reach it through a secure connection from Google Cloud Shell.

## Snowflake

Two databases:

* `NHL_RAW.RAW` holds the API responses as they come, in `VARIANT` columns. Nothing is updated or deleted: each load is appended with its load time, so any day can be rebuilt from raw.
* `NHL_ANALYTICS` holds what dbt builds, in one schema per layer: `STAGING`, `INTERMEDIATE`, `MARTS`. Development runs write to prefixed schemas (`DBT_<user>_MARTS`), so they can never overwrite production.

Airflow, dbt and the app each have their own Snowflake user, and they all share the same X-Small warehouse, `NHL_APP_WH`. The Streamlit app connects with key pair authentication rather than a password.

## dbt

The dbt project is in [`dbt/`](dbt) and runs in dbt Cloud. It goes from raw JSON to:

* `fct_league_rankings`: the standings of every team on every day of the season, with all the NHL tie breakers, including head to head results between tied teams.
* `fct_skater_stats`, `fct_goalie_stats`: the season to date stats of every skater (games played, time on ice, goals, assists, points, penalty minutes, shots, even strength / power play / short handed splits, overtime and game-winning goals, faceoffs, +/-) and every goalie (games played and started, time on ice, goals against, saves, shutouts, wins, losses, OT losses, goals against average, save percentage), per day.
* `fct_games_stats`: each team's stats for each game (shots, faceoffs, hits, power play...).
* `fct_games_box_score_skaters`, `fct_games_box_score_goalies`: each player's stats for each game.
* `fct_games_skater_linemates`, `fct_games_skater_matchups`: how long each pair of teammates, and each pair of opponents, was on the ice at the same time, by period and by situation (even strength or power play).
* `fct_games_pp_segments`: every game cut into segments of constant strength, with the official power play opportunities. This one is a Python model, because it has to replay the penalty box event by event.
* `fct_games_leading_segments`: every game cut into stretches with the same team leading, or tied.
* `fct_games`, `fct_goals`, `fct_games_events`, `fct_game_rosters`, `fct_games_shifts`, `dim_players`, `dim_teams`, `fct_team_travel`.

The standings and the skater and goalie stats are cumulative and incremental: each run reads the state of the day before the new data and recomputes only the days that changed, instead of the whole season. Singular tests check that these running totals always match a full recomputation from raw.

Models, tests and the incremental logic are documented in [`dbt/README.md`](dbt/README.md).

## Streamlit app

The app is in [`app/`](app). It has seven pages, switched from a navigation bar at the top. The charts are made with Altair and most tables with AG Grid. Every page has a season and a date picker, so you can go back to any day of a season and see things as they were that day.

### Games

This is the page I spent the most time on. It shows the last 7 days of games up to the chosen date, newest first, with a Load more button for older ones, and can be filtered on one team. Each game is a card that reads away @ home, with the two logos and the score. The winner's score is in bold, with `OT` or `SO` next to it when the game went past regulation.

Each card has three buttons: Show details, Show shift chart and Show linemate/matchup matrix. Only one is open at a time on the whole page: opening one closes the other, in the same game or another. The timeline is on top of the details and of the shift chart.

**Timeline.** One bar for the whole game, cut by period. Each goal is the logo of the team that scored it, above the bar for the home team and below for the away team. Hovering over a goal shows the scorer's headshot, the assists, the score after the goal and the type of goal. In overtime the bar stops at the winning goal, and a shootout shows as one last goal for the winner. A menu switches what the bar is coloured by, with a legend under it, or on its left with the shift chart:

* **Leading team**: the colour of the team leading at that moment, grey when the score is tied.
* **Manpower**: the colour of the team on the power play, with a different look for 5 on 4, 5 on 3 and 4 on 3, dark grey at 4 on 4 and light grey at even strength. Each penalty is a small logo of the team that took it, next to the bar. Hovering over it shows the player, the reason, who drew it and its outcome.
* **Momentum**: the colour of the team pressing, minute by minute, in three shades (slight, clear and strong), and grey when neither team is. Power plays are stripes above and below the bar, in the colour of the team that has it, with a `PP` label on that team's side.

**How momentum is measured.** Each minute of the bar looks at the last 3 minutes and counts points for each team:

| What the team did | Points |
|---|---|
| Goal, shot on goal or missed shot from 25 feet or less from the net | 3 |
| The same from further out | 2 |
| Shot blocked by the other team | 1 |
| Puck in the attacking zone: faceoff won or takeaway there, or opponent hit or giving the puck away in its own zone | 1 |

The team with more points has the momentum: slight when it is 2 to 4 points ahead, clear from 5 to 9, strong from 10. Under 2 points, neither team is pressing. Each period starts from zero, and penalty shots and shootouts are left out. Power plays count like the rest of the game, so the team with the extra skater usually has the momentum.

The events were chosen from what follows them in the data: the ones kept are followed by more shot attempts for the team that gets the points. Close shots are worth more because they go in about three times as often as the ones from further out. Momentum shows who has been pressing, not who will score next: over all the games, the team with the momentum gets the next goal only about half the time.

Hovering over a minute shows the points and the count of each kind of event, between the logos of the two teams. A How it works button next to the menu explains the rules in the app.

**Details.** The team stats are on the right, and a menu on the left switches between four logs:

* **Goals summary** (shown first): every goal, period by period, with the scorer, the assists, the score, the time and the situation: power play, short handed, empty net, extra attacker, penalty shot or even strength, with the number of skaters on each side (`5 on 4`). A goal can be two of those at once, like a power play goal into an empty net.
* **Penalties summary**: every penalty, period by period, with the player, the type, the length, the reason, who drew it, who served it, the manpower it led to (like `4 on 4 → PP TOR · 5 on 4`) and its outcome: killed, power play goal, or a 5 on 3 goal when another penalty running at the same time got the goal. For a penalty shot, the outcome is goal or missed.
* **Play-by-play**: every event of the game, period by period, with the team, a headshot, the players involved and the situation. Goals are highlighted, and whistles and period ends are thin lines between the events. It can be filtered on the event type, the team and the period.
* **Box score**: one team at a time, with forwards, defensemen and goalies in separate tables. Clicking a column header sorts the table by that column and highlights it, and every header explains its column when hovered. Skaters have their goals, assists, points, +/-, penalty minutes, time on ice, shifts, power play goals, shots, blocked shots, hits, giveaways, takeaways and faceoff %. Goalies have their shots against, saves, goals against (with the even strength, power play, short handed and penalty shot splits), save % and time on ice.

The stats on the right put the two teams face to face, away team on the left as in the score. Each stat has its two values and a bar split by each team's share: shots on goal, faceoffs, power play %, penalty minutes, hits, blocked shots, giveaways and takeaways. Faceoffs also show the count, like `47% (27/57)`, and the power play shows goals over opportunities.

**Shift chart.** One team at a time, picked with the two logos above the players' names. One line per player, coloured while they are on the ice, right under the timeline and lined up with it:

* The skaters are in the order they first went on the ice, so the starters come first, and the goalies are at the bottom. Hovering over a shift shows its period, times and length.
* Each goal is a grey line through the whole chart, with the logo of the scoring team.
* Icons on a player's line show what they did and when: goals, assists, shots, missed and blocked shots, hits, faceoffs, giveaways, takeaways, penalties and saves. A checkbox shows or hides each type, and only goals, assists and penalties are ticked at first. Hovering over an icon names the other player of the play, like "Hit by …" or "Assisted by …". The icons are the SVG files of [`hockey-event-icons-svg/`](hockey-event-icons-svg).
* Power plays are a see-through rectangle over the players: green when the team is on the power play, red when it is killing the penalty, blue at 4 on 4. A checkbox hides them.
* A player in the penalty box has a dashed red zone on their line for the length of the penalty.

**Linemate and matchup matrices.** Three grids that show how long each pair of skaters was on the ice at the same time: the teammates of each team, then the players of one team against those of the other. The darker the cell, the more time together, and hovering over it gives the time and the share of each player's ice time. They can be filtered by situation (all, even strength, or one team's power play) and by period, and the players can be ordered by linemates, by number or by time on ice. Ordered by linemates, the lines and defensive pairs show up as blocks.

Each team's colour comes from its logo. When the two teams of a game have colours too close to tell apart, the away team takes its secondary colour on that game's charts. The distance between two colours is computed with a formula weighted to be close to what the eye sees.

### Standings

The standings table on any date, for the whole league, a conference or a division, with the same columns as on nhl.com: games played, wins, regulation losses, overtime and shootout losses, points, points %, regulation wins, regulation and overtime wins, goals for, goals against, goal differential, home, away and shootout records, the last 10 games and the current streak. The last 10 games show as 10 small icons, oldest first: a green check for a win, a grey dash for a loss in overtime or in a shootout, a red cross for a loss in regulation. The order comes straight from dbt, with every tie breaker applied, and the rank starts again at 1 inside a conference or a division.

### Evolution

Each team's points above .500, game after game: points minus games played, so a team that takes one point per game on average stays at 0. It is a good way to compare teams that haven't played the same number of games. The idea comes from the standings chart on [MoneyPuck](https://moneypuck.com/standings.htm), which I liked a lot. There is one line per team, in its colours, with its logo at the end. When several teams have the same record, their logos are placed side by side instead of on top of each other. On the right, a button per team (logo and abbreviation, grouped by division) highlights its line and fades the others, which is handy when 32 lines are on top of each other. Moving the date back replays the season up to that day, and the axes don't move, so two dates are easy to compare.

### Player stats

Skaters or goalies on the chosen date, with their headshot and their team's logo, for the whole league, a conference or a division. The columns are those of the nhl.com summary tables:

* **Skaters**: games played, goals, assists, points, +/-, penalty minutes, points per game, even strength / power play / short handed goals and points, overtime goals, game-winning goals, shots, shooting %, time on ice per game and faceoff %.
* **Goalies**: games played and started, wins, losses, overtime losses, shots against, saves, goals against, save %, goals against average, shutouts, time on ice, goals, assists, points and penalty minutes.

Clicking a column header sorts the table by that column, highlights it and recomputes the rank. Skaters start sorted by points and goalies by goals against average. There is no minimum number of games, so a goalie with one good game can be first. Every header explains its column when hovered. The team shown is the player's current team. A short table, like one division, shows in full, while a long one scrolls inside itself.

### Lead retention

Which teams turn their time in the lead into points, from the start of the season up to the chosen date. The page shows one logo per team on a chart, and a table next to it with the numbers, the teams with the most points per game first. The page explains how to read the chart above it.

The chart puts the minutes a team spends in the lead per game against its points per game (2 for a win, 1 for a loss in overtime or in a shootout). Overtime adds no time in the lead, as it ends on the first goal. The red line is the league trend, a straight line fitted through the teams on the chosen date: the points per game a team usually gets for its time in the lead. A team below it gets fewer points than its time in the lead suggests, so it lets its leads slip. A toggle switches between the time in the lead over the whole game and in the 3rd period only, where a lead is closest to becoming a win.

### Power Play and Penalty Kill

Two pages built the same way: the same power plays, seen from the team that has them or from the team that kills them. Both go from the start of the season up to the chosen date, for the whole league, a conference or a division, with one bar per team and a dashed line for the league average. There are three charts side by side, each with a menu to choose the number it shows:

* **Success**: power play goals, power play % (or penalty kill %), or goals per minute of power play.
* **Volume**: minutes or opportunities, in total or per game.
* **Activity**: all shots, shots on goal, shots from close range (25 feet or less from the net), shorthanded goals, shooting % (or save %), power plays without any shot, time before the first shot, and first faceoff won. The counts can be shown in total, per minute or per opportunity.

Checkboxes choose the strengths to count (5 on 4, 5 on 3, 4 on 3), and the bars of the first two charts are split by strength, except for the penalty kill %. The time and the opportunities come from `fct_games_pp_segments`, and the goals, shots and faceoffs from `fct_games_events`.

### Cache

The data only changes once a day, so query results are cached until 08:00 UTC, after the morning load. Each query then runs once a day rather than on every visit, and the 08:10 keep-awake run triggers it before the first real visitor (see [Keeping the app awake](#tool-choices-and-cost)). The Games page loads the goals, play by play, box scores and stats of every game together, once a day, and shares them between all visitors, so opening a game doesn't run a query. The shifts, power plays, linemates and matchups are too big for that, so they are only loaded for the days shown on the page, and the Load more button loads the next ones. The cache lives in the app's memory, so it is also emptied when the app restarts.

## Repository layout

```
airflow/
  dags/nhl_pipeline.py         the daily DAG
  Dockerfile                   Airflow image with the Snowflake and dbt Cloud providers
  docker-compose.yaml          local Airflow (CeleryExecutor)
  docker-compose.vm.yaml       Airflow on the GCP VM (LocalExecutor)
dbt/
  models/                      staging, intermediate and marts
  tests/                       singular tests
  macros/, seeds/, snapshots/
  README.md                    models, tests and the incremental logic in detail
app/
  app.py                       entry point and navigation
  tabs/                        the pages, one file each
  game_details/                what the Games page shows when a game is opened, one file per part
                               (timeline, momentum, shift chart, matrices, logs, box score, stats)
  shared/                      what several pages use: Snowflake access, daily cache, team colours, controls,
                               sortable tables, and the code of the Power Play and Penalty Kill pages
  unused/                      pages and charts not shown for now
hockey-event-icons-svg/        icons of the shift chart and of the momentum tooltip, one SVG file each
.github/
  workflows/keep-app-awake.yml visits the app three times a day
  scripts/keep_app_awake.py    the headless browser script it runs
```

Secrets are kept out of the repo: the `.env` file, the Snowflake private keys, `airflow/config/airflow.cfg` and the Streamlit `secrets.toml` are all ignored by git.

## Work in progress

There is so much to do in terms of visualisation that this could go on forever. Some ideas for what comes next:

* Team travel. The dbt model is already there (`fct_team_travel`): for every game, the arena a team comes from, the arena it plays in and the distance between the two. The next step is a page in the app with a map of each team's trips over the season, and a comparison of the teams: who travels the most, where, and whether the teams that travel more get worse results.
* More special teams pages. Two are already started and hidden in `app/unused/`: one compares the teams at every strength, the other ranks them by avoidable penalties (too many men on the ice, puck over the glass).
* More advanced player stats, built from the shifts and the linemates: which lines and pairs work best together, and who plays against whom.
* Visualisations built from the puck coordinates given for each event, such as shot maps.
* Machine learning to predict results, as [MoneyPuck](https://moneypuck.com) does.
