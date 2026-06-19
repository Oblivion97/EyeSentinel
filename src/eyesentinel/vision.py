from typing import Tuple
from pathlib import Path
from datetime import datetime
import cv2
import time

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
    at module import time. Loading heavy models at import time can
    interact badly with multiprocessing/spawn behavior on Windows
    (mediapipe/TF Lite can spin up worker processes during model load,
    which re-import this module in a child process if it happens too
    early/at the wrong time) — lazy-loading after the app is already
    running avoids that.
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


# Landmark indices around eyebrows/eyes/nose-bridge — i.e. exactly where
# glasses sit on a face. Using MediaPipe's 468-point face mesh instead of
# a fixed geometric ratio crop gives a much tighter, more accurate region
# regardless of face size, distance from camera, or mild head tilt.
_LEFT_EYE = [33, 133, 160, 158, 144, 153]
_RIGHT_EYE = [362, 263, 387, 385, 380, 373]
_LEFT_BROW = [70, 63, 105, 66, 107]
_RIGHT_BROW = [300, 293, 334, 296, 336]
_NOSE_BRIDGE = [6, 168, 197]
_GLASSES_REGION_LANDMARKS = _LEFT_EYE + _RIGHT_EYE + _LEFT_BROW + _RIGHT_BROW + _NOSE_BRIDGE


def webcam_available(camera_index: int = 0) -> bool:
    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        cap.release()
        return False
    cap.release()
    return True


# ============================================================
# Legacy Haar-cascade face detection (used as fallback if
# MediaPipe is unavailable, and as a secondary signal source)
# ============================================================

def _detect_face_bbox_haar(gray) -> tuple[int, int, int, int] | None:
    """
    Returns (x, y, w, h) for the best detected face or None.
    Tries frontal, then profile, then flipped-profile.
    """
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
# MediaPipe-based landmark detection (primary, much more accurate)
# ============================================================

def _eye_region_from_mediapipe(frame_bgr) -> tuple[int, int, int, int] | None:
    """
    Returns (x1, y1, x2, y2) tightly bounding the eyebrow/eye/nose-bridge
    area — i.e. where glasses physically sit — using precise face-mesh
    landmarks rather than a fixed ratio of a generic face bounding box.
    """
    h, w = frame_bgr.shape[:2]
    face_mesh = _get_face_mesh()
    if face_mesh is None:
        return None

    rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
    results = face_mesh.process(rgb)

    if not results.multi_face_landmarks:
        return None

    landmarks = results.multi_face_landmarks[0].landmark

    xs = [landmarks[i].x * w for i in _GLASSES_REGION_LANDMARKS]
    ys = [landmarks[i].y * h for i in _GLASSES_REGION_LANDMARKS]

    pad_x = (max(xs) - min(xs)) * 0.25
    pad_y = (max(ys) - min(ys)) * 0.35

    x1 = max(0, int(min(xs) - pad_x))
    x2 = min(w, int(max(xs) + pad_x))
    y1 = max(0, int(min(ys) - pad_y))
    y2 = min(h, int(max(ys) + pad_y))

    if x2 <= x1 or y2 <= y1:
        return None

    return (x1, y1, x2, y2)


# ============================================================
# Debug snapshot
# ============================================================

def _debug_dir() -> Path:
    d = Path.home() / "Documents" / "EyeSentinel" / "debug_frames"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _save_debug_snapshot(frame, eye_region_coords, result: str, conf: float, eyeglass_hits: int, method: str, edge_density: float = -1, glare_ratio: float = -1):
    """
    Saves the captured frame with the analyzed eye/glasses region drawn
    on it, so you can visually confirm what the detector actually saw.
    """
    try:
        annotated = frame.copy()

        if eye_region_coords is not None:
            ex1, ey1, ex2, ey2 = eye_region_coords
            cv2.rectangle(annotated, (ex1, ey1), (ex2, ey2), (0, 165, 255), 2)

        label = f"{result} ({conf:.2f}) edge={edge_density:.3f} glare={glare_ratio:.3f} hits={eyeglass_hits} via={method}"
        cv2.putText(
            annotated, label, (10, 30),
            cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 0, 255), 2
        )

        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = _debug_dir() / f"{ts}_{result}.png"
        cv2.imwrite(str(out_path), annotated)
    except Exception as e:
        print(f"[vision] debug snapshot failed: {e}")


# ============================================================
# Main detection entry point
# ============================================================

def _extract_features(camera_index: int):
    """
    Captures a frame and extracts the raw glasses-detection features
    (edge density, glare ratio, eyeglass cascade hit count) without
    making a final classification decision. Used both by detect_glasses()
    and by calibration (measure_baseline()).

    Returns a dict with keys: frame, region_coords, method, edge_density,
    glare_ratio, eyeglass_hit_count — or None if no face/region was found.
    """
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

    if not frames:
        return None

    frame = frames[-1]
    gray_full = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

    method = "mediapipe"
    region_coords = None

    if _MEDIAPIPE_IMPORTABLE:
        region_coords = _eye_region_from_mediapipe(frame)

    if region_coords is None:
        method = "haar_fallback"
        face = _detect_face_bbox_haar(gray_full)
        if face is None:
            return {"frame": frame, "region_coords": None, "method": method,
                    "edge_density": None, "glare_ratio": None, "eyeglass_hit_count": None}
        region_coords = _eye_region_from_haar(gray_full, face)

    x1, y1, x2, y2 = region_coords
    eye_region = gray_full[y1:y2, x1:x2]

    if eye_region.size == 0:
        return {"frame": frame, "region_coords": region_coords, "method": method,
                "edge_density": None, "glare_ratio": None, "eyeglass_hit_count": None}

    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    eye_region_norm = clahe.apply(eye_region)

    eyeglass_cascade = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_eye_tree_eyeglasses.xml"
    )
    eyeglass_hits = eyeglass_cascade.detectMultiScale(
        eye_region_norm, scaleFactor=1.05, minNeighbors=6, minSize=(15, 10)
    )
    eyeglass_hit_count = len(eyeglass_hits)

    eye_region_blur = cv2.GaussianBlur(eye_region_norm, (5, 5), 0)
    edges = cv2.Canny(eye_region_blur, 60, 180)
    edge_density = edges.mean() / 255.0

    bright_pixels = (eye_region_norm > 235).sum()
    glare_ratio = bright_pixels / eye_region_norm.size

    return {
        "frame": frame,
        "region_coords": region_coords,
        "method": method,
        "edge_density": edge_density,
        "glare_ratio": glare_ratio,
        "eyeglass_hit_count": eyeglass_hit_count,
    }


def measure_baseline(camera_index: int = 0, samples: int = 3) -> dict | None:
    """
    Captures several readings with NO classification applied and averages
    them, for use as a per-user calibration baseline (captured while the
    user is confirmed NOT wearing glasses). Returns
    {"edge_density": avg, "glare_ratio": avg} or None if no usable reading.
    """
    edge_vals = []
    glare_vals = []

    for _ in range(samples):
        feats = _extract_features(camera_index)
        if feats and feats["edge_density"] is not None:
            edge_vals.append(feats["edge_density"])
            glare_vals.append(feats["glare_ratio"])
        time.sleep(0.2)

    if not edge_vals:
        return None

    return {
        "edge_density": sum(edge_vals) / len(edge_vals),
        "glare_ratio": sum(glare_vals) / len(glare_vals),
    }


def detect_glasses(
    camera_index: int = 0,
    save_debug_snapshot: bool = False,
    no_glasses_baseline: dict | None = None,
    glasses_baseline: dict | None = None,
) -> Tuple[str, float]:
    """
    Glasses detection combining MediaPipe landmark cropping (with Haar
    fallback), CLAHE lighting normalization, edge density, specular
    glare, and an eyeglass cascade as a minor booster signal.

    If both no_glasses_baseline and glasses_baseline are provided (each a
    dict with "edge_density" and "glare_ratio", from a one-time two-point
    calibration), the classification threshold is the MIDPOINT between
    your own measured no-glasses and glasses readings — this directly
    uses the real gap for your specific camera/lighting/distance, rather
    than a single baseline plus a guessed margin (which we found still
    needed manual tuning per environment).

    Returns:
      ("glasses_on" | "no_glasses" | "unknown", confidence)
    """

    feats = _extract_features(camera_index)
    if feats is None:
        return ("unknown", 0.0)

    frame = feats["frame"]
    region_coords = feats["region_coords"]
    method = feats["method"]
    edge_density = feats["edge_density"]
    glare_ratio = feats["glare_ratio"]
    eyeglass_hit_count = feats["eyeglass_hit_count"]

    if edge_density is None:
        if save_debug_snapshot:
            _save_debug_snapshot(frame, region_coords, "unknown_no_region", 0.0, 0, method)
        return ("unknown", 0.0)

    have_two_point = (
        no_glasses_baseline is not None
        and glasses_baseline is not None
        and no_glasses_baseline.get("edge_density") is not None
        and glasses_baseline.get("edge_density") is not None
    )

    if have_two_point:
        ng_edge = no_glasses_baseline["edge_density"]
        g_edge = glasses_baseline["edge_density"]

        # Midpoint threshold between your two measured states.
        edge_threshold = (ng_edge + g_edge) / 2
        edge_gap = abs(g_edge - ng_edge)
        edge_buffer = max(edge_gap * 0.10, 0.005)

        edge_says_glasses = edge_density > (edge_threshold + edge_buffer) if g_edge > ng_edge \
            else edge_density < (edge_threshold - edge_buffer)
        edge_says_no_glasses = edge_density < (edge_threshold - edge_buffer) if g_edge > ng_edge \
            else edge_density > (edge_threshold + edge_buffer)

        # NOTE: glare_ratio is intentionally NOT used as a decision signal
        # here. In real calibration data we found it can come out backwards
        # (lower glare measured during the "glasses" capture than the
        # "no_glasses" capture) purely from a small lighting/angle shift
        # between the two calibration clicks — it's too sensitive to head
        # angle and light position to trust as a glasses-vs-not signal.
        # Edge density (monotonic and far more stable in practice) plus the
        # eyeglass cascade are used instead.
        strong_signals = sum([edge_says_glasses, eyeglass_hit_count >= 2])

        if strong_signals >= 1:
            result = "glasses_on"
            conf = min(1.0, 0.6 + 0.2 * strong_signals)
        elif edge_says_no_glasses:
            result = "no_glasses"
            conf = 0.7
        else:
            # Edge density falls inside the ambiguous buffer zone around
            # the midpoint — most likely because current lighting/distance
            # has drifted from when you calibrated. Recalibrating under
            # your current typical conditions usually fixes this.
            result = "unknown"
            conf = 0.4
    else:
        # No calibration done yet — conservative absolute fallback.
        # Strongly recommend calibrating both states instead.
        if edge_density > 0.13 or glare_ratio > 0.05 or eyeglass_hit_count >= 2:
            result = "glasses_on"
            conf = min(1.0, 0.55 + min(edge_density, 0.3))
        elif edge_density <= 0.06 and glare_ratio <= 0.01:
            result = "no_glasses"
            conf = min(1.0, 0.6 + (0.06 - edge_density))
        else:
            result = "unknown"
            conf = 0.4

    if save_debug_snapshot:
        _save_debug_snapshot(frame, region_coords, result, conf, eyeglass_hit_count, method, edge_density, glare_ratio)

    return (result, conf)