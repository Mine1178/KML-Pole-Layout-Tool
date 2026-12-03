<div align="center">

<img src="assets/app_icon_256.png" width="110" alt="KML 线路布杆工具"/>

# KML 线路布杆工具

**谷歌地球 KML/KMZ 线路 → 沿线等距电杆布点 → KMZ 图层 / Excel 杆位表 / 设计说明 一键输出**

[![Release](https://img.shields.io/badge/下载-v1.6-blue?style=flat-square)](../../releases/latest)
[![Platform](https://img.shields.io/badge/平台-Windows%2010%2F11-lightgrey?style=flat-square)](#)
[![Size](https://img.shields.io/badge/体积-约8MB-green?style=flat-square)](#)
[![Dependencies](https://img.shields.io/badge/第三方依赖-零-yellow?style=flat-square)](#)
[![License](https://img.shields.io/badge/许可-MIT-orange?style=flat-square)](LICENSE)

*通信工程架空线路设计 · 勘察布杆小工具 · 拖进谷歌地球即可复核杆位*

</div>

---

## ✨ 这是什么

把谷歌地球上画好的**线路路径**（KML / KMZ），按设定档距自动生成**电杆点位**，一次输出三样可直接交付的东西：

| 输出 | 内容 | 用途 |
|---|---|---|
| 🗺️ **KMZ 点图层** | 杆位点图层，可叠加原线路对照 | 拖回谷歌地球复核杆位 |
| 📊 **Excel 杆位表** | 杆号 / 杆型 / 型号 / 档距 / 转角 / 里程 / 拉线 | 直接作为交付表格 |
| 📝 **设计说明 TXT** | 总长、杆数、拉线合计、转角杆汇总 | 说明文件素材 |

## 🖼️ 界面预览

<div align="center">
<img src="docs/screenshot_main.png" width="900" alt="KML 线路布杆工具主界面"/>
<br><br>
<em>主界面五大分区，从上到下按①→⑤顺序填完即可生成</em>
</div>

| 分区 | 功能 | 要点 |
|:---:|---|---|
| **① 选择线路文件** | 选择谷歌地球导出的 KML / KMZ | 支持批量多选，多线路时下拉选择 |
| **② 布杆参数** | 档距、起始编号、杆号前缀、电杆型号、转角阈值 | 转角处自动立杆，避免切弯 |
| **③ 拉线预估参数** | 终端杆 / 大小转角 / 防风拉线数量 | 按规范预填默认值，全部可调 |
| **④ 输出内容** | 勾选需要的输出物与表格列 | 表格列按需勾选，经纬度/杆号/序号固定输出 |
| **⑤ 输出目录** | 设置输出文件夹 | 生成前显示预计杆数与拉线数 |

## 🚀 快速开始

1. 到 [**Releases**](../../releases/latest) 下载
   - 📦 `KML-Pole-Layout-Tool_Setup_v1.6.exe` —— 安装版（中文向导 + 快捷方式）
   - 📄 `KML-Pole-Layout-Tool_v1.6.exe` —— 免安装绿色单文件
2. 打开软件，选择谷歌地球导出的 KML / KMZ 线路文件
3. 设好档距（默认 50m）和杆号前缀，点「**开始生成**」
4. 输出的 KMZ 拖回谷歌地球复核杆位，Excel 杆位表直接交付

> 💡 无需安装 Python，单文件约 8MB，Windows 10 / 11 即开即用，参数自动记忆。

## 🎯 核心功能

| | |
|---|---|
| 📏 **等距布杆** | 按可设档距沿线自动排杆，含首尾杆，转角间均分 / 全线统一两种方式 |
| 🔄 **转角自动立杆** | 超过阈值自动立杆避免切弯，角度阈值可调（默认 10°） |
| ⛓️ **拉线自动预估** | 终端杆 / 大小转角 / 防风拉线按规范预填，数量全部可调 |
| 🔢 **杆号自定义** | 起始编号、位数、前缀随意配，支持从线路末端反向起编 |
| 📍 **起点偏移** | 起始点不在线路起点时设置偏移量，边界自动校验 |
| 📁 **批量处理** | 一次选多个文件，按文件名自动建文件夹输出 |
| 💾 **参数记忆** | 关闭自动记住上次设置，下次直接开干 |
| 🎨 **三色杆型** | 起编杆 / 终端杆 / 转角杆图层中不同颜色区分 |

## 📦 环境要求

| 项目 | 要求 |
|---|---|
| 操作系统 | Windows 10 / 11 |
| 运行环境 | 无（单文件内置运行时） |
| 体积 | 约 8 MB（已剔除全部非必要依赖） |

<details>
<summary><b>🛠️ 从源码运行 / 打包</b></summary>

```bash
# 运行（Python 3.10+，零第三方依赖）
python kml_line_to_poles.py

# 自检（68 项断言）
python 自检_verify.py

# 打包单文件 EXE（PyInstaller）
打包exe.bat
```

- 核心脚本**零第三方依赖**：只用 Python 标准库（math / zipfile / xml 等）
- 打包脚本已做体积精简（剔除 hashlib / ssl / asyncio 等未用模块），EXE 约 8MB
- 安装版由 `setup.iss` 编译（Inno Setup 6）
- 图标由 `tools/gen_icons.py` 生成（Pillow），苹果风多尺寸 ico

</details>

## 🧭 技术细节

- 内置 **WGS84 Vincenty 正反算**，距离精度不依赖第三方 GIS 库
- 转角判角：连续三杆方位角差 + 可调阈值
- Excel 输出：自研极简 xlsx 写入器（不依赖 openpyxl）
- 高 DPI 适配（125% / 150% 缩放不糊不遮挡）

## 🏗️ 适用场景

- 架空光缆线路施工图设计布杆
- 移动 / 电信 / 联通传输线路勘察估算
- 乡村宽带、监控杆位布点快速估算

## ⚠️ 免责声明

本工具用于辅助设计，输出结果为**估算预排**，实际施工请按现场勘察与规范校核。

## ☕ 赞助

<div align="center">

如果这个工具帮到了你，欢迎请作者喝杯咖啡

<img src="assets/wechatpay.png" width="200" alt="微信赞赏"/>　　<img src="assets/alipay.png" width="200" alt="支付宝"/>

</div>

---

<div align="center">

[MIT](LICENSE) © 张俊（Mine1178） · 通信工程设计从业者

</div>
