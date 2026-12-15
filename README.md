# Video Based Anomaly and Violence Detection: Data Pipeline & Evaluation
Group 15, AJIET (VTU). Owner of this part: Akshay S A.

## Folder layout
```
violence-detection/
  data/RWF-2000/{train,val}/{Fight,NonFight}/*.avi   <- dataset (not pushed to Git)
  data/flow_cache/                                     <- created by flow.py
  results/                                             <- graphs + metrics.csv
  src/
    config.py          shared settings (frames, size, normalization) - change only with the team
    preprocess.py      shared preprocessing (also used by Abhishek's live pipeline)
    explore_data.py    dataset summary
    dataset.py         PyTorch Dataset / DataLoader (RGB and RGB+flow)
    flow.py            optical flow caching
    evaluate.py        metrics, confusion matrix, ROC, model comparison
    make_dummy_data.py tiny fake dataset for early testing
    test_pipeline.py   sanity check
```

## Setup (from the project folder, in the VS Code terminal)
```
python -m venv venv
venv\Scripts\activate            (Windows)   |   source venv/bin/activate   (Linux/Mac)
pip install -r requirements.txt
```

## How teammates use it
```python
# Abhijith (3D CNN)                      # Premswaroop (two-stream)
from dataset import get_loaders          from dataset import get_loaders
train, val = get_loaders(batch_size=8)   train, val = get_loaders(batch_size=8, flow=True)
# batches: (rgb, label)                  # batches: (rgb, flow, label)

# Abhishek (live)
from preprocess import preprocess_live   # 16 BGR frames -> array (1,3,16,112,112)

# Everyone (evaluation)
from evaluate import evaluate, predict_dataset, compare_models
y_true, y_prob = predict_dataset(model, val_loader)       # model outputs 2 logits
evaluate("3D CNN", y_true, y_prob, latency_ms=25)
```
Shapes: RGB `(3, 16, 112, 112)`, flow `(2, 16, 112, 112)`, label 1 = Fight, 0 = NonFight.

---

# AnomalyGuard AI â€” Integrated Backend & Real-Time Anomaly Detection

## Overview & Features

AnomalyGuard AI combines:
1. **Real-Time Camera Monitoring & Alerting (`abhishek-realtime-alerts`)**: Dedicated threaded USB/RTSP camera capture, bounded backpressure frame buffer, 16-frame/8-shift sliding window, deterministic Dummy mode + model adapters, consecutive-clip confidence validation, per-incident cooldown, pre/post-event MP4/AVI recording, persistent event logs, and Email/SMS/audible notifications.
2. **Two-Stream Fight/NonFight Upload Detection (`prem`)**: Pre-trained RGB + Farneback Optical Flow ResNet-18 late-fusion classifier (`backend/models/rgb_model.pth`, `flow_model.pth`, `model_config.pth`).
3. **Experimental Pose-Based Fall & Intrusion Prototypes (`prem`)**: MediaPipe PoseLandmarker Lite (`backend/models/pose_landmarker_lite.task`) heuristic prototypes for torso-angle/hip-drop fall detection and normalized restricted-zone intrusion detection. *(Experimental prototypes only â€” not validated safety-critical detectors.)*
4. **Offline R3D-18 Training & Evaluation (`abhijith/3d-cnn`)**: PyTorch 3D ResNet-18 training, evaluation, and checkpoint verification (`backend/train_r3d.py`, `backend/r3d_inference.py`).
5. **React + Vite Dashboard (`frontend/`)**: Live monitoring overlay, video upload analysis, event log review/acknowledgement, camera source management, and model laboratory.

## Architecture

```text
Camera / RTSP
      |
      v
Dedicated Capture Thread (backend/services/camera_capture.py)
      |
      v
Thread-safe Frame Buffer with Backpressure (ThreadSafeFrameBuffer)
      |
      v
Sliding Window Processor (16 frames, shift 8, overlap 8)
      |
      v
Model Adapter Inference (Dummy / ConvLSTM / R3D-18 / Two-Stream)
      |
      v
Confidence Validation (threshold + consecutive clips required)
      |
      v
Alert Cooldown Manager (per camera_id + anomaly_type)
      |
      +--> Event Clip Recorder (pre-event + post-event video)
      +--> Persistent Event Log (backend/results/alerts.json)
      +--> Notification Service (Email SMTP, SMS Gateway, Audible Alarm)
      +--> Live Overlay & SSE / MJPEG Feeds (/api/live/feed, /api/live/video_feed)
```

## Setup Instructions

- **Requirements**: Python 3.10+ (tested on Python 3.14; TensorFlow `.h5` support requires Python <=3.12), Node.js 18+ (tested on v20.20.2) & npm 10+.
- **Install backend dependencies**:
  ```bash
  pip install -r backend/requirements.txt
  pip install -r requirements-r3d.txt
  ```
  *(OpenCV uses `opencv-python-headless` across requirements files to avoid conflicting OpenCV wheels. `mediapipe` installs `opencv-contrib-python` automatically.)*
- **Install frontend dependencies**:
  ```bash
  cd frontend
  npm install
  ```

## Environment Variable Configuration

Never hardcode credentials, API keys, or RTSP passwords in source files. Configure via environment variables or `backend/.env`:

| Variable | Default | Description |
|---|---|---|
| `MODEL_MODE` | `dummy` | Active live inference adapter: `dummy`, `convlstm`, `r3d18`, or `two_stream` |
| `DUMMY_SCENARIO` | `normal` | Deterministic scenario for `dummy` mode (`normal`, `positive_sequence`, `negative_sequence`, `interrupted_sequence`, `interrupted_then_confirmed`, `alternating`, `low_confidence_anomaly`, `scripted`) |
| `MODEL_PATH` | `backend/models/convlstm_model.h5` | Path to trained ConvLSTM `.h5` checkpoint |
| `R3D_CHECKPOINT_PATH` | `backend/models/r3d18_best.pt` | Path to Abhijith's R3D-18 `.pt` checkpoint |
| `TWO_STREAM_MODELS_DIR` | `backend/models` | Directory containing `rgb_model.pth`, `flow_model.pth`, `model_config.pth` |
| `MODEL_DEVICE` | `auto` | Inference device (`auto`, `cpu`, `cuda`, `mps`) |
| `SEQUENCE_LENGTH` | `16` | Frames per sliding-window clip |
| `SLIDING_WINDOW_SHIFT` | `8` | Frame step between consecutive clips (overlap = `SEQUENCE_LENGTH - SLIDING_WINDOW_SHIFT`) |
| `FRAME_BUFFER_SIZE` | `64` | Bounded thread-safe frame queue capacity |
| `TARGET_CAPTURE_FPS` | `15.0` | Capture loop target frame rate |
| `CAMERA_RECONNECT_DELAY` | `2.0` | Seconds before retrying a disconnected camera |
| `CAMERA_MAX_RECONNECT_ATTEMPTS` | `0` | Max reconnect retries (`0` = retry until stopped) |
| `CONFIDENCE_THRESHOLD` | `0.80` | Minimum anomaly confidence score per clip |
| `CONSECUTIVE_CLIPS_REQUIRED` | `3` | Consecutive qualifying clips required to confirm an alert |
| `ALERT_COOLDOWN_SECONDS` | `60.0` | Cooldown per `(camera_id, anomaly_type)` incident |
| `INTRUSION_ZONE` | `0.35,0.25,0.65,0.95` | Normalized `[x_min,y_min,x_max,y_max]` restricted zone for experimental intrusion detection |
| `INTRUSION_POSE_CONFIDENCE` | `0.5` | MediaPipe pose detection threshold for intrusion detection |
| `FALL_TORSO_ANGLE_THRESHOLD` | `55.0` | Torso tilt threshold in degrees for experimental fall detection |
| `FALL_HIP_MOVEMENT_THRESHOLD` | `0.08` | Normalized vertical hip-drop threshold for experimental fall detection |
| `FALL_POSE_CONFIDENCE` | `0.5` | MediaPipe pose detection/presence threshold for fall detection |
| `FALL_PERSISTENCE_FRAMES` | `3` | Consecutive sampled frames required to flag an experimental fall |
| `EVENTS_FOLDER` | `backend/results/events` | Directory for saved pre/post-event video clips |
| `PRE_EVENT_SECONDS` | `3.0` | Pre-incident buffered footage duration |
| `POST_EVENT_SECONDS` | `5.0` | Post-incident recording duration |
| `EVENT_CLIP_FPS` | `15.0` | Output FPS for saved event clips |
| `NOTIFICATION_TEST_MODE` | `false` | When `true`, mock Email/SMS/Alarm instead of hitting external services |
| `SMTP_HOST` | `""` | SMTP server hostname (e.g. `smtp.gmail.com`) |
| `SMTP_PORT` | `587` | SMTP port (`587` STARTTLS, `465` SSL) |
| `SMTP_USERNAME` | `""` | SMTP login username |
| `SMTP_PASSWORD` | `""` | SMTP login password or app password |
| `SMTP_USE_TLS` | `true` | Enable STARTTLS |
| `ALERT_EMAIL_FROM` | `""` | Sender email address |
| `ALERT_EMAIL_TO` | `""` | Comma-separated recipient email addresses |
| `SMS_GATEWAY_URL` | `""` | HTTP SMS gateway endpoint URL |
| `SMS_API_KEY` | `""` | Bearer API key for the SMS gateway |
| `SMS_FROM_NUMBER` | `""` | Sender phone number/ID |
| `SMS_TO_NUMBER` | `""` | Recipient phone number |
| `ALARM_ENABLED` | `true` | Enable local audible alarm (`true` / `false`) |
| `ALARM_FREQUENCY_HZ` | `880` | Tone frequency in Hz |
| `ALARM_DURATION_SECONDS` | `1.5` | Alarm tone duration in seconds |

## Starting Backend & Frontend

1. **Start the Flask backend** (from `backend/`):
   ```bash
   cd backend
   python app.py
   ```
   Two-Stream weights (`rgb_model.pth`, `flow_model.pth`, `model_config.pth`) load automatically at startup when present.
2. **Start the React frontend** (from `frontend/`):
   ```bash
   cd frontend
   npm run dev
   ```

## Camera, Upload & Experimental Pose API Examples

- **Live Monitoring â€” USB Webcam (`source: "0"`)**:
  ```bash
  curl -X POST http://localhost:5000/api/live/start \
    -H "Content-Type: application/json" \
    -d '{"source": "0", "camera_id": "usb-cam-0"}'
  ```
- **Live Monitoring â€” RTSP Stream (`source: "rtsp://..."`)**:
  ```bash
  curl -X POST http://localhost:5000/api/live/start \
    -H "Content-Type: application/json" \
    -d '{"source": "rtsp://username:password@camera-ip:554/stream1", "camera_id": "lobby-rtsp"}'
  ```
- **Live Status, SSE, MJPEG, Stop & Alarm Reset**:
  - `GET /api/live/status`
  - `GET /api/live/feed` (SSE prediction stream)
  - `GET /api/live/video_feed` (MJPEG live stream with detection overlay)
  - `GET /api/live/snapshot` (single JPEG frame while active)
  - `POST /api/live/stop`
  - `POST /api/live/alarm/stop`
- **Two-Stream Upload Detection (`NonFight` / `Fight`)**:
  ```bash
  curl -X POST http://localhost:5000/api/detection/upload \
    -F "video=@sample.mp4" \
    -F "model_mode=two_stream"
  ```
- **Experimental Fall Detection (MediaPipe Pose Prototype)**:
  ```bash
  curl -X POST http://localhost:5000/api/detection/fall \
    -F "video=@sample.mp4"
  ```
- **Experimental Intrusion Detection (MediaPipe Pose Prototype)**:
  ```bash
  curl -X POST http://localhost:5000/api/detection/intrusion \
    -F "video=@sample.mp4"
  ```
- **Alerts & Saved Event Clips**:
  - `GET /api/alerts/`, `GET /api/alerts/stats`, `PUT /api/alerts/<id>/acknowledge`, `DELETE /api/alerts/<id>`, `GET /api/alerts/<id>/clip`

## Switching Between Dummy and Trained Models

- **Dummy mode (deterministic verification, default)**:
  ```bash
  set MODEL_MODE=dummy
  set DUMMY_SCENARIO=interrupted_then_confirmed
  ```
- **Two-Stream ResNet18 (`NonFight`/`Fight`, weights included in `backend/models/`)**:
  ```bash
  set MODEL_MODE=two_stream
  set TWO_STREAM_MODELS_DIR=backend/models
  ```
- **ConvLSTM (4-class, `(batch, 16, 64, 64, 3)`)**:
  ```bash
  set MODEL_MODE=convlstm
  set MODEL_PATH=backend/models/convlstm_model.h5
  ```
- **Abhijith's R3D-18 (2-class `NonFight`/`Fight`, `(1, 3, 16, 112, 112)`)**:
  ```bash
  set MODEL_MODE=r3d18
  set R3D_CHECKPOINT_PATH=backend/models/r3d18_best.pt
  ```

## How Notifications Work

When an anomaly exceeds `CONFIDENCE_THRESHOLD` for `CONSECUTIVE_CLIPS_REQUIRED` consecutive clips and passes the per-`(camera_id, anomaly_type)` `ALERT_COOLDOWN_SECONDS` window:
1. **Email (`EmailNotifier`)**: Connects to `SMTP_HOST:SMTP_PORT` (STARTTLS or SSL) using `SMTP_USERNAME` / `SMTP_PASSWORD` and sends incident metadata from `ALERT_EMAIL_FROM` to `ALERT_EMAIL_TO`.
2. **SMS (`SMSNotifier`)**: Sends a JSON POST with Bearer `SMS_API_KEY` to `SMS_GATEWAY_URL` from `SMS_FROM_NUMBER` to `SMS_TO_NUMBER`.
3. **Audible Alarm (`AudibleAlarmNotifier`)**: Plays a non-overlapping local tone on a background thread (`winsound.Beep` on Windows or `sounddevice` elsewhere) when `ALARM_ENABLED=true`, and can be silenced via `POST /api/live/alarm/stop`.
4. **Fault Isolation & Test Mode**: Each channel runs inside its own error boundary so an SMTP or SMS failure never blocks event clip recording or `backend/results/alerts.json` persistence. Set `NOTIFICATION_TEST_MODE=true` to mock all channels without external network calls or audio playback.

- **Premswaroop's Two-Stream ResNet18 (2-class RGB + Farneback optical flow)**:
  Place `rgb_model.pth`, `flow_model.pth`, and `model_config.pth` inside `TWO_STREAM_MODELS_DIR` and set:
  ```bash
  set MODEL_MODE=two_stream
  set TWO_STREAM_MODELS_DIR=backend/models
  ```
## Two-Stream Model: Architecture and Evaluation (Premswaroop)

### Architecture

The Two-Stream model uses two independent ResNet18 branches:

- **RGB Stream:** Learns visual appearance and spatial information from video frames.
- **Optical Flow Stream:** Uses Farneback optical flow to capture movement between consecutive frames.

Each stream produces class probabilities for `NonFight` and `Fight`.

The predictions are combined using weighted late fusion:

`Final Probability = 0.5 Ã— RGB Probability + 0.5 Ã— Optical Flow Probability`

The final video prediction is obtained by averaging predictions across three temporal segments.

### Model Configuration

| Parameter | Value |
|---|---|
| Architecture | Two-Stream ResNet18 |
| Input image size | 112 Ã— 112 |
| RGB channels | 3 |
| Optical Flow channels | 10 |
| Temporal segments | 3 |
| Fusion weights | 0.5 RGB / 0.5 Flow |
| Classes | NonFight, Fight |
| Device used for evaluation | CPU |

### 50-Video Validation Results

The model was evaluated on 50 videos:
- 25 Fight videos
- 25 NonFight videos

| Metric | Result |
|---|---:|
| Accuracy | 80.00% |
| Precision (Fight) | 75.86% |
| Recall (Fight) | 88.00% |
| F1-score (Fight) | 81.48% |

Confusion matrix:

| | Predicted NonFight | Predicted Fight |
|---|---:|---:|
| Actual NonFight | 18 | 7 |
| Actual Fight | 3 | 22 |

All 50 videos were processed successfully.

### Individual Stream Comparison

| Stream | Accuracy |
|---|---:|
| RGB only | 58% |
| Optical Flow only | 86% |
| Two-Stream Fusion (50/50) | 80% |

Optical Flow performed better than RGB on this validation set, indicating that movement information was particularly useful for this dataset.

### Experimental Fusion Weight Analysis

Additional offline experiments explored alternative RGB and Optical Flow weights.

The best observed accuracy was 88% using:
- Candidate A: 15% RGB / 85% Optical Flow
- Candidate B: 30% RGB / 70% Optical Flow

These are exploratory results on the same 50-video validation set used for comparison and are not independent test results.

The production configuration remains at 50% RGB / 50% Optical Flow.

### Evaluation Files

Generated reports are saved in `backend/results/`:

- `two_stream_validation_50.csv`
- `two_stream_all_streams_50.csv`
- `fusion_weight_experiment_50.csv`

Validation scripts are available in `backend/`:

- `validate_two_stream.py`
- `evaluate_streams_50.py`
- `experiment_fusion_weights.py`
- `compare_fusion_candidates.py`


## Running Automated Tests

All backend tests mock camera hardware, SMTP servers, HTTP SMS gateways, and audio backends:
```bash
python -m pytest tests/test_realtime_pipeline.py -v
python -m pytest tests/test_detection_and_pose.py -v
python -m pytest tests -v
```
Frontend verification:
```bash
cd frontend
npm run typecheck
npm run build
npx playwright test tests/adapters.spec.ts
# For full browser E2E tests (requires Chromium):
npx playwright install
npm test
```

## Known Limitations & Hardware / External Requirements

- **Experimental Pose Prototypes**: Fall and intrusion endpoints use rule-based MediaPipe PoseLandmarker Lite heuristics (`experimental: true`, `confidence: null` in alerts) and have **not** been validated on real-world clinical/security datasets.
- **Physical Camera Hardware**: Live USB webcam (`source: "0"`) and RTSP IP camera streaming (`source: "rtsp://..."`) require reachable camera hardware; automated tests verify capture, reconnection, and buffering against a mocked `VideoCapture`.
- **Optional Model Checkpoints**:
  - `two_stream` weights (`rgb_model.pth`, `flow_model.pth`, `model_config.pth`) and `pose_landmarker_lite.task` are present in `backend/models/`.
  - `convlstm` requires TensorFlow (Python <=3.12) and a trained `.h5` checkpoint at `MODEL_PATH` (not included in repo).
  - `r3d18` requires a trained `.pt` checkpoint at `R3D_CHECKPOINT_PATH` (`backend/models/r3d18_best.pt`) generated by `backend/train_r3d.py` (not included in repo).
- **External Notification Credentials**: Real SMTP email and SMS gateway delivery require valid provider credentials via environment variables.
- **Playwright Browser Binaries**: End-to-end browser specs (`frontend/tests/workspace.spec.ts`) require `npx playwright install` to download Chromium before running.
