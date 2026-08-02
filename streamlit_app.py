from __future__ import annotations

from dataclasses import asdict
from datetime import datetime
from io import BytesIO
from pathlib import Path
import tempfile

import pandas as pd
import streamlit as st

from hvac_v3_engine import (
    BuildingSpec,
    HVACConfig,
    HVAC_PRESETS,
    SCENARIOS,
    SEVERITY_LEVELS,
    CLIMATE_LEVELS,
    SENSITIVITY_PARAMETERS,
    run_scenario_model,
    run_early_sensitivity_analysis,
)

st.set_page_config(page_title="HVAC Baseline-Consistent ROM", layout="wide")
st.title("HVAC ROM — Baseline-Consistent Scenario and Sensitivity Analysis")
st.caption(
    "The clean Baseline Scenario and the sensitivity reference use one unified solver path. "
    "With identical inputs, their energy and component KPIs match exactly."
)

OUTPUT_ROOT = Path("outputs")
OUTPUT_ROOT.mkdir(exist_ok=True)


def read_optional_csv(uploaded) -> pd.DataFrame | None:
    if uploaded is None:
        return None
    return pd.read_csv(BytesIO(uploaded.getvalue()))


def prepare_weather_input(uploaded, source: str):
    if source == "Synthetic":
        return "synthetic", None, None, None
    if uploaded is None:
        return None, None, None, None
    suffix = Path(uploaded.name).suffix.lower()
    if suffix == ".epw":
        uploads = Path("uploads")
        uploads.mkdir(exist_ok=True)
        path = uploads / f"weather_{uploaded.name}"
        path.write_bytes(uploaded.getvalue())
        return "epw", str(path), None, None
    weather_df = pd.read_csv(BytesIO(uploaded.getvalue()))
    return "uploaded", None, None, weather_df


with st.sidebar:
    st.header("Shared model inputs")
    area = st.number_input("Conditioned area (m²)", min_value=10.0, value=5000.0, step=100.0)
    floors = st.number_input("Floors", min_value=1, value=4, step=1)
    spaces = st.number_input("Spaces / zones", min_value=1, value=40, step=1)
    occ_density = st.number_input("Occupancy density (person/m²)", min_value=0.0, value=0.08, step=0.01, format="%.3f")
    lighting = st.number_input("Lighting (W/m²)", min_value=0.0, value=10.0, step=0.5)
    equipment = st.number_input("Equipment (W/m²)", min_value=0.0, value=8.0, step=0.5)
    airflow = st.number_input("Airflow (m³/h·m²)", min_value=0.1, value=4.0, step=0.1)
    infiltration = st.number_input("Infiltration (ACH)", min_value=0.0, value=0.5, step=0.1)

    hvac_type = st.selectbox("HVAC system", list(HVAC_PRESETS.keys()), index=0)
    years = st.number_input("Simulation years", min_value=1, max_value=20, value=1, step=1)
    time_step = st.selectbox("Time step (hours)", [24.0, 12.0, 6.0, 3.0, 1.0], index=0)
    strategy = st.selectbox("Strategy", list(SCENARIOS.keys()), index=2, format_func=lambda x: f"{x} — {SCENARIOS[x]}")
    severity = st.selectbox("Severity", list(SEVERITY_LEVELS.keys()), index=1)
    climate = st.selectbox("Climate", list(CLIMATE_LEVELS.keys()), index=0)
    degradation_model = st.selectbox("Degradation model", ["physics", "linear_ts", "exponential_ts"], index=0)

    st.subheader("EMS")
    ems_mode = st.selectbox(
        "EMS mode",
        ["Disabled", "Occupancy-based", "Night setback", "Demand response", "Economizer", "Optimum start", "Smart hybrid", "Custom scheduled"],
        index=0,
    )

    st.subheader("Weather")
    weather_source = st.radio("Weather source", ["Synthetic", "Upload CSV/EPW"], horizontal=False)
    weather_upload = st.file_uploader("Weather CSV or EPW", type=["csv", "txt", "epw"], disabled=weather_source == "Synthetic")
    random_state = st.number_input("Random seed", min_value=0, value=42, step=1)

    st.subheader("Optional shared tables")
    zone_upload = st.file_uploader(
        "Zone table CSV",
        type=["csv"],
        help="Expected core columns: zone_name, zone_type, area_m2, occ_density.",
    )
    schedule_upload = st.file_uploader(
        "Operation schedule CSV",
        type=["csv"],
        help="Optional columns include day_type, start_hour, end_hour, setpoint_shift_C and airflow_factor.",
    )
    native_zone_loads = st.checkbox("Use native zone-by-zone loads", value=False)

bldg = BuildingSpec(
    conditioned_area_m2=float(area),
    floors=int(floors),
    n_spaces=int(spaces),
    occupancy_density_p_m2=float(occ_density),
    lighting_w_m2=float(lighting),
    equipment_w_m2=float(equipment),
    airflow_m3h_m2=float(airflow),
    infiltration_ach=float(infiltration),
)

cfg = HVACConfig(
    years=int(years),
    hvac_system_type=hvac_type,
    TIME_STEP_HOURS=float(time_step),
    APPLY_NATIVE_ZONE_LOADS=bool(native_zone_loads),
)
cfg.EMS_MODE = ems_mode
cfg.EMS_OCC_CONTROL = ems_mode in {"Occupancy-based", "Smart hybrid"}
cfg.EMS_NIGHT_SETBACK = ems_mode in {"Night setback", "Smart hybrid"}
cfg.EMS_DEMAND_RESPONSE = ems_mode in {"Demand response", "Smart hybrid"}
cfg.EMS_ECONOMIZER = ems_mode in {"Economizer", "Smart hybrid"}
cfg.EMS_OPTIMUM_START = ems_mode in {"Optimum start", "Smart hybrid"}
cfg.EMS_CUSTOM_SCHEDULE_ENABLED = ems_mode == "Custom scheduled"

zone_df = read_optional_csv(zone_upload)
operation_schedule_df = read_optional_csv(schedule_upload)
weather_mode, epw_path, csv_path, weather_df = prepare_weather_input(weather_upload, weather_source)

if weather_source != "Synthetic" and weather_mode is None:
    st.warning("Upload a weather CSV or EPW file before running the model.")

shared_inputs = {
    "strategy": strategy,
    "severity": severity,
    "climate": climate,
    "years": int(years),
    "time_step_hours": float(time_step),
    "weather_source": weather_source,
    "random_state": int(random_state),
    "zone_table_used": zone_df is not None,
    "operation_schedule_used": operation_schedule_df is not None,
    "EMS_MODE": ems_mode,
}
with st.expander("Resolved shared inputs"):
    st.json(shared_inputs)

scenario_tab, sensitivity_tab, verification_tab = st.tabs(
    ["Scenario Modeling", "Sensitivity Analysis", "Consistency Verification"]
)

with scenario_tab:
    st.subheader("Clean Baseline Scenario")
    st.write(
        "This run disables degradation and COP ageing but retains the selected strategy, EMS, weather, "
        "zone representation, schedules, time step and all other solver modules."
    )
    if st.button("Run Baseline Scenario", type="primary"):
        if weather_source != "Synthetic" and weather_mode is None:
            st.error("Upload weather first.")
        else:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            out = OUTPUT_ROOT / f"baseline_{stamp}"
            with st.spinner("Running clean baseline through the unified solver..."):
                result = run_scenario_model(
                    output_dir=out,
                    axis_mode="baseline_scenario",
                    bldg=bldg,
                    cfg=cfg,
                    weather_mode=weather_mode or "synthetic",
                    epw_path=epw_path,
                    csv_path=csv_path,
                    weather_df=weather_df,
                    fixed_strategy=strategy,
                    fixed_severity=severity,
                    fixed_climate=climate,
                    zone_df=zone_df,
                    random_state=int(random_state),
                    include_baseline_layer=True,
                    include_baseline_as_scenario=True,
                    degradation_model=degradation_model,
                    time_step_hours=float(time_step),
                    operation_schedule_df=operation_schedule_df,
                    memory_safe_mode=False,
                    generate_figures=False,
                    generate_excel_report=False,
                    generate_pdf_report=False,
                )
            summary = pd.read_csv(result["baseline_summary_csv"])
            st.session_state["scenario_baseline_summary"] = summary.iloc[0].to_dict()
            st.session_state["scenario_baseline_path"] = result["baseline_summary_csv"]
            st.success("Baseline Scenario completed.")
            st.dataframe(summary, use_container_width=True)
            st.download_button(
                "Download baseline summary CSV",
                data=Path(result["baseline_summary_csv"]).read_bytes(),
                file_name="baseline_no_degradation_summary.csv",
                mime="text/csv",
            )

    if "scenario_baseline_summary" in st.session_state:
        s = st.session_state["scenario_baseline_summary"]
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Total energy", f"{float(s['Total Energy MWh']):,.3f} MWh")
        c2.metric("Thermal HVAC", f"{float(s['Total Thermal HVAC Energy MWh']):,.3f} MWh")
        c3.metric("Fan", f"{float(s['Total Fan Energy MWh']):,.3f} MWh")
        c4.metric("Mean COP", f"{float(s['Mean COP']):.3f}")

with sensitivity_tab:
    st.subheader("One-at-a-Time Sensitivity")
    reference_label = st.radio(
        "Sensitivity reference",
        ["Clean Baseline Scenario", "Selected degraded scenario"],
        index=0,
        help=(
            "Clean Baseline Scenario guarantees that sensitivity_base_summary.csv matches Scenario Modeling's baseline. "
            "Selected degraded scenario matches the same strategy-severity-climate simulation instead."
        ),
    )
    reference_mode = "baseline_no_degradation" if reference_label == "Clean Baseline Scenario" else "selected_scenario"
    perturbation = st.slider("Perturbation (±%)", min_value=1, max_value=30, value=10, step=1) / 100.0
    attrs = [str(x["attr"]) for x in SENSITIVITY_PARAMETERS]
    selected_params = st.multiselect(
        "Parameters",
        attrs,
        default=["conditioned_area_m2", "infiltration_ach", "COP_COOL_NOM", "FAN_EFF"],
    )
    st.info(
        f"Sensitivity uses the same {int(years)}-year horizon, {time_step:g}-h time step, weather, seed, EMS, "
        "zone table and schedule shown in the sidebar."
    )

    if st.button("Run Sensitivity Analysis", type="primary"):
        if weather_source != "Synthetic" and weather_mode is None:
            st.error("Upload weather first.")
        elif not selected_params:
            st.error("Select at least one parameter.")
        else:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            out = OUTPUT_ROOT / f"sensitivity_{stamp}"
            with st.spinner("Running sensitivity cases through the unified solver..."):
                result = run_early_sensitivity_analysis(
                    output_dir=out,
                    bldg=bldg,
                    cfg=cfg,
                    weather_mode=weather_mode or "synthetic",
                    epw_path=epw_path,
                    csv_path=csv_path,
                    weather_df=weather_df,
                    fixed_strategy=strategy,
                    fixed_severity=severity,
                    fixed_climate=climate,
                    zone_df=zone_df,
                    degradation_model=degradation_model,
                    perturbation_pct=float(perturbation),
                    analysis_years=int(years),
                    random_state=int(random_state),
                    time_step_hours=float(time_step),
                    parameter_names=selected_params,
                    operation_schedule_df=operation_schedule_df,
                    reference_mode=reference_mode,
                )
            base_summary = pd.read_csv(result["base_summary_csv"])
            ranking = pd.read_csv(result["ranking_csv"])
            st.session_state["sensitivity_base_summary"] = base_summary.iloc[0].to_dict()
            st.session_state["sensitivity_reference_mode"] = reference_mode
            st.success("Sensitivity analysis completed.")
            st.markdown("**Unperturbed sensitivity reference**")
            st.dataframe(base_summary, use_container_width=True)
            st.markdown("**Sensitivity ranking**")
            st.dataframe(ranking, use_container_width=True)
            if not ranking.empty:
                st.bar_chart(ranking.set_index("label")["composite_importance"])
            col1, col2 = st.columns(2)
            col1.download_button(
                "Download sensitivity base summary",
                data=Path(result["base_summary_csv"]).read_bytes(),
                file_name="sensitivity_base_summary.csv",
                mime="text/csv",
            )
            col2.download_button(
                "Download sensitivity ranking",
                data=Path(result["ranking_csv"]).read_bytes(),
                file_name="early_sensitivity_ranking.csv",
                mime="text/csv",
            )

with verification_tab:
    st.subheader("Baseline Equality Check")
    scenario_summary = st.session_state.get("scenario_baseline_summary")
    sensitivity_summary = st.session_state.get("sensitivity_base_summary")
    sensitivity_mode = st.session_state.get("sensitivity_reference_mode")

    if scenario_summary is None or sensitivity_summary is None:
        st.info("Run the Baseline Scenario and then run sensitivity with ‘Clean Baseline Scenario’ selected.")
    elif sensitivity_mode != "baseline_no_degradation":
        st.warning("The last sensitivity run used the selected degraded scenario, so it is not expected to equal the clean baseline.")
    else:
        keys = [
            "Total Energy MWh",
            "Total Thermal HVAC Energy MWh",
            "Total Fan Energy MWh",
            "Total Pump Energy MWh",
            "Total Auxiliary Energy MWh",
            "Total Cost USD",
            "Total CO2 tonne",
            "Mean COP",
            "Mean Comfort Deviation C",
        ]
        rows = []
        for key in keys:
            a = float(scenario_summary[key])
            b = float(sensitivity_summary[key])
            rows.append({"KPI": key, "Scenario baseline": a, "Sensitivity reference": b, "Absolute difference": abs(a - b)})
        check = pd.DataFrame(rows)
        st.dataframe(check, use_container_width=True)
        max_diff = float(check["Absolute difference"].max())
        if max_diff <= 1e-10:
            st.success(f"PASS — all compared KPIs match. Maximum absolute difference: {max_diff:.3e}")
        else:
            st.error(f"CHECK — maximum absolute difference: {max_diff:.6g}")
