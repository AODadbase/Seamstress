"""程序版本号（P9）：app.py、presets.py（my_presets.json 的 ver）、中转 hello 的 version 都从这里取。
打包时 packaging/Seamstress_mac.spec 的 CFBundleShortVersionString 与 packaging/seamstress.iss 的 AppVer
要和它一致（tests/test_presets.py 断言）。"""
APP_VERSION = "2.0.2"
