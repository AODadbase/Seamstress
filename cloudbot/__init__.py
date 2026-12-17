"""Seamstress 云端机器人：官方 Seamstress 机器人的常驻进程（部署在一台小服务器上）。

不开软件也能自动发战报：已绑定 Riot ID 的人在语音频道里打英雄联盟 → 对局结束后，把战报整卡发到那个语音频道自带的
文字聊天里，并（可选）进语音念一段经典版播报。模块：
- config.py   环境变量
- links.py    向中转取绑定表（/cloud/links，60 秒缓存）
- presence.py 状态机（Discord 推送 → 什么时候查 Riot）
- riot.py     Riot API 客户端（区域路由、限流、429 退避）
- adapter.py  match-v5 + timeline → postgame.Report
- main.py     入口（discord.py 网关 + 调度）
"""
