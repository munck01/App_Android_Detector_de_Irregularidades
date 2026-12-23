[app]
title = Detector de Irregularidades
package.name = detectordeirregularidades
package.domain = org.tcc
source.dir = .
source.include_exts = py,png,jpg,kv,atlas
version = 2.7.1

requirements = python3==3.11.9,hostpython3==3.11.9,kivy==2.3.1,plyer,pyjnius,kivy_garden.mapview,requests,openssl,certifi

orientation = portrait
services =
icon.filename = %(source.dir)s/icon.png

android.permissions = android.permission.VIBRATE,android.permission.ACCESS_FINE_LOCATION,android.permission.ACCESS_COARSE_LOCATION,android.permission.INTERNET

android.api = 35
android.minapi = 24
android.ndk = 28c
android.ndk_api = 24
android.archs = arm64-v8a
android.enable_androidx = True
android.apptheme = @android:style/Theme.Material.Light.NoActionBar

p4a.bootstrap = sdl2

[buildozer]
log_level = 2
warn_on_root = 1
