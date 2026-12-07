import os
import re
import json
import platform
import subprocess
import ctypes
from ctypes import wintypes

# Windows GUID_DEVINTERFACE_USB_DEVICE: {A5DCBF10-6530-11D2-901F-00C04F9551ED}
# Note: Standard GUID_DEVINTERFACE_USB_DEVICE is {A5DCBF10-6530-11D2-901F-00C04FB951ED}
class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


class _SP_DEVINFO_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("ClassGuid", _GUID),
        ("DevInst", wintypes.DWORD),
        ("Reserved", ctypes.c_void_p),
    ]


_USB_CLASS_NAMES = {
    "00": "USB Device",
    "01": "Audio",
    "02": "Communications / CDC",
    "03": "HID",
    "05": "Physical",
    "06": "Image / Camera",
    "07": "Printer",
    "08": "Mass Storage",
    "09": "USB Hub",
    "0a": "CDC Data",
    "0b": "Smart Card",
    "0e": "Video / Camera",
    "e0": "Wireless / Bluetooth",
    "ef": "Miscellaneous USB",
    "fe": "Application Specific",
    "ff": "Vendor Specific",
}


def _parse_vid_pid(text):
    """Extract integer (vid, pid) from a Windows hardware/instance ID string."""
    if not text:
        return None, None
    vid_match = re.search(r"VID_([0-9A-Fa-f]{4})", text)
    pid_match = re.search(r"PID_([0-9A-Fa-f]{4})", text)
    vid = int(vid_match.group(1), 16) if vid_match else None
    pid = int(pid_match.group(1), 16) if pid_match else None
    return vid, pid


def _enumerate_windows_usb():
    """Enumerate connected USB devices on Windows using SetupAPI via ctypes."""
    setupapi = ctypes.windll.setupapi
    kernel32 = ctypes.windll.kernel32

    DIGCF_PRESENT = 0x00000002
    DIGCF_DEVICEINTERFACE = 0x00000010
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    SPDRP_DEVICEDESC = 0x00000000
    SPDRP_CLASS = 0x00000007
    SPDRP_MFG = 0x0000000B
    SPDRP_FRIENDLYNAME = 0x0000000C

    # GUID_DEVINTERFACE_USB_DEVICE = {A5DCBF10-6530-11D2-901F-00C04FB951ED}
    usb_guid = _GUID(
        0xA5DCBF10,
        0x6530,
        0x11D2,
        (ctypes.c_ubyte * 8)(0x90, 0x1F, 0x00, 0xC0, 0x4F, 0xB9, 0x51, 0xED),
    )

    setupapi.SetupDiGetClassDevsW.argtypes = [
        ctypes.POINTER(_GUID),
        wintypes.LPCWSTR,
        wintypes.HWND,
        wintypes.DWORD,
    ]
    setupapi.SetupDiGetClassDevsW.restype = ctypes.c_void_p

    setupapi.SetupDiEnumDeviceInfo.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(_SP_DEVINFO_DATA),
    ]
    setupapi.SetupDiEnumDeviceInfo.restype = wintypes.BOOL

    setupapi.SetupDiGetDeviceInstanceIdW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_SP_DEVINFO_DATA),
        wintypes.LPWSTR,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    setupapi.SetupDiGetDeviceInstanceIdW.restype = wintypes.BOOL

    setupapi.SetupDiGetDeviceRegistryPropertyW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_SP_DEVINFO_DATA),
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    setupapi.SetupDiGetDeviceRegistryPropertyW.restype = wintypes.BOOL

    setupapi.SetupDiDestroyDeviceInfoList.argtypes = [ctypes.c_void_p]
    setupapi.SetupDiDestroyDeviceInfoList.restype = wintypes.BOOL

    hdevinfo = setupapi.SetupDiGetClassDevsW(
        ctypes.byref(usb_guid),
        None,
        None,
        DIGCF_PRESENT | DIGCF_DEVICEINTERFACE,
    )
    if not hdevinfo or hdevinfo == INVALID_HANDLE_VALUE:
        return []

    def _get_reg_prop(dev_info, prop_id):
        buf = ctypes.create_unicode_buffer(512)
        reg_type = wintypes.DWORD()
        req_size = wintypes.DWORD()
        ok = setupapi.SetupDiGetDeviceRegistryPropertyW(
            hdevinfo,
            ctypes.byref(dev_info),
            prop_id,
            ctypes.byref(reg_type),
            buf,
            ctypes.sizeof(buf),
            ctypes.byref(req_size),
        )
        if ok:
            return buf.value.strip()
        return ""

    devices = []
    try:
        index = 0
        dev_info = _SP_DEVINFO_DATA()
        dev_info.cbSize = ctypes.sizeof(_SP_DEVINFO_DATA)

        while setupapi.SetupDiEnumDeviceInfo(hdevinfo, index, ctypes.byref(dev_info)):
            index += 1
            inst_buf = ctypes.create_unicode_buffer(512)
            req_size = wintypes.DWORD()
            if not setupapi.SetupDiGetDeviceInstanceIdW(
                hdevinfo,
                ctypes.byref(dev_info),
                inst_buf,
                len(inst_buf),
                ctypes.byref(req_size),
            ):
                continue

            instance_id = inst_buf.value.strip()
            if not instance_id:
                continue

            vid, pid = _parse_vid_pid(instance_id)
            friendly = _get_reg_prop(dev_info, SPDRP_FRIENDLYNAME)
            desc = _get_reg_prop(dev_info, SPDRP_DEVICEDESC)
            mfg = _get_reg_prop(dev_info, SPDRP_MFG)
            dev_class = _get_reg_prop(dev_info, SPDRP_CLASS) or "USB"

            display_desc = friendly or desc
            if not display_desc:
                if vid is not None and pid is not None:
                    display_desc = f"USB Device ({vid:04X}:{pid:04X})"
                else:
                    display_desc = instance_id

            devices.append(
                {
                    "device": instance_id,
                    "device_type": "usb",
                    "description": display_desc,
                    "manufacturer": mfg or "Unknown",
                    "vid": vid,
                    "pid": pid,
                    "device_class": dev_class,
                    "instance_id": instance_id,
                    "is_busy": False,
                }
            )
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hdevinfo)
        _ = kernel32  # keep reference

    return devices


def _read_sysfs_file(path):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read().strip()
    except OSError:
        return ""


def _enumerate_linux_usb():
    """Enumerate connected USB devices on Linux via /sys/bus/usb/devices."""
    base_dir = "/sys/bus/usb/devices"
    if not os.path.isdir(base_dir):
        return []

    devices = []
    for entry in sorted(os.listdir(base_dir)):
        # Skip interface entries (e.g. 1-1:1.0) and root hubs (e.g. usb1)
        if ":" in entry or entry.startswith("usb"):
            continue
        dev_dir = os.path.join(base_dir, entry)
        vid_hex = _read_sysfs_file(os.path.join(dev_dir, "idVendor"))
        pid_hex = _read_sysfs_file(os.path.join(dev_dir, "idProduct"))
        if not vid_hex or not pid_hex:
            continue

        try:
            vid = int(vid_hex, 16)
            pid = int(pid_hex, 16)
        except ValueError:
            continue

        dev_class_code = _read_sysfs_file(os.path.join(dev_dir, "bDeviceClass")).lower().zfill(2)
        # Skip pure USB hubs to avoid clutter
        if dev_class_code == "09":
            continue

        # When device class is 00 (defined at interface level), inspect the first interface class
        if dev_class_code == "00":
            for sub in sorted(os.listdir(base_dir)):
                if sub.startswith(f"{entry}:"):
                    iface_class = _read_sysfs_file(os.path.join(base_dir, sub, "bInterfaceClass")).lower().zfill(2)
                    if iface_class and iface_class != "00":
                        dev_class_code = iface_class
                        break

        product = _read_sysfs_file(os.path.join(dev_dir, "product"))
        mfg = _read_sysfs_file(os.path.join(dev_dir, "manufacturer"))
        serial_num = _read_sysfs_file(os.path.join(dev_dir, "serial"))

        dev_class = _USB_CLASS_NAMES.get(dev_class_code, "USB Device")
        instance_id = f"USB:{vid:04X}:{pid:04X}:{serial_num or entry}"
        display_desc = product or f"USB Device ({vid:04X}:{pid:04X})"

        devices.append(
            {
                "device": instance_id,
                "device_type": "usb",
                "description": display_desc,
                "manufacturer": mfg or "Unknown",
                "vid": vid,
                "pid": pid,
                "device_class": dev_class,
                "instance_id": instance_id,
                "is_busy": False,
            }
        )
    return devices


def _enumerate_macos_usb():
    """Enumerate connected USB devices on macOS using system_profiler."""
    try:
        out = subprocess.check_output(
            ["system_profiler", "SPUSBDataType", "-json"],
            stderr=subprocess.DEVNULL,
            timeout=5,
        )
        data = json.loads(out.decode("utf-8", errors="ignore"))
    except Exception:
        return []

    devices = []

    def _walk(items):
        for item in items or []:
            name = item.get("_name", "")
            vendor_id = item.get("vendor_id", "")
            product_id = item.get("product_id", "")
            mfg = item.get("manufacturer", "") or "Unknown"
            serial_num = item.get("serial_num", "") or item.get("location_id", "")

            vid = None
            pid = None
            if isinstance(vendor_id, str) and "0x" in vendor_id:
                try:
                    vid = int(vendor_id.split()[0], 16)
                except ValueError:
                    pass
            if isinstance(product_id, str) and "0x" in product_id:
                try:
                    pid = int(product_id.split()[0], 16)
                except ValueError:
                    pass

            if vid is not None and pid is not None:
                instance_id = f"USB:{vid:04X}:{pid:04X}:{serial_num or name}"
                devices.append(
                    {
                        "device": instance_id,
                        "device_type": "usb",
                        "description": name or f"USB Device ({vid:04X}:{pid:04X})",
                        "manufacturer": mfg,
                        "vid": vid,
                        "pid": pid,
                        "device_class": "USB Device",
                        "instance_id": instance_id,
                        "is_busy": False,
                    }
                )
            _walk(item.get("_items"))

    _walk(data.get("SPUSBDataType", []))
    return devices


def enumerate_usb_devices():
    """Return a list of connected USB device metadata dictionaries for the current OS."""
    sys_name = platform.system()
    if sys_name == "Windows":
        return _enumerate_windows_usb()
    if sys_name == "Linux":
        return _enumerate_linux_usb()
    if sys_name == "Darwin":
        return _enumerate_macos_usb()
    return []
