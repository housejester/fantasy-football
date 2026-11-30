# fantasy-football

A Credible data app over the 2026 NFL season: the week's top scorers, how
scoring rules change positional ranks, and waiver targets from usage, expected
points and what leagues are adding.

```
fantasy.malloy                  the model (sources, scoring formats, views), reading nfl.table(...)
scripts/fetch.py                pulls nflverse, ffopportunity, Sleeper and DynastyProcess into data/,
                                and with --load nfl replaces those tables in Credible
public/index.html               the data app (Publisher.query against fantasy.malloy)
.github/workflows/daily-refresh.yml   runs fetch.py --load nfl every day at 13:00 UTC
```

## Data refresh

The tables live in `nfl`, a Credible-managed database in the package's
environment, and the workflow replaces them every morning. The package reads the
database directly, so new data shows without publishing a new version. nflverse
republishes the whole season every day, so nothing accumulates and `data/` is
not kept in git.

The workflow needs one secret, `CRED_TOKEN`: a group access token for the
`ff-sync` group in the `jimmeh` staging org, which has modeler on the
`fantasy-football` environment.

By hand:

```
pip install duckdb
python scripts/fetch.py --load nfl
```

`--load` acts on whatever Credible cell and environment `cred` is pinned to in
this directory (`cred init`); check `cred status` first.

## Notes

- `week` is a reserved word in Malloy, so the week column is `week_number`.
- The page reads the data's season, latest week and fetch time from the `meta` table.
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
