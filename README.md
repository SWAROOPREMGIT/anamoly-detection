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

# Real-Time Anomaly Detection and Alert Module (Abhishek)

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

1. **Install backend dependencies**:
   ```bash
   pip install -r backend/requirements.txt
   pip install -r requirements-r3d.txt
   ```
   *(If TensorFlow is not installed, `dummy`, `r3d18`, and `two_stream` modes still run via PyTorch + OpenCV.)*

2. **Configure environment variables** (never hardcode credentials or camera URLs):

| Variable | Default | Description |
|---|---|---|
| `MODEL_MODE` | `dummy` | Active inference adapter: `dummy`, `convlstm`, `r3d18`, or `two_stream` |
| `DUMMY_SCENARIO` | `normal` | Deterministic scenario for `dummy` mode (`normal`, `positive_sequence`, `negative_sequence`, `interrupted_sequence`, `interrupted_then_confirmed`, `alternating`, `low_confidence_anomaly`, `scripted`) |
| `MODEL_PATH` | `backend/models/convlstm_model.h5` | Path to trained ConvLSTM `.h5` checkpoint |
| `R3D_CHECKPOINT_PATH` | `backend/models/r3d18_best.pt` | Path to Abhijith's R3D-18 `.pt` checkpoint |
| `TWO_STREAM_MODELS_DIR` | `backend/models` | Directory containing Premswaroop's `rgb_model.pth`, `flow_model.pth`, `model_config.pth` |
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

## Starting Live Monitoring

1. **Start the Flask backend** (from `backend/`):
   ```bash
   cd backend
   python app.py
   ```
2. **Start the React frontend** (from `frontend/`):
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
3. **Or control live monitoring via REST API**:
   - **USB Webcam** (`source: "0"` or `"1"`):
     ```bash
     curl -X POST http://localhost:5000/api/live/start \
       -H "Content-Type: application/json" \
       -d '{"source": "0", "camera_id": "usb-cam-0"}'
     ```
   - **RTSP Camera Stream** (`source: "rtsp://..."`):
     ```bash
     curl -X POST http://localhost:5000/api/live/start \
       -H "Content-Type: application/json" \
       -d '{"source": "rtsp://username:password@camera-ip:554/stream1", "camera_id": "lobby-rtsp"}'
     ```
   - **Check status / Stop monitoring / Silence alarm**:
     - `GET /api/live/status`
     - `GET /api/live/feed` (SSE prediction stream)
     - `GET /api/live/video_feed` (MJPEG live feed with overlay)
     - `POST /api/live/stop`
     - `POST /api/live/alarm/stop`

## Switching Between Dummy and Trained Models

- **Dummy mode (deterministic verification, default)**:
  ```bash
  set MODEL_MODE=dummy
  set DUMMY_SCENARIO=interrupted_then_confirmed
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
- **Premswaroop's Two-Stream ResNet18 (2-class RGB + Farneback optical flow)**:
  Place `rgb_model.pth`, `flow_model.pth`, and `model_config.pth` inside `TWO_STREAM_MODELS_DIR` and set:
  ```bash
  set MODEL_MODE=two_stream
  set TWO_STREAM_MODELS_DIR=backend/models
  ```

## Running Automated Tests

All tests mock camera hardware, SMTP servers, HTTP SMS gateways, and audio backends:
```bash
python -m pytest tests/test_realtime_pipeline.py -v
```
To run the full Python test suite (including R3D-18 tests):
```bash
python -m pytest tests -v
```

