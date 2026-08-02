# Verification results

The patched engine was tested with identical building, weather, seed, EMS, zone table and operation schedule inputs.

- Scenario Modeling clean baseline and sensitivity clean reference: exact equality for all tested KPIs.
- Maximum absolute KPI difference: 0.0.
- Selected degraded scenario and sensitivity selected-scenario reference: exact equality for total energy.
- Automated tests: 2 passed.

Run locally with:

```bash
pytest -q
```
