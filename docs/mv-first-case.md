# A first medium-voltage case (synthetic)

Written by `tools/mv_case.py` from `docs/mv-first-case.json`; every figure below is from that file.
This is V5 of the review of 8 December 2026 at its smallest useful size: the engine on a 20 kV
network, with large connections assessed as the application assesses a new connection point.

## The network and what is assumed

- **Network:** Synthetic medium-voltage feeder (CIGRE MV benchmark, feeder 1): 11 buses and 10 cable sections behind one 25 MVA 110/20 kV (CIGRE) transformer, radial as CIGRE leaves its switches. A reference network, not a DSO's.
- **Load:** 9 medium-voltage points, each the benchmark's peak there; its hourly load is a sum of the synthetic households of the pool, as many as an annual energy of peak × 4500 h (residential) or × 3500 h (commercial), scaled so that its highest hour of 2025 is the benchmark's peak. Commercial load takes the households' shape: a simplification.
- **Limits (our placeholders, not a DSO's):** customer voltages 0.95–1.05 pu at the 20 kV points, the HV source between 1.02 and 1.04 pu (each end checked; it stands in for the substation's on-load tap changer holding its 20 kV busbar, as the benchmark's transformer has none), cables and transformer at 100 % of their ratings.
- **The transformer** serves this feeder alone: the load the benchmark puts on its busbar, which stands for its other feeders, is left out, so the busbar is free for a new connection.
- **Weather years:** 11 (2015–2025).

## Three large connections

| Connection | Asked | Every hour takes | Static snapshot | Held back with conditions (median year, range; 1 year in 10) | What stops more |
|---|---|---|---|---|---|
| A 10 MW battery at the substation's 20 kV busbar (export) | 10.00 MW | 14.79 MW | 14.85 MW | nothing: it fits every hour | line_rev (2015) |
| A 10 MW battery at the substation's 20 kV busbar (import) | 10.00 MW | 1.92 MW | 1.92 MW | 647 h (642–652), 1 190 MWh, 1.4 % of its energy; 1.4 % | under_v (2015) |
| A 2 MW charging hub at the far end of the feeder (import) | 2.00 MW | 0.14 MW | 0.14 MW | 4833 h (4828–4844), 3 494 MWh, 19.9 % of its energy; 19.9 % | under_v (2015) |
| A 5 MW solar farm halfway along the feeder (export) | 5.00 MW | 2.28 MW | 2.18 MW | 743 h (556–895), 590 MWh, 10.1 % of its energy; 10.6 % | over_v (2020) |

Every weather year of a connection with conditions is verified with the nonlinear power flow. The
closed-form room alone counts the point's active power, and here the reactive power of a load through the
110/20 kV transformer's reactance is most of the voltage drop: left to it, the battery's charging was held
back in one year of eleven instead of in every one, which is why the new point verifies every year. And
where the closed-form room is too low, each hour held back is searched upwards to the grid's own room
(engine/curtailment.py): kept as it was, it held the solar farm back about 12 % more energy than the grid
does at 1.04 pu, and three to four times more at 1.02 pu (measured on 17-12-2026). The share of the energy
is of what the connection would deliver without conditions; a battery's is of running at full power every
hour, its hardest case. `--reports` writes each case's connection study (PDF, DOCX, CSV).

## What this shows, and what it does not

- The engine needs nothing of low voltage to answer a medium-voltage question: the same power flow, the
  same screens and the same verification, on a network at 20 kV behind a 110/20 kV transformer.
- The far end of the feeder sits close to the lower voltage limit at peak load, so little new load fits
  there firm; the busbar takes much more, and its limit is the far end's voltage too.
- The answer a promoter of a battery or a charging hub signs against is the last two columns: the hours a
  year a connection above what every hour takes would be held back, with the weather years' spread.
- The same network is an example project in the app (*New project…*), with each bus's capacity and the new
  connection point on its screens, and a DSO's own medium-voltage network comes in through the same contract
  (docs/network-export-contract.md). Not done: the DSO's own limits and load profiles of large customers,
  and validation against a DSO's network.
  Each figure here is from a synthetic network and stays one until it is run on a DSO's.
