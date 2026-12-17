# DotPulse｜UNO Q 與 Dot 的多任務實體通知系統

Dot 回報任務事件，UNO Q 上的 Linux 保存各項任務、安排通知順序並控制 RGB 燈。STM32 在矩陣上顯示編號和圖示，回傳 104 個像素供狀態頁核對。

接上 UNO Q 的 USB 資料線，在 Windows 雙擊 `start_unoq_dot.cmd`。收到板端的 104 個像素後，啟動器會開啟 [狀態頁](http://127.0.0.1:8770)。`start_dashboard.bat` 是同一個入口。板子可獨立顯示最近一次回報，關閉瀏覽器不會停止 Windows 背景服務。

| 燈板 | RGB | 狀態代碼 | 意義 |
|---|---|---|---|
| 眨眼笑臉 | 藍色短閃 | `idle` | 待機 |
| 跳動的三點 | 紫色閃爍 | `thinking` | 工作中 |
| 驚嘆號 | 黃色快閃 | `decision` | 等待決定，請回到原對話 |
| 勾號 | 綠色常亮 | `done` | 完成 |
| 叉號 | 紅色常亮 | `error` | 任務異常 |

## 多個任務同時執行

- 一般工作使用 start_task、update_task 與 get_tasks。[工具說明](mcp_relay/README.md) 包含操作範例。燈板不會自行讀取聊天內容。
- 單一工作使用大表情，多項工作顯示兩位數編號與圖示。看唯讀清單即可找到對應名稱。每筆任務另有完整識別碼，以免編號重用時更新錯誤。
- 異常優先於等待決定，再來是完成通知、工作中。多筆完成通知依收到的順序逐筆顯示約三秒，播完自動回待機。板端保存最多 99 筆紀錄，重新啟動後繼續處理未結束的任務。

## 回覆追蹤與確認

有明確回覆目標時，可使用 `python -B ops/survey.py open M18 1 600` 建立十分鐘、一個名額的任務，名稱預設為「回覆追蹤 M18」。可用 `--name "郵件回覆 M18"` 指定名稱。一般任務不需使用這項功能。

收齊或到期只會觸發黃燈，進度 1/1 表示回覆已到齊。請等 Dot 提醒後，再從原對話回覆「M18 已閱」或指定下一步。Dot 需依 [工具說明](mcp_relay/README.md) 轉達決定。UNO Q 會核對任務和本輪決定的識別碼，無法自行驗證對話中的同意。進度條只計已登記的有效回覆。

狀態頁將「目前任務」與「近期紀錄」分開。完成通知播放時會顯示「播放中」，等待輪播者列為「待播」。播放結束的紀錄不占用待播數。交付資料夾的「應用範例－單封回信.txt」含寄信與已閱範本。

## 快速驗證

確認沒有未結束的任務後，可在含完整交付檔案的專案根目錄執行 `python -X utf8 -B ops/check_submission.py`，或使用交付資料夾內的「Dot 快速驗證.txt」。程式會並行驗證三個檔案，比對完成順序與實際畫面。成功時輸出 queue_verified=true 和 final=idle。

## 啟動與復原

- 已部署的 Windows 使用 Python 3.10+、Arduino ADB、USB 序號 737798171。更換路徑或序號時可預先設定 `DOTPULSE_ADB`、`DOTPULSE_SERIAL`。
- 啟動失敗請查 `.runtime/launcher.log`、`.runtime/dashboard.stderr.log` 和 `adb devices -l`。啟動器只會在持續缺少 dp_apply、板上映像符合已驗收的多任務韌體且沒有其他 Arduino App 執行時重置 MCU 一次。日常啟動不寫入快閃記憶體。
- Linux 與 STM32 的心跳中斷超過 3 秒時，矩陣改顯示低亮度叉號。若只是 Windows 斷線，板上的 Linux 仍可能繼續送心跳。狀態頁收不到有效資料時會清空矩陣。
- [通訊規格](docs/protocol.md) · [板端部署說明](board/README.md) · [實機驗收](docs/多任務驗收.md)

專案的三組本機測試可在根目錄執行 `python -B pc/test_gateway.py`、`python -B board/test_daemon.py`、`python -B ops/test_launcher.py`。

## 選用範例

[作品互評](docs/Dot互評指令.md) 用收件人數和期限示範 UNO Q 如何主動提示使用者。一般任務不需要信箱。操作範本另存於交付資料夾的「應用範例－作品互評.txt」。[板端驗收紀錄](docs/互評驗收.md) 說明測試範圍。
