[app]
title = FocusKeeper
package.name = focuskeeper
package.domain = org.test
source.dir = .
source.include_exts = py,png,jpg,kv,atlas,db
version = 0.1
requirements = python3,kivy==2.2.1,plyer,pyjnius
orientation = portrait
android.archs = arm64-v8a
android.permissions = SYSTEM_ALERT_WINDOW, POST_NOTIFICATIONS, VIBRATE
android.api = 33
android.minapi = 21
android.ndk = 25b
