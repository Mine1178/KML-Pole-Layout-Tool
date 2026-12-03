# -*- coding: utf-8 -*-
"""自检脚本 v1.1：验证布杆逻辑、椭球精度、KML/KMZ 与自研 xlsx 输出"""
import math
import os
import shutil
import sys
import tempfile
import zipfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kml_line_to_poles as K

HERE = os.path.dirname(os.path.abspath(__file__))
# 测试用的临时目录放系统 TEMP，不污染成品目录
DEMO = os.path.join(tempfile.gettempdir(), "kml_bugan_selftest")
shutil.rmtree(DEMO, ignore_errors=True)
OUT = os.path.join(DEMO, "输出")
os.makedirs(OUT, exist_ok=True)

FAIL = []


def check(cond, msg):
    print(("  [OK]   " if cond else "  [FAIL] ") + msg)
    if not cond:
        FAIL.append(msg)


def approx(a, b, tol):
    return abs(a - b) <= tol


def build_path(lon, lat, legs):
    pts = [(lon, lat)]
    for azi, dist in legs:
        la, lo = K.geod_direct(pts[-1][1], pts[-1][0], azi, dist)
        pts.append((lo, la))
    return pts


def kml_of(points, name="测试线路", style="LineString"):
    if style == "LineString":
        coords = " ".join("%.8f,%.8f,0" % (p[0], p[1]) for p in points)
        geom = "<LineString><tessellate>1</tessellate><coordinates>%s</coordinates></LineString>" % coords
    else:
        geom = "<gx:Track>%s</gx:Track>" % "".join(
            "<gx:coord>%.8f %.8f 0</gx:coord>" % (p[0], p[1]) for p in points)
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<kml xmlns="http://www.opengis.net/kml/2.2" '
            'xmlns:gx="http://www.google.com/kml/ext/2.2"><Document>'
            '<Placemark><name>%s</name>%s</Placemark></Document></kml>' % (name, geom))


def spans_of(poles):
    return [poles[i]['s'] - poles[i - 1]['s'] for i in range(1, len(poles))]


def main():
    lat0, lon0 = 25.4900, 103.7900

    print("=" * 62)
    print("1) 椭球算法闭合校验")
    for azi, dist in [(0, 1000), (45, 50), (90, 1234.5), (210, 5000), (300, 12000)]:
        la, lo = K.geod_direct(lat0, lon0, azi, dist)
        d, a1, a2 = K.geod_inverse(lat0, lon0, la, lo)
        back = K.geod_inverse(la, lo, lat0, lon0)[1]
        check(approx(d, dist, 0.002) and approx(a1, azi, 1e-6) and approx((a2 + 180) % 360, back, 2e-6),
              "方位%3d° 距%7.1fm → 反算 %.4f m，方位闭合 %.6f/%.6f"
              % (azi, dist, d, a1, back))

    print("\n2) 直线 1000m，档距 50 / 60 / 70 / 47.5 米")
    straight = build_path(lon0, lat0, [(80, 1000)])
    r = K.Route("直线1000", straight)
    check(approx(r.total, 1000.0, 0.01), "总长 %.3f m" % r.total)
    for gap in (50, 60, 70, 47.5):
        ps = K.plan_poles(r, gap)
        sp = spans_of(ps)
        n = len(sp)
        ok = (max(sp) <= gap + 0.0011 and max(sp) - min(sp) < 1e-6
              and (n - 1) * gap <= 1000.0 + 1e-9)
        check(ok, "档距%5.1fm → %2d 杆，实档 %.3f m（≤设定值、各档均匀、档数最少）"
              % (gap, len(ps), sp[0] if sp else 0))

    print("\n3) 1km 折线（600m@75° + 400m@130°），转角 55°，档距 50m")
    pts = build_path(lon0, lat0, [(75, 600), (130, 400)])
    route = K.Route("曲靖测试路由", pts)
    ps = K.plan_poles(route, 50)
    sp = spans_of(ps)
    check(len(ps) == 21, "杆数 %d（21）" % len(ps))
    check(max(sp) <= 50 + 1e-6 and min(sp) > 45, "档距 %.2f~%.2f m" % (min(sp), max(sp)))
    corner_poles = [p for p in ps if p['kind'] == '转角杆']
    check(len(corner_poles) == 1, "转角杆 %d 根" % len(corner_poles))
    cp = corner_poles[0]
    check(approx(cp['s'], 600.0, 0.01), "转角杆里程 %.3f m（应 600）" % cp['s'])
    check(approx(cp['lon'], pts[1][0], 1e-9) and approx(cp['lat'], pts[1][1], 1e-9),
          "转角杆正好落在拐点上（未切角）")
    check(approx(cp['angle'], 55.0, 0.01), "转角 %.2f°" % cp['angle'])
    check(ps[0]['kind'].startswith("终端杆") and ps[-1]['kind'].startswith("终端杆"),
          "首末为终端杆：%s / %s" % (ps[0]['kind'], ps[-1]['kind']))

    # 切角检查：所有点位到原折线距离 < 3mm
    worst = 0.0
    for p in ps:
        best = 1e9
        for i in range(len(route.points) - 1):
            a, b = route.points[i], route.points[i + 1]
            seg = K.geod_inverse(a[1], a[0], b[1], b[0])[0]
            d1 = K.geod_inverse(a[1], a[0], p['lat'], p['lon'])[0]
            d2 = K.geod_inverse(p['lat'], p['lon'], b[1], b[0])[0]
            proj = (d1 * d1 + seg * seg - d2 * d2) / (2 * seg) if seg else 0
            if -0.001 <= proj <= seg + 0.001:
                best = min(best, math.sqrt(max(0.0, d1 * d1 - proj * proj)))
        worst = max(worst, best)
    check(worst < 0.003, "点位偏离原线最大 %.4f mm" % (worst * 1000))

    print("\n4) 小角度折线（5° 转角 < 阈值 10°）不应产生转角杆")
    small = build_path(lon0, lat0, [(80, 500), (85, 500)])
    rs = K.Route("小角度", small)
    ps_s = K.plan_poles(rs, 50, corner_threshold=10)
    check(sum(1 for p in ps_s if p['kind'] == '转角杆') == 0,
          "5° 拐点未立转角杆（杆数 %d）" % len(ps_s))
    ps_s2 = K.plan_poles(rs, 50, corner_threshold=3)
    check(sum(1 for p in ps_s2 if p['kind'] == '转角杆') == 1,
          "阈值调到 3° 后立 1 根转角杆（杆数 %d）" % len(ps_s2))

    print("\n5) 关闭转角加杆 → 按里程累加")
    ps_off = K.plan_poles(route, 50, corner_poles=False)
    check(len(ps_off) == 21 and approx(ps_off[12]['s'], 600.0, 0.01),
          "关闭后 %d 杆，600m 处仍恰好是杆位" % len(ps_off))
    check(all(p['kind'] != '转角杆' for p in ps_off), "无转角杆标注")

    print("\n6) 非整档末端（1020m）、起点偏移、反向")
    r2 = K.Route("非整档", build_path(lon0, lat0, [(80, 1020)]))
    p2 = K.plan_poles(r2, 50, corner_poles=False)
    sp2 = spans_of(p2)
    check(approx(p2[-1]['s'], 1020.0, 0.01), "末杆里程 %.2f" % p2[-1]['s'])
    check(max(sp2) - min(sp2) < 1e-6 and max(sp2) <= 50.0011,
          "均分模式：%d 杆，各档 %.3f m（不分余档）" % (len(p2), sp2[0]))
    p2c = K.plan_poles(r2, 50, corner_poles=False, uniform=False)
    sp2c = spans_of(p2c)
    check(approx(sp2c[-1], 20.0, 0.02),
          "累加模式：末档 %.2f m（20，余档收尾）" % sp2c[-1])
    check(len(p2c) == 22, "累加模式杆数 %d" % len(p2c))
    p3 = K.plan_poles(r2, 50, start_offset=25, corner_poles=False)
    check(approx(p3[0]['s'], 25.0, 1e-6) and approx(p3[-1]['s'], 1020.0, 0.01),
          "起点偏移生效：%.1f → %.1f" % (p3[0]['s'], p3[-1]['s']))
    r3 = K.Route("反向", list(reversed(straight)))
    p3r = K.plan_poles(r3, 50)
    check(approx(p3r[0]['lon'], straight[-1][0], 1e-12)
          and approx(p3r[0]['lat'], straight[-1][1], 1e-12), "反向首杆落在原线路末端")

    print("\n7) 异常输入")
    for args, desc in [((r2, 0), "档距=0"), ((r2, -5), "档距为负")]:
        try:
            K.plan_poles(*args)
            check(False, desc + " 未报错")
        except ValueError:
            check(True, desc + " 正确报错")
    try:
        K.plan_poles(r2, 50, start_offset=99999)
        check(False, "起点偏移超长 未报错")
    except ValueError:
        check(True, "起点偏移超长 正确报错")
    for off_bad, desc_bad in [(r2.total, "起点偏移=总长"), (r2.total - 0.0005, "起点偏移≈总长")]:
        try:
            K.plan_poles(r2, 50, start_offset=off_bad)
            check(False, desc_bad + " 未报错")
        except ValueError:
            check(True, desc_bad + " 正确报错")
    for pts_bad, desc in [([(lon0, lat0)], "单点"), ([(lon0, lat0), (lon0, lat0)], "两点重合")]:
        try:
            K.Route("坏", pts_bad)
            check(False, desc + " 未报错")
        except ValueError:
            check(True, desc + " 正确拒绝")

    print("\n8) 端到端：KML / KMZ / gx:Track / 多条线 / 只有点")
    f1 = os.path.join(DEMO, "示例线路_1公里带转角.kml")
    with open(f1, "w", encoding="utf-8") as f:
        f.write(kml_of(pts, "示例路由（1公里）"))
    res = K.run(f1, out_dir=OUT, spacing=50, model="Φ150×8m", log=lambda m: None)
    check(len(res['poles']) == 21, "KML → %d 杆" % len(res['poles']))
    check(res['kml'].lower().endswith('.kmz') and os.path.isfile(res['kml']),
          "默认输出 KMZ：%s" % os.path.basename(res['kml']))
    check(os.path.isfile(res['excel']), "Excel 已生成")
    check(res['stats'][0][1] == 21 and res['stats'][2][1] == 1,
          "统计：总 %d 根，转角 %d 根" % (res['stats'][0][1], res['stats'][2][1]))

    with zipfile.ZipFile(f1.replace('.kml', '.kmz'), 'w') as zf:
        zf.writestr('doc.kml', kml_of(pts, "KMZ输入"))
    check(len(K.run(f1.replace('.kml', '.kmz'), out_dir=OUT, log=lambda m: None)['poles']) == 21,
          "KMZ 输入正常")

    f3 = os.path.join(DEMO, "示例线路_轨迹格式.kml")
    with open(f3, "w", encoding="utf-8") as f:
        f.write(kml_of(pts, "轨迹", style="Track"))
    check(len(K.run(f3, out_dir=OUT, log=lambda m: None)['poles']) == 21, "gx:Track 输入正常")

    short = build_path(lon0 + 0.01, lat0, [(90, 300)])
    multi = ('<?xml version="1.0" encoding="UTF-8"?>'
             '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>'
             '<Placemark><name>短路由</name><LineString><coordinates>%s</coordinates></LineString></Placemark>'
             '<Placemark><name>长路由</name><LineString><coordinates>%s</coordinates></LineString></Placemark>'
             '</Document></kml>'
             % (" ".join("%.8f,%.8f,0" % (p[0], p[1]) for p in short),
                " ".join("%.8f,%.8f,0" % (p[0], p[1]) for p in pts)))
    f4 = os.path.join(DEMO, "示例线路_多条线.kml")
    with open(f4, "w", encoding="utf-8") as f:
        f.write(multi)
    check(K.run(f4, out_dir=OUT, log=lambda m: None)['route'].name == "长路由", "多条线默认取最长")
    r5 = K.run(f4, out_dir=OUT, line_index=0, log=lambda m: None)
    check(r5['route'].name == "短路由" and len(r5['poles']) == 7,
          "指定第 0 条 → %s / %d 杆" % (r5['route'].name, len(r5['poles'])))

    f6 = os.path.join(DEMO, "示例_只有点.kml")
    with open(f6, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>'
                '<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark>'
                '<name>点</name><Point><coordinates>103.79,25.49,0</coordinates></Point>'
                '</Placemark></Document></kml>')
    try:
        K.run(f6, out_dir=OUT, log=lambda m: None)
        check(False, "只有点的文件 未报错")
    except ValueError as e:
        check(True, "只有点的文件 正确提示：%s" % str(e).split("\n")[0])

    print("\n9) KMZ 内部 KML 结构：杆号、杆型配色、原线对照")
    import xml.etree.ElementTree as ET
    with zipfile.ZipFile(res['kml']) as zf:
        root = ET.fromstring(zf.read('doc.kml'))
    pms = [e for e in root.iter() if K._local(e.tag) == 'Placemark']
    names = [e.text for e in root.iter() if K._local(e.tag) == 'name']
    styles = {}
    for pm in pms:
        nm = None
        su = None
        for ch in pm:
            if K._local(ch.tag) == 'name':
                nm = ch.text
            elif K._local(ch.tag) == 'styleUrl':
                su = ch.text
        styles[nm] = su
    check(len(pms) == 22, "Placemark %d（21 杆 + 1 原线）" % len(pms))
    check("杆001" in names and "杆021" in names, "杆号 杆001…杆021")
    check(styles.get("杆013") == "#corner", "600m 处 杆013 用转角杆样式（%s）" % styles.get("杆013"))
    check(styles.get("杆002") == "#pole", "直线杆用 #pole")
    check(styles.get("杆001") == "#end", "首杆用终端杆样式 #end")
    half = [e for e in root.iter() if K._local(e.tag) == 'LineString']
    check(len(half) == 1, "保留原始线路 1 条")

    print("\n10) 自研 xlsx（无 openpyxl 也能打开）")
    from openpyxl import load_workbook
    wb = load_workbook(res['excel'])
    check(wb.sheetnames == ['汇总', '杆位表'], "工作表：%s" % wb.sheetnames)
    ws = wb['杆位表']
    head = [c.value for c in ws[1]]
    check(head[0] == '序号' and '经度(°)' in head and '杆型' in head and '型号' in head,
          "表头：%s" % head)
    check(ws.max_row == 22, "数据行 %d（1 表头 + 21 杆）" % ws.max_row)
    check(ws.freeze_panes == 'A2', "冻结首行 %s" % ws.freeze_panes)
    from openpyxl.utils import get_column_letter
    last_col = get_column_letter(len(head))
    check(ws.auto_filter.ref == 'A1:%s22' % last_col, "自动筛选 %s" % ws.auto_filter.ref)
    check('拉线(根)' in head and '转角方向' in head, "含拉线、转向列：%s" % head)
    ci = head.index('经度(°)') + 1
    from openpyxl.utils import get_column_letter
    lon_cell = ws['%s2' % get_column_letter(ci)]
    check(lon_cell.number_format == '0.00000000' and isinstance(lon_cell.value, float)
          and approx(lon_cell.value, 103.79, 1e-6),
          "经度列 8 位小数、数值型（%s / %s）" % (lon_cell.value, lon_cell.number_format))
    si = head.index('沿线路档距(m)') + 1
    check(ws['%s2' % get_column_letter(si)].number_format == '0.00', "档距列两位小数")
    check(ws['B2'].value == '杆001', "杆号写入正确：%s" % ws['B2'].value)
    wsum = wb['汇总']
    vals = [c.value for row in wsum.iter_rows(max_col=2) for c in row]
    check('电杆总数(根)' in vals and 21 in vals, "汇总含总数 21")
    check('拉线合计(根)' in vals, "汇总含拉线统计")
    guy_val = [vals[i + 1] for i, v in enumerate(vals) if v == '拉线合计(根)']
    check(guy_val and guy_val[0] >= 6, "拉线合计 %s（2 终端×2 + 1 转角×2 + 防风1组×2）" % guy_val)

    print("\n10.5) 拉线预估与转向")
    # 1km 折线：1 转角(55°) + 2 终端，其余 18 直线；直线每 10 根设一组防风(2根)
    check(res['guy_summary']['terminal_total'] == 4, "终端杆拉线 2×2=%d"
          % res['guy_summary']['terminal_total'])
    check(res['guy_summary']['corner_total'] == 2, "55°>30° 大转角拉线 %d 根"
          % res['guy_summary']['corner_total'])
    check(res['guy_summary']['wind_groups'] == 1, "18 直线杆 → 防风 %d 组"
          % res['guy_summary']['wind_groups'])
    check(res['guy_summary']['total'] == 8, "拉线合计 %d（4+2+2）" % res['guy_summary']['total'])
    cp = [p for p in res['poles'] if p['kind'] == '转角杆'][0]
    check(cp['turn_dir'] in ('左转', '右转'), "转角方向标注：%s" % cp['turn_dir'])
    check(os.path.isfile(res['note']), "设计说明已生成：%s" % os.path.basename(res['note']))
    with open(res['note'], encoding='utf-8-sig') as f:
        note_text = f.read()
    check('拉线合计' in note_text and '杆001' in note_text, "设计说明含拉线统计与杆位明细")

    print("\n11) 表格列可选 + CSV")
    res_c = K.run(f1, out_dir=OUT, spacing=60, prefix="移动", start_no=5, digits=4,
                  model="Φ150×10m", want_csv=True,
                  columns={'kind': False, 'span': False, 'chord': False, 'angle': False,
                           'note': True},
                  log=lambda m: None)
    head_c = [c.value for c in load_workbook(res_c['excel'])['杆位表'][1]]
    check('杆型' not in head_c and '转角(°)' not in head_c and '备注' in head_c,
          "取消杆型/档距/转角、加备注 → 表头 %s" % head_c)
    ws_c = load_workbook(res_c['excel'])['杆位表']
    check(ws_c['B2'].value == '移动0005', "杆号前缀+位数：%s" % ws_c['B2'].value)
    check(os.path.isfile(res_c['csv']), "CSV 已生成")

    print("\n12) 20km / 200 拐点 性能")
    legs = [(i * 7 % 360, 100.0) for i in range(200)]
    rl = K.Route("长线", build_path(lon0, lat0, legs))
    t0 = time.time()
    pl = K.plan_poles(rl, 30)
    cost = time.time() - t0
    spl = spans_of(pl)
    check(abs(rl.total - 20000) < 1.0, "总长 %.2f m" % rl.total)
    check(max(spl) <= 30 + 1e-6, "最大档距 %.3f m ≤ 30，耗时 %.3f s，共 %d 杆"
          % (max(spl), cost, len(pl)))
    straight_d = [K.geod_inverse(pl[i - 1]['lat'], pl[i - 1]['lon'],
                                 pl[i]['lat'], pl[i]['lon'])[0] for i in range(1, len(pl))]
    check(max(straight_d) <= 30.0001, "直线档距最大 %.4f m" % max(straight_d))

    print("\n13) v1.6 新增：防风分段重置 / 起编杆 / 转角杆汇总")
    seg = build_path(lon0, lat0, [(90, 450), (180, 150)])
    rseg = K.Route("分段防风", seg)
    pseg = K.plan_poles(rseg, 50)
    gseg = K.estimate_guy_wires(pseg)
    check(gseg['wind_groups'] == 0,
          "转角杆分段重置：转角前 8 + 转角后 2 直线杆 → 防风 %d 组（应 0，不跨锚固点累计）"
          % gseg['wind_groups'])

    poff = K.plan_poles(r2, 50, start_offset=25, corner_poles=False)
    check(poff[0]['kind'] == '起编杆',
          "起点偏移后首杆为「起编杆」而非直线杆（%s）" % poff[0]['kind'])
    check(poff[-1]['kind'].startswith('终端杆'),
          "末杆仍为终端杆（%s）" % poff[-1]['kind'])

    res_n16 = K.run(f1, out_dir=os.path.join(OUT, "v16note"), spacing=50,
                    log=lambda m: None)
    with open(res_n16['note'], encoding='utf-8-sig') as f:
        nt_v16 = f.read()
    check('转角杆汇总' in nt_v16 and '杆013' in nt_v16,
          "设计说明含「转角杆汇总」段并列出转角杆 杆013")

    print("\n" + "=" * 62)
    if FAIL:
        print("失败 %d 项：" % len(FAIL))
        for f in FAIL:
            print("  - " + f)
        return 1
    print("全部通过。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
