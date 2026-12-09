"""
Main real-time surveillance detection entrypoint (Abhishek - Group 15, AJIET).

Connects:
- Threaded camera capture (`realtime.camera.VideoCameraStream`)
- Sliding-window frame buffer (`realtime.frame_buffer.SlidingWindowBuffer`)
- Flexible model inference (`realtime.inference`)
- Consecutive-clip alert decision + Email/SMS/Sound (`realtime.alert_manager`)
- Event AVI clip saving (`realtime.event_recorder`) & CSV logging (`realtime.event_logger`)
- Live OpenCV display overlay (`realtime.overlay`)

Usage:
    python -m realtime.realtime_main --source 0
    python -m realtime.realtime_main --source rtsp://user:pass@ip:554/stream --model 3dcnn --weights weights.pt
    python -m realtime.realtime_main --source video.mp4 --headless --save-demo results/demo_realtime.avi
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import cv2

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from realtime.alert_manager import AlertDecision, AlertManager, AlertOutcome
from realtime.camera import VideoCameraStream
from realtime.config import RealtimeConfig, load_config
from realtime.frame_buffer import SlidingWindowBuffer
from realtime.inference import InferenceModel, PredictionResult, create_inference_engine
from realtime.overlay import render_overlay

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("RealtimeMain")


def _open_demo_writer(
    demo_path: Path, fps: float, width: int, height: int
) -> cv2.VideoWriter:
    demo_path.parent.mkdir(parents=True, exist_ok=True)
    for codec in ("XVID", "MJPG", "mp4v"):
        fourcc = cv2.VideoWriter_fourcc(*codec)
        writer = cv2.VideoWriter(str(demo_path), fourcc, max(1.0, fps), (width, height))
        if writer.isOpened():
            return writer
        writer.release()
    raise RuntimeError(f"Could not open VideoWriter for demo output: {demo_path}")


def run_pipeline(
    config: RealtimeConfig,
    classifier: Optional[InferenceModel] = None,
    alert_manager: Optional[AlertManager] = None,
    headless: bool = False,
    save_demo_path: Optional[Path] = None,
    max_frames: Optional[int] = None,
    pace_file_fps: bool = False,
) -> Dict[str, Any]:
    """
    Execute the end-to-end real-time capture -> buffer -> inference -> alert loop.
    Supports graceful shutdown via 'q'/ESC key or KeyboardInterrupt.
    """
    source = config.resolve_source()
    engine = classifier or create_inference_engine(
        model_type=config.selected_model,
        weights_path=config.weights_path,
        device=config.device,
        motion_threshold=config.dummy_motion_threshold,
        sensitivity=config.dummy_sensitivity,
    )
    manager = alert_manager or AlertManager(config=config)
    buffer = SlidingWindowBuffer(
        window_size=config.frame_count,
        stride=config.frame_stride,
        pre_event_maxlen=config.pre_event_buffer_size,
    )

    camera = VideoCameraStream(
        source=source,
        reconnect_delay_seconds=config.reconnect_delay_seconds,
        max_reconnect_attempts=config.max_reconnect_attempts,
        pace_file_fps=pace_file_fps,
    ).start()

    demo_writer: Optional[cv2.VideoWriter] = None
    if save_demo_path is not None:
        demo_writer = _open_demo_writer(
            Path(save_demo_path), camera.fps, camera.width, camera.height
        )

    total_frames = 0
    total_clips = 0
    alerts: List[AlertOutcome] = []
    latest_pred: Optional[PredictionResult] = None
    latest_decision: Optional[AlertDecision] = None
    alert_banner_until = 0.0

    t_prev = time.monotonic()
    fps_smooth = camera.fps

    logger.info(
        "Real-time detection started | source=%s | model=%s | window=%d stride=%d | threshold=%.2f consecutive=%d cooldown=%.0fs",
        source,
        engine.model_name,
        config.frame_count,
        config.frame_stride,
        config.confidence_threshold,
        config.consecutive_clips_required,
        config.alert_cooldown_seconds,
    )

    try:
        while max_frames is None or total_frames < max_frames:
            ok, frame = camera.read(timeout=1.5)
            if not ok or frame is None:
                # For EOF on video files or stopped streams, exit cleanly
                if camera.status.value in ("EOF", "DISCONNECTED"):
                    break
                continue

            total_frames += 1
            clip = buffer.push(frame)
            if clip is not None:
                total_clips += 1
                latest_pred = engine.predict(clip)
                latest_decision, outcome = manager.process_prediction(
                    fight_confidence=latest_pred.fight_confidence,
                    event_type=latest_pred.predicted_class,
                    model_name=latest_pred.model_name,
                    frames_bgr=buffer.get_recent_frames(),
                    is_dummy_model=engine.is_dummy,
                )
                if outcome is not None:
                    alerts.append(outcome)
                    alert_banner_until = time.monotonic() + 3.0

            now = time.monotonic()
            dt = max(1e-4, now - t_prev)
            t_prev = now
            fps_smooth = 0.9 * fps_smooth + 0.1 * (1.0 / dt)

            annotated = render_overlay(
                frame_bgr=frame,
                prediction=latest_pred,
                decision=latest_decision,
                camera_status=camera.status,
                fps=fps_smooth,
                alert_banner_active=(now < alert_banner_until),
            )

            if demo_writer is not None:
                demo_writer.write(annotated)

            if not headless:
                cv2.imshow("AnomalyGuard Real-Time Surveillance (q / ESC to quit)", annotated)
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), ord("Q"), 27):
                    logger.info("Shutdown requested by keyboard input.")
                    break
    except KeyboardInterrupt:
        logger.info("Shutdown requested via KeyboardInterrupt.")
    finally:
        camera.stop()
        if demo_writer is not None:
            demo_writer.release()
        if not headless:
            cv2.destroyAllWindows()

    summary = {
        "source": source,
        "model": engine.model_name,
        "total_frames": total_frames,
        "total_clips": total_clips,
        "alerts_triggered": len(alerts),
        "event_log_csv": str(config.event_log_csv),
        "demo_path": str(save_demo_path) if save_demo_path else None,
    }
    logger.info("Pipeline stopped cleanly: %s", summary)
    return summary


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Group 15 Real-Time Violence Detection & Automated Alerts"
    )
    parser.add_argument(
        "--source",
        type=str,
        default=None,
        help="Webcam index (e.g. 0), RTSP URL, or video file path",
    )
    parser.add_argument(
        "--camera-id",
        type=str,
        default=None,
        help="Camera identifier recorded in alerts & CSV logs",
    )
    parser.add_argument(
        "--model",
        choices=("dummy", "3dcnn", "twostream"),
        default=None,
        help="Inference backend: dummy, 3dcnn (Abhijith), or twostream (Premswaroop)",
    )
    parser.add_argument(
        "--weights",
        type=str,
        default=None,
        help="Path to model checkpoint (.pt/.pth) for 3dcnn or twostream",
    )
    parser.add_argument("--window-size", type=int, default=None, help="Frames per clip (default 16)")
    parser.add_argument("--stride", type=int, default=None, help="Sliding-window stride (default 8)")
    parser.add_argument("--threshold", type=float, default=None, help="Fight confidence threshold (default 0.80)")
    parser.add_argument("--consecutive", type=int, default=None, help="Consecutive clips required (default 3)")
    parser.add_argument("--cooldown", type=float, default=None, help="Alert cooldown seconds (default 60)")
    parser.add_argument("--motion-threshold", type=float, default=None, help="DummyClassifier motion threshold")
    parser.add_argument("--enable-email", action="store_true", help="Enable SMTP email alerts")
    parser.add_argument("--enable-sms", action="store_true", help="Enable SMS gateway alerts")
    parser.add_argument("--no-sound", action="store_true", help="Disable audible alarm")
    parser.add_argument("--headless", action="store_true", help="Disable OpenCV preview window")
    parser.add_argument("--save-demo", type=str, default=None, help="Save annotated demo output video (.avi/.mp4)")
    parser.add_argument("--max-frames", type=int, default=None, help="Stop after N frames")
    return parser


def main() -> None:
    args = build_arg_parser().parse_args()
    cfg = load_config()

    if args.source is not None:
        cfg.camera_source = args.source
        cfg.rtsp_url = args.source if "://" in args.source else ""
    if args.camera_id is not None:
        cfg.camera_id = args.camera_id
    if args.model is not None:
        cfg.selected_model = args.model
    if args.weights is not None:
        cfg.weights_path = args.weights
    if args.window_size is not None:
        cfg.frame_count = args.window_size
    if args.stride is not None:
        cfg.frame_stride = args.stride
    if args.threshold is not None:
        cfg.confidence_threshold = args.threshold
    if args.consecutive is not None:
        cfg.consecutive_clips_required = args.consecutive
    if args.cooldown is not None:
        cfg.alert_cooldown_seconds = args.cooldown
    if args.motion_threshold is not None:
        cfg.dummy_motion_threshold = args.motion_threshold
    if args.enable_email:
        cfg.email_enabled = True
    if args.enable_sms:
        cfg.sms_enabled = True
    if args.no_sound:
        cfg.sound_enabled = False

    run_pipeline(
        config=cfg,
        headless=args.headless,
        save_demo_path=Path(args.save_demo) if args.save_demo else None,
        max_frames=args.max_frames,
    )


if __name__ == "__main__":
    main()
