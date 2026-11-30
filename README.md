# fantasy-football

A Credible data app over the 2026 NFL season: the week's top scorers, how
scoring rules change positional ranks, and waiver targets from usage, expected
points and what leagues are adding.

```
fantasy.malloy      the model (sources, scoring formats, views)
data/*.parquet      the data, rebuilt by scripts/fetch.py
scripts/fetch.py    pulls nflverse, ffopportunity, Sleeper and DynastyProcess
public/index.html   the data app (Publisher.query against fantasy.malloy)
public/meta.json    season, latest week and fetch time, written by fetch.py
```

## Refresh the data

```
pip install duckdb
python scripts/fetch.py
```

Then publish a new version of the package. Run it after Monday night's game for
a complete week, and again mid-week for fresh Sleeper adds and injury reports.

## Preview locally

With a `publisher.config.json` whose environment `demo` points at this
directory:

```
npx @malloy-publisher/server@0.18.8 --server_root <dir with the config> --watch-env demo
```

Open http://localhost:4000/environments/demo/packages/fantasy-football/.

## Notes

- `week` is a reserved word in Malloy, so the week column is `week_number`.
- `weeks_ago` counts back from the latest week in the data; the latest week is
  partial until Monday night's game is final.
- Full PPR is nflverse's `fantasy_points_ppr` (checked against the raw stats);
  the other formats are adjustments to it in the model.
- `rostered_pct` is FantasyPros' average across platforms, from DynastyProcess's
  weekly scrape. It is null for players FantasyPros did not rank that week.
- Sleeper's trending endpoint returns its top 100 only, so a null add count
  means "not in the top 100", not zero.

## Data sources and licenses

The code is MIT (see LICENSE). The files in `data/` are derived from public
sources that keep their own terms; credit them when you reuse the data:

- [nflverse-data](https://github.com/nflverse/nflverse-data): stats, snaps, injuries, depth charts, schedule
- [ffopportunity](https://github.com/ffverse/ffopportunity): expected fantasy points
- [Sleeper API](https://docs.sleeper.com/): trending adds and drops
- [DynastyProcess data](https://github.com/dynastyprocess/data): player ID crosswalk and FantasyPros weekly ranks and % rostered

`public/vendor/chart.umd.js` is Chart.js 4.5.0 (MIT).
