"""
国服总力战自动化（固定难度 + 固定编队 + 游戏内 AUTO + 快速战斗 + 领奖）

设计目标（P0，与 #288 的轴/自动战斗方向不冲突）：
  1. 进入总力战，读取当天挑战券数量
  2. 按配置难度进入房间，用游戏内 AUTO 打 1 场本战（可配置编队 1~4）
  3. 本战后（游戏要求“每日通关 1 次”才解锁快速战斗）用快速战斗清掉剩余挑战券
  4. 领取赛季排名奖励与累计排名积分奖励
  5. 难度未解锁 / 本战失败 / 券不足时停止，不自动降难度

环境变量 BAAS_TA_PRACTICE_ONLY=1 时，本战会被替换成“模拟战”（不消耗挑战券），用于开发期零消耗联调。
"""
import json
import os
import re
import time

from core import color

# ---------------------------------------------------------------- 常量（1280x720 基准坐标）
MAIN_PAGE_BUS = (1215, 575)                 # 主页右下“业务区”
BUSINESS_TOTAL_ASSAULT = (893, 415)         # 业务区里的“总力战”卡片
MENU_BACK = (60, 35)                        # 通用左上返回
MENU_REWARD_BUTTON = (1189, 657)            # 总力战菜单右下“奖励信息”

MENU_TITLE_REGION = (860, 85, 1070, 112)    # OCR：总力战挑战券
MENU_TICKET_REGION = (915, 105, 1010, 140)  # OCR：3/3
DIFFICULTY_LIST_REGION = (660, 140, 1210, 660)
DIFFICULTY_BUTTON_X = 1165                  # 每行右侧“入场”按钮 x
ROW_BUTTON_OFFSET = 37                      # （保留参考）“入场”按钮中心相对难度名中心的近似偏移
SAFE_BUTTON_Y_MAX = 600                     # 入场按钮 y 上限：超过此值会压到右下角固定的“奖励信息”按钮
DIFFICULTY_ROW_SCAN_Y = (150, 660)          # 黄色按钮扫描范围

ROOM_DETAIL_TITLE_REGION = (500, 140, 900, 190)   # OCR：详细信息
ROOM_PRACTICE_BUTTON = (808, 524)                 # 房间详情里的“模拟战”（蓝）
ROOM_ENTER_BUTTON = (1013, 523)                   # 房间详情里的“入场”（黄）
ROOM_QUICK_UNAVAILABLE_REGION = (700, 240, 1220, 440)   # OCR：覆盖整个快速战斗区（含“每日通关1次后即可使用”）
ROOM_QUICK_START_BUTTON = (938, 395)              # “开始快速战斗”
ROOM_QUICK_COUNT_REGION = (860, 285, 1080, 325)   # OCR：最小值/最大值数字
ROOM_QUICK_PLUS = (1022, 300)                     # 快速战斗次数 +
ROOM_QUICK_MINUS = (855, 300)                     # 快速战斗次数 -
ROOM_CLOSE = (1176, 102)                          # 弹窗右上角 X

REWARD_INFO_BUTTON = (1189, 657)                  # 菜单右下“奖励信息”
RESULT_TITLE_REGION = (100, 5, 560, 110)          # OCR：完成战斗 / 战斗失败
RESULT_CONFIRM_BUTTON = (1180, 657)               # 结算页右下“确认”
TICKET_NOTICE_REGION = (300, 180, 1000, 420)      # OCR：是否使用总力战挑战券入场？
TICKET_NOTICE_CONFIRM = (756, 496)                # 入场确认弹窗“确认”（黄）

# 弹窗标识（有这些内容时不算“已在菜单”）
ROOM_OPEN_REGION = (140, 145, 340, 200)           # “房间详情”标签
POPUP_TITLE_REGION = (300, 60, 1000, 220)         # “获得奖励！”/“总力战结果”/“通知”（覆盖标题+正文）

# 结算后多层弹窗的确认按钮
REWARD_POPUP_CONFIRM = (765, 659)                 # “获得奖励！”页确认
RESULT_SUMMARY_CONFIRM = (640, 565)               # “总力战结果”页确认
SKIP_NOTICE_CONFIRM = (762, 492)                  # 战斗中“是否跳过？”确认

# 战斗内按钮
AUTO_BUTTON = (1250, 681)                         # “自动”
ACC_BUTTON = (1221, 621)                          # 倍速“>>>”

# 快速战斗
QUICK_CONFIRM = (752, 495)                        # “是否使用总力战挑战券×N进行快速战斗？”确认
QUICK_DONE_CONFIRM = (640, 502)                   # “快速战斗完成”确认
QUICK_DONE_CONFIRM2 = (640, 573)                  # “快速战斗完成”详情页确认
QUICK_REWARD_CONTINUE = (635, 641)                # “获得奖励！…点击继续”

FORMATION_TITLE_REGION = (60, 5, 400, 50)    # OCR：总力战编队
FORMATION_TAB_X = 82                        # 左侧部队 1~4 tab x
FORMATION_TAB_Y = {1: 185, 2: 265, 3: 357, 4: 442}
FORMATION_SORTIE_BUTTON = (1206, 653)       # 右下“出击”

REWARD_POPUP_TITLE_REGION = (300, 60, 1000, 220)   # OCR：总力战信息
REWARD_TAB_DETAIL = (875, 170)                     # 奖励详情（顶部右侧标签）
REWARD_TAB_RANK_SUB = (239, 239)                   # 排名奖励（左侧子标签）
REWARD_TAB_POINT_SUB = (242, 307)                  # 累计排名积分奖励（左侧子标签）
REWARD_CLAIM_BUTTON = (1060, 570)                  # 领取（黄色=可领，灰=不可领）
REWARD_CLOSE = (1176, 102)

# 游戏内难度显示名（英文，OCR 用）
DIFFICULTIES = ["NORMAL", "HARD", "VERYHARD", "HARDCORE", "EXTREME", "INSANE", "TORMENT", "LUNATIC"]
DIFFICULTY_DISPLAY = {
    "NORMAL": "normal",
    "HARD": "hard",
    "VERYHARD": "veryhard",
    "HARDCORE": "hardcore",
    "EXTREME": "extreme",
    "INSANE": "insane",
    "TORMENT": "torment",
    "LUNATIC": "lunatic",
}

PRACTICE_ONLY = os.environ.get("BAAS_TA_PRACTICE_ONLY") == "1"

# 黄色按钮（入场 / 出击 / 确认）颜色范围
YELLOW_BUTTON_RGB = (235, 255, 215, 255, 40, 110)


# ---------------------------------------------------------------- 小工具
def _norm(text: str) -> str:
    return re.sub(r"[^a-z]", "", (text or "").lower())


def _screenshot(self):
    self.update_screenshot_array()
    return self.latest_img_array


def _ocr_chinese(self, region):
    raw = _ocr_raw(self, region, "zh-cn")
    return "".join(item.get("text", "") for item in raw)


def _ocr_english(self, region, candidates=""):
    raw = _ocr_raw(self, region, "en-us", candidates)
    return "".join(item.get("text", "") for item in raw)


def _ocr_raw(self, region, language="en-us", candidates=""):
    """统一 OCR 入口：返回 [{'text': str, 'position': [[x,y],...]}, ...]"""
    try:
        resp = self.ocr.get_region_raw_res(self.latest_img_array, region, language, self.ratio, candidates)
        data = json.loads(resp) if isinstance(resp, str) else resp
        return data.get("text_list", []) or []
    except Exception as e:
        self.logger.warning("total_assault OCR 失败: " + str(e))
        return []


def _text_center(item, region, ratio):
    """把 OCR 结果里的位置（裁剪图坐标）换算成 1280 基准的全屏中心坐标"""
    pos = item.get("position") or []
    if not pos:
        return None
    ys = [p[1] for p in pos]
    xs = [p[0] for p in pos]
    return ((region[0] * ratio + sum(xs) / len(xs)) / ratio,
            (region[1] * ratio + sum(ys) / len(ys)) / ratio)


def _is_yellow(self, x, y):
    r0, r1, g0, g1, b0, b1 = YELLOW_BUTTON_RGB
    return color.rgb_in_range(self, x, y, r0, r1, g0, g1, b0, b1)


def _button_unlocked(self, x, y):
    """判断“入场”按钮是否已解锁（黄色）。

    按钮正中央是黑色“入场”文字，所以取色要避开中心，在按钮内多点采样。
    """
    probes = [(x, y - 22), (x, y + 22), (x - 35, y), (x + 20, y + 20)]
    return any(_is_yellow(self, int(px), int(py)) for px, py in probes)


def _click(self, pos, wait=0.8):
    self.click(int(pos[0]), int(pos[1]), duration=0.1, wait_over=True)
    time.sleep(wait)


POPUP_KEYWORDS = ("通知", "获得奖励", "总力战结果", "快速战斗完成", "详细信息", "房间详情")


def _in_room(self) -> bool:
    """是否停在“房间详情”弹窗（难度详情页）"""
    text = _ocr_chinese(self, ROOM_OPEN_REGION)
    return "详细信息" in text or "房间详情" in text


def _in_menu(self) -> bool:
    """是否停在总力战菜单（无房间详情、无弹窗）。

    注意两点：
    1. 房间详情/弹窗打开时，背景的“总力战挑战券”文字依然可 OCR 到；
    2. 菜单页本身也会 OCR 出 “Battle Select” 等文字，
       所以不能用“区域非空”判断弹窗，必须匹配弹窗关键词。
    """
    if _in_room(self):
        return False
    popup = _ocr_chinese(self, POPUP_TITLE_REGION)
    if any(k in popup for k in POPUP_KEYWORDS):
        return False
    return "挑战券" in _ocr_chinese(self, MENU_TITLE_REGION)


def _in_battle(self) -> bool:
    """战斗中：用 BAAS 自带的 fighting_feature（能量条三个采样点）判断"""
    try:
        return color.match_rgb_feature(self, "fighting_feature")
    except Exception:
        return False


def _is_main_page(self) -> bool:
    try:
        return color.match_rgb_feature(self, "main_page")
    except Exception:
        return False


def _enter_from_main_page(self) -> bool:
    """主页面 -> 业务区 -> 总力战菜单"""
    if not _is_main_page(self):
        return False
    _click(self, MAIN_PAGE_BUS, 2.0)
    _screenshot(self)
    _click(self, BUSINESS_TOTAL_ASSAULT, 3.0)
    _screenshot(self)
    return _in_menu(self)


# ---------------------------------------------------------------- 导航
def to_total_assault_menu(self, max_retry=3) -> bool:
    """从当前任意界面回到总力战菜单；回不去时尝试从主页重新进入。"""
    _screenshot(self)
    if _in_menu(self):
        self.logger.info("已在总力战菜单")
        return True
    if _enter_from_main_page(self):
        self.logger.info("已从主页进入总力战菜单")
        return True
    for i in range(0, 6):
        _click(self, MENU_BACK, 1.0)
        _screenshot(self)
        if _in_menu(self):
            self.logger.info("已在总力战菜单")
            return True
        if _enter_from_main_page(self):
            self.logger.info("已从主页进入总力战菜单")
            return True
    self.logger.error("无法进入总力战菜单")
    return False


def get_tickets(self) -> int:
    """读取挑战券数量，返回 -1 表示识别失败（调用方应保守处理，不做消耗）

    实测：单次 OCR 偶尔把 "3/3" 误读成 "8"，因此多次采样并校验 当前<=总数<=10，
    再取多数的结果。券数是决定是否消耗的关键数据，宁可不做也不能错。
    """
    seen = []
    text = ""
    for _ in range(0, 3):
        _screenshot(self)
        text = _ocr_english(self, MENU_TICKET_REGION, candidates="0123456789/")
        m = re.search(r"([0-9])\s*/\s*([0-9])", text)
        if m:
            cur, total = int(m.group(1)), int(m.group(2))
            if 0 <= cur <= total <= 10:
                seen.append(cur)
        time.sleep(0.4)
    if seen:
        return max(set(seen), key=seen.count)
    self.logger.warning("挑战券数量识别失败（OCR: " + repr(text) + "），本轮不做消耗")
    return -1


# ---------------------------------------------------------------- 难度
def _visible_rows(self):
    """返回当前可见的难度行：[(difficulty_index, name_y, button_y or None, unlocked), ...]（1280 坐标）

    关键：**必须用 OCR 找到“入场”文字的真实位置**，不能用“难度名 + 固定偏移”推算。
    实测踩坑：列表底部的难度卡片，推算出的按钮位置会压在右下角固定的“奖励信息”按钮上，
    导致点错按钮（打开了奖励弹窗而不是房间）。
    未解锁时卡片显示“通关上一难度后解锁。”作为权威判据。
    """
    raw = _ocr_raw(self, DIFFICULTY_LIST_REGION, "zh-cn")
    names = []      # (idx, name_y)
    enter_ys = []   # “入场”文字的 y
    locked_ys = []  # “通关上一难度后解锁”的 y
    for item in raw:
        t = item.get("text", "")
        if not t:
            continue
        center = _text_center(item, DIFFICULTY_LIST_REGION, self.ratio)
        if not center:
            continue
        y = center[1]
        norm = _norm(t)
        for idx, key in enumerate(DIFFICULTIES):
            if norm == DIFFICULTY_DISPLAY[key]:
                names.append((idx, y))
                break
        if "入场" in t:
            enter_ys.append(y)
        if "解锁" in t or "通关上" in t:
            locked_ys.append(y)

    rows = []
    for idx, name_y in names:
        # 与难度名配对最近的“入场”按钮（卡片内行距约 25~70）
        candidates = [e for e in enter_ys if 15 < e - name_y < 80]
        button_y = min(candidates) if candidates else None
        locked = any(abs(y - name_y) < 80 for y in locked_ys)
        rows.append((idx, name_y, button_y, not locked))
    rows.sort(key=lambda r: r[1])
    return rows


def _scroll_list(self, down=True):
    if down:
        self.swipe(950, 600, 950, 330, duration=0.3, post_sleep_time=1.2)
    else:
        self.swipe(950, 330, 950, 600, duration=0.3, post_sleep_time=1.2)


def find_difficulty(self, difficulty_key, max_try=10):
    """定位目标难度：返回 ('ok', button_y) / ('locked', None) / ('not_found', None)

    必须拿到“入场”按钮的真实 y，且不能太靠页面底部（那里是固定的“奖励信息”按钮，
    点下去会打开奖励弹窗）。若目标在列表底部导致按钮不可用，则滚动让它进入视野中部。
    """
    target = DIFFICULTIES.index(difficulty_key)

    def _probe():
        _screenshot(self)
        rows = _visible_rows(self)
        for idx, name_y, button_y, unlocked in rows:
            if idx != target:
                continue
            if not unlocked:
                return ("locked", None)
            if button_y is None or button_y > SAFE_BUTTON_Y_MAX:
                return None       # 按钮不可见/太靠下，需要滚动
            return ("ok", button_y)
        return None

    # 1) 当前视野
    hit = _probe()
    if hit:
        return hit

    # 2) 内容上移，让更靠下的卡片进入中部
    for _ in range(0, max_try):
        _scroll_list(self, down=True)
        hit = _probe()
        if hit:
            return hit

    # 3) 反向滚动兜底
    for _ in range(0, max_try):
        _scroll_list(self, down=False)
        hit = _probe()
        if hit:
            return hit
    return "not_found", None


def open_room(self, difficulty_key):
    """打开目标难度的房间详情弹窗。返回 ok/locked/not_found"""
    _screenshot(self)
    if not _in_menu(self) and not to_total_assault_menu(self):
        return "not_found"
    state, button_y = find_difficulty(self, difficulty_key)
    if state != "ok":
        self.logger.warning("难度 " + difficulty_key + " 状态: " + state)
        return state
    _click(self, (DIFFICULTY_BUTTON_X, button_y), 2.0)
    _screenshot(self)
    # 弹窗里“入场”是黄色，用来确认详情页已打开
    for _ in range(0, 3):
        if _button_unlocked(self, ROOM_ENTER_BUTTON[0], ROOM_ENTER_BUTTON[1]):
            return "ok"
        time.sleep(1.0)
        _screenshot(self)
    return "not_found"


def quick_battle_available(self) -> bool:
    """快速战斗是否可用。

    注意：“开始快速战斗”按钮始终存在（未解锁时是灰色），所以不能靠它判断。
    真正的判据是房间内是否出现“每日通关1次后即可使用”。
    """
    _screenshot(self)
    text = _ocr_chinese(self, ROOM_QUICK_UNAVAILABLE_REGION)
    if "每日通关" in text or "通关1次" in text or "即可使用" in text:
        self.logger.info("快速战斗未解锁（需当天通关该难度一次）")
        return False
    return "快速战斗" in text


# ---------------------------------------------------------------- 战斗
def _select_formation(self, formation: int):
    if formation not in FORMATION_TAB_Y:
        formation = 1
    _click(self, (FORMATION_TAB_X, FORMATION_TAB_Y[formation]), 1.0)


def _fight_result_state(self):
    """OCR 判定结算页：'win' / 'lose' / None"""
    text = _ocr_chinese(self, RESULT_TITLE_REGION)
    if "完成战斗" in text or "战斗完成" in text:
        return "win"
    if "战斗失败" in text or "作战失败" in text:
        return "lose"
    return None


def _ticket_notice_state(self):
    """本战入场确认弹窗：'是否使用总力战挑战券入场？' / '演习' 相关"""
    text = _ocr_chinese(self, TICKET_NOTICE_REGION)
    if "挑战券" in text and ("入场" in text or "使用" in text):
        return "ticket_confirm"
    return None


def _confirm_ticket_notice(self, timeout=20) -> bool:
    """处理“是否使用总力战挑战券入场？”确认弹窗。返回是否点过确认"""
    start = time.time()
    while time.time() - start < timeout and self.flag_run:
        _screenshot(self)
        if _ticket_notice_state(self) == "ticket_confirm":
            self.logger.info("确认使用挑战券入场")
            _click(self, TICKET_NOTICE_CONFIRM, 2.0)
            return True
        if _in_battle(self) or _fight_result_state(self) is not None:
            return True
        time.sleep(0.8)
    return False


def _tap_screen_center(self):
    """战斗中点屏幕中央：跳过演出/加速（BAAS 的 auto_fight 也靠点击推进）"""
    self.click(640, 360, duration=0.1, wait_over=False)


def _run_battle(self, timeout=600):
    """从“已出击”开始跑一场战斗，返回 'win' / 'lose' / 'unknown'。

    实测流程（国服）：
      出击 ->“是否使用总力战挑战券入场？”确认 -> 战斗（可能弹“是否跳过？”）
      -> 结算“完成战斗” -> “获得奖励！” -> “总力战结果” -> 回菜单
    """
    # 1) 处理挑战券确认（模拟战没有这一步）
    _confirm_ticket_notice(self)

    # 2) 等真正进入战斗
    enter_start = time.time()
    entered = False
    while time.time() - enter_start < 60 and self.flag_run:
        _screenshot(self)
        if _in_battle(self):
            entered = True
            break
        state = _fight_result_state(self)
        if state is not None:
            return state
        if _ticket_notice_state(self) == "ticket_confirm":
            _click(self, TICKET_NOTICE_CONFIRM, 1.5)
            continue
        # “是否跳过？”等战斗内弹窗
        _click(self, SKIP_NOTICE_CONFIRM, 0.8)
        _tap_screen_center(self)
        time.sleep(0.8)
    self.logger.info("进入战斗: " + str(entered))

    # 3) 开 AUTO 与 3 倍速
    if entered:
        _set_auto_and_acc(self)

    # 4) 等结算
    start = time.time()
    while time.time() - start < timeout and self.flag_run:
        _screenshot(self)
        state = _fight_result_state(self)
        if state is not None:
            self.logger.info("战斗结算: " + state)
            return state
        if _in_menu(self):
            self.logger.warning("战斗结束但直接回到菜单，结果未知")
            return "unknown"
        if _in_battle(self):
            _tap_screen_center(self)
            time.sleep(1.0)
        else:
            # 读图 / 演出 / “是否跳过？”弹窗
            _click(self, SKIP_NOTICE_CONFIRM, 0.8)
            _tap_screen_center(self)
            time.sleep(1.0)
    self.logger.warning("战斗超时")
    return "unknown"


def _set_auto_and_acc(self):
    """开启游戏内 AUTO 并调到 3 倍速（坐标为实测值）"""
    try:
        self.update_screenshot_array()
        # 先开自动
        _click(self, AUTO_BUTTON, 1.0)
        # 倍速循环点到 3 档（最多点 3 次）
        for _ in range(0, 3):
            _click(self, ACC_BUTTON, 0.8)
        self.logger.info("已开启 AUTO 与 3 倍速")
    except Exception as e:
        self.logger.warning("设置 AUTO/加速失败: " + str(e))


def _confirm_fight_result(self, timeout=90):
    """结算收尾：完成战斗 -> 获得奖励 -> 总力战结果，逐层确认直到回到菜单。

    注意判断顺序必须是**流程倒序**：结算后续页面左上角仍显示“完成战斗”标题，
    若先判断“完成战斗”会误判并点击无效位置（实测踩过）。
    """
    start = time.time()
    while time.time() - start < timeout and self.flag_run:
        _screenshot(self)
        if _in_menu(self):
            return True
        popup = _ocr_chinese(self, POPUP_TITLE_REGION)
        result_head = _ocr_chinese(self, RESULT_TITLE_REGION)
        if "总力战结果" in popup:
            _click(self, RESULT_SUMMARY_CONFIRM, 1.5)
        elif "获得奖励" in popup:
            _click(self, REWARD_POPUP_CONFIRM, 1.5)
        elif "快速战斗完成" in popup:
            _click(self, QUICK_DONE_CONFIRM, 1.5)
            _click(self, QUICK_DONE_CONFIRM2, 1.5)
        elif "通知" in popup:
            _click(self, QUICK_CONFIRM, 1.5)
        elif "完成战斗" in result_head or "战斗失败" in result_head:
            _click(self, RESULT_CONFIRM_BUTTON, 1.5)
        else:
            # 未知界面：按流程顺序试确认位置（少量、间隔长）
            _click(self, RESULT_SUMMARY_CONFIRM, 1.5)
    _screenshot(self)
    if not _in_menu(self):
        to_total_assault_menu(self)
    return _in_menu(self)


def fight_once(self, difficulty_key, formation=1, practice=None) -> str:
    """打一场本战（或模拟战）。返回 win/lose/unknown/locked/not_found"""
    if practice is None:
        practice = PRACTICE_ONLY
    state = open_room(self, difficulty_key)
    if state != "ok":
        return state

    if practice:
        self.logger.info("以模拟战方式执行（不消耗挑战券）")
        _click(self, ROOM_PRACTICE_BUTTON, 3.0)
    else:
        self.logger.info("进入本战（将消耗 1 张挑战券）")
        _click(self, ROOM_ENTER_BUTTON, 3.0)

    # 编队页
    _screenshot(self)
    if "编队" not in _ocr_chinese(self, FORMATION_TITLE_REGION):
        time.sleep(2.0)
        _screenshot(self)
        if "编队" not in _ocr_chinese(self, FORMATION_TITLE_REGION):
            self.logger.error("未进入编队页")
            return "not_found"
    _select_formation(self, formation)
    _click(self, FORMATION_SORTIE_BUTTON, 2.5)

    result = _run_battle(self)
    _confirm_fight_result(self)
    _screenshot(self)
    if not _in_menu(self):
        to_total_assault_menu(self)
    return result


# ---------------------------------------------------------------- 快速战斗
def do_quick_battle(self, tickets) -> bool:
    """用快速战斗清掉剩余挑战券。

    实测流程：房间详情 -> “开始快速战斗” -> “是否使用总力战挑战券×N进行快速战斗？”确认
    -> “快速战斗完成” -> 确认 -> 回菜单
    """
    _screenshot(self)
    if not quick_battle_available(self):
        self.logger.warning("快速战斗尚未解锁（需要当天先通关 1 次本战）")
        return False
    # 次数加到最大：游戏内单次有上限，点灰后无效；按券数点但不超过 6 次，剩余券由外层多轮补齐
    for _ in range(0, min(max(0, int(tickets) - 1), 6)):
        _click(self, ROOM_QUICK_PLUS, 0.5)
    _click(self, ROOM_QUICK_START_BUTTON, 2.0)

    start = time.time()
    confirmed = False
    while time.time() - start < 150 and self.flag_run:
        _screenshot(self)
        if _in_menu(self):
            self.logger.info("快速战斗完成")
            return True
        # 扫荡结束后游戏通常回到“房间详情”页（不是菜单），此时也算完成
        if _in_room(self):
            self.logger.info("快速战斗完成（已返回房间详情）")
            _click(self, ROOM_CLOSE, 1.2)
            for _ in range(0, 3):
                _screenshot(self)
                if _in_menu(self):
                    return True
                time.sleep(0.8)
            return True
        # 防御：误入编队页时按返回，绝不在这里盲点
        if "编队" in _ocr_chinese(self, FORMATION_TITLE_REGION):
            self.logger.warning("误入编队页，返回上一级")
            _click(self, MENU_BACK, 1.5)
            continue
        popup = _ocr_chinese(self, POPUP_TITLE_REGION)
        if "快速战斗完成" in popup:
            _click(self, QUICK_DONE_CONFIRM, 1.5)
            _click(self, QUICK_DONE_CONFIRM2, 1.5)
            confirmed = True
        elif "获得奖励" in popup:
            # 扫荡奖励全屏展示页，底部“点击继续”
            _click(self, QUICK_REWARD_CONTINUE, 2.0)
            confirmed = True
        elif "通知" in popup or "挑战券" in _ocr_chinese(self, TICKET_NOTICE_REGION):
            _click(self, QUICK_CONFIRM, 1.5)
        else:
            # 未知界面：只等待，不盲点（盲点是 11-29 误入编队页卡死的原因）
            time.sleep(1.2)
    _screenshot(self)
    if _in_menu(self):
        return True
    if _in_room(self):
        _click(self, ROOM_CLOSE, 1.2)
        return _in_menu(self)
    self.logger.warning("快速战斗结果未确认")
    return confirmed


# ---------------------------------------------------------------- 奖励
def _claim_if_available(self, tab_pos, label):
    """切换到指定奖励标签，若“领取”按钮为黄色（可领取）则点击领取"""
    _click(self, tab_pos, 1.2)
    _screenshot(self)
    if not _button_unlocked(self, REWARD_CLAIM_BUTTON[0], REWARD_CLAIM_BUTTON[1]):
        self.logger.info(label + "：当前不可领取，跳过")
        return False
    self.logger.info(label + "：可领取，点击领取")
    _click(self, REWARD_CLAIM_BUTTON, 1.8)
    # 领取后的奖励弹窗确认
    for _ in range(6):
        _screenshot(self)
        if _button_unlocked(self, REWARD_CLAIM_BUTTON[0], REWARD_CLAIM_BUTTON[1]) is False:
            break
        _click(self, (640, 519), 1.2)
    return True


def collect_rewards(self):
    to_total_assault_menu(self)
    _screenshot(self)
    _click(self, MENU_REWARD_BUTTON, 2.0)
    _screenshot(self)
    if "总力战信息" not in _ocr_chinese(self, REWARD_POPUP_TITLE_REGION):
        self.logger.warning("未打开总力战信息弹窗")
        return False
    _click(self, REWARD_TAB_DETAIL, 1.2)
    claimed = 0
    if _claim_if_available(self, REWARD_TAB_RANK_SUB, "排名奖励"):
        claimed += 1
    if _claim_if_available(self, REWARD_TAB_POINT_SUB, "累计排名积分奖励"):
        claimed += 1
    _click(self, REWARD_CLOSE, 1.2)
    self.logger.info("总力战奖励处理完成，领取 " + str(claimed) + " 项")
    return True


# ---------------------------------------------------------------- 主入口
def implement(self):
    difficulty_key = str(self.config.totalForceFightDifficulty).upper()
    if difficulty_key not in DIFFICULTIES:
        self.logger.warning("未知总力战难度配置: " + difficulty_key + "，使用 NORMAL")
        difficulty_key = "NORMAL"
    try:
        formation = int(getattr(self.config, "totalForceFightFormation", "1"))
    except (TypeError, ValueError):
        formation = 1
    if formation not in (1, 2, 3, 4):
        formation = 1
    auto_fight = bool(getattr(self.config, "totalForceFightAutoFight", True))
    enable_sweep = bool(getattr(self.config, "totalForceFightEnableSweep", True))

    self.logger.info("总力战开始：难度 " + difficulty_key + "，编队 " + str(formation) +
                     "，自动本战 " + str(auto_fight) + "，扫荡 " + str(enable_sweep) +
                     ("，模拟战模式" if PRACTICE_ONLY else ""))

    if not to_total_assault_menu(self):
        return True

    tickets = get_tickets(self)
    self.logger.info("当前挑战券: " + (str(tickets) if tickets >= 0 else "识别失败"))
    if tickets < 0:
        self.logger.warning("无法识别挑战券数量，保守退出（不消耗任何券）")
        return True
    if tickets <= 0:
        collect_rewards(self)
        return True

    if auto_fight:
        result = fight_once(self, difficulty_key, formation)
        if result in ("locked", "not_found"):
            collect_rewards(self)
            return True
        if result != "win":
            self.logger.warning("本战结果不是胜利（" + result + "），不执行快速战斗，避免浪费挑战券")
            collect_rewards(self)
            return True

    if enable_sweep:
        # 每轮按当前券数扫荡，最多 3 轮（应对默认次数与券数不一致的情况）
        for _ in range(0, 3):
            tickets = get_tickets(self)
            if tickets <= 0:
                break
            if open_room(self, difficulty_key) != "ok":
                break
            if not do_quick_battle(self, tickets):
                _screenshot(self)
                _click(self, ROOM_CLOSE, 1.0)
                break

    collect_rewards(self)
    self.logger.info("总力战任务结束")
    return True
