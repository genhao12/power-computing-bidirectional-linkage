# -*- coding: utf-8 -*-
"""生成《ERA5 风光数据下载说明》Word 文档。"""
import os

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

OUT = os.path.join("report", "ERA5风光数据下载说明.docx")

CN = "宋体"
CN_H = "微软雅黑"
EN = "Times New Roman"
MONO = "Consolas"
BLUE = RGBColor(0x1F, 0x3B, 0x63)
GRAY = RGBColor(0x59, 0x59, 0x59)


def set_run(run, size=None, bold=None, color=None, en=EN, cn=CN):
    run.font.name = en
    rpr = run._element.get_or_add_rPr()
    rfonts = rpr.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.append(rfonts)
    rfonts.set(qn("w:ascii"), en)
    rfonts.set(qn("w:hAnsi"), en)
    rfonts.set(qn("w:eastAsia"), cn)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if color is not None:
        run.font.color.rgb = color


def shade(paragraph_or_cell, fill):
    el = paragraph_or_cell._p if hasattr(paragraph_or_cell, "_p") else paragraph_or_cell._tc
    pr = el.get_or_add_pPr() if hasattr(el, "get_or_add_pPr") else el.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    pr.append(shd)


def H(doc, level, text):
    p = doc.add_paragraph(style="Heading %d" % level)
    r = p.add_run(text)
    set_run(r, size={1: 15, 2: 12.5, 3: 11}.get(level, 11), bold=True, color=BLUE, cn=CN_H)
    p.paragraph_format.space_before = Pt(12 if level == 1 else 8)
    p.paragraph_format.space_after = Pt(4)
    return p


def P(doc, parts, size=10.5, after=5, before=0, indent=None, align=None):
    p = doc.add_paragraph()
    if isinstance(parts, str):
        parts = [(parts, False)]
    for text, bold in parts:
        r = p.add_run(text)
        set_run(r, size=size, bold=bold)
    p.paragraph_format.space_after = Pt(after)
    p.paragraph_format.space_before = Pt(before)
    p.paragraph_format.line_spacing = 1.25
    if indent:
        p.paragraph_format.left_indent = Cm(indent)
    if align:
        p.alignment = align
    return p


def BULLET(doc, text, size=10.5):
    p = doc.add_paragraph(style="List Bullet")
    r = p.add_run(text)
    set_run(r, size=size)
    p.paragraph_format.space_after = Pt(2)
    p.paragraph_format.line_spacing = 1.2
    return p


def CODE(doc, text, size=8.5):
    for line in text.splitlines():
        p = doc.add_paragraph()
        r = p.add_run(line if line else " ")
        set_run(r, size=size, en=MONO, cn=CN)
        p.paragraph_format.space_after = Pt(0)
        p.paragraph_format.space_before = Pt(0)
        p.paragraph_format.left_indent = Cm(0.4)
        p.paragraph_format.line_spacing = 1.0
        shade(p, "F2F2F2")
    doc.add_paragraph().paragraph_format.space_after = Pt(2)


def TABLE(doc, headers, rows, widths=None, size=8.8):
    t = doc.add_table(rows=1, cols=len(headers))
    t.style = "Table Grid"
    t.alignment = WD_TABLE_ALIGNMENT.CENTER
    hdr = t.rows[0].cells
    for i, h in enumerate(headers):
        hdr[i].text = ""
        p = hdr[i].paragraphs[0]
        r = p.add_run(h)
        set_run(r, size=size, bold=True, cn=CN_H)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        shade(hdr[i], "D9E2F3")
    for row in rows:
        cells = t.add_row().cells
        for i, val in enumerate(row):
            cells[i].text = ""
            p = cells[i].paragraphs[0]
            r = p.add_run(str(val))
            set_run(r, size=size)
            p.paragraph_format.space_after = Pt(0)
    if widths:
        for row in t.rows:
            for i, w in enumerate(widths):
                row.cells[i].width = Cm(w)
    doc.add_paragraph().paragraph_format.space_after = Pt(2)
    return t


def CAPTION(doc, text):
    p = doc.add_paragraph()
    r = p.add_run(text)
    set_run(r, size=9, color=GRAY)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(8)
    return p


def add_page_number(section):
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER

    def _field_run(kind=None, text=None):
        run = footer.add_run()
        set_run(run, size=8.5, color=GRAY)
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
            run._r.append(el)
        elif text is not None:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = text
            run._r.append(el)
        return run

    _field_run("begin")
    _field_run(text=" PAGE ")
    _field_run("separate")
    footer.add_run("1").font.size = Pt(8.5)
    _field_run("end")


def build():
    doc = Document()
    sec = doc.sections[0]
    sec.page_height = Cm(29.7)
    sec.page_width = Cm(21.0)
    sec.top_margin = Cm(2.2)
    sec.bottom_margin = Cm(2.0)
    sec.left_margin = Cm(2.2)
    sec.right_margin = Cm(2.2)

    normal = doc.styles["Normal"]
    normal.font.name = EN
    normal.font.size = Pt(10.5)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), CN)

    for name in ("Heading 1", "Heading 2", "Heading 3"):
        st = doc.styles[name]
        st.font.name = EN
        st.font.color.rgb = BLUE
        st.element.rPr.rFonts.set(qn("w:eastAsia"), CN_H)

    # 页眉
    hp = sec.header.paragraphs[0]
    hp.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    hr = hp.add_run("ERA5 风光数据下载说明  |  绿电消纳的电力—算力双向联动项目")
    set_run(hr, size=8, color=GRAY)
    add_page_number(sec)

    # 封面标题
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    r = p.add_run("ERA5 风光数据下载说明")
    set_run(r, size=22, bold=True, color=BLUE, cn=CN_H)
    p.paragraph_format.space_before = Pt(18)
    p.paragraph_format.space_after = Pt(2)

    p = doc.add_paragraph()
    r = p.add_run("绿电消纳的电力—算力双向联动项目 · 数据获取与配置手册")
    set_run(r, size=11, color=GRAY, cn=CN_H)
    p.paragraph_format.space_after = Pt(14)

    TABLE(doc, ["项目", "内容"], [
        ["适用项目", "绿电消纳的电力—算力双向联动调控方法（S1 选题）"],
        ["文档版本", "v1.0"],
        ["编制日期", "2026-12-08"],
        ["当前状态", "密钥已配置；等待在 CDS 网页接受 ERA5 许可后即可下载"],
        ["关联文件", "code/era5_download.py、config/era5.yaml、docs/data_manifest.md"],
    ], widths=[3.2, 12.8])
    CAPTION(doc, "表 0  文档信息")

    # 1
    H(doc, 1, "1  目的与适用范围")
    P(doc, "本文件说明本项目为什么需要 ERA5、下载前要准备什么、密钥怎么配、许可是哪一步、下载命令怎么用、变量与单位怎么换算、遇到错误怎么排查。目标是：任何一位项目成员拿到本文件，都能独立完成 ERA5 的下载与初步处理。")
    P(doc, [("适用范围：", True), ("IEEE 14 节点机理算例的小时级风光输入、IEEE 118 节点扩展算例、以及后续区域电网算例。当前 14 节点主算例仍使用 RTS-GMLC 替代序列，ERA5 作为正式口径与扩展算例的来源。", False)])

    # 2
    H(doc, 1, "2  当前状态（截至 2026-12-08）")
    TABLE(doc, ["检查项", "结果", "说明"], [
        ["CDS 网络", "可达", "https://cds.climate.copernicus.eu/api 返回 202"],
        ["cdsapi", "已安装 0.7.7", "满足官方要求的 >= 0.7.7"],
        ["凭据文件", "已配置", "%USERPROFILE%\\.cdsapirc，url 为新版 /api"],
        ["ERA5 许可", "未接受", "请求返回 403 required licences not accepted"],
        ["测试请求", "被拒", "2024-01-01、2 m 气温、单点区域，用于验证链路"],
    ], widths=[3.0, 3.2, 9.8])
    CAPTION(doc, "表 1  下载前置条件检查")
    P(doc, [("结论：", True), ("账号、密钥、客户端、网络都没有问题；只差在网页上点一次“接受许可”。这是 CDS 的强制人工步骤，API 不能代签。", False)])

    # 3
    H(doc, 1, "3  为什么需要 ERA5")
    BULLET(doc, "原方案指定：14 节点小时级风光输入使用 Copernicus ERA5 再分析数据。")
    BULLET(doc, "现状替代：本机此前没有 CDS 凭据，首轮改用 RTS-GMLC 公开实时出力，并已在 docs/assumptions.md 逐项登记。RTS-GMLC 是美国网架数据，风光形状与中国场景无关，只能保证 A/B/C 配对比较不受影响。")
    BULLET(doc, "ERA5 的价值：全球 0.25° 网格、小时尺度，提供 100 m 风速分量、地表向下短波辐射、2 m 气温；可以指定中国任意区域，支撑 118 节点与区域算例的外部有效性。")
    BULLET(doc, "用途：生成风电/光伏容量因子，按任务窗口对齐，替换或对照 RTS-GMLC 序列。")

    # 4
    H(doc, 1, "4  前置条件")
    TABLE(doc, ["条件", "要求", "获取方式"], [
        ["CDS 账号", "免费注册", "https://cds.climate.copernicus.eu"],
        ["ERA5 许可", "在数据集页手动接受", "见第 6 节链接"],
        ["cdsapi", ">= 0.7.7", "pip install \"cdsapi>=0.7.7\"（本机已装 0.7.7）"],
        ["网络", "可访问 cds.climate.copernicus.eu", "本机实测可达"],
        ["存储", "约 100 MB–1 GB（视区域与年份）", "data/raw/era5/"],
    ], widths=[3.0, 5.6, 7.4])
    CAPTION(doc, "表 2  前置条件")

    # 5
    H(doc, 1, "5  配置 .cdsapirc")
    P(doc, "在用户目录新建文件 C:\\Users\\<用户名>\\.cdsapirc，写入两行：")
    CODE(doc, "url: https://cds.climate.copernicus.eu/api\nkey: <PERSONAL-ACCESS-TOKEN>")
    P(doc, [("注意：", True), ("新版 CDS 的 key 是个人访问令牌（Personal Access Token），不再是旧版的 UID:APIKEY；旧地址 /api/v2 已停用，会返回 404。", False)])
    P(doc, [("安全：", True), ("该文件是个人凭据，不要提交到代码仓库、不要截图外传；如已泄露，请在 CDS 个人页面刷新 token 后更新本文件。", False)])
    P(doc, "配置完成后可先自检：")
    CODE(doc, "& \"D:\\Anaconda\\python.exe\" code\\era5_download.py --check")
    P(doc, "正常输出应显示 url 与掩码后的 key，例如 key=fde713...3c16。")

    # 6
    H(doc, 1, "6  接受许可（关键步骤）")
    P(doc, "登录 CDS 后打开下面的链接：")
    P(doc, "https://cds.climate.copernicus.eu/datasets/reanalysis-era5-single-levels?tab=download#manage-licences", size=9.5, indent=0.4)
    P(doc, "在页面底部的 “Terms of use / Licences” 区域，接受 ERA5 数据集许可；部分账号还会要求接受 Copernicus 产品许可，两个都点 Accept。")
    P(doc, [("生效时间：", True), ("通常几分钟内；若仍返回 403，等待 5–10 分钟后重试，或退出重新登录。", False)])
    P(doc, [("说明：", True), ("这一步必须在网页完成，API 无法代签；脚本遇到 403 时会自动打印该链接。", False)])

    # 7
    H(doc, 1, "7  下载工具与命令")
    H(doc, 2, "7.1  文件")
    TABLE(doc, ["文件", "作用"], [
        ["code/era5_download.py", "下载脚本：检查凭据、打印请求、测试、按月/全年下载"],
        ["config/era5.yaml", "默认区域、年份、变量、输出目录"],
        ["data/raw/era5/", "NetCDF 输出目录"],
    ], widths=[5.0, 11.0])
    CAPTION(doc, "表 3  相关文件")

    H(doc, 2, "7.2  命令与参数")
    CODE(doc,
         "cd \"R:\\绿电消纳的电力-算力双向联动调控方法\"\n"
         "& \"D:\\Anaconda\\python.exe\" code\\era5_download.py --check\n"
         "& \"D:\\Anaconda\\python.exe\" code\\era5_download.py --dry-run --test\n"
         "& \"D:\\Anaconda\\python.exe\" code\\era5_download.py --test\n"
         "& \"D:\\Anaconda\\python.exe\" code\\era5_download.py --year 2024\n"
         "& \"D:\\Anaconda\\python.exe\" code\\era5_download.py --year 2024 --month 3\n"
         "& \"D:\\Anaconda\\python.exe\" code\\era5_download.py --area 43,116,41,118")
    TABLE(doc, ["参数", "作用", "说明"], [
        ["--check", "只检查凭据与配置", "不发请求"],
        ["--dry-run", "只打印请求", "与 --test 或 --year 组合"],
        ["--test", "1 天、4 变量", "用于验证许可是否生效"],
        ["--year", "按年下载，按月循环", "默认取 config 中的年份"],
        ["--month", "只下某个月", "与 --year 组合"],
        ["--area", "覆盖区域 N,W,S,E", "不填则用 config/era5.yaml"],
        ["--outdir", "覆盖输出目录", "默认 data/raw/era5"],
    ], widths=[2.6, 5.4, 8.0])
    CAPTION(doc, "表 4  脚本参数")
    P(doc, "脚本会跳过已存在且非空的月份文件，可安全重复运行；遇到 403 会打印第 6 节的许可链接并退出。")

    # 8
    H(doc, 1, "8  请求参数与变量口径")
    H(doc, 2, "8.1  数据集")
    P(doc, [("数据集短名：", True), ("reanalysis-era5-single-levels（ERA5 单层再分析，小时尺度，0.25°）。", False)])
    H(doc, 2, "8.2  变量")
    TABLE(doc, ["变量名", "含义", "单位", "换算/用途"], [
        ["100m_u_component_of_wind", "100 m 纬向风速", "m/s", "风速 = sqrt(u²+v²)"],
        ["100m_v_component_of_wind", "100 m 经向风速", "m/s", "同上"],
        ["surface_solar_radiation_downwards", "地表向下短波辐射（ssrd）", "J/m²（小时累积）", "W/m² = ssrd / 3600"],
        ["2m_temperature", "2 m 气温", "K", "℃ = K − 273.15"],
    ], widths=[6.2, 4.2, 2.6, 3.0])
    CAPTION(doc, "表 5  变量与单位")

    H(doc, 2, "8.3  区域与时间")
    BULLET(doc, "区域格式：area = [N, W, S, E]，单位为度。默认取张北附近 [42, 114, 40, 116]，仅为示例；做论文算例时应按实际研究区域修改，并在文中说明“算例位于某区域”。")
    BULLET(doc, "时间：ERA5 为 UTC；项目窗口为 CST（UTC+8），对齐时整体 +8 小时。")
    BULLET(doc, "累积量：ssrd 为小时累积，数值对应前一个小时；做容量因子时按小时平均处理即可，跨小时对齐需注意移一位。")
    BULLET(doc, "窗口：项目任务窗口从当地 12:00 起算 24 小时，风光序列按同一当地时刻对齐，与现有 RTS-GMLC 处理保持一致。")

    H(doc, 2, "8.4  请求示例")
    CODE(doc,
         "request = {\n"
         "  \"product_type\": [\"reanalysis\"],\n"
         "  \"variable\": [\"100m_u_component_of_wind\",\n"
         "                \"100m_v_component_of_wind\",\n"
         "                \"surface_solar_radiation_downwards\",\n"
         "                \"2m_temperature\"],\n"
         "  \"year\": [\"2024\"], \"month\": [\"01\"],\n"
         "  \"day\": [\"01\", ...], \"time\": [\"00:00\", ...],\n"
         "  \"area\": [42.0, 114.0, 40.0, 116.0],\n"
         "  \"data_format\": \"netcdf\",\n"
         "  \"download_format\": \"unarchived\",\n"
         "}")

    # 9
    H(doc, 1, "9  输出与文件组织")
    P(doc, "输出命名规则：")
    CODE(doc, "data/raw/era5/era5_<YYYYMM>_<N>_<W>_<S>_<E>.nc")
    P(doc, "例如 2024 年 1 月、张北区域：data/raw/era5/era5_202401_42_114_40_116.nc。")
    P(doc, "下载完成后建议：① 计算 SHA256 并写入 data/manifest.json；② 在 docs/data_manifest.md 把 era5_cds 的状态从 blocked 改为 ok；③ 在 docs/assumptions.md 记录区域、年份与替代关系。")

    # 10
    H(doc, 1, "10  数据量、时间与存储")
    TABLE(doc, ["区域范围", "单月（4 变量）", "全年", "说明"], [
        ["2°×2°（约 9×9 格点）", "1–3 MB", "20–40 MB", "机理算例足够"],
        ["5°×5°（约 21×21 格点）", "5–10 MB", "60–120 MB", "省级区域"],
        ["10°×10°（约 41×41 格点）", "20–30 MB", "0.2–0.3 GB", "大区/多省"],
    ], widths=[5.0, 4.0, 3.5, 3.5])
    CAPTION(doc, "表 6  数据量估算")
    P(doc, "CDS 是排队制：单个请求几分钟到几十分钟不等；全年 12 个月请求，通常 1–3 小时完成。建议先 --test 验证，再按月分批下载，失败可单独重跑。")

    # 11
    H(doc, 1, "11  常见错误与排查")
    TABLE(doc, ["现象", "原因", "处理"], [
        ["403 required licences not accepted", "未接受 ERA5 许可", "按第 6 节在网页接受后重试"],
        ["401 Unauthorized", "key 错误或过期", "检查 .cdsapirc；必要时刷新 token"],
        ["404 /api/v2", "用了旧版地址", "改为 https://cds.climate.copernicus.eu/api"],
        ["请求长时间排队", "CDS 服务保护/排队", "等待；拆小请求；避开高峰"],
        ["download_format 报错", "客户端/接口不支持该字段", "删掉 download_format 后重试"],
        ["NetCDF 打不开", "文件未下完或格式异常", "删除重下；检查文件大小"],
    ], widths=[6.0, 5.0, 5.0])
    CAPTION(doc, "表 7  常见错误")

    # 12
    H(doc, 1, "12  下载后处理：NetCDF 到小时容量因子")
    H(doc, 2, "12.1  风电")
    P(doc, "由 100 m 风速分量计算风速，再按功率曲线转容量因子：")
    CODE(doc,
         "ws = sqrt(u100**2 + v100**2)          # m/s\n"
         "cf = 0                    if ws < 3\n"
         "cf = ((ws - 3) / (12 - 3))**3   if 3 <= ws < 12\n"
         "cf = 1                    if ws >= 12")
    P(doc, "参数（切入 3 m/s、额定 12 m/s、立方段）需在论文中登记；若用厂商功率曲线，替换上式即可。")

    H(doc, 2, "12.2  光伏")
    CODE(doc,
         "G  = ssrd / 3600.0        # J/m2 -> W/m2\n"
         "cf = clip(G / 1000.0, 0, 1)   # 以 1000 W/m2 为额定")
    P(doc, "如需温度修正，可用 2 m 气温做简单降额：cf *= (1 - 0.004 * (T - 25))，系数需登记。")

    H(doc, 2, "12.3  时间对齐与归一化")
    BULLET(doc, "UTC → CST：时间戳 +8 小时。")
    BULLET(doc, "取项目窗口：当地 12:00 起 24 小时；与任务释放/截止时隙一一对应。")
    BULLET(doc, "与 RTS-GMLC 对照时，两边都归一化为容量因子（除以各自最大值或额定值），保证同一口径。")

    H(doc, 2, "12.4  处理脚本框架")
    CODE(doc,
         "import xarray as xr\n"
         "ds = xr.open_dataset(path)\n"
         "u  = ds[\"u100\"].squeeze(); v = ds[\"v100\"].squeeze()\n"
         "ws = (u**2 + v**2) ** 0.5\n"
         "ssrd = ds[\"ssrd\"].squeeze()\n"
         "# 取区域平均 -> 逐小时序列 -> 按 12:00 起 24h 切窗\n"
         "# 输出 data/processed/era5_profile_<area>_<date>.csv\n"
         "# 列：hour, wind_cf, pv_cf")

    # 13
    H(doc, 1, "13  许可证与引用")
    P(doc, "ERA5 数据由 Copernicus Climate Change Service（C3S）提供，适用 Copernicus Licence。发表时需注明数据来源，建议引用：")
    BULLET(doc, "Hersbach H, Bell B, Berrisford P, et al. The ERA5 global reanalysis[J]. Quarterly Journal of the Royal Meteorological Society, 2020, 146(730): 1999-2049. DOI: 10.1002/qj.3803.")
    BULLET(doc, "Copernicus Climate Change Service (C3S). ERA5: Fifth generation of ECMWF atmospheric reanalyses of the global climate[DS]. Copernicus Climate Data Store, 2017. DOI: 10.24381/cds.adbb2d47.")
    P(doc, "致谢措辞示例：“Generated using Copernicus Climate Change Service information 2026. Neither the European Commission nor ECMWF is responsible for any use that may be made of the Copernicus information or data it contains.”")

    # 14
    H(doc, 1, "14  复现清单")
    for item in [
        "CDS 账号已注册并登录",
        "已接受 ERA5 许可（两个都接受）",
        "%USERPROFILE%\\.cdsapirc 已写入 url 与 token",
        "code/era5_download.py --check 通过",
        "--dry-run --test 请求参数正确",
        "--test 下载成功（文件非空）",
        "--year 2024 全部月份完成",
        "NetCDF 已转成小时容量因子 CSV",
        "与 RTS-GMLC 做了形状对照并记录差异",
        "data/manifest.json 与 docs/assumptions.md 已更新",
    ]:
        P(doc, [("□  ", False), (item, False)], size=10)

    # 附录
    doc.add_page_break()
    H(doc, 1, "附录 A  完整请求与返回示例")
    CODE(doc,
         "import cdsapi\n"
         "c = cdsapi.Client()\n"
         "c.retrieve(\n"
         "  \"reanalysis-era5-single-levels\",\n"
         "  {\"product_type\": [\"reanalysis\"],\n"
         "   \"variable\": [\"100m_u_component_of_wind\",\n"
         "                \"100m_v_component_of_wind\",\n"
         "                \"surface_solar_radiation_downwards\",\n"
         "                \"2m_temperature\"],\n"
         "   \"year\": [\"2024\"], \"month\": [\"01\"],\n"
         "   \"day\": [\"01\"], \"time\": [\"00:00\"],\n"
         "   \"area\": [42.0, 114.0, 40.0, 116.0],\n"
         "   \"data_format\": \"netcdf\"},\n"
         "  \"era5_test.nc\")")
    P(doc, "正常返回会依次打印 request submitted、queued、running、successful，并在目标路径生成 NetCDF 文件。")

    H(doc, 1, "附录 B  文件清单")
    TABLE(doc, ["路径", "类型", "说明"], [
        ["code/era5_download.py", "脚本", "下载入口"],
        ["config/era5.yaml", "配置", "区域/年份/变量"],
        ["data/raw/era5/", "目录", "NetCDF 输出"],
        ["data/processed/", "目录", "容量因子 CSV 输出"],
        ["docs/data_manifest.md", "文档", "数据来源与许可证登记"],
        ["docs/assumptions.md", "文档", "替代口径与假设登记"],
    ], widths=[5.5, 2.5, 8.0])
    CAPTION(doc, "表 8  文件清单")

    doc.core_properties.title = "ERA5 风光数据下载说明"
    doc.core_properties.subject = "绿电消纳的电力—算力双向联动项目"
    doc.core_properties.author = "项目组"
    doc.save(OUT)
    print("saved", OUT, os.path.getsize(OUT), "bytes")


if __name__ == "__main__":
    build()
