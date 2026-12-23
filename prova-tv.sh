#!/bin/bash
# Accende un Android TV simulato, installa l'app e preme i tasti del telecomando; una foto dopo ogni passo.
mkdir -p foto; export PATH=$ANDROID_HOME/platform-tools:$ANDROID_HOME/emulator:$PATH
nohup emulator -avd tv -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader_indirect -memory 3072 -cores 3 > foto/emulatore.txt 2>&1 &
sleep 5; grep -q '^ERROR\|^FATAL' foto/emulatore.txt && { cat foto/emulatore.txt; exit 1; }
timeout 120 adb wait-for-device || { cat foto/emulatore.txt; exit 1; }
for i in $(seq 70); do [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] && break; sleep 3; done
sleep 15; adb shell dumpsys webviewupdate 2>/dev/null | grep -i "current webview" | tee foto/webview.txt
adb install -r $APK_DIR/*.apk | tee foto/installa.txt
adb logcat -c; adb shell am start -n it.spesato.eterecasa/it.spesato.etere.MainActivity
N=0; foto(){ N=$((N+1)); adb exec-out screencap -p > foto/$(printf %02d $N)-$1.png; }
k(){ for x in "$@"; do adb shell input keyevent $x; sleep 0.4; done; }
sleep 25; foto avvio
k 20 20; sleep 8; foto due-volte-giu
k 23; sleep 5; foto ok-tutto-schermo
k 22; sleep 8; foto destra-canale-dopo
k 20; sleep 1; foto giu-programma-dopo
k 4; sleep 2; foto indietro
k 21 19 19; sleep 1; foto sinistra-su-paesi
k 21 21 21 21 21 21 22 22 22 23; sleep 15; foto usa-ok
k 20; sleep 15; foto usa-secondo
k 23; sleep 12; foto usa-tutto-schermo
k 4; sleep 2; foto usa-indietro
k 3; sleep 4; adb shell am start -n it.spesato.eterecasa/it.spesato.etere.MainActivity; sleep 12; foto torna-nell-app
k 4; sleep 1; foto indietro-domanda
k 21 23; sleep 3; foto uscita
adb logcat -d | grep -iE "chromium|eterecasa|AndroidRuntime|ExoPlayer" | tail -150 > foto/registro.txt
adb emu kill || true
