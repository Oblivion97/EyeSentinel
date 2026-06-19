"""
run.py
Standalone entry point used by PyInstaller to build EyeSentinel.exe.
Place this file at your project ROOT (next to the `src` folder),
not inside src/eyesentinel/.
"""

import multiprocessing

from src.eyesentinel.main import main

if __name__ == "__main__":
    # Required on Windows: mediapipe/TensorFlow Lite can spawn worker
    # processes during model loading. Without freeze_support(), those
    # child processes can re-execute this script's import machinery in
    # ways that interfere with the real app (silent early exit, no
    # window shown). Must be the very first thing that runs under the
    # __main__ guard, before main() is called.
    multiprocessing.freeze_support()
    main()