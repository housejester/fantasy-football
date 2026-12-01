"""Refresh the app's data from free public sources.

Writes parquet into ../data/ and, with --load <database>, replaces those tables in
the Credible database the model reads:

  player_week.parquet  one row per skill player per week: box score, expected
                       points (ffopportunity) and offensive snap share
  players.parquet      ID crosswalk (nflverse gsis_id <-> Sleeper id) + bio
  market.parquet       one row per player: Sleeper trending adds/drops (24h, 7d)
                       and the FantasyPros weekly snapshot (expert rank, average
                       % rostered) from DynastyProcess
  injuries.parquet     the latest week's injury report
  depth.parquet        the latest offensive depth chart
  schedule.parquet     the season's games, played and upcoming

  meta.parquet         season, latest week, Sleeper's week and the fetch time

Run: python scripts/fetch.py [--season 2026] [--load nfl]
Needs only `duckdb` (pip install duckdb).
"""

import argparse
import datetime as dt
import json
import pathlib
import os
import time
import urllib.error
import urllib.request

import duckdb

NFLVERSE = "https://github.com/nflverse/nflverse-data/releases/download"
FFOPP = "https://github.com/ffverse/ffopportunity/releases/download/latest-data"
DP_IDS = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/db_playerids.csv"
DP_FP_WEEKLY = "https://raw.githubusercontent.com/dynastyprocess/data/master/files/fp_latest_weekly.csv"
GAMES ="https://raw.githubusercontent.com/nflverse/nfldata/master/data/games.csv"
SLEEPER = "https://api.sleeper.app/v1"
SKILL = "('QB', 'RB', 'WR', 'TE')"
UA = {"User-Agent": "fantasy-football-data-app/0.1"}


def fetch(url: str, dest: pathlib.Path, attempts: int = 3) -> pathlib.Path:
    # GitHub release downloads redirect to a short-lived signed URL, which now and
    # then answers an expired-token error (HTTP 618); a fresh request gets a new one.
    for attempt in range(1, attempts + 1):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=120) as r:
                dest.write_bytes(r.read())
            return dest
        except (urllib.error.HTTPError, urllib.error.URLError) as e:
            if attempt == attempts:
                raise
            print(f"retrying {url} after {e}")
            time.sleep(5 * attempt)
    return dest


def sleeper_json(path: str):
    req = urllib.request.Request(f"{SLEEPER}{path}", headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--season", type=int)
    ap.add_argument("--load", metavar="DATABASE", help="replace the tables in this Credible database")
    ap.add_argument("--cred", default="cred", help="cred CLI command")
    args = ap.parse_args()

    root = pathlib.Path(__file__).resolve().parent.parent
    out = root / "data"
    raw = root / ".raw"
    out.mkdir(exist_ok=True)
    raw.mkdir(exist_ok=True)

    state = sleeper_json("/state/nfl")
    season = args.season or int(state["season"])
    s = season

    files = {
        "stats": fetch(f"{NFLVERSE}/stats_player/stats_player_week_{s}.csv.gz", raw / "stats.csv.gz"),
        "ep": fetch(f"{FFOPP}/ep_weekly_{s}.csv", raw / "ep.csv"),
        "snaps": fetch(f"{NFLVERSE}/snap_counts/snap_counts_{s}.csv.gz", raw / "snaps.csv.gz"),
        "inj": fetch(f"{NFLVERSE}/injuries/injuries_{s}.csv.gz", raw / "inj.csv.gz"),
        "depth": fetch(f"{NFLVERSE}/depth_charts/depth_charts_{s}.csv.gz", raw / "depth.csv.gz"),
        "ids": fetch(DP_IDS, raw / "ids.csv"),
        "games": fetch(GAMES, raw / "games.csv"),
        "fp": fetch(DP_FP_WEEKLY, raw / "fp_weekly.csv"),
    }

    trending = []
    for kind in ("add", "drop"):
        for hours in (24, 168):
            for row in sleeper_json(f"/players/nfl/trending/{kind}?lookback_hours={hours}&limit=300"):
                trending.append({"sleeper_id": row["player_id"], "kind": kind,
                                 "lookback_hours": hours, "count": row["count"]})
    (raw / "trending.json").write_text(json.dumps(trending))

    con = duckdb.connect()
    con.execute(f"create view stats as select * from read_csv_auto('{files['stats']}')")
    con.execute(f"create view ep as select * from read_csv_auto('{files['ep']}')")
    con.execute(f"create view snaps as select * from read_csv_auto('{files['snaps']}')")
    # The crosswalk occasionally lists a gsis_id twice; keep the newest row so
    # every join through it stays one-to-one.
    con.execute(f"""
      create view ids as
      select * from read_csv_auto('{files['ids']}', all_varchar=true)
      where gsis_id is not null and gsis_id <> 'NA'
      qualify row_number() over (partition by gsis_id order by db_season desc nulls last) = 1
    """)
    con.execute(f"create view inj as select * from read_csv_auto('{files['inj']}', all_varchar=true)")
    con.execute(f"create view depth as select * from read_csv_auto('{files['depth']}', all_varchar=true)")
    con.execute(f"create view games as select * from read_csv_auto('{files['games']}')")

    latest = con.execute("select max(week) from stats where season_type = 'REG'").fetchone()[0]
    fetched_at = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()

    con.execute(f"""
      copy (
        select
          s.player_id, s.player_display_name as player_name, s.position, s.team,
          s.opponent_team as opponent, s.season, s.week as week_number,
          {latest} - s.week as weeks_ago,
          s.completions, s.attempts, s.passing_yards, s.passing_tds,
          s.passing_interceptions, s.sack_fumbles_lost, s.passing_2pt_conversions,
          s.passing_first_downs,
          s.carries, s.rushing_yards, s.rushing_tds, s.rushing_fumbles_lost,
          s.rushing_first_downs, s.rushing_2pt_conversions,
          s.targets, s.receptions, s.receiving_yards, s.receiving_tds,
          s.receiving_fumbles_lost, s.receiving_first_downs, s.receiving_2pt_conversions,
          s.receiving_air_yards, s.target_share, s.air_yards_share, s.wopr,
          s.special_teams_tds,
          s.fantasy_points as nflverse_points_std,
          s.fantasy_points_ppr as nflverse_points_ppr,
          e.total_fantasy_points_exp as expected_points_ppr,
          sn.offense_snaps, sn.offense_pct as snap_pct
        from stats s
        left join ep e on e.player_id = s.player_id and e.week = s.week and e.season = s.season
        left join ids on ids.gsis_id = s.player_id
        left join snaps sn on sn.pfr_player_id = ids.pfr_id and sn.week = s.week and sn.season = s.season
        where s.season_type = 'REG' and s.position in {SKILL}
      ) to '{out / "player_week.parquet"}' (format parquet)
    """)

    con.execute(f"""
      copy (
        select gsis_id as player_id, nullif(sleeper_id, 'NA') as sleeper_id, name, position, team,
               try_cast(age as double) as age, try_cast(draft_year as int) as draft_year
        from ids
        where gsis_id is not null and gsis_id <> 'NA' and position in {SKILL}
      ) to '{out / "players.parquet"}' (format parquet)
    """)

    # One row per player: Sleeper's trending lists (top 100 each) and the
    # FantasyPros weekly snapshot (expert rank + average % rostered), keyed by
    # gsis_id so the model joins it one-to-one.
    con.execute(f"create view fp as select * from read_csv_auto('{files['fp']}', all_varchar=true)")
    con.execute(f"create view tr as select * from read_json_auto('{raw / 'trending.json'}')")
    con.execute(f"""
      copy (
        select
          ids.gsis_id as player_id,
          max(case when tr.kind = 'add' and tr.lookback_hours = 24 then tr."count" end) as adds_24h,
          max(case when tr.kind = 'add' and tr.lookback_hours = 168 then tr."count" end) as adds_7d,
          max(case when tr.kind = 'drop' and tr.lookback_hours = 24 then tr."count" end) as drops_24h,
          max(case when tr.kind = 'drop' and tr.lookback_hours = 168 then tr."count" end) as drops_7d,
          any_value(try_cast(fp.player_owned_avg as double)) as rostered_pct,
          any_value(try_cast(fp.ecr as double)) as expert_rank,
          any_value(fp.pos_rank) as expert_pos_rank,
          any_value(fp.player_opponent) as next_opponent,
          any_value(fp.scrape_date) as rankings_date,
          timestamp '{fetched_at[:19]}' as fetched_at
        from ids
        left join tr on tr.sleeper_id = ids.sleeper_id
        left join fp on fp.fantasypros_id = ids.fantasypros_id and fp.page in ('qb', 'ppr-rb', 'ppr-wr', 'ppr-te')
        where ids.position in {SKILL} and ids.gsis_id <> 'NA'
        group by ids.gsis_id
        having count(tr.sleeper_id) > 0 or count(fp.fantasypros_id) > 0
      ) to '{out / "market.parquet"}' (format parquet)
    """)

    con.execute(f"""
      copy (
        select gsis_id as player_id, full_name as player_name, team, position,
               try_cast(week as int) as week_number, report_status, report_primary_injury,
               practice_status
        from inj
        where position in {SKILL}
          and try_cast(week as int) = (select max(try_cast(week as int)) from inj)
      ) to '{out / "injuries.parquet"}' (format parquet)
    """)

    con.execute(f"""
      copy (
        select gsis_id as player_id, player_name, team, pos_abb as depth_position,
               try_cast(pos_rank as int) as depth_rank, dt as as_of
        from depth
        where dt = (select max(dt) from depth) and pos_abb in {SKILL}
      ) to '{out / "depth.parquet"}' (format parquet)
    """)

    con.execute(f"""
      copy (
        select game_id, season, week as week_number, gameday, home_team, away_team, home_score, away_score,
               spread_line, total_line
        from games where season = {s} and game_type = 'REG'
      ) to '{out / "schedule.parquet"}' (format parquet)
    """)

    meta = {"season": s, "latest_week": latest, "sleeper_week": state["week"], "fetched_at": fetched_at}
    # Loaded as a table so the page can say how fresh the data is.
    con.execute(f"""
      copy (select {s} as season, {latest} as latest_week, {state['week']} as sleeper_week,
                   timestamptz '{fetched_at}' as fetched_at)
      to '{out / "meta.parquet"}' (format parquet)
    """)
    for f in sorted(out.glob("*.parquet")):
        n = con.execute(f"select count(*) from '{f}'").fetchone()[0]
        print(f"{f.name:22} {n:>7} rows")
    print(json.dumps(meta))

    if args.load:
        # Replace each table in the Credible database the model reads (nfl.table(...))
        # through the control plane's table and load API (credible.py), in CRED_ORG /
        # CRED_ENV on CRED_CELL (default jimmeh / fantasy-football on staging).
        from credible import Credible
        os.environ.setdefault("CRED_ORG", "jimmeh")
        os.environ.setdefault("CRED_ENV", "fantasy-football")
        cred = Credible(cred=args.cred)
        for f in sorted(out.glob("*.parquet")):
            cred.put_table(args.load, f.stem)
            cred.load(args.load, f.stem, [f], mode="replace")
            print(f"{args.load}.{f.stem}: replaced")


if __name__ == "__main__":
    main()
