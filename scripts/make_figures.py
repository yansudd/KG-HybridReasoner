"""Regenerate the report figures from artifacts/metrics.json.

The figures are deliberately sparse and use large type so that they remain
legible when printed at the 14 cm text width of the paper.
"""
from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
FIG = ROOT / "paper" / "figures"
FIG.mkdir(parents=True, exist_ok=True)

BOLD = "C:/Windows/Fonts/msyhbd.ttc"
REGULAR = "C:/Windows/Fonts/msyh.ttc"

INK = "#10263d"
MUTED = "#627b91"
TEAL = "#0f766e"
TEAL_LIGHT = "#def4ef"
AMBER = "#d89624"
BLUE = "#8fb4c9"
BG = "#f7fafd"


def font(size: int, bold: bool = False):
    return ImageFont.truetype(BOLD if bold else REGULAR, size)


def center_text(draw, box, text, fnt, fill, line_gap=8):
    x0, y0, x1, y1 = box
    lines = text.split("\n")
    heights = [fnt.size + line_gap for _ in lines]
    total = sum(heights) - line_gap
    y = y0 + (y1 - y0 - total) / 2
    for line in lines:
        width = draw.textlength(line, font=fnt)
        draw.text((x0 + (x1 - x0 - width) / 2, y), line, font=fnt, fill=fill)
        y += fnt.size + line_gap


def arrow(draw, x0, x1, y, color="#7da0b8"):
    draw.line((x0, y, x1 - 18, y), fill=color, width=5)
    draw.polygon([(x1, y), (x1 - 22, y - 13), (x1 - 22, y + 13)], fill=color)


def architecture():
    width, height = 1700, 760
    image = Image.new("RGB", (width, height), BG)
    draw = ImageDraw.Draw(image)

    draw.text((60, 32), "KG-HybridReasoner 推理流水线", font=font(44, True), fill=INK)
    draw.text(
        (60, 94),
        "语义解析与检索负责“选路”，知识图谱执行负责“取证”；所有答案都来自可验证路径。",
        font=font(23),
        fill=MUTED,
    )

    boxes = [
        (
            "01",
            "输入与语义解析",
            "主题实体 [X]\n目标类型 target\n桥接角色 bridge\nLLM 语义计划",
            "#ffffff",
            INK,
        ),
        (
            "02",
            "少样本对比检索",
            "250 个路径原型\nTF-IDF 余弦\n正类 − 0.2 × 竞争类",
            "#f3fbf9",
            TEAL,
        ),
        (
            "03",
            "A*/MCTS 双通道搜索",
            "A* 前缀优先\nMCTS 探索\nGA 校准排序权重",
            "#ffffff",
            INK,
        ),
        (
            "04",
            "KG 验证与证据输出",
            "执行完整路径\n回溯三元组链\n证据不足则拒答",
            "#fffaf1",
            AMBER,
        ),
    ]
    box_w, box_h, gap = 350, 268, 40
    start_x, top = 60, 170
    for idx, (number, heading, body, fill, accent) in enumerate(boxes):
        x0 = start_x + idx * (box_w + gap)
        x1 = x0 + box_w
        y0, y1 = top, top + box_h
        draw.rounded_rectangle((x0, y0, x1, y1), radius=24, fill=fill, outline="#d2e0ec", width=2)
        draw.rounded_rectangle((x0, y0, x1, y0 + 12), radius=6, fill=accent)
        draw.text((x0 + 22, y0 + 32), number, font=font(21, True), fill=accent)
        center_text(draw, (x0, y0 + 66, x1, y0 + 126), heading, font(30, True), INK, line_gap=6)
        center_text(draw, (x0, y0 + 132, x1, y1 - 12), body, font(26), MUTED, line_gap=6)
        if idx < 3:
            arrow(draw, x0 + box_w + 5, x0 + box_w + gap - 5, y0 + box_h / 2)

    # Bottom message
    draw.rounded_rectangle((60, 492, 1640, 662), radius=26, fill="#0b2b43")
    draw.text((98, 526), "证据约束优先", font=font(30, True), fill="#8fe0d1")
    draw.text(
        (98, 576),
        "语义、检索、搜索与 LLM 只负责提出与排序路径；最终答案和证据必须由知识图谱执行得到。",
        font=font(27),
        fill="#d7e8ef",
    )
    draw.text(
        (60, 706),
        "核心 Demo 仅使用 Python 标准库 · 支持 A* / MCTS / BFS / 完整方法切换",
        font=font(21),
        fill="#8ba0b2",
    )
    path = FIG / "architecture.png"
    image.save(path, quality=95)
    print("wrote", path)


def results_figure():
    metrics = json.loads((ROOT / "artifacts" / "metrics.json").read_text(encoding="utf-8"))
    width, height = 1500, 620
    image = Image.new("RGB", (width, height), "#ffffff")
    draw = ImageDraw.Draw(image)
    draw.text((60, 28), "A* 显著减少 KG 路径验证", font=font(38, True), fill=INK)
    draw.text(
        (60, 82),
        "随机抽取 500 题 / 跳；准确率不变时，A* 只需验证更少的候选路径。",
        font=font(22),
        fill=MUTED,
    )

    # Shared legend
    lx = 1020
    for label, color in (("BFS", BLUE), ("A*", TEAL)):
        draw.rounded_rectangle((lx, 100, lx + 22, 122), radius=5, fill=color)
        draw.text((lx + 30, 92), label, font=font(22), fill="#5e7488")
        lx += 115

    left, right, top, bottom = 130, 1420, 185, 500
    max_value = 25.0
    for i in range(6):
        yy = top + i * (bottom - top) / 5
        value = max_value - i * max_value / 5
        draw.line((left, yy, right, yy), fill="#e8f0f6", width=2)
        draw.text((62, yy - 14), f"{value:.0f}", font=font(22), fill="#8fa2b4")
    draw.text((60, 540), "平均每题的 KG 路径验证次数", font=font(22), fill="#71879a")

    groups = ["1-hop", "2-hop", "3-hop"]
    colors = [BLUE, TEAL]
    for gi, group in enumerate(groups):
        hop = group.split("-")[0]
        bfs = metrics["main"][hop]["bfs"]["avg_reach_calls"]
        astar = metrics["main"][hop]["astar"]["avg_reach_calls"]
        gx = left + gi * (right - left) / len(groups)
        group_w = (right - left) / len(groups)
        draw.text((gx + group_w / 2 - 38, bottom + 18), group, font=font(27, True), fill="#46627a")
        bar_w = 88
        for bi, value in enumerate((bfs, astar)):
            bx0 = gx + group_w / 2 - bar_w - 12 + bi * (bar_w + 24)
            bx1 = bx0 + bar_w
            bar_h = (value / max_value) * (bottom - top)
            draw.rounded_rectangle(
                (bx0, bottom - bar_h, bx1, bottom), radius=10, fill=colors[bi]
            )
            draw.text(
                (bx0, bottom - bar_h - 42),
                f"{value:.1f}",
                font=font(26, True),
                fill="#3d596f",
            )
        reduction = (1 - astar / bfs) * 100
        draw.text(
            (gx + group_w / 2 - 54, top - 34),
            f"−{reduction:.1f}%",
            font=font(29, True),
            fill=TEAL,
        )

    draw.text(
        (60, 573),
        "A* 准确率：94.4% / 100.0% / 100.0%；BFS 为 94.4% / 100.0% / 100.0%。",
        font=font(20),
        fill="#8498aa",
    )
    path = FIG / "results.png"
    image.save(path, quality=95)
    print("wrote", path)


def ga_figure():
    ga = json.loads((ROOT / "artifacts" / "ga_trace.json").read_text(encoding="utf-8"))
    trace = ga["trace"]
    best = [row["best_fitness"] for row in trace]
    mean = [row.get("mean_fitness", row["best_fitness"]) for row in trace]

    width, height = 1100, 620
    image = Image.new("RGB", (width, height), "#ffffff")
    draw = ImageDraw.Draw(image)
    draw.text((42, 28), "遗传算法收敛轨迹", font=font(38, True), fill=INK)
    draw.text(
        (42, 82),
        "开发集 900 题；随机初始化；适应度 = EM + 0.15 × F1",
        font=font(22),
        fill=MUTED,
    )

    # weights card
    draw.rounded_rectangle((670, 28, 1068, 132), radius=18, fill="#f3fbf9", outline="#d2e7e2", width=2)
    draw.text((696, 42), "最终权重", font=font(20, True), fill="#3f7d73")
    weights = ga["weights"]
    draw.text(
        (696, 76),
        f"R {weights['retrieval']:.2f}   T {weights['target']:.2f}   B {weights['bridge']:.2f}   D {weights['direction']:.2f}",
        font=font(20, True),
        fill="#214c5b",
    )

    left, right, top, bottom = 102, width - 40, 160, 468
    ymin = min(best + mean) - 0.004
    ymax = max(best + mean) + 0.004
    for i in range(5):
        yy = top + i * (bottom - top) / 4
        value = ymax - i * (ymax - ymin) / 4
        draw.line((left, yy, right, yy), fill="#e8f0f6", width=2)
        draw.text((34, yy - 14), f"{value:.3f}", font=font(21), fill="#8fa2b4")
    for idx in range(0, len(trace), max(1, len(trace) // 6)):
        xx = left + idx * (right - left) / max(1, len(trace) - 1)
        draw.text((xx - 12, bottom + 16), str(idx), font=font(21), fill="#8fa2b4")
    draw.text((left - 14, bottom + 52), "generation", font=font(21), fill="#8fa2b4")

    def plot(values, color, thickness):
        points = []
        for i, value in enumerate(values):
            xx = left + i * (right - left) / max(1, len(values) - 1)
            yy = bottom - (value - ymin) / (ymax - ymin) * (bottom - top)
            points.append((xx, yy))
        draw.line(points, fill=color, width=thickness, joint="curve")
        for px, py in points:
            draw.ellipse((px - 6, py - 6, px + 6, py + 6), fill=color)

    plot(mean, "#d89624", 5)
    plot(best, "#0f766e", 6)
    draw.text((left, height - 42), "■ 最优个体", font=font(21), fill="#0f766e")
    draw.text((left + 220, height - 42), "■ 种群均值", font=font(21), fill="#a16a14")
    path = FIG / "ga.png"
    image.save(path, quality=95)
    print("wrote", path)


if __name__ == "__main__":
    architecture()
    results_figure()
    ga_figure()
