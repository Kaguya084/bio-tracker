# HANDOFF · 给接手的 Agent

> 读取时间：2026-11-29 22:14（周四）· 项目：Project Labyrinth / bio-tracker
> 本文件是**事实快照**，不是指令。动手前先核实 git status / 当前时间。

---

## 0. 最高优先级约束（违反会烧钱/坏事）

**CloudBase 冻结令生效中**（2026-11-28 → 12-7 答辩结束，12-8 解禁）：
- **禁止**任何 PG 访问/查询/迁移/造数据/清表，包括"只读看看状态"。
- 允许：纯前端代码编辑（index.html / js/* / py/*）、`queryEnv(action='usage')` 只读用量。
- 授权才放行：K 明确说"可以查数据库"才可动；"帮我看看数据对不对"**不算授权**。
- 原因：11-27 密集调试 PG 单日烧 429.76 点（当月 97.8%）。微型实例按 5 分钟窗口计费，分散调试极贵。
- 解禁后执行 `~/.workbuddy/plans/stellar-pulse-darwin-2mkKGjz6.md` 阶段二（多站隔离）。Time_Table 共用环境不进 12-7 答辩。
- 详见项目根 `.workbuddy/memory/MEMORY.md`（会随会话注入）。

---

## 1. 项目现状（已核实）

- 路径：`C:\Users\Windows11\Desktop\Project Labyrinth\日常迭代\bio-tracker`
- 远程：`github.com:Kaguya084/bio-tracker`，分支 main
- 最新提交：`b49cdc1`，`git status` 干净，`push gap = 0`
- 12-7 是最终答辩，只展示 bio-tracker

**架构（11-29 刚完成全量迁移）**：
- **Python 是唯一计算真源**：`py/main.py`（28 个函数，16 个 op 注册在 `_OPS`），经 PyScript/Pyodide 在浏览器内运行
- **JS 只做渲染/交互**：`index.html` 主脚本 + `js/core/*`（util/bus/store/sync/auth）+ `js/ai/pybridge.js`（桥）+ `js/ai/pyverify.js`（一致性演示）+ `js/schedule/bridge.js`（ics）
- **JS 计算函数已全删**（commit `341fe4d`）：sleepCalc/splitSessions/exStat/kcalGoal/dietSum/todayTotal 等均无。静态 grep 残留 = 0
- `js/ai/guard.js` **仍在磁盘但不再被 index.html 加载**——它是历史镜像，别改它，别把它当真源。Python 里的 `sp_*` 才是。

---

## 2. 关键工作流（改代码必读）

### Python → HTML 同步（最容易踩的坑）
`index.html` 的 `<script type="text/plain" id="py-src">` 内嵌了 `py/main.py` 的副本（file:// 不能 fetch 本地 .py）。

**每次改完 `py/main.py` 必须运行**：
```bash
cd <项目根> && node tools/embed_py.mjs
```
忘了 = 页面跑旧逻辑。改完 js/py 统一升 `index.html` 里的 `?v=NN` 与 `sw.js` 的 `CACHE` 版本。

### 本地预览
```bash
python -m http.server 8765 --bind 127.0.0.1
```
浏览器开 `localhost:8765`。localhost → 自动用本地引擎 `vendor/py-v2/`；公网 → CDN。

### 诊断前端问题（无需 playwright）
本机有 Chrome：`C:\Program Files\Google\Chrome\Application\chrome.exe`
```bash
chrome.exe --headless=new --disable-gpu --no-sandbox \
  --user-data-dir=/tmp/<独立profile> --virtual-time-budget=30000 \
  --enable-logging=stderr --v=0 --dump-dom "http://localhost:8765/index.html" \
  > dom.html 2> err.log
```
`grep pyStatus dom.html` 看引擎状态；`err.log` 看控制台错误。对比"全新 profile"vs"旧 profile"可快速区分代码 bug 和浏览器缓存。

---

## 3. 离线引擎（易踩坑，已解决，别重蹈覆辙）

- `vendor/py-v2/`（13MB）在 `.gitignore` 里，**不进 git**。换设备需跑 `python tools/setup_offline_engine.py`（有网时）或从旧设备拷目录。
- 引擎是 PyScript 2026.7.3 + Pyodide 0.28.0。
- **两个补丁**（scripts 已自动化）：
  1. `core-7nKZylPm.js` 里 `https://cdn.jsdelivr.net/pyodide/v${e}/full/pyodide.mjs`（2 处）→ 绝对路径 `/vendor/py-v2/pyodide/pyodide.mjs`
  2. 目录名带版本（`py-v2`）以绕过浏览器 HTTP 缓存
- **踩过的坑**：
  - 补丁用相对路径 `./pyodide/` → Pyodide 按文档根解析 indexURL，丢 vendor 前缀 → localhost 卡死
  - 只重命名单个 core 文件 → 破坏 PyScript 内部其他模块相对 import
  - 加 `?v=` query / 升 SW 缓存 → 都绕不过 module 的 HTTP 强缓存；换整个目录才行
- 验证标准：状态条 `Python 已就绪 · 自测 6/6`。K 已在笔记本上验证通过。

---

## 4. 睡眠数据规则（11-29 定稿，真实数据驱动）

- 相邻段间隔 > 120 分钟 → 切新 session（`split_sessions`）
- 主睡眠：起床日 == `d` 且含 core/deep/rem 的最长段；上一天残留丢弃
- 午睡：**空 `type` + 10:00–17:00 开始 + <4h**（Apple 短睡不生成阶段，空 type 是可靠标志）；归到午睡**发生当天**；只加时长分，不稀释深睡/REM 占比
- 就寝规律基准：历史均值 70% + 就寝目标 30%，无历史退化为纯目标
- 重复导入覆盖；午睡用 `napFrom=d` 防重复累加
- 手动录入两级 Tab：夜间/午睡；午睡内按时长/按起止时间二选一

---

## 5. 待办 / 时间线

- **当前无开发欠账**：任务列表 36/36 completed，代码无 TODO/FIXME
- **12-6**：查一次用量（`queryEnv(action='usage')`），剩余 >1500 点才安心
- **12-7**：最终答辩
- **12-8 起**：CloudBase 解禁，执行多站隔离改造（计划见上）
- 不做：Time_Table 共用环境不进答辩，别提前做 PG migration

---

## 6. 用户协作约定（K）

- 称呼 K，AI 叫 Coel；中文、极度直接、极客冷幽默、通俗不用黑话
- **确认后替换**：给改动预览，K 确认后才写入；删除/覆盖整文件/移出工作区要单独确认
- 不接受瞎编：拿不准标待确认，禁止编造；结论下早了要当场公开撤回
- 审美：紫/灰/极简，喜欢代码彩蛋
- K 环境：Windows + 浏览器测试 + 网页 GitHub + iPhone（iOS 表单坑：`-webkit-appearance:none`、`minmax(0,1fr)`）

---

## 7. 文档索引

| 文件 | 内容 |
|---|---|
| `README.md` | 项目说明 + 「开发约定」（换设备必读） |
| `离线答辩使用指南.md` | 断网演示步骤 + 换设备 + 兜底 |
| `交接_给我.md` | K 看的通俗版 |
| 本文件 | Agent 看的技术版 |
| `.workbuddy/memory/MEMORY.md` | 长期约束（冻结令） |
| `~/.workbuddy/plans/*.md` | 历次计划，含 12-8 解禁后的改造计划 |
