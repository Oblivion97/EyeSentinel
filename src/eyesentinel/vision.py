from typing import Tuple
from pathlib import Path
from datetime import datetime
import cv2
import time
import math

try:
    import mediapipe as mp
    _MEDIAPIPE_IMPORTABLE = True
except Exception as e:
    print(f"[vision] mediapipe import failed: {e}")
    _MEDIAPIPE_IMPORTABLE = False

_face_mesh = None
_MEDIAPIPE_AVAILABLE = False


def _get_face_mesh():
    """
    Lazily creates the MediaPipe FaceMesh model on first use rather than
    at module import time (see prior notes on Windows multiprocessing
    spawn behavior — lazy loading avoids interference issues).
    """
    global _face_mesh, _MEDIAPIPE_AVAILABLE

    if _face_mesh is not None:
        return _face_mesh

    if not _MEDIAPIPE_IMPORTABLE:
        return None

    try:
        _face_mesh = mp.solutions.face_mesh.FaceMesh(
            static_image_mode=True,
            max_num_faces=1,
            refine_landmarks=False,
            min_detection_confidence=0.5
        )
        _MEDIAPIPE_AVAILABLE = True
    except Exception as e:
        print(f"[vision] MediaPipe unavailable, falling back to Haar cascades: {e}")
        _MEDIAPIPE_AVAILABLE = False
        _face_mesh = None

    return _face_mesh


# ============================================================
# Landmark groups
# ============================================================
# Each glasses-relevant region (left eye, right eye, nose bridge) is
# analyzed INDEPENDENTLY using its own small set of landmarks, rather
# than merging everything into one big bounding box. This is the fix
# for shadows/angles: a shadow or glare spot over ONE eye no longer
# drags down the reading for the other eye or the bridge — each region
# votes on its own, and the final result is a majority vote across them.

LEFT_EYE = [33, 133, 160, 158, 144, 153]
LEFT_BROW = [70, 63, 105, 66, 107]
RIGHT_EYE = [362, 263, 387, 385, 380, 373]
RIGHT_BROW = [300, 293, 334, 296, 336]
NOSE_BRIDGE = [6, 168, 197]

REGION_LANDMARKS = {
    "left_eye": LEFT_EYE + LEFT_BROW,
    "right_eye": RIGHT_EYE + RIGHT_BROW,
    "bridge": NOSE_BRIDGE,
}

# Extra landmarks used ONLY for the richer debug visualization (mouth,
# chin, cheeks, forehead) — purely cosmetic, not used in any detection
# logic, just so the debug snapshot shows points across the whole face
# the way a full face-mesh reference image would.
_VISUAL_ONLY_LANDMARKS = {
    "mouth_left": 61, "mouth_right": 291, "mouth_top": 13, "mouth_bottom": 14,
    "chin": 152, "cheek_left": 234, "cheek_right": 454, "forehead": 10,
    "nose_tip": 1,
}

# Used for the face-quality gate (distance/angle sanity check)
_LEFT_EYE_OUTER = 33
_RIGHT_EYE_OUTER = 263


def webcam_available(camera_index: int = 0) -> bool:
    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        cap.release()
        return False
    cap.release()
    return True


# ============================================================
# Legacy Haar-cascade face detection (fallback only, when
# MediaPipe is unavailable — single combined region, no
# multi-point voting since Haar doesn't give us landmarks)
# ============================================================

def _detect_face_bbox_haar(gray) -> tuple[int, int, int, int] | None:
    frontal = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    profile = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_profileface.xml"
    )

    faces = frontal.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=5, minSize=(90, 90))
    if len(faces) > 0:
        return sorted(faces, key=lambda f: f[2] * f[3], reverse=True)[0]

    faces = profile.detectMultiScale(gray, scaleFactor=1.1, minNeighbors=4, minSize=(80, 80))
    if len(faces) > 0:
        return sorted(faces, key=lambda f: f[2] * f[3], reverse=True)[0]

    flipped = cv2.flip(gray, 1)
    faces = profile.detectMultiScale(flipped, scaleFactor=1.1, minNeighbors=4, minSize=(80, 80))
    if len(faces) > 0:
        x, y, w, h = sorted(faces, key=lambda f: f[2] * f[3], reverse=True)[0]
        x = gray.shape[1] - x - w
        return (x, y, w, h)

    return None


def _eye_region_from_haar(gray, face) -> tuple[int, int, int, int] | None:
    x, y, w, h = face
    ex1 = x + int(0.20 * w)
    ex2 = x + int(0.80 * w)
    ey1 = y + int(0.30 * h)
    ey2 = y + int(0.58 * h)
    return (ex1, ey1, ex2, ey2)


# ============================================================
# MediaPipe landmark extraction
# ============================================================

def _get_landmarks(frame_bgr):
    """
    Returns the raw MediaPipe landmark list (468 points, normalized
    0..1 coords) for the frame, or None if no face was found.
    """
    face_mesh = _get_face_mesh()
    if face_mesh is None:
        return None

    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    results = face_mesh.process(rgb)

    if not results.multi_face_landmarks:
        return None

    return results.multi_face_landmarks[0].landmark


def _landmarks_to_px(landmarks, indices, w, h):
    return [(landmarks[i].x * w, landmarks[i].y * h) for i in indices]


def _bbox_from_points(points, w, h, pad_x_ratio=0.30, pad_y_ratio=0.40):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    pad_x = max((max(xs) - min(xs)) * pad_x_ratio, 6)
    pad_y = max((max(ys) - min(ys)) * pad_y_ratio, 6)

    x1 = max(0, int(min(xs) - pad_x))
    x2 = min(w, int(max(xs) + pad_x))
    y1 = max(0, int(min(ys) - pad_y))
    y2 = min(h, int(max(ys) + pad_y))

    if x2 <= x1 or y2 <= y1:
        return None
    return (x1, y1, x2, y2)


def _check_face_quality(landmarks, w, h) -> dict:
    """
    Quick sanity gate run BEFORE any glasses analysis: is there actually
    a usable, reasonably-sized, reasonably-frontal face here? Catches
    "too far away" and "extreme angle" cases that would otherwise feed
    garbage into the edge/glare analysis.

    Returns {"ok": bool, "reason": str, "interocular_px": float}
    """
    left_outer = landmarks[_LEFT_EYE_OUTER]
    right_outer = landmarks[_RIGHT_EYE_OUTER]
    lx, ly = left_outer.x * w, left_outer.y * h
    rx, ry = right_outer.x * w, right_outer.y * h

    interocular_px = math.hypot(rx - lx, ry - ly)

    # Face too small/far away: eyes are too close together in pixel terms
    # to get a meaningful crop for edge analysis.
    if interocular_px < 0.06 * w:
        return {"ok": False, "reason": "face_too_small_or_far", "interocular_px": interocular_px}

    # Extreme yaw (turned far to one side): the eye-to-eye line tilts a
    # lot relative to horizontal, OR one eye landmark essentially
    # collapses toward the other due to foreshortening.
    dy = abs(ry - ly)
    if dy > interocular_px * 0.6:
        return {"ok": False, "reason": "extreme_head_angle", "interocular_px": interocular_px}

    return {"ok": True, "reason": "ok", "interocular_px": interocular_px}


# ============================================================
# Per-region feature extraction
# ============================================================

def _region_features(gray_full, eyeglass_cascade, region_coords):
    """
    Computes edge density (CLAHE-normalized) and eyeglass-cascade hit
    count for ONE region independently. Used for left_eye, right_eye,
    and bridge separately so a bad reading in one doesn't contaminate
    the others.
    """
    x1, y1, x2, y2 = region_coords
    region = gray_full[y1:y2, x1:x2]
    if region.size == 0:
        return None

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    region_norm = clahe.apply(region)

    blur = cv2.GaussianBlur(region_norm, (5, 5), 0)
    edges = cv2.Canny(blur, 60, 180)
    edge_density = edges.mean() / 255.0

    hits = eyeglass_cascade.detectMultiScale(
        region_norm, scaleFactor=1.05, minNeighbors=6, minSize=(12, 8)
    )

    return {"edge_density": edge_density, "hit_count": len(hits)}


# ============================================================
# Debug snapshot — now draws individual landmark points across
# the face (eye/brow/bridge points used in detection, plus a few
# cosmetic face points), not just bounding boxes.
# ============================================================

def _debug_dir() -> Path:
    d = Path.home() / "Documents" / "EyeSentinel" / "debug_frames"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _save_debug_snapshot(
    frame, region_boxes: dict, points_by_region: dict, visual_points: list,
    result: str, conf: float, region_votes: dict, method: str
):
    """
    region_boxes: {"left_eye": (x1,y1,x2,y2), "right_eye": ..., "bridge": ...} or {}
    points_by_region: {"left_eye": [(x,y),...], ...} — the actual landmark dots
    visual_points: [(x,y), ...] — extra cosmetic face points (mouth/chin/cheeks)
    region_votes: {"left_eye": "glasses_on"/"no_glasses"/"unknown", ...}
    """
    try:
        annotated = frame.copy()

        region_colors = {
            "left_eye": (255, 165, 0),    # orange
            "right_eye": (255, 80, 80),   # blue-ish (BGR: this is blue)
            "bridge": (0, 220, 255),      # yellow
        }

        for region_name, box in region_boxes.items():
            color = region_colors.get(region_name, (200, 200, 200))
            x1, y1, x2, y2 = box
            cv2.rectangle(annotated, (x1, y1), (x2, y2), color, 2)
            vote = region_votes.get(region_name, "?")
            cv2.putText(
                annotated, vote, (x1, max(0, y1 - 6)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.42, color, 1
            )

        # Draw individual landmark points used in detection (filled dots)
        for region_name, pts in points_by_region.items():
            color = region_colors.get(region_name, (200, 200, 200))
            for (px, py) in pts:
                cv2.circle(annotated, (int(px), int(py)), 2, color, -1)

        # Cosmetic face points (full-face-mesh look, like the reference image)
        for (px, py) in visual_points:
            cv2.circle(annotated, (int(px), int(py)), 2, (255, 255, 255), -1)

        label = f"{result} ({conf:.2f}) via={method}"
        cv2.putText(
            annotated, label, (10, 24),
            cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 255), 2
        )

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = _debug_dir() / f"{ts}_{result}.png"
        cv2.imwrite(str(out_path), annotated)
    except Exception as e:
        print(f"[vision] debug snapshot failed: {e}")


# ============================================================
# Camera capture helper
# ============================================================

def _capture_frame(camera_index: int):
    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        cap.release()
        return None

    frames = []
    for _ in range(5):
        ok, frame = cap.read()
        if ok and frame is not None:
            frames.append(frame)
        time.sleep(0.03)

    cap.release()
    return frames[-1] if frames else None


# ============================================================
# Calibration: measures per-region baselines
# ============================================================

def measure_baseline(camera_index: int = 0, samples: int = 4) -> dict | None:
    """
    Captures several readings with NO classification applied, averaging
    edge density PER REGION (left_eye, right_eye, bridge) separately.
    Returns {"left_eye": avg, "right_eye": avg, "bridge": avg} or None.
    """
    sums = {"left_eye": 0.0, "right_eye": 0.0, "bridge": 0.0}
    counts = {"left_eye": 0, "right_eye": 0, "bridge": 0}

    eyeglass_cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_eye_tree_eyeglasses.xml"
    )

    for _ in range(samples):
        frame = _capture_frame(camera_index)
        if frame is None:
            time.sleep(0.2)
            continue

        landmarks = _get_landmarks(frame) if _MEDIAPIPE_IMPORTABLE else None
        if landmarks is None:
            time.sleep(0.2)
            continue

        h, w = frame.shape[:2]
        gray_full = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        quality = _check_face_quality(landmarks, w, h)
        if not quality["ok"]:
            time.sleep(0.2)
            continue

        for region_name, indices in REGION_LANDMARKS.items():
            pts = _landmarks_to_px(landmarks, indices, w, h)
            box = _bbox_from_points(pts, w, h)
            if box is None:
                continue
            feats = _region_features(gray_full, eyeglass_cascade, box)
            if feats is None:
                continue
            sums[region_name] += feats["edge_density"]
            counts[region_name] += 1

        time.sleep(0.2)

    if all(c == 0 for c in counts.values()):
        return None

    return {
        region: (sums[region] / counts[region] if counts[region] > 0 else None)
        for region in sums
    }


# ============================================================
# Main detection entry point
# ============================================================

def detect_glasses(
    camera_index: int = 0,
    save_debug_snapshot: bool = False,
    no_glasses_baseline: dict | None = None,
    glasses_baseline: dict | None = None,
) -> Tuple[str, float]:
    """
    Glasses detection with three INDEPENDENT regions (left eye, right
    eye, nose bridge) instead of one merged box — a shadow, glare spot,
    or slight angle affecting one eye no longer skews the whole reading,
    since the other regions can still vote correctly. Final result is a
    majority vote across however many regions produced a usable reading.

    A face-quality gate runs first: if no face is found, the face is too
    small/far, or the head angle is too extreme, this returns "unknown"
    immediately without analyzing further (garbage in, garbage out
    avoidance) — and per your requirement, "unknown" never triggers a
    notification (that logic lives in scheduler.py).

    Returns:
      ("glasses_on" | "no_glasses" | "unknown", confidence)
    """

    frame = _capture_frame(camera_index)
    if frame is None:
        return ("unknown", 0.0)

    h, w = frame.shape[:2]
    method = "mediapipe"
    landmarks = _get_landmarks(frame) if _MEDIAPIPE_IMPORTABLE else None

    region_boxes = {}
    points_by_region = {}
    visual_points = []
    region_votes = {}

    if landmarks is None:
        # ---- Haar fallback: no landmarks available, single combined region ----
        method = "haar_fallback"
        gray_full = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        face = _detect_face_bbox_haar(gray_full)
        if face is None:
            if save_debug_snapshot:
                _save_debug_snapshot(frame, {}, {}, [], "unknown_no_face", 0.0, {}, method)
            return ("unknown", 0.0)

        box = _eye_region_from_haar(gray_full, face)
        eyeglass_cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_eye_tree_eyeglasses.xml"
        )
        feats = _region_features(gray_full, eyeglass_cascade, box)
        if feats is None:
            if save_debug_snapshot:
                _save_debug_snapshot(frame, {"combined": box}, {}, [], "unknown_empty_region", 0.0, {}, method)
            return ("unknown", 0.0)

        # Conservative absolute fallback (no per-region calibration possible
        # without landmarks)
        if feats["edge_density"] > 0.13 or feats["hit_count"] >= 2:
            result, conf = "glasses_on", 0.65
        elif feats["edge_density"] <= 0.06:
            result, conf = "no_glasses", 0.6
        else:
            result, conf = "unknown", 0.4

        if save_debug_snapshot:
            _save_debug_snapshot(frame, {"combined": box}, {}, [], result, conf, {"combined": result}, method)
        return (result, conf)

    # ---- Face quality gate ----
    quality = _check_face_quality(landmarks, w, h)
    if not quality["ok"]:
        if save_debug_snapshot:
            visual_points = [(landmarks[i].x * w, landmarks[i].y * h) for i in _VISUAL_ONLY_LANDMARKS.values()]
            _save_debug_snapshot(frame, {}, {}, visual_points, f"unknown_{quality['reason']}", 0.0, {}, method)
        return ("unknown", 0.0)

    # ---- Per-region analysis ----
    gray_full = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    eyeglass_cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_eye_tree_eyeglasses.xml"
    )

    region_results = {}
    for region_name, indices in REGION_LANDMARKS.items():
        pts = _landmarks_to_px(landmarks, indices, w, h)
        points_by_region[region_name] = pts
        box = _bbox_from_points(pts, w, h)
        if box is None:
            continue
        region_boxes[region_name] = box

        feats = _region_features(gray_full, eyeglass_cascade, box)
        if feats is None:
            continue
        region_results[region_name] = feats

    visual_points = [(landmarks[i].x * w, landmarks[i].y * h) for i in _VISUAL_ONLY_LANDMARKS.values()]

    if not region_results:
        if save_debug_snapshot:
            _save_debug_snapshot(frame, region_boxes, points_by_region, visual_points, "unknown_no_regions", 0.0, {}, method)
        return ("unknown", 0.0)

    have_two_point = (
        no_glasses_baseline is not None and glasses_baseline is not None
        and any(no_glasses_baseline.get(r) is not None for r in REGION_LANDMARKS)
        and any(glasses_baseline.get(r) is not None for r in REGION_LANDMARKS)
    )

    votes = []  # 1 = glasses, -1 = no glasses, 0 = abstain
    for region_name, feats in region_results.items():
        edge = feats["edge_density"]
        hits = feats["hit_count"]

        if have_two_point and no_glasses_baseline.get(region_name) is not None and glasses_baseline.get(region_name) is not None:
            ng = no_glasses_baseline[region_name]
            g = glasses_baseline[region_name]
            mid = (ng + g) / 2
            gap = abs(g - ng)
            buffer = max(gap * 0.10, 0.005)

            says_glasses = edge > (mid + buffer) if g > ng else edge < (mid - buffer)
            says_no_glasses = edge < (mid - buffer) if g > ng else edge > (mid + buffer)

            if hits >= 2:
                says_glasses = True

            if says_glasses:
                vote = 1
            elif says_no_glasses:
                vote = -1
            else:
                vote = 0
        else:
            # No calibration for this region — conservative absolute fallback
            if edge > 0.13 or hits >= 2:
                vote = 1
            elif edge <= 0.06:
                vote = -1
            else:
                vote = 0

        votes.append(vote)
        region_votes[region_name] = {1: "glasses_on", -1: "no_glasses", 0: "unknown"}[vote]

    glasses_votes = sum(1 for v in votes if v == 1)
    no_glasses_votes = sum(1 for v in votes if v == -1)
    total_decisive = glasses_votes + no_glasses_votes

    # Majority vote across however many regions gave a decisive (non-abstain)
    # reading. Requires at least one decisive vote, and glasses wins ties
    # toward caution (glasses being missed is the worse failure mode here,
    # since it's what the notification is meant to catch).
    if total_decisive == 0:
        result = "unknown"
        conf = 0.4
    elif glasses_votes >= no_glasses_votes and glasses_votes > 0:
        result = "glasses_on"
        conf = min(1.0, 0.55 + 0.15 * glasses_votes)
    else:
        result = "no_glasses"
        conf = min(1.0, 0.55 + 0.15 * no_glasses_votes)

    if save_debug_snapshot:
        _save_debug_snapshot(frame, region_boxes, points_by_region, visual_points, result, conf, region_votes, method)

    return (result, conf)