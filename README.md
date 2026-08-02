# HVAC Baseline–Sensitivity Consistent Software

This deployable Streamlit package fixes the mismatch between the clean **Baseline Scenario** in Scenario Modeling and the unperturbed reference used by sensitivity analysis.

## What changed

1. `simulate_baseline_no_degradation()` now delegates to the same `simulate_combo()` solver used by scenario and sensitivity runs.
2. The baseline disables only degradation and COP ageing; it retains strategy control, EMS, weather, zone data, operation schedules, time step, dynamic RC behavior, seasonal corrections and reporting equations.
3. Sensitivity has an explicit `reference_mode`:
   - `baseline_no_degradation` — matches Scenario Modeling's clean baseline.
   - `selected_scenario` — matches the selected degraded strategy–severity–climate scenario.
4. Zone tables and custom operation schedules are passed to sensitivity and robustness analysis.
5. Native zone tables survive configuration cloning and severity/preset application.
6. Scenario Modeling passes the selected severity and operation schedule into the baseline solver.

## Deploy locally

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
streamlit run streamlit_app.py
```

## Deploy on Streamlit Community Cloud

Upload this folder to a GitHub repository and set the main file to `streamlit_app.py`.

## Equality rule

The clean Scenario Modeling baseline and sensitivity base summary match when all of the following are shared:

- strategy, severity and climate selection;
- building and zone inputs;
- HVAC configuration and module switches;
- EMS and operation schedule;
- weather source/file and random seed;
- simulation years and time step.

The included app uses one shared input panel to enforce those conditions.

## Drop-in use with an existing UI

Replace the existing `hvac_v3_engine.py` with the patched file. When calling sensitivity, pass:

```python
run_early_sensitivity_analysis(
    ...,
    zone_df=active_zone_df,
    operation_schedule_df=active_operation_schedule_df,
    reference_mode="baseline_no_degradation",
    analysis_years=cfg.years,
    time_step_hours=cfg.TIME_STEP_HOURS,
)
```

Use `reference_mode="selected_scenario"` when the sensitivity reference should match a degraded scenario rather than the clean baseline.
