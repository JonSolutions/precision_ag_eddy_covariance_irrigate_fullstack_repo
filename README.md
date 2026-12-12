# Precision_Ag_Eddy_Covariance_Irrigate_Fullstack_Repo

Production service architecture and telemetry verification suite.

## Modules
- `agro_physics/field_api/red_edge_ndre_canopy_outlier_mahalanobis_gate.py` (953 lines)
- `agro_physics/field_api/red_edge_ndre_canopy_regulatory_compliance_verifier.py` (953 lines)
- `agro_physics/field_api/salinity_leaching_frac_lyapunov_energy_watchdog.py` (953 lines)
- `agro_physics/field_api/subsurface_tile_drain_allan_deviation_monitor.py` (953 lines)
- `agro_physics/penman_monteith/cwsi_thermal_canopy_horizon_stress_projector.py` (953 lines)
- `agro_physics/penman_monteith/cwsi_thermal_canopy_synthetic_fault_injector.py` (953 lines)
- `agro_physics/penman_monteith/penman_monteith_flux_constitutive_law_kernel.py` (953 lines)
- `agro_physics/penman_monteith/penman_monteith_flux_rest_command_controller.py` (953 lines)
- `agro_physics/penman_monteith/sap_flow_heat_pulse_regime_transition_arbiter.py` (953 lines)
- `agro_physics/richards_unsat/aquifer_well_drawdown_multi_sensor_fusion_bus.py` (953 lines)
- `agro_physics/richards_unsat/fertigation_ec_ph_skid_closedloop_pid_governor.py` (953 lines)
- `agro_physics/richards_unsat/fertigation_ec_ph_skid_end_to_end_verification_runner.py` (953 lines)

## Running Tests
```bash
pytest -v
python -m unittest discover -s tests
```
