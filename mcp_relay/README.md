# DotPulse｜Dot 的本機工具

先用 USB 連接 UNO Q，再執行根目錄的 `start_unoq_dot.cmd`。工具在已連線的 Windows 執行，沒有訂閱聊天事件。Dot 必須能操作這台電腦。相容的 MCP 主機可用 `python -B <專案絕對路徑>\mcp_relay\server.py` 掛載 stdio 工具。

| 工具 | JSON 參數 | 用途 |
|---|---|---|
| start_task | `{"name":"整理會議紀錄"}` | 開始工作，回傳完整 task_id 和兩位數 number |
| update_task | `{"task_id":"建立時取得的完整識別碼","state":"done"}` | 更新自己的任務，禁止用顯示編號替代 ID |
| get_tasks | `{}` | 查詢任務清單、完成通知順序與目前顯示的矩陣 |

## 一般任務交給 Dot 的指令

> 在這台 Windows 上用 DotPulse 追蹤任務。開始每個工作時呼叫 start_task，記住各自的 task_id。等待我回答時送 decision，收到回答繼續工作時送 thinking。核對成果後才送 done，遇到失敗送 error。請用 get_tasks 確認每筆紀錄。若指令逾時，先查清單，避免重複建立。

error 會持續提醒。排除問題後可用 thinking 重試，或用 idle 確認異常並結束提醒。對工作中及等待決定的一般任務送 idle 會取消該任務。已完成的任務不再接受狀態變更。重複送 done 不會多播一次。

## 從專案根目錄以 PowerShell 呼叫

```powershell
$base = 'http://127.0.0.1:8770/api/tool'
function Invoke-DotPulseTool($name,$body) {
    $json = $body | ConvertTo-Json -Compress
    Invoke-RestMethod -Method Post -Uri "$base/$name" -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($json))
}
$t = Invoke-DotPulseTool start_task @{name='整理會議紀錄'}
Invoke-DotPulseTool update_task @{task_id=$t.task_id;state='decision'}
Invoke-DotPulseTool get_tasks @{}
```

確認完成後，使用 `Invoke-DotPulseTool update_task @{task_id=$t.task_id;state='done'}`。CLI 也接受相同的工具名與參數，例如 `python -B mcp_relay/dotpulse_cli.py get_tasks`。

accepted 代表板端已儲存任務。displayed 代表該任務此刻已在 MCU 上顯示。若 connected 為 false，不能宣稱燈板已同步。任務識別碼、兩位數顯示編號與 MCU 指令序號各有不同用途。

## 選用回覆追蹤工具

開始前保存建立時回傳的 task_id。收齊或到期後，先查看 reason 和本輪 decision_id，告知使用者並停止操作。收件者回信不等於使用者同意。只有使用者在原對話針對這次提醒另行確認後，才能呼叫 confirm_reply 或 extend_survey。使用者尚未決定時不可自行回報處理或完成。

| 工具 | JSON 參數 | 用途 |
|---|---|---|
| start_survey | `{"code":"M18","name":"郵件回覆 M18","target_count":1,"duration_seconds":600}` | 名稱可省略，預設「回覆追蹤 M18」 |
| record_reply | `{"task_id":"ID","slot":1}` | 登記一位已核對的回覆者 |
| confirm_reply | `{"task_id":"ID","decision_id":"D","owner_confirmed":true,"action":"ack"}` | 已閱即結束用 ack，同意處理用 process，取消用 cancel |
| extend_survey | `{"task_id":"ID","decision_id":"D","owner_confirmed":true,"duration_seconds":120}` | 到期後經同意重新開放兩分鐘 |

CLI 以 ID 代表完整 task_id、D 代表這次提醒的 decision_id。使用時須代入原值。以下是各自獨立的選項，請依實際決定擇一。

- 已閱即結束用 `python -B ops/survey.py ack ID D --owner-confirmed`。
- 另有工作要做時用 `python -B ops/survey.py process ID D --owner-confirmed`。實際完成後才執行 `python -B ops/survey.py done ID`。
- 延期用 `python -B ops/survey.py extend ID 120 D --owner-confirmed`，再次收到提醒時需取得新的 D。
- 取消本次提醒用 `python -B ops/survey.py dismiss ID D --owner-confirmed`。尚在收集階段可用 `python -B ops/survey.py cancel ID` 取消任務。

舊版的直接 process 用法會被拒絕。不要替使用者自行加上確認旗標。若狀態不明，先用 `python -B ops/survey.py show ID` 查證，避免重送。[協定及限制](../docs/protocol.md) 說明哪些資料由板端核對。
