/* =================================================================
   healthParser.js —— 健康 App 数据导入的解析层（格式解析 + 字段校验）
   =================================================================
   【数据契约】两个 iOS 快捷指令（AutoBio 单条 / MultiAutoBio 批量）
   的输出都带 d 字段，不存在 d 为空的情况。本模块据此把 d 视为必需字段：
   - d 必须是 YYYY-MM-DD 格式，否则记为错误并跳过该条
   - 不再用 TODAY 兜底：静默填当天会掩盖快捷指令的日期错误
   - 单条：{"d":"2026-11-30","steps":8234,"ex":[...]}
   - 批量：{"List":[{"d":"2026-11-25",...},{"d":"2026-11-26",...}]}
   详见 import.md。

   【职责边界】本模块只做"字符串/对象 → 干净数据 + 错误列表"，
   不写 DB、不调用 Python、不渲染。写入由 index.html 的 applyHealthOne 负责；
   睡眠阶段的语义切分由 py/main.py 的 parse_sleep_payload 负责。
   ================================================================= */

/* 单条 payload 解析：输入已是对象，返回 {ok,data,errors}。批量与单条共用，口径一致。 */
function parseHealthItem(d) {
  const errors = [], clean = {};
  if (!d || typeof d !== 'object' || Array.isArray(d))
    return { ok: false, errors: ['数据项必须是对象'] };
  // d 必需：快捷指令契约保证必带，缺失即视为格式错误
  if (!/^\d{4}-\d{2}-\d{2}$/.test(d.d || '')) {
    errors.push('缺少有效日期 d（格式 YYYY-MM-DD）');
    return { ok: false, errors };
  }
  clean.d = d.d;
  const num = (v, lo, hi) => { const n = Number(v); return Number.isFinite(n) && n >= lo && n <= hi ? n : null; };
  if (d.steps !== undefined) {
    const v = num(d.steps, 0, 100000);
    if (v === null) errors.push('步数超出 0~100000'); else clean.steps = v;
  }
  if (d.sleep && typeof d.sleep === 'object') {
    const sl = d.sleep;
    // 增强模式：阶段数据优先（Core/Deep/REM/Awake，首字母大写归一为小写）
    if (Array.isArray(sl.stages) && sl.stages.length) {
      const TYPES = { core: 1, deep: 1, rem: 1, awake: 1 };
      const stages = [];
      sl.stages.forEach((s, i) => {
        if (!s || typeof s !== 'object') return;
        const t = String(s.type || '').toLowerCase();
        // 空 type 是 Apple 对短午睡的原始睡眠段（不生成阶段），保留供午睡识别
        if (t && !TYPES[t]) { errors.push('睡眠第' + (i + 1) + '段类型无效：' + s.type); return; }
        if (isNaN(Date.parse(s.start)) || isNaN(Date.parse(s.end))) {
          errors.push('睡眠第' + (i + 1) + '段时间格式无效'); return;
        }
        if (Date.parse(s.end) <= Date.parse(s.start)) {
          errors.push('睡眠第' + (i + 1) + '段结束早于开始'); return;
        }
        stages.push({ type: t, start: s.start, end: s.end });
      });
      if (stages.length) clean.sleep = { stages };
    }
    // 基础模式：只有时长+中断（无阶段时走 Apple 50/30/20）
    // 若传了 stages 但全部无效，不再走基础兜底，避免误导性的"时长超出"报错
    const hasStages = Array.isArray(sl.stages) && sl.stages.length > 0;
    if (!clean.sleep && !hasStages) {
      const m = num(sl.min, 0, 1440);
      if (m !== null) {
        const bed = /^\d{1,2}:\d{2}$/.test(sl.bed || '') ? sl.bed : '';
        clean.sleep = { min: m, awake: num(sl.awake, 0, 20) || 0, bed };
      } else errors.push('睡眠时长超出 0~1440');
    }
  }
  if (Array.isArray(d.ex)) {
    clean.ex = [];
    d.ex.forEach((x, i) => {
      if (!x || typeof x !== 'object') return;
      const mi = num(x.min, 0, 1440), kc = num(x.kcal, 0, 5000);
      if (mi === null && kc === null) { errors.push('运动第' + (i + 1) + '项数值无效'); return; }
      clean.ex.push({ t: String(x.t || '运动'), min: mi || 0, kcal: kc || 0 });
    });
  }
  return { ok: true, data: clean, errors: errors };
}

/* 外层解析：接受 JSON 文本 / 完整 URL / 单条对象 / {List:[...]} 批量。
   批量时每项各自带 d（日期），逐项解析；汇总由调用方处理。 */
function parseHealthPayload(text) {
  let raw = String(text || '').trim();
  if (!raw) return { ok: false, errors: ['数据为空'] };
  // 若传入的是完整 URL，取 health 参数
  try {
    if (/^https?:\/\//i.test(raw)) {
      const v = new URL(raw).searchParams.get('health');
      if (v) raw = decodeURIComponent(v);
    }
  } catch (e) {}
  let d;
  try { d = JSON.parse(raw); } catch (e) { return { ok: false, errors: ['JSON 格式错误：' + e.message] }; }
  if (!d || typeof d !== 'object' || Array.isArray(d)) return { ok: false, errors: ['数据必须是对象'] };
  // 批量：{"List":[{...},{...}]} —— 每项独立解析，日期各自取 d
  if (Array.isArray(d.List)) {
    if (!d.List.length) return { ok: true, batch: [], errors: ['List 为空'] };
    const batch = d.List.map((x, i) => {
      if (!x || typeof x !== 'object' || Array.isArray(x)) return { ok: false, errors: ['第' + (i + 1) + '项不是对象'] };
      return parseHealthItem(x);
    });
    // 元数据容错：循环次数/开始时间等附带信息不参与导入，仅记录提示
    const notes = [];
    if (d.count !== undefined && Number(d.count) !== d.List.length)
      notes.push('声明循环次数 ' + d.count + ' 与 List 长度 ' + d.List.length + ' 不符，按实际 List 导入');
    return { ok: true, batch: batch, errors: notes };
  }
  // 单条（兼容旧格式）
  const r = parseHealthItem(d);
  return { ok: true, data: r.data, errors: r.errors };
}

/* 挂到全局：保持既有调用点零改动；同时支持 Node 侧单测 */
if (typeof window !== 'undefined') {
  window.parseHealthItem = parseHealthItem;
  window.parseHealthPayload = parseHealthPayload;
}
if (typeof module !== 'undefined' && module.exports) {
  module.exports = { parseHealthItem, parseHealthPayload };
}
