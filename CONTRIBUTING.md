# 贡献指南

感谢有兴趣参与。本项目是一个**研究型作品集与建模框架**，不是生产服务；贡献应优先保证
**可复现、可解释、可复核**。欢迎以下类型的贡献：

- **缺陷修复**：可复现性、数值稳定性、跨平台兼容性、数据契约
- **研究机制**：新机制或机制修正，必须附可证伪的检验
- **实验与结果**：实验脚本、敏感性分析、结果表与图的派生
- **文档与示例**：README、研究设计、示例脚本、术语澄清
- **Web 与可视化**：仪表板、图表、交互与可访问性
- **家庭结构扩展**：单亲、隔代、重组家庭等情景

开始前请先读：

- [README.md](README.md)：项目定位、快速开始、已知限制
- [docs/R0-研究决策记录.md](docs/R0-研究决策记录.md)：0.1.x 研究口径与冻结边界
- [docs/研究设计.md](docs/研究设计.md)：研究问题、检验设计与结果解释
- [CONTRIBUTING.md](CONTRIBUTING.md)：本文件

> 本项目是本地单进程研究工具，当前不引入数据库、微服务或前端框架。涉及基础设施、
> 依赖大版本升级或 API 破坏性变更时，请先开 issue 对齐范围，不要直接提交大改。

---

## 1. 先选一个范围清楚的问题

先搜索 [Issue](https://github.com/C1rcleW/NICHE-sim-Framework/issues) 和
[Pull Requests](https://github.com/C1rcleW/NICHE-sim-Framework/pulls)，避免重复工作。
一个 PR 只解决一个任务；范围过大的改动请拆成多个 issue/PR。

适合直接提 PR 的情况：

- 文案、链接、注释、小型文档修正
- 已有 issue 的明确缺陷修复
- 已有测试覆盖范围内的行为修正

建议先开 issue 的情况：

- 新增影响机制、改变默认动力学或数据契约
- 修改 R0 冻结项（见第 7 节）
- 新增依赖、打包/发布流程变更
- Web 交互或布局改版
- 需要重新固化实验结果的改动

**Bug issue 请附**：

- 操作系统、Python、Node（如涉及 Web）与关键依赖版本
- 最小复现脚本或请求体，含随机种子
- 实际结果、预期结果
- 涉及默认行为时附 `python tools/baseline.py --check baseline/default_seed42.json` 的差异输出

**机制/方法 issue 请附**：

- 研究问题与机制假设
- 可证伪的预期（先写预期，再报告实测）
- 参数范围与适用边界
- 对现有 E1–E4、敏感性分析或基线的影响

### 认领与分配

- 外部贡献者无需仓库写权限：在目标 issue 下评论说明认领意向（可 @ 维护者），
  维护者确认后会将你设为 Assignee（外部用户需先在该 issue 评论后才能在
  Assignees 中被选择）。
- 建议先认领再开工；维护者会为可认领的 issue 添加 `help wanted` 等标签。
- 认领后若长期（如 14 天）没有 PR 或进展，维护者会在 issue 留言确认后释放
  Assignee，供其他人接手。
- 较小且明确的修复可按“适合直接提 PR 的情况”直接提交，但请先在相关 issue
  说明，避免多人重复工作。
- PR 能完整解决对应 issue 时请用 `Closes #<n>` 关联；部分进展用 `Refs #<n>`；
  一个 PR 只解决一个任务。

---

## 2. Fork 并建立工作分支

在 GitHub 点击 **Fork**，把下面的 `YOUR_GITHUB_NAME` 替换成你的账号：

```bash
git clone https://github.com/YOUR_GITHUB_NAME/NICHE-sim-Framework.git
cd NICHE-sim-Framework
git remote add upstream https://github.com/C1rcleW/NICHE-sim-Framework.git
git fetch upstream main
git switch -c fix/influence-relation-type upstream/main
```

分支名要能看出任务类型，例如：

- `fix/influence-relation-type`
- `feat/intervention-audit`
- `exp/reducibility-robust-fit`
- `docs/contributing`
- `web/dashboard-yaxis`

约定：

- 不在 `main` 上开发或推送。
- 开始前运行 `git status`；已有改动先妥善保留，不要用 `git reset --hard`、
  `git clean -fd` 清空工作区。
- 评审期间尽量在同一个分支追加提交；必须 rebase/force-push 时先在 PR 里说明，
  避免覆盖评审上下文。

---

## 3. 准备本地环境

要求 Python >= 3.10；前端行为检查需要 Node.js（CI 使用 Node 22）。
第一次安装：

```bash
python -m pip install -e ".[dev]"
python -m pytest tests/ -q
```

需要真实浏览器测试或重新生成 README 截图时：

```bash
python -m pip install -e ".[dev,e2e]"
python -m playwright install chromium
```

Windows 建议设置 UTF-8，避免中文输出被控制台代码页转码：

```powershell
$env:PYTHONUTF8 = "1"
```

或在单条命令中使用 `python -X utf8 ...`。

如果依赖或环境受限，可以先跑快速检查；提交前仍以完整检查和 CI 为准：

```bash
python -m pytest tests/ -q -m "not packaging"
```

`packaging` 测试会构建 wheel、跨进程安装并验证 Web 资源，对磁盘、杀毒软件和路径长度
敏感；本地失败时先确认是否为环境限制，不要在 PR 中直接跳过。

---

## 4. 找到该修改的位置

| 目录 | 职责 |
|---|---|
| `family_abm/core/` | Agent / Environment / Scheduler / Simulation / 干预编排 |
| `family_abm/family/` | 成员、家庭、关系、角色、代际影响机制 |
| `family_abm/fitting/` | 兰彻斯特型 ODE、ABMFitter、拟合诊断 |
| `family_abm/ml/` | 状态记录、特征提取、时间切分 |
| `family_abm/niche/` | 四维生境、资源、影响关系 |
| `family_abm/viz/` | matplotlib 静态图 |
| `family_abm/web/` | FastAPI、模板、CSS、JS、自托管 Plotly |
| `experiments/` | 机制验证、敏感性分析、可约性实验与结果 |
| `tests/` | 自动化检验（机制、复现、数据契约、打包、文档一致性） |
| `tools/` | 基线、安装验证、前端行为检查、文档与结果派生 |
| `baseline/` | 默认配置的行为快照 |
| `docs/` | 研究设计、实验推导表、R0 记录、截图 |
| `audits/` | 历史审查记录；不是当前事实来源，正常 PR 不更新 |

先搜索现有实现和测试，尽量复用现有模式。公共契约（状态列、API 字段、`to_dataframe()`
的 NaN 语义、`state_mapping`）改动前要搜索所有调用方，并同步实现、测试和文档。

**以下文件是派生/生成物，不要手工编辑：**

- `docs/experiments.md`：由 `tools/export_experiment_tables.py` 从结果 JSON 派生
- `docs/研究设计.md`：由 `tools/export_research_md.py` 从 DOCX 派生
- `baseline/default_seed42.json`：由 `tools/baseline.py` 生成
- `requirements.txt`：由 `tools/sync_requirements.py` 从 `pyproject.toml` 生成
- `examples/output/`：示例脚本的运行产物，不提交
- `build/`、`dist/`、`*.egg-info/`、`__pycache__/`、`.pytest_cache/` 等忽略产物

研究设计由 `tools/build_research_doc.py` 生成 `docs/研究设计文档.docx`，再由
`tools/export_research_md.py` 派生 `docs/研究设计.md`；修改时改生成器并重新生成两份产物。

---

## 5. 按改动影响验证

先说明这次改变了什么，再选择**最小必要检查**。提交前至少运行与改动相关的测试；
跨模块或默认行为改动应运行完整测试。

### 5.1 通用检查

```bash
python -m pytest tests/ -q
python -m ruff check family_abm tests tools experiments
node --check family_abm/web/static/js/dashboard.js
node tools/check_dashboard_behavior.js
```

`ruff` 版本钉在 `0.17.0`（见 `pyproject.toml` 的 `[dev]` 与 CI），不要用浮动版本
判断“本地过了”。规则集在 `[tool.ruff.lint] select` 中显式声明。

### 5.2 按影响选择

| 改动 | 本地重点 |
|---|---|
| 文档 / 文案 / 链接 | 链接与格式、`git diff --check`；相关文档一致性测试；布局未变通常无需浏览器 |
| Python 核心 / 家庭机制 | 定向单元 + 完整测试；默认行为变化时跑基线；必要时重跑机制实验 |
| 新机制 / 模型行为 | 新增可证伪检验；报告适用边界；更新 E1–E4 或新增实验；不得窄化参数范围“刚好通过” |
| Web / API | 相关端点测试、前端行为、浏览器冒烟；确认 NaN/null 契约与 `run_id` 隔离 |
| 前端视觉 | Node 行为检查；需要时提供桌面和窄屏截图，检查焦点、溢出与图例 |
| 实验 / 结果 | 重跑对应脚本；更新 JSON/PNG；重新派生 `docs/experiments.md` |
| 依赖 / 打包 | `tools/sync_requirements.py`；`pytest -m packaging`；构建 wheel 并做干净安装冒烟 |

### 5.3 默认行为与基线

`baseline/default_seed42.json` 是默认配置的行为快照。任何影响默认动力学的改动都必须：

```bash
python tools/baseline.py --check baseline/default_seed42.json
```

如果差异是**有意的**，重新生成基线并在 PR 中说明差异原因与量级：

```bash
python tools/baseline.py --out baseline/default_seed42.json
```

不允许“顺手调参”而不说明。若改动涉及 R0 冻结项，还必须完成第 7 节的变更门槛。

### 5.4 实验与派生文档

结果 JSON 是数字的唯一真源，PNG 和 Markdown 表都是派生物。

```bash
# 机制验证（README 基线：6 个种子、300 步）
python experiments/mechanism_validation.py --seeds 6 --steps 300 \
  --json experiments/results/mechanism_validation.json \
  --plot experiments/results/mechanism_validation.png

# 敏感性分析（每个参数组合 6 个种子、300 步）
python experiments/sensitivity_analysis.py --seeds 6 --steps 300 \
  --json experiments/results/sensitivity_analysis.json \
  --plot experiments/results/sensitivity_analysis.png

# 可约性实验（3 个种子、240 步）
python experiments/life_stage_reducibility.py --steps 240 --seeds 3 --n-starts 8 \
  --json experiments/results/life_stage_reducibility.json \
  --plot experiments/results/life_stage_reducibility.png

# 从结果 JSON 重新派生 Markdown 表
python tools/export_experiment_tables.py --out docs/experiments.md
```

约定：

- 图表标签使用英文，避免幻灯片/系统字体依赖。
- 报错、不显著、拟合失败都是结果的一部分；记录数值与适用边界，不要跳过。
- 不要手工改 `experiments/results/*.json` 或 `docs/experiments.md` 来“修正”数字。

### 5.5 Web 与截图

Web 改动至少运行：

```bash
RUN_BROWSER_TESTS=1 python -m pytest tests/test_browser_smoke.py -q
```

PowerShell 中设置 `$env:RUN_BROWSER_TESTS = "1"` 后再运行 pytest。

- `/api/data` 的缺失值必须是 `null`，不能填 0。
- 生境维度缺失时不能伪造坐标；应使用 `missing_dimensions` / 回退提示。
- 视觉改动只附**受影响视图**的代表性截图，放在仓库外，PR 中按需附链接/图片。
- 只有 README 需要更新的截图才提交到 `docs/screenshots/`，并运行：

```bash
python tools/capture_dashboard_screenshots.py
```

### 5.6 依赖与打包

改 `pyproject.toml` 的依赖后：

```bash
python tools/sync_requirements.py
python -m pytest tests/ -q -m "packaging"
python -m build --wheel
```

CI 会再执行一次“构建 wheel → 干净环境安装 → Web 冒烟”；不要在 PR 中提交
`build/`、`dist/` 或 `*.egg-info/`。

---

## 6. 提交 Pull Request

### 6.1 暂存与提交

```bash
git status
git add family_abm/family/influence.py tests/test_influence.py
git diff --cached
git commit -m "fix(influence): 修正角色切换下的存量衰减与分摊"
git push -u origin fix/influence-relation-type
```

- 只暂存本任务文件；不要使用 `git add -A` 把本地输出、缓存或无关改动带进来。
- 提交信息建议使用 `feat` / `fix` / `docs` / `exp` / `web` / `release` 前缀，
  中文或英文均可；写清“改了什么、为什么、怎么验证”。
- 一个 PR 不混入无关重构、格式化或依赖升级；发现旁支问题请另开 issue。

### 6.2 PR 描述

在 Fork 仓库打开 **Compare & pull request**，目标分支选择
`C1rcleW/NICHE-sim-Framework` 的 `main`。描述至少包含：

- 解决的问题与最终行为，关联 issue（如 `Closes #<issue>`、`Refs #<issue>`）
- 改动范围；是否影响默认行为、公共契约、依赖或 R0 冻结项
- **实跑 / 复用 / 未跑**的检查及原因；失败结果与剩余限制
- 影响默认行为时：基线的 before/after 差异与量级
- 影响实验数字时：重跑了哪些脚本，哪些 JSON/PNG/文档被更新
- 影响 UI 时：代表性截图、桌面与窄屏检查结果

PR 模板：

```markdown
## 解决的问题

## 改动范围

## 验证

- [ ] `python -m pytest tests/ -q`
- [ ] `python -m ruff check family_abm tests tools experiments`
- [ ] `node tools/check_dashboard_behavior.js`（如涉及前端）
- [ ] `RUN_BROWSER_TESTS=1 python -m pytest tests/test_browser_smoke.py -q`（如涉及 UI）
- [ ] `python tools/baseline.py --check baseline/default_seed42.json`（如涉及默认行为）
- [ ] 实验/文档已重新派生（如涉及）

## 基线/实验差异

## 未跑项与原因

## 截图（如涉及 UI）
```

### 6.3 Review 与合并

- 等待必需 CI：`lint`、`frontend`、`test`（Python 3.10/3.12/3.13）、
  `test-windows`、`package`。PR 不包含生产部署授权。
- 评审意见优先在讨论中解决；返修继续使用同一分支，并只重跑受影响检查。
- 由维护者合并。不要自行合并、打 tag 或发布；分支保护/权限以仓库设置为准。

---

## 7. 研究口径与发布约束

### 7.1 0.1.x R0 冻结（重要）

0.1.x 已冻结以下研究口径（详见 `docs/R0-研究决策记录.md`）：

- D1 代际影响公式与来源归一化
- D2 家庭经济压力时序与首步 burn-in
- D3 收入归一化与生境经济坐标
- D4 成年成员易感性记录与 E2 的解释
- D5 `Simulation.reset()` 语义
- D6 `resource_competition` 默认边界

**普通 PR 不应改变上述默认行为。** 如果确需重做，必须按 R0 第 4 节一次性完成：

1. 更新 R0 记录，写明选择、理由、影响范围和负责人；
2. 更新 README、研究设计 DOCX/Markdown、实验表与发布说明；
3. 增加机制测试，先固定预期，再报告实测；
4. 重跑基线并审查所有差异；
5. 重跑机制验证、敏感性分析、可约性实验；
6. 重新派生实验表与研究设计文档；
7. 运行完整测试（含 packaging 与浏览器）和文档一致性检查；
8. 作为独立版本/发布说明提交，不与普通 UI 或工程修复混合。

这类改动请先开 issue 对齐，不要直接提交 PR。

### 7.2 版本与发布

- 发布由维护者执行；流程见 README 的“发布流程”一节。
- 版本号需同步 `pyproject.toml`、`family_abm/__init__.py`、`CITATION.cff`、
  README、研究设计产物与 `CHANGELOG.md`；版本一致性由
  `tests/test_release_consistency.py` 强制。
- `release` job 只在 `v*` tag 上运行；不要在普通 PR 中修改 tag/release。
- 发布前应确认：基线一致、E1–E4/敏感性/可约性结果已按当前代码重跑、
  wheel/sdist 内容完整、文档数字一致。

---

## 8. 许可

提交 PR 即表示你同意以本项目的 [MIT License](LICENSE) 授权你的贡献，并确认你有权
提交这些内容，且未包含真实个人/家庭数据、密钥或其他敏感信息。

如对流程有疑问，请开 issue 说明你的场景与预期，我们会先对齐范围再开始。
