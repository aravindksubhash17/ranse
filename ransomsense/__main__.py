"""Launch with python -m ransomsense; no folder is selected automatically."""

import argparse
import sys
import tkinter as tk
from tkinter import messagebox

from .config import Config
from .ui import Application


def main():
    parser = argparse.ArgumentParser(description="RansomSense local metadata-only research prototype")
    parser.add_argument("--config", help="Path to a JSON threshold configuration")
    parser.add_argument("--log-dir", help="Local metadata log directory (must be outside watched folders)")
    args = parser.parse_args()
    if sys.platform != "win32":
        parser.error("This application is supported on Windows only.")
    root = tk.Tk()
    root.withdraw()
    try:
        config = Config.load(args.config)
        Application(root, config, args.log_dir, args.config or "Built-in demonstration defaults")
    except (ValueError, OSError) as exc:
        messagebox.showerror("Cannot start RansomSense", str(exc), parent=root)
        root.destroy()
        return 2
    root.deiconify()
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
