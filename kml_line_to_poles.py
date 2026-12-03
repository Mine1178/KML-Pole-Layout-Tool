#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
kml_line_to_poles.py  Ver 1.6
=========================================================
把谷歌地球（Google Earth）导出的 KML / KMZ 线路，按设计档距布置电杆点位。

输入：一条线的 KML / KMZ（LineString 或 gx:Track，支持多段折线、任意拐点）
输出：① KML / KMZ 点图层（拖回谷歌地球即可看到杆位，转角杆/终端杆用颜色区分）
      ② Excel 杆位表（列可选：杆型、型号、经纬度、里程、档距、转角、转向、拉线）
      ③ 布杆设计说明 TXT（含杆位明细与拉线预估）

布杆规则（按线路设计习惯）
--------------------------
1. 档距任意设置（50、60、70、47.5 米都可以），不超过设计档距为准。
2. 转角处必立杆：转角超过阈值（默认 10°）的拐点单独立一根转角杆，
   否则两根杆之间的线会"抄近路"把弯切掉，与实际栽杆不符。
3. 转角杆之间各段均分档距（可关闭），力求档距均匀，符合设计规范习惯。
4. 杆型自动标注：直线杆 / 转角杆 / 终端杆，KML 里用蓝黄红三色图钉区分。
5. 杆号前缀、起始号、位数可自定义（杆001、移动001、电信001…）。

拉线预估（架空线路实用估算，全部可调）
----------------------------------------
- 终端杆：每根默认 2 根顶头拉线
- 转角杆：转角 ≤ 30° 用 1 根，> 30° 用 2 根（阈值与根数可调）
- 防风拉线：连续直线杆每隔 10 根设一组、每组 2 根（间隔与根数可调）
估算结果写入 Excel 汇总、设计说明，并标注到每一根需要拉线的杆上。

算法
----
距离用 WGS84 椭球 Vincenty 公式，取点用大地线正算沿段推进，
点位严格落在原折线上，拐点两侧各按本段方位角推进，不切角、不左右跳。

用法
----
双击 启动.bat（或把 KML 拖到程序上）→ 图形界面
命令行：
    python kml_line_to_poles.py 线路.kml -d 60
    python kml_line_to_poles.py 线路.kmz -d 60 --prefix 移动 --start 1 --kmz
"""

import argparse
import bisect
import csv
import datetime
import json
import math
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

APP_NAME = "KML 线路布杆工具"
APP_VER = "1.6"

# ==========================================================
# 一、WGS84 椭球 Vincenty 正反算（无第三方依赖）
# ==========================================================
_A = 6378137.0
_F = 1.0 / 298.257223563
_B = _A * (1.0 - _F)


def _norm_lon(lon):
    while lon > 180.0:
        lon -= 360.0
    while lon < -180.0:
        lon += 360.0
    return lon


def _spherical_inverse(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(_norm_lon(lon2 - lon1))
    cos_s = math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dl)
    cos_s = max(-1.0, min(1.0, cos_s))
    s = 6371008.8 * math.acos(cos_s)
    azi = math.degrees(math.atan2(
        math.sin(dl) * math.cos(p2),
        math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)))
    return s, (azi + 360.0) % 360.0, (azi + 180.0) % 360.0


def geod_inverse(lat1, lon1, lat2, lon2):
    """大地线距离(m) + 起点方位角 + 终点方位角（度，正北顺时针）"""
    if lat1 == lat2 and lon1 == lon2:
        return 0.0, 0.0, 0.0
    f = _F
    L = math.radians(_norm_lon(lon2 - lon1))
    U1 = math.atan((1.0 - f) * math.tan(math.radians(lat1)))
    U2 = math.atan((1.0 - f) * math.tan(math.radians(lat2)))
    sinU1, cosU1 = math.sin(U1), math.cos(U1)
    sinU2, cosU2 = math.sin(U2), math.cos(U2)

    lam = L
    sin_sigma = cos_sigma = sigma = sin_alpha = cos2_alpha = cos2sm = 0.0
    sin_lam = 0.0
    converged = False
    for _ in range(200):
        sin_lam, cos_lam = math.sin(lam), math.cos(lam)
        t1 = cosU2 * sin_lam
        t2 = cosU1 * sinU2 - sinU1 * cosU2 * cos_lam
        sin_sigma = math.hypot(t1, t2)
        if sin_sigma == 0.0:
            return 0.0, 0.0, 0.0
        cos_sigma = sinU1 * sinU2 + cosU1 * cosU2 * cos_lam
        sigma = math.atan2(sin_sigma, cos_sigma)
        sin_alpha = cosU1 * cosU2 * sin_lam / sin_sigma
        cos2_alpha = 1.0 - sin_alpha * sin_alpha
        cos2sm = 0.0 if abs(cos2_alpha) < 1e-15 else cos_sigma - 2.0 * sinU1 * sinU2 / cos2_alpha
        C = f / 16.0 * cos2_alpha * (4.0 + f * (4.0 - 3.0 * cos2_alpha))
        lam_prev = lam
        lam = L + (1.0 - C) * f * sin_alpha * (
            sigma + C * sin_sigma * (cos2sm + C * cos_sigma * (-1.0 + 2.0 * cos2sm * cos2sm)))
        if abs(lam - lam_prev) < 1e-12:
            converged = True
            break
    if not converged:
        return _spherical_inverse(lat1, lon1, lat2, lon2)

    u2 = cos2_alpha * (_A * _A - _B * _B) / (_B * _B)
    A = 1.0 + u2 / 16384.0 * (4096.0 + u2 * (-768.0 + u2 * (320.0 - 175.0 * u2)))
    Bc = u2 / 1024.0 * (256.0 + u2 * (-128.0 + u2 * (74.0 - 47.0 * u2)))
    d_sigma = Bc * sin_sigma * (cos2sm + Bc / 4.0 * (
        cos_sigma * (-1.0 + 2.0 * cos2sm * cos2sm)
        - Bc / 6.0 * cos2sm * (-3.0 + 4.0 * sin_sigma * sin_sigma)
        * (-3.0 + 4.0 * cos2sm * cos2sm)))
    s = _B * A * (sigma - d_sigma)

    azi1 = math.degrees(math.atan2(cosU2 * sin_lam, cosU1 * sinU2 - sinU1 * cosU2 * cos_lam))
    azi2 = math.degrees(math.atan2(cosU1 * sin_lam, -sinU1 * cosU2 + cosU1 * sinU2 * cos_lam))
    return s, (azi1 + 360.0) % 360.0, (azi2 + 360.0) % 360.0


def geod_direct(lat, lon, azi, dist):
    """由起点、方位角、距离大地线正算终点"""
    if dist == 0.0:
        return lat, _norm_lon(lon)
    f = _F
    alpha1 = math.radians(azi)
    sinA1, cosA1 = math.sin(alpha1), math.cos(alpha1)
    tanU1 = (1.0 - f) * math.tan(math.radians(lat))
    cosU1 = 1.0 / math.sqrt(1.0 + tanU1 * tanU1)
    sinU1 = tanU1 * cosU1
    sigma1 = math.atan2(tanU1, cosA1)
    sin_alpha = cosU1 * sinA1
    cos2_alpha = 1.0 - sin_alpha * sin_alpha

    u2 = cos2_alpha * (_A * _A - _B * _B) / (_B * _B)
    A = 1.0 + u2 / 16384.0 * (4096.0 + u2 * (-768.0 + u2 * (320.0 - 175.0 * u2)))
    Bc = u2 / 1024.0 * (256.0 + u2 * (-128.0 + u2 * (74.0 - 47.0 * u2)))

    sigma = dist / (_B * A)
    for _ in range(200):
        cos2sm = math.cos(2.0 * sigma1 + sigma)
        sin_sigma, cos_sigma = math.sin(sigma), math.cos(sigma)
        d_sigma = Bc * sin_sigma * (cos2sm + Bc / 4.0 * (
            cos_sigma * (-1.0 + 2.0 * cos2sm * cos2sm)
            - Bc / 6.0 * cos2sm * (-3.0 + 4.0 * sin_sigma * sin_sigma)
            * (-3.0 + 4.0 * cos2sm * cos2sm)))
        sigma_prev = sigma
        sigma = dist / (_B * A) + d_sigma
        if abs(sigma - sigma_prev) < 1e-12:
            break

    cos2sm = math.cos(2.0 * sigma1 + sigma)
    sin_sigma, cos_sigma = math.sin(sigma), math.cos(sigma)
    tmp = sinU1 * sin_sigma - cosU1 * cos_sigma * cosA1
    lat2 = math.atan2(sinU1 * cos_sigma + cosU1 * sin_sigma * cosA1,
                      (1.0 - f) * math.sqrt(sin_alpha * sin_alpha + tmp * tmp))
    lam = math.atan2(sin_sigma * sinA1, cosU1 * cos_sigma - sinU1 * sin_sigma * cosA1)
    C = f / 16.0 * cos2_alpha * (4.0 + f * (4.0 - 3.0 * cos2_alpha))
    L = lam - (1.0 - C) * f * sin_alpha * (
        sigma + C * sin_sigma * (cos2sm + C * cos_sigma * (-1.0 + 2.0 * cos2sm * cos2sm)))
    lon2 = _norm_lon(lon + math.degrees(L))
    return math.degrees(lat2), lon2


# ==========================================================
# 二、解析 KML / KMZ
# ==========================================================
def _local(tag):
    return tag.rsplit('}', 1)[-1] if '}' in tag else tag


def _parse_coord_text(text):
    """<coordinates> 内容：空格/换行分隔，每点 lon,lat[,alt]"""
    pts = []
    if not text:
        return pts
    norm = text.replace('\n', ' ').replace('\r', ' ').replace('\t', ' ')
    norm = norm.replace(', ', ',').replace(' ,', ',')
    for token in norm.split():
        token = token.strip(',')
        parts = token.split(',')
        if len(parts) < 2 or len(parts) > 3:
            continue
        try:
            lon = float(parts[0])
            lat = float(parts[1])
        except ValueError:
            continue
        if math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90:
            pts.append((lon, lat))
    return pts


def _find_first(elem, name):
    for c in elem.iter():
        if _local(c.tag) == name:
            return c
    return None


def parse_kml_bytes(data):
    """抽出 KML 里所有线，返回 [{name, points:[(lon,lat)]}]"""
    lines = []
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise ValueError("KML 解析失败（文件可能不是标准 KML）: %s" % e)

    for pm in root.iter():
        if _local(pm.tag) != 'Placemark':
            continue
        pm_name = ''
        for ch in pm:
            if _local(ch.tag) == 'name':
                pm_name = (ch.text or '').strip()
                break

        for g in pm.iter():
            gt = _local(g.tag)
            if gt == 'LineString':
                cel = _find_first(g, 'coordinates')
                pts = _parse_coord_text(cel.text if cel is not None else '')
                if len(pts) >= 2:
                    lines.append({'name': pm_name or '线路', 'points': pts})
            elif gt == 'Track':
                pts = []
                for c in g:
                    if _local(c.tag) == 'coord' and c.text:
                        parts = c.text.split()
                        if len(parts) >= 2:
                            try:
                                lon, lat = float(parts[0]), float(parts[1])
                            except ValueError:
                                continue
                            if -180 <= lon <= 180 and -90 <= lat <= 90:
                                pts.append((lon, lat))
                if len(pts) >= 2:
                    lines.append({'name': pm_name or '轨迹', 'points': pts})
    return lines


def load_lines(path):
    """读 KML / KMZ，返回线列表"""
    if not os.path.isfile(path):
        raise ValueError("文件不存在：%s" % path)
    ext = os.path.splitext(path)[1].lower()
    if ext == '.kmz':
        try:
            with zipfile.ZipFile(path) as zf:
                names = [n for n in zf.namelist() if n.lower().endswith('.kml')]
                if not names:
                    raise ValueError("KMZ 包里没有 .kml 文件")
                names.sort(key=lambda n: (os.path.basename(n).lower() != 'doc.kml', n))
                lines = []
                for n in names:
                    lines.extend(parse_kml_bytes(zf.read(n)))
        except zipfile.BadZipFile:
            raise ValueError("KMZ 文件损坏或不是有效的 zip 包")
    else:
        with open(path, 'rb') as f:
            lines = parse_kml_bytes(f.read())
    if not lines:
        raise ValueError("没在文件里找到线要素（LineString / gx:Track）。\n"
                         "提示：请确认导出的是“路径/线”，而不是“地标点”。")
    return lines


# ==========================================================
# 三、线路模型
# ==========================================================
class Route(object):
    def __init__(self, name, points):
        self.name = name
        pts = []
        for p in points:
            if not pts:
                pts.append(p)
                continue
            d, _, _ = geod_inverse(pts[-1][1], pts[-1][0], p[1], p[0])
            if d >= 0.001:
                pts.append(p)
        if len(pts) < 2:
            raise ValueError("线路有效点数不足 2 个")
        self.points = pts
        self.seg_len = []
        self.seg_azi = []
        self.cum = [0.0]
        for i in range(len(pts) - 1):
            d, a, _ = geod_inverse(pts[i][1], pts[i][0], pts[i + 1][1], pts[i + 1][0])
            self.seg_len.append(d)
            self.seg_azi.append(a)
            self.cum.append(self.cum[-1] + d)
        self.total = self.cum[-1]

    def point_at(self, s):
        """里程 s 处点位 (lon, lat)，严格落在折线上"""
        if s <= 0.0:
            return self.points[0]
        if s >= self.total:
            return self.points[-1]
        i = bisect.bisect_right(self.cum, s) - 1
        i = max(0, min(i, len(self.seg_len) - 1))
        d = s - self.cum[i]
        lat, lon = geod_direct(self.points[i][1], self.points[i][0], self.seg_azi[i], d)
        return (lon, lat)

    def corners(self, threshold=10.0):
        """转角点：[(里程, 转角°, 转向)]。

        转向 = 后一段行进方位相对前一段的右/左偏转：正值右转，负值左转。
        """
        out = []
        for i in range(1, len(self.points) - 1):
            d = (self.seg_azi[i] - self.seg_azi[i - 1] + 180.0) % 360.0 - 180.0
            turn = abs(d)
            if turn >= threshold:
                out.append((self.cum[i], turn, '右转' if d > 0 else '左转'))
        return out


def plan_poles(route, spacing, start_offset=0.0, corner_poles=True,
               corner_threshold=10.0, uniform=True, tol=0.001):
    """布杆。返回 [{s, lon, lat, kind, angle, turn_dir}]

    spacing         设计档距(m)
    corner_poles    转角处是否强制立杆（避免两杆之间把弯切掉）
    corner_threshold 判定为转角的阈值(°)
    uniform         转角杆之间各段是否均分档距（否则按里程累加，末档收尾）
    """
    if spacing <= 0:
        raise ValueError("档距必须大于 0")
    if start_offset < 0:
        raise ValueError("起点偏移不能为负")
    if start_offset >= route.total - tol:
        raise ValueError("起点偏移(%.1f m) 已达到线路总长(%.1f m)，无可布杆区间"
                         % (start_offset, route.total))

    stops = [(start_offset, 0.0, '')]
    if corner_poles:
        for s, ang, td in route.corners(corner_threshold):
            if start_offset + tol < s < route.total - tol:
                stops.append((s, ang, td))
    stops.append((route.total, 0.0, ''))

    # 合并过近的停点
    merged = [stops[0]]
    for s, ang, td in stops[1:]:
        if s - merged[-1][0] <= tol:
            if ang > merged[-1][1]:
                merged[-1] = (merged[-1][0], ang, td)
        else:
            merged.append((s, ang, td))
    stops = merged

    mile = [start_offset]
    for i in range(len(stops) - 1):
        a, b = stops[i][0], stops[i + 1][0]
        L = b - a
        if L <= tol:
            continue
        if uniform:
            # 各段均分：实际档距不超过设计档距，只容 1mm 级工程余量（吸收坐标取整误差）
            n = max(1, int(math.ceil(L / spacing - 1e-9)))
            if n > 1 and (L / (n - 1) - spacing) <= 0.001:
                n -= 1
            step = L / n
            for k in range(1, n + 1):
                mile.append(a + step * k)
        else:
            s = a + spacing
            while s < b - tol:
                mile.append(s)
                s += spacing
            mile.append(b)

    # 去重、排序
    uniq = []
    for s in mile:
        if not uniq or s - uniq[-1] > tol:
            uniq.append(s)
    if route.total - uniq[-1] > tol:
        uniq.append(route.total)

    poles = []
    for idx, s in enumerate(uniq):
        lon, lat = route.point_at(s)
        ang = 0.0
        td = ''
        is_corner = False
        for cs, ca, ctd in stops:
            if abs(s - cs) <= max(tol, 0.002):
                ang, td, is_corner = ca, ctd, ca >= corner_threshold
                break
        if idx == 0 and s <= tol:
            kind = "终端杆（起）"
        elif idx == 0 and start_offset > tol:
            kind = "起编杆"
        elif idx == len(uniq) - 1 and abs(s - route.total) <= max(tol, 0.002):
            kind = "终端杆（终）"
        elif is_corner:
            kind = "转角杆"
        else:
            kind = "直线杆"
        poles.append({'s': s, 'lon': lon, 'lat': lat, 'kind': kind,
                      'angle': ang, 'turn_dir': td, 'guy': 0})
    return poles


def estimate_guy_wires(poles, terminal_guy=2, corner_big_thr=30.0,
                       corner_small_guy=1, corner_big_guy=2,
                       wind_interval=10, wind_guy=2):
    """预估拉线（架空线路实用估算），把每根杆的拉线数回填到 poles[i]['guy']。

    规则（均为可调参数）：
    - 终端杆：每根 terminal_guy 根（顶头拉线）
    - 转角杆：转角 ≤ corner_big_thr 用 corner_small_guy 根，> 阈值用 corner_big_guy 根
    - 防风拉线：连续直线杆每 wind_interval 根设一组 wind_guy 根（0 = 不设）
    返回 (summary, per_pole_guy) 的合计统计。
    """
    for p in poles:
        p['guy'] = 0

    n_term = sum(1 for p in poles if p['kind'].startswith('终端杆'))
    term_total = n_term * terminal_guy

    big = small = 0
    corner_total = 0
    for p in poles:
        if p['kind'] == '转角杆':
            if p['angle'] > corner_big_thr:
                p['guy'] = corner_big_guy
                big += 1
            else:
                p['guy'] = corner_small_guy
                small += 1
            corner_total += p['guy']

    line_idx = 0
    wind_groups = 0
    for p in poles:
        if p['kind'] == '直线杆':
            line_idx += 1
            if wind_interval > 0 and line_idx % wind_interval == 0:
                p['guy'] += wind_guy
                wind_groups += 1
        else:
            # 终端杆/转角杆/起编杆为拉线锚固点，其后直线杆重新起算防风组数
            line_idx = 0
    wind_total = wind_groups * wind_guy

    for p in poles:
        if p['kind'].startswith('终端杆'):
            p['guy'] = terminal_guy

    total = term_total + corner_total + wind_total
    summary = {
        'terminal_poles': n_term,
        'terminal_guy': terminal_guy,
        'terminal_total': term_total,
        'corner_small': small,
        'corner_big': big,
        'corner_small_guy': corner_small_guy,
        'corner_big_guy': corner_big_guy,
        'corner_thr': corner_big_thr,
        'corner_total': corner_total,
        'wind_interval': wind_interval,
        'wind_groups': wind_groups,
        'wind_guy': wind_guy,
        'wind_total': wind_total,
        'total': total,
    }
    return summary


# ==========================================================
# 四、输出 KML / KMZ
# ==========================================================
def _esc(s):
    return (str(s).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            .replace('"', '&quot;'))


KIND_STYLE = {
    "直线杆": "pole",
    "转角杆": "corner",
    "终端杆（起）": "end",
    "终端杆（终）": "end",
    "起编杆": "end",
}


def build_kml(route, poles, spacing, prefix, start_no, digits, title,
              model="", include_route=True):
    def no_of(i):
        return "%s%s" % (prefix, str(start_no + i).zfill(digits))

    buf = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<kml xmlns="http://www.opengis.net/kml/2.2">',
           '<Document>',
           '  <name>%s</name>' % _esc(title),
           '  <Style id="pole"><IconStyle><scale>0.6</scale>'
           '<color>ff00a5ff</color></IconStyle>'
           '<LabelStyle><scale>0.75</scale></LabelStyle></Style>',
           '  <Style id="corner"><IconStyle><scale>0.85</scale>'
           '<color>ff0000ff</color></IconStyle>'
           '<LabelStyle><scale>0.85</scale></LabelStyle></Style>',
           '  <Style id="end"><IconStyle><scale>0.85</scale>'
           '<color>ff00cc00</color></IconStyle>'
           '<LabelStyle><scale>0.85</scale></LabelStyle></Style>',
           '  <Style id="route"><LineStyle><color>ff0000ff</color><width>2</width>'
           '</LineStyle></Style>',
           '  <Folder>',
           '    <name>电杆点位（%s~%s，设计档距 %g m，共 %d 根）</name>'
           % (_esc(no_of(0)), _esc(no_of(len(poles) - 1)), spacing, len(poles))]

    prev = None
    n_corner = 0
    for i, p in enumerate(poles):
        gap = 0.0 if prev is None else (p['s'] - prev)
        prev = p['s']
        if p['kind'] == "转角杆":
            n_corner += 1
        desc = ["杆号：%s" % no_of(i),
                "杆型：%s" % p['kind'],
                "里程：%.2f m（%.4f km）" % (p['s'], p['s'] / 1000.0),
                "沿线路档距：%.2f m" % gap,
                "经度：%.8f" % p['lon'],
                "纬度：%.8f" % p['lat']]
        if p['angle'] > 0:
            desc.append("转角：%.1f°（%s）" % (p['angle'], p.get('turn_dir', '')))
        if p.get('guy'):
            desc.append("需打拉线：%d 根" % p['guy'])
        if model:
            desc.append("型号：%s" % model)
        desc.append("线路：%s" % title)
        buf.append('    <Placemark>')
        buf.append('      <name>%s</name>' % _esc(no_of(i)))
        buf.append('      <styleUrl>#%s</styleUrl>'
                   % KIND_STYLE.get(p['kind'], 'pole'))
        buf.append('      <description>%s</description>' % _esc("\n".join(desc)))
        buf.append('      <Point><coordinates>%.8f,%.8f,0</coordinates></Point>'
                   % (p['lon'], p['lat']))
        buf.append('    </Placemark>')
    buf.append('  </Folder>')

    if include_route:
        coords = ''.join('%.8f,%.8f,0 ' % (q[0], q[1]) for q in route.points)
        buf.append('  <Folder>')
        buf.append('    <name>原始线路（长 %.2f m）</name>' % route.total)
        buf.append('    <Placemark>')
        buf.append('      <name>%s</name>' % _esc(title))
        buf.append('      <styleUrl>#route</styleUrl>')
        buf.append('      <LineString><tessellate>1</tessellate>'
                   '<coordinates>%s</coordinates></LineString>' % coords)
        buf.append('    </Placemark>')
        buf.append('  </Folder>')

    buf += ['</Document>', '</kml>']
    return '\n'.join(buf)


def write_kml(path, kml_text, as_kmz=False):
    if as_kmz:
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
            zf.writestr('doc.kml', kml_text.encode('utf-8'))
    else:
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(kml_text)


# ==========================================================
# 五、极简 xlsx 写入器（不依赖 openpyxl，便于打包成小 exe）
# ==========================================================
def _col_letter(n):
    s = ''
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


_STYLES_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<numFmts count="1"><numFmt numFmtId="164" formatCode="0.00000000"/></numFmts>'
    '<fonts count="3">'
    '<font><sz val="11"/><color theme="1"/><name val="微软雅黑"/><charset val="134"/></font>'
    '<font><b/><sz val="11"/><color theme="1"/><name val="微软雅黑"/><charset val="134"/></font>'
    '<font><b/><sz val="14"/><color theme="1"/><name val="微软雅黑"/><charset val="134"/></font>'
    '</fonts>'
    '<fills count="3">'
    '<fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFDDEBF7"/>'
    '<bgColor indexed="64"/></patternFill></fill>'
    '</fills>'
    '<borders count="2">'
    '<border><left/><right/><top/><bottom/><diagonal/></border>'
    '<border><left style="thin"><color rgb="FFBFBFBF"/></left>'
    '<right style="thin"><color rgb="FFBFBFBF"/></right>'
    '<top style="thin"><color rgb="FFBFBFBF"/></top>'
    '<bottom style="thin"><color rgb="FFBFBFBF"/></bottom><diagonal/></border>'
    '</borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="9">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" '
    'applyFill="1" applyBorder="1" applyAlignment="1">'
    '<alignment horizontal="center" vertical="center"/></xf>'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"/>'
    '<xf numFmtId="2" fontId="0" fillId="0" borderId="1" xfId="0" '
    'applyNumberFormat="1" applyBorder="1"/>'
    '<xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" '
    'applyNumberFormat="1" applyBorder="1"/>'
    '<xf numFmtId="4" fontId="0" fillId="0" borderId="1" xfId="0" '
    'applyNumberFormat="1" applyBorder="1"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '</cellXfs>'
    '<cellStyles count="1"><cellStyle name="常规" xfId="0" builtinId="0"/></cellStyles>'
    '</styleSheet>')

# 样式索引：0 普通 1 加粗 2 大标题 3 表头 4 文本 5 0.00 6 8位小数 7 0.0000 8 加粗标签
S_NORM, S_BOLD, S_TITLE, S_HEAD, S_TEXT, S_2DP, S_8DP, S_4DP, S_LABEL = range(9)


def _cell(kind, val, style=S_NORM):
    return (kind, val, style)


def _sheet_xml(rows, freeze_row=None, autofilter=None, widths=None, merges=None):
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">']
    if freeze_row:
        out.append('<sheetViews><sheetView workbookViewId="0">'
                   '<pane ySplit="%d" topLeftCell="A%d" activePane="bottomLeft" state="frozen"/>'
                   '<selection pane="bottomLeft" activeCell="A%d" sqref="A%d"/>'
                   '</sheetView></sheetViews>'
                   % (freeze_row, freeze_row + 1, freeze_row + 1, freeze_row + 1))
    else:
        out.append('<sheetViews><sheetView workbookViewId="0"/></sheetViews>')
    out.append('<sheetFormatPr defaultRowHeight="15"/>')
    if widths:
        out.append('<cols>')
        for i, w in enumerate(widths, start=1):
            out.append('<col min="%d" max="%d" width="%s" customWidth="1"/>' % (i, i, w))
        out.append('</cols>')
    out.append('<sheetData>')
    for ri, row in enumerate(rows, start=1):
        cells = []
        for ci, cell in enumerate(row, start=1):
            if cell is None:
                continue
            kind, val, st = cell
            ref = _col_letter(ci) + str(ri)
            if kind == 's':
                if val is None or val == '':
                    continue
                cells.append('<c r="%s" s="%d" t="inlineStr"><is><t xml:space="preserve">%s</t>'
                             '</is></c>' % (ref, st, _esc(val)))
            else:
                if val is None:
                    continue
                if isinstance(val, float) and not math.isfinite(val):
                    continue
                cells.append('<c r="%s" s="%d"><v>%s</v></c>'
                             % (ref, st, repr(float(val)) if isinstance(val, float) else str(val)))
        out.append('<row r="%d">%s</row>' % (ri, ''.join(cells)))
    out.append('</sheetData>')
    if autofilter:
        out.append('<autoFilter ref="%s"/>' % autofilter)
    if merges:
        out.append('<mergeCells count="%d">%s</mergeCells>'
                   % (len(merges), ''.join('<mergeCell ref="%s"/>' % m for m in merges)))
    out.append('</worksheet>')
    return ''.join(out)


_CT = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
       '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
       '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
       '<Default Extension="xml" ContentType="application/xml"/>'
       '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-'
       'officedocument.spreadsheetml.sheet.main+xml"/>'
       '%s'
       '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-'
       'officedocument.spreadsheetml.styles+xml"/></Types>')

_WS_CT = ('<Override PartName="/xl/worksheets/sheet%d.xml" ContentType="application/'
          'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')

_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
         '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
         'relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')


def write_xlsx(path, sheets):
    """sheets: [(name, rows, kwargs)]，rows 为 [[cell,...],...]"""
    n = len(sheets)
    wb_sheets = ''.join('<sheet name="%s" sheetId="%d" r:id="rId%d"/>' % (_esc(s[0]), i + 1, i + 1)
                        for i, s in enumerate(sheets))
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                '<sheets>%s</sheets></workbook>' % wb_sheets)
    rels = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">']
    for i in range(n):
        rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/'
                    'officeDocument/2006/relationships/worksheet" '
                    'Target="worksheets/sheet%d.xml"/>' % (i + 1, i + 1))
    rels.append('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/'
                'officeDocument/2006/relationships/styles" Target="styles.xml"/>' % (n + 1))
    rels.append('</Relationships>')

    ct = _CT % ''.join(_WS_CT % (i + 1) for i in range(n))
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('[Content_Types].xml', ct)
        zf.writestr('_rels/.rels', _RELS)
        zf.writestr('xl/workbook.xml', workbook)
        zf.writestr('xl/_rels/workbook.xml.rels', ''.join(rels))
        zf.writestr('xl/styles.xml', _STYLES_XML)
        for i, (name, rows, kw) in enumerate(sheets):
            zf.writestr('xl/worksheets/sheet%d.xml' % (i + 1),
                        _sheet_xml(rows, **kw))
    return path


# ==========================================================
# 六、杆位表（列可选）
# ==========================================================
MUST_COLS = ['no', 'name', 'lon', 'lat']
ALL_COLS = [
    ('no', '序号'), ('name', '杆号'), ('kind', '杆型'), ('model', '型号'),
    ('lon', '经度(°)'), ('lat', '纬度(°)'),
    ('mile', '累计里程(m)'), ('km', '累计里程(km)'),
    ('span', '沿线路档距(m)'), ('chord', '直线档距(m)'),
    ('angle', '转角(°)'), ('turn', '转角方向'), ('guy', '拉线(根)'),
    ('note', '备注'),
]
DEFAULT_OPTIONAL = {'kind': True, 'model': True, 'mile': True, 'km': False,
                    'span': True, 'chord': True, 'angle': True, 'turn': True,
                    'guy': True, 'note': False}


def active_columns(optional=None):
    opt = dict(DEFAULT_OPTIONAL)
    if optional:
        opt.update(optional)
    cols = []
    for key, title in ALL_COLS:
        if key in MUST_COLS or opt.get(key, True):
            cols.append((key, title))
    return cols


def build_table(poles, prefix, start_no, digits, model="", columns=None):
    head = [c[1] for c in columns]
    rows = []
    prev = None
    for i, p in enumerate(poles):
        if prev is None:
            span = chord = 0.0
        else:
            span = p['s'] - prev['s']
            chord = geod_inverse(prev['lat'], prev['lon'], p['lat'], p['lon'])[0]
        note = ''
        if i == 0:
            note = '起点（偏移%.1fm）' % p['s'] if p['s'] > 0.001 else '起点'
        elif i == len(poles) - 1:
            note = '终点'
        vals = {
            'no': i + 1,
            'name': "%s%s" % (prefix, str(start_no + i).zfill(digits)),
            'kind': p['kind'],
            'model': model,
            'lon': p['lon'],
            'lat': p['lat'],
            'mile': p['s'],
            'km': p['s'] / 1000.0,
            'span': span,
            'chord': chord,
            'angle': p['angle'],
            'turn': p.get('turn_dir', ''),
            'guy': p.get('guy', 0),
            'note': note,
        }
        rows.append([vals[c[0]] for c in columns])
        prev = p
    return head, rows


def write_csv(path, head, rows):
    with open(path, 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f)
        w.writerow(head)
        for r in rows:
            out = []
            for v in r:
                if isinstance(v, float):
                    out.append(('%.8f' % v) if abs(v) < 1000 and v != int(v) else v)
                else:
                    out.append(v)
            w.writerow(out)
    return path


def write_table_excel(path, head, rows, info, stats, guy_stats, col_keys):
    title = [[_cell('s', '线路布杆计算汇总', S_TITLE)]]
    info_rows = []
    for k, v in info:
        if isinstance(v, (int, float)):
            info_rows.append([_cell('s', k, S_LABEL), _cell('n', v, S_NORM)])
        else:
            info_rows.append([_cell('s', k, S_LABEL), _cell('s', str(v), S_NORM)])

    stat_title = [[_cell('s', '杆位统计', S_BOLD)]]
    stat_rows = []
    for k, v in stats:
        if isinstance(v, (int, float)):
            stat_rows.append([_cell('s', k, S_LABEL), _cell('n', v, S_NORM)])
        else:
            stat_rows.append([_cell('s', k, S_LABEL), _cell('s', str(v), S_NORM)])

    guy_title = [[_cell('s', '拉线预估（按路径估算）', S_BOLD)]]
    guy_rows = []
    for k, v in guy_stats:
        if isinstance(v, (int, float)):
            guy_rows.append([_cell('s', k, S_LABEL), _cell('n', v, S_NORM)])
        else:
            guy_rows.append([_cell('s', k, S_LABEL), _cell('s', str(v), S_NORM)])

    sum_rows = (title + [[None]] + info_rows + [[None]]
                + stat_title + stat_rows + [[None]] + guy_title + guy_rows)
    sum_sheet = ('汇总', sum_rows, {'widths': [20, 64], 'merges': ['A1:B1']})

    fmt = {'lon': S_8DP, 'lat': S_8DP, 'mile': S_2DP, 'km': S_4DP,
           'span': S_2DP, 'chord': S_2DP, 'angle': S_2DP}
    table_rows = [[_cell('s', h, S_HEAD) for h in head]]
    for r in rows:
        cells = []
        for j, v in enumerate(r):
            key = col_keys[j]
            if isinstance(v, (int, float)):
                cells.append(_cell('n', v, fmt.get(key, S_NORM)))
            else:
                cells.append(_cell('s', '' if v is None else v, S_TEXT))
        table_rows.append(cells)

    widths = []
    for h in head:
        if '经度' in h or '纬度' in h:
            widths.append(15)
        elif '里程' in h or h == '型号':
            widths.append(15)
        elif '档距' in h:
            widths.append(15)
        elif '杆型' in h:
            widths.append(13)
        elif '杆号' in h:
            widths.append(12)
        elif '序号' in h:
            widths.append(6)
        elif '拉线' in h:
            widths.append(9)
        elif '方向' in h:
            widths.append(9)
        else:
            widths.append(10)
    table_sheet = ('杆位表', table_rows,
                   {'freeze_row': 1,
                    'autofilter': 'A1:%s%d' % (_col_letter(len(head)), len(table_rows)),
                    'widths': widths})
    write_xlsx(path, [sum_sheet, table_sheet])
    return path


def write_design_note(path, route, poles, spacing, prefix, start_no, digits,
                      model, info, stats, guy_stats):
    """生成一份简洁的《布杆设计说明》文本，方便直接贴进设计文件。"""
    def no_of(i):
        return "%s%s" % (prefix, str(start_no + i).zfill(digits))

    L = []
    L.append("==============================================")
    L.append("        线 路 布 杆 设 计 说 明")
    L.append("==============================================")
    L.append("")
    for k, v in info:
        L.append("%s：%s" % (k, v))
    L.append("")
    L.append("【杆位统计】")
    for k, v in stats:
        L.append("  %s：%s" % (k, v))
    L.append("")
    L.append("【拉线预估】")
    for k, v in guy_stats:
        L.append("  %s：%s" % (k, v))
    L.append("")
    L.append("【转角杆汇总】")
    corners = [(i, p) for i, p in enumerate(poles) if p['kind'] == '转角杆']
    if corners:
        L.append("  序号  杆号      转角    转向   拉线    里程(m)     经度        纬度")
        for i, p in corners:
            L.append("  %-4d  %-8s  %5.1f°   %-4s  %2d根   %9.2f   %s  %s"
                     % (i + 1, no_of(i), p['angle'], p['turn_dir'],
                        p.get('guy', 0), p['s'],
                        "%.8f" % p['lon'], "%.8f" % p['lat']))
    else:
        L.append("  无转角杆")
    L.append("")
    L.append("【主要材料量】")
    L.append("  电杆合计：%d 根（%s）" % (len(poles), model or "型号未填"))
    L.append("  拉线合计：%d 根" % guy_stats[-1][1])
    L.append("")
    L.append("【杆位明细】")
    prev = None
    for i, p in enumerate(poles):
        gap = 0.0 if prev is None else (p['s'] - prev)
        prev = p['s']
        line = "%s  %s  里程%.2fm  档距%.2fm  %s  %s  %s" % (
            no_of(i), p['kind'], p['s'], gap,
            "%.8f" % p['lon'], "%.8f" % p['lat'],
            ("转角%.1f°%s" % (p['angle'], p['turn_dir'])) if p['angle'] > 0 else "")
        if p.get('guy'):
            line += "  拉线%d根" % p['guy']
        L.append(line)
    L.append("")
    L.append("说明：本表由 KML 线路布杆工具自动生成，坐标系 WGS84，与谷歌地球一致；")
    L.append("拉线数量为依据终端杆/转角杆/防风拉线规则的估算值，仅供出图参考。")
    with open(path, 'w', encoding='utf-8-sig') as f:
        f.write("\n".join(L))
    return path


# ==========================================================
# 七、主流程
# ==========================================================
def safe_name(s):
    s = re.sub(r'[\\/:*?"<>|]+', '_', s or '').strip().strip('.')
    return s or "output"


def run(src, out_dir=None, spacing=50.0, start_offset=0.0, prefix="杆",
        start_no=1, digits=3, line_index=None, out_kmz=True,
        want_excel=True, want_csv=False, want_note=True, include_route=True,
        reverse=False, corner_poles=True, corner_threshold=10.0, uniform=True,
        model="", columns=None, guy_terminal=2, corner_big_thr=30.0,
        corner_small_guy=1, corner_big_guy=2, wind_interval=10, wind_guy=2,
        log=print):
    lines = load_lines(src)
    routes = []
    for ln in lines:
        try:
            src_pts = list(reversed(ln['points'])) if reverse else ln['points']
            routes.append(Route(ln['name'], src_pts))
        except ValueError:
            continue
    if not routes:
        raise ValueError("线路有效点数不足，无法计算")

    if line_index is None:
        idx = max(range(len(routes)), key=lambda i: routes[i].total)
        if len(routes) > 1:
            log("文件里有 %d 条线，默认采用最长的一条（第 %d 条）。" % (len(routes), idx + 1))
    else:
        if not (0 <= line_index < len(routes)):
            raise ValueError("线路序号越界：文件里共 %d 条线" % len(routes))
        idx = line_index
    route = routes[idx]

    poles = plan_poles(route, spacing, start_offset, corner_poles,
                       corner_threshold, uniform)
    gs = estimate_guy_wires(poles, terminal_guy=guy_terminal,
                            corner_big_thr=corner_big_thr,
                            corner_small_guy=corner_small_guy,
                            corner_big_guy=corner_big_guy,
                            wind_interval=wind_interval, wind_guy=wind_guy)
    cols = active_columns(columns)
    head, rows = build_table(poles, prefix, start_no, digits, model, cols)

    base = safe_name(os.path.splitext(os.path.basename(src))[0])
    out_root = out_dir or os.path.dirname(os.path.abspath(src))
    out_dir = os.path.join(out_root, base)
    os.makedirs(out_dir, exist_ok=True)
    stem = base

    kml_path = os.path.join(out_dir, "%s.%s" % (stem, 'kmz' if out_kmz else 'kml'))
    kml_text = build_kml(route, poles, spacing, prefix, start_no, digits,
                         route.name, model, include_route)
    try:
        write_kml(kml_path, kml_text, out_kmz)
    except PermissionError:
        kml_path = os.path.join(out_dir, "%s_%s.%s"
                                % (stem, datetime.datetime.now().strftime("%H%M%S"),
                                   'kmz' if out_kmz else 'kml'))
        write_kml(kml_path, kml_text, out_kmz)
        log("原图层被占用，已另存：%s" % kml_path)

    spans = [poles[i]['s'] - poles[i - 1]['s'] for i in range(1, len(poles))]
    n_corner = sum(1 for p in poles if p['kind'] == '转角杆')
    n_line = sum(1 for p in poles if p['kind'] == '直线杆')
    n_end = sum(1 for p in poles if p['kind'].startswith('终端杆'))
    n_start = sum(1 for p in poles if p['kind'] == '起编杆')
    info = [
        ("源文件", os.path.abspath(src)),
        ("线路名称", route.name),
        ("线路总长(m)", round(route.total, 2)),
        ("设计档距(m)", spacing),
        ("起点偏移(m)", start_offset),
        ("转角加杆", "是（阈值 %g°）" % corner_threshold if corner_poles else "否"),
        ("档距方式", "转角间均分" if uniform else "按里程累加"),
        ("起编方向", "线路末端 → 起点" if reverse else "线路起点 → 末端"),
        ("杆号规则", "%s%s ~ %s%s" % (prefix, str(start_no).zfill(digits),
                                    prefix, str(start_no + len(poles) - 1).zfill(digits))),
        ("生成时间", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
        ("坐标系", "WGS84 经纬度（与谷歌地球一致）"),
    ]
    stats = [
        ("电杆总数(根)", len(poles)),
        ("直线杆(根)", n_line),
        ("转角杆(根)", n_corner),
        ("终端杆(根)", n_end),
        ("起编杆(根)", n_start),
        ("最大档距(m)", round(max(spans), 2) if spans else 0),
        ("最小档距(m)", round(min(spans), 2) if spans else 0),
        ("平均档距(m)", round(sum(spans) / len(spans), 2) if spans else 0),
    ]
    guy_stats = [
        ("终端杆拉线", "%d 根 × %d 根/杆 = %d 根"
         % (gs['terminal_poles'], gs['terminal_guy'], gs['terminal_total'])),
        ("转角杆拉线", "小转角 %d 根(%d根/杆) + 大转角 %d 根(%d根/杆) = %d 根"
         % (gs['corner_small'], gs['corner_small_guy'], gs['corner_big'],
            gs['corner_big_guy'], gs['corner_total'])),
        ("防风拉线", "每 %d 根直线杆一组，共 %d 组 × %d 根 = %d 根"
         % (gs['wind_interval'], gs['wind_groups'], gs['wind_guy'], gs['wind_total'])),
        ("拉线合计(根)", gs['total']),
    ]

    excel_path = None
    if want_excel:
        excel_path = os.path.join(out_dir, "%s.xlsx" % stem)
        col_keys = [k for k, _ in cols]
        try:
            write_table_excel(excel_path, head, rows, info, stats, guy_stats, col_keys)
        except PermissionError:
            alt = os.path.join(out_dir, "%s_%s.xlsx"
                               % (stem, datetime.datetime.now().strftime("%H%M%S")))
            write_table_excel(alt, head, rows, info, stats, guy_stats, col_keys)
            log("原表格被占用，已另存：%s" % alt)
            excel_path = alt

    csv_path = None
    if want_csv:
        csv_path = os.path.join(out_dir, "%s.csv" % stem)
        try:
            write_csv(csv_path, head, rows)
        except PermissionError:
            csv_path = os.path.join(out_dir, "%s_%s.csv"
                                    % (stem, datetime.datetime.now().strftime("%H%M%S")))
            write_csv(csv_path, head, rows)
            log("原 CSV 被占用，已另存：%s" % csv_path)

    note_path = None
    if want_note:
        note_path = os.path.join(out_dir, "%s.txt" % stem)
        try:
            write_design_note(note_path, route, poles, spacing, prefix, start_no,
                              digits, model, info, stats, guy_stats)
        except PermissionError:
            note_path = os.path.join(out_dir, "%s_%s.txt"
                                     % (stem, datetime.datetime.now().strftime("%H%M%S")))
            write_design_note(note_path, route, poles, spacing, prefix, start_no,
                              digits, model, info, stats, guy_stats)

    log("线路「%s」总长 %.2f m（%.4f km）" % (route.name, route.total, route.total / 1000.0))
    log("设计档距 %g m → %d 根杆位（直线 %d / 转角 %d / 终端 %d）"
        % (spacing, len(poles), n_line, n_corner, n_end))
    log("拉线预估：终端 %d 根 + 转角 %d 根 + 防风 %d 根 = 共 %d 根"
        % (gs['terminal_total'], gs['corner_total'], gs['wind_total'], gs['total']))
    log("点位图层：%s" % kml_path)
    if excel_path:
        log("杆位表格：%s" % excel_path)
    if csv_path:
        log("CSV 表格：%s" % csv_path)
    if note_path:
        log("设计说明：%s" % note_path)
    return {'route': route, 'poles': poles, 'kml': kml_path,
            'excel': excel_path, 'csv': csv_path, 'note': note_path,
            'stats': stats, 'guy_stats': guy_stats, 'guy_summary': gs}


# ==========================================================
# 八、图形界面
# ==========================================================
def _app_dir():
    """脚本/EXE 所在目录（可写，用于 config.json）。"""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def _resource_path(rel):
    """资源文件路径（兼容 PyInstaller 打包后的 _MEIPASS）。"""
    base = getattr(sys, '_MEIPASS', _app_dir())
    return os.path.join(base, rel)


def _load_config():
    try:
        with open(os.path.join(_app_dir(), "config.json"), 'r', encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}


def _save_config(cfg):
    try:
        with open(os.path.join(_app_dir(), "config.json"), 'w', encoding='utf-8') as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def launch_gui(initial=None):
    import tkinter as tk
    from tkinter import ttk, filedialog, messagebox

    cfg = _load_config()

    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    # ---- 配色 ----
    BG = "#eef2f8"
    DARK = "#1c2e4a"
    PRIMARY = "#2f6fed"
    PRIMARY_D = "#2557c9"
    SUB = "#9fb4d8"

    root = tk.Tk()
    root.title("%s  v%s" % (APP_NAME, APP_VER))
    try:
        _ico = _resource_path("assets/app_icon.ico")
        if os.path.exists(_ico):
            root.iconbitmap(_ico)
    except Exception:
        pass
    sw = root.winfo_screenwidth()
    sh = root.winfo_screenheight()
    w = min(1884, sw - 40)
    h = min(1436, sh - 60)
    x = max(0, (sw - w) // 2)
    y = max(0, (sh - h) // 2)
    root.geometry("%dx%d+%d+%d" % (w, h, x, y))
    root.minsize(1000, 780)
    root.configure(bg=BG)

    st = ttk.Style()
    try:
        st.theme_use('clam')
    except Exception:
        pass
    st.configure('App.TFrame', background=BG)
    st.configure('Card.TFrame', background='white')
    st.configure('Card.TLabelframe', background='white', bordercolor='#d8e0ee',
                 relief='solid', borderwidth=1)
    st.configure('Card.TLabelframe.Label', background='white', foreground=PRIMARY,
                 font=('Microsoft YaHei UI', 10, 'bold'))
    st.configure('Card.TLabel', background='white', foreground='#34415a',
                 font=('Microsoft YaHei UI', 10))
    st.configure('Dim.TLabel', background='white', foreground='#8a93a3',
                 font=('Microsoft YaHei UI', 9))
    st.configure('Entry.TEntry', fieldbackground='white', bordercolor='#c8d2e2',
                 lightcolor='#c8d2e2', darkcolor='#c8d2e2', padding=5,
                 font=('Microsoft YaHei UI', 10))
    st.configure('TCombobox', fieldbackground='white', background='white',
                 font=('Microsoft YaHei UI', 10), padding=3)
    st.configure('Card.TCheckbutton', background='white', foreground='#34415a',
                 font=('Microsoft YaHei UI', 10), padding=5, indicatorsize=22)
    st.map('Card.TCheckbutton', background=[('active', 'white')])
    st.configure('Accent.TButton', background=PRIMARY, foreground='white',
                 borderwidth=0, focusthickness=0, padding=(18, 8),
                 font=('Microsoft YaHei UI', 10, 'bold'))
    st.map('Accent.TButton', background=[('active', PRIMARY_D),
                                         ('pressed', PRIMARY_D)])
    st.configure('Ghost.TButton', background='#e8edf6', foreground='#34415a',
                 borderwidth=0, focusthickness=0, padding=(10, 5))
    st.map('Ghost.TButton', background=[('active', '#dce4f2')])

    def card(parent, text, **kw):
        box = ttk.LabelFrame(parent, text=text, style='Card.TLabelframe',
                             padding=12)
        return box

    def clabel(parent, text, **kw):
        return ttk.Label(parent, text=text, style='Card.TLabel', **kw)

    def chk(parent, text, var):
        cb = tk.Checkbutton(
            parent, text=("☑  %s" % text if var.get() else "☐  %s" % text),
            variable=var, indicatoron=False,
            bg='white', fg='#34415a', activebackground='white',
            activeforeground='#34415a', selectcolor='white',
            highlightthickness=0, bd=0, cursor='hand2',
            font=('Microsoft YaHei UI', 12), anchor='w',
            padx=2, pady=3)

        def _upd(*_):
            cb.config(text=("☑  %s" % text if var.get() else "☐  %s" % text))
        var.trace_add('write', _upd)
        return cb

    def chk_pair(parent, texts, var):
        """两个互斥的 ☑️（外观统一打钩、语义单选）：texts[0]↔True，texts[1]↔False。"""
        boxes = []

        def _refresh(*_):
            for cb, wanted, txt in boxes:
                cb.config(text=("☑  %s" % txt if var.get() == wanted else "☐  %s" % txt))

        for wanted, txt in ((True, texts[0]), (False, texts[1])):
            cb = tk.Checkbutton(parent, text=txt, indicatoron=False,
                                bg='white', fg='#34415a', activebackground='white',
                                activeforeground='#34415a', selectcolor='white',
                                highlightthickness=0, bd=0, cursor='hand2',
                                font=('Microsoft YaHei UI', 12), anchor='w',
                                padx=2, pady=3)
            cb.config(command=lambda w=wanted: var.set(w))
            boxes.append((cb, wanted, txt))
        var.trace_add('write', _refresh)
        _refresh()
        return boxes[0][0], boxes[1][0]

    # ---- 顶部标题栏 ----
    header = tk.Frame(root, bg=DARK, height=64)
    header.pack(fill='x')
    header.pack_propagate(False)
    tk.Label(header, text="KML 线路布杆工具", bg=DARK, fg='white',
             font=('Microsoft YaHei UI', 16, 'bold')).pack(side='left', padx=18)
    tk.Label(header, text="谷歌地球路径 → 电杆点位 · 拉线预估", bg=DARK, fg=SUB,
             font=('Microsoft YaHei UI', 9)).pack(side='left', padx=6)
    tk.Button(header, text="赞助", bg='#3a5378', fg='white',
              activebackground='#4a648c', activeforeground='white',
              relief='flat', bd=0, cursor='hand2', padx=14, pady=4,
              font=('Microsoft YaHei UI', 10),
              command=lambda: show_donate()).pack(side='right', padx=(0, 10))
    tk.Button(header, text="关于", bg='#3a5378', fg='white',
              activebackground='#4a648c', activeforeground='white',
              relief='flat', bd=0, cursor='hand2', padx=14, pady=4,
              font=('Microsoft YaHei UI', 10),
              command=lambda: show_about()).pack(side='right', padx=(0, 12))
    tk.Label(header, text="v" + APP_VER, bg=DARK, fg='#6c82a8',
             font=('Microsoft YaHei UI', 9)).pack(side='right', padx=(0, 14))

    def show_donate(parent=None):
        dlg = tk.Toplevel(root)
        dlg.title("赞助作者")
        dlg.configure(bg='white')
        dlg.transient(parent if parent is not None else root)
        dlg.grab_set()
        w, h = 1060, 880
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        dlg.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 2)))
        dlg.minsize(720, 560)
        dlg.resizable(True, True)

        tk.Label(dlg, text="☕", bg='white', fg='#f59e0b',
                 font=('Microsoft YaHei UI', 36)).pack(pady=(22, 4))
        tk.Label(dlg, text="如果你喜欢这个工具", bg='white', fg='#34415a',
                 font=('Microsoft YaHei UI', 14, 'bold')).pack()
        tk.Label(dlg, text="可以请作者喝杯咖啡，感谢赞助", bg='white', fg='#8a93a3',
                 font=('Microsoft YaHei UI', 11)).pack(pady=(6, 16))

        codes = tk.Frame(dlg, bg='white')
        codes.pack(fill='both', expand=True, padx=20, pady=(0, 12))
        codes.columnconfigure(0, weight=1)
        codes.columnconfigure(1, weight=1)

        imgs = {}
        for col, (name, label) in enumerate((("alipay", "支付宝扫码"),
                                              ("wechatpay", "微信扫码"))):
            cell = tk.Frame(codes, bg='white')
            cell.grid(row=0, column=col, sticky='nsew', padx=10)
            cell.columnconfigure(0, weight=1)
            cell.rowconfigure(0, weight=1)
            try:
                img = tk.PhotoImage(file=_resource_path("assets/%s.png" % name))
                imgs[name] = img
                lb = tk.Label(cell, image=img, bg='white', bd=2, relief='solid')
            except Exception:
                lb = tk.Label(cell, text="未找到二维码资源\nassets/%s.png" % name,
                              bg='white', fg='#8a93a3')
            lb.grid(row=0, column=0, sticky='nsew')
            tk.Label(cell, text=label, bg='white', fg='#34415a',
                     font=('Microsoft YaHei UI', 11)).grid(row=1, column=0, pady=(8, 0))
        dlg._imgs = imgs

        state = {"zoomed": False, "normal_geom": None}
        bar = tk.Frame(dlg, bg='white')
        bar.pack(fill='x', padx=20, pady=(0, 18))

        def toggle_zoom():
            if state["zoomed"]:
                dlg.state("normal")
                if state["normal_geom"]:
                    dlg.geometry(state["normal_geom"])
                btn_zoom.config(text="放大")
                state["zoomed"] = False
            else:
                state["normal_geom"] = dlg.geometry()
                dlg.state("zoomed")
                btn_zoom.config(text="还原")
                state["zoomed"] = True

        btn_zoom = tk.Button(bar, text="放大", bg='#f1f5f9', fg='#34415a',
                             relief='solid', bd=1, padx=16, pady=6, cursor='hand2',
                             activebackground='#e2e8f0', command=toggle_zoom)
        btn_zoom.pack(side='left')
        tk.Button(bar, text="关闭", bg='#f1f5f9', fg='#34415a',
                  relief='solid', bd=1, padx=16, pady=6, cursor='hand2',
                  activebackground='#e2e8f0', command=dlg.destroy).pack(side='right')

    def show_about():
        dlg = tk.Toplevel(root)
        dlg.title("关于 %s" % APP_NAME)
        dlg.configure(bg='white')
        dlg.transient(root)
        dlg.grab_set()
        dlg.resizable(False, False)

        pad = tk.Frame(dlg, bg='white')
        pad.pack(fill='both', expand=True, padx=28, pady=22)

        tk.Label(pad, text=APP_NAME, bg='white', fg=DARK,
                 font=('Microsoft YaHei UI', 18, 'bold')).pack(anchor='w')
        tk.Label(pad, text="版本 v%s" % APP_VER, bg='white', fg='#8a93a3',
                 font=('Microsoft YaHei UI', 10)).pack(anchor='w', pady=(2, 12))

        lines = [
            "把谷歌地球导出的 KML / KMZ 线路，按设计档距自动布置电杆点位。",
            "",
            "· 档距 / 杆号前缀 / 起始号 / 位数 / 型号均可自定义",
            "· 转角处自动立杆、不切弯，杆型三色区分",
            "· 自动预估终端 / 转角 / 防风拉线数量",
            "· 输出 KMZ 图层 + Excel 杆位表 + 设计说明 TXT",
            "· 支持批量多文件，输出按文件名分文件夹",
        ]
        for ln in lines:
            tk.Label(pad, text=ln, bg='white', fg='#34415a', justify='left',
                     font=('Microsoft YaHei UI', 10), anchor='w').pack(anchor='w', pady=1)

        tk.Label(pad, text="坐标 WGS84，与谷歌地球一致。", bg='white', fg='#8a93a3',
                 font=('Microsoft YaHei UI', 9)).pack(anchor='w', pady=(12, 4))

        bottom = tk.Frame(pad, bg='white')
        bottom.pack(fill='x', pady=(16, 0))
        tk.Label(bottom, text="© 2026 通信设计工具 · 免费使用", bg='white', fg='#8a93a3',
                 font=('Microsoft YaHei UI', 9)).pack(side='left')
        tk.Button(bottom, text="☕ 赞助作者", bg='#f1f5f9', fg='#34415a',
                  relief='solid', bd=1, padx=16, pady=6, cursor='hand2',
                  activebackground='#e2e8f0', activeforeground='#34415a',
                  font=('Microsoft YaHei UI', 10),
                  command=lambda: show_donate(dlg)).pack(side='right')

        # 按内容自适应窗口高度，确保版权行与「赞助作者」按钮完整显示
        dlg.update_idletasks()
        w = max(dlg.winfo_reqwidth(), 620)
        h = max(dlg.winfo_reqheight(), 460)
        x = root.winfo_rootx() + (root.winfo_width() - w) // 2
        y = root.winfo_rooty() + (root.winfo_height() - h) // 2
        dlg.geometry("%dx%d+%d+%d" % (w, h, max(0, x), max(0, y)))

    body = ttk.Frame(root, style='App.TFrame', padding=14)
    body.pack(fill='both', expand=True)
    body.columnconfigure(0, weight=1)
    body.columnconfigure(1, weight=1)

    state = {'routes': []}
    file_list = []

    # ============ 卡片 1：线路文件 ============
    fcard = card(body, "① 选择线路文件")
    fcard.grid(row=0, column=0, columnspan=2, sticky='ew', pady=(0, 10))
    fcard.columnconfigure(1, weight=1)
    clabel(fcard, text="线路文件").grid(row=0, column=0, sticky='w')
    ent_src = ttk.Entry(fcard, style='Entry.TEntry', state='readonly')
    ent_src.grid(row=0, column=1, sticky='ew', padx=8)
    ttk.Button(fcard, text="浏览…", style='Ghost.TButton',
               command=lambda: pick_file()).grid(row=0, column=2, padx=(0, 4))
    ttk.Button(fcard, text="清空", style='Ghost.TButton',
               command=lambda: clear_files()).grid(row=0, column=3)

    clabel(fcard, text="选择线路").grid(row=1, column=0, sticky='w', pady=(8, 0))
    cb_line = ttk.Combobox(fcard, state='readonly')
    cb_line.grid(row=1, column=1, columnspan=2, sticky='ew', padx=8, pady=(8, 0))
    info_lbl = ttk.Label(fcard, text="请选择谷歌地球导出的 KML / KMZ 线路文件",
                         style='Dim.TLabel')
    info_lbl.grid(row=2, column=0, columnspan=3, sticky='w', pady=(6, 2))

    # ============ 卡片 2：布杆参数（左） ============
    pbox = card(body, "② 布杆参数")
    pbox.grid(row=1, column=0, sticky='nsew', padx=(0, 5), pady=(0, 10))
    for i in range(4):
        pbox.columnconfigure(i, weight=1 if i in (1, 3) else 0)

    clabel(pbox, text="设计档距 (米)").grid(row=0, column=0, sticky='w', pady=3)
    ent_gap = ttk.Entry(pbox, width=12, style='Entry.TEntry')
    ent_gap.insert(0, str(cfg.get("gap", "50")))
    ent_gap.grid(row=0, column=1, sticky='ew', padx=(4, 14))

    clabel(pbox, text="杆号前缀").grid(row=0, column=2, sticky='w', pady=3)
    ent_prefix = ttk.Entry(pbox, width=12, style='Entry.TEntry')
    ent_prefix.insert(0, str(cfg.get("prefix", "杆")))
    ent_prefix.grid(row=0, column=3, sticky='ew', padx=(4, 0))

    clabel(pbox, text="起始编号 / 位数").grid(row=1, column=0, sticky='w', pady=3)
    f1 = ttk.Frame(pbox, style='Card.TFrame')
    f1.grid(row=1, column=1, sticky='ew', padx=(4, 14))
    ent_start = ttk.Entry(f1, width=6, style='Entry.TEntry')
    ent_start.insert(0, str(cfg.get("start", "1")))
    ent_start.pack(side='left')
    ttk.Label(f1, text=" 位数", style='Card.TLabel').pack(side='left')
    ent_digits = ttk.Entry(f1, width=4, style='Entry.TEntry')
    ent_digits.insert(0, str(cfg.get("digits", "3")))
    ent_digits.pack(side='left', padx=(4, 0))

    clabel(pbox, text="电杆型号").grid(row=1, column=2, sticky='w', pady=3)
    ent_model = ttk.Entry(pbox, width=12, style='Entry.TEntry')
    ent_model.insert(0, str(cfg.get("model", "Φ150×8m")))
    ent_model.grid(row=1, column=3, sticky='ew', padx=(4, 0))

    clabel(pbox, text="起点偏移 (米)").grid(row=2, column=0, sticky='w', pady=3)
    ent_off = ttk.Entry(pbox, width=12, style='Entry.TEntry')
    ent_off.insert(0, str(cfg.get("offset", "0")))
    ent_off.grid(row=2, column=1, sticky='ew', padx=(4, 14))

    clabel(pbox, text="转角阈值 (°)").grid(row=2, column=2, sticky='w', pady=3)
    ent_thr = ttk.Entry(pbox, width=12, style='Entry.TEntry')
    ent_thr.insert(0, str(cfg.get("thr", "10")))
    ent_thr.grid(row=2, column=3, sticky='ew', padx=(4, 0))

    var_corner = tk.BooleanVar(value=bool(cfg.get("corner", True)))
    var_uniform = tk.BooleanVar(value=bool(cfg.get("uniform", True)))
    var_rev = tk.BooleanVar(value=bool(cfg.get("reverse", False)))
    chk(pbox, "转角处自动立杆（避免切弯）", var_corner).grid(
        row=3, column=0, columnspan=2, sticky='w', pady=2)
    chk(pbox, "从线路末端起编（杆号反向）", var_rev).grid(
        row=3, column=2, columnspan=2, sticky='w', pady=2)
    clabel(pbox, text="档距方式：").grid(row=4, column=0, sticky='w', pady=3)
    _u1, _u2 = chk_pair(pbox, ("转角间均分", "全线统一档距（末档收尾）"), var_uniform)
    _u1.grid(row=4, column=1, sticky='w', pady=3)
    _u2.grid(row=4, column=2, columnspan=2, sticky='w', pady=3)

    # ============ 卡片 3：拉线预估参数（右） ============
    gbox = card(body, "③ 拉线预估参数（可按规范调整）")
    gbox.grid(row=1, column=1, sticky='nsew', padx=(5, 0), pady=(0, 10))
    for i in range(4):
        gbox.columnconfigure(i, weight=1 if i in (1, 3) else 0)

    clabel(gbox, text="终端杆拉线(根/杆)").grid(row=0, column=0, sticky='w', pady=3)
    ent_term_guy = ttk.Entry(gbox, width=12, style='Entry.TEntry')
    ent_term_guy.insert(0, str(cfg.get("term_guy", "2")))
    ent_term_guy.grid(row=0, column=1, sticky='ew', padx=(4, 14))

    clabel(gbox, text="大转角阈值(°)").grid(row=0, column=2, sticky='w', pady=3)
    ent_big_thr = ttk.Entry(gbox, width=12, style='Entry.TEntry')
    ent_big_thr.insert(0, str(cfg.get("big_thr", "30")))
    ent_big_thr.grid(row=0, column=3, sticky='ew', padx=(4, 0))

    clabel(gbox, text="小转角拉线(根)").grid(row=1, column=0, sticky='w', pady=3)
    ent_small_guy = ttk.Entry(gbox, width=12, style='Entry.TEntry')
    ent_small_guy.insert(0, str(cfg.get("small_guy", "1")))
    ent_small_guy.grid(row=1, column=1, sticky='ew', padx=(4, 14))

    clabel(gbox, text="大转角拉线(根)").grid(row=1, column=2, sticky='w', pady=3)
    ent_big_guy = ttk.Entry(gbox, width=12, style='Entry.TEntry')
    ent_big_guy.insert(0, str(cfg.get("big_guy", "2")))
    ent_big_guy.grid(row=1, column=3, sticky='ew', padx=(4, 0))

    clabel(gbox, text="防风拉线(每N根直线杆)").grid(row=2, column=0, sticky='w', pady=3)
    ent_wind_int = ttk.Entry(gbox, width=12, style='Entry.TEntry')
    ent_wind_int.insert(0, str(cfg.get("wind_int", "10")))
    ent_wind_int.grid(row=2, column=1, sticky='ew', padx=(4, 14))

    clabel(gbox, text="每组防风拉线(根)").grid(row=2, column=2, sticky='w', pady=3)
    ent_wind_guy = ttk.Entry(gbox, width=12, style='Entry.TEntry')
    ent_wind_guy.insert(0, str(cfg.get("wind_guy", "2")))
    ent_wind_guy.grid(row=2, column=3, sticky='ew', padx=(4, 0))

    ttk.Label(gbox, text="终端杆=顶头拉线 · 转角杆按角度 1~2 根 · 直线杆每隔 N 根设一组防风拉线",
              style='Dim.TLabel', justify='left').grid(
        row=3, column=0, columnspan=4, sticky='w', pady=(8, 0))

    # ============ 卡片 4：输出选项 ============
    obox = card(body, "④ 输出内容")
    obox.grid(row=2, column=0, columnspan=2, sticky='ew', pady=(0, 10))

    var_kmz = tk.BooleanVar(value=bool(cfg.get("kmz", True)))
    var_xls = tk.BooleanVar(value=bool(cfg.get("xls", True)))
    var_csv = tk.BooleanVar(value=bool(cfg.get("csv", False)))
    var_note = tk.BooleanVar(value=bool(cfg.get("note", True)))
    var_line = tk.BooleanVar(value=bool(cfg.get("line", True)))

    obox.columnconfigure(0, weight=0)
    obox.columnconfigure(1, weight=1)
    obox.columnconfigure(2, weight=1)
    obox.columnconfigure(3, weight=1)

    # 左栏：输出格式（5 行）
    chk(obox, "点位图层 KMZ（取消则 KML）", var_kmz).grid(
        row=0, column=0, sticky='w', padx=(0, 30), pady=3)
    chk(obox, "Excel 杆位表", var_xls).grid(
        row=1, column=0, sticky='w', padx=(0, 30), pady=3)
    chk(obox, "CSV 表格", var_csv).grid(
        row=2, column=0, sticky='w', padx=(0, 30), pady=3)
    chk(obox, "设计说明 TXT", var_note).grid(
        row=3, column=0, sticky='w', padx=(0, 30), pady=3)
    chk(obox, "图层内保留原线路对照", var_line).grid(
        row=4, column=0, sticky='w', pady=3)

    # 右栏：表格列（标签 + 3 行 × 3 列 + 说明），与左栏 5 行对齐
    clabel(obox, text="表格列：").grid(row=0, column=1, columnspan=3,
                                       sticky='w', pady=(0, 2))
    col_vars = {}
    col_names = [('kind', '杆型'), ('model', '型号'), ('mile', '里程'),
                 ('span', '档距'), ('chord', '直线档'), ('angle', '转角'),
                 ('turn', '转向'), ('guy', '拉线'), ('note', '备注')]
    _cols = cfg.get("cols", {})
    for i, (key, label) in enumerate(col_names):
        v = tk.BooleanVar(value=bool(_cols.get(key, DEFAULT_OPTIONAL.get(key, False))))
        col_vars[key] = v
        r = 1 + i // 3
        c = 1 + i % 3
        chk(obox, label, v).grid(row=r, column=c, sticky='w', padx=(0, 26), pady=3)
    ttk.Label(obox, text="经纬度、杆号、序号固定输出", style='Dim.TLabel').grid(
        row=4, column=1, columnspan=3, sticky='w', pady=(2, 0))

    # ============ 输出目录 + 预计结果 ============
    dcard = card(body, "⑤ 输出目录")
    dcard.grid(row=3, column=0, columnspan=2, sticky='ew', pady=(0, 10))
    dcard.columnconfigure(0, weight=1)
    ent_out = ttk.Entry(dcard, style='Entry.TEntry')
    ent_out.insert(0, str(cfg.get("out_dir", "")))
    ent_out.grid(row=0, column=0, sticky='ew', padx=(0, 8))
    ttk.Button(dcard, text="另选…", style='Ghost.TButton',
               command=lambda: pick_dir()).grid(row=0, column=1)

    est = ttk.Label(dcard, text="预计：—", style='Dim.TLabel',
                    foreground=PRIMARY, font=('Microsoft YaHei UI', 9, 'bold'))
    est.grid(row=1, column=0, columnspan=2, sticky='w', pady=(8, 0))

    # ============ 操作区 ============
    abar = ttk.Frame(body, style='App.TFrame')
    abar.grid(row=4, column=0, columnspan=2, sticky='ew')
    ttk.Button(abar, text="清空日志", style='Ghost.TButton',
               command=lambda: logbox.delete('1.0', 'end')).pack(side='right', padx=(0, 8))
    ttk.Button(abar, text="开始生成", style='Accent.TButton',
               command=lambda: do_run()).pack(side='right')

    logbox = tk.Text(body, height=8, wrap='word', bg='white', relief='solid',
                     bd=1, fg='#34415a', font=('Consolas', 9),
                     highlightthickness=1, highlightcolor='#d8e0ee',
                     highlightbackground='#d8e0ee')
    logbox.grid(row=5, column=0, columnspan=2, sticky='nsew', pady=(10, 0))
    body.rowconfigure(5, weight=1)

    def log(msg):
        logbox.insert('end', str(msg) + "\n")
        logbox.see('end')
        root.update_idletasks()

    def _sync_src():
        ent_src.configure(state='normal')
        ent_src.delete(0, 'end')
        ent_src.insert(0, "; ".join(file_list))
        ent_src.configure(state='readonly')

    def pick_file():
        ps = filedialog.askopenfilenames(
            title="选择谷歌地球导出的线路文件（可多选）",
            filetypes=[("谷歌地球文件", "*.kml *.kmz"), ("所有文件", "*.*")])
        if not ps:
            return
        for p in ps:
            if p not in file_list:
                file_list.append(p)
        _sync_src()
        if file_list:
            ent_out.delete(0, 'end')
            ent_out.insert(0, os.path.dirname(file_list[0]))
        load_file_info()

    def clear_files():
        file_list.clear()
        _sync_src()
        state['routes'] = []
        cb_line['values'] = []
        cb_line.set('')
        info_lbl.config(text="请选择谷歌地球导出的 KML / KMZ 线路文件")
        refresh_estimate()

    def load_file_info():
        if not file_list:
            return
        src = file_list[0]
        try:
            routes = []
            for ln in load_lines(src):
                try:
                    routes.append(Route(ln['name'], ln['points']))
                except ValueError:
                    continue
            if not routes:
                raise ValueError("文件里没有有效的线要素")
            state['routes'] = routes
            cb_line['values'] = ["%d. %s（%.1f m / %d 点）"
                                 % (i + 1, r.name, r.total, len(r.points))
                                 for i, r in enumerate(routes)]
            idx = max(range(len(routes)), key=lambda i: routes[i].total)
            cb_line.current(idx)
            try:
                thr_val = float(ent_thr.get() or 10)
            except ValueError:
                thr_val = 10.0
            n_c = len(routes[idx].corners(thr_val))
            if len(routes) > 1:
                t = "共 %d 条线，已选最长一条；转角点 %d 处。" % (len(routes), n_c)
            else:
                t = "线路长 %.2f m，转角点 %d 处（阈值 %g°）。" % (routes[idx].total, n_c, thr_val)
            if len(file_list) > 1:
                t += "  已选 %d 个文件（预览为第 1 个）" % len(file_list)
            info_lbl.config(text=t)
            refresh_estimate()
        except Exception as e:
            state['routes'] = []
            cb_line['values'] = []
            info_lbl.config(text="载入失败：%s" % e)

    def read_guy_params():
        def f(v, dft):
            try:
                return float(v.get() or dft)
            except ValueError:
                return dft
        return {
            'guy_terminal': int(f(ent_term_guy, 2)),
            'corner_big_thr': f(ent_big_thr, 30),
            'corner_small_guy': int(f(ent_small_guy, 1)),
            'corner_big_guy': int(f(ent_big_guy, 2)),
            'wind_interval': int(f(ent_wind_int, 10)),
            'wind_guy': int(f(ent_wind_guy, 2)),
        }

    def refresh_estimate(*_):
        try:
            routes = state['routes']
            if not routes:
                est.config(text="预计：—")
                return
            i = cb_line.current()
            i = 0 if i < 0 else i
            r = routes[i]
            gap = float(ent_gap.get())
            off = float(ent_off.get() or 0)
            thr = float(ent_thr.get() or 10)
            if gap <= 0:
                raise ValueError
            ps = plan_poles(r, gap, off, var_corner.get(), thr, var_uniform.get())
            gp = read_guy_params()
            gs = estimate_guy_wires(ps, terminal_guy=gp['guy_terminal'],
                                    corner_big_thr=gp['corner_big_thr'],
                                    corner_small_guy=gp['corner_small_guy'],
                                    corner_big_guy=gp['corner_big_guy'],
                                    wind_interval=gp['wind_interval'],
                                    wind_guy=gp['wind_guy'])
            spans = [ps[j]['s'] - ps[j - 1]['s'] for j in range(1, len(ps))]
            n_cor = sum(1 for p in ps if p['kind'] == '转角杆')
            est.config(text="预计 %d 根杆（转角 %d 根）· 拉线约 %d 根 · 档距 %.1f~%.1f m"
                       % (len(ps), n_cor, gs['total'],
                          min(spans) if spans else 0, max(spans) if spans else 0))
        except Exception:
            est.config(text="预计：参数有误")

    def pick_dir():
        d = filedialog.askdirectory(title="选择输出目录")
        if d:
            ent_out.delete(0, 'end')
            ent_out.insert(0, d)

    for w in (ent_gap, ent_off, ent_thr, ent_term_guy, ent_big_thr,
              ent_small_guy, ent_big_guy, ent_wind_int, ent_wind_guy):
        w.bind('<KeyRelease>', refresh_estimate)
    cb_line.bind('<<ComboboxSelected>>', refresh_estimate)
    var_corner.trace_add('write', refresh_estimate)
    var_uniform.trace_add('write', refresh_estimate)

    def do_run():
        srcs = list(file_list)
        if not srcs:
            raw = ent_src.get().strip()
            srcs = [p.strip() for p in raw.split(';') if p.strip()] if raw else []
        if not srcs:
            messagebox.showwarning(APP_NAME, "请先选择 KML / KMZ 文件")
            return
        try:
            gap = float(ent_gap.get())
            off = float(ent_off.get() or 0)
            thr = float(ent_thr.get() or 10)
            s0 = int(ent_start.get())
            dg = int(ent_digits.get())
            gp = read_guy_params()
        except ValueError:
            messagebox.showwarning(APP_NAME, "参数必须是数字，请检查后重试")
            return
        if gap <= 0:
            messagebox.showwarning(APP_NAME, "设计档距必须大于 0")
            return
        if dg < 1:
            dg = 1
        out_root = ent_out.get().strip() or os.path.dirname(srcs[0])
        idx = cb_line.current()
        cols = {k: v.get() for k, v in col_vars.items()}
        single = len(srcs) == 1
        log("—" * 54)
        log("批量处理 %d 个文件，输出目录：%s" % (len(srcs), out_root))
        total = len(srcs)
        ok = 0
        for n, src in enumerate(srcs, 1):
            li = (None if idx < 0 else idx) if single else None
            if total > 1:
                log("正在处理 %d/%d：%s" % (n, total, os.path.basename(src)))
            try:
                run(src, out_dir=out_root, spacing=gap, start_offset=off,
                    prefix=ent_prefix.get().strip() or "杆", start_no=s0, digits=dg,
                    line_index=li, out_kmz=var_kmz.get(),
                    want_excel=var_xls.get(), want_csv=var_csv.get(),
                    want_note=var_note.get(), include_route=var_line.get(),
                    reverse=var_rev.get(), corner_poles=var_corner.get(),
                    corner_threshold=thr, uniform=var_uniform.get(),
                    model=ent_model.get().strip(), columns=cols, **gp, log=log)
                ok += 1
            except Exception as e:
                log("【失败】%s：%s" % (os.path.basename(src), e))
        if ok == 0:
            messagebox.showerror(APP_NAME, "全部处理失败，请查看日志")
            return
        if messagebox.askyesno(
                APP_NAME,
                "处理完成：成功 %d / %d 个文件。\n\n是否打开输出目录？"
                % (ok, len(srcs))):
            try:
                os.startfile(out_root)
            except Exception:
                pass

    def collect_cfg():
        return {
            "gap": ent_gap.get(),
            "prefix": ent_prefix.get(),
            "start": ent_start.get(),
            "digits": ent_digits.get(),
            "model": ent_model.get(),
            "offset": ent_off.get(),
            "thr": ent_thr.get(),
            "corner": var_corner.get(),
            "uniform": var_uniform.get(),
            "reverse": var_rev.get(),
            "term_guy": ent_term_guy.get(),
            "big_thr": ent_big_thr.get(),
            "small_guy": ent_small_guy.get(),
            "big_guy": ent_big_guy.get(),
            "wind_int": ent_wind_int.get(),
            "wind_guy": ent_wind_guy.get(),
            "kmz": var_kmz.get(),
            "xls": var_xls.get(),
            "csv": var_csv.get(),
            "note": var_note.get(),
            "line": var_line.get(),
            "cols": {k: v.get() for k, v in col_vars.items()},
            "out_dir": ent_out.get(),
        }

    def on_close():
        try:
            _save_config(collect_cfg())
        except Exception:
            pass
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", on_close)

    if initial:
        if initial not in file_list:
            file_list.append(initial)
        _sync_src()
        ent_out.delete(0, 'end')
        ent_out.insert(0, os.path.dirname(os.path.abspath(initial)))
        load_file_info()

    root.mainloop()


# ==========================================================
# 九、命令行
# ==========================================================
def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) == 1 and not argv[0].startswith('-') \
            and os.path.splitext(argv[0])[1].lower() in ('.kml', '.kmz'):
        try:
            launch_gui(initial=argv[0])
        except Exception as e:
            print("图形界面启动失败：%s" % e)
            print('可改用命令行：python kml_line_to_poles.py "线路.kml" -d 50')
            return 2
        return 0
    if not argv:
        try:
            launch_gui()
        except Exception as e:
            print("图形界面启动失败：%s" % e)
            print("请改用命令行：python kml_line_to_poles.py \"线路.kml\" -d 50")
            print("（若报 tkinter 错误，说明该 Python 缺 Tcl/Tk，请用系统 Python：py 程序名）")
            return 2
        return 0

    ap = argparse.ArgumentParser(description="KML/KMZ 线路按设计档距布设电杆点位")
    ap.add_argument("src", help="KML 或 KMZ 文件路径")
    ap.add_argument("-d", "--spacing", type=float, default=50.0, help="设计档距(米)，默认 50")
    ap.add_argument("-o", "--out-dir", default=None, help="输出目录，默认与源文件同目录")
    ap.add_argument("--offset", type=float, default=0.0, help="起点偏移(米)，默认 0")
    ap.add_argument("--prefix", default="杆", help="杆号前缀，如 杆 / 移动 / 电信")
    ap.add_argument("--start", type=int, default=1, help="起始编号，默认 1")
    ap.add_argument("--digits", type=int, default=3, help="编号位数，默认 3")
    ap.add_argument("--model", default="", help="电杆型号，如 Φ150×8m")
    ap.add_argument("--line-index", type=int, default=None, help="多条线时指定第几条（从 0 起）")
    ap.add_argument("--kml", action="store_true", help="输出 KML 而非 KMZ")
    ap.add_argument("--csv", action="store_true", help="额外输出 CSV")
    ap.add_argument("--no-excel", action="store_true", help="不输出 Excel")
    ap.add_argument("--no-route", action="store_true", help="输出里不保留原始线路")
    ap.add_argument("--reverse", action="store_true", help="从线路末端起编")
    ap.add_argument("--no-corner", action="store_true", help="转角处不强制立杆")
    ap.add_argument("--corner-angle", type=float, default=10.0, help="转角阈值(°)，默认 10")
    ap.add_argument("--no-uniform", action="store_true", help="转角间不均分，按里程累加")
    ap.add_argument("--no-note", action="store_true", help="不输出设计说明 TXT")
    ap.add_argument("--term-guy", type=int, default=2, help="终端杆拉线根数，默认 2")
    ap.add_argument("--corner-big-thr", type=float, default=30.0, help="大转角阈值(°)，默认 30")
    ap.add_argument("--corner-small-guy", type=int, default=1, help="小转角杆拉线根数，默认 1")
    ap.add_argument("--corner-big-guy", type=int, default=2, help="大转角杆拉线根数，默认 2")
    ap.add_argument("--wind-interval", type=int, default=10, help="每隔 N 根直线杆设一组防风拉线，默认 10")
    ap.add_argument("--wind-guy", type=int, default=2, help="每组防风拉线根数，默认 2")
    args = ap.parse_args(argv)

    try:
        run(args.src, out_dir=args.out_dir, spacing=args.spacing, start_offset=args.offset,
            prefix=args.prefix, start_no=args.start, digits=args.digits,
            line_index=args.line_index, out_kmz=not args.kml,
            want_excel=not args.no_excel, want_csv=args.csv, want_note=not args.no_note,
            include_route=not args.no_route, reverse=args.reverse,
            corner_poles=not args.no_corner, corner_threshold=args.corner_angle,
            uniform=not args.no_uniform, model=args.model,
            guy_terminal=args.term_guy, corner_big_thr=args.corner_big_thr,
            corner_small_guy=args.corner_small_guy, corner_big_guy=args.corner_big_guy,
            wind_interval=args.wind_interval, wind_guy=args.wind_guy, log=print)
    except Exception as e:
        print("【失败】%s" % e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
