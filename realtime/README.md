# Real-Time Violence Detection & Automated Alerts (`realtime/`)

**Owner:** Abhishek (Role 4 — Real-Time System & Alerts)  
**Group 15 | AJIET | VTU**

## Overview & Integration Map

| Module | Owner | Responsibility |
| --- | --- | --- |
| `src/preprocess.py`, `src/dataset.py`, `src/precompute_flow.py`, `src/evaluate.py` | Akshay | Shared preprocessing (`16` frames, `112x112`, Kinetics-400 mean/std), optical flow computation, and evaluation |
| 3D CNN model (`(B, 3, 16, 112, 112)` -> logits/probs) | Abhijith | *Pending team merge on repo* — supported via `ThreeDCNNInference` |
| Two-Stream RGB+Flow model (`(B, 3, 16, 112, 112)`, `(B, 2, 16, 112, 112)`) | Premswaroop | *Pending team merge on repo* — supported via `TwoStreamInference` |
| `realtime/` | Abhishek | Threaded camera capture, 16/8 sliding window, model adapters, consecutive-clip alert threshold + 60s cooldown, SMTP/SMS/audible alerts, AVI event recording, CSV logging, OpenCV HUD overlay |

> **Note on Missing Teammate Dependencies:**  
> Abhijith's 3D CNN and Premswaroop's Two-Stream model class definitions and `.pt`/`.pth` checkpoints are not yet committed to this branch (`akshay`). `realtime/inference.py` implements `ThreeDCNNInference` and `TwoStreamInference` against the agreed tensor shapes `(B, 3, 16, 112, 112)` and `(B, 2, 16, 112, 112)` using `src/preprocess.py` and `src/precompute_flow.py`. Once their model classes/checkpoints are merged, pass either a TorchScript/full checkpoint via `--weights` or pass `model_builder=...` to `create_inference_engine`.

---

## 1. Start Webcam Detection
```powershell
.\venv\Scripts\python.exe -m realtime.realtime_main --source 0 --model dummy
```
Press `q` or `ESC` in the OpenCV preview window (or `Ctrl+C` in the terminal) to shut down gracefully.

## 2. Start RTSP Stream Detection
```powershell
.\venv\Scripts\python.exe -m realtime.realtime_main --source "rtsp://username:password@camera-ip:554/stream1" --camera-id CAM-GATE-01 --model dummy
```
If the RTSP feed drops, `VideoCameraStream` automatically attempts reconnection in the background without crashing.

## 3. Use the Dummy Classifier
The dummy classifier (`--model dummy`) is the default baseline. It computes deterministic frame-to-frame motion intensity and tags predictions with `is_dummy=True` (`DummyClassifier (TEST ONLY)`) so it is never mistaken for a trained model. During dummy testing, external SMTP/SMS alerts stay disabled unless explicitly enabled.

## 4. Load Abhijith's 3D CNN Model
```powershell
.\venv\Scripts\python.exe -m realtime.realtime_main --source 0 --model 3dcnn --weights path\to\abhijith_3dcnn.pt
```
Or programmatically if loading a `state_dict`:
```python
from realtime.inference import ThreeDCNNInference
engine = ThreeDCNNInference.from_checkpoint(
    "path/to/abhijith_3dcnn_state.pt",
    model_builder=lambda: Abhijith3DCNN(num_classes=2),
)
```
Input tensor prepared via `src/preprocess.preprocess_clip`: `(1, 3, 16, 112, 112)` (`float32`). Output convention: `0 = NonFight`, `1 = Fight` (softmax applied only when raw outputs are logits, never twice).

## 5. Load Premswaroop's Two-Stream Model
```powershell
.\venv\Scripts\python.exe -m realtime.realtime_main --source 0 --model twostream --weights path\to\premswaroop_twostream.pt
```
Or programmatically:
```python
from realtime.inference import TwoStreamInference
engine = TwoStreamInference.from_checkpoint(
    "path/to/premswaroop_twostream_state.pt",
    model_builder=lambda: PremswaroopTwoStream(num_classes=2),
)
```
Inputs prepared via `src/preprocess.preprocess_clip` and `src/precompute_flow.compute_flow_clip`:
- RGB: `(1, 3, 16, 112, 112)` (`float32`)
- Optical Flow: `(1, 2, 16, 112, 112)` (`float32`)
If the model exposes `.predict_fusion(rgb, flow)`, `TwoStreamInference` calls it; otherwise it calls `model(rgb, flow)`.

## 6. Configure Email Alerts (SMTP)
Copy `.env.example` to `.env` (never commit `.env`) and fill in:
```env
REALTIME_EMAIL_ENABLED=true
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=your-sender@example.com
SMTP_PASSWORD=your-app-password
SMTP_USE_TLS=true
ALERT_EMAIL_FROM=your-sender@example.com
ALERT_EMAIL_TO=security-team@example.com
```
Or pass `--enable-email` on the CLI.

## 7. Configure SMS Alerts (Gateway API)
In `.env`, configure either a generic JSON SMS webhook (`POST {to, from, message}` with `Authorization: Bearer <SMS_API_KEY>`) or a Twilio API endpoint (`https://api.twilio.com/...`):
```env
REALTIME_SMS_ENABLED=true
SMS_GATEWAY_URL=https://api.twilio.com/2010-04-01/Accounts/AC.../Messages.json
SMS_API_KEY=AC...
SMS_AUTH_TOKEN=your-twilio-auth-token
SMS_FROM=+15550000000
SMS_TO=+15551111111
```
Or pass `--enable-sms` on the CLI.

## 8. Event Clips Location
Confirmed alert clips are saved only when consecutive verification passes outside cooldown:
- Directory: `results/events/`
- Format: `results/events/event_YYYYMMDD_HHMMSS.avi`

## 9. Event Logs Location
Confirmed alerts are appended (never overwritten) to:
- File: `results/event_logs.csv`
- Columns: `timestamp,event_type,confidence,camera_id,model_name,clip_path,alert_status`

### Cooldown & New Incident Identification
- `CONFIDENCE_THRESHOLD` defaults to `0.80`, `CONSECUTIVE_CLIPS_REQUIRED` to `3`, and `ALERT_COOLDOWN_SECONDS` to `60`.
- When 3 consecutive clips score `>= 0.80`, an alert fires once, resets the consecutive counter to `0`, and starts the 60s cooldown timer.
- During cooldown, sustained fight clips do not send duplicate emails/SMS/alarms or record duplicate clips.
- Once 60s elapses, a new (or continuing) incident is identified only after accumulating `3` consecutive positive clips again.

## 10. Run Automated Tests
```powershell
.\venv\Scripts\python.exe -m unittest realtime/test_realtime.py -v
```

## 11. Record a Demo Video
Headless demo recording from a test/sample surveillance clip (also generated during the end-to-end test):
```powershell
.\venv\Scripts\python.exe -m realtime.realtime_main --source results\demo_input.mp4 --model dummy --motion-threshold 0.007 --threshold 0.80 --consecutive 3 --cooldown 60 --headless --no-sound --save-demo results\demo_realtime_demo.avi
```
Or from live webcam with preview window:
```powershell
.\venv\Scripts\python.exe -m realtime.realtime_main --source 0 --model dummy --save-demo results\webcam_demo.avi
```
