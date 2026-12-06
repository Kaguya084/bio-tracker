/* =================================================================
   云同步层（本地优先 + 可选上云）
   - 默认关闭：未登录时所有操作都是纯本地 no-op
   - 身份：由 Auth 模块注入 uid + token（CloudBase 官方 Auth）
   - 模式：全量快照 —— 上传整个 DB 覆盖云端；拉取以云端为准整份替换本机
   - journal（心情日记）永不进入快照 —— 隐私硬约束
   依赖：store.js（DB）、bus.js（Bus）、auth.js（注入身份）
   ================================================================= */
const Sync = (() => {
  const LS_DEVICE = 'bio_device_id';
  const LS_LAST = 'bio_sync_last';
  const ENDPOINT = () => window.SYNC_ENDPOINT || ''; // 云函数网关地址

  const deviceId = (() => {
    let id = localStorage.getItem(LS_DEVICE);
    if (!id) { id = 'd' + Date.now().toString(36) + Math.random().toString(36).slice(2, 8); localStorage.setItem(LS_DEVICE, id); }
    return id;
  })();

  /* 身份由 auth.js 注入；getUid/getToken 是返回 Promise 的异步函数 */
  let identity = null;
  const isOn = () => !!(identity && typeof identity.getUid === 'function');
  const setIdentityFromAuth = (fns) => { identity = fns; };
  const clearIdentity = () => { identity = null; };

  /* 进快照的数据桶：journal 永不入云（隐私硬约束），settings 只取身体特征 6 项 */
  const SNAPSHOT_BUCKETS = ['water', 'sleep', 'diet', 'ex', 'steps', 'foods', 'sportProfile', 'sportPlans', 'sportFeedbacks'];
  const BODY_KEYS = ['weight', 'height', 'age', 'sex', 'act', 'adj'];

  /* 生成完整快照：整个 DB 的数据桶 + 身体特征，明确排除 journal 与本机偏好 */
  function buildSnapshot() {
    const snap = {};
    SNAPSHOT_BUCKETS.forEach(b => { snap[b] = DB[b]; });
    snap.bodyProfile = BODY_KEYS.reduce((o, k) => { o[k] = DB.settings[k]; return o; }, {});
    return snap;
  }

  /* 应用快照：以云端为准整份替换数据桶；保留本机 journal 与本机偏好
     （主题/提醒/杯量等不进快照，pull 后原样保留） */
  function applySnapshot(snap) {
    if (!snap || typeof snap !== 'object') return false;
    SNAPSHOT_BUCKETS.forEach(b => {
      if (snap[b] !== undefined) DB[b] = snap[b];
    });
    const bp = snap.bodyProfile || {};
    BODY_KEYS.forEach(k => { if (bp[k] !== undefined) DB.settings[k] = bp[k]; });
    save();
    Bus.emit('sync:applied', snap);
    return true;
  }

  async function call(op, extra) {
    if (!ENDPOINT()) throw new Error('云端地址未配置（本地模式）');
    if (!isOn()) throw new Error('未登录');
    const token = await identity.getToken();
    const resp = await fetch(ENDPOINT() + '/sync', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token },
      body: JSON.stringify(Object.assign({ op }, extra || {}))
    });
    if (resp.status === 401) throw new Error('登录已过期，请重新登录');
    const data = await resp.json();
    if (!data.ok) throw new Error(data.error || '同步失败');
    return data.data;
  }

  return {
    deviceId,
    isOn,
    setIdentityFromAuth: setIdentityFromAuth,
    clearIdentity: clearIdentity,
    async push() {
      if (!isOn()) return { skipped: true };
      const result = await call('push', { snapshot: buildSnapshot(), updated_at: Date.now() });
      return { applied: result.applied ? 1 : 0 };
    },
    async pull() {
      if (!isOn()) return { skipped: true, rows: [] };
      // 全量快照：云端有数据就整份替换本机（journal 与本机偏好保留）
      const result = await call('pull', {});
      const applied = result && result.snapshot ? (applySnapshot(result.snapshot) ? 1 : 0) : 0;
      localStorage.setItem(LS_LAST, String(Date.now())); // 仅状态显示
      return { applied };
    },
    /* 供设置页显示状态 */
    status() {
      return {
        on: isOn(),
        email: localStorage.getItem('bio_auth_email') || '',
        device: deviceId,
        last: localStorage.getItem(LS_LAST) || '—'
      };
    }
  };
})();
