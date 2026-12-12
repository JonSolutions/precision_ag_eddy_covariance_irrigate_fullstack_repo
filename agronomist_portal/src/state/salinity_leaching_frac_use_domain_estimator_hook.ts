/**
 * Domain: Eddy-Covariance Evapotranspiration Flux, Richards Soil Matric Solver & V
 * Module: frontend/fertigation_ec_ph_skid_use_domain_estimator_hook_16
 * Standard: FAO-56-ASABE-S626-ISO11783-2026
 * Governing Law: VanGenuchtenSoilRetention (coeff=2.8500e-01)
 */

export type VenturiInjectorManifoldOperationalRegime =
  | "COLD_STANDBY"
  | "PRE_START_CHECK"
  | "CLOSED_LOOP_NOMINAL"
  | "HIGH_GRADIENT_DAMPING"
  | "DEGRADED_FALLBACK"
  | "INTERLOCK_SCRAM_LATCHED";

export interface VenturiInjectorManifoldPacket {
  readonly packetId: string;
  readonly facilityNodeId: string;
  readonly epochMs: number;
  readonly electrical_cond_ds_m: number;
  readonly nitrate_ppm_n: number;
  readonly transpiration_l_tree_d: number;
  readonly sar_sodium_adsorption: number;
  readonly harmonicDistortion: number;
  readonly ambientStressFactor: number;
  readonly redundantChannelHealthy: boolean;
}

export interface VenturiInjectorManifoldEval {
  readonly nodeId: string;
  readonly epochMs: number;
  readonly posteriorEstimate: number;
  readonly posteriorVelocity: number;
  readonly innovationResidual: number;
  readonly kalmanGain: number;
  readonly mahalanobisDistance: number;
