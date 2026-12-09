"""
Real-Time Video Anomaly & Violence Detection Module (Abhishek - Group 15, AJIET).
"""

from realtime.alert_manager import AlertDecision, AlertManager, AlertOutcome
from realtime.camera import CameraStatus, VideoCameraStream
from realtime.config import RealtimeConfig, load_config
from realtime.event_logger import EventLogEntry, EventLogger
from realtime.event_recorder import EventRecorder
from realtime.frame_buffer import SlidingWindowBuffer
from realtime.inference import (
    DummyClassifier,
    PredictionResult,
    ThreeDCNNInference,
    TwoStreamInference,
    create_inference_engine,
)
from realtime.overlay import render_overlay

__all__ = [
    "AlertDecision",
    "AlertManager",
    "AlertOutcome",
    "CameraStatus",
    "DummyClassifier",
    "EventLogEntry",
    "EventLogger",
    "EventRecorder",
    "PredictionResult",
    "RealtimeConfig",
    "SlidingWindowBuffer",
    "ThreeDCNNInference",
    "TwoStreamInference",
    "VideoCameraStream",
    "create_inference_engine",
    "load_config",
    "render_overlay",
]
