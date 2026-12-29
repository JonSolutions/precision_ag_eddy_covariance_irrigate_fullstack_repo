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
  readonly controlActuationEffort: number;
  readonly allanVariance: number;
  readonly activeRegime: EddySonicTowerOperationalRegime;
  readonly interlockTripped: boolean;
}

export const NOMINAL_SETPOINT_A_11: number = 6.450000;
export const NOMINAL_TOLERANCE_A_11: number = 0.120000;
export const NOMINAL_SETPOINT_B_11: number = 3.850000;
export const PRIMARY_LAW_COEFF_11: number = 6.45000000e+00;
export const SECONDARY_LAW_COEFF_11: number = 2.20000000e-01;

export class EddySonicTowerDeterministicSimulatorM11S1 {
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
  private activeRegime: EddySonicTowerOperationalRegime = "COLD_STANDBY";

  constructor(nodeId: string, dtSec: number = 0.005) {
    this.nodeId = nodeId;
    this.dtSec = Math.max(dtSec, 1e-5);
    this.setpoint = 6.450000;
    this.tolerance = 0.120000;
    this.stateX = [6.450000, 0.0, 0.967500, 1.0];
    this.covDiag = [0.120000, 0.060000, 0.096000, 0.01];
  }

  public validatePacket(pkt: EddySonicTowerPacket): boolean {
    if (pkt.epochMs <= 0) return false;
    if (!Number.isFinite(pkt.latent_heat_le_wm2)) return false;
    if (!Number.isFinite(pkt.reference_eto_mm_day)) return false;
    if (!Number.isFinite(pkt.ndre_chlorophyll_idx)) return false;
    if (!Number.isFinite(pkt.cumulative_gdd_c)) return false;
    if (pkt.harmonicDistortion < 0 || pkt.harmonicDistortion > 1) return false;
    return pkt.ambientStressFactor > 0;
  }

  public stepFilter(pkt: EddySonicTowerPacket): EddySonicTowerEval {
    this.processedFrames += 1;
    if (!this.validatePacket(pkt)) {
      this.consecutiveFaults += 1;
      this.activeRegime = "DEGRADED_FALLBACK";
      return {
        nodeId: this.nodeId,
