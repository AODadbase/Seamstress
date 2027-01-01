"""读取 config.toml，并补齐默认值。

2.2 flow：组队中转默认用官方中转（OFFICIAL_RELAY），自部署是备选（relay_mode = custom）；**所有读中转地址的地方都走
relay_url(g)**，不要再直接读 party_relay。老配置里填过 party_relay 的 → 第一次加载时迁移成 relay_mode = custom。
Discord 战报多了 discord_mode = "official"（官方机器人：只存一把 Link key，见 relay/src/index.js 的 /discord/official/*）。
"""
from __future__ import annotations

import copy
import os
import sys
try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib
from dataclasses import dataclass, field

# 所有关键节点。phase=True 表示“状态型”节点：音乐会一直放到该阶段结束。
MOMENTS: dict[str, dict] = {
    "lobby":         {"name": "大厅",          "phase": True,  "priority": 10},
    "matchmaking":   {"name": "匹配中",        "phase": True,  "priority": 10},
    "champ_select":  {"name": "BP / 载入",     "phase": True,  "priority": 10},
    "rift":          {"name": "峡谷常态",      "phase": True,  "priority": 5},
    "first_blood":   {"name": "第一滴血",      "phase": False, "priority": 40},
    "dragon":        {"name": "小龙",          "phase": False, "priority": 40},
    "voidgrubs":     {"name": "虚空巢虫",      "phase": False, "priority": 40},
    "baron":         {"name": "大龙",          "phase": False, "priority": 60},
    "elder_dragon":  {"name": "远古龙",        "phase": False, "priority": 60},
    "last_alive":    {"name": "Still here",    "phase": False, "priority": 50},
    "ally_wipe":     {"name": "己方团灭",      "phase": False, "priority": 70},
    "enemy_wipe":    {"name": "对方团灭",      "phase": False, "priority": 70},
    "solo_kill":     {"name": "单杀",          "phase": False, "priority": 30},
    "double_kill":   {"name": "双杀",          "phase": False, "priority": 35},
    "triple_kill":   {"name": "三杀",          "phase": False, "priority": 45},
    "quadra_kill":   {"name": "四杀",          "phase": False, "priority": 65},
    "pentakill":     {"name": "五杀",          "phase": False, "priority": 90},
    "victory":       {"name": "胜利结算",      "phase": False, "priority": 100},
    "defeat":        {"name": "战败结算",      "phase": False, "priority": 100},
}

# 押注小窗（R-007 PR D1）默认开不开：只写在这一处（PM RULING-prD1 追加 B）。2.4.0 发版前由真机检查决定——Windows 上验过
# 「贴客户端的定位」和「不抢焦点、第一次点击就生效」（真机清单 W13–W17）才改成 True；没验过 / 有问题就保持 False，功能照发、用户自己开。
BETS_MINI_DEFAULT = False

DEFAULT_GENERAL = {
    "fade_out_ms": 1500,          # 游戏声音渐弱到目标音量的时间
    "fade_in_ms": 2500,           # 音乐结束后游戏声音恢复的时间
    "music_volume": 0.8,          # 内置播放器音量 0~1
    "music_volume_ext": 1.0,      # 2.4.1：外部播放器（网易云等）在系统音量合成器里的音量倍率 0~1；1 = 不改（升级后听感不变）
    "external_player_process": "cloudmusic.exe",
    "game_processes": ["League of Legends.exe"],
    "client_processes": ["LeagueClientUxRender.exe", "LeagueClientUx.exe", "LeagueClient.exe"],
    "league_path": ("/Applications/League of Legends.app/Contents/LoL" if sys.platform == "darwin"
                    else "C:/Riot Games/League of Legends"),
    # macOS 专用
    "mac_external_player": "NeteaseMusic",
    "mac_game_processes": ["League of Legends", "LeagueClient"],
    "poll_interval": 0.5,
    # ---- 切歌规则 ----
    "min_play_seconds": 20,       # 同级事件接连发生时，当前这首至少放这么久才换；胜负歌放完整首
    "event_max_delay": 8,         # 大事件被更重要的歌挡住时，最多排队这么多秒，过了就作废（小事件排到当前歌放完，最多 60 秒）
    "phase_cut_max_wait": 180,    # 阶段变化时最多等当前这首放这么久（2.4.2 起：歌尽量放完），过了就在小节开头切
    "debug_mode": False,          # 调试模式：界面底栏显示日志和诊断（日志文件始终会写）
    "netease_bg": False,          # 网易云的歌由 Seamstress 自己下载播放（会员 / 版权歌放不了）；默认关：用网易云客户端放，窗口不弹出
    "stream_only": True,          # 后台放不了的歌（会员 / 版权）直接换一首，不改用网易云客户端
    "music_fade": False,          # 换歌时对播放器音量做淡入淡出（默认关：直接切，不再忽大忽小）
    "beat_sync": True,            # 实时分析正在播放的声音，在小节开头切换
    "mute_game_music": True,      # 运行期间关闭游戏自带音乐（保留技能音效），退出时恢复
    # ---- 播放器与更新（在软件的“设置”里改，保存在 settings.json） ----
    "player": "netease",          # netease / qqmusic / spotify / applemusic / kugou
    "player_confirmed": False,    # 第一次打开时选好并试播成功后为 True
    "auto_update": True,          # 启动时检查 GitHub 上有没有新版本
    "language": "",               # zh / en；空 = 第一次打开时询问
    # ---- 组队同步 ----
    "party_sync": True,           # 同一个 party 里都开着 Seamstress 时一起放同一首歌（需要填中转地址）
    "party_relay": "",            # 你部署的中转地址，例如 https://seamstress-relay.xxx.workers.dev（2.2 flow：relay_mode = custom 时才用）
    # ---- 2.2 flow：官方中转 + 官方机器人（默认），自部署备选 ----
    # official（OFFICIAL_RELAY）/ custom（party_relay）；"" = 还没选过：按 relay_mode_of() 算（新用户 = official，
    # 填过 party_relay 的老配置 = custom，第一次加载时写进 settings.json）
    "relay_mode": "",
    "discord_link_key": "",       # 官方机器人：OAuth 换来的 Link key（32 hex，只对应一个服务器；机密，不进预设）
    "discord_guild_name": "",     # 自带机器人：所选服务器的名字（只给设置页显示）
    "discord_channel_name": "",   # 自带机器人：所选频道的名字（只给设置页显示；发消息只认 discord_channel_id）
    # 2.2 fix（QA-1 #1）：官方机器人自己一套频道，和自带机器人的 discord_channel_id 分开存，来回切模式不串
    "discord_official_channel_id": "",
    "discord_official_channel_name": "",
    "discord_official_guild_name": "",
    # 云端机器人 S4：所选频道所在服务器的 id（发战报时带给中转，中转记 dg:<服务器>:<局>，同一服务器里云端机器人让路）
    "discord_guild_id": "",       # 自带机器人
    "discord_official_guild_id": "",   # 官方机器人（中转按 Link key 自己也知道，这里只是一并带上）
    # George 2026-12-19：官方机器人「我所在的语音频道」：True = 发帖时你在这个服务器的语音里 → 发到那个语音频道的聊天；
    # 不在语音里 / 查不到 → 发到 discord_official_channel_id（这时它是"不在语音时发到"的那个频道）。要知道你的 Discord 用户 ID（voice_user_id）
    "discord_official_voice_first": False,
    "discord_split_v": 0,         # 1 = 老配置已按上面拆分过（官方模式时的 discord_channel_* 挪到 discord_official_*）
    # 2.2 fix R2-S3：官方中转上线后，对"用自己的中转"的人提示一次"改回官方 / 保留"。记下已经问过的官方地址（换了地址会再问一次）
    "relay_off_asked": "",
    # ---- 赛后战报 ----
    "discord_report": False,      # 每局结束后把战报（伤害/承伤/治疗 + 称号 + 成就）发到 Discord
    "discord_report_auto": False, # 2026-12-28：连上官方机器人时替用户打开过 discord_report（只开一次；之后用户关掉就不再动）
    "discord_webhook": "",        # 旧版：只有一个 Webhook（会自动迁移到 discord_hooks）
    "discord_hooks": [],          # 多个 Discord 频道：[{"name": "开黑群", "url": "https://discord.com/api/webhooks/..."}]
    "discord_target": "",         # 战报发到哪一个（名字）；空 = 第一个
    # ---- 对局中的透明小窗 ----
    "overlay": True,              # 赛后弹出战报小窗（排名 / 八维 / 走势 三者切换；进入下一次英雄选择或到时间后关）
    "overlay_secs": 60,           # 赛后小窗自动关闭的秒数：30 / 60 / 120（鼠标停在小窗上时暂停）
    "overlay_clickthrough": False,  # 2.2.1 起不再生效（赛后小窗要能点 ×）；保留键名兼容旧设置 / 预设
    "overlay_opacity": 0.85,      # 赛后小窗不透明度 0.4~1（2.2.4 起重新生效：整张卡一起透）
    "overlay_x": None,
    "overlay_y": None,
    "overlay_w": None,            # 赛后小窗拖边缩放后记住的大小（逻辑 px；None = 设计稿 436×308）。本机的选择，不进预设
    "overlay_h": None,
    "discord_enemy": True,        # 战报里也列出对面的数据
    # ---- 2.0.2 新键（A.4 末；全部在设置页可改） ----
    "bets_enabled": True,         # 组排压注（E.7）
    "discord_coins": True,        # 战报里写 SS币段落（E.8）
    "loan_confirm": True,         # 每次借款弹确认；关掉后余额不够时自动借（仍有上限，E.6b）
    "bets_mini": BETS_MINI_DEFAULT,   # 选人时弹出押注小窗（R-007 PR D1；默认值见 BETS_MINI_DEFAULT）
    "bets_mini_x": None,          # 押注小窗记住的左上角（屏幕绝对坐标，PM RULING-prD1 第 3 条）
    "bets_mini_y": None,
    "share_balance": True,        # 设置 › 组排"向队友公开我的 SS币余额"（E.7b）
    "discord_radar": True,        # 设置 › Discord"战报附六维雷达图"（E.8b）
    "fame_announce": True,        # 战报里写名人堂称号（E.10）
    "onboard_v": 0,               # 看过的新手教程版本（H.2）
    "nav_page": "music",          # 上次停留的主屏：music / party（E.13）
    "motion_level": "full",       # full / lite / off（SKILL §7；E.13）
    "debrief_auto": True,         # 设置 › 组排"赛后自动展开组队战报"（E.9b）
    # ---- 2.0.3 ----
    "nav_hint_v": 0,              # N1：看过的"从左往右滑"一次性提示布片版本（0 = 还没看过；首次启动 / 首次升级到 2.0.3 后出现一次）
    # WS3：团战时刻里的单杀 / 双杀 / 三杀 / 四杀默认隐藏（隐藏 = 主界面不显示、也不触发配乐）；配乐屏 › 管理场景 里可以打开（2.2 起，原在设置 › 场景）
    "show_solo_kill": False,
    "show_double_kill": False,
    "show_triple_kill": False,
    "show_quadra_kill": False,
    "fight_v": 0,                 # 1 = 已按 2.0.3 规则迁移过上面四个开关（老用户自己配过歌的保持显示）
    # WS3：Discord 机器人（经中转发消息，带"六维图 / 详情"按钮）；不填或发送失败时退回 Webhook
    # ---- 2.1.0 ----
    "commentary_provider": "template",   # 赛后一句话评价：template（内置模板）/ ai（模型生成的接口，2.1.0 只有空实现 → 退回模板）
    # R210 round 2（ui-spec v5）：Discord 战报的三个开关（设置 › 战报）
    "discord_comments": "on",         # 排名每行第三层的单人短评：on / off
    "discord_achievements": "button", # 成就段：button（机器人 = 最后一个按钮；Webhook = 最后一段剧透）/ bottom（同上）/ off
    "discord_card_layout": "wide",    # 整卡版式：wide（横版 550 × ≤350，桌面优先）/ tall（竖版 400 × ≤720，手机优先）
    # R210 round 4（ui-spec v6.3 §3.5 3b）：战报面板走势图的开关状态，按 slot 记（us:top / them:bot / avg:us …），跨对局沿用；
    # None = 从没动过 → 默认视图（我方每人 + 两条队伍平均）
    "report_trends_visible": None,
    # ---- 2.1.1（R211）：评分期望修正的两个开关（设置 › 战报）----
    "opgg_ref": True,             # 使用 OP.GG 参考数据（赛后只查本局出现的英雄 / 对位；不带任何玩家信息）
    "score_learn": True,          # 本机评分校准数据（匿名累计，只在本机，按版本淡出，最多一年）
    "discord_mode": "webhook",    # webhook / bot / official（2.2 flow：官方机器人，经官方中转、Authorization: Link）
    "discord_bot_token": "",
    "discord_app_id": "",
    "discord_public_key": "",
    "discord_channel_id": "",
    # ---- 2.1.2（R212）：赛后语音播报（机器人进你所在的语音频道念 10–20 秒；只在软件开着时）----
    "voice_enabled": False,       # 默认关：用户在设置里打开
    "voice_user_id": "",          # 你的 Discord 用户 ID（"从 Discord 读取"或手动粘贴）
    "voice_name": "",             # 系统声音的 id；空 = 按台词语言自动挑
    "voice_lang": "auto",         # auto（跟界面语言）/ zh / en
    "voice_volume": 0.8,          # 0–1
    "voice_when": "both",         # both / win / loss
    # ---- 2.2 UI 修 bug 轮次 2（BACKLOG-2.2 0-d）----
    # ---- 配乐背景形态 / 音浪风格（设置 › 常规；方案 George 2026-12-21 确认）----
    "bg_form": "auto",            # auto（换歌按 BPM 挑，放久了 64 小节且 ≥ 90 秒再换）/ flow / ripple / wrap
    "wave_style": "auto",         # auto 跟配乐屏外观（round9 PR-4：丝绸 = 丝带 ribbon，海报 / 经典 = bars 镜像频谱，经典和以前一样）/ bars / line 缝线示波 / cross 十字绣点阵 / matte 素缎
    "title_frame": "on",          # 设置 › 常规"称号外框"：on（装备时全屏画框演出一次 + 窗口边缘常驻滚边）/ ribbon（只留名字旁的缎带）/ off（画框与成员卡横幅都关）
    # ---- 2.2 UI 刷新（配乐屏 / 场景管理模式）----
    # ---- 界面主题（reviewer 1219 先登记键名，设置页由界面线做）----
    "ui_theme": "",               # "" = 格温深蓝（现状）/ "ink" 墨白 / "blue-white" 蓝白（浅色，赛后小窗的图暂出格温深蓝）；旧值 "A" 读成 ink
                                  # 这里的 "" 是老用户（升级上来）的值；新装的默认见 UI_THEME_NEW_INSTALL（只写在那一处）
    "ui_look": "",                # 配乐屏外观（round9 LANDING-PLAN §2，PR-2 骨架）："" = 经典（现状）/ "silk" 丝绸 / "poster" 海报；
                                  # PR-2 起只登记键、不迁移、没有设置入口；未知值读成 ""。新装默认与老用户迁移在 PR-10
    "theme_hint_v": 0,            # R-007 PR A：看过的"新主题墨白"一次性提示版本（0 = 还没看过 → 老用户出一次；新装首次启动直接记 1，不出）
    "manage_hint_v": 0,           # 看过的"下次可以直接在配乐屏上画个圈"一次性提示版本（0 = 还没看过；第 2 次用按钮进入管理场景时出现一次）
    # ---- 2.1.4（R214）：AI 赛后语音（可切换；key 只存在本机设置里，不进预设、不进日志）----
    "voice_engine_mode": "classic",   # classic（句子池 + 系统声音，免费）/ ai（DeepSeek 写词 + Azure 配音，自备 key）
    "ai_deepseek_key": "",
    "ai_azure_key": "",
    "ai_azure_region": "",            # eastasia / eastus …
    "ai_azure_voice": "",             # Azure 声音的 ShortName；空 = 按台词语言用默认声音
    "ai_daily_cap": 30,               # 每天最多几局用 AI（真实对局；0 = 不限，最多 200）
    "ai_deepseek_model": "",          # 隐藏：只在 config.toml 里改；空 = ai_voice.DEEPSEEK_MODEL
    # ---- AI 战报短评（ai_comments.py）：DeepSeek 写每人一句（和 AI 语音共用 ai_deepseek_key 和每日上限）；没有密钥 = 句子池 ----
    "report_ai_comments": False,
    # ---- 服务器自定义代称（2027-01-01，comment_alias.py）：「打得菜」的圈内说法，短评里后段数据差的人一局最多被说一次；默认关、只存本机 ----
    "comment_alias": {"on": False, "term": "", "heavy": []},
    # ---- 2.5.0 离线称号（title_cloud.py）：我装备的称号同步到官方中转，我没开软件时队友的战报里也显示 ----
    "fame_cloud": None,           # None = 默认（官方中转开、自部署中转关，PM）；True / False = 用户在设置里选过
}

# WS3：默认隐藏的团战时刻（show_<id> 开关）
HIDEABLE_MOMENTS = ("solo_kill", "double_kill", "triple_kill", "quadra_kill")

# R210 round 2：设置页能改的 Discord 战报开关
NEW_GENERAL_KEYS_2_1_0_UI = ("discord_comments", "discord_achievements", "discord_card_layout")
# R210 round 4：面板自己记的界面状态（不在设置页里，不进预设）
NEW_GENERAL_KEYS_2_1_0_STATE = ("report_trends_visible",)

# 2.1.1（R211）：评分期望修正的两个开关
NEW_GENERAL_KEYS_2_1_1 = ("opgg_ref", "score_learn")

# 2.1.2（R212）：赛后语音播报
NEW_GENERAL_KEYS_2_1_2 = ("voice_enabled", "voice_user_id", "voice_name", "voice_lang", "voice_volume", "voice_when")

# 2.2 UI 修 bug 轮次 2：称号外框开关；2.2 UI 刷新：场景管理模式的一次性画圈提示
NEW_GENERAL_KEYS_2_2 = ("title_frame", "manage_hint_v",
                        # 2.2 flow：官方中转 / 官方机器人
                        "relay_mode", "discord_link_key", "discord_guild_name", "discord_channel_name",
                        "discord_official_channel_id", "discord_official_channel_name", "discord_official_guild_name",
                        "discord_split_v", "relay_off_asked", "discord_guild_id", "discord_official_guild_id",
                        "discord_official_voice_first")
# 2.1.4（R214）：AI 赛后语音（ai_deepseek_model 是隐藏的，不在设置页）
NEW_GENERAL_KEYS_2_1_4 = ("voice_engine_mode", "ai_deepseek_key", "ai_azure_key", "ai_azure_region", "ai_azure_voice",
                          "ai_daily_cap")

# AI 战报短评（设置 › 战报 › 战报内容）
NEW_GENERAL_KEYS_AI_COMMENTS = ("report_ai_comments", "comment_alias")
# 界面主题（V4 墨白 / 蓝白；赛后小窗的图跟着换底色，overlay.theme_setting 读）
NEW_GENERAL_KEYS_UI_THEME = ("ui_theme", "theme_hint_v")
# 配乐屏外观（round9 PR-2；显示偏好，不进预设）
NEW_GENERAL_KEYS_UI_LOOK = ("ui_look",)
# 押注小窗（R-007 PR D1）：开关 + 记住的位置（不进预设：位置是这台电脑的，开关跟着真机检查走）
NEW_GENERAL_KEYS_BETS_MINI = ("bets_mini", "bets_mini_x", "bets_mini_y")
# 2.5.0 离线称号（设置 › 战报 › 战报内容）
NEW_GENERAL_KEYS_FAME_CLOUD = ("fame_cloud",)
# 配乐背景形态 / 音浪风格（显示偏好，不进预设）
NEW_GENERAL_KEYS_BG_WAVE = ("bg_form", "wave_style")
BG_FORMS = ("auto", "flow", "ripple", "wrap")
WAVE_STYLES = ("auto", "bars", "line", "cross", "matte")
NEW_GENERAL_KEYS_2_4_1 = ("music_volume_ext",)   # 2.4.1 播放器音量滑条接外部播放器
NEW_GENERAL_KEYS_OVERLAY_SIZE = ("overlay_w", "overlay_h")   # 赛后小窗四边四角拖动缩放（2026-12-27）
NEW_GENERAL_KEYS_VOICE_P1 = ("discord_report_auto",)          # 语音播报第一阶段（2026-12-28）
UI_THEMES = ("", "ink", "blue-white")
# R-007 PR A（PM 12-19）：2.4.0 起新装默认墨白；老用户保持 ""（格温深蓝），界面里给一次提示（theme_hint_v）。
# 新装默认只写在这一处：George 不同意时把它改回 "" 即可（新装就和老用户一样是格温，提示也不会再对新装出现）。
UI_THEME_NEW_INSTALL = "ink"
UI_THEME_ALIASES = {"a": "ink", "inkwhite": "ink", "b": "blue-white", "gwen": ""}
# 原生窗口底色（app.py create_window）= 各主题的 --bg（index.html :root / html[data-theme=…]；tests/test_theme_switch.py 核对同值）。
# 页面加载前 WebView 先画这一色，不同主题各给各的，启动时不先闪一帧格温深蓝
UI_THEME_WINDOW_BG = {"": "#0D1430", "ink": "#0C0D0F", "blue-white": "#EEF1F5"}
# 配乐屏外观（round9 LANDING-PLAN §2）：<html data-look>。"" = 经典（data-look 为空 → 旧配乐屏）。和 ui_theme 互相独立
UI_LOOKS = ("", "silk", "poster")
RELAY_MODES = ("official", "custom")
DISCORD_MODES = ("webhook", "bot", "official")

# 官方中转地址（George 部署后填，例如 https://seamstress-relay.<子域>.workers.dev）。空 = 还没有官方中转：
# relay_url() 在 official 模式下返回 ""，界面退回"用自己的中转"。
OFFICIAL_RELAY = "https://seamstress-relay.aodadbase.workers.dev"


def relay_mode_of(g: dict | None) -> str:
    """2.2 flow：生效的中转模式。relay_mode 没选过（""）→ 填了 party_relay 就是 custom（老配置），否则 official（新用户默认）。"""
    g = g or {}
    mode = str(g.get("relay_mode") or "")
    if mode in RELAY_MODES:
        return mode
    return "custom" if str(g.get("party_relay") or "").strip() else "official"


def official_relay() -> str:
    """官方中转地址（不带结尾斜杠）；"" = 还没有官方中转。settings_get 里作为 official_relay 给界面。"""
    return str(OFFICIAL_RELAY or "").strip().rstrip("/")


def relay_url(g: dict | None) -> str:
    """2.2 flow：当前该连的中转地址（不带结尾斜杠）。custom 且填了 party_relay → party_relay；否则 → OFFICIAL_RELAY（可能是 ""）。"""
    g = g or {}
    custom = str(g.get("party_relay") or "").strip().rstrip("/")
    if relay_mode_of(g) == "custom" and custom:
        return custom
    return official_relay()


def discord_relay(g: dict | None) -> str:
    """战报机器人该找的中转。官方机器人（discord_mode = official）只住在官方中转里（OFFICIAL_BOT_TOKEN 在那边），
    所以组排用自己的中转时，官方机器人的授权 / 轮询 / 发战报仍然走 OFFICIAL_RELAY；还没有官方中转 → 退回 relay_url(g)
    （自己部署、自己配了官方机器人的中转）。自带机器人 / Webhook → relay_url(g)。"""
    g = g or {}
    if str(g.get("discord_mode") or "") == "official" and official_relay():
        return official_relay()
    return relay_url(g)


# 2.0.2 新增的设置键（A.4 末）；预设白名单（H.1）按需从这里取
NEW_GENERAL_KEYS_2_0_2 = ("bets_enabled", "discord_coins", "loan_confirm", "share_balance", "discord_radar",
                          "fame_announce", "onboard_v", "nav_page", "motion_level", "debrief_auto")

# 2.0.3 新增的设置键（N1）
NEW_GENERAL_KEYS_2_0_3 = ("nav_hint_v", "show_solo_kill", "show_double_kill", "show_triple_kill", "show_quadra_kill",
                          "fight_v", "discord_mode", "discord_bot_token", "discord_app_id", "discord_public_key",
                          "discord_channel_id")

# 设置页面里可以改的项目
SETTINGS_GENERAL_KEYS = ("fade_out_ms", "fade_in_ms", "music_volume", "min_play_seconds", "event_max_delay",
                         "phase_cut_max_wait", "beat_sync", "mute_game_music", "player", "player_confirmed",
                         "auto_update", "league_path", "language", "music_fade", "rules_v", "debug_mode",
                         "party_sync", "party_relay", "netease_bg", "stream_only",
                         "discord_report", "discord_webhook", "discord_enemy", "discord_hooks", "discord_target",
                         "overlay", "overlay_secs", "overlay_clickthrough", "overlay_opacity", "overlay_x", "overlay_y") \
    + NEW_GENERAL_KEYS_2_0_2 + NEW_GENERAL_KEYS_2_0_3 + NEW_GENERAL_KEYS_2_1_0_UI + NEW_GENERAL_KEYS_2_1_0_STATE + NEW_GENERAL_KEYS_2_1_1 \
    + NEW_GENERAL_KEYS_2_1_2 + NEW_GENERAL_KEYS_2_1_4 + NEW_GENERAL_KEYS_2_2 + NEW_GENERAL_KEYS_AI_COMMENTS \
    + NEW_GENERAL_KEYS_UI_THEME + NEW_GENERAL_KEYS_UI_LOOK + NEW_GENERAL_KEYS_BETS_MINI + NEW_GENERAL_KEYS_FAME_CLOUD + NEW_GENERAL_KEYS_BG_WAVE \
    + NEW_GENERAL_KEYS_2_4_1 + NEW_GENERAL_KEYS_OVERLAY_SIZE + NEW_GENERAL_KEYS_VOICE_P1
SETTINGS_MOMENT_KEYS = ("enabled", "team", "game_volume", "cooldown")

DEFAULT_MOMENT = {
    "enabled": True,
    "music": "",          # 文件或文件夹（相对路径基于程序目录）。留空则用 external 模式
    "duration": 0,        # 秒；0 = 播完这一首为止（网易云歌单未知时长按 90 秒）。状态型节点忽略此项
    "game_volume": 1.0,   # 音乐播放期间游戏音量。游戏自带音乐已关闭，所以默认不压低技能音效
    "team": "any",        # any / ally / enemy（五杀还可以写 self）
    "cooldown": 20,       # 同一节点两次触发的最短间隔（秒）
}

MOMENT_DEFAULT_OVERRIDES = {
    # 客户端阶段：压低客户端自带的大厅/BP 音乐
    "lobby": {"game_volume": 0.0},
    "matchmaking": {"game_volume": 0.0},
    "champ_select": {"game_volume": 0.0},
    "pentakill": {"team": "ally"},
    "solo_kill": {"team": "self"},          # 单杀：只算自己（没人助攻的击杀）
    "double_kill": {"team": "self", "cooldown": 5},
    "triple_kill": {"team": "self", "cooldown": 5},
    "quadra_kill": {"team": "self", "cooldown": 5},
    "first_blood": {"team": "involved"},
    "victory": {"duration": 0, "game_volume": 0.0},
    "defeat": {"duration": 0, "game_volume": 0.0},
    "voidgrubs": {"cooldown": 60},

}


def moment_shown(general: dict, mid: str) -> bool:
    """WS3：这个时刻有没有被隐藏（隐藏 = 主界面 / 设置场景列表不显示，也不触发配乐）。"""
    return mid not in HIDEABLE_MOMENTS or bool(general.get("show_" + mid))


def migrate_fight(cfg: "Config", lib) -> dict:
    """WS3 迁移（只做一次，fight_v → 1）：单杀 / 双杀 / 三杀 / 四杀改成默认隐藏。
    老用户的场景还是出厂默认（网易云预设单曲或没设置）→ 跟新默认一起隐藏；自己换过歌的 → 保持显示。
    返回写进设置的键（测试用）。"""
    g = cfg.general
    if int(g.get("fight_v") or 0) >= 1:
        return {}
    presets = {}
    if getattr(lib, "player", "netease") == "netease":
        from .netease import PRESETS
        presets = {k: v[1] for k, v in PRESETS.items() if v[0] == "song"}
    new: dict = {"fight_v": 1}
    for mid in HIDEABLE_MOMENTS:
        sc = (getattr(lib, "scenes", None) or {}).get(mid) or {}
        custom = bool(sc.get("type")) and not (sc.get("type") == "song" and sc.get("ref") == presets.get(mid))
        new["show_" + mid] = bool(g.get("show_" + mid)) or custom
    try:
        save_settings(cfg, new)
    except OSError:
        g.update(new)
    return new


def resource_dir() -> str:
    """程序自带文件（默认配置、lolduck）所在目录。"""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


_seeded = False


def app_dir() -> str:
    """用户数据目录：config.toml、music、日志。

    - 源码运行：项目文件夹
    - Windows exe：exe 所在文件夹
    - 打包后的 App（Mac / Windows）：~/Music/Seamstress（第一次启动时从包里复制默认配置）
    """
    global _seeded
    if not getattr(sys, "frozen", False):
        return resource_dir()
    d = os.path.join(os.path.expanduser("~"), "Music", "Seamstress")
    if not _seeded:
        _seeded = True
        old = os.path.join(os.path.expanduser("~"), "Music", "LOLMusic")   # 旧版名字，自动迁移
        if os.path.isdir(old) and not os.path.exists(d):
            try:
                os.rename(old, d)
            except OSError:
                pass
        _seed(d)
    return d


def _seed(d: str) -> None:
    import shutil
    src = resource_dir()
    os.makedirs(d, exist_ok=True)
    cfg = os.path.join(src, "config.toml")
    if os.path.exists(cfg) and not os.path.exists(os.path.join(d, "config.toml")):
        shutil.copy2(cfg, d)
    music_src = os.path.join(src, "music")
    if os.path.isdir(music_src):
        for sub in os.listdir(music_src):
            if os.path.isdir(os.path.join(music_src, sub)):
                os.makedirs(os.path.join(d, "music", sub), exist_ok=True)


@dataclass
class MomentConfig:
    id: str
    name: str
    phase: bool
    priority: int
    enabled: bool
    music: str
    duration: float
    game_volume: float
    team: str
    cooldown: float
    netease_type: str = ""   # song / playlist / album
    netease_id: str = ""
    netease_name: str = ""
    netease_dur: int = 0     # 歌曲时长（秒），未知为 0


@dataclass
class Config:
    general: dict = field(default_factory=dict)
    moments: dict[str, MomentConfig] = field(default_factory=dict)
    path: str = ""
    # R-007 B1（review S-4）：播放条拖动中的配乐音量（music_volume_live 只改内存、还没 settings_patch 落盘）。
    # 别的设置落盘时 apply_settings 会用盘上的值整个覆盖 general——这个值不为 None 时 music_volume 以它为准（拖动中音量不跳回去）；
    # 一次明确写了 music_volume 的保存（松手后的 settings_patch、预设、恢复出厂）把它清掉。
    live_music_volume: float | None = None
    live_music_volume_ext: float | None = None     # 2.4.1：同上，外部播放器音量（music_volume_ext）

    def resolve_path(self, p: str) -> str:
        if not p:
            return ""
        p = os.path.expandvars(os.path.expanduser(p))
        return p if os.path.isabs(p) else os.path.join(app_dir(), p)


def load(path: str | None = None) -> Config:
    path = path or os.path.join(app_dir(), "config.toml")
    fresh = _is_fresh_install()
    raw: dict = {}
    if os.path.exists(path):
        with open(path, "rb") as f:
            raw = tomllib.load(f)
    general = copy.deepcopy(DEFAULT_GENERAL)
    general.update(raw.get("general", {}))
    general.update(raw.get("mac", {}) if sys.platform == "darwin" else {})
    moments = {}
    raw_m = raw.get("moments", {})
    for mid, meta in MOMENTS.items():
        d = dict(DEFAULT_MOMENT)
        d.update(MOMENT_DEFAULT_OVERRIDES.get(mid, {}))
        d.update(raw_m.get(mid, {}))
        moments[mid] = MomentConfig(
            id=mid,
            name=meta["name"],
            phase=meta["phase"],
            priority=int(d.get("priority", meta["priority"])),
            enabled=bool(d["enabled"]),
            music=str(d["music"]),
            duration=float(d["duration"]),
            game_volume=max(0.0, min(1.0, float(d["game_volume"]))),
            team=str(d["team"]).lower(),
            cooldown=float(d["cooldown"]),
        )
    apply_links(moments)
    cfg = Config(general=general, moments=moments, path=path)
    apply_settings(cfg, load_settings())
    _migrate_rules(cfg)
    _migrate_relay(cfg)
    _migrate_discord_split(cfg)
    _first_run_theme(cfg, fresh)
    return cfg


def _is_fresh_install() -> bool:
    """新装 = 数据目录里还没有任何用户数据：settings.json（老用户第一次启动时 _migrate_rules 就写过它）、
    links.json（旧版粘贴的网易云链接）、library*.json（歌曲库）都不在。
    已知边界（PR 里有记录）：用户自己删掉 settings.json 且没有歌曲库 / 链接，会被当成新装（换成墨白、不出提示）；
    1.0.10 之前的版本只有 config.toml——打包版第一次启动也会从包里复制 config.toml，所以它不能当"老用户"的依据。"""
    d = os.path.dirname(settings_path())
    if os.path.exists(settings_path()) or os.path.exists(os.path.join(d, "links.json")):
        return False
    try:
        return not any(f.startswith("library") and f.endswith(".json") for f in os.listdir(d))
    except OSError:
        return True


def _first_run_theme(cfg: "Config", fresh: bool) -> None:
    """R-007 PR A：新装第一次启动 → ui_theme = UI_THEME_NEW_INSTALL，并把"新主题"提示记为看过（新装不出提示）。
    老用户（settings.json 早就在）什么都不写：ui_theme 留 ""，theme_hint_v 留 0，界面出一次提示。"""
    if not fresh:
        return
    new = {"ui_theme": UI_THEME_NEW_INSTALL, "theme_hint_v": 1}
    try:
        save_settings(cfg, new)
    except OSError:
        cfg.general.update({k: _clean_general(k, v) for k, v in new.items()})


# 1.0.10 起换了更快的切歌规则：还停在旧默认值的，自动换成新默认值
_OLD_RULES = {"min_play_seconds": (60, 20), "event_max_delay": (10, 8), "phase_cut_max_wait": (20, 4)}


# 2.4.2「歌尽量放完」：阶段变化不再 4 秒内就切，改成最多等当前这首 180 秒。还是旧默认 4 的才换，自己改过的保留
_OLD_RULES_3 = {"phase_cut_max_wait": (4, 180)}


def _migrate_rules(cfg: "Config") -> None:
    v = int(cfg.general.get("rules_v") or 0)
    if v >= 3:
        return
    new = {"rules_v": 3}
    vals = dict(cfg.general)
    if v < 2:
        for k, (old, val) in _OLD_RULES.items():
            if float(vals.get(k, old)) == old:
                new[k] = vals[k] = val
    for k, (old, val) in _OLD_RULES_3.items():
        if float(vals.get(k, old)) == old:
            new[k] = val
    try:
        save_settings(cfg, new)
    except OSError:
        cfg.general.update(new)


def _migrate_relay(cfg: "Config") -> None:
    """2.2 flow：还没选过 relay_mode、又填过 party_relay（settings.json 或 config.toml）的老用户 → 写一次 custom。
    新用户什么都不写（relay_mode 留空 = official，见 relay_mode_of）。之后只由用户自己改。"""
    if cfg.general.get("relay_mode") in RELAY_MODES or not str(cfg.general.get("party_relay") or "").strip():
        return
    mode = "custom"
    try:
        save_settings(cfg, {"relay_mode": mode})
    except OSError:
        cfg.general["relay_mode"] = mode


def _migrate_discord_split(cfg: "Config") -> None:
    """2.2 fix（QA-1 #1）：官方机器人和自带机器人以前共用 discord_channel_id / _name / discord_guild_name。只做一次（discord_split_v → 1）：
    当时用的是官方机器人（discord_mode = official）→ 这套频道是官方的，挪到 discord_official_*，自带机器人那套清空；
    否则这套留给自带机器人，官方那套空着（下次连官方时再选）。"""
    g = cfg.general
    if int(g.get("discord_split_v") or 0) >= 1:
        return
    new: dict = {"discord_split_v": 1}
    if str(g.get("discord_mode") or "") == "official" and not str(g.get("discord_official_channel_id") or "").strip():
        new.update(discord_official_channel_id=str(g.get("discord_channel_id") or ""),
                   discord_official_channel_name=str(g.get("discord_channel_name") or ""),
                   discord_official_guild_name=str(g.get("discord_guild_name") or ""),
                   discord_channel_id="", discord_channel_name="", discord_guild_name="")
    try:
        save_settings(cfg, new)
    except OSError:
        g.update(new)


def discord_guild(g: dict | None) -> str:
    """云端机器人 S4：当前发送方式所选频道所在服务器的 id（官方 → discord_official_guild_id；自带机器人 → discord_guild_id）；不知道 → ""。"""
    g = g or {}
    k = "discord_official_guild_id" if str(g.get("discord_mode") or "") == "official" else "discord_guild_id"
    v = str(g.get(k) or "").strip()
    return v if v.isdigit() and 15 <= len(v) <= 21 else ""


def discord_channel(g: dict | None) -> str:
    """2.2 fix：当前发送方式该用的频道 id（官方机器人 → discord_official_channel_id；自带机器人 → discord_channel_id）。"""
    g = g or {}
    k = "discord_official_channel_id" if str(g.get("discord_mode") or "") == "official" else "discord_channel_id"
    return str(g.get(k) or "").strip()


# ---------- 设置页面保存的内容（settings.json，优先于 config.toml） ----------
def settings_path() -> str:
    return os.path.join(app_dir(), "settings.json")


class SettingsCorrupt(ValueError):
    """settings.json 在，但不是合法 JSON（手改坏了 / 磁盘出错）。"""


def _read_settings(strict: bool) -> dict:
    import json
    from . import atomic
    try:
        text = atomic.read_text(settings_path())
    except FileNotFoundError:
        return {}
    except OSError:
        if strict:
            raise
        return {}
    try:
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("not an object")
        return data
    except ValueError:
        if strict:
            raise SettingsCorrupt(settings_path()) from None
        import logging
        logging.getLogger(__name__).warning("settings.json 读不懂（已忽略，用默认设置）")
        return {}


def load_settings() -> dict:
    return _read_settings(strict=False)


def _clean_general(k: str, v):
    """界面自己记的状态：存之前收一下形状（设置文件可能被手改）。"""
    if k == "report_trends_visible":                      # None = 默认视图；否则最多 12 个 slot 名字
        return [str(x)[:24] for x in v if isinstance(x, str)][:12] if isinstance(v, list) else None
    if k == "voice_volume":                               # R212：0–1
        try:
            return max(0.0, min(1.0, float(v)))
        except (TypeError, ValueError):
            return 0.8
    if k == "voice_when":
        return v if v in ("both", "win", "loss") else "both"
    if k == "comment_alias":                              # 代称：{on, term ≤ 8, heavy ≤ 3}；词不合格（含敏感词）→ 关掉、清空
        from . import comment_alias
        return comment_alias.clean_setting(v)
    if k == "fame_cloud":                                 # 2.5.0：None = 没选过（按中转模式取默认）
        return None if v is None else bool(v)
    if k == "title_frame":
        return v if v in ("on", "ribbon", "off") else "on"
    if k == "bg_form":
        return v if v in BG_FORMS else "auto"
    if k == "wave_style":
        return v if v in WAVE_STYLES else "auto"
    if k == "ui_theme":                                   # 语义值；旧的 "A" / "B" 兼容成 ink / blue-white，其余 = 默认
        t = str(v or "").strip().lower()
        t = UI_THEME_ALIASES.get(t, t)
        return t if t in UI_THEMES else ""
    if k == "ui_look":                                    # round9 PR-2：未知值 / 旧值一律读成 ""（经典），迁移到 silk 在 PR-10
        t = str(v or "").strip().lower()
        return t if t in UI_LOOKS else ""
    if k in ("manage_hint_v", "theme_hint_v"):            # 2.2 / R-007 PR A：一次性提示版本号（非负整数）
        try:
            return max(0, min(99, int(v)))
        except (TypeError, ValueError):
            return 0
    if k == "voice_lang":
        return v if v in ("auto", "zh", "en") else "auto"
    if k in ("voice_user_id", "voice_name"):
        return str(v or "").strip()[:300]
    if k == "bets_mini":
        return bool(v)
    if k in ("overlay_w", "overlay_h"):                  # 大小：正整数或 None（手改坏了 → 当没记过；范围在 overlay.size_for 里夹）
        return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and 0 < v < 1e5 else None
    if k in ("bets_mini_x", "bets_mini_y"):              # 位置：整数或 None（手改坏了 → 当没记过）
        return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) < 1e6 else None
    if k in ("voice_enabled", "report_ai_comments", "discord_official_voice_first"):
        return bool(v)
    if k == "voice_engine_mode":                          # R214
        return v if v in ("classic", "ai") else "classic"
    if k in ("ai_deepseek_key", "ai_azure_key", "ai_azure_voice"):
        return "".join(str(v or "").split())[:300]
    if k == "ai_azure_region":
        return "".join(str(v or "").split()).lower()[:40]
    if k == "relay_mode":                                 # 2.2 flow（"" = 还没选过）
        return v if v in RELAY_MODES else ""
    if k == "discord_mode":
        return v if v in DISCORD_MODES else "webhook"
    if k == "discord_link_key":
        v = str(v or "").strip().lower()
        return v if len(v) == 32 and all(c in "0123456789abcdef" for c in v) else ""
    if k in ("discord_guild_name", "discord_channel_name", "discord_official_channel_name", "discord_official_guild_name"):
        return str(v or "").strip()[:100]
    if k in ("discord_official_channel_id", "discord_guild_id", "discord_official_guild_id"):
        v = str(v or "").strip()
        return v if v.isdigit() and 15 <= len(v) <= 21 else ""
    if k == "relay_off_asked":                            # R2-S3：问过的官方中转地址（只认 https://）
        v = str(v or "").strip()[:200]
        return v if v.startswith("https://") else ""
    if k == "discord_split_v":
        try:
            return max(0, int(v))
        except (TypeError, ValueError):
            return 0
    if k == "ai_daily_cap":
        try:
            return max(0, min(200, int(v)))
        except (TypeError, ValueError):
            return 30
    return v


def apply_settings(cfg: "Config", data: dict) -> None:
    for k, v in (data.get("general") or {}).items():
        if k in SETTINGS_GENERAL_KEYS:
            cfg.general[k] = _clean_general(k, v)
    for mid, d in (data.get("moments") or {}).items():
        m = cfg.moments.get(mid)
        if not m:
            continue
        for k, v in d.items():
            if k == "enabled":
                m.enabled = bool(v)
            elif k == "team":
                m.team = str(v)
            elif k == "game_volume":
                m.game_volume = max(0.0, min(1.0, float(v)))
            elif k == "cooldown":
                m.cooldown = float(v)
    live = getattr(cfg, "live_music_volume", None)
    if live is not None:                             # 拖动中的实时音量盖过盘上的旧值（见 Config.live_music_volume）
        cfg.general["music_volume"] = live
    live_ext = getattr(cfg, "live_music_volume_ext", None)
    if live_ext is not None:
        cfg.general["music_volume_ext"] = live_ext
    from .players import apply_to_general
    apply_to_general(cfg.general)


def _settings_from_memory(cfg: "Config") -> dict:
    """settings.json 坏了的时候的底稿：本进程里已经生效的设置（和默认值不同的部分），而不是一份空设置。"""
    gen = {k: cfg.general.get(k) for k in SETTINGS_GENERAL_KEYS
           if k in cfg.general and cfg.general.get(k) != DEFAULT_GENERAL.get(k, object())}
    mm = {}
    for mid, m in cfg.moments.items():
        d = dict(DEFAULT_MOMENT)
        d.update(MOMENT_DEFAULT_OVERRIDES.get(mid, {}))
        diff = {k: getattr(m, k) for k in SETTINGS_MOMENT_KEYS if getattr(m, k, None) != d.get(k)}
        if diff:
            mm[mid] = diff
    return {"general": gen, "moments": mm}


def save_settings(cfg: "Config", general: dict | None = None, moments: dict | None = None) -> None:
    """2.2 fix（REVIEW-1 S1）：读-改-写整个过程拿一把锁（本进程线程 + 跨进程），写用独立临时文件 + 原子替换（seamstress/atomic.py）：
    自动保存、部署线程、一步连接同时写也不会互相覆盖、不会读到半个文件。settings.json 坏了（读不懂）→ 先留一份 .corrupt 备份，
    再以本进程里已经生效的设置为底稿写——绝不拿一份空设置覆盖掉 token 等。写不进去 → OSError。"""
    import json
    import shutil
    import time as _time
    from . import atomic
    path = settings_path()
    with atomic.file_lock(path + ".rmw"):
        try:
            data = _read_settings(strict=True)
        except SettingsCorrupt:
            import logging
            logging.getLogger(__name__).warning("settings.json 读不懂：备份成 .corrupt，用当前生效的设置重写")
            try:
                shutil.copy2(path, f"{path}.corrupt-{int(_time.time())}")
            except OSError:
                pass
            data = _settings_from_memory(cfg)
        _merge_settings(cfg, data, general, moments)
        if not atomic.write_text(path, json.dumps(data, ensure_ascii=False, indent=2)):
            raise OSError("settings.json 写不进去")      # 写不进去：实时音量留着，关窗口时还能补写
        if general and "music_volume" in general and getattr(cfg, "live_music_volume", None) is not None:
            cfg.live_music_volume = None              # 明确保存了配乐音量且已落盘：实时值作废，以这次写的为准（要在 apply 之前清）
        if general and "music_volume_ext" in general and getattr(cfg, "live_music_volume_ext", None) is not None:
            cfg.live_music_volume_ext = None
        # REVIEW-2 建议 3：apply 也在锁里——两个线程同时保存时，后写盘的那个不会先 apply、让内存少掉另一个线程刚写的键
        apply_settings(cfg, data)


def _merge_settings(cfg: "Config", data: dict, general: dict | None, moments: dict | None) -> None:
    g = data.setdefault("general", {})
    general = dict(general or {})
    # 2.2 flow：填了自己的中转地址（旧界面 / "加入朋友的中转"）又没说模式 → 就是要用它
    if str(general.get("party_relay") or "").strip() and "relay_mode" not in general:
        general["relay_mode"] = "custom"
    for k, v in general.items():
        if k in SETTINGS_GENERAL_KEYS:
            g[k] = _clean_general(k, v)
    mm = data.setdefault("moments", {})
    for mid, d in (moments or {}).items():
        if mid in cfg.moments:
            mm.setdefault(mid, {}).update({k: v for k, v in d.items() if k in SETTINGS_MOMENT_KEYS})


# ---------- 网易云链接（界面里粘贴的内容保存在 links.json） ----------
def links_path() -> str:
    return os.path.join(app_dir(), "links.json")


def load_links() -> dict:
    import json
    try:
        with open(links_path(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def apply_links(moments: dict) -> None:
    from .netease import PRESETS
    saved = load_links()
    for mid, m in moments.items():
        if mid in saved:
            e = saved[mid] or {}
            m.netease_type, m.netease_id, m.netease_name = e.get("type", ""), e.get("id", ""), e.get("name", "")
            m.netease_dur = int(e.get("dur", 0) or 0)
        elif mid in PRESETS:
            m.netease_type, m.netease_id, m.netease_name = PRESETS[mid]
            m.netease_dur = 0


