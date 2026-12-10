# DotPulse / board service

依 `../docs/protocol.md` v1，這支程式是 UNO Q 的 Linux 端服務，不是 Windows 控制台或雲端中繼。它只綁定 `127.0.0.1`，不註冊 systemd 服務，不直接開 serial。只有官方 Arduino Python `Bridge.call` 會與現有 Router 溝通。

## 啟動條件

須由已核准的專案執行環境提供 `arduino.app_utils.Bridge`、Router socket 的合法存取，以及三個板載 LED 的 `brightness`、`max_brightness` 存取。不要用修改 socket 權限、替換 Router 或永久變更群組來解決。若在容器中，SQLite 目錄需對應到板上專案的可寫持久目錄，且 127.0.0.1 應是預期的板端 loopback。命令示意：

```sh
python3 -B unoq_avatar_daemon.py --db /核准的專案資料目錄/dotpulse.sqlite3 --port 8769 --led-root /run/dotpulse-leds
```

`--led-root` 下預期是 `unoq:user-red1`、`unoq:user-green1`、`unoq:user-blue1` 三個 sysfs 子目錄；也可辨識 App Lab 的 `red:user` 等名稱。正式執行沒有模擬顯示或假回執選項。RPC 由 daemon 自己的子程序呼叫；啟動或通訊卡住時可回復，不用重新啟動系統 Router。

## 使用方式

從核准的本機 USB/ADB 路徑轉送到板端 loopback:8769，用 JSON HTTP 請求：
- `GET /v1/status`：目前 desired、最新一次已確認 mcu、連線狀態、軟體層 RGB 讀回、focus 剩餘秒數、自訂動畫格索引。當 connected=false，mcu 是最後的**歷史回報**，不是聲稱 MCU 目前仍在該狀態。
- `POST /v1/state`：以 `{"state":"progress","value":42}` 等內容設定。state 與動畫格式見 protocol.md。200 + applied=true 需同時取得 dp_apply 確認與匹配的 dp_status。503 表示無法確認；新的 desired 仍然留存，待連線恢復後再送。檢查 rgb.ok 判讀同步，不能把 MCU 回執當成實拍。
- `PUT /v1/animations/<id>`：儲存 frames（1–128 格，每格 104 位 0–7）與 frame_ms（100–60000；預設 150）。動畫識別碼限 1–48 個英數、底線、連字號。`GET` 同路徑可回讀。上限 128 組。
- `GET /v1/events`：回傳最近 50 筆互動、儲存與掉線／復原紀錄；資料庫滾動保留 2048 筆。排除每格動畫與一般心跳。多數負載的 body 上限 32 KiB。
- `board_rpc_ms` 是板端從送出 dp_apply 到 dp_status 比對成功的來回時間，含官方 Bridge 軟體處理，但不代表 LED 的光學延遲。Windows 端到板端的 RTT 需由 Windows 使用單調時鐘另測。

## 狀態與顏色

- idle：藍短脈衝（每 3 秒亮約 .25 秒）
- thinking：洋紅，.8 秒一循環（亮一半）
- progress：青色恆亮，精確進度在矩陣
- decision：黃燈，.5 秒一循環（亮一半）
- focus：藍色恆亮；單調時鐘倒數，重啟後由原截止時間恢復；歸零轉 done
- done：綠色恆亮
- custom：白色，1.5 秒一循環（亮 1 秒）
- offline：紅短脈衝／矩陣低亮待機；若僅 daemon 整體停止而非通訊故障，MPU 沒有程式更新 RGB，只有 MCU 能單獨以 watchdog 切換矩陣

顏色以上述三路輸出的驅動狀態區分，並非光度計測量。

## 單元與 HTTP 整合測試

在 Windows／Linux 的本目錄執行 `python -B -m unittest -v test_daemon`。測試使用真 HTTP、真 SQLite、假 MCU 與暫存 LED 路徑，不會改板卡。測試不能替代主機的實機驗收記錄。

## 里程碑 3：實機像素與決策卡片

- `GET /v1/frame`：從 MCU 的 dp_frame 讀回目前交給驅動器的 104 位灰階資料，前後兩次 dp_status 確認同一狀態／序號。frame_counter_before / after 允許動畫在同一狀態下正常遞增。這是軟體幀緩衝，不是實拍；斷線不回傳快取畫面，且此路由不更新 MCU watchdog 租約。
- `POST /v1/decisions`：輸入 title、message、選填 label。回傳 decision（整數 id、pending、標題／內文、時間與顯示回執）。新增資料與預期顯示共用同一筆 SQLite 交易，之後才取得實機 seq。若 HTTP 503 且 persisted=true，工作已入列，不可自動重送以免產生第二張卡片。
- `GET /v1/decisions`：新到舊的 decisions、pending_count、deferred_count，後兩個各自統計；延期不等於尚未回覆。
- `POST /v1/decisions/{id}/approve`、`/reject` 或 `/defer`，輸入空 JSON 物件。核准切 done，拒絕或延期回 idle；目前回覆以及該次顯示的 ack_seq 都可回讀。deferred 可再核准或拒絕；重複／已結案動作為 409，找不到卡片為 404。最多保留 128 張未決／延期及最近 256 張結案卡片。