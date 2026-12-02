# cu-click-calibration

一个 Windows 下的点击落点校准靶标：在屏幕上画 3×3 编号圆圈，记录每次点击的真实物理坐标和它与靶标中心的偏差，用来判断 Computer Use（CU）桌面操控点偏时，问题出在哪一类。

只在脚本运行期间记录鼠标落点。不联网、不截屏、不读键盘输入，关闭后不再监听。只用 Python 标准库，不需要装第三方包。

## 目录

```
cu-click-calibration/
├─ cu_calibrate.py     靶标 + 观测脚本本体（纯标准库）
├─ frame_grid.py        截图帧坐标网格叠加（草案，需 Pillow）
├─ README.md
├─ LICENSE
└─ .gitignore           运行产生的 CSV / meta 不进仓库
```

## 环境与依赖

- Windows（`cu_calibrate.py` 调用 Win32 `GetCursorPos` / `EnumDisplaySettings`）
- Python 3.12+
- `cu_calibrate.py`：只用标准库 `tkinter`、`ctypes`、`csv`、`json`、`datetime`
- `frame_grid.py`：需要 Pillow（本机已装 12.2.0）；纯图像处理，不截屏、不点鼠标、不联网

## frame_grid.py：帧图坐标网格

给一张 CU 截图帧叠 X/Y 网格线和刻度，辅助肉眼核对目标大致区间。**精确落点仍由代码量 bbox 中心决定，网格只做视觉参考，不拿网格估点。**

```powershell
# 用校准 meta 里的尺寸和缩放
python frame_grid.py shot.png --meta meta-xxxx.json

# 或手动指定逻辑/物理桌面尺寸
python frame_grid.py shot.png --logical 1536 960 --physical 1920 1200 --scale 1.25 --step 100

# 刻度改用物理坐标
python frame_grid.py shot.png --unit physical --step 200 --out shot_grid.png
```

前提：帧 ↔ 桌面的映射系数要来自校准记录；纵向映射是否仍有固定偏差未闭环之前，刻度只作参考。

## 快速开始

```powershell
python cu_calibrate.py
```

脚本启动时会先采集系统参数（逻辑分辨率、物理分辨率、系统 DPI、缩放比），写进 `meta-时间戳.json`。

## 实验流程

1. 默认批次是「手动基线」。由人把 9 个靶标各点一轮，建立正常人类误差带。
2. 点顶部「CU 测试」切换批次，由 Computer Use 依次点 9 个靶标，记录机器落点。
3. 点「导出并退出」，每次点击一条记录，CSV 和 meta.json 自动落在脚本所在目录。
4. 想补一轮就重启脚本，新一轮会另存一个时间戳文件，不会覆盖旧数据。

## CSV 字段

| 字段 | 含义 |
| --- | --- |
| timestamp | 点击时间 |
| batch | `manual`=手动基线，`cu`=CU 测试 |
| target_id | 命中的靶标编号（0 表示脱靶） |
| target_row | 上 / 中 / 下 |
| target_cx/cy | 靶标在画布内的坐标 |
| click_client | 点击在画布客户区的坐标 |
| click_phys | 点击在物理屏幕上的坐标（Win32 `GetCursorPos`） |
| target_phys | 靶标中心在物理屏幕上的坐标 |
| dx_phys | 落点相对靶标中心的横向偏差（右正左负） |
| dy_phys | 落点相对靶标中心的纵向偏差（下正上负） |
| dist_px | 落点到最近靶标中心的距离 |
| on_target | 1=命中靶标，0=脱靶 |

## 结果怎么判读

先看 `manual` 批次：人类点出来的 dx/dy 波动范围，就是正常误差带。再看 `cu` 批次，按上、中、下三行分别看 `dy`：

- **三行 dy 都接近同一个常数** → 固定偏移。方向固定、大小不随位置变。
- **上行 dy 小、下行 dy 大，随 Y 坐标线性增大** → 比例错配，指向截图空间和点击空间不是同一套（125% 缩放、物理/逻辑像素混用，或坐标估算环节出了偏差）。
- `dx` 用同样方法看。
- `on_target=0` 的脱靶记录单独看，不要混进偏差平均。

## 开关：DPI 感知对照

脚本顶部的 `FORCE_DPI_AWARE` 常量：

- `False`（默认）：非 DPI 感知，和普通桌面进程一致。
- `True`：进程声明 Per-Monitor Aware V2，用于对比两种感知模式下的偏差差异。

要做对照时把它改成 `True`，保存后重启脚本即可，其余代码不用动。这个开关只影响当前进程的 DPI 感知模式，不改动系统设置。

## 实测案例（2026-12-01）

一台 Windows 11 本机：物理 1920×1200，逻辑 1536×960，缩放 1.25，CU 截图帧 1821×1138。

- 手动基线 247 条：横向均值在 -1.3px 以内，纵向三排均值都在 -3px 以内，不随高度变化。
- CU 凭肉眼从截图估坐标，18 条：X 正常（dx 不超过 +3）；Y 上/中/下三排 dy = -32 / -63 / -94 px，每往下一排多偏约 31px，中下排脱靶。
- CU 改用代码取圆环 bbox 中心出坐标，18 条：全部命中，dy = -1 / 0 / 0，最大距中心 2.24px。

结论：纵向偏差随靶标高度线性放大，成因是肉眼读帧上的纵向位置时读低；后端归一→桌面映射按逻辑桌面 1536×960 映射，口径核对无误。坐标要交给代码量真实像素，不能凭眼睛估。

## 边界

- 只在脚本运行期间记录鼠标落点；脚本关闭后不再监听。
- 不读键盘、不截屏、不联网。
- CSV / meta.json 属于本机测试记录，已在 `.gitignore` 里排除，默认不进仓库。如果要把某次实验数据一并公开，删掉 `.gitignore` 里对应行再提交即可。
