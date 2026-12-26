# Family ABM — 家庭社会小生境智能体建模框架

[![CI](https://github.com/C1rcleW/NICHE-sim-Framework/actions/workflows/ci.yml/badge.svg)](https://github.com/C1rcleW/NICHE-sim-Framework/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-green)](LICENSE)
[![Code style](https://img.shields.io/badge/lint-ruff-000000)](https://github.com/astral-sh/ruff)

一个模块化、可复用的**智能体建模（Agent-Based Model）框架**，用于模拟家庭社会小生境（Social Micro-Niches）。集成代际影响机制、兰彻斯特型 ODE 拟合、交互式 Web 仪表板，面向计算社会学与交叉科学研究。

**研究问题**：家庭内部的代际影响强度随子代发展阶段系统性下降。这种变化如何影响子代的长期结果？含有时变影响系数的家庭动力学，能否被低维方程刻画？

> **项目定位**：研究型作品集与方法探索，不是政策效果评估，也不声称达到论文级因果识别。
> 重点是完整可运行的研究流程、可复核的局限说明，以及可演示的微观干预编排。
>
> 完整的研究设计（理论框架、四项可证伪检验、敏感性分析、政策意涵）见
> [`docs/研究设计文档.docx`](docs/研究设计文档.docx) 与
> [`docs/研究设计.md`](docs/研究设计.md)。README 讲**怎么用**，设计文档讲**研究什么**。
>
> **R0 研究决策记录**：[`docs/R0-研究决策记录.md`](docs/R0-研究决策记录.md)。
> 0.1.x 冻结记录保留 §1–§5；§6 已记录 0.3.0 的记录/时间语义重整（D2 经济压力步前预计算、
> D4 易感性每步刷新与成年结构性 0、happiness 使用更新后的 stress、`dt_months` 仅接受 1.0 等）。
> 影响公式仍沿用 0.1.x 的归一化加权平均 + share 口径，早期乘积式不在当前版本修改。

---

## 核心功能

- **代际影响机制** — 影响量 = 影响强度 × 易感性(年龄) × (1/未成年成员数) × (加权平均来源幸福 − 自身幸福)；易感性随埃里克森阶段阶梯下降，子代成年后转为施加影响一方（公式口径见 R0 记录）
- **多层次仿真** — 家庭包含多个成员智能体，每人拥有独立的人格、年龄轨迹、教育、收入、健康、情绪状态
- **交互式仪表板** — FastAPI + Plotly.js，内置中英文双语，在浏览器中完成仿真配置、运行、拟合、可视化全流程
- **ODE 拟合** — 7 种内置兰彻斯特型社会动力学模型（竞争、影响、幸福-压力平衡等），支持多起点鲁棒优化和差分进化全局搜索
- **可复现** — 注入随机种子后，同一 seed 跨进程、跨机器结果逐点一致
- **机器学习接口** — 状态记录 → DataFrame → 特征提取，输出可直接对接 sklearn / PyTorch 工作流
- **小生境模型** — 将智能体映射到四维社会空间（经济 / 文化 / 社会 / 情感），计算生境距离与重叠度
- **参数可调** — 27 个动力学参数（含两个政策杠杆）在仪表板中配置

---

## 快速开始

```bash
# 1. 安装
pip install .

# 2. 启动 Web 仪表板（自动打开浏览器）
python -m family_abm.web

# 3. 或从命令行运行示例
python examples/simple_family.py        # 基础仿真
python examples/ml_ready.py             # ML 特征提取
python examples/fitting_viz_demo.py     # 拟合 + 可视化
```

开发模式请用 `pip install -e ".[dev]"`（可编辑安装，含测试依赖）。

> `examples/fitting_viz_demo.py` 的网络图需要可选 `[viz]` extra
> （`pip install "family_abm[viz]"`）；未安装时示例会打印提示并跳过该图。

---

## 实验结果

四项机制检验与一轮参数敏感性分析的完整结果见
[`docs/experiments.md`](docs/experiments.md)（从 `experiments/results/*.json`
自动派生）。README、研究设计与派生表中的关键数字由 `tests/test_experiment_numbers.py`
和 `tests/test_research_doc_numbers.py` 对结果 JSON 强制校验。参数含义与检验设计见设计文档。

> 结果基线：机制验证与敏感性分析均为 **6 个种子**（1000–1005）、300 步。
> 种子数是结论的一部分——`paired_noise` 用系综内标准差估计，小 n 会低估噪声、
> 放大信噪比。**换用不同种子数时结论会变**，详见 `docs/experiments.md`。
>
> 可约性实验为 **3 个种子**（42–44）、240 步，固定 `income=1.0`，
> 使用确定性起点 + 8 个随机起点的多起点拟合。

复现结果文件：

```bash
python experiments/mechanism_validation.py --seeds 6 --steps 300 \
  --json experiments/results/mechanism_validation.json \
  --plot experiments/results/mechanism_validation.png
python experiments/sensitivity_analysis.py --seeds 6 --steps 300 \
  --json experiments/results/sensitivity_analysis.json \
  --plot experiments/results/sensitivity_analysis.png
python experiments/life_stage_reducibility.py --steps 240 --seeds 3 --n-starts 8 \
  --json experiments/results/life_stage_reducibility.json \
  --plot experiments/results/life_stage_reducibility.png
```

**机制验证**（`experiments/mechanism_validation.py`）

![机制验证](experiments/results/mechanism_validation.png)

- **E1** 易感性阶段结构：单调性违例 **0** 次，阶段边界跳变 2.5×10⁻⁵（曲线连续）
- **E2** 稳定强度 1.0 下，两臂触界比例均为 **0%**（恒定臂振荡 12.0%、阶段臂 7.2%，两臂最大有效增益 0.50，均稳定）；
  实际年龄 ≥18 岁的成年阶段按结构性 0 排除出比值链，未成年阶段效力比
  （seed 内比值再平均）为 **1.147 → 0.985 → 0.817**（学前期 → 青春期；学前期 SD 0.042）。
  阶段分箱随 `stage_shift_years` 平移，并在实际 18 岁阈值处拆分为未成年段/成年段
- **E3** 仅测试阶段易感性臂：无钳位区间内剂量-反应单调（信噪比 4.79 → 3.60），
  **可信强度上限为 4**；强度 ≥ 8 属于边界压力测试（8 时约 49%、16 时约 55% 时间步触及取值边界），
  不作为可信剂量-反应范围
- **E4** 早期影响在成年后仍可分辨（成年 SNR **3.12** > 存在性阈值 1），
  但已衰减到童年期的 **5.9%**；敏感性 P5 使用更严格的成年 SNR>2 判据

**敏感性分析**（`experiments/sensitivity_analysis.py`）

![敏感性分析](experiments/results/sensitivity_analysis.png)

在 25–75 个参数组合下（E2/P2 使用稳定强度 1.0；P2/P3 阶段分箱按实际 18 岁阈值拆段）：

| 结论 | 成立组合数 |
|---|---|
| P1 易感性阶梯单调且连续 | 25/25 |
| P2 效力比随阶段单调递减 | 25/25 |
| P3 易感性<0.5 的阶段影响更弱 | 25/25 |
| P4 剂量-反应单调且信噪比>2 | 25/25 |
| P5 成年后留痕（成年 SNR>2） | 42/42 |

P2/P3 在稳定参数组合下无失效组合；有效增益 ≥1 或触界比例过高的组合会被标记为失稳区间，
不参与 P2/P3/P5 判定或单调性结论。
P5 在稳定性诊断下仅对 **42/42** 个稳定组合判定（共 75 组，另有 33 组因强度 2/4 下有效增益或触界越界被排除），
因此 **并非在所有参数组合下成立**；稳定组合的成年 SNR 为 **2.95–3.58**（中位 3.07），
若收紧到 SNR>3 则通过率为 **71%**。
扰动参数不改变机制的结构性方向，但会改变适用边界的数值位置
（阶段臂可信强度上限在 **2–8** 之间移动）。报告结论时应给出具体组合数与参数条件，
而不是笼统声称全部成立。

**可约性的条件性结果**（`experiments/life_stage_reducibility.py`）

![可约性检验](experiments/results/life_stage_reducibility.png)

在 3 个种子、确定性起点 + `fit_robust` 8 个随机起点、固定 `income=1.0` 的设置下，
全窗口中位 R² 为 **C0=0.743、C1=0.673、C2=0.859、C3=0.892**。
预先写定的 H1（C2/C3 全窗口低于 C1）与 H2（分段恢复）均不成立；
成年后窗口 B 对 C1（0.024）与 C2（0.025）仍是弱拟合，C3 恢复到 0.457，C0 为 0.696。
因此**不能把“常系数 ODE 无法刻画家庭聚合动力学”写成无条件结论**：
可约性依赖拟合设置与观测窗口；当前证据只支持“成年窗口对部分消融条件仍难拟合”。

易感性变异指标已拆分为成员内时间 std（`temporal_std`）与同一时刻成员间截面 std
（`cross_sectional_std`），并排除 t=0 初始帧：C0/C2/C3 的时间 std 均为 **0.0435**、
截面 std 均为 **0.0905**（反映随年龄刷新的真实阶段变化与成员年龄差）；C1 恒定 0.50 时
时间与截面 std 均为 **0**；C0/C2/C3 的平均 `|influence_received|` 分别为
**0 / 0.0065 / 0.0028**（C1 为 0.6673）。

---

## 仓库结构

```
family_abm/
├── core/            # 框架核心：Agent / Environment / Scheduler / Simulation
├── family/          # 家庭层：成员、家庭、关系、角色、代际影响机制
├── niche/           # 小生境：四维社会空间、资源
├── fitting/         # 兰彻斯特型 ODE 模型与拟合器
├── ml/              # 状态记录与特征提取
├── viz/             # matplotlib 可视化
└── web/             # FastAPI 后端 + 前端资源（模板 / CSS / JS）

experiments/         # 研究实验脚本与结果（JSON + PNG）
tests/               # 自动化检验（机制、可复现性、数据契约、打包、文档一致性）
tools/               # 基线快照、安装验证、前端行为检查、文档生成
docs/                # 研究设计文档 + 从结果 JSON 派生的实验数据表（experiments.md）
baseline/            # 默认配置的行为快照（改动会显式暴露）
audits/              # 历史审查报告（过程记录，非研究成果）
examples/            # 可直接运行的示例脚本
```

**数字的真源**：实验结论的所有数字都在 `experiments/results/*.json`。
`docs/experiments.md` 由 `tools/export_experiment_tables.py` 从这些 JSON 派生，
README 与设计文档引用同一批数字，`tests/test_experiment_numbers.py` 强制三者一致——
改动代码后若忘记重跑实验或更新文档，测试会失败。

---

## 使用指南

### Web 仪表板

```bash
python -m family_abm.web
# → http://127.0.0.1:8520
```

| 标签页 | 功能 |
|--------|------|
| **Setup（设置）** | 配置家庭与成员、仿真步数、随机种子、以及 27 个动力学参数。点击 *Run Simulation* 运行。 |
| **Charts（图表）** | 交互式时间序列图 + 生境空间散点图；默认 `social` 缺失时自动回退到可用维度并提示。 |
| **Fitting（拟合）** | 选择 ODE 模型，拟合仿真数据，查看 R² 与参数估计值。 |
| **Network（网络）** | 家庭关系网络图（情感、信任、冲突可视化）。|

右上角 ⚙ 按钮切换 **English / 简体中文**

![仪表板总览](docs/screenshots/dashboard.png)

![拟合页](docs/screenshots/fitting.png)

![家庭关系网络](docs/screenshots/network.png)

> 截图由 `tools/capture_dashboard_screenshots.py` 从当前版本生成；成员层没有
> `social_capital`，生境图会自动改用 `economic × emotional` 并显示缺失维度提示。

拟合页的几点说明：

- 抽象模型（`square_law`、`influence` 等）的状态名与 ABM 列名没有默认对应关系，
  需要显式指定 `state_mapping`；API 会给出候选映射，但 `mapping_kind='auto'` 的候选仅用于展示，
  界面上置灰并要求人工确认/手动指定，不会静默提交；`wellbeing` 的原生默认映射可直接拟合
- `R²` 允许为负（表示模型结构不适合当前状态列），`Converged` 只表示优化器正常结束
- 参数被边界钉住或解未能成功积分时，页面会给出告警
- 参数输入范围与服务端校验共享 `family_abm/parameters.py`；`influence_strength` 上限为 16
  以覆盖 E3 边界压力测试网格，≥8 时页面提示状态会触及取值边界（可信上限见实验结果）

### Python API

```python
from family_abm import (
    Environment, Simulation, Scheduler,
    FamilyMember, Household, StateRecorder,
    make_fitter, wellbeing_balance, solve_model,
    plot_timeseries, plot_fit_diagnostics,
)

# 构建仿真（先注入 RNG，再构造智能体）
env = Environment()
sim = Simulation(env, scheduler=Scheduler("sequential"), seed=42)
hh = Household(name="张", household_id="zhang", environment=env)
env.add_agent(hh)
hh.add_member(FamilyMember(name="父亲", age=35, role_name="parent", agent_id="father", environment=env))
hh.add_member(FamilyMember(name="儿子", age=8, role_name="child", agent_id="son", environment=env))

# 运行
recorder = StateRecorder(record_agents=True)
sim.add_recorder(recorder)
sim.run(120)

df = recorder.to_dataframe()

# 拟合幸福-压力模型
fitter = make_fitter("wellbeing")
fitter.fit_robust(df)
print(fitter.summary())

# 可视化
plot_timeseries(df)
plot_fit_diagnostics(df, fitter)
```

`to_dataframe()` 返回宽表，缺失值保持为 `NaN`——不同 agent 类型拥有的状态列不同
（`Household` 没有 `state_happiness`，成员没有 `state_total_income`），
这些 NaN 表示"该 agent 没有这个状态"，拟合与绘图都会逐列跳过它们。
需要聚合表格时用 `recorder.to_statistics_dataframe()`。

`FeatureExtractor.extract_features()` **不填 0**：它按完整案例过滤，X 与 y 用同一
掩码对齐。填 0 会把"该 agent 没有这个状态"伪造成真实观测——这正是宽表保留 NaN 的原因。

### 微观干预工程层（Phase 1）

> 该层已包含在 0.2.0 wheel 中。

干预是显式、可调度、可审计的对象；没有干预时默认动力学与基线不变。
Phase 1 只提供编排层，不内置具体干预类型或家庭生命周期事件。

```python
from family_abm import Intervention, InterventionRegistry, Simulation

registry = InterventionRegistry()

def record_marker(intervention, env, step):
    # handler 可读取 env、按 target/params 作用于家庭或成员
    return {"step": step, "dose": intervention.dose}

registry.register("marker", record_marker)
sim = Simulation(
    env, seed=42,
    intervention_registry=registry,
    interventions=[Intervention(
        id="marker-1", kind="marker", start_step=10, end_step=20, dose=1.0,
    )],
)
# sim.step() 的固定阶段：
# pre_step → pre_interventions → apply → post_interventions
# → pre_influence → influence → post_influence
# → pre_agent_step → agent step → post_agent_step → record → post_step
```

审计记录通过 `recorder.get_data()["interventions"]` 读取，也可用
`recorder.to_interventions_dataframe()` 或 `to_csv(level="interventions")` 导出。
干预审计不改变 agent 状态宽表的列契约。

---

## 代码结构（模块细节）

```
family_abm/
├── core/              # 核心引擎：Agent, Environment, Scheduler, Simulation
├── family/            # 家庭模型：FamilyMember, Household, Relationship, Roles
├── niche/             # 生境模型：MicroNiche, ResourceBundle, InfluenceRelation
├── ml/                # ML 集成：StateRecorder, FeatureExtractor
├── fitting/           # 7 种兰彻斯特型 ODE 模型 + ABMFitter
│   ├── lanchester.py  #   模型定义与求解器
│   └── fitter.py      #   ABMFitter（fit_robust / fit_global）、make_fitter
├── viz/               # 静态可视化（matplotlib）：时间序列、相图、生境、网络、拟合诊断
├── web/               # FastAPI 仪表板 + Plotly.js
│   ├── __main__.py    #   启动入口：python -m family_abm.web
│   ├── app.py         #   REST API
│   ├── templates/     #   HTML（data-i18n 双语支持）
│   └── static/        #   CSS + JS
└── __init__.py
```

---

## 智能体动力学

每个 `FamilyMember` 经历 **学龄前 → 儿童 → 学生 → 成人 → 老年** 五个生命阶段。内部状态每步更新：

| 变量 | 驱动机制 |
|------|---------|
| **教育** | 年龄依赖的学习速率，饱和于 1.0 |
| **收入** | `基础值 × (1 + 教育加成 × 受教育水平) × 年龄曲线 × 角色乘数` |
| **健康** | 基础衰减 + 年龄加速衰减，受教育水平减缓 |
| **压力** | 基础压力 + 工作负荷，受神经质人格放大，自然衰减 |
| **幸福** | 均值回归：`目标值 = 基底 + 健康权重×健康 + 收入权重×收入 + 教育权重×教育 − 压力惩罚×压力` |
| **精力** | 恢复-消耗循环 |
| **影响** | 代际影响存量：成年成员持有"养育能力"，随持续投入缓慢衰减；未成年成员为 0，成年后获得 |

27 个动力学参数按组暴露：Education 1 ／ Income 4 ／ Health 3 ／ Stress 4+2 ／
Happiness 6 ／ Noise 1 ／ Influence 6（含两个政策杠杆与两个形状参数），在 Setup 标签页配置后于 Run 时生效。

---

## 代际影响与生命阶段

家庭成员之间存在影响传导：年长成员把年幼成员拉向自己的状态，

```
影响量 = 影响强度 × 易感性(年龄) × (1 / 未成年成员数)
         × (加权平均来源幸福感 − 自己幸福感)

加权平均来源幸福感 =
    Σ(关系权重 × 来源养育能力 × 来源健康 × 来源幸福感)
    / Σ(关系权重 × 来源养育能力 × 来源健康)
```

- **关系权重**取自 `Relationship.influence_weight()`（信任、权力、情感）并扣除冲突
- **来源养育能力**是成年成员的 `influence` 存量，随持续投入缓慢衰减
- **来源健康**参与来源间的相对加权；在单来源或同质来源时，其绝对大小不改变影响量
- 该归一化口径在 R0 §3 中冻结为 0.1.x 的研究定义；0.3.0 的记录/时间语义重整见
  R0 §6（D2 经济压力步前预计算、D4 易感性每步刷新与成年结构性 0 等），
  早期乘积式不在当前版本修改。详见 [`docs/R0-研究决策记录.md`](docs/R0-研究决策记录.md)

**易感性借用埃里克森心理社会发展阶段**，随年龄阶梯下降，阶段边界处线性过渡
（避免人为的动力学间断）：

| 阶段 | 年龄 | 易感性 | 主要影响来源 |
|---|---|---|---|
| 婴儿期 | 0–1 | 0.95 | 养育者 |
| 幼儿期 | 1–3 | 0.85 | 养育者 |
| 学前期 | 3–6 | 0.75 | 养育者 |
| 学龄期 | 6–12 | 0.50 | 同伴 |
| 青春期 | 12–18 | 0.28 | 同伴 |
| 成年早期 | 18–40 | 0.15 | 伴侣 |
| 成年中期后 | 40+ | 0.10 | 自身 |

跨过成年阈值后，成员由"接受影响"转为"施加影响"，并获得初始养育能力。

**家庭经济压力**：`Household` 计算人均收入并与基准比较，低于基准时产生压力，
由成员各自读取；年幼成员的敏感度更高（对应 Family Stress Model 的核心预测）。

> **参数取值的性质**：易感性的阶段高低取自阶段理论的含义，**不是实证标定值**；
> 影响强度等参数同样属于模型参数。报告中应给出敏感性分析，说明结论随取值的稳健范围。

---

## ODE 模型（兰彻斯特型）

| 模型 | 状态变量 | 参数 | 社会类比 |
|------|---------|------|---------|
| `square_law` | R₁, R₂ | α, β, ε₁, ε₂ | 群体竞争 |
| `linear_law` | R₁, R₂ | α, β | 交互驱动竞争 |
| `influence` | O₁, O₂ | γ, δ, T₁, T₂ | 意见/行为影响 |
| `wellbeing` | H, S | p, q, r, s, income | 幸福-压力平衡 |
| `logistic` | P | r, K | 单群体增长 |
| `lotka_volterra` | P, Q | a, b, c, d | 工作 vs 家庭时间 |
| `resource_competition` | R₁, R₂ | r₁, k₁, r₂, k₂, α, β | 逻辑斯蒂 + 兰彻斯特 |

拟合使用 `scipy.optimize.minimize`，支持多起点鲁棒优化（`fit_robust`）和差分进化全局搜索（`fit_global`）。

使用时注意两点：

- `square_law` 的系数矩阵特征值为 `±√(αβ)`，没有自限项，在较大 α/β 下会发散
- `wellbeing` 中 `p` 与 `income` 只以乘积 `p·income` 出现，二者无法分别确定，
  请把它们的乘积当作一个整体来解读

---

## REST API

| 方法 | 路径 | 说明 |
|------|------|------|
| `POST` | `/api/run` | 按配置运行仿真 |
| `GET` | `/api/data` | 宽表数据（缺失值为 `null`）+ 分组统计 |
| `GET` | `/api/models` | 模型清单、状态名与候选映射，支持 `?agent_id=` |
| `POST` | `/api/fit` | 拟合（请求体支持 `state_mapping`） |
| `GET` | `/api/niche` | 各 agent 的生境位置 |
| `GET` | `/api/network` | 家庭关系网络 |
| `GET` | `/api/params` | 参数默认值与分组 |

---

## 依赖

```
numpy, pandas, scipy, matplotlib
fastapi, uvicorn, jinja2, pydantic
```

可选：`networkx`（家庭关系网络图，`pip install "family_abm[viz]"`）。
Python 版本要求：`>=3.10`（Python 3.9 已于 2025-10 终止支持；Pydantic 在类创建时
求值注解，`X | None` 这类写法需要运行时的 `|` 支持）。

---

## 可复现性

仿真支持注入随机种子，同一 seed 跨进程、跨机器结果一致：

```python
env = Environment()
sim = Simulation(env, seed=42)        # 先注入 RNG，再构造智能体
hh = Household(name="Smith", environment=env)
env.add_agent(hh)
hh.add_member(FamilyMember(name="Father", age=40, environment=env))
```

`seed` 会创建独立的 `random.Random(seed)` 并注入 `environment.rng`：既使仿真可复现，
也不会干扰进程内其它地方对 `random` 的使用。**默认 `seed=42`，因此不传 seed 也可复现。**

> **构造顺序与身份**：智能体在构造期间就会抽取随机数（人格、初始状态），因此要
> 把 `environment=env` 传给 `Household` 与 `FamilyMember`，否则它们的初始化会
> 退回全局 `random`。关系变量的随机流按
> `(seed, 所属容器的环境内序号, 双方标签, 关系类型)` 派生，因此关系之间互不干扰、
> 也不依赖迭代顺序；容器序号按构建顺序分配，同名家庭不会串流。若需要跨运行复现
> 关系初值，请给 `FamilyMember(agent_id=...)` 传稳定 id。
> Web 仪表板的 `/api/run` 同样接受 `seed` 字段（默认 42）。

---

## 时间与调度

仿真把"时间流逝"与"谁行动"当作两件独立的事：

| 概念 | 由谁负责 | 是否受调度器影响 |
|---|---|---|
| **时间流逝** | `Agent.advance_time()`，调度器对**每个存活智能体**调用 | 否——三种调度器下完全一致 |
| **谁行动** | `Scheduler.schedule()` 选出的子集，调用其 `step()` | 是 |

```python
sim = Simulation(env, scheduler=Scheduler("random_activation"))
```

- **`sequential`**：按注册顺序，每步全部行动。
- **`random`**：每步全部行动，顺序随机打乱。
- **`random_activation`**：每步只激活**随机一部分**智能体（实测均值约为总数的一半）。

关键保证：**年龄不会因为"这一步没被激活"而停滞**。`FamilyMember.advance_time()`
按 `dt_months` 推进年龄，且由调度器对全体调用；`Simulation.step` 在步前预计算
（影响量、家庭经济压力）与 `pre_influence` 等 hook 之前先推进全员年龄，因此：

- 三种调度器下，N 步后每个成员的年龄增量都恰好是 `N/12` 年；
- 记录的时间轴（月）与年龄推进（月）严格相等，以时间为轴的拟合与图表才有意义；
- 0.3.0 起 `state_susceptibility` 与 `attr_age` 在记录中同一时点对齐；
  `pre_influence` / `post_influence` / `pre_agent_step` hook 看到的是推进后的年龄。
- `dt_months` 目前仅支持 `1.0`（月度步长）；其它步长会在入口被拒绝，
  因为关系游走与部分状态松弛尚未按其它步长缩放。

> 如果年龄只在被激活时推进，`random_activation` 下 60 步（名义 5 年）后各成员
> 只会长 2.0–2.7 岁，而且**每个人都不一样**——同一仿真内成员的"生命时间"彼此
> 失同步。这是本项目曾存在的缺陷，现由
> `tests/test_registration.py` 中的生命周期测试钉住。

---

## 说明与限制

- **影响机制是单向下行的**：目前只实现"年长成员影响年幼成员"。成年子代虽然会获得
  养育存量并转为施加影响一方，但**尚无对象**（其父母不再被影响），父母对成年子代的
  反向影响、配偶之间的相互影响也未建模。因此"家庭"作为一个作用单元只覆盖了代际
  下行通道。
- **易感性与影响强度未经实证标定**：阶段取值取自埃里克森阶段理论的含义而非测量数据，
  影响强度属模型参数。结论必须配合敏感性分析说明稳健范围。
- **小生境空间维度是展示映射**：`/api/niche` 把成员的 `state_income` / `state_education` /
  `state_social_capital` / `state_happiness` 映射为经济、文化、社会、情感坐标并截断到 `[0,1]`，
  **不是独立的生境动力学状态**；`social` 维度依赖 `social_capital`（目前只有 `Household` 拥有该状态），
  成员缺失时 Web 回退到可用维度并提示，原始值与截断标记同时返回。
- **状态列是固定静态集合**：`StateRecorder` 记录已注册的状态键；干预或自定义使用修改现有状态值，
  不会动态新增记录列，导出与拟合契约基于固定 `state_*` 列集。
- **影响公式沿用 0.1.x 归一化口径**：采用“按未成年成员数分摊 + 来源归一化加权平均”；
  与早期文档的乘积式不同，匹配当前 E1–E4、敏感性与基线。R0 §6（0.3.0）重新决策了记录/时间语义，
  未改公式本身。
- **经济压力改为步前预计算（R0 §6 D2）**：家庭总收入与 `economic_pressure` 在成员行动前按步初收入计算，
  `sequential` 默认轨迹与 0.1.x 等价，`random` / `random_activation` 与 `sequential` 不再因调度顺序
  产生首步压力/总收入差异；`income_support` 作用于家庭可支配总收入，不改变成员原始收入列。
- **易感性每步刷新与成年结构性 0（R0 §6 D4）**：`state_susceptibility` 每步按当前年龄与有效环境参数
  （`stage_shift_years` / `susceptibility_scale` / `use_life_stage_susceptibility`）刷新，初始值同样读取
  有效参数；实际年龄 ≥ 18 岁成员在 `role_switch=1` 下不再接收影响，属结构性 0（E2 不进入效力比链）。
  `random_activation` 下未激活成员的 `state_influence_received` 记录为 0，影响存量衰减按时间步执行且
  不依赖激活。`dt_months` 目前仅支持 `1.0`（其它值在入口拒绝，避免部分状态缩放不一致）。
- **`resource_competition` 的默认边界可能病态**：部分数据上会返回
  `model_not_applicable`，不能把该状态视为成功拟合。
- **`FeatureExtractor` 的缺失值处理**：`extract_features` 不填 0，按完整案例丢弃
  特征列或目标含 `NaN` 的行（X/y 同一掩码对齐）。宽表里的 `NaN` 表示"该 agent
  类型没有这个状态"，填 0 会伪造观测与监督信号；如需保留全部行请自行插补。
- **ODE 拟合的适用性**：`wellbeing` 对**默认 120 步 Dashboard 聚合轨迹**的 robust
  拟合 R²≈0.88；单成员约 0.60–0.89（默认配置实测 Mom≈0.60、Daughter≈0.89）。
  R² 是 in-sample 拟合指标，不是模型正确性证据；
  不同窗口/条件下差异很大（可约性实验中 C1/C2 的成年窗口仅约 0.02–0.03）。
  此外 `wellbeing` 的 `p` 与 `income` 只以乘积 `p·income` 出现，二者无法分别确定。
- **影响量的应用是顺序式的**：影响量在每步开始前按步初状态预计算（因此不依赖调度
  顺序），但在成员 `step()` 中按调度顺序累加，故"同一步内谁先被更新"仍会带来微小差异。
- **健康模型是渐近型**：健康朝下限（`health_floor`，默认 0.35）指数渐近并受年龄加速，
  因此不会像早期版本那样在十多年内衰减到 0.01，但这是一个建模选择，尚无实证标定。

---

## 开发

```bash
pip install -e ".[dev]"          # 可编辑安装 + 测试依赖

python -m pytest tests/ -q       # 全部测试
ruff check family_abm tests tools experiments   # 静态检查
node tools/check_dashboard_behavior.js          # 前端行为检查（需 Node）

# 真实浏览器测试与截图（需要 Playwright）
pip install -e ".[dev,e2e]"
python -m playwright install chromium
RUN_BROWSER_TESTS=1 python -m pytest tests/test_browser_smoke.py -q
python tools/capture_dashboard_screenshots.py

# 重新生成基线快照（会显式暴露行为变化，改动模型后需要人工确认差异）
python tools/baseline.py --out baseline/default_seed42.json

# 重新生成研究设计文档与 Markdown
python tools/build_research_doc.py
python tools/export_research_md.py
```

CI 在 Python 3.10 / 3.12 / 3.13（Ubuntu）与 3.12（Windows）上运行测试，
额外执行前端行为与 Chromium 冒烟测试，并做一次"构建 wheel → 干净环境安装 → 冒烟验证"。

> **sdist 范围**：源码分发包只包含可安装的运行时源码与必要文档；
> `tests/`、`examples/`、`experiments/`、`tools/`、`baseline/` 只随源码仓库分发。
> 完整测试请在仓库内运行（见上），不要期望从 sdist 解包后执行 `pytest tests/`。

**改动的两条约定**：
1. 任何影响默认行为的改动都要重跑 `python -X utf8 tools/baseline.py --check baseline/default_seed42.json`，并在提交信息里说明差异。
2. 新增机制请附可证伪的检验（参照 `experiments/mechanism_validation.py` 的形式）。

完整的贡献流程（Issue → 分支 → 按影响验证 → PR → Review → 合并）、R0 冻结边界和发布约束见
[`CONTRIBUTING.md`](CONTRIBUTING.md)。

---

## 引用

如在研究中使用本框架，欢迎联系作者交流。

```bibtex
@software{family_abm,
  title  = {Family ABM: 家庭社会小生境智能体建模框架},
  author = {C1rcleW},
  year   = {2026},
  url    = {https://github.com/C1rcleW/NICHE-sim-Framework},
  note   = {Version 0.2.0}
}
```

---

## 许可

本项目采用 [MIT License](LICENSE)。

---

## 版本

当前版本 **0.2.0**。变更历史见 [CHANGELOG.md](CHANGELOG.md)，
发布产物见 [Releases](https://github.com/C1rcleW/NICHE-sim-Framework/releases)，
本次发布说明见 [docs/release-notes-0.2.0.md](docs/release-notes-0.2.0.md)。

引用本项目的规范格式见 [CITATION.cff](CITATION.cff)。

`0.x` 阶段的 API 尚未稳定，次版本号可能包含不兼容改动。

### 发布流程

1. 同步更新 `pyproject.toml`、`family_abm/__init__.py`、`CITATION.cff`、
   `README.md`、研究设计生成器与产物，并在 `CHANGELOG.md` 记录变更
   （版本一致性由 `tests/test_release_consistency.py` 强制）
2. 打 tag 并推送：`git tag -a v0.2.0 -m "..." && git push origin v0.2.0`
3. CI 的 `release` job 自动构建 wheel 与 sdist、创建 Release 并附加产物
   （Release 不存在时自动创建；带 `-rc.1` 这类后缀的 tag 自动标记为 pre-release）
4. 用工具生成结构化发布说明，粘贴到 Release 覆盖自动生成的正文：

   ```bash
   python tools/extract_release_notes.py 0.2.0 docs/release-notes-0.2.0.md
   ```

产物版本号与 tag 的一致性由 CI 强制校验，不一致会直接失败。
