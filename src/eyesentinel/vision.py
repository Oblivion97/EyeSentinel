from typing import Tuple
import cv2
import time


def webcam_available(camera_index: int = 0) -> bool:
    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        cap.release()
        return False
    cap.release()
    return True


def _detect_face_bbox(gray) -> tuple[int, int, int, int] | None:
    """
    Returns (x, y, w, h) for the best detected face or None.
    Tries:
      - frontal face
      - profile face
      - profile face on flipped image (to catch both left/right profiles)
    """

    frontal = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
    )
    profile = cv2.CascadeClassifier(
        cv2.data.haarcascades + "haarcascade_profileface.xml"
    )

    # 1) Frontal
    faces = frontal.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=5,
        minSize=(90, 90)
    )
    if len(faces) > 0:
        return sorted(faces, key=lambda f: f[2] * f[3], reverse=True)[0]

    # 2) Profile (one direction)
    faces = profile.detectMultiScale(
        gray,
        scaleFactor=1.1,
        minNeighbors=4,
        minSize=(80, 80)
    )
    if len(faces) > 0:
        return sorted(faces, key=lambda f: f[2] * f[3], reverse=True)[0]

    # 3) Profile on flipped image (other direction)
    flipped = cv2.flip(gray, 1)
    faces = profile.detectMultiScale(
        flipped,
        scaleFactor=1.1,
        minNeighbors=4,
        minSize=(80, 80)
    )
    if len(faces) > 0:
        x, y, w, h = sorted(faces, key=lambda f: f[2] * f[3], reverse=True)[0]
        # convert flipped coords back to original image coords
        x = gray.shape[1] - x - w
        return (x, y, w, h)

    return None


def detect_glasses(camera_index: int = 0) -> Tuple[str, float]:
    """
    OpenCV-only heuristic:
    - detect face (frontal or profile)
    - crop approximate eye region
    - compute edge density

    Returns:
      ("glasses_on" | "no_glasses" | "unknown", confidence)
    """

    cap = cv2.VideoCapture(camera_index)
    if not cap.isOpened():
        cap.release()
        return ("unknown", 0.0)

    # Read multiple frames to reduce random noise / autofocus transitions
    frames = []
    for _ in range(5):
        ok, frame = cap.read()
        if ok and frame is not None:
            frames.append(frame)
        time.sleep(0.03)

    cap.release()

    if not frames:
        return ("unknown", 0.0)

    frame = frames[-1]
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

    face = _detect_face_bbox(gray)
    if face is None:
        return ("unknown", 0.0)

    x, y, w, h = face

    # Eye region (works decently for frontal and mild profile; true side profile is harder)
    eye_region = gray[
        y + int(0.30 * h): y + int(0.58 * h),
        x + int(0.20 * w): x + int(0.80 * w)
    ]
    if eye_region.size == 0:
        return ("unknown", 0.0)

    eye_region_blur = cv2.GaussianBlur(eye_region, (5, 5), 0)
    edges = cv2.Canny(eye_region_blur, 60, 180)
    edge_density = edges.mean() / 255.0  # 0..1

    # Debug (optional)
    # print(f"[GLASSES] edge_density={edge_density:.3f} face=({x},{y},{w},{h}) eye_shape={eye_region.shape}")

    # Conservative thresholds
    if edge_density > 0.18:
        return ("glasses_on", min(1.0, edge_density))
    elif edge_density < 0.08:
        return ("no_glasses", min(1.0, 1.0 - edge_density))
    else:
        return ("unknown", 0.4)
