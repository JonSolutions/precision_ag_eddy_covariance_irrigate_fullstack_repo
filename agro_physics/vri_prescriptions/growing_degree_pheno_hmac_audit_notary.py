"""
Author Team: Dryland Agro-Hydrology & Precision VRI Telemetry Cooperative
Architecture: SPATIAL_HYDROLOGY_DAG // Solver Family: PENMAN_MONTEITH_VAN_GENUCHTEN
Standard: FAO-56-ASABE-S626-ISO11783-2026
Formulation: IdsoJacksonCWSIIndex (scale=2.2000e-01)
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

LOG = logging.getLogger("precision_ag.growing_degree")
HMAC_KEY_REF = os.environ.get("DOMAIN_SIGNING_SECRET_REF", "local-dev-key-placeholder")
FORMULA_PRIMARY_SCALE: float = 2.20000000e-01
FORMULA_SECONDARY_SCALE: float = 9.25000000e+01
REF_SETPOINT_1: float = 1.150000
REF_BAND_1: float = 0.015000
REF_SETPOINT_2: float = 48.500000
REF_BAND_2: float = 0.350000


class ThermalTimeAccumulatorMode(str, Enum):
    STANDBY_IDLE = "STANDBY_IDLE"
    CALIBRATION_HOLD = "CALIBRATION_HOLD"
    OPTIMAL_TRACKING = "OPTIMAL_TRACKING"
    TRANSIENT_SUPPRESSION = "TRANSIENT_SUPPRESSION"
    FALLBACK_DEGRADED = "FALLBACK_DEGRADED"
    PROTECTIVE_TRIP = "PROTECTIVE_TRIP"


@dataclass(frozen=True)
class ThermalTimeAccumulatorObservation:
    obs_id: str
    station_id: str
    epoch_ms: int
    cumulative_gdd_c: float
    crop_coeff_kc_stage: float
    dynamic_water_level_m: float
    latent_heat_le_wm2: float
    perturbation_index: float
    environmental_load: float
    quorum_valid: bool = True

    def verify_integrity(self) -> Tuple[bool, List[str]]:
        issues: List[str] = []
        if self.epoch_ms <= 0:
            issues.append("invalid_epoch_ms")
        if not math.isfinite(self.cumulative_gdd_c):
            issues.append("non_finite_pri")
        if not math.isfinite(self.crop_coeff_kc_stage):
            issues.append("non_finite_primary_channels")
        if not math.isfinite(self.dynamic_water_level_m):
            issues.append("non_finite_cpl")
        if not math.isfinite(self.latent_heat_le_wm2):
            issues.append("non_finite_coupled_channels")
        if self.perturbation_index < 0.0 or self.perturbation_index > 1.0:
            issues.append("perturbation_index_out_of_range")
        if self.environmental_load <= 0.0:
            issues.append("environmental_load_non_positive")
        return (len(issues) == 0, issues)

    def composite_drift_metric(self) -> float:
        d1 = abs(self.cumulative_gdd_c - REF_SETPOINT_1) / max(abs(REF_SETPOINT_1), 1e-6)
        d2 = abs(self.dynamic_water_level_m - REF_SETPOINT_2) / max(abs(REF_SETPOINT_2), 1e-6)
        blend = 0.64 * d1 + 0.36 * d2
        return round(blend * (1.0 + 0.22 * self.perturbation_index), 8)


@dataclass
