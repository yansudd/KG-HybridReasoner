"""Build the course paper from the provided template and generated artifacts."""
from __future__ import annotations

import copy
import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_ALIGN_VERTICAL, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from docx.text.paragraph import Paragraph

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = ROOT / "paper" / "template.docx"
FIG = ROOT / "paper" / "figures"
OUT = ROOT / "paper" / "202425220720_吴佑权_面向知识图谱多跳推理的混合路径搜索框架.docx"

GITHUB = "https://github.com/yansudd/KG-HybridReasoner"
BLUE = RGBColor(0x00, 0x00, 0xFF)
INK = RGBColor(0x10, 0x26, 0x3D)
MUTED = RGBColor(0x5F, 0x74, 0x88)


# ----------------------------------------------------------------------
# Low-level style helpers
# ----------------------------------------------------------------------
def set_east_asia(run_or_style, name: str) -> None:
    element = run_or_style._element
    if element.rPr is None:
        element.get_or_add_rPr()
    rpr = element.rPr
    rfonts = rpr.rFonts
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        rpr.insert(0, rfonts)
    rfonts.set(qn("w:eastAsia"), name)


def set_run_font(run, east_asia="宋体", latin="Times New Roman", size=12, bold=False, color=None):
    run.font.name = latin
    set_east_asia(run, east_asia)
    run.font.size = Pt(size)
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color


def clear_runs(paragraph) -> None:
    for run in list(paragraph.runs):
        run._element.getparent().remove(run._element)


def add_run_to(paragraph, text, east_asia="宋体", latin="Times New Roman", size=12, bold=False, underline=False, color=None):
    run = paragraph.add_run(text)
    set_run_font(run, east_asia=east_asia, latin=latin, size=size, bold=bold, color=color)
    run.font.underline = underline
    return run


def set_cover_field(paragraph, label: str, value: str, value_size: float = 15.0, label_size: float = 15.0) -> None:
    clear_runs(paragraph)
    add_run_to(paragraph, label, size=label_size, bold=True)
    add_run_to(paragraph, value, size=value_size, bold=True, underline=True)
    paragraph.paragraph_format.line_spacing = Pt(29)


def add_body(text: str, first_indent: bool = True, space_after: float = 0.0):
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paragraph.paragraph_format.line_spacing = 1.5
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(space_after)
    if first_indent:
        paragraph.paragraph_format.first_line_indent = Pt(24)
    add_run_to(paragraph, text, size=12)
    return paragraph


def add_h1(text: str):
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(14)
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.paragraph_format.keep_with_next = True
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    add_run_to(paragraph, text, east_asia="黑体", latin="Times New Roman", size=14, bold=True, color=INK)
    return paragraph


def add_h2(text: str):
    paragraph = doc.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(9)
    paragraph.paragraph_format.space_after = Pt(3)
    paragraph.paragraph_format.keep_with_next = True
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    add_run_to(paragraph, text, east_asia="黑体", latin="Times New Roman", size=12, bold=True, color=INK)
    return paragraph


def add_caption(text: str):
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(3)
    paragraph.paragraph_format.space_after = Pt(7)
    paragraph.paragraph_format.keep_with_next = False
    add_run_to(paragraph, text, size=10.5)
    return paragraph


def add_figure(path: Path, width_cm: float, caption: str):
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    paragraph.paragraph_format.space_before = Pt(7)
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.keep_with_next = True
    run = paragraph.add_run()
    run.add_picture(str(path), width=Cm(width_cm))
    add_caption(caption)


def set_cell_text(cell, text: str, bold: bool = False, size: float = 9.5, align=WD_ALIGN_PARAGRAPH.CENTER):
    cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
    paragraph = cell.paragraphs[0]
    paragraph.alignment = align
    paragraph.paragraph_format.space_before = Pt(2)
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.line_spacing = 1.0
    for run in list(paragraph.runs):
        run._element.getparent().remove(run._element)
    add_run_to(paragraph, text, size=size, bold=bold)


def set_cell_shading(cell, fill: str):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill)
    tc_pr.append(shd)


def set_table_borders(table):
    tbl_pr = table._tbl.tblPr
    existing = tbl_pr.find(qn("w:tblBorders"))
    if existing is not None:
        tbl_pr.remove(existing)
    borders = OxmlElement("w:tblBorders")
    for edge, value in (("top", "12"), ("bottom", "12")):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "single")
        el.set(qn("w:sz"), value)
        el.set(qn("w:space"), "0")
        el.set(qn("w:color"), "333333")
        borders.append(el)
    for edge in ("left", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        borders.append(el)
    tbl_pr.append(borders)


def set_header_bottom_border(cell):
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_borders = tc_pr.find(qn("w:tcBorders"))
    if tc_borders is None:
        tc_borders = OxmlElement("w:tcBorders")
        tc_pr.append(tc_borders)
    bottom = OxmlElement("w:bottom")
    bottom.set(qn("w:val"), "single")
    bottom.set(qn("w:sz"), "8")
    bottom.set(qn("w:space"), "0")
    bottom.set(qn("w:color"), "333333")
    tc_borders.append(bottom)


def add_table(caption: str, headers: list[str], rows: list[list[str]], widths: list[float], font_size: float = 9.5, ours_row: int | None = None):
    caption_paragraph = add_caption(caption)
    caption_paragraph.paragraph_format.keep_with_next = True
    table = doc.add_table(rows=1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_table_borders(table)
    for idx, header in enumerate(headers):
        cell = table.rows[0].cells[idx]
        cell.width = Cm(widths[idx])
        set_cell_text(cell, header, bold=True, size=font_size)
        set_cell_shading(cell, "EDF7F5")
        set_header_bottom_border(cell)
    for row_idx, row in enumerate(rows):
        cells = table.add_row().cells
        for idx, value in enumerate(row):
            cells[idx].width = Cm(widths[idx])
            is_ours = ours_row is not None and row_idx == ours_row
            set_cell_text(cells[idx], value, bold=is_ours, size=font_size)
            if is_ours:
                set_cell_shading(cells[idx], "F2FBF9")
    # Avoid rows splitting across pages and keep the whole small table together.
    for row in table.rows:
        tr_pr = row._tr.get_or_add_trPr()
        cant_split = OxmlElement("w:cantSplit")
        tr_pr.append(cant_split)
    for row in table.rows[:-1]:
        for cell in row.cells:
            for paragraph in cell.paragraphs:
                paragraph.paragraph_format.keep_with_next = True
    doc.add_paragraph().paragraph_format.space_after = Pt(0)


# ----------------------------------------------------------------------
# Template cover
# ----------------------------------------------------------------------
doc = Document(TEMPLATE)
section = doc.sections[0]

doc.styles["Normal"].font.name = "Times New Roman"
doc.styles["Normal"].font.size = Pt(12)
set_east_asia(doc.styles["Normal"], "宋体")

paragraphs = list(doc.paragraphs)
p1, p3, p4 = paragraphs[1], paragraphs[3], paragraphs[4]
p8, p9, p10, p11, p12, p13, p14, p15 = paragraphs[8:16]

# The template has three empty spacer paragraphs between the subtitle and the
# fields.  One is enough after adding the class line.
for spacer in (paragraphs[5], paragraphs[6]):
    spacer._element.getparent().remove(spacer._element)

# Cover title and subtitle
clear_runs(p3)
p3.alignment = WD_ALIGN_PARAGRAPH.CENTER
add_run_to(
    p3,
    "面向知识图谱多跳推理的混合路径搜索框架",
    east_asia="黑体",
    size=20,
    bold=True,
    color=BLUE,
)
clear_runs(p4)
p4.alignment = WD_ALIGN_PARAGRAPH.CENTER
add_run_to(
    p4,
    "——A*/MCTS、遗传算法优化与大模型语义引导",
    east_asia="黑体",
    size=14,
    bold=True,
    color=BLUE,
)

# Cover fields
set_cover_field(p8, "学    院：", "数学与信息学院（软件学院）")
set_cover_field(p9, "专    业：", "软件工程")
set_cover_field(p10, "姓    名：", "吴佑权")
set_cover_field(p11, "学    号：", "202425220720")
set_cover_field(p12, "指导教师：", "王美华    职称    副教授")
set_cover_field(p13, "GitHub网址：", GITHUB, value_size=11.5)
set_cover_field(p14, "拟投期刊：", "无（课程论文）")
set_cover_field(p15, "提交日期：", "2026 年 12 月 26 日")

# Add the class line after the major line.
class_xml = copy.deepcopy(p9._p)
p9._p.addnext(class_xml)
class_para = Paragraph(class_xml, p9._parent)
set_cover_field(class_para, "班    级：", "软件工程7班")

# Remove the old note and sample body after the cover.
date_para = p15
all_paragraphs = list(doc.paragraphs)
date_index = next(
    idx for idx, paragraph in enumerate(all_paragraphs)
    if paragraph._p is date_para._p
)
for paragraph in list(doc.paragraphs[date_index + 1:]):
    paragraph._element.getparent().remove(paragraph._element)

# ----------------------------------------------------------------------
# Page numbers: cover is page 0 and hidden; body starts at 1.
# ----------------------------------------------------------------------
section.different_first_page_header_footer = True
footer = section.footer
footer_paragraph = footer.paragraphs[0]
footer_paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
footer_run = footer_paragraph.add_run()
footer_run.font.size = Pt(9)
field_begin = OxmlElement("w:fldChar")
field_begin.set(qn("w:fldCharType"), "begin")
instr = OxmlElement("w:instrText")
instr.set(qn("xml:space"), "preserve")
instr.text = " PAGE "
field_separate = OxmlElement("w:fldChar")
field_separate.set(qn("w:fldCharType"), "separate")
text = OxmlElement("w:t")
text.text = "1"
field_end = OxmlElement("w:fldChar")
field_end.set(qn("w:fldCharType"), "end")
footer_run._r.extend([field_begin, instr, field_separate, text, field_end])

for existing in section._sectPr.findall(qn("w:pgNumType")):
    section._sectPr.remove(existing)
pg_num_type = OxmlElement("w:pgNumType")
pg_num_type.set(qn("w:start"), "0")
section._sectPr.append(pg_num_type)

# The template's 15.6pt Asian document grid makes a 12pt / 1.5-spaced body
# nearly double-spaced.  Removing the grid restores normal 1.5x line height.
for grid in section._sectPr.findall(qn("w:docGrid")):
    section._sectPr.remove(grid)

# ----------------------------------------------------------------------
# Title block
# ----------------------------------------------------------------------
title = doc.add_paragraph()
title.alignment = WD_ALIGN_PARAGRAPH.CENTER
title.paragraph_format.page_break_before = True
title.paragraph_format.space_before = Pt(6)
title.paragraph_format.space_after = Pt(4)
title.paragraph_format.keep_with_next = True
add_run_to(title, "面向知识图谱多跳推理的混合路径搜索框架", east_asia="黑体", size=18, bold=True, color=INK)

subtitle = doc.add_paragraph()
subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
subtitle.paragraph_format.space_after = Pt(10)
add_run_to(subtitle, "——A*/MCTS、遗传算法优化与大模型语义引导", east_asia="黑体", size=11, bold=False, color=MUTED)

author = doc.add_paragraph()
author.alignment = WD_ALIGN_PARAGRAPH.CENTER
author.paragraph_format.space_after = Pt(2)
add_run_to(author, "吴佑权", size=12, bold=True)

affiliation = doc.add_paragraph()
affiliation.alignment = WD_ALIGN_PARAGRAPH.CENTER
affiliation.paragraph_format.space_after = Pt(12)
add_run_to(affiliation, "（华南农业大学 数学与信息学院（软件学院），广东 广州 510642）", size=9.5, color=MUTED)

abstract_label = doc.add_paragraph()
abstract_label.paragraph_format.space_before = Pt(4)
abstract_label.paragraph_format.space_after = Pt(2)
abstract_label.paragraph_format.keep_with_next = True
add_run_to(abstract_label, "摘  要", east_asia="黑体", size=12, bold=True)

abstract = doc.add_paragraph()
abstract.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
abstract.paragraph_format.line_spacing = 1.35
abstract.paragraph_format.space_after = Pt(4)
add_run_to(
    abstract,
    "针对知识图谱多跳推理中的路径组合爆炸、语义线索歧义和大模型生成缺少证据约束的问题，本文设计并实现了一个面向 MetaQA 电影知识图谱的混合路径搜索框架。该框架以 54 条关系路径模式为假设空间，首先通过目标类型—桥接角色解析和少样本对比检索获得路径先验，再用 A* 风格前缀搜索与 MCTS 双通道寻找候选路径，并通过遗传算法在开发集上校准检索、目标、桥接和方向四类特征的权重。所有答案都必须经过知识图谱执行验证并回溯三元组证据链；在证据不足、主题实体缺失或单跳目标类型不匹配时，系统主动拒答。在每跳 500 条官方测试题上，完整方法在 1/2/3-hop 上分别取得 94.4%/100.0%/100.0% 的 Exact Match 和 98.1%/100.0%/100.0% 的 F1；A* 在保持准确率的同时，将每题的 KG 路径验证次数较 BFS 分别减少 55.0%、67.9% 和 74.9%。在模板留出子集上，三档 EM 分别为 94.0%、99.8% 和 100.0%。系统还实现了可插拔大模型语义接口，并在 200 条 2/3-hop 问题上对 Qwen2.5-1.5B-Instruct 的语义计划进行了对照评估。项目代码与一键演示脚本见 GitHub。",
    size=10.5,
)

keywords = doc.add_paragraph()
keywords.paragraph_format.space_before = Pt(2)
keywords.paragraph_format.space_after = Pt(10)
add_run_to(keywords, "关键字：", size=10.5, bold=True)
add_run_to(keywords, "知识图谱问答；多跳推理；A* 搜索；蒙特卡洛树搜索；遗传算法；检索增强；大语言模型", size=10.5)

# ----------------------------------------------------------------------
# Body
# ----------------------------------------------------------------------
add_h1("一、背景与目标")
add_h2("1.1 研究背景")
add_body(
    "知识图谱以“头实体—关系—尾实体”三元组组织事实，为问答系统提供了显式、可验证的结构化知识[1]。与单跳查询不同，多跳问题往往需要组合多个关系，例如先通过电影找到导演，再通过导演找到其执导的其他电影。MetaQA 将这类问题划分为 1-hop、2-hop 和 3-hop，并提供了约 43,234 个实体、134,741 条三元组的电影知识库[2]。该基准已成为知识图谱问答中检验多跳推理能力的常用数据之一。"
)
add_body(
    "现有研究大致沿三条路线展开。其一是语义解析与符号推理，将自然语言映射为可执行的关系路径；其二是以 EmbedKGQA[3] 和 QA-GNN[4] 为代表的嵌入或图神经网络方法，通过向量空间中的多跳传播提高召回；其三是检索增强与大模型推理，如 RAG[10]、Think-on-Graph[11] 以及 ReAct[15]。前两类方法通常需要训练模型，路径决策过程不够透明；后一类方法灵活，但大模型可能生成知识图谱中不存在的实体或关系，需要额外的证据约束。"
)
add_body(
    "本文关注的问题不是“让模型记住更多事实”，而是：在给定一个中等规模电影知识图谱和少量路径模板的前提下，如何以较低成本选出可执行的关系路径，并让每一步都有据可查。由于 MetaQA 的问法由模板生成，单靠一个语言模型或单靠一个检索器都不足以同时保证语义消歧、搜索效率和证据完整性。因此，本文尝试把符号规则、对比检索、经典启发式搜索、遗传算法和大模型语义接口放进同一条流水线，并在受控实验中比较各部分的实际作用。"
)

add_h2("1.2 问题定义")
add_body(
    "设知识图谱 G=(V,R,E)，其中 E 由三元组 (s,r,o) 组成，s,o∈V，r∈R。一个带符号动作 a∈{+r,-r} 表示沿关系 r 的正向或逆向移动；一条 h 跳路径 p=(a1,…,ah) 从主题实体 e 出发，按顺序执行动作后得到答案集合 A_G(e,p)。按照 MetaQA 数据生成约定，执行过程中每一步都要从当前前沿中移除起点实体 e，以避免“经过自己”产生平凡答案。问题的目标是：给定问题 q、实体 e 和跳数 h，在候选路径集合 P 中选择 p，使 A_G(e,p) 与标准答案集合一致，并输出可执行的证据链。本文使用集合级 Exact Match（EM）和微平均 F1 评价答案集合；前者要求预测集合与标准集合完全相同，后者允许部分重叠。"
)
add_body(
    "对于 MetaQA 电影知识库，本文整理出 54 条路径模式：1-hop 18 条、2-hop 21 条、3-hop 15 条。它们覆盖了电影到演员、导演、编剧、年份、类型、语言、标签、评分和票数的正向关系，以及演员、导演、编剧回到电影的反向关系。候选路径库既承担“关系先验”的作用，也为证据回溯提供明确的动作序列。在线 Demo 支持自动判断跳数；主实验使用数据集给定的跳数，以便隔离路径选择本身的影响。"
)

add_h2("1.3 研究目标与贡献")
add_body(
    "本文的目标是完成一个可复现、可演示、可解释的混合推理系统，而不是追求一个脱离数据条件的通用问答模型。具体贡献包括四点。"
)
add_body(
    "（1）实现一个面向 MetaQA 的多跳推理系统。系统包含关系路径库、语义解析、少样本检索、A*/MCTS 搜索、遗传算法权重学习、知识图谱验证和拒答机制，所有答案都附带可执行证据链。项目仅依赖 Python 标准库即可运行，并提供浏览器前端和一键启动脚本。"
)
add_body(
    "（2）把“语义引导”实现为可插拔组件。确定性解析器根据问题中的目标类型和桥接角色生成特征；同时实现 OpenAI 兼容接口与本地 llama.cpp 适配器，使大模型能够输出 BRIDGE/TARGET 语义计划，并在 200 条问题上进行对照评估。"
)
add_body(
    "（3）对 A*、MCTS、BFS 以及若干消融配置进行受控比较，并报告 KG 路径验证次数、时延、模板留出和拒答率，避免只报告单一准确率。"
)
add_body(
    "（4）给出一个可录制的一分钟演示：打开本地页面、选择 3-hop 问题、运行推理、查看证据链、对比搜索策略并查看实验看板。"
)

add_h1("二、相关技术与工具准备")
add_h2("2.1 知识图谱与 MetaQA 数据集")
add_body(
    "MetaQA 的电影知识库包含 43,234 个实体和 134,741 条三元组，关系共 9 种。官方测试集在 1/2/3-hop 上分别有 9,947、14,872 和 14,274 条问题[2]。本文从官方训练集构造少样本路径原型：对每条路径最多选择 5 个不同的问句模板，每个模板最多取 20 条示例，共得到 4,934 条训练示例与 250 个去重后的模板原型。训练时没有使用测试集答案；开发集用于遗传算法调参，测试集只用于最终报告。"
)
add_table(
    "表 1  数据集与实验资源统计",
    ["项目", "数值"],
    [
        ["知识图谱实体", "43,234"],
        ["三元组", "134,741"],
        ["关系 / 路径模式", "9 / 54（1-hop 18，2-hop 21，3-hop 15）"],
        ["官方测试题（1/2/3-hop）", "9,947 / 14,872 / 14,274"],
        ["少样本模板原型", "250（每条路径最多 5 个）"],
        ["少样本示例", "4,934（每个模板最多 20 条）"],
    ],
    [5.4, 8.8],
    font_size=10.0,
)

add_h2("2.2 路径模式与答案语义")
add_body(
    "MetaQA 的 2-hop 和 3-hop 问题由有限的关系组合生成。以“电影→演员→电影”为例，问题询问与给定电影共享演员的其他电影，对应路径为 +starred_actors 再 -starred_actors；以“电影→演员→电影→导演”为例，路径为 +starred_actors→-starred_actors→+directed_by。本文把这种可枚举的关系序列称为路径模式，把在知识图谱上执行模式得到的所有实体称为答案集合。"
)
add_body(
    "MetaQA 的生成器在每一步都会排除起点实体，因此“同一导演的其他作品”“同一演员的其他作品”不会把原电影本身计入答案。本文在实现中显式保持这一语义：每次扩展前沿后都执行 nxt.discard(e)。这一细节看似琐碎，却直接影响 2-hop 和 3-hop 的答案集合是否与标准答案一致。"
)
add_body(
    "54 条模式并非任意枚举，而是依据 MetaQA 的关系模式与问题类型整理得到：1-hop 问题只涉及单个关系；2-hop 问题从一个实体出发，经过“人”或“电影”的中转得到另一实体或属性；3-hop 问题从电影出发，经过一个“桥接角色”和一次回到电影，再落到导演、编剧、年份、类型或语言等目标。该模式库使搜索空间从原始实体路径的指数级组合收缩为 54 个可验证的关系模式。"
)

add_h2("2.3 搜索、检索与进化技术")
add_body(
    "A* 搜索以 f=g+h 的优先队列在状态空间中寻找低代价目标[6]。本文不直接搜索实体图，而是在关系路径前缀组成的 trie 上搜索：每个节点代表一个路径前缀，叶节点对应完整模式，启发值 h 为其子树内最大的语义得分，展开后只对高价值叶节点执行知识图谱验证。MCTS 通过选择、扩展、模拟和回传在假设空间中进行探索[7]，对本文的小规模路径库尤其适合作为 A* 的补充。"
)
add_body(
    "检索部分采用 TF-IDF 与余弦相似度。对每个路径模式 p，先计算问题模板与 p 类原型的最大相似度 s_p；再以“正类匹配减去 0.2 倍最强竞争类”的方式得到对比得分，即 max(0, 正类最大相似度 − 0.2 × 最强竞争类最大相似度)，最后在候选类内归一化。该设计受到对比学习思想的启发[14]：不仅要看某条路径“有多像”，还要看它是否比最强的错误路径更像。"
)
add_body(
    "遗传算法将检索、目标、桥接和方向四类特征的权重编码为四个实数基因，在开发集上以 EM+0.15·F1 为适应度进行选择、交叉和变异[9]。这里的 GA 不负责重新训练语言模型，也不直接改变答案集合；它的作用是在少量标注数据上校准一个可解释的线性排序器。"
)
add_body(
    "大模型部分采用“语义计划器”的定位：给定问题和候选角色，让模型输出 BRIDGE 与 TARGET 两行标签，而不是让它自由生成答案。这样的约束使大模型只参与语义解析，不接触最终实体，从结构上降低了“模型编造答案”的风险。主实验采用确定性解析器以保证可复现；大模型接口作为可选路由和后备语义信号。"
)

add_h2("2.4 实验环境与工具")
add_body(
    "系统核心在 Windows 11、Python 3.12、16 个逻辑 CPU 核的 CPU 环境中开发与测试，不需要 GPU。Web 服务使用标准库 ThreadingHTTPServer，前端使用原生 HTML/CSS/JavaScript，不依赖任何外部 CDN。大模型评估使用 llama.cpp 的 Windows CPU 二进制与 Qwen2.5-1.5B-Instruct 的 Q4_K_M 量化模型，关闭采样（温度 0），以便比较确定性语义计划。"
)

add_h1("三、算法设计与实现")
add_h2("3.1 总体架构")
add_body(
    "系统由“输入与实体定位—语义解析—少样本对比检索—A*/MCTS—证据验证—拒答”六个阶段组成，如图 1 所示。它不把最终答案交给模型直接从参数中生成，而是先选择关系路径，再执行路径得到答案，最后从执行过程中抽取证据。"
)
add_figure(FIG / "architecture.png", 14.2, "图 1  KG-HybridReasoner 的整体推理流水线")
add_body(
    "这种“先选路径、后取答案”的顺序有两个工程收益。第一，答案集合由知识图谱决定，模型只负责排序与语义判断，实体级幻觉可以被阻断。第二，路径可以直接作为解释，用户可以在前端看到“电影→编剧→电影→导演”以及对应的三元组，而不只是看到一个黑盒分数。"
)

add_h2("3.2 语义解析与大模型语义接口")
add_body(
    "确定性解析器需要从问题中恢复两类信息：一是最终答案的类型 target，包括 MOVIE、ACTOR、DIRECTOR、WRITER、YEAR、GENRE、LANGUAGE、TAG、RATING 和 VOTES；二是连接电影子图的桥接角色 bridge，取值为 ACTOR、DIRECTOR、WRITER 或 NONE。例如“what are the primary languages in the movies directed by [X]”的目标是 LANGUAGE、桥接是 DIRECTOR；而“who directed films that share actors with the film [X]”的目标是 DIRECTOR、桥接是 ACTOR。"
)
add_body(
    "对于 who 引导的问题，目标类型取 who 之后最早出现的角色词；对于“which person wrote…”这类问法，直接根据动词判断；对于年份、类型、语言等问题，使用属性词匹配。桥接角色取距离方括号最近的角色词。特别地，解析前会把方括号中的实体名替换为占位符 [ENT]。这一步源于一个实际 bug：早期版本中实体名“Flaming Star”里的 star 被误识别为演员角色，导致“same director”问题被判成演员路径；屏蔽实体名后，该错误消失。"
)
add_body(
    "大模型接口使用少样本提示，要求模型只输出 BRIDGE=... 与 TARGET=... 两行。提示词包含 5 个示例，覆盖目标类型、桥接角色和空桥接三种情况。模型采用 Qwen2.5-1.5B-Instruct 的 Q4_K_M 量化版本[13]，通过本地 llama.cpp 服务提供；系统也支持配置 OpenAI 兼容接口。Demo 默认读取 8 条示例的缓存计划，保证离线录屏时也能看到 LLM 语义提示。"
)

add_h2("3.3 少样本对比检索与特征校准")
add_body(
    "每条路径最多取 5 个模板原型，每个原型最多对应 20 条训练示例。系统只保留去重后的模板向量，共 250 个原型。对问题 q，原型 d 的相似度用 TF-IDF 余弦计算，路径 p 的检索分取该路径所有原型相似度的最大值。随后按第 2.3 节的方式做对比式重加权，并将每类得分除以本问题内的最大类得分，得到 0 到 1 的检索特征。"
)
add_body(
    "排序器使用四个特征：检索分 ret、目标匹配 target、桥接匹配 bridge 和方向匹配 direction。前两个来自检索与解析，后两个来自解析器对首跳动作的判断。线性得分为 score=w_ret·ret+w_tgt·target+w_br·bridge+w_dir·direction。权重不手工固定为最终值，而是交给遗传算法在开发集上调参；GA 的具体设置与结果见 3.5 节与 4.3 节。这里所谓“少样本特征校准”，指的是在极少量模板和少量标注题上，学习如何组合这几类信号，并校准置信度，而不是训练一个大型网络。"
)

add_h2("3.4 A* 与 MCTS 混合搜索")
add_body(
    "A* 的搜索对象是当前跳数对应的路径模式 trie。每个叶节点对应一个完整模式，其分数由排序器计算；内部节点的 h 值取子树中叶节点的最大分数。每次展开时优先取出 h 最大的节点，到达叶节点后再到知识图谱执行路径：若答案集合非空，则把该候选加入已验证列表；若为空，则继续搜索。A* 在收集到 3 个有效候选后停止，因而在多数问题中只需验证少量叶子，而不必枚举全部模式。"
)
add_body(
    "MCTS 使用相同的候选集合与打分函数，但在 trie 上按 UCT 选择子节点。每次模拟走到叶节点时，执行路径并得到奖励：若路径非空，奖励为语义分加 0.15；若为空，则扣 0.35。模拟 40 次后，按访问均值选择最佳叶节点。由于 MetaQA 的模式空间很小，MCTS 更多是提供与 A* 不同的探索顺序；在更大的模式库上，它的探索能力会更有价值。"
)
add_body(
    "混合方法先运行 A*，再运行 MCTS，将两者的有效候选合并，按同一打分函数重新排序。完整方法在混合结果上再加一层 3.6 节的证据门控。需要说明的是，完整方法同时运行了两条搜索，所以其路径验证次数高于单独运行 A*；它追求的是“A* 的精确性 + MCTS 的探索多样性”，而不是最低的计算量。"
)

add_h2("3.5 遗传算法优化")
add_body(
    "遗传算法的染色体为四个 [0.05, 2.0] 区间的实数，分别对应检索、目标、桥接和方向权重。种群规模 24，迭代 18 代，采用 3 元锦标赛选择、单点交叉（概率 0.85）和高斯变异（概率 0.18），保留 2 个精英个体。适应度为 EM+0.15·F1，评估集为每跳 300 条开发题，共 900 条。初始种群为随机个体，不注入手工权重，以避免把“验证手工先验”误写成“GA 学到了新东西”。"
)
add_body(
    "GA 最终得到权重（1.61, 1.03, 0.98, 1.77），在开发集上 EM 为 97.9%，手工等权配置的 EM 为 96.9%。测试集上 GA 权重主要改善了 3-hop：从手工配置的 99.4% 提升到 100.0%。这一提升幅度不大，说明解析器和检索本身已经提供了较稳定的先验；GA 的价值更多在于自动穷举可解释权重组合，并给出一个可复查的优化轨迹。"
)

add_h2("3.6 证据验证与拒答机制")
add_body(
    "系统首先检查主题实体：如果问题没有 [实体] 标记，或实体不在知识图谱中，则直接拒答。对于候选路径，系统在知识图谱上执行完整动作序列，若答案集合为空则丢弃。对最终选中的路径，系统使用逆向回溯从答案实体找回一条真实三元组链，并在前端展示每一步的 source、relation、target。"
)
add_body(
    "在最终输出前还有两类门控：若最高候选的置信度低于 0.15，系统返回“证据不足”；若当前是 1-hop 且解析出的目标类型与所选路径的终点类型不一致，系统也拒绝使用其他关系替代回答。例如“what is the release year of [Tom Hanks]”的目标是 YEAR，但 1-hop 路径无法从演员得到电影上映年份，系统会拒答，而不是返回他参与的电影。"
)
add_body(
    "该机制能阻断“实体级幻觉”：系统不会输出知识图谱中不存在的名字。但它不能保证“路径级正确”：如果模型或检索把关系路径选错，系统仍可能返回一条图内合法、语义上却不符合问题的答案。因此本文同时报告路径级准确率、模板留出结果和错误案例，而不是把“有证据”等同于“无错误”。"
)

add_h2("3.7 系统实现与一键演示")
add_body(
    "代码按职责拆分为 graph、paths、semantic、retrieval、ranker、search、ga、llm、server 与 ui 等模块。Web 服务提供 /api/health、/api/examples、/api/infer、/api/infer_all、/api/metrics 与 /api/ga 接口；前端不写死指标，而是读取 artifacts/metrics.json 与 ga_trace.json 后动态渲染。"
)
add_body(
    "一键演示通过 run_demo.bat 启动：脚本优先调用 Windows 的 py 启动器，若不存在则调用 python，启动 ThreadingHTTPServer 并自动打开浏览器。核心 Demo 不依赖任何第三方 Python 包，适合在教室电脑上直接运行。前端提供 8 条示例、随机抽题、跳数与搜索方式切换、答案与证据链展示、五种方法的对比表，以及实验看板。"
)
add_body(
    "演示视频的推荐流程是：打开页面，选择 3-hop“编剧—电影—导演”示例并运行；查看答案、路径、证据链与候选取证；点击“对比全部方法”观察 A* 的验证次数；最后切到“实验看板”展示准确率、消融和 GA 收敛。整套流程可控制在 50 秒以内。项目仓库地址与运行说明见封面与附录 A。"
)

add_h1("四、测试结果与分析")
add_h2("4.1 实验设置")
add_body(
    "主实验从 MetaQA 官方测试集中每跳随机抽取 500 条问题，随机种子固定为 2026。评价指标为集合级 EM 和微平均 F1；前者更严格，后者能反映答案集合的重叠程度。除准确率外，还记录平均每题的 KG 路径验证次数（reach_calls）、平均搜索层耗时和端到端时延。模板留出实验从官方测试集中筛选“未进入 few-shot 模板集合”的问题，每跳再抽 500 条。拒答实验构造 100 条未知实体问题与 100 条“已知演员 + 电影属性”问题。"
)
add_body(
    "对比方法包括：BFS（枚举当前跳数的所有模式并验证）、A*（前缀优先搜索）、MCTS（40 次模拟）以及完整方法（A*+MCTS 合并、GA 权重、证据门控）。所有方法共享同一解析器、检索器与知识图谱，以隔离搜索策略的影响。除特别说明外，表中的数字均来自同一份 artifacts/metrics.json。"
)

add_h2("4.2 主结果")
add_table(
    "表 2  官方测试集抽样上的答案集合准确率（EM / F1，%）",
    ["方法", "1-hop", "2-hop", "3-hop"],
    [
        ["BFS", "94.4 / 98.1", "100.0 / 100.0", "100.0 / 100.0"],
        ["A*", "94.4 / 98.1", "100.0 / 100.0", "100.0 / 100.0"],
        ["MCTS", "93.2 / 96.9", "100.0 / 100.0", "100.0 / 100.0"],
        ["完整方法", "94.4 / 98.1", "100.0 / 100.0", "100.0 / 100.0"],
    ],
    [3.6, 3.6, 3.6, 3.6],
    font_size=10.0,
    ours_row=3,
)
add_body(
    "表 2 中，1-hop 的 EM 为 94.4%，F1 为 98.1%。两者之间的差距并不是模型找错了关系，而是知识图谱中存在同名翻拍片：例如“Prom Night”在库中有 1980 和 2008 两个版本，“The Secret Life of Walter Mitty”也有两个导演。系统按路径返回全部可达作品，标准答案却只对应其中一个版本，因此集合更大、EM 下降，但 F1 仍然很高。"
)
add_body(
    "2-hop 和 3-hop 在 500 条抽样上都达到了 100% EM。这个结果不能外推为“开放域多跳推理已达到 100%”：MetaQA 的测试问法由固定模板生成，本文的 few-shot 模板和路径模式覆盖了这些问法；换用未见过的问题模板、NTM 复述或真实用户问题时，准确率会下降。模板留出实验（4.4 节）虽然仍较高，但也只说明系统对该数据分布内的模板变化有一定泛化，不等于开放域能力。"
)
add_table(
    "表 3  每道题平均 KG 路径验证次数",
    ["方法", "1-hop", "2-hop", "3-hop"],
    [
        ["BFS", "18.0", "21.0", "15.0"],
        ["A*", "8.1", "6.7", "3.8"],
        ["MCTS", "18.0", "11.7", "8.9"],
        ["完整方法", "26.1", "18.4", "12.7"],
    ],
    [3.6, 3.6, 3.6, 3.6],
    font_size=10.0,
    ours_row=3,
)
add_figure(FIG / "results.png", 14.4, "图 2  A* 与 BFS 的 KG 路径验证次数对比")
add_body(
    "从表 3 和图 2 可以看到，A* 在准确率不下降的情况下，把 KG 路径验证次数从 18.0/21.0/15.0 降到 8.1/6.7/3.8，降幅分别为 55.0%、67.9% 和 74.9%。原因在于：大量候选路径在语义上明显不可能，A* 先展开高价值前缀，避免了对全部 18/21/15 个模式逐一执行。"
)
add_body(
    "完整方法的验证次数反而高于 BFS，这是因为它同时运行 A* 与 MCTS，两条通道各自验证后再合并。若目标是部署时的最低成本，应选择 A*；若目标是保留 MCTS 的探索冗余、或在更复杂模式库上减少对检索先验的依赖，则可以使用完整方法。该取舍在 Demo 中可以直接通过“搜索方式”切换。"
)
add_body(
    "在时延方面，A* 的平均端到端时延约为 0.86/0.89/0.87 ms，完整方法约为 1.36/1.67/1.81 ms；MCTS 的时延略高于 A*。这些数字是本地 CPU 上的单题耗时，不包含浏览器渲染，也不包含可选的大模型调用。"
)

add_h2("4.3 消融与遗传算法")
add_table(
    "表 4  排序特征消融（固定 BFS 排序，EM，%）",
    ["配置", "1-hop", "2-hop", "3-hop"],
    [
        ["仅对比检索", "89.8", "88.8", "83.6"],
        ["仅语义解析", "93.4", "99.6", "96.6"],
        ["手工权重", "94.4", "99.6", "99.4"],
        ["GA 优化权重", "94.4", "100.0", "100.0"],
    ],
    [4.4, 3.3, 3.3, 3.3],
    font_size=10.0,
    ours_row=3,
)
add_body(
    "仅使用对比检索时，三档 EM 为 89.8/88.8/83.6，明显低于完整系统；仅使用语义解析时，三档为 93.4/99.6/96.6，说明模板化问法中的角色词本身已经提供了强信号，但在 1-hop 和 3-hop 上仍需要检索补足。把两者结合后，手工权重达到 94.4/99.6/99.4；GA 权重进一步把 2-hop 和 3-hop 推到 100.0%。"
)
add_body(
    "GA 在开发集上把 EM 从 96.9% 提升到 97.9%，对应适应度 1.1265→1.1277。由于初始种群没有注入手工权重，这一提升来自搜索本身，而不是把手工先验放进初始解。图 3 给出了 18 代的轨迹：最优个体在第 0 代已接近最优，因此最优曲线几乎持平；种群均值从约 1.108 上升到约 1.125，说明选择、交叉和变异确实在把种群推向高适应度区域。"
)
add_figure(FIG / "ga.png", 13.0, "图 3  遗传算法在开发集上的适应度轨迹")

add_h2("4.4 模板留出、拒答与证据")
add_body(
    "模板留出子集上的完整方法 EM 为 94.0%/99.8%/100.0%（1/2/3-hop），与主实验的 94.4%/100.0%/100.0% 非常接近。1-hop 的小幅下降同样来自同名作品；2-hop 仅出现 0.2 个百分点的下降，3-hop 保持不变。需要强调，这仍然是在与训练数据同源的模板池中留出模板，并非真正的跨数据集测试。"
)
add_body(
    "在拒答实验中，100 条未知实体问题全部被拒绝（100%），100 条“已知演员 + 电影属性”的单跳问题也全部被拒绝（100%）。在主实验的所有成功输出中，证据链覆盖率为 100%。这说明系统没有绕过知识图谱直接编造实体，也说明 1-hop 的目标类型门控有效阻止了“把演员当成电影来查属性”的错误。"
)
add_body(
    "但拒答并不能覆盖所有错误。对于 2/3-hop 中“实体存在、目标关系不存在”的问题，当前系统仍可能返回一条语义相近但目标类型不一致的路径；1-hop 的门控是一个保守起点，而不是完整解决方案。4.6 节将进一步讨论这些路径级错误。"
)

add_h2("4.5 大模型语义计划评估")
add_table(
    "表 5  LLM 语义计划与确定性解析器的对照（200 条唯一路径标注的 2/3-hop 题，%）",
    ["方法", "2-hop 联合", "3-hop 联合", "总联合", "目标", "桥接"],
    [
        ["Qwen2.5-1.5B", "78.0", "95.0", "86.5", "88.5", "94.0"],
        ["确定性解析器", "96.0", "91.0", "93.5", "99.5", "94.0"],
    ],
    [3.3, 2.4, 2.4, 2.2, 2.2, 2.2],
    font_size=9.5,
)
add_body(
    "为了判断大模型语义接口是否有实用价值，本文从官方测试集中选取“答案集合唯一对应一条路径”的 2/3-hop 问题各 100 条，分别比较 LLM 计划与确定性解析器的目标类型、桥接角色和联合正确率。Qwen2.5-1.5B 的联合正确率为 86.5%，目标正确率 88.5%，桥接正确率 94.0%；确定性解析器的联合正确率为 93.5%，目标 99.5%，桥接 94.0%。在 3-hop 上，LLM 的联合正确率（95.0%）反而高于解析器（91.0%），主要因为部分复杂问法的桥接角色更接近自然语言语义而非固定模式。"
)
add_body(
    "LLM 的平均响应时延约为 778 ms，而纯符号解析与检索通常在 1–2 ms 量级；加上模型加载、显存/内存占用和调用成本，LLM 不适合作为每次推理的主路径。本文因此把确定性解析器作为主实验的语义来源，把 LLM 作为可插拔的语义接口、后备信号与未来集成对象。当前 Demo 中的 8 条 LLM 提示来自本地 Qwen 的离线缓存，用于展示接口；用户在实际部署时可以启动 llama.cpp 服务实时调用。"
)

add_h2("4.6 错误分析")
add_body(
    "剩余错误主要集中在 1-hop 的同名作品问题。以“what was the release date of the film [Prom Night]”为例，标准答案为 2008，系统返回 1980 与 2008；以“who was the director of [The Secret Life of Walter Mitty]”为例，系统返回 Ben Stiller 与 Norman Z. McLeod。路径本身是正确的，但知识图谱没有在“电影”实体上做版本消歧。对此，集合级 F1 比 EM 更合适，前者达到 98.1%。"
)
add_body(
    "另一类问题来自实体名与角色词的冲突。早期实现中“Flaming Star”里的 Star 被当成演员角色，导致“which films share the same director of [Flaming Star]”选择演员路径而不是导演路径；把方括号内容替换成占位符后，该题恢复正确。这个案例说明，语义解析器不仅要处理问句结构，还要把实体名从句法线索中隔离出来。"
)
add_body(
    "2/3-hop 的 100% 结果也提示了基准本身的局限：MetaQA 的问法、实体和关系都由有限的模板与知识库生成，系统的高分更像“对模板化问法的鲁棒拟合”，而不是“理解任意多跳问题”。如果把它迁移到 WebQSP、ComplexWebQuestions 或真实用户问题，需要重新评估实体识别、关系解析和路径召回。"
)

add_h1("五、问题与改进思路")
add_h2("5.1 实践中遇到的问题及解决办法")
add_body(
    "第一，实体名干扰语义解析。最初的规则解析直接扫描整句，导致片名中的角色词被误判；解决方法是先屏蔽方括号内容，再识别角色。该修复同时提高了 2-hop 的准确率，也说明“先实体、再句法”的顺序不能省。"
)
add_body(
    "第二，答案集合的歧义。MetaQA 的知识库把多个翻拍版本合并在同一实体名上，系统会返回所有同名作品；单靠集合级 EM 会把这种“答案更宽”误判为路径错误。解决思路是同时报告 F1，并在错误分析中区分“路径错误”和“同名作品问题”。更彻底的方案是增加实体链接与时间/版本消歧，但这超出了本文的范围。"
)
add_body(
    "第三，搜索成本与鲁棒性的权衡。A* 比 BFS 少验证 55%–75% 的路径，但完整方法因同时运行 MCTS，验证次数反而高于 BFS。我们把两种模式都保留，以便在 Demo 中展示取舍；如果部署在延迟敏感场景，应默认选择 A*，仅在置信度低时触发 MCTS。"
)
add_body(
    "第四，LLM 的成本与可靠性。1.5B 模型在 3-hop 上表现不错，但在 2-hop 的目标类型上仍有明显错误，且单次调用约 0.8 秒。当前方案将 LLM 作为可选接口与缓存语义提示，而没有把它放在主搜索路径上；这是对“可复现、可离线运行”目标的妥协。"
)
add_body(
    "第五，演示的工程性问题。课程要求“一键运行、录制不超过 1 分钟的视频”。为此，系统把核心依赖压到 Python 标准库，使用单文件启动脚本与本地静态前端；搜索统计、证据链和对比表都在同一页面完成，避免视频录制时在多个工具之间切换。"
)

add_h2("5.2 后续实验与优化方向")
add_body(
    "（1）自适应混合搜索。先运行 A*，仅在置信度低、目标类型不匹配或候选数不足时触发 MCTS，以兼顾成本和鲁棒性。这可以直接复用现有的两条搜索函数。"
)
add_body(
    "（2）LLM 与符号解析的集成。当前 LLM 只输出 BRIDGE/TARGET 计划，尚未进入排序；下一步可以把 LLM 计划作为额外特征，与检索、目标、桥接、方向一起做加权，或在 A* 置信度低时触发 LLM 复核。"
)
add_body(
    "（3）实体消歧与版本感知。为同名电影增加年份、导演或上下文的约束；在答案集合层面引入“版本分组”，避免把翻拍片全部混在一起。"
)
add_body(
    "（4）扩展到更强的数据。使用 MetaQA 的 NTM 复述版、音频版，以及 WebQSP、ComplexWebQuestions 等更开放的数据集，检验实体识别、问题解析和路径召回在真实分布上的表现。"
)
add_body(
    "（5）引入更大的模型与工具调用。Qwen2.5-1.5B 只是本地可复现的折中；更大模型、检索增强和多轮工具调用可能提升语义计划质量，但需要重新评估成本和幻觉风险。"
)

add_h1("六、结论")
add_body(
    "本文面向 MetaQA 电影知识图谱，完成了一个可解释的多跳推理系统。系统以 54 条关系路径模式为假设空间，把目标类型与桥接角色的语义解析、每类路径最多 5 个模板的对比检索、A*/MCTS 搜索、GA 权重校准和证据验证组合起来。实验表明，在模板化的官方测试集上，完整方法在 1/2/3-hop 上分别达到 94.4%/100.0%/100.0% 的 EM；A* 在准确率不降的前提下将 KG 路径验证次数较 BFS 减少 55.0%/67.9%/74.9%；模板留出子集上的 EM 为 94.0%/99.8%/100.0%；对未知实体与单跳无证据问题实现 100% 拒答。"
)
add_body(
    "这些结果首先证明了“路径选择 + 证据验证”在模板化多跳问答上的有效性，也暴露了其边界：高准确率高度依赖 MetaQA 的模板分布，1-hop 的同名作品会造成答案集合歧义，LLM 在 2-hop 目标类型上仍不如确定性解析器。本文的贡献不在于提出一个新的神经网络结构，而在于把符号解析、对比检索、经典搜索、进化优化和大模型接口放进一个可运行、可测量、可演示的系统，并对每个部分的收益与代价给出实证。代码、数据、模型输出与一键 Demo 均已随项目提供，便于复现与继续改进。"
)

# References
add_h1("参考文献")
references = [
    "[1] Hogan, A., Blomqvist, E., Cochez, M., d'Amato, C., de Melo, G., Gutierrez, C., et al. (2021). Knowledge Graphs. ACM Computing Surveys, 54(4), 1–37.",
    "[2] Zhang, Y., Dai, H., Kozareva, Z., Smola, A. J., & Song, L. (2018). Variational Reasoning for Question Answering with Knowledge Graph. Proceedings of the AAAI Conference on Artificial Intelligence, 32(1). Data: https://github.com/yuyuz/MetaQA",
    "[3] Saxena, A., Tripathi, A., & Talukdar, P. (2020). Improving Multi-hop Question Answering over Knowledge Graphs using Knowledge Base Embeddings. Proceedings of ACL 2020.",
    "[4] Yasunaga, M., Ren, H., Bosselut, A., Liang, P., & Leskovec, J. (2021). QA-GNN: Reasoning with Language Models and Knowledge Graphs for Question Answering. Proceedings of NAACL-HLT 2021.",
    "[5] Lan, Y., He, G., Jiang, J., Jiang, J., Zhao, W. X., & Wen, J.-R. (2021). Complex Knowledge Base Question Answering: A Survey. arXiv:2108.06688.",
    "[6] Hart, P. E., Nilsson, N. J., & Raphael, B. (1968). A Formal Basis for the Heuristic Determination of Minimum Cost Paths. IEEE Transactions on Systems Science and Cybernetics, 4(2), 100–107.",
    "[7] Kocsis, L., & Szepesvári, C. (2006). Bandit Based Monte-Carlo Planning. Proceedings of the 17th European Conference on Machine Learning, 282–293.",
    "[8] Silver, D., Schrittwieser, J., Simonyan, K., Antonoglou, I., Huang, A., Guez, A., et al. (2017). Mastering the Game of Go without Human Knowledge. Nature, 550(7676), 354–359.",
    "[9] Holland, J. H. (1975). Adaptation in Natural and Artificial Systems. University of Michigan Press.",
    "[10] Lewis, P., Perez, E., Piktus, A., Petroni, F., Karpukhin, V., Goyal, N., et al. (2020). Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks. Advances in Neural Information Processing Systems, 33, 9459–9474.",
    "[11] Sun, J., Xu, C., Tang, L., Wang, S., Lin, C., Gong, Y., et al. (2024). Think-on-Graph: Deep and Responsible Reasoning of Large Language Model on Knowledge Graph. International Conference on Learning Representations (ICLR) 2024.",
    "[12] Pan, S., Luo, L., Wang, Y., Chen, C., Wang, J., & Wu, X. (2024). Unifying Large Language Models and Knowledge Graphs: A Roadmap. IEEE Transactions on Knowledge and Data Engineering, 36(7), 3580–3599.",
    "[13] Qwen Team. (2024). Qwen2.5 Technical Report. arXiv:2412.15115.",
    "[14] Gao, T., Yao, X., & Chen, D. (2021). SimCSE: Simple Contrastive Learning of Sentence Embeddings. Proceedings of EMNLP 2021.",
    "[15] Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K., & Cao, Y. (2023). ReAct: Synergizing Reasoning and Acting in Language Models. International Conference on Learning Representations (ICLR) 2023.",
]
for idx, reference in enumerate(references):
    paragraph = doc.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    paragraph.paragraph_format.left_indent = Cm(0.82)
    paragraph.paragraph_format.first_line_indent = Cm(-0.82)
    paragraph.paragraph_format.line_spacing = 1.25
    paragraph.paragraph_format.space_after = Pt(1)
    paragraph.paragraph_format.keep_together = True
    add_run_to(paragraph, reference, size=9.5)

# Appendix
add_h1("附录 A  代码、数据与演示")
add_body(
    f"项目仓库：{GITHUB}。仓库包含完整 Python 源码、MetaQA 测试/开发数据、4,934 条 few-shot 示例、250 个路径原型、实验结果、GA 轨迹、LLM 评估结果以及本论文的 Word/PDF 文件。"
)
add_body(
    "运行方式：Windows 下双击 run_demo.bat，或执行 python run_demo.py。核心 Demo 只需要 Python 3.10 及以上版本；可选大模型模式需要另行准备本地 llama.cpp 服务，配置方法见仓库 README。"
)
add_body(
    "演示视频建议按以下顺序录制：打开工作台 → 选择 3-hop 示例 → 运行推理并展示答案、路径与证据链 → 点击“对比全部方法”展示搜索成本 → 切到实验看板展示准确率、消融与 GA 轨迹 → 切到系统说明展示 LLM 语义接口。视频控制在 50 秒以内，满足课程“不超过 1 分钟”的要求。"
)

doc.core_properties.title = "面向知识图谱多跳推理的混合路径搜索框架"
doc.core_properties.author = "吴佑权"
doc.core_properties.subject = "人工智能课程论文"
doc.core_properties.keywords = "知识图谱问答, 多跳推理, A*, MCTS, 遗传算法, 检索增强, 大语言模型"
doc.core_properties.comments = f"代码仓库：{GITHUB}"

OUT.parent.mkdir(exist_ok=True)
doc.save(OUT)
print("wrote", OUT)
