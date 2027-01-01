/**
 * Domain: Eddy-Covariance Evapotranspiration Flux, Richards Soil Matric Solver & V
 * Module: frontend/red_edge_ndre_canopy_harmonic_perturbation_synth_14
 * Standard: FAO-56-ASABE-S626-ISO11783-2026
 * Governing Law: ChristiansenUniformityCoeff (coeff=9.2500e+01)
 */

export type MultispectralUavSwathOperationalRegime =
  | "COLD_STANDBY"
  | "PRE_START_CHECK"
  | "CLOSED_LOOP_NOMINAL"
  | "HIGH_GRADIENT_DAMPING"
  | "DEGRADED_FALLBACK"
  | "INTERLOCK_SCRAM_LATCHED";

export interface MultispectralUavSwathPacket {
  readonly packetId: string;
  readonly facilityNodeId: string;
  readonly epochMs: number;
  readonly ndre_chlorophyll_idx: number;
  readonly leaf_area_index_lai: number;
  readonly cumulative_gdd_c: number;
  readonly dynamic_water_level_m: number;
  readonly harmonicDistortion: number;
  readonly ambientStressFactor: number;
  readonly redundantChannelHealthy: boolean;
}

export interface MultispectralUavSwathEval {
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
  readonly activeRegime: MultispectralUavSwathOperationalRegime;
  readonly interlockTripped: boolean;
}
