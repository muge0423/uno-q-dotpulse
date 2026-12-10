# DotPulse 本機工具 / MCP

本工具只連 **Windows 自己的 127.0.0.1:8770**。不需要雲端帳戶、OpenAI API、外網、中繼服務或額外 Python 套件。先啟動專案根目錄的一鍵腳本並接妥 USB；真實控制需要該台 Windows 與指定序號 UNO Q 保持連線。不是在雲端主機上開同名 localhost。尚未自動註冊成任何 ChatGPT、Work 或 Codex 連接器。

## 呼叫四個工具

路由皆為 `POST /api/tool/<name>`，Content-Type: application/json；以下 JSON 是**直接參數物件**，沒有 arguments 外層。用 Windows PowerShell 可避免命令列引號問題：

```powershell
$base='http://127.0.0.1:8770/api/tool'
Invoke-RestMethod -Method Post "$base/set_avatar_state" -ContentType application/json -Body '{"state":"thinking"}'
Invoke-RestMethod -Method Post "$base/update_progress" -ContentType application/json -Body '{"value":67}'
$card=@{title='是否開始下一段？';message='要開始專注練習嗎？';label='FOCUS?'} | ConvertTo-Json -Compress
Invoke-RestMethod -Method Post "$base/push_decision" -ContentType 'application/json; charset=utf-8' -Body ([Text.Encoding]::UTF8.GetBytes($card))
Invoke-RestMethod -Method Post "$base/get_desk_status" -ContentType application/json -Body '{}'
```

- `set_avatar_state`: 核心八態。專注用 `{"state":"focus","duration_s":1500}`；提前結束送 `{"state":"done"}`。已同步動畫用 `{"state":"custom","animation_id":"smile"}`。直接送 decision 狀態只顯示提醒；要一張可回覆的卡片請用 push_decision。
- `update_progress`: 僅收整數 value 0–100。
- `push_decision`: title、message，選用 ASCII label。回傳板上持久化的 decision.id 及 MCU seq。**先查 get_desk_status**；suppress_interruptions=true 時，呼叫端應暫緩非必要通知，工具不會擅自丟棄請求。
- `get_desk_status`: 取得 MCU 近況、狀態快照、板上決策紀錄/待決數、專注剩餘秒數、是否暫緩打擾、RGB 回讀、最近事件及長 104 的真實幀資料。frame_seq/seq 以 dp_frame 旁讀之 MCU 狀態確認，沒有可用硬體回讀時不回傳虛構的 seq。內建動畫在同一 seq 可繼續動；HTTP/API 回執均**不等於光學點亮時間**。board_rpc_ms 是有實測時的那一筆板內時間；讀狀態無該量測時為 null。last_board_rpc_ms 則是上次狀態寫入的量測，不用來代表讀取。

### 不使用 HTTP 語法的 CLI

在專案根目錄：

```powershell
python -B mcp_relay/dotpulse_cli.py get_desk_status
# 避免 Windows PowerShell 5.1 對原生命令 JSON 引號處理不同，以 UTF-8 檔傳參數：
python -B mcp_relay/dotpulse_cli.py set_avatar_state --args-file path_to_utf8_json_file
```

也接受 UTF-8 標準輸入（`--stdin`）或一個 JSON 位置參數。用 `--port` 僅更換本機 TCP 連接埠，不可指定外部主機。標準輸出只有可解析 JSON；`windows_tool_ms` 包含 Windows HTTP request 至最後一個 response byte 與解碼，不含模型推理或啟動 CLI 的成本；成功 exit 0，失敗 exit 1。

### 可選：本機 stdio MCP

有支援本機 stdio 的用戶端可手動將絕對路徑代入以下**範例**。本專題沒有變更使用者任何應用程式設定，也不需要 Work/Codex。請勿公開轉發此服務。

```json
{"mcpServers":{"dotpulse-local":{"command":"python","args":["-B","C:/desktop_moku/學習/uno_q_dot_avatar/mcp_relay/server.py"]}}}
```

使用 newline-delimited UTF-8 JSON-RPC：initialize → notifications/initialized → tools/list → tools/call，提供上述 4 個相同工具。只提供 tools 與 ping，不提供任意命令執行或檔案瀏覽功能。已開始的 Windows 閘道必須同時執行。

## 控制台與測試

- `GET /api/health`：只證明 Windows 閘道存活，不等於 UNO Q 在線。
- `GET /api/status` 與 get_desk_status 相同。斷板時可能回 503，或 `ok:false, connected:false` 的板端快照，本機控制台不可顯示模擬帧取代它。
- `PUT /api/animations/{id}`：`{"frames":["104位灰階字串"],"frame_ms":180}`；GET 相同路由取回。id 限英數、底線、減號。
- `POST /api/decision/{id}/{approve|reject|defer}`：空物件。板上卡片是準據，重複回覆已結案卡可能回 409。部分成功會區分 persisted 與 applied；傳輸中斷時未自動重送具有副作用的 POST，請先查狀態以免重複。
- `POST /api/demo`：空物件。使用**真正實機**的六種狀態，明示由展示腳本核准它自己建立的示範卡，等 focus 自然轉 done。Demo 和 benchmark 不可重疊。
- `POST /api/benchmark`：空物件。兩種工作都傳回 `id`；`GET /api/jobs/{id}` 回報 running/done/failed。基準測試內部實際送出 40 次 Windows localhost:8770 HTTP，逐筆留下 seq、Windows RTT 和 board_rpc_ms。回執不通過不計入成功延遲。p50 為中位數，p95 為 nearest-rank，failure_rate 在 0–1 間；可用原始 samples 獨立重算。
- `python -B pc/test_gateway.py`：本機 loopback / 模擬板端單元測試；**不能**當實機驗收證據。

### 存取範圍

僅綁 IPv4 loopback、Host 限 localhost/127.0.0.1 及實際埠號、阻擋跨站 Origin/Fetch-Metadata、寫入需 application/json、限制 body 長度；不把使用者字串帶入 shell 或 ADB 命令。USB 斷開及現成 forward 失效時回報錯誤並在後續要求重建。這不是保護同一 Windows 帳戶的強隔離；本機程序能呼叫 localhost 並控制燈板，請勿加外網 tunnel。
