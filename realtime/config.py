"""
Central configuration for the real-time violence detection and alert module.

Reuses shared preprocessing constants from `src/preprocess.py` so live inference
matches Akshay's shared training/evaluation pipeline.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from preprocess import MEAN as SHARED_MEAN, NUM_FRAMES as SHARED_NUM_FRAMES, SIZE as SHARED_SIZE, STD as SHARED_STD


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _load_dotenv_file(env_path: Path) -> None:
    """Lightweight .env loader (no external python-dotenv dependency required)."""
    if not env_path.is_file():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, value = stripped.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass
class RealtimeConfig:
    """Configuration for camera capture, sliding window, model, and alerts."""

    # Camera / Stream
    webcam_index: int = 0
    rtsp_url: str = ""
    camera_source: str = "0"
    camera_id: str = "CAM-01"
    reconnect_delay_seconds: float = 2.0
    max_reconnect_attempts: int = 0  # 0 = retry until stopped

    # Sliding Window (reusing shared src/preprocess.py dimensions)
    frame_count: int = SHARED_NUM_FRAMES
    frame_stride: int = 8
    image_size: int = SHARED_SIZE
    mean: tuple = tuple(float(x) for x in SHARED_MEAN)
    std: tuple = tuple(float(x) for x in SHARED_STD)

    # Alert Decision Logic
    confidence_threshold: float = 0.80
    consecutive_clips_required: int = 3
    alert_cooldown_seconds: float = 60.0

    # Model Selection ("dummy", "3dcnn", "twostream")
    selected_model: str = "dummy"
    weights_path: str = ""
    device: str = "auto"
    dummy_motion_threshold: float = 0.045
    dummy_sensitivity: float = 120.0

    # Event Recording & CSV Logging
    events_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "results" / "events")
    event_log_csv: Path = field(default_factory=lambda: PROJECT_ROOT / "results" / "event_logs.csv")
    clip_fps: float = 15.0
    pre_event_buffer_size: int = 48

    # Alert Channels
    email_enabled: bool = False
    sms_enabled: bool = False
    sound_enabled: bool = True
    alarm_duration_seconds: float = 1.2
    async_alert_dispatch: bool = True

    # SMTP Settings (never hardcoded)
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_use_tls: bool = True
    alert_email_from: str = ""
    alert_email_to: str = ""

    # SMS Gateway Settings (never hardcoded)
    sms_gateway_url: str = ""
    sms_api_key: str = ""
    sms_auth_token: str = ""
    sms_from: str = ""
    sms_to: str = ""

    def resolve_source(self) -> str:
        """Return RTSP URL if set, else explicit camera_source or webcam index."""
        if self.rtsp_url:
            return self.rtsp_url
        if self.camera_source:
            return self.camera_source
        return str(self.webcam_index)


def load_config(env_file: Optional[Path] = None) -> RealtimeConfig:
    """Load `RealtimeConfig` from `.env` (if present) and environment variables."""
    _load_dotenv_file(env_file or (PROJECT_ROOT / ".env"))

    webcam_idx = int(os.environ.get("REALTIME_WEBCAM_INDEX", "0"))
    rtsp_url = os.environ.get("REALTIME_RTSP_URL", "")
    cam_source = os.environ.get("REALTIME_CAMERA_SOURCE", rtsp_url or str(webcam_idx))

    return RealtimeConfig(
        webcam_index=webcam_idx,
        rtsp_url=rtsp_url,
        camera_source=cam_source,
        camera_id=os.environ.get("REALTIME_CAMERA_ID", "CAM-01"),
        frame_count=int(os.environ.get("REALTIME_FRAME_COUNT", str(SHARED_NUM_FRAMES))),
        frame_stride=int(os.environ.get("REALTIME_FRAME_STRIDE", "8")),
        image_size=int(os.environ.get("REALTIME_IMAGE_SIZE", str(SHARED_SIZE))),
        confidence_threshold=float(os.environ.get("REALTIME_CONFIDENCE_THRESHOLD", "0.80")),
        consecutive_clips_required=int(os.environ.get("REALTIME_CONSECUTIVE_CLIPS", "3")),
        alert_cooldown_seconds=float(os.environ.get("REALTIME_ALERT_COOLDOWN_SECONDS", "60")),
        selected_model=os.environ.get("REALTIME_MODEL", "dummy"),
        weights_path=os.environ.get("REALTIME_WEIGHTS_PATH", ""),
        device=os.environ.get("REALTIME_DEVICE", "auto"),
        email_enabled=_env_bool("REALTIME_EMAIL_ENABLED", False),
        sms_enabled=_env_bool("REALTIME_SMS_ENABLED", False),
        sound_enabled=_env_bool("REALTIME_SOUND_ENABLED", True),
        alarm_duration_seconds=float(os.environ.get("REALTIME_ALARM_DURATION", "1.2")),
        smtp_host=os.environ.get("SMTP_HOST", ""),
        smtp_port=int(os.environ.get("SMTP_PORT", "587")),
        smtp_user=os.environ.get("SMTP_USERNAME") or os.environ.get("SMTP_USER", ""),
        smtp_password=os.environ.get("SMTP_PASSWORD", ""),
        smtp_use_tls=_env_bool("SMTP_USE_TLS", True),
        alert_email_from=os.environ.get("ALERT_EMAIL_FROM", ""),
        alert_email_to=os.environ.get("ALERT_EMAIL_TO", ""),
        sms_gateway_url=os.environ.get("SMS_GATEWAY_URL", ""),
        sms_api_key=os.environ.get("SMS_API_KEY", ""),
        sms_auth_token=os.environ.get("SMS_AUTH_TOKEN", ""),
        sms_from=os.environ.get("SMS_FROM", ""),
        sms_to=os.environ.get("SMS_TO", ""),
    )
