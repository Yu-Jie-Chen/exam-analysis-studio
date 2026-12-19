# 更新记录

## 0.3.0 — 2026-12-19

- 报告摘要、原答、解法、验收和练习使用本地矢量公式。增加对历史算式和离线 HTML 分析稿的支持。
- 增加公式书写规范、数学字体检查、版面溢出提示和回归测试。
- 同步教学工作台公式模块，依赖新增 matplotlib 3.8 及以上版本。

## 0.2.2 — 2026-11-08

报告只对孩子说话：全文不再出现"老师 / 教师 / 家长"。

- 渲染器兜底句去掉"教师"：`得分待教师校核` → `得分待核`，`参考结果待教师核实` → `参考结果待核`，
  `待教师补充关键解法` → `待补充关键解法`，题型条"尚有 N 分待教师校核" → "尚有 N 分待核"
- 分析稿（`analysis.md` / `analysis.html`）封面字段"分析教师"改为"分析"
- `validate_draft.py` 新增"只对孩子说话"检查：`problemText` / `nextStepText` / `materialNotes` /
  `scoringSource` / 题型点评 / 逐题 `cause` `action` `acceptance` `solution` 等会印进报告的字段
  出现"老师 / 教师 / 家长 / 班主任 / 校长 / 家教 / 发我 / 找我 / 联系我 / 微信"直接阻塞；
  `studentAnswer` / `evidence` / `questionText` 是原卷引用，只提示不阻塞
- 文档同步：`SKILL.md` 新增第 10 条硬规则；`report-layout.md` / `output-schema.md` /
  `workflow.md` / `quality-gates.md` 把"什么时候交""交给谁"改成孩子自己能做的动作
- 起因：07 诊断反馈原文写"③ 周日把三样拍照发老师"——报告发出后不再跟进，这句没人执行

## 0.2.1 — 2026-11-07

第 3 页 07 重做：标题就是"诊断反馈"，只回答两件事——**问题出在哪儿、接下来怎么做**。

- 去掉"跟孩子复盘 / 家长配合"两块，不再要求家长配合；写给孩子或家长看的都是能照做的话
- 字段改名：`teacherCommunication` → `problemText`（≤120 字），`parentSupport` → `nextStepText`（≤150 字）；
  旧草稿的 `teacherCommunication` 仍会兜底显示在"问题出在哪儿"
- 07 卡片加高（145→185 pt），两段各 3 行左右；底部自动补"下次课先查第 X、Y 题，按 05 的验收逐条过"
- 分析稿第五节、`validate_draft.py` 校验名、`templates/draft.json` 同步改名

## 0.2.0 — 2026-11-07

版式重排：五页报告不再"把字段塞进去就完事"，每块写到 3–5 行，修掉大面积留白。

- 第 2 页 01：优势 / 短板改为动态排布，各约 3 行；补满分题清单、失分最重、本轮先拿回 N 分
- 第 2 页 03：图例改成"失分 + 占比 + 比例条"，底部补一句失分结构判断
- 第 2 页 04：补"得分最稳的 6 题"表，短板下面不再空一大片
- 第 3 页 05：四道题改 2×2 卡片，每题固定"原答 / 卡点 / 怎么练 / 验收"四行；只有 3 题时自动改整宽
- 第 3 页 06：三栏写满，底部补"节奏"一行
- 第 3 页 07：标题改为"诊断反馈"，拆成"跟孩子复盘 / 家长配合 / 接下来"，家长那段落写成能照做的动作
- 字数上限：优势/短板 60→75，方向 60→50，三段复习 100→110；新增复盘 110、家长 100 的校验
- 只丢 0 分时 05 改为"满分题保持清单"，不再留一张空卡
- 分析稿（`analysis.md` / `analysis.html`）第五节同步改名"诊断反馈"

## 0.1.0 — 2026-11-07

第一版。把教学工作台里"视觉模型接口 + 编辑器逐题改"的试卷分析，改成由模型直接看卷出稿。

- `scripts/run.py` 一条入口：`new` / `pages` / `status` / `check` / `digest` / `approve` / `render` / `finish`
- `scripts/render_pages.py`：PDF / 图片 → 逐页 PNG，模型逐页看图（`--text` 只作辅助）
- `scripts/validate_draft.py`：结构校验 + 阻塞项 + 字数/题型/附件题号检查
- `scripts/build_digest.py`：`analysis.md` / `analysis.html` 分析稿，校核用
- `scripts/render_report.py`：五页品牌报告、单页、两页、A2 附录、B2 复做记录、验收记录
- `scripts/sync_engine.py`：从教学工作台同步渲染器（`--check` 只比对）
- `vendor/`：教学工作台 `standards.py`、`final_report.py`、`compact_report.py`、
  `poster_report.py`、`delivery_reports.py` 与品牌素材的逐字节副本
- `references/`：工作流程（核对 → 定位 → 整理 → 备课）、材料要求、字段口径、版式约束、质量门
- `templates/`：`draft.json`、`question.json` 骨架
- `examples/wangxiaoming-physics/`：虚构学生的完整示例（4 题，30 分，五页报告 5 页）
- 签核沿用工作台的口径：`reviewed` 只由老师置位，未签核的分数不计入得分率

### 与工作台的分工

- 工作台：校核界面、学生档案、归档、正式交付验收
- 本 skill：看卷、录题、写诊断、出稿、出报告
- `draft.json` 是两边共用的格式，工作台「打开草稿」可直接导入
