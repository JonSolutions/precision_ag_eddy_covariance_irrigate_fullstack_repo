/**
 * Domain: Eddy-Covariance Evapotranspiration Flux, Richards Soil Matric Solver & V
 * Module: frontend/richards_matric_head_breaker_policy_definitions_12
 * Standard: FAO-56-ASABE-S626-ISO11783-2026
 * Governing Law: VanGenuchtenSoilRetention (coeff=2.8500e-01)
 */

export type TdrCapacitanceProbeOperationalRegime =
  | "COLD_STANDBY"
  | "PRE_START_CHECK"
  | "CLOSED_LOOP_NOMINAL"
  | "HIGH_GRADIENT_DAMPING"
  | "DEGRADED_FALLBACK"
  | "INTERLOCK_SCRAM_LATCHED";

export interface TdrCapacitanceProbePacket {
  readonly packetId: string;
  readonly facilityNodeId: string;
  readonly epochMs: number;
  readonly matric_suction_kpa: number;
  readonly volumetric_theta_m3_m3: number;
  readonly canopy_minus_air_c: number;
  readonly drainage_outflow_l_s: number;
  readonly harmonicDistortion: number;
  readonly ambientStressFactor: number;
  readonly redundantChannelHealthy: boolean;
}

export interface TdrCapacitanceProbeEval {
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
  readonly activeRegime: TdrCapacitanceProbeOperationalRegime;
  readonly interlockTripped: boolean;
}

export const NOMINAL_SETPOINT_A_12: number = 0.280000;
export const NOMINAL_TOLERANCE_A_12: number = 0.006000;
export const NOMINAL_SETPOINT_B_12: number = 0.220000;
export const PRIMARY_LAW_COEFF_12: number = 2.85000000e-01;
export const SECONDARY_LAW_COEFF_12: number = 9.25000000e+01;

export class TdrCapacitanceProbeDeterministicSimulatorM12S1 {
  private readonly nodeId: string;
  private readonly dtSec: number;
  private readonly setpoint: number;
  private readonly tolerance: number;
  private stateX: [number, number, number, number];
  private covDiag: [number, number, number, number];
  private readonly windowHistory: number[] = [];
  private readonly innovationHistory: number[] = [];
  private consecutiveFaults: number = 0;
  private processedFrames: number = 0;
  private activeRegime: TdrCapacitanceProbeOperationalRegime = "COLD_STANDBY";

  constructor(nodeId: string, dtSec: number = 0.005) {
    this.nodeId = nodeId;
