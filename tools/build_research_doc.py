"""生成研究设计文档（DOCX）。

正文：研究问题、政策背景、理论框架、模型机制、检验设计、结果、局限、政策意涵。
附录：复现方式与工程验证记录。

写作原则：面向社会工作 / 社会政策方向读者，技术细节下沉到附录，
正文优先回答「研究什么问题、凭什么这么建模、结论在什么范围内成立」。

正文直接写 ASCII 直引号，由 q() 在生成时转成角括号，
避免源码里出现嵌套的同形引号导致语法冲突。
"""
from __future__ import annotations

import json
from pathlib import Path

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Pt, RGBColor

OUTPUT = Path(__file__).resolve().parent.parent / "docs" / "研究设计文档.docx"
RESULTS = Path(__file__).resolve().parent.parent / "experiments" / "results"

CJK_FONT = "Microsoft YaHei"
LATIN_FONT = "Calibri"
# 等宽字体：用标准名 Courier New（系统已安装 cour.ttf），
# 避免 Consolas 这类在 LibreOffice 字体映射表中缺失的名字
MONO_FONT = "Courier New"

LQ = "\u300c"
RQ = "\u300d"
DQ = '"'


def load_result(name: str) -> dict:
    """读取实验结果 JSON。

    第六章与第八章的数字**从结果文件派生**，不再手写：round-2 审查发现手写的
    数字在代码改动后全部过期（E2/E3/E4、可约性、敏感性 tally），而没有任何
    测试会因此失败——README 里"五条结论全部成立"当时已是假话。
    派生后由 `tests/test_experiment_numbers.py` 强制同步。
    """
    path = RESULTS / f"{name}.json"
    if not path.exists():
        raise SystemExit(
            f"缺少实验结果文件：{path}\n"
            f"请先运行 experiments/{name}.py 生成，再构建本文档。"
        )
    return json.loads(path.read_text(encoding="utf-8"))


def fmt(value: float, digits: int = 4) -> str:
    return f"{value:.{digits}f}"


def q(text: str) -> str:
    """把正文里的直引号对转成角括号。"""
    parts = text.split(DQ)
    if len(parts) == 1:
        return text
    output = parts[0]
    for index, part in enumerate(parts[1:]):
        output += (LQ if index % 2 == 0 else RQ) + part
    return output


def _write_rich(paragraph, text: str, size: float = 9.5, mono: bool = False,
                convert_quotes: bool = True) -> None:
    """写入文本并渲染 **粗体** 标记。

    正文里用 ** 标注需要强调的内容（便于书写与阅读），
    但 DOCX 不识别它——必须转成真正的 bold run，否则会原样显示星号。
    ``convert_quotes=False`` 用于代码命令：命令里的 ASCII 引号必须保留，
    否则 ``pip install -e ".[dev]"`` 会变成中文角括号而无法执行。
    """
    content = q(text) if convert_quotes else text
    segments = content.split("**")
    for index, segment in enumerate(segments):
        if not segment:
            continue
        run = paragraph.add_run(segment)
        run.bold = index % 2 == 1
        if mono:
            run.font.name = MONO_FONT
            run.font.size = Pt(9)
            run._element.rPr.rFonts.set(qn("w:eastAsia"), CJK_FONT)
        else:
            _set_run_font(run, size)


def body(document: Document, text: str):
    paragraph = document.add_paragraph()
    _write_rich(paragraph, text)
    return paragraph


def bullet(document: Document, text: str):
    paragraph = document.add_paragraph(style="List Bullet")
    _write_rich(paragraph, text)
    return paragraph


def style_document(document: Document) -> None:
    normal = document.styles["Normal"]
    normal.font.name = LATIN_FONT
    normal.font.size = Pt(11)
    normal._element.rPr.rFonts.set(qn("w:eastAsia"), CJK_FONT)
    normal.paragraph_format.space_after = Pt(8)
    normal.paragraph_format.line_spacing = 1.4

    for level in range(1, 4):
        style = document.styles[f"Heading {level}"]
        style.font.name = LATIN_FONT
        style._element.rPr.rFonts.set(qn("w:eastAsia"), CJK_FONT)
        style.font.color.rgb = RGBColor(0x1F, 0x36, 0x4D)


def _set_run_font(run, size: float = 9.5) -> None:
    run.font.name = LATIN_FONT
    run.font.size = Pt(size)
    run._element.rPr.rFonts.set(qn("w:eastAsia"), CJK_FONT)


def table(document: Document, headers: list[str], rows: list[list[str]],
          widths: list[float] | None = None):
    created = document.add_table(rows=1, cols=len(headers))
    created.style = "Light Grid Accent 1"
    created.alignment = WD_TABLE_ALIGNMENT.CENTER
    for index, header in enumerate(headers):
        cell = created.rows[0].cells[index]
        cell.text = ""
        _write_rich(cell.paragraphs[0], header)
        for run in cell.paragraphs[0].runs:
            run.bold = True
    for row_values in rows:
        cells = created.add_row().cells
        for index, value in enumerate(row_values):
            cells[index].text = ""
            _write_rich(cells[index].paragraphs[0], str(value))
    # 表格自适应内容区宽度。
    # 注意：不手工设置列宽——本文件用的是 Letter 页面（8.5in）且左右留 1.25in 边距，
    # 内容区仅 6in；若按点数指定列宽很容易超出而被裁切（曾实际发生）。
    created.autofit = True
    document.add_paragraph()
    return created


def caption(document: Document, text: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run(q(text))
    run.italic = True
    _set_run_font(run, size=9)


def formula(document: Document, text: str) -> None:
    paragraph = document.add_paragraph()
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = paragraph.add_run(q(text))
    _set_run_font(run, size=10)


def build() -> Document:
    document = Document()
    style_document(document)

    document.add_heading("家庭代际影响的阶段结构与政策投放时机", level=0)
    subtitle = document.add_paragraph()
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = subtitle.add_run("基于家庭智能体仿真的探索性研究设计")
    _set_run_font(run, size=13)

    meta = document.add_paragraph()
    meta.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = meta.add_run("NICHE-sim 项目 · 研究设计文档 v1.0 · 对应软件版本 v0.2.0")
    run.font.color.rgb = RGBColor(0x60, 0x60, 0x60)
    _set_run_font(run, size=10)

    mech = load_result("mechanism_validation")
    sens = load_result("sensitivity_analysis")
    red = load_result("life_stage_reducibility")
    e1, e2, e3, e4 = mech["e1"], mech["e2"], mech["e3"], mech["e4"]
    sens_summary = sens["summary"]
    n_p23 = len(sens.get("p2_p3", []))
    n_p5 = len(sens.get("p5", []))
    e2_strength = e2.get("strength", "—")
    clean_bound = e3.get("clean_upper_bound")
    e2_verdict = bool(e2.get("stable", True) and e2["ratio_decreasing"]
                      and e2["weaker_when_openness_below_half"])
    p5_stable = next(
        (tally.split("/")[1] for claim, tally in sens_summary.get("tallies", {}).items()
         if claim.startswith("P5")),
        None,
    )
    p5_unstable_count = len(sens_summary.get("p5_unstable") or [])

    document.add_heading("摘要", level=1)
    body(document,
         '本研究关注家庭支持政策的一个基础问题：**同样的投入，放在子代发展的哪个阶段更有效？** '
         '政策讨论中常引用「早期投入回报更高」的结论，但家庭内部的影响并非恒定——'
         '父母对子代的影响力随子代发展阶段而变化。本研究构建了一个三代同堂的家庭智能体模型，'
         '把这种影响建模为「影响力 × 易感性」的乘积，其中易感性的时间结构借鉴埃里克森心理社会'
         f'发展阶段。通过四项可证伪的检验与一轮覆盖 {n_p23}–{n_p5} 个参数组合的敏感性分析，'
         '本文表明：')
    bullet(document,
           f'在稳定强度 {e2_strength} 与两臂稳定性诊断下，E2 效力比随未成年阶段单调递减与'
           f'「易感性<0.50 阶段更弱」的联合判定为「{"成立" if e2_verdict else "未完全成立"}」；'
           '成年阶段按结构性 0 处理，不进入效力比链；')
    bullet(document,
           f'机制仅在有限强度区间稳定：E3 可信强度上限为 {clean_bound if clean_bound is not None else "—"}'
           '（仅阶段臂；4–16 为边界钳位压力测试），超过可信上限会因状态触界而失效；')
    bullet(document,
           f'家庭聚合动力学的「可约性」依赖拟合设置（起点、固定参数、种子数）与观测窗口，'
           f'当前结论标签为 {red.get("conclusion")}，必须按条件报告；敏感性中 P5 仅对'
           f'稳定组合判定（排除 {p5_unstable_count} 个失稳组合，稳定组合 {p5_stable or "—"} 个）。')
    body(document,
         '本文是**方法性探索**，不是政策效果评估。模型参数部分来自理论解读而非实证测量，'
         '所有政策含义均为待检验假设。')

    document.add_heading("一、研究问题", level=1)
    body(document, '本研究提出并尝试回答三个层层递进的问题：')
    table(document,
          ["编号", "研究问题", "性质"],
          [["RQ1", "家庭内部的代际影响强度是否随子代发展阶段系统性下降？", "机制是否存在"],
           ["RQ2", "这种下降在多大程度上改变子代的长期结果？作用集中在哪个发展阶段？", "机制是否重要"],
           ["RQ3", "含有时变影响系数的家庭动力学，能否被低维常系数方程刻画？", "是否可降维"]],
          widths=[40, 300, 90])
    body(document,
         '三个问题的关系是：RQ1 是前提（机制存在，才谈得上后两个），RQ2 是核心'
         '（对政策最有意义），RQ3 是方法论限定（说明我们能在多大程度上用简单模型概括家庭过程）。')

    document.add_heading("二、政策背景", level=1)
    body(document, '家庭与儿童发展领域的政策工具大致可分三类，它们对家庭的作用点并不相同：')
    table(document,
          ["政策工具", "对家庭的作用点", "在本模型中的对应变量"],
          [["现金转移（儿童津贴、家庭补贴）", "提高家庭可支配收入", "income_support"],
           ["亲职支持（育儿假、家访服务、亲职课程）", "提高父母施加影响的能力", "influence_strength"],
           ["分阶段干预（学前期项目、青少年服务）", "按发展阶段投放", "易感性的阶段结构"],
           ["单亲家庭支持", "改变家庭结构与资源分布", "家庭配置参数"]],
          widths=[180, 160, 130])
    body(document,
         '围绕「投放时机」的争论长期存在：早期干预的倡导者引用生命周期回报率研究，'
         '主张资源集中在学前期；青少年发展研究则指出青春期是另一类风险与可塑性的窗口。'
         '两类主张并不必然冲突，但它们对「何时投入更有效」给出了不同的政策优先级。')
    body(document,
         '本研究不直接检验任一主张。它提供的是一个**形式化工具**：把「影响力随阶段变化」'
         '写进模型，再考察这种结构会如何改变政策投放的相对效果，'
         '为后续实证检验提供可操作的假设与度量。')

    document.add_heading("三、理论框架", level=1)
    body(document,
         '本研究使用四个理论，各自承担不同的建模职责。明确分工是为了避免「堆砌理论」——'
         '每个理论只回答一个问题。')

    document.add_heading("3.1 埃里克森心理社会发展阶段：提供「何时」", level=2)
    body(document,
         '埃里克森的阶段理论把心理社会发展划分为八个阶段，每个阶段围绕一组核心张力展开。'
         '本研究**不**试图量化心理社会危机本身，而是利用该理论的另一层含义：'
         '**在每个阶段中，影响个体的主要来源与个体的可塑性不同**——从养育者转向同伴，'
         '再转向伴侣；与此同时，子代对家庭影响的开放程度逐步下降。')
    body(document,
         '需要明确说明（这一点在答辩中可能被追问）：把阶段理论用于**影响时点**的划分，'
         '是对该理论的工具性借用，而非对其核心命题的检验。埃里克森关心的是'
         '「危机是否被成功解决」，本研究关心的是「哪个阶段的家庭影响更容易传导」。')

    document.add_heading("3.2 生命历程理论：提供「累积」", level=2)
    body(document,
         '生命历程理论强调时间性（timing）与轨迹（trajectory）：早期经历通过累积优势/劣势'
         '影响后续路径。这为 RQ2 提供了理论预期——如果影响在不同阶段强度不同，'
         '那么同等投入在不同阶段投放，就可能产生不同的长期结果。')

    document.add_heading("3.3 家庭压力模型：提供「经济如何变成压力」", level=2)
    body(document,
         '家庭压力模型描述了「经济困难 → 家庭过程受损 → 子代结果」的传导链，'
         '并已有跨文化验证。本研究采用其核心预测：**经济压力对子代的影响强于对成年成员的影响**，'
         '因此模型中的压力敏感度随年龄递减。这为收入类政策提供了机制通路。')

    document.add_heading("3.4 生态系统理论：提供「家庭与政策的位置关系」", level=2)
    body(document,
         '该理论把个体置于层层嵌套的系统之中。在本研究中，家庭是**微系统**'
         '（个体日常互动的场所），而政策是**外系统**（通过改变家庭资源与父母能力'
         '间接作用于个体）。这个定位解释了为什么模型中的政策变量是「作用于家庭」'
         '而非「直接作用于个体」。')

    table(document,
          ["理论", "承担的建模职责", "对应模型元素"],
          [["埃里克森阶段理论", "影响时点：易感性随阶段下降", "susceptibility(age)"],
           ["生命历程理论", "长期后果：阶段差异如何累积", "轨迹对比与滞后效应检验"],
           ["家庭压力模型", "经济传导：压力敏感度的年龄差异", "economic_pressure 机制"],
           ["生态系统理论", "层级定位：政策通过家庭起作用", "政策变量作用于家庭层"]],
          widths=[130, 190, 150])

    document.add_heading("四、模型与机制", level=1)

    document.add_heading("4.1 模型结构", level=2)
    body(document,
         '模型由若干家庭构成，每个家庭包含三代成员（祖辈、父辈、子代），'
         '使「代际更新」能在观测窗口内真实发生。成员携带人格特质（大五人格）与多个状态量，'
         '状态量按月步进演化。')
    table(document,
          ["状态量", "含义", "演化规则"],
          [["健康", "身体与精力状况", "朝下限渐近，随年龄加速衰减；教育减缓衰减"],
           ["压力", "心理负荷", "朝均衡点松弛；家庭经济压力按年龄敏感度叠加"],
           ["幸福", "主观福祉", "朝目标值均值回归；目标由健康、收入、教育与压力共同决定"],
           ["收入", "经济产出", "教育 × 年龄曲线 × 角色；由生命周期驱动"],
           ["教育", "人力资本", "随年龄增长，早期增速受年龄调节"],
           ["影响", "施加影响的能力存量", "成年成员持有，随持续投入缓慢衰减"]],
          widths=[80, 140, 250])

    document.add_heading("4.2 核心机制：代际影响", level=2)
    body(document,
         '本研究新增的机制是代际影响传导。其形式借鉴社会影响研究中的「影响力 / 易感性」'
         '分离思路：**施力方的能力**与**受力方的开放程度**是两个独立的量，'
         '前者由关系质量与自身资源决定，后者由发展阶段决定。形式化表述为：')
    formula(document,
            '影响量 = 影响强度 × 易感性(年龄) × (1 / 未成年成员数) '
            '× (加权平均来源幸福 − 自身幸福)')
    caption(document, "式 1  代际影响量的当前实现")
    body(document, '加权平均来源幸福 = Σ(关系权重 × 来源养育能力 × 来源健康 × 来源幸福) '
                   '/ Σ(关系权重 × 来源养育能力 × 来源健康)。其中各项的含义：')
    bullet(document, '**影响强度**（influence_strength）：整体传导系数，对应政策上「亲职支持」的作用点；')
    bullet(document, '**易感性**（susceptibility）：随年龄阶梯下降，阶段边界处线性过渡，避免人为的动力学间断；')
    bullet(document, '**关系权重**：由信任、权力关系与情感共同决定，并扣除冲突的削弱；')
    bullet(document, '**来源养育能力**：成年成员的「影响」存量，随持续投入缓慢衰减——投入本身有代价；')
    bullet(document, '**来源健康**：参与来源间的相对加权；单一或同质来源时，其绝对值不改变影响量。')
    body(document,
         '当子代跨过成年阈值后，其角色由「接受影响」转为「施加影响」，并获得初始养育能力。'
         '这使「代际更新」在模型中是内生发生的，而不是外生指定的。')
    body(document,
         '需要如实说明：0.1.2 的公开文档曾使用不含「1/未成年成员数」与来源归一化的乘积式；'
         '当前代码采用上式。R0 将归一化口径在 0.1.x 冻结；0.3.0 的记录/时间语义重整已在 '
         'R0 §6 记录：D2 家庭经济压力改为步前预计算，D4 易感性每步按当前年龄与有效参数刷新、'
         '实际成年阶段为结构性 0（不接收影响、不进入效力比链），happiness 目标使用本步更新后的 '
         'stress，dt_months 仅接受 1.0 等。详见仓库 docs/R0-研究决策记录.md。')

    document.add_heading("4.3 易感性的阶段结构", level=2)
    body(document,
         '易感性的取值依据各阶段中「影响主要来源」与个体可塑性的理论含义确定，'
         '**不是实证测量值**。这是本研究最主要的参数不确定性来源，'
         '因此专门做了敏感性分析（见第七节）。')
    table(document,
          ["阶段", "大致年龄", "易感性", "影响的主要来源"],
          [["婴儿期", "0–1", "0.95", "养育者"],
           ["幼儿期", "1–3", "0.85", "养育者"],
           ["学前期", "3–6", "0.75", "养育者"],
           ["学龄期", "6–12", "0.50", "同伴"],
           ["青春期", "12–18", "0.28", "同伴"],
           ["成年早期", "18–40", "0.15", "伴侣"],
           ["成年中期后", "40+", "0.10", "自身"]],
          widths=[100, 90, 80, 140])

    body(document,
         '0.3.0 起易感性状态在每个时间步按当前年龄与有效参数（阶段平移、缩放及消融开关）'
         '对全员刷新，初始值也读取环境参数；因此记录中的 state_susceptibility 与同一行的年龄'
         '对齐。`use_life_stage_susceptibility=0` 的消融条件恒为 0.50。')

    document.add_heading("4.4 家庭经济压力", level=2)
    body(document,
         '家庭的收入汇总后形成共同压力源：当人均收入低于基准时产生经济压力，由成员各自读取。'
         '年幼成员对家庭处境更敏感（对应家庭压力模型的核心预测）。'
         '政策上，收入支持通过提高家庭可支配收入来降低这一压力。'
         '0.3.0 起家庭总收入与经济压力在成员行动前按步初收入预计算（R0 §6 D2），'
         '使 sequential / random / random_activation 采用同一压力时序；'
         '`income_support` 作用于家庭可支配总收入，不改变成员原始收入列。')

    document.add_heading("五、检验设计", level=1)
    body(document,
         '本研究对机制做四项检验。**每项检验都先写出预期，再报告实测**；'
         '其中两项检验的预期在实施过程中被修正过（见第八节），这本身是研究过程的一部分。')

    document.add_heading("5.1 检验 E1：易感性的阶段结构", level=2)
    body(document, '**预期**：易感性随年龄单调不增，且阶段边界处连续（不出现跳变）。')
    body(document, '**方法**：直接检验易感性函数本身（确定性，无随机性）。')

    document.add_heading("5.2 检验 E2：机制是否真的传导到子代", level=2)
    body(document,
         '**预期（修正后）**：等强度条件下，阶段易感性相对于恒定易感性的「实际效力比」'
         '随未成年发展阶段单调递减；且在易感性低于恒定基准的阶段，影响确实更弱。'
         '成年阶段在 role_switch=1 下不接收影响，按结构性 0 处理，不作为效力比链的终点。')
    body(document,
         '**方法**：在稳定强度（避免有效增益 >1 的非阻尼振荡）下，同一批随机种子运行'
         '阶段易感性与恒定易感性两臂，比较子代实际承受的影响量。采用**配对比值**——'
         '同一 seed 内先求两种设定的阶段平均影响量之比，再对 seed 求均值。阶段分箱随 '
         'stage_shift_years 平移，并在实际 18 岁阈值处拆分为未成年段与成年段；结果同时'
         '报告两臂触界比例、振荡比例与最大有效增益等稳定性诊断，失稳参数不作物理解释。')

    document.add_heading("5.3 检验 E3：剂量-反应关系", level=2)
    body(document, '**预期**：影响强度提升应单调放大子代轨迹偏离基线的幅度，并最终饱和。')
    body(document,
         '**方法**：本检验只测试阶段易感性臂（use_life_stage_susceptibility=1 + role_switch=1）；'
         '扫描 0–16 影响强度，测量子代轨迹相对「无影响」基线的偏离。'
         '其中 4–16 的高强度点用于阶段臂的边界钳位压力测试，不代表可信剂量-反应范围；'
         '当状态量被反复截断在取值边界时剂量-反应不再可信，必须单独识别，并以可信强度上限'
         '界定适用范围。')

    document.add_heading("5.4 检验 E4：早期影响是否留下长期痕迹", level=2)
    body(document, '**预期**：早期家庭影响在子代成年后仍应产生可分辨的差异。')
    body(document,
         '**方法**：配对比较「全程有影响」与「无影响」的子代轨迹，'
         '分别在童年期与成年后两个窗口测量偏离幅度与配对噪声，计算信噪比；'
         'E4 用存在性阈值 SNR>1 判断是否留有痕迹，敏感性 P5 另用更严格的 SNR>2 判据，'
         '两种阈值的差异是有意设计。同时报告该臂的触界比例与稳定性诊断。')

    document.add_heading("六、结果", level=1)

    seeds, steps = mech["seeds"], mech["steps"]
    baseline_note = (
        f"**结果基线**：{len(seeds)} 个种子（{seeds[0]}–{seeds[-1]}）、{steps} 步。"
        "随机量的数值只在该种子数下成立——配对噪声用系综内标准差估计，"
        "小 n 会低估噪声、放大信噪比。"
    )

    document.add_heading("6.1 E1：易感性的阶段结构成立", level=2)
    body(document, baseline_note)
    body(document,
         f"单调性违例 **{e1['monotone_violations']} 次**；阶段边界的最大跳变为 "
         f"**{fmt(e1['max_boundary_jump'], 8)}**（数值上可视为连续）；"
         "7 个阶段在检验点上的取值与理论设定一致（婴儿期按阶段起点检验，"
         "因为 0–1 岁完全落在边界过渡带内）。该结果不依赖随机性。")

    document.add_heading(f"6.2 E2：效力比与稳定性诊断（稳定强度 {e2_strength}）", level=2)
    amp_by_stage = {
        item["stage"]: item.get("amplification_factor")
        for item in e2.get("amplification", [])
    }
    stage_rows = []
    for stage in e2["per_stage"]:
        amp = amp_by_stage.get(stage["stage"])
        included = stage.get("ratio_included", not stage.get("structural_zero", False))
        stage_rows.append([
            stage["stage"],
            "是" if included else "否（结构性 0）",
            fmt(stage["staged_openness"]),
            fmt(stage["constant_openness"]),
            fmt(stage["openness_ratio"]),
            fmt(stage["observed_ratio"], 3),
            fmt(stage.get("observed_ratio_sd", 0.0), 3),
            fmt(stage.get("raw_observed_ratio", stage["observed_ratio"]), 3),
            fmt(amp, 2) if isinstance(amp, (int, float)) else "—",
        ])
    table(document,
          ["阶段", "进入比值链", "阶段化易感性", "恒定易感性", "易感性之比",
           "效力比", "效力比 SD", "原始效力比", "易感性比/效力比"],
          stage_rows)
    caption(document,
            f"表 1  阶段易感性的实际效力（阶段臂/恒定臂；稳定强度 {e2_strength}；"
            "配对比值；SD 为 seed 间标准差；成年阶段为结构性 0，不进入比值链）")
    ratio_chain = " → ".join(fmt(r, 3) for r in e2["ratios"])
    diagnostics = e2.get("diagnostics") or {}
    diag_parts = []
    for arm_key, arm_label in (("staged", "阶段臂"), ("constant", "恒定臂")):
        diag = diagnostics.get(arm_key)
        if diag:
            diag_parts.append(
                f"{arm_label}触界 {diag.get('clamped_fraction', 0.0):.2%}、"
                f"振荡 {diag.get('oscillation_fraction', 0.0):.1%}、"
                f"最大有效增益 {fmt(diag.get('max_effective_gain', 0.0), 3)}"
            )
    stability_text = "两臂均处于稳定区间" if e2.get("stable", True) else "存在失稳臂"
    diag_text = f"（{'；'.join(diag_parts)}）" if diag_parts else ""
    ratio_text = ratio_chain if ratio_chain else "—"
    body(document,
         f"**结论**：在稳定强度 {e2_strength} 下，{stability_text}{diag_text}；"
         f"进入比值链的未成年阶段效力比序列为 {ratio_text}。"
         f"效力比随阶段单调递减判定：**{'成立' if e2['ratio_decreasing'] else '不成立'}**；"
         "易感性低于基准的非成年阶段影响更弱判定："
         f"**{'成立' if e2['weaker_when_openness_below_half'] else '不成立'}**。")
    structural_stages = [
        row["stage"] for row in e2["per_stage"] if row.get("structural_zero")
    ]
    body(document,
         "**解读限定**：实际年龄 ≥ 18 岁时 role_switch=1 使成员不接收影响，"
         + (f"对应行（{'、'.join(structural_stages)}）按结构性 0 处理并排除出比值链；"
            if structural_stages else "因此成年阶段不进入比值链；")
         + "跨过 18 岁阈值的平移阶段 bin 会在未成年段/成年段处拆分为两行，"
           "未成年段保留真实观测进入比值链，成年段标记结构性 0。"
           "该口径见 R0 §6 D4；失稳或未达标的参数组合不作为机制结论证据。")
    amp_rows = [
        item for item in e2.get("amplification", [])
        if isinstance(item.get("amplification_factor"), (int, float))
    ]
    if amp_rows:
        amp_values = [float(item["amplification_factor"]) for item in amp_rows]
        body(document,
             f"**系数比与实测效力比的关系**：非结构性阶段中，易感性比/效力比的取值范围为 "
             f"{fmt(min(amp_values), 2)}–{fmt(max(amp_values), 2)}"
             "（<1 表示实测效力高于系数比，>1 表示低于）。二者差异反映亲子幸福差距、"
             "影响反馈与年龄构成等综合作用，不能简化为单一固定倍数或单一的负反馈解释。")

    document.add_heading("6.3 E3：阶段臂剂量-反应与适用边界", level=2)
    dose_rows = [
        [
            f"{p['strength']:g}",
            fmt(p["mean_abs_deviation"]),
            fmt(p["paired_noise"]),
            fmt(p["snr"], 2),
            f"{p['clamped_fraction']:.2%}",
        ]
        for p in e3["points"]
        if p["strength"] > 0
    ]
    table(document,
          ["影响强度", "平均偏离", "配对噪声", "信噪比", "边界钳位比例"],
          dose_rows)
    boundary = e3.get("boundary_test_strengths") or []
    caption(document,
            "表 2  阶段易感性臂的剂量-反应关系与边界钳位"
            + (f"（边界压力测试强度：{', '.join(f'{v:g}' for v in boundary)}）" if boundary else ""))
    clamp_limit = e3.get("clamp_limit", 0.01)
    clean = [p for p in e3["points"]
             if p["clamped_fraction"] < clamp_limit and p["strength"] > 0]
    clean_snrs = [p["snr"] for p in clean]
    bound_value = e3.get("clean_upper_bound")
    bound_text = f"{bound_value:g}" if bound_value is not None else "—"
    if clean:
        body(document,
             f"**结论**：E3 仅测试阶段易感性臂；在无显著钳位区间内"
             f"（强度 ≤ {bound_text}），剂量-反应关系"
             f"{'单调' if e3['monotone'] else '未保持单调'}，"
             f"信噪比在 {fmt(min(clean_snrs), 2)}–{fmt(max(clean_snrs), 2)} 之间。"
             "4–16 的高强度点是边界压力测试，不属于可信剂量-反应范围。")
    else:
        body(document,
             "**结论**：E3 仅测试阶段易感性臂；本次未找到无显著钳位的强度点，"
             "可信强度上限不适用。")
    first_clamped = next(
        (p for p in e3["points"] if p["clamped_fraction"] >= clamp_limit), None
    )
    if first_clamped is not None:
        clean_sorted = sorted(clean, key=lambda p: p["strength"])
        noise_jump = None
        if clean_sorted and clean_sorted[-1].get("paired_noise"):
            noise_jump = first_clamped["paired_noise"] / clean_sorted[-1]["paired_noise"]
        jump_text = (
            f"，配对噪声从 {fmt(clean_sorted[-1]['paired_noise'])} 跃升至 "
            f"{fmt(first_clamped['paired_noise'])}（{fmt(noise_jump, 1)} 倍）"
            if noise_jump is not None else ""
        )
        body(document,
             f"**一个重要的限定**：当影响强度达到 {first_clamped['strength']:g} 及以上时，"
             f"子代幸福有 **{first_clamped['clamped_fraction']:.0%} 的时间步触及取值边界**"
             f"{jump_text}，信噪比降到 {fmt(first_clamped['snr'], 2)}。"
             "此时剂量-反应关系不再可信；本机制在阶段臂上的可信强度上限为 "
             f"**{bound_text}**。")
    applicability = e3.get("applicability")
    if applicability:
        body(document, f"**适用范围**：{applicability}。")

    document.add_heading("6.4 E4：早期影响留下痕迹，但快速衰减", level=2)
    table(document,
          ["时间窗口", "偏离幅度", "配对噪声", "信噪比"],
          [["童年期", fmt(e4["childhood"]["mean_deviation"]),
            fmt(e4["childhood"]["paired_noise"]), fmt(e4["childhood"]["snr"], 2)],
           ["成年后", fmt(e4["adulthood"]["mean_deviation"]),
            fmt(e4["adulthood"]["paired_noise"]), fmt(e4["adulthood"]["snr"], 2)]])
    caption(document, "表 3  早期影响的滞后效应（阶段易感性臂）")
    e4_threshold = e4.get("persistence_snr_threshold", 1.0)
    p5_threshold = sens_summary.get("p5_snr_threshold", 2.0)
    adult_snr = fmt(e4["adulthood"]["snr"], 2)
    decay_text = f"{e4['decay_ratio']:.1%}"
    if e4.get("persists_into_adulthood"):
        body(document,
             f"**结论**：E4 使用存在性阈值 SNR>{e4_threshold:g}；成年后信噪比 {adult_snr} > "
             f"{e4_threshold:g}，早期影响在成年后仍可分辨，但效应已衰减到童年期的 "
             f"**{decay_text}**。")
    else:
        body(document,
             f"**结论**：E4 使用存在性阈值 SNR>{e4_threshold:g}；成年后信噪比 {adult_snr} "
             f"未超过阈值，早期影响在成年后未检测到稳健残留；效应衰减到童年期的 "
             f"**{decay_text}**。")
    body(document,
         f"E4 的 SNR>{e4_threshold:g} 是有意采用的「是否存在残留」阈值；敏感性分析 P5 "
         f"另用更严格的 SNR>{p5_threshold:g} 判据，两者差异不属于口径冲突。"
         "这符合模型的均值回归设定：家庭影响会改变轨迹的水平，但不会永久改变系统的回归目标。")
    e4_diag = e4.get("diagnostics") or {}
    if e4_diag:
        body(document,
             f"**稳定性诊断**：阶段臂触界比例 {e4_diag.get('clamped_fraction', 0.0):.2%}、"
             f"最大有效增益 {fmt(e4_diag.get('max_effective_gain', 0.0), 3)}、"
             f"稳定={'是' if e4_diag.get('stable') else '否'}；"
             "失稳或高钳位条件下滞后效应不作解释。")
    body(document,
         "**这一发现对政策解读很重要**：如果目标是改变长期结果，"
         "仅靠一次性的影响干预可能不足，需要持续投入或改变回归目标本身。")

    document.add_heading("七、敏感性分析与稳健性", level=1)
    summary = sens_summary
    shifts = sorted({float(item["shift"]) for item in sens.get("p2_p3", [])})
    scales = sorted({float(item["scale"]) for item in sens.get("p2_p3", [])})
    strengths = sorted({float(item["strength"]) for item in sens.get("p5", [])})
    p23_n = len(sens.get("p2_p3", []))
    p5_n = len(sens.get("p5", []))
    p2_unstable = summary.get("p2_unstable") or []
    p5_unstable = summary.get("p5_unstable") or []

    def _range_text(values: list[float], fmt_spec: str) -> str:
        if not values:
            return "—"
        if len(values) == 1:
            return format(values[0], fmt_spec)
        return f"{format(values[0], fmt_spec)} ~ {format(values[-1], fmt_spec)}"

    body(document,
         "由于易感性的取值与阶段年龄边界都不是实证测量值，必须检验结论对它们的依赖。"
         f"本研究扰动了三类参数（每个组合 {len(sens['seeds'])} 个种子）：")
    table(document,
          ["被扰动参数", "扰动范围", "扰动理由"],
          [["阶段边界平移", f"{_range_text(shifts, '+g')} 年", "埃里克森未给出精确年龄边界"],
           ["易感性整体缩放", _range_text(scales, ".2f"), "阶段取值属理论解读，非测量值"],
           ["影响强度", " / ".join(f"{v:g}" for v in strengths), "机制强度本身未知"]])
    stability_note = (
        f"；E2/P2 使用稳定强度 {summary.get('e2_strength'):g}"
        if summary.get("e2_strength") is not None else ""
    )
    excluded_note = (
        f"；失稳组合（{len(p2_unstable)} 组 P2/P3、{len(p5_unstable)} 组 P5）已从对应判定中排除"
        if (p2_unstable or p5_unstable) else ""
    )
    body(document,
         f"对 {p23_n} 组（平移 × 缩放）以及 {p5_n} 组（再叠加强度）参数组合逐一重跑全部检验"
         f"（P2/P3 阶段分箱随平移后的边界重新分层，并按实际 18 岁阈值拆分未成年/成年段"
         f"{stability_note}{excluded_note}）：")
    robustness = summary["robustness"]
    keys = {"P1": "p1_all_pass", "P2": "p2_all_pass", "P3": "p3_all_pass", "P4": "p4_all_pass"}
    tally_rows = []
    for claim, tally in summary["tallies"].items():
        code = claim.split()[0]
        ok = (robustness.get(keys[code]) if code in keys
              else robustness.get("p5_pass_rate") == 1.0)
        tally_rows.append([claim, tally.replace("/", " / "), "稳健" if ok else "**不稳健**"])
    table(document, ["结论", "成立组合数", "判定"], tally_rows)
    caption(document, "表 4  五条结论在参数组合下的稳健性（失稳组合已排除出对应判定）")
    imperfect = []
    for claim, tally in summary["tallies"].items():
        got, total = (int(part) for part in tally.split("/"))
        if got < total:
            imperfect.append((claim.split()[0], got, total))
    p5_den = next(
        (int(tally.split("/")[1]) for claim, tally in summary["tallies"].items()
         if claim.startswith("P5")),
        0,
    )
    if imperfect:
        body(document,
             "**必须如实说明的限定**：并非全部结论在所有组合下都成立——"
             + "；".join(
                 f"{code} 在 {total} 个组合中有 {total - got} 个失效"
                 for code, got, total in imperfect
             )
             + "。报告时应给出具体组合数，而不是笼统声称「全部成立」。")
    else:
        body(document,
             "**稳健性结论**：在纳入判定的稳定参数组合内，表 4 所列结论均达到预注册标准；"
             + (f"但 P5 仅对 {p5_den}/{p5_n} 个稳定组合判定，"
                f"{len(p5_unstable)} 个失稳组合被排除，不能把全部 {p5_n} 组都视为有效证据。"
                if p5_unstable else "未发现需要排除的失稳组合。"))
    p2_failures = summary.get("p2_failures") or []
    if p2_failures:
        body(document, "P2 的稳定区间失效组合（比值序列）：" + "；".join(
            f"shift={item['shift']:+.1f}/scale={item['scale']:.2f}（"
            + " → ".join(fmt(value, 3) for value in item.get("ratios", [])) + "）"
            for item in p2_failures
        ) + "。")
    else:
        body(document, "P2 在稳定区间内无失效组合。")
    if p2_unstable:
        body(document,
             "P2/P3 失稳组合（有效增益或触界越界，不作为效力比反转证据）："
             + "；".join(
                 f"shift={item['shift']:+.1f}/scale={item['scale']:.2f}"
                 for item in p2_unstable
             ) + "。")
    p5_stats = summary.get("p5_adult_snr") or {}

    def _p5_num(value):
        return fmt(value, 2) if isinstance(value, (int, float)) else "—"

    if p5_stats:
        body(document,
             f"P5 的判据是成年窗口 SNR > {summary.get('p5_snr_threshold'):g}"
             f"（E4 的存在性判据为 SNR>1，两者有意区分）；稳定组合的实际成年 SNR "
             f"min/median/max 为 {_p5_num(p5_stats.get('min'))} / "
             f"{_p5_num(p5_stats.get('median'))} / {_p5_num(p5_stats.get('max'))}。"
             f"次要口径 SNR>{summary.get('p5_strict_snr_threshold'):g} 的通过率为 "
             f"{summary.get('p5_strict_pass_rate', 0) * 100:.0f}%。")
    if p5_unstable:
        unstable_by_strength = sorted({float(item.get("strength", 0.0)) for item in p5_unstable})
        body(document,
             f"P5 失稳组合共 {len(p5_unstable)}/{p5_n} 组（强度 "
             + "、".join(f"{v:g}" for v in unstable_by_strength)
             + " 中包含失稳组合），已排除出通过率；其意义是超出稳定区间后结果不可解释，"
               "而不是机制失败。")
    upper = summary.get("clean_upper_bound_range") or []
    upper_text = (
        "、".join(f"{value:g}" for value in upper)
        if upper else "—"
    )
    body(document,
         f"**适用边界**：阶段臂可信强度上限在参数空间中取值为 {upper_text}；"
         "扰动参数会改变适用边界的数值位置，并可在个别组合下改变结论。"
         "任何具体定量门槛都必须附带参数条件，失稳组合不能作为「效力比反转」或机制否定的证据。")

    document.add_heading("八、可约性的条件性结果", level=1)
    red_seeds = red.get("seeds") or [red.get("seed")]
    fit_settings = red.get("fit_settings", {})
    fixed_income = fit_settings.get("fixed_params", {}).get("income")
    n_starts = fit_settings.get("n_starts")
    full_r2 = {code: cond["reducibility"]["full"]["r_squared"]
               for code, cond in red["conditions"].items()}

    def _r2(value):
        return fmt(value, 3) if isinstance(value, (int, float)) else "—"

    body(document,
         "研究最初的设计是用「低维常系数微分方程的拟合优度」来检验机制，"
         "预期是「机制越复杂，方程拟合越差」。但单 seed、单起点的 R² 会被优化器初值主导，"
         "不能直接支撑这个结论；因此本节报告多起点、多种子的分布，并预先写定判定规则。")
    settings = f"{len(red_seeds)} 个种子"
    deterministic = fit_settings.get("deterministic_starts")
    if deterministic:
        settings += f"、确定性起点 {deterministic}"
    if n_starts is not None:
        settings += f"、fit_robust {n_starts} 个随机起点"
    if fixed_income is not None:
        settings += f"、固定 income={fixed_income:g}"
    body(document,
         f"在 {settings} 的设置下，全窗口中位 R² 分别为 "
         + "、".join(f"{code}={_r2(value)}" for code, value in full_r2.items())
         + "。")
    for verdict in red.get("verdicts", []):
        body(document,
             f"预先写定的检验「{verdict.get('claim', '')}」："
             f"{'成立' if verdict.get('passed') else '不成立'}。")
    weak = red.get("weak_fit_windows") or []
    if weak:
        body(document, "描述性弱拟合窗口（中位 R² < 0.5）：" + "；".join(
            f"{item['condition']} {item['window']}={_r2(item['r_squared'])}"
            for item in weak
        ) + "。")
    influence_overall = {
        code: cond.get("influence", {}).get("overall", {})
        for code, cond in red["conditions"].items()
    }
    if any(isinstance(values.get("temporal_std"), (int, float))
           for values in influence_overall.values()):
        def _num(value):
            return fmt(value, 4) if isinstance(value, (int, float)) else "—"

        body(document,
             "易感性变异指标拆分为成员内时间 std（temporal_std）与同一时刻成员间 std"
             "（cross_sectional_std），并排除 t=0 初始记录帧；全窗口中位为："
             + "；".join(
                 f"{code}（时间σ={_num(values.get('temporal_std'))}，"
                 f"截面σ={_num(values.get('cross_sectional_std'))}）"
                 for code, values in influence_overall.items() if values
             ) + "。")
    conclusions = {
        "supported": "在给定设置下，C2/C3 的全窗口可约性低于 C1，且分段拟合能恢复；原不可约假设得到支持。",
        "partial_full_window_only": "只有全窗口差异得到支持，分段未恢复；结论只能限于全窗口。",
        "partial_stage_only": "全窗口差异未得到支持，但分段拟合有恢复；结论只能限于窗口层面。",
        "not_supported": "在给定设置下未观测到 C2/C3 相对 C1 的一致劣化；不能把「常系数 ODE 无法刻画」作为无条件结论。",
    }
    body(document, "**结论**：" + conclusions.get(
        red.get("conclusion"), "结果见上表；不对可约性作无条件陈述。"))
    body(document,
         "因此，可约性必须和**拟合设置**（起点数、固定参数、seed 数）与**窗口**一起报告；"
         "单点 R² 不足以支持「可约/不可约」的二元判断。")
    body(document,
         '附带的方法论提示：**度量选择比模型选择更容易出错。** '
         '本研究在度量上犯过多次错误（跨种子比较、把影响量等同于易感性、'
         '用拟合优度检验机制、把跨成员差异误读为时间变异），每一次都先表现为'
         '「结论不成立」或误导性图表，直到检查度量本身才定位到问题。')

    document.add_heading("九、研究局限", level=1)
    document.add_heading("9.1 方法层面的局限", level=2)
    bullet(document, '**仿真是方法性探索，不是政策效果评估。** 本文不提供任何因果效应估计，'
                     '所有政策含义都是待检验的假设。')
    bullet(document, '**缺乏实证数据校验。** 模型的行为未与任何家庭追踪数据比对，'
                     '因此模型输出的绝对水平没有经验意义，只有结构性对比有意义。')
    tally_text = "；".join(
        f"{claim.split()[0]}={tally}" for claim, tally in sens_summary.get("tallies", {}).items()
    )
    bullet(document, '**参数部分来自理论解读。** 易感性的阶段取值、阶段年龄边界、影响强度'
                     '均非实证测量值。敏感性分析在当前参数组合下的 tally 为：'
                     + tally_text + '；失稳组合已排除出对应判定。'
                     '因此结论应限定在结构性与适用边界层面，定量门槛依赖参数。')
    document.add_heading("9.2 模型层面的局限", level=2)
    bullet(document, '**影响是单向下行的。** 目前只实现「年长成员影响年幼成员」。'
                     '成年子代虽会转为施加影响一方，但缺乏作用对象（父母不再被影响）；'
                     '配偶之间的相互影响、同伴影响也未建模。'
                     '因此「家庭」作为作用单元只覆盖了代际下行通道。')
    bound_desc = f"{clean_bound:g}" if clean_bound is not None else "—"
    bullet(document, f'**高影响强度下机制失效。** 在阶段臂上，当影响强度超过可信上限 '
                     f'{bound_desc} 时，状态量被反复截断在边界，模型行为不再可信。'
                     '这不影响可信区间内的结论，但限制了机制可表达的强度范围；'
                     'E3 的 4–16 高强度网格只用于边界压力测试。')
    bullet(document, '**健康动态缺乏实证标定。** 健康的衰减结构是建模选择'
                     '（朝下限渐近并受年龄加速），其参数未与健康流行病学数据比对。')
    bullet(document, '**家庭结构同质。** 主要实验使用三代同堂的完整家庭；'
                     '单亲家庭、隔代抚养、重组家庭等结构仅在情景对比中部分涉及。')
    document.add_heading("9.3 伦理与解释边界", level=2)
    bullet(document, '本研究模拟的是抽象的家庭过程，**不涉及任何真实个体数据**，'
                     '无隐私与知情同意问题。')
    bullet(document, '模型中的「家庭影响」是统计意义上的传导，'
                     '**不应被解读为对具体家庭养育方式的评判**。'
                     '易感性下降不等于「父母失去作用」，而是影响的形式与来源发生变化。')
    bullet(document, '政策建议部分刻意保守：所有表述均为「值得检验的假设」'
                     '而非「应当采取的措施」。仿真结果不足以支撑政策主张，'
                     '这是本研究明确划定的边界。')

    document.add_heading("十、政策意涵与待检验假设", level=1)
    body(document, '在承认上述局限的前提下，本研究的形式化结果指向以下**待检验假设**：')
    table(document,
          ["编号", "假设", "对应的实证检验设计"],
          [["H1", "亲职支持类政策的相对效果依赖子代所处发展阶段；在易感性较高的阶段投放，"
                  "单位投入的效果更大。", "利用亲职项目年龄准入上的断点做断点回归"],
           ["H2", "随着子代进入青春期，提高「父母影响能力」类政策的边际效果下降；"
                  "此时收入支持类政策的相对重要性上升。", "比较不同年龄段家庭在两类政策下的子代结果差异"],
           ["H3", "早年家庭影响会留下可测痕迹，但衰减较快；若目标是改变长期轨迹，"
                  "需要持续投入而非一次性干预。", "长期追踪数据中的效应衰减曲线估计"],
           ["H4", "家庭经济压力对子代的影响强于对成年成员的影响。",
            "家庭压力模型框架下的中介效应分析"]],
          widths=[40, 220, 190])
    body(document,
         '这些假设的共同特点是可以被实证数据否定。这是本研究相对纯理论讨论的价值所在：'
         '它把「什么时候投入更好」这个政策争论，转化为一组可操作的、带方向的假设。')

    document.add_heading("十一、下一步工作", level=1)
    body(document, '按优先级排列：')
    table(document,
          ["优先级", "工作内容", "目的"],
          [["高", "用家庭追踪数据标定关键参数（易感性阶段取值、收入基准、压力传导系数）",
            '把模型从「结构正确」推进到「量级可信」'],
           ["高", "实现双向影响（成年子代对父母的反向影响、配偶互影响）",
            "补全家庭作为作用单元的双向通道"],
           ["中", "政策情景对比实验（收入支持 × 亲职支持 × 投放时机）",
            "把 H1–H2 变成可报告的定量对比"],
           ["中", "与定性研究结合（家庭访谈）校准机制假设",
            "弥补纯定量仿真与家庭实际经验之间的距离"],
           ["低", "扩展到多样化家庭结构（单亲、隔代、重组）",
            "提高模型对政策靶向差异的适用性"]],
          widths=[50, 250, 150])

    document.add_page_break()
    document.add_heading("附录 A  复现方式", level=1)
    body(document, '全部代码与实验脚本位于项目仓库，可按以下命令复现：')
    for command in [
        'pip install -e ".[dev]"                         # 含测试依赖',
        "python -m family_abm.web                       # 启动交互式仪表板",
        "python experiments/mechanism_validation.py     # 四项机制检验（E1–E4）",
        "python experiments/sensitivity_analysis.py --seeds 6  # 参数敏感性分析（阶段分箱随平移）",
        "python experiments/life_stage_reducibility.py --seeds 3 --n-starts 8  # 可约性实验（多起点/多种子）",
        "python -m pytest tests/                        # 全部自动化检验",
    ]:
        paragraph = document.add_paragraph(style="No Spacing")
        _write_rich(paragraph, command, mono=True, convert_quotes=False)
    body(document, '结果数据与图表见 experiments/results/ 目录（JSON 结构化结果 + PNG 图）。')

    document.add_heading("附录 B  工程验证记录", level=1)
    body(document,
         '为保证结果可信，项目在工程层面做了以下工作。这些工作不改变研究结论，'
         '但决定了结论是否可被他人复核。')
    table(document,
          ["项目", "状态"],
          [["自动化检验", "全部通过（机制、可复现性、数据契约、打包、文档一致性）"],
           ["可复现性", "同一随机种子跨进程结果逐点一致；默认参数固定，无需手动播种"],
           ["基线快照", "默认配置的行为已固化，任何改动会显式暴露"],
           ["代码检查", "静态检查通过"],
           ["已知缺陷", "README「说明与限制」与 R0 研究决策记录逐条列出，未隐藏"]],
          widths=[110, 330])
    body(document,
         '其中「已知缺陷」一栏需要特别说明：本研究把未解决的问题与已解决的问题并列记录，'
         '包括本报告第八节的可约性条件性结果和 R0 中冻结的公式/归一化口径。'
         '这既是可复核性的要求，也避免把探索性结论呈现为确定性发现。')

    return document


def main() -> int:
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    document = build()
    document.save(OUTPUT)
    print(f"已生成: {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
