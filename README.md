# DotPulse｜ChatGPT Dot 的實體桌面分身

Dot 透過已連線的 Windows 操作 UNO Q 板載 8×13 灰階矩陣、RGB 和專注計時。Windows 控制台也能單獨以 USB 使用；不需要外網、ChatGPT Work、Codex、額外感測器、攝影機或麥克風。

## 已部署的這台電腦
1. 把 UNO Q 接到 Windows 的 USB 資料埠。
2. 雙擊 `start_unoq_dot.cmd`（`start_dashboard.bat` 同入口），開啟 [本機控制台](http://127.0.0.1:8770)。
3. 卡住時先看 `.runtime/dashboard.stderr.log`，以及 `adb devices -l` 是否看到 737798171。Windows 需要 Python 3.10+ 與 Arduino 的 ADB。如果不同位置或板序號，設定環境變數 `DOTPULSE_ADB`／`DOTPULSE_SERIAL`。
4. 一鍵啟動只起動本專案，不燒錄，不改 Windows 防火牆，也不重啟 Arduino Router。

## 如何展示
- **監視器**回讀實際提交到矩陣驅動的 104 像素，不從狀態名稱猜一張圖。RGB 是板上 sysfs 回讀，0–1。
- **表情工作台**選 0–7 色階、畫 8×13、增刪幀、設定間隔，預覽後按儲存至 UNO Q。儲存及卡片紀錄在板端 SQLite。
- **決策與專注**：待決定卡片可核准、駁回或延後；Dot 查狀態可取得決策結果與專注旗標；倒數可提前完成，屆時轉完成。
- **離線 Demo**：只需 USB，讓六種工作情境依序播放。**延遲基準**產出 40 筆本地結果與可下載原始紀錄；這是回執，不是光學亮燈。

## Dot 工具
這個 Dot 使用既有 Windows 連線，呼叫專案附帶的本機工具／HTTP，再經 ADB 到板端。這不表示把自訂工具註冊成 ChatGPT 原生連接器。另有 stdio MCP server 供將來由相容主機自行掛載；HTTP／CLI 文件在 `mcp_relay/`。
`POST http://127.0.0.1:8770/api/tool/<name>`，`Content-Type: application/json`：
- `set_avatar_state`：`{"state":"thinking"}`
- `update_progress`：`{"value":42}`
- `push_decision`：`{"title":"樣件確認","message":"是否採用這一版？","label":"CHECK"}`
- `get_desk_status`：`{}`

## 重新部署（不是日常啟動）
板端專案固定目錄 `/home/arduino/ArduinoApps/dotpulse-avatar`。本專案測試使用 arduino:zephyr:unoq 1.0.0 與板上已存在的 Arduino Python image `ghcr.io/arduino/app-bricks/python-apps-base:0.10.1`。Windows 應以 ADB 把 `board/unoq_avatar_daemon.py`、`ops/run_board.sh` 推到板上同名子目錄並建立 `data/`；確認 Docker 容器名稱僅由本專案使用，再執行板端 `sh ops/run_board.sh`（已存在則啟動該容器，勿重建或刪除其他容器）。板端 API 只聽 127.0.0.1:8769；Windows 僅使用本專案 ADB 轉送。
 
韌體只需在尚未部署的板子上、經核准時處理。以板端 Arduino CLI 編譯 `firmware/dot_matrix_mcu/`，鎖定 RouterBridge 0.4.3、RPClite 0.4.0、MsgPack 0.4.2、ArxContainer 0.7.0、ArxTypeTraits 0.3.2、DebugLog 0.8.4，放專案專用 libraries 目錄。參考範例：
```sh
arduino-cli compile -b arduino:zephyr:unoq --libraries "$PWD/deps/pinned" --build-path "$PWD/build" "$PWD/firmware/dot_matrix_mcu"
cp build/dot_matrix_mcu.ino.elf build/dotpulse-immediate.elf
~/.arduino15/packages/arduino/tools/zephyr-sketch-tool/0.4.1/zephyr-sketch-tool -immediate "$PWD/build/dotpulse-immediate.elf"
```
在板端確認實際 sketch 分割區為 `0x08100000` 且套件吻合，才可使用 `ops/flash_project.sh`。**禁止使用板上舊 `arduino-flash`，其寫入位址不適用這台板子。** 詳細事件與驗收見 `docs/里程碑1-2驗收報告.md`；不要用一鍵啟動替代硬體適配與安全檢查。

驗收證據留在 `evidence/`，交件物在 `deliverables/`。原始碼 ZIP 不含 SQLite、影片、編譯快取或瀏覽器設定檔。
