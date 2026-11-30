"""
stormwater_fees_calc.py — Shared deterministic calculator & OFA colour-ramp helpers
for Ontario Municipal Annual Stormwater Management Fees (STORMWATER).

Mirrors bldg_fees_calc.py, dc_fees_calc.py, and site_alt_fees_calc.py so recurring
annual municipal stormwater costs can be evaluated deterministically across:
  - Database sync & Admin recalculation
  - pages/7_🧮_Fee_Explorer.py (Annual Stormwater Fees tab + Peer Comparator)
  - pages/1_Lower_Tier_Map.py (optional Annual Stormwater Fee map mode)
  - report_generator.py (OFA Council Delegation Briefs)

IMPORTANT REGULATORY CONTEXT:
  Ontario Regulation 102/26 (effective July 16, 2026, amending O. Reg. 584/06 under
  the Municipal Act, 2001) and companion O. Reg. 103/26 (City of Toronto Act) prohibit
  Ontario municipalities from imposing stormwater charges on MPAC Farm Property Class
  (FT) and Managed Forests (TT) portions unless stormwater discharges directly via a
  private storm sewer into a municipal storm sewer (ditches, culverts, and Drainage Act
  works are excluded). Municipal by-law rates modeled here reflect enacted 2026 local
  by-law schedules, which continue to govern commercial/industrial (CT/IT) greenhouses,
  split-assessed farm residences (RT), storm-sewer-connected properties, and local
  by-law compliance tracking.
"""

from __future__ import annotations

import json
import math
from typing import Any

SQFT_PER_M2 = 10.7639104
SQFT_PER_ACRE = 43560.0
M2_PER_ACRE = 4046.8564224
HA_PER_ACRE = 0.40468564224

STANDARD_SWM_BENCHMARKS = {
    "typical_farm": {
        "label": "Typical 100-Acre Farm (15,000 ft² Impervious)",
        "short_label": "100-Ac Farm",
        "acres": 100.0,
        "impervious_sqft": 15000.0,
        "default_cva": 1_500_000.0,
    },
    "greenhouse": {
        "label": "1-Acre Commercial Greenhouse (5-Ac Lot)",
        "short_label": "1-Ac Greenhouse",
        "acres": 5.0,
        "impervious_sqft": 43560.0,
        "default_cva": 2_000_000.0,
    },
}


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    if isinstance(val, (int, float)):
        if val != val:  # NaN check
            return None
        return float(val)
    s = str(val).strip()
    if not s or s.lower() in ("none", "nan", "n/a", "—", "-"):
        return None
    try:
        return float(s.replace("$", "").replace(",", ""))
    except ValueError:
        return None


def parse_swm_calc_spec(raw: Any) -> dict | None:
    if not raw:
        return None
    if isinstance(raw, dict):
        return raw
    s = str(raw).strip()
    if not s or s.lower() in ("none", "nan"):
        return None
    try:
        obj = json.loads(s)
        if isinstance(obj, str):
            obj = json.loads(obj)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _eval_spec(
    spec: dict,
    acres: float,
    impervious_sqft: float,
    benchmark_key: str,
    assumed_cva: float | None,
) -> float | None:
    stype = str(spec.get("type", "")).strip().lower()
    total_acres = max(0.0, float(acres))
    total_ha = total_acres * HA_PER_ACRE
    total_sqft = total_acres * SQFT_PER_ACRE
    total_m2 = total_acres * M2_PER_ACRE
    imperv_sqft = max(0.0, float(impervious_sqft))
    imperv_m2 = imperv_sqft / SQFT_PER_M2

    if stype in ("exempt", "exempt_zero", "no_bylaw"):
        return 0.0

    if stype == "split_benchmark":
        sub_key = "greenhouse_1ac" if benchmark_key == "greenhouse" else "farm_100ac"
        sub = spec.get(sub_key) or spec.get("greenhouse" if benchmark_key == "greenhouse" else "typical_farm")
        if isinstance(sub, dict):
            return _eval_spec(sub, acres, impervious_sqft, benchmark_key, assumed_cva)
        return None

    if stype == "flat_annual":
        fee = _to_float(spec.get("annual_fee"))
        return round(fee, 2) if fee is not None else None

    if stype == "per_acre":
        rate = _to_float(spec.get("rate_per_acre"))
        if rate is None:
            return None
        cap_ac = _to_float(spec.get("cap_acres"))
        eff_ac = min(total_acres, cap_ac) if cap_ac is not None else total_acres
        mn = _to_float(spec.get("min_fee")) or 0.0
        mx = _to_float(spec.get("max_fee"))
        val = max(mn, eff_ac * rate)
        if mx is not None:
            val = min(mx, val)
        return round(val, 2)

    if stype == "per_total_sqft":
        rate_1k = _to_float(spec.get("rate_per_1000_sqft"))
        if rate_1k is None:
            return None
        cap_sqft = _to_float(spec.get("cap_sqft"))
        eff_sqft = min(total_sqft, cap_sqft) if cap_sqft is not None else total_sqft
        mn = _to_float(spec.get("min_fee")) or 0.0
        mx = _to_float(spec.get("max_fee"))
        val = max(mn, (eff_sqft / 1000.0) * rate_1k)
        if mx is not None:
            val = min(mx, val)
        return round(val, 2)

    if stype == "per_impervious_m2":
        rate = _to_float(spec.get("annual_rate_per_m2")) or _to_float(spec.get("rate_per_m2_annual"))
        if rate is None:
            return None
        min_imp = _to_float(spec.get("min_impervious_m2")) or 0.0
        if imperv_m2 < min_imp:
            return 0.0
        mn = _to_float(spec.get("min_fee")) or 0.0
        mx = _to_float(spec.get("max_fee"))
        val = max(mn, imperv_m2 * rate)
        if mx is not None:
            val = min(mx, val)
        return round(val, 2)

    if stype == "per_eru_impervious":
        eru_m2 = _to_float(spec.get("eru_m2"))
        rate = _to_float(spec.get("annual_rate_per_eru")) or _to_float(spec.get("rate_per_eru"))
        if rate is None:
            mo = _to_float(spec.get("monthly_rate_per_eru"))
            rate = mo * 12.0 if mo is not None else None
        if not eru_m2 or eru_m2 <= 0 or rate is None:
            return None
        min_imp = _to_float(spec.get("min_impervious_m2")) or 0.0
        if imperv_m2 < min_imp:
            return 0.0
        erus = imperv_m2 / eru_m2
        round_dec = spec.get("round_eru_decimals")
        rounding_mode = str(spec.get("rounding", "continuous")).strip().lower()
        if round_dec is not None:
            erus = round(erus, int(round_dec))
        elif rounding_mode == "ceil":
            erus = float(math.ceil(erus))
        elif rounding_mode == "floor":
            erus = float(math.floor(erus))
        min_eru = _to_float(spec.get("min_eru")) or 0.0
        erus = max(min_eru, erus)
        mn = _to_float(spec.get("min_fee")) or 0.0
        mx = _to_float(spec.get("max_fee"))
        val = max(mn, erus * rate)
        if mx is not None:
            val = min(mx, val)
        return round(val, 2)

    if stype == "tiered_impervious_m2":
        tiers = spec.get("tiers") or []
        for t in tiers:
            mx = _to_float(t.get("max_m2"))
            if mx is None or imperv_m2 <= mx:
                fee = _to_float(t.get("annual_fee"))
                return round(fee, 2) if fee is not None else None
        return None

    if stype == "tiered_area_ha":
        tiers = spec.get("tiers") or []
        for t in tiers:
            mx = _to_float(t.get("max_ha"))
            if mx is None or total_ha <= mx:
                fee = _to_float(t.get("annual_fee"))
                return round(fee, 2) if fee is not None else None
        return None

    if stype == "runoff_coeff_area":
        rate_m2 = _to_float(spec.get("low_runoff_rate_per_m2"))
        if rate_m2 is None:
            return None
        cap_m2 = _to_float(spec.get("acreage_cap_m2"))
        eff_m2 = min(total_m2, cap_m2) if cap_m2 is not None else total_m2
        mn = _to_float(spec.get("min_fee")) or 0.0
        mx = _to_float(spec.get("max_fee"))
        val = max(mn, eff_m2 * rate_m2)
        if mx is not None:
            val = min(mx, val)
        return round(val, 2)

    if stype == "cva_rate":
        rate_100k = _to_float(spec.get("rate_per_100k_cva"))
        if rate_100k is None or assumed_cva is None or assumed_cva <= 0:
            return None
        thresh = _to_float(spec.get("cva_exemption_threshold")) or 0.0
        if float(assumed_cva) < thresh:
            return 0.0
        mn = _to_float(spec.get("min_fee")) or 0.0
        return round(max(mn, (float(assumed_cva) / 100_000.0) * rate_100k), 2)

    return None


def evaluate_stormwater_fee(
    row: dict | Any,
    acres: float = 100.0,
    impervious_sqft: float = 15000.0,
    benchmark_key: str = "typical_farm",
    assumed_cva: float | None = None,
    apply_max_credit: bool = False,
) -> float | None:
    """Calculate the estimated annual municipal stormwater fee ($/year) under the
    enacted local by-law schedule.

    Parameters
    ----------
    row : dict or pandas Series
        Contains details_stormwater fields (or SWM-prefixed GeoParquet columns).
    acres : float
        Total parcel area in acres (default 100.0 for Typical Farm; 5.0 for 1-Ac Greenhouse).
    impervious_sqft : float
        Impervious footprint (barns, pads, greenhouse glass/roofs) in sq. ft.
    benchmark_key : str
        'typical_farm' or 'greenhouse' (used by split_benchmark schedules such as Aurora).
    assumed_cva : float | None
        Optional Current Value Assessment ($) used ONLY for CVA-based schedules
        (e.g., Markham, Peterborough interim fee). If None, CVA schedules return None
        so incompatible assessment scales are never silently mixed.
    apply_max_credit : bool
        If True and the municipality publishes a numeric max stormwater credit %
        (`credit_program_max_pct`), returns the net annual fee after maximum credit.
    """
    getter = row.get if hasattr(row, "get") else lambda k, d=None: getattr(row, k, d)

    fvs = str(getter("fee_verification_status", "") or "").strip().lower()
    fswm = str(getter("farm_swm_status", "") or "").strip().lower()
    if "no bylaw" in fvs or fswm == "no bylaw":
        return None

    spec = parse_swm_calc_spec(getter("swm_calc_spec_json", None))
    if not spec:
        return None

    val = _eval_spec(spec, acres, impervious_sqft, benchmark_key, assumed_cva)
    if val is None:
        return None

    if apply_max_credit and val > 0:
        max_cr = _to_float(getter("credit_program_max_pct"))
        if max_cr is not None and 0 < max_cr <= 100:
            val = round(val * (1.0 - max_cr / 100.0), 2)

    return val


def compute_stormwater_benchmarks(row: dict) -> dict[str, float | None]:
    """Compute both standardized OFA annual stormwater fee benchmarks deterministically."""
    bm_farm = STANDARD_SWM_BENCHMARKS["typical_farm"]
    bm_gh = STANDARD_SWM_BENCHMARKS["greenhouse"]
    return {
        "est_annual_100ac_farm": evaluate_stormwater_fee(
            row,
            acres=bm_farm["acres"],
            impervious_sqft=bm_farm["impervious_sqft"],
            benchmark_key="typical_farm",
            assumed_cva=None,
        ),
        "est_annual_1ac_greenhouse": evaluate_stormwater_fee(
            row,
            acres=bm_gh["acres"],
            impervious_sqft=bm_gh["impervious_sqft"],
            benchmark_key="greenhouse",
            assumed_cva=None,
        ),
    }


def stormwater_fee_tier_rgba(
    fee: float | None,
    farm_swm_status: str = "",
    billing_basis: str = "",
    verification_status: str = "",
) -> tuple[list[int], str]:
    """Return (RGBA color, cost_tier_label) following OFA Brand Guide 2025-26.

    Annual recurring stormwater fee tiers:
      - Exempt / Urban-Only / 100% Subsidy ($0): Soft Sage Green   [46, 139, 87, 175]
      - Low (< $500/yr):                         OFA Bluewood-Teal [72, 128, 148, 175]
      - Moderate ($500–$1,999/yr):               OFA Tulip Tree    [236, 168, 66, 190]
      - High (>= $2,000/yr):                     OFA Crimson       [215, 24, 42, 195]
      - Assessment-Based (CVA):                  Deep Slate        [51, 75, 88, 175]
      - No Stormwater By-law:                    Muted Warm Gray   [186, 182, 176, 120]
    """
    vs = str(verification_status or "").strip().lower()
    st = str(farm_swm_status or "").strip().lower()
    bb = str(billing_basis or "").strip().lower()

    if "no bylaw" in vs or st == "no bylaw" or (not vs and not st):
        return [186, 182, 176, 120], "No Stormwater By-law"

    if fee is not None:
        if float(fee) <= 0.0:
            if "urban" in st:
                return [46, 139, 87, 175], "Exempt — Urban-Only ($0 Rural)"
            if "subsidy" in st or "credit" in st:
                return [46, 139, 87, 175], "100% Farm Subsidy ($0 Net)"
            return [46, 139, 87, 175], "Farm Exempt ($0)"
        if float(fee) < 500.0:
            return [72, 128, 148, 175], "Low (< $500/yr)"
        if float(fee) < 2000.0:
            return [236, 168, 66, 190], "Moderate ($500–$1,999/yr)"
        return [215, 24, 42, 195], "High (≥ $2,000/yr)"

    if "cva" in bb or "assessment" in bb:
        return [51, 75, 88, 175], "Assessment-Based (CVA)"
    return [222, 214, 205, 115], "Pending Verification"
