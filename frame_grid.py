# -*- coding: utf-8 -*-
"""
frame_grid.py —— CU 截图帧坐标网格叠加（草案，未在本机实测）

用途：
    给一张 CU 截图帧叠上 X/Y 网格线和坐标刻度，辅助肉眼核对目标大致区间。
    精确落点仍由代码量 bbox 中心决定，本工具只做视觉参考，不拿网格估点。

边界：
    - 纯图像处理：不截屏、不读鼠标、不读键盘、不联网。
    - 依赖 Pillow（本机已装 12.2.0）；和 cu_calibrate.py 的纯标准库不同。
    - 帧 ↔ 桌面的映射系数必须来自校准记录；纵向映射是否仍有固定偏差
      属于待核项，系数没核准之前，刻度只作参考。

坐标系（2026-12-01 校准记录）：
    物理桌面 1920×1200，逻辑桌面 1536×960，缩放 1.25；
    CU 帧 1821×1138，是逻辑桌面等比放大（sx ≈ 1.1852，sy ≈ 1.1854）。
    帧像素 → 逻辑坐标：lx = fx / sx，ly = fy / sy。
    逻辑 → 物理：px = lx * scale，py = ly * scale。

用法：
    python frame_grid.py shot.png --meta meta-xxxx.json
    python frame_grid.py shot.png --logical 1536 960 --scale 1.25 --step 100
    python frame_grid.py shot.png --unit physical --out shot_grid.png
"""

import argparse
import json
import os

from PIL import Image, ImageDraw, ImageFont

LINE_COLOR = (120, 130, 140, 90)
LABEL_COLOR = (70, 80, 90, 200)
MARGIN = 28  # 顶部/左侧留给刻度文字的边距（帧内像素）


def load_meta(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def pick_font(size):
    """挑一个能画中文/数字的字体；找不到就用 PIL 默认字体，不报错。"""
    candidates = [
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except OSError:
                continue
    return ImageFont.load_default()


def resolve_dims(meta, logical, physical, scale):
    """返回逻辑/物理尺寸与缩放；meta 优先，命令行参数兜底。"""
    meta = meta or {}
    lw = meta.get("logical_w") or (logical[0] if logical else None)
    lh = meta.get("logical_h") or (logical[1] if logical else None)
    pw = meta.get("physical_w") or (physical[0] if physical else None)
    ph = meta.get("physical_h") or (physical[1] if physical else None)
    if scale is None:
        scale = meta.get("physical_to_logical_scale")
    if not lw or not lh:
        raise SystemExit("缺少逻辑桌面尺寸：用 --logical 1536 960 或 --meta 指定。")
    if not pw or not ph:
        pw = round(lw * scale) if scale else None
        ph = round(lh * scale) if scale else None
    return int(lw), int(lh), pw, ph, scale


def frame_to_logical(fx, fy, fw, fh, lw, lh):
    sx = fw / lw
    sy = fh / lh
    return fx / sx, fy / sy


def logical_to_frame(lx, ly, fw, fh, lw, lh):
    sx = fw / lw
    sy = fh / lh
    return lx * sx, ly * sy


def draw_grid(img, lw, lh, pw, ph, scale, unit, step):
    """在帧上画网格；unit=logical 标逻辑坐标，physical 标物理坐标。"""
    fw, fh = img.size
    draw = ImageDraw.Draw(img, "RGBA")
    font = pick_font(11)

    # 网格按所选坐标系取间隔；先定坐标系的总长宽。
    if unit == "physical" and pw and ph and scale:
        total_w, total_h = pw, ph
        to_frame_x = lambda v: v / scale * (fw / lw)
        to_frame_y = lambda v: v / scale * (fh / lh)
    else:
        unit = "logical"
        total_w, total_h = lw, lh
        to_frame_x = lambda v: v * (fw / lw)
        to_frame_y = lambda v: v * (fh / lh)

    # 竖线（X 轴刻度）
    x = step
    while x < total_w:
        fx = to_frame_x(x)
        draw.line([(fx, 0), (fx, fh)], fill=LINE_COLOR, width=1)
        draw.text((fx + 2, 4), str(x), fill=LABEL_COLOR, font=font)
        x += step

    # 横线（Y 轴刻度）
    y = step
    while y < total_h:
        fy = to_frame_y(y)
        draw.line([(0, fy), (fw, fy)], fill=LINE_COLOR, width=1)
        draw.text((4, fy + 2), str(y), fill=LABEL_COLOR, font=font)
        y += step

    # 角落标注当前坐标系与换算口径，避免以后看错单位。
    note = f"unit={unit}  frame={fw}x{fh}  logical={lw}x{lh}"
    if pw and ph:
        note += f"  physical={pw}x{ph}"
    draw.text((4, fh - 16), note, fill=LABEL_COLOR, font=font)
    return img


def main():
    ap = argparse.ArgumentParser(description="CU 截图帧坐标网格叠加（参考用）")
    ap.add_argument("image", help="输入截图帧路径")
    ap.add_argument("--meta", help="校准 meta-时间戳.json 路径")
    ap.add_argument("--logical", nargs=2, type=int, metavar=("W", "H"),
                    help="逻辑桌面宽高，例：1536 960")
    ap.add_argument("--physical", nargs=2, type=int, metavar=("W", "H"),
                    help="物理桌面宽高，例：1920 1200")
    ap.add_argument("--scale", type=float, help="物理/逻辑缩放比，例：1.25")
    ap.add_argument("--step", type=int, default=100, help="网格间隔（所选坐标系单位），默认 100")
    ap.add_argument("--unit", choices=["logical", "physical"], default="logical",
                    help="刻度使用的坐标系，默认 logical")
    ap.add_argument("--out", help="输出标注图路径；默认在原名后加 _grid")
    args = ap.parse_args()

    meta = load_meta(args.meta) if args.meta else {}
    lw, lh, pw, ph, scale = resolve_dims(meta, args.logical, args.physical, args.scale)

    img = Image.open(args.image).convert("RGBA")
    img = draw_grid(img, lw, lh, pw, ph, scale, args.unit, args.step)

    out = args.out
    if not out:
        base, ext = os.path.splitext(args.image)
        out = f"{base}_grid{ext or '.png'}"
    img.convert("RGB").save(out)
    print(f"已输出：{out}")
    print("提醒：网格只用于核对大致区间；精确落点仍以代码量 bbox 中心为准。")


if __name__ == "__main__":
    main()
