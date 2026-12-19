# Changelog

What changed for someone who runs Kapacitet+ or reads its figures. The version is still 0.1.0 and
nothing here is a release: `main` is the supported version, and the commit history has the rest.
Changes before 12 November 2026 are only in that history.

## Unreleased

### Added

- **Who is held back first.** A connection study can be asked with another connection with conditions
  beside it (*Compare with another connection that wants the same room* in the new connection point's
  form; `beside` in `POST /api/v1/newpoint`, up to two). It then says what the studied connection is held
  back under the two rules agreements use: the newest first, in each order of arrival (first in line is
  its own study, the last gets what is left), and equal shares (in an hour without room for all, each
  keeps the same share of what it would use). The answer and the report give the range per connection,
  firm size included, what they are held back together under each rule, and a check of each rule's outcome
  as a whole against the grid without the connections (`engine/sharing.py`; section *Who is held back
  first* of the report). Each connection is at full use in every hour, so the figures are upper bounds.
  The first medium-voltage case carries two comparisons for its 10 MW battery
  ([docs/mv-first-case.md](docs/mv-first-case.md)): beside a second battery at the same busbar the rule
  decides who is held back and not how much; beside a charging hub at the far end of the feeder it also
  decides how much.
- **The connection studies kept are listed** on the new connection point's screen (*Connection studies
  kept*), newest first, each with what it asked and what was set beside it. One opens again as it was
  answered, with its report and its hours, without computing anything.
- **A connection study's report.** A new connection point is kept as a connection study, sealed in the
  chain of evidence, with its report as PDF (English or Swedish, PDF/A-2b) and DOCX, and the hours a
  connection with conditions is held back as a CSV file (*Report (PDF)*, *Report (Word)* and *Hours held
  back (CSV)* under the answer; `GET /api/v1/newpoint`, `/newpoint/{id}/report.pdf`, `report.docx`,
  `hours.csv`). It reads what a developer and its lender ask for: the firm size, the energy held back in
  the median year and the worst year in ten, when, how deep and how long, the limit that holds it back
  and the way to the substation with each section's rating, the largest size that loses at most 0.5 to
  10 % of its energy, what a margin kept by the grid company costs, and the day-ahead price of the hours
  held back (what the energy was worth for solar; for a battery, how many of those hours are among the
  six it would trade in). `tools/mv_case.py --reports <dir>` writes the three medium-voltage cases' studies.

### Changed

- **The energy a connection with conditions is held back is now the grid's own.** Each hour held back
  was given the linear room, cut where it broke a limit but never raised where it was too low; it is now
  searched upwards with the nonlinear power flow to the largest power that breaks nothing
  (`engine/curtailment.py`), and the firm size, verified in every hour, is never held back. On the 20 kV
  example the 5 MW solar farm's energy held back fell from 652 to 590 MWh in the median year
  (docs/mv-first-case.md); the battery's charging and the charging hub, where the linear room was too
  kind, are as they were. A battery's export no longer takes the solar losses on its energy.

- **The network drawn as a network tool draws it.** On the map and in the single-line diagram every
  feeder has a colour of its own, its cables and its cabinets alike (eight colours in a fixed order,
  checked for colour-vision separation, repeated from the ninth feeder, whose tag always says which it
  is); each cable cabinet is a dot with its name from near, each feeder's tag (F1…, L1… in Swedish)
  stands at its head, and the houses keep the colours of what the screen says about them. The maps are
  in plan by default, over a street map coloured as a city plan by day, with a scale bar; *Plan | 3D*
  and *View › Map angle* tilt them as before. On the neighbourhood, *Colour cables by: Feeder |
  Loading* puts the hour's loading on the cables instead. The key and the project tree show each
  feeder's colour beside its name. In plan the houses lie flat on their footprints (tilted, they stand
  by their floors), the substation is named by its transformer beside its mark, the neighbourhood's key
  starts folded so the network is seen whole, and in the diagram each customer is a load's arrowhead
  off its service cable.
- **A network editor on the single-line diagram.** *File › Edit network…* opens the open project's
  network on its diagram, where a bus, a cable, a customer or the transformer is picked and its data
  set beside it; a cabinet, a feeder or a customer on a service cable is added from the bus that is
  picked, a cabinet is put into a cable, and a bus is removed with everything beyond it, each change
  undoable. *File › Draw a new network…* (and "Draw it" among a new project's sources) starts from a
  transformer and its busbar. The editor computes nothing and never changes the open project: *Save as
  a new project…* hands its tables to the new-project steps, checked and built like any export, and
  the project says it was drawn in the editor and from which one (`origin.kind` `edit`; its network is
  never labelled real or imported). `GET /network/tables` gives the open network as the contract's
  tables. A bus added in the editor has no coordinates: the map leaves it out, the diagram shows it,
  and the check counts them.
- **The network as a single-line diagram, beside the map.** Where a screen draws the network (the
  neighbourhood, the connection request, the capacity screen), *Map | Diagram* goes between the map
  and a single-line diagram of the same network: the transformer over the low-voltage busbar, each
  feeder hanging from it, every cabinet a bar with its outgoing ways, every house on its service
  cable. It is laid out by rule from the network's tables (`web/src/lib/sld.ts`; `/network` gives the
  tree as `topology`, the buses' names and the sections' fuses), takes the map's colours for the hour
  on screen and the map's selection and cards, and writes more as the view comes nearer (house
  numbers, then each cable's type and length and the bus it reaches). *View › Network as* and the key
  V do the same; the choice is kept. A medium-voltage project's capacity screen draws its network the
  same way, with what each bus takes at its bar.
- **The product's Swedish in one sheet for a native speaker.** `tools/sv_review.py` writes every
  Swedish text a DSO meets (the report, the applicant's portal, the documents sent out, the published
  map, the evidence notes, the screens, the manual and the assumptions' labels: 3,628 texts, about
  34,000 words) beside its English and where it lives, with empty columns for the reviewer's correction
  and comment, in Swedish Excel's dialect. Nothing is changed; the review itself still needs a native
  speaker.
- **The output window names the report a computation archived.** When a run of *Study › Run* or a
  project's build ends, a line says "Report KAP-… written" (section 5.7 of the review of 8 December);
  a project's summary carries the newest archived report's number (`datasets.latest_report`).
- **A medium-voltage project in the app.** *New project…* offers pandapower's CIGRE medium-voltage
  benchmark (feeder 1, 20 kV, 25 MVA) as an example network, made without the low-voltage contract
  (`datasets.create_mv`) and built in two steps (`grid/mv_example.py`, then `engine/mv.py`); the
  limits of a medium-voltage study are its `study.toml`'s `[assumptions]`, the example's placeholders.
  Its screens: what each 20 kV bus takes of new generation and new load in every hour of the record at
  both ends of its HV band, each figure verified with the nonlinear power flow (`GET /mv-capacity`),
  and the new connection point in megawatts, a battery's flat export included, with its protection in
  amperes at 20 kV. `kapacitet compute` in such a folder runs its studies; it has no envelope part.
  A DSO's own medium-voltage network comes in through the same contract (V5 of the review of 8
  December): a transformer rated 1 kV or more on its secondary makes the check read the export as a
  medium-voltage network (`validate.medium_voltage`), whose customers are connection points with
  `peak_kw` (no fuse), whose cables have no default and whose transformer has its own ranges and
  fallbacks; *New project…* builds it as a medium-voltage project (`build_mv_from_export`,
  `mv_example.build_imported`). The benchmark written as contract files (`mv_example.contract_tables`)
  and imported takes the same capacity at every bus as the example's own build, which a test holds.
  Each point's hourly load is still the synthetic households' shape scaled to its peak, and the screen
  says so.

- **A digital signature inside a report's PDF.** Sealing a kept report also signs each of its PDFs
  inside where the installation has a report signing key (`report/sign.py`): a signature field and a
  detached CMS signature over the whole file but the signature itself, a PAdES baseline signature
  (ETSI EN 319 142-1, `ETSI.CAdES.detached`) at level B-B, with signing-certificate-v2 and no signing
  time in the CMS, written in DER with the standard library, and at level B-T where `KAPACITET_TSA_URL`
  names a time-stamping authority (its RFC 3161 token inside the signature; the `timestamp` extra);
  added as an incremental update over the PDF/A file, the reason naming
  the seal's entry and who sealed it (`GET /reports/{number}/signed/{file}`, *Signed PDF* in *Study
  cases…*). The key and certificate are the DSO's (`KAPACITET_REPORT_SIGN_KEY`, `_CERT`, `_CHAIN`,
  `_PASSWORD`) or a self-signed pair from `kapacitet seals report-cert`; `kapacitet report --format pdf
  --sign` signs from the command line. The tests verify every signature with openssl, a separate
  implementation, that a changed byte breaks it and that a B-T token verifies against the authority's
  certificate. At level B-LT (where the validation data can be had) the signature's own revision holds
  a document security store: the certificates of the signer's and the authority's paths and their
  revocation status (OCSP, else CRL, each checked), written before the signature so that it covers the
  store, since Edge's reader calls any later revision a change that breaks a signature. Not done:
  B-LTA (phase 3 of the report, review of 8 December).

- **What a setting gives, without building anything.** A region of its own on the Capacity screen
  (`components/Levers.tsx`, `lib/levers.ts`) sets the hourly capacity of the sensitivity's order
  with and without new inverters absorbing reactive power (cos φ 0.95 and 0.90) and with brief
  overloads of the transformer admitted, with the end of the MV band that binds in each case, and
  the chargers that fit with timers that start the cars at night against charging on arrival. Every
  figure is read from `tornado.json` and `consumption.json`, with the data's own sign: on the
  reference network the reactive setting lowers the capacity, because it relieves the voltage at
  the high end of the band and the binding end moves to the low one, where the transformer carries
  the reactive power too (the review's +21 % was measured at 1.06 pu alone). A sensitivity level is
  now written with the reader's decimal sign (V6 of the review of 8 December).

- **A first medium-voltage case, synthetic.** `tools/mv_case.py` builds pandapower's CIGRE
  medium-voltage benchmark (feeder 1: a 110/20 kV transformer of 25 MVA and ten 20 kV buses, radial)
  as a data folder (`grid/mv_example.py`), its points' hourly load a sum of the pool's households
  scaled to the benchmark's peaks, and assesses a 10 MW battery, a 2 MW charging hub and a 5 MW solar
  farm there as a new connection point is: what every hour takes and, above it, the hours and the
  energy a connection with conditions would be held back each weather year
  (`docs/mv-first-case.md`, every figure from its JSON). The limits are a medium-voltage planning band
  of our own, said beside the figures. The new point takes a flat export (a battery that may discharge
  in any hour), sizes up to the transformer's rating, a medium-voltage connection's current at its own
  voltage, and a bus that serves others above 1 kV (V5 of the review of 8 December). Not done: a
  medium-voltage project in the app; the import contract and the screens stay low-voltage.

- **A study's run and a request's record as PDF.** The report of a run (each station's published
  figures, the limit, the validation in words, the method, and who signed it with its seal and how to
  verify it) comes from the same document model as a project's, so it is a PDF and a DOCX, in Swedish
  or English (`GET /api/v1/studies/{id}/runs/{run}/report.pdf`, `kapacitet report --study --run
  --format pdf`, a link in the study's view). A saved assessment prints as a record (what was asked,
  each study's verdict, the hours over a limit by weather year, the verification and its seal:
  `GET /api/v1/requests/{id}/record.pdf`, *Record (PDF)* under an answer). The project tree has a
  *Reports* group with every report kept, each opening its PDF (phase 2 of the report).
- **A DSO's own letterhead, a sealed report and PDF/A metadata.** With a name or a logo in the DSO's
  settings, its reports carry them in the band and "computed with Kapacitet+" in the foot. A kept
  report can be sealed in the chain of evidence by an approver (`POST /api/v1/reports/{number}/seal`,
  *Results > Study cases…*): the digest of each PDF, who sealed it and when, kept in
  `data/requests/report-seals.json`; the files stay as they were computed. Every PDF carries PDF/A-2b's
  XMP metadata and an sRGB output intent (the profile made by Pillow, nothing downloaded), added as an
  incremental update; a PDF/A validator has not been run on them (phase 3 of the report).

- **The DSO's recent decisions, set against the hourly study.** *Results > The DSO's recent
  decisions…* takes a CSV of the requests the DSO decided lately (the customer, what was asked for,
  approved, refused or with conditions) and assesses each as the application assesses one today
  (`POST /api/v1/decisions`, `engine/decisions.py`), classified by the DSO's own rule without
  envelopes. It says where the two disagree: requests it refused that every hour of the record
  carries, the capacity its method leaves, and requests it approved that break a limit in some hour.
  The last comparison is kept (`data/requests/decisions.json`), can be downloaded as a table, and the
  capacity report lists it with every disagreement (V3 of the review of 8 December).
- **The study criteria take the DSO's options.** *Study > Study criteria…* sets the conductor
  temperature, the inverters' power factor, the brief overloads admitted, the margin under the lower
  voltage limit, Velander's constants (with two published pairs to start from), a charger's share of
  its rating and a floor under the households' load, and the capacity screen's basis line says the
  options the figures hold.
- **The maps' background is the installation's to decide.** `KAPACITET_MAP_TILES` keeps OpenFreeMap,
  turns the background off (nothing fetched from anyone) or points it at a MapLibre style of the
  DSO's own with its credit (`KAPACITET_MAP_ATTRIBUTION`); a map is made only once `/meta` has said
  which, and *View > Map background* turns it off for one person (U16).
- **The start window shows what a project is worth.** The table of projects gives the hourly study
  over the static one (the median over the adoption orders, with their range), and projects and
  studies of many stations are two tabs at its top, both above the fold (U17).

- **A new connection point.** The request form assessed only the houses already in the network; the
  commonest request after a fuse upgrade is a new connection: a house on an empty plot, a garage, a
  charging point, a small solar farm, on a new service cable from a cabinet (finding U13 of the review
  of 8 December). *Study > New connection point…* (and a button on the request screen) asks for the
  cabinet, the cable, the main fuse, the household's annual energy, the solar inverter with its roof
  and any new load at full power; `POST /api/v1/newpoint` solves every hour of the weather record with
  the point in the network, at both ends of the MV band for its solar and at the low end for its load,
  against the situation a request meets (`engine/newpoint.py`). The answer gives the most solar and
  the most constant load the point takes by the static and by the hourly study, its fuse's
  entitlement against them, what stops more and when, and where the grid already breaks a limit
  before the point, so that nothing fits, it says so. Every figure is checked with the nonlinear power
  flow on every hour, a little more is not, and sizes are said rounded down.
- **What a connection with conditions would cost.** Where the solar or the load asked for is above
  what every hour takes, the answer says how many hours and how much energy a connection with
  conditions would be held back in each weather year, with the median and the range (V4: the risk a
  promoter signs against). With the room of each hour known in advance, and every weather year
  verified with the nonlinear power flow, as an approval verifies a request: the closed-form room
  counts active power alone and, for a load with reactive power behind a reactance, was far too kind
  in the years it was left to (found on the medium-voltage case, where only the verified year agreed
  with the firm figure).

- **The DSO's options of a study.** Four questions a DSO asks of its own network are now inputs of
  the study criteria, each off by default so that the study is the one published before them
  (findings P8, P9 and P13 of the review of 8 December): the conductor temperature the cable
  resistances are taken at (`conductor_temperature_c`; a warm cable has more resistance, and where
  the voltage binds it carries less), the power factor it requires of solar inverters
  (`pv_power_factor`, absorbing reactive power in both studies), and the brief overloads it admits
  in the hourly study (`overload_hours_per_year` and its ceiling for the transformer, and the same
  pair for a cable section): hours of each weather year above the loading limit, counted per element,
  never above the ceiling and never where a voltage limit is broken too. The sensitivity shows what
  each gives on the network: 40 and 60 °C, cos φ 0.95 and 0.90, 10 and 50 hours a year up to 120 %.
  The envelope studies are computed with the inverters at cos φ 1 only, and a computation asked for
  them below it is refused with what to do.
- **The DSO's static method for consumption: Velander.** A Swedish network information system sizes
  a low-voltage network section by section, each at Velander's peak for the customers behind it
  (`P = k1·W + k2·√W`, on their annual energy). With `static_consumption_rule = "velander"` and the
  DSO's own constants (they have no default; the file carries two published pairs as a starting
  point), the consumption capacity has a row for the DSO's count of new chargers beside the hourly
  study's (`static_velander` in `consumption.json`), and a study's station takes it as its static
  reference (`engine/velander.py`).
- **The protection design of a network built here.** `kapacitet design`, after the profiles and
  inside `kapacitet all`, fits each feeder's head fuse to the largest gG rating that protects its
  cable and melts within 5 s at the feeder's lowest single-phase fault current, and checks it carries
  the feeder's peak (today's load in every hour of the record, at the low end of the MV band, with the
  builder's own margin); where it does not, the feeder's main cable is laid in the next size of
  `main_cable_upgrade_types`. The reference network failed the check a planner makes first: five of
  its eleven feeders cleared a far-end fault in time (finding P14). What was decided, feeder by
  feeder, is in `grid/design.json`.
- **A section's fuse is its limit.** The cable table takes the fuse at a section's substation end
  (`fuse_a`, optional in `lines.csv` of the export contract, and written by the design): where it is
  below the cable's rating, every study, every check of a request and the envelopes hold the section
  to it, the protection check reads the fuse on record, and a request that breaks it says it is the
  feeder fuse. `kapacitet check` refuses a fuse of zero or below and warns of one above its cable.

- **Today's grid as the situation a request meets.** Where a network comes with its equipment
  records, the requests stage also computes the grid as it is today (`existing`: the solar on
  record, and nobody added), at each end of the MV band. The request form opens on it (*As connected
  today*), a request names it (`baseline: "existing"`), the queue builds on it, and an application
  from the portal or the inbox meets it in place of the planning situation
  (`api/main.published_situation`). A network without records, like the reference one, keeps the
  planning situation alone.
- **Study > Run.** A change of the DSO's method ended at a command to type. The capacity of the
  project in use is now computed again from the app (`POST /api/v1/run`: `kapacitet compute` in a
  process of its own, with the envelope studies where the project has them), with the stage it is
  on, how long it has run and how long the last run of its kind took, in a dialog and in the status
  bar; it can be stopped, and when it ends the server forgets what it had read (a restart under the
  supervisor, its caches emptied without one) and the screens show the new figures. A run that
  fails or is stopped says that its results are incomplete.
- **Study criteria.** The DSO's static method and the limits both studies hold are a dialog of
  their own (*Study > Study criteria…*, and one press from the capacity screen's header) instead of
  a section far down the method page; after a change it offers the run.
- **Study cases.** Every computation keeps, beside its report, what it was computed with (the
  method profile, the weather years, the adoption orders, the MV band) and its three figures;
  *Results > Study cases…* lists them with their PDFs. The report's fingerprint now covers the record
  (years and orders), so a quick computation and a full one are two reports.
- **A study's substation opens as a project.** A substation's name was a dead end: no map, no
  feeders, no request. *Open as a project* keeps its network as a project of its own
  (`POST /api/v1/studies/{id}/stations/{sid}/project`, one per substation) and computes its capacity;
  the project says which study and substation it came from.
- **The request form of a DSO.** In the order of an installer's notice: the main fuse, production,
  consumption. Another main fuse can be asked for, the commonest request there is (`fuse_a`): the
  request is assessed with it, and the answer sets the entitlement it adds against the new load that
  connection point takes by the hourly and the static study (`fuse_upgrade`). The inverter's own
  rating and its phases, the charger's phases and any charger power can be stated; a solar size
  above our estimate of the roof is assessed as stated. Where the house's fuse is too small for
  what was asked, the answer offers the same request with the fuse it needs.

- **A capacity report as PDF.** Every computation of a project's capacity now keeps its report beside
  its results (`results/reports/<number>/`, in Swedish and English), `kapacitet report --format pdf
  [--lang sv|en]` writes it, *File > Export report (.pdf)* downloads it (`GET /api/v1/report.pdf`),
  and `GET /api/v1/reports` lists the ones kept. It is numbered `KAP-<date of the computation>-<8
  characters of the fingerprint of its inputs>` on every page, and states the network, the criteria
  each with its basis, the capacity order by order, the transformer's year (a heat map and a duration
  curve), the feeders, the busiest hour, the most loaded sections, the highest voltages, the
  consumption by charging rule, the sensitivity, where the data come from, what it does not cover,
  and a block of signatures. One document model (`report/model.py`) gives the PDF and the DOCX, so
  the content is written once; the figures are vectors in the brand's typeface, embedded. The same
  computation gives the same file byte for byte (its date is the computation's), so a report can be
  sealed by its hash. The engine writes what the report prints with the study
  (`results/report_data.json`); the report computes nothing. ReportLab is the new optional extra
  `report`; without it the report is DOCX only and the routes say what to install.

- **A report a DSO can file.** `kapacitet report` writes the project's capacity report as DOCX in
  Swedish (`--study <dir> --run <run>`: a study's run), *File > Export report (.docx)* downloads it
  (`GET /api/v1/report.docx`), and a study's screen links its run's report beside the files
  (`GET /api/v1/studies/{id}/runs/{run}/report.docx`). It states the input data and their quality,
  the method and its criteria (the DSO's static profile), the static and the hourly study for
  generation and consumption, the validation, the version that computed them, the signature of a
  run, and that no native speaker has reviewed the Swedish. The DOCX is written with the standard
  library (`report/docx.py`: headings, paragraphs, tables, a header and a footer), and a test opens
  it again and checks each figure against its file.

- **A study of many stations in the workbench.** The start window lists the studies of the studies'
  folder (`KAPACITET_STUDY_DIR`), and *New study…* (also in the File menu) makes the demonstration,
  an empty study, or one from contract folders (a .zip with one folder per station, read in the
  browser) or from CGMES files with their table of customers. A study's screen (`#/study?id=`)
  builds its stations in a process of its own, with each station's step as it goes, shows each
  one's state, published capacities, binding limits and margin, and takes a run through collect,
  review, sign, publish and compare, with every file of the run to download. Opening a study
  restarts nothing: it is read from its folder. The routes (`/api/v1/studies…`, `api/studies.py`)
  call what `kapacitet study` calls, and a test checks that what the app publishes is byte for byte
  what the command publishes; they are the API's third place to write. Signing takes the approver's
  or the administrator's role, the rest a planner's.

- **A start window, and projects.** The interface opens on the projects of the server: the
  reference network and every network made in the app. *New project…* makes one in three steps
  from a network export (four CSV tables), from one of thirteen example networks (pandapower's
  low-voltage benchmark networks, synthetic and labelled so) or from a project file, and
  *Export (.zip)* writes a project as one. `GET /api/v1/templates`, `GET /api/v1/templates/{id}`
  and `GET /api/v1/datasets/{id}/project.zip` are new; `GET /api/v1/datasets` gained each
  network's summary and where it came from.
- **A workbench around the open project.** A bar with the logo and six menus (File, View, Study,
  Results, Tools, Help), a project tree (the network with its transformer, feeders and houses, the
  studies, the results), an output window that keeps what the program did with its time, and a
  status bar. Keys: **0** the start window, **T** the project tree, **O** the output window;
  **1**–**8** as before.
- **Study > Computation status…** says what is computed for the project, when, and the command
  that computes each part again. `/health` now gives every part its command, missing or not.
- **Installable.** The browser can install the interface with a window and an icon of its own
  (a web manifest; no service worker, nothing cached).

- **The consumption capacity, on screen.** It was computed for every project and shown nowhere:
  the capacity screen now has a section with the new EV chargers, heat pumps and constant loads the
  street takes by the hourly study, against the static study's convention (a constant load of the
  charger's rating in every hour): 24.5 chargers against 3 on the reference network. A house's panel
  says the load it alone can add, and the start window's card the chargers a project takes.

### Changed

- **The margin under the lower voltage limit is measured, point by point.** The limit holds for
  10-minute means and the studies compute hourly ones; the margin for the difference was 0.01 pu at
  every point. It is now, at each connection point, the largest drop the households' 10-minute load
  causes inside an hour beyond that hour's mean, over the pool year, through the network's own
  sensitivities (`voltage_resolution_margin = "measured"`, the default; "fixed" keeps the old
  figure). On the reference network, as designed with its fuses, it runs from 0.31 % near the
  transformer to 0.83 % at the far end of a long feeder, 0.55 % in the median (`hourly.json`,
  `limits.v_low_margin`; finding P7). A heat pump's cycling and a charger starting inside an hour are not in the
  10-minute profiles, and there is no 10-minute solar, so the upper limit keeps the fixed margin; a
  data folder without the 10-minute pool keeps it below too, and its results say which.
- **The station method is version 1.4.0.** The measured margin and the fuses as limits move a
  station's figures, so a study pinned to 1.3.0 is refused until its `study.toml` names 1.4.0.
- **The station method is version 1.3.0.** The hourly study without a floor at the static one, the
  DSO's criteria in both studies and the solar peak on the losses that hold at the peak move a
  station's figures, so the method a study pins moved with them: a study pinned to 1.2.0 is refused
  until its `study.toml` names 1.3.0 (`[dso] method_version`), and its next run says in its
  differences that the method changed.
- **An approval counts the hours no export limit can settle.** An envelope limits what a house
  exports, not what it uses of its own solar: where the earlier envelopes sit exactly at a limit,
  the new house's self-consumption takes away load they counted on. Those hours were counted in the
  reference year alone; `verification.all_years.baseline_limited_hours` now sums them over every
  year the approval verifies (3 hours of 11 years for the house the tests approve, the transformer
  at 100.03 % at most).
- **The reference network's figures, recomputed on 9 December 2026.** Over the MV band the static
  study connects 291 kW and the hourly study 414 kW (42 % more in the median adoption order, 21 % to
  123 % across the 20); at 1.00 pu, where the envelope studies stand, 413 and 554 kW, with 707 kW
  for the envelopes with perfect foresight and 516 kW issued the day before. New 11 kW chargers: 2
  by the static convention, 20 charging on arrival, 32 all starting at 01:00, 82.5 spread over the
  night. The README states each with its basis, and the data release is the new computation.
- **A study's table fits the window.** A figure and the limit that binds it share a cell, the
  consumption capacity is also said in the devices it was computed with (chargers), the list of
  names beside the table is gone, and the name stays in view where the window is still too narrow.
  A build says "1 of 3 substations built", which one is being built and at what step, and about
  how long is left, with the raw log folded under it.
- **One meaning per colour.** Grey is what the static study connects and green what the hourly
  study adds, on the capacity map, the request map and the tree alike (the request screen showed
  the static study's houses in green, and the tree keyed them the capacity screen's way). A house
  with no solar is a light grey of its own: it was told from a static one by a shade nobody could
  see.
- **The request's starting situation is named for what it is.** "Today" was a planning situation,
  the street full to the static limit; it is now called *Static limit reached*, and says so.
- The neighbourhood map's key lies low along the map's edge and folds away; it covered a third of
  the map.
- Where both studies admit the same solar in every adoption order, the capacity screen says so
  instead of "0 % more".
- A project's consumption capacity is said in kW of charger rating beside the count of chargers.

- **A project's capacity is computed over the MV band.** A project stood at one MV voltage, 1.00 pu,
  and a study's station at both ends of its band: the same network gave two capacities. A project's
  static and hourly capacity are now the lower of the two ends of `mv_voltage_band_pu` (0.98 and
  1.06 pu), order by order, with the end that binds (`binding_mv_pu`, `by_end`); the consumption is
  at the low end; the nodal maps, the hourly deployment and its map follow. A request is checked the
  same way, generation at both ends and consumption at the low one, and an approval is verified at
  every end (`request.check`, `queue.decide` with the model at each end): the request baselines at
  the band's ends are new files of the `requests` stage. The sensitivity holds the MV at 0.98, 1.00
  or 1.06 pu alone as three of its cases. The envelope studies, an experimental module, stay at the
  nominal voltage with the two studies at that voltage beside them (`nominal`). **The reference
  network's figures change**: see the README.
- **The solar profile of the capacity studies uses the losses that hold at the peak.** PVWatts'
  default of 14.08 % includes soiling, shading and availability, which lower a year's energy and not
  the output of a clean system on a clear spring day: with it no roof reached its inverter rating in
  eleven years. The hourly power is now computed with `pv_peak_losses_pct` (6.81 %: mismatch,
  wiring, connections, LID, nameplate) and a wind of 3 m/s on the modules; a request's energy and
  every value in SEK apply the year's losses on top (`profiles.pv.energy_factor`). Both are cases of
  the sensitivity, and the validation says the fleet's highest output against what the static study
  assumes (`pv_peak`).
- **The DSO's criteria bind both studies.** The highest loading and the largest voltage rise of the
  method profile bound the static study alone; they are now the loading limit of the network model
  and a check of the hourly study on every hour, against the same hour with nobody added.
- **The capacity for new chargers is published per charging rule.** "24.5 chargers against 3"
  compared a behaviour with a convention. `consumption.json` now has one row per way of charging
  (`ev_charging`): the static convention, every car starting at 01:00, on arrival, and starts spread
  from 23:00 to 03:00, each count solved on every hour of the record, with how low the synthetic
  households' night is against the measured profile. A DSO can set a coincidence factor for the
  static convention (`static_ev_coincidence`) and a floor under the synthetic household load
  (`household_base_load_floor_kw`); both are off by default.
- **The gain is said as a range, with what it is measured against.** The capacity screen and the
  report give the hourly study's gain over the static one as the median and the range over the
  adoption orders, name the static method it is measured against, and no longer say "×8" of the
  chargers. One adoption order, the hourly study's median one, is the order every screen shows.
- **A publication rounds every figure down to 5 kW.** A published capacity carried the decimals of its
  computation ("238.673333 kW"), an exactness the method does not have. `[disclosure] precision_kw`
  (5 by default, 0 turns it off) rounds every figure of a study's publication down; a small cell's
  coarser step (`round_kw`) still applies on top, and `rounded_to_kw` says which step a row took.
- **The verification on screen is the whole record.** The hourly deployment is solved on every hour
  of every weather year at both ends of the band (`hourly.json`: `record`), and the screen shows the
  limits applied (the voltage band less the planning margin), not the nominal ones.

- **The DSO's static method, as a profile.** The static study can be stated as the DSO states its
  own: the solar output of the summer snapshot (× AC rating), the household load then (the lowest
  daytime summer load, none, or a fixed figure per customer, which has no default), and the DSO's
  own limits on top of the model's: a largest voltage rise at a connection point over the same
  snapshot with nobody added, and a highest loading below the rating (`static_v_rise_limit_pct`,
  `static_max_loading_pct`, `static_fixed_load_kw`, new in `config/assumptions.toml`). A project
  keeps its profile in `data/requests/method_profile.json` (the Method screen, *The DSO's static
  method*; `GET/PUT /api/v1/method-profile`, with the role that changes the DSO's settings), and
  every process of that folder reads it into the study layer, so it reaches the engine's workers;
  a study states the same keys in its `study.toml` `[assumptions]`. The default profile is today's
  static study (51 installations, 414 kW in adoption order 9 of the reference network), and the
  solar output at 80 % gives the sensitivity's case (520.2 kW): a test checks both. A saved profile
  changes the static figures at the next computation of the capacity, and the screen gives the
  command. A study takes the DSO's own static results per customer from its screen
  (`PUT /studies/{id}/dso-static`), and its table shows each station's static capacity and model −
  DSO beside the hourly study once validated. Velander for the consumption snapshot is not in the
  profile: it is a formula for a group, and the profile does not yet group the customers by element.
- **Meter readings in the shapes metering systems write, and from the app.** Besides the long
  format with each instant's offset, the reader takes Swedish local time without an offset (a file
  whose every time lacks one: the hour the clocks show twice in October is taken in the meter's
  order, summer time first; a time shown once there, or the hour skipped in March, is left out and
  said), Wh, readings by the hour (`minutes` = 60, a complete hour in one reading), and one row per
  meter and day with 24 or 25 hourly or 96 to 100 quarter-hourly columns (`ingest/meter_formats.py`).
  Readings are uploaded to a project (*Add meter readings…* on its card, `PUT /datasets/{id}/meters`)
  or to a study (its screen, `PUT /studies/{id}/meters`) and checked at once; a project's build has
  the meters step a station has (the metered load in place of the pool's), and its card says how
  many customers have readings and over which period. A test builds and validates a station of the
  demonstration with readings in rows of a day and the tolerances of `study.toml`.
- **A study builds as many stations at once as the memory holds.** `study build` no longer runs six
  station processes by default: it runs what the free memory holds (the smaller of the memory
  available and the commit left, less 2 GB kept for the rest of the machine), at the largest peak a
  station of the study recorded in the same mode, or 1.5 GB before one has, and never more than the
  cores. `--jobs` still decides when given, and `study cases`, `options`, `devplan` and `scenarios`
  follow the same rule. The build says how many and why. Each station records the most memory its
  process took (`peak_memory_mb`): on the laptop it was measured on, 1.1 GB for 12 customers and
  1.7 GB for 146 in quick mode. While a study builds, Windows is asked not to suspend
  (`SetThreadExecutionState`); a jump of the clock all the same (a lid closed) is said after the
  build and marked on each station that was building then (`suspended_s`), since its seconds include
  that time. A station still runs in its own process: its imports cost about 3 s
  (`python -X importtime`), against the risk of one station's caches or paths reaching the next.
- **The weakest point takes fewer flows, with the same answer.** The five customers with the least
  linear headroom are searched with the nonlinear flow on their tightest hours, as before; the lowest
  is confirmed on every hour, and each of the other four is solved on every hour at that figure only:
  one that breaks a limit there is weaker, and is confirmed in turn. Before, each of the five was
  confirmed at its own figure, with its own rounds of searching again (`worst_point(confirm="all")`,
  kept to compare). The candidates are also searched on the 24 tightest hours of each year at the
  start, not 3, which saves rounds. On the 13 example networks in quick mode (generation at both ends
  of the MV band, consumption at the low end), both ways give the same customer and figure in all 39
  cases, in 231 s against 532 s; a small network with nothing to search again takes as long as before.
- **`tools/study_scale.py`** samples the free memory while the build runs and reports the least,
  counts hard links apart (the household pool a station links from the reference network is kept on
  disk once, though each station's folder counts it), and shows each station's peak. The weekly data
  suite builds five stations and writes their table to its summary.
- **A project can have a site of its own.** The last step of *New project* takes its position (the
  export's transformer, or typed) and its bidding zone, which is chosen, never guessed
  (`POST /datasets` `site`). The build's new `site` step finds the nearest SMHI temperature station
  with every weather year, writes the project's `study.toml` (a study's site layer) and fetches that
  place's STRÅNG irradiance, the station's temperature and the zone's prices into `<project>/raw`;
  `processed/site.json`, `/meta.dataset.site`, the project's card and the status bar say where the
  weather, the prices and the households come from. Without a site, the reference site's, as before.
- **Swedish cable types, and a table for the names of a network information system.** A NIS names
  its cables its own way (`AXQJ 4x150/41`, `N1XE-AR 4G150`), which pandapower's library does not
  know. `config/cable_types_se.toml` is a catalogue of Swedish low-voltage cables with their
  resistance, reactance, capacitance and current rating, each type with its manufacturer's
  datasheet, its address and the day it was read; a type without them is refused. The catalogue is TOML, like the rest of config/. It starts with
  AXQJ 4x50/16 to 4x240/72 (Nexans) and N1XV 4x10 and 4x16 (NKT); the datasheets give no
  capacitance, so it is 0 and the row says so. An export can bring an optional `cable_types.csv`
  that translates each name of `lines.csv` to a catalogue type or to its own data, and the build
  looks a name up there first, then in the catalogue, then in the library. A name none of them
  knows is an error that names it, with its sections, and step 2 of *New project* has a table to
  translate each one into the project's `cable_types.csv` (`GET /api/v1/cable-types` lists the
  catalogue). A translation to a type the catalogue lacks, without data of its own, is an error
  (`cable_map_type`).
- **SWEREF 99 TM coordinates are converted.** An export whose buses all give SWEREF 99 TM metres is
  converted to degrees and the check says so (`coordinates_converted`, a warning); metres for some
  buses and degrees for others is still an error. The check offers the transformer's position as the
  new project's site (`site_hint`).
- **A computation has two parts, and a project is built for its capacity first.** `compute --part
  capacity` computes what the four screens of an installation read: the capacity per adoption order
  by the static and the hourly study, the hourly study's deployment, the consumption capacity, the
  request's static baseline, the sensitivity of the two studies, the single-phase check, the
  validation and the protection. `compute --part envelopes` adds the envelopes per order and
  everything built on them; `compute` alone does both, as before. A project made in the app is
  ready to open once its capacity is computed (under a minute for the 12-house example network,
  quick), and where the envelopes are on the start window offers *Compute envelope studies*, a
  second build (`dataset build <id> --part envelopes`, `POST /datasets/{id}/build?part=envelopes`).
  `hosting_summary.json` holds only the measures computed and says which parts (`parts`), as
  `meta.json` does; `/health` has an `envelopes` part, and `results` is now the capacity part
  (`showcase.json` and `risk.json` moved to `envelopes`), so a project computed for its capacity is ready.
  `extra` is the capacity part's checks (validation, consumption, protection). Where the envelopes
  are on and a project lacks them, the screens show its capacity and the capacity screen says what
  to compute. The request's map is painted from the grid situations a request meets
  (`GET /baselines`).
- **Four parts are off unless an installation switches them on.** The dynamic operating envelopes,
  the Sweden screen, the 2030 scenarios and the applicant's portal stay in the code, tested, and are
  named in `KAPACITET_FEATURES` (`envelopes`, `national`, `scenarios`, `portal`, or `all`);
  `KAPACITET_ENVELOPES=1` switches the envelopes on alone. With none on, four screens remain: the
  neighbourhood, **Capacity** (the front page, called Static vs envelopes where the envelopes are on),
  the connection request and the method. A route of a part that is off answers 404 `feature_off`,
  `/health` and `/meta` list the parts, and `kapacitet instance check` reports them. Start the server
  with `KAPACITET_FEATURES=all` to see everything as before. The envelopes are now an experimental
  module: by the rule committed before the experiment, nothing that can be issued in advance
  connected more than the hourly study on any network measured.
- **Where the envelopes are off, a request is answered by the hourly study.** Its second verdict is
  firm when no hour of any weather year breaks a limit with all it asks for. The queue approves on
  that basis (`decision: "hourly"`, kept as a firm connection with `basis: "hourly"`) after checking
  every weather year again, and the DSO's rule does the same (`hourly`) or sends the application to
  a person with the hours it would break (`hourly_limits`); it never connects on an envelope then.
  A request cannot ask for the envelope scenario or a battery, the household's case of connecting
  now or waiting is not offered, and an assessment's hourly CSV names its columns as headroom.
- **With the portal on and the envelopes off, Operation is called Applications** and holds the
  applications and the settings of the rule and the portal; the rule's thresholds for curtailment
  are not shown, since nothing is curtailed.
- **The empty queue's message** no longer points to the envelope scenario.
- **Links to a screen are unchanged; a link to nothing opens the start window.** `#/compare` and
  the other seven open the project on that screen as before. `/` and `#/start` are the start
  window, where `/` used to open Static vs envelopes.
- **The eight screens left the top bar.** They are entries of the View, Study and Results menus
  and rows of the project tree, under the names they had. The language and the keys moved to the
  status bar, the theme and full screen to the View menu, the tour to Help.
- **`kapacitet dataset build <id>` builds in the network's own folder.** Typed by hand it used the
  folder it was typed in, which is the reference network's, and wrote that network's grid,
  profiles and results over. It now starts itself again in the network's folder, and a build
  refuses any other. A network's build also writes the redispatch report and the fleet's
  compliance check, and for an imported network every "not computed" note and `/health` name that
  build as the command, not `compute`.
- **A network made from tables is drawn.** `GET /api/v1/network` gives a house without an outline
  a square of its own footprint and a cable without a route a straight line, marks each such
  feature `drawn`, and says in `drawing` how many there are and whether the layout is a place or a
  schematic. `GET /api/v1/meta` says where the open network came from and whether it is synthetic,
  and each response's provenance follows it.
- **The sensitivity's transformer cases follow the network.** They are the standard units next to
  the network's own, for its own voltages, where they were 0.25 and 0.63 MVA at 10 kV for every
  network. The reference network's cases are the same as before.
- **The name and the logo are not part of the MIT licence.** The logo's files are in the
  repository (`web/public/brand`, the icons) so that the interface can show them; the README's
  licence section says the licence gives no right to use them for anything else.

- **The server refuses to listen beyond this machine without sign-in.** `kapacitet serve` with a
  host other than a loopback address now ends with exit code 2 until `KAPACITET_AUTH` is set to
  `oidc` or, on purpose, to `off`. The container listens on 0.0.0.0 inside, so `docker run` needs
  `-e KAPACITET_AUTH=off` (or the sign-in settings). On this machine it starts as before and says
  in its log that sign-in is off.
- **A network that is not radial is refused.** A ring, or two rows between the same two buses, was
  a warning and is now an error of the network check; the model refuses such tables too. Give
  cables laid in parallel as one row with `parallel`.
- **A study's publication.** `capacity.csv` and the GeoJSON gained
  `generation_shared_by_stations`, `consumption_shared_by_stations` (how many stations share the
  upstream headroom that caps a figure) and `rounded_to_kw`. The figures of a cell with fewer than
  20 customers are rounded down to 10 kW by default (`[disclosure] round_kw`,
  `round_below_customers`; `round_kw = 0` turns it off).
- **Validation is the DSO's verdict.** `[validation]` in `study.toml` holds the DSO's own
  tolerances. Without them no station is called validated; with them, a station outside a
  tolerance is not published. The validation report no longer counts a station without readings
  as validated.
- **The front page and the annual report lead with what can be issued.** The display figure of
  Static vs envelopes is the issuable range, not the perfect-foresight bound, and the annual
  report opens on the day-ahead basis. A link to the perfect-foresight filing now carries
  `basis=foresight`.
- **Sign-in misconfigured.** The API's replies say that sign-in cannot run and no longer which
  variable is missing; the server's log, the start-up and `kapacitet instance check` say it.
- **Results files** written from now on carry a `computed` block: when, the commit of the code and
  the library versions.

- **Swedish texts say that their language is not reviewed.** The notes of `study options` and
  `portfolio`, the development-plan inputs, a case's annex and drafts, the method dossier, the
  redispatch and meter-compliance pages and a draft publication carry one sentence saying that no
  native speaker has read them. A signed publication does not: signing is where the DSO takes the
  text as its own. The MV band's default source is printed in Swedish.

### Fixed

- **The reference network kept the open project's name in the project list.** With a project that has a
  site of its own in use (a medium-voltage example, or one placed at its own coordinates), the start window
  listed the reference network under that project's name. It is read from the reference network's own grid
  now (`datasets.reference_name`).
- **What the report PDFs showed when opened.** Opened in Chrome 158 and Edge 158, a request's record
  named the grid it met by its code ("existing"); it is now named as the screen names it ("As connected
  today", the queue with what it holds), and a name there is no word for is an en dash. The project's
  PDF cut its foot with an ellipsis where the status, the synthetic-data note and the language note did
  not fit one line; the foot now takes a short form of the note, whole (each sentence stays in the body).
  A run of 200 stations runs its table over pages with the header on each (`tests/test_report_paging.py`).
- **The report PDFs are PDF/A-2b, checked by veraPDF.** veraPDF 1.30.4 refused every report on one
  rule (6.1.7.1-2): ReportLab writes a stream's data and `endstream` back to back, and PDF/A asks for
  an end of line between them, outside the stream's length. ReportLab's stream formatting is wrapped
  to put a line feed there (`report/pdf.py`); every kind of report now passes, the signed one and one
  with a DSO's letterhead included. `tests/test_report_pdfa.py` checks the rule without the validator
  and runs veraPDF where `KAPACITET_VERAPDF` names it.
- **The report's Swedish, read through.** A feeder is an *utgående ledning* everywhere, as the
  glossary says (the report alone said *utledning*), an adoption order an *anslutningsordning*; the
  grammar is corrected (*Kund längst bort*, *skiljer dem åt*), and *inmatning*, which means feed-in,
  no longer names the transformer's forward direction. What the report says it does not cover is up to
  date (the inverters' power factor and brief overloads are options of the study now). The reviewer
  is not a native speaker, so the report and the glossary still say a native speaker's review is to
  be done (phase 3 of the report, review of 8 December).
- **The audit trail names the limit that bound, and never writes a load past it as the limit.** A
  curtailment bound by a feeder's head section cited the cable's rating, although the section's
  fuse was its limit; each event now carries the section's own limit (`rating_pct`), the element
  says "(its fuse)", and the uncontrolled loading is written to 0.01 % without ever rounding a load
  past its limit down to it (an hour at 100.012 % read "100.0" against 100). The published trails
  were written again; two tests whose premise was the old network (more critical hours at 1.06 pu,
  no power-flow solution at six times a house's share) now state what they check on any network.
- **A project's report carries the project's name.** The report of a project made in the app was
  titled with its grid's site, the word "imported"; it now takes the name the project was given.
- The comparison with a bigger transformer set the envelopes, computed at 1.00 pu, against the
  static and the hourly study over the MV band: it now reads both studies at the envelopes' own
  voltage (`summaries.at_nominal`), on the screen and in `/reinforcement` and `/business`.
- A long status in a house's data sheet pushed into its label ("Connectior").
- **A static figure was published as the hourly one.** The hourly search never went below the static
  study's count. With a static method less strict than the record (a solar factor of 0.6), the
  reference network gave 687 kW for both studies, a figure with 513 hours above a limit. The static
  count is now only where the search starts, and the screen says what a static figure above the
  hourly one costs in hours.
- **The import took a transformer's rated voltage as the network's.** A unit rated 0.42 kV put the
  limits of ±10 % on 420 V. The network's nominal voltage is its own figure now (`lv_nominal_kv`),
  the tap changer's step, range and neutral are columns of the contract with their direction written
  down, and voltages in volts, a tap outside its range and half a position are errors that name the
  figure.
- The capacity screen's map painted every house grey on the first visit to a project, until the page
  was loaded again: the map kept its first answer.
- Pressing a section near the end of a page marked the one before it in the section bar.
- The run's report printed the engine's codes ("voltage", "not_validated") and the project's an
  English sentence in the Swedish text.

- A study in a deep folder on Windows failed with "no such file or directory": a temporary file
  was 14 characters longer than its file. It is now never longer, and a path Windows refuses for
  its length says the length, the limit and what to do.
- A station whose process ended without a result said only its exit code; it now gives the last
  line of the station's log and where the log is. A case's own error is no longer cut at 200
  characters, which lost the file's name.
- A logo whose image data was not exactly the image its header declares was accepted.
- The preview of the portal's bar, in the DSO's settings, showed the product's white logo on a white
  bar until the DSO typed its name; it now shows the dark bar the portal shows then.
- The RFC 3161 tokens a chain still owes were listed in the folder's own order, not in line order;
  with PostgreSQL, in whatever order the table gave them. Both are now in line order.
- An identity provider that does not answer gave a server error; it is now `provider_unavailable`.
- `kapacitet study options` ended with a `KeyError` and exit code 1 after writing its files.
- The first evaluation after a start waited on eight years of ENTSO-E prices read point by point;
  a year is now read in arrays, with identical results.
- Identifiers that name a folder or a file (a network of the app, a station, a run, a case) no
  longer accept a final newline.
- The README said the API had no authentication, that re-issuing during the day was outside the
  prototype, that an application was stored with the address, and that 1 146 hours were limited
  on the day-ahead basis (1 240). It now also says that the intraday replica fails its scorecard.
- **A real export could describe another network and still pass the check.** The check now stops
  an export whose cable types the library does not know (named as a NIS names them, without r/x/c),
  whose lengths read like kilometres, whose coordinates are SWEREF 99 TM metres, or that leaves a
  required value blank or writes a word where a number goes; each says what to do. A blank fuse no
  longer passes the check to fail later in the build. *New project* offers one way out for unknown
  cable types: build them with the site's default cable, which the check then reports as a warning.
- **On a network where every house fits, the screens said what is only true of the reference
  network.** The verification marked "Fail" next to 0 hours above a limit without control, the
  sentence under it named the transformer as the binding limit, the business case priced deferring
  a transformer swap nobody needs, the curtailment curve piled its labels on one point, a request
  called the grid "full for that method", and the status bar called the imported network, weather
  and prices real. Each is now drawn from the project's own figures: 0 hours passes; the binding
  limit is the one broken in the most hours, or none; there is no reinforcement case when the
  envelopes add nothing over the hourly study or a bigger transformer adds no capacity
  (`reinforcement_no_gain`, `reinforcement_not_binding`); equal marks share one label; and the status
  bar says that the weather and prices are the reference site's and which cables the build assumed.
- **A project built on assumptions looked ready like any other.** The build counted each fallback
  (a cable built as the default type, the transformer's impedance from the contract's default) and
  no screen read the count. The project's card now lists what the build assumed, with how many
  elements each touches and the type names a default cable stood in for; a project whose cables or
  transformer rest on an assumption says "Ready, with assumptions" in the start window, and the
  output window lists them when its build ends. `GET /datasets` and `/meta` carry them as
  `assumptions`.
- **A CSV saved by older versions of Excel (Windows-1252) ended in a traceback**, and in the browser
  its å, ä and ö turned into replacement characters without a word. Such a file is now read as
  Windows-1252, with a note in the report, by the command and by the browser alike.
- **POST /check and a new project read every CSV with commas and decimal points**, so a semicolon
  export from Swedish Excel, which `kapacitet check` read correctly, came out wrong in the browser.
  Every reader of the contract now reads a file the same way.
- The full test run with data failed in `tests/test_mv_band.py` depending on the order of the
  modules: a test server's warm-up, still loading the reference network, filled the caches while
  the next module read the tiny grid. The warm-up now stops once the caches are emptied under it
  (`KAPACITET_WARM=0` turns it off, as the tests do), the spot prices are kept per downloads folder,
  and a weekly workflow (`data-suite`) runs the whole suite on the published data.

### Added

- **The hourly study's deployment on the map.** `GET /api/v1/hourly` gives the median order's
  hourly-study deployment, its verification over every weather year and what the next house would
  break, and `/state/hourly` and `/state/hourly_static` its two states. A network built from now on
  writes them (`results/hourly.json`); for one built before, the server computes them the first time
  and keeps them in `requests/cache/hourly/`, so no data bundle had to change.

- `tools/envelope_networks.py` and `docs/envelopes-by-network.md`: the capacity stages and the
  intraday scorecard on three benchmark networks at two MV voltages, with the decision rule
  committed before any case was computed. **No case passes it:** what can be issued connects less
  solar than the hourly study without control in all six, with no hour above a limit. The
  document has the tables and what follows; the README says it beside the intraday scorecard.
- `tools/study_scale.py` and `docs/study-scale.md`: a synthetic study of any number of stations and
  the time and disk of each. Run with three stations to see that it works; the measurement of 50
  has not been made, and the page carries no figure until it is.
- `SECURITY.md`, and the paragraphs of elmarknadslagen (2026:1281) that replace ellagen's on
  1 January 2027 beside the conditions of Ei2025:01.
