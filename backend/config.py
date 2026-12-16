
"""
Configuration settings for the Anomaly Detection backend.
"""

import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class Config:
    """Application configuration."""

    # Flask settings
    SECRET_KEY: str = os.environ.get(
        "SECRET_KEY", "anomaly-detection-secret-key-2024"
    )
    DEBUG: bool = os.environ.get("FLASK_DEBUG", "True").lower() == "true"
    SESSION_COOKIE_HTTPONLY: bool = True
    SESSION_COOKIE_SAMESITE: str = "Lax"

    # Server settings
    HOST: str = os.environ.get("HOST", "0.0.0.0")
    PORT: int = int(os.environ.get("PORT", "5000"))

    # File upload settings
    UPLOAD_FOLDER: str = os.path.join(BASE_DIR, "uploads")
    RESULTS_FOLDER: str = os.path.join(BASE_DIR, "results")
    LOGS_FOLDER: str = os.path.join(BASE_DIR, "logs")
    MAX_CONTENT_LENGTH: int = 500 * 1024 * 1024
    ALLOWED_EXTENSIONS: set = {"mp4", "avi", "mov", "mkv", "wmv", "flv", "webm"}

    # Model settings
    MODEL_PATH: str = os.environ.get(
        "MODEL_PATH", os.path.join(BASE_DIR, "models", "convlstm_model.h5")
    )
    MODEL_MODE: str = os.environ.get("MODEL_MODE", "dummy").strip().lower()
    DUMMY_SCENARIO: str = os.environ.get("DUMMY_SCENARIO", "normal").strip().lower()

    R3D_CHECKPOINT_PATH: str = os.environ.get(
        "R3D_CHECKPOINT_PATH", os.path.join(BASE_DIR, "models", "r3d18_best.pt")
    )
    TWO_STREAM_MODELS_DIR: str = os.environ.get(
        "TWO_STREAM_MODELS_DIR", os.path.join(BASE_DIR, "models")
    )
    MODEL_DEVICE: str = os.environ.get("MODEL_DEVICE", "auto")

    SEQUENCE_LENGTH: int = int(os.environ.get("SEQUENCE_LENGTH", "16"))
    SLIDING_WINDOW_SHIFT: int = int(os.environ.get("SLIDING_WINDOW_SHIFT", "8"))
    SLIDING_WINDOW_OVERLAP: int = max(0, SEQUENCE_LENGTH - SLIDING_WINDOW_SHIFT)
    IMAGE_SIZE: int = int(os.environ.get("IMAGE_SIZE", "64"))
    NUM_CHANNELS: int = 3
    CLASS_LABELS: list = ["Normal Activity", "Fight", "Fall", "Intrusion"]
    NUM_CLASSES: int = 4

    # Detection and confirmation settings
    CONFIDENCE_THRESHOLD: float = float(
        os.environ.get("CONFIDENCE_THRESHOLD", "0.80")
    )
    CONSECUTIVE_CLIPS_REQUIRED: int = int(
        os.environ.get("CONSECUTIVE_CLIPS_REQUIRED", "3")
    )
    ALERT_COOLDOWN_SECONDS: float = float(
        os.environ.get("ALERT_COOLDOWN_SECONDS", "60.0")
    )

    # Real-time camera and buffer settings
    CAMERA_SOURCE: str = os.environ.get("CAMERA_SOURCE", "0")
    FRAME_BUFFER_SIZE: int = int(os.environ.get("FRAME_BUFFER_SIZE", "64"))
    TARGET_CAPTURE_FPS: float = float(os.environ.get("TARGET_CAPTURE_FPS", "15.0"))
    CAMERA_RECONNECT_DELAY: float = float(
        os.environ.get("CAMERA_RECONNECT_DELAY", "2.0")
    )
    CAMERA_MAX_RECONNECT_ATTEMPTS: int = int(
        os.environ.get("CAMERA_MAX_RECONNECT_ATTEMPTS", "0")
    )
    CAMERA_OPEN_TIMEOUT: float = float(
        os.environ.get("CAMERA_OPEN_TIMEOUT", "5.0")
    )

    ANOMALY_CLASSES: list = ["Fight", "Fall", "Intrusion"]

    INTRUSION_ZONE: tuple = tuple(
        float(value.strip())
        for value in os.environ.get(
            "INTRUSION_ZONE", "0.35,0.25,0.65,0.95"
        ).split(",")
    )
    if len(INTRUSION_ZONE) != 4:
        raise ValueError("INTRUSION_ZONE must contain four coordinates.")

    INTRUSION_POSE_CONFIDENCE: float = float(
        os.environ.get("INTRUSION_POSE_CONFIDENCE", "0.5")
    )
    FALL_TORSO_ANGLE_THRESHOLD: float = float(
        os.environ.get("FALL_TORSO_ANGLE_THRESHOLD", "55.0")
    )
    FALL_HIP_MOVEMENT_THRESHOLD: float = float(
        os.environ.get("FALL_HIP_MOVEMENT_THRESHOLD", "0.08")
    )
    FALL_POSE_CONFIDENCE: float = float(
        os.environ.get("FALL_POSE_CONFIDENCE", "0.5")
    )
    FALL_PERSISTENCE_FRAMES: int = int(
        os.environ.get("FALL_PERSISTENCE_FRAMES", "3")
    )
    SEVERITY_MAP: dict = {
        "Fight": "high",
        "Intrusion": "high",
        "Fall": "medium",
        "Normal Activity": "low",
        "NonFight": "low",
    }

    # Event clip recording settings
    EVENTS_FOLDER: str = os.environ.get(
        "EVENTS_FOLDER", os.path.join(BASE_DIR, "results", "events")
    )
    PRE_EVENT_SECONDS: float = float(os.environ.get("PRE_EVENT_SECONDS", "3.0"))
    POST_EVENT_SECONDS: float = float(os.environ.get("POST_EVENT_SECONDS", "5.0"))
    EVENT_CLIP_FPS: float = float(os.environ.get("EVENT_CLIP_FPS", "15.0"))

    # Notification settings
    NOTIFICATION_TEST_MODE: bool = (
        os.environ.get("NOTIFICATION_TEST_MODE", "false").lower() == "true"
    )
    SMTP_HOST: str = os.environ.get("SMTP_HOST", "")
    SMTP_PORT: int = int(os.environ.get("SMTP_PORT", "587"))
    SMTP_USERNAME: str = os.environ.get("SMTP_USERNAME", "")
    SMTP_PASSWORD: str = os.environ.get("SMTP_PASSWORD", "")
    SMTP_USE_TLS: bool = os.environ.get("SMTP_USE_TLS", "true").lower() == "true"
    ALERT_EMAIL_FROM: str = os.environ.get("ALERT_EMAIL_FROM", "")
    ALERT_EMAIL_TO: str = os.environ.get("ALERT_EMAIL_TO", "")

    SMS_GATEWAY_URL: str = os.environ.get("SMS_GATEWAY_URL", "")
    SMS_API_KEY: str = os.environ.get("SMS_API_KEY", "")
    SMS_FROM_NUMBER: str = os.environ.get("SMS_FROM_NUMBER", "")
    SMS_TO_NUMBER: str = os.environ.get("SMS_TO_NUMBER", "")

    # --- Emergency notification providers (all optional) ---
    SMS_PROVIDER: str = os.environ.get("SMS_PROVIDER", "").strip().lower()
    SMS_SENDER_ID: str = os.environ.get("SMS_SENDER_ID", "")
    SMS_ACCOUNT_SID: str = os.environ.get("SMS_ACCOUNT_SID", "")
    SMS_AUTH_TOKEN: str = os.environ.get("SMS_AUTH_TOKEN", "")
    WHATSAPP_PROVIDER: str = os.environ.get("WHATSAPP_PROVIDER", "").strip().lower()
    WHATSAPP_ACCESS_TOKEN: str = os.environ.get("WHATSAPP_ACCESS_TOKEN", "")
    WHATSAPP_PHONE_NUMBER_ID: str = os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "")
    WHATSAPP_TEMPLATE_NAME: str = os.environ.get("WHATSAPP_TEMPLATE_NAME", "")
    WHATSAPP_TEMPLATE_LANG: str = os.environ.get("WHATSAPP_TEMPLATE_LANG", "en")
    EMAIL_PROVIDER: str = os.environ.get("EMAIL_PROVIDER", "smtp").strip().lower()
    EMAIL_FROM_ADDRESS: str = os.environ.get(
        "EMAIL_FROM_ADDRESS", os.environ.get("ALERT_EMAIL_FROM", "")
    )
    BREVO_API_KEY: str = os.environ.get("BREVO_API_KEY", "")
    BREVO_SENDER_EMAIL: str = os.environ.get("BREVO_SENDER_EMAIL", "")
    BREVO_SENDER_NAME: str = os.environ.get("BREVO_SENDER_NAME", "VeoNex")
    DASHBOARD_BASE_URL: str = os.environ.get("DASHBOARD_BASE_URL", "http://localhost:5173").rstrip("/")
    NOTIFICATION_WORKER_ENABLED: bool = (
        os.environ.get("NOTIFICATION_WORKER_ENABLED", "true").lower() == "true"
    )
    NOTIFICATION_MAX_ATTEMPTS: int = int(os.environ.get("NOTIFICATION_MAX_ATTEMPTS", "3"))
    NOTIFICATION_RETRY_DELAY_SECONDS: float = float(
        os.environ.get("NOTIFICATION_RETRY_DELAY_SECONDS", "1.0")
    )
    OTP_TTL_SECONDS: int = int(os.environ.get("OTP_TTL_SECONDS", "600"))
    EMAIL_VERIFY_TTL_SECONDS: int = int(os.environ.get("EMAIL_VERIFY_TTL_SECONDS", "86400"))
    OTP_RESEND_SECONDS: int = int(os.environ.get("OTP_RESEND_SECONDS", "60"))

    ALARM_ENABLED: bool = os.environ.get("ALARM_ENABLED", "true").lower() == "true"
    ALARM_FREQUENCY_HZ: int = int(os.environ.get("ALARM_FREQUENCY_HZ", "880"))
    ALARM_DURATION_SECONDS: float = float(
        os.environ.get("ALARM_DURATION_SECONDS", "1.5")
    )

    # CORS settings
    CORS_ORIGINS: list = [
        "http://localhost:5173",
        "http://localhost:3000",
        "http://127.0.0.1:5173",
        "http://127.0.0.1:3000",
    ]

    @staticmethod
    def init_directories() -> None:
        """Create required directories if they don't exist."""
        dirs = [
            Config.UPLOAD_FOLDER,
            Config.RESULTS_FOLDER,
            Config.LOGS_FOLDER,
            Config.EVENTS_FOLDER,
        ]
        for directory in dirs:
            os.makedirs(directory, exist_ok=True)
