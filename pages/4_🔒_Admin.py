"""
4_🔒_Admin.py — Password-protected admin page for editing bylaw records.

Features:
• Password gate (SHA-256 hash comparison)
• Municipality selector with search
• Per-category edit forms with all fields
• Save with audit trail
• Change history viewer
• Bulk CSV import
"""

import os, sys, hashlib, datetime, secrets, smtplib, sqlite3
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

# ── Path resolution ──
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

import streamlit as st
import pandas as pd
from db_utils import (
    get_connection, get_municipalities, get_bylaws, get_bylaws_with_details,
    get_contacts, get_audit_log, update_record, resolve_yes_no, resolve_welfare_codes,
)
from shared_config import ADMIN_PASSWORD_HASH, BYLAW_CATEGORIES
from bldg_fees_calc import compute_benchmarks
from site_alt_fees_calc import compute_site_alt_benchmarks

# ── Page config ──
st.set_page_config(page_title="Admin — Municipal Bylaw Database", page_icon="🔒", layout="wide")

DB_PATH = os.path.join(HERE, "bylaws.db")

ADMIN_EMAIL = "ben.lefort@ofa.on.ca"

# ═══════════════════════════════════════════════════════════════
# Password management helpers
# ═══════════════════════════════════════════════════════════════

def _ensure_admin_settings_table():
    """Create admin_settings table if it doesn't exist."""
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS admin_settings (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)
    conn.commit()


def _get_db_password_hash():
    """Get stored password hash from DB, or None if not set."""
    try:
        _ensure_admin_settings_table()
        conn = get_connection()
        row = conn.execute(
            "SELECT value FROM admin_settings WHERE key = 'password_hash'"
        ).fetchone()
        return row["value"] if row else None
    except Exception:
        return None


def _set_db_password_hash(new_hash):
    """Store a new password hash in the DB."""
    _ensure_admin_settings_table()
    conn = get_connection()
    conn.execute("""
        INSERT INTO admin_settings (key, value) VALUES ('password_hash', %s)
        ON CONFLICT(key) DO UPDATE SET value = excluded.value
    """, (new_hash,))
    conn.commit()


def _verify_password(password):
    """Check password against config hash OR DB hash (either works)."""
    pw_hash = hashlib.sha256(password.encode()).hexdigest()
    # Always accept the master config password
    if pw_hash == ADMIN_PASSWORD_HASH:
        return True
    # Also accept DB-stored password if one exists
    db_hash = _get_db_password_hash()
    if db_hash and pw_hash == db_hash:
        return True
    return False


def _send_reset_email(new_password):
    """Send password reset email via SMTP. Returns (success, message)."""
    try:
        smtp_cfg = st.secrets.get("smtp", None)
        if not smtp_cfg:
            return False, "SMTP not configured. Add [smtp] section to .streamlit/secrets.toml"

        server_host  = smtp_cfg["server"]
        server_port  = int(smtp_cfg.get("port", 587))
        username     = smtp_cfg["username"]
        app_password = smtp_cfg["password"]

        msg = MIMEMultipart()
        msg["From"]    = username
        msg["To"]      = ADMIN_EMAIL
        msg["Subject"] = "Municipal Bylaw Database — Password Reset"

        body = f"""Hello,

A password reset was requested for the Municipal Bylaw Database Admin panel.

Your new temporary password is:

    {new_password}

Please log in and consider changing this password through the Admin panel.

If you did not request this reset, you can ignore this email — the previous password has been replaced.

— Municipal Bylaw Database System
"""
        msg.attach(MIMEText(body, "plain"))

        with smtplib.SMTP(server_host, server_port) as server:
            server.starttls()
            server.login(username, app_password)
            server.sendmail(username, ADMIN_EMAIL, msg.as_string())

        return True, f"New password sent to **{ADMIN_EMAIL}**"

    except Exception as e:
        return False, f"Failed to send email: {e}"


# ═══════════════════════════════════════════════════════════════
# Password gate
# ═══════════════════════════════════════════════════════════════

def check_password():
    """Password gate — returns True if authenticated."""
    if "admin_authenticated" not in st.session_state:
        st.session_state.admin_authenticated = False

    if st.session_state.admin_authenticated:
        return True

    st.title("🔒 Admin Login")
    st.markdown("Enter the admin password to access editing features.")

    password = st.text_input("Password", type="password", key="admin_password_input")
    if st.button("Login", key="admin_login_btn"):
        if _verify_password(password):
            st.session_state.admin_authenticated = True
            st.rerun()
        else:
            st.error("Incorrect password.")

    # ── Forgot Password ──
    st.markdown("---")
    with st.expander("🔑 Forgot Password?"):
        st.markdown(
            "Click below to reset the admin password back to the default."
        )
        if st.button("Reset to Default Password", type="primary"):
            # Clear DB override so config hash (ofa2026) works again
            try:
                _ensure_admin_settings_table()
                conn_reset = get_connection()
                conn_reset.execute("DELETE FROM admin_settings WHERE key = 'password_hash'")
                conn_reset.commit()
            except Exception:
                pass
            st.success("✅ Password has been reset to the default.")
            st.info(f"Please contact **{ADMIN_EMAIL}** for the default password.")

    return False


if not check_password():
    st.stop()

# ═══════════════════════════════════════════════════════════════
# Authenticated — show admin interface
# ═══════════════════════════════════════════════════════════════
conn = get_connection()

st.sidebar.title("🔒 Admin Panel")

# Logout button
if st.sidebar.button("🚪 Logout"):
    st.session_state.admin_authenticated = False
    st.rerun()

# ── Mode selector ──
admin_mode = st.sidebar.radio(
    "Mode",
    ["✏️ Edit Municipality", "📬 County Federation Digests", "📜 Change History", "📤 Bulk Import"],
    index=0,
)

st.sidebar.markdown("---")
st.sidebar.caption("🔧 **System Maintenance**")
if st.sidebar.button("🔄 Sync Edits to Maps"):
    with st.spinner("Rebuilding map files from database... This may take a minute."):
        import subprocess
        try:
            # Call the build script
            subprocess.run([sys.executable, "build_maps_v2_rollup_metadata.py"], 
                           cwd=HERE, capture_output=True, text=True, check=True)
            st.cache_data.clear()
            st.sidebar.success("✅ Maps rebuilt and live cache cleared! Refresh or open the map pages to see changes.")
        except subprocess.CalledProcessError as e:
            st.sidebar.error("❌ Map build failed.")
            st.sidebar.code(e.stderr, language="text")

# ═══════════════════════════════════════════════════════════════
# MODE: Edit Municipality
# ═══════════════════════════════════════════════════════════════
if admin_mode == "✏️ Edit Municipality":
    st.title("✏️ Edit Municipality")

    # Municipality selector
    munis = get_municipalities(conn)
    muni_names = sorted(munis["name"].tolist())
    selected_name = st.selectbox("Select Municipality", muni_names, key="edit_muni_select")

    muni_row = conn.execute(
        "SELECT * FROM municipalities WHERE name = %s", (selected_name,)
    ).fetchone()

    if not muni_row:
        st.error("Municipality not found.")
        st.stop()

    muni_id = muni_row["id"]
    st.caption(f"ID: {muni_id} · {muni_row['municipal_status']} · {muni_row['geographic_area']} · Zone {muni_row['zone']}")

    # ── Municipality info tab ──
    tab_names = ["📍 Municipality Info"] + [f"{cat_label}" for _, cat_label in BYLAW_CATEGORIES]
    tabs = st.tabs(tab_names)

    # --- Tab 0: Municipality Info ---
    with tabs[0]:
        st.subheader("📍 Municipality Information")
        with st.form("muni_info_form"):
            col1, col2 = st.columns(2)
            with col1:
                new_name = st.text_input("Municipality Name", value=muni_row["name"] or "")
                new_status = st.selectbox(
                    "Municipal Status",
                    ["Lower Tier", "Upper Tier", "Single Tier"],
                    index=["Lower Tier", "Upper Tier", "Single Tier"].index(muni_row["municipal_status"]) if muni_row["municipal_status"] in ["Lower Tier", "Upper Tier", "Single Tier"] else 0,
                )
                new_area = st.text_input("Geographic Area", value=muni_row["geographic_area"] or "")
                new_zone = st.number_input("Zone", value=float(muni_row["zone"] or 0), step=1.0)
            with col2:
                new_website = st.text_input("Website", value=muni_row["website"] or "")
                new_bylaw_page = st.text_input("By-law Directory Link", value=muni_row["bylaw_page_link"] or "")
                new_contact = st.text_input("Contact Name", value=muni_row["contact_name"] or "")
                new_position = st.text_input("Contact Position", value=muni_row["contact_position"] or "")
                new_email = st.text_input("Clerk Email", value=muni_row["clerk_email"] or "")
                new_phone = st.text_input("Clerk Phone", value=muni_row["clerk_phone"] or "")

            if st.form_submit_button("💾 Save Municipality Info"):
                try:
                    fields = {
                        "name": new_name,
                        "municipal_status": new_status,
                        "geographic_area": new_area,
                        "zone": new_zone,
                        "website": new_website,
                        "bylaw_page_link": new_bylaw_page,
                        "contact_name": new_contact,
                        "contact_position": new_position,
                        "clerk_email": new_email,
                        "clerk_phone": new_phone,
                    }
                    for field, value in fields.items():
                        conn.execute(
                            f'UPDATE municipalities SET "{field}" = %s WHERE id = %s',
                            (value if value else None, muni_id)
                        )
                    conn.commit()
                    conn.commit()
                    st.cache_data.clear()
                    st.success(f"✅ Saved municipality info for {new_name}")
                    st.rerun()
                except Exception as e:
                    st.error(f"❌ Save failed: {e}")

    # --- Tabs 1-7: Bylaw categories ---
    EXEMPTION_OPTIONS = ["Yes", "Conditional", "Partial", "No", "NOT KNOWN", "N/A",
                         "No explicit exemption found", ""]

    for i, (cat_code, cat_label) in enumerate(BYLAW_CATEGORIES):
        with tabs[i + 1]:
            st.subheader(f"{cat_label}")

            bylaw_df, detail_df = get_bylaws_with_details(conn, muni_id, cat_code)

            if bylaw_df.empty:
                st.warning(f"No bylaw record found for {cat_label}.")
                continue

            brow = bylaw_df.iloc[0]
            bylaw_id = brow["id"]

            with st.form(f"bylaw_form_{cat_code}_{muni_id}"):
                col1, col2 = st.columns(2)

                with col1:
                    new_bylaw_name = st.text_input("Bylaw Name", value=brow["bylaw_name"] or "", key=f"bn_{cat_code}_{muni_id}")
                    new_bylaw_link = st.text_input("Bylaw Link", value=brow["bylaw_link"] or "", key=f"bl_{cat_code}_{muni_id}")
                    new_enacted = st.text_input("Date Enacted (YYYY-MM-DD)", value=brow["date_enacted"] or "", key=f"de_{cat_code}_{muni_id}")
                    new_expiry = st.text_input("Expiry Date (YYYY-MM-DD)", value=brow["expiry_date"] or "", key=f"ed_{cat_code}_{muni_id}")
                    new_expiry_notes = st.text_input("Expiry Notes", value=brow["expiry_notes"] or "", key=f"en_{cat_code}_{muni_id}")

                with col2:
                    # Exemption status
                    current_status = resolve_yes_no(brow["exemption_status"])
                    status_idx = len(EXEMPTION_OPTIONS) - 1
                    for _si, _so in enumerate(EXEMPTION_OPTIONS):
                        if _so.lower() == str(current_status or "").strip().lower():
                            status_idx = _si
                            break
                    new_exemption = st.selectbox(
                        "Farm Exemption Status", EXEMPTION_OPTIONS,
                        index=status_idx, key=f"es_{cat_code}_{muni_id}"
                    )
                    new_wording = st.text_area(
                        "Exemption Wording / Notes",
                        value=brow["exemption_wording"] or "",
                        height=120, key=f"ew_{cat_code}_{muni_id}"
                    )
                    new_other = st.text_area(
                        "Other Notes",
                        value=brow["other_notes"] or "",
                        height=80, key=f"on_{cat_code}_{muni_id}"
                    )

                    # Progress
                    progress_opts = ["", "COMPLETE", "COMPLETE - FARM FRIENDLY", "COMPLETE - NOTABLE CASE",
                                     "COMMUNICATION NEEDED", "AWAITING RESPONSE", "IN PROGRESS",
                                     "NO BY-LAW IN PLACE", "NOT STARTED"]
                    current_progress = brow["progress_label"] or ""
                    try:
                        prog_idx = progress_opts.index(current_progress)
                    except ValueError:
                        prog_idx = 0
                    new_progress = st.selectbox(
                        "Progress", progress_opts,
                        index=prog_idx, key=f"pr_{cat_code}_{muni_id}"
                    )

                # Category-specific fields
                st.markdown("---")
                st.markdown("**Category-Specific Details**")

                detail_updates = {}
                def _opt_idx(opts, raw_val):
                    if raw_val is None or str(raw_val).strip() == "":
                        return 0
                    s = str(raw_val).strip()
                    if s in opts:
                        return opts.index(s)
                    r = resolve_yes_no(s)
                    if r in opts:
                        return opts.index(r)
                    for idx, o in enumerate(opts):
                        if o.lower() == str(r).strip().lower():
                            return idx
                    return 0

                if cat_code == "DC" and not detail_df.empty:
                    drow = detail_df.iloc[0]
                    dc1, dc2 = st.columns(2)
                    with dc1:
                        detail_updates["has_dc"] = st.selectbox(
                            "Municipality Has DC?",
                            ["", "Yes", "No", "NOT KNOWN"],
                            index=["", "Yes", "No", "NOT KNOWN"].index(resolve_yes_no(drow["has_dc"])) if resolve_yes_no(drow["has_dc"]) in ["", "Yes", "No", "NOT KNOWN"] else 0,
                            key=f"hdc_{cat_code}_{muni_id}"
                        )
                    with dc2:
                        detail_updates["fees_bylaw_name"] = st.text_input(
                            "Fees/Charges Bylaw", value=drow["fees_bylaw_name"] or "", key=f"fbn_{cat_code}_{muni_id}")

                elif cat_code == "STORMWATER" and not detail_df.empty:
                    drow = detail_df.iloc[0]
                    detail_updates["charge_type"] = st.text_input(
                        "Charge Type", value=drow["charge_type"] or "", key=f"ct_{cat_code}_{muni_id}")
                    detail_updates["fee_calculation"] = st.text_area(
                        "Fee Calculation", value=drow["fee_calculation"] or "", height=80, key=f"fc_{cat_code}_{muni_id}")

                elif cat_code == "SITE_ALT" and not detail_df.empty:
                    drow = detail_df.iloc[0]
                    sa1, sa2 = st.columns(2)
                    _fe_opts = ["", "Yes", "No", "NOT KNOWN"]
                    _sa_fe_opts = ["", "Yes", "Conditional", "Partial", "No", "NOT KNOWN"]
                    _nfp_opts = [
                        "",
                        "Full NFP / Fill & Grading",
                        "Waiver Required (Discretionary)",
                        "Waiver / NFPPB Determination Required",
                        "Statutory Topsoil & Drainage Only",
                        "Topsoil Removal Only",
                        "Drainage Only",
                        "No NFP Exemption",
                    ]
                    _fill_ag_opts = [
                        "",
                        "None Flagged",
                        "Sod",
                        "Compost or Manure",
                        "Sod + Compost/Manure",
                        "Sod + Compost/Manure + Aggregate",
                    ]
                    with sa1:
                        _fe_val = resolve_yes_no(drow["farm_exemption"])
                        _fe_idx = _sa_fe_opts.index(_fe_val) if _fe_val in _sa_fe_opts else 0
                        detail_updates["farm_exemption"] = st.selectbox(
                            "Farm Exemption", _sa_fe_opts,
                            index=_fe_idx, key=f"sfe_{cat_code}_{muni_id}")
                        _sp_val = resolve_yes_no(drow["special_provision"])
                        _sp_idx = _fe_opts.index(_sp_val) if _sp_val in _fe_opts else 0
                        detail_updates["special_provision"] = st.selectbox(
                            "Special Provision for Farm Land?", _fe_opts,
                            index=_sp_idx, key=f"sp_{cat_code}_{muni_id}")
                        _nfp_cur = str(drow.get("nfp_exemption_scope") or "").strip()
                        detail_updates["nfp_exemption_scope"] = st.selectbox(
                            "NFP Exemption Scope", _nfp_opts,
                            index=_nfp_opts.index(_nfp_cur) if _nfp_cur in _nfp_opts else 0,
                            key=f"snfp_{cat_code}_{muni_id}")
                        _drn_val = resolve_yes_no(drow.get("drainage_act_exempt"))
                        detail_updates["drainage_act_exempt"] = st.selectbox(
                            "Drainage Act / Tile Drainage Act Exempt?", _fe_opts,
                            index=_fe_opts.index(_drn_val) if _drn_val in _fe_opts else 0,
                            key=f"sdrn_{cat_code}_{muni_id}")
                        _reg_val = resolve_yes_no(drow.get("excess_soil_reg_406_19"))
                        detail_updates["excess_soil_reg_406_19"] = st.selectbox(
                            "References O. Reg. 406/19 (Excess Soil)?", _fe_opts,
                            index=_fe_opts.index(_reg_val) if _reg_val in _fe_opts else 0,
                            key=f"sreg_{cat_code}_{muni_id}")
                        _fag_cur = str(drow.get("fill_captures_ag_materials") or "").strip()
                        detail_updates["fill_captures_ag_materials"] = st.selectbox(
                            "Fill Definition Captures Ag Materials?", _fill_ag_opts,
                            index=_fill_ag_opts.index(_fag_cur) if _fag_cur in _fill_ag_opts else 0,
                            key=f"sfag_{cat_code}_{muni_id}")
                    with sa2:
                        detail_updates["guidelines_wording"] = st.text_area(
                            "Guidelines Wording", value=drow["guidelines_wording"] or "", height=110, key=f"gw_{cat_code}_{muni_id}")
                        detail_updates["exception_wording"] = st.text_area(
                            "Exception Wording", value=drow["exception_wording"] or "", height=140, key=f"exw_{cat_code}_{muni_id}")

                    st.markdown("##### 💰 Excess Soil & Site Alteration Permit Fees")
                    def _sa_num_str(v):
                        return "" if (v is None or (isinstance(v, float) and pd.isna(v))) else str(v)
                    def _sa_opt_float(s):
                        s = str(s or "").strip().replace("$", "").replace(",", "")
                        if not s:
                            return None
                        try:
                            return float(s)
                        except ValueError:
                            return None
                    _sa_fvs_opts = [
                        "",
                        "Verified",
                        "Verified (Ag Exempt - $0)",
                        "Verified (Ag Tier)",
                        "Verified (Scanned PDF)",
                        "Not Published Online",
                        "Pending",
                        "N/A (No Bylaw)",
                    ]
                    _sa_ag_fee_opts = [
                        "",
                        "Exempt ($0)",
                        "Exempt up to Volume Cap",
                        "Waiver Available ($0 App Fee)",
                        "Reduced Farm Tier",
                        "Standard Commercial Rate",
                        "No Bylaw",
                        "Pending",
                    ]
                    _sa_ban_opts = ["", "Yes", "No", "Restricted", "Unknown"]
                    _sa_pm_opts = [
                        "",
                        "Tiered Volume + Per m³",
                        "Base + Per m³",
                        "Per m³ Only",
                        "Flat Fee",
                        "Base + Per Hectare",
                        "Reduced Farm Flat Fee",
                        "Exempt ($0)",
                        "Waiver ($0 App Fee)",
                        "Cost Recovery Only",
                        "Not Published",
                    ]
                    saf1, saf2 = st.columns(2)
                    with saf1:
                        detail_updates["fee_verification_status"] = st.selectbox(
                            "Fee Audit Status", _sa_fvs_opts,
                            index=_opt_idx(_sa_fvs_opts, drow.get("fee_verification_status")),
                            key=f"safvs_{muni_id}")
                        _sa_fy_in = st.text_input(
                            "Fee Year (e.g. 2026)",
                            value=_sa_num_str(drow.get("fee_year")).split(".")[0],
                            key=f"safy_{muni_id}")
                        detail_updates["fee_year"] = int(_sa_fy_in) if _sa_fy_in.strip().isdigit() else None
                        detail_updates["fees_bylaw_name"] = st.text_input(
                            "Fees / User Fee By-law Name",
                            value=str(drow.get("fees_bylaw_name") or ""),
                            key=f"safbn_{muni_id}")
                        detail_updates["fees_bylaw_link"] = st.text_input(
                            "Fees / User Fee By-law Link",
                            value=str(drow.get("fees_bylaw_link") or ""),
                            key=f"safbl_{muni_id}")
                        detail_updates["ag_import_fee_status"] = st.selectbox(
                            "Ag Clean-Topsoil Import Fee Status", _sa_ag_fee_opts,
                            index=_opt_idx(_sa_ag_fee_opts, drow.get("ag_import_fee_status")),
                            key=f"saags_{muni_id}")
                        detail_updates["ag_exempt_volume_cap_m3"] = _sa_opt_float(st.text_input(
                            "Ag Exempt Volume Cap (m³, blank if none/uncapped)",
                            value=_sa_num_str(drow.get("ag_exempt_volume_cap_m3")),
                            key=f"sacap_{muni_id}"))
                        detail_updates["out_of_muni_fill_ban"] = st.selectbox(
                            "Out-of-Municipality Fill Import Ban?", _sa_ban_opts,
                            index=_opt_idx(_sa_ban_opts, drow.get("out_of_muni_fill_ban")),
                            key=f"saban_{muni_id}")
                        detail_updates["fee_pricing_model"] = st.selectbox(
                            "Fee Pricing Model", _sa_pm_opts,
                            index=_opt_idx(_sa_pm_opts, drow.get("fee_pricing_model")),
                            key=f"sapm_{muni_id}")
                    with saf2:
                        detail_updates["base_fee_small"] = _sa_opt_float(st.text_input(
                            "Base Permit Fee — Small/Minor ($)",
                            value=_sa_num_str(drow.get("base_fee_small")),
                            key=f"sabsm_{muni_id}"))
                        detail_updates["base_fee_large"] = _sa_opt_float(st.text_input(
                            "Base Permit Fee — Large/Commercial ($)",
                            value=_sa_num_str(drow.get("base_fee_large")),
                            key=f"sablg_{muni_id}"))
                        detail_updates["per_m3_rate"] = _sa_opt_float(st.text_input(
                            "Volumetric Rate ($ per m³)",
                            value=_sa_num_str(drow.get("per_m3_rate")),
                            key=f"sam3_{muni_id}"))
                        detail_updates["security_deposit_terms"] = st.text_input(
                            "Security Deposit / Letter of Credit Terms",
                            value=str(drow.get("security_deposit_terms") or ""),
                            key=f"sasec_{muni_id}")
                        detail_updates["peer_review_recovery"] = st.text_input(
                            "Peer Review / Engineering Cost Recovery",
                            value=str(drow.get("peer_review_recovery") or ""),
                            key=f"sapeer_{muni_id}")
                        detail_updates["fee_calc_spec_json"] = st.text_area(
                            "Tiered Fee Formula JSON (optional)",
                            value=str(drow.get("fee_calc_spec_json") or ""),
                            height=75, key=f"sajs_{muni_id}")
                        detail_updates["fee_formula_notes"] = st.text_area(
                            "Verified Fee Formula Notes",
                            value=str(drow.get("fee_formula_notes") or ""),
                            height=95, key=f"safn_{muni_id}")
                    # Auto-compute standardized 500 / 5,000 / 15,000 m³ benchmarks on save
                    detail_updates.update(compute_site_alt_benchmarks(detail_updates))

                elif cat_code == "LGD" and not detail_df.empty:
                    drow = detail_df.iloc[0]
                    lgd1, lgd2 = st.columns(2)
                    yn_opts = ["", "Yes", "No", "NOT KNOWN"]
                    with lgd1:
                        detail_updates["has_lgd_definition"] = st.selectbox("Has LGD Definition?", yn_opts, index=_opt_idx(yn_opts, drow["has_lgd_definition"]), key=f"hld_{cat_code}_{muni_id}")
                        detail_updates["lgd_definition"] = st.text_area("LGD Definition", value=drow["lgd_definition"] or "", height=80, key=f"ldd_{cat_code}_{muni_id}")
                        detail_updates["has_herding_def"] = st.selectbox("Has Herding Dog Def?", yn_opts, index=_opt_idx(yn_opts, drow["has_herding_def"]), key=f"hhd_{cat_code}_{muni_id}")
                        detail_updates["herding_definition"] = st.text_area("Herding Dog Definition", value=drow["herding_definition"] or "", height=80, key=f"hdd_{cat_code}_{muni_id}")
                    with lgd2:
                        detail_updates["exempt_license_fees"] = st.selectbox("Exempt from License Fees?", yn_opts, index=_opt_idx(yn_opts, drow["exempt_license_fees"]), key=f"elf_{cat_code}_{muni_id}")
                        detail_updates["collar_tag_req"] = st.selectbox("Collar/Tag Required?", yn_opts, index=_opt_idx(yn_opts, drow["collar_tag_req"]), key=f"ctr_{cat_code}_{muni_id}")
                        detail_updates["barking_restrictions"] = st.selectbox("Barking Restrictions?", yn_opts, index=_opt_idx(yn_opts, drow["barking_restrictions"]), key=f"br_{cat_code}_{muni_id}")
                        detail_updates["exempt_barking"] = st.selectbox("Exempt from Barking?", yn_opts, index=_opt_idx(yn_opts, drow["exempt_barking"]), key=f"eb_{cat_code}_{muni_id}")
                        detail_updates["dog_limit"] = st.text_input("Dog Limit", value=drow["dog_limit"] or "", key=f"dl_{cat_code}_{muni_id}")

                elif cat_code == "TREES" and not detail_df.empty:
                    drow = detail_df.iloc[0]
                    detail_updates["farm_exemption"] = st.selectbox("Farm Exemption?", ["", "Yes", "No", "NOT KNOWN"], index=_opt_idx(["", "Yes", "No", "NOT KNOWN"], drow["farm_exemption"]), key=f"tfe_{cat_code}_{muni_id}")
                    detail_updates["bylaw_wording"] = st.text_area("Bylaw Wording", value=drow["bylaw_wording"] or "", height=80, key=f"tw_{cat_code}_{muni_id}")
                    detail_updates["farming_exception_wording"] = st.text_area("Farming Exception Wording", value=drow["farming_exception_wording"] or "", height=80, key=f"few_{cat_code}_{muni_id}")

                elif cat_code == "CHICKENS" and not detail_df.empty:
                    drow = detail_df.iloc[0]
                    ch1, ch2 = st.columns(2)
                    with ch1:
                        detail_updates["can_keep"] = st.selectbox("Can Keep Chickens?", ["", "Yes", "No", "NOT KNOWN", "No explicit exemption found"], index=_opt_idx(["", "Yes", "No", "NOT KNOWN", "No explicit exemption found"], drow["can_keep"]), key=f"ck_{cat_code}_{muni_id}")
                        detail_updates["definition"] = st.text_area("Definition", value=drow["definition"] or "", height=60, key=f"cd_{cat_code}_{muni_id}")
                        detail_updates["chicken_limit"] = st.text_input("Chicken Limit", value=drow["chicken_limit"] or "", key=f"cl_{cat_code}_{muni_id}")
                    with ch2:
                        detail_updates["roosters_allowed"] = st.selectbox("Roosters Allowed?", ["", "Yes", "No", "NOT KNOWN"], index=_opt_idx(["", "Yes", "No", "NOT KNOWN"], drow["roosters_allowed"]), key=f"ra_{cat_code}_{muni_id}")
                        detail_updates["licence_required"] = st.selectbox("Licence Required?", ["", "Yes", "No", "NOT KNOWN"], index=_opt_idx(["", "Yes", "No", "NOT KNOWN"], drow["licence_required"]), key=f"lr_{cat_code}_{muni_id}")
                        detail_updates["welfare_requirements"] = st.text_area("Welfare Requirements", value=drow["welfare_requirements"] or "" if isinstance(drow["welfare_requirements"], str) else "", height=60, key=f"wr_{cat_code}_{muni_id}")

                elif cat_code == "FENCES" and not detail_df.empty:
                    drow = detail_df.iloc[0]
                    def _ftxt(col_name):
                        v = drow.get(col_name)
                        return "" if (v is None or (isinstance(v, float) and pd.isna(v))) else str(v)
                    yn_opts = ["", "Yes", "No", "N/A"]
                    fence_ex_opts = ["", "Yes", "Conditional", "Partial", "No", "N/A"]
                    f1, f2 = st.columns(2)
                    with f1:
                        detail_updates["has_fence_bylaw"] = st.selectbox("Has Fence Bylaw?", yn_opts, index=_opt_idx(yn_opts, drow["has_fence_bylaw"]), key=f"hfb_{cat_code}_{muni_id}")
                        detail_updates["applies_all_lands"] = st.selectbox("Applies to All Lands?", yn_opts, index=_opt_idx(yn_opts, drow["applies_all_lands"]), key=f"aal_{cat_code}_{muni_id}")
                        detail_updates["replaces_lfa"] = st.selectbox("Replaces Line Fences Act?", yn_opts, index=_opt_idx(yn_opts, drow["replaces_lfa"]), key=f"rlf_{cat_code}_{muni_id}")
                        detail_updates["barbed_wire_rules"] = st.text_area("Barbed Wire Rules (Height & Use)", value=_ftxt("barbed_wire_rules"), height=75, key=f"bwr_{cat_code}_{muni_id}")
                    with f2:
                        detail_updates["security_fencing_exemption"] = st.selectbox("Barbed / Security Fencing Exemption?", fence_ex_opts, index=_opt_idx(fence_ex_opts, drow["security_fencing_exemption"]), key=f"sfe2_{cat_code}_{muni_id}")
                        detail_updates["electrified_fencing_exemption"] = st.selectbox("Electrified Fencing Exemption?", fence_ex_opts, index=_opt_idx(fence_ex_opts, drow["electrified_fencing_exemption"]), key=f"efe_{cat_code}_{muni_id}")
                        detail_updates["equal_apportionment"] = st.selectbox("Equal Apportionment?", yn_opts, index=_opt_idx(yn_opts, drow["equal_apportionment"]), key=f"ea_{cat_code}_{muni_id}")
                        detail_updates["electric_fence_voltage_spec"] = st.text_area("Electric Fence Voltage / Energizer Limit", value=_ftxt("electric_fence_voltage_spec"), height=75, key=f"efv_{cat_code}_{muni_id}")
                    detail_updates["electric_fence_signage_req"] = st.text_input("Electric Fence Awareness / Warning Signage", value=_ftxt("electric_fence_signage_req"), key=f"efs_{cat_code}_{muni_id}")
                    detail_updates["fence_notes"] = st.text_area("Fence Bylaw Provisions & Notes", value=_ftxt("fence_notes"), height=95, key=f"fn_{cat_code}_{muni_id}")

                elif cat_code == "BLDG_FEES" and not detail_df.empty:
                    drow = detail_df.iloc[0]
                    def _num_str(v):
                        return "" if (v is None or (isinstance(v, float) and pd.isna(v))) else str(v)
                    def _parse_opt_float(s):
                        s = str(s or "").strip().replace("$", "").replace(",", "")
                        if not s:
                            return None
                        try:
                            return float(s)
                        except ValueError:
                            return None
                    bf1, bf2 = st.columns(2)
                    _vs_opts = ["", "Verified", "Verified (Scanned PDF)", "Verified (County Shared)", "Urban - No Farm Tier", "Upper Tier - Local Jurisdiction", "Not Published Online", "Pending"]
                    _hft_opts = ["", "Yes", "No — Urban/ICI Rate", "N/A", "Not Verified"]
                    _obc_opts = ["", "Yes", "No", "N/A", "Unknown"]
                    with bf1:
                        detail_updates["verification_status"] = st.selectbox("Verification Status", _vs_opts, index=_opt_idx(_vs_opts, drow.get("verification_status")), key=f"bfvs_{muni_id}")
                        _fy_in = st.text_input("Fee Year (e.g. 2026)", value=_num_str(drow.get("fee_year")).split(".")[0], key=f"bffy_{muni_id}")
                        detail_updates["fee_year"] = int(_fy_in) if _fy_in.strip().isdigit() else None
                        detail_updates["doc_type"] = st.text_input("Document Type", value=str(drow.get("doc_type") or ""), key=f"bfdt_{muni_id}")
                        detail_updates["shared_authority"] = st.text_input("Building Authority (Municipal / County Shared)", value=str(drow.get("shared_authority") or ""), key=f"bfsa_{muni_id}")
                        detail_updates["has_farm_tier"] = st.selectbox("Has Dedicated Farm Tier?", _hft_opts, index=_opt_idx(_hft_opts, drow.get("has_farm_tier")), key=f"bfhft_{muni_id}")
                        detail_updates["pricing_model"] = st.text_input("Pricing Model", value=str(drow.get("pricing_model") or ""), key=f"bfpm_{muni_id}")
                        detail_updates["base_fee"] = _parse_opt_float(st.text_input("Base / Admin Fee ($)", value=_num_str(drow.get("base_fee")), key=f"bfbase_{muni_id}"))
                        detail_updates["min_fee"] = _parse_opt_float(st.text_input("Minimum Permit Floor ($)", value=_num_str(drow.get("min_fee")), key=f"bfmin_{muni_id}"))
                        detail_updates["rate_per_sqft_livestock"] = _parse_opt_float(st.text_input("Livestock Barn Rate ($/ft²)", value=_num_str(drow.get("rate_per_sqft_livestock")), key=f"bfrl_{muni_id}"))
                        detail_updates["rate_per_sqft_other_farm"] = _parse_opt_float(st.text_input("Equipment / Drive Shed Rate ($/ft²)", value=_num_str(drow.get("rate_per_sqft_other_farm")), key=f"bfro_{muni_id}"))
                    with bf2:
                        detail_updates["flat_fee"] = _parse_opt_float(st.text_input("Flat Fee ($ if applicable)", value=_num_str(drow.get("flat_fee")), key=f"bfflat_{muni_id}"))
                        detail_updates["value_rate_per_1000"] = _parse_opt_float(st.text_input("Valuation Rate ($ per $1,000 value)", value=_num_str(drow.get("value_rate_per_1000")), key=f"bfvr_{muni_id}"))
                        detail_updates["has_obc_group_g_split"] = st.selectbox("2024 OBC Group G Split?", _obc_opts, index=_opt_idx(_obc_opts, drow.get("has_obc_group_g_split")), key=f"bfobc_{muni_id}")
                        detail_updates["silo_grain_bin_fee"] = st.text_input("Silo / Grain Bin Fee", value=str(drow.get("silo_grain_bin_fee") or ""), key=f"bfsilo_{muni_id}")
                        detail_updates["manure_storage_fee"] = st.text_input("Manure Storage Fee", value=str(drow.get("manure_storage_fee") or ""), key=f"bfman_{muni_id}")
                        detail_updates["greenhouse_tarp_fee"] = st.text_input("Greenhouse / Tarp / Special Fee", value=str(drow.get("greenhouse_tarp_fee") or ""), key=f"bfgh_{muni_id}")
                        detail_updates["refundable_deposit"] = st.text_input("Refundable Deposit / Surcharges", value=str(drow.get("refundable_deposit") or ""), key=f"bfdep_{muni_id}")
                        detail_updates["calc_spec_json"] = st.text_area("Stepped Bracket JSON (optional)", value=str(drow.get("calc_spec_json") or ""), height=70, key=f"bfjs_{muni_id}")
                        detail_updates["formula_notes"] = st.text_area("Verified Formula Notes", value=str(drow.get("formula_notes") or ""), height=100, key=f"bffn_{muni_id}")
                    # Auto-compute standardized benchmarks on save
                    detail_updates.update(compute_benchmarks(detail_updates))

                # Submit button
                if st.form_submit_button(f"💾 Save {cat_label}"):
                    try:
                        # Save bylaw fields
                        bylaw_fields = {
                            "bylaw_name": new_bylaw_name or None,
                            "bylaw_link": new_bylaw_link or None,
                            "date_enacted": new_enacted or None,
                            "expiry_date": new_expiry or None,
                            "expiry_notes": new_expiry_notes or None,
                            "progress_label": new_progress or None,
                            "other_notes": new_other or None,
                        }
                        for field, value in bylaw_fields.items():
                            conn.execute(
                                f'UPDATE bylaws SET "{field}" = %s WHERE id = %s',
                                (value, int(bylaw_id))
                            )

                        # Save exemption
                        exemption_row = conn.execute(
                            "SELECT id FROM bylaw_exemptions WHERE bylaw_id = %s", (int(bylaw_id),)
                        ).fetchone()
                        if exemption_row:
                            ex_id = exemption_row["id"]
                            conn.execute(
                                "UPDATE bylaw_exemptions SET exemption_status = %s, exemption_wording = %s WHERE id = %s",
                                (new_exemption or None, new_wording or None, int(ex_id))
                            )

                        # Save category details
                        if detail_updates and not detail_df.empty:
                            detail_id = detail_df.iloc[0]["id"]
                            detail_table = {
                                "DC": "details_dc", "STORMWATER": "details_stormwater",
                                "SITE_ALT": "details_site_alt", "LGD": "details_lgd",
                                "TREES": "details_trees", "CHICKENS": "details_chickens",
                                "FENCES": "details_fences", "BLDG_FEES": "details_bldg_fees",
                            }[cat_code]
                            for field, value in detail_updates.items():
                                save_val = value if (value is not None and value != "") else None
                                conn.execute(
                                    f'UPDATE {detail_table} SET "{field}" = %s WHERE id = %s',
                                    (save_val, int(detail_id))
                                )

                        conn.commit()
                        conn.commit()
                        st.cache_data.clear()
                        st.success(f"✅ Saved {cat_label} for {selected_name}")
                        st.rerun()

                    except Exception as e:
                        import traceback
                        st.error(f"❌ Save failed: {e}")
                        st.code(traceback.format_exc(), language="text")


# ═══════════════════════════════════════════════════════════════
# MODE: County Federation Weekly Digests
# ═══════════════════════════════════════════════════════════════
elif admin_mode == "📬 County Federation Digests":
    from county_digest_admin_ui import render_county_digest_admin
    render_county_digest_admin(conn)


# ═══════════════════════════════════════════════════════════════
# MODE: Change History
# ═══════════════════════════════════════════════════════════════
elif admin_mode == "📜 Change History":
    st.title("📜 Change History")
    st.caption("Recent edits to the database, newest first.")

    limit = st.slider("Number of entries", 10, 200, 50)
    audit_df = get_audit_log(conn, limit)

    if audit_df.empty:
        st.info("No changes have been recorded yet.")
    else:
        display_df = audit_df[["timestamp", "user_name", "table_name", "record_id",
                                "field_name", "old_value", "new_value"]].copy()
        display_df.columns = ["Timestamp", "User", "Table", "Record ID",
                              "Field", "Old Value", "New Value"]
        st.dataframe(display_df, use_container_width=True, hide_index=True)

        # Export
        csv = display_df.to_csv(index=False).encode("utf-8")
        st.download_button("📥 Download Change History CSV", csv,
                          "change_history.csv", "text/csv")


# ═══════════════════════════════════════════════════════════════
# MODE: Bulk Import
# ═══════════════════════════════════════════════════════════════
elif admin_mode == "📤 Bulk Import":
    st.title("📤 Bulk CSV Import")
    st.markdown("""
    Upload a CSV to update multiple records at once. The CSV must have these columns:
    - **municipality_name** — must match an existing municipality
    - **category** — one of: DC, STORMWATER, SITE_ALT, LGD, TREES, CHICKENS, FENCES, BLDG_FEES
    - **field** — the field to update (e.g., `bylaw_name`, `exemption_status`, `expiry_date`)
    - **value** — the new value
    """)

    uploaded = st.file_uploader("Choose a CSV file", type=["csv"])
    if uploaded:
        import_df = pd.read_csv(uploaded)
        st.dataframe(import_df, use_container_width=True)

        required_cols = {"municipality_name", "category", "field", "value"}
        if not required_cols.issubset(set(import_df.columns)):
            st.error(f"CSV must have columns: {required_cols}")
        else:
            st.info(f"Ready to apply {len(import_df)} updates.")
            if st.button("🚀 Apply Import"):
                success = 0
                errors = []
                for _, row in import_df.iterrows():
                    # Find municipality
                    muni = conn.execute(
                        "SELECT id FROM municipalities WHERE name = %s",
                        (row["municipality_name"],)
                    ).fetchone()
                    if not muni:
                        errors.append(f"Municipality not found: {row['municipality_name']}")
                        continue

                    # Find bylaw
                    bylaw = conn.execute(
                        "SELECT id FROM bylaws WHERE municipality_id = %s AND category = %s",
                        (muni["id"], row["category"])
                    ).fetchone()
                    if not bylaw:
                        errors.append(f"Bylaw not found: {row['municipality_name']} / {row['category']}")
                        continue

                    # Determine target table
                    field = row["field"]
                    if field in ("exemption_status", "exemption_wording"):
                        ex = conn.execute(
                            "SELECT id FROM bylaw_exemptions WHERE bylaw_id = %s",
                            (bylaw["id"],)
                        ).fetchone()
                        if ex:
                            update_record(conn, "bylaw_exemptions", ex["id"], field, row["value"])
                            success += 1
                    elif field in ("bylaw_name", "bylaw_link", "date_enacted",
                                   "expiry_date", "expiry_notes", "other_notes", "progress_label"):
                        update_record(conn, "bylaws", bylaw["id"], field, row["value"])
                        success += 1
                    else:
                        errors.append(f"Unknown field: {field}")

                st.cache_data.clear()
                st.success(f"✅ Applied {success} updates successfully.")
                if errors:
                    st.warning(f"⚠️ {len(errors)} errors:")
                    for e in errors[:20]:
                        st.caption(e)

conn.close()
