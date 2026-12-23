#!/bin/bash
# Accende un Android TV simulato, installa l'app e preme i tasti del telecomando; una foto dopo ogni passo.
mkdir -p foto; export PATH=$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH
adb start-server
nohup emulator -avd tv -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader_indirect -memory 3072 -cores 3 > foto/emulatore.txt 2>&1 &
sleep 8; kill -0 $! 2>/dev/null || { cat foto/emulatore.txt; exit 1; }
timeout 120 adb wait-for-device || { cat foto/emulatore.txt; exit 1; }
for i in $(seq 70); do [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] && break; sleep 3; done
sleep 15; adb shell dumpsys webviewupdate 2>/dev/null | grep -i "current webview" | tee foto/webview.txt
adb install -r $APK_DIR/*.apk | tee foto/installa.txt
adb logcat -c; adb shell am start -n it.spesato.eterecasa/it.spesato.etere.MainActivity
N=0; foto(){ N=$((N+1)); adb exec-out screencap -p > foto/$(printf %02d $N)-$1.png; }
k(){ for x in "$@"; do adb shell input keyevent $x; sleep 0.4; done; }
sleep 18; foto avvio
k 21 19 22 22 22 23; sleep 15; foto usa-anteprima
k 23; sleep 3; foto usa-tutto-schermo
k 20; sleep 1; foto giu-programma-dopo
k 4; sleep 3; foto indietro-continua
k 3; sleep 3; adb shell am start -n it.spesato.eterecasa/it.spesato.etere.MainActivity; sleep 12; foto torna-nell-app
k 21 19 22 23; sleep 3; k 21 20 22 22 22 22 23; sleep 5; k 20 20 20 20 20 20 20; sleep 15; foto pluto-anteprima
k 23 22 22; sleep 12; foto pluto-tutto-schermo
k 4 4; sleep 1; foto domanda
adb logcat -d | grep -iE "chromium|eterecasa|AndroidRuntime|ExoPlayer" | tail -150 > foto/registro.txt
adb emu kill || true
