# -*- coding: utf-8 -*-
"""
cu_calibrate.py —— Computer Use 点击落点校准靶标

用途：在屏幕上画 3x3 编号靶标，记录每次点击的真实物理坐标与靶标中心的偏差，
用来判断 CU 点击的 Y 偏差是「固定偏移」还是「随高度放大的比例错配」。

只在本脚本运行期间记录鼠标落点，不截屏、不读键盘输入。
依赖：Python 3.12 标准库（tkinter、ctypes、csv、json、datetime），无第三方包。
平台：Windows（调用 Win32 GetCursorPos / EnumDisplaySettings）。

用法：
    1. 用本机真实 Python 启动（不要用 CU 沙箱里的那个）：
       python cu_calibrate.py
    2. 先点顶部「手动基线」，把 9 个靶标各点一轮，建立人类基线。
    3. 再点「CU 测试」，由 Computer Use 依次点 9 个靶标。
    4. 点「导出并退出」，CSV 与 meta.json 落在脚本所在目录。
"""

import csv
import json
import os
import datetime as dt
import ctypes
from ctypes import wintypes
import tkinter as tk

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPT_VERSION = "1.0.0"

# 预留：要对比「DPI 感知 / 非感知」两种模式时，改成 True 再重启脚本。
# 第一版保持 False（非感知），和普通桌面进程一致。
FORCE_DPI_AWARE = False

USER32 = ctypes.windll.user32

# ---------- Win32 结构与采集 ----------


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


class DEVMODEW(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", wintypes.WCHAR * 32),
        ("dmSpecVersion", wintypes.WORD),
        ("dmDriverVersion", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmSize", wintypes.WORD),
        ("dmDriverExtra", wintypes.WORD),
        ("dmFields", wintypes.DWORD),
        ("dmOrientation", wintypes.SHORT),
        ("dmPaperSize", wintypes.SHORT),
        ("dmPaperLength", wintypes.SHORT),
        ("dmPaperWidth", wintypes.SHORT),
        ("dmScale", wintypes.SHORT),
        ("dmCopies", wintypes.SHORT),
        ("dmDefaultSource", wintypes.SHORT),
        ("dmPrintQuality", wintypes.SHORT),
        ("dmColor", wintypes.SHORT),
        ("dmDuplex", wintypes.SHORT),
        ("dmYResolution", wintypes.SHORT),
        ("dmTTOption", wintypes.SHORT),
        ("dmCollate", wintypes.SHORT),
        ("dmFormName", wintypes.WCHAR * 32),
        ("dmLogPixels", wintypes.WORD),
        ("dmBitsPerPel", wintypes.DWORD),
        ("dmPelsWidth", wintypes.DWORD),
        ("dmPelsHeight", wintypes.DWORD),
        ("dmDisplayFlags", wintypes.DWORD),
        ("dmDisplayFrequency", wintypes.DWORD),
    ]


def collect_system_info():
    logical_w = USER32.GetSystemMetrics(0)
    logical_h = USER32.GetSystemMetrics(1)
    dm = DEVMODEW()
    dm.dmSize = ctypes.sizeof(DEVMODEW)
    physical_w = physical_h = None
    if USER32.EnumDisplaySettingsW(None, 0, ctypes.byref(dm)):
        physical_w = dm.dmPelsWidth
        physical_h = dm.dmPelsHeight
    dpi = USER32.GetDpiForSystem()
    scale = None
    if logical_w and physical_w:
        scale = round(physical_w / logical_w, 4)
    return {
        "logical_w": logical_w,
        "logical_h": logical_h,
        "physical_w": physical_w,
        "physical_h": physical_h,
        "system_dpi": dpi,
        "physical_to_logical_scale": scale,
        "force_dpi_aware": FORCE_DPI_AWARE,
    }


def cursor_phys_pos():
    pt = POINT()
    USER32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


# ---------- 靶标布局 ----------

CANVAS_W, CANVAS_H = 1200, 800
COLS_X = [180, 600, 1020]
ROWS_Y = [140, 400, 660]
ROW_LABEL = {0: "上", 1: "中", 2: "下"}
RADIUS = 38
HIT_TOLERANCE = RADIUS + 18

TARGETS = []
_id = 1
for r, y in enumerate(ROWS_Y):
    for c, x in enumerate(COLS_X):
        TARGETS.append({
            "id": _id,
            "row": ROW_LABEL[r],
            "col": c + 1,
            "cx": x,
            "cy": y,
        })
        _id += 1

CSV_FIELDS = [
    "timestamp", "batch", "target_id", "target_row",
    "target_cx", "target_cy",
    "click_client_x", "click_client_y",
    "click_phys_x", "click_phys_y",
    "target_phys_x", "target_phys_y",
    "dx_phys", "dy_phys", "dist_px", "on_target",
]


class Calibrator(tk.Tk):
    def __init__(self):
        super().__init__()
        self.meta = collect_system_info()
        self.meta["script_version"] = SCRIPT_VERSION
        self.meta["collected_at"] = dt.datetime.now().isoformat(timespec="seconds")
        self.meta["canvas_w"] = CANVAS_W
        self.meta["canvas_h"] = CANVAS_H
        self.meta["target_radius"] = RADIUS
        self.meta["targets"] = TARGETS

        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        self.csv_path = os.path.join(BASE_DIR, f"clicks-{stamp}.csv")
        self.meta_path = os.path.join(BASE_DIR, f"meta-{stamp}.json")

        self.batch = "manual"
        self.records = []

        self._write_meta()
        self._init_csv()
        self._build_ui()

        self.protocol("WM_DELETE_WINDOW", self.on_close)

    # ---------- 持久化 ----------

    def _write_meta(self):
        with open(self.meta_path, "w", encoding="utf-8") as f:
            json.dump(self.meta, f, ensure_ascii=False, indent=2)

    def _init_csv(self):
        with open(self.csv_path, "w", encoding="utf-8-sig", newline="") as f:
            csv.DictWriter(f, fieldnames=CSV_FIELDS).writeheader()

    def _append_row(self, row):
        self.records.append(row)
        with open(self.csv_path, "a", encoding="utf-8-sig", newline="") as f:
            csv.DictWriter(f, fieldnames=CSV_FIELDS).writerow(row)
            f.flush()

    # ---------- 界面 ----------

    def _build_ui(self):
        self.title("点击落点校准 — 手动基线")
        self.resizable(False, False)

        bar = tk.Frame(self, padx=10, pady=8)
        bar.pack(side=tk.TOP, fill=tk.X)

        tk.Label(bar, text="当前批次：").pack(side=tk.LEFT)
        self.batch_label = tk.Label(bar, text="手动基线", fg="#1a7f37", font=("Microsoft YaHei", 11, "bold"))
        self.batch_label.pack(side=tk.LEFT, padx=(0, 16))

        tk.Button(bar, text="手动基线", width=10, command=lambda: self.set_batch("manual")).pack(side=tk.LEFT, padx=4)
        tk.Button(bar, text="CU 测试", width=10, command=lambda: self.set_batch("cu")).pack(side=tk.LEFT, padx=4)
        tk.Button(bar, text="导出并退出", width=10, command=self.on_close).pack(side=tk.RIGHT, padx=4)

        self.status = tk.Label(self, text="在靶标圆圈内点击；绿色点=命中，红色点=脱靶。", anchor="w", padx=10)
        self.status.pack(side=tk.TOP, fill=tk.X)

        self.canvas = tk.Canvas(self, width=CANVAS_W, height=CANVAS_H, bg="#20262b", highlightthickness=0)
        self.canvas.pack()

        for t in TARGETS:
            x, y = t["cx"], t["cy"]
            self.canvas.create_oval(x - RADIUS, y - RADIUS, x + RADIUS, y + RADIUS,
                                    outline="#cbcbcb", width=2)
            self.canvas.create_text(x, y, text=str(t["id"]), fill="#e6e6e6",
                                    font=("Microsoft YaHei", 14, "bold"))
            self.canvas.create_text(x, y + RADIUS + 16, text=t["row"], fill="#8a9299",
                                    font=("Microsoft YaHei", 9))

        self.canvas.bind("<Button-1>", self.on_click)

    def set_batch(self, name):
        self.batch = name
        text = "手动基线" if name == "manual" else "CU 测试"
        self.batch_label.config(text=text, fg="#1a7f37" if name == "manual" else "#bf8700")
        self.title(f"点击落点校准 — {text}")

    # ---------- 点击记录 ----------

    def on_click(self, event):
        phys_x, phys_y = cursor_phys_pos()
        client_x, client_y = event.x, event.y

        # 用本次点击反推画布原点在物理屏幕上的偏移，避开窗口边框误差。
        origin_x = phys_x - client_x
        origin_y = phys_y - client_y

        best = None
        best_dist = float("inf")
        for t in TARGETS:
            dx = client_x - t["cx"]
            dy = client_y - t["cy"]
            dist = (dx * dx + dy * dy) ** 0.5
            if dist < best_dist:
                best, best_dist = t, dist

        on_target = best_dist <= HIT_TOLERANCE
        if on_target:
            tpx = best["cx"] + origin_x
            tpy = best["cy"] + origin_y
            dx_phys = round(phys_x - tpx, 2)
            dy_phys = round(phys_y - tpy, 2)
            target_id = best["id"]
            target_row = best["row"]
        else:
            tpx = tpy = ""
            dx_phys = dy_phys = ""
            target_id = 0
            target_row = ""

        row = {
            "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
            "batch": self.batch,
            "target_id": target_id,
            "target_row": target_row,
            "target_cx": best["cx"] if on_target else "",
            "target_cy": best["cy"] if on_target else "",
            "click_client_x": client_x,
            "click_client_y": client_y,
            "click_phys_x": phys_x,
            "click_phys_y": phys_y,
            "target_phys_x": tpx,
            "target_phys_y": tpy,
            "dx_phys": dx_phys,
            "dy_phys": dy_phys,
            "dist_px": round(best_dist, 2),
            "on_target": int(on_target),
        }
        self._append_row(row)

        color = "#1a7f37" if on_target else "#e5484d"
        self.canvas.create_oval(client_x - 4, client_y - 4, client_x + 4, client_y + 4,
                                fill=color, outline=color)

        if on_target:
            self.status.config(
                text=f"靶标 {target_id}（{target_row}）  物理落点=({phys_x},{phys_y})  "
                     f"dx={dx_phys}  dy={dy_phys}  距中心={round(best_dist,1)}px")
        else:
            self.status.config(text=f"脱靶  物理落点=({phys_x},{phys_y})  距最近靶标={round(best_dist,1)}px")

    # ---------- 退出 ----------

    def on_close(self):
        self.meta["records"] = len(self.records)
        self.meta["closed_at"] = dt.datetime.now().isoformat(timespec="seconds")
        self._write_meta()
        self.destroy()


if __name__ == "__main__":
    if FORCE_DPI_AWARE:
        try:
            # -4 = PER_MONITOR_AWARE_V2
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except Exception as e:
            print("DPI awareness set failed:", e)
    os.makedirs(BASE_DIR, exist_ok=True)
    Calibrator().mainloop()
