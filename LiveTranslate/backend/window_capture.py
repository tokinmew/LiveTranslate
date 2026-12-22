"""Bounded, opt-in capture of one application client area, without desktop fallback.

PrintWindow can block inside the target application. Execute it in a disposable
child process so a hung game never strands the OCR thread or its GDI objects.
Pixels travel through an anonymous pipe and are never saved to disk.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from contextlib import contextmanager
import os
from pathlib import Path
import struct
import subprocess
import sys

HEADER = struct.Struct("<8siiii")
MAGIC = b"LTCAP01\0"
MAX_PIXELS = 40_000_000


def validate_target(region):
    if (not isinstance(region, dict) or
            set(region) not in ({"window", "process"}, {"window", "process", "visible"}) or
            ("visible" in region and region["visible"] is not True)):
        raise ValueError("Choose an application window again.")
    handle, process = region["window"], region["process"]
    if (isinstance(handle, bool) or not isinstance(handle, int) or not 0 < handle < 2**63
            or isinstance(process, bool) or not isinstance(process, int) or not 0 < process < 2**32):
        raise ValueError("The application window identifier is invalid.")
    target = dict(window=handle, process=process)
    if "visible" in region:
        target["visible"] = True
    return target


def capture_application(region, timeout=2.0):
    """Return (RGB pixels, physical client rectangle), or an actionable error."""
    from PIL import Image
    target = validate_target(region)
    if os.name != "nt":
        raise RuntimeError("Application capture is available on Windows only.")
    if target.get("visible"):
        return capture_visible_application(target)
    command = [sys.executable, "-I", "-B", str(Path(__file__).resolve()),
               str(target["window"]), str(target["process"])]
    try:
        result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        raise RuntimeError("The selected application did not provide a frame. Keep its window open and rendering, then retry.") from None
    if result.returncode:
        detail = result.stderr.decode("utf-8", "replace").strip()[:400]
        raise RuntimeError(detail or "The selected application could not be captured.")
    if len(result.stdout) < HEADER.size:
        raise RuntimeError("The selected application returned an incomplete frame.")
    marker, left, top, width, height = HEADER.unpack_from(result.stdout)
    if (marker != MAGIC or width < 5 or height < 5 or width * height > MAX_PIXELS
            or len(result.stdout) != HEADER.size + width * height * 4):
        raise RuntimeError("The selected application returned an invalid frame.")
    image = Image.frombytes("RGB", (width, height), result.stdout[HEADER.size:], "raw", "BGRX")
    # GPU/protected windows sometimes report success but supply a solid surface.
    # Never substitute the desktop: that would silently OCR unrelated content.
    if all(low == high for low, high in image.getextrema()):
        raise RuntimeError("The selected application returned a blank frame. Keep VRChat rendering in a window; use Preview captured view to check it.")
    return image, dict(left=left, top=top, width=width, height=height)


def _covered_by_displays(bounds, monitors):
    """Require every client pixel on a physical monitor, including monitor seams."""
    left, top = bounds["left"], bounds["top"]
    right, bottom = left + bounds["width"], top + bounds["height"]
    rectangles = []
    for monitor in monitors:
        x, y = max(left, monitor["left"]), max(top, monitor["top"])
        r = min(right, monitor["left"] + monitor["width"])
        b = min(bottom, monitor["top"] + monitor["height"])
        if r > x and b > y:
            rectangles.append((x, y, r, b))
    # The virtual desktop's bounding rectangle can contain gaps. Integrate the
    # clipped monitor union rather than treating those unseen gaps as pixels.
    xs = sorted({left, right, *(v for box in rectangles for v in (box[0], box[2]))})
    for x, r in zip(xs, xs[1:]):
        covered = top
        for y, b in sorted((box[1], box[3]) for box in rectangles if box[0] <= x and box[2] >= r):
            if y > covered:
                return False
            covered = max(covered, b)
        if covered < bottom:
            return False
    return bool(rectangles)


@contextmanager
def _physical_thread(user):
    """Temporarily request physical coordinates on only this sampling thread."""
    try:
        awareness = user.SetThreadDpiAwarenessContext
    except AttributeError:
        raise RuntimeError("Visible application capture needs per-monitor Windows scaling support.") from None
    awareness.argtypes = [ctypes.c_void_p]
    awareness.restype = ctypes.c_void_p
    previous = awareness(ctypes.c_void_p(-4))
    if not previous:
        raise RuntimeError("Windows could not prepare physical application coordinates.")
    try:
        yield
    finally:
        if not awareness(ctypes.c_void_p(previous)):
            raise RuntimeError("Windows could not restore the capture thread's scaling context.")


@contextmanager
def physical_capture_scope():
    """Keep each Windows sample in physical pixels, regardless of prior work.

    MSS may set a process default while an application sample has a temporary
    thread override. A later display sample must explicitly select its own
    thread context instead of relying on that process default.
    """
    if os.name != "nt":
        yield
        return
    user = ctypes.WinDLL("user32", use_last_error=True)
    with _physical_thread(user):
        yield


class _VisibleWindowQuery:
    """Read-only window geometry; never activates, moves or changes another app."""
    def __init__(self):
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.dwm = ctypes.WinDLL("dwmapi", use_last_error=True)
        user = self.user
        for name in ("IsWindow", "IsWindowVisible", "IsIconic"):
            getattr(user, name).argtypes = [wintypes.HWND]
        user.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        user.GetAncestor.restype = wintypes.HWND
        user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
        user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user.GetTopWindow.argtypes = [wintypes.HWND]
        user.GetTopWindow.restype = wintypes.HWND
        user.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
        user.GetWindow.restype = wintypes.HWND
        user.GetWindowDisplayAffinity.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user.GetLayeredWindowAttributes.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD),
                                                  ctypes.POINTER(wintypes.BYTE), ctypes.POINTER(wintypes.DWORD)]
        self.dwm.DwmGetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]

    def cloaked(self, handle):
        value = wintypes.DWORD()
        return self.dwm.DwmGetWindowAttribute(handle, 14, ctypes.byref(value), ctypes.sizeof(value)) == 0 and bool(value.value)

    def snapshot(self, target):
        user, handle = self.user, target["window"]
        process = wintypes.DWORD()
        if (not user.IsWindow(handle) or not user.GetWindowThreadProcessId(handle, ctypes.byref(process))
                or process.value != target["process"]):
            raise RuntimeError("The selected application has closed. Choose its new window again.")
        if user.GetAncestor(handle, 2) != handle:
            raise RuntimeError("Choose a top-level application window again.")
        if user.IsIconic(handle):
            raise RuntimeError("The selected application is minimized. Restore its window for visible capture.")
        if not user.IsWindowVisible(handle) or self.cloaked(handle):
            raise RuntimeError("The selected application is not visible on this desktop.")
        affinity = wintypes.DWORD()
        if user.GetWindowDisplayAffinity(handle, ctypes.byref(affinity)) and affinity.value:
            raise RuntimeError("The selected application protects its pixels from capture.")
        rect, origin = wintypes.RECT(), wintypes.POINT()
        if not user.GetClientRect(handle, ctypes.byref(rect)) or not user.ClientToScreen(handle, ctypes.byref(origin)):
            raise RuntimeError("Windows could not locate the visible application's client area.")
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if (width < 5 or height < 5 or width * height > MAX_PIXELS or
                abs(origin.x) > 150000 or abs(origin.y) > 150000):
            raise RuntimeError("The selected application has no usable visible client area.")
        return dict(left=origin.x, top=origin.y, width=width, height=height)

    def unobscured(self, target, bounds):
        user = self.user
        handle, seen = user.GetTopWindow(None), set()
        while handle and handle != target["window"] and len(seen) < 4096:
            if handle in seen:
                break
            seen.add(handle)
            if user.IsWindowVisible(handle) and not user.IsIconic(handle) and not self.cloaked(handle):
                key, alpha, flags = wintypes.DWORD(), wintypes.BYTE(), wintypes.DWORD()
                transparent = (user.GetLayeredWindowAttributes(handle, ctypes.byref(key), ctypes.byref(alpha), ctypes.byref(flags))
                               and flags.value & 2 and alpha.value == 0)
                if not transparent:
                    rect = wintypes.RECT()
                    if not user.GetWindowRect(handle, ctypes.byref(rect)):
                        if user.IsWindow(handle):
                            raise RuntimeError("Windows could not verify that the selected application is unobscured.")
                    elif (rect.right > bounds["left"] and rect.left < bounds["left"] + bounds["width"]
                          and rect.bottom > bounds["top"] and rect.top < bounds["top"] + bounds["height"]):
                        raise RuntimeError("The selected application is covered by another window. Keep it visible for this capture mode.")
            handle = user.GetWindow(handle, 2)
        if handle != target["window"]:
            raise RuntimeError("The selected application's visible stacking order changed. Retry the capture.")


def _visible_state(query, target, monitors):
    bounds = query.snapshot(target)
    # MSS index zero is the virtual bounding rectangle, not a real monitor.
    if not _covered_by_displays(bounds, monitors[1:]):
        raise RuntimeError("The selected application extends outside the displays. Move or resize it fully onto the screens.")
    query.unobscured(target, bounds)
    return bounds


def _display_layout(monitors):
    return sorted(tuple(monitor[key] for key in ("left", "top", "width", "height")) for monitor in monitors[1:])


def capture_visible_application(region):
    """Explicit screen-pixel mode, guarded to the selected unobscured client area.

    The caller coordinates hiding its own caption windows before entering this
    function. No HWND is ignored because of ownership or display exclusion.
    A changed/covered source causes an error rather than another capture source.
    """
    target = validate_target(region)
    if target.get("visible") is not True:
        raise ValueError("Choose Visible application capture explicitly.")
    if os.name != "nt":
        raise RuntimeError("Visible application capture is available on Windows only.")
    from PIL import Image
    import mss
    from mss.exception import ScreenShotError
    query = _VisibleWindowQuery()
    try:
        with _physical_thread(query.user):
            with mss.mss() as capture:
                monitors = capture.monitors
                before = _visible_state(query, target, monitors)
                shot = capture.grab(before)
                # MSS caches monitor geometry per instance. A fresh read detects
                # hotplug/rearrangement instead of approving pixels against an
                # obsolete virtual-desktop layout.
                with mss.mss() as verification:
                    after_monitors = verification.monitors
                    if _display_layout(monitors) != _display_layout(after_monitors):
                        raise RuntimeError("The display layout changed while sampling. Retry the capture.")
                    after = _visible_state(query, target, after_monitors)
                if before != after:
                    raise RuntimeError("The selected application moved or resized while sampling. Retry the capture.")
                pixels = shot.rgb
                if (shot.size != (before["width"], before["height"]) or
                        len(pixels) != before["width"] * before["height"] * 3):
                    raise RuntimeError("The selected application returned an invalid visible frame.")
                image = Image.frombytes("RGB", shot.size, pixels)
    except ScreenShotError as exc:
        raise RuntimeError("Visible application capture is temporarily unavailable. Restore the selected window and retry.") from exc
    # A genuinely blank visible window is still a valid sample with no text;
    # unlike PrintWindow, screen pixels cannot be an app's unpainted response.
    return image, before


def _enable_physical_pixels(user):
    # This helper is a fresh Python process. Match the UI/MSS physical-pixel
    # contract before looking up any geometry or obtaining a device context.
    try:
        aware = user.SetProcessDpiAwarenessContext
        aware.argtypes = [ctypes.c_void_p]
        aware.restype = wintypes.BOOL
        if aware(ctypes.c_void_p(-4)):
            return
    except AttributeError:
        pass
    user.SetProcessDPIAware()


def _native_capture(handle, process):
    user = ctypes.WinDLL("user32", use_last_error=True)
    _enable_physical_pixels(user)
    gdi = ctypes.WinDLL("gdi32", use_last_error=True)
    user.IsWindow.argtypes = [wintypes.HWND]
    user.IsIconic.argtypes = [wintypes.HWND]
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
    user.GetDC.argtypes = [wintypes.HWND]
    user.GetDC.restype = wintypes.HDC
    user.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    gdi.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi.CreateCompatibleDC.restype = wintypes.HDC
    gdi.CreateDIBSection.argtypes = [wintypes.HDC, ctypes.c_void_p, wintypes.UINT,
                                    ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD]
    gdi.CreateDIBSection.restype = wintypes.HBITMAP
    gdi.SelectObject.argtypes = [wintypes.HDC, wintypes.HANDLE]
    gdi.SelectObject.restype = wintypes.HANDLE
    gdi.DeleteObject.argtypes = [wintypes.HANDLE]
    gdi.DeleteDC.argtypes = [wintypes.HDC]
    hwnd = wintypes.HWND(handle)
    pid = wintypes.DWORD()
    if not user.IsWindow(hwnd) or not user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)) or pid.value != process:
        raise RuntimeError("The selected application has closed. Choose its new window again.")
    if user.IsIconic(hwnd):
        raise RuntimeError("The selected application is minimized. Restore its window; LiveTranslate can stay behind it.")
    rect, origin = wintypes.RECT(), wintypes.POINT()
    if not user.GetClientRect(hwnd, ctypes.byref(rect)) or not user.ClientToScreen(hwnd, ctypes.byref(origin)):
        raise RuntimeError("Windows could not locate the selected application window.")
    width, height = rect.right - rect.left, rect.bottom - rect.top
    if width < 5 or height < 5 or width * height > MAX_PIXELS:
        raise RuntimeError("The selected application has no usable client area.")
    # BITMAPINFOHEADER, top-down 32-bit uncompressed DIB.
    info = struct.pack("<IiiHHIIiiII", 40, width, -height, 1, 32, 0, width * height * 4, 0, 0, 0, 0)
    dc = user.GetDC(hwnd)
    memory = bitmap = old = None
    try:
        memory = gdi.CreateCompatibleDC(dc)
        bits = ctypes.c_void_p()
        bitmap = gdi.CreateDIBSection(dc, info, 0, ctypes.byref(bits), None, 0)
        if not dc or not memory or not bitmap or not bits:
            raise RuntimeError("Windows could not allocate an application capture frame.")
        old = gdi.SelectObject(memory, bitmap)
        # PW_CLIENTONLY | PW_RENDERFULLCONTENT. No foreground/desktop copying.
        if not user.PrintWindow(hwnd, memory, 3):
            raise RuntimeError("This application does not provide window frames. Try windowed VRChat or select a visible display area.")
        if not user.IsWindow(hwnd) or user.IsIconic(hwnd):
            raise RuntimeError("The selected application changed while reading. Restore it and retry.")
        after = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(after))
        if after.value != process:
            raise RuntimeError("The selected application changed. Choose its window again.")
        after_rect, after_origin = wintypes.RECT(), wintypes.POINT()
        if (not user.GetClientRect(hwnd, ctypes.byref(after_rect)) or not user.ClientToScreen(hwnd, ctypes.byref(after_origin))
                or (after_rect.right - after_rect.left, after_rect.bottom - after_rect.top, after_origin.x, after_origin.y)
                != (width, height, origin.x, origin.y)):
            raise RuntimeError("The selected application moved or resized while reading. Retry the capture.")
        return HEADER.pack(MAGIC, origin.x, origin.y, width, height) + ctypes.string_at(bits, width * height * 4)
    finally:
        if old and memory:
            gdi.SelectObject(memory, old)
        if bitmap:
            gdi.DeleteObject(bitmap)
        if memory:
            gdi.DeleteDC(memory)
        if dc:
            user.ReleaseDC(hwnd, dc)


if __name__ == "__main__":
    try:
        if len(sys.argv) != 3:
            raise ValueError("Choose an application window first.")
        sys.stdout.buffer.write(_native_capture(int(sys.argv[1]), int(sys.argv[2])))
    except Exception as exc:
        sys.stderr.buffer.write(str(exc).encode("utf-8", "replace"))
        sys.exit(1)
