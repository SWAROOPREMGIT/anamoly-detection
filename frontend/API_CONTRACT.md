# Frontend API contract

Audited against Flask main at 3ef4460. Paths below are relative to the browser API origin. A record from the service can predate the currently loaded checkpoint.

| Endpoint | Method and request | Response used by the frontend | Fallback or provenance |
| --- | --- | --- | --- |
| /api/system/health | GET | status, service, timestamp, version | Unreachable, invalid response, and healthy are distinct states. Demo mode still probes the real endpoint. |
| /api/system/status | GET | status, model_loaded, monitoring_active, classes_supported, timestamp | A missing model flag is unknown. Confirm model_loaded before upload or starting a demonstration. |
| /api/analytics/model-info | GET | name, type, loaded, status, class_labels, sequence_length, image_size, num_channels, output_classes, total_parameters, layers | Unavailable metadata stays unknown. Live model metadata describes the serving backend, which on main uses ConvLSTM. |
| /api/detection/upload | POST multipart video field | id, filename, status, model_loaded, dominant_class, dominant_confidence, predictions, timestamp, duration, frames_analyzed, sequences_analyzed, video_info, optional alert_id | A failed request can return a persisted failed record. Main uses a heuristic when weights are absent. The real UI requires a loaded model and suppresses unsupported scores. URLs and raw per-sequence payloads are omitted from the view. |
| /api/detection/results | GET | results and total | Accept actual records with identifiers and statuses. Separate verified model results from failed runs, unknown provenance, and heuristic fallbacks. The endpoint can return the legacy training metrics file alongside results. Ignore non-result entries. |
| /api/detection/results/{id} | GET, no body | Full stored detection result | The list already contains full record details. |
| /api/detection/results/{id} | DELETE, no body | message | Existing delete action in analysis history, gated by inline confirmation. |
| /api/analytics/summary | GET | total_videos, total_anomalies, normal_count, detection_breakdown, recent_detections, alert_stats | Aggregate includes records without trained-model provenance. Overview computes model activity from verified result records. |
| /api/analytics/timeline | GET | parallel dates, counts, anomaly_counts arrays plus details map | Aggregate includes failed and fallback analyses. Timeline uses UTC dates computed from verified result records. |
| /api/analytics/performance | GET | total_detections, model_loaded, average_confidence, class_distribution, confidence_histogram, optional training_metrics or note | History has no ground truth. The legacy metrics JSON can contain simulator output and lacks consistent provenance. Validation charts use explicitly imported research files. |
| /api/alerts/ | GET, optional limit and severity | alerts, total. Row uses type, filename, confidence, severity, timestamp, acknowledged and optional acknowledged_at. | Unfiltered history is searched, filtered, sorted and paginated in the view. Historic event provenance is unverified unless a trained detection record can be matched. |
| /api/alerts/stats | GET | total, acknowledged, unacknowledged, by_severity, by_type | Overview uses the server-provided unacknowledged count. |
| /api/alerts/{id} | GET, no body | Stored event | The list already contains fields for the review drawer. |
| /api/alerts/{id}/acknowledge | PUT, no body | message and alert | Explicit review action. The refreshed record supplies acknowledged_at. |
| /api/alerts/{id} | DELETE, no body | message | Existing delete action with confirmation. |
| /api/cameras/ | GET, no body | cameras and total. Rows include id, name, url, type, status, timestamps. | Source strings are used for existing actions and kept out of the list display. |
| /api/cameras/ | POST JSON name, url, type | message and camera | Register an existing authorized source by name. Types are webcam, rtsp and ip. |
| /api/cameras/{id} | PUT JSON name, url, type or DELETE without body | message and optional camera | Legacy UI supports registration and deletion. The existing edit route remains on the backend. |
| /api/cameras/{id}/status | GET, no body | camera_id, status | Opens the configured source and updates saved status. Trigger only on a deliberate action and avoid automatic retry. |
| /api/live/status | GET | active, source, frame_count, started_at, latest_result | Distinguish an inactive session from an unavailable service. Source addresses are omitted from the page. |
| /api/live/start | POST JSON source | message, source, status | Select an approved existing demo source and confirm model readiness. |
| /api/live/stop | POST, no body | message, status | Stops an existing session on explicit request. |
| /api/live/feed | GET, server-sent events | JSON with frame, class, confidence, probabilities, timestamp, model_loaded. Heartbeat and stopped events carry separate fields. | The endpoint carries prediction events. The separate browser webcam preview is local and opt-in. |
| /uploads/{filename} | GET | Stored video asset | New previews use a revocable local object URL. |

Confidence fields emitted by this backend are probabilities from 0 to 1. Explicit percent strings are normalized by the adapter. Invalid, missing, and ambiguous bare numbers over 1 are unavailable. Result duration is elapsed seconds. Video info duration is clip length in seconds. Allowed filename extensions are MP4, AVI, MOV, MKV, WMV, FLV and WEBM. Flask's 500 MiB cap includes multipart overhead. Browser playback also depends on codecs.

Backend controllers, routes and payloads stay on main. Verification of actual Flask uses read requests against scratch storage. Upload, camera, monitoring and event mutations are tested with isolated browser fixtures.
