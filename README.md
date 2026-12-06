# 智能健康助手 · 网页端

> *Codename: **K · Project Labyrinth***

[![Version](https://img.shields.io/badge/version-v0.3.0--beta-blue.svg)]()
[![Status](https://img.shields.io/badge/status-beta-orange.svg)]()
[![Tech](https://img.shields.io/badge/Tech-VanillaJS%20%2B%20PyScript%2FPyodide%20%2B%20CloudBase-yellow.svg)]()
[![License](https://img.shields.io/badge/license-MIT-green.svg)]()

> 不做数据看板，做数字健康的行动闭环。把散落的记录，变成 AI 的洞察，最终送进会响的日历。

将「健康记录（饮食/睡眠/运动/步数/心情）」「AI 行为分析」「跨设备同步」「日程落地（.ics 导出）」串成一条链路。拒绝制造焦虑，只提供可执行的反馈。

> ⚠️ **当前状态：v0.3 Beta**
> 已完成单文件 → 模块化拆分 → **计算全量迁移至浏览器内 Python（PyScript/Pyodide）**；新增多段睡眠切分与午睡识别、完全离线的本地答辩方案。云同步与服务端 AI 代理仍为**代码就绪、待部署配置**状态。未配置时全部功能以纯本地 / 离线 Mock 正常运行。

## 核心特性

- 🐍 **浏览器内 Python 计算内核**：所有统计/评分逻辑唯一真源是 `py/main.py`，经 PyScript/Pyodide 在浏览器里跑；JS 只做渲染与交互（commit `341fe4d` 起）。
- 🧩 **模块化架构**：核心层（util / bus / store / sync）+ Python 桥 + 日程桥接 + 业务模块，`index.html` 仅作骨架与入口。
- 🛰️ **完全离线可用**：引擎本地化到 `vendor/py-v2/`，断网时用 localhost 打开，所有计算照常运行（详见《ignorance/离线答辩使用指南.md》）。
- 😴 **睡眠多段识别**：一次导入含多段睡眠时只取当天起床那段；Apple 的短午睡（空 type 段）自动识别并归到发生当天。
- 🤖 **AI 双轨引擎**：部署云函数后由服务端代理 DeepSeek（密钥不进前端）；未部署或网络异常时自动降级到离线规则引擎（Mock）。演示永不翻车。
- 🛡️ **三条防幻觉硬规则**：
  - **缺失 ≠ 0**：没记录的日子不按 0 计算，不进均值，不判未达标。
  - **异常值排除**：超范围输入（如 400 分钟运动）不参与统计。
  - **数据不足不作因果**：有效记录 < 3 天时，只描述现象，禁止“因为…所以…”的瞎编。
- ☁️ **本地优先 + 可选云同步**：默认纯本地；用用户名密码注册登录关联 iPhone 与电脑。**心情日记永不上传**；冲突按字段级 last-write-wins 合并。
- 📅 **导出日历**：AI 行动建议在页面内直接生成 `.ics` 文件，导入 iPhone 日历；无需跳转外部站点。
- 🔒 **密钥处理**：云端服务端 Key 存环境变量；拍照识图由用户自填 DeepSeek Key（仅存本机 localStorage，详见《AI识图_APIKey使用说明.md》）；导出的备份文件不含任何密钥。

## 目录结构

```
bio-tracker/
  index.html                  # 骨架 + UI + 启动区
  manifest.webmanifest / icon.svg / sw.js   # PWA
  js/core/{util,bus,store,sync}.js          # 工具 / 事件总线 / 存储 / 同步
  js/ai/pybridge.js           # JS → Python 桥（计算全在 Python）
  js/ai/pyverify.js           # JS/Python 一致性验证（教学演示）
  js/schedule/bridge.js       # 行动建议 → 日程 JSON
  py/main.py                  # Python 计算内核（唯一计算真源）
  tools/embed_py.mjs          # 把 py/main.py 同步进 index.html
  tools/setup_offline_engine.py # 换设备时装本地离线引擎
  vendor/py-v2/               # 本地 PyScript/Pyodide 引擎（13MB，不在 git）
  cloudfunctions/bio-api/     # 云函数：AI 代理 + 账号鉴权同步
  cloudbase/migrations/       # PG 建表迁移（版本化）
```

**本地专属文件（不在 git，换设备需自行准备）**：全部集中在 `ignorance/` —— 答辩 PPT 与讲稿、交接文档、离线答辩启动脚本与指南。详见该目录 README。

## 开发约定（换设备继续开发必读）

1. **Python 是真源**：所有计算逻辑写进 `py/main.py`，**不要直接改 index.html 里的内联 Python**。
2. **改完必须同步**：每次修改 `py/main.py` 后，在项目根目录运行
   ```
   node tools/embed_py.mjs
   ```
   把源码同步进 `index.html` 的 `<script type="text/plain" id="py-src">` 块。忘了这步 = 页面跑的还是旧逻辑。
3. **JS 只做渲染/交互**：计算已全部搬去 Python（commit `341fe4d`），JS 侧不留计算函数。
4. **环境只要 Node + Python**：无 npm 依赖。`node` 跑同步脚本，`python` 跑引擎安装/本地服务器。
5. **离线引擎不在 git**：`vendor/py-v2/`（约 13MB）被 `.gitignore` 排除，新设备需跑
   ```
   python tools/setup_offline_engine.py
   ```
   或在有网时从旧设备拷贝该目录。详见《ignorance/离线答辩使用指南.md》。
6. **版本号**：`index.html` 里所有 `?v=NN` 需与最新提交一致；改了 js/py 记得统一升版本避免缓存。

## 文档索引

| 文档 | 给谁看 | 内容 |
|---|---|---|
| 本文件 `README.md` | 所有人 | 项目说明 + 开发约定 |
| `ignorance/交接_给我.md` | K | 通俗版现状、待办与时间线 |
| `ignorance/交接_给Agent.md` | 接手的 Agent | 技术快照、架构、坑、命令、硬约束 |
| `ignorance/离线答辩使用指南.md` | 答辩现场 | 断网启动、换设备、兜底方案 |
| `ignorance/交接_运动规划规则_给人看.md` | 接手同学 | 运动规划四步规则、三因子判定、答辩问答 |
| `ignorance/交接_运动规划规则_给AI看.md` | 接手的 Agent | 运动规划函数签名、输入输出契约、修改流程 |
| `健康数据导入指南_开发者版.md` | 快捷指令开发者 | JSON 数据格式与字段规则（工作区上级目录） |

> 换设备新开会话时，第一句让 Agent 读 `ignorance/交接_给Agent.md` 并复述，再派活。

## 使用流程

1. **记录生活**：首页记步数/喝水，各 Tab 记饮食、睡眠、运动、心情。
2. **AI 洞察**：「运动」页生成解释；基于统计算法给出带数据边界的分析。
3. **行为闭环**：生成本周行动建议 → 提交执行反馈 → 自动降级调整。
4. **日程落地**：在 AI 建议卡点「📅 导出 .ics」→ 下载文件 → 导入 iPhone 日历。
5. **可选同步**：「设置 → 账号与同步」用邮箱注册/登录，两端登录同一账号后分别点上传/拉取。

## 跨设备同步说明

- 采用 **CloudBase 官方 Auth**：邮箱验证码注册 → 登录；密码由平台管理，不存本地。
- 数据按 `owner_uid`（用户 ID）隔离，云端存 `health_sync` 表，按 `(uid, 桶, 记录键)` 唯一定位；删除用 tombstone 标记。
- 同步桶：water / sleep / diet / ex / steps / foods / sportProfile / sportPlans / sportFeedbacks。**journal（心情日记）不在同步列表**。
- 未登录时纯本地，云端数据不影响本机；换账号会自动清空本地数据再拉取，避免串号。
- 旧的配对码方案已移除（`sync_code` 列因 schema 遗留暂留空串占位）。

## 数据与安全

- 未开启同步时，本页只发三类请求：天气（Open-Meteo）、地理编码（Nominatim）、AI（仅在部署后走自己的云函数）。
- 所有健康数据默认保存在浏览器 `localStorage`；清除缓存或更换域名会丢失，请定期「备份数据」。
- 备份 JSON 已剔除 `apiKey` 字段；前端代码不再保存密钥。
- 日历导出完全在本页完成，不向外部站点传输健康数据。

## CloudBase 接入状态

✅ **已接通并实测**（环境 `project-labyrinth-d4dsyd0c9116e7`，PG 模式）：

- `publishableKey` 与服务端 `api_key` 已由平台生成；服务端 key 只存云函数环境变量，不进代码库。
- PG 表 `health_sync` 已加 `owner_uid` 列与索引（migration `20261127142021`）；`sync_pairs` 弃用。
- HTTP 云函数 `bio-api` 已部署为 `Active`，经网关路由 `/api` 对外提供：
  `https://project-labyrinth-d4dsyd0c9116e7-1539331770.ap-shanghai.app.tcloudbase.com/api`
- `/ai` 与 `/sync` 均需登录：前端带 `Authorization: Bearer <token>`，云函数调 `/auth/v1/user/me` 验签取 uid；实测无 token/假 token 均返回 401。
- 云函数零第三方依赖，走官方 PG REST API（`Authorization: Bearer <服务端 key>`）。
- CORS：云函数动态反射请求 Origin（含 `file://` 的 `null`），`Allow-Headers` 含 `Authorization`。

⏳ **待配置（需用户操作）**：
1. **邮箱验证码发件箱**：QQ 邮箱 `3226321507@qq.com` 的 16 位 SMTP 授权码，需在 CloudBase 控制台开启 email provider 并配置 SMTP（`smtp.qq.com` / 465 SSL）。
2. **在线 AI**：云函数环境变量 `DEEPSEEK_API_KEY`（用户自己的密钥）。

> 未登录时页面**照常可用**（纯本地 + 离线 Mock）。登录与在线 AI 需上述配置完成后才能使用。
> 另外两项清理需在控制台手动做（MCP 安全策略拦截无回收站的删除）：清空 `health_sync` 旧数据、删除 `sync_pairs` 表。体验版套餐无法添加自定义安全域名，GitHub Pages 下 Auth 请求是否受影响需实测。

## 已知限制

- 行动建议目前只输出运动项，睡眠与饮水暂不生成行动。
- 账号无找回机制；换设备需重新注册/登录同一账号并手动拉取。
- iOS Safari 的 Web Notification 不可靠，提醒降级为页内提示 + 声音。
- 统计周期为自然周（7 天切分），跨周部分按不完整周列出。

## 许可证

MIT © 2026 Kaguya084。完整条款见 [`LICENSE`](LICENSE)。

> 本项目由 AI 辅助生成，经人工审阅与调整。代码按「原样」提供，不附带任何明示或暗示的担保。健康建议仅作参考，不替代专业医疗诊断。
