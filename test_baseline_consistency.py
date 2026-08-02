from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import pandas as pd

import hvac_v3_engine as engine


def build_inputs():
    building = engine.BuildingSpec(conditioned_area_m2=1200.0, n_spaces=2)
    config = engine.HVACConfig(
        years=1,
        TIME_STEP_HOURS=24.0,
        EMS_MODE="Occupancy-based",
        EMS_OCC_CONTROL=True,
    )
    zones = pd.DataFrame([
        {"zone_name": "Lecture", "zone_type": "Lecture", "area_m2": 700.0, "occ_density": 0.10,
         "term_factor": 0.90, "break_factor": 0.20, "summer_factor": 0.10},
        {"zone_name": "Office", "zone_type": "Office", "area_m2": 500.0, "occ_density": 0.05,
         "term_factor": 0.80, "break_factor": 0.55, "summer_factor": 0.35},
    ])
    schedule = pd.DataFrame([
        {"day_type": "All", "start_hour": 0, "end_hour": 24, "setpoint_shift_C": 0.0, "airflow_factor": 1.0}
    ])
    return building, config, zones, schedule


def test_scenario_baseline_equals_sensitivity_reference(tmp_path: Path):
    bldg, cfg, zones, schedule = build_inputs()
    scenario = engine.run_scenario_model(
        output_dir=tmp_path / "scenario",
        axis_mode="baseline_scenario",
        bldg=bldg,
        cfg=cfg,
        fixed_strategy="S2",
        fixed_severity="Moderate",
        fixed_climate="C0_Baseline",
        zone_df=zones,
        operation_schedule_df=schedule,
        random_state=42,
        generate_figures=False,
        generate_excel_report=False,
        generate_pdf_report=False,
    )
    scenario_summary = pd.read_csv(scenario["baseline_summary_csv"]).iloc[0]

    sensitivity = engine.run_early_sensitivity_analysis(
        output_dir=tmp_path / "sensitivity",
        bldg=bldg,
        cfg=cfg,
        fixed_strategy="S2",
        fixed_severity="Moderate",
        fixed_climate="C0_Baseline",
        zone_df=zones,
        operation_schedule_df=schedule,
        reference_mode="baseline_no_degradation",
        analysis_years=1,
        random_state=42,
        parameter_names=["COP_COOL_NOM"],
    )
    sensitivity_summary = pd.read_csv(sensitivity["base_summary_csv"]).iloc[0]

    keys = [
        "Total Energy MWh", "Total Thermal HVAC Energy MWh", "Total Fan Energy MWh",
        "Total Pump Energy MWh", "Total Auxiliary Energy MWh", "Mean COP",
        "Mean Comfort Deviation C",
    ]
    for key in keys:
        assert np.isclose(float(scenario_summary[key]), float(sensitivity_summary[key]), rtol=0.0, atol=1e-12)


def test_selected_scenario_reference_equals_direct_simulation():
    bldg, cfg, zones, schedule = build_inputs()
    weather, _ = engine._load_base_weather("synthetic", random_state=42, time_step_hours=24.0)
    b2, zone_meta = engine.aggregate_zone_occupancy(bldg, zones)
    _, _, direct = engine.simulate_combo(
        "S2", "Moderate", "C0_Baseline", b2, cfg, weather,
        zone_meta["schedule_profile"], 42, "physics", schedule,
    )
    reference = engine._single_summary_for_analysis(
        bldg, cfg, weather, "S2", "Moderate", "C0_Baseline", zones,
        "physics", 42, schedule, "selected_scenario",
    )
    assert np.isclose(direct["Total Energy MWh"], reference["Total Energy MWh"], rtol=0.0, atol=1e-12)
