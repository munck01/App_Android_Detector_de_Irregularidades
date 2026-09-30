[app]
title = Teste Acelerometro GPS
package.name = teste_acelerometro
package.domain = org.tcc

source.dir = .
source.include_exts = py,kv,png,jpg,jpeg,atlas,ttf,json,txt

version = 2.0

requirements = python3==3.11.9,hostpython3==3.11.9,kivy==2.3.1,plyer

orientation = portrait
fullscreen = 0

android.archs = arm64-v8a
android.api = 35
android.minapi = 24
android.ndk = 28c
android.ndk_api = 24
android.accept_sdk_license = True
android.permissions = VIBRATE,android.permission.ACCESS_FINE_LOCATION,android.permission.ACCESS_COARSE_LOCATION
android.enable_androidx = True

[buildozer]
log_level = 2
warn_on_root = 1
