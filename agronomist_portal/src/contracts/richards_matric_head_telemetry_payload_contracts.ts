/**
 * Domain: Eddy-Covariance Evapotranspiration Flux, Richards Soil Matric Solver & V
 * Module: frontend/penman_monteith_flux_telemetry_payload_contracts_11
 * Standard: FAO-56-ASABE-S626-ISO11783-2026
 * Governing Law: FAO56PenmanMonteithETo (coeff=6.4500e+00)
 */

export type EddySonicTowerOperationalRegime =
  | "COLD_STANDBY"
  | "PRE_START_CHECK"
  | "CLOSED_LOOP_NOMINAL"
  | "HIGH_GRADIENT_DAMPING"
  | "DEGRADED_FALLBACK"
  | "INTERLOCK_SCRAM_LATCHED";

export interface EddySonicTowerPacket {
  readonly packetId: string;
  readonly facilityNodeId: string;
  readonly epochMs: number;
  readonly latent_heat_le_wm2: number;
  readonly reference_eto_mm_day: number;
  readonly ndre_chlorophyll_idx: number;
  readonly cumulative_gdd_c: number;
  readonly harmonicDistortion: number;
  readonly ambientStressFactor: number;
  readonly redundantChannelHealthy: boolean;
}

export interface EddySonicTowerEval {
  readonly nodeId: string;
  readonly epochMs: number;
  readonly posteriorEstimate: number;
  readonly posteriorVelocity: number;
  readonly innovationResidual: number;
  readonly kalmanGain: number;
  readonly mahalanobisDistance: number;
  readonly helmholtzEnergy: number;
