import multiprocessing

from .main import main

if __name__ == "__main__":
    # See run.py for why this is needed (mediapipe/TF Lite worker
    # process spawning on Windows).
    multiprocessing.freeze_support()
    main()