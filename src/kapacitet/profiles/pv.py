"""Rooftop PV: roof geometry from OSM footprints and hourly AC production with pvlib.

Roof faces: the ridge follows the long side of the footprint's minimum rotated rectangle
(or the short side when OSM says roof:orientation=across); the two faces point perpendicular
to it. PV goes on the face closest to south; when both faces point east/west the array is
split over both. Production per kWp uses STRÅNG irradiance (hour-beginning means, sun position
at mid-interval), Hay–Davies transposition, physical IAM, SAPM cell temperature with SMHI air
temperature, PVWatts DC and a PVWatts inverter.

The profile is the hourly power the capacity studies hold against the limits, so its DC losses are
the ones that hold at the peak (`pv_peak_losses_pct`: mismatch, wiring, connections, LID and
nameplate). PVWatts' default of 14 % also takes soiling, shading and availability, which lower a
year's energy and not the output of a clean, unshaded, available system on a clear spring day:
with it no roof reached its inverter rating in eleven years and the fleet never passed 78 % of its
AC rating (finding P3 of the review of 8-12-2026). Energy and money apply the year's losses on top
(`energy_factor`).
"""

from __future__ import annotations

import json
import math

import numpy as np
import pandas as pd
import pvlib
from pyproj import Transformer
from shapely.geometry import Polygon

from ..cache import on_clear
from ..config import A
from ..paths import processed
from .weather import load_weather

TO_M = Transformer.from_crs(4326, 3006, always_xy=True)


def _bearing(dx: float, dy: float) -> float:
    """Compass bearing (deg, clockwise from north) of a vector in EPSG:3006 (x east, y north)."""
    return (math.degrees(math.atan2(dx, dy)) + 360.0) % 360.0


def roof_geometry(customers: pd.DataFrame) -> pd.DataFrame:
    tilt_default = A("pv_roof_tilt_deg")
    rows = []
    for c in customers.itertuples():
        if not c.polygon:
            # An imported network has no roof outline, so the fallback the contract
            # documents applies: one south-facing pitched face of half the footprint, and no
            # solar at all where the export gives no roof area.
            if not (float(c.footprint_m2 or 0.0) > 0.0):
                rows.append(dict(cid=c.cid, ridge_bearing=90.0, azimuth=180.0, tilt=float(tilt_default),
                                 east_west=False, usable_area_m2=0.0, kwp=0.0, inverter_kw=0.0))
                continue
            face = float(c.footprint_m2) / 2.0 / math.cos(math.radians(tilt_default))
            kwp = float(np.clip(face * A("pv_usable_roof_fraction") * A("pv_power_density_kwp_m2"),
                                A("pv_min_kwp"), A("pv_max_kwp")))
            rows.append(dict(cid=c.cid, ridge_bearing=90.0, azimuth=180.0, tilt=float(tilt_default),
                             east_west=False, usable_area_m2=round(face, 1), kwp=round(kwp, 2),
                             inverter_kw=round(min(kwp / A("pv_dc_ac_ratio"), float(c.fuse_kva)), 2)))
            continue
        ll = json.loads(c.polygon)
        xs, ys = TO_M.transform([p[0] for p in ll], [p[1] for p in ll])
        poly = Polygon(list(zip(xs, ys)))
        rect = poly.minimum_rotated_rectangle
        pts = list(rect.exterior.coords)
        e1 = (pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
        e2 = (pts[2][0] - pts[1][0], pts[2][1] - pts[1][1])
        long_e, short_e = (e1, e2) if math.hypot(*e1) >= math.hypot(*e2) else (e2, e1)
        ridge = long_e if c.roof_orientation != "across" else short_e
        ridge_bearing = _bearing(*ridge) % 180.0
        flat = c.roof_shape == "flat"
        footprint = float(c.footprint_m2)
        if flat:
            tilt, az1, ew = A("pv_flat_roof_tilt_deg"), 180.0, False
            usable_area = footprint * A("pv_flat_roof_usable_fraction")
        else:
            tilt = tilt_default
            faces = [(ridge_bearing + 90.0) % 360.0, (ridge_bearing + 270.0) % 360.0]
            az1 = min(faces, key=lambda a: abs(a - 180.0))
            ew = abs(az1 - 180.0) > A("pv_east_west_threshold_deg")
            face_area = footprint / 2.0 / math.cos(math.radians(tilt))
            usable_area = face_area * A("pv_usable_roof_fraction") * (2.0 if ew else 1.0)
        kwp = usable_area * A("pv_power_density_kwp_m2")
        kwp = float(np.clip(kwp, A("pv_min_kwp"), A("pv_max_kwp")))
        inverter_kw = min(kwp / A("pv_dc_ac_ratio"), float(c.fuse_kva))
        rows.append(dict(cid=c.cid, ridge_bearing=round(ridge_bearing, 1), azimuth=round(az1, 1),
                         tilt=float(tilt), east_west=bool(ew), usable_area_m2=round(usable_area, 1),
                         kwp=round(kwp, 2), inverter_kw=round(inverter_kw, 2)))
    return pd.DataFrame(rows)


def ac_per_kwp(weather: pd.DataFrame, azimuth: float, tilt: float, east_west: bool) -> np.ndarray:
    """AC output (kW) per kWp DC for one orientation, hour-beginning means (inverter at DC/AC ratio)."""
    times = weather.index + pd.Timedelta(minutes=30)
    zen = weather["zenith"].to_numpy(dtype=float)
    saz = weather["azimuth"].to_numpy(dtype=float)
    dni_extra = pvlib.irradiance.get_extra_radiation(times).to_numpy()
    arrays = [(azimuth, 1.0)] if not east_west else [(azimuth, 0.5), ((azimuth + 180.0) % 360.0, 0.5)]
    dc = np.zeros(len(weather))
    params = pvlib.temperature.TEMPERATURE_MODEL_PARAMETERS["sapm"]["close_mount_glass_glass"]
    for az, share in arrays:
        irr = pvlib.irradiance.get_total_irradiance(
            surface_tilt=tilt, surface_azimuth=az, solar_zenith=zen, solar_azimuth=saz,
            dni=weather["dni"].to_numpy(dtype=float), ghi=weather["ghi"].to_numpy(dtype=float),
            dhi=weather["dhi"].to_numpy(dtype=float), dni_extra=dni_extra, model="haydavies",
            albedo=A("pv_albedo"))
        aoi = pvlib.irradiance.aoi(tilt, az, zen, saz)
        iam = pvlib.iam.physical(aoi)
        eff = np.nan_to_num(irr["poa_direct"] * iam + irr["poa_sky_diffuse"] + irr["poa_ground_diffuse"])
        t_cell = pvlib.temperature.sapm_cell(np.nan_to_num(irr["poa_global"]),
                                             weather["t_air"].to_numpy(dtype=float), A("pv_wind_speed_ms"),
                                             **params)
        dc += share * pvlib.pvsystem.pvwatts_dc(eff, t_cell, pdc0=1.0, gamma_pdc=A("pv_gamma_pdc_per_c"))
    losses = float(A("pv_peak_losses_pct")) / 100.0
    dc = np.clip(dc * (1.0 - losses), 0.0, None)
    pac0 = 1.0 / A("pv_dc_ac_ratio")
    ac = pvlib.inverter.pvwatts(dc, pdc0=pac0 / A("pv_inverter_eff"), eta_inv_nom=A("pv_inverter_eff"))
    return np.clip(np.nan_to_num(ac), 0.0, pac0).astype(np.float32)


def energy_factor() -> float:
    """What a year's energy is of the sum of the capacity studies' hourly power: (1 − the year's
    losses) / (1 − the losses that hold at the peak). Exact while the inverter does not clip, and a
    slight underestimate in the hours it does."""
    return (1.0 - float(A("pv_system_losses_pct")) / 100.0) / (1.0 - float(A("pv_peak_losses_pct")) / 100.0)


def basis() -> tuple[float, float]:
    """The inputs the profile on disk depends on and the sensitivity varies: (the losses at the
    peak, %, and the wind speed for the cell temperature, m/s), as they stand now."""
    return float(A("pv_peak_losses_pct")), float(A("pv_wind_speed_ms"))


def profile_for(roofs: pd.DataFrame, year: int) -> np.ndarray:
    """Per-customer AC profile per kWp (C, H) of one weather year, with the inputs as they stand."""
    w = load_weather(year)
    cache: dict[tuple, np.ndarray] = {}
    out = np.empty((len(roofs), len(w)), dtype=np.float32)
    for i, r in enumerate(roofs.itertuples()):
        key = (round(r.azimuth), r.tilt, r.east_west)
        if key not in cache:
            cache[key] = ac_per_kwp(w, *key)
        out[i] = cache[key]
    return out


def build_pv(roofs: pd.DataFrame, years) -> None:
    """Per-customer AC profiles per kWp (C, H) for each weather year, and the inputs they were
    computed with (pv/basis.json), so a reader knows what the files on disk hold."""
    for y in years:
        np.save(processed("pv", f"ac_per_kwp_{y}.npy"), profile_for(roofs, y))
    losses, wind = basis()
    processed("pv", "basis.json").write_text(json.dumps({"peak_losses_pct": losses, "wind_speed_ms": wind}),
                                             encoding="utf-8")


def stored_basis() -> tuple[float, float] | None:
    """The inputs the profiles on disk were computed with; None for a folder written before they
    were recorded (its profiles are read as they are)."""
    from ..paths import processed_ro

    path = processed_ro("pv", "basis.json")
    if not path.exists():
        return None
    d = json.loads(path.read_text(encoding="utf-8"))
    return float(d["peak_losses_pct"]), float(d["wind_speed_ms"])


def load_ac_per_kwp(year: int) -> np.ndarray:
    """The profile of `year`: the file on disk, or, where the losses or the wind stand elsewhere
    than when it was written (a case of the sensitivity), the profile computed again with them."""
    stored = stored_basis()
    if stored is None or np.allclose(stored, basis()):
        return np.load(processed("pv", f"ac_per_kwp_{year}.npy"))
    return _variant(year, basis())


_VARIANTS: dict[tuple, np.ndarray] = {}
on_clear(_VARIANTS.clear)


def _variant(year: int, key: tuple[float, float]) -> np.ndarray:
    if (year, key) not in _VARIANTS:
        if len(_VARIANTS) >= 24:                 # two cases of eleven years at most are kept
            _VARIANTS.clear()
        _VARIANTS[(year, key)] = profile_for(pd.read_parquet(processed("pv", "roofs.parquet")), year)
    return _VARIANTS[(year, key)]
