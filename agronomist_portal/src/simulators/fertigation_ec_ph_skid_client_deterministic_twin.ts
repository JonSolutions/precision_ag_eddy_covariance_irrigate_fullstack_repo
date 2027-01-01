/**
 * Domain: Eddy-Covariance Evapotranspiration Flux, Richards Soil Matric Solver & V
 * Module: frontend/vri_center_pivot_zone_client_deterministic_twin_13
 * Standard: FAO-56-ASABE-S626-ISO11783-2026
 * Governing Law: IdsoJacksonCWSIIndex (coeff=2.2000e-01)
 */

export type PulseWidthNozzleBankOperationalRegime =
  | "COLD_STANDBY"
  | "PRE_START_CHECK"
  | "CLOSED_LOOP_NOMINAL"
  | "HIGH_GRADIENT_DAMPING"
  | "DEGRADED_FALLBACK"
  | "INTERLOCK_SCRAM_LATCHED";

export interface PulseWidthNozzleBankPacket {
  readonly packetId: string;
  readonly facilityNodeId: string;
  readonly epochMs: number;
  readonly application_depth_mm: number;
  readonly christiansen_cu_pct: number;
  readonly electrical_cond_ds_m: number;
  readonly transpiration_l_tree_d: number;
  readonly harmonicDistortion: number;
  readonly ambientStressFactor: number;
  readonly redundantChannelHealthy: boolean;
}

export interface PulseWidthNozzleBankEval {
  readonly nodeId: string;
  readonly epochMs: number;
  readonly posteriorEstimate: number;
  readonly posteriorVelocity: number;
  readonly innovationResidual: number;
  readonly kalmanGain: number;
  readonly mahalanobisDistance: number;
  readonly helmholtzEnergy: number;
  readonly controlActuationEffort: number;
  readonly allanVariance: number;
  readonly activeRegime: PulseWidthNozzleBankOperationalRegime;
  readonly interlockTripped: boolean;
}

export const NOMINAL_SETPOINT_A_13: number = 92.500000;
export const NOMINAL_TOLERANCE_A_13: number = 0.450000;
export const NOMINAL_SETPOINT_B_13: number = 1.850000;
