# Bio-tracker · 网页端

> *Codename: **K · Project Labyrinth***

[![Version](https://img.shields.io/badge/version-v1.0.0-blue.svg)]()
[![Status](https://img.shields.io/badge/status-stable-success.svg)]()
[![Tech](https://img.shields.io/badge/Tech-VanillaJS%20%2B%20PyScript-yellow.svg)]()
[![License](https://img.shields.io/badge/license-MIT-green.svg)]()

> 把散落的健康记录，变成会落地的行动建议。

一个把健康数据「记进来、算明白、给建议、落到日历」的个人健康助手。计算全部在浏览器内完成，数据默认不出本机。

---

## 核心特性

- 🧩 **零框架、零构建**：Vanilla JS + 浏览器内 Python（PyScript/Pyodide），无需 npm、无需打包，打开即用。
- 🏠 **数据 100% 本地**：默认全部存于浏览器 `localStorage`，不上传任何服务器；不登录也能用完整功能。
- 🐍 **计算唯一真源在 Python**：统计、评分、建议规则全写在 `py/main.py`，浏览器里执行；JS 只负责显示。
- 🛡️ **三条防幻觉硬规则**：缺失 ≠ 0、异常值排除、样本不足不下结论——宁可说"数据不足"，也不编造因果。
- 📲 **双通道采集**：手动录入 + iOS 快捷指令批量导入，坏数据自动隔离，一条脏记录不毁整批。
- 📷 **拍照识热量**：DeepSeek 视觉模型识别，固定结构化输出，异常时降级本地词表兜底。
- 📅 **建议导出日历**：`.ics` 在本机生成，导入 iPhone 日历，不经过外部站点。
- ☁️ **可选多端同步**：邮箱登录、字段级 LWW 合并；**心情日记永不上传**——隐私硬约束。

---

## 使用流程与按钮说明

| 步骤 | 操作 | 按钮 / 入口 |
|---|---|---|
| 1 | 记录步数、喝水、饮食、睡眠、运动、心情 | 首页与各功能页直接录入 |
| 2 | iPhone 批量导入健康数据 | `📲 获取单条指令 (AutoBio)` / `📲 获取批量指令 (MultiAutoBio)` |
| 3 | 看懂趋势与数据边界 | 总览页六数卡片、近 7 天图表、基准日回看 |
| 4 | 生成每周行动建议 | 运动页「生成建议」 |
| 5 | 提交执行反馈，自动调整计划 | 建议卡片标记「完成 / 没时间 / 太累」 |
| 6 | 导出到 iPhone 日历 | 建议卡 `📅 导出 .ics` |
| 7 | 可选：多端同步 / 备份 | 设置页「账号与同步」/「备份数据」 |

**快捷指令获取**（iPhone 点开自动跳转「快捷指令」App 添加）：

| 快捷指令 | 用途 | 链接 |
|---|---|---|
| AutoBio | 导入当天数据 | [获取](https://www.icloud.com/shortcuts/66d4a1baed234538ad59bae7771051e7) |
| MultiAutoBio | 一次汇总导入多天 | [获取](https://www.icloud.com/shortcuts/fc46b34b83f54cc8a061ec814c618950) |

**本地运行**：Windows 下双击 `open.bat`；或手动执行 `python -m http.server 8765 --bind 127.0.0.1` 后访问 `http://localhost:8765/index.html`。离线引擎约 13MB 不在仓库内，需运行 `python tools/setup_offline_engine.py` 安装后才能完全断网使用。

---

## 数据安全声明

健康数据默认 **100% 存于本地浏览器 `localStorage`**，没有默认后端；不登录时页面不发任何业务请求，所有计算（含 Python）在浏览器内完成。

以下情况才会联网，均为显式触发：

| 场景 | 请求对象 | 数据去向 |
|---|---|---|
| 天气建议 | Open-Meteo | 仅经纬度 |
| 地址反查 | Nominatim | 仅经纬度 |
| 拍照识热量 | DeepSeek API | 仅食物图片 + 你自填的 Key（Key 存本机，备份文件不含） |
| 多端同步 | CloudBase 云函数 | 仅你主动登录并点击上传/拉取时 |

**心情日记 `journal` 永不进入同步桶**——这是硬编码的隐私约束，不是设置项。

> ⚠️ 清除浏览器缓存或更换访问域名会丢失本地数据，请定期「备份数据」。

---

## 已知限制与彩蛋

**已知限制**

- 行动建议目前只覆盖运动，睡眠与饮水暂不生成行动。
- 每周运动目标采用 WHO 成人周建议的固定口径（150 分钟），暂不支持自定义。
- 账号无找回机制，换设备需重新注册同一账号并手动拉取。
- iOS Safari 的通知不可靠，提醒降级为页内提示 + 声音。
- 统计按自然周切分，跨周部分作为不完整周单独列出。

**极客彩蛋**

- 每个源码文件头都留有 `Project Labyrinth · bio-tracker` 签名。
- 导出的 `.ics` 日历里写着 `PRODID:-//Project Labyrinth//Health Assistant//CN`。
- 运动页底部埋了一行小字：规则基于 Streamlit 版三条硬规则移植。

> 本项目由 AI 辅助开发，经人工审阅与调整。健康建议仅作参考，不替代专业医疗诊断。

---

## License

MIT © 2026 Kaguya084

> 本项目由 AI 辅助生成，经人工审阅与调整。代码按「原样」提供，不附带任何明示或暗示的担保。健康建议仅作参考，不替代专业医疗诊断。
