"""Home charging of electric cars: one car per EV household, stochastic daily use.

Daily distance: lognormal around the Swedish mean annual mileage (Trafikanalys); energy use
per km from Energimyndigheten; the car plugs in on arrival and charges at the wallbox power
until the day's energy is replaced (uncontrolled charging). The plug-in window (arrival to
next departure) and the energy needed are kept, so import envelopes can be evaluated by the
energy that is still undelivered at departure.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ..config import A
from ..timeindex import local_standard


@dataclass
class EvSessions:
    customer: np.ndarray    # (S,) customer index
    start: np.ndarray       # (S,) hour index of arrival (plug-in)
    end: np.ndarray         # (S,) hour index of departure (exclusive)
    energy_kwh: np.ndarray  # (S,) energy to deliver from the grid


def simulate(n_customers: int, index: pd.DatetimeIndex, seed: int = 0) -> tuple[np.ndarray, EvSessions]:
    """Uncontrolled charging power (kW, (C, H)) and the charging sessions."""
    rng = np.random.default_rng(5000 + seed)
    H = len(index)
    local = local_standard(index)
    n_days = H // 24
    weekday = np.array([local[d * 24].weekday() for d in range(n_days)])
    # Mean distance on driving days, so that the annual mean mileage matches the source.
    mean_km_day = A("ev_km_per_year") / (365.0 * A("ev_drive_probability"))
    sigma = A("ev_daily_km_sigma")
    mu = np.log(mean_km_day) - 0.5 * sigma ** 2
    kwh_per_km = A("ev_kwh_per_km") / A("ev_charging_efficiency")
    p_max = A("ev_charger_kw")
    power = np.zeros((n_customers, H), dtype=np.float32)
    cs, st, en, ek = [], [], [], []
    for c in range(n_customers):
        km = rng.lognormal(mu, sigma, n_days)
        drives = rng.random(n_days) < A("ev_drive_probability")
        km = np.where(drives, km, 0.0)
        for d in range(n_days):
            if km[d] <= 0:
                continue
            wk = weekday[d] >= 5
            arr = rng.normal(A("ev_arrival_weekend_h") if wk else A("ev_arrival_weekday_h"),
                             A("ev_arrival_sd_h") * (1.5 if wk else 1.0))
            arr = float(np.clip(arr, 12.0, 23.5))
            nxt_wk = weekday[min(d + 1, n_days - 1)] >= 5
            dep = A("ev_departure_weekend_h") if nxt_wk else A("ev_departure_weekday_h")
            s = d * 24 + int(arr)
            e = min((d + 1) * 24 + int(dep), H)
            if s >= H:
                continue
            need = km[d] * kwh_per_km
            cs.append(c)
            st.append(s)
            en.append(e)
            ek.append(need)
            h = s
            first_frac = 1.0 - (arr - int(arr))  # plugged in part-way through the first hour
            rem = need
            while rem > 1e-9 and h < e:
                cap = p_max * (first_frac if h == s else 1.0)
                p = min(cap, rem)
                power[c, h] += p
                rem -= p
                h += 1
    sessions = EvSessions(np.array(cs, dtype=np.int32), np.array(st, dtype=np.int32), np.array(en, dtype=np.int32),
                          np.array(ek, dtype=np.float32))
    return power, sessions


# When a new charger charges. The capacity for new chargers is a figure about behaviour as much as
# about the network (finding P6 of the review of 8-12-2026): the same sessions, the same energy and
# the same charger give very different counts by when the cars start.
CHARGING_RULES = {
    "on_arrival": "each car starts when it is plugged in (uncontrolled)",
    "night_start": "every car starts at 01:00, as timers that follow the night price do (all at once)",
    "night_spread": "each car starts at an hour drawn evenly from 23:00 to 03:00 (timers spread over the night)",
}
NIGHT_START_H = 1
NIGHT_SPREAD_H = (23, 0, 1, 2, 3)


def scheduled(sessions: EvSessions, n_customers: int, hours: int, rule: str, seed: int = 0) -> np.ndarray:
    """Charging power (kW, (C, H)) of `sessions` under another start rule of CHARGING_RULES: each
    session waits, plugged in, for its start hour (on the study's clock) and then charges at the
    wallbox power until its energy is delivered or the car leaves. A session whose window does not
    hold its start hour charges on arrival, so no energy is dropped by the rule itself. "on_arrival"
    is the uncontrolled profile `simulate` already wrote, with its part-hour of arrival; it is not
    rebuilt here."""
    if rule not in CHARGING_RULES or rule == "on_arrival":
        raise ValueError(f"rule must be one of {sorted(set(CHARGING_RULES) - {'on_arrival'})}, not {rule!r}")
    rng = np.random.default_rng(7000 + seed)
    p_max = float(A("ev_charger_kw"))
    power = np.zeros((n_customers, hours), dtype=np.float32)
    for c, start, end, need in zip(sessions.customer, sessions.start, sessions.end, sessions.energy_kwh):
        target = NIGHT_START_H if rule == "night_start" else int(rng.choice(NIGHT_SPREAD_H))
        end = min(int(end), hours)
        h = int(start)
        while h < end and h % 24 != target:
            h += 1
        if h >= end:
            h = int(start)
        rem = float(need)
        while rem > 1e-9 and h < end:
            p = min(p_max, rem)
            power[c, h] += p
            rem -= p
            h += 1
    return power
