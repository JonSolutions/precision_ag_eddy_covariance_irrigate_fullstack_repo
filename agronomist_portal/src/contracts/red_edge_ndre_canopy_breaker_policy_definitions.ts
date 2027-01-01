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
    this.dtSec = Math.max(dtSec, 1e-5);
    this.setpoint = 0.280000;
    this.tolerance = 0.006000;
    this.stateX = [0.280000, 0.0, 0.042000, 1.0];
    this.covDiag = [0.006000, 0.003000, 0.004800, 0.01];
  }

  public validatePacket(pkt: TdrCapacitanceProbePacket): boolean {
    if (pkt.epochMs <= 0) return false;
    if (!Number.isFinite(pkt.matric_suction_kpa)) return false;
    if (!Number.isFinite(pkt.volumetric_theta_m3_m3)) return false;
    if (!Number.isFinite(pkt.canopy_minus_air_c)) return false;
    if (!Number.isFinite(pkt.drainage_outflow_l_s)) return false;
    if (pkt.harmonicDistortion < 0 || pkt.harmonicDistortion > 1) return false;
    return pkt.ambientStressFactor > 0;
  }

  public stepFilter(pkt: TdrCapacitanceProbePacket): TdrCapacitanceProbeEval {
    this.processedFrames += 1;
    if (!this.validatePacket(pkt)) {
      this.consecutiveFaults += 1;
      this.activeRegime = "DEGRADED_FALLBACK";
      return {
        nodeId: this.nodeId,
        epochMs: pkt.epochMs,
        posteriorEstimate: this.stateX[0],
        posteriorVelocity: this.stateX[1],
        innovationResidual: 0,
        kalmanGain: 0,
        mahalanobisDistance: 99.9,
        helmholtzEnergy: 0,
        controlActuationEffort: 0,
        allanVariance: this.computeAllanVariance(),
        activeRegime: this.activeRegime,
        interlockTripped: true,
      };
    }
    const predX0 = this.stateX[0] + this.dtSec * this.stateX[1];
    const predX1 = 0.95 * this.stateX[1] - 0.14 * (this.stateX[0] - this.setpoint);
    const predX2 = 0.88 * this.stateX[2] + 0.12 * pkt.canopy_minus_air_c;
    const dampX3 = this.stateX[3] * (1 - 0.01 * pkt.harmonicDistortion);
    const predX3 = Math.max(0.05, Math.min(2.5, dampX3));
    const qNoise = Math.max(this.tolerance * 0.04, 1e-8);
    const predP0 = this.covDiag[0] + this.dtSec * this.covDiag[1] + qNoise;
    const predP1 = this.covDiag[1] * 0.94 + qNoise;
    const predP2 = this.covDiag[2] * 0.95 + qNoise;
    const predP3 = this.covDiag[3] * 0.98 + qNoise * 0.1;
    const measZ = pkt.matric_suction_kpa;
    const rNoise = Math.max(this.tolerance * (1 + pkt.harmonicDistortion), 1e-7);
    const innov = measZ - predX0;
    const sCov = predP0 + rNoise;
    const k0 = predP0 / sCov;
    const k1 = (0.25 * predP1) / sCov;
    this.stateX = [predX0 + k0 * innov, predX1 + k1 * innov, predX2, predX3];
    this.covDiag = [
      Math.max((1 - k0) * predP0, 1e-12),
      Math.max((1 - 0.25 * k1) * predP1, 1e-12),
      predP2,
      predP3,
    ];
    this.windowHistory.push(measZ);
    if (this.windowHistory.length > 128) this.windowHistory.shift();
    this.innovationHistory.push(innov);
    if (this.innovationHistory.length > 128) this.innovationHistory.shift();
    const mDist = Math.sqrt((innov * innov) / Math.max(sCov, 1e-12));
    this.updateRegime(mDist, pkt.redundantChannelHealthy);
    const energy = this.computeHelmholtzEnergy(pkt);
    const effort = this.computeControlActuation();
    return {
      nodeId: this.nodeId,
      epochMs: pkt.epochMs,
      posteriorEstimate: Number(this.stateX[0].toFixed(7)),
      posteriorVelocity: Number(this.stateX[1].toFixed(7)),
      innovationResidual: Number(innov.toFixed(7)),
      kalmanGain: Number(k0.toFixed(7)),
      mahalanobisDistance: Number(mDist.toFixed(7)),
      helmholtzEnergy: Number(energy.toFixed(7)),
      controlActuationEffort: Number(effort.toFixed(7)),
      allanVariance: Number(this.computeAllanVariance().toFixed(8)),
      activeRegime: this.activeRegime,
      interlockTripped: this.activeRegime === "INTERLOCK_SCRAM_LATCHED",
    };
  }

  private updateRegime(mDist: number, healthy: boolean): void {
    if (!healthy || mDist > 6.0) {
      this.consecutiveFaults += 1;
      this.activeRegime =
        this.consecutiveFaults >= 3 ? "INTERLOCK_SCRAM_LATCHED" : "HIGH_GRADIENT_DAMPING";
    } else if (mDist > 3.0) {
      this.consecutiveFaults = Math.max(0, this.consecutiveFaults - 1);
      this.activeRegime = "HIGH_GRADIENT_DAMPING";
    } else {
      this.consecutiveFaults = 0;
      this.activeRegime = "CLOSED_LOOP_NOMINAL";
    }
  }

  public computeHelmholtzEnergy(pkt: TdrCapacitanceProbePacket): number {
    const p = pkt.matric_suction_kpa;
    const s = pkt.volumetric_theta_m3_m3;
    const c = pkt.canopy_minus_air_c;
    const normP = p / Math.max(Math.abs(this.setpoint), 1e-9);
    const nl = Math.tanh(normP - 1.0);
    const diff = p - this.setpoint;
    return 0.5 * diff * diff + 0.18 * c * nl + PRIMARY_LAW_COEFF_12 * s * s;
  }

  public computeControlActuation(): number {
    const err = this.setpoint - this.stateX[0];
    const vel = this.stateX[1];
    const tail = this.innovationHistory.slice(-16);
    const intSum = tail.reduce((acc, v) => acc + v, 0);
    const raw = 0.58 * err - 0.14 * vel + 0.03 * intSum;
    const limit = Math.abs(this.setpoint) * 0.45 + 5.0;
    return Math.max(-limit, Math.min(limit, raw));
  }

  public computeAllanVariance(): number {
    if (this.windowHistory.length < 3) return 0;
    let acc = 0;
    for (let i = 1; i < this.windowHistory.length; i += 1) {
      const d = this.windowHistory[i] - this.windowHistory[i - 1];
      acc += d * d;
    }
    return acc / (2 * (this.windowHistory.length - 1));
  }

  public generateSyntheticStream(steps: number = 24): TdrCapacitanceProbeEval[] {
    const results: TdrCapacitanceProbeEval[] = [];
    const baseEpoch = 1763510000000;
    for (let k = 0; k < steps; k += 1) {
      const phase = k * 0.39;
      const pkt: TdrCapacitanceProbePacket = {
        packetId: `PRECISIO-${k + 1}`,
        facilityNodeId: this.nodeId,
        epochMs: baseEpoch + k * 25,
        matric_suction_kpa: this.setpoint + Math.sin(phase) * this.tolerance * 0.8,
        volumetric_theta_m3_m3: this.setpoint * 0.22 + 1.0 + 0.04 * Math.cos(phase),
        canopy_minus_air_c: NOMINAL_SETPOINT_B_12 + Math.cos(phase) * 0.008000,
        drainage_outflow_l_s: 4.200000 * (1 + 0.002 * Math.sin(phase)),
        harmonicDistortion: 0.02 + 0.008 * Math.abs(Math.sin(phase)),
        ambientStressFactor: 1.0 + 0.03 * Math.abs(Math.cos(phase)),
        redundantChannelHealthy: true,
      };
      results.push(this.stepFilter(pkt));
    }
    return results;
  }
}

export class InfraredRadiometerBoomDeterministicSimulatorM12S2 {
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
    this.dtSec = Math.max(dtSec, 1e-5);
    this.setpoint = 0.220000;
    this.tolerance = 0.008000;
    this.stateX = [0.220000, 0.0, 0.033000, 1.0];
    this.covDiag = [0.008000, 0.004000, 0.006400, 0.01];
  }

  public validatePacket(pkt: TdrCapacitanceProbePacket): boolean {
    if (pkt.epochMs <= 0) return false;
    if (!Number.isFinite(pkt.matric_suction_kpa)) return false;
    if (!Number.isFinite(pkt.volumetric_theta_m3_m3)) return false;
    if (!Number.isFinite(pkt.canopy_minus_air_c)) return false;
    if (!Number.isFinite(pkt.drainage_outflow_l_s)) return false;
    if (pkt.harmonicDistortion < 0 || pkt.harmonicDistortion > 1) return false;
    return pkt.ambientStressFactor > 0;
  }

  public stepFilter(pkt: TdrCapacitanceProbePacket): TdrCapacitanceProbeEval {
    this.processedFrames += 1;
    if (!this.validatePacket(pkt)) {
      this.consecutiveFaults += 1;
      this.activeRegime = "DEGRADED_FALLBACK";
      return {
        nodeId: this.nodeId,
        epochMs: pkt.epochMs,
        posteriorEstimate: this.stateX[0],
        posteriorVelocity: this.stateX[1],
        innovationResidual: 0,
        kalmanGain: 0,
        mahalanobisDistance: 99.9,
        helmholtzEnergy: 0,
        controlActuationEffort: 0,
        allanVariance: this.computeAllanVariance(),
        activeRegime: this.activeRegime,
        interlockTripped: true,
      };
    }
    const predX0 = this.stateX[0] + this.dtSec * this.stateX[1];
    const predX1 = 0.95 * this.stateX[1] - 0.14 * (this.stateX[0] - this.setpoint);
    const predX2 = 0.88 * this.stateX[2] + 0.12 * pkt.canopy_minus_air_c;
    const dampX3 = this.stateX[3] * (1 - 0.01 * pkt.harmonicDistortion);
    const predX3 = Math.max(0.05, Math.min(2.5, dampX3));
    const qNoise = Math.max(this.tolerance * 0.04, 1e-8);
    const predP0 = this.covDiag[0] + this.dtSec * this.covDiag[1] + qNoise;
    const predP1 = this.covDiag[1] * 0.94 + qNoise;
    const predP2 = this.covDiag[2] * 0.95 + qNoise;
    const predP3 = this.covDiag[3] * 0.98 + qNoise * 0.1;
    const measZ = pkt.matric_suction_kpa;
    const rNoise = Math.max(this.tolerance * (1 + pkt.harmonicDistortion), 1e-7);
    const innov = measZ - predX0;
    const sCov = predP0 + rNoise;
    const k0 = predP0 / sCov;
    const k1 = (0.25 * predP1) / sCov;
    this.stateX = [predX0 + k0 * innov, predX1 + k1 * innov, predX2, predX3];
    this.covDiag = [
      Math.max((1 - k0) * predP0, 1e-12),
      Math.max((1 - 0.25 * k1) * predP1, 1e-12),
      predP2,
      predP3,
    ];
    this.windowHistory.push(measZ);
    if (this.windowHistory.length > 128) this.windowHistory.shift();
    this.innovationHistory.push(innov);
    if (this.innovationHistory.length > 128) this.innovationHistory.shift();
    const mDist = Math.sqrt((innov * innov) / Math.max(sCov, 1e-12));
    this.updateRegime(mDist, pkt.redundantChannelHealthy);
    const energy = this.computeHelmholtzEnergy(pkt);
    const effort = this.computeControlActuation();
    return {
      nodeId: this.nodeId,
      epochMs: pkt.epochMs,
      posteriorEstimate: Number(this.stateX[0].toFixed(7)),
      posteriorVelocity: Number(this.stateX[1].toFixed(7)),
      innovationResidual: Number(innov.toFixed(7)),
      kalmanGain: Number(k0.toFixed(7)),
      mahalanobisDistance: Number(mDist.toFixed(7)),
      helmholtzEnergy: Number(energy.toFixed(7)),
      controlActuationEffort: Number(effort.toFixed(7)),
      allanVariance: Number(this.computeAllanVariance().toFixed(8)),
      activeRegime: this.activeRegime,
      interlockTripped: this.activeRegime === "INTERLOCK_SCRAM_LATCHED",
    };
  }

  private updateRegime(mDist: number, healthy: boolean): void {
    if (!healthy || mDist > 6.0) {
      this.consecutiveFaults += 1;
      this.activeRegime =
        this.consecutiveFaults >= 3 ? "INTERLOCK_SCRAM_LATCHED" : "HIGH_GRADIENT_DAMPING";
    } else if (mDist > 3.0) {
      this.consecutiveFaults = Math.max(0, this.consecutiveFaults - 1);
      this.activeRegime = "HIGH_GRADIENT_DAMPING";
    } else {
      this.consecutiveFaults = 0;
      this.activeRegime = "CLOSED_LOOP_NOMINAL";
    }
  }

  public computeHelmholtzEnergy(pkt: TdrCapacitanceProbePacket): number {
    const p = pkt.matric_suction_kpa;
    const s = pkt.volumetric_theta_m3_m3;
    const c = pkt.canopy_minus_air_c;
    const normP = p / Math.max(Math.abs(this.setpoint), 1e-9);
    const nl = Math.tanh(normP - 1.0);
    const diff = p - this.setpoint;
    return 0.5 * diff * diff + 0.18 * c * nl + PRIMARY_LAW_COEFF_12 * s * s;
  }

  public computeControlActuation(): number {
    const err = this.setpoint - this.stateX[0];
    const vel = this.stateX[1];
    const tail = this.innovationHistory.slice(-16);
    const intSum = tail.reduce((acc, v) => acc + v, 0);
    const raw = 0.58 * err - 0.14 * vel + 0.03 * intSum;
    const limit = Math.abs(this.setpoint) * 0.45 + 5.0;
    return Math.max(-limit, Math.min(limit, raw));
  }

  public computeAllanVariance(): number {
    if (this.windowHistory.length < 3) return 0;
    let acc = 0;
    for (let i = 1; i < this.windowHistory.length; i += 1) {
      const d = this.windowHistory[i] - this.windowHistory[i - 1];
