"""
Generates EyeSentinel's app icon: a minimal, futuristic glasses/eye-scan
glyph on a dark circular badge with a neon cyan accent ring — matching
the app's dark/neon UI theme. Outputs icon.png (1024px) and icon.ico
(multi-size) into src/eyesentinel/.
"""

from PIL import Image, ImageDraw, ImageFilter
import math

SIZE = 1024
CENTER = SIZE // 2

BG_DARK = (10, 14, 22, 255)        # near-black navy
ACCENT_CYAN = (56, 224, 255, 255)  # neon cyan
ACCENT_CYAN_DIM = (56, 224, 255, 90)
ACCENT_PURPLE = (140, 90, 255, 255)
WHITE_SOFT = (220, 240, 255, 255)


def make_icon():
    img = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # --- Background: dark circular badge with subtle radial-ish gradient ---
    radius = SIZE // 2 - 12
    draw.ellipse(
        [CENTER - radius, CENTER - radius, CENTER + radius, CENTER + radius],
        fill=BG_DARK
    )

    # Outer neon ring (glow effect via blurred duplicate)
    ring_layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    ring_draw = ImageDraw.Draw(ring_layer)
    ring_width = 14
    ring_draw.ellipse(
        [CENTER - radius, CENTER - radius, CENTER + radius, CENTER + radius],
        outline=ACCENT_CYAN, width=ring_width
    )
    glow = ring_layer.filter(ImageFilter.GaussianBlur(18))
    img = Image.alpha_composite(img, glow)
    img = Image.alpha_composite(img, ring_layer)
    draw = ImageDraw.Draw(img)

    # --- Glasses glyph: two lens circles + bridge, scan-line accent ---
    lens_r = int(SIZE * 0.155)
    lens_y = CENTER - int(SIZE * 0.02)
    gap = int(SIZE * 0.075)

    left_cx = CENTER - gap - lens_r
    right_cx = CENTER + gap + lens_r

    glow_layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    glow_draw = ImageDraw.Draw(glow_layer)

    lens_width = 16
    for cx in (left_cx, right_cx):
        glow_draw.ellipse(
            [cx - lens_r, lens_y - lens_r, cx + lens_r, lens_y + lens_r],
            outline=ACCENT_CYAN, width=lens_width
        )
    # Bridge between lenses
    glow_draw.line(
        [(left_cx + lens_r - 6, lens_y), (right_cx - lens_r + 6, lens_y)],
        fill=ACCENT_CYAN, width=lens_width
    )
    # Temple arms (short angled strokes outward)
    arm_len = int(SIZE * 0.09)
    glow_draw.line(
        [(left_cx - lens_r, lens_y), (left_cx - lens_r - arm_len, lens_y - int(arm_len * 0.5))],
        fill=ACCENT_CYAN, width=lens_width
    )
    glow_draw.line(
        [(right_cx + lens_r, lens_y), (right_cx + lens_r + arm_len, lens_y - int(arm_len * 0.5))],
        fill=ACCENT_CYAN, width=lens_width
    )

    glasses_glow = glow_layer.filter(ImageFilter.GaussianBlur(14))
    img = Image.alpha_composite(img, glasses_glow)
    img = Image.alpha_composite(img, glow_layer)
    draw = ImageDraw.Draw(img)

    # --- Pupil/scan dots inside each lens (purple accent, "AI scan" feel) ---
    dot_r = int(SIZE * 0.022)
    for cx in (left_cx, right_cx):
        draw.ellipse(
            [cx - dot_r, lens_y - dot_r, cx + dot_r, lens_y + dot_r],
            fill=ACCENT_PURPLE
        )

    # --- Horizontal scan line across the lenses (sentinel/scanning motif) ---
    scan_y = lens_y + int(lens_r * 0.15)
    scan_layer = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    scan_draw = ImageDraw.Draw(scan_layer)
    scan_draw.line(
        [(left_cx - lens_r + 10, scan_y), (right_cx + lens_r - 10, scan_y)],
        fill=(*WHITE_SOFT[:3], 200), width=6
    )
    scan_glow = scan_layer.filter(ImageFilter.GaussianBlur(8))
    img = Image.alpha_composite(img, scan_glow)
    img = Image.alpha_composite(img, scan_layer)

    return img


if __name__ == "__main__":
    icon = make_icon()
    icon.save("icon.png")

    # Multi-resolution .ico for Windows (taskbar, tray, shortcuts all need
    # different sizes; Windows picks the best match automatically)
    sizes = [(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    icon.save("icon.ico", sizes=sizes)
    print("Saved icon.png and icon.ico")
