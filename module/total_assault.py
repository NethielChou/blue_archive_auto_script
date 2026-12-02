import json
import time

import numpy as np

from core import color, picture
from core import image as baas_image
from module import main_story


def implement(self):
    self.to_main_page()
    to_total_assault(self, True)
    tickets = get_total_assault_tickets(self)
    self.logger.info("TICKETS: " + str(tickets))
    if tickets == 0:
        self.logger.warning("NO TICKETS")
        return True
    maxx_name = self.config.totalForceFightDifficulty
    self.logger.info("begin auto total assault highest difficulty: " + maxx_name)
    total_assault_difficulty_name_dict = {"NORMAL": 0, "HARD": 1, "VERYHARD": 2, "HARDCORE": 3, "EXTREME": 4,
                                          "INSANE": 5, "TORMENT": 6, "LUNATIC": 7}
    maxx = total_assault_difficulty_name_dict[maxx_name]
    if judge_unfinished_fight(self):
        finish_existing_total_assault_task(self)
    pri_total_assault, y = total_assault_highest_difficulty_button_detection(self, maxx)
    if pri_total_assault == "NOT_FOUND":
        self.logger.error("无法检测难度解锁状态，本轮停止（不消耗挑战券）")
        return True
    res = fight_difficulty_x(self, pri_total_assault, y)
    max_sweepable = -1
    if res == "NO_TICKETS":
        tickets = 0
    else:
        tickets -= 1
        while res == "WIN" and pri_total_assault != len(self.total_assault_difficulty_names) - 2 and tickets > 0 and self.flag_run:
            max_sweepable = pri_total_assault
            if pri_total_assault == maxx:
                break
            pri_total_assault += 1
            res = fight_difficulty_x(self, pri_total_assault)
            if res == "WIN":
                max_sweepable = pri_total_assault

        while res == "LOSE" and pri_total_assault >= 0 and tickets > 0 and self.flag_run:
            # 4 队全败时 fight_difficulty_x 已经结束该场战斗并取回保底奖励，
            # 这里不能再调 give_up_current_fight（找不到进行中的战斗会卡住），
            # 直接降一级重新开一场。
            self.logger.warning(
                "difficulty " + self.total_assault_difficulty_names[pri_total_assault] + " failed, fall back one tier"
            )
            pri_total_assault -= 1
            if pri_total_assault < 0:
                break
            res = fight_difficulty_x(self, pri_total_assault)
            if res == "WIN":
                max_sweepable = pri_total_assault
                break

    if pri_total_assault == -1:
        self.logger.critical("打不过NORMAL, 快找爱丽丝邦邦 QAQ")
        return True

    if tickets > 0 and max_sweepable != -1:
        start_sweep(self, max_sweepable, tickets)

    collect_season_reward(self)
    collect_accumulated_point_reward(self)
    return True


def find_button_y(self, y):
    self.logger.info("start FIND BUTTON FOR difficulty " + self.total_assault_difficulty_names[y])
    target_dict = {}
    temp = self.total_assault_difficulty_names[y].lower()
    for i in range(0, len(temp)):
        target_dict.setdefault(temp[i], 0)
        target_dict[temp[i]] += 1

    # 先检查当前视野
    res = detect_level_y(self, target_dict)
    if res != "NOT_FOUND":
        return res

    # 回到列表顶部（小步上滑），再从顶部小步下滑扫描。
    # 注意：一次滑一屏会跳过中间难度（实测 EXTREME 被跳过），必须用小步长。
    for _ in range(0, 8):
        self.logger.info("SWIPE UPWARDS (small, to top)")
        self.swipe(950, 300, 950, 560, duration=0.1, post_sleep_time=0.6)
    self.latest_img_array = self.get_screenshot_array()

    for _ in range(0, 20):
        res = detect_level_y(self, target_dict)
        if res != "NOT_FOUND":
            return res
        self.logger.info("SWIPE DOWNWARDS (small)")
        self.swipe(950, 500, 950, 260, duration=0.1, post_sleep_time=0.6)
        self.latest_img_array = self.get_screenshot_array()
    self.logger.warning("difficulty " + self.total_assault_difficulty_names[y] + " NOT FOUND after scan")
    return "NOT_FOUND"


def _is_battle_end_dialog(self):
    """当前是否弹出「是否结束战斗？/是否结束模拟战？」确认框"""
    items = _ocr_items(self, (400, 300, 900, 370), "zh-cn")
    text = "".join(it.get("text", "") for it in items)
    return "是否结束" in text


def _room_entry_pos(self, practice=False):
    """房间详情页里「进入编队」该点哪个按钮。

    - 已有一场进行中（上次中断/车轮战打到一半）：显示「再次入场」-> (1012,524)
    - 全新房间：本战点「入场」(1019,524)，模拟战点「模拟战」(808,524)
    """
    items = _ocr_items(self, (900, 450, 1100, 580), "zh-cn")
    text = "".join(it.get("text", "") for it in items)
    if "再次入场" in text:
        return (1012, 524)
    return (808, 524) if practice else (1019, 524)


def handle_battle_end_dialog(self, keep_fighting=True):
    """处理战败后的收尾界面（实测顺序）：

    1. 「战败」结算页 -> 点「确认」(742,677)
    2. 首次战败会弹「提示！」教学页 -> 再点「确认」(742,677)
    3. 若出现「是否结束战斗？」弹窗 -> 车轮战点「取消」(513,505) 留在房间；
       不再继续时点「确认」(766,503)
    4. 加载后回到总力战菜单，战斗仍进行中（BOSS 血量保留），
       菜单难度行显示「再次入场」，可换队继续。
    """
    for _ in range(0, 8):
        time.sleep(1.2)
        self.update_screenshot_array()
        if _is_battle_end_dialog(self):
            pos = (513, 505) if keep_fighting else (766, 503)
            self.logger.info(
                ("KEEP " if keep_fighting else "END ") + "ongoing battle (answer end dialog)"
            )
            self.click(pos[0], pos[1], wait_over=True)
            continue
        # 教学页「提示！」（战败机制说明，仅首次出现）
        items = _ocr_items(self, (300, 100, 900, 320), "zh-cn")
        text = "".join(it.get("text", "") for it in items)
        if "提示" in text:
            self.logger.info("dismiss battle defeat tip")
            self.click(742, 677, wait_over=True)
            continue
        break
    return True


def fight_difficulty_x(self, level, y_for_x=0, practice=False):
    """打指定难度，按队伍 1~4 车轮战：每队失败就换下一队，任一队胜利即返回 WIN。

    总力战机制（实测）：
    - 一队战斗失败后弹「是否结束战斗？」，点「取消」可留在房间，BOSS 血量累积
    - 房间详情页此时显示「再次入场」，点它换下一队继续打同一场
    - 只有最后一队也失败才点「确认」结束整场

    practice=True 时进入「模拟战」而不是本战（不消耗挑战券、不解锁快速战斗），
    用于零消耗验证车轮战与失败流程。
    """
    self.logger.info(
        "start total force fight difficulty : " + self.total_assault_difficulty_names[level]
        + (" [PRACTICE]" if practice else "")
    )
    if y_for_x == 0:
        y_for_x = find_button_y(self, level)
    if y_for_x == "NOT_FOUND":
        self.logger.error("cannot locate difficulty button, abort this difficulty")
        to_total_assault(self, True)
        return "NOT_FOUND"
    # 失败后继续：房间详情页点「再次入场」(1012,524)
    re_enter = (1012, 524)
    for i in range(0, 4):
        self.logger.info("choose formation : " + str(i + 1) + " and start fight")
        to_room_info(self, (1156, y_for_x), True)
        # 动态判断按钮：进行中的战斗只有「再次入场」，没有「模拟战/入场」
        entry = re_enter if i > 0 else _room_entry_pos(self, practice)
        res = to_formation_edit_i(self, i, entry, True)
        if res == "total_assault_inadequate-ticket":
            self.logger.warning("TICKET INADEQUATE QUIT auto total assault")
            to_total_assault(self, True)
            return "NO_TICKETS"
        if res == "NOT_FOUND":
            self.logger.warning("formation " + str(i + 1) + " unavailable, try next")
            to_total_assault(self, True)
            continue
        # 车轮战关键：该队可能已在本场出战过（角色躺下 -> 编队页显示「无法作战」），
        # 此时出击按钮点了没反应，必须先检测并跳过，否则会死循环。
        if not judge_formation_usable(self):
            self.logger.warning("formation " + str(i + 1) + " UNUSABLE (already fought?), skip")
            # 用左上角返回箭头退回房间；注意不能走 to_total_assault，
            # 它经过 total_assault_edit-force 时会点 (1159,654)（出击按钮）。
            self.click(80, 50, wait_over=True)
            time.sleep(1.5)
            continue
        enter_fight(self)
        main_story.auto_fight(self, True if i == 0 else False)
        res = get_fight_result(self)
        if res == "total_assault_battle-win-confirm":
            self.logger.info("total assault auto fight SUCCEEDED with formation " + str(i + 1))
            to_total_assault(self, True)
            return "WIN"
        if res == "total_assault_battle-lost-confirm":
            # 战败：先点掉战败结算页的「确认」（新 UI 在 742,677）
            self.logger.warning("attempt " + str(i + 1) + " FAILED")
            self.click(742, 677, wait_over=True)
            time.sleep(2.0)
            if i < 3:
                # 还有队伍：处理可能的结束弹窗/教学页，然后下一队再次入场
                self.logger.warning("keep the battle and try formation " + str(i + 2))
                handle_battle_end_dialog(self, keep_fighting=True)
            else:
                self.logger.warning("4 attempts ALL FAILED, end the battle")
                handle_battle_end_dialog(self, keep_fighting=False)
                to_total_assault(self, True)
                return "LOSE"
        else:
            # 未知结果：保守结束
            self.logger.warning("unknown fight result, abort")
            handle_battle_end_dialog(self, keep_fighting=False)
            to_total_assault(self, True)
            return "LOSE"
    return "LOSE"


def finish_existing_total_assault_task(self):
    self.logger.info("-- continue EXISTING fight --")
    to_room_info(self, (1157, 219), True)
    unable_to_fight_formation = np.full(4, False, dtype=bool)
    for i in range(0, 4):
        for j in range(0, 4):
            if not unable_to_fight_formation[j]:
                unable_to_fight_formation[j] = True
                self.logger.info("detect formation " + str(j + 1))
                to_formation_edit_i(self, j, (1021, 530), True)
                if not judge_formation_usable(self):
                    self.logger.info("FORMATION " + str(j + 1) + " UNUSABLE")
                    break
                self.logger.info("CONTINUE with FORMATION " + str(j + 1))
                enter_fight(self)
                main_story.auto_fight(self, True)
                res = get_fight_result(self)
                to_total_assault(self, True)
                if res == "total_assault_battle-lost-confirm":
                    self.logger.info("total assault FAILED")
                if res == "total_assault_battle-win-confirm":
                    self.logger.info("total assault auto fight SUCCEEDED")
                    return "WIN"
        if unable_to_fight_formation.all():
            self.logger.info("0 USABLE FORMATION")
            give_up_current_fight(self)
            return "GIVE_UP_FIGHT"


def total_assault_highest_difficulty_button_judgement(button_detected):
    if button_detected[len(button_detected) - 1][0]:
        return len(button_detected) - 1
    for i in range(0, len(button_detected) - 1):
        if button_detected[i][0] and button_detected[i + 1][1]:
            return i
    return "NOT_FOUND"


def total_assault_highest_difficulty_button_detection(self, maxx):
    self.logger.info("detect HIGHEST UNLOCK LEVEL")
    button_detected = np.full([len(self.total_assault_difficulty_names), 2], False, dtype=bool)
    character_dict = []
    for i in range(0, len(self.total_assault_difficulty_names)):
        temp = self.total_assault_difficulty_names[i].lower()
        character_dict.append({})
        for j in range(0, len(temp)):
            character_dict[i].setdefault(temp[j], 0)
            character_dict[i][temp[j]] += 1
    # 先看当前视野
    res, button_detected = one_detect(self, button_detected, maxx, character_dict)
    if res != "NOT_FOUND":
        return res

    # 回到列表顶部，再小步下滑扫描。
    # 一次滑一屏会跳过中间难度（实测 EXTREME / INSANE 被整屏跳过），必须用小步长。
    for _ in range(0, 8):
        self.logger.info("SWIPE UPWARDS (small, to top)")
        self.swipe(950, 300, 950, 560, duration=0.1, post_sleep_time=0.5)
    self.latest_img_array = self.get_screenshot_array()

    for _ in range(0, 20):
        res, button_detected = one_detect(self, button_detected, maxx, character_dict)
        if res != "NOT_FOUND":
            return res
        self.logger.info("SWIPE DOWNWARDS (small)")
        self.swipe(950, 500, 950, 260, duration=0.1, post_sleep_time=0.5)
        self.latest_img_array = self.get_screenshot_array()
    return "NOT_FOUND", 0


def judge_unfinished_fight(self):
    if color.rgb_in_range(self, 1105, 206, 131, 151, 218, 238, 245, 255) and color.rgb_in_range(
        self.latest_img_array, 1109, 252, 131, 151, 218, 238, 245, 255):
        return True
    self.logger.info("NO UNFINISHED FIGHT")
    return False


def collect_accumulated_point_reward(self):
    self.logger.info("collect accumulated point reward")
    to_total_assault_info(self, False)
    rgb_possibles = {
        'total_assault_rank_info': (928, 162),
        'total_assault_accumulated_point_reward': (241, 238),
        'reward_acquired': (640, 100),
    }
    rgb_ends = "total_assault_rank_reward"
    picture.co_detect(self, rgb_ends, rgb_possibles, None, None, True)
    judge_and_collect_reward(self)


def collect_season_reward(self):
    self.logger.info("collect season reward")
    to_total_assault_info(self, True)
    rgb_possibles = {
        'total_assault_rank_info': (928, 162),
        'total_assault_rank_reward': (241, 311),
        'reward_acquired': (640, 100),
    }
    rgb_ends = "total_assault_accumulated_point_reward"
    picture.co_detect(self, rgb_ends, rgb_possibles, None, None, True)
    judge_and_collect_reward(self)


def judge_and_collect_reward(self):
    if color.rgb_in_range(self, 962, 558, 213, 233, 213, 233, 213, 233):
        self.logger.info("need not collect")
        return False
    self.logger.info("collect")
    self.click(1054, 580, duration=1, wait_over=True)


def _is_result_screen(self):
    """当前是否在战斗结算/奖励页（完成战斗/总力战结果/获得奖励/快速战斗完成）"""
    self.update_screenshot_array()
    popup = _region_text(self, POPUP_TITLE_REGION)
    if any(k in popup for k in ("总力战结果", "获得奖励", "快速战斗完成")):
        return True
    result_head = _region_text(self, RESULT_TITLE_REGION)
    return "完成战斗" in result_head or "战斗失败" in result_head


def to_total_assault(self, skip_first_screenshot):
    # 结算/奖励页：用 OCR 逐层点击确认回菜单（12-01 实机验证过的倒序逻辑）。
    # 这些页面的「确认」如果只点一次可能因动画未响应，OCR 循环会反复尝试。
    self.update_screenshot_array()
    if _is_result_screen(self):
        self.logger.info("detected battle result screen, confirm layers via OCR")
        confirm_fight_result(self)
        return
    # 兜底：其它已识别弹窗用返回键关闭，避免 co_detect 卡死
    dismiss_popups(self)
    rgb_possibles = {"main_page": (1193, 572)}
    totalAssaultIconLocation = {
        'CN': (922, 447),
        'Global': (922, 447),
        'JP': (879, 441),
    }
    img_possibles = {
        "main_page_bus": totalAssaultIconLocation[self.server],
        "total_assault_battle-lost-confirm": (640, 636),
        "total_assault_battle-win-confirm": (1144, 649),
        "total_assault_room-info": (1123, 168),
        'total_assault_inadequate-ticket': (886, 162),
        'total_assault_edit-force': (62, 38),
        'total_assault_total-assault-result': (640, 568),
        'total_assault_win-reward-confirm': (772, 659),
        "total_assault_reach-season-highest-record":(640, 528),
        "normal_task_sweep-complete": (643, 585),
        'normal_task_skip-sweep-complete': (643, 506),
    }
    img_ends = "total_assault_menu"
    img_possibles.update(picture.GAME_ONE_TIME_POP_UPS[self.server])
    picture.co_detect(self, None, rgb_possibles, img_ends, img_possibles, skip_first_screenshot)


def _find_reenter_pos(self):
    """菜单上「再次入场」按钮的位置（有进行中战斗时出现）。

    进行中的总力战在菜单里把该难度的「入场」换成了浅蓝色的「再次入场」，
    OCR 读不出该按钮文字（浅蓝底白字对比度低），改用模板搜索。
    返回 1280 基准坐标（按钮中心），找不到返回 None。
    """
    from core import image as baas_image
    from core import position
    name = "total_assault_reenter-button"
    # 只在菜单页搜索：房间详情页也有「再次入场」（进编队用的），不能混用
    if not baas_image.compare_image(self, "total_assault_menu"):
        return None
    # 先滚回列表顶部：进行中的战斗行在初始位置可见，
    # 但 find_button_y 扫描难度时可能把列表滚走（实测会滚到 VeryHard/Hardcore/Insane）。
    for _ in range(0, 6):
        self.swipe(950, 300, 950, 560, duration=0.1, post_sleep_time=0.35)
    self.update_screenshot_array()
    try:
        res = baas_image.search_in_area(
            self, name, area=(760, 150, 1280, 700), threshold=0.75
        )
    except Exception as e:
        self.logger.warning("reenter button search failed: " + str(e))
        return None
    if not res:
        return None
    x, y = res
    tpl = position.image_dic[self.identifier][name]
    return (x + tpl.shape[1] / 2, y + tpl.shape[0] / 2)


def to_room_info(self, lo, skip_first_screenshot):
    # 有进行中的战斗时，菜单上的「再次入场」才是正确入口
    self.update_screenshot_array()   # 模板搜索必须用最新截图
    reenter = _find_reenter_pos(self)
    click_pos = reenter if reenter is not None else lo
    if reenter is not None:
        self.logger.info("battle in progress, click 再次入场 @ (%.0f,%.0f)" % reenter)
    img_possibles = {"total_assault_menu": click_pos}
    img_ends = "total_assault_room-info"
    picture.co_detect(self, None, None, img_ends, img_possibles, skip_first_screenshot)


def to_total_assault_info(self, skip_first_screenshot):
    img_possibles = {"total_assault_menu": (1174, 636)}
    img_ends = "total_assault_total-assault-info"
    picture.co_detect(self, None, None, img_ends, img_possibles, skip_first_screenshot)


def to_formation_edit_i(self, i, lo, skip_first_screenshot=False):
    loy = [195, 275, 354, 423]
    y = loy[i]
    rgb_ends = "formation_edit" + str(i + 1)
    rgb_possibles = {
        "formation_edit1": (74, y),
        "formation_edit2": (74, y),
        "formation_edit3": (74, y),
        "formation_edit4": (74, y),
    }
    rgb_possibles.pop("formation_edit" + str(i + 1))
    img_ends = "total_assault_inadequate-ticket"
    img_possibles = {"total_assault_room-info": lo}
    return picture.co_detect(self, rgb_ends, rgb_possibles, img_ends, img_possibles, skip_first_screenshot)


def judge_formation_usable(self):
    # 新 UI 的「无法作战」分别出现在角色脚下：横排 4 个 y≈432-470，
    # 底部替补 2 个 y≈675-701。旧区域只覆盖到 y=461，会漏掉下半部分。
    regions = [(223, 420, 1087, 478), (283, 665, 376, 705), (634, 665, 727, 705)]
    word = {
        'CN': ['无', '法', '作', '战'],
        'Global': ['u', 'n', 'u', 's', 'a', 'b', 'l', 'e'],
        'JP': ['参', '加', '不', '可'],
    }
    mode = {
        'CN': 'zh-cn',
        'Global': 'en-us',
        'JP': 'ja-jp',
    }
    for k in range(0, 3):
        time.sleep(1)
        self.latest_img_array = self.get_screenshot_array()
        for region in regions:
            ocr_res = self.ocr.get_region_res(self, region, mode[self.server])
            cnt = 0
            for j in range(0, len(ocr_res)):
                if ocr_res[j].lower() in word[self.server]:
                    cnt += 1
            if cnt >= len(word[self.server]) / 2:
                return False
    return True


def get_total_assault_tickets(self):
    region = (943, 111, 979, 135)
    res = self.ocr.get_region_res(self, region, 'en-us')
    if res and res[0].isdigit():
        return int(res[0])
    return 3


def calc_acc(dict1, dict2):
    judge = 0
    cnt = 0
    temp = dict2.copy()
    for key in dict1:
        cnt += dict1[key]
        if key in temp:
            judge += temp[key]
            temp[key] -= dict1[key]
    for key in temp:
        judge -= abs(temp[key])
    return judge / cnt


def _ocr_items(self, region, language="en-us"):
    """统一取 OCR 结果列表（get_region_raw_res 现返回 JSON 字符串）"""
    raw = self.ocr.get_region_raw_res(self.latest_img_array, region, language, self.ratio)
    if isinstance(raw, str):
        try:
            data = json.loads(raw)
        except Exception:
            return []
    else:
        data = raw
    if isinstance(data, dict):
        return data.get("text_list") or []
    return data or []


# 这些页面对 adb tap 的「确认」无响应（实测），但可按返回键关闭；
# 奖励在打开页面时已经结算，跳过页面不会丢奖励。
_POPUP_KEYWORDS = ("总力战结果", "获得奖励", "快速战斗完成",
                   "是否使用总力战挑战券", "是否放弃")

# 结算收尾相关（坐标取自 2026-12-01 实机验证通过的版本）
RESULT_SUMMARY_CONFIRM = (640, 565)
REWARD_POPUP_CONFIRM = (765, 659)
RESULT_CONFIRM_BUTTON = (1180, 657)
QUICK_DONE_CONFIRM = (640, 502)
QUICK_DONE_CONFIRM2 = (640, 573)
QUICK_CONFIRM = (752, 495)
POPUP_TITLE_REGION = (300, 60, 1000, 220)
RESULT_TITLE_REGION = (500, 90, 780, 140)


def _region_text(self, region, language="zh-cn"):
    items = _ocr_items(self, region, language)
    return "".join(it.get("text", "") for it in items)


def confirm_fight_result(self, timeout=90):
    """结算收尾：完成战斗 -> 获得奖励 -> 总力战结果，逐层确认直到回到菜单。

    移植自 2026-12-01 实机验证通过的版本。判断顺序必须是**流程倒序**
    （后续页面左上角仍显示前一层标题，正序会误判并点无效位置）。
    """
    start = time.time()
    while time.time() - start < timeout and getattr(self, "flag_run", True):
        self.update_screenshot_array()
        if baas_image.compare_image(self, "total_assault_menu"):
            return True
        popup = _region_text(self, POPUP_TITLE_REGION)
        result_head = _region_text(self, RESULT_TITLE_REGION)
        if "总力战结果" in popup:
            self.click(*RESULT_SUMMARY_CONFIRM, wait_over=True)
        elif "获得奖励" in popup:
            self.click(*REWARD_POPUP_CONFIRM, wait_over=True)
        elif "快速战斗完成" in popup:
            self.click(*QUICK_DONE_CONFIRM, wait_over=True)
            self.click(*QUICK_DONE_CONFIRM2, wait_over=True)
        elif "通知" in popup:
            self.click(*QUICK_CONFIRM, wait_over=True)
        elif "完成战斗" in result_head or "战斗失败" in result_head:
            self.click(*RESULT_CONFIRM_BUTTON, wait_over=True)
        else:
            # 未知界面：按流程顺序试确认位置（少量、间隔长）
            self.click(*RESULT_SUMMARY_CONFIRM, wait_over=True)
        time.sleep(1.5)
    self.update_screenshot_array()
    if baas_image.compare_image(self, "total_assault_menu"):
        return True
    # 兜底：个别新页面的确认点击可能不响应，用返回键强制关闭。
    # 奖励在打开页面时已入账，跳过页面不会丢奖励，但绝不能把流程卡死。
    self.logger.warning("result screen confirm failed, fall back to back key")
    dismiss_popups(self)
    self.update_screenshot_array()
    return baas_image.compare_image(self, "total_assault_menu")


def _screen_popup_keyword(self):
    """OCR 检测当前屏幕是否有已知弹窗/奖励页，返回命中的关键词或 None"""
    items = _ocr_items(self, (300, 60, 1060, 430), "zh-cn")
    text = "".join(it.get("text", "") for it in items)
    for kw in _POPUP_KEYWORDS:
        if kw in text:
            return kw
    return None


def dismiss_popups(self, max_round=8):
    """关闭已知弹窗/奖励页（返回键），避免流程卡在确认页。

    实测：「获得奖励」「快速战斗完成」「总力战结果」等页面的确认按钮
    对 adb tap 不响应，但返回键可关闭；页面打开时奖励已入账。
    """
    self.update_screenshot_array()
    for _ in range(0, max_round):
        kw = _screen_popup_keyword(self)
        if kw is None:
            return True
        self.logger.info("dismiss popup: " + kw)
        pressed = False
        u2 = getattr(self, "u2", None)
        if u2 is not None:
            try:
                u2.keyevent(4)
                pressed = True
            except Exception:
                pass
        if not pressed:
            try:
                self.connection.keyevent(4)
                pressed = True
            except Exception:
                pass
        if not pressed:
            self.logger.warning("no back-key method available; stop dismissing popups")
            return False
        time.sleep(1.5)
        self.update_screenshot_array()
    return False


def one_detect(self, button_detected, maxx, character_dict):
    name = ["BRIGHT", "GREY"]
    region = (661, 161, 833, 608)
    y = np.zeros(len(self.total_assault_difficulty_names), dtype=int)
    ocr_res = _ocr_items(self, region)
    for i in range(0, len(button_detected)):
        if button_detected[i].any():
            continue
        for j in range(0, len(ocr_res)):
            text = ocr_res[j]["text"].lower()
            text_dict = {}
            acc = []
            for k in range(0, len(text)):
                text_dict.setdefault(text[k], 0)
                text_dict[text[k]] += 1
            for k in range(0, len(button_detected)):
                acc.append(calc_acc(character_dict[k], text_dict))
            maximum_acc_index = acc.index(max(acc))
            if acc[maximum_acc_index] > 0.8 and (not button_detected[maximum_acc_index].any()):
                temp = 1
                y[maximum_acc_index] = int(ocr_res[j]["position"][3][1]/self.ratio) + region[1]
                if color.rgb_in_range(self, 1163, y[maximum_acc_index], 235, 255, 223, 243, 65, 85):
                    temp = 0
                self.logger.info("find " + self.total_assault_difficulty_names[maximum_acc_index].upper() + " " + name[
                    temp] + " button")
                if maximum_acc_index >= maxx and temp == 0:
                    return (maxx, y[maxx]), button_detected
                button_detected[maximum_acc_index][temp] = True
                t = total_assault_highest_difficulty_button_judgement(button_detected)
                if isinstance(t, int):
                    # y 是本函数内的临时数组，t 可能是之前几次 one_detect 检测到的难度
                    # （滚动后已不在当前视野），此时 y[t] 为 0，需要重新定位；
                    # 找不到就返回 0，由 fight_difficulty_x 走 find_button_y 兜底扫描。
                    if y[t] == 0:
                        for j2 in range(0, len(ocr_res)):
                            text2 = ocr_res[j2]["text"].lower()
                            d2 = {}
                            for ch in text2:
                                d2[ch] = d2.get(ch, 0) + 1
                            if calc_acc(character_dict[t], d2) > 0.8:
                                y[t] = int(ocr_res[j2]["position"][3][1] / self.ratio) + region[1]
                                break
                    return (t, int(y[t])), button_detected
    return "NOT_FOUND", button_detected


def give_up_current_fight(self):
    self.logger.info("give up current fight")
    to_room_info(self, (1157, 219), True)
    img_possibles = {
        "total_assault_room-info": (821, 522),
        "total_assault_give-up-notice": (766, 501),
    }
    img_ends = "total_assault_menu"
    picture.co_detect(self, None, None, img_ends, img_possibles, True)


def detect_level_y(self, target_dict):
    region = (661, 161, 833, 608)
    ocr_res = _ocr_items(self, region)
    for i in range(0, len(ocr_res)):
        temp = ocr_res[i]["text"].lower()
        ocr_dict = {}
        for j in range(0, len(temp)):
            ocr_dict.setdefault(temp[j], 0)
            ocr_dict[temp[j]] += 1
        acc = calc_acc(target_dict, ocr_dict)
        if acc > 0.8:
            return int(ocr_res[i]["position"][3][1] / self.ratio) + region[1]
    return "NOT_FOUND"


def enter_fight(self):
    img_possibles = {
        "total_assault_enter-fight-without-further-editing-notice": (767, 498),
        "total_assault_use-ticket-notice": (767, 498),
        "total_assault_edit-force": (1159, 654),
        'plot_menu': (1202, 37),
        'plot_skip-plot-button': (1208, 116),
        'plot_skip-plot-notice': (770, 519),
    }
    rgb_ends = 'fighting_feature'
    rgb_possibles = {
        "formation_edit1": (1159, 654),
        "formation_edit2": (1159, 654),
        "formation_edit3": (1159, 654),
        "formation_edit4": (1159, 654),
    }
    picture.co_detect(self, rgb_ends, rgb_possibles, None, img_possibles, True)


def get_fight_result(self):
    img_ends = [
        "total_assault_battle-lost-confirm",
        "total_assault_battle-win-confirm"
    ]
    return picture.co_detect(self, None, None, img_ends)


def start_sweep(self, pri_total_assault, tickets):
    self.logger.info("SWEEP :" + str(pri_total_assault) + " " + str(tickets) + " times")
    y = find_button_y(self, pri_total_assault)
    to_room_info(self, (1157, y), True)
    if tickets >= 2:
        self.click(1069, 297, wait_over=True,  duration=0.1, count=tickets-1)
    img_ends = [
        "total_assault_inadequate-ticket",
        "normal_task_start-sweep-notice",
    ]
    img_possibles = {"total_assault_room-info": (941, 411)}
    res = picture.co_detect(self, None, None, img_ends, img_possibles, True)
    if res != "total_assault_inadequate-ticket":
        img_ends = [
            "normal_task_skip-sweep-complete",
            "normal_task_sweep-complete",
        ]
        img_possibles = {"normal_task_start-sweep-notice": (765, 501)}
        picture.co_detect(self, None,None, img_ends, img_possibles, True)
    to_total_assault(self, True)
