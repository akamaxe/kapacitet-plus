"""Data-quality report on an operator's network export.

This is the first thing a DSO gets from us, before any capacity number: a list of what
their low-voltage records can and cannot support, with a count on every line. It runs on
the four CSV files of `contract.py`, and on the optional `equipment.csv` when it is there, and
needs nothing else.

Severities. An `error` stops the import, because the engine would otherwise be answering a
question about a network that does not exist. A `warning` means the import proceeds on a
documented fallback and the result carries that caveat. A `note` records something worth
knowing that costs nothing.

Every finding carries a `code` and its `params` next to the English `message`, so the interface
can say it in any of its languages (`chk.msg.<code>` in web/src/lib/i18n); `MESSAGES` is the one
place the English wording lives, and tests/test_messages.py holds both languages to it.

Structure is not enough. A real export can be well formed and describe another network: cable types
named as the operator's NIS names them, which no library knows; lengths in kilometres in the metres
column; SWEREF 99 TM metres in the degree columns; a required value left blank. Each of those is an
error here, with what to do (tests/test_dirty_exports.py, the twelve exports of the technical review
of 14-11-2026). The one explicit way out is `default_cable`: build the unknown types with the site's
default cable, which the project then carries as an assumption it shows.

Every reader of the contract's CSV goes through `read_table` (a file) or `read_files` (text from the
browser), so the CLI, POST /check and a new project read a file alike: comma or semicolon separated,
a decimal comma with the semicolon, and UTF-8 or else Windows-1252, which older versions of Excel
write for "CSV (semicolon)" in Sweden, said in a note.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from ..cache import memo
from .contract import ALL_TABLES, BY_NAME, NO, PV_PHASE_LABELS, TABLES, YES

ERROR, WARNING, NOTE = "error", "warning", "note"
UTF8, CP1252 = "utf-8", "windows-1252"
LV_MAX_SECTION_M = 2000.0
# below either, the lengths are not metres: a low-voltage section is tens of metres, and a network
# has at least a service cable's worth of route per customer
MIN_MEDIAN_SECTION_M = 3.0
MIN_ROUTE_PER_CUSTOMER_M = 1.0
# WGS84 degrees of Sweden (as a study's [site] takes them, study/config.py), and the SWEREF 99 TM
# metres (EPSG:3006) the country's own maps use, which a NIS export often has in its x/y columns
SWEDEN_LAT, SWEDEN_LON = (55.0, 69.5), (10.5, 24.5)
SWEREF_E, SWEREF_N = (200_000.0, 1_000_000.0), (6_100_000.0, 7_700_000.0)
PLAUSIBLE_FUSES = {16, 20, 25, 35, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400}
# identifiers are read as text, so "007" stays "007" and matches a meter or equipment record
IDENTIFIERS = dict.fromkeys(("bus_id", "line_id", "from_bus", "to_bus", "lv_bus", "bus", "customer_id"), str)


MESSAGES = {
    "missing_file": "{table}.csv is not in the export",
    "missing_column": "{table}.csv has no {columns}",
    "empty_identifier": "{table}.csv has rows without {key}",
    "duplicate_identifier": "{table}.csv repeats {key}",
    "transformer_count": "exactly one transformer is supported; the export has {n}",
    "dangling_cable": "lines.csv refers to {column} values that are not in buses.csv",
    "transformer_bus": "the transformer's lv_bus is not in buses.csv",
    "island": "buses cannot be reached from the transformer",
    "meshed_network": ("the network is not radial: {n} cable sections close a loop or run in parallel with another. "
                       "The engine computes radial feeders only and could miss an overload on such a section, so "
                       "the network cannot be used: open each ring at its normal open point, and give cables laid "
                       "in parallel as one section with its `parallel` count"),
    "cable_type": "sections with neither a type name nor full r/x/c data; the site default cable will be assumed",
    "cable_type_unknown": ("sections whose cable type neither cable_types.csv, the catalogue of Swedish cables nor "
                           "the library knows, and that have no r/x/c data: {types}. Translate the names in "
                           "cable_types.csv, or give their r_ohm_per_km, x_ohm_per_km, c_nf_per_km and max_i_ka"),
    "cable_type_unknown_assumed": ("sections whose cable type is not in the library: {types}. The default cable "
                                   "{cable} is assumed for them, as asked, and the project says so"),
    "cable_length_missing": "sections with a missing or non-positive length",
    "line_fuse_not_positive": "sections whose fuse_a is zero or negative; leave it blank where a section has no fuse",
    "line_fuse_above_cable": ("sections whose fuse is rated above their cable's own rating (the fuse limits "
                              "nothing there and does not protect the cable), for example {example}"),
    "cable_length_units": ("the sections are {median} m long at the median, which reads like kilometres in "
                           "length_m: the contract's lengths are metres"),
    "cable_length_long": "sections longer than {m} m, which is unusual at low voltage and often means metres and feet are mixed",
    "transformer_rating": "sn_mva is {value}, which is not a distribution transformer",
    "transformer_rating_mv": "sn_mva is {value}, which is not the transformer of a medium-voltage network (1 to 200 MVA)",
    "transformer_voltage_range_mv": ("vn_hv_kv is {hv} and vn_lv_kv is {lv}: the transformer of a medium-voltage network "
                                     "steps a high voltage of 20 to 245 kV down to 1 to 52 kV"),
    "medium_voltage_network": ("a medium-voltage network: its transformer steps {hv} kV down to {lv} kV, and each row of "
                               "customers.csv is a connection point with its peak_kw (fuse_a is not asked)"),
    "mv_peak_not_positive": "connection points whose peak_kw is zero or negative, for example {example}",
    "mv_annual_assumed": ("connection points without annual_kwh: their annual energy is taken as peak_kw times {hours} "
                          "hours, a placeholder that shapes their hourly load"),
    "mv_equipment_ignored": "equipment.csv is not read for a medium-voltage network",
    "cable_type_unknown_mv": ("cable types neither pandapower's library nor cable_types.csv knows: {types}. A "
                              "medium-voltage network has no default cable: give r_ohm_per_km, x_ohm_per_km, "
                              "c_nf_per_km and max_i_ka for them, or translate them in cable_types.csv"),
    "transformer_voltage_units": ("vn_hv_kv is {hv} and vn_lv_kv is {lv}, which read like volts: the contract's "
                                  "voltages are kilovolts ({hv_kv} and {lv_kv})"),
    "transformer_voltage_range": ("vn_hv_kv is {hv} and vn_lv_kv is {lv}: a secondary substation steps a medium "
                                  "voltage of 1 to 60 kV down to a low voltage of 0.2 to 1 kV"),
    "lv_nominal_range": ("lv_nominal_kv is {nominal} and the transformer's rated low-voltage side is {rated} kV: the "
                         "network's nominal voltage is within 10 % of it"),
    "lv_rated_above_nominal": ("the transformer is rated {rated} kV on a {nominal} kV network: the voltage limits "
                               "are on {nominal} kV, and at no load the low-voltage side stands {pct} % above it"),
    "lv_rated_below_nominal": ("the transformer is rated {rated} kV on a {nominal} kV network: the voltage limits "
                               "are on {nominal} kV, and at no load the low-voltage side stands {pct} % below it"),
    "tap_range": ("the tap changer runs from tap_min {lo} to tap_max {hi} with its neutral at {neutral}, in steps "
                  "of {step} %: the neutral lies within the range, and a step is above 0 and at most 5 %"),
    "tap_out_of_range": ("tap_pos is {pos}, outside the changer's range of {lo} to {hi} (neutral {neutral}). If "
                         "the positions are numbered another way, 1 to 5 for example, give tap_neutral, tap_min "
                         "and tap_max"),
    "tap_not_whole": "tap_pos is {pos}, which is not a whole position",
    "tap_above_neutral": ("tap position {pos} is {steps} steps of {step} % above neutral, read as more turns on "
                          "the medium-voltage winding: the low-voltage side stands {pct} % lower. Check that the "
                          "numbering runs this way"),
    "tap_below_neutral": ("tap position {pos} is {steps} steps of {step} % below neutral, read as fewer turns on "
                          "the medium-voltage winding: the low-voltage side stands {pct} % higher. Check that the "
                          "numbering runs this way"),
    "vector_group": "not given, Dyn assumed",
    "orphan_customer": "customers whose bus is not in buses.csv",
    "fuse_rating": "customers with a fuse that is not a standard size, for example {fuse} A",
    "phase_not_recorded": "no phase column, so every service is taken as three-phase and voltage unbalance is understated",
    "phase_not_recorded_cost": "no phase column, so every service is taken as three-phase and voltage unbalance is understated; on the reference grid with single-phase inverters, not knowing the phases costs {pct} % of the static hosting capacity in the median placement",
    "phase_all_three": "every service is three-phase",
    "phase_some_blank": "services recorded as three-phase or with no phase given",
    "phase_value": "unrecognised phase labels, for example {label}",
    "footprint_column": "no footprint_m2 column, so no rooftop PV potential can be estimated",
    "footprint_blank": "customers without footprint_m2, so no rooftop PV potential can be estimated",
    "annual_kwh_column": "no annual_kwh column, so the synthetic household profiles cannot be compared with metered consumption",
    "annual_kwh_blank": "customers without annual_kwh, whose synthetic household profiles cannot be compared with metered consumption",
    "no_coordinates": "buses.csv has no usable lon/lat, so the map cannot be drawn",
    "coordinates_partial": "buses without lon/lat, which the map cannot place",
    "coordinates_sweref": ("some lon/lat look like SWEREF 99 TM metres, for example E {e} and N {n}, and others like "
                           "degrees: give every bus in one system, longitude and latitude in degrees or SWEREF 99 TM"),
    "coordinates_converted": ("lon/lat are SWEREF 99 TM metres, for example E {e} and N {n}: converted to degrees, "
                              "{lat}, {lon} there"),
    "cable_map_type": ("cable_types.csv translates {name} to {type}, which the catalogue does not have, and gives no "
                       "electrical data of its own: name a type of config/cable_types_se.toml, or give r, x, c and max_i"),
    "coordinates_out_of_range": "lon/lat outside the range of degrees, for example {lon}, {lat}",
    "coordinates_outside_sweden": "buses with coordinates outside Sweden, for example {lon}, {lat}",
    "required_blank": "{table}.csv has rows without {column}, for example {key} {example}",
    "not_a_number": "{table}.csv has {column} values that are not numbers, for example {value}",
    "encoding_cp1252": ("{tables}: not UTF-8, so read as Windows-1252, as older versions of Excel save a CSV. "
                        "Check that å, ä and ö look right"),
    "empty_export": "no contract files found in {directory}",
    # a CGMES network's conversion (importer/cim.py), before there is a contract to check
    "cim_unmapped_consumer": "EnergyConsumers that cim_customers.csv does not name, for example {mrid}: each needs a customer_id and a fuse_a",
    "cim_shared_island": "the low-voltage network is also fed by transformer {mrid}; a station has one transformer, so the open point between them has to be open in the SSH profile",
    "cim_contract": "the network cannot be written as the contract: {message}",
    "cim_converter": "the CGMES converter reports: {message}",
    "cim_no_station": "no in-service transformer steps down to {kv} kV or less",
    "cim_unreached_consumer": "low-voltage EnergyConsumers that no transformer reaches, for example {mrid}, so they are in no station",
    "cim_mapping_unused": "rows of cim_customers.csv whose EnergyConsumer is in no station, for example {mrid}",
    # equipment.csv, the optional table of what is already connected behind each meter
    "equipment_unknown_customer": "equipment.csv names customers that are not in customers.csv, for example {customer}; their rows are not counted",
    "equipment_value": "equipment.csv has {column} values that are not a number of zero or more, for example {value}",
    "equipment_phase": "equipment.csv has pv_phase labels other than a, b, c and abc, for example {label}",
    "equipment_ev_phases": "equipment.csv has ev_phases other than 1 and 3, for example {value}",
    "equipment_heat_pump": "equipment.csv has heat_pump values other than yes and no, for example {value}",
    "equipment_date": "equipment.csv has connected_on values that are not dates (YYYY-MM-DD), for example {value}",
    "equipment_phase_conflict": "customers whose service is single-phase on one phase while equipment.csv puts their equipment on another or on three, for example {customer}",
    "equipment_pv_ac": "PV without pv_kw_ac, whose AC rating is taken as pv_kwp / {ratio}",
    "equipment_pv_phase": "single-phase PV without pv_phase, whose phase is allocated by the rule",
    "equipment_over_fuse": "equipment rated above what the customer's main fuse carries, for example {customer}",
    "equipment_battery": "batteries with only one of battery_kwh and battery_kw, which are not counted",
    "equipment_source": "rows of equipment.csv that do not say where the record comes from",
    "equipment_summary": "equipment.csv records {pv} PV systems ({kw} kW AC), {batteries} batteries, {chargers} EV chargers and {heat_pumps} heat pumps",
    # the meter readings (ingest/meters.py)
    "meter_empty": "no meter readings in the files",
    "meter_missing_column": "the meter readings have no {columns}",
    "meter_no_id": "readings without a customer_id or meter_id, for example row {row}",
    "meter_naive_time": "times without a UTC offset, for example {ts}: on the night the clocks go back they name two different quarter-hours, so they are refused",
    "meter_bad_time": "times that are not ISO 8601, for example {ts}",
    "meter_dst": "times whose UTC offset is not Swedish time at that instant, in a file that changes offset, for example {ts}: daylight saving time is written wrong, and these readings are not used",
    "meter_off_grid": "times off the 15-minute grid, for example {ts}, whose readings are not used",
    "meter_unreadable": "readings with a blank or unreadable value, for example {value}, which are not used",
    "meter_negative": "readings with a negative value, which are not used",
    "meter_unmapped": "meters that are no customer of customers.csv, for example {meter}, whose readings are not used",
    "meter_duplicate_same": "readings given more than once with the same values, counted once",
    "meter_duplicate": "quarter-hours given more than once with different values, for example {example}, which are not used",
    "meter_gaps": "quarter-hours missing between a meter's first and last reading, at {meters} meters",
    "meter_incomplete": "meters with fewer than {pct} % of their hours complete, for example {meter}",
    "meter_complete": "complete hours at {meters} meters, {pct} % of the hours between each one's first and last reading",
    "meter_no_readings": "customers without meter readings, whose household load stays synthetic",
    "meter_local_time": "readings in Swedish local time without a UTC offset, read as Europe/Stockholm",
    "meter_repeated_hour": "readings of the hour the clocks show twice in October, for example {ts}: the meter's first is taken as summer time and its second as winter time",
    "meter_repeated_once": "readings of the hour the clocks show twice in October given only once, for example {ts}, which cannot be placed and are not used",
    "meter_nonexistent_time": "readings at a local time that does not exist, the hour the clocks skip in March, for example {ts}, which are not used",
    "meter_wh": "readings in Wh, divided by 1000",
    "meter_wide": "readings written one row per meter and day, with {columns} columns",
    "meter_wide_misfit": "rows of a day whose values do not fit the day's length with {columns} columns, for example {example}, which are not used",
    "meter_hourly": "readings by the hour: each counts as a complete hour, and no quarter-hours are written for them",
    "phase_id_no_voltages": "no meter reading carries phase voltages, so no phase is identified",
    "phase_id_reference_station": "phases identified against the transformer secondary meter's phase voltages",
    "phase_id_reference_meters": "no transformer secondary meter, so phases are identified against the three-phase meters: a, b and c are the phase order most of them share",
    "phase_id_reference_unusable": "the transformer secondary meter file has only {usable} usable quarter-hour voltage changes in all three phases (at least {n} needed), so it was ignored and another reference used",
    "phase_id_not_applied": "identified single-phase meters whose phase was not written to the customers: against a reference other than the station meter the names a, b and c are relative; the evidence stays in phase_id.parquet",
    "phase_id_reference_clusters": "neither a transformer secondary meter nor three three-phase meters, so the single-phase meters are grouped in three by correlation: the names a, b and c are arbitrary",
    "phase_id_no_reference": "meters left unidentified for want of a reference: no transformer secondary meter, too few three-phase meters and too few single-phase ones to group",
    "phase_id_identified": "single-phase meters whose phase is identified, at a confidence of {threshold} or more",
    "phase_id_order_identified": "three-phase meters whose phase order is identified",
    "phase_id_low_confidence": "meters below the confidence of {threshold}, whose phase is not used, for example {meter}",
    "phase_id_flat": "meters whose voltage does not change, left unidentified, for example {meter}",
    "phase_id_too_few": "meters with fewer than {n} quarter-hour voltage changes, left unidentified, for example {meter}",
    "phase_id_channels": "meters with two phase voltages, neither single- nor three-phase, left unidentified, for example {meter}",
    "phase_id_order": "three-phase meters wired in another phase order than a, b, c, for example {meter} ({order})",
    "phase_id_order_matters": "three-phase meters in another phase order with a single-phase inverter in equipment.csv, whose recorded phase may name another phase of the network, for example {meter}",
    "phase_id_conflict_recorded": "customers whose recorded phase differs from the identified one, for example {customer} (recorded {recorded}, identified {identified}); the recorded one is kept",
    "phase_id_conflict_identified": "customers whose recorded phase differs from the identified one, for example {customer} (recorded {recorded}, identified {identified}); the identified one is used (--prefer-identified)",
}


@dataclass
class Finding:
    severity: str
    check: str
    message: str
    count: int = 0
    code: str = ""
    params: dict = field(default_factory=dict)


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    tables: dict[str, int] = field(default_factory=dict)
    title: str = "Network export check"
    # where the transformer is, in degrees (its LV bus), for the site a new project is offered
    site_hint: dict | None = None
    # a medium-voltage network (its transformer's secondary at MV_MIN_KV or more): its customers are
    # connection points with their peak_kw, and it is built as a medium-voltage project
    medium_voltage: bool = False

    def add(self, severity: str, check: str, code: str, count: int = 0, **params) -> None:
        self.findings.append(Finding(severity, check, MESSAGES[code].format(**params), count, code, params))

    @property
    def errors(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == ERROR]

    @property
    def warnings(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == WARNING]

    @property
    def usable(self) -> bool:
        return not self.errors

    @property
    def score(self) -> int:
        """A blunt 0-100 completeness figure, so a DSO can see progress between exports."""
        if self.errors:
            return 0
        return max(0, 100 - 10 * len(self.warnings))

    def to_dict(self) -> dict:
        """Serialisable form, for the API and for storing next to a result."""
        return {
            "usable": self.usable,
            "score": self.score,
            "tables": self.tables,
            "findings": [f.__dict__ for f in self.findings],
            "text": self.text(),
            "site_hint": self.site_hint,
            "medium_voltage": self.medium_voltage,
        }

    def text(self) -> str:
        head = [f"{name}: {n} rows" for name, n in self.tables.items()]
        lines = [self.title, "=" * len(self.title), "  ".join(head), ""]
        if not self.findings:
            lines.append("Nothing to report. The export is complete.")
        for f in sorted(self.findings, key=lambda f: (f.severity != ERROR, f.severity != WARNING)):
            tail = f" ({f.count})" if f.count else ""
            lines.append(f"[{f.severity:<7}] {f.check}: {f.message}{tail}")
        lines += ["", f"usable: {'yes' if self.usable else 'no'}    completeness: {self.score}/100"]
        return "\n".join(lines)


def decode(raw: bytes) -> tuple[str, str]:
    """A CSV file's bytes as text, and the encoding they were read in: UTF-8 (a BOM dropped), else
    Windows-1252. The browser decodes a chosen file by the same rule (web/src/lib/decode.ts)."""
    if raw.startswith(b"\xef\xbb\xbf"):
        raw = raw[3:]
    try:
        return raw.decode("utf-8"), UTF8
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace"), CP1252


def read_text(text: str, dtype=None) -> pd.DataFrame:
    """CSV text: comma or semicolon separated, the semicolon with a decimal comma."""
    text = text.lstrip("\ufeff")
    sample = text[:4096]
    try:
        sep = csv.Sniffer().sniff(sample, delimiters=",;").delimiter if sample else ","
    except csv.Error:
        sep = ","
    return pd.read_csv(io.StringIO(text), sep=sep, decimal="," if sep == ";" else ".", dtype=dtype)


def read_table(path: str | Path, dtype=None) -> pd.DataFrame:
    """A CSV file a DSO hands over (`read_text`), UTF-8 or Windows-1252; the encoding it was read in
    is in `attrs["encoding"]`, for the report's note."""
    text, encoding = decode(Path(path).read_bytes())
    df = read_text(text, dtype)
    df.attrs["encoding"] = encoding
    return df


def read_files(files: dict[str, str], decoded_as: dict[str, str] | None = None) -> dict[str, pd.DataFrame]:
    """The contract's tables from CSV text (POST /check, a new project), read as `read_export` reads
    the files: separator, decimal comma and identifiers as text alike. `decoded_as` says which
    tables the browser had to read as Windows-1252."""
    out = {}
    for name, text in files.items():
        df = read_text(text, dtype=IDENTIFIERS)
        df.attrs["encoding"] = CP1252 if (decoded_as or {}).get(name) == CP1252 else UTF8
        out[name] = df
    return out


@memo(maxsize=1)
def known_cable_types() -> frozenset[str]:
    """The cable types a section may name: pandapower's library, which the build looks them up in."""
    import pandapower as pp

    return frozenset(pp.available_std_types(pp.create_empty_network(), "line").index.astype(str))


def read_export(directory: str | Path) -> dict[str, pd.DataFrame]:
    """Read whichever contract files are present. Missing ones come back absent."""
    directory = Path(directory)
    out = {}
    for table in ALL_TABLES:
        path = directory / f"{table.name}.csv"
        if path.exists():
            out[table.name] = read_table(path, dtype=IDENTIFIERS)
    return out


def validate(data: dict[str, pd.DataFrame], phase_cost_pct: float | None = None,
             default_cable: bool = False) -> Report:
    """`phase_cost_pct`: what not knowing the phases costs on the reference grid, when the caller has
    computed it (results/phases.json), so the warning can say so; without it the warning says less.
    `default_cable`: a cable type the library does not know is built as the site's default cable
    (a warning and an assumption the project shows) instead of stopping the import."""
    report = Report(tables={k: len(v) for k, v in data.items()})
    report.medium_voltage = medium_voltage(data)
    _check_encoding(data, report)
    if not _check_tables_and_columns(data, report):
        return report
    _check_identifiers(data, report)
    _check_values(data, report)
    _check_topology(data, report)
    _check_electrical_data(data, report, default_cable)
    _check_customers(data, report, phase_cost_pct)
    _check_coordinates(data["buses"], report)
    report.site_hint = _site_hint(data)
    if "equipment" in data:
        if report.medium_voltage:
            report.add(NOTE, "equipment", "mv_equipment_ignored")
        else:
            _check_equipment(data["equipment"], data["customers"], report)
    return report


def medium_voltage(data: dict[str, pd.DataFrame]) -> bool:
    """Whether the export is a medium-voltage network: one transformer whose rated secondary is MV_MIN_KV
    or more (a secondary substation's is 0.2 to 1 kV). Its customers are then connection points with
    their peak_kw, and it is built as a medium-voltage project (grid/mv_example.write_case)."""
    trafo = data.get("transformer")
    if trafo is None or len(trafo) != 1 or "vn_lv_kv" not in trafo.columns:
        return False
    lv = _number(trafo.iloc[0], "vn_lv_kv")
    if lv is None:
        return False
    # a secondary that reads like volts (100 or more) is the units mistake its own check names; it is read
    # in kilovolts here, so that a medium-voltage network written in volts is told that, not that its
    # points have no fuse
    return (lv / 1000.0 if lv >= 100.0 else lv) >= MV_MIN_KV


def required_columns(table, medium: bool) -> list[str]:
    """The columns `table` must have: a medium-voltage network's customers need peak_kw, not fuse_a."""
    cols = table.required_columns
    if medium and table.name == "customers":
        cols = [c for c in cols if c != "fuse_a"] + ["peak_kw"]
    return cols


def _site_hint(data: dict[str, pd.DataFrame]) -> dict | None:
    """The transformer's position in degrees (its LV bus's, SWEREF converted), when it is in Sweden."""
    try:
        buses, _, _ = degrees_from_sweref(data["buses"])
        lv = str(data["transformer"].iloc[0]["lv_bus"])
        row = buses[buses["bus_id"].astype(str) == lv]
        lat, lon = float(_numbers(row["lat"]).iloc[0]), float(_numbers(row["lon"]).iloc[0])
    except (KeyError, IndexError, TypeError, ValueError):
        return None
    if not (SWEDEN_LAT[0] <= lat <= SWEDEN_LAT[1] and SWEDEN_LON[0] <= lon <= SWEDEN_LON[1]):
        return None
    return {"lat": round(lat, 5), "lon": round(lon, 5)}


def check_equipment(equipment: pd.DataFrame, customers: pd.DataFrame) -> Report:
    """The checks of equipment.csv alone, against the customers.csv it refers to."""
    report = Report(tables={"equipment": len(equipment)})
    _check_equipment(equipment, customers, report)
    return report


def _check_tables_and_columns(data: dict[str, pd.DataFrame], report: Report) -> bool:
    ok = True
    for table in TABLES:
        if table.name not in data:
            report.add(ERROR, "missing file", "missing_file", table=table.name)
            ok = False
            continue
        missing = [c for c in required_columns(table, report.medium_voltage) if c not in data[table.name].columns]
        if missing:
            report.add(ERROR, "missing column", "missing_column", table=table.name, columns=", ".join(missing))
            ok = False
    return ok


def _check_encoding(data: dict[str, pd.DataFrame], report: Report) -> None:
    read = [name for name, df in data.items() if df.attrs.get("encoding") == CP1252]
    if read:
        report.add(NOTE, "encoding", "encoding_cp1252", len(read), tables=", ".join(f"{n}.csv" for n in read))


def _numbers(values: pd.Series) -> pd.Series:
    return pd.to_numeric(values, errors="coerce")


def _check_values(data: dict[str, pd.DataFrame], report: Report) -> None:
    """A required value left blank, and a number that is not one. The checks after this read the
    numbers as numbers (`_numbers`), so text in a numeric column is said here and nowhere else."""
    for table in TABLES:
        df = data[table.name]
        required = set(required_columns(table, report.medium_voltage))
        for col in table.columns:
            if col.name not in df.columns or col.name == table.key:
                continue
            blank = _blank(df[col.name])
            if col.name in required and blank.any():
                report.add(ERROR, "required value", "required_blank", int(blank.sum()), table=table.name,
                           column=col.name, key=table.key, example=str(df.loc[blank, table.key].iloc[0]))
            if col.numeric:
                bad = ~blank & _numbers(df[col.name]).isna()
                if bad.any():
                    report.add(ERROR, "not a number", "not_a_number", int(bad.sum()), table=table.name,
                               column=col.name, value=str(df.loc[bad, col.name].iloc[0])[:40])


def _check_identifiers(data: dict[str, pd.DataFrame], report: Report) -> None:
    for table in TABLES:
        df = data[table.name]
        key = table.key
        if df[key].isna().any():
            report.add(ERROR, "empty identifier", "empty_identifier", int(df[key].isna().sum()),
                       table=table.name, key=key)
        duplicated = int(df[key].duplicated().sum())
        if duplicated:
            report.add(ERROR, "duplicate identifier", "duplicate_identifier", duplicated, table=table.name, key=key)
    if len(data["transformer"]) != 1:
        report.add(ERROR, "transformer count", "transformer_count", len(data["transformer"]),
                   n=len(data["transformer"]))


def _check_topology(data: dict[str, pd.DataFrame], report: Report) -> None:
    buses, lines, trafo = data["buses"], data["lines"], data["transformer"]
    known = set(buses["bus_id"].astype(str))
    for col in ("from_bus", "to_bus"):
        unknown = set(lines.loc[~_blank(lines[col]), col].astype(str)) - known      # a blank: required_blank
        if unknown:
            report.add(ERROR, "dangling cable", "dangling_cable", len(unknown), column=col)
    if len(trafo) == 1 and str(trafo["lv_bus"].iloc[0]) not in known:
        report.add(ERROR, "transformer bus", "transformer_bus")

    # Radial and connected, checked without pulling in a graph library.
    adjacency: dict[str, list[str]] = {b: [] for b in known}
    for a, b in zip(lines["from_bus"].astype(str), lines["to_bus"].astype(str)):
        if a in adjacency and b in adjacency:
            adjacency[a].append(b)
            adjacency[b].append(a)
    root = str(trafo["lv_bus"].iloc[0]) if len(trafo) == 1 else next(iter(known), None)
    if root is None:
        return
    seen, stack = {root}, [root]
    while stack:
        node = stack.pop()
        for nxt in adjacency.get(node, []):
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    unreached = len(known) - len(seen)
    if unreached:
        report.add(ERROR, "island", "island", unreached)
    # A tree on the buses reached from the transformer has one section fewer than buses: every
    # section beyond that closes a loop (a ring, or two cables in parallel between the same buses).
    # The engine takes each cable's direction of flow from the customers behind it, which a
    # section of a loop does not have, so an overload there would not count as the generation's:
    # a network that is not radial is refused, not warned about.
    sections = sum(1 for a, b in zip(lines["from_bus"].astype(str), lines["to_bus"].astype(str))
                   if a in seen and b in seen)
    loops = sections - (len(seen) - 1)
    if loops > 0:
        report.add(ERROR, "meshed network", "meshed_network", loops, n=loops)


def _check_cable_types(data: dict[str, pd.DataFrame], report: Report) -> None:
    """The optional cable_types.csv: a row has to name a type of the catalogue or give its own data."""
    table = data.get("cable_types")
    if table is None or "name" not in table.columns:
        return
    from .cables import translation

    usable = translation(data)
    bad = []
    for r in table.itertuples(index=False):
        name = str(getattr(r, "name", "") or "").strip()
        if name and name.lower() != "nan" and name not in usable:
            bad.append((name, str(getattr(r, "type", "") or "").strip()))
    if bad:
        name, kind = bad[0]
        report.add(ERROR, "cable type", "cable_map_type", len(bad), name=name, type=kind or "nothing")


def _check_electrical_data(data: dict[str, pd.DataFrame], report: Report, default_cable: bool = False) -> None:
    from .cables import catalogue, translation

    _check_cable_types(data, report)
    lines = data["lines"]
    electrical = ["r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "max_i_ka"]
    names = (lines["std_type"].where(~_blank(lines["std_type"])).astype("string").str.strip()
             if "std_type" in lines else pd.Series(pd.NA, index=lines.index, dtype="string"))
    has_type = names.notna()
    has_values = pd.Series(True, index=lines.index)
    for col in electrical:
        has_values &= _numbers(lines[col]).notna() if col in lines else pd.Series(False, index=lines.index)
    undefined = int((~has_type & ~has_values).sum())
    if undefined:
        report.add(WARNING, "cable type", "cable_type", undefined)
    # A name the library does not know is a cable nobody can compute: built as the default cable, the
    # network would be another one, with a report that says "usable" (H1 of the review of 14-11-2026).
    # known: by the export's cable_types.csv, by the catalogue of Swedish cables, or by pandapower's library
    known = known_cable_types() | frozenset(catalogue()) | frozenset(translation(data))
    unknown = has_type & ~names.isin(known).fillna(False).astype(bool) & ~has_values
    if unknown.any():
        counts = names[unknown].value_counts()
        listed = ", ".join(f"{name} ({n})" for name, n in counts.head(5).items())
        if len(counts) > 5:
            listed += f" and {len(counts) - 5} more"
        from ..config import A

        cable = str(A("service_cable_type"))        # named in the error too: the way out the steps offer
        # every name with its count, for the table that translates them (New project's check)
        named = [{"name": str(name), "count": int(n)} for name, n in counts.items()]
        if report.medium_voltage:
            report.add(ERROR, "cable type", "cable_type_unknown_mv", int(unknown.sum()), types=listed, names=named)
        elif default_cable:
            report.add(WARNING, "cable type", "cable_type_unknown_assumed", int(unknown.sum()), types=listed,
                       cable=cable, names=named)
        else:
            report.add(ERROR, "cable type", "cable_type_unknown", int(unknown.sum()), types=listed, cable=cable,
                       names=named)

    length = _numbers(lines["length_m"])
    bad_length = int((length <= 0).sum())          # a blank or a word is said by _check_values
    if bad_length:
        report.add(ERROR, "cable length", "cable_length_missing", bad_length)
    if "fuse_a" in lines.columns:
        fuse = _numbers(lines["fuse_a"])
        bad_fuse = int((fuse <= 0).sum())          # a blank is a section without a fuse
        if bad_fuse:
            report.add(ERROR, "cable fuse", "line_fuse_not_positive", bad_fuse)
        if "max_i_ka" in lines.columns:
            rating = _numbers(lines["max_i_ka"]) * 1000.0 * (_numbers(lines["parallel"]).fillna(1.0)
                                                             if "parallel" in lines.columns else 1.0)
            above = (fuse > rating) & (rating > 0)
            if above.any():
                first = lines.loc[above].iloc[0]
                report.add(WARNING, "cable fuse", "line_fuse_above_cable", int(above.sum()),
                           example=f"{first['line_id']} ({float(fuse[above].iloc[0]):g} A)")
    positive = length[length > 0]
    if len(positive):
        median = float(positive.median())
        per_customer = float(positive.sum()) / max(len(data["customers"]), 1)
        if median < MIN_MEDIAN_SECTION_M or per_customer < MIN_ROUTE_PER_CUSTOMER_M:
            report.add(ERROR, "cable length", "cable_length_units", len(positive), median=f"{median:.3g}")
    long_sections = int((length > LV_MAX_SECTION_M).sum()) if not report.medium_voltage else 0
    if long_sections:
        report.add(WARNING, "cable length", "cable_length_long", long_sections, m=f"{LV_MAX_SECTION_M:.0f}")

    trafo = data["transformer"]
    if len(trafo) == 1:
        row = trafo.iloc[0]
        sn = _numbers(trafo["sn_mva"]).iloc[0]
        if report.medium_voltage:
            if pd.notna(sn) and not (MV_SN_RANGE_MVA[0] <= float(sn) <= MV_SN_RANGE_MVA[1]):
                report.add(ERROR, "transformer rating", "transformer_rating_mv", value=str(row["sn_mva"]))
        elif pd.notna(sn) and not (0.0 < float(sn) < 5.0):
            report.add(ERROR, "transformer rating", "transformer_rating", value=str(row["sn_mva"]))
        if "vector_group" not in trafo or pd.isna(row.get("vector_group")):
            report.add(NOTE, "vector group", "vector_group")
        _check_transformer_voltages(row, report, report.medium_voltage)
        _check_tap(row, report)


# A secondary substation: a medium voltage of 1 to 60 kV down to a low voltage of 0.2 to 1 kV.
HV_RANGE_KV = (1.0, 60.0)
LV_RANGE_KV = (0.2, 1.0)
# A low-voltage side rated 0.38 to 0.44 kV feeds a 400 V network (a Swedish unit is often 0.42 kV).
LV_400_RATED_KV = (0.38, 0.44)
# A medium-voltage network: its transformer's secondary at 1 kV or more, fed from 20 to 245 kV down to 1 to
# 52 kV (a Swedish one is 130, 70 or 40 kV to 10 or 20 kV), rated 1 to 200 MVA
MV_MIN_KV = 1.0
MV_HV_RANGE_KV = (20.0, 245.0)
MV_LV_RANGE_KV = (1.0, 52.0)
MV_SN_RANGE_MVA = (1.0, 200.0)
# a connection point's annual energy over its peak where annual_kwh is not given (grid/mv_example's residential one)
MV_HOURS = 4500.0
TAP_DEFAULTS = {"tap_neutral": 0, "tap_step_percent": 2.5}
TAP_STEPS_EACH_WAY = 2


def _number(row, name: str) -> float | None:
    """A cell of the transformer's row as a number; None where the column is absent, blank or text."""
    if name not in row.index:
        return None
    value = pd.to_numeric(pd.Series([row[name]]), errors="coerce").iloc[0]
    return None if pd.isna(value) else float(value)


def lv_nominal_kv(row) -> float | None:
    """The nominal voltage (kV) of the low-voltage network a transformer row feeds: its own
    `lv_nominal_kv`; else 0.4 for a unit rated 0.38 to 0.44 kV; else the rated voltage. None when
    the rated voltage is not a number.

    The two differ on purpose. A transformer rated 0.42 kV on a 400 V network stands 5 % above
    nominal at no load, and the limits of ±10 % are on 400 V (360 to 440 V). Taking the rated
    voltage as the base put them on 420 V (378 to 462 V) and gave away the very margin the solar
    capacity is measured against (finding P2 of the review of 8-12-2026)."""
    given = _number(row, "lv_nominal_kv")
    if given is not None:
        return given
    rated = _number(row, "vn_lv_kv")
    if rated is None:
        return None
    return 0.4 if LV_400_RATED_KV[0] <= rated <= LV_400_RATED_KV[1] else rated


def tap_changer(row) -> dict:
    """The transformer row's tap changer as pandapower takes it: tap_pos, tap_neutral, tap_min,
    tap_max (whole positions) and tap_step_percent, with the contract's fallbacks for what the row
    leaves out (neutral 0, two steps of 2.5 % each way, the changer at neutral)."""
    neutral = _number(row, "tap_neutral")
    neutral = TAP_DEFAULTS["tap_neutral"] if neutral is None else neutral
    lo, hi = _number(row, "tap_min"), _number(row, "tap_max")
    step = _number(row, "tap_step_percent")
    pos = _number(row, "tap_pos")
    return {"tap_pos": neutral if pos is None else pos, "tap_neutral": neutral,
            "tap_min": neutral - TAP_STEPS_EACH_WAY if lo is None else lo,
            "tap_max": neutral + TAP_STEPS_EACH_WAY if hi is None else hi,
            "tap_step_percent": TAP_DEFAULTS["tap_step_percent"] if step is None else step}


def _check_transformer_voltages(row, report: Report, medium: bool = False) -> None:
    hv, lv = _number(row, "vn_hv_kv"), _number(row, "vn_lv_kv")
    if hv is None or lv is None:
        return                              # blank or text: said by _check_values
    if hv >= 1000.0 or lv >= 100.0:
        report.add(ERROR, "transformer voltage", "transformer_voltage_units", hv=f"{hv:g}", lv=f"{lv:g}",
                   hv_kv=f"{hv / 1000.0:g}", lv_kv=f"{lv / 1000.0:g}")
        return
    if medium:
        if not (MV_HV_RANGE_KV[0] <= hv <= MV_HV_RANGE_KV[1] and MV_LV_RANGE_KV[0] <= lv <= MV_LV_RANGE_KV[1]):
            report.add(ERROR, "transformer voltage", "transformer_voltage_range_mv", hv=f"{hv:g}", lv=f"{lv:g}")
            return
        report.add(NOTE, "medium voltage", "medium_voltage_network", hv=f"{hv:g}", lv=f"{lv:g}")
    elif not (HV_RANGE_KV[0] <= hv <= HV_RANGE_KV[1] and LV_RANGE_KV[0] <= lv <= LV_RANGE_KV[1]):
        report.add(ERROR, "transformer voltage", "transformer_voltage_range", hv=f"{hv:g}", lv=f"{lv:g}")
        return
    nominal = lv_nominal_kv(row)
    if abs(nominal / lv - 1.0) > 0.10:
        report.add(ERROR, "transformer voltage", "lv_nominal_range", nominal=f"{nominal:g}", rated=f"{lv:g}")
    elif abs(nominal - lv) > 1e-9:
        pct = 100.0 * (lv / nominal - 1.0)
        report.add(NOTE, "transformer voltage", "lv_rated_above_nominal" if pct > 0 else "lv_rated_below_nominal",
                   rated=f"{lv:g}", nominal=f"{nominal:g}", pct=f"{abs(pct):.1f}")


def _check_tap(row, report: Report) -> None:
    tap = tap_changer(row)
    pos, neutral, lo, hi, step = (tap[k] for k in ("tap_pos", "tap_neutral", "tap_min", "tap_max", "tap_step_percent"))
    shown = {"lo": f"{lo:g}", "hi": f"{hi:g}", "neutral": f"{neutral:g}"}
    if not (lo <= neutral <= hi and 0.0 < step <= 5.0 and all(float(v).is_integer() for v in (lo, hi, neutral))):
        report.add(ERROR, "tap changer", "tap_range", step=f"{step:g}", **shown)
        return
    if not float(pos).is_integer():
        report.add(ERROR, "tap changer", "tap_not_whole", pos=f"{pos:g}")
    elif not lo <= pos <= hi:
        report.add(ERROR, "tap changer", "tap_out_of_range", pos=f"{pos:g}", **shown)
    elif pos != neutral:
        steps = pos - neutral
        report.add(NOTE, "tap changer", "tap_above_neutral" if steps > 0 else "tap_below_neutral", pos=f"{pos:g}",
                   steps=f"{abs(steps):g}", step=f"{step:g}", pct=f"{abs(steps) * step:g}")


def _check_customers(data: dict[str, pd.DataFrame], report: Report, phase_cost_pct: float | None) -> None:
    cust, buses = data["customers"], data["buses"]
    known = set(buses["bus_id"].astype(str))
    orphan = int((~_blank(cust["bus"]) & ~cust["bus"].astype(str).isin(known)).sum())
    if orphan:
        report.add(ERROR, "orphan customer", "orphan_customer", orphan)
    if report.medium_voltage:
        # a connection point of a medium-voltage network: its peak, and its annual energy where given
        peak = _numbers(cust["peak_kw"])
        low = peak.notna() & (peak <= 0)
        if low.any():
            report.add(ERROR, "peak load", "mv_peak_not_positive", int(low.sum()),
                       example=str(cust.loc[low, "customer_id"].iloc[0]))
        annual = _numbers(cust["annual_kwh"]) if "annual_kwh" in cust.columns else pd.Series(float("nan"), index=cust.index)
        if annual.isna().any():
            report.add(NOTE, "annual energy", "mv_annual_assumed", int(annual.isna().sum()), hours=f"{MV_HOURS:.0f}")
        return

    fuse = _numbers(cust["fuse_a"])
    odd = fuse[fuse.notna() & ~fuse.isin(PLAUSIBLE_FUSES)]
    if len(odd):
        report.add(WARNING, "fuse rating", "fuse_rating", len(odd), fuse=f"{odd.iloc[0]:g}")

    if "phase" not in cust.columns:
        if phase_cost_pct is None:
            report.add(WARNING, "phase not recorded", "phase_not_recorded", len(cust))
        else:
            report.add(WARNING, "phase not recorded", "phase_not_recorded_cost", len(cust),
                       pct=f"{phase_cost_pct:.0f}")
    else:
        blank = int(cust["phase"].isna().sum())
        if blank == len(cust):
            report.add(NOTE, "phase", "phase_all_three")
        elif blank:
            report.add(NOTE, "phase", "phase_some_blank", blank)
        bad = cust.loc[cust["phase"].notna() & ~cust["phase"].astype(str).str.lower()
                       .isin(["a", "b", "c", "l1", "l2", "l3"]), "phase"]
        if len(bad):
            report.add(ERROR, "phase value", "phase_value", len(bad), label=repr(bad.iloc[0]))

    for col, code in (("footprint_m2", "footprint"), ("annual_kwh", "annual_kwh")):
        if col not in cust.columns:
            report.add(WARNING, f"{col} missing", f"{code}_column", len(cust))
        else:
            n = int(cust[col].isna().sum())
            if n:
                report.add(WARNING, f"{col} missing", f"{code}_blank", n)


def degrees_from_sweref(buses: pd.DataFrame) -> tuple[pd.DataFrame, int, dict | None]:
    """The buses with lon/lat in WGS84 degrees: when every bus that has coordinates gives SWEREF 99 TM
    metres (the easting in either column), they are converted (pyproj, geo.to_wgs84) and the count and
    the first bus's metres and degrees come back; otherwise the buses as they are, 0 and None."""
    if "lon" not in buses.columns or "lat" not in buses.columns:
        return buses, 0, None
    x, y = _numbers(buses["lon"]), _numbers(buses["lat"])
    given = x.notna() & y.notna()
    if not given.any():
        return buses, 0, None
    gx, gy = x[given], y[given]
    e_first = gx.between(*SWEREF_E) & gy.between(*SWEREF_N)
    n_first = gy.between(*SWEREF_E) & gx.between(*SWEREF_N)
    if not (e_first.all() or n_first.all()):
        return buses, 0, None
    from ..geo import to_wgs84

    e, n = (gx, gy) if e_first.all() else (gy, gx)
    out = buses.copy()
    lon = pd.Series(float("nan"), index=buses.index, dtype=float)
    lat = pd.Series(float("nan"), index=buses.index, dtype=float)
    for i in e.index:
        lon[i], lat[i] = to_wgs84(float(e[i]), float(n[i]))
    out["lon"], out["lat"] = lon, lat
    i = e.index[0]
    return out, int(given.sum()), {"e": f"{e[i]:.0f}", "n": f"{n[i]:.0f}", "lon": f"{lon[i]:.5f}", "lat": f"{lat[i]:.5f}"}


def _check_coordinates(buses: pd.DataFrame, report: Report) -> None:
    """WGS84 degrees, in Sweden. SWEREF 99 TM metres for every bus are converted, and the report says
    so (whichever column holds the easting); metres for some buses and degrees for others are an error."""
    if "lon" not in buses.columns or "lat" not in buses.columns:
        report.add(WARNING, "no coordinates", "no_coordinates")
        return
    buses, converted, example = degrees_from_sweref(buses)
    if converted:
        report.add(WARNING, "coordinates", "coordinates_converted", converted, **example)
    lon, lat = _numbers(buses["lon"]), _numbers(buses["lat"])
    given = lon.notna() & lat.notna()
    if not given.any():
        report.add(WARNING, "no coordinates", "no_coordinates")
        return
    if (~given).any():
        report.add(WARNING, "coordinates", "coordinates_partial", int((~given).sum()))
    x, y = lon[given], lat[given]
    degrees = x.between(-180, 180) & y.between(-90, 90)
    if not degrees.all():
        bad = ~degrees
        e_first = x.between(*SWEREF_E) & y.between(*SWEREF_N)
        n_first = y.between(*SWEREF_E) & x.between(*SWEREF_N)
        i = bad.idxmax()
        if (e_first | n_first)[bad].all():
            e, n = (x[i], y[i]) if e_first[i] else (y[i], x[i])
            report.add(ERROR, "coordinates", "coordinates_sweref", int(bad.sum()), e=f"{e:.0f}", n=f"{n:.0f}")
        else:
            report.add(ERROR, "coordinates", "coordinates_out_of_range", int(bad.sum()), lon=f"{x[i]:g}", lat=f"{y[i]:g}")
        return
    outside = ~(y.between(*SWEDEN_LAT) & x.between(*SWEDEN_LON))
    if outside.any():
        i = outside.idxmax()
        report.add(WARNING, "coordinates", "coordinates_outside_sweden", int(outside.sum()),
                   lon=f"{x[i]:.5f}", lat=f"{y[i]:.5f}")


# ---------------------------------------------------------------- equipment.csv

EQUIPMENT_NUMBERS = ("pv_kwp", "pv_kw_ac", "battery_kwh", "battery_kw", "ev_charger_kw", "heat_pump_kw")
PHASE_VOLTAGE_V = 230.0


def _blank(values: pd.Series) -> pd.Series:
    return values.isna() | (values.astype(str).str.strip() == "")


def _label(values: pd.Series) -> pd.Series:
    return values.astype(str).str.strip().str.lower().str.replace(" ", "", regex=False)


def equipment_frame(equipment: pd.DataFrame) -> pd.DataFrame:
    """equipment.csv with its values read: the ratings as floats (NaN when blank or not a number of
    zero or more), pv_phase as a, b, c or abc ('' when blank or unknown), ev_phases as 1 or 3 (NaN
    otherwise), heat_pump as True, False or NA, source as text and connected_on as YYYY-MM-DD ('' when
    blank or not a date)."""
    eq = equipment
    nan = pd.Series(float("nan"), index=eq.index)
    out = pd.DataFrame({"customer_id": eq["customer_id"].astype(str).str.strip()}, index=eq.index)
    for col in EQUIPMENT_NUMBERS:
        v = pd.to_numeric(eq[col], errors="coerce") if col in eq else nan
        out[col] = v.where(v >= 0).astype(float)
    if "pv_phase" in eq:
        out["pv_phase"] = _label(eq["pv_phase"]).map(PV_PHASE_LABELS).where(~_blank(eq["pv_phase"])).fillna("")
    else:
        out["pv_phase"] = ""
    v = pd.to_numeric(eq["ev_phases"], errors="coerce") if "ev_phases" in eq else nan
    out["ev_phases"] = v.where(v.isin([1, 3])).astype(float)
    if "heat_pump" in eq:
        lab = _label(eq["heat_pump"]).where(~_blank(eq["heat_pump"]), "")
        out["heat_pump"] = pd.array([True if x in YES else False if x in NO else pd.NA for x in lab],
                                    dtype="boolean")
    else:
        out["heat_pump"] = pd.array([pd.NA] * len(eq), dtype="boolean")
    out["source"] = (eq["source"].where(~_blank(eq["source"]), "").astype(str).str.strip()
                     if "source" in eq else "")
    if "connected_on" in eq:
        when = pd.to_datetime(eq["connected_on"].astype(str).str.strip(), format="%Y-%m-%d", errors="coerce")
        out["connected_on"] = when.dt.strftime("%Y-%m-%d").fillna("")
    else:
        out["connected_on"] = ""
    return out


def service_phases(customers: pd.DataFrame) -> pd.Series:
    """customers.csv's phase per customer_id: a, b or c for a single-phase service, '' otherwise."""
    ids = customers["customer_id"].astype(str).str.strip()
    if "phase" not in customers:
        return pd.Series("", index=ids)
    lab = _label(customers["phase"]).map(PV_PHASE_LABELS).where(~_blank(customers["phase"]))
    return pd.Series(lab.where(lab.isin(["a", "b", "c"])).fillna("").to_numpy(), index=ids)


def _check_equipment(eq: pd.DataFrame, cust: pd.DataFrame, report: Report) -> None:
    from ..config import A

    table = BY_NAME["equipment"]
    missing = [c for c in table.required_columns if c not in eq.columns]
    if missing:
        report.add(ERROR, "missing column", "missing_column", table=table.name, columns=", ".join(missing))
        return
    given = eq["customer_id"].notna()
    if not given.all():
        report.add(ERROR, "empty identifier", "empty_identifier", int((~given).sum()), table=table.name, key=table.key)
    ids = eq["customer_id"].astype(str).str.strip()
    twice = int(ids[given].duplicated().sum())
    if twice:
        report.add(ERROR, "duplicate identifier", "duplicate_identifier", twice, table=table.name, key=table.key)
    unknown = given & ~ids.isin(set(cust["customer_id"].astype(str).str.strip()))
    if unknown.any():
        report.add(WARNING, "equipment customer", "equipment_unknown_customer", int(unknown.sum()),
                   customer=str(ids[unknown].iloc[0]))
    _check_equipment_values(eq, report)

    f = equipment_frame(eq[given & ~unknown])
    if f.empty:
        return
    by_id = cust.assign(_id=cust["customer_id"].astype(str).str.strip()).drop_duplicates("_id").set_index("_id")
    service = service_phases(cust).groupby(level=0).first().reindex(f["customer_id"]).fillna("").to_numpy()
    fuse = pd.to_numeric(by_id["fuse_a"], errors="coerce").reindex(f["customer_id"]).to_numpy(dtype=float)
    kwp = f["pv_kwp"].fillna(0.0).to_numpy()
    pv, pv_phase = kwp > 0, f["pv_phase"].to_numpy()
    charger_kw = f["ev_charger_kw"].fillna(0.0).to_numpy()
    charger, ev_phases = charger_kw > 0, f["ev_phases"].to_numpy()
    single_service = service != ""
    conflict = single_service & ((pv & (pv_phase != "") & (pv_phase != service)) | (charger & (ev_phases == 3)))
    if conflict.any():
        report.add(ERROR, "equipment phase", "equipment_phase_conflict", int(conflict.sum()),
                   customer=str(f["customer_id"].to_numpy()[conflict][0]))

    ratio = float(A("pv_dc_ac_ratio"))
    ac = f["pv_kw_ac"].to_numpy()
    no_ac = pv & ~(ac > 0)
    if no_ac.any():
        report.add(WARNING, "equipment fallback", "equipment_pv_ac", int(no_ac.sum()), ratio=f"{ratio:g}")
    ac = np.where(no_ac, kwp / ratio, np.nan_to_num(ac))
    small = pv & (ac <= float(A("pv_single_phase_max_kva")))
    unphased = small & (pv_phase == "") & ~single_service
    if unphased.any():
        report.add(WARNING, "equipment fallback", "equipment_pv_phase", int(unphased.sum()))
    bat_kwh, bat_kw = f["battery_kwh"].fillna(0.0).to_numpy(), f["battery_kw"].fillna(0.0).to_numpy()
    battery, half = (bat_kwh > 0) & (bat_kw > 0), (bat_kwh > 0) ^ (bat_kw > 0)
    if half.any():
        report.add(WARNING, "equipment fallback", "equipment_battery", int(half.sum()))

    # what the main fuse carries: on three phases, or on one for a single-phase service or item
    one = PHASE_VOLTAGE_V * fuse / 1000.0
    pv_single = single_service | ((pv_phase != "") & (pv_phase != "abc")) | (small & (pv_phase == ""))
    pv_cap = np.where(pv_single, one, 3 * one)
    ev_cap = np.where(single_service | (ev_phases == 1), one, 3 * one)
    bat_cap = np.where(single_service, one, 3 * one)
    over = np.isfinite(fuse) & ((pv & (ac > pv_cap + 1e-9)) | (charger & (charger_kw > ev_cap + 1e-9))
                                | (battery & (bat_kw > bat_cap + 1e-9)))
    if over.any():
        report.add(WARNING, "equipment rating", "equipment_over_fuse", int(over.sum()),
                   customer=str(f["customer_id"].to_numpy()[over][0]))
    unsourced = int((f["source"] == "").sum())
    if unsourced:
        report.add(NOTE, "equipment source", "equipment_source", unsourced)
    report.add(NOTE, "equipment", "equipment_summary", len(f), pv=str(int(pv.sum())), kw=f"{float(ac[pv].sum()):.1f}",
               batteries=str(int(battery.sum())), chargers=str(int(charger.sum())),
               heat_pumps=str(int(f["heat_pump"].fillna(False).astype(bool).sum())))


def _check_equipment_values(eq: pd.DataFrame, report: Report) -> None:
    """Values the engine cannot read: an error, since a record it guessed at is no record."""
    for col in EQUIPMENT_NUMBERS:
        if col in eq:
            v = pd.to_numeric(eq[col], errors="coerce")
            bad = ~_blank(eq[col]) & (v.isna() | (v < 0))
            if bad.any():
                report.add(ERROR, "equipment value", "equipment_value", int(bad.sum()), column=col,
                           value=repr(eq.loc[bad, col].iloc[0]))
    checks = (("pv_phase", "equipment phase", "equipment_phase", "label",
               lambda s: _label(s).isin(PV_PHASE_LABELS)),
              ("ev_phases", "equipment value", "equipment_ev_phases", "value",
               lambda s: pd.to_numeric(s, errors="coerce").isin([1, 3])),
              ("heat_pump", "equipment value", "equipment_heat_pump", "value",
               lambda s: _label(s).isin(YES | NO)),
              ("connected_on", "equipment value", "equipment_date", "value",
               lambda s: pd.to_datetime(s.astype(str).str.strip(), format="%Y-%m-%d", errors="coerce").notna()))
    for col, check, code, param, ok in checks:
        if col in eq:
            bad = ~_blank(eq[col]) & ~ok(eq[col])
            if bad.any():
                report.add(ERROR, check, code, int(bad.sum()), **{param: repr(eq.loc[bad, col].iloc[0])})


def check_directory(directory: str | Path, default_cable: bool = False) -> Report:
    data = read_export(directory)
    if not data:
        report = Report()
        report.add(ERROR, "empty export", "empty_export", directory=str(directory))
        return report
    return validate(data, default_cable=default_cable)

