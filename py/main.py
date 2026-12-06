# =================================================================
# 校园健康助手 · 浏览器内 Python 计算内核（改进版：计划规则引擎 v2）
# 课程：计算思维与Python语言 —— 作业演示
#
# 设计原则（答辩可讲）：
#   1. 抽象：所有函数只处理 dict / list / 基本类型，不碰 DOM、不碰 localStorage
#   2. 分治：时间区间 -> 按天聚合 -> 自然周 -> 前后半段趋势
#   3. 鲁棒：缺失 != 0、异常值排除、样本不足不下结论（三条防幻觉硬规则）
#   4. 可评估：self_test() 对固定样例断言，结果可量化展示
#
# 与 JS 的桥：唯一入口 py_compute(req_text: str) -> str（JSON in / JSON out）
#
# =================================================================
# v2 计划规则引擎改动（JS 侧镜像需同步的清单）：
#   1. 行动增加稳定字段 id（'a1'/'a2'），反馈优先用 action_id 关联，
#      兼容旧的 item_index（越界/负数不再误改，记入 warnings）。
#   2. 计划对象新增 base_actions（未叠加 context 的骨架）。context 只在
#      展示前应用一次；revise 从 base_actions 重放，不再二次叠加。
#   3. sp_apply_context 返回 {'actions', 'applied'}；duration_delta 只作用
#      于主行动（与文案「主行动延长 N 分钟」一致）；form_override 未生效时
#      applied['form_override']=False，文案不再凭空声称"已改拉伸"。
#   4. sp_revise_actions：困难类型优先于完成状态（done+太累 不会 +10）；
#      返回新增 warnings；change_log 增加字段级 changes 列表
#      （强度/触发点变化现在可见）。
#   5. busy_slots 支持三种写法（旧格式全兼容）：
#      粗时段 '上午/下午/晚上'；完整时段名 '07:00 起床后'；
#      星期+时段 '周一 晚上' / '周二 07:00 起床后' / '周一晚上'。
#      无法识别的条目被忽略（不误伤），全部时段被占用时 build 返回 []，
#      由文案提示用户调整档案，不再硬塞 21:00。
#   6. available_days_per_week 真正决定行动覆盖的星期（main=days-1、alt=1；
#      days<=2 时只给一条），且避开对应星期被占用的时段。
#   7. 次行动时长不再超出每次可投入时间（原 max(20, per+10) 改为 per）。
#   8. norm_action 旧计划兼容修复：slot 取 ' '.join(parts[1:])（原只取
#      parts[1] 丢掉"起床后"，导致触发点查表失败）。
# =================================================================
import json
import math
from datetime import date, timedelta, datetime

# ---------- 常量（防幻觉规则的参数） ----------
MIN_DAYS = 3                 # 有效天数不足 3 天 -> insufficient
WEEKLY_GOAL_MIN = 150        # 每周运动目标（分钟）
ANOMALY_RANGE = (1, 300)     # 单次运动时长的合理区间（分钟）


# ---------- 工具：统一舍入，消除 JS Math.round 与 Python round 的差异 ----------
def rhalf(x, nd=0):
    """四舍五入（.5 向上），与 JavaScript Math.round 对齐。
    Python 内置 round() 是银行家舍入，直接对照会导致 JS/Python 结果不一致。"""
    p = 10 ** nd
    return math.floor(x * p + 0.5) / p


def to_float(x, default=None):
    """安全转 float：None / 空串 / 非法值 -> default。缺失值不伪造为 0。"""
    if x is None or x == '':
        return default
    try:
        return float(x)
    except (TypeError, ValueError):
        return default


# =================================================================
# 分区一：防幻觉三条硬规则
# =================================================================
def is_anomalous(field, value):
    """规则②：异常值判定。超范围的分钟数不参与统计。"""
    if value is None or field != 'min':
        return False
    return value < ANOMALY_RANGE[0] or value > ANOMALY_RANGE[1]


def normalize_ex_item(x):
    """规则①：归一化。缺失的 min 保留 None，绝不填 0。"""
    x = x or {}
    m = to_float(x.get('min'))
    return {
        't': x.get('t'),
        'min': m,
        'int': x.get('int') or 'm',
        'kcal': x.get('kcal') or 0,
        'note': x.get('note') or '',
        '_anomaly': is_anomalous('min', m),
    }


def date_range(start, end):
    """生成闭区间日期列表 [start, end]，作为统计的时间轴。"""
    y, m, d = [int(v) for v in start.split('-')]
    cur = date(y, m, d)
    ey, em, ed = [int(v) for v in end.split('-')]
    last = date(ey, em, ed)
    out = []
    while cur <= last:
        out.append(cur.isoformat())
        cur += timedelta(days=1)
    return out


# =================================================================
# 分区二：运动统计（镜像 js/ai/guard.js 的 sp* 系列）
# =================================================================
def sp_summarize_exercise(ex, start, end):
    """输入：ex = {'2026-11-27': [{t,min,int,kcal,note}, ...]}
    输出：与 JS spSummarizeExercise 同结构的 dict（字段逐一对齐）。"""
    ex_by_date = ex or {}
    all_days = date_range(start, end)
    per_day = {}
    by_type = {}
    excluded = []
    valid_sessions = 0
    missing_count = 0
    anomaly_count = 0
    total_min = 0.0
    valid_days_set = set()

    for d in all_days:
        arr = ex_by_date.get(d) or []
        if not arr:
            continue
        for raw in arr:
            x = normalize_ex_item(raw)
            if x['_anomaly']:
                anomaly_count += 1
                excluded.append({'date': d, 'kind': 'anomaly', 'type': x['t'], 'min': x['min']})
                continue
            if x['min'] is None:
                missing_count += 1
                excluded.append({'date': d, 'kind': 'missing', 'type': x['t'], 'min': None})
                continue
            valid_sessions += 1
            valid_days_set.add(d)
            total_min += x['min']
            per_day[d] = per_day.get(d, 0) + x['min']
            k = x['t'] or '未填写'
            slot = by_type.setdefault(k, {'count': 0, 'minutes': 0})
            slot['count'] += 1
            slot['minutes'] += x['min']

    valid_days = len(valid_days_set)
    total = len(all_days)
    durs = list(per_day.values())
    mean = rhalf(sum(durs) / len(durs), 1) if durs else None
    srt = sorted(durs)
    if not srt:
        median = None
    elif len(srt) % 2:
        median = srt[len(srt) // 2]
    else:
        median = rhalf((srt[len(srt) // 2 - 1] + srt[len(srt) // 2]) / 2, 1)

    # 前后半段对比
    half = len(all_days) // 2
    f_days = [d for d in all_days[:half] if d in per_day]
    s_days = [d for d in all_days[half:] if d in per_day]
    f_avg = rhalf(sum(per_day[d] for d in f_days) / len(f_days), 1) if f_days else None
    s_avg = rhalf(sum(per_day[d] for d in s_days) / len(s_days), 1) if s_days else None
    if f_avg is not None and s_avg is not None:
        diff = s_avg - f_avg
        direction = '上升' if diff > 2 else ('下降' if diff < -2 else '基本持平')
        delta = rhalf(diff, 1)
    else:
        direction, delta = '数据不足', None

    # 自然周
    weeks = []
    for i in range(0, len(all_days), 7):
        chunk = all_days[i:i + 7]
        mins = sum(per_day.get(d, 0) for d in chunk)
        has = any(d in per_day for d in chunk)
        weeks.append({
            'range': [chunk[0], chunk[-1]],
            'minutes': rhalf(mins, 1),
            'target': WEEKLY_GOAL_MIN,
            'met': bool(has and mins >= WEEKLY_GOAL_MIN),
            'has_data': has,
            'has_full_week': len(chunk) == 7,
        })

    missing_records = [r for r in excluded if r['kind'] == 'missing']
    return {
        'period': {'start': start, 'end': end, 'days': total},
        'coverage': {
            'total_days': total,
            'days_with_valid_record': valid_days,
            'coverage_ratio': rhalf(valid_days / total, 3) if total else 0,
            'missing_days': total - valid_days,
        },
        'counts': {
            'records_valid': valid_sessions,
            'records_missing_value': missing_count,
            'records_excluded': anomaly_count,
        },
        'totals': {'sessions': valid_sessions, 'minutes': rhalf(total_min, 1)},
        'averages': {
            'minutes_per_session': rhalf(total_min / valid_sessions, 1) if valid_sessions else None,
            'minutes_per_valid_day': rhalf(total_min / valid_days, 1) if valid_days else None,
            'mean_per_day': mean,
            'median_per_day': median,
        },
        'per_day': per_day,
        'weeks': weeks,
        'trend': {'first_half_avg': f_avg, 'second_half_avg': s_avg,
                  'delta': delta, 'direction': direction},
        'by_type': by_type,
        'excluded_records': excluded,
        'missing_value_records': missing_records,
        'insufficient': valid_days < MIN_DAYS,   # 规则③
        '_notes': human_notes({
            'period': {'start': start, 'end': end, 'days': total},
            'coverage': {'total_days': total, 'days_with_valid_record': valid_days,
                         'coverage_ratio': rhalf(valid_days / total, 3) if total else 0,
                         'missing_days': total - valid_days},
            'counts': {'records_missing_value': missing_count, 'records_excluded': anomaly_count},
            'insufficient': valid_days < MIN_DAYS,
        }),
    }


def human_notes(s):
    """与 JS spHumanNotes 一致：把数据边界写成人类可读的提示。"""
    c = s['coverage']
    notes = [
        f"日期区间：{s['period']['start']} 至 {s['period']['end']}，共 {s['period']['days']} 天",
        f"有效记录覆盖：{c['days_with_valid_record']}/{c['total_days']} 天"
        f"（{rhalf(c['coverage_ratio'] * 100)}%），{c['missing_days']} 天无任何记录",
    ]
    if s['counts'].get('records_missing_value'):
        notes.append(f"{s['counts']['records_missing_value']} 条记录没有填写分钟数：不进均值，也不当作 0")
    if s['counts'].get('records_excluded'):
        notes.append(f"{s['counts']['records_excluded']} 条记录被判定为异常值，已排除在统计之外")
    if s.get('insufficient'):
        notes.append(f"有效天数不足 {MIN_DAYS} 天：只描述已观察到的现象，不作趋势与因果判断")
    return notes


def sp_to_payload(s):
    """AI 输入契约：去掉 has_full_week 等内部字段，缺失数据用 null 而非 0。"""
    return {
        'kind': 'exercise', 'kind_label': '运动', 'unit': '分钟',
        'period': s['period'], 'coverage': s['coverage'], 'counts': s['counts'],
        'averages': s['averages'], 'totals': s['totals'], 'trend': s['trend'],
        'by_type': s['by_type'],
        'weeks': [{'range': w['range'],
                   'minutes': w['minutes'] if w['has_data'] else None,
                   'target': w['target'],
                   'met': (w['met'] if (w['has_data'] and w['has_full_week']) else None),
                   'has_data': w['has_data']} for w in s['weeks']],
        'insufficient': s['insufficient'],
        'excluded_records': s['excluded_records'],
        'missing_value_records': s['missing_value_records'],
    }


# =================================================================
# 分区二·B：运动计划规则引擎 v2（从 index.html 的 JS 迁入并修复 P0 问题）
# 决策全部在这里产出；显示文案是规则的自然语言映射，不含 AI。
# =================================================================
SP_TIME_SLOTS = [
    ('07:00 起床后', '上午'),
    ('12:30 午饭后', '下午'),
    ('17:30 晚饭前', '下午'),
    ('21:00 晚自习后', '晚上'),
]
SP_TRIGGERS = {
    '07:00 起床后': '起床洗漱完立刻出门，不等手机',
    '12:30 午饭后': '吃完午饭放下餐盘直接去',
    '17:30 晚饭前': '下午最后一节课结束后直接去',
    '21:00 晚自习后': '离开自习室回宿舍前顺路完成',
}
SP_DIFF = {
    '没时间': '把单次时长压缩，并挪到更靠前的空档',
    '太累': '降低强度、缩短时长，换成恢复性活动',
    '场地不方便': '改到宿舍或楼下空地，去掉器材依赖',
    '忘记': '绑定到一个固定动作作为触发点',
    '不想做': '换成你偏好的运动形式',
    '天气不好': '改为室内版本',
}
INTENSITY_ORDER = ['低', '中', '高']
SP_PERIODS = ('上午', '下午', '晚上')
SP_WEEKDAYS = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
DEFAULT_WHEN = '周一 07:00 起床后'


def norm_action(a):
    """兼容旧计划：缺 slot/intensity/trigger 一律补默认值，不丢字段。
    slot 解析取 when 中除星期外的全部（修复旧版只取 parts[1] 丢字的 bug）。"""
    a = a or {}
    when = str(a.get('when') or DEFAULT_WHEN)
    parts = when.split(' ')
    slot = ' '.join(parts[1:]).strip() if len(parts) > 1 else ''
    if slot not in SP_TRIGGERS:
        fixed = None
        for name in SP_TRIGGERS:
            if slot and name.split(' ')[0] == slot:   # 旧数据只写了时间 '12:30'
                fixed = name
                break
        slot = fixed or '07:00 起床后'
    return {
        'id': a.get('id'),
        'when': when,
        'slot': slot,
        'where': a.get('where') or '操场',
        'action_type': a.get('action_type') or '快走',
        'duration_min': int(clamp(to_float(a.get('duration_min'), 30) or 30, 10, 120)),
        'intensity': a.get('intensity') or '低',
        'trigger': a.get('trigger') or SP_TRIGGERS.get(slot, '固定时间一到就开始'),
    }


def _parse_busy(entries):
    """解析忙碌时段，兼容三种写法（旧数据不用改）：
      粗时段：'上午' / '下午' / '晚上'
      完整时段名：'07:00 起床后'
      星期 + 时段：'周一 晚上'、'周二 07:00 起床后'、'周一晚上'（无空格也认）
      只写星期（如 '周三'）：视为当天全天忙
    返回 (parsed, unknown)：parsed = [{'wd','period','slot'}]；
    unknown 为无法识别的原始条目（忽略不误伤，交给界面提示）。"""
    parsed, unknown = [], []
    for e in entries or []:
        s = str(e or '').strip()
        if not s:
            continue
        wd = None
        rest = s
        for w in SP_WEEKDAYS:
            if s.startswith(w):
                wd = w
                rest = s[len(w):].strip()
                break
        if rest in SP_PERIODS:
            parsed.append({'wd': wd, 'period': rest, 'slot': None})
        elif rest in SP_TRIGGERS:
            parsed.append({'wd': wd, 'period': None, 'slot': rest})
        elif wd and not rest:
            parsed.append({'wd': wd, 'period': None, 'slot': None})   # 当天全天忙
        else:
            hit = False
            for p in SP_PERIODS:
                if p in s:
                    parsed.append({'wd': wd, 'period': p, 'slot': None})
                    hit = True
            for name in SP_TRIGGERS:
                if name in s:
                    parsed.append({'wd': wd, 'period': None, 'slot': name})
                    hit = True
            if not hit:
                unknown.append(s)
    return parsed, unknown


def _slot_period(slot):
    for name, period in SP_TIME_SLOTS:
        if name == slot:
            return period
    return None


def _slot_blocked(wd, slot, parsed):
    """slot 在星期 wd（None 表示不限定星期）是否被占用。"""
    period = _slot_period(slot)
    for e in parsed:
        if e['wd'] is not None and e['wd'] != wd:
            continue
        if e['slot'] and e['slot'] == slot:
            return True
        if e['period'] and e['period'] == period:
            return True
        if not e['slot'] and not e['period']:
            return True   # 只写了星期：当天任何时段都忙
    return False


def sp_free_slots(profile):
    """完全不被忙碌时段占用的 slot 名列表。可能为空——调用方必须处理空列表，
    不再兜底硬塞 '21:00 晚自习后'（旧版的隐患）。"""
    parsed, _unknown = _parse_busy((profile or {}).get('busy_slots'))
    return [slot for slot, _p in SP_TIME_SLOTS if not _slot_blocked(None, slot, parsed)]


def _usable_weekdays(slot, parsed):
    """某 slot 在一周里哪些星期可用。"""
    return [wd for wd in SP_WEEKDAYS if not _slot_blocked(wd, slot, parsed)]


def _pick_weekdays(n, cands):
    """从候选星期里均匀取 n 个（保持一周内分散）。不足时给全部候选。"""
    cands = cands or []
    if n <= 0 or not cands:
        return []
    if n >= len(cands):
        return list(cands)
    step = len(cands) / n
    out = []
    for i in range(n):
        d = cands[min(len(cands) - 1, int(i * step))]
        if d not in out:
            out.append(d)
    return out


def _intensity_down(level):
    """强度降一级，最低为低。多因子冲突时只调一次。"""
    try:
        i = INTENSITY_ORDER.index(level)
    except ValueError:
        i = 0
    return INTENSITY_ORDER[max(0, i - 1)]


def sp_build_actions(profile, summary=None):
    """按用户档案生成 1-2 条行动骨架（含稳定 id）。
    - available_days_per_week 决定行动覆盖的星期：days<=2 只给 1 条（覆盖 days 天），
      否则主行动 days-1 天 + 次行动 1 天；优先避开对应星期被占用的时段。
    - 次行动时长不超过每次可投入时间。
    - 全部时段被占用时返回 []，由上层文案提示用户调整档案，不硬塞。
    summary 参数保留以兼容桥接契约，本版不使用。"""
    p = profile or {}
    per = int(clamp(to_float(p.get('available_min_per_session'), 30) or 30, 10, 120))
    days = int(clamp(to_float(p.get('available_days_per_week'), 4) or 4, 1, 7))
    places = p.get('places') or ['操场']
    disliked = p.get('disliked_types') or []
    liked = [t for t in (p.get('preferred_types') or ['快走']) if t not in disliked]
    main = liked[0] if liked else '快走'
    alt = liked[1] if len(liked) > 1 else ('拉伸' if '拉伸' not in disliked else '快走')
    parsed, _unknown = _parse_busy(p.get('busy_slots'))
    free = [slot for slot, _per in SP_TIME_SLOTS if not _slot_blocked(None, slot, parsed)]
    if not free:
        return []
    usable = {slot: _usable_weekdays(slot, parsed) for slot in free}
    if days <= 2:
        need_main, need_alt, two_items = days, 0, False
    else:
        need_main, need_alt, two_items = days - 1, 1, True

    main_slot = None
    for slot in free:
        if len(usable[slot]) >= max(need_main, 1):
            main_slot = slot
            break
    if main_slot is None:
        main_slot = max(free, key=lambda s: len(usable[s]))
    main_days = _pick_weekdays(min(need_main, len(usable[main_slot])), usable[main_slot])
    if not main_days:
        return []

    intensity = '中' if p.get('goal') in ('减脂', '提升体能') else '低'
    where_main = places[0] if places else '操场'
    where_alt = places[1] if len(places) > 1 else where_main
    actions = [{
        'id': 'a1',
        'when': '、'.join(main_days) + ' ' + main_slot,
        'where': where_main,
        'action_type': main,
        'duration_min': per,
        'intensity': intensity,
        'trigger': SP_TRIGGERS.get(main_slot, '固定时间一到就开始'),
        'slot': main_slot,
    }]
    if two_items:
        alt_slot = None
        for slot in reversed(free):
            if slot != main_slot and usable[slot]:
                alt_slot = slot
                break
        if alt_slot is None and usable[main_slot]:
            alt_slot = main_slot   # 只剩一个空档：同一时段换一天
        if alt_slot:
            used = set(main_days)
            alt_cands = [d for d in usable[alt_slot] if d not in used] or usable[alt_slot]
            alt_days = _pick_weekdays(min(need_alt, len(alt_cands)), alt_cands)
            if alt_days:
                actions.append({
                    'id': 'a2',
                    'when': '、'.join(alt_days) + ' ' + alt_slot,
                    'where': where_alt,
                    'action_type': alt,
                    'duration_min': per,
                    'intensity': intensity,
                    'trigger': SP_TRIGGERS.get(alt_slot, '固定时间一到就开始'),
                    'slot': alt_slot,
                })
    return actions


def sp_set_slot(a, slot):
    """改时段并联动触发点。只接受已知的 slot 名，非法值直接忽略。"""
    if slot not in SP_TRIGGERS:
        return
    prefix = str(a.get('when') or DEFAULT_WHEN).split(' ')[0]
    a['slot'] = slot
    a['when'] = prefix + ' ' + slot
    a['trigger'] = SP_TRIGGERS[slot]


def _snap(a):
    """完整快照（含强度/触发点），用于 change_log 的 from/to 展示。"""
    a = a or {}
    keys = ('id', 'when', 'where', 'action_type', 'duration_min', 'intensity', 'trigger', 'slot')
    return json.dumps({k: a.get(k) for k in keys}, ensure_ascii=False)


_FIELD_LABELS = {
    'when': '时间', 'where': '地点', 'action_type': '形式', 'duration_min': '时长',
    'intensity': '强度', 'trigger': '触发点', 'slot': '时段',
}


def _diff_fields(old, new):
    """字段级 diff：只列真正变化的字段（强度/触发点变化现在可见）。"""
    out = []
    for k in ('when', 'where', 'action_type', 'duration_min', 'intensity', 'trigger', 'slot'):
        o = (old or {}).get(k)
        n = (new or {}).get(k)
        if o != n:
            out.append({'field': k, 'label': _FIELD_LABELS[k], 'from': o, 'to': n})
    return out


def sp_revise_actions(plan, feedbacks, profile, summary=None):
    """按执行反馈逐条调整。
    - 困难类型优先于完成状态：'完成了但太累' 会降强度缩时长，不会 +10。
    - 反馈优先按 action_id 关联（稳定），兼容 item_index；无效/越界索引记入
      warnings，不再误改最后一条。
    - 基于 plan['base_actions']（未叠 context 的骨架）调整，避免 context 二次叠加。
    - change_log 附字段级 changes 列表。summary 参数保留兼容桥接，本版不使用。"""
    p = profile or {}
    plan = plan or {}
    items = plan.get('items') or plan.get('actions') or []
    base_src = plan.get('base_actions') or items
    base = [norm_action(a) for a in base_src] if base_src else []
    if not base:
        base = [norm_action(a) for a in (sp_build_actions(p) or [])]
    if not base:
        return {'actions': [], 'change_log': [],
                'warnings': ['没有可用的行动骨架：请先检查档案中的忙碌时段设置']}
    for i, a in enumerate(base):
        if not a.get('id'):
            a['id'] = 'a' + str(i + 1)   # 旧数据无 id：按位置补，保持兼容

    warnings = []
    change_log = []
    free_cache = None
    for fb in (feedbacks or []):
        idx = None
        fid = fb.get('action_id')
        if fid:
            for i, a in enumerate(base):
                if a.get('id') == fid:
                    idx = i
                    break
            if idx is None:
                warnings.append('反馈指向的行动 ' + str(fid) + ' 不在当前计划中，已忽略')
                continue
        else:
            raw = fb.get('item_index')
            f = to_float(raw)
            if f is None or f != int(f) or int(f) < 0 or int(f) >= len(base):
                warnings.append('反馈 item_index=' + str(raw) + ' 无效或越界，已忽略')
                continue
            idx = int(f)

        status = fb.get('status')
        diff = str(fb.get('difficulty') or '').strip()
        old = dict(base[idx])
        aid = old['id']
        before = _snap(old)
        because = ''
        if diff and diff in SP_DIFF:
            if diff == '没时间':
                base[idx]['duration_min'] = max(15, rhalf(old['duration_min'] * 0.6))
                if free_cache is None:
                    free_cache = sp_free_slots(p)
                if free_cache:
                    cand = free_cache[0]
                    if cand != old.get('slot'):
                        sp_set_slot(base[idx], cand)
                    else:
                        warnings.append('行动 ' + aid + ' 已在最早空档，未再挪时段')
                else:
                    warnings.append('没有可替换的空闲时段，仅压缩时长')
                because = '反馈「没时间」：' + SP_DIFF['没时间']
            elif diff == '太累':
                base[idx]['duration_min'] = max(15, rhalf(old['duration_min'] * 0.7))
                base[idx]['intensity'] = '低'
                because = '反馈「太累」' + ('（虽已完成）' if status == 'done' else '') \
                    + '：' + SP_DIFF['太累'] + '（个人化试验值，按反馈调整）'
            elif diff == '场地不方便':
                others = [w for w in (p.get('places') or []) if w and w != old.get('where')]
                base[idx]['where'] = others[0] if others else '宿舍楼下的空地'
                base[idx]['action_type'] = '快走' if '拉伸' in str(old.get('action_type')) else '拉伸'
                because = '反馈「场地不方便」：' + SP_DIFF['场地不方便']
            elif diff == '忘记':
                base[idx]['trigger'] = '把手机闹钟设在同一时间，响了就换鞋出门'
                because = '反馈「忘记」：' + SP_DIFF['忘记']
            elif diff == '不想做':
                dl = p.get('disliked_types') or []
                liked = [t for t in (p.get('preferred_types') or ['快走'])
                         if t != old.get('action_type') and t not in dl]
                base[idx]['action_type'] = liked[0] if liked \
                    else ('拉伸' if '拉伸' not in dl else '快走')
                because = '反馈「不想做」：' + SP_DIFF['不想做']
            elif diff == '天气不好':
                indoor = [w for w in (p.get('places') or [])
                          if w and ('宿舍' in w or '走廊' in w or '室内' in w)]
                base[idx]['where'] = indoor[0] if indoor else '宿舍或教学楼走廊'
                because = '反馈「天气不好」：' + SP_DIFF['天气不好']
        elif status == 'done':
            base[idx]['duration_min'] = min(90, old['duration_min'] + 10)
            because = '上一轮完成，按小步渐进加 10 分钟（个人化试验值，按反馈调整）'
        elif status == 'partial':
            base[idx]['duration_min'] = max(15, rhalf(old['duration_min'] * 0.8))
            because = ('上一轮只完成了一部分，把量降到能稳定完成的水平；困难是「'
                       + (diff or '未说明') + '」（个人化试验值，按反馈调整）')
        elif diff:
            base[idx]['duration_min'] = max(15, rhalf(old['duration_min'] * 0.8))
            because = ('反馈困难「' + diff + '」暂无对应策略，先降低难度确保能完成'
                       '（个人化试验值，按反馈调整）')
        else:
            warnings.append('行动 ' + aid + ' 的反馈缺少状态与困难信息，未调整')
            continue
        changes = _diff_fields(old, base[idx])
        if changes:
            change_log.append({'item': '行动 ' + aid, 'id': aid, 'from': before,
                               'to': _snap(base[idx]), 'changes': changes, 'because': because})
        else:
            warnings.append('行动 ' + aid + ' 本次无需调整')
    return {'actions': base, 'change_log': change_log, 'warnings': warnings}


def sp_decision_context(db, today, week_days=None, start=None, end=None):
    """一次跨桥返回三项调节因子。缺失不按 0、样本不足不调节、不写因果。
    form_override 只作为"建议"返回，是否真的替换由 sp_apply_context 判定
    （主行动是快走/跑步才生效），文案据此措辞，不再凭空声称。"""
    db = db or {}
    reasons = []
    skipped = []
    intensity_down = False
    duration_delta = 0
    form_override = None

    # --- 睡眠：较个人近 7 天基线下降 >=20% 才降强度（相对基线，非自创绝对阈值） ---
    sleep = db.get('sleep') or {}
    hist = db.get('sleepHist') or []
    target = (db.get('settings') or {}).get('bedTarget') or '23:30'
    days = sorted(sleep.keys())[-8:]
    baseline_days = [d for d in days if d != today]
    today_score = None
    if today in sleep:
        sr = sleep_score(sleep[today], hist, target)
        today_score = sr.get('score') if sr else None
    base_scores = []
    for d in baseline_days:
        sr = sleep_score(sleep[d], hist, target)
        if sr and sr.get('score') is not None:
            base_scores.append(sr['score'])
    if today_score is not None and len(base_scores) >= 3:
        baseline = sum(base_scores) / len(base_scores)
        if baseline > 0 and today_score <= baseline * 0.8:
            intensity_down = True
            reasons.append('今日睡眠评分较近 7 天基线下降约 '
                           + str(round((1 - today_score / baseline) * 100)) + '%，建议降低强度')
        else:
            reasons.append('今日睡眠恢复与近期基线相当，强度维持')
    else:
        skipped.append({'factor': 'sleep', 'reason': '睡眠记录不足（需今日 + 近 7 天至少 3 天），不调节'})

    # --- 步数：研究提示 7000-9000 步为收益平台，不写「WHO 推荐」 ---
    steps = (db.get('steps') or {}).get(today)
    if steps:
        logs = steps.get('logs') or []
        log_sum = sum(to_float(x.get('v'), 0) or 0 for x in logs)
        total = max(to_float(steps.get('synced'), 0) or 0, log_sum)
        if total >= 8000:
            form_override = '拉伸'   # 仅建议；生效与否看 applied
            reasons.append('今日已走 ' + str(round(total))
                           + ' 步，研究提示 7000-9000 步为收益平台，建议主行动改以拉伸为主')
        elif total < 3000:
            duration_delta += 5
            reasons.append('今日步数 ' + str(round(total)) + ' 步偏少，主行动延长 5 分钟（个人化试验值）')
        else:
            reasons.append('今日步数 ' + str(round(total)) + ' 步，维持原安排')
    else:
        skipped.append({'factor': 'steps', 'reason': '今日无步数记录，不按 0 计，不调节'})

    # --- 热量：盈余/赤字阈值为个人化试验值，非指南结论 ---
    goal = kcal_goal(db.get('settings')).get('goal')
    diet_items = (db.get('diet') or {}).get(today) or []
    if diet_items and goal:
        today_kcal = diet_sum(diet_items).get('k', 0)
        balance = today_kcal - goal
        if balance > 300:
            duration_delta += 5
            reasons.append('今日摄入高于目标约 ' + str(round(balance)) + ' kcal，主行动延长 5 分钟（个人化试验值）')
        elif balance < -500:
            intensity_down = True
            reasons.append('今日摄入低于目标约 ' + str(round(-balance)) + ' kcal，建议降低强度（个人化试验值）')
        else:
            reasons.append('今日热量与目标接近，维持原安排')
    else:
        skipped.append({'factor': 'kcal', 'reason': '今日无饮食记录或热量目标未算出，不按 0 计，不调节'})

    who_note = ('WHO 建议成人每周至少 ' + str(WEEKLY_GOAL_MIN)
                + ' 分钟中等强度运动；若当前设定低于该值，可考虑增加每周天数。')
    return {
        'intensity_down': intensity_down, 'duration_delta': duration_delta,
        'form_override': form_override, 'reasons': reasons, 'skipped': skipped,
        'who_note': who_note,
        'factors': {'sleep_score': today_score, 'sleep_baseline_n': len(base_scores)},
    }


def sp_apply_context(actions, context, profile=None):
    """把调节因子作用到骨架上。返回 {'actions', 'applied'}：
    - duration_delta 只作用于主行动（与文案「主行动延长 N 分钟」一致）；
    - form_override 仅当主行动是快走/跑步才替换，applied 里如实记录；
    - 多因子降强度只降一级，不叠加。
    JS 侧注意：本函数返回结构从"列表"改为"对象"，需同步。"""
    c = context or {}
    out = []
    delta = int(c.get('duration_delta') or 0)
    applied = {'intensity_down': False, 'duration_delta': 0, 'form_override': False}
    for i, a in enumerate(actions or []):
        item = norm_action(a)
        if c.get('intensity_down'):
            item['intensity'] = _intensity_down(item['intensity'])
            applied['intensity_down'] = True
        if delta and i == 0:
            item['duration_min'] = int(clamp(item['duration_min'] + delta, 10, 120))
            applied['duration_delta'] = delta
        if (i == 0 and c.get('form_override')
                and item['action_type'] in ('快走', '跑步')):
            item['action_type'] = c['form_override']
            applied['form_override'] = True
        out.append(item)
    return {'actions': out, 'applied': applied}


def _fmt_min(v):
    """分钟数显示：整数不带小数点，与 JS 数字字符串化一致。"""
    f = to_float(v)
    if f is None:
        return '0'
    return str(int(f)) if f == int(f) else str(f)


def _disclaimer():
    return '本安排基于你的记录与启发式规则，非医疗建议。'


def sp_explain_skeleton(s):
    """解释骨架：事实/未知/边界三段，文案沿用原三段式模板。"""
    s = s or {}
    c = s.get('coverage') or {}
    p = s.get('period') or {}
    pct = str(rhalf((c.get('coverage_ratio') or 0) * 100)) + '%'
    observed = []
    unknown = []
    boundary = []
    if not c.get('days_with_valid_record'):
        text = ('### 观察到的现象\n- ' + str(p.get('start')) + ' 至 ' + str(p.get('end'))
                + '（' + str(p.get('days')) + ' 天）内没有可用于统计的有效运动记录。\n\n'
                + '### 尚不能确定的原因\n- 无法判断，因为区间内没有任何有效数值可供比较。\n\n'
                + '### 数据边界\n- 未记录不等于没有运动，也不等于目标未完成。补充记录后再来看变化。')
        return {'facts': [], 'unknowns': [], 'boundaries': [], 'insufficient': True,
                'template_text': text}
    observed.append('- ' + str(p.get('start')) + ' 至 ' + str(p.get('end'))
                    + '（' + str(p.get('days')) + ' 天）中，有 ' + str(c.get('days_with_valid_record'))
                    + ' 天存在有效运动记录，覆盖率为 ' + pct + '；其余 ' + str(c.get('missing_days'))
                    + ' 天没有任何记录。')
    t = s.get('totals') or {}
    a = s.get('averages') or {}
    observed.append('- 共 ' + str(t.get('sessions')) + ' 次有效运动记录，累计 ' + _fmt_min(t.get('minutes'))
                    + ' 分钟，平均每次 ' + _fmt_min(a.get('minutes_per_session')) + ' 分钟、每个有记录的日子 '
                    + _fmt_min(a.get('minutes_per_valid_day')) + ' 分钟。')
    if not s.get('insufficient'):
        tr = s.get('trend') or {}
        if tr.get('first_half_avg') is not None and tr.get('second_half_avg') is not None:
            observed.append('- 前半段日均 ' + _fmt_min(tr.get('first_half_avg')) + ' 分钟，后半段日均 '
                            + _fmt_min(tr.get('second_half_avg')) + ' 分钟，整体呈' + str(tr.get('direction'))
                            + '（差值 ' + _fmt_min(tr.get('delta')) + ' 分钟）。')
        else:
            observed.append('- 前后两段中有一段没有有效记录，因此不做两段对比。')
    by_type = s.get('by_type') or {}
    top = sorted(by_type.keys(), key=lambda k: by_type[k].get('minutes', 0), reverse=True)
    if top:
        name = top[0]
        v = by_type[name]
        observed.append('- 主要形式是' + str(name) + '：' + str(v.get('count')) + ' 次，共 '
                        + _fmt_min(v.get('minutes')) + ' 分钟。')
    for w in (s.get('weeks') or []):
        if not w.get('has_full_week'):
            continue
        if w.get('has_data'):
            observed.append('- ' + str(w['range'][0]) + ' 起一周累计 ' + _fmt_min(w.get('minutes'))
                            + ' 分钟，' + ('达到' if w.get('met') else '未达到') + ' '
                            + _fmt_min(w.get('target')) + ' 分钟的周目标。')
        else:
            observed.append('- ' + str(w['range'][0]) + ' 起这一周没有任何有效运动记录：不按 0 分钟计入，也不判为未达标。')
    if s.get('insufficient'):
        unknown.append('- 有效记录仅 ' + str(c.get('days_with_valid_record'))
                       + ' 天，样本太少，不足以判断趋势，也不足以说明任何变化的原因。')
    else:
        unknown.append('- 记录里能看到的变化，可能是课程安排、天气、睡眠或社交活动共同作用的结果；现有记录没有包含这些信息，因此无法确认是哪一种。')
        unknown.append('- 同时发生的变化不能直接写成因果关系，这里只描述现象。')
    for n in human_notes(s):
        boundary.append('- ' + n)
    text = ('### 观察到的现象\n' + '\n'.join(observed) + '\n\n### 尚不能确定的原因\n'
            + '\n'.join(unknown) + '\n\n### 数据边界\n' + '\n'.join(boundary))
    return {'facts': observed, 'unknowns': unknown, 'boundaries': boundary,
            'insufficient': bool(s.get('insufficient')), 'template_text': text}


def sp_advise_skeleton(profile, s, context=None):
    """建议骨架：档案定骨架 -> 三项因子微调（只作用一次）-> 模板文案。
    计划对象携带 base_actions（未叠 context 的骨架），供下一轮 revise 重放，
    避免 context 二次叠加。无可用空档时给明确提示，不硬塞安排。"""
    p = profile or {}
    c = context or {}
    s = s or {}
    built = sp_build_actions(p)
    if not built:
        parsed, unknown_busy = _parse_busy(p.get('busy_slots'))
        lines = ['### 暂时无法给出安排',
                 '- 你标注的忙碌时段覆盖了全部可选时段，系统不硬塞安排。']
        if unknown_busy:
            lines.append('- 有 ' + str(len(unknown_busy)) + ' 条忙碌时段无法识别（'
                         + '、'.join(unknown_busy) + '），请改成「上午/下午/晚上」「07:00 起床后」或「周一 晚上」的写法。')
        lines += ['- 请在档案中调整忙碌时段后再生成。',
                  '- ' + _disclaimer()]
        return {'actions': [], 'base_actions': [], 'no_slot': True, 'basis': dict(p),
                'reason': [], 'constraints': {'skipped': c.get('skipped') or []},
                'template_text': '\n'.join(lines)}
    res = sp_apply_context(built, c, p)
    actions = res['actions']
    applied = res['applied']
    cov = (s.get('coverage') or {})
    per = int(to_float(p.get('available_min_per_session'), 30) or 30)
    days = int(to_float(p.get('available_days_per_week'), 4) or 4)
    lines = ['### 结合你的情况',
             '- 可投入时间：每次约 ' + str(per) + ' 分钟，每周约 ' + str(days) + ' 天。',
             '- 场地：' + ('、'.join(p.get('places') or []) or '操场') + '；偏好 '
             + ('、'.join(p.get('preferred_types') or []) or '快走') + '；不选择 '
             + ('、'.join(p.get('disliked_types') or []) or '（无）') + '。',
             '- 近期有效记录覆盖 ' + str(cov.get('days_with_valid_record')) + '/'
             + str(cov.get('total_days')) + ' 天（' + str(rhalf((cov.get('coverage_ratio') or 0) * 100))
             + '%），建议按下面的安排起步。', '', '### 这一周的两件事']
    for i, act in enumerate(actions):
        lines.append(str(i + 1) + '. **' + str(act['when']) + '**，在' + str(act['where'])
                     + '做' + str(act['duration_min']) + '分钟' + str(act['action_type'])
                     + '（强度：' + str(act['intensity']) + '）。触发点：' + str(act['trigger']) + '。')
    lines += ['', '### 为什么这样安排',
              '- 避开了你标注的忙碌时段（' + ('、'.join(p.get('busy_slots') or []) or '无')
              + '），落在校园里容易执行的空档。',
              '- 每次时长按你能投入的 ' + str(per) + ' 分钟设定，不做需要额外通勤的安排。']
    reasons = list(c.get('reasons') or [])
    if reasons:
        lines.append('- 结合其它记录：' + '；'.join(reasons) + '。')
    if c.get('form_override') and not applied['form_override']:
        lines.append('- 注：建议改以拉伸为主未生效（主行动不是快走/跑步），维持原形式。')
    lines.append('- ' + str(c.get('who_note') or ''))
    lines.append('- ' + _disclaimer())
    return {'actions': actions, 'base_actions': built, 'basis': dict(p),
            'reason': reasons,
            'constraints': {'skipped': c.get('skipped') or [],
                            'intensity_down': bool(c.get('intensity_down')),
                            'duration_delta': c.get('duration_delta') or 0,
                            'applied': applied},
            'template_text': '\n'.join(lines)}


def sp_revise_skeleton(plan, feedbacks, profile, context=None):
    """调整骨架：基于上一轮 base_actions 重放反馈（context 不二次叠加）
    -> 本轮 context 只应用一次 -> 与用户上一轮看到的行动做字段级 diff。"""
    p = profile or {}
    c = context or {}
    r = sp_revise_actions(plan, feedbacks, p)
    warnings = list(r.get('warnings') or [])
    if not r['actions']:
        lines = ['### 暂时无法调整',
                 '- 当前没有可调整的行动骨架，请先检查档案中的忙碌时段设置。',
                 '- ' + _disclaimer()]
        return {'actions': [], 'base_actions': [], 'change_log': [], 'warnings': warnings,
                'basis': dict(p), 'reason': [],
                'constraints': {'skipped': c.get('skipped') or []},
                'template_text': '\n'.join(lines)}
    res = sp_apply_context(r['actions'], c, p)
    actions = res['actions']
    applied = res['applied']
    old_shown = [norm_action(a) for a in ((plan or {}).get('actions')
                                          or (plan or {}).get('items') or [])]
    old_by_id = {a.get('id'): a for a in old_shown}
    reason_map = {e.get('id'): e.get('because') for e in r['change_log']}
    change_log = []
    for i, new_a in enumerate(actions):
        old_a = old_by_id.get(new_a.get('id')) or (old_shown[i] if i < len(old_shown) else None)
        changes = _diff_fields(old_a, new_a)
        if not changes:
            continue
        aid = new_a.get('id') or ('a' + str(i + 1))
        change_log.append({'item': '行动 ' + str(aid), 'id': aid,
                           'from': _snap(old_a), 'to': _snap(new_a),
                           'changes': changes,
                           'because': reason_map.get(aid) or '结合睡眠/步数/热量记录调节'})
    lines = ['### 根据你的反馈，这一周改为']
    for i, act in enumerate(actions):
        lines.append(str(i + 1) + '. **' + str(act['when']) + '**，在' + str(act['where'])
                     + '做' + str(act['duration_min']) + '分钟' + str(act['action_type'])
                     + '（强度：' + str(act['intensity']) + '）。触发点：' + str(act['trigger']) + '。')
    lines += ['', '### 改了什么，为什么']
    if change_log:
        for item in change_log:
            detail = '；'.join(str(ch['label']) + ' 由「' + str(ch['from']) + '」改为「'
                               + str(ch['to']) + '」' for ch in item['changes'])
            lines.append('- ' + str(item['item']) + '：' + detail + '。原因：' + str(item['because']))
    else:
        lines.append('- 本轮没有需要修改的内容，保持上一版安排。')
    for w in warnings:
        lines.append('- 注意：' + w)
    for note in (c.get('reasons') or []):
        lines.append('- 结合其它记录：' + note + '。')
    if c.get('form_override') and not applied['form_override']:
        lines.append('- 注：建议改以拉伸为主未生效（主行动不是快走/跑步），维持原形式。')
    lines.append('- ' + _disclaimer())
    return {'actions': actions, 'base_actions': r['actions'], 'change_log': change_log,
            'warnings': warnings, 'basis': dict(p),
            'reason': list(c.get('reasons') or []),
            'constraints': {'skipped': c.get('skipped') or [], 'applied': applied},
            'template_text': '\n'.join(lines)}


# =================================================================
# 分区三：基础统计（对应 index.html 的纯计算函数）
# =================================================================
def clamp(v, a, b):
    return max(a, min(b, v))


def kcal_goal(settings):
    """Mifflin-St Jeor 公式：BMR -> TDEE -> 目标热量（下限 1200）。"""
    s = settings or {}
    w = to_float(s.get('weight'), 60) or 60
    h = to_float(s.get('height'), 170) or 170
    age = to_float(s.get('age'), 30) or 30
    sex = s.get('sex', 'f')
    act = to_float(s.get('act'), 1.55) or 1.55
    adj = to_float(s.get('adj'), 0) or 0
    bmr = 10 * w + 6.25 * h - 5 * age + (5 if sex == 'm' else -161)
    tdee = bmr * act
    return {'bmr': math.floor(bmr + 0.5), 'tdee': math.floor(tdee + 0.5),
            'goal': max(1200, math.floor((tdee + adj) / 10 + 0.5) * 10)}


def diet_sum(items):
    """饮食四项累加。"""
    out = {'k': 0, 'p': 0, 'c': 0, 'f': 0}
    for it in items or []:
        for key in out:
            out[key] += to_float(it.get(key), 0) or 0
    return out


def _bed_minutes(hhmm):
    """就寝时刻 → 分钟；凌晨(<12:00)归次日，便于算术平均。"""
    p = str(hhmm or '').split(':')
    if len(p) < 2 or not p[0].isdigit():
        return None
    v = int(p[0]) * 60 + int(p[1])
    if v < 720:
        v += 1440
    return v


def _stage_min(s):
    """单段时长（分钟）；用 datetime 解析含日期的 ISO 时间。"""
    try:
        a = datetime.fromisoformat(s.get('start'))
        b = datetime.fromisoformat(s.get('end'))
        d = (b - a).total_seconds() / 60
        return d if d > 0 else 0
    except Exception:
        return 0


def sleep_grade(s):
    return '非常低' if s <= 40 else '低' if s <= 60 else '一般' if s <= 80 else '高' if s <= 95 else '非常高'


def local_date(ts):
    """毫秒时间戳 → 本地 YYYY-MM-DD（JS 侧 localDate 的 Python 版）。"""
    d = datetime.fromtimestamp(ts / 1000)
    return d.strftime('%Y-%m-%d')


def split_sessions(stages, gap_min=120):
    """按相邻段间隔切分睡眠 session；规则与 JS splitSessions 一致。"""
    out, cur = [], []
    for s in stages or []:
        try:
            a = datetime.fromisoformat(s['start'])
        except Exception:
            a = None
        if cur:
            try:
                prev_end = datetime.fromisoformat(cur[-1]['end'])
                if a and (a - prev_end).total_seconds() / 60 > gap_min:
                    out.append(cur)
                    cur = []
            except Exception:
                pass
        cur.append(s)
    if cur:
        out.append(cur)
    res = []
    for ss in out:
        starts, ends = [], []
        minutes = 0.0
        for s in ss:
            minutes += _stage_min(s)
            try:
                starts.append(datetime.fromisoformat(s['start']))
                ends.append(datetime.fromisoformat(s['end']))
            except Exception:
                pass
        start = min(starts) if starts else None
        end = max(ends) if ends else None
        has_stage = any(str(s.get('type', '')).lower() in ('core', 'deep', 'rem') for s in ss)
        res.append({
            'stages': ss, 'minutes': minutes, 'hasStage': has_stage,
            'wakeDate': end.strftime('%Y-%m-%d') if end else '',
            'startHour': start.hour if start else -1,
            'startMs': int(start.timestamp() * 1000) if start else 0,
        })
    return res


def classify_sessions(sessions, d):
    """主睡眠取起床日=d且含阶段的最长段；午睡为空type+10-17点+<4h，归发生日。"""
    mains = sorted([s for s in sessions if s['wakeDate'] == d and s['hasStage']],
                   key=lambda x: -x['minutes'])
    naps = [s for s in sessions if not s['hasStage'] and 10 <= s['startHour'] < 17 and s['minutes'] < 240]
    nap_by = {}
    for s in naps:
        day = local_date(s['startMs'])
        empty_min = sum(_stage_min(x) for x in s['stages'] if str(x.get('type', '')) == '')
        if day not in nap_by:
            nap_by[day] = {'date': day, 'minutes': 0.0, 'count': 0}
        nap_by[day]['minutes'] += empty_min
        nap_by[day]['count'] += 1
    skipped = sum(1 for s in sessions if (not mains or s is not mains[0]) and s not in naps)
    return {'main': mains[0] if mains else None, 'naps': list(nap_by.values()), 'skipped': skipped}


def sleep_summary(stages):
    """阶段聚合：各阶段分钟 / 总睡眠 / 卧床 / 入睡时刻 / 夜醒次数。"""
    by = {'core': 0.0, 'deep': 0.0, 'rem': 0.0, 'awake': 0.0}
    first = last = None
    for s in stages or []:
        t = str(s.get('type', '')).lower()
        if t in by:
            by[t] += _stage_min(s)
        try:
            a = datetime.fromisoformat(s['start'])
            b = datetime.fromisoformat(s['end'])
            if first is None or a < first:
                first = a
            if last is None or b > last:
                last = b
        except Exception:
            pass
    sleep = by['core'] + by['deep'] + by['rem']
    inbed = (last - first).total_seconds() / 60 if first and last else 0
    return {'by': by, 'sleep': sleep, 'inbed': inbed,
            'bed': first.strftime('%H:%M') if first else '',
            'awakeCount': sum(1 for s in (stages or []) if str(s.get('type', '')).lower() == 'awake')}


def parse_sleep_payload(payload):
    """切分 + 分类 + 聚合一次完成，供导入链路直接消费（JS 侧对应 splitSessions+classifySessions）。"""
    payload = payload or {}
    d = payload.get('d', '')
    stages = ((payload.get('sleep') or {}).get('stages')) or []
    sessions = split_sessions(stages)
    cls = classify_sessions(sessions, d)
    result = {'main': None, 'naps': cls['naps'], 'skipped': cls['skipped']}
    if cls['main']:
        sm = sleep_summary(cls['main']['stages'])
        result['main'] = {'stages': cls['main']['stages'], 'sleep': sm['sleep'],
                          'bed': sm['bed'], 'count': len(cls['main']['stages'])}
    return result


def sleep_score(r, bed_hist=None, bed_target='23:30'):
    """睡眠评分 v2 —— 共享常量表（JS / Python 必须逐字一致）
       TARGET_H=8; DEEP_PCT=[13,23]; REM_PCT=[20,25];
       AWAKEN=[100,75,55,35,15,8]; BED_PENALTY=1.0
       基础: 时长50+规律30+中断20; 增强: 时长50+规律20+质量30(中断40%+深睡30%+REM30%)
    """
    r = r or {}
    if not r:
        return None
    stages = r.get('stages')
    has_stages = isinstance(stages, list) and len(stages) > 0
    by = {'core': 0, 'deep': 0, 'rem': 0, 'awake': 0}
    first = last = None
    if has_stages:
        for s in stages:
            m = _stage_min(s)
            t = str(s.get('type', '')).lower()
            if t in by:
                by[t] += m
            try:
                a = datetime.fromisoformat(s['start'])
                b = datetime.fromisoformat(s['end'])
                if first is None or a < first:
                    first = a
                if last is None or b > last:
                    last = b
            except Exception:
                pass
        sleep_min = by['core'] + by['deep'] + by['rem']
        inbed = (last - first).total_seconds() / 60 if first and last else 0
        bed = first.strftime('%H:%M') if first else ''
        awake_n = sum(1 for s in stages if str(s.get('type', '')).lower() == 'awake')
    else:
        sleep_min = to_float(r.get('min'), 0) or 0
        awake_n = int(to_float(r.get('awake'), 0) or 0)
        bed = str(r.get('bed', '') or '')
        inbed = sleep_min + awake_n * 8
    # 午睡补偿：只加到时长分，不稀释深睡/REM 占比
    nap_min = to_float(r.get('napMin'), 0) or 0
    total_min = sleep_min + nap_min
    h = math.floor(total_min / 6 + 0.5) / 10
    s_dur = clamp(100 - abs(h - 8) * 25, 0, 100)
    # 规律参考基准：历史均值70% + 就寝目标30%（无历史退化为纯目标）
    target = _bed_minutes(bed_target)
    if target is None:
        target = 23 * 60 + 30
    hist = [v for v in (_bed_minutes(x) for x in (bed_hist or [])) if v is not None]
    ref = (sum(hist) / len(hist)) * 0.7 + target * 0.3 if hist else target
    cur = _bed_minutes(bed)
    diff = 30 if cur is None else abs(cur - ref)
    s_reg = clamp(100 - diff * 1.0, 0, 100)
    s_aw = [100, 75, 55, 35, 15, 8][min(awake_n, 5)]
    s_deep, s_rem = 100.0, 100.0
    mode = '基础'
    if has_stages:
        mode = '增强'
        dp = by['deep'] / sleep_min * 100 if sleep_min else 0
        rp = by['rem'] / sleep_min * 100 if sleep_min else 0
        s_deep = clamp(100 - (13 - dp) * 5, 0, 100) if dp < 13 else (clamp(100 - (dp - 23) * 5, 0, 100) if dp > 23 else 100)
        s_rem = clamp(100 - (20 - rp) * 5, 0, 100) if rp < 20 else (clamp(100 - (rp - 25) * 5, 0, 100) if rp > 25 else 100)
        quality = s_aw * 0.4 + s_deep * 0.3 + s_rem * 0.3
        score = math.floor(s_dur * 0.50 + s_reg * 0.20 + quality * 0.30 + 0.5)
    else:
        score = math.floor(s_dur * 0.50 + s_reg * 0.30 + s_aw * 0.20 + 0.5)
    eff = clamp(round(sleep_min / inbed * 100), 0, 100) if inbed else 0
    late_flag = False
    if cur is not None:
        hh = cur % 1440
        late_flag = hh >= 23 * 60 + 45 or hh < 5 * 60
    return {'score': score, 'grade': sleep_grade(score), 'mode': mode, 'h': h, 'late': late_flag,
            'hib': math.floor(inbed / 6 + 0.5) / 10, 'sleep': sleep_min, 'napMin': nap_min,
            'totalMin': total_min, 'inbed': inbed,
            'eff': eff, 'bed': bed, 'awakeN': awake_n, 'deep': by['deep'], 'rem': by['rem'],
            'awakeMin': by['awake'] if has_stages else 0,
            'sDur': math.floor(s_dur + 0.5), 'sReg': math.floor(s_reg + 0.5), 'sAw': s_aw,
            'sDeep': math.floor(s_deep + 0.5), 'sRem': math.floor(s_rem + 0.5)}


def water_total(logs):
    """当日饮水总量（毫升）。"""
    return sum(to_float(x.get('ml'), 0) or 0 for x in logs or [])


def ex_stat(items):
    """单日运动汇总：分钟 + 消耗。
    异常值（超 ANOMALY_RANGE 的 min）不参与统计——与 sp_summarize_exercise
    和界面「异常与缺失：保留但不统计」口径一致，图表也不会画出异常柱。"""
    total_m, total_k = 0, 0
    for it in items or []:
        m = to_float(it.get('min'))
        if is_anomalous('min', m):
            continue
        total_m += m or 0
        total_k += to_float(it.get('kcal'), 0) or 0
    return {'min': total_m, 'kcal': total_k}


def insight_metrics(db, today, week_days=None):
    """总览页洞察的全部纯计算：一次跨桥返回，DOM 拼接仍由 JS 负责。"""
    db = db or {}
    settings = db.get('settings') or {}
    sleep = db.get('sleep') or {}
    water = db.get('water') or {}
    diet = db.get('diet') or {}
    ex = db.get('ex') or {}

    # --- 睡眠：基准窗口内均值 + 晚睡/疲惫天数（v2：数值比较，不用字符串字典序） ---
    # week_days 由 JS 传入（基准日前后的 7 天）；缺失日不参与，不按 0 计
    win = week_days or sorted(sleep.keys())[-7:]
    skeys = [k for k in win if k in sleep]
    bed_hist = db.get('sleepHist') or []
    bed_target = (db.get('settings') or {}).get('bedTarget') or '23:30'
    scored = [(k, sleep_score(sleep[k], bed_hist, bed_target)) for k in skeys]
    scored = [(k, s) for k, s in scored if s]
    scores = [s for _, s in scored]
    avg_h = rhalf(sum(x['h'] for x in scores) / len(scores), 1) if scores else None
    avg_s = math.floor(sum(x['score'] for x in scores) / len(scores) + 0.5) if scores else None
    def _late(s):
        m = _bed_minutes(s.get('bed', ''))
        return m is not None and (m % 1440 >= 23 * 60 + 45 or m % 1440 < 5 * 60)
    late = sum(1 for _, s in scored if _late(s))
    tired = sum(1 for s in scores if s['score'] <= 40)

    # --- 饮水：基准日 + 基准窗口日均（缺失日不参与，不按 0 计） ---
    wt_day = sum(to_float(x.get('ml'), 0) or 0
                 for x in ((water.get(today) or {}).get('logs') or []))
    wdays = [k for k in win if k in water]
    wavg = (math.floor(sum(
        sum(to_float(x.get('ml'), 0) or 0 for x in ((water[k] or {}).get('logs') or []))
        for k in wdays) / len(wdays) + 0.5)) if wdays else 0

    # --- 运动：近 7 天总量（week_days 由 JS 传入，避免 Python 再算日期） ---
    wm = wk = 0
    for d in (week_days or []):
        st = ex_stat(ex.get(d) or [])
        wm += st['min']
        wk += st['kcal']

    g = kcal_goal(settings)
    ds = diet_sum(diet.get(today) or [])
    return {
        'sleep': {'avg_h': avg_h, 'avg_score': avg_s, 'days': len(skeys),
                  'late': late, 'tired': tired},
        'kcal': {'goal': g['goal'], 'today': ds['k'], 'protein': ds['p'],
                 'items': len(diet.get(today) or [])},
        'water': {'today': wt_day, 'goal': to_float(settings.get('goal'), 2000) or 2000,
                  'avg7': wavg},
        'ex': {'minutes7': wm, 'kcal7': wk,
               'goal_min': to_float(settings.get('goalMin'), 30) or 30},
    }


# =================================================================
# 分区四：数据校验与迁移（对应 exportData / importData）
# =================================================================
KNOWN_BUCKETS = ['water', 'sleep', 'diet', 'ex', 'foods', 'settings',
                 'sportProfile', 'sportPlans', 'sportFeedbacks', 'steps', 'journal']


def validate_backup(obj):
    """导入前校验：类型不对、未知桶、必填字段缺失都拒绝。返回错误清单。"""
    errors = []
    if not isinstance(obj, dict):
        return {'ok': False, 'errors': ['备份文件顶层必须是对象']}
    for k, v in obj.items():
        if k not in KNOWN_BUCKETS:
            continue  # 未知字段忽略，不拒绝（前向兼容）
        if k in ('water', 'sleep', 'diet', 'ex', 'steps', 'journal') and not isinstance(v, dict):
            errors.append(f"桶 {k} 应为对象，实际为 {type(v).__name__}")
        if k in ('foods', 'sportPlans', 'sportFeedbacks') and not isinstance(v, list):
            errors.append(f"桶 {k} 应为数组，实际为 {type(v).__name__}")
        if k == 'settings' and not isinstance(v, dict):
            errors.append('桶 settings 应为对象')
    return {'ok': not errors, 'errors': errors}


def migrate_backup(obj):
    """旧版迁移：睡眠数组 -> 对象；移除密钥字段；补齐缺失桶。"""
    out = dict(obj or {})
    sleep = out.get('sleep') or {}
    # 睡眠 v2：只保留 stages / min 新格式，旧数组/bed-wake 对象丢弃
    for d, r in list(sleep.items()):
        ok = isinstance(r, dict) and ((isinstance(r.get('stages'), list) and len(r['stages'])) or r.get('min') is not None)
        if not ok:
            sleep.pop(d, None)
    out['sleep'] = sleep
    settings = dict(out.get('settings') or {})
    settings.pop('apiKey', None)   # 密钥永不进备份
    out['settings'] = settings
    return out


def export_sanitize(db):
    """导出脱敏：删除密钥字段（JS 侧保留权威实现，此处用于对照验证）。"""
    return migrate_backup(db or {})


# =================================================================
# 桥接入口：JSON 字符串进 / JSON 字符串出
# =================================================================
_OPS = {
    'sp_summarize_exercise': sp_summarize_exercise,
    'sp_to_payload': sp_to_payload,
    'human_notes': human_notes,
    'kcal_goal': kcal_goal,
    'diet_sum': diet_sum,
    'sleep_score': sleep_score,
    'sleep_scores_batch': lambda records, bed_hist, bed_target: {k: sleep_score(v, bed_hist, bed_target) for k, v in (records or {}).items()},
    'parse_sleep_payload': parse_sleep_payload,
    'split_sessions': split_sessions,
    'sleep_summary': sleep_summary,
    'ex_stat': ex_stat,
    'water_total': water_total,
    'insight_metrics': insight_metrics,
    'validate_backup': validate_backup,
    'migrate_backup': migrate_backup,
    'export_sanitize': export_sanitize,
    'sp_build_actions': sp_build_actions,
    'sp_revise_actions': sp_revise_actions,
    'sp_decision_context': sp_decision_context,
    'sp_apply_context': sp_apply_context,
    'sp_free_slots': sp_free_slots,
    'sp_explain_skeleton': sp_explain_skeleton,
    'sp_advise_skeleton': sp_advise_skeleton,
    'sp_revise_skeleton': sp_revise_skeleton,
    'norm_action': norm_action,
    'self_test': None,  # 下方特殊处理
}


def py_compute(req_text):
    """浏览器内 Python 的唯一出口。req = {'op': 名称, 'data': {...}}"""
    try:
        req = json.loads(req_text)
        op = req.get('op')
        data = req.get('data') or {}
        if op == 'self_test':
            result = self_test()
        else:
            fn = _OPS.get(op)
            if fn is None:
                raise ValueError('未知 op: ' + str(op))
            result = fn(**data)
        return json.dumps({'ok': True, 'op': op, 'data': result}, ensure_ascii=False)
    except Exception as e:
        return json.dumps({'ok': False, 'error': type(e).__name__ + ': ' + str(e)}, ensure_ascii=False)


def self_test():
    """启动时自检：17 组固定样例，覆盖三条硬规则与计划规则引擎 v2 的全部 P0 修复。"""
    cases = []

    # 1) 正常 7 天
    ex1 = {'2026-11-%02d' % d: [{'t': '快走', 'min': 30}] for d in range(21, 28)}
    s = sp_summarize_exercise(ex1, '2026-11-21', '2026-11-27')
    cases.append(('正常7天', s['totals']['minutes'] == 210 and s['insufficient'] is False))

    # 2) 缺失值不按 0 计：该日被排除，总分钟从 210 降为 180（而非填 0 后仍算 210）
    ex2 = dict(ex1)
    ex2['2026-11-23'] = [{'t': '跑步', 'min': None}]
    s2 = sp_summarize_exercise(ex2, '2026-11-21', '2026-11-27')
    cases.append(('缺失值', s2['counts']['records_missing_value'] == 1 and s2['totals']['minutes'] == 180))

    # 3) 异常值排除：400 分钟超限被排除，总分钟同样降为 180
    ex3 = dict(ex1)
    ex3['2026-11-24'] = [{'t': '跑步', 'min': 400}]
    s3 = sp_summarize_exercise(ex3, '2026-11-21', '2026-11-27')
    cases.append(('异常值', s3['counts']['records_excluded'] == 1 and s3['totals']['minutes'] == 180))

    # 4) 有效 2 天 -> insufficient
    ex4 = {'2026-11-21': [{'t': '快走', 'min': 20}], '2026-11-22': [{'t': '跑步', 'min': 30}]}
    s4 = sp_summarize_exercise(ex4, '2026-11-21', '2026-11-27')
    cases.append(('有效2天', s4['insufficient'] is True))

    # 5) 有效 3 天 -> 边界，不算不足
    ex5 = dict(ex4)
    ex5['2026-11-23'] = [{'t': '瑜伽', 'min': 25}]
    s5 = sp_summarize_exercise(ex5, '2026-11-21', '2026-11-27')
    cases.append(('有效3天边界', s5['insufficient'] is False))

    # 6) 空数据
    s6 = sp_summarize_exercise({}, '2026-11-21', '2026-11-27')
    cases.append(('空数据', s6['totals']['minutes'] == 0 and s6['insufficient'] is True))

    # 7) 行动生成：days=4 -> 2 条、字段齐全（含 id）、避开忙碌时段、共覆盖 4 天
    prof = {'available_min_per_session': 30, 'available_days_per_week': 4,
            'places': ['操场', '宿舍楼下'], 'preferred_types': ['快走', '跑步'],
            'disliked_types': [], 'busy_slots': ['上午'], 'goal': '减脂'}
    acts = sp_build_actions(prof)
    ok_fields = all(all(k in a for k in ('id', 'when', 'where', 'action_type', 'duration_min',
                                         'intensity', 'trigger', 'slot')) for a in acts)
    ok_day = all('07:00' not in a['when'] for a in acts)
    n_weekdays = sum(len(a['when'].split(' ')[0].split('、')) for a in acts)
    cases.append(('行动生成', len(acts) == 2 and ok_fields and ok_day
                  and all(a['intensity'] == '中' for a in acts)
                  and n_weekdays == 4
                  and all(a['duration_min'] == 30 for a in acts)))

    # 8) 反馈调整：done +10、没时间缩短且挪时段、change_log 各 1 条
    plan = {'items': [dict(acts[0])]}
    r_done = sp_revise_actions(plan, [{'item_index': 0, 'status': 'done', 'difficulty': ''}], prof)
    plan_late = {'items': [{'when': '周六 21:00 晚自习后', 'where': '宿舍楼下',
                            'action_type': '拉伸', 'duration_min': 40}]}
    r_nt = sp_revise_actions(plan_late, [{'item_index': 0, 'status': 'skipped', 'difficulty': '没时间'}], prof)
    cases.append(('反馈调整', r_done['actions'][0]['duration_min'] == acts[0]['duration_min'] + 10
                  and r_nt['actions'][0]['duration_min'] < 40
                  and r_nt['actions'][0]['slot'] == '12:30 午饭后'
                  and r_nt['actions'][0]['trigger'] == SP_TRIGGERS['12:30 午饭后']
                  and len(r_done['change_log']) == 1 and len(r_nt['change_log']) == 1))

    # 9) 数据不足不作因果 + 无数据时不按 0 调节
    sk = sp_explain_skeleton(s4)
    ctx = sp_decision_context({}, '2026-11-21', [], '2026-11-21', '2026-11-27')
    cases.append(('不足不因果', sk['insufficient'] is True
                  and '不作趋势' in sk['template_text']
                  and '上升' not in sk['template_text']
                  and len(ctx['skipped']) == 3 and ctx['intensity_down'] is False))

    # 10) 旧计划兼容：norm_action 正确解析 slot（含只写时间的历史数据）
    n1 = norm_action({'when': '周一 07:00 起床后'})
    n2 = norm_action({'when': '周二 12:30'})
    cases.append(('旧计划兼容', n1['slot'] == '07:00 起床后'
                  and n1['trigger'] == SP_TRIGGERS['07:00 起床后']
                  and n2['slot'] == '12:30 午饭后'))

    # 11) 全部时段被占用：返回空列表，不硬塞 21:00
    prof_allbusy = dict(prof)
    prof_allbusy['busy_slots'] = ['上午', '下午', '晚上']
    cases.append(('全忙碌不硬塞', sp_build_actions(prof_allbusy) == []
                  and sp_free_slots(prof_allbusy) == []))

    # 12) 星期+时段写法的忙碌时段：'周三 晚上' 只挡周三晚自习后
    prof_wd = dict(prof)
    prof_wd['busy_slots'] = ['周三 晚上']
    a_wd = sp_build_actions(prof_wd)
    ok_wd = all('周三' not in a['when'].split(' ')[0] or a['slot'] != '21:00 晚自习后'
                for a in a_wd)
    cases.append(('星期时段解析', ok_wd and len(a_wd) == 2))

    # 13) 困难优先于完成状态：done + 太累 -> 降强度缩时长，不是 +10
    r_te = sp_revise_actions(plan, [{'item_index': 0, 'status': 'done', 'difficulty': '太累'}], prof)
    cases.append(('困难优先', r_te['actions'][0]['duration_min'] < acts[0]['duration_min']
                  and r_te['actions'][0]['intensity'] == '低'))

    # 14) context 只作用一次：advise 之后再 revise（同 context），时长不翻倍
    ctx_d5 = {'duration_delta': 5, 'reasons': [], 'skipped': []}
    plan1 = sp_advise_skeleton(prof, s5, ctx_d5)
    plan2 = sp_revise_skeleton(plan1, [], prof, ctx_d5)
    d1 = plan1['actions'][0]['duration_min']
    d2 = plan2['actions'][0]['duration_min']
    cases.append(('context一次', d1 == 35 and d2 == 35))

    # 15) change_log 可见性：「忘记」只改触发点，changes 里能看到 trigger
    r_f = sp_revise_actions(plan, [{'action_id': acts[0]['id'], 'difficulty': '忘记'}], prof)
    ch = r_f['change_log'][0]['changes'] if r_f['change_log'] else []
    cases.append(('改动可见', any(c['field'] == 'trigger' for c in ch)))

    # 16) 非法索引：越界与负数都记入 warnings，不误改任何行动
    r_bad = sp_revise_actions(plan, [{'item_index': 5, 'difficulty': '太累'},
                                     {'item_index': -1, 'status': 'done'}], prof)
    cases.append(('非法索引', len(r_bad['warnings']) == 2
                  and r_bad['actions'][0]['duration_min'] == acts[0]['duration_min']
                  and r_bad['actions'][0]['intensity'] == acts[0]['intensity']))

    # 17) form_override 未生效要如实记录：主行动是瑜伽时不替换
    r_yoga = sp_apply_context([{'when': '周一 07:00 起床后', 'action_type': '瑜伽',
                                'duration_min': 30}],
                              {'form_override': '拉伸', 'reasons': [], 'skipped': []})
    r_walk = sp_apply_context([{'when': '周一 07:00 起床后', 'action_type': '快走',
                                'duration_min': 30}],
                              {'form_override': '拉伸', 'reasons': [], 'skipped': []})
    cases.append(('form_override如实', r_yoga['applied']['form_override'] is False
                  and r_yoga['actions'][0]['action_type'] == '瑜伽'
                  and r_walk['applied']['form_override'] is True
                  and r_walk['actions'][0]['action_type'] == '拉伸'))

    passed = sum(1 for _, ok in cases if ok)
    return {'passed': passed, 'total': len(cases),
            'cases': [{'name': n, 'ok': ok} for n, ok in cases]}
