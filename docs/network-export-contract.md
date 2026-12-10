<!-- Generated from src/kapacitet/importer/contract.py. Do not edit by hand:
     tests/test_importer.py checks that this file still matches the code. -->

# Network export contract

Four CSV files in one directory, with a header row, and two optional ones, `equipment.csv` and `cable_types.csv`, which are checked and used when they are there. Comma separated, or semicolon separated with a decimal comma as Excel writes it in Sweden; UTF-8, or Windows-1252 as older versions of Excel save it, which the report then notes. Lengths are metres and voltages kilovolts; coordinates are WGS84 degrees, or SWEREF 99 TM metres for every bus, which are converted and the report says so.
Run `python -m kapacitet check <directory>` to get a data-quality report before sending anything.

A medium-voltage network comes in through the same four files. Its transformer row is the supply transformer (rated 1 kV or more on its secondary, for example 130/20 kV, with vk_percent and vkr_percent given: the low-voltage fallbacks do not fit it), its lines are the medium-voltage cables (a type pandapower's library or cable_types.csv knows, or r, x, c and max_i: there is no default cable), and customers.csv lists its connection points, secondary substations and large customers, each with `peak_kw` (its highest hourly load) and, where known, `annual_kwh`; `fuse_a` is not asked, and equipment.csv is not read. It is built as a medium-voltage project: each point's hourly load is the synthetic households' shape scaled to its peak, and its studies are each bus's capacity and new connection points.

## `buses.csv`

Every point where something connects: the substation, cable cabinets and service points.

| column | unit | required | meaning | if missing |
| --- | --- | --- | --- | --- |
| `bus_id` | - | yes | Unique identifier, any string or integer. | - |
| `kind` | - | yes | substation, cabinet or service. | - |
| `name` | - | no | Label for the map and the reports. | the identifier |
| `lon` | degrees | no | Longitude, WGS84 degrees, or the SWEREF 99 TM easting (metres, converted). | no map, the engine still runs |
| `lat` | degrees | no | Latitude, WGS84 degrees, or the SWEREF 99 TM northing (metres, converted). | no map, the engine still runs |

## `lines.csv`

Low-voltage cables and overhead spans, one row per section. The sections must form a tree: one path from the transformer to every bus. A ring that is closed in the export, or two rows between the same two buses, is refused as a meshed network: open each ring at its normal open point, and give cables laid in parallel as one row with their `parallel` count.

| column | unit | required | meaning | if missing |
| --- | --- | --- | --- | --- |
| `line_id` | - | yes | Unique identifier. | - |
| `from_bus` | - | yes | bus_id at the substation end. | - |
| `to_bus` | - | yes | bus_id at the far end. | - |
| `length_m` | m | yes | Route length of the section. | - |
| `std_type` | - | no | Cable type name, for example NAYY 4x150 SE. A name the library does not know needs the r/x/c columns. | the r/x/c columns, or the site default cable |
| `r_ohm_per_km` | ohm/km | no | Positive-sequence resistance. | looked up from std_type |
| `x_ohm_per_km` | ohm/km | no | Positive-sequence reactance. | looked up from std_type |
| `c_nf_per_km` | nF/km | no | Positive-sequence capacitance. | looked up from std_type |
| `max_i_ka` | kA | no | Continuous current rating. | looked up from std_type |
| `parallel` | - | no | Cables in parallel on this section. | 1 |
| `fuse_a` | A | no | Rated current of the fuse at the substation end of this section, where it has one: a feeder's head fuse at the substation, a fused branch in a cabinet. Below the cable's rating, the fuse is the section's limit in every study. | no fuse on record: the cable's own rating is the section's limit |

## `transformer.csv`

The secondary substation transformer, one row. A medium-voltage network gives its supply transformer instead (rated 1 kV or more on its secondary, for example 130/20 kV): its customers.csv then lists the network's connection points, secondary substations and large customers, each with its peak_kw.

| column | unit | required | meaning | if missing |
| --- | --- | --- | --- | --- |
| `lv_bus` | - | yes | bus_id of the low-voltage busbar. | - |
| `sn_mva` | MVA | yes | Rated apparent power. | - |
| `vn_hv_kv` | kV | yes | Rated medium-voltage side voltage, in kilovolts (10.5, not 10500). | - |
| `vn_lv_kv` | kV | yes | Rated low-voltage side voltage, in kilovolts (0.42 or 0.4, not 420). It sets the transformer's ratio; the voltage limits are on `lv_nominal_kv`. | - |
| `lv_nominal_kv` | kV | no | Nominal voltage of the low-voltage network: the base of the voltage limits and of every per-unit figure. | 0.4 for a transformer rated 0.38 to 0.44 kV on its low-voltage side (a 0.42 kV secondary feeds a 400 V network and stands 5 % above it at no load); otherwise the rated voltage itself |
| `vk_percent` | % | no | Short-circuit voltage. | 4.0 |
| `vkr_percent` | % | no | Resistive part of the short-circuit voltage. | 1.325 |
| `vector_group` | - | no | Winding connection, for example Dyn. | Dyn, which is what a Swedish distribution transformer is |
| `tap_pos` | - | no | Off-load tap position, counted from `tap_neutral`. The changer is on the medium-voltage winding: each step above neutral adds `tap_step_percent` of turns there, which lowers the low-voltage side by as much. | the neutral position |
| `tap_neutral` | - | no | The position at which the ratio is the rated one. | 0 |
| `tap_min` | - | no | Lowest position of the changer. | two steps below neutral |
| `tap_max` | - | no | Highest position of the changer. | two steps above neutral |
| `tap_step_percent` | % | no | Change of the ratio per step. | 2.5 |

## `customers.csv`

Connection points. One row per metering point, not per building.

| column | unit | required | meaning | if missing |
| --- | --- | --- | --- | --- |
| `customer_id` | - | yes | Unique identifier. | - |
| `bus` | - | yes | bus_id of the service point it hangs from. | - |
| `fuse_a` | A | yes | Main fuse rating per phase. Not asked of a medium-voltage network. | - |
| `peak_kw` | kW | no | A medium-voltage network's connection point: its highest hourly load in the year, which its hourly load is scaled to. Asked of a medium-voltage network only. | a low-voltage network does not use it |
| `phase` | - | no | a, b or c for a single-phase service, blank for three-phase. | three-phase, which understates voltage unbalance |
| `footprint_m2` | m2 | no | Roof area available for PV. | no rooftop PV potential is estimated for this customer |
| `annual_kwh` | kWh | no | Metered annual consumption. | nothing to compare: the engine's household profiles are synthetic either way, and a given value is only compared with them and reported |

## `equipment.csv` (optional)

Optional. What is already connected behind each meter: solar PV, batteries, EV chargers and heat pumps, one row per customer that has any. A customer without a row has none of them on record.

| column | unit | required | meaning | if missing |
| --- | --- | --- | --- | --- |
| `customer_id` | - | yes | customer_id in customers.csv. | - |
| `pv_kwp` | kWp | no | Installed PV, DC peak. | no PV is counted for this customer |
| `pv_kw_ac` | kW | no | PV inverter AC rating. | pv_kwp divided by the site's DC/AC ratio |
| `pv_phase` | - | no | a, b or c for a single-phase inverter, abc for a three-phase one. | the phase allocation rule of config/assumptions.toml |
| `battery_kwh` | kWh | no | Usable battery capacity. | no battery is counted |
| `battery_kw` | kW | no | Battery power rating. | no battery is counted |
| `ev_charger_kw` | kW | no | EV charger rating. | no charger is counted |
| `ev_phases` | - | no | 1 or 3: the phases the charger uses. | 3, which is what a wallbox at a Swedish villa normally is |
| `heat_pump` | - | no | yes or no. | not known, so the study's share of heat pumps applies |
| `heat_pump_kw` | kW | no | Heat pump electrical rating. | the heat pump model's own sizing |
| `source` | - | no | Where the record comes from, for example the installer's notification. | the record's source is reported as not stated |
| `connected_on` | date | no | When it was connected, YYYY-MM-DD. | taken as connected before the study |

## `cable_types.csv` (optional)

Optional. How the network information system names its cables, translated: each std_type of lines.csv to a type of Kapacitet+'s catalogue of Swedish cables (config/cable_types_se.toml, every type with its manufacturer's source), or to its own electrical data. A name neither this table, the catalogue nor pandapower's library knows is an error that names it.

| column | unit | required | meaning | if missing |
| --- | --- | --- | --- | --- |
| `name` | - | yes | A std_type of lines.csv, exactly as written there. | - |
| `type` | - | no | A type of the catalogue, for example AXQJ 4x150/41. | the row's own electrical data |
| `r_ohm_per_km` | Ω/km | no | Resistance per km. | the catalogue type's |
| `x_ohm_per_km` | Ω/km | no | Reactance per km. | the catalogue type's |
| `c_nf_per_km` | nF/km | no | Capacitance per km. | the catalogue type's |
| `max_i_ka` | kA | no | Current rating. | the catalogue type's |
