"""Copy text to the clipboard, also from the tray menu.

The tray menu is drawn by the bar (StatusNotifierItem over D-Bus), so a click
there gives the app no keyboard focus. Wayland compositors may refuse a
clipboard change from an unfocused client (Hyprland accepts it, others are
stricter), and a QClipboard selection is gone once the app quits. wl-copy sets
it through the data-control protocol, which needs no focus, and its own process
keeps serving the text. Used only when no window of ours is active and wl-copy
is installed.
"""
import shutil
import subprocess

from PyQt6.QtWidgets import QApplication


def copy_text(text: str):
    if not text:
        return
    if (QApplication.platformName() == "wayland"
            and QApplication.activeWindow() is None
            and shutil.which("wl-copy")):
        try:
            # wl-copy forks a child that serves the selection and returns at once.
            subprocess.run(["wl-copy", "--", text], stdin=subprocess.DEVNULL,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=2, check=True)
            return
        except (OSError, subprocess.SubprocessError) as e:
            print(f"dyedfox-radio: wl-copy failed, using Qt clipboard: {e}", flush=True)
    QApplication.clipboard().setText(text)
