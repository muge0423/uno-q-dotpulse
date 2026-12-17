# UNO Q 板端

專案位於 `/home/arduino/ArduinoApps/dotpulse-avatar`。Linux 程式透過 Arduino Router 與 STM32 溝通，僅在 127.0.0.1:8769 監聽。容器名稱為 dotpulse-avatar，專案標籤 org.dotpulse.project=dotpulse-avatar。日常啟動由 Windows 啟動器負責。容器將專案的 data/ 目錄掛載至 /data/，SQLite 保存任務及完成順序。啟動後會恢復未結束的工作。

## 已驗收環境

- Arduino CLI 1.5.0、arduino:zephyr:unoq 1.0.0、zephyr-sketch-tool 0.4.1。
- deps/pinned 包含 Arduino_RouterBridge 0.4.3、Arduino_RPClite 0.4.0、MsgPack 0.4.2、ArxContainer 0.7.0、ArxTypeTraits 0.3.2、DebugLog 0.8.4。
- 容器使用 `ghcr.io/arduino/app-bricks/python-apps-base:0.10.1`。部署檔案為 `board/unoq_avatar_daemon.py`、`board/task_queue.py`、`ops/run_board.sh` 與 `firmware/dot_matrix_mcu/dot_matrix_mcu.ino`。

## 重建與限制

在已備妥依賴的專案工作目錄，以 `arduino-cli compile -b arduino:zephyr:unoq --libraries "$PWD/deps/pinned" --build-path "$PWD/build" "$PWD/firmware/dot_matrix_mcu"` 編譯，再以對應版本的 zephyr-sketch-tool 對 ELF 做 immediate 封裝。不同編譯環境可能產生不同雜湊。

這台板子的 sketch 分區由已安裝核心指定為 0x08100000、786432 bytes。先前板載舊燒錄腳本曾誤寫開機動畫區尾端，原始內容未復原。不要使用舊腳本。專案內的 flash_project.sh 僅適用於 2026-12-17 這次已核對的備份及映像，會檢查分區與 SHA-256；不可當成一般啟動方式。
