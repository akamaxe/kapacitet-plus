"""The twelve exports of the technical review of 14-11-2026, each with a defect real NIS exports have.

The review wrote them from the reference network (revision_kapacitet/anexos/scripts/dirty_exports.py)
and ran `kapacitet check` on each: five of the twelve passed when they should not have, or ended in a
Python traceback (findings H1-H5). Here they are written from one of pandapower's example networks,
so they run without data, and each goes through both readers: the file reader of `kapacitet check`
and `kapacitet import`, and POST /check with the text as the browser decodes it. Both must say the
same: a structural defect and a defect of meaning alike stop the import, with the defect named.
"""

from __future__ import annotations

import copy
import csv
import io
import re

import pytest
from fastapi.testclient import TestClient

from kapacitet.importer import templates
from kapacitet.importer.validate import CP1252, ERROR, WARNING, decode, read_export, validate

BASE = "dickert-short"        # pandapower's Dickert LV network with short feeders: 12 houses


@pytest.fixture(scope="module")
def base() -> dict[str, list[dict]]:
    return {name: list(csv.DictReader(io.StringIO(text))) for name, text in templates.files(BASE).items()}


def write(folder, tables, sep=",", dec=".", enc="utf-8", bom=False):
    """The tables as a DSO's tools would write them: the separator, the decimal sign, the encoding."""
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in tables.items():
        cols = list(rows[0])
        buf = io.StringIO()
        out = csv.writer(buf, delimiter=sep, lineterminator="\r\n")
        out.writerow(cols)
        for row in rows:
            values = []
            for col in cols:
                value = "" if row.get(col) is None else str(row.get(col))
                if dec == "," and re.fullmatch(r"-?\d+\.\d+(e-?\d+)?", value):
                    value = value.replace(".", ",")
                values.append(value)
            out.writerow(values)
        raw = buf.getvalue().encode(enc)
        (folder / f"{name}.csv").write_bytes((b"\xef\xbb\xbf" if bom else b"") + raw)


def swedish_names(t):
    for i, bus in enumerate(t["buses"][:10]):
        bus["name"] = f"Kabelskåp Ängsvägen {i}"


def repeated_customer(t):
    t["customers"].append(dict(t["customers"][0]))


def blank_fuses(t):
    for row in t["customers"][:5]:
        row["fuse_a"] = ""


def nis_cable_names(t):
    for row in t["lines"]:
        row["std_type"] = "N1XE-AR 4G150 (NIS-namn)"
        for col in ("r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "max_i_ka"):
            row.pop(col, None)


def ring(t):
    service = [b["bus_id"] for b in t["buses"] if b["kind"] == "service"]
    t["lines"].append({**t["lines"][0], "line_id": "ring-1", "from_bus": service[0], "to_bus": service[-1],
                       "length_m": "120"})


def kilometres(t):
    for row in t["lines"]:
        row["length_m"] = f"{float(row['length_m']) / 1000:.4f}"


def sweref(t):
    for i, bus in enumerate(t["buses"]):
        bus["lon"], bus["lat"] = f"{670000 + 10 * i:.1f}", f"{6582000 + 7 * i:.1f}"


def swedish_headers(t):
    names = {"line_id": "kabel_id", "from_bus": "från_nod", "to_bus": "till_nod", "length_m": "längd_m"}
    t["lines"] = [{names.get(k, k): v for k, v in row.items()} for row in t["lines"]]


def orphan(t):
    t["customers"][0]["bus"] = "no-such-bus"


def second_meters(t):
    t["customers"].extend({**row, "customer_id": row["customer_id"] + "-B"} for row in list(t["customers"][:20]))


# the five transformer rows of the review of 8-12-2026 (finding P2): four of them passed without a word
def rated_042(t):
    t["transformer"][0]["vn_lv_kv"] = "0.42"


def tap_three_of_five(t):
    t["transformer"][0]["tap_pos"] = "3"


def tap_nine(t):
    t["transformer"][0]["tap_pos"] = "9"


def volts(t):
    t["transformer"][0].update(vn_hv_kv=str(float(t["transformer"][0]["vn_hv_kv"]) * 1000), vn_lv_kv="400")


def kva(t):
    t["transformer"][0]["sn_mva"] = "400"


# name: (what is wrong, how to change the tables, how they are written, usable, codes it must name)
VARIANTS = {
    "v00_base": ("the clean export", None, {}, True, set()),
    "v01_excel_sv": ("Swedish Excel in UTF-8: semicolon, decimal comma, BOM", None,
                     {"sep": ";", "dec": ",", "bom": True}, True, set()),
    "v02_cp1252": ("Swedish Excel's legacy CSV: Windows-1252, with å, ä and ö in the names", swedish_names,
                   {"sep": ";", "dec": ",", "enc": "cp1252"}, True, {"encoding_cp1252"}),
    "v03_dup_customer": ("one customer_id repeated", repeated_customer, {}, False, {"duplicate_identifier"}),
    "v04_missing_fuse": ("fuse_a blank for five customers", blank_fuses, {}, False, {"required_blank"}),
    "v05_unknown_cable": ("every cable type named as a Swedish NIS names it, without r/x/c", nis_cable_names, {},
                          False, {"cable_type_unknown"}),
    "v06_ring": ("a closed ring between two service points", ring, {}, False, {"meshed_network"}),
    "v07_length_km": ("lengths written in km in length_m", kilometres, {}, False, {"cable_length_units"}),
    # converted to degrees since task 2.3 of the review, and said so (an error in task 1.1)
    "v08_sweref99": ("SWEREF 99 TM metres in lon/lat", sweref, {}, True, {"coordinates_converted"}),
    "v09_sv_headers": ("lines.csv with Swedish column names", swedish_headers, {}, False, {"missing_column"}),
    "v10_orphan": ("a customer on a bus that does not exist", orphan, {}, False, {"orphan_customer"}),
    "v11_two_meters": ("a second meter on the same service point", second_meters, {}, True, set()),
    "v12_rated_042": ("a transformer rated 0.42 kV on its low-voltage side", rated_042, {}, True,
                      {"lv_rated_above_nominal"}),
    "v13_tap_3_of_5": ("the tap written as 3, as on a changer numbered 1 to 5", tap_three_of_five, {}, False,
                       {"tap_out_of_range"}),
    "v14_tap_9": ("the tap at 9, a ratio 22.5 % off", tap_nine, {}, False, {"tap_out_of_range"}),
    "v15_volts": ("the transformer's voltages in volts", volts, {}, False, {"transformer_voltage_units"}),
    "v16_kva": ("the transformer's rating in kVA", kva, {}, False, {"transformer_rating"}),
}


def variant(base, name, folder):
    _, change, how, _, _ = VARIANTS[name]
    tables = copy.deepcopy(base)
    if change:
        change(tables)
    write(folder / name, tables, **how)
    return folder / name


def codes(report) -> set[str]:
    return {f.code for f in report.findings}


@pytest.mark.parametrize("name", list(VARIANTS))
def test_each_export_is_judged_as_the_review_asks(base, tmp_path, name):
    """Read as `kapacitet check` reads a folder: a report every time, never a traceback, and the
    defect named."""
    _, _, _, usable, named = VARIANTS[name]
    report = validate(read_export(variant(base, name, tmp_path)))
    assert report.usable is usable, report.text()
    assert named <= codes(report), report.text()
    if not usable:
        assert report.errors and all(f.message for f in report.errors)


@pytest.mark.parametrize("name", ["v01_excel_sv", "v02_cp1252", "v11_two_meters"])
def test_the_legitimate_variants_change_nothing_but_the_note(base, tmp_path, name):
    clean = codes(validate(read_export(variant(base, "v00_base", tmp_path))))
    found = codes(validate(read_export(variant(base, name, tmp_path)))) - {"encoding_cp1252"}
    assert found == clean


def test_windows_1252_is_read_whole_and_said(base, tmp_path):
    data = read_export(variant(base, "v02_cp1252", tmp_path))
    assert data["buses"]["name"].iloc[0] == "Kabelskåp Ängsvägen 0"
    # only buses.csv has a byte that is not UTF-8 (the names); the other tables are plain ASCII
    note = next(f for f in validate(data).findings if f.code == "encoding_cp1252")
    assert note.params["tables"] == "buses.csv" and note.severity == "note"


def test_the_unknown_cable_types_are_named_with_their_sections(base, tmp_path):
    report = validate(read_export(variant(base, "v05_unknown_cable", tmp_path)))
    unknown = next(f for f in report.errors if f.code == "cable_type_unknown")
    n = len(base["lines"])
    assert unknown.count == n and unknown.params["types"] == f"N1XE-AR 4G150 (NIS-namn) ({n})"


def test_the_default_cable_is_an_explicit_choice_that_stays_a_warning(base, tmp_path):
    """The one way out the check offers: build the unknown types with the site's default cable,
    which the project then shows as an assumption (task 1.2)."""
    from kapacitet.config import A

    data = read_export(variant(base, "v05_unknown_cable", tmp_path))
    report = validate(data, default_cable=True)
    assert report.usable, report.text()
    assumed = next(f for f in report.findings if f.code == "cable_type_unknown_assumed")
    assert assumed.severity == WARNING and assumed.params["cable"] == A("service_cable_type")


def test_kilometres_and_sweref_say_what_they_look_like(base, tmp_path):
    km = next(f for f in validate(read_export(variant(base, "v07_length_km", tmp_path))).errors
              if f.code == "cable_length_units")
    assert float(km.params["median"]) < 1
    xy = next(f for f in validate(read_export(variant(base, "v08_sweref99", tmp_path))).warnings
              if f.code == "coordinates_converted")
    assert xy.params["e"] == "670000" and xy.params["n"] == "6582000"
    # E 670 000, N 6 582 000 of SWEREF 99 TM is in Stockholm
    assert 59.2 < float(xy.params["lat"]) < 59.5 and 17.9 < float(xy.params["lon"]) < 18.3
    # and the transformer's position is the site a new project is offered (task 2.3)
    hint = validate(read_export(variant(base, "v08_sweref99", tmp_path))).site_hint
    assert hint is not None and 59.2 < hint["lat"] < 59.5


def test_a_blank_fuse_is_an_error_with_an_example_and_never_reaches_the_build(base, tmp_path):
    from kapacitet.importer.build import ImportError_, import_directory

    folder = variant(base, "v04_missing_fuse", tmp_path)
    blank = next(f for f in validate(read_export(folder)).errors if f.code == "required_blank")
    assert blank.count == 5 and blank.params["column"] == "fuse_a"
    assert blank.params["example"] == base["customers"][0]["customer_id"]
    with pytest.raises(ImportError_):
        import_directory(folder, save_to_disk=False)


def test_a_042_kv_transformer_stands_five_percent_above_a_400_v_network(base, tmp_path):
    """Finding P2 of the review of 8-12-2026. The network's nominal voltage, not the transformer's
    rated one, is the base of its buses: the limits of ±10 % are on 400 V, and the 0.42 kV secondary
    stands 5 % above it at no load. With 420 V as the base, the solar capacity came out too high."""
    from kapacitet.importer.build import build_from_export

    data = read_export(variant(base, "v12_rated_042", tmp_path))
    note = next(f for f in validate(data).findings if f.code == "lv_rated_above_nominal")
    assert note.severity == "note" and note.params == {"rated": "0.42", "nominal": "0.4", "pct": "5.0"}
    network, applied = build_from_export(data)
    net = network.net
    lv = net.bus.index[1:]
    assert (net.bus.loc[lv, "vn_kv"] == 0.4).all() and float(net.trafo["vn_lv_kv"].iloc[0]) == 0.42
    assert any("0.42 kV on a 0.4 kV network" in key for key in applied)
    import pandapower as pp

    pp.runpp(net)
    assert net.res_bus.loc[lv, "vm_pu"].min() == pytest.approx(1.05, abs=2e-3)
    # the same network with a 0.4 kV unit stands at nominal
    plain, _ = build_from_export(read_export(variant(base, "v00_base", tmp_path)))
    pp.runpp(plain.net)
    assert plain.net.res_bus["vm_pu"].iloc[1:].min() == pytest.approx(1.0, abs=2e-3)
    # and a network of another voltage keeps the rated one, unless the row says otherwise
    from kapacitet.importer.validate import lv_nominal_kv
    import pandas as pd

    assert lv_nominal_kv(pd.Series({"vn_lv_kv": 0.69})) == 0.69
    assert lv_nominal_kv(pd.Series({"vn_lv_kv": 0.42, "lv_nominal_kv": 0.415})) == 0.415
    assert lv_nominal_kv(pd.Series({"vn_lv_kv": "x"})) is None


def test_a_changer_numbered_one_to_five_is_read_once_its_numbering_is_given(base, tmp_path):
    from kapacitet.importer.build import build_from_export

    tables = copy.deepcopy(base)
    tables["transformer"][0].update(tap_pos="4", tap_neutral="3", tap_min="1", tap_max="5")
    write(tmp_path / "numbered", tables)
    data = read_export(tmp_path / "numbered")
    report = validate(data)
    assert report.usable, report.text()
    note = next(f for f in report.findings if f.code == "tap_above_neutral")
    assert note.params == {"pos": "4", "steps": "1", "step": "2.5", "pct": "2.5"}
    net = build_from_export(data)[0].net
    row = net.trafo.iloc[0]
    assert (row["tap_pos"], row["tap_neutral"], row["tap_min"], row["tap_max"]) == (4, 3, 1, 5)
    # one step above neutral: more turns on the MV winding, the low-voltage side 2.5 % lower
    import pandapower as pp

    pp.runpp(net)
    assert net.res_bus["vm_pu"].iloc[1] == pytest.approx(1.0 / 1.025, abs=2e-3)
    # out of its own range, an odd range and half a position are errors that name the figure
    for change, code in (({"tap_pos": "6", "tap_neutral": "3", "tap_min": "1", "tap_max": "5"}, "tap_out_of_range"),
                         ({"tap_neutral": "3", "tap_min": "4", "tap_max": "5"}, "tap_range"),
                         ({"tap_step_percent": "25"}, "tap_range"), ({"tap_pos": "0.5"}, "tap_not_whole")):
        tables = copy.deepcopy(base)
        tables["transformer"][0].update(change)
        write(tmp_path / code, tables)
        assert code in {f.code for f in validate(read_export(tmp_path / code)).errors}, change


def test_a_voltage_outside_a_secondary_substation_is_an_error(base, tmp_path):
    for change, code in (({"vn_hv_kv": "0.4"}, "transformer_voltage_range"),
                         ({"vn_lv_kv": "0.42", "lv_nominal_kv": "0.23"}, "lv_nominal_range")):
        tables = copy.deepcopy(base)
        tables["transformer"][0].update(change)
        write(tmp_path / code, tables)
        assert code in {f.code for f in validate(read_export(tmp_path / code)).errors}, change


def test_text_in_a_number_column_is_named_not_a_traceback(base, tmp_path):
    tables = copy.deepcopy(base)
    tables["lines"][0]["length_m"] = "12 m"
    tables["transformer"][0]["sn_mva"] = "0,4"            # a decimal comma in a comma-separated file
    write(tmp_path / "words", tables)
    report = validate(read_export(tmp_path / "words"))
    named = {(f.params["table"], f.params["column"]) for f in report.errors if f.code == "not_a_number"}
    assert named == {("lines", "length_m"), ("transformer", "sn_mva")}


# ---------------------------------------------------------------- the browser's door, POST /check

@pytest.fixture(scope="module")
def client():
    from kapacitet.api.main import app

    return TestClient(app)


def as_the_browser_sends(folder) -> dict:
    """The tables as web/src/lib/decode.ts reads a chosen file: bytes, UTF-8 or else Windows-1252."""
    files, decoded = {}, {}
    for path in sorted(folder.glob("*.csv")):
        text, encoding = decode(path.read_bytes())
        files[path.stem] = text
        if encoding == CP1252:
            decoded[path.stem] = encoding
    return {"files": files, "decoded_as": decoded}


@pytest.mark.parametrize("name", list(VARIANTS))
def test_the_api_judges_each_export_as_the_command_does(base, tmp_path, client, name):
    """Before, POST /check read every table with commas and decimal points, so a semicolon export
    from Swedish Excel came out as one column (found while planning the fixes of 14-11-2026)."""
    folder = variant(base, name, tmp_path)
    r = client.post("/api/v1/check", json=as_the_browser_sends(folder))
    assert r.status_code == 200, r.text
    body = r.json()
    command = validate(read_export(folder))
    assert body["usable"] is command.usable
    # with results, the API prices the missing phases (phase_not_recorded_cost); the command cannot
    same = {"phase_not_recorded_cost": "phase_not_recorded"}
    assert {same.get(f["code"], f["code"]) for f in body["findings"]} == codes(command)


def test_the_api_takes_the_default_cable_as_an_option(base, tmp_path, client):
    payload = as_the_browser_sends(variant(base, "v05_unknown_cable", tmp_path))
    assert not client.post("/api/v1/check", json=payload).json()["usable"]
    body = client.post("/api/v1/check", json={**payload, "options": {"default_cable": True}}).json()
    assert body["usable"]
    assert {f["code"] for f in body["findings"] if f["severity"] == "warning"} >= {"cable_type_unknown_assumed"}
    assert not [f for f in body["findings"] if f["severity"] == ERROR]


def test_sweref_metres_are_built_in_degrees_and_a_mix_of_systems_is_refused(base, tmp_path):
    """A network in SWEREF 99 TM is drawn where it is; one that mixes metres and degrees cannot be."""
    from kapacitet.importer.build import build_from_export
    from kapacitet.importer.validate import read_export

    network, applied = build_from_export(read_export(variant(base, "v08_sweref99", tmp_path)))
    assert applied["coordinates converted from SWEREF 99 TM"] == len(base["buses"])
    lat = network.buses["lat"].dropna()
    assert len(lat) and lat.between(59.2, 59.5).all()

    mixed = copy.deepcopy(base)
    sweref(mixed)
    mixed["buses"][0]["lon"], mixed["buses"][0]["lat"] = "18.05", "59.35"
    write(tmp_path / "mixed", mixed)
    report = validate(read_export(tmp_path / "mixed"))
    assert not report.usable and "coordinates_sweref" in {f.code for f in report.errors}
