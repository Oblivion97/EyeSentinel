# Packaging EyeSentinel as a Windows .exe (PyInstaller)

This turns your dev project into a double-click-able app that doesn't
require Python, a venv, or pip install — what you'd hand to a real user.

## 1. Project layout this assumes

```
EyeSentinel\                  (project root)
  run.py                      <- new entry point, place here
  requirements.txt
  src\
    eyesentinel\
      __init__.py
      __main__.py
      main.py
      core.py
      vision.py
      scheduler.py
      ui.py
      icon.ico                <- optional, see Step 2
```

If your `src` layout differs, adjust the `--paths` / import accordingly.

## 2. (Optional but recommended) Add a real app icon

Drop a `.ico` file at `src\eyesentinel\icon.ico`. `ui.py` already looks
for it automatically (window icon + tray icon). Without it, the app
still works, just with a default/blank icon. You can convert any PNG to
.ico for free at https://icoconvert.com.

## 3. Install build dependencies

In your activated venv (the working Python 3.12 one):

```
pip install -r requirements.txt
```

(this now includes `pyinstaller`)

## 4. Build the .exe

From the project root (`EyeSentinel\`), run:

```
pyinstaller --noconfirm --onefile --windowed ^
  --name EyeSentinel ^
  --icon src\eyesentinel\icon.ico ^
  --collect-all mediapipe ^
  --collect-all cv2 ^
  --add-data "src\eyesentinel\icon.ico;src\eyesentinel" ^
  run.py
```

Notes on the flags:
- `--windowed` — no console window pops up (this is a tray/GUI app)
- `--onefile` — bundles everything into a single .exe (slower to start, simpler to distribute). Drop this flag if you'd rather have a folder of files that starts faster.
- `--collect-all mediapipe` and `--collect-all cv2` — both packages ship internal data files (cascade XMLs, model files) that PyInstaller doesn't automatically detect; this forces them to be bundled. **Skip `--icon` and the `--add-data` icon line if you didn't add an icon.**

## 5. Find your build

Output lands in:
```
dist\EyeSentinel.exe
```

This is the file you'd share. It's fully standalone — no Python install needed on the target machine.

## 6. Test it for real

Run `dist\EyeSentinel.exe` directly (not from PyCharm). Check:
- Tray icon appears
- Camera test dialog opens and shows a preview
- Notifications fire
- Settings save/reload correctly (saved to `Documents\EyeSentinel\settings.json`, same as before)

## Common build issues

**"Failed to execute script" / crashes instantly on the built .exe but works fine in PyCharm**
Almost always a missing-data-files issue with PySide6, OpenCV, or MediaPipe. Try adding:
```
--collect-all PySide6
```
to the build command too.

**Antivirus / SmartScreen flags the .exe**
Extremely common for PyInstaller-built apps from unknown publishers — it's a false positive, not a sign anything's wrong. If distributing to others, code-signing (a paid certificate) is the real fix; for personal use, just allow it through.

**Build is huge (100s of MB)**
Normal — mediapipe and OpenCV are large. `--onefile` makes this worse since it has to unpack to a temp folder every launch. If startup time matters more than single-file simplicity, drop `--onefile` and distribute the whole `dist\EyeSentinel\` folder instead (starts faster, same total size).

## Next step after this works

Consider [Inno Setup](https://jrsoftware.org/isinfo.php) (free) to wrap `EyeSentinel.exe` into a proper Windows installer with Start Menu shortcuts and an uninstaller — the difference between "a .exe I found" and "an app I installed."
