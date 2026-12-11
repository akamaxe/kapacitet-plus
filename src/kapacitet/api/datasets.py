"""Imported networks over HTTP: list them, create one from an export that passed the check (its
build starts at once, in its own process), read how the build is going, delete one, and switch
the server to one. A switch restarts the server under its supervisor, so it is refused when the
server runs without one, and while an evaluation or a decision is running. Nothing ever switches
by itself. A build can be stopped; one past KAPACITET_BUILD_TIMEOUT_S is stopped when the networks
are next read, and no more than KAPACITET_MAX_BUILDS run at once.

This router and its builds are the API's second place to write: data/datasets/. (The first is
data/requests/, the third the setup page's bundle upload, api/setup.py.)
"""

from __future__ import annotations

import os

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from .. import datasets as ds
from ..cache import memo

router = APIRouter(prefix="/api/v1", tags=["datasets"])
MAX_BYTES = 5_000_000


def refusal(err: ds.DatasetError, status: int = 409) -> HTTPException:
    return HTTPException(status, {"code": err.code, "message": str(err), "params": err.params})


class Origin(BaseModel):
    """Where a new network comes from: an export, an example network, a project file or the network
    editor (a network drawn there, or another project's changed there)."""

    kind: Literal["csv", "template", "project_file", "edit"]
    template: str | None = Field(None, max_length=40, description="with kind template: the example network's id")
    name: str | None = Field(None, max_length=120, description="the file's or the project's own name; with kind "
                                                               "edit, the project the network was changed from")
    synthetic: bool | None = Field(None, description="with kind project_file: what the file says of itself; with "
                                                     "kind edit: whether the network it started from was made up")


class SiteIn(BaseModel):
    name: str = Field("", max_length=80)
    lat: float = Field(..., ge=-90, le=90)
    lon: float = Field(..., ge=-180, le=180)
    zone: str = Field(..., description="the bidding zone, SE1 to SE4: the user's choice, never guessed")


class NewDataset(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    files: dict[str, str] = Field(..., description="the contract's four tables as CSV text, as for /check")
    decoded_as: dict[str, Literal["utf-8", "windows-1252"]] = Field(
        default_factory=dict, description="as for /check: the tables the browser read as Windows-1252")
    options: dict[str, bool] = Field(default_factory=dict, description="as for /check: {'default_cable': true} "
                                                                       "builds unknown cable types as the default cable")
    quick: bool = Field(True, description="one weather year and fewer adoption orders: minutes, not an hour")
    origin: Origin | None = Field(None, description="where the network comes from; an export when left out")
    site: SiteIn | None = Field(None, description="where it is and its bidding zone: its weather, temperature "
                                                  "station and prices are that place's; the reference site's without")


def _medium_voltage(template_id: str | None) -> bool:
    from ..importer import templates

    try:
        return bool(template_id) and templates.get(str(template_id)).medium_voltage
    except KeyError:
        return False


@memo(maxsize=16)
def _template_files(template_id: str) -> dict[str, str]:
    """A template's tables are built by pandapower (a second or two) and never change: kept."""
    from ..importer import templates

    return templates.files(template_id)


def _jobs_running() -> bool:
    from . import main

    return main._queue_busy() or main.POOL.busy()


def _reap() -> None:
    """Stop any build past its time before saying how the builds are going."""
    try:
        ds.reap()
    except Exception:  # noqa: BLE001 - the listing still answers
        import logging

        logging.getLogger("kapacitet.datasets").exception("could not stop a build past its time")


@router.get("/datasets")
def list_datasets() -> dict:
    """The reference network and every imported one, which one is in use, and whether it can switch."""
    from ..config import settings

    _reap()
    return {"current": ds.current(), "active": ds.active(), "supervised": os.environ.get("KAPACITET_SUPERVISED") == "1",
            "reference": {"id": ds.REFERENCE, "name": settings().site.name, "summary": ds.summary()},
            "items": ds.listing()}


@router.post("/datasets")
def create_dataset(body: NewDataset) -> dict:
    """Keep an export as a new network and start building it (two worker processes)."""
    from ..importer.contract import BY_NAME
    from .main import api_error

    unknown = set(body.files) - set(BY_NAME)
    if unknown:
        raise api_error(422, "not_in_contract", tables=", ".join(sorted(unknown)))
    big = [n for n, text in body.files.items() if len(text.encode("utf-8")) > MAX_BYTES]
    if big:
        raise api_error(413, "too_large", mb=MAX_BYTES // 1_000_000, tables=", ".join(sorted(big)))
    try:
        ds.can_launch()                 # a build slot first, so a refusal leaves nothing behind
    except ds.DatasetError as err:
        raise refusal(err) from err
    if body.origin is not None and body.origin.kind == "template" and _medium_voltage(body.origin.template):
        # a medium-voltage example: built by grid/mv_example.py, not through the low-voltage contract,
        # so there are no tables to check and no site to place (it takes the reference site's weather)
        try:
            rec = ds.create_mv(body.name, str(body.origin.template), quick=body.quick)
            ds.launch(rec["id"], workers=2)
        except ds.DatasetError as err:
            raise refusal(err) from err
        return ds.record(rec["id"])
    try:
        rec = ds.create(body.name, body.files, quick=body.quick,
                        origin=body.origin.model_dump(exclude_none=True) if body.origin else None,
                        decoded_as=body.decoded_as, options=body.options,
                        site=body.site.model_dump() if body.site else None)
    except ds.DatasetError as err:
        raise refusal(err, 422) from err
    except Exception as err:    # a table pandas cannot read
        raise api_error(422, "unreadable_csv", table="?", detail=str(err)[:200]) from err
    try:
        ds.launch(rec["id"], workers=2)
    except ds.DatasetError as err:  # another build took the slot meanwhile: kept, to be built later
        raise refusal(err) from err
    return ds.record(rec["id"])


@router.get("/datasets/{ds_id}")
def get_dataset(ds_id: str) -> dict:
    _reap()
    try:
        rec = ds.record(ds_id)
    except ds.DatasetError as err:
        raise refusal(err, 404) from err
    return {**rec, "building": ds.building(ds_id), "log": ds.log_tail(ds_id)}


@router.get("/datasets/{ds_id}/project.zip")
def project_file(ds_id: str) -> Response:
    """A network as a project file: its tables as the contract's CSV files, what it is, and the
    contract. For the reference network, the same tables as /contract/example."""
    from ..config import settings

    if ds_id == ds.REFERENCE:
        from . import main

        name, files = settings().site.name, main._example()
        origin = {"kind": "reference", "synthetic_parts": ["the cable network and the transformer: generated "
                                                           "along the streets OpenStreetMap maps"]}
        customers = ds.summary().get("customers")
    else:
        try:
            rec = ds.record(ds_id)
            files = ds.import_files(ds_id)
        except ds.DatasetError as err:
            raise refusal(err, 404) from err
        name, origin, customers = rec["name"], rec.get("origin") or {"kind": "csv"}, rec.get("customers")
    data = ds.project_archive(name, files, origin, customers)
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="kapacitet-project-{ds_id}.zip"'})


@router.get("/network/tables")
def network_tables() -> dict:
    """The network of the project in use as the contract's tables, for the network editor
    (web/src/screens/NetworkEditor.tsx): each table's columns and its rows as text, read as the check
    reads an export (any dialect), a number written with a point and a blank as "". The reference
    network's are its export (/contract/example); a project's own are the files it was made from."""
    from ..config import settings
    from ..importer.contract import BY_NAME
    from ..importer.validate import medium_voltage, read_files
    from ..study.csvio import _cell

    ds_id = ds.current()
    if ds_id == ds.REFERENCE:
        from . import main

        name, files, origin = settings().site.name, main._example(), {"kind": "reference"}
    else:
        try:
            rec = ds.record(ds_id)
            files = ds.import_files(ds_id)
        except ds.DatasetError as err:
            raise refusal(err, 404) from err
        name, origin = rec["name"], rec.get("origin") or {"kind": "csv"}
        if not files and _medium_voltage(origin.get("template")):
            # the medium-voltage example is built from pandapower, not from files: the same network as tables
            from ..grid.mv_example import contract_tables

            files = {k: df.to_csv(index=False, lineterminator="\n") for k, df in contract_tables().items()}
    data = read_files(files)
    tables = {}
    for table in BY_NAME:
        if table not in data:
            continue
        df = data[table]
        tables[table] = {"columns": [str(c) for c in df.columns],
                         "rows": [{str(c): _cell(None if _blank(v) else v, ".") for c, v in zip(df.columns, row)}
                                  for row in df.itertuples(index=False, name=None)]}
    return {"name": name, "origin": origin, "synthetic": ds.is_synthetic(origin) if origin.get("kind") != "reference" else False,
            "medium_voltage": bool(medium_voltage(data)), "tables": tables}


def _blank(value) -> bool:
    try:
        return value is None or value != value          # None, or a NaN
    except (TypeError, ValueError):
        return False


@router.get("/templates")
def list_templates() -> dict:
    """The example networks a project can start from: pandapower's LV benchmark networks."""
    from ..importer import templates

    return {"templates": templates.listing(), "synthetic_parts": list(templates.SYNTHETIC_PARTS)}


@router.get("/templates/{template_id}")
def get_template(template_id: str) -> dict:
    """One example network as the contract's four tables, as CSV text (as /contract/example)."""
    from ..importer import templates

    try:
        template = templates.get(template_id)
    except KeyError:
        raise refusal(ds.DatasetError("unknown_template", id=template_id[:40]), 404) from None
    if template.medium_voltage:
        # the benchmark as the contract's files of a medium-voltage network (what a DSO would send); a
        # project made from the example is built by grid/mv_example.py itself, which gives the same network
        from ..grid.mv_example import contract_tables

        return {"id": template.id, "name": template.name, "origin": templates.origin(template), "medium_voltage": True,
                "files": {name: df.to_csv(index=False, lineterminator="\n") for name, df in contract_tables().items()}}
    return {"id": template.id, "name": template.name, "files": _template_files(template.id),
            "origin": templates.origin(template)}


@router.post("/datasets/{ds_id}/build")
def rebuild(ds_id: str, part: str = Query("capacity", pattern="^(capacity|envelopes)$")) -> dict:
    """Build a network again, after a build that failed or to bring it up to date (`part`
    "capacity"), or add the envelope studies to a network that is ready ("envelopes", where the
    envelopes are on)."""
    from .. import features

    if part == "envelopes" and not features.on("envelopes"):
        from .main import api_error

        raise api_error(404, "feature_off", feature="envelopes")
    try:
        ds.launch(ds_id, workers=2, part=part)
    except ds.DatasetError as err:
        raise refusal(err, 404 if err.code == "unknown_dataset" else 409) from err
    return ds.record(ds_id)


class MetersIn(BaseModel):
    files: dict[str, str] = Field(..., description="file name to the readings as CSV text, in any shape "
                                                   "ingest/meters.py reads")


@router.put("/datasets/{ds_id}/meters")
def put_meters(ds_id: str, body: MetersIn) -> dict:
    """The project's inputs/meters, written whole, and checked against its customers; its next
    build takes them (the meters step), so the readings change nothing until then."""
    import pandas as pd

    from .studies import MAX_METER_BYTES, check_meter_files, write_meter_files
    from .main import api_error

    try:
        rec = ds.record(ds_id)
    except ds.DatasetError as err:
        raise refusal(err, 404) from err
    if rec.get("status") == "building":
        raise refusal(ds.DatasetError("building", id=ds_id))
    if sum(len(t.encode("utf-8")) for t in body.files.values()) > MAX_METER_BYTES:
        raise api_error(413, "too_large", mb=MAX_METER_BYTES // 1_000_000, tables="meters")
    root = ds.folder(ds_id)
    grid = root / "processed" / "grid" / "customers.parquet"
    ids = (set(pd.read_parquet(grid)["osm_id"].astype(str)) if grid.is_file()
           else set(pd.read_csv(root / "import" / "customers.csv", dtype=str)["customer_id"].astype(str).str.strip()))
    paths = write_meter_files(ds.meters_folder(root), body.files)
    return {"files": [p.name for p in paths], "report": check_meter_files(paths, keep=ids)}


@router.post("/datasets/{ds_id}/cancel")
def cancel_build(ds_id: str) -> dict:
    """Stop a network's build and the processes it started; its record says where it stopped."""
    try:
        return ds.cancel(ds_id)
    except ds.DatasetError as err:
        raise refusal(err, 404 if err.code == "unknown_dataset" else 409) from err


@router.delete("/datasets/{ds_id}")
def delete_dataset(ds_id: str) -> dict:
    try:
        ds.delete(ds_id)
    except ds.DatasetError as err:
        raise refusal(err, 404 if err.code == "unknown_dataset" else 409) from err
    return {"ok": True}


@router.post("/datasets/{ds_id}/activate")
def activate(ds_id: str) -> dict:
    """Switch the server to a network: it restarts on that network's folder in a few seconds."""
    if os.environ.get("KAPACITET_SUPERVISED") != "1":
        raise refusal(ds.DatasetError("not_supervised"))
    if _jobs_running():
        raise refusal(ds.DatasetError("jobs_running"))
    try:
        ds.set_active(ds_id)
    except ds.DatasetError as err:
        raise refusal(err, 404 if err.code == "unknown_dataset" else 409) from err
    # answer first, then hand back to the supervisor, which starts the server on the new folder
    ds.restart_soon()
    return {"switching": True, "to": ds_id}
