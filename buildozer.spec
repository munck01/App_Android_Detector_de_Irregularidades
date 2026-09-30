[app]

title = Teste Acelerometro
package.name = teste_acelerometro
package.domain = org.tcc
source.dir = .
source.include_exts = py,kv,txt
version = 1.0

requirements = python3==3.11.9,hostpython3==3.11.9,kivy==2.3.1,plyer

orientation = portrait
fullscreen = 0

android.api = 35
android.minapi = 24
android.ndk = 28c
android.ndk_api = 24
android.archs = arm64-v8a

android.enable_androidx = True
android.accept_sdk_license = True

[buildozer]

log_level = 2
warn_on_root = 1
