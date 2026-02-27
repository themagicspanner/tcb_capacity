"""
TCB Capacity Calculator – EN 1993-1-8 & BS 5400-3
Tension Control Bolt design resistance calculator.

Supports:
  • EN 1993-1-8:2005 (Eurocode 3, Part 1-8) — Table 3.4
  • BS 5400-3:2000 (Steel Bridges) — Clause 14.5 / Table 14
"""

import math
import streamlit as st
import pandas as pd

# ---------------------------------------------------------------------------
# Bolt data tables
# ---------------------------------------------------------------------------

# Nominal diameter → (tensile stress area As mm², gross area A mm², hole dia d0 mm)
BOLT_DATA: dict[str, tuple[float, float, float]] = {
    "M16": (157.0, math.pi / 4 * 16**2, 18.0),
    "M20": (245.0, math.pi / 4 * 20**2, 22.0),
    "M22": (303.0, math.pi / 4 * 22**2, 24.0),
    "M24": (353.0, math.pi / 4 * 24**2, 26.0),
    "M27": (459.0, math.pi / 4 * 27**2, 30.0),
    "M30": (561.0, math.pi / 4 * 30**2, 33.0),
}

# EN 1993-1-8 — grade → (f_ub MPa, f_yb MPa, alpha_v when threads in shear plane)
EC3_GRADE_DATA: dict[str, tuple[float, float, float]] = {
    "8.8": (800.0, 640.0, 0.6),
    "10.9": (1000.0, 900.0, 0.5),
}

# BS 5400-3:2000 Table 14 — design strengths (N/mm²)
# grade → (ps shear, pbb bearing, pt tension, f_ub)
BS5400_GRADE_DATA: dict[str, tuple[float, float, float, float]] = {
    "8.8":  (375.0, 825.0, 450.0,  800.0),
    "10.9": (400.0, 900.0, 562.0, 1000.0),
}

# Plate steel grades → f_u MPa
PLATE_GRADES: dict[str, float] = {
    "S235  – f_u = 360 MPa": 360.0,
    "S275  – f_u = 430 MPa": 430.0,
    "S355  – f_u = 510 MPa": 510.0,
    "S420  – f_u = 550 MPa": 550.0,
    "S460  – f_u = 570 MPa": 570.0,
    "Custom": 0.0,
}

GAMMA_M2 = 1.25  # EN 1993-1-8 §2.2 Table 2.1

# ---------------------------------------------------------------------------
# EN 1993-1-8 calculation functions (Table 3.4)
# ---------------------------------------------------------------------------

def ec3_shear_resistance(
    f_ub: float,
    As: float,
    A: float,
    alpha_v: float,
    threads_in_shear_plane: bool,
    n_shear: int,
) -> dict:
    """Bolt shear design resistance per bolt (kN) — EN 1993-1-8 Table 3.4."""
    if threads_in_shear_plane:
        area = As
        av = alpha_v
    else:
        area = A
        av = 0.6  # always 0.6 when shank is in the shear plane

    F_v_Rd_single = av * f_ub * area / (GAMMA_M2 * 1e3)
    F_v_Rd = F_v_Rd_single * n_shear

    return {
        "alpha_v": av,
        "Area used (mm²)": round(area, 1),
        "F_v,Rd per plane (kN)": round(F_v_Rd_single, 2),
        "No. of shear planes": n_shear,
        "F_v,Rd (kN)": round(F_v_Rd, 2),
    }


def ec3_tension_resistance(f_ub: float, As: float) -> dict:
    """Bolt tension design resistance (kN) — EN 1993-1-8 Table 3.4."""
    F_t_Rd = 0.9 * f_ub * As / (GAMMA_M2 * 1e3)
    return {
        "F_t,Rd (kN)": round(F_t_Rd, 2),
    }


def ec3_bearing_resistance(
    f_ub: float,
    d: float,
    d0: float,
    t: float,
    f_u_plate: float,
    e1: float,
    p1: float,
    e2: float,
    p2: float,
    inner_bolt_parallel: bool,
    inner_bolt_perp: bool,
) -> dict:
    """Bearing design resistance (kN) — EN 1993-1-8 Table 3.4."""
    if inner_bolt_parallel:
        alpha_d = p1 / (3.0 * d0) - 1.0 / 4.0
    else:
        alpha_d = e1 / (3.0 * d0)

    alpha_b = min(alpha_d, f_ub / f_u_plate, 1.0)

    if inner_bolt_perp:
        k1_candidates = [1.4 * p2 / d0 - 1.7, 2.5]
    else:
        k1_candidates = [2.8 * e2 / d0 - 1.7, 2.5]

    k1 = min(k1_candidates)
    k1 = max(k1, 0.0)

    F_b_Rd = k1 * alpha_b * f_u_plate * d * t / (GAMMA_M2 * 1e3)

    return {
        "alpha_d": round(alpha_d, 4),
        "alpha_b": round(alpha_b, 4),
        "k1": round(k1, 4),
        "F_b,Rd (kN)": round(F_b_Rd, 2),
    }


def ec3_combined_check(F_v_Ed: float, F_v_Rd: float, F_t_Ed: float, F_t_Rd: float) -> dict:
    """Combined shear + tension interaction — EN 1993-1-8 Table 3.4."""
    ratio = F_v_Ed / F_v_Rd + F_t_Ed / (1.4 * F_t_Rd)
    utilisation = round(ratio, 4)
    status = "PASS ✅" if utilisation <= 1.0 else "FAIL ❌"
    return {
        "F_v,Ed / F_v,Rd": round(F_v_Ed / F_v_Rd, 4) if F_v_Rd else "-",
        "F_t,Ed / (1.4·F_t,Rd)": round(F_t_Ed / (1.4 * F_t_Rd), 4) if F_t_Rd else "-",
        "Combined ratio": utilisation,
        "Status": status,
    }


# ---------------------------------------------------------------------------
# BS 5400-3:2000 calculation functions (Cl. 14.5 / Table 14)
# ---------------------------------------------------------------------------

def bs5400_shear_resistance(ps: float, As: float, A: float, threads_in_shear_plane: bool, n_shear: int) -> dict:
    """
    Bolt shear capacity (kN) — BS 5400-3:2000 Cl. 14.5.2.

    When threads are in the shear plane the tensile stress area As is used;
    when the shank is in the shear plane the gross shank area A is used.
    The tabulated design shear stress ps already incorporates the material factor.
    """
    area = As if threads_in_shear_plane else A
    area_label = "As (stress area)" if threads_in_shear_plane else "A (gross area)"

    Ps_single = ps * area / 1e3  # kN per shear plane
    Ps = Ps_single * n_shear

    return {
        "Design shear stress ps (N/mm²)": ps,
        f"Area used – {area_label} (mm²)": round(area, 1),
        "Ps per shear plane (kN)": round(Ps_single, 2),
        "No. of shear planes": n_shear,
        "Ps (kN)": round(Ps, 2),
    }


def bs5400_tension_resistance(pt: float, As: float) -> dict:
    """
    Bolt tension capacity (kN) — BS 5400-3:2000 Cl. 14.5.2 / Table 14.

    Pt = pt × As  (pt already includes the material factor γm ≈ 1.6 for tension).
    """
    Pt = pt * As / 1e3
    return {
        "Design tension stress pt (N/mm²)": pt,
        "Tensile stress area As (mm²)": As,
        "Pt (kN)": round(Pt, 2),
    }


def bs5400_bearing_resistance(pbb: float, d: float, t: float) -> dict:
    """
    Bolt bearing capacity (kN) — BS 5400-3:2000 Cl. 14.5.2 / Table 14.

    Pbb = d × t × pbb

    Edge and end distances affect minimum-distance checks (Table 15), not the
    bearing formula directly.  The tabulated pbb already incorporates γm.
    """
    P_bb = pbb * d * t / 1e3
    return {
        "Design bearing stress pbb (N/mm²)": pbb,
        "Bolt diameter d (mm)": d,
        "Plate thickness t (mm)": t,
        "Pbb (kN)": round(P_bb, 2),
    }


def bs5400_combined_check(Fv: float, Ps: float, Ft: float, Pt: float) -> dict:
    """
    Combined shear + tension — BS 5400-3:2000 Cl. 14.5.2.

    Linear interaction: Fv/Ps + Ft/Pt ≤ 1.0
    """
    ratio = Fv / Ps + Ft / Pt
    utilisation = round(ratio, 4)
    status = "PASS ✅" if utilisation <= 1.0 else "FAIL ❌"
    return {
        "Fv / Ps": round(Fv / Ps, 4) if Ps else "-",
        "Ft / Pt": round(Ft / Pt, 4) if Pt else "-",
        "Combined ratio": utilisation,
        "Status": status,
    }


def bs5400_min_distances(d: float, d0: float, e1: float, e2: float, p1: float, p2: float) -> dict:
    """
    Minimum edge / end distances — BS 5400-3:2000 Cl. 14.3 / Table 15.

    Returns a dict of distance checks (True = pass).
    """
    return {
        "e1 ≥ 1.4·d0": (e1 >= 1.4 * d0, 1.4 * d0),
        "e2 ≥ 1.4·d0": (e2 >= 1.4 * d0, 1.4 * d0),
        "p1 ≥ 2.5·d":  (p1 >= 2.5 * d,  2.5 * d),
        "p2 ≥ 2.5·d":  (p2 >= 2.5 * d,  2.5 * d),
    }


# ---------------------------------------------------------------------------
# Page layout helpers
# ---------------------------------------------------------------------------

def result_card(title: str, data: dict) -> None:
    """Display a results dictionary in a tidy table."""
    st.markdown(f"**{title}**")
    rows = [{"Parameter": k, "Value": v} for k, v in data.items()]
    df = pd.DataFrame(rows)
    st.dataframe(df, use_container_width=True, hide_index=True)


# ---------------------------------------------------------------------------
# Main app
# ---------------------------------------------------------------------------

def main() -> None:
    st.set_page_config(
        page_title="TCB Capacity Calculator",
        page_icon="🔩",
        layout="wide",
    )

    st.title("🔩 Tension Control Bolt (TCB) Capacity Calculator")
    st.divider()

    # ------------------------------------------------------------------ Sidebar
    with st.sidebar:
        st.header("Design Standard")
        design_code = st.selectbox(
            "Design standard",
            ["EN 1993-1-8:2005 (Eurocode 3)", "BS 5400-3:2000 (Steel Bridges)"],
            index=0,
            label_visibility="collapsed",
        )
        is_ec3 = design_code.startswith("EN")

        st.divider()
        st.header("Bolt Properties")

        bolt_size = st.selectbox("Bolt size", list(BOLT_DATA.keys()), index=1)
        As, A, d0 = BOLT_DATA[bolt_size]
        d = float(bolt_size.replace("M", ""))

        if is_ec3:
            grade = st.selectbox("Bolt grade", list(EC3_GRADE_DATA.keys()), index=1)
            f_ub, f_yb, alpha_v_default = EC3_GRADE_DATA[grade]
        else:
            grade = st.selectbox("Bolt grade", list(BS5400_GRADE_DATA.keys()), index=1)
            ps, pbb_val, pt_val, f_ub = BS5400_GRADE_DATA[grade]
            f_yb = f_ub * (0.9 if grade == "10.9" else 0.8)

        st.markdown(f"*A_s = {As} mm² &nbsp;|&nbsp; A = {A:.1f} mm² &nbsp;|&nbsp; d₀ = {d0} mm*")
        st.markdown(f"*f_ub = {f_ub:.0f} MPa &nbsp;|&nbsp; f_yb = {f_yb:.0f} MPa*")

        st.divider()
        st.header("Shear Inputs")

        threads_in_shear = st.radio(
            "Shear plane location",
            ["Threads in shear plane", "Shank in shear plane"],
        ) == "Threads in shear plane"

        n_shear = st.radio("Number of shear planes", [1, 2], horizontal=True)

        st.divider()
        st.header("Bearing Inputs")

        plate_grade_label = st.selectbox("Plate steel grade", list(PLATE_GRADES.keys()), index=1)
        if plate_grade_label == "Custom":
            f_u_plate = st.number_input("f_u (MPa)", min_value=100.0, max_value=1000.0, value=430.0, step=10.0)
        else:
            f_u_plate = PLATE_GRADES[plate_grade_label]

        t = st.number_input("Plate thickness t (mm)", min_value=1.0, max_value=200.0, value=10.0, step=1.0)

        st.markdown("*Distances parallel to load direction*")
        col_a, col_b = st.columns(2)
        with col_a:
            e1 = st.number_input("e₁  end dist. (mm)", min_value=1.0, value=40.0, step=1.0)
        with col_b:
            p1 = st.number_input("p₁  pitch (mm)", min_value=1.0, value=70.0, step=1.0)

        st.markdown("*Distances perpendicular to load direction*")
        col_c, col_d = st.columns(2)
        with col_c:
            e2 = st.number_input("e₂  edge dist. (mm)", min_value=1.0, value=40.0, step=1.0)
        with col_d:
            p2 = st.number_input("p₂  spacing (mm)", min_value=1.0, value=70.0, step=1.0)

        if is_ec3:
            inner_par = st.checkbox("Inner bolt (parallel to load)?", value=False)
            inner_perp = st.checkbox("Inner bolt (perp. to load)?", value=False)

        st.divider()
        st.header("Applied Forces (for combined check)")
        F_v_Ed = st.number_input("Applied shear (kN)", min_value=0.0, value=0.0, step=1.0)
        F_t_Ed = st.number_input("Applied tension (kN)", min_value=0.0, value=0.0, step=1.0)

    # ------------------------------------------------------------------ Results
    if is_ec3:
        st.subheader("Summary — EN 1993-1-8 Design Resistances")
        st.caption("Design resistances per **EN 1993-1-8:2005** Table 3.4 — γ_M2 = 1.25")

        shear_res = ec3_shear_resistance(f_ub, As, A, alpha_v_default, threads_in_shear, n_shear)
        tension_res = ec3_tension_resistance(f_ub, As)
        bearing_res = ec3_bearing_resistance(
            f_ub, d, d0, t, f_u_plate, e1, p1, e2, p2, inner_par, inner_perp
        )

        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Shear F_v,Rd", f"{shear_res['F_v,Rd (kN)']} kN")
        with col2:
            st.metric("Tension F_t,Rd", f"{tension_res['F_t,Rd (kN)']} kN")
        with col3:
            st.metric("Bearing F_b,Rd", f"{bearing_res['F_b,Rd (kN)']} kN")

        st.divider()
        tab_shear, tab_tension, tab_bearing, tab_combined = st.tabs(
            ["Shear", "Tension", "Bearing", "Combined Check"]
        )

        with tab_shear:
            st.markdown(
                r"""
**EN 1993-1-8 Table 3.4 — Shear resistance per shear plane**

$$F_{v,Rd} = \frac{\alpha_v \cdot f_{ub} \cdot A}{\gamma_{M2}}$$

- $\alpha_v = 0.6$ for grade 8.8 (threads or shank) and grade 10.9 (shank only)
- $\alpha_v = 0.5$ for grade 10.9 when threads are in the shear plane
- $A = A_s$ (stress area) when threads are in the shear plane; $A$ (gross) otherwise
- $\gamma_{M2} = 1.25$
"""
            )
            result_card("Shear Resistance", shear_res)

        with tab_tension:
            st.markdown(
                r"""
**EN 1993-1-8 Table 3.4 — Tension resistance**

$$F_{t,Rd} = \frac{0.9 \cdot f_{ub} \cdot A_s}{\gamma_{M2}}$$
"""
            )
            result_card("Tension Resistance", tension_res)

        with tab_bearing:
            st.markdown(
                r"""
**EN 1993-1-8 Table 3.4 — Bearing resistance**

$$F_{b,Rd} = \frac{k_1 \cdot \alpha_b \cdot f_u \cdot d \cdot t}{\gamma_{M2}}$$

where
$$\alpha_b = \min\!\left(\alpha_d,\; \frac{f_{ub}}{f_u},\; 1.0\right)$$
$$\alpha_d = \frac{e_1}{3d_0} \text{ (end bolt)} \quad \text{or} \quad \frac{p_1}{3d_0} - \tfrac{1}{4} \text{ (inner bolt)}$$
$$k_1 = \min\!\left(2.8\tfrac{e_2}{d_0} - 1.7,\; 2.5\right) \text{ (edge bolt)} \quad \text{or} \quad \min\!\left(1.4\tfrac{p_2}{d_0} - 1.7,\; 2.5\right) \text{ (inner bolt)}$$
"""
            )
            result_card("Bearing Resistance", bearing_res)

            with st.expander("Minimum edge/end distances (EN 1993-1-8 Table 3.3)"):
                st.markdown(
                    f"""
| Distance | Minimum | Current |
|---|---|---|
| e₁ (end, load dir.) | 1.2 × d₀ = **{1.2 * d0:.1f} mm** | {e1:.1f} mm {"✅" if e1 >= 1.2 * d0 else "❌"} |
| e₂ (edge, perp.) | 1.2 × d₀ = **{1.2 * d0:.1f} mm** | {e2:.1f} mm {"✅" if e2 >= 1.2 * d0 else "❌"} |
| p₁ (pitch, load dir.) | 2.2 × d₀ = **{2.2 * d0:.1f} mm** | {p1:.1f} mm {"✅" if p1 >= 2.2 * d0 else "❌"} |
| p₂ (spacing, perp.) | 2.4 × d₀ = **{2.4 * d0:.1f} mm** | {p2:.1f} mm {"✅" if p2 >= 2.4 * d0 else "❌"} |
"""
                )

        with tab_combined:
            st.markdown(
                r"""
**EN 1993-1-8 Table 3.4 — Combined shear and tension**

$$\frac{F_{v,Ed}}{F_{v,Rd}} + \frac{F_{t,Ed}}{1.4 \cdot F_{t,Rd}} \leq 1.0$$
"""
            )
            F_v_Rd = shear_res["F_v,Rd (kN)"]
            F_t_Rd = tension_res["F_t,Rd (kN)"]
            if F_v_Ed == 0.0 and F_t_Ed == 0.0:
                st.info("Enter applied forces in the sidebar to run the combined interaction check.")
            else:
                combined_res = ec3_combined_check(F_v_Ed, F_v_Rd, F_t_Ed, F_t_Rd)
                result_card("Combined Interaction Check", combined_res)
                ratio = combined_res["Combined ratio"]
                colour = "green" if ratio <= 1.0 else "red"
                st.markdown(
                    f"<h3 style='color:{colour}'>Utilisation: {ratio:.3f} — {combined_res['Status']}</h3>",
                    unsafe_allow_html=True,
                )

    else:
        # ---------------------------------------------------------- BS 5400-3
        st.subheader("Summary — BS 5400-3:2000 Design Capacities")
        st.caption(
            "Design capacities per **BS 5400-3:2000** Cl. 14.5 / Table 14. "
            "Tabulated strengths (ps, pbb, pt) already incorporate the material factor γm."
        )

        shear_res  = bs5400_shear_resistance(ps, As, A, threads_in_shear, n_shear)
        tension_res = bs5400_tension_resistance(pt_val, As)
        bearing_res = bs5400_bearing_resistance(pbb_val, d, t)

        shear_cap   = shear_res["Ps (kN)"]
        tension_cap = tension_res["Pt (kN)"]
        bearing_cap = bearing_res["Pbb (kN)"]

        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Shear capacity Ps", f"{shear_cap} kN")
        with col2:
            st.metric("Tension capacity Pt", f"{tension_cap} kN")
        with col3:
            st.metric("Bearing capacity Pbb", f"{bearing_cap} kN")

        st.divider()
        tab_shear, tab_tension, tab_bearing, tab_combined = st.tabs(
            ["Shear", "Tension", "Bearing", "Combined Check"]
        )

        with tab_shear:
            st.markdown(
                r"""
**BS 5400-3:2000 Table 14 — Shear capacity**

$$P_s = p_s \cdot A \cdot n_f$$

- $p_s$ is the design shear stress (N/mm²) from Table 14 (incorporates γm)
- $A = A_s$ (tensile stress area) when threads are in the shear plane
- $A$ (gross shank area) when the shank is in the shear plane
- $n_f$ = number of shear planes

| Grade | $p_s$ (N/mm²) |
|-------|--------------|
| 8.8   | 375          |
| 10.9  | 400          |
"""
            )
            result_card("Shear Capacity", shear_res)

        with tab_tension:
            st.markdown(
                r"""
**BS 5400-3:2000 Table 14 — Tension capacity**

$$P_t = p_t \cdot A_s$$

- $p_t$ is the design tension stress (N/mm²) from Table 14 (incorporates γm)

| Grade | $p_t$ (N/mm²) |
|-------|--------------|
| 8.8   | 450          |
| 10.9  | 562          |
"""
            )
            result_card("Tension Capacity", tension_res)

        with tab_bearing:
            st.markdown(
                r"""
**BS 5400-3:2000 Table 14 — Bearing capacity**

$$P_{bb} = p_{bb} \cdot d \cdot t$$

- $p_{bb}$ is the design bearing stress (N/mm²) from Table 14 (incorporates γm)
- $d$ = nominal bolt diameter (mm)
- $t$ = thickness of thinnest connected ply (mm)

| Grade | $p_{bb}$ (N/mm²) |
|-------|-----------------|
| 8.8   | 825             |
| 10.9  | 900             |

> **Note:** Unlike EC3, the BS 5400-3 bearing formula does not directly embed
> edge/end distance ratios.  Minimum spacing requirements (Cl. 14.3) must be
> satisfied separately — see the expander below.
"""
            )
            result_card("Bearing Capacity", bearing_res)

            with st.expander("Minimum edge/end distances (BS 5400-3:2000 Cl. 14.3 / Table 15)"):
                dist_checks = bs5400_min_distances(d, d0, e1, e2, p1, p2)
                rows = []
                for label, (ok, min_val) in dist_checks.items():
                    current = {"e1": e1, "e2": e2, "p1": p1, "p2": p2}[label[:2]]
                    rows.append({
                        "Check": label,
                        "Minimum (mm)": f"{min_val:.1f}",
                        "Provided (mm)": f"{current:.1f}",
                        "Status": "✅" if ok else "❌",
                    })
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)

        with tab_combined:
            st.markdown(
                r"""
**BS 5400-3:2000 Cl. 14.5.2 — Combined shear and tension**

Linear interaction:

$$\frac{F_v}{P_s} + \frac{F_t}{P_t} \leq 1.0$$
"""
            )
            if F_v_Ed == 0.0 and F_t_Ed == 0.0:
                st.info("Enter applied forces in the sidebar to run the combined interaction check.")
            else:
                combined_res = bs5400_combined_check(F_v_Ed, shear_cap, F_t_Ed, tension_cap)
                result_card("Combined Interaction Check", combined_res)
                ratio = combined_res["Combined ratio"]
                colour = "green" if ratio <= 1.0 else "red"
                st.markdown(
                    f"<h3 style='color:{colour}'>Utilisation: {ratio:.3f} — {combined_res['Status']}</h3>",
                    unsafe_allow_html=True,
                )

    # ------------------------------------------------------------------ Footer
    st.divider()
    if is_ec3:
        st.caption(
            "Calculations based on EN 1993-1-8:2005. "
            "Always verify with a qualified structural engineer. "
            f"γ_M2 = {GAMMA_M2}"
        )
    else:
        st.caption(
            "Calculations based on BS 5400-3:2000. "
            "Always verify with a qualified structural engineer. "
            "Design strengths ps, pbb, pt from Table 14 incorporate the material factor γm."
        )


if __name__ == "__main__":
    main()
