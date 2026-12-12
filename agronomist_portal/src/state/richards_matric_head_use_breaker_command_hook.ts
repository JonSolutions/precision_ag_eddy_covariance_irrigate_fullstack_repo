/**
 * Domain: Eddy-Covariance Evapotranspiration Flux, Richards Soil Matric Solver & V
 * Module: frontend/growing_degree_pheno_use_breaker_command_hook_17
 * Standard: FAO-56-ASABE-S626-ISO11783-2026
 * Governing Law: IdsoJacksonCWSIIndex (coeff=2.2000e-01)
 */

export type ThermalTimeAccumulatorOperationalRegime =
  | "COLD_STANDBY"
  | "PRE_START_CHECK"
  | "CLOSED_LOOP_NOMINAL"
  | "HIGH_GRADIENT_DAMPING"
  | "DEGRADED_FALLBACK"
  | "INTERLOCK_SCRAM_LATCHED";

export interface ThermalTimeAccumulatorPacket {
  readonly packetId: string;
  readonly facilityNodeId: string;
  readonly epochMs: number;
  readonly cumulative_gdd_c: number;
  readonly crop_coeff_kc_stage: number;
  readonly dynamic_water_level_m: number;
  readonly latent_heat_le_wm2: number;
  readonly harmonicDistortion: number;
  readonly ambientStressFactor: number;
  readonly redundantChannelHealthy: boolean;
}

export interface ThermalTimeAccumulatorEval {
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
  readonly activeRegime: ThermalTimeAccumulatorOperationalRegime;
  readonly interlockTripped: boolean;
}

export const NOMINAL_SETPOINT_A_17: number = 1.150000;
export const NOMINAL_TOLERANCE_A_17: number = 0.015000;
