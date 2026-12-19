# Kapacitet+

Kapacitet+ does two jobs a distribution system operator (DSO) otherwise does by hand, each with its
method written down: it publishes how much new solar and new load each substation's low-voltage
network takes, run after run, and it answers each connection request against that. Behind both is
one study: every hour of eleven weather years run through the network's own model, the hours that
come close to a limit checked with a full nonlinear power flow, and the result set beside the
worst-case static study a DSO uses today. The gain in capacity that study finds is measured on each
network and depends on the static method it is set against; the time the two jobs take is measured
too ([What it saves a DSO](#what-it-saves-a-dso)).

The reference network is **Smedslätten, Bromma (Stockholm, SE3)**: 120 real villas around a
substation that OpenStreetMap maps at Smedslättsvägen 71A. Buildings, streets, weather, prices
and national volumes are real data; the cables, the transformer and household behaviour are
modelled, and the interface labels which is which on every screen. A DSO's own network comes in
as four CSV tables or as CGMES ([Running it on someone else's network](#running-it-on-someone-elses-network)).

## What it saves a DSO

What a small DSO buys is not doing two jobs by hand: the publication of each substation's free
capacity, run after run, and the study behind each connection request, each with the method
written down. The program's own times, measured with `tools/timings.py` on the reference network
(120 houses, 11 weather years) on a laptop with 12 logical cores and 16 GB of memory and nothing
else computing, the median of three runs ([docs/timings.json](docs/timings.json)):

| The answer | The program's time |
|---|---|
| A connection request (10 kWp of solar, an 11 kW charger and a heat pump at the house furthest from the substation), checked at both ends of the MV band, the reference year verified hour by hour | 0.9 s |
| The same request verified in all 11 weather years, as its approval in the queue is | 4.2 s |
| A new connection point at the substation's busbar (30 kW of solar, 22 kW of load) | 28 s |
| The capacity report as a PDF | 0.5 s |
| One substation of 26–27 customers built in full for a quarter's publication, in its own process; collecting and publishing the run take 2 s more ([docs/study-scale.md](docs/study-scale.md)) | 67–96 s |

How long the same answers take by hand today is what the interviews with DSOs are to measure; no
figure for it is given here until they have.

## What it does with a DSO's network

- **Hosting capacity, hour by hour.** Houses add solar one after another, in 20 seeded orders,
  until an hour of the weather record breaks a limit: a voltage, a cable or the transformer. What
  the hourly study connects needs no control at all, so it is connected firm.
- **Consumption capacity.** The same search on the import side, for home chargers, heat pumps and
  constant loads, set against the static convention of counting each new device as a constant load
  of its rating.
- **A connection request in seconds.** Solar (the panels and the inverter's own rating), an EV
  charger of any power, a heat pump or another main fuse at one address is run through the static
  study and the hourly study: every weather year with all it asks for, at both ends of the MV
  band. A fuse upgrade is set against the new load that connection point takes. A request either
  study connects firm is approved in a queue that checks every weather year again with the full
  power flow, and the next request meets the grid with it in place. Where a network comes with its
  equipment records (`equipment.csv`), a request meets the grid as it is today, the solar on record
  and nobody added, plus what the queue has approved; a network without records, like the reference
  one, has only the planning situation, the street filled to the static study's limit, and the
  screen calls it that.
- **A new connection point.** A house on an empty plot, a garage, a charging point or a small solar
  farm on a new service cable from a cabinet or from the substation's busbar (*Study > New
  connection point…*): the largest production and the largest load every hour of the record takes,
  at both ends of the MV band, what the static study says, and, above what every hour takes, the
  hours and the energy a connection with conditions would be held back in each weather year. That
  is the figure whoever connects needs before an agreement is signed, and the lender who finances it.
  Each assessment is kept and sealed as a **connection study** (`data/requests/newpoints/`) with its
  own report, as PDF in English or Swedish and as DOCX: the firm size and the static one, the energy
  held back in the median year and in the worst year in ten, when in the year and the day, how deep
  and how long, the limit that holds it back and the way from the substation to the point, how much
  a smaller connection or a margin kept by the grid company changes it, and what the energy held back
  was worth at the day-ahead prices; and every hour held back as a CSV file
  (`GET /api/v1/newpoint/{id}/report.pdf`, `report.docx`, `hours.csv`). Each hour held back is given
  the grid's own room, searched with the nonlinear power flow (`engine/curtailment.py`).
  A study holds back only the connection it studies. Asked with **another connection beside it**, it
  also says who is held back first under the two rules agreements use (`engine/sharing.py`): the
  newest first, in each order of arrival, and equal shares, with the connection's range from first in
  line to last, and each rule's outcome checked as a whole against the grid without the connections.
- **The DSO's own criteria, and a run from the app.** The static method a DSO already trusts (its
  solar factor, its summer load, its limits on loading and voltage rise) is stated in *Study
  criteria…*; *Study > Run* computes the project again with it, in a process of its own with its
  progress on screen, and every computation is kept as a case with what it was computed with.
- **The DSO's options of a study.** What a planner otherwise assumes by hand is an input: the
  conductor temperature the cables are taken at, a power factor required of new inverters, brief
  overloads of the transformer and the cables (hours a year, up to what share), the static study's
  consumption by Velander with the DSO's own constants, and the margin under the lower voltage
  limit, measured at each connection point from the households' load inside the hour (the default)
  or fixed. The sensitivity shows what each gives on the network, and the Capacity screen's
  *Without building* region the settings a DSO decides alone: the inverters' power factor, brief
  overloads and timers that spread the night charging, with the sign the network gives.
- **Its own decisions set against the study.** A CSV of the DSO's recent decisions on connection
  requests is assessed case by case as a request is today (*Results > The DSO's recent
  decisions…*), and where the DSO and the hourly study agree and differ is listed and put in the
  report.
- **A report to file.** Each computation leaves a numbered PDF report, in Swedish and English: the
  network, the criteria with their basis, the capacity order by order, the transformer's year, the
  feeders, the most loaded sections, the consumption and the sensitivity
  ([The capacity report](#the-capacity-report)). A study's run and a request's record come as PDF
  too, with the DSO's name and logo where it set them, and a kept report can be sealed in the
  evidence chain.
- **Many substations.** A study builds a DSO's stations, each in its own process, then collects,
  reviews, signs and publishes a quarter's run, from the start window or with `kapacitet study`
  ([A study of many stations](#a-study-of-many-stations)). Any substation opens as a project of its
  own, with its map, its feeders and its requests.
- **Medium voltage.** Nothing in the power flow is low-voltage. *New project…* offers pandapower's
  CIGRE medium-voltage benchmark as an example network (a 20 kV feeder behind a 25 MVA transformer,
  its points' load the synthetic households scaled to the benchmark's peaks), built as a project of
  its own with the limits of a medium-voltage study in its `study.toml` (`[assumptions]`: the
  example's placeholders, which a DSO's own replace). Its screens are what each 20 kV bus takes of new
  generation and new load in every hour of the record at both ends of its HV band (`engine/mv.py`,
  `GET /mv-capacity`), and a new connection point sized in megawatts, a battery's flat export
  included, with the hours a connection with conditions would be held back in each weather year.
  `tools/mv_case.py` runs the same as a script ([docs/mv-first-case.md](docs/mv-first-case.md)). A
  DSO's own medium-voltage network comes in through the same contract: a transformer rated 1 kV or
  more on its secondary makes the export a medium-voltage network, whose `customers.csv` lists the
  connection points with their `peak_kw` (no fuse), whose cables have no default type, and which is
  built as a medium-voltage project ([docs/network-export-contract.md](docs/network-export-contract.md)).
  Its network is the DSO's; each point's hourly load is the synthetic households' shape scaled to its
  peak, and the screen says so.

The dynamic operating envelopes, the Sweden screen, the 2030 scenarios and the applicant's portal
stay in the code and are off unless an installation switches them on
([What is switched on](#what-is-switched-on)). The envelopes are an
[experimental module](#experimental-module-dynamic-operating-envelopes).

## The reference figures

Median over 20 seeded adoption orders and 11 weather years (2015–2025), transformer 0.4 MVA. Each
capacity is the lower of the two ends of the planning band of the MV voltage, 0.98 and 1.06 pu; on
this network the low end binds in 11 orders and the high end in 9. In the order the screens show,
the next house would take the transformer to 100.7 % in one hour of 2017, at the low end. The
network is the one the builder lays with each feeder's head fuse sized to clear a fault at its far
end; two long feeders take a heavier cable for it (`kapacitet design`).

| Method | Solar connected | Houses |
|---|---|---|
| Static study, worst case | **371 kW AC** (P10–P90 310–404) | 46 |
| Real hours, no control (every hour of 11 years within limits) | 538 kW (462–546) | 64.5 |

The hourly study connects **40 % more solar** than the static study in the median adoption order,
and from 31 % to 68 % across the 20 orders, firm and without any control, because it checks the
hours the network really has instead of one worst case built from the strongest sun and the lowest
load.

That gain is measured against a static study that counts every system at its full AC rating at
once. A DSO whose own method already allows for coincidence will see less: in the order the
sensitivity is run on, the gain is 39 %, and it falls to 35 % with solar at 0.9 × its rating in
the static study and to 14 % at 0.8 (`tornado.json`). The model's own solar peaks at 86 % of the
fleet's AC rating in the eleven years (`validation.json`): a static method that counts solar near
that share leaves less for an hourly study to add. *Study criteria…* states a DSO's own static
method, and the comparison is then made against that one.

Two settings a DSO decides alone are computed on the same network (*Without building* on the
Capacity screen). New inverters absorbing reactive power at cos φ 0.95 move the hourly study of the
sensitivity's order from 511 to 498 kW: the voltage at the high end of the band is relieved, and the
low end, where the transformer carries the reactive power as well, binds instead. Admitting brief
overloads of the transformer, 10 or 50 hours a year up to 120 %, changes nothing in that order,
where the voltage binds. Timers that start the cars at night are the table below: the same
chargers, another count.

| New 11 kW home chargers, by how the new cars charge | Fit before an hour breaks a limit |
|---|---|
| Static convention: every new charger at 11 kW in every hour | 2 |
| Uncontrolled: each car starts when it is plugged in | 21.5 (P10–P90 14.9–29.1) |
| Timers that follow the night price: every car starts at 01:00 | 31.5 (28.8–34.0) |
| Timers spread over the night: each car starts between 23:00 and 03:00 | 82 (73.0–86.1) |

The same street, the same charger and the same energy per car: what moves the count is when the
cars start, so the capacity for new consumption is published per charging rule, not as one figure
(`consumption.json`; every count is solved on every hour of the record, at the low end of the MV
band). The night rows are optimistic: the synthetic households draw 33 % of their mean load at
night where the area's measured profile draws 74 %. New heat pumps, each sized to its house's heat
demand: 7 (P10–P90 6–8).

Every number above is computed by this repository — nothing in the interface is typed in by hand.

## Experimental module: dynamic operating envelopes

Off by default (`KAPACITET_ENVELOPES=1` switches it on). A dynamic operating envelope is an export
limit for each house that changes hour by hour, verified with the full power flow. The module was
built to connect more solar than the hourly study; on this network and on three benchmark
networks, nothing that can be issued in advance does so (below, and
[docs/envelopes-by-network.md](docs/envelopes-by-network.md)), so the envelopes left the product's
pitch and the code stays, tested.

The envelope studies stand at the nominal MV voltage, 1.00 pu, not over the band, so the static and
the hourly study at that voltage are listed beside them; they are not the reference figures above.
Each envelope row says on which basis it was computed: with **perfect foresight** (each hour's
limit knows that hour: the planning bound) or **issued the day before** (what an operator can
issue the day before), and whether the 3 % curtailment budget holds for the installations
beyond the static limit together (**aggregate**) or for each one (**per installation**).

| Method, at 1.00 pu | Solar connected | Houses |
|---|---|---|
| Static study, worst case, at 1.00 pu | 413 kW (405–415) | 50 |
| Static study + fixed export cap at 3 % curtailment | 414 kW | 50.5 |
| Real hours, no control, at 1.00 pu | 553 kW (547–560) | 67 |
| Envelopes issued the day before, no forecast, 3 % aggregate | 512 kW (507–531) | 63 |
| Envelopes with perfect foresight, 3 % per installation | 658 kW (647–665) | 80 |
| **Envelopes with perfect foresight, 3 % aggregate** | **707 kW** (699–713) | 86 |

So what can be issued today, the day before, is **512 kW**, less than the **553 kW** the hourly
study connects with no control at all. With perfect foresight the same grid carries up to
**707 kW**, **1.7×** the static figure at that voltage, and the customers who join beyond the
static limit lose about **2–3 %** of their annual solar energy; the step from 553 to 707 kW is
what a forecast would have to buy. Without any control, the same 85 systems would push the
transformer above its rating in **124 hours** of 2025.

The 3 % threshold is an anchor, not an invention: German EnWG §11(2) *Spitzenkappung* lets a
DSO plan with up to 3 % of the annual energy of each installation curtailed. The headline holds
the 3 % to the **aggregate** of the installations beyond the static limit (all their curtailed
energy over all their solar energy), so some of them lose more than 3 % and others less.
`hosting_summary.json` also publishes the stricter basis that anchor describes, each
installation's own share over the 11 years held to 3 % (`doe_installation`, with the worst single
year reported beside it); `budget_basis` says which figure uses which. The full
curtailment-versus-capacity curve is on screen, not just that point.

Three findings worth a sentence each:

- **Which limit binds depends on the MV voltage.** With 1.00 pu at the substation (an
  assumption, not a measurement) and no control, the transformer binds and voltages stay at
  1.044 pu (limit 1.10); over the planning band the low end binds in 11 adoption orders and the
  high end in 9, which is why the reference figures are taken over the band. The band is also
  published as a sensitivity
  of the envelopes (`mv_band.json`; the envelopes stay at 1.00 pu): at its low end the
  published envelopes would overload the transformer in 27 hours (to 101.8 %), at its high end
  voltage binds in 188 hours. A measured MV voltage is the first thing to ask a DSO for.
- **Envelopes with perfect foresight beat reinforcement on the same asset.** 0.4 MVA with
  envelopes (707 kW, the perfect-foresight planning figure) carries more than a 0.63 MVA
  transformer studied statically (612 kW, sensitivity run, both at 1.00 pu). At Ei's standard
  costs that transformer alone costs 156–209 kSEK, as much as 71–96 years of the curtailment the
  envelopes impose, valued at spot prices. Issued the day before, the same deployment curtails far
  more (below), so the comparison is a planning figure, and the screen says so.
- **Fairness is free in this network.** Max-min, pro-rata, proportional-fair and max-total all
  curtail the same total energy (1.85 % in the showcase year) because one shared constraint
  binds; they only differ in *who* is curtailed (Jain index 0.60 → 0.96).

## Run it in the browser (GitHub Codespaces)

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/akamaxe/kapacitet-plus?quickstart=1)

Nothing to install: Kapacitet+ runs in a *codespace*, a computer in GitHub's cloud that opens in
the browser and that only you can reach. A free GitHub account includes 60 hours a month of it on
the two-core machine this one uses. Chrome or Edge work best.

1. Sign in to GitHub (a free account is enough) and open
   **<https://codespaces.new/akamaxe/kapacitet-plus?quickstart=1>**. Keep it as a bookmark: the same
   link reopens your codespace later.
2. Click **Create new codespace**. A code editor opens in the browser and sets everything up by
   itself, about five minutes the first time: the engine, the interface and the data, which it
   downloads from this repository's [data release](https://github.com/akamaxe/kapacitet-plus/releases/tag/data).
   You do not need to type anything.
3. If the editor asks whether you trust the authors of the files in this folder, choose
   **Trust Folder and Continue**. Kapacitet+ runs either way, but only then does the editor show
   what it is doing, and that is what keeps the codespace running while you use it.
4. Kapacitet+ opens in a new browser tab. If no tab opens, click **Ports** at the bottom of the
   editor, then the globe next to **Kapacitet+ (8000)**, and allow pop-ups for github.dev.
5. The next times, open the same link and click **Resume**: your codespace opens again in about a
   minute, with its data and the decisions you made in it.

While you use Kapacitet+, keep the editor tab open, even in the background: it shows what the app
is doing, and that is what keeps the codespace running. Once both tabs are closed it stops by
itself after 30 minutes and stops using your hours; <https://github.com/codespaces> lists it, to
stop or delete it. Its port is private to you: do not make it public, because Kapacitet+ has no
login. [docs/codespaces.md](docs/codespaces.md) says what to do when something goes wrong.

For whoever maintains it: the codespace is defined in `.devcontainer/`. `install.sh` builds the
engine and the interface when the codespace is created, `data.sh` downloads and unpacks the data
release, and `start.sh` starts the server each time the codespace starts (outside the editor, so
before the folder is trusted) and, each time someone opens it, keeps the server's log in a
terminal, which is what GitHub counts as activity. If the download fails, the setup page takes the
same file from the browser instead (`KAPACITET_SETUP_UPLOAD=1`, set in `devcontainer.json`).
`.github/workflows/devcontainer.yml` builds the codespace in CI whenever what it installs changes.

## Quickstart

Requires Python 3.12 and Node 20+ for the interface. The engine needs a combination of numpy,
scipy, pandas and pandapower that all four support, so it lives in its own virtual environment
rather than in whatever the machine happens to have; `constraints.txt` pins that combination and
says why.

```bash
python -m venv .venv                                           # once
.venv/Scripts/python -m pip install -c constraints.txt -e ".[dev]"   # Linux/macOS: .venv/bin/python
cd web && npm install && npm run build && cd ..                # the interface (writes web/dist)

.venv/Scripts/python -m kapacitet all      # fetch + build + profiles + compute (~15 min)
.venv/Scripts/python -m kapacitet serve    # http://127.0.0.1:8000  (API + UI on one port)
.venv/Scripts/python -m pytest             # the test suite; tests that need data skip without it
```

`python -m kapacitet all --quick` runs a reduced version (fewer years and adoption orders) in a
few minutes, for a first look or for CI.

### Without the pipeline

The computed data are published as the [data release](https://github.com/akamaxe/kapacitet-plus/releases/tag/data):
download `kapacitet-data.zip` and unpack it instead of running the 15-minute pipeline.

```bash
curl -LO https://github.com/akamaxe/kapacitet-plus/releases/download/data/kapacitet-data.zip
.venv/Scripts/python -m kapacitet unbundle kapacitet-data.zip --sha256   # then: serve
```

Whoever computes new results packs them and replaces the release's file (someone who only
wants to look needs no Node with `--web`):

```bash
.venv/Scripts/python -m kapacitet bundle --pin --out ../kapacitet-data.zip   # full: every screen and live requests
gh release upload data ../kapacitet-data.zip --clobber                         # publish it on the data release
.venv/Scripts/python -m kapacitet bundle --level lite --web                  # the published results only (~7 MB)
```

The bundle records a checksum and the modification time of every file, and `unbundle` checks
the sums and restores the times (the API dates each result by its files); it never overwrites
existing files unless asked with `--force`.

A copy unpacked from the release holds no saved assessment, application or decision: those are
the server's own records (`data/requests/`), and they never travel in a bundle. That makes it the
copy to show: a copy that has been tried on lists its trial evaluations and applications beside
the real figures, and nothing on screen says they were trials. To start one clean, stop the
server and move `data/requests/` and `data/keys/` away together (the seal chain verifies only with
its key), or point `KAPACITET_DATA_DIR` at a fresh unpack.

The release's file is pinned: `config/data-release.json`, committed with the code, holds its
sha256 and size. `bundle --pin` rewrites it, so commit that file in the same push as the upload.
`unbundle --sha256` refuses any other file (or give it a digest, `--expect-sha256 <hex>`), the codespace
checks its download the same way, and the setup page takes only the pinned file unless its server
sets `KAPACITET_SETUP_ANY_BUNDLE=1` (for a bundle you made yourself).

The release's file also carries a build-provenance attestation, made by the workflow
`attest-data.yml` after it checks the asset against that pin (run it from the Actions tab after each
upload; `--clobber` publishes no release event). With the GitHub CLI, check that a downloaded file is
the one this repository attested:

```bash
gh attestation verify kapacitet-data.zip -R akamaxe/kapacitet-plus
```

The codespace runs the same check when `gh` is there and reports it; the sha256 stays the check that
decides. On every push to `main`, the workflow `sbom.yml` leaves a CycloneDX SBOM of the Python pins
(`constraints.txt`) and of the interface's lockfile as artifacts of its run.

A bundle is never committed: the code is MIT, and the data,
derived from OpenStreetMap, are published separately under ODbL ([DATA-LICENSE.md](DATA-LICENSE.md)).
A lite bundle shows every result but cannot evaluate new requests, and the request screen says so.

A container runs the same thing with the data mounted, from a folder of the host or from a named
volume; CI builds it on every push:

```bash
docker build -t kapacitet .
mkdir -p data
docker run --user "$(id -u):$(id -g)" -p 127.0.0.1:8000:8000 -e KAPACITET_AUTH=off -v "$PWD/data:/app/data" kapacitet
docker run -p 127.0.0.1:8000:8000 -e KAPACITET_AUTH=off -v kapacitet-data:/app/data kapacitet   # or a named volume
```

Inside the container the server listens on 0.0.0.0, which is what Docker needs to forward the
port, so it starts only when `KAPACITET_AUTH` says whether sign-in is wanted: `oidc`
([docs/sso.md](docs/sso.md)) or `off`. These examples run it without sign-in, which is why the port
is published on 127.0.0.1 only: whoever reaches the port can use all of the API, approvals
included. Reaching it from another machine needs sign-in, or a reverse proxy with TLS and a login
in front. The server runs as an unprivileged user (uid 10001) and writes only to
`/app/data`. A folder of the host keeps its owner there, so the container runs as you (`--user`),
on a folder made beforehand (Docker would make a missing one as root); without that the server
reads the data but cannot save an evaluation, the queue or an application. A named volume starts
owned by uid 10001 and needs neither. A volume written by an image from before uid 10001 is root's:
hand it over once with `docker run --rm -u 0 -v kapacitet-data:/app/data kapacitet chown -R 10001:10001 /app/data`
(a folder of the host: `sudo chown -R "$(id -u):$(id -g)" data`). The container cannot tell that a
mounted folder is inside a git checkout, so it never gives the warning `serve` gives for an
operator's network there ([Networks in the app](#networks-in-the-app)): for a real network, mount a
named volume or a folder outside the checkout. Without data, the interface opens on a page that
lists the commands to run.

A copy without results can also take the data file from its setup page, in the browser, when
its server allows it (`KAPACITET_SETUP_UPLOAD=1`): only on the reference network and while the copy
has no results. The container takes it that way with
`docker run -p 127.0.0.1:8000:8000 -e KAPACITET_AUTH=off -e KAPACITET_SETUP_UPLOAD=1 kapacitet`.

Settings come from the environment: `KAPACITET_DATA_DIR` (another data folder),
`KAPACITET_HOME` (where the imported networks, `datasets/`, and `active.json` live; the data
folder by default), `KAPACITET_RAW_DIR` (the downloads; `raw/` in the data folder by default),
`KAPACITET_HOST` and `KAPACITET_PORT`, `KAPACITET_ALLOWED_HOSTS` (comma-separated names the server
answers to besides localhost, 127.0.0.1 and `[::1]`, such as its address on a LAN; `*` turns the
check off; a codespace's forwarded names are allowed by themselves), `KAPACITET_CORS_ORIGINS`
(comma-separated; cross-origin access is off by default), `KAPACITET_MAX_JOBS`,
`KAPACITET_MAX_QUEUED` and `KAPACITET_JOB_TIMEOUT_S` (live requests, below),
`KAPACITET_MAX_BUILDS` and `KAPACITET_BUILD_TIMEOUT_S` (builds of imported networks),
`KAPACITET_RETENTION_DAYS` (how long saved assessments are kept, [Privacy](#privacy-and-retention)),
`KAPACITET_SETUP_UPLOAD=1` (an empty copy takes its data bundle from the setup page),
`KAPACITET_SETUP_ANY_BUNDLE=1` (it takes any well-formed bundle, not only the pinned release),
`KAPACITET_TSA_URL`, `KAPACITET_TSA_CERT` and `KAPACITET_TSA_TIMEOUT_S` (RFC 3161 timestamps on the
seals, [below](#the-paperwork-the-agreement-leaves-behind)),
`KAPACITET_DATABASE_URL` (the server's state in PostgreSQL instead of `data/requests/`, below) and
`OTEL_EXPORTER_OTLP_ENDPOINT` or `KAPACITET_TELEMETRY=console` (traces and metrics with
OpenTelemetry, from the `telemetry` extra; off by default, with no address, reference code or
token in any of them: [docs/observability.md](docs/observability.md)).

The server keeps what it writes (the saved assessments, the queue, the applications log, the DSO's
settings, the seal chain and the market alternatives) in files under `data/requests/` unless
`KAPACITET_DATABASE_URL` names a PostgreSQL database. Then the same state is kept in tables, and
transactions take the place of the file locks: a queue decision holds the queue's row with
`SELECT ... FOR UPDATE`, so two servers sharing the database never reserve the same headroom twice.
`kapacitet db migrate` applies the schema, `db status` reports it, and `db import-files` and
`db export-files` copy a `data/requests/` folder in and back out byte for byte.
[docs/postgres.md](docs/postgres.md) has the setup and a `pg_dump` backup recipe.

A DSO runs an installation of its own: one image, data volume, database, sign-in app, seal key and
TSA settings per DSO, and nothing shared. [docs/deployment.md](docs/deployment.md) is the guide
and [deploy/instance.env.example](deploy/instance.env.example) lists every variable. `kapacitet
instance check` validates an installation and exits 1 on an error. `kapacitet instance backup`
takes a consistent backup, with the seal key apart and labelled secret, and `kapacitet instance
restore` puts it into an empty installation.

The DSO's planners and case handlers have a short manual in Swedish,
[docs/manual_sv.md](docs/manual_sv.md) ("Kort handbok för planerare och handläggare"): what each
screen and the portal are for, the daily round of an application, the quarterly or monthly
publication, Operation, the annual report and the evidence for Ei, the settings, sign-in and roles,
the evidence chain and backups. No native speaker has reviewed it yet, and every command it names
is checked against the CLI's help (`tests/test_manual_sv.py`).

Live evaluations share one pool: `KAPACITET_MAX_JOBS` (4) run at once, `KAPACITET_MAX_QUEUED` (8)
more wait their turn, and anything beyond is refused at once with 429 `busy`. One that waits is
told its place in line (a `queued` event on its stream, shown on screen). Each stops after
`KAPACITET_JOB_TIMEOUT_S` (120 s) of running, and `DELETE /api/v1/requests/{id}` (the portal's
`DELETE /api/v1/apply/evaluate/{id}`) stops one at the engine's next check; nothing of a stopped
evaluation is saved. One server writes a data folder at a time: it holds an OS lock on
`data/requests/server.lock`, so a second one started on the same folder refuses to start, and one
that crashed leaves nothing behind to clean up.

The API documentation is at `/docs`. A write (POST, PUT, DELETE) is taken only as JSON and, from
a browser, only from the server's own origin, which keeps another site's page from making one;
`api/guard.py` lists every write with what it changes, and limits how often one address may
evaluate (10 a minute) or write (30). Every response that carries results has a `provenance`
block: the sources behind it, when its own files were computed (`computed_at`), when
`results/meta.json` was last written (`full_run_at`: by any compute without `--only`, the extra
stage alone included) and which of its inputs are real and which synthetic.

Each file under `results/` also carries the block of the run that wrote it (`computed`: when, the
commit of this code and the library versions; `engine/stamp.py`), because a stage can be run again
alone after the code or a library has moved. A file written before the block existed has none, and
nothing fills one in afterwards. In the published release only `meta.json` and
`operation/index.json` say their versions: the rest will carry the block once they are computed
again.

### Commands

| Command | What it does |
|---|---|
| `kapacitet fetch` | Download and cache every external dataset, with a `manifest.json` recording URL, parameters, licence, timestamp, row count and SHA-256 |
| `kapacitet build` | Build the synthetic LV network on the real OSM neighbourhood (feeders, cabinets, service cables, transformer) |
| `kapacitet profiles` | Hourly weather, PV, household, heat-pump and EV profiles for every year |
| `kapacitet compute [--part capacity\|envelopes]` | The whole computation, or one of its two parts: `capacity` (the capacity per adoption order, the hourly study's deployment, the consumption capacity, the request's static baseline, the sensitivity of the static and the hourly study, the single-phase check, the validation and the protection) or `envelopes` (the envelopes per order and everything built on them: the showcase, the curve, the risk, the envelope baseline, the 2030 scenarios, the MV band, the forecast, the intraday replica, over-installation and operation) |
| `kapacitet compliance` | The audit trail and the annual filing a conditional agreement leaves behind |
| `kapacitet forecast` | What the published envelopes owe to perfect foresight, against a forecast-free alternative (also written to `results/forecast.json`) |
| `kapacitet redispatch-report [--year Y]` | The annual report on non-market-based redispatch (Regulation (EU) 2019/943, art. 13.4), on the day-ahead basis that is issued: `results/redispatch.json` and `redispatch_sv.txt` |
| `kapacitet meter-compliance [--from D1 --to D2] [--study DIR] [--synthetic [--inject CID:SHARE]]` | Every conditional agreement's metered export (15-minute readings in `processed/meters/`, summed to the hour, or hourly) against the day-ahead envelope of each hour, with the tolerance `compliance_tolerance_kw`: `results/meter_compliance.json` and `meter_compliance_sv.txt`. Without readings (the demo) it writes nothing; `--synthetic` checks a labelled synthetic fleet, the simulated export with the envelope applied, and `--inject` adds over-export to one house |
| `kapacitet method-dossier [--study DIR] [--out DIR]` | The method dossier for Ei, in Swedish: `method_dossier_sv.md`, with every value it cites, and its source, in `method_dossier.json` (in `results/`, or the study's folder) |
| `kapacitet metrics [--study DIR]` | The metrics an investor asks for that the product computes itself, each with its source file and period: `metrics.json`, `metrics.md` and `metrics_sv.md` (in `results/`, or the study's folder); also `GET /api/v1/kpis` |
| `kapacitet db migrate\|status\|import-files\|export-files` | The PostgreSQL store: apply the schema, report it, copy `data/requests/` in or back out ([docs/postgres.md](docs/postgres.md)) |
| `kapacitet instance check\|backup DIR\|restore DIR` | One installation per DSO: validate it (exit 1 on an error), back it up (`pg_dump` or `data/requests/`, the seal key apart and labelled secret), restore a backup into an empty one ([docs/deployment.md](docs/deployment.md)) |
| `kapacitet purge --older-than N` | Remove the saved assessments older than N days and erase their seals ([Privacy](#privacy-and-retention)) |
| `kapacitet serve` | FastAPI serving the API and the built interface on one port |
| `kapacitet study …` | A DSO's study of many secondary substations, each built in its own process (below) |
| `kapacitet all` | The four build steps in order |

Useful flags: `--site <key>` picks another neighbourhood from `config/site.toml`,
`--quick` shortens a compute run, `compute --part capacity` computes what an installation's four
screens read and nothing of the envelopes (`compute --part envelopes` adds them later), `compute --stage extra` recomputes only the stages that build
on the showcase (`compute --help` lists them), `--only foresight,phases` narrows that to a comma
list (it needs `--stage extra`), and `--workers 2` runs the parallel stages on fewer
processes when memory is short (six by default, four with `--stage extra`; `all` takes it too).
In `all`, `--only` names download sources (`all --only prices`): the build, the profiles and the
compute that follow still run whole.

`compute --stage extra --only overinstallation` writes `overinstallation.json`: for the
deployment points of `zcurve.json`, the energy the customers beyond the static limit produce and
lose to envelopes in every weather year, and its spot value in the years with price data. It is
the profit curve of connecting more than the static study allows.

`compute --stage extra --only mvband` writes `mv_band.json`, a sensitivity published beside the
figures above, which stay at an MV voltage of 1.00 pu. It takes the showcase order across the
planning band of that voltage (`mv_voltage_band_pu`, until it is measured) in steps of 0.02 pu.
At each level: the static, hourly and envelope capacity, searched as the tornado searches them;
the published envelopes, held in every hour of the reference year and solved again there; and
the curtailment of envelopes computed afresh at that level for the same customers. The tornado's
MV case takes the two ends of the same band. Of the published envelopes' counts,
`violation_hours` is the envelopes' own failure (hours with a non-firm export that break an
export limit the firm customers alone do not), while `export_violation_hours`,
`import_violation_hours` and `any_violation_hours` count every hour of the year that breaks a limit,
the ones the firm customers break by themselves included. A `--quick` run searches the reference
year only, so its `mv_band.json` is not comparable with a full one.

### Optional: ENTSO-E token

Prices come from [elprisetjustnu.se](https://www.elprisetjustnu.se) (free, no key, history from
November 2022 — attribution: *Elpriser tillhandahålls av Elpriset just nu.se*). With a personal
ENTSO-E Transparency token in `.env` (`ENTSOE_API_TOKEN=...`, see `.env.example`),
`fetch --only prices` also takes the weather years before 2023 (2015–2022) from ENTSO-E, in EUR
converted to SEK at the ECB's daily reference rate and averaged to hourly means; without it those
years are skipped with a log line. The business case's central figure is the mean over 2023–2025
(`[prices]` in `config/site.toml`, the current market regime) and its range spreads over every
weather year with prices; each response's `prices` block says which years and which source each
came from. ENTSO-E's raw XML never goes into a data bundle (`bundle.EXCLUDED`) until its licence
is decided, and the token never reaches a log line, the manifest or a bundle.

### What is switched on

An installation shows the hourly capacity, the connection requests and the method. Four parts stay
in the code, tested, and are off unless the server is started with them, so a DSO sees only what
it uses:

| Part | Switch | What it adds |
|---|---|---|
| Envelopes | `KAPACITET_FEATURES=envelopes`, or `KAPACITET_ENVELOPES=1` | the [experimental module](#experimental-module-dynamic-operating-envelopes): envelopes per house, the Operation screen, the annual report, the envelope scenario and the battery of a request, connecting on an envelope, the forecast and intraday sections of the method |
| Sweden | `KAPACITET_FEATURES=national` | the national screen |
| 2030 | `KAPACITET_FEATURES=scenarios` | the 2030 scenarios and their growth rates (the team's assumptions, without a source) |
| Portal | `KAPACITET_FEATURES=portal` | the [applicant's portal](#the-applicants-portal) (`#/apply`), its applications and the DSO's rule, on the Operation screen, which is called Applications where the envelopes are off |

`KAPACITET_FEATURES=envelopes,portal` names several and `KAPACITET_FEATURES=all` switches every
part on. `/api/v1/health` and `/meta` say which are on, `kapacitet instance check` reports them and
warns about a name that is no part, and a route of a part that is off answers 404 with the code
`feature_off`. Menus, the project tree, the search, the keys and the tour are built from the
screens that are on, and a link to a screen that is off opens the capacity screen.

Where the envelopes are off, the second answer to a request is the hourly study's: firm when no
hour of any weather year breaks a limit with all it asks for. The queue approves it on that basis
(`POST /api/v1/queue` with `decision: "hourly"`), checking every weather year again with the full
power flow, and keeps it as a firm connection with `basis: "hourly"`. A request cannot ask for the
envelope scenario or a battery then (the battery stores what an envelope curtails), and the map's
second scenario is the hourly study's deployment of the median order: computed the first time it is
asked for and kept in `requests/cache/hourly/`, so no data bundle has to change.

### Getting around

Start `python -m kapacitet serve` and open `http://127.0.0.1:8000`. It opens on the **start
window**, as the programs a network planner works in do: the projects on this server as a table,
the picked one as a data sheet, and one action to open it. A project is one low-voltage network
with its studies. The 120 houses of Smedslätten are the reference project; *New project…* makes
another in three steps (source, check, build) from a network export of four CSV tables, from one
of thirteen example networks (pandapower's low-voltage benchmark networks, which are synthetic and
say so), or from a project file; *Export (.zip)* writes a project as one. See
[Networks in the app](#networks-in-the-app).

Inside a project the frame is a workbench:

- **The bar** carries the logo (which leads back to the start window), six menus, the open
  project's name (which opens its properties) and the search. *File* makes, opens, imports and
  exports projects and prints; *View* has the two screens that look at the network, the project
  tree, the output window, full screen, the theme and the language; *Study* has the studies,
  *Run…*, which computes the project's capacity again in a process of its own and shows the stage
  it is on, *Study criteria…*, the DSO's static method and the limits both studies hold, and
  *Computation status…*, which says what is computed for the project, when, and the command that
  computes each part; *Results* has the method and *Study cases…*, every computation kept with its
  settings and its report; *Tools* has the search, the check of a
  network export, the DSO's settings and the key sheet; *Help* has the tour, the manual and what
  the program is. The menus are walked with the arrow keys, and fold into one sheet on a narrow
  window.
- **The project tree**, down the left, holds the network (its map, its transformer, its feeders and
  the houses on each), the studies, the results and the reference. A study opens its screen; a
  house is selected everywhere. **T** folds it to a rail of icons.
- **The output window** keeps what the program did for you, with its time: an evaluation and its
  stages, a project opened or built, a file sealed, every notice. It is closed until you ask for it:
  **O**, or the last line in the status bar.
- **The status bar** says whether the server answers and its version, a run that is computing and
  its stage, the project and its year, what is real and what is synthetic, the language
  (**EN**/**SV**) and the keys.

**The network is drawn two ways.** Where a screen draws it (the neighbourhood, the connection request,
the capacity screen), *Map | Diagram* at the top right of the drawing goes between the network where
it is, on the map, and the network by how it is connected, as a single-line diagram: the transformer
over the low-voltage busbar, each feeder hanging from it, every cable cabinet a bar with its outgoing
ways, every house on its service cable. The diagram is laid out by rule from the network's own tables
(`web/src/lib/sld.ts`), so nothing is placed by hand, and it is the map's twin: the same colours for
the hour on screen (cable loading, voltage or net power), the same house selected, the same card
under the pointer. Seen closer it writes the house numbers, then each cable's type and length and the
name of the bus it reaches. *View › Network as* and the key **V** do the same, and the choice is kept.
A medium-voltage project's capacity screen draws its network the same way, with what each bus takes
written at its bar.

Both drawings colour the network as a network tool does: every feeder in a colour of its own, its
cables and its cabinets alike, with its tag (F1, F2…) at its head and each cabinet a dot with its
name from near, while the houses keep the colours of what the screen says about them. The maps open in
plan, over a street map coloured as a city plan by day and with a scale bar, the houses flat on their
footprints and the substation named by its transformer; *Plan | 3D* (or *View › Map angle*) tilts
them with the houses raised. In the diagram each customer is a load, an arrowhead off its service
cable. On the neighbourhood, *Colour cables by: Loading* puts
the hour's loading on the cables instead of their feeder's colour.

**The network can be changed on its diagram.** *File › Edit network…* opens the network editor on the
open project's network: pick a bus, a cable, a customer or the transformer on the single-line diagram
and set its data beside it, add a cabinet, a feeder or a customer on a service cable from the bus that
is picked, put a cabinet into a cable, or remove a bus with everything beyond it. Every change can be
undone (Ctrl+Z). *File › Draw a new network…* starts from a transformer and its busbar instead. The
editor computes nothing and never changes the open project: *Save as a new project…* hands the network
to the same steps as any export (the check, the site, the build), so a variant is a project of its own
that can be compared with the one it came from. Its tables are the contract's four files
(`GET /api/v1/network/tables` gives the open network as those tables); a bus added in the editor has
no coordinates, so the map leaves it out and the diagram shows it.

**0** is the start window, **1**–**8** jump straight to a screen, Ctrl + arrow keys or
PageUp/PageDown step through them, **V** goes between the map and the single-line diagram, **F**
toggles full screen and **?** lists every key.

**Ctrl + K** is the way in if you know what you are looking for: it searches the eight screens,
all the project's houses by address — diacritics folded, so `slatt` finds Smedslättsvägen — and
what the menus do. Picking a house selects it everywhere.

The browser can install Kapacitet+ with a window and an icon of its own (in Chrome or Edge,
*Install Kapacitet+* in the address bar). It is the same page, served by the same
`kapacitet serve`: nothing is cached, and it works only while the server runs.

The interface opens on a white ground for new visitors; a designed night theme and the system
setting are in *View*, and the choice is remembered. **Static vs envelopes** opens with the network on the real
map in 3D: the houses raised by their floors and coloured by how their solar is connected, the
cables and the substation. Drag to move and turn it (the wheel zooms with Ctrl held, so the page
still scrolls), and click a house to test a connection there. A project made from tables has no
outlines and no cable routes: its houses are drawn as squares at their connection points and its
cables as straight lines, and an example network, whose layout is a drawing and not a place, is
shown on an empty ground.

In the twin, step an hour at a time, scrub the year (the strip reads out the hour under the
pointer), play at 1×/4×/8× speed, or return to the hour the transformer is most loaded without
control. The reset-view button restores the map camera. Under the year strip, **120 houses**
opens the neighbourhood as a table you can search and sort: address, feeder, connection, solar,
fuse, distance from the substation, and the voltage and net power of the hour on screen, read from
the same decoded state the map is painted from. Picking a row selects the house, and so does
clicking it on the map; either way the panel leads with it, with its feeder and its distance from
the substation, and offers a connection request for it.

The connection request asks for the house first, the size second and the grid situation last.
The answer comes into view by itself, and changing the request afterwards marks the answer as
out of date instead of removing it. Words of the trade, such as static study, envelope,
curtailment, CVaR, kWp and pu, carry a short definition on hover, focus or tap.

The two long screens, **Static vs envelopes** and **Method & data**, carry a bar of their own at
the top of the scroller: their sections on the left, which follow the scroll and jump when
clicked, and the basis of every figure on that screen on the right. The model inputs are
searchable and sortable: filter by where a value comes from, or search a word in any column.

The address bar carries what you are looking at — `#/twin?hour=4000&scenario=uncontrolled&cid=14`
— so a view can be sent to someone and reproduce exactly. Every connection assessment is saved in
`data/requests/`, and on the request screen the address carries it (`#/request?cid=84&job=…`), so
an answer can be reopened, printed as a record, or downloaded hour by hour. Scrubbing the year does not fill your
history: only changing screen does. Charts retain their table alternatives, and
animations respect reduced-motion preferences. Use **Ctrl + Left/Right** or **PageUp/PageDown**
to navigate screens without affecting form fields.

1. **Sweden** — why this matters: production in the north, demand in the south, and connection
   queues as the new bottleneck.
2. **Neighbourhood** — the twin opens on the most loaded hour of 2025. Switch *No control*: the
   substation turns red, the transformer runs above its rating. Switch *With envelopes*: the same
   houses, always within limits. Drag the year strip to move through the year.
3. **Static vs envelopes** — the headline: 413 kW against 707 kW beside the network on the 3D
   map, what it costs in curtailment, and the hour-by-hour verification.
4. **Connection request** — click a house (or find it by address), ask for 15 kWp and an 11 kW
   charger, or add a heat pump or a battery, press *Evaluate*: the static study says no, the
   envelope says yes with this limit, this risk and this value. A charger or a heat pump is also
   checked against the house's own main fuse (its peak hour plus the new load, a single-phase
   charger on one phase), and the answer names the fuse subscription it would need.
   Approve it into the queue (*Connect with this envelope*), then ask for the house next door:
   it meets less headroom, because the approved house used it first. *Empty the queue* to start
   again. Every answer can be printed as a record or downloaded hour by hour.
5. **Operation** — the applications, each with the DSO's rule's proposal (a person decides
   unless the rule is switched on and signed: *Sign the rule…*), and what the DSO would issue:
   one house's limits for a day, in the day-ahead market's quarter-hours, issued the day before, beside the export it would make
   without them, and the file issued for its inverter. Below, the summer replayed in the shadow
   against a pilot's two tests, and a meter checked against the limits issued for it (try the
   synthetic day).
6. **Annual report** — what the DSO files with Ei: every curtailed hour, the part of the grid
   that was full, the 35 agreements, and each house's own record to read and download.
7. **2030 scenarios** — how far the neighbourhood can electrify before either method needs
   reinforcement.
8. **Method & data** — live status of every API, every assumption with its source, the validation
   charts, the forecast schemes, a check for your own network export, and the limitations.

New here? *Help > Guided tour* walks through these screens in two minutes.

## How it works

```
ingest/     SMHI STRÅNG + metobs, elprisetjustnu (or ENTSO-E), eSett, SCB, OSM Overpass
              -> data/raw + manifest.json (url, params, licence, sha256, fetched_at)
grid/       OSM buildings and streets -> street graph -> radial feeders from the mapped
              substation -> cabinets, service cables, fuses, transformer (pandapower)
profiles/   weather (hour-beginning means), PV (pvlib, roof geometry from footprints),
              households (CREST/richardsonpy pool), heat pumps (when2heat COP), EV charging
engine/     Z-bus power flow, static and time-series hosting capacity, envelopes with
              nonlinear verification, risk, live connection requests (solar, EV charger,
              heat pump, battery), the queue of approvals, 2030 scenarios, day-ahead
              schedules and the inverter's file (CSIP-AUS), the shadow season, meter checks
api/        FastAPI: precomputed payloads, SSE for live requests and approvals, the saved
              assessments (data/requests/), serves web/dist
web/        React + MapLibre + ECharts: 8 screens in English and Swedish (docs/glossary.md)
```

**Power flow.** A batched Z-bus fixed point `V = w + Z·conj(S/V)` on pandapower's exact model
(cable shunts, transformer tap and magnetising branch). On the reference network (165 buses) a
full year takes under two seconds on a laptop: the validation stage records each run's own time in
`validation.json` (`zbus_seconds_per_year`), which the Method screen shows. It stays within 1e-12 pu
of `pp.runpp` over the validation stage's 12 hours (`max_abs_dv_pu`), and the tests hold it to
1e-8 pu on a synthetic feeder and on the real network. Rebuilt in DIgSILENT PowerFactory from the
network data alone, the reference network agrees to within 2e-7 pu in bus voltage and 5e-4
percentage points in transformer loading over the year's peak export and import hours and eight more
([docs/validation-powerfactory.md](docs/validation-powerfactory.md), `tools/pf_crossval.py`).
OpenDSS, on the same hours, agrees to within 2.2e-5 pu and 2e-3 percentage points; that residual is
the transformer's no-load branch, which the two tools place differently, and without it the
agreement is 3.2e-8 pu ([docs/validation-opendss.md](docs/validation-opendss.md),
`tools/dss_crossval.py`, the `validation` extra; CI runs it on the tiny grid).

**Hosting capacity.** Static, for solar: the worst-case summer snapshot (PV at
`static_pv_factor` × its rating, the household load `static_load_rule` picks: the minimum daytime
summer load), on the export side only; `hosting_summary.json` writes that definition out as
`static_definition`. The winter snapshot (the record's demand peak) is the static consumption
capacity of each house. Time series: every hour of 11 weather years must be within limits, for
solar and, in `compute --stage extra --only consumption` (`consumption.json`), for consumption:
the load each house can add alone and how many new EV chargers, heat pumps or flat loads a street
takes. All use seeded adoption orders, so the result is a distribution, not a single number.

**Envelopes.** For each critical hour, non-firm customers get export limits from a linear model
(voltage sensitivities `S = Re Z` and a 0/1 downstream incidence for cables and transformer),
bounded by what each customer could actually export that hour. The linear solution is then
corrected against the nonlinear power flow: margins are tightened monotonically, and any hour
that still violates is scaled back by bisection. **Only verified envelopes are published**, and
the full-year re-check reports 0 violations.

**Live connection request.** Click a house, choose PV and a charger: the static verdict, the
residual envelope for 11 years, a nonlinear check of the binding hours, weather risk from a
weekly block bootstrap and the value at SE3 spot prices — streamed stage by stage over SSE,
typically in about a second.

## Data sources

| Data | Source | Licence / note |
|---|---|---|
| Irradiance (GHI, DNI, DHI), hourly 2015–2025 | SMHI STRÅNG point API | CC BY 4.0 |
| Air temperature, hourly | SMHI metobs, station 97200 Stockholm-Bromma | CC BY 4.0 |
| Day-ahead prices SE1–SE4 | elprisetjustnu.se (ENTSO-E data) | free API, attribution requested |
| Day-ahead prices SE3 2015–2022 (optional, token) | ENTSO-E Transparency Platform, EUR/SEK from the ECB | ENTSO-E terms (raw XML not bundled); ECB: reuse with the source acknowledged |
| Production and consumption per zone | eSett Open Data (EXP15/16), load profile EXP18 | open data |
| Household size mix | SCB PxWeb | CC0 |
| Buildings, streets, substation position | OpenStreetMap via Overpass | ODbL — share-alike applies to derived data |
| Bidding-zone geometry | entsoe-py | MIT |
| Basemap | OpenFreeMap / OpenMapTiles | ODbL |
| Capacity maps (Svk, Vattenfall, Ellevio) | linked and cited only, never scraped | — |
| LV cables, cabinets, transformer, fuses, household/EV/heat-pump behaviour | modelled here | synthetic, labelled in the UI |

The maps' background is asked of OpenFreeMap unless the installation names its own style
(`KAPACITET_MAP_TILES=<light style URL>|<dark style URL>`, with its credit in
`KAPACITET_MAP_ATTRIBUTION`) or none (`KAPACITET_MAP_TILES=off`), so a DSO decides which server learns
what its planners look at; *View > Map background* turns it off for one person. Without a background
the modelled layers draw on a plain ground ([docs/deployment.md](docs/deployment.md)).

Model inputs live in `config/assumptions.toml`, each with a value, unit, label,
tag and source; the Method screen shows them all with links, and the tests fail if any of them
loses its source.

## Tests

```bash
python -m pytest
```

They check the things the demo claims: the Z-bus solver against pandapower, the water-filling
allocation against a lexicographic max-min LP written independently for the test, the
conservativeness of the linear screens (they may never miss a violating hour), that published
envelopes verify with the nonlinear power flow, that a planning state issued a day ahead
dominates the year it plans, the radiality of the built network, the parsers
on offline fixtures, the API contract, and that the published results are internally consistent.
The solver, screen and envelope tests run on a tiny synthetic grid committed in
`tests/fixtures/grid_tiny` (twenty houses, a 0.1 MVA transformer, a feeder long enough for the
voltage to bind), with synthetic profiles written at test time, so they run on a fresh clone and
in CI; where the pipeline output exists they run on the reference network as well. The other tests
that need pipeline output skip themselves on a fresh clone. With `KAPACITET_TEST_DATABASE_URL` set
to a test database, the server-state tests run on PostgreSQL as well (docs/postgres.md).

The property tests (`tests/test_properties_*.py`, with Hypothesis) draw the cases nobody chose:
random radial grids written in the import contract and built by the importer, with load and
generation at the edge of a limit across the MV band 0.98-1.06 pu (the screens never skip an hour
the nonlinear check flags); allocation problems (no rule gives a customer more than its cap or a
limit more than its verified capacity, and more capacity never makes a rule's own aim worse);
writes cut at any point (no reader sees a partial file); the envelopes of any day, the days the
clocks change included (no interval of a schedule, nor the inverter's XML, carries a limit above
its hour's verified envelope); and sequences of decisions in the queue (the grid with every
approved house breaks no limit the baseline was within). By default they are derandomized and
bounded, so CI tries the same examples on every push; for a longer hunt on your own machine:

```bash
python -m pytest tests/test_properties_*.py --hypothesis-profile=deep   # random, twenty times the examples
```

The interface has its own, in `web/`:

```bash
npm run test:unit        # Vitest: formatting, dictionaries, the URL rule, the menus, the project tree, the output window
npm run test:e2e         # Playwright on a fresh clone's view: the API with an empty data folder
npm run test:e2e:local   # Playwright on this machine's computed data (reuses a server on :8130)
npm run perf             # what the opening screen costs a first visit (bytes, requests, LCP; docs/perf.md)
```

Playwright drives the Chrome already installed on the machine (`channel: "chrome"`), so nothing
downloads a browser; the end-to-end runs need `web/dist` built and the project's Python
(`KAPACITET_PY`, or `.venv` by default). The map's binary layout is pinned from both sides by one
golden file, `tests/fixtures/state_tiny.json`: the Python test encodes it and the Vitest test
decodes it.

## The capacity report

Every computation of a project's capacity keeps its report beside its results
(`data/processed/results/reports/<number>/`), as PDF in Swedish and in English, with `report.json`:
what it was computed with and its three headline figures. The number is
`KAP-<date of the computation>-<8 characters of the fingerprint of its inputs>`, and it is on every
page; the fingerprint covers the network's tables, the assumptions, the DSO's method profile and
the record (weather years and adoption orders). The same computation gives the same file byte for
byte, so a report can be sealed by its hash.

```bash
python -m kapacitet report --format pdf --lang sv      # or --lang en; --format docx for Word
```

*File > Export report (.pdf)* downloads it, `GET /api/v1/report.pdf?lang=sv` serves it and
`GET /api/v1/reports` lists the ones kept (*Results > Study cases…* in the app). The PDF needs
ReportLab, the optional extra `report` (`pip install -e ".[report]"`); without it the report is
DOCX only. One document model gives both files (`src/kapacitet/report/model.py`), and the report
computes nothing: every figure is read from `data/processed/results/`, the year's figures from
`report_data.json`, which the hourly deployment writes. It is a draft until a person signs it; the
block of signatures is on its first page. No native speaker has reviewed the Swedish, and the
report says so; `python tools/sv_review.py` writes all of the product's Swedish in one sheet for that
review, each text beside its English.

The same document model gives a study's run (`kapacitet report --study <dir> --run <run> --format pdf`,
or its link in the study's view) and a request's record (`GET /api/v1/requests/{id}/record.pdf`,
*Record (PDF)* under the answer). The reports kept with a project are in the project tree, under
*Reports*; *Seal the report* in *Study cases…* seals a kept one in the evidence chain by its hash, with
who did it and when (`POST /api/v1/reports/{number}/seal`). Where the installation has a report
signing key, sealing also writes each PDF signed inside (`GET /api/v1/reports/{number}/signed/{file}`):
a signature field and a detached CMS signature over the whole file but the signature itself, added as
an incremental update, so the report above it is the same bytes. It is a PAdES baseline signature (ETSI
EN 319 142-1, sub-filter `ETSI.CAdES.detached`): level B-B, the signer's certificate named in the
signed attributes by its hash (signing-certificate-v2) and the signing time in the signature
dictionary; and level B-T where `KAPACITET_TSA_URL` names a time-stamping authority, whose RFC 3161
token over the signature value goes inside it (the `timestamp` extra; an authority that cannot be
reached leaves B-B, and *Study cases…* shows each signed file's level); and level B-LT where the
certificates' revocation status can be had: the same update holds a document security store with the
certificates of the signer's and the authority's paths and, for each that is not a trust anchor, an
OCSP answer or else a CRL from the addresses its certificate names, each checked before it goes in.
The store is written before the signature, which covers it, because Edge's reader calls any revision
after a signature a change that breaks it. The key and certificate are the DSO's
(`KAPACITET_REPORT_SIGN_KEY`, `KAPACITET_REPORT_SIGN_CERT`, PEM) or a self-signed pair that
`kapacitet seals report-cert --name "<the DSO>"` makes beside the seal key; `kapacitet report --format
pdf --sign` signs from the command line. The tests verify each signature with openssl. A
self-signed certificate shows the file as intact and the signer as not trusted. B-LTA (an archive time
stamp renewed before its algorithms age) is not done.
Where the DSO has set its name and logo (the settings' `brand_name` and logo), they head every page.
The PDF is PDF/A-2b, an sRGB output intent and the XMP identification added as an incremental update:
veraPDF 1.30.4 passes every kind of report (the project's in both languages, a request's record, a
study's run, one with a DSO's letterhead and one signed inside), and `tests/test_report_pdfa.py` runs
it where `KAPACITET_VERAPDF` names its command (`verapdf --flavour 2b <file>` by hand).

## Running it on someone else's network

The engine does not have to stay on the reference neighbourhood. `src/kapacitet/importer/`
defines a four-file CSV contract an operator can produce from any GIS, and checks an export
against it before anyone promises a capacity:

```bash
.venv/Scripts/python -m kapacitet export-grid example/   # the contract, filled with our grid
.venv/Scripts/python -m kapacitet check  example/        # the data-quality report
.venv/Scripts/python -m kapacitet import example/        # replace the network with theirs
.venv/Scripts/python -m kapacitet profiles && .venv/Scripts/python -m kapacitet compute
```

The report is the point. It separates what stops the engine from what only costs accuracy,
and it prices the gap: a cable name it does not know is an error that names it, which an
optional `cable_types.csv` translates to a type of the catalogue of Swedish cables
(`config/cable_types_se.toml`, each type with its manufacturer's datasheet) or to its own data, or
which can be built as the site's default cable, an assumption the project then shows; missing
coordinates cost the map and nothing else, while no phase column means every service is
taken as three-phase, which on this grid with single-phase inverters reports 402 kW of static
hosting capacity where the median placement of unknown phases allows 225 kW. Errors, such as a cable to a bus that does not exist or a section of zero length,
stop the import rather than being guessed around, and every fallback that is applied is counted and printed next to the result.

The import is faithful, not approximate. Writing the reference network out in the contract and reading it back gives a network that is electrically the same one: voltages at the 120 services agree to 1e-14 pu and the transformer loading to 1e-13 per cent, so every stage after it returns the same answer by construction.

### Networks in the app

The same import runs from the start window, without touching the reference network: a network
made in the app is a **project**. *New project…* takes a name and a source (a network export, one
of the example networks of `GET /api/v1/templates`, or a project file), shows the data-quality
check and builds it: the four files are kept in `data/datasets/<id>/import/` with where they came
from, and a separate process builds the network in its own folder,
`python -m kapacitet dataset build <id> --workers 2` with `KAPACITET_DATA_DIR` on that folder and
`KAPACITET_RAW_DIR` on the reference network's downloads. It reads the export, copies the
reference network's household profiles, builds the profiles for every weather year and computes
the capacity part (`compute --part capacity`): the project is ready to open when it ends.

A project can have a **site of its own**: its position (the export's transformer, or typed) and its
bidding zone, which the user picks in the last step; nothing guesses the zone. Its build then has a
`site` step: the nearest SMHI station with air temperature for every weather year (from SMHI's list
of metobs stations), and the project's `study.toml` with that site layer, the one a study's station
has (`config._merge_study`). Its downloads go to `<project>/raw`, beside links to the reference
downloads that do not depend on the place: STRÅNG irradiance at its position, the station's
temperature and the zone's prices (ENTSO-E's before 2023 only with a token). The server that opens
it reads the same layer. `processed/site.json` says where each comes from, and the project's card
and the status bar say it too; the households are the reference network's synthetic pool. Without a
site, a project takes the reference site's weather and prices, and says so. Coordinates in SWEREF 99 TM
metres are converted to degrees, and the check says so. A *quick*
build (one weather year and fewer adoption orders in the computation) of the 12-house example
network takes under a minute. Where the envelopes are on, the start window then offers *Compute
envelope studies*, a second build (`dataset build <id> --part envelopes`,
`POST /api/v1/datasets/{id}/build?part=envelopes`) that adds the envelopes part, the redispatch
report and the fleet's compliance check included, and keeps the record of the first; rebuilding a
project that had them computes both parts again. `dataset.json` records each step and the parts
computed (`parts`), and `build.log` keeps the output.
One build runs at a time (`KAPACITET_MAX_BUILDS`), the network in use is never rebuilt under the
server that reads it (`in_use`), `POST /api/v1/datasets/{id}/cancel` stops a build and every
process it started, and one that runs past `KAPACITET_BUILD_TIMEOUT_S` (4 h) is stopped the next
time the networks are read. Typed by hand, `dataset build <id>` starts itself again in the
project's own folder, and a build refuses any other folder: every step writes into the data
folder of the process it runs in, and that must never be another network's. The stage commands
(`compute`, `forecast`, …) act on the folder they are typed in, which is the reference network's:
for a project made in the app, *Computation status…* and every "not computed" note name its own
build instead.

A project file (`GET /api/v1/datasets/{id}/project.zip`, *Export (.zip)*) is the project's four
tables, what it is (`project.json`) and the contract; results are not in it, and are computed
again where it is opened. An example network says it is synthetic wherever it shows: in the
project list, in the status bar's legend, on the printed records and in each response's
provenance.

`python -m kapacitet serve` runs the server as the child of a small supervisor. *Open project*
on a project the server is not on asks first, then writes `data/active.json` and has the server exit with code 75; the
supervisor starts it again on the network's folder, so no cache survives the switch. Switching
is refused without the supervisor (`KAPACITET_SUPERVISE=0` runs the server directly) and while an
evaluation or a decision is running, and it never happens by itself. Assessments, the queue and
applications belong to each network. A link made on an imported network carries `ds=<id>`; opened
while the server shows another network, it says so and switches nothing. An imported network has
its own grid, and the reference network's weather, prices and households (`/meta` says so).

An operator's network is the operator's data, and `data/` sits inside the git working tree, where
only `.gitignore` keeps it out of a commit. For a real network, point `KAPACITET_HOME` (where
`datasets/` and `active.json` live) and `KAPACITET_DATA_DIR` at a folder outside the checkout,
and move the reference network's data there (or `unbundle` the data release into it), or the
reference network opens empty. `serve` warns when an imported network is in use with its data
inside a git working tree, or when one is kept in a `datasets/` folder inside one, in use or not;
`tests/test_no_data_committed.py` fails when anything under `data/`, or a data file outside
`tests/fixtures/`, is tracked.

The API writes to three places: `data/requests/` of the network in use, `data/datasets/`, and the
studies' folder (`KAPACITET_STUDY_DIR`, by default `%USERPROFILE%\kapacitet-studies`), where the
studies made and built from the app live. A fourth, only on a copy without results and only when
`KAPACITET_SETUP_UPLOAD=1`: the data bundle uploaded from the setup page, unpacked into
`data/processed/` and `data/raw/` and nowhere else.

### A study of many stations

A DSO's network is hundreds of secondary substations, not one. A *study* is a folder of its own
that holds them, kept outside the code and outside any git work tree (by default
`%USERPROFILE%\kapacitet-studies\<id>`, or `KAPACITET_STUDY_DIR`), because it holds the DSO's data.
What a study costs in time, memory and disk, and how to measure it on another machine, is in
[docs/study-scale.md](docs/study-scale.md): twenty stations in quick mode took 15 minutes on a
laptop, with as many station processes at once as its free memory held.

In the app, the start window lists the studies of the studies' folder, and *New study…* makes the
demonstration (three synthetic stations), an empty study, or one from contract folders (a .zip with
one folder per station) or from CGMES files with their table of customers. The study's screen
builds the stations, shows each one's state, its capacity for generation and consumption, the limit
that binds and its margin, and takes a run through collect, review, sign, publish and compare, with
the files of the run to download. A study is read from its folder, so opening one restarts nothing,
and every step calls the code the command line calls (`api/studies.py`): what the app publishes is,
byte for byte, what `study publish` publishes (`tests/test_api_studies.py`).

```bash
.venv/Scripts/python -m kapacitet study demo  demo        # three synthetic stations, from pandapower's LV benchmarks
.venv/Scripts/python -m kapacitet study init  nb-2026     # an empty study with a study.toml of defaults
.venv/Scripts/python -m kapacitet study import nb-2026 --contract <folder> --station <id>
.venv/Scripts/python -m kapacitet study import nb-2026 --cim   # CGMES files instead: one station per LV transformer
.venv/Scripts/python -m kapacitet study fetch nb-2026     # SMHI weather and spot prices for the study's site
.venv/Scripts/python -m kapacitet study check nb-2026     # the contract's report, per station
.venv/Scripts/python -m kapacitet study build nb-2026 --quick
.venv/Scripts/python -m kapacitet study status nb-2026
.venv/Scripts/python -m kapacitet study collect nb-2026   # every station's figures, caps applied: runs/<run>/stations.parquet
.venv/Scripts/python -m kapacitet study validate nb-2026  # the model against the meters, dpPower and the DSO's static results
.venv/Scripts/python -m kapacitet study review nb-2026    # runs/<run>/review.csv, the least margin first
.venv/Scripts/python -m kapacitet study sign nb-2026 --by "name, role"
.venv/Scripts/python -m kapacitet study publish nb-2026   # runs/<run>/publication, with the embeddable map (UTKAST unless signed)
.venv/Scripts/python -m kapacitet study diff nb-2026 --from 2026Q3 --to 2026Q4
.venv/Scripts/python -m kapacitet study collect nb-2026 --run 2026-11   # a monthly run; diff --to 2026-11 compares with the run before
.venv/Scripts/python -m kapacitet study cases nb-2026 cases.csv --compare-decisions   # cases/<batch>/verdicts.csv, annexes, drafts
.venv/Scripts/python -m kapacitet study sync nb-2026 --approved approved.csv --pending pending.csv
.venv/Scripts/python -m kapacitet study sign-rule nb-2026 --by "name, role" --kinds pv,ev --max-pv-kwp 10 --valid-until 2027-06-30
.venv/Scripts/python -m kapacitet study portfolio nb-2026 --run 2026Q4   # runs/<quarter>/portfolio.csv: margins, risk and trend per station
.venv/Scripts/python -m kapacitet study options nb-2026 --run 2026Q4     # reinforce, connect with conditions or wait, priced from [costs]
.venv/Scripts/python -m kapacitet study devplan nb-2026 --run 2026Q4     # hourly profiles, flexibility need and ten-year investments (after options)
.venv/Scripts/python -m kapacitet study scenarios nb-2026 --run 2026Q4   # each station grown to [scenarios] year: capacity left per year
```

Every input file and column, and what each step of a quarter writes, is in
[docs/study-inputs.md](docs/study-inputs.md); `study init` writes the same list into `study.toml`.
A station's network comes in the four-file contract of
[docs/network-export-contract.md](docs/network-export-contract.md) (with the optional fifth table of
what is already connected), or as CGMES (below). A quarter runs in order: `import` and `fetch`, then
`check`, `build`, `collect` and `validate`, then `review`, `sign`, `publish` and `diff`; connection
cases (`cases`, Module 2) and the DSO's own list of approvals (`sync`) can run at any time on built
stations, and `sign-rule` says what the automatic rule may decide in them. `portfolio` and
`options` (the start of Module 4) read a collected quarter: per station its margins, risk and
trend, and the choice to reinforce now, connect with conditions or wait, priced with the DSO's own
contract prices in `study.toml [costs]` (a price left out is "not entered", and no option is
recommended without its inputs). `devplan` then writes the inputs of the network development plan
(EIFS 2026:4, cited by name only): hourly profiles with their P50 and P90 over the weather years,
the flexibility need today and in the DSO's own `[devplan]` scenario, and a ten-year investment list.
`scenarios` grows each station a year at a time to `[scenarios] year` from its own equipment and
meters, with the DSO's growth rates or, for a rate left out, labelled defaults from
`config/assumptions.toml`, and gives what is left of its published capacity each year; the
portfolio shows the last year in its trend column.

`study.toml` says where the weather comes from (lat/lon with the SMHI temperature station there),
the method's choices (percentile, curtailment basis, the consumption device), the MV band, what may
be disclosed and how the CSV files are written, and overrides of `config/assumptions.toml`; an
override must name an existing input that a station's build reads, its unit and its source. Each
station is one contract folder in `inputs/network/contract/<id>/` (with an `origin.json` that says
what produced it; without one the network is labelled unverified), split into `stations/<id>/`,
and is built by `kapacitet station build <id> --study <dir>`, a process of its own with
`KAPACITET_DATA_DIR` on the station's folder: a failing station marks only its own `station.json`,
and a station whose inputs (its network, the study's inputs, the weather and household profiles
it starts from), method and mode are unchanged is not built again. `station.json` records each
step, the digests of the inputs, the code's version and commit, and what is real, synthetic or
assumed. A study without a place of its own, or that has not fetched its weather, reuses copies of
the reference network's weather years, and says so; fetching makes its stations stale. The
household load is the synthetic profile pool, scaled when the study overrides
`household_kwh_per_year`, for every customer without enough meter readings (below). The demo's networks are
built by pandapower at run time and written through `importer/from_pandapower.py`, which turns the
LV island behind any pandapower transformer into the contract.

What is already connected goes in `inputs/equipment.csv`, the contract's optional fifth table
(`customer_id`, then PV kWp, AC rating and phase, battery, EV charger and its phases, heat pump,
source and date; `docs/network-export-contract.md`); a station takes the rows of its customers,
checked like the rest of the contract, into the `existing_*` columns of its customers, and an
inverter's recorded phase, like a single-phase service's, wins over the phase allocation rule.
The existing PV is firm in every scenario, at its own kWp and AC rating, and a recorded heat pump
or charger of a metered customer is taken to be in the metered load rather than added to it; the
batteries and the chargers' ratings are not modelled yet. Meter readings go in `inputs/meters/` as
CSV files (`customer_id` or `meter_id`, `start` in ISO 8601 with its UTC offset, `kwh_import`, and
optionally `kwh_export`, `minutes` and `v_l1`–`v_l3`), comma or semicolon separated, or uploaded from
the study's screen; Swedish local time without an offset, Wh and one row per meter and day with 24
or 96 columns are read as well (`ingest/meter_formats.py`, docs/study-inputs.md). A project of the
app takes them too: *Add meter readings…* on its card, and its next build uses them.
They are read with DuckDB (`ingest/meters.py`) and checked: a time without its offset is refused,
and a wrong daylight-saving offset, a time off the 15-minute grid, a negative or unreadable value,
conflicting copies and unmapped meters are left out and counted. An hour counts only with all four
of its quarter-hours, on the study's UTC+1 hours, where both days the clocks change have 24. Each
metered customer's load is fitted as `a + b·max(17 °C − T, 0)` per hour and daytype with `b ≥ 0`
(`profiles/metered.py`) and laid over every weather year with the residual of the nearest metered
day of the same kind; `processed/validation/metered_fit.json` reports the fit. `study fetch` also
brings the SMHI station's latest months, which the corrected archive does not have yet.

A station's figures (Module 1, `engine/station.py`) go to `processed/results/capacity.json`
(`kapacitet.capacity/1`, method 1.0.0):

- **Generation**: adoption orders drawn only from the houses without existing PV and with a roof;
  per order, the static and the hourly count (every candidate firm, nobody curtailed); the
  station's value is the study's percentile of the orders by numpy's "lower" method, so it is one
  actual order's deployment (21 orders, so the 50th is the median). Capacity is not monotone in the
  MV voltage (at a low MV the transformer binds, at a high MV the voltage), so it is computed at
  both ends of the band and the lower value published, with `binding_mv_pu` and the limit the next
  adopter breaks. An envelope column appears only with `[method] approval_reference` set and its
  envelopes verified on every hour.
- **Consumption**: the study's device (EV charger or heat pump), house by house, at the low end of
  the band, with the static winter count as a reference. A grid that already breaks an import
  limit today is a finding with its hours, never 0 kW.
- **Weakest point**: every customer's linear headroom on today's grid, the five lowest searched
  with the nonlinear flow on their tightest hours, and the lowest of them confirmed on every hour:
  a figure that holds in every hour and one just above it that does not.
- **Verification**: each published deployment is solved on every hour of every year; a count the
  searches' linear screens accepted but the full check does not is stepped down until it passes.
- **Three-phase check** (`three_phase`): both published deployments solved again on every hour
  with the unbalanced model, every customer on its recorded phase (customers' `phase`, including
  the phases identified from meter voltages against the transformer secondary meter): generation
  at both ends of the band, consumption at the low end, against the balanced limits and the voltage
  unbalance factor (`vuf_limit_pct`). `ok`: the balanced figure holds. `limited`: the count is
  bisected down until it holds, and that figure is published beside the balanced one
  with the binding limit, phase and component. `phases_unknown`: fewer customers than
  `three_phase_min_known_share` (0.8) have a known phase, so there is no three-phase figure. A
  blank phase is three-phase by the export contract, but nothing has confirmed it, so it does not
  count as known.
- **Upstream caps** (`inputs/upstream.csv`: `level` feeder, substation or regional, `id`,
  `parent_id`, `gen_headroom_kw`, `load_headroom_kw`, `source`, `as_of`; a station's `feeder_id`
  and `hidden` in `inputs/stations.csv`): the published value is the minimum over the levels, with
  `limited_by` and `shared_by`; a blank headroom is "not entered", never guessed. They apply after
  the computation, so `study collect` applies the current file without building anything again.
- **Peak check** (`peak_check.json`): Velander's peak (Persson & Jonsson 2018, with or without
  electric heating), the measured maximum of the metered customers and the modelled peak.

`study validate` replays each station's metered hours through the power flow at the measured MV of
`inputs/mv/<id>.csv` (`start`, `vm_pu`, optionally `trafo_p_kw`, `trafo_q_kvar`) or at both ends
of the band, and reports bias, MAE, RMSE, p95 and max for the voltages and the transformer's
loading; a dpPower snapshot (`inputs/dppower/snapshot.csv`: `start`, `mrid`, `kind`, `vm_pu`,
`loading_pct`) is compared element by element by mRID, and the DSO's static results
(`inputs/dppower/static.csv`: `customer_id`, `gen_kw`, `load_kw`) with this model's
(`processed/results/validation_measured.json`).

A quarter is published in four steps. `study review` writes `review.csv` with the stations of
least margin first and overlays the reviewer's `corrections.csv`, which can only lower a figure,
hide a station or add a note, and never overwrites a computed value: both are published, side by
side. `study sign --by "name, role"` seals the sha256 of every output (the run's files and each
station's results) as a `publication` in the study's own chain, `evidence/`. `study publish`
writes `capacity.csv` (Swedish Excel dialect) beside `capacity.machine.csv` (RFC 4180),
`capacity.geojson`, `grunder_for_berakning.md` (rendered from
`study/templates/grunder_for_berakning.sv.md`, every value from the data), the validation report
and `manifest.json`; anything changed since the signature makes it an UTKAST again, and a study
pinned to another method version is refused. What may be shown follows `[disclosure]`
(`study/disclosure.py`): cells by station, SWEREF 99 TM square or zone, merged upward until they
hold k customers, a merged cell showing its stations' lowest figure, hidden stations left out, and
`disclosure_report.csv`, which says which station is in which cell, never published. The
conditional (envelope) column appears only with `[method] approval_reference` set and verified
envelopes. The three-phase columns (`three_phase_generation_kw`, `three_phase_consumption_kw`)
appear only when a published station's check is `ok` or `limited`. They are capped by the same
upstream chain, and the grunder say which figure comes from which model. `study diff` lists what changed between two runs with the inputs behind each change
(`runs/<run>/inputs.json`) and a sentence in Swedish.

A run is a quarter (`2026Q4`) or a month (`2026-11`), for a DSO that follows the European
recommendation to update its capacity maps monthly: `--run` takes either in `collect`, `review`,
`sign`, `publish` and `diff`, `[publication] cadence = "monthly"` makes this month the default, and
`study diff` without `--from` compares with the run before in time, whatever its kind.

`study publish` also writes `publication/embed/`, a map a DSO embeds on its own website with an
iframe: dependency-free (no library, no CDN, no inline script or style, so it runs under
`Content-Security-Policy: default-src 'self'`), it reads `../capacity.geojson` and `../manifest.json`
and draws the published cells as SVG, coloured by the capacity for generation or consumption, with
a panel per cell, zoom and pan, a table of every cell for screen readers and browsers without
script, Swedish by default and English with `?lang=en`, and UTKAST across the map while the
publication is a draft. It makes no request outside its folder unless `[publication] map_tiles`
(with `map_attribution`, which `study check` requires) names a raster tile layer. With
`KAPACITET_PUBLICATIONS=1` and `KAPACITET_STUDY_DIR` set, the server also serves the signed
publications read-only and without sign-in: `GET /api/v1/publications` and
`GET /api/v1/publications/{study}/{run|latest}/{file}`, with each file's sha256 as a strong ETag; a
draft and `disclosure_report.csv` are never served. The iframe snippet, the CSP and how to host
the folder are in [docs/publication.md](docs/publication.md).

Module 2 is the same engine as the request screen, on files (`study/cases.py`). `study cases`
takes a CSV of connection cases, finds each connection point's station with DuckDB and checks each
station's cases in a process of its own, across the station's MV band: the solar at both ends of
`[mv]`, the lower one counting, the consumption at the low end, each end on its own model and
against the "existing" baseline the build precomputed on that model (`engine/request.check`). It
writes `verdicts.csv` (firm, nonfirm or review, never a refusal, with the reasons in Swedish, the
curtailment, fuse and phases, the sealed assessment and the station's fingerprint), a Swedish annex
per case and drafts for a handler: the time plan, the three-month status and, when the static
study rejects a part, a reinforcement proposal whose next transformer is checked again. Running a
batch again reuses each assessment. `study sync` rebuilds every station's queue from the DSO's own
list of approved connections (`engine/queue.rebuild`, byte for byte the same for the same list),
flagging instead of dropping a connection that fails the re-verification on every weather year.

A DSO that exports CGMES 2.4.15 (EQ, TP, SSH and, for the map, GL) puts the files in
`inputs/network/cgmes/` and `inputs/cim_customers.csv` beside them, which CGMES cannot carry:
`energyconsumer_mrid, customer_id, fuse_a`, and optionally `phase`, `footprint_m2` and
`annual_kwh`. `study import --cim` reads them with pandapower's converter (`importer/cim.py`) and
makes every in-service transformer that steps down to 1 kV or less one station: the LV network
behind it, with the switch states of the SSH profile (closed switches joined, an open switch an open
point; fuses count as switches) and the mRIDs as the contract's ids. An EnergyConsumer in a station
that the mapping does not name is an error, and an error writes nothing; LV consumers that no
transformer reaches are reported. `inputs/stations.csv` (`station_id, name, trafo_mrid`) names the
stations; without it a station is called by its transformer's mRID. The CGMES files are never
skipped: changed since the last conversion, or with their mapping changed, they stop the import
until it is run again with `--cim`.

## The paperwork the agreement leaves behind

Ei permits a conditional connection agreement only where scarcity is real, on approved
terms, with curtailment as a last resort and annual reporting. Two of those four are
evidence the operator has to produce afterwards, so the engine produces them:

```bash
.venv/Scripts/python -m kapacitet compliance
```

`audit_trail.csv` is one row per curtailment: the hour, the customer, what they asked for,
what they were granted, and **which component was out of room**, together with the load that
component would have carried had no envelope been issued. That last column is what makes
"last resort" a claim anybody can check. On the reference year it reads 2 502 rows over 122
hours, every one of them bound by the transformer, which would have reached 124 % of its
rating at 11:00 on 19 May.

`compliance.json` and `compliance.txt` are the annual filing derived from that trail, so the
report and its evidence cannot drift apart: 35 agreements, 5 865 kWh curtailed, 2.46 % of
what those customers would have exported, zero violations left after verification, and the
allocation policy that decided who bore it.

Every assessment, every queue decision and every emptying of the queue is also **sealed**
(`src/kapacitet/seals.py`): its canonical JSON is hashed with SHA-256, kept as an immutable copy
in `data/requests/sealed/`, and chained into `data/requests/seals.jsonl` with the fingerprint of
the model and data it was computed with. Editing a kept answer, or removing or reordering a line
of the chain, shows at once: `GET /api/v1/seals/verify?kind=assessment&id=…` (the *Verify* button
under an answer) re-hashes both, `GET /api/v1/seals` gives the chain's head, and
`GET /api/v1/queue/log.csv` is every decision ever sealed, including those an emptied queue no
longer holds.

Each new line is also **signed** with the installation's Ed25519 key, kept in
`KAPACITET_HOME/keys/seal_ed25519.pem` (`KAPACITET_SEAL_KEY_DIR` moves it). The key is made on first
use, readable only by its owner where the OS allows it, and never part of a data bundle, a manifest,
a log or a study's publication. A line carries `key_id` (the SHA-256 of the raw public key) and
`sig`, the signature over the SHA-256 of the line's canonical JSON without `sig`; the public key is
published next to every chain as `seal_key.pub`, at `GET /api/v1/seals/key`, in a study's
publication manifest and in the exported Ei pack, each with a sentence on how to check it.
Whoever can write the folder can still rebuild the hashes, but not the signatures, so a rewrite
shows to anyone who holds the public key:

```bash
python -m kapacitet seals verify                                  # data/requests, with this installation's keys
python -m kapacitet seals verify <study>/evidence --key seal_key.pub  # a chain copied elsewhere, with the published key
python -m kapacitet seals rotate-key                              # a new key; the rotation is signed by both
```

Lines sealed before signing began are reported as *legacy* (held by the hash chain alone), not as
failures; an unsigned line after the first signed one fails. A rotation record names both public
keys and is signed by both, so whoever trusts either trusts the other; other chains receive it on
their next seal. A signature is not a trusted timestamp (the time in a line is the server's own),
and cutting lines off the end leaves the rest valid, so the chain's head is still worth writing
down somewhere else, as the printed record does.

**RFC 3161 timestamps** anchor the lines in time from outside (`src/kapacitet/tsa.py`, the
`timestamp` extra: `pip install -c constraints.txt -e ".[timestamp]"`). With `KAPACITET_TSA_URL` set
to a time-stamping authority (FreeTSA's `https://freetsa.org/tsr` is one, free and without an
account; nothing is contacted while it is unset), every new line is sent to it as the SHA-256 of
its canonical JSON, signature included: only that hash leaves the machine. The token the TSA signs
is kept next to the chain as `sealed/<seq>.tsr` (with PostgreSQL, in `seal_timestamps`). A TSA that
cannot be reached, or answers slowly, never holds a seal back: the line is written, the token it is
owed is recorded as `sealed/<seq>.tsa_pending`, and the request runs on a thread of its own; after a
failure, the next seals skip the TSA for a minute.
`seals verify` checks each token against its line and, with the TSA's certificate, its signature,
and says when the latest stamped line provably existed; a token for a line the chain no longer has
shows that lines were cut off its end. The certificate is never fetched: download it from the TSA
once and name it in `KAPACITET_TSA_CERT` (or `--tsa-cert`).

```bash
python -m kapacitet seals timestamp              # fetch the tokens still owed (exit 1 while some are)
python -m kapacitet seals timestamp --missing    # also the lines sealed before a TSA was set
python -m kapacitet seals verify --times         # with KAPACITET_TSA_CERT: every attested time
```

Every one of these files is written atomically (`src/kapacitet/atomic.py`): a crash leaves the old
file or the new one, never half of either. A chain line cut short by a crash is a *torn tail*:
`GET /api/v1/seals` says `torn_tail`, the lines before it still verify, and the next seal cuts it
off. An approval writes the queue's new grid states under the next version and only then
`queue.json`, its commit point, so a crash part-way leaves the queue as it was; a decision whose
seal a crash left owed is sealed when the server next starts.

### Privacy and retention

A house is kept by its number in the network (`cid`), never by its address: not in a saved
assessment, its index line or its seal, not in a queue decision, and not in the applications' log
or its seals. The address is read from the network when a record is read, as the portal's list of
houses does, so the screens still show it. The number still leads to the house through the
network, so these records stay personal data in the GDPR's sense: that is why they can be purged.
The portal asks for nothing but the address (from the network's own list) and keeps only the hash
of each reference code. The one free text is the planner's reason for a decision, which is sealed
with it: the decision form says not to write personal data there.

Saved assessments are kept until they are purged. With `KAPACITET_RETENTION_DAYS=N` the server
purges those older than N days at startup and then once a day; `kapacitet purge --older-than N`
(`--dry-run` to see what would go) does the same with the server stopped. An assessment a queue
decision or an application still waiting rests on is kept. Purging removes the saved answer and
its line in the index, and *erases* its seal: the kept copy goes and an `erasure` record is sealed
in its place, with the digest the copy had and why it went, so the chain stays valid and
`GET /api/v1/seals/verify` answers `erased` instead of failing. Decisions and applications are the
DSO's record of what it decided and are not purged. Records written before addresses were left
out still hold them, and their seals cover them as they are.

## Every rule, and what can be issued the day before

```bash
.venv/Scripts/python -m kapacitet compute --stage extra --only operation    # about two minutes
```

The published envelopes use perfect foresight: each hour's limit knows that hour, which is the
bound an operator works towards but cannot issue in advance. `engine/operation.py` computes the
published deployment under each of the four sharing rules and on two bases, perfect foresight
and **issued the day before**, against the planning state of `forecast.climatological`: at least
the generation and at most the load the same fortnight reached in the other weather years, with
3 % margins. That bound is empirical, not a guarantee, so every issue audits where the real year
went past it (the next section). Every combination is verified over the whole year with the
nonlinear flow before it can be served. Each one gets its own envelopes, filing, audit trail and
map state under `results/operation/<basis>/<rule>/`; the audit trail says whether each limited
hour needed limiting at all. The deployment itself was sized with perfect foresight, and the
screens say so on the day-ahead basis.

On the reference year the day-ahead envelope keeps the grid inside its limits in every hour but
curtails 23.1 % of the non-firm export instead of 2.46 %, in 1 228 hours of which only 124 needed
it: the price of issuing against a bound that dominates the real day, and a reason to say so in the filing rather than
call it a last resort.

The DSO picks its sharing rule (`PUT /api/v1/settings`, or *Make this the DSO's rule* on the
Annual report screen); the change is sealed with the rule it replaced, and the report, the audit
trail, each house's envelope and the neighbourhood's envelope scenario follow it. The live
request still meets the published envelopes allocated equally (its baselines are computed once
for that rule).

### Issuing it: the schedule, the inverter's file, the shadow season and the meter

Only the day-ahead basis is ever issued; a schedule with perfect foresight would be hindsight. The
**Operation** screen and these endpoints read what the operation stage wrote:

- `GET /api/v1/operation/schedule?cid=&date=` (`&format=csv`, `&resolution=15|60`): a house's
  limits for a date, each with its interval start in UTC, on the study's clock (UTC+1 all year) and
  in Stockholm time, beside the export it would make without them. Schedules are issued in the
  step of `schedule_resolution_min`, by default 15 minutes, the day-ahead market's (SDAC) time
  unit since 1 October 2025: a 15-minute schedule covers the market's delivery day, midnight to
  midnight in Stockholm (96 quarter-hours, 92 when the clocks go forward and 100 when they go
  back); a 60-minute one, the study day's 24 hours. The capacity and the envelopes stay verified
  hour by hour, and this demo's inputs are hourly, so each quarter carries its hour's verified
  envelope and the answer says so (`resolution_min`, `inputs_resolution_min: 60`), with
  `within_envelope`, the check that no interval of any hour is above that hour's envelope. A load
  side metered at 15 minutes enters quarter by quarter (`delivery.schedule`); the studies do not
  issue schedules yet.
- `GET /api/v1/operation/schedule.xml`: the same day as an IEEE 2030.5 `DERControlList` in the
  CSIP-AUS v1.2 profile, one `DERControl` per interval (900 s each at 15 minutes) with
  `csipaus:opModExpLimW`, as a preview that leaves no record. `POST
  /api/v1/operation/schedule/issue` with `{cid, date}` (and `resolution`) issues it: the issue
  is sealed with the limits it issued, the seal comes back in `X-Seal-Digest`, `X-Seal-Seq` and
  `X-Seal-At`, and the screen keeps it as a receipt under the button. Asked again with the same
  `Idempotency-Key` header, an issue returns the first document and its seal instead of sealing a
  second. `GET /api/v1/operation/default.xml` is the `DefaultDERControl` an inverter
  keeps when no schedule reaches it: never above the lowest limit issued that year, so close to zero
  here. The format is modelled on the profile, not certified, and no device is connected.
- `GET /api/v1/operation/schedule.ocpp.json?cid=&date=`: a house's EV charger limits for the date
  as the payload of an OCPP 1.6J `SetChargingProfile` request, for a DSO or a partner to send
  through its own central system (Kapacitet+ runs none): `connectorId` 0, a
  `ChargePointMaxProfile` that is `Absolute` from midnight on the study's clock, in watts, with one
  `chargingSchedulePeriod` per schedule step. Each step carries the import envelope issued the day
  before, rounded down to a tenth of a watt, and a step without one keeps the firm import limit,
  the charger's rating (`ev_charger_kw`). Before it leaves, the payload is checked against the
  OCPP 1.6J JSON field rules it uses (types, required fields, enumerations, the rate unit, periods
  starting at 0 and ascending; `engine/ocpp.py`). With sign-in on it takes a planner or above. The
  format is modelled on OCPP 1.6J, not certified, and no charge point is connected.
  The import envelopes are written by the operation stage (`results/operation/dayahead/import.json`
  and `ui/operation/dayahead/import_envelopes.npy`) on a planning state that dominates for import,
  the mirror of the export one: no generation, every house's demand at the highest the same
  fortnight of the other weather years reached plus the day-ahead load margin, and every charger
  taken as plugged in every hour, since a plan made the day before cannot know when a car arrives.
  Every charger at its envelope at once is then solved hour by hour; an hour that still breaks a
  limit is halved until it does not. The real year is checked the same way and reported
  (`actual_violation_hours`), and the issue audits its premise: `exceedance` counts the
  customer-hours, hours and neighbourhood-total hours in which the real import beat the plan, with
  the worst kW and the first hours. The calendar window is the DSO's setting `import_window_days`
  (`PUT /api/v1/settings`; 14 days either side by default, 0 for the same calendar day only,
  sealed when changed). A narrower window is a lower ceiling, so looser envelopes that the real
  year beats more often. After a change, `GET /api/v1/settings` reports the published envelopes as
  stale (`import_envelopes.stale`) and this route refuses them (`import_stale`) until
  `compute --stage extra --only operation` issues them again (only the OCPP route enforces it; the
  reply also carries `actual_violation_hours`, `exceedance_hours`, the `exceedance` audit and the largest window the setting takes, `max_window_days`, of what is published). Operation shows all of it under the charging profile, with the window as a setting. Summing each house's own record makes this ceiling cautious: the
  envelopes hold chargers well below their rating in most hours.
- `GET /api/v1/operation/shadow`: May to August replayed day by day (`shadow_season_months`) and
  judged by two tests: no hour above a grid limit, and every agreement within the level it was
  promised (the DSO's `agreed_level_pct`, by default the capacity search's own 3 % of each house's
  solar energy over the year). On the reference year the day-ahead envelope passes the first and
  fails the second: 0 hours above a limit, but only 0 of 35 agreements within 3 % (median 14.0 %,
  worst 29.5 %). With perfect foresight 28 of 35 would be, worst 4.0 %. Not ready to go live, and
  the screen says so. The remedy, re-issuing during the day with measurements, is measured as an
  after-the-fact replica (*What the forecast is worth*), and it does not reach that level either.
- `POST /api/v1/operation/meter-check` with `{cid, csv}`: measured export (a `timestamp` with its
  UTC offset and `export_kw` or `export_w` at any step, or `export_kwh`, the energy of the
  quarter-hour the timestamp starts, as a meter reports it) against the limits issued for the
  house, interval by interval of the schedule. A breach is a reading more than 250 W above its
  interval's limit, the measure SA Power Networks used in its
  Flexible Exports trial (`meter_breach_tolerance_w`). `GET /api/v1/operation/meter-example`
  writes a synthetic day to try it on, with one deliberate ten-minute breach.

## The evidence for Ei

Ei's position paper on conditional agreements (Ei2025:01, version 1.1, June 2026) sets the
conditions a DSO must meet; `config/ei_conditions.toml` lists them with their sections (and the
paragraphs of ellagen and Regulation (EU) 2019/943 they rest on), in English and Swedish. Ellagen
(1997:857) is repealed on 1 January 2027, when elmarknadslagen (2026:1281) enters into force, so
each of those paragraphs is cited with the one that carries the same rule in the new law (read in
both texts on 12 November 2026); Ei's paper itself still cites the old one.
`GET /api/v1/eipack?basis=&policy=` sets each one beside what this prototype can show for it:
**shown by the model** (with its figures), **stated by the DSO** (three statements only the DSO
can make, kept in its settings and sealed on change), **awaiting the DSO** (one of those statements
not yet made: never met, but not shown as a failure of the model), **not met here**, or **does not
apply**. On the day-ahead basis the model shows the capacity shortage, the terms and
the annual report, and says plainly that limiting 1 228 hours where 124 needed it does not meet
"only when the grid would otherwise be overloaded", nor "only once the market result shows an
overload". `POST /api/v1/eipack/export` with `{basis, policy}` downloads the pack sealed with what
it showed, with the same seal headers, receipt and `Idempotency-Key` as an issued schedule; reading
the pack never seals it. The Annual report screen
holds the section, the statements and a printable method description. It is evidence from a
simulation, never a legal assessment; the regulation's rule on compensation for non-market
redispatch is not assessed.

`kapacitet method-dossier` writes the description of the method a DSO needs approved by Ei before it
signs a conditional agreement: what is computed, how the envelopes are shared, how they are verified,
both curtailment budgets, the day-ahead planning state and its exceedance audit, the intraday replica
and its scorecard, activation after the day-ahead market and the market alternatives log, the
redispatch report, the MV band, the seal chain and its public key, the data with their licences, and
the limitations. It is generated from the code, `config/assumptions.toml` and the results, never typed
by hand: `method_dossier.json` holds each value with its source, `tests/test_dossier.py` checks that
every number in the Swedish text is one of them, and a result that is missing is said to be missing,
with the command that writes it. With `--study DIR` it describes a study's stations instead.

`kapacitet metrics` (and `GET /api/v1/kpis`, a read that any role may make when sign-in is on)
gathers the metrics an investor asks for every month, as far as the product can compute them from
what it already writes. Use: the assessments pre-checked (the records index), how often the DSO's
decision agreed with the rule's proposal (the applications log in advisor mode; in a study, the case
batches run with `--compare-decisions`) and the median days from application to decision. Model
quality: voltage and transformer-load error against measurements and the match with a dpPower
snapshot (each station's `validation_measured.json`, from `study validate`). Envelopes: the hours
activated against the hours needed (the redispatch report), the station-hours in which production
beat the day-ahead or intraday planning bound (their audits), the share of agreements within the
per-installation budget while the headline uses the aggregate one, and the capacity with envelopes
over the hourly study and over a fixed export cap (the hosting summary). Each metric names its
source file and its period; one whose source is missing is `not_available`, with the command that
writes it. Discovery, sales, onboarding and security are listed as entered by the owner and never
given a value.

## Applications and the DSO's rule

An assessment answers *what if*; an application asks for the connection. *Apply* under an answer
on the request screen (or `POST /api/v1/applications {assessment}`) registers one, with a
reference such as `KP-7K3M-Q9TD-X2HB-5RWN`, and seals it. The code (80 bits in Crockford's base32)
is shown once, to whoever applied: the log and the seal keep only its SHA-256, and the DSO's inbox
(`GET /api/v1/inbox`, a page at a time with `limit` and `offset`) shows its first four characters. One worker takes the applications in the order they
arrived. If the queue has moved since the assessment, it evaluates the request again against the
grid as it now stands, then `engine/rules.py` gives its verdict, which is a proposal unless the
DSO has switched the rule on and signed it (below):

- **firm** when every part passes the static study and the house's own main fuse and phases take it;
- **with an envelope** when the static study rejects a part but the verified envelope keeps the
  house's curtailment within the DSO's thresholds on average and in one year in ten (by default the
  agreed level, 3 % of its solar energy), leaves at most 1 % of its EV charging unserved
  (`ev_unserved_limit_pct`), no heat unserved, and no hour above a grid limit;
- **to a person** otherwise, with the reasons. The rule never declines.

Where the envelopes are off ([What is switched on](#what-is-switched-on)) there is no envelope to
connect on: the rule connects firm by the static study, firm by the hourly study when no hour of any
weather year breaks a limit with all the request asks for (`hourly`, kept in the queue as a firm
connection with `basis: "hourly"`), or sends the application to a person with the hours it would
break (`hourly_limits`). The portal and the inbox meet today's grid even if the inbox's baseline
still says the envelope scenario.

Advisor mode is the default: automatic decisions are off (`auto_decisions`), so the rule only
proposes, and the inbox shows each application's `proposal` beside the reasons a person decides
it. Switched on, the rule still decides only what a person has signed for (*Sign the rule…* in
the inbox on the Operation screen, `PUT /api/v1/settings/rule-signature`, or `study sign-rule`
for a study), and the inbox says whether a signature is in force (`signature_state`): who signs and in what role, the kinds of request (pv, ev, hp,
battery), the largest solar system, the thresholds and the last day it holds. The signature is
sealed as `rule_signature`; an application outside it, under other thresholds or after it runs
out goes to a person (`unsigned_rule` or `out_of_scope`), and every decision the rule makes keeps
the signature's digest. A planner's decision can say who made it (`decided_by`, free text).

An approval by the rule goes through `queue.decide` like a person's, so it is verified on every
weather year before the house enters the grid, under the queue's write lock (a manual decision
waits for it, and it waits for a manual decision). The thresholds and the switch are the DSO's
settings (Operation › Settings or `PUT /api/v1/settings`, sealed). Operation's Settings section lists
every DSO setting with its value, meaning and default, and takes the ones no other screen has: the
rule's thresholds (an emptied one, sent as null, follows the agreed level again), the inbox's baseline,
the agreed level, the deferral years, the market result's time and the redispatch compensation. Its
bounds, steps and units come from the model through `GET /api/v1/settings` (`schema`), with the
latest sealed change and its role (`changed`). Every step is an event in
`data/requests/applications.jsonl`, appended and never rewritten. `GET /api/v1/inbox` folds them
into each application's state, and `GET /api/v1/inbox/kpis` measures the inbox from the same
events: the median and P90 time to a decision, the share the rule decided, and the kW connected
firm and with an envelope. The **Operation** screen shows the inbox; an application waiting for a
person is decided there with the queue's usual decision, or sent back to be evaluated again.

### The applicant's portal

`http://127.0.0.1:8000/#/apply` is a page for the household, not the DSO: pick your address, say
what you want to connect (solar, a charger, a heat pump, a battery), read the answer in plain
words, with what connecting now is worth against waiting, and apply. The application gets a
reference code such as `KP-7K3M-Q9TD-X2HB-5RWN`, which is all the status form needs (codes of the
older `KP-1A2B-3C4D` form still work). The portal asks for no name, e-mail or personal number.
An application is stored with the house's number in the network and what it asks for, never with
its address, in `data/requests/`, in the queue and in the sealed evidence chain; the number still
leads to the house through the network, so it is personal data under the GDPR
(see *Privacy and retention*). One
address may look up ten codes a minute. Its API, `/api/v1/apply/*`, serves only the addresses, the answer for
one house and the state behind one code. The grid the answer is computed against is decided on the
server (the queue once it holds approvals, otherwise the DSO's published situation), and sending
the same application twice returns the first (an idempotency key). `main.tsx` chooses the portal
before it imports the application, so the page loads neither the map nor the chart library, and
the application's address handling (`initUrlSync`) never sees `#/apply`.

The portal runs under the DSO's own brand. In Operation's applications section, next to the
portal's link, the DSO sets its name (at most 80 characters), how households reach its customer
service (200 characters of plain text), an accent colour and a logo; the portal then shows the
logo and name in its header, the contact under the form and Kapacitet+ only small in its footer,
and the printed assessment record is headed the same way. The accent is `#RRGGBB` with a contrast
of at least 4.5:1 against the portal's white ground and its button text, refused otherwise with
its own code (`brand_accent_contrast`), and it applies by day only. The logo
(`PUT /api/v1/settings/brand-logo`, base64) is a PNG of at most 256 kB and 1024 pixels a side,
checked without an image library (signature, IHDR, every chunk's CRC) and rebuilt from its IHDR,
PLTE, tRNS, IDAT and IEND chunks, so text, EXIF and every other ancillary chunk are dropped. It is
kept as `data/requests/brand-logo.png` (or in the `brand_logo` table) and sealed by its digest,
never its bytes; the texts are sealed with the settings. `GET /api/v1/apply/brand` returns only
the name, the contact, the accent and the logo's address and digest (`kapacitet/brand.py`).

## The business case

Two sides, both from published results and sourced prices (`config/assumptions.toml`, shown on
the Method screen):

- **The DSO's** (`GET /api/v1/business`, under the reinforcement comparison; it prices the
  perfect-foresight deployment at the aggregate budget and says so in `basis`): deferring a cost C
  by T years is worth C(1 − (1+r)^−T) today; the envelopes cost the houses their curtailed energy,
  k a year, worth k·a(r, T) over the same years. With Ei's real rate for 2024–2027 (4.53 %) and
  its norm values at 2022 prices, deferring the transformer swap by one regulatory period (four
  years, the DSO's `deferral_years`) is worth 18–26 kSEK after the curtailment, 2 187 SEK a year
  at the spot prices of 2023–2025, the central years (not deflated); `range` gives each figure at
  the horizon over every weather year with prices. It pays at any horizon while the swap
  costs more than k/r, about 48 kSEK, and the swap's own norm cost is 156–209 kSEK. `at_rates`
  prices the same horizon at Ei's preliminary real rates for 2028–2031 too (1.99 % with the
  proposed method, 4.57 % with the current one; Konsekvensutredning, p. 342), and a lower rate makes
  deferring worth less.
- **The house's** (`GET /api/v1/requests/{id}/owner-case`, under an answer with solar): connect now
  with the envelope, or wait for the reinforcement. Solar used at home saves the spot price plus
  the energy tax (36.0 öre/kWh from 2026), Ellevio's transfer fee (20.8 öre/kWh from June 2026)
  and VAT; exported solar earns the spot price and Ellevio's compensation for its net benefit
  (4.40 or 3.30 öre/kWh, weighted by when the house exports). The tax reduction for exported solar
  ended on 1 January 2026 and is not counted. The sum over the wait is discounted at a household
  rate that is a modelling assumption (3 %), with the undiscounted sum beside it; the solar system's own
  cost is the same either way and is left out.

## What the forecast is worth

Every figure above is computed with perfect foresight: the envelope for 11:00 is allocated
knowing exactly what the sun and the houses will do at 11:00. A real envelope is issued the
day before. That was the caveat most often held against these numbers, so it is now
measured instead of stated:

```bash
.venv/Scripts/python -m kapacitet forecast
```

The measurement rests on one property. Call a planning state **dominating** if, hour by
hour, it assumes at least as much generation and at most as much load as actually occurs.
Every export-side constraint is monotone in those two quantities, so an envelope that is
feasible against a dominating state is feasible against what happens — including in the
hours the planner never flagged as critical, which is exactly where a point forecast fails.
Safety then rests on the bound holding rather than on forecast skill; what it costs is how
loose the bound is.

The bound used here is weather-blind: generation at the highest the same fortnight reached
in the other ten weather years, demand at the lowest, hour of the day by hour of the day, with
a 3 % margin over the first and under the second. A clock and eleven years of history, no
forecast. It is a bound on the record, so whether it held is audited, not assumed.

On the published showcase deployment, 35 non-firm customers in 2025:

| scheme | envelopes issued | limit violations | curtailed | % of export |
|---|---|---|---|---|
| static worst case, no envelope | – | 0 | 226 377 kWh | 94.79 |
| day ahead, no forecast | 1 228 h | **0** | 55 251 kWh | 23.13 |
| day ahead, yesterday's weather | 114 h | **100** | 3 003 kWh | 1.26 |
| perfect foresight (published) | 124 h | 0 | 5 883 kWh | 2.46 |

The persistence row is the instructive failure. It curtails *less* than the published
envelopes and breaks the limits in 97 hours while doing it, because the failure mode is
not an envelope that comes out slightly too generous — it is an hour dropping out of the
critical set altogether, after which no envelope is issued and the customer runs to its
inverter rating. A point forecast is not a weaker version of foresight; it is a different
thing, and it needs a bound.

The static row is the alternative on offer today. On a grid already at its static limit a fixed
worst-case limit keeps 93 % of the extra systems' export out, which is why there is anything to
discuss.

Curtailment is one half of the question; the other is how much capacity each scheme carries
at the same 3 % budget. `compute --stage extra` runs the published capacity search again
against the day-ahead state over all 20 adoption orders and writes `foresight.json`, which
the Method screen reads.

Across the 20 orders the day-ahead search carries a median of 512 kW, against 553 kW for the
hourly study with no control at all, 413 kW static and 707 kW with perfect foresight (all at
1.00 pu), and in none of the orders does it carry more than the hourly study. What can be issued
the day before from the day-ahead bound is less than an hourly study already allows; the step from
there to 707 kW is what a forecast would have to buy.

History is a bound on the record, not a guarantee, so every issue audits its exceedances.

In 2025, with the 3 % margins, the neighbourhood total stayed inside its eleven-year bound in
every hour (without the margins, its worst hour would have gone 2.7 % past it). The per-house
exceptions, 22 customer-hours of generation above the bound and 845 of load below it, are
counted in the exceedance audit rather than argued away.

Two things this is not. The climatology leaves out the year it plans, which for 2025 is also
strictly causal because every other weather year precedes it; planning an early year uses
years that came later, so the multi-year medians are leave-one-out rather than real-time.
And nobody would run a grid on this bound by choice — a real day-ahead forecast is far
better than the climatological extreme, so the honest reading is a bracket: the published
figure is what a perfect forecast buys, this one is what no forecast at all still carries
(less than the hourly study already allows), and an operator lands between them.

`compute --stage extra --only intraday` measures one step past the day-ahead bound without a
weather forecast: an after-the-fact replica in which the day-ahead envelopes are re-issued at
fixed gates of the day (`intraday_gates_h`, 06–18 local standard time by default) with the
meter readings as they would have arrived (`intraday_measurement_lag_h` late). At each gate the
rest of the day is planned from the last reading plus the largest change the other weather
years showed over the same horizon, hour of the day and fortnight, never above the day-ahead
plan and with the same 3 % margins. Every year is then replayed against what happened with a
full nonlinear solve, and the same capacity search runs on that basis. `intraday.json` holds
the capacity per adoption order on both budget bases, the audit of the hours past the plan,
the limited hours nothing needed, and a scorecard against the replica's thresholds (no hour
above a limit, every agreement within 3 % per installation, at least 15 % over the hourly
study), each marked pass or fail; the Method screen reads it. Nothing is written unless every
envelope held in every replayed hour. The measured solar is the available output, so the
replica assumes a limited inverter still reports what it could have produced.

The same stage runs a second variant of the gate's plan, a probabilistic intraday forecast
(`engine/nowcast.py`, the `forecast` extra: `pip install -e ".[forecast]"`, LightGBM 4.7). Two
quantile models (`objective="quantile"`) forecast each roof's solar per kWp at a high quantile
(`nowcast_pv_quantile`, 0.995) and each house's load at a low one (`nowcast_load_quantile`, 0.005)
for 1 to 12 hours ahead, from what a gate knows: the last reading and its trend, the hour, the
day of the year, the roof's clear-sky output (pvlib) and the last measured temperature. The model
for a year is trained on the other weather years only, with fixed seeds, so the forecast is
deterministic and never reads ahead. The gate then plans the solar at the lower of the day-ahead
bound and the forecast, and the load at the higher of the day-ahead floor and the forecast, with
the same 3 % margins. A quantile is beaten by design in about 1 − q of the hours, so this bound is
empirical and audited, never a guarantee: `intraday.json` holds both variants under `variants`,
each with its scorecard, and the forecast one also with the realised exceedance of each forecast
next to its nominal rate (`calibration`). The top level of the file (the figure the Method screen
leads with) is the forecast variant only when its replay found no hour above a limit, otherwise the
worst-change one (`headline_variant`); the worst-change replay still has to hold in every hour for
anything to be written. The trained models are kept in `data/processed/nowcast/`, named by a
digest of their inputs.

On the published data **the replica does not pass its scorecard**. With the quantile forecast,
the headline variant, no hour goes above a limit, but it carries 534 kW against the hourly
study's 553 kW (−3.4 %, where the scorecard asks for +15 %), and in the worst adoption order
only 65 % of the agreements stay within 3 % per installation. Held to 3 % per installation it
carries 511 kW (−7.6 %). The largest-past-change variant carries 521 kW (−5.8 %). Of the
65 925 hours the forecast variant limits over the 20 orders and 11 years, 0 kept the grid inside
a limit. Its solar forecast is beaten in 1.03 % of the forecast customer-hours, twice the
nominal 0.50 %. Re-issuing during the day brings the day-ahead figure part of the way back to the
hourly study and no further: on this network, what can be issued connects less solar than an
hourly study without any control.

**The same on other networks.** At 1.00 pu Smedslätten is limited by its transformer and not by
its voltage, so the question was asked again on three benchmark networks at two MV voltages, where
the voltage, a cable or the transformer limits. The rule was committed before any case was
computed: an issuable basis has to give at least 10 % more than the hourly study, with the budget
per installation and no hour above a limit. No case passes. The best issuable basis gives
3.2 % to 6.4 % less than the hourly study, although perfect foresight would give up to
33.9 % more where the voltage limits. By that rule the envelopes leave the product's pitch;
the hourly study, which connects 15.4 % to 27.3 % more than the static one on those
networks without any control, is what holds. The method, the tables and what the result does not
settle are in [docs/envelopes-by-network.md](docs/envelopes-by-network.md). That experiment was
computed on 12 November 2026, with the solar profile of that date (before the capacity studies took
the losses that hold at the peak), and has not been run again.

## Limitations

Stated openly on the Method screen and repeated here: the published envelopes use perfect
foresight (measured against a forecast-free alternative in the section above); the model is hourly while the
Swedish voltage limit applies to 10-minute means (covered on the upper limit by a 1 % margin, and on
the lower by a margin measured at each connection point from the households' 10-minute load, from
0.31 % to 0.83 % on the reference network, which leaves out a heat pump's cycling and a charger
starting inside the hour); **every published
number comes from the balanced three-phase model**, so single-phase unbalance is not in them
(a request with a single-phase charger or inverter is checked on the unbalanced model, phase by
phase, at the static study's worst hour, and a study's station figures get a three-phase check
beside them when enough phases are known); the LV topology is synthetic;
household demand comes from a UK behaviour model scaled to Swedish consumption; the MV voltage is
assumed, not measured: the capacity is taken over a planning band, 0.98–1.06 pu, and the envelope
studies stand at 1.00 pu (`mv_band.json` repeats the showcase order across the band); the solar
profile of the capacity studies takes the losses that hold at the peak, which no measurement of
this neighbourhood confirms; curtailed
energy is valued at the SE3 day-ahead spot price alone (no grid fee, tax or compensation), and only
the household's own case (*The business case*) adds today's energy tax, transfer fee, VAT and the
DSO's compensation.

Protection is checked by `compute --stage extra --only protection` (`engine/protection.py`, under a
second): a single-phase fault at the weakest point of each feeder and at each house, at the minimum
fault current (IEC 60909, pandapower `calc_sc`), must blow its fuse within 5 s (IEC 60364-4-41,
411.3.2.3). A feeder's head fuse is the one on record (`fuse_a` of the cable table) or, where there
is none, the largest gG rating its main cable allows (1.6·I_n within 1.45·I_z, IEC 60364-4-43,
433.1), and the melting currents are the IEC 60269 gates (Enel GSCL004, table 7). The builder lays
each feeder in one cable and `kapacitet design` sizes its head fuse with it:
the largest gG rating that protects the main cable and melts within the disconnection time at the
feeder's far-end fault, a heavier main cable where no rating does both, and that fuse is then a limit
of its feeder in every study. On the reference grid all 11 feeders and every house's main fuse
clear in time (lowest fault current 799 A); two long feeders took the heavier cable. Cabinet fuses
and what inverters add to a fault are not modelled.

An unbalanced three-phase model now exists alongside the balanced one
(`engine/powerflow3ph.py` and `engine/netmodel3ph.py`), validated against pandapower on the
IEEE European Low Voltage Test Feeder. It does not drive the published results yet, but it
has already been used to check them, and they hold: with the inverter sizes this model
produces, a median of 7.0 kW AC, only 6 of the 120 villas fall below the 4.6 kVA
single-phase infeed limit, so almost every connection is three-phase, and the static hosting
capacity is identical to the balanced answer, 45 adopters and 402 kW on adoption order 0 (at
1.00 pu, where this check is run).

Where it does bite is a neighbourhood of small installations. Forcing every connection
single-phase on the same grid: 41 adopters and 375 kW when the phases are spread evenly,
and, when nobody keeps track of which phase each house went on, a median of 322 kW over 20
random placements, anywhere between 149 and 388 kW (`compute --stage extra --only phases`
writes `phases.json`). In the median placement 20 % of the static hosting capacity rides on a
record the operator may not have.

The newer parts carry their own limits. An **approval with an envelope** limits what a house
exports, not what it uses of its own solar: in an hour where the earlier envelopes sit exactly at a
limit, the new house's self-consumption takes away load they counted on, and the limit is passed by
that house's own load at most (on the reference network, for the house the tests approve: 3 hours of
the 11 years, the transformer at 100.03 % at most). The approval counts those hours
(`baseline_limited_hours`) instead of calling them violations of its own; issuing every envelope
again with the house in it would remove them. A **battery** in a request stores only the solar its
envelope would curtail and gives it back to the house, its efficiencies come from Orth et al.
(2023), standby consumption is not modelled, and its energy is valued at the spot price, so the
figure is what it recovers from curtailment, not a payback. A held-back **heat pump** could shift
some heating with the house's thermal mass, which is not modelled, and its import limit ignores
the house's own solar. The **queue** is one per server, first come first served. **Sign-in** is
optional and off by default (`KAPACITET_AUTH=oidc`: OpenID Connect with four roles,
[docs/sso.md](docs/sso.md)). Without it whoever reaches the port can use all of the API,
approvals included: `serve` says so when it starts, and refuses to listen on anything but this
machine until `KAPACITET_AUTH` is set to `oidc` or, on purpose, to `off`. With sign-in on
every write asks for a role, but it has only been tried against an in-process provider, never
a real one. The **reinforcement** comparison uses Ei's norm values,
standard costs at 2022 prices rather than quotes, undiscounted, with the bigger unit's capacity
taken from one adoption order of the sensitivity run.

## Licence

MIT — see [LICENSE](LICENSE). Three things the licence does not cover: the household profile generator
(`richardsonpy`) is GPL-3.0 and is used only offline to produce the profiles; the data, derived
from OpenStreetMap, are subject to ODbL share-alike; and the name Kapacitet+ and its logo
(`web/public/brand/`) identify this project, and the licence gives no right to use them for
anything else. The data are why `data/` is never committed here:
the computed data are published separately, as the asset of the
[data release](https://github.com/akamaxe/kapacitet-plus/releases/tag/data), under ODbL
([DATA-LICENSE.md](DATA-LICENSE.md)).
