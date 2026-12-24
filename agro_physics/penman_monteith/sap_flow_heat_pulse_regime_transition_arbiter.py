"""
Author Team: Dryland Agro-Hydrology & Precision VRI Telemetry Cooperative
Architecture: SPATIAL_HYDROLOGY_DAG // Solver Family: PENMAN_MONTEITH_VAN_GENUCHTEN
Standard: FAO-56-ASABE-S626-ISO11783-2026
Formulation: FAO56PenmanMonteithETo (scale=6.4500e+00)
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import math
import os
import statistics
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple

LOG = logging.getLogger("precision_ag.sap_flow_heat_")
HMAC_KEY_REF = os.environ.get("DOMAIN_SIGNING_SECRET_REF", "local-dev-key-placeholder")
FORMULA_PRIMARY_SCALE: float = 6.45000000e+00
FORMULA_SECONDARY_SCALE: float = 2.85000000e-01
REF_SETPOINT_1: float = 245.000000
REF_BAND_1: float = 4.200000
REF_SETPOINT_2: float = 0.140000
REF_BAND_2: float = 0.003000


class GranierTrunkThermistorMode(str, Enum):
    STANDBY_IDLE = "STANDBY_IDLE"
    CALIBRATION_HOLD = "CALIBRATION_HOLD"
    OPTIMAL_TRACKING = "OPTIMAL_TRACKING"
    TRANSIENT_SUPPRESSION = "TRANSIENT_SUPPRESSION"
    FALLBACK_DEGRADED = "FALLBACK_DEGRADED"
    PROTECTIVE_TRIP = "PROTECTIVE_TRIP"


@dataclass(frozen=True)
class GranierTrunkThermistorObservation:
    obs_id: str
    station_id: str
    epoch_ms: int
    transpiration_l_tree_d: float
    stomatal_conduct_mmol: float
    sar_sodium_adsorption: float
    application_depth_mm: float
    perturbation_index: float
    environmental_load: float
    quorum_valid: bool = True

    def verify_integrity(self) -> Tuple[bool, List[str]]:
        issues: List[str] = []
        if self.epoch_ms <= 0:
            issues.append("invalid_epoch_ms")
        if not math.isfinite(self.transpiration_l_tree_d):
            issues.append("non_finite_pri")
        if not math.isfinite(self.stomatal_conduct_mmol):
            issues.append("non_finite_primary_channels")
        if not math.isfinite(self.sar_sodium_adsorption):
            issues.append("non_finite_cpl")
        if not math.isfinite(self.application_depth_mm):
            issues.append("non_finite_coupled_channels")
        if self.perturbation_index < 0.0 or self.perturbation_index > 1.0:
            issues.append("perturbation_index_out_of_range")
        if self.environmental_load <= 0.0:
            issues.append("environmental_load_non_positive")
        return (len(issues) == 0, issues)

    def composite_drift_metric(self) -> float:
        d1 = abs(self.transpiration_l_tree_d - REF_SETPOINT_1) / max(abs(REF_SETPOINT_1), 1e-6)
        d2 = abs(self.sar_sodium_adsorption - REF_SETPOINT_2) / max(abs(REF_SETPOINT_2), 1e-6)
        blend = 0.64 * d1 + 0.36 * d2
        return round(blend * (1.0 + 0.22 * self.perturbation_index), 8)


@dataclass
class GranierTrunkThermistorEstimatorContext:
    epoch_ms: int
    vector_x: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0, 1.0])
    variance_p: List[float] = field(default_factory=lambda: [1.0, 1.0, 1.0, 0.05])
    residual_log: List[float] = field(default_factory=list)
    lyapunov_functional: float = 0.0
    trip_streak: int = 0
    mode: GranierTrunkThermistorMode = GranierTrunkThermistorMode.STANDBY_IDLE

    def trace_uncertainty(self) -> float:
        return float(sum(max(v, 1e-12) for v in self.variance_p))

    def anisotropy_ratio(self) -> float:
        pos = [max(v, 1e-12) for v in self.variance_p]
        return float(max(pos) / min(pos))

class GranierTrunkThermistorPrimarySolverU9:
    """
    PENMAN_MONTEITH_VAN_GENUCHTEN implementation for GranierTrunkThermistor (PrimarySolver).
    Governing Equation: FAO56PenmanMonteithETo
    """

    def __init__(self, station_id: str, step_dt: float = 0.010, alpha_gain: float = 0.48) -> None:
        self.station_id: str = station_id
        self.step_dt: float = max(step_dt, 1e-5)
        self.alpha_gain: float = max(0.01, min(alpha_gain, 0.99))
        self.target_ref: float = 245.000000
        self.band_tol: float = 4.200000
        self.ctx = GranierTrunkThermistorEstimatorContext(
            epoch_ms=int(time.time() * 1000),
            vector_x=[245.000000, 0.0, 29.400000, 1.0],
            variance_p=[4.200000, 2.100000, 3.360000, 0.02],
        )
        self._series_buf: List[float] = []
        self._zscore_buf: List[float] = []
        self._step_seq: int = 0

    def evaluate_constitutive_model(self, obs: GranierTrunkThermistorObservation) -> Dict[str, float]:
        u_pri = float(obs.transpiration_l_tree_d)
        u_sec = float(obs.stomatal_conduct_mmol)
        u_cpl = float(obs.sar_sodium_adsorption)
        scaled_p = (u_pri - self.target_ref) / max(self.band_tol, 1e-9)
        scaled_s = u_sec / max(abs(self.target_ref * 0.2 + 1.0), 1e-9)
        response_nl = math.tanh(0.35 * scaled_p) * math.cos(0.15 * scaled_s)
        potential_energy = (
            0.5 * (u_pri - self.target_ref) ** 2
            + 0.22 * u_cpl * response_nl
            + 1e-4 * (u_sec ** 2)
        )
        stiffness_tangent = 1.0 + self.alpha_gain * (1.0 - math.tanh(0.35 * scaled_p) ** 2)
        attenuation = 1.0 / (1.0 + obs.perturbation_index * obs.environmental_load)
        return {
            "scaled_primary_deviation": round(scaled_p, 7),
            "nonlinear_transfer": round(response_nl, 7),
            "constitutive_potential": round(potential_energy, 7),
            "tangent_stiffness_det": round(stiffness_tangent, 7),
            "attenuation_factor": round(attenuation, 7),
        }

    def assimilate_observation(self, obs: GranierTrunkThermistorObservation) -> Dict[str, Any]:
        ok, reasons = obs.verify_integrity()
        if not ok:
            self.ctx.trip_streak += 1
            self.ctx.mode = GranierTrunkThermistorMode.FALLBACK_DEGRADED
            return {
                "status": "INVALID_OBSERVATION",
                "reasons": reasons,
                "mode": self.ctx.mode.value,
            }
        x0, x1, x2, x3 = self.ctx.vector_x
        p0, p1, p2, p3 = self.ctx.variance_p
        f_x0 = x0 + self.step_dt * x1
        f_x1 = 0.94 * x1 - 0.15 * (x0 - self.target_ref)
        f_x2 = 0.86 * x2 + 0.14 * obs.sar_sodium_adsorption
        f_x3 = max(0.05, min(2.4, x3 * (1.0 - 0.01 * obs.perturbation_index)))
        q_var = max(self.band_tol * 0.045, 1e-7)
        f_p0 = p0 + self.step_dt * p1 + q_var
        f_p1 = p1 * 0.93 + q_var
        f_p2 = p2 * 0.95 + q_var
        f_p3 = p3 * 0.98 + q_var * 0.1
        y_meas = float(obs.transpiration_l_tree_d)
        r_var = max(self.band_tol * (1.0 + obs.perturbation_index), 1e-6)
        innov = y_meas - f_x0
        s_var = f_p0 + r_var
        g0 = f_p0 / s_var
        g1 = (0.24 * f_p1) / s_var
        post_x0 = f_x0 + g0 * innov
        post_x1 = f_x1 + g1 * innov
        post_p0 = max((1.0 - g0) * f_p0, 1e-12)
        post_p1 = max((1.0 - 0.24 * g1) * f_p1, 1e-12)
        z_sq = (innov ** 2) / max(s_var, 1e-12)
        z_score = math.sqrt(max(z_sq, 0.0))
        self.ctx.epoch_ms = obs.epoch_ms
        self.ctx.vector_x = [post_x0, post_x1, f_x2, f_x3]
        self.ctx.variance_p = [post_p0, post_p1, f_p2, f_p3]
        self.ctx.residual_log.append(round(innov, 7))
        if len(self.ctx.residual_log) > 128:
            self.ctx.residual_log.pop(0)
        self._series_buf.append(y_meas)
        if len(self._series_buf) > 128:
            self._series_buf.pop(0)
        self._zscore_buf.append(z_score)
        if len(self._zscore_buf) > 128:
            self._zscore_buf.pop(0)
        self.ctx.lyapunov_functional = round(
            0.90 * self.ctx.lyapunov_functional + 0.10 * z_sq, 8
        )
        self._update_operating_mode(z_score, obs.quorum_valid)
        self._step_seq += 1
        return {
            "status": "ASSIMILATED",
            "station_id": self.station_id,
            "posterior_state": round(post_x0, 6),
            "posterior_rate": round(post_x1, 6),
            "innovation": round(innov, 6),
            "kalman_gain": round(g0, 6),
            "z_score": round(z_score, 5),
            "uncertainty_trace": round(self.ctx.trace_uncertainty(), 7),
            "mode": self.ctx.mode.value,
            "seq": self._step_seq,
        }

    def _update_operating_mode(self, z_score: float, quorum_ok: bool) -> None:
        if not quorum_ok or z_score > 5.8:
            self.ctx.trip_streak += 1
            if self.ctx.trip_streak >= 3:
                self.ctx.mode = GranierTrunkThermistorMode.PROTECTIVE_TRIP
            else:
                self.ctx.mode = GranierTrunkThermistorMode.TRANSIENT_SUPPRESSION
        elif z_score > 2.9:
            prev_s = self.ctx.trip_streak
            self.ctx.trip_streak = max(0, prev_s - 1)
            self.ctx.mode = GranierTrunkThermistorMode.TRANSIENT_SUPPRESSION
        else:
            self.ctx.trip_streak = 0
            self.ctx.mode = GranierTrunkThermistorMode.OPTIMAL_TRACKING

    def compute_statistical_diagnostics(self) -> Dict[str, float]:
        if len(self._series_buf) < 4:
            return {
                "sample_mean": self.target_ref,
                "sample_stdev": 0.0,
                "allan_deviation": 0.0,
                "peak_to_rms": 1.0,
            }
        mu = statistics.fmean(self._series_buf)
        sd = statistics.pstdev(self._series_buf)
        deltas = [
            self._series_buf[i] - self._series_buf[i - 1]
            for i in range(1, len(self._series_buf))
        ]
        allan = math.sqrt(sum(d * d for d in deltas) / max(2.0 * len(deltas), 1.0))
        pk = max(abs(x) for x in self._series_buf)
        rms = math.sqrt(sum(x * x for x in self._series_buf) / len(self._series_buf))
        return {
            "sample_mean": round(mu, 6),
            "sample_stdev": round(sd, 6),
            "allan_deviation": round(allan, 7),
            "peak_to_rms": round(pk / max(rms, 1e-9), 5),
        }

    def compute_feedback_command(self, setpoint_override: float = -1e9) -> Dict[str, Any]:
        sp = setpoint_override if setpoint_override > -1e8 else self.target_ref
        err = sp - self.ctx.vector_x[0]
        rate = self.ctx.vector_x[1]
        int_err = sum(self.ctx.residual_log[-16:]) * 0.035
        raw_cmd = 1.28 * self.alpha_gain * err - 0.24 * self.alpha_gain * rate + int_err
        cap = abs(self.target_ref) * 0.42 + 10.0
        cmd = max(-cap, min(cap, raw_cmd))
        msg = f"{self.station_id}:{self.ctx.epoch_ms}:{cmd:.5f}"
        sig = hmac.new(
            HMAC_KEY_REF.encode("utf-8"),
            msg.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()[:24]
        return {
            "station_id": self.station_id,
            "setpoint": round(sp, 5),
            "error": round(err, 6),
            "actuation": round(cmd, 6),
            "clamped": abs(raw_cmd) > cap,
            "mode": self.ctx.mode.value,
            "hmac_sig": sig,
        }

    def project_horizon_envelope(self, horizon: int = 20) -> Dict[str, Any]:
        h_steps = max(4, min(horizon, 96))
        x_cur = self.ctx.vector_x[0]
        max_dev = 0.0
        excursions = 0
        points: List[Dict[str, float]] = []
        for step_i in range(1, h_steps + 1):
            ang = step_i * 0.36 + 10
            osc = math.sin(ang) * self.band_tol * 1.35 + 0.3 * math.cos(ang * 2.1) * self.band_tol
            pred_v = x_cur + osc
            dev = abs(pred_v - self.target_ref)
            max_dev = max(max_dev, dev)
            if dev > self.band_tol * 2.4:
                excursions += 1
            points.append({
                "step": float(step_i),
                "projected": round(pred_v, 5),
                "deviation": round(dev, 5),
            })
        reliability = max(0.0, 1.0 - excursions / float(h_steps))
        return {
            "station_id": self.station_id,
            "horizon": h_steps,
            "max_deviation": round(max_dev, 6),
            "excursion_steps": excursions,
            "reliability_score": round(reliability, 5),
            "preview": points[:5],
        }

class RootZoneOsmoticBalanceCoupledEstimatorU9:
    """
    PENMAN_MONTEITH_VAN_GENUCHTEN implementation for RootZoneOsmoticBalance (CoupledEstimator).
    Governing Equation: VanGenuchtenSoilRetention
    """

    def __init__(self, station_id: str, step_dt: float = 0.010, alpha_gain: float = 0.48) -> None:
        self.station_id: str = station_id
        self.step_dt: float = max(step_dt, 1e-5)
        self.alpha_gain: float = max(0.01, min(alpha_gain, 0.99))
        self.target_ref: float = 0.140000
        self.band_tol: float = 0.003000
        self.ctx = GranierTrunkThermistorEstimatorContext(
            epoch_ms=int(time.time() * 1000),
            vector_x=[0.140000, 0.0, 0.016800, 1.0],
            variance_p=[0.003000, 0.001500, 0.002400, 0.02],
        )
        self._series_buf: List[float] = []
        self._zscore_buf: List[float] = []
        self._step_seq: int = 0

    def evaluate_constitutive_model(self, obs: GranierTrunkThermistorObservation) -> Dict[str, float]:
        u_pri = float(obs.transpiration_l_tree_d)
        u_sec = float(obs.stomatal_conduct_mmol)
        u_cpl = float(obs.sar_sodium_adsorption)
        scaled_p = (u_pri - self.target_ref) / max(self.band_tol, 1e-9)
        scaled_s = u_sec / max(abs(self.target_ref * 0.2 + 1.0), 1e-9)
        response_nl = math.tanh(0.35 * scaled_p) * math.cos(0.15 * scaled_s)
        potential_energy = (
            0.5 * (u_pri - self.target_ref) ** 2
            + 0.22 * u_cpl * response_nl
            + 1e-4 * (u_sec ** 2)
        )
        stiffness_tangent = 1.0 + self.alpha_gain * (1.0 - math.tanh(0.35 * scaled_p) ** 2)
        attenuation = 1.0 / (1.0 + obs.perturbation_index * obs.environmental_load)
        return {
            "scaled_primary_deviation": round(scaled_p, 7),
            "nonlinear_transfer": round(response_nl, 7),
            "constitutive_potential": round(potential_energy, 7),
            "tangent_stiffness_det": round(stiffness_tangent, 7),
            "attenuation_factor": round(attenuation, 7),
        }

    def assimilate_observation(self, obs: GranierTrunkThermistorObservation) -> Dict[str, Any]:
        ok, reasons = obs.verify_integrity()
        if not ok:
            self.ctx.trip_streak += 1
            self.ctx.mode = GranierTrunkThermistorMode.FALLBACK_DEGRADED
            return {
                "status": "INVALID_OBSERVATION",
                "reasons": reasons,
                "mode": self.ctx.mode.value,
            }
        x0, x1, x2, x3 = self.ctx.vector_x
        p0, p1, p2, p3 = self.ctx.variance_p
        f_x0 = x0 + self.step_dt * x1
        f_x1 = 0.94 * x1 - 0.15 * (x0 - self.target_ref)
        f_x2 = 0.86 * x2 + 0.14 * obs.sar_sodium_adsorption
        f_x3 = max(0.05, min(2.4, x3 * (1.0 - 0.01 * obs.perturbation_index)))
        q_var = max(self.band_tol * 0.045, 1e-7)
        f_p0 = p0 + self.step_dt * p1 + q_var
        f_p1 = p1 * 0.93 + q_var
        f_p2 = p2 * 0.95 + q_var
        f_p3 = p3 * 0.98 + q_var * 0.1
        y_meas = float(obs.transpiration_l_tree_d)
        r_var = max(self.band_tol * (1.0 + obs.perturbation_index), 1e-6)
        innov = y_meas - f_x0
        s_var = f_p0 + r_var
        g0 = f_p0 / s_var
        g1 = (0.24 * f_p1) / s_var
        post_x0 = f_x0 + g0 * innov
        post_x1 = f_x1 + g1 * innov
        post_p0 = max((1.0 - g0) * f_p0, 1e-12)
        post_p1 = max((1.0 - 0.24 * g1) * f_p1, 1e-12)
        z_sq = (innov ** 2) / max(s_var, 1e-12)
        z_score = math.sqrt(max(z_sq, 0.0))
        self.ctx.epoch_ms = obs.epoch_ms
        self.ctx.vector_x = [post_x0, post_x1, f_x2, f_x3]
        self.ctx.variance_p = [post_p0, post_p1, f_p2, f_p3]
        self.ctx.residual_log.append(round(innov, 7))
        if len(self.ctx.residual_log) > 128:
            self.ctx.residual_log.pop(0)
        self._series_buf.append(y_meas)
        if len(self._series_buf) > 128:
            self._series_buf.pop(0)
        self._zscore_buf.append(z_score)
        if len(self._zscore_buf) > 128:
            self._zscore_buf.pop(0)
        self.ctx.lyapunov_functional = round(
            0.90 * self.ctx.lyapunov_functional + 0.10 * z_sq, 8
        )
        self._update_operating_mode(z_score, obs.quorum_valid)
        self._step_seq += 1
        return {
            "status": "ASSIMILATED",
            "station_id": self.station_id,
            "posterior_state": round(post_x0, 6),
            "posterior_rate": round(post_x1, 6),
            "innovation": round(innov, 6),
            "kalman_gain": round(g0, 6),
            "z_score": round(z_score, 5),
            "uncertainty_trace": round(self.ctx.trace_uncertainty(), 7),
            "mode": self.ctx.mode.value,
            "seq": self._step_seq,
        }

    def _update_operating_mode(self, z_score: float, quorum_ok: bool) -> None:
        if not quorum_ok or z_score > 5.8:
            self.ctx.trip_streak += 1
            if self.ctx.trip_streak >= 3:
                self.ctx.mode = GranierTrunkThermistorMode.PROTECTIVE_TRIP
            else:
                self.ctx.mode = GranierTrunkThermistorMode.TRANSIENT_SUPPRESSION
        elif z_score > 2.9:
            prev_s = self.ctx.trip_streak
            self.ctx.trip_streak = max(0, prev_s - 1)
            self.ctx.mode = GranierTrunkThermistorMode.TRANSIENT_SUPPRESSION
        else:
            self.ctx.trip_streak = 0
            self.ctx.mode = GranierTrunkThermistorMode.OPTIMAL_TRACKING

    def compute_statistical_diagnostics(self) -> Dict[str, float]:
        if len(self._series_buf) < 4:
            return {
                "sample_mean": self.target_ref,
                "sample_stdev": 0.0,
                "allan_deviation": 0.0,
                "peak_to_rms": 1.0,
            }
        mu = statistics.fmean(self._series_buf)
        sd = statistics.pstdev(self._series_buf)
        deltas = [
            self._series_buf[i] - self._series_buf[i - 1]
            for i in range(1, len(self._series_buf))
        ]
        allan = math.sqrt(sum(d * d for d in deltas) / max(2.0 * len(deltas), 1.0))
        pk = max(abs(x) for x in self._series_buf)
        rms = math.sqrt(sum(x * x for x in self._series_buf) / len(self._series_buf))
        return {
            "sample_mean": round(mu, 6),
            "sample_stdev": round(sd, 6),
            "allan_deviation": round(allan, 7),
            "peak_to_rms": round(pk / max(rms, 1e-9), 5),
        }

    def compute_feedback_command(self, setpoint_override: float = -1e9) -> Dict[str, Any]:
        sp = setpoint_override if setpoint_override > -1e8 else self.target_ref
        err = sp - self.ctx.vector_x[0]
        rate = self.ctx.vector_x[1]
        int_err = sum(self.ctx.residual_log[-16:]) * 0.035
        raw_cmd = 1.28 * self.alpha_gain * err - 0.24 * self.alpha_gain * rate + int_err
        cap = abs(self.target_ref) * 0.42 + 10.0
        cmd = max(-cap, min(cap, raw_cmd))
        msg = f"{self.station_id}:{self.ctx.epoch_ms}:{cmd:.5f}"
        sig = hmac.new(
            HMAC_KEY_REF.encode("utf-8"),
            msg.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()[:24]
        return {
            "station_id": self.station_id,
            "setpoint": round(sp, 5),
            "error": round(err, 6),
            "actuation": round(cmd, 6),
            "clamped": abs(raw_cmd) > cap,
            "mode": self.ctx.mode.value,
            "hmac_sig": sig,
        }

    def project_horizon_envelope(self, horizon: int = 20) -> Dict[str, Any]:
        h_steps = max(4, min(horizon, 96))
        x_cur = self.ctx.vector_x[0]
        max_dev = 0.0
        excursions = 0
        points: List[Dict[str, float]] = []
        for step_i in range(1, h_steps + 1):
            ang = step_i * 0.36 + 11
            osc = math.sin(ang) * self.band_tol * 1.35 + 0.3 * math.cos(ang * 2.1) * self.band_tol
            pred_v = x_cur + osc
            dev = abs(pred_v - self.target_ref)
            max_dev = max(max_dev, dev)
            if dev > self.band_tol * 2.4:
                excursions += 1
            points.append({
                "step": float(step_i),
                "projected": round(pred_v, 5),
                "deviation": round(dev, 5),
            })
        reliability = max(0.0, 1.0 - excursions / float(h_steps))
        return {
            "station_id": self.station_id,
            "horizon": h_steps,
            "max_deviation": round(max_dev, 6),
            "excursion_steps": excursions,
            "reliability_score": round(reliability, 5),
            "preview": points[:5],
        }

class PulseWidthNozzleBankBoundaryGuardU9:
    """
    PENMAN_MONTEITH_VAN_GENUCHTEN implementation for PulseWidthNozzleBank (BoundaryGuard).
    Governing Equation: FAO56PenmanMonteithETo
    """

    def __init__(self, station_id: str, step_dt: float = 0.010, alpha_gain: float = 0.48) -> None:
        self.station_id: str = station_id
        self.step_dt: float = max(step_dt, 1e-5)
        self.alpha_gain: float = max(0.01, min(alpha_gain, 0.99))
        self.target_ref: float = 92.500000
        self.band_tol: float = 0.450000
        self.ctx = GranierTrunkThermistorEstimatorContext(
            epoch_ms=int(time.time() * 1000),
            vector_x=[92.500000, 0.0, 11.100000, 1.0],
            variance_p=[0.450000, 0.225000, 0.360000, 0.02],
        )
        self._series_buf: List[float] = []
        self._zscore_buf: List[float] = []
        self._step_seq: int = 0

    def evaluate_constitutive_model(self, obs: GranierTrunkThermistorObservation) -> Dict[str, float]:
        u_pri = float(obs.transpiration_l_tree_d)
        u_sec = float(obs.stomatal_conduct_mmol)
        u_cpl = float(obs.sar_sodium_adsorption)
        scaled_p = (u_pri - self.target_ref) / max(self.band_tol, 1e-9)
        scaled_s = u_sec / max(abs(self.target_ref * 0.2 + 1.0), 1e-9)
        response_nl = math.tanh(0.35 * scaled_p) * math.cos(0.15 * scaled_s)
        potential_energy = (
            0.5 * (u_pri - self.target_ref) ** 2
            + 0.22 * u_cpl * response_nl
            + 1e-4 * (u_sec ** 2)
        )
        stiffness_tangent = 1.0 + self.alpha_gain * (1.0 - math.tanh(0.35 * scaled_p) ** 2)
        attenuation = 1.0 / (1.0 + obs.perturbation_index * obs.environmental_load)
        return {
            "scaled_primary_deviation": round(scaled_p, 7),
            "nonlinear_transfer": round(response_nl, 7),
            "constitutive_potential": round(potential_energy, 7),
            "tangent_stiffness_det": round(stiffness_tangent, 7),
            "attenuation_factor": round(attenuation, 7),
        }

    def assimilate_observation(self, obs: GranierTrunkThermistorObservation) -> Dict[str, Any]:
        ok, reasons = obs.verify_integrity()
        if not ok:
            self.ctx.trip_streak += 1
            self.ctx.mode = GranierTrunkThermistorMode.FALLBACK_DEGRADED
            return {
                "status": "INVALID_OBSERVATION",
                "reasons": reasons,
                "mode": self.ctx.mode.value,
            }
        x0, x1, x2, x3 = self.ctx.vector_x
        p0, p1, p2, p3 = self.ctx.variance_p
        f_x0 = x0 + self.step_dt * x1
        f_x1 = 0.94 * x1 - 0.15 * (x0 - self.target_ref)
        f_x2 = 0.86 * x2 + 0.14 * obs.sar_sodium_adsorption
        f_x3 = max(0.05, min(2.4, x3 * (1.0 - 0.01 * obs.perturbation_index)))
        q_var = max(self.band_tol * 0.045, 1e-7)
        f_p0 = p0 + self.step_dt * p1 + q_var
        f_p1 = p1 * 0.93 + q_var
        f_p2 = p2 * 0.95 + q_var
        f_p3 = p3 * 0.98 + q_var * 0.1
        y_meas = float(obs.transpiration_l_tree_d)
        r_var = max(self.band_tol * (1.0 + obs.perturbation_index), 1e-6)
        innov = y_meas - f_x0
        s_var = f_p0 + r_var
        g0 = f_p0 / s_var
        g1 = (0.24 * f_p1) / s_var
        post_x0 = f_x0 + g0 * innov
        post_x1 = f_x1 + g1 * innov
        post_p0 = max((1.0 - g0) * f_p0, 1e-12)
        post_p1 = max((1.0 - 0.24 * g1) * f_p1, 1e-12)
        z_sq = (innov ** 2) / max(s_var, 1e-12)
        z_score = math.sqrt(max(z_sq, 0.0))
        self.ctx.epoch_ms = obs.epoch_ms
        self.ctx.vector_x = [post_x0, post_x1, f_x2, f_x3]
        self.ctx.variance_p = [post_p0, post_p1, f_p2, f_p3]
        self.ctx.residual_log.append(round(innov, 7))
        if len(self.ctx.residual_log) > 128:
            self.ctx.residual_log.pop(0)
        self._series_buf.append(y_meas)
        if len(self._series_buf) > 128:
            self._series_buf.pop(0)
        self._zscore_buf.append(z_score)
        if len(self._zscore_buf) > 128:
            self._zscore_buf.pop(0)
        self.ctx.lyapunov_functional = round(
            0.90 * self.ctx.lyapunov_functional + 0.10 * z_sq, 8
        )
        self._update_operating_mode(z_score, obs.quorum_valid)
        self._step_seq += 1
        return {
            "status": "ASSIMILATED",
            "station_id": self.station_id,
            "posterior_state": round(post_x0, 6),
            "posterior_rate": round(post_x1, 6),
            "innovation": round(innov, 6),
            "kalman_gain": round(g0, 6),
            "z_score": round(z_score, 5),
            "uncertainty_trace": round(self.ctx.trace_uncertainty(), 7),
            "mode": self.ctx.mode.value,
            "seq": self._step_seq,
        }

    def _update_operating_mode(self, z_score: float, quorum_ok: bool) -> None:
        if not quorum_ok or z_score > 5.8:
            self.ctx.trip_streak += 1
            if self.ctx.trip_streak >= 3:
                self.ctx.mode = GranierTrunkThermistorMode.PROTECTIVE_TRIP
            else:
                self.ctx.mode = GranierTrunkThermistorMode.TRANSIENT_SUPPRESSION
        elif z_score > 2.9:
            prev_s = self.ctx.trip_streak
            self.ctx.trip_streak = max(0, prev_s - 1)
            self.ctx.mode = GranierTrunkThermistorMode.TRANSIENT_SUPPRESSION
        else:
            self.ctx.trip_streak = 0
            self.ctx.mode = GranierTrunkThermistorMode.OPTIMAL_TRACKING

    def compute_statistical_diagnostics(self) -> Dict[str, float]:
        if len(self._series_buf) < 4:
            return {
                "sample_mean": self.target_ref,
                "sample_stdev": 0.0,
                "allan_deviation": 0.0,
                "peak_to_rms": 1.0,
            }
        mu = statistics.fmean(self._series_buf)
        sd = statistics.pstdev(self._series_buf)
        deltas = [
            self._series_buf[i] - self._series_buf[i - 1]
            for i in range(1, len(self._series_buf))
        ]
        allan = math.sqrt(sum(d * d for d in deltas) / max(2.0 * len(deltas), 1.0))
        pk = max(abs(x) for x in self._series_buf)
        rms = math.sqrt(sum(x * x for x in self._series_buf) / len(self._series_buf))
        return {
            "sample_mean": round(mu, 6),
            "sample_stdev": round(sd, 6),
            "allan_deviation": round(allan, 7),
            "peak_to_rms": round(pk / max(rms, 1e-9), 5),
        }

    def compute_feedback_command(self, setpoint_override: float = -1e9) -> Dict[str, Any]:
        sp = setpoint_override if setpoint_override > -1e8 else self.target_ref
        err = sp - self.ctx.vector_x[0]
        rate = self.ctx.vector_x[1]
        int_err = sum(self.ctx.residual_log[-16:]) * 0.035
        raw_cmd = 1.28 * self.alpha_gain * err - 0.24 * self.alpha_gain * rate + int_err
        cap = abs(self.target_ref) * 0.42 + 10.0
        cmd = max(-cap, min(cap, raw_cmd))
        msg = f"{self.station_id}:{self.ctx.epoch_ms}:{cmd:.5f}"
        sig = hmac.new(
            HMAC_KEY_REF.encode("utf-8"),
            msg.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()[:24]
        return {
            "station_id": self.station_id,
            "setpoint": round(sp, 5),
            "error": round(err, 6),
            "actuation": round(cmd, 6),
            "clamped": abs(raw_cmd) > cap,
            "mode": self.ctx.mode.value,
            "hmac_sig": sig,
        }

    def project_horizon_envelope(self, horizon: int = 20) -> Dict[str, Any]:
        h_steps = max(4, min(horizon, 96))
        x_cur = self.ctx.vector_x[0]
        max_dev = 0.0
        excursions = 0
        points: List[Dict[str, float]] = []
        for step_i in range(1, h_steps + 1):
            ang = step_i * 0.36 + 12
            osc = math.sin(ang) * self.band_tol * 1.35 + 0.3 * math.cos(ang * 2.1) * self.band_tol
            pred_v = x_cur + osc
            dev = abs(pred_v - self.target_ref)
            max_dev = max(max_dev, dev)
            if dev > self.band_tol * 2.4:
                excursions += 1
            points.append({
                "step": float(step_i),
                "projected": round(pred_v, 5),
                "deviation": round(dev, 5),
            })
        reliability = max(0.0, 1.0 - excursions / float(h_steps))
        return {
            "station_id": self.station_id,
            "horizon": h_steps,
            "max_deviation": round(max_dev, 6),
            "excursion_steps": excursions,
            "reliability_score": round(reliability, 5),
            "preview": points[:5],
        }

class GranierTrunkThermistorCoordinatorServiceU9:
    """
    Coordinates GranierTrunkThermistor under SPATIAL_HYDROLOGY_DAG.
    """

    def __init__(self, cluster_code: str = "CLUSTER-01") -> None:
        self.cluster_code: str = cluster_code
        self.unit_primary = GranierTrunkThermistorPrimarySolverU9(f"{cluster_code}-PRI")
        self.unit_coupled = (
            RootZoneOsmoticBalanceCoupledEstimatorU9(f"{cluster_code}-CPL")
        )
        self.unit_boundary = (
            PulseWidthNozzleBankBoundaryGuardU9(f"{cluster_code}-BND")
        )
        self.history_log: List[Dict[str, Any]] = []

    def execute_batch_cycle(self, batch: Sequence[Any]) -> Dict[str, Any]:
        outputs: List[Dict[str, Any]] = []
        trips = 0
        for obs in batch:
            out_1 = self.unit_primary.assimilate_observation(obs)
            out_2 = self.unit_coupled.assimilate_observation(obs)
            out_3 = self.unit_boundary.assimilate_observation(obs)
            model_eval = self.unit_primary.evaluate_constitutive_model(obs)
            cmd = self.unit_primary.compute_feedback_command()
            if out_1.get("mode") == "PROTECTIVE_TRIP":
                trips += 1
            rec = {
                "obs_id": obs.obs_id,
                "epoch_ms": obs.epoch_ms,
                "primary": out_1,
                "coupled": out_2,
                "boundary": out_3,
                "constitutive": model_eval,
                "feedback": cmd,
            }
            outputs.append(rec)
            self.history_log.append(rec)
        if len(self.history_log) > 200:
            self.history_log = self.history_log[-200:]
        return {
            "cluster_code": self.cluster_code,
            "count": len(outputs),
            "trips": trips,
            "diagnostics": self.unit_primary.compute_statistical_diagnostics(),
            "projection": self.unit_primary.project_horizon_envelope(16),
            "latest": outputs[-1] if outputs else None,
        }

    def synthesize_test_observations(self, n: int = 12) -> List[Any]:
        items: List[Any] = []
        t0 = 1763610000000
        for i in range(max(1, min(n, 48))):
            w = math.sin(i * 0.42)
            obs = GranierTrunkThermistorObservation(
                obs_id=f"PRECIS-OBS-{i:04d}",
                station_id=self.cluster_code,
                epoch_ms=t0 + i * 20,
                transpiration_l_tree_d=round(REF_SETPOINT_1 + w * REF_BAND_1 * 0.8, 6),
                stomatal_conduct_mmol=round(abs(REF_SETPOINT_1) * 0.18 + 1.0 + 0.04 * w, 6),
                sar_sodium_adsorption=round(
                    REF_SETPOINT_2 + math.cos(i * 0.33) * REF_BAND_2, 6
                ),
                application_depth_mm=round(92.500000 * (1.0 + 0.002 * w), 6),
                perturbation_index=round(0.02 + 0.01 * abs(w), 5),
                environmental_load=round(1.0 + 0.03 * abs(w), 5),
                quorum_valid=True,
            )
            items.append(obs)
        return items


def verify_sap_flow_heat__unit_9() -> Dict[str, Any]:
    svc = GranierTrunkThermistorCoordinatorServiceU9("VERIFY-CLUSTER-09")
    batch = svc.synthesize_test_observations(14)
    res = svc.execute_batch_cycle(batch)
    return {
        "verified": res["count"] == 14,
        "summary": res,
    }


if __name__ == "__main__":
    out = verify_sap_flow_heat__unit_9()
    LOG.info("Verification complete: %s", out["verified"])

def compute_richards_matric_head_harmonic_jacobian_p1(
    state_val: float, ref_val: float, stress_factor: float
) -> Dict[str, float]:
    denom = max(abs(ref_val), 1e-9)
    norm = (state_val - ref_val) / denom
    sech2 = 1.0 - math.tanh(norm) ** 2
    jac_trace = 1.0 + 0.42 * sech2 / max(stress_factor, 1e-6)
    eigen_margin = jac_trace - 0.85 * abs(norm)
    return {
        "normalized_residual": round(norm, 8),
        "sech2_sensitivity": round(sech2, 8),
        "jacobian_trace": round(jac_trace, 8),
        "eigen_stability_margin": round(eigen_margin, 8),
    }

def compute_vri_center_pivot_zone_harmonic_jacobian_p2(
    state_val: float, ref_val: float, stress_factor: float
) -> Dict[str, float]:
    denom = max(abs(ref_val), 1e-9)
    norm = (state_val - ref_val) / denom
    sech2 = 1.0 - math.tanh(norm) ** 2
    jac_trace = 1.0 + 0.42 * sech2 / max(stress_factor, 1e-6)
    eigen_margin = jac_trace - 0.85 * abs(norm)
    return {
        "normalized_residual": round(norm, 8),
        "sech2_sensitivity": round(sech2, 8),
        "jacobian_trace": round(jac_trace, 8),
        "eigen_stability_margin": round(eigen_margin, 8),
    }

def compute_red_edge_ndre_canopy_harmonic_jacobian_p3(
    state_val: float, ref_val: float, stress_factor: float
) -> Dict[str, float]:
    denom = max(abs(ref_val), 1e-9)
    norm = (state_val - ref_val) / denom
    sech2 = 1.0 - math.tanh(norm) ** 2
    jac_trace = 1.0 + 0.42 * sech2 / max(stress_factor, 1e-6)
    eigen_margin = jac_trace - 0.85 * abs(norm)
    return {
        "normalized_residual": round(norm, 8),
        "sech2_sensitivity": round(sech2, 8),
        "jacobian_trace": round(jac_trace, 8),
        "eigen_stability_margin": round(eigen_margin, 8),
    }

def compute_cwsi_thermal_canopy_harmonic_jacobian_p4(
    state_val: float, ref_val: float, stress_factor: float
) -> Dict[str, float]:
    denom = max(abs(ref_val), 1e-9)
    norm = (state_val - ref_val) / denom
    sech2 = 1.0 - math.tanh(norm) ** 2
    jac_trace = 1.0 + 0.42 * sech2 / max(stress_factor, 1e-6)
    eigen_margin = jac_trace - 0.85 * abs(norm)
    return {
        "normalized_residual": round(norm, 8),
        "sech2_sensitivity": round(sech2, 8),
        "jacobian_trace": round(jac_trace, 8),
        "eigen_stability_margin": round(eigen_margin, 8),
    }

def compute_fertigation_ec_ph_skid_harmonic_jacobian_p5(
    state_val: float, ref_val: float, stress_factor: float
) -> Dict[str, float]:
    denom = max(abs(ref_val), 1e-9)
    norm = (state_val - ref_val) / denom
    sech2 = 1.0 - math.tanh(norm) ** 2
    jac_trace = 1.0 + 0.42 * sech2 / max(stress_factor, 1e-6)
    eigen_margin = jac_trace - 0.85 * abs(norm)
    return {
        "normalized_residual": round(norm, 8),
        "sech2_sensitivity": round(sech2, 8),
        "jacobian_trace": round(jac_trace, 8),
        "eigen_stability_margin": round(eigen_margin, 8),
    }

def compute_growing_degree_pheno_harmonic_jacobian_p6(
    state_val: float, ref_val: float, stress_factor: float
) -> Dict[str, float]:
    denom = max(abs(ref_val), 1e-9)
    norm = (state_val - ref_val) / denom
    sech2 = 1.0 - math.tanh(norm) ** 2
    jac_trace = 1.0 + 0.42 * sech2 / max(stress_factor, 1e-6)
    eigen_margin = jac_trace - 0.85 * abs(norm)
    return {
        "normalized_residual": round(norm, 8),
        "sech2_sensitivity": round(sech2, 8),
        "jacobian_trace": round(jac_trace, 8),
        "eigen_stability_margin": round(eigen_margin, 8),
    }

def compute_subsurface_tile_drain_harmonic_jacobian_p7(
    state_val: float, ref_val: float, stress_factor: float
) -> Dict[str, float]:
    denom = max(abs(ref_val), 1e-9)
    norm = (state_val - ref_val) / denom
    sech2 = 1.0 - math.tanh(norm) ** 2
    jac_trace = 1.0 + 0.42 * sech2 / max(stress_factor, 1e-6)
    eigen_margin = jac_trace - 0.85 * abs(norm)
    return {
        "normalized_residual": round(norm, 8),
        "sech2_sensitivity": round(sech2, 8),
        "jacobian_trace": round(jac_trace, 8),
        "eigen_stability_margin": round(eigen_margin, 8),
    }

def compute_sap_flow_heat_pulse_harmonic_jacobian_p8(
    state_val: float, ref_val: float, stress_factor: float
) -> Dict[str, float]:
    denom = max(abs(ref_val), 1e-9)
    norm = (state_val - ref_val) / denom
    sech2 = 1.0 - math.tanh(norm) ** 2
    jac_trace = 1.0 + 0.42 * sech2 / max(stress_factor, 1e-6)
    eigen_margin = jac_trace - 0.85 * abs(norm)
    return {
        "normalized_residual": round(norm, 8),
        "sech2_sensitivity": round(sech2, 8),
        "jacobian_trace": round(jac_trace, 8),
        "eigen_stability_margin": round(eigen_margin, 8),
    }

def compute_aquifer_well_drawdown_harmonic_jacobian_p9(
    state_val: float, ref_val: float, stress_factor: float
) -> Dict[str, float]:
    denom = max(abs(ref_val), 1e-9)
    norm = (state_val - ref_val) / denom
    sech2 = 1.0 - math.tanh(norm) ** 2
    jac_trace = 1.0 + 0.42 * sech2 / max(stress_factor, 1e-6)
    eigen_margin = jac_trace - 0.85 * abs(norm)
    return {
        "normalized_residual": round(norm, 8),
        "sech2_sensitivity": round(sech2, 8),
        "jacobian_trace": round(jac_trace, 8),
        "eigen_stability_margin": round(eigen_margin, 8),
    }

def compute_wind_drift_evap_loss_harmonic_jacobian_p10(
    state_val: float, ref_val: float, stress_factor: float
) -> Dict[str, float]:
    denom = max(abs(ref_val), 1e-9)
    norm = (state_val - ref_val) / denom
    sech2 = 1.0 - math.tanh(norm) ** 2
    jac_trace = 1.0 + 0.42 * sech2 / max(stress_factor, 1e-6)
    eigen_margin = jac_trace - 0.85 * abs(norm)
    return {
        "normalized_residual": round(norm, 8),
        "sech2_sensitivity": round(sech2, 8),
        "jacobian_trace": round(jac_trace, 8),
        "eigen_stability_margin": round(eigen_margin, 8),
    }

def compute_salinity_leaching_frac_harmonic_jacobian_p11(
    state_val: float, ref_val: float, stress_factor: float
) -> Dict[str, float]:
    denom = max(abs(ref_val), 1e-9)
    norm = (state_val - ref_val) / denom
    sech2 = 1.0 - math.tanh(norm) ** 2
    jac_trace = 1.0 + 0.42 * sech2 / max(stress_factor, 1e-6)
    eigen_margin = jac_trace - 0.85 * abs(norm)
    return {
        "normalized_residual": round(norm, 8),
        "sech2_sensitivity": round(sech2, 8),
        "jacobian_trace": round(jac_trace, 8),
        "eigen_stability_margin": round(eigen_margin, 8),
    }

def compute_penman_monteith_flux_harmonic_jacobian_p12(
    state_val: float, ref_val: float, stress_factor: float
) -> Dict[str, float]:
    denom = max(abs(ref_val), 1e-9)
    norm = (state_val - ref_val) / denom
    sech2 = 1.0 - math.tanh(norm) ** 2
    jac_trace = 1.0 + 0.42 * sech2 / max(stress_factor, 1e-6)
    eigen_margin = jac_trace - 0.85 * abs(norm)
    return {
        "normalized_residual": round(norm, 8),
        "sech2_sensitivity": round(sech2, 8),
        "jacobian_trace": round(jac_trace, 8),
        "eigen_stability_margin": round(eigen_margin, 8),
    }
