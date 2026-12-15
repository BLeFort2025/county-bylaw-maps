# -*- coding: utf-8 -*-
"""
migrate_wfa_feedback_upgrades.py — Schema migration and primary-source verified
data upgrades addressing Wellington Federation of Agriculture (WFA) county report review:

1. Schema migration (`details_fences`):
   Adds 3 structured technical fencing columns (idempotent on SQLite + PostgreSQL):
     - `barbed_wire_rules`           (height, use, agricultural exemption/restrictions)
     - `electric_fence_voltage_spec` (maximum voltage / current / energizer standard)
     - `electric_fence_signage_req`  (awareness / warning signage requirements & intervals)

2. Wellington County Fence Bylaws primary-source audit (all 9 municipalities):
   - Eliminates all 4 legacy 255-character Access truncations and web-citation artifacts
     (Centre Wellington, Erin, Guelph, Minto).
   - Populates verified barbed wire height/use, electric fence maximum voltage, and
     warning signage specs directly from enacted municipal by-law PDFs (including visual
     inspection of scanned pages 4–5 of Mapleton By-law 2024-021).
   - Documents Guelph-Eramosa By-law 47/2023 s. 6.6 (barbed wire >=1.8 m, $500 fine) and
     s. 6.7 (12 V max + signage every 12.0 m, $500 fine) alongside s. 4.2 (Farm Fence / NFP
     override) and corrects governance flags (`applies_all_lands`, `replaces_lfa`,
     `equal_apportionment`, `date_enacted`).
   - Classifies bylaws imposing literal 12-volt agricultural electric fence caps
     (Centre Wellington, Erin, Guelph-Eramosa, Mapleton) as `Conditional`.
   - Corrects Erin enactment date (`2010-08-24`), Minto official PDF links & enactment date
     (`2000-09-12`), Centre Wellington clean PDF URL, and Wellington North erroneous
     `electrified_fencing_exemption = NO` -> `Yes` (By-law 078-21 is LFA opt-out only).

3. Site Alteration `Conditional` (Waiver / Board-Gated) classification & truncation fix:
   - Puslinch (By-law 2023-057, cons. Oct 7, 2026): Upgrades status to `Conditional`,
     `nfp_exemption_scope = 'Waiver Required (Discretionary)'`, and
     `fill_captures_ag_materials = 'Sod + Compost/Manure + Aggregate'` with verified
     citations to s. 2.1(k)/(x), s. 4.1(a)(vii)–(viii), s. 4.1 p. 12 clause (ii) 20 m³ cap,
     and s. 5.1 discretionary waiver (security per Township User Fees and Charges By-law),
     and cleans stale '(Partial)' / PDF page-number artifacts in `other_notes`.
   - Centre Wellington (By-law 2019-25): Completes truncated `exception_wording`
     (`...provisions of this By-`) verbatim from s. 2.2(b)(vi), (c), (e), and (f).
   - Innisfil (By-law 108-23): Aligns NFPPB-determination-gated exemption (s. 1.3.3(h))
     to `Conditional` (`nfp_exemption_scope = 'Waiver / NFPPB Determination Required'`).

Usage:
    python migrate_wfa_feedback_upgrades.py           # Local SQLite (bylaws.db) only
    python migrate_wfa_feedback_upgrades.py --cloud   # Local SQLite + Neon PostgreSQL
"""

from __future__ import annotations

import argparse
import datetime
import os
import sqlite3
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
LOCAL_DB = os.path.join(HERE, "bylaws.db")
AUDIT_USER = "wfa_primary_source_audit"
TODAY_STR = datetime.date.today().isoformat()

NEW_FENCE_COLUMNS = [
    ("barbed_wire_rules", "TEXT", "TEXT"),
    ("electric_fence_voltage_spec", "TEXT", "TEXT"),
    ("electric_fence_signage_req", "TEXT", "TEXT"),
]


def build_fence_updates() -> list[dict[str, Any]]:
    """Primary-source verified Fence By-law records for all 9 Wellington County municipalities."""
    return [
        {
            "lookup_key": "Center Wellington, Tp",
            "category": "FENCES",
            "bylaws": {
                "bylaw_name": "Fence By-law 2018-34",
                "bylaw_link": "https://www.centrewellington.ca/media/zxykshms/18-34.pdf",
                "date_enacted": "2018-06-25",
                "date_last_updated": TODAY_STR,
                "other_notes": (
                    "By-law 2018-34 (passed June 25, 2018) applies throughout Centre Wellington (s. 2.1) and "
                    "does not opt out of the Line Fences Act. Regulates fence heights (e.g. 1.2 m front yard, "
                    "2.0–2.5 m side/rear) and pool enclosures. Section 4.2(a) permits barbed wire on agricultural "
                    "property for livestock containment without height minimums (commercial/industrial requires "
                    "≥2.4 m angled 45° inward, s. 4.2(b)). Section 4.1 permits electric fences only on agricultural "
                    "property in actual livestock use, strictly subject to a 12-volt maximum (s. 4.1(a)), "
                    "livestock-containment-only purpose (s. 4.1(b)), and clearly visible, legible warning signage "
                    "at any fence-line intersection adjacent to a public highway or public-access area (s. 4.1(c)). "
                    "A literal 12-volt conductor limit conflicts with standard CSA C22.2 No. 103 / UL 69 agricultural "
                    "energizers (which may use a 12 V supply input but emit pulsed 3,000–10,000 V low-amperage shocks)."
                ),
            },
            "exemptions": {
                "exemption_status": "Conditional",
                "exemption_wording": (
                    "By-law 2018-34 s. 4.2(a) exempts barbed wire on agricultural property for containing livestock "
                    "(no minimum height). However, s. 4.1 restricts agricultural electric fences to livestock use "
                    "carrying not more than 12 volts, with visible warning signage required at public highway or "
                    "public-access intersections (conditional/restrictive for modern CSA agricultural energizers)."
                ),
            },
            "details": {
                "has_fence_bylaw": "Yes",
                "applies_all_lands": "Yes",
                "replaces_lfa": "No",
                "security_fencing_exemption": "Yes",
                "electrified_fencing_exemption": "Conditional",
                "equal_apportionment": "No",
                "barbed_wire_rules": (
                    "Permitted on agricultural property to contain livestock (no min height; s. 4.2(a)). "
                    "Commercial/industrial requires ≥2.4 m height angled 45° inward (s. 4.2(b))."
                ),
                "electric_fence_voltage_spec": (
                    "Max 12 volts (s. 4.1(a)) on agricultural livestock property — conflicts with CSA/UL "
                    "pulsed agricultural energizers (3,000–10,000 V)."
                ),
                "electric_fence_signage_req": (
                    "Clearly visible and legible warning sign required at fence-line intersections adjacent "
                    "to public highways or public-access areas (s. 4.1(c))."
                ),
                "fence_notes": (
                    "By-law 2018-34 (passed June 25, 2018) applies throughout Centre Wellington (s. 2.1) and "
                    "does not opt out of the Line Fences Act. Regulates fence heights (e.g. 1.2 m front yard, "
                    "2.0–2.5 m side/rear) and pool enclosures. Section 4.2(a) permits barbed wire on agricultural "
                    "property for livestock containment without height minimums (commercial/industrial requires "
                    "≥2.4 m angled 45° inward, s. 4.2(b)). Section 4.1 permits electric fences only on agricultural "
                    "property in actual livestock use, strictly subject to a 12-volt maximum (s. 4.1(a)), "
                    "livestock-containment-only purpose (s. 4.1(b)), and clearly visible, legible warning signage "
                    "at any fence-line intersection adjacent to a public highway or public-access area (s. 4.1(c)). "
                    "A literal 12-volt conductor limit conflicts with standard CSA C22.2 No. 103 / UL 69 agricultural "
                    "energizers (which may use a 12 V supply input but emit pulsed 3,000–10,000 V low-amperage shocks)."
                ),
            },
        },
        {
            "lookup_key": "Erin, Tp",
            "category": "FENCES",
            "bylaws": {
                "bylaw_name": "By-law 10-52 (Fence By-law)",
                "bylaw_link": "https://www.erin.ca/media/1013/10-52-town-of-erin-fences.pdf",
                "date_enacted": "2010-08-24",
                "date_last_updated": TODAY_STR,
                "other_notes": (
                    "By-law 10-52 (passed August 24, 2010) sets fence height limits (2.5 m max on Agricultural Zone "
                    "lots >1 ha; 1.2 m front / 2.0 m other on <1 ha, s. 4) and bans barbed wire only where residential "
                    "use is the main use (s. 6(b)). Section 7 restricts agricultural electric fences to direct current "
                    "with a maximum 12-volt trickle charge solely to contain animals, with no signage requirement. "
                    "Section 8 opts urban areas of Hillsburgh/Erin and hamlets out of the Line Fences Act except where "
                    "abutting an agricultural use; By-law 2019-14 governs boundary fence cost-sharing."
                ),
            },
            "exemptions": {
                "exemption_status": "Conditional",
                "exemption_wording": (
                    "By-law 10-52 s. 6(b) bans barbed wire only on residential-main-use lots (agricultural lots "
                    "permitted). Section 7 permits agricultural electric fences only with direct current at a "
                    "maximum 12-volt trickle charge solely to contain animals (conditional/restrictive for modern "
                    "CSA pulsed livestock energizers). Section 8 preserves Line Fences Act coverage where urban/hamlet "
                    "boundaries abut agricultural uses."
                ),
            },
            "details": {
                "has_fence_bylaw": "Yes",
                "applies_all_lands": "Yes",
                "replaces_lfa": "No",
                "security_fencing_exemption": "Yes",
                "electrified_fencing_exemption": "Conditional",
                "equal_apportionment": "Yes",
                "apportionment_bylaw": "2019-14 (Fence Cost Sharing By-law)",
                "barbed_wire_rules": (
                    "Permitted on agricultural lots (no min height); prohibited on any lot where residential "
                    "use is the main use (s. 6(b))."
                ),
                "electric_fence_voltage_spec": (
                    "Max 12-volt direct-current trickle charge, solely to contain animals on agricultural land "
                    "(s. 7(a)–(b)) — conflicts with CSA/UL pulsed livestock energizers."
                ),
                "electric_fence_signage_req": "None specified in By-law 10-52.",
                "fence_notes": (
                    "By-law 10-52 (passed August 24, 2010) sets fence height limits (2.5 m max on Agricultural Zone "
                    "lots >1 ha; 1.2 m front / 2.0 m other on <1 ha, s. 4) and bans barbed wire only where residential "
                    "use is the main use (s. 6(b)). Section 7 restricts agricultural electric fences to direct current "
                    "with a maximum 12-volt trickle charge solely to contain animals, with no signage requirement. "
                    "Section 8 opts urban areas of Hillsburgh/Erin and hamlets out of the Line Fences Act except where "
                    "abutting an agricultural use; By-law 2019-14 governs boundary fence cost-sharing."
                ),
            },
        },
        {
            "lookup_key": "Guelph, C",
            "category": "FENCES",
            "bylaws": {
                "bylaw_name": "Non-Application of Line Fences Act (2017) & Zoning By-law Fence Height Regulations",
                "bylaw_link": "https://guelph.ca/living/house-and-home/fences/",
                "date_last_updated": TODAY_STR,
                "other_notes": (
                    "City of Guelph opted out of the Line Fences Act in 2017 (COW-CS-2017.1); no fence viewers are "
                    "appointed and neighbour cost-sharing disputes are handled civilly. Fence heights (0.8 m front / "
                    "sight triangle, 1.9 m side, 2.5 m rear) are regulated under the Zoning By-law and pool enclosures "
                    "separately. For non-pool fences, the City explicitly does not regulate fence materials, barbed "
                    "wire, or electric fencing voltage/signage."
                ),
            },
            "exemptions": {
                "exemption_status": "Yes",
                "exemption_wording": (
                    "City of Guelph does not regulate non-pool fence materials (no general barbed wire or electric "
                    "fence prohibition outside swimming pool enclosures). Height limits apply under the Zoning By-law, "
                    "and the City opted out of the Line Fences Act in 2017 (boundary cost-sharing is a civil matter)."
                ),
            },
            "details": {
                "has_fence_bylaw": "Yes",
                "applies_all_lands": "Yes",
                "replaces_lfa": "Yes",
                "security_fencing_exemption": "Yes",
                "electrified_fencing_exemption": "Yes",
                "barbed_wire_rules": (
                    "Not regulated for non-pool fences (City explicitly does not regulate non-pool fence materials); "
                    "prohibited on swimming pool enclosures."
                ),
                "electric_fence_voltage_spec": (
                    "Not regulated for non-pool fences (no maximum voltage specified; prohibited on pool enclosures)."
                ),
                "electric_fence_signage_req": "None specified.",
                "fence_notes": (
                    "City of Guelph opted out of the Line Fences Act in 2017 (COW-CS-2017.1); no fence viewers are "
                    "appointed and neighbour cost-sharing disputes are handled civilly. Fence heights (0.8 m front / "
                    "sight triangle, 1.9 m side, 2.5 m rear) are regulated under the Zoning By-law and pool enclosures "
                    "separately. For non-pool fences, the City explicitly does not regulate fence materials, barbed "
                    "wire, or electric fencing voltage/signage."
                ),
            },
        },
        {
            "lookup_key": "Guelph/Eramosa, Tp",
            "category": "FENCES",
            "bylaws": {
                "bylaw_name": "By-law Number 47/2023 (Fence By-law)",
                "bylaw_link": "https://www.get.on.ca/uploads/userfiles/files/By-laws/2023/047-2023%20-%20Fencing%20by-law.pdf",
                "date_enacted": "2023-10-02",
                "date_last_updated": TODAY_STR,
                "other_notes": (
                    "By-law 47/2023 (passed Oct 2, 2023) applies township-wide (s. 2.1), opts out of the Line Fences "
                    "Act except s. 20 (s. 5.1), and sets 50% Basic/Actual Cost division fence rules (s. 9.4). "
                    "Section 4.2 includes a 'Notwithstanding' override protecting any Farm Fence in keeping with a "
                    "Normal Farm Practice. However, s. 6.6 still prohibits barbed wire below 1.8 m (6 ft) even on "
                    "Agricultural land ($500 fine), and s. 6.7 still restricts Agricultural livestock electric fences "
                    "to max 12 volts with warning signs every 12.0 m / 39 ft ($500 fine), creating direct conflict "
                    "with livestock fencing practices and CSA/UL energizers unless s. 4.2 is expressly applied."
                ),
            },
            "exemptions": {
                "exemption_status": "Conditional",
                "exemption_wording": (
                    "Drafting conflict: Section 4.2 states 'Notwithstanding the other provisions of this By-law, "
                    "nothing shall prevent the construction and maintenance of a Farm Fence in keeping with a Normal "
                    "Farm Practice.' Yet Sections 6.6 and 6.7 remain in force with $500 set fines (Schedule C #18–19), "
                    "restricting agricultural barbed wire to ≥1.8 m (6 ft) height and restricting agricultural "
                    "livestock electric fences to ≤12 volts with warning signs every ≤12.0 m (39 ft)."
                ),
            },
            "details": {
                "has_fence_bylaw": "Yes",
                "applies_all_lands": "Yes",
                "replaces_lfa": "Yes",
                "security_fencing_exemption": "Conditional",
                "electrified_fencing_exemption": "Conditional",
                "equal_apportionment": "Yes",
                "apportionment_bylaw": "By-law 47/2023 s. 9 (50% Basic/Actual Cost)",
                "barbed_wire_rules": (
                    "Drafting conflict: s. 6.6 restricts Ag/Ind barbed wire to ≥1.8 m (6 ft) height ($500 fine, "
                    "Sched. C #18), conflicting with s. 4.2 Farm Fence Normal Farm Practice override."
                ),
                "electric_fence_voltage_spec": (
                    "Drafting conflict: s. 6.7(c) caps Ag livestock electric fences at max 12 volts ($500 fine, "
                    "Sched. C #19), conflicting with s. 4.2 NFP override & CSA/UL energizers."
                ),
                "electric_fence_signage_req": (
                    "s. 6.7(e) requires warning signs at ≤12.0 m (39 ft) intervals along the fence "
                    "($500 fine unless overridden by s. 4.2 NFP clause)."
                ),
                "fence_notes": (
                    "By-law 47/2023 (passed Oct 2, 2023) applies township-wide (s. 2.1), opts out of the Line Fences "
                    "Act except s. 20 (s. 5.1), and sets 50% Basic/Actual Cost division fence rules (s. 9.4). "
                    "Section 4.2 includes a 'Notwithstanding' override protecting any Farm Fence in keeping with a "
                    "Normal Farm Practice. However, s. 6.6 still prohibits barbed wire below 1.8 m (6 ft) even on "
                    "Agricultural land ($500 fine), and s. 6.7 still restricts Agricultural livestock electric fences "
                    "to max 12 volts with warning signs every 12.0 m / 39 ft ($500 fine), creating direct conflict "
                    "with livestock fencing practices and CSA/UL energizers unless s. 4.2 is expressly applied."
                ),
            },
        },
        {
            "lookup_key": "Mapleton, Tp",
            "category": "FENCES",
            "bylaws": {
                "bylaw_name": "By-law 2024-021 (Fence By-law)",
                "bylaw_link": "https://media-003-ca.cdn.govstack.com/mapleton-ca/media/2hgftbef/by-law-2024-021-regulate-fences-1.pdf",
                "date_enacted": "2024-04-30",
                "date_last_updated": TODAY_STR,
                "other_notes": (
                    "By-law 2024-021 (passed April 30, 2024; scanned pp. 4–5 visually verified) regulates fences "
                    "and pool enclosures across Mapleton and does not opt out of the Line Fences Act. Farm fences are "
                    "exempt from height limits (Table A Note 3) and barbed wire is permitted on agricultural property "
                    "for livestock containment (s. 4.2(a)). Section 4.1 restricts electric fences on agricultural "
                    "livestock property to not more than 12 volts (s. 4.1(a)) with legible warning signage at public "
                    "highway / public-access intersections (s. 4.1(c))."
                ),
            },
            "exemptions": {
                "exemption_status": "Conditional",
                "exemption_wording": (
                    "By-law 2024-021 (visually verified scanned pp. 4–5): Table A Note 3 exempts farm fences from "
                    "height limits and s. 4.2(a) permits barbed wire on agricultural property for livestock containment. "
                    "However, s. 4.1 restricts agricultural electric fences to livestock use carrying not more than "
                    "12 volts with visible warning signage at public highway / public-access intersections "
                    "(conditional/restrictive for modern CSA pulsed livestock energizers)."
                ),
            },
            "details": {
                "has_fence_bylaw": "Yes",
                "applies_all_lands": "Yes",
                "replaces_lfa": "No",
                "security_fencing_exemption": "Yes",
                "electrified_fencing_exemption": "Conditional",
                "equal_apportionment": "No",
                "barbed_wire_rules": (
                    "Permitted on agricultural property to contain livestock (no min height; s. 4.2(a)); farm fences "
                    "exempt from height table (Table A Note 3). Commercial/industrial requires ≥2.4 m angled 45°."
                ),
                "electric_fence_voltage_spec": (
                    "Max 12 volts (s. 4.1(a)) on agricultural livestock property — conflicts with CSA/UL "
                    "pulsed agricultural energizers (3,000–10,000 V)."
                ),
                "electric_fence_signage_req": (
                    "Clearly visible and legible warning sign required at fence-line intersections adjacent "
                    "to public highways or public-access areas (s. 4.1(c))."
                ),
                "fence_notes": (
                    "By-law 2024-021 (passed April 30, 2024; scanned pp. 4–5 visually verified) regulates fences "
                    "and pool enclosures across Mapleton and does not opt out of the Line Fences Act. Farm fences are "
                    "exempt from height limits (Table A Note 3) and barbed wire is permitted on agricultural property "
                    "for livestock containment (s. 4.2(a)). Section 4.1 restricts electric fences on agricultural "
                    "livestock property to not more than 12 volts (s. 4.1(a)) with legible warning signage at public "
                    "highway / public-access intersections (s. 4.1(c))."
                ),
            },
        },
        {
            "lookup_key": "Minto, Tp",
            "category": "FENCES",
            "bylaws": {
                "bylaw_name": "Rural Fence By-law 00-58",
                "bylaw_name_2": "Urban Fence By-law 00-59",
                "bylaw_link": "https://minto.nyc3.cdn.digitaloceanspaces.com/By-Laws/Rural-Fence-By-Law.pdf",
                "bylaw_link_2": "https://minto.nyc3.cdn.digitaloceanspaces.com/By-Laws/Urban-Fence-By-Law.pdf",
                "date_enacted": "2000-09-12",
                "date_last_updated": TODAY_STR,
                "other_notes": (
                    "Town of Minto maintains separate Rural (00-58) and Urban (00-59) fence by-laws (both passed "
                    "Sept 12, 2000). Rural By-law 00-58 defines lawful agricultural fences including 5-strand barbed "
                    "wire (s. 2(a)), woven wire with top barbed wire (s. 2(b)), and high-tensile fences (s. 2(d)), "
                    "and retains the Line Fences Act with appointed fence viewers directed to equally apportion "
                    "sections and material/construction costs (s. 6–7) plus a right-hand maintenance rule (s. 10). "
                    "Urban By-law 00-59 exempts farm fences in Agricultural zones from barbed wire (s. 7) and electric "
                    "fence prohibitions (s. 11–12) with no voltage cap or warning signage mandate."
                ),
            },
            "exemptions": {
                "exemption_status": "Yes",
                "exemption_wording": (
                    "Rural By-law 00-58 (passed Sept 12, 2000) expressly recognizes 5-strand barbed wire, woven wire "
                    "with barbed wire, and high-tensile agricultural fences as lawful fences (s. 2) and retains Line "
                    "Fences Act fence viewers (Part II s. 6–10). Urban By-law 00-59 exempts farm fences in Agricultural "
                    "zones from height, barbed wire (s. 7), and electric fence prohibitions (s. 11–12) with no voltage "
                    "cap or signage restriction."
                ),
            },
            "details": {
                "has_fence_bylaw": "Yes",
                "applies_all_lands": "Yes",
                "replaces_lfa": "No",
                "security_fencing_exemption": "Yes",
                "electrified_fencing_exemption": "Yes",
                "equal_apportionment": "Yes",
                "apportionment_bylaw": "Rural By-law 00-58 Part II s. 7",
                "barbed_wire_rules": (
                    "Explicitly recognized as a lawful rural fence (By-law 00-58 s. 2(a): ≥5 taut wires, ≥4 ft / "
                    "1.22 m height, bottom wire ≤10\"); permitted on farm fences under Urban By-law 00-59 s. 7."
                ),
                "electric_fence_voltage_spec": (
                    "No voltage cap (Urban By-law 00-59 s. 12 exempts farm fences in Agricultural zones; "
                    "Rural By-law 00-58 imposes no electric fence voltage limit)."
                ),
                "electric_fence_signage_req": "None specified.",
                "fence_notes": (
                    "Town of Minto maintains separate Rural (00-58) and Urban (00-59) fence by-laws (both passed "
                    "Sept 12, 2000). Rural By-law 00-58 defines lawful agricultural fences including 5-strand barbed "
                    "wire (s. 2(a)), woven wire with top barbed wire (s. 2(b)), and high-tensile fences (s. 2(d)), "
                    "and retains the Line Fences Act with appointed fence viewers directed to equally apportion "
                    "sections and material/construction costs (s. 6–7) plus a right-hand maintenance rule (s. 10). "
                    "Urban By-law 00-59 exempts farm fences in Agricultural zones from barbed wire (s. 7) and electric "
                    "fence prohibitions (s. 11–12) with no voltage cap or warning signage mandate."
                ),
            },
        },
        {
            "lookup_key": "Puslinch, Tp",
            "category": "FENCES",
            "bylaws": {
                "date_last_updated": TODAY_STR,
            },
            "exemptions": {},
            "details": {
                "barbed_wire_rules": "No general fence by-law (pool enclosures only; not regulated).",
                "electric_fence_voltage_spec": "No general fence by-law (no voltage cap).",
                "electric_fence_signage_req": "No general fence by-law (none required).",
            },
        },
        {
            "lookup_key": "Wellington, Co",
            "category": "FENCES",
            "bylaws": {
                "date_last_updated": TODAY_STR,
            },
            "exemptions": {},
            "details": {
                "barbed_wire_rules": "N/A — lower-tier municipal jurisdiction.",
                "electric_fence_voltage_spec": "N/A — lower-tier municipal jurisdiction.",
                "electric_fence_signage_req": "N/A — lower-tier municipal jurisdiction.",
            },
        },
        {
            "lookup_key": "Wellington North, Tp",
            "category": "FENCES",
            "bylaws": {
                "date_last_updated": TODAY_STR,
                "other_notes": (
                    "By-law 078-21 (passed Aug 9, 2021) opts Wellington North out of the Line Fences Act; no "
                    "municipal fence-viewer process or cost-sharing by-law exists (neighbours must resolve boundary "
                    "disputes privately). Aside from pool enclosure rules, Wellington North has no general fence "
                    "by-law restricting barbed wire or electric fence voltage/signage."
                ),
            },
            "exemptions": {
                "exemption_status": "Yes",
                "exemption_wording": (
                    "By-law 078-21 (passed Aug 9, 2021) opts out of the Line Fences Act only; Wellington North has "
                    "no general fence by-law prohibiting or restricting agricultural barbed wire or electric fencing "
                    "(pool enclosures regulated separately)."
                ),
            },
            "details": {
                "has_fence_bylaw": "Yes",
                "applies_all_lands": "Yes",
                "replaces_lfa": "Yes",
                "security_fencing_exemption": "Yes",
                "electrified_fencing_exemption": "Yes",
                "equal_apportionment": "No",
                "barbed_wire_rules": (
                    "No general fence by-law (By-law 078-21 opts out of Line Fences Act only; pool enclosures "
                    "regulated separately)."
                ),
                "electric_fence_voltage_spec": "No general fence by-law (no voltage cap).",
                "electric_fence_signage_req": "No general fence by-law (none required).",
                "fence_notes": (
                    "By-law 078-21 (passed Aug 9, 2021) opts Wellington North out of the Line Fences Act; no "
                    "municipal fence-viewer process or cost-sharing by-law exists (neighbours must resolve boundary "
                    "disputes privately). Aside from pool enclosure rules, Wellington North has no general fence "
                    "by-law restricting barbed wire or electric fence voltage/signage."
                ),
            },
        },
    ]


def build_site_alt_updates() -> list[dict[str, Any]]:
    """Primary-source verified Site Alteration upgrades for Puslinch, Centre Wellington, and Innisfil."""
    return [
        {
            "lookup_key": "Puslinch, Tp",
            "category": "SITE_ALT",
            "bylaws": {
                "date_last_updated": TODAY_STR,
                "other_notes": (
                    "By-law No. 2023-057 (consolidated Oct 7, 2026; 31-page consolidated PDF verified): "
                    "Classified as Conditional (Discretionary Waiver Required). Automatic exemptions are limited "
                    "to statutory Drainage Act / Tile Drainage Act works (s. 4.1(a)(vii)), incidental agricultural "
                    "topsoil removal excluding sale/disposition (s. 4.1(a)(viii)), and a general cumulative "
                    "20 m³ (2-truckload) / 12-month cap (s. 4.1, p. 12 clause (ii), which also caps minor driveway "
                    "or parking-area grading/paving). Section 2.1(k) & (x) broadly define 'Fill' to capture Sod, "
                    "Compost (explicitly defined as including manure), and Aggregate (gravel), meaning normal farm "
                    "practices over 20 m³ (such as gravelling a farm laneway/driveyard or applying compost/manure) "
                    "require a discretionary s. 5.1 Normal Farm Practice Waiver.\n\n"
                    "Section 5.1 Normal Farm Practice Waiver summary (consolidated Oct 7, 2026): "
                    "(a) Available only where the Site Alteration is deemed a Normal Farm Practice to the "
                    "satisfaction of the Designated Official (disputes follow the OMAFA Farm Practices Conflict "
                    "Resolution Process); "
                    "(b) Application requires: (i) prescribed form; (ii) $0 municipal application fee, but Owner "
                    "pays 100% of third-party external review costs and recoveries if required by the Designated "
                    "Official; (iii) Qualified Person justification report proving Normal Farm Practice and volume "
                    "need; (iv) financial security in a form and amount determined under the Township User Fees "
                    "and Charges By-law; (v) Adverse Effect documentation; (vi) off-site Fill documentation "
                    "(volume, s. 3.8 / O. Reg. 406/19 compliance, lab sampling & evaluation, QA/QC program, source "
                    "site confirmation, and Beneficial Purpose proof); (vii) Schedule B Control Plan; "
                    "(viii) external agency approvals (Conservation Authority, Wellington Source Water Protection, "
                    "County of Wellington); (ix) approved haul route and road maintenance agreement under the "
                    "Township Road Activity By-law; and (x) approved work schedule prohibiting activity 7:00 p.m.–"
                    "7:00 a.m., during wind warnings, or in adverse weather/road conditions; "
                    "(c) Subject to staff review and comment period, unlisted conditions, and public posting on "
                    "the Township website — approval is discretionary and not guaranteed."
                ),
            },
            "exemptions": {
                "exemption_status": "Conditional",
                "exemption_wording": (
                    "Conditional (Discretionary Waiver Required — By-law 2023-057, consolidated Oct 7, 2026): "
                    "Automatic exemptions are restricted to Drainage Act / Tile Drainage Act works (s. 4.1(a)(vii)), "
                    "incidental topsoil removal excluding sale/disposition (s. 4.1(a)(viii)), and a general 20 m³ "
                    "(2-truckload) / 12-month cap (s. 4.1, p. 12 clause (ii), including minor driveway/parking "
                    "grading). Section 2.1(k) & (x) broadly define 'Fill' to include Sod, Compost (explicitly "
                    "defined as including manure), and Aggregate (gravel), meaning normal farm practices exceeding "
                    "20 m³—such as gravelling a farm laneway/driveyard or applying compost/manure—require a "
                    "discretionary s. 5.1 Normal Farm Practice Waiver. Although the municipal waiver application "
                    "fee is $0, approval is not guaranteed (subject to Designated Official satisfaction, staff "
                    "review with unlisted conditions, and Township website posting) and requires a Qualified Person "
                    "justification report, O. Reg. 406/19 lab soil sampling & QA/QC, Beneficial Purpose proof, "
                    "Schedule B Control Plan, external agency approvals (CA, Source Water Protection, County), "
                    "Haul Route & road maintenance agreement, financial security per the Township User Fees and "
                    "Charges By-law (s. 5.1(b)(iv)), work-hour (no 7 pm–7 am) & weather bans, and 100% owner-paid "
                    "third-party external review cost recovery."
                ),
            },
            "details": {
                "farm_exemption": "Conditional",
                "nfp_exemption_scope": "Waiver Required (Discretionary)",
                "fill_captures_ag_materials": "Sod + Compost/Manure + Aggregate",
                "fee_formula_notes": (
                    "By-law 2023-057 (consolidated Oct 7, 2026) s. 5.1(b)(ii): Normal Farm Practice Site "
                    "Alteration Waiver carries $0 municipal application fee, but approval is discretionary and "
                    "requires a Qualified Person justification report, O. Reg. 406/19 lab testing, financial "
                    "security per the User Fees and Charges By-law (s. 5.1(b)(iv)), haul route agreement, and "
                    "full third-party external review cost recovery."
                ),
                "exception_wording": (
                    "Automatic exemptions limited to s. 4.1(a)(vii) Drainage Act / Tile Drainage Act, s. 4.1(a)(viii) "
                    "incidental topsoil removal (excl. sale/disposition), and s. 4.1 (p. 12 clause (ii)) ≤20 m³ "
                    "(2 truckloads) in 12 months (including minor driveway/parking grading). Section 2.1(k) & (x) "
                    "define 'Fill' to capture Sod, Compost (explicitly including manure), and Aggregate (gravel), "
                    "capturing routine farm practices like laneway gravelling or compost/manure placement >20 m³. "
                    "Section 5.1 Normal Farm Practice Waiver is discretionary (no guaranteed approval) and requires "
                    "a formal application, Qualified Person justification report, O. Reg. 406/19 lab soil analysis, "
                    "Schedule B Control Plan, external agency approvals, Haul Route agreement, financial security "
                    "per the User Fees and Charges By-law (s. 5.1(b)(iv)), 7 pm–7 am/weather bans, and full "
                    "third-party external review cost recovery ($0 municipal application fee only)."
                ),
            },
        },
        {
            "lookup_key": "Center Wellington, Tp",
            "category": "SITE_ALT",
            "bylaws": {
                "date_last_updated": TODAY_STR,
            },
            "exemptions": {},
            "details": {
                "exception_wording": (
                    "By-law 2019-25 s. 2.2: This By-law does not apply to: (b)(vi) placing/dumping of fill, removal "
                    "of topsoil, or grade alteration undertaken as an incidental part of drain construction under the "
                    "Drainage Act or Tile Drainage Act; (c) removal of topsoil from agricultural lands incidental to "
                    "a normal agricultural practice including sod-farming, greenhouse operations, and nurseries for "
                    "horticultural products (excluding removal of topsoil for sale, exchange, or other disposition); "
                    "(e) construction of a building or structure pursuant to a valid building permit under the "
                    "Building Code Act, 1992 where the accompanying site plan confirms conformity with this By-law, "
                    "fill does not exceed 200 m³, and excavation/backfilling occurs within 10 m of the building; and "
                    "(f) lawn dressing, landscaping, driveway resurfacing, or flower beds/vegetable gardens where "
                    "grade increase ≤20 cm, no significant drainage impact, ≥0.6 m from lot lines, ≤10 m³ per "
                    "3-month period, and clean fill is used."
                ),
            },
        },
        {
            "lookup_key": "Innisfil, Tp",
            "category": "SITE_ALT",
            "bylaws": {
                "date_last_updated": TODAY_STR,
            },
            "exemptions": {
                "exemption_status": "Conditional",
            },
            "details": {
                "farm_exemption": "Conditional",
                "nfp_exemption_scope": "Waiver / NFPPB Determination Required",
            },
        },
    ]


def _ensure_sqlite_schema(conn: sqlite3.Connection) -> list[str]:
    cur = conn.cursor()
    existing = {r[1] for r in cur.execute("PRAGMA table_info(details_fences)").fetchall()}
    added = []
    for col, sq_type, _ in NEW_FENCE_COLUMNS:
        if col not in existing:
            cur.execute(f'ALTER TABLE details_fences ADD COLUMN "{col}" {sq_type}')
            added.append(col)
    conn.commit()
    return added


def _ensure_postgres_schema(pconn) -> None:
    pcur = pconn.cursor()
    for col, _, pg_type in NEW_FENCE_COLUMNS:
        pcur.execute(f'ALTER TABLE "details_fences" ADD COLUMN IF NOT EXISTS "{col}" {pg_type}')
    pconn.commit()
    pcur.close()


def _apply_updates(conn, specs: list[dict[str, Any]], is_pg: bool = False) -> int:
    """Apply updates with full audit logging to either SQLite or PostgreSQL."""
    ph = "%s" if is_pg else "?"
    cur = conn.cursor()
    ts = datetime.datetime.now().isoformat(timespec="seconds")
    total_fields = 0

    for spec in specs:
        lk = spec["lookup_key"]
        cat = spec["category"]
        detail_table = "details_fences" if cat == "FENCES" else "details_site_alt"

        cur.execute(
            f"""
            SELECT b.id, m.name
            FROM bylaws b
            JOIN municipalities m ON m.id = b.municipality_id
            WHERE m.lookup_key = {ph} AND b.category = {ph}
            """,
            (lk, cat),
        )
        row = cur.fetchone()
        if not row:
            raise RuntimeError(f"Record not found for lookup_key={lk!r}, category={cat!r}")
        bylaw_id, muni_name = row[0], row[1]

        def _update_table(table: str, key_col: str, key_val: int, updates: dict[str, Any]):
            nonlocal total_fields
            if not updates:
                return
            cur.execute(f'SELECT id FROM "{table}" WHERE "{key_col}" = {ph}', (key_val,))
            trow = cur.fetchone()
            if not trow:
                cur.execute(f'INSERT INTO "{table}" ("{key_col}") VALUES ({ph})', (key_val,))
                cur.execute(f'SELECT id FROM "{table}" WHERE "{key_col}" = {ph}', (key_val,))
                trow = cur.fetchone()
            rec_id = trow[0]

            for field, new_val in updates.items():
                cur.execute(f'SELECT "{field}" FROM "{table}" WHERE id = {ph}', (rec_id,))
                old_val = cur.fetchone()[0]
                if old_val == new_val:
                    continue
                cur.execute(
                    f'UPDATE "{table}" SET "{field}" = {ph} WHERE id = {ph}',
                    (new_val, rec_id),
                )
                cur.execute(
                    f"""
                    INSERT INTO audit_log (timestamp, user_name, table_name, record_id, field_name, old_value, new_value)
                    VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})
                    """,
                    (
                        ts,
                        AUDIT_USER,
                        table,
                        rec_id,
                        field,
                        str(old_val) if old_val is not None else None,
                        str(new_val) if new_val is not None else None,
                    ),
                )
                total_fields += 1

        _update_table("bylaws", "id", bylaw_id, spec.get("bylaws", {}))
        _update_table("bylaw_exemptions", "bylaw_id", bylaw_id, spec.get("exemptions", {}))
        _update_table(detail_table, "bylaw_id", bylaw_id, spec.get("details", {}))
        print(f"  [{'PG' if is_pg else 'SQLite'}] Updated {cat:8s} | {muni_name} (bylaw_id={bylaw_id})")

    conn.commit()
    cur.close()
    return total_fields


def _get_cloud_url() -> str:
    from db_utils import DEFAULT_NEON_URL

    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        secrets_path = os.path.join(HERE, ".streamlit", "secrets.toml")
        if os.path.exists(secrets_path):
            try:
                import tomllib

                with open(secrets_path, "rb") as fh:
                    url = str(tomllib.load(fh).get("DATABASE_URL", "")).strip()
            except Exception:
                pass
    return url or DEFAULT_NEON_URL


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply WFA feedback schema & primary-source bylaw upgrades")
    parser.add_argument("--cloud", action="store_true", help="Also apply schema + updates to Neon PostgreSQL")
    args = parser.parse_args()

    all_specs = build_fence_updates() + build_site_alt_updates()

    # 1. Local SQLite
    sconn = sqlite3.connect(LOCAL_DB)
    try:
        added = _ensure_sqlite_schema(sconn)
        print(f"[SQLite] Schema ensured (added columns: {added})")
        n_sq = _apply_updates(sconn, all_specs, is_pg=False)
        print(f"[SQLite] Complete: {n_sq} field(s) updated and logged to audit_log.")
    finally:
        sconn.close()

    # 2. Optional Cloud Neon PostgreSQL
    if args.cloud:
        import psycopg2

        pconn = psycopg2.connect(_get_cloud_url())
        try:
            _ensure_postgres_schema(pconn)
            print("[PG] Schema ensured on details_fences.")
            n_pg = _apply_updates(pconn, all_specs, is_pg=True)
            print(f"[PG] Complete: {n_pg} field(s) updated and logged to audit_log.")
        except Exception:
            pconn.rollback()
            raise
        finally:
            pconn.close()


if __name__ == "__main__":
    main()
