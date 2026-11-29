import os
import sys
import webview
import subprocess
import time
import threading
import ctypes
from ctypes import wintypes
import pystray
import socket
from PIL import Image, ImageDraw

# --- SINGLE INSTANCE LOCK ---
try:
    lock_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    lock_socket.bind(('127.0.0.1', 47123))
except socket.error:
    print("BoltFire is already running. Closing duplicate instance.")
    sys.exit(0)
# ----------------------------

# --- NATIVE WIN32 API SETUP (No PowerShell or taskkill needed) ---
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
SW_MINIMIZE = 6

user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
kernel32.TerminateProcess.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL

EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

def get_visible_window_processes():
    """Returns a list of (hwnd, pid, exe_name_lower) for all visible titled windows."""
    results = []

    def callback(hwnd, lParam):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value:
                h_proc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
                if h_proc:
                    try:
                        buf = ctypes.create_unicode_buffer(512)
                        size = wintypes.DWORD(512)
                        if kernel32.QueryFullProcessImageNameW(h_proc, 0, buf, ctypes.byref(size)):
                            exe_name = os.path.basename(buf.value).lower()
                            results.append((hwnd, pid.value, exe_name))
                    finally:
                        kernel32.CloseHandle(h_proc)
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return results
# ---------------------------------------------------------------

REG_PATH = r"SOFTWARE\BoltFire\Settings"

def get_asset_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

def create_tray_icon():
    icon_path = get_asset_path('boltfire logo_main.ico')
    if os.path.exists(icon_path):
        return Image.open(icon_path)
        
    image = Image.new('RGB', (64, 64), color=(101, 163, 13))
    draw = ImageDraw.Draw(image)
    draw.ellipse((16, 16, 48, 48), fill=(255, 255, 255))
    return image

def start_system_tray(bridge):
    def on_click(icon, item):
        bridge._window.show()
        icon.stop()

    def update_tooltip(icon):
        icon.visible = True
        while bridge.is_locked and icon.visible:
            remaining = bridge.end_time - time.time()
            if remaining > 0:
                mins = int(remaining // 60)
                secs = int(remaining % 60)
                icon.title = f"{mins} mins, {secs} secs left"
            else:
                icon.title = "Session complete!"
            time.sleep(1)

    icon = pystray.Icon("BoltFire", create_tray_icon(), "BoltFire", menu=pystray.Menu(
        pystray.MenuItem("Open", on_click, default=True)
    ))
    
    threading.Thread(target=update_tooltip, args=(icon,), daemon=True).start()
    icon.run()

class BoltFireBridge:
    def __init__(self):
        self.is_locked = False
        self.end_time = 0
        self._window = None

    def get_running_apps(self):
        try:
            apps = set()
            sys_excludes = {
                'explorer.exe', 'applicationframehost.exe', 'systemsettings.exe',
                'ctfmon.exe', 'shellexperiencehost.exe', 'textinputhost.exe',
                'searchhost.exe', 'startmenuexperiencehost.exe'
            }
            current_exe = os.path.basename(sys.executable).lower()

            for _, _, exe_name in get_visible_window_processes():
                if exe_name and exe_name not in sys_excludes and exe_name != current_exe:
                    apps.add(exe_name[:-4] if exe_name.endswith('.exe') else exe_name)

            return sorted(list(apps))
        except Exception as e:
            print(f"Error fetching apps: {e}")
            return []

    def browse_for_exe(self):
        try:
            result = webview.windows[0].create_file_dialog(
                webview.OPEN_DIALOG, 
                allow_multiple=True, 
                file_types=('Executable Files (*.exe)', 'All Files (*.*)')
            )
            if result:
                apps = []
                for path in result:
                    filename = os.path.basename(path)
                    if filename.lower().endswith('.exe'):
                        apps.append(filename[:-4])
                return apps
            return []
        except Exception as e:
            print(f"Error opening file dialog: {e}")
            return []

    def activate_lock(self, payload):
        whitelist_data = payload.get("whitelist", "explorer.exe, taskmgr.exe")
        block_task = payload.get("blockTaskManager", True)
        block_sets = payload.get("blockSettings", True)
        duration_mins = payload.get("durationMinutes", 0)
        block_action = payload.get("blockAction", "close") 
        notify_end = payload.get("notifyEnd", True)

        if duration_mins == 0:
            return {"status": "error", "message": "No duration set!"}

        self.is_locked = True
        self.end_time = time.time() + (duration_mins * 60)

        print(f"Starting block for {duration_mins} minutes. Allowed: {whitelist_data}")

        thread = threading.Thread(
            target=self._enforce_lock_loop, 
            args=(whitelist_data, block_task, block_sets, duration_mins, block_action, notify_end),
            daemon=True
        )
        thread.start()
        
        return {"status": "success", "message": f"Lock activated for {duration_mins} minutes!"}

    def _enforce_lock_loop(self, whitelist_data, block_task, block_sets, duration_mins, block_action, notify_end):
        whitelist = {app.strip().lower() for app in whitelist_data.split(',') if app.strip()}
        
        current_exe = os.path.basename(sys.executable).lower()
        whitelist.add(current_exe)

        if not block_task:
            whitelist.add("taskmgr.exe")

        sys_excludes = {
            'explorer.exe', 'applicationframehost.exe', 'ctfmon.exe',
            'searchhost.exe', 'startmenuexperiencehost.exe',
            'shellexperiencehost.exe', 'textinputhost.exe', 'lockapp.exe'
        }
        whitelist.update(sys_excludes)
        
        while time.time() < self.end_time or duration_mins == -1:
            try:
                for hwnd, pid, exe_name in get_visible_window_processes():
                    if exe_name not in whitelist:
                        if block_action == "minimize":
                            user32.ShowWindow(hwnd, SW_MINIMIZE)
                        else:
                            h_proc = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
                            if h_proc:
                                try:
                                    kernel32.TerminateProcess(h_proc, 1)
                                finally:
                                    kernel32.CloseHandle(h_proc)
            except Exception as e:
                print(f"Enforce loop error: {e}")
                
            time.sleep(1.5) 
            
        print("Timer complete. Lock lifted.")
        self.is_locked = False
        
        if notify_end:
            try:
                toast_ps = r"""
                $XML = '<toast><visual><binding template="ToastText02"><text id="1">BoltFire</text><text id="2">Your block session has finished!</text></binding></visual></toast>'
                $XmlDocument = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]::new()
                $XmlDocument.loadXml($XML)
                $AppId = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\WindowsPowerShell\v1.0\powershell.exe'
                [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]::CreateToastNotifier($AppId).Show($XmlDocument)
                """
                subprocess.run(["powershell", "-Command", toast_ps], creationflags=subprocess.CREATE_NO_WINDOW)
            except Exception:
                pass

if __name__ == "__main__":
    bridge = BoltFireBridge()
    html_path = get_asset_path("index.html")

    if not os.path.exists(html_path):
        print(f"Error: Template asset not found at {html_path}")
        sys.exit(1)

    window = webview.create_window(
        title="BoltFire - Focus & Blocker",
        url=html_path,  
        js_api=bridge,   
        width=850,
        height=650,
        resizable=True,
        min_size=(700, 500)
    )

    bridge._window = window

    def on_closing():
        if bridge.is_locked:
            window.hide() 
            threading.Thread(target=start_system_tray, args=(bridge,), daemon=True).start()
            return False  
        return True

    window.events.closing += on_closing

    webview.start(private_mode=False, icon=get_asset_path('boltfire logo_main.ico'))
