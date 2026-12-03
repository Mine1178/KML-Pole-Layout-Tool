<div align="center">

<img src="assets/app_icon_256.png" width="120" alt="KML 线路布杆工具"/>

# KML 线路布杆工具

**谷歌地球 KML/KMZ 线路 → 沿线等距电杆布点 → KMZ 图层 / Excel 杆位表 / 设计说明 一键输出**

[![Release](https://img.shields.io/badge/下载-v1.6-blue)](../../releases/latest)
[![Platform](https://img.shields.io/badge/平台-Windows%2010%2F11-lightgrey)](#)
[![Size](https://img.shields.io/badge/体积-8MB-green)](#)
[![License](https://img.shields.io/badge/许可-MIT-orange)](LICENSE)

*通信工程架空线路设计 · 勘察设计小工具*

</div>

---

## 这是什么

给通信线路设计 / 勘察同学的效率小工具：把谷歌地球上画好的**线路路径**（KML/KMZ），按设定档距自动生成**电杆点位**，并一次性输出可直接交付的三样东西：

| 输出 | 内容 |
|---|---|
| 🗺️ **KMZ 点图层** | 杆位点图层（可叠加原线路对照），拖进谷歌地球即可查看 |
| 📊 **Excel 杆位表** | 杆号 / 杆型 / 型号 / 档距 / 直线档 / 转角 / 里程 / 拉线 / 转向 |
| 📝 **设计说明 TXT** | 自动统计总长、杆数、拉线数、转角杆汇总 |

## 主要功能

- **沿线路等距布杆**：按可设档距沿线自动排杆，含首尾杆，自动收尾
- **转角自动立杆**：杆位处转角超过阈值自动立杆（避免切弯），角度可调
- **拉线自动预估**：终端杆 / 转角杆 / 防风拉线按规范默认值预填，全部可调
- **杆号自定义**：起始编号、位数、前缀随意配，支持从线路末端反向起编
- **起点偏移**：起点不在线路起点时设置偏移量
- **批量处理**：一次选多个文件，按文件名建文件夹输出
- **参数记忆**：关闭后自动记住上次设置
- **三色杆型**：起编杆 / 终端杆 / 转角杆在图层中用不同颜色区分

## 界面预览

![主界面](docs/screenshot_main.png)

## 快速开始

1. 到 [**Releases**](../../releases/latest) 下载：
   - `KML线路布杆工具_Setup_v1.6.exe` —— 安装版（推荐，带快捷方式）
   - `KML线路布杆工具.exe` —— 免安装绿色单文件
2. 双击打开，选择谷歌地球导出的 KML / KMZ 线路文件
3. 设好档距（默认 50m）、杆号前缀，点「开始生成」
4. 输出的 KMZ 拖回谷歌地球检查杆位，Excel 杆位表直接交付

> 无需安装 Python，单文件 ~8MB，Windows 10/11 即开即用。

## 示例

仓库自带示例：1 公里带转角线路，50m 档距，一键生成 21 根杆（含 1 根转角杆）+ 拉线 8 根。见 `示例/` 文件夹。

## 从源码运行 / 打包

```bash
# 运行（Python 3.10+，零第三方依赖）
python kml_line_to_poles.py

# 打包单文件 EXE（PyInstaller）
打包exe.bat
```

- 核心脚本**零第三方依赖**：只用 Python 标准库（math / zipfile / xml 等）
- 打包脚本已做体积精简（剔除 hashlib / ssl / asyncio 等未用模块），EXE 约 8MB
- 图标由 `tools/gen_icons.py` 生成（Pillow），苹果风多尺寸 ico

## 技术细节

- 内置 **WGS84 Vincenty 正反算**，距离精度不依赖第三方 GIS 库
- 转角判角：连续三杆方位角差 + 可调阈值
- Excel 输出：自研极简 xlsx 写入器（不依赖 openpyxl）
- 高 DPI 适配（125% / 150% 缩放不糊不遮挡）

## 适用场景

- 架空光缆线路施工图设计布杆
- 移动 / 电信 / 联通传输线路勘察估算
- 乡村宽带、监控杆位布点快速估算

## 免责声明

本工具用于辅助设计，输出结果为**估算预排**，实际施工请按现场勘察与规范校核。

## 赞助

如果这个工具帮到了你，欢迎请作者喝杯咖啡 ☕

<div align="center">
<img src="assets/wechatpay.png" width="220" alt="微信赞赏"/>　　<img src="assets/alipay.png" width="220" alt="支付宝"/>
</div>

## 许可

[MIT](LICENSE) © 张俊（Mine1178）
