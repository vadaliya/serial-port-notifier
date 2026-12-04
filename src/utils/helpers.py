import os
import sys
import serial.tools.list_ports

def get_resource_path(relative_path):
    """
    Get the absolute path to a resource.
    Works for standard local development and when compiled via PyInstaller.
    """
    try:
        # PyInstaller creates a temp folder and stores path in _MEIPASS
        base_path = sys._MEIPASS
    except AttributeError:
        # If not compiled, use the current working directory
        # (Assuming the app is run from the root 'serial-port-notifier' folder)
        base_path = os.path.abspath(".")

    return os.path.join(base_path, relative_path)

def is_unbacked_tty_port(port_info):
    """Return True for Linux /dev/ttyS* kernel stubs with no backing hardware."""
    device = getattr(port_info, "device", "") or ""
    if not device.startswith("/dev/ttyS"):
        return False
    if getattr(port_info, "vid", None) is not None or getattr(port_info, "pid", None) is not None:
        return False
    hwid = (getattr(port_info, "hwid", None) or "").strip().lower()
    desc = (getattr(port_info, "description", None) or "").strip().lower()
    return hwid in ("", "n/a") and desc in ("", "n/a")

def get_available_ports(include_unbacked=False):
    """Return enumerated serial ports, optionally filtering out unbacked Linux /dev/ttyS* stubs."""
    ports = serial.tools.list_ports.comports()
    if include_unbacked:
        return ports
    return [p for p in ports if not is_unbacked_tty_port(p)]