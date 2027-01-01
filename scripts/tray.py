#!/usr/bin/env python
"""Run the FretFlow hub as a system tray application.

The tray launcher wraps `scripts/run.py` instead of replacing it: migrations,
autoreload and the static build stay in one place. The difference is where the
output goes — the launcher starts `run.py` without a console window, collects
its stdout/stderr in memory and shows the lines in a log window that lives
behind a tray icon. Double click on the icon toggles the window; the menu can
open the hub in the browser, restart it or exit (which stops the server).

The tray backend is the only platform-specific part:

* Windows uses the Win32 API directly (`Shell_NotifyIconW` + a hidden window),
  so a real double click on the icon is available and no third-party packages
  are needed;
* Linux uses `pystray` (GTK/AppIndicator), see `backend/pyproject.toml` extra
  `tray`. AppIndicator opens the menu on a primary click, so the same toggle
  action lives in the menu.

Only one launcher may run at a time (otherwise the second server would fail to
bind the port): a named mutex on Windows, an abstract Unix socket on Linux.
"""

from __future__ import annotations

import ctypes
import gc
import os
import queue
import shlex
import signal
import socket
import subprocess
import sys
import threading
import webbrowser
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

IS_WINDOWS = os.name == "nt"

ROOT = Path(__file__).resolve().parents[1]
RUN_SCRIPT = ROOT / "scripts" / "run.py"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
DEV_PORT = 5173
SHUTDOWN_TIMEOUT = 5.0
WINDOW_START_TIMEOUT = 10.0
MAX_LOG_LINES = 5000
POLL_MS = 100
TRAY_TITLE = "FretFlow"
MUTEX_NAME = "Local\\FretFlowTray"
INSTANCE_ADDRESS = "\0fretflow-tray"
LOG_PREFIX = "[fretflow-tray]"


class TraySetupError(RuntimeError):
    """The tray or its log window could not be started."""


def target_url(argv: Sequence[str]) -> str:
    """Browser URL of the hub for the arguments passed to `scripts/run.py`."""
    host = DEFAULT_HOST
    port = DEFAULT_PORT
    dev = False
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--dev":
            dev = True
            index += 1
        elif arg == "--host" and index + 1 < len(argv):
            host = argv[index + 1]
            index += 2
        elif arg.startswith("--host="):
            host = arg.partition("=")[2]
            index += 1
        elif arg == "--port" and index + 1 < len(argv):
            port = _port_or_default(argv[index + 1], port)
            index += 2
        elif arg.startswith("--port="):
            port = _port_or_default(arg.partition("=")[2], port)
            index += 1
        else:
            index += 1
    if dev:
        port = DEV_PORT
    if host in ("", "0.0.0.0", "::"):
        host = DEFAULT_HOST
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"http://{host}:{port}/"


def _port_or_default(value: str, fallback: int) -> int:
    try:
        return int(value)
    except ValueError:
        return fallback


def show_error(message: str) -> None:
    """Report a startup failure where the user can see it (no console under pythonw)."""
    if sys.stderr is not None:
        print(message, file=sys.stderr, flush=True)
    if not IS_WINDOWS:
        return
    try:
        import ctypes as _ctypes  # noqa: PLC0415 - Windows only

        user32 = _ctypes.WinDLL("user32", use_last_error=True)
        user32.MessageBoxW.argtypes = [
            _ctypes.c_void_p,
            _ctypes.c_wchar_p,
            _ctypes.c_wchar_p,
            _ctypes.c_uint,
        ]
        user32.MessageBoxW.restype = _ctypes.c_int
        user32.MessageBoxW(None, message, TRAY_TITLE, 0x10)  # MB_ICONERROR
    except OSError:
        pass


def acquire_single_instance() -> Any | None:
    """Lock that keeps a second tray launcher from starting the hub again."""
    if IS_WINDOWS:
        import ctypes as _ctypes  # noqa: PLC0415 - Windows only

        kernel32 = _ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateMutexW.argtypes = [
            _ctypes.c_void_p,
            _ctypes.c_int,
            _ctypes.c_wchar_p,
        ]
        kernel32.CreateMutexW.restype = _ctypes.c_void_p
        kernel32.CloseHandle.argtypes = [_ctypes.c_void_p]
        kernel32.CloseHandle.restype = _ctypes.c_int
        handle = kernel32.CreateMutexW(None, False, MUTEX_NAME)
        if not handle:
            return None
        if _ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
            kernel32.CloseHandle(handle)
            return None
        return handle
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        sock.bind(INSTANCE_ADDRESS)
    except OSError:
        sock.close()
        return None
    return sock


def release_single_instance(lock: Any) -> None:
    if IS_WINDOWS:
        import ctypes as _ctypes  # noqa: PLC0415 - Windows only

        kernel32 = _ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CloseHandle.argtypes = [_ctypes.c_void_p]
        kernel32.CloseHandle.restype = _ctypes.c_int
        kernel32.CloseHandle(lock)
    else:
        lock.close()


def console_python() -> str:
    """Interpreter for `run.py` that can own a hidden console on Windows.

    `pythonw.exe` has no console; a console child started from it would pop up
    a new window. The sibling `python.exe` started with `SW_HIDE` keeps one
    hidden console for itself and every descendant (uvicorn, npm, alembic).
    """
    executable = Path(sys.executable)
    if IS_WINDOWS and executable.name.lower() == "pythonw.exe":
        candidate = executable.with_name("python.exe")
        if candidate.is_file():
            return str(candidate)
    return sys.executable


class HubProcess:
    """The supervised `scripts/run.py` child and its output lines."""

    def __init__(self, argv: Sequence[str], on_line: Callable[[str], None]) -> None:
        self.argv = list(argv)
        self._on_line = on_line
        self._lock = threading.Lock()
        self._child: subprocess.Popen[str] | None = None

    def start(self) -> None:
        with self._lock:
            if self._child is not None and self._child.poll() is None:
                return
            self._emit(f"{LOG_PREFIX} запуск сервера")
            self._child = self._spawn()
            child = self._child
        threading.Thread(
            target=self._read,
            args=(child,),
            name="fretflow-logs",
            daemon=True,
        ).start()

    def _spawn(self) -> subprocess.Popen[str]:
        command = [console_python(), "-u", str(RUN_SCRIPT), *self.argv]
        env = dict(os.environ)
        env["PYTHONUTF8"] = "1"
        kwargs: dict[str, Any] = {
            "cwd": str(ROOT),
            "env": env,
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "bufsize": 1,
        }
        if IS_WINDOWS:
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startupinfo.wShowWindow = subprocess.SW_HIDE
            kwargs["startupinfo"] = startupinfo
            kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            kwargs["start_new_session"] = True
        self._emit(f"{LOG_PREFIX} + {shlex.join(command)}")
        return subprocess.Popen(command, **kwargs)

    def _emit(self, line: str) -> None:
        self._on_line(line)

    def _read(self, child: subprocess.Popen[str]) -> None:
        stream = child.stdout
        if stream is None:
            return
        try:
            for line in stream:
                self._emit(line.rstrip("\r\n"))
        except (OSError, ValueError):
            pass
        finally:
            try:
                stream.close()
            except OSError:
                pass
            code = child.wait()
            self._emit(f"{LOG_PREFIX} сервер остановлен (код {code})")

    def stop(self) -> None:
        with self._lock:
            child = self._child
            self._child = None
        if child is None or child.poll() is not None:
            return
        _interrupt(child)
        try:
            child.wait(timeout=SHUTDOWN_TIMEOUT)
            return
        except subprocess.TimeoutExpired:
            pass
        _kill_tree(child)
        try:
            child.wait(timeout=SHUTDOWN_TIMEOUT)
        except subprocess.TimeoutExpired:
            child.kill()

    def restart(self) -> None:
        self.stop()
        self.start()


def _interrupt(child: subprocess.Popen[Any]) -> None:
    """Ask `run.py` to stop gracefully so it shuts its own children down."""
    if IS_WINDOWS:
        _windows_interrupt(child)
        return
    try:
        os.killpg(os.getpgid(child.pid), signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        child.terminate()


def _windows_interrupt(child: subprocess.Popen[Any]) -> None:
    """Send CTRL_BREAK to the child's hidden console and its process group."""
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.AttachConsole.argtypes = [ctypes.c_uint32]
        kernel32.AttachConsole.restype = ctypes.c_int
        kernel32.SetConsoleCtrlHandler.argtypes = [ctypes.c_void_p, ctypes.c_int]
        kernel32.SetConsoleCtrlHandler.restype = ctypes.c_int
        kernel32.GenerateConsoleCtrlEvent.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        kernel32.GenerateConsoleCtrlEvent.restype = ctypes.c_int
        kernel32.FreeConsole.argtypes = []
        kernel32.FreeConsole.restype = ctypes.c_int
        attached = bool(kernel32.AttachConsole(child.pid))
        try:
            kernel32.SetConsoleCtrlHandler(None, True)
            kernel32.GenerateConsoleCtrlEvent(signal.CTRL_BREAK_EVENT, child.pid)
        finally:
            if attached:
                kernel32.FreeConsole()
    except (OSError, ValueError):
        pass


def _kill_tree(child: subprocess.Popen[Any]) -> None:
    """Last-resort stop of the child together with its descendants."""
    if IS_WINDOWS:
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(child.pid)],
            capture_output=True,
            check=False,
        )
        return
    try:
        os.killpg(os.getpgid(child.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        child.kill()


def _window_loop(
    logs: queue.Queue[str],
    actions: queue.Queue[str],
    url: str,
    ready: threading.Event,
) -> None:
    """Tk log window; runs in its own thread because the tray owns the main loop."""
    import tkinter as tk  # noqa: PLC0415 - optional GUI module
    from tkinter import font as tkfont  # noqa: PLC0415 - optional GUI module

    root = tk.Tk()
    try:
        _build_window(root, tk, tkfont, logs, actions, url)
        ready.set()
        root.mainloop()
    finally:
        try:
            if root.winfo_exists():
                root.destroy()
        except tk.TclError:
            pass
        # Release the Tcl interpreter in the thread that created it.
        root = None
        gc.collect()


def _build_window(
    root: Any,
    tk: Any,
    tkfont: Any,
    logs: queue.Queue[str],
    actions: queue.Queue[str],
    url: str,
) -> None:
    background = "#080b10"
    foreground = "#d7e0ea"
    accent = "#8bf05f"
    muted = "#8b949e"
    log_background = "#0d1117"

    root.title("FretFlow — логи сервера")
    root.geometry("920x560")
    root.minsize(560, 320)
    root.configure(bg=background)

    families = set(tkfont.families(root))
    mono = next(
        (
            name
            for name in (
                "Cascadia Mono",
                "Consolas",
                "DejaVu Sans Mono",
                "Liberation Mono",
                "Courier New",
            )
            if name in families
        ),
        "TkFixedFont",
    )

    header = tk.Frame(root, bg=background)
    header.pack(fill="x", padx=12, pady=(10, 6))
    tk.Label(
        header,
        text="FretFlow",
        fg=accent,
        bg=background,
        font=(mono, 11, "bold"),
    ).pack(side="left")
    tk.Label(
        header,
        text=url,
        fg=foreground,
        bg=background,
        font=(mono, 10),
    ).pack(side="left", padx=(12, 0))

    body = tk.Frame(root, bg=background)
    body.pack(fill="both", expand=True, padx=12, pady=(0, 8))
    text = tk.Text(
        body,
        bg=log_background,
        fg=foreground,
        insertbackground=foreground,
        selectbackground="#1f6feb",
        relief="flat",
        borderwidth=0,
        highlightthickness=0,
        wrap="word",
        font=(mono, 10),
        padx=10,
        pady=8,
        state="disabled",
    )
    scrollbar = tk.Scrollbar(body, command=text.yview)
    text.configure(yscrollcommand=scrollbar.set)
    scrollbar.pack(side="right", fill="y")
    text.pack(side="left", fill="both", expand=True)

    def set_clipboard(value: str) -> None:
        root.clipboard_clear()
        root.clipboard_append(value)
        root.update_idletasks()

    def copy_selection(_event: Any = None) -> str:
        if text.tag_ranges("sel"):
            set_clipboard(text.get("sel.first", "sel.last"))
        return "break"

    def select_all(_event: Any = None) -> str:
        text.tag_add("sel", "1.0", "end-1c")
        text.mark_set("insert", "1.0")
        return "break"

    def copy_all(_event: Any = None) -> str:
        set_clipboard(text.get("1.0", "end-1c"))
        return "break"

    menu = tk.Menu(root, tearoff=0)
    menu.add_command(label="Копировать", command=copy_selection)
    menu.add_command(label="Выделить всё", command=select_all)
    menu.add_separator()
    menu.add_command(label="Копировать всё", command=copy_all)

    def show_menu(event: Any) -> str:
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()
        return "break"

    text.bind("<Control-c>", copy_selection)
    text.bind("<Control-C>", copy_selection)
    text.bind("<Control-Insert>", copy_selection)
    text.bind("<Control-a>", select_all)
    text.bind("<Control-A>", select_all)
    text.bind("<Control-Shift-c>", copy_all)
    text.bind("<Control-Shift-C>", copy_all)
    text.bind("<Button-3>", show_menu)

    tk.Button(
        header,
        text="Копировать всё",
        command=copy_all,
        fg=background,
        bg=accent,
        activeforeground=background,
        activebackground=foreground,
        relief="flat",
        borderwidth=0,
        highlightthickness=0,
        padx=10,
        pady=3,
        font=(mono, 9, "bold"),
        cursor="hand2",
    ).pack(side="right")

    tk.Label(
        root,
        text=(
            "Текст логов можно выделять мышью и копировать (Ctrl+C). "
            "Закройте окно, чтобы свернуть его в трей."
        ),
        fg=muted,
        bg=background,
        font=(mono, 9),
    ).pack(pady=(0, 8))

    def append(line: str) -> None:
        at_bottom = text.yview()[1] >= 0.999
        text.configure(state="normal")
        text.insert("end", line + "\n")
        total = int(text.index("end-1c").split(".")[0])
        if total > MAX_LOG_LINES:
            text.delete("1.0", f"{total - MAX_LOG_LINES + 1}.0")
        text.configure(state="disabled")
        if at_bottom:
            text.see("end")

    def toggle() -> None:
        if root.state() in ("withdrawn", "iconic"):
            root.deiconify()
            root.lift()
            root.focus_force()
            text.see("end")
        else:
            root.withdraw()

    def poll() -> None:
        for _ in range(500):
            try:
                line = logs.get_nowait()
            except queue.Empty:
                break
            append(line)
        while True:
            try:
                action = actions.get_nowait()
            except queue.Empty:
                break
            if action == "toggle":
                toggle()
            elif action == "quit":
                root.destroy()
                return
        delay = 1 if not logs.empty() else POLL_MS
        root.after(delay, poll)

    root.protocol("WM_DELETE_WINDOW", root.withdraw)
    root.withdraw()
    root.after(POLL_MS, poll)


class TrayApp:
    """Glue between the tray backend, the hub child and the log window."""

    def __init__(self, argv: Sequence[str]) -> None:
        self.argv = list(argv)
        self.url = target_url(self.argv)
        self.logs: queue.Queue[str] = queue.Queue()
        self.actions: queue.Queue[str] = queue.Queue()
        self.hub = HubProcess(self.argv, self.logs.put)
        self.tray: Any = None
        self._quit = threading.Event()
        self._shutdown_started = threading.Event()
        self._op_lock = threading.Lock()
        self._window_ready = threading.Event()
        self._window_error: BaseException | None = None
        self._window_thread = threading.Thread(
            target=self._window_thread,
            name="fretflow-window",
            daemon=True,
        )

    def _window_thread(self) -> None:
        try:
            _window_loop(
                self.logs,
                self.actions,
                self.url,
                self._window_ready,
            )
        except BaseException as exc:  # surface GUI init errors in the dialog
            self._window_error = exc
        finally:
            self._window_ready.set()

    def install_signal_handlers(self) -> None:
        def handler(signum: int, frame: Any) -> None:
            self.request_quit()

        for name in ("SIGINT", "SIGTERM", "SIGHUP", "SIGBREAK"):
            sig = getattr(signal, name, None)
            if sig is None:
                continue
            try:
                signal.signal(sig, handler)
            except (OSError, ValueError):
                pass

    def toggle_window(self) -> None:
        self.actions.put("toggle")

    def open_browser(self) -> None:
        threading.Thread(
            target=lambda: webbrowser.open(self.url),
            name="fretflow-browser",
            daemon=True,
        ).start()

    def restart(self) -> None:
        if self._quit.is_set():
            return
        threading.Thread(
            target=self._do_restart,
            name="fretflow-restart",
            daemon=True,
        ).start()

    def _do_restart(self) -> None:
        with self._op_lock:
            if self._quit.is_set():
                return
            self.logs.put(f"{LOG_PREFIX} перезапуск сервера")
            self.hub.restart()

    def request_quit(self) -> None:
        if self._shutdown_started.is_set():
            return
        self._shutdown_started.set()
        self._quit.set()
        threading.Thread(
            target=self._shutdown,
            name="fretflow-shutdown",
            daemon=True,
        ).start()

    def _shutdown(self) -> None:
        with self._op_lock:
            self.logs.put(f"{LOG_PREFIX} остановка сервера")
            self.hub.stop()
        self.actions.put("quit")
        if self.tray is not None:
            self.tray.stop()

    def run(self) -> int:
        self._window_thread.start()
        if not self._window_ready.wait(timeout=WINDOW_START_TIMEOUT):
            raise TraySetupError("окно логов не запустилось за отведённое время")
        if self._window_error is not None:
            raise TraySetupError(f"окно логов недоступно: {self._window_error}")
        self.hub.start()
        try:
            self.tray.run()
        finally:
            self._quit.set()
            self.hub.stop()
            self.actions.put("quit")
            self._window_thread.join(timeout=3.0)
        return 0


# --- Linux tray (pystray) ---------------------------------------------------


def _tray_image(Image: Any, ImageDraw: Any) -> Any:
    size = 64
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    accent = (139, 240, 95, 255)
    draw.rounded_rectangle(
        (4, 4, size - 4, size - 4),
        radius=14,
        fill=(8, 11, 16, 255),
        outline=accent,
        width=4,
    )
    for x in (21, 39):
        draw.line((x, 20, x, 46), fill=accent, width=5)
        draw.line((x, 22, x + 10, 22), fill=accent, width=5)
        draw.line((x, 34, x + 7, 34), fill=accent, width=5)
    return image


class PystrayTray:
    """Cross-desktop tray icon for Linux via pystray (GTK/AppIndicator)."""

    def __init__(self, app: TrayApp, pystray: Any, Image: Any, ImageDraw: Any) -> None:
        self.app = app
        self._pystray = pystray
        self._image = _tray_image(Image, ImageDraw)
        self._icon: Any = None

    def run(self) -> None:
        pystray = self._pystray
        menu = pystray.Menu(
            pystray.MenuItem(
                "Показать / скрыть логи",
                lambda icon, item: self.app.toggle_window(),
            ),
            pystray.MenuItem(
                "Открыть в браузере",
                lambda icon, item: self.app.open_browser(),
            ),
            pystray.MenuItem(
                "Перезапустить сервер",
                lambda icon, item: self.app.restart(),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                "Выход",
                lambda icon, item: self.app.request_quit(),
            ),
        )
        self._icon = pystray.Icon("fretflow", self._image, TRAY_TITLE, menu)
        self._icon.run(setup=self._setup)

    def _setup(self, icon: Any) -> None:
        icon.visible = True
        # pystray resets SIGINT on GTK and blocks in GLib.MainLoop; a periodic
        # timeout wakes Python so signal handlers are delivered on the main
        # thread. The handler itself has to be re-installed from that thread.
        try:
            from gi.repository import GLib  # noqa: PLC0415 - Linux tray only
        except (ImportError, ValueError):
            return

        def restore_signals() -> bool:
            self.app.install_signal_handlers()
            return False

        def tick() -> bool:
            return True

        GLib.timeout_add(0, restore_signals)
        GLib.timeout_add(200, tick)

    def stop(self) -> None:
        if self._icon is not None:
            self._icon.stop()


def _create_tray(app: TrayApp) -> Any:
    if IS_WINDOWS:
        return WindowsTray(app)
    try:
        import pystray  # noqa: PLC0415 - Linux tray only
        from PIL import Image, ImageDraw  # noqa: PLC0415 - Linux tray only
    except ImportError as exc:
        raise TraySetupError(
            "Для иконки в трее на Linux нужны pystray и Pillow.\n"
            'Установите: pip install -e "./backend[tray]"\n'
            "Также нужны системные пакеты python3-tk и python3-gi "
            "(GTK/AppIndicator).\n"
            f"Подробности: {exc}"
        ) from exc
    return PystrayTray(app, pystray, Image, ImageDraw)


# --- Windows tray (Win32 API) -----------------------------------------------

_WM_CLOSE = 0x0010
_WM_DESTROY = 0x0002
_WM_TIMER = 0x0113
_WM_NULL = 0x0000
_WM_CONTEXTMENU = 0x007B
_WM_LBUTTONDBLCLK = 0x0203
_WM_RBUTTONUP = 0x0205
_WM_APP = 0x8000
_WM_TRAY = _WM_APP + 1

_NIM_ADD = 0x00000000
_NIM_DELETE = 0x00000002
_NIF_MESSAGE = 0x00000001
_NIF_ICON = 0x00000002
_NIF_TIP = 0x00000004

_MF_STRING = 0x00000000
_MF_SEPARATOR = 0x00000800
_TPM_RIGHTALIGN = 0x0008
_TPM_BOTTOMALIGN = 0x0020
_TPM_RETURNCMD = 0x0100
_TPM_NONOTIFY = 0x0080


def _win32_api() -> Any:
    """ctypes bindings for the small Win32 surface the tray needs."""
    from ctypes import wintypes  # noqa: PLC0415 - Windows only
    from types import SimpleNamespace  # noqa: PLC0415 - Windows only

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    lresult = ctypes.c_ssize_t
    wndproc_type = ctypes.WINFUNCTYPE(
        lresult,
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    )

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT),
            ("lpfnWndProc", wndproc_type),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
        ]

    class NOTIFYICONDATAW(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("hWnd", wintypes.HWND),
            ("uID", wintypes.UINT),
            ("uFlags", wintypes.UINT),
            ("uCallbackMessage", wintypes.UINT),
            ("hIcon", wintypes.HICON),
            ("szTip", wintypes.WCHAR * 128),
            ("dwState", wintypes.DWORD),
            ("dwStateMask", wintypes.DWORD),
            ("szInfo", wintypes.WCHAR * 256),
            ("uVersion", wintypes.UINT),
            ("szInfoTitle", wintypes.WCHAR * 64),
            ("dwInfoFlags", wintypes.DWORD),
            ("guidItem", GUID),
            ("hBalloonIcon", wintypes.HICON),
        ]

    user32.DefWindowProcW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.DefWindowProcW.restype = lresult
    user32.RegisterClassW.argtypes = [ctypes.POINTER(WNDCLASSW)]
    user32.RegisterClassW.restype = wintypes.ATOM
    user32.UnregisterClassW.argtypes = [wintypes.LPCWSTR, wintypes.HINSTANCE]
    user32.UnregisterClassW.restype = wintypes.BOOL
    user32.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        wintypes.LPVOID,
    ]
    user32.CreateWindowExW.restype = wintypes.HWND
    user32.DestroyWindow.argtypes = [wintypes.HWND]
    user32.DestroyWindow.restype = wintypes.BOOL
    user32.GetMessageW.argtypes = [
        ctypes.POINTER(wintypes.MSG),
        wintypes.HWND,
        wintypes.UINT,
        wintypes.UINT,
    ]
    user32.GetMessageW.restype = ctypes.c_int
    user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.TranslateMessage.restype = wintypes.BOOL
    user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user32.DispatchMessageW.restype = lresult
    user32.PostMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.PostMessageW.restype = wintypes.BOOL
    user32.PostQuitMessage.argtypes = [ctypes.c_int]
    user32.PostQuitMessage.restype = None
    user32.RegisterWindowMessageW.argtypes = [wintypes.LPCWSTR]
    user32.RegisterWindowMessageW.restype = wintypes.UINT
    user32.SetTimer.argtypes = [
        wintypes.HWND,
        ctypes.c_size_t,
        wintypes.UINT,
        ctypes.c_void_p,
    ]
    user32.SetTimer.restype = ctypes.c_size_t
    user32.KillTimer.argtypes = [wintypes.HWND, ctypes.c_size_t]
    user32.KillTimer.restype = wintypes.BOOL
    user32.CreatePopupMenu.argtypes = []
    user32.CreatePopupMenu.restype = wintypes.HMENU
    user32.AppendMenuW.argtypes = [
        wintypes.HMENU,
        wintypes.UINT,
        ctypes.c_size_t,
        wintypes.LPCWSTR,
    ]
    user32.AppendMenuW.restype = wintypes.BOOL
    user32.SetMenuDefaultItem.argtypes = [wintypes.HMENU, wintypes.UINT, wintypes.UINT]
    user32.SetMenuDefaultItem.restype = wintypes.BOOL
    user32.TrackPopupMenuEx.argtypes = [
        wintypes.HMENU,
        wintypes.UINT,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        ctypes.c_void_p,
    ]
    user32.TrackPopupMenuEx.restype = wintypes.UINT
    user32.DestroyMenu.argtypes = [wintypes.HMENU]
    user32.DestroyMenu.restype = wintypes.BOOL
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.SetForegroundWindow.restype = wintypes.BOOL
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    kernel32.GetModuleHandleW.restype = wintypes.HINSTANCE
    user32.LoadIconW.argtypes = [wintypes.HINSTANCE, ctypes.c_void_p]
    user32.LoadIconW.restype = wintypes.HICON
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    user32.DestroyIcon.restype = wintypes.BOOL
    shell32.Shell_NotifyIconW.argtypes = [wintypes.DWORD, ctypes.c_void_p]
    shell32.Shell_NotifyIconW.restype = wintypes.BOOL
    shell32.ExtractIconExW.argtypes = [
        wintypes.LPCWSTR,
        ctypes.c_int,
        ctypes.POINTER(wintypes.HICON),
        ctypes.POINTER(wintypes.HICON),
        wintypes.UINT,
    ]
    shell32.ExtractIconExW.restype = wintypes.UINT

    return SimpleNamespace(
        ctypes=ctypes,
        wintypes=wintypes,
        user32=user32,
        shell32=shell32,
        kernel32=kernel32,
        WNDPROC=wndproc_type,
        WNDCLASSW=WNDCLASSW,
        NOTIFYICONDATAW=NOTIFYICONDATAW,
        POINT=wintypes.POINT,
        MSG=wintypes.MSG,
    )


class WindowsTray:
    """Tray icon via Win32: double click toggles logs, right click opens menu."""

    CMD_TOGGLE = 1
    CMD_OPEN = 2
    CMD_RESTART = 3
    CMD_QUIT = 4
    ICON_ID = 1

    def __init__(self, app: TrayApp) -> None:
        self.app = app
        self.api = _win32_api()
        self._hwnd: int = 0
        self._hicon: Any = None
        self._owned_icon = False
        self._class_name = f"FretFlowTrayWindow_{os.getpid()}"
        self._wndproc_ref: Any = None
        self._taskbar_created = self.api.user32.RegisterWindowMessageW("TaskbarCreated")

    def run(self) -> None:
        api = self.api
        ctypes_mod = api.ctypes
        self._wndproc_ref = api.WNDPROC(self._wndproc)
        instance = api.kernel32.GetModuleHandleW(None)
        window_class = api.WNDCLASSW()
        window_class.lpfnWndProc = self._wndproc_ref
        window_class.hInstance = instance
        window_class.lpszClassName = self._class_name
        atom = api.user32.RegisterClassW(ctypes_mod.byref(window_class))
        if not atom:
            raise TraySetupError(
                f"не удалось зарегистрировать окно трея "
                f"(код {ctypes_mod.get_last_error()})"
            )
        hwnd = api.user32.CreateWindowExW(
            0,
            self._class_name,
            TRAY_TITLE,
            0,
            0,
            0,
            0,
            0,
            None,
            None,
            instance,
            None,
        )
        if not hwnd:
            api.user32.UnregisterClassW(self._class_name, instance)
            raise TraySetupError(
                f"не удалось создать окно трея (код {ctypes_mod.get_last_error()})"
            )
        self._hwnd = hwnd
        self._hicon, self._owned_icon = self._load_icon()
        try:
            if not self._add_icon():
                raise TraySetupError("не удалось добавить иконку в системный трей")
            api.user32.SetTimer(hwnd, 1, 200, None)
            message = api.MSG()
            while True:
                result = api.user32.GetMessageW(ctypes_mod.byref(message), None, 0, 0)
                if result <= 0:
                    break
                api.user32.TranslateMessage(ctypes_mod.byref(message))
                api.user32.DispatchMessageW(ctypes_mod.byref(message))
        finally:
            api.user32.KillTimer(hwnd, 1)
            if self._hwnd:
                api.user32.DestroyWindow(self._hwnd)
                self._hwnd = 0
            if self._owned_icon and self._hicon:
                api.user32.DestroyIcon(self._hicon)
            api.user32.UnregisterClassW(self._class_name, instance)

    def stop(self) -> None:
        if self._hwnd:
            self.api.user32.PostMessageW(self._hwnd, _WM_CLOSE, 0, 0)

    def _load_icon(self) -> tuple[Any, bool]:
        api = self.api
        ctypes_mod = api.ctypes
        large = api.wintypes.HICON()
        count = api.shell32.ExtractIconExW(
            sys.executable,
            0,
            ctypes_mod.byref(large),
            None,
            1,
        )
        if count and large.value:
            return large, True
        # IDI_APPLICATION as a fallback; shared icons must not be destroyed.
        icon = api.user32.LoadIconW(None, ctypes_mod.c_void_p(32512))
        return icon, False

    def _add_icon(self) -> bool:
        api = self.api
        data = api.NOTIFYICONDATAW()
        data.cbSize = api.ctypes.sizeof(api.NOTIFYICONDATAW)
        data.hWnd = self._hwnd
        data.uID = self.ICON_ID
        data.uFlags = _NIF_MESSAGE | _NIF_ICON | _NIF_TIP
        data.uCallbackMessage = _WM_TRAY
        data.hIcon = self._hicon
        data.szTip = TRAY_TITLE
        return bool(api.shell32.Shell_NotifyIconW(_NIM_ADD, api.ctypes.byref(data)))

    def _remove_icon(self) -> None:
        if not self._hwnd:
            return
        api = self.api
        data = api.NOTIFYICONDATAW()
        data.cbSize = api.ctypes.sizeof(api.NOTIFYICONDATAW)
        data.hWnd = self._hwnd
        data.uID = self.ICON_ID
        api.shell32.Shell_NotifyIconW(_NIM_DELETE, api.ctypes.byref(data))

    def _wndproc(
        self,
        hwnd: int,
        message: int,
        wparam: int,
        lparam: int,
    ) -> int:
        api = self.api
        if message == _WM_TRAY:
            if lparam == _WM_LBUTTONDBLCLK:
                self.app.toggle_window()
            elif lparam in (_WM_RBUTTONUP, _WM_CONTEXTMENU):
                self._show_menu(hwnd)
            return 0
        if message == self._taskbar_created:
            self._add_icon()
            return 0
        if message == _WM_CLOSE:
            api.user32.DestroyWindow(hwnd)
            return 0
        if message == _WM_DESTROY:
            self._remove_icon()
            api.user32.PostQuitMessage(0)
            return 0
        if message == _WM_TIMER:
            return 0
        return api.user32.DefWindowProcW(hwnd, message, wparam, lparam)

    def _show_menu(self, hwnd: int) -> None:
        api = self.api
        ctypes_mod = api.ctypes
        menu = api.user32.CreatePopupMenu()
        if not menu:
            return
        command = 0
        try:
            api.user32.AppendMenuW(
                menu, _MF_STRING, self.CMD_TOGGLE, "Показать / скрыть логи"
            )
            api.user32.AppendMenuW(
                menu, _MF_STRING, self.CMD_OPEN, "Открыть в браузере"
            )
            api.user32.AppendMenuW(
                menu, _MF_STRING, self.CMD_RESTART, "Перезапустить сервер"
            )
            api.user32.AppendMenuW(menu, _MF_SEPARATOR, 0, None)
            api.user32.AppendMenuW(menu, _MF_STRING, self.CMD_QUIT, "Выход")
            api.user32.SetMenuDefaultItem(menu, self.CMD_TOGGLE, 0)
            point = api.POINT()
            api.user32.GetCursorPos(ctypes_mod.byref(point))
            api.user32.SetForegroundWindow(hwnd)
            command = api.user32.TrackPopupMenuEx(
                menu,
                _TPM_RIGHTALIGN | _TPM_BOTTOMALIGN | _TPM_RETURNCMD | _TPM_NONOTIFY,
                point.x,
                point.y,
                hwnd,
                None,
            )
            api.user32.PostMessageW(hwnd, _WM_NULL, 0, 0)
        finally:
            api.user32.DestroyMenu(menu)
        if command == self.CMD_TOGGLE:
            self.app.toggle_window()
        elif command == self.CMD_OPEN:
            self.app.open_browser()
        elif command == self.CMD_RESTART:
            self.app.restart()
        elif command == self.CMD_QUIT:
            self.app.request_quit()


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    lock = acquire_single_instance()
    if lock is None:
        show_error("FretFlow уже запущен: иконка в системном трее.")
        return 0
    try:
        app = TrayApp(args)
        app.tray = _create_tray(app)
        app.install_signal_handlers()
        return app.run()
    except Exception as exc:
        show_error(f"Не удалось запустить FretFlow в трее:\n{exc}")
        return 1
    finally:
        release_single_instance(lock)


if __name__ == "__main__":
    raise SystemExit(main())
