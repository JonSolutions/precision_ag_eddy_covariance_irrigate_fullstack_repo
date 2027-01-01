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
export const PRIMARY_LAW_COEFF_13: number = 2.20000000e-01;
export const SECONDARY_LAW_COEFF_13: number = 6.45000000e+00;

export class PulseWidthNozzleBankDeterministicSimulatorM13S1 {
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
  private activeRegime: PulseWidthNozzleBankOperationalRegime = "COLD_STANDBY";

  constructor(nodeId: string, dtSec: number = 0.005) {
    this.nodeId = nodeId;
    this.dtSec = Math.max(dtSec, 1e-5);
    this.setpoint = 92.500000;
    this.tolerance = 0.450000;
    this.stateX = [92.500000, 0.0, 13.875000, 1.0];
    this.covDiag = [0.450000, 0.225000, 0.360000, 0.01];
  }

  public validatePacket(pkt: PulseWidthNozzleBankPacket): boolean {
    if (pkt.epochMs <= 0) return false;
    if (!Number.isFinite(pkt.application_depth_mm)) return false;
    if (!Number.isFinite(pkt.christiansen_cu_pct)) return false;
    if (!Number.isFinite(pkt.electrical_cond_ds_m)) return false;
    if (!Number.isFinite(pkt.transpiration_l_tree_d)) return false;
    if (pkt.harmonicDistortion < 0 || pkt.harmonicDistortion > 1) return false;
    return pkt.ambientStressFactor > 0;
  }

  public stepFilter(pkt: PulseWidthNozzleBankPacket): PulseWidthNozzleBankEval {
    this.processedFrames += 1;
    if (!this.validatePacket(pkt)) {
      this.consecutiveFaults += 1;
      this.activeRegime = "DEGRADED_FALLBACK";
