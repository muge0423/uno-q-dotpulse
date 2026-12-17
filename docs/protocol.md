# DotPulse v3｜多任務協定

Windows 的 GET /api/status 提供唯讀快照。POST /api/tool/ 後接 [工具清單](../mcp_relay/README.md) 之一。Windows 以 ADB 將指定 UNO Q 的 8769 轉送至動態埠。板上 Linux 僅監聽 127.0.0.1，使用 /v1/start_task、/v1/update_task、/v1/start_survey、/v1/record_reply、/v1/extend_survey、/v1/confirm_reply、/v1/status 及 /v1/frame。

## 識別與儲存

每個任務在 Linux 上以 UUID4 的 32 位十六進位字串識別，顯示編號 01–99。新任務使用空號，滿額後只回收最早結束的非活躍紀錄。99 個編號都在使用時拒絕新增。SQLite 保存狀態及完成順序，服務重啟會重建佇列。單一任務顯示大表情，曾與其他工作重疊的任務會保留編號至通知結束。

## 排程

板端使用同一把鎖處理任務變更、排程、畫面及序號回讀。優先順序由高至低為異常、等待決定、完成通知、工作中，無任務則待機。相同層級每三秒輪播。完成事件依板端交易寫入的 finish_order 排隊，持續顯示三秒後才從佇列移除。較高優先權會插隊，尚未播完的通知留在原位，恢復後重新計滿三秒。待決定或異常若一直未處理，低優先權通知會延後。重啟後未播完的通知也會重播。

## 微控制器

dp_apply(seq,state,number) 接收正整數序號、狀態碼 0–4（idle、thinking、decision、done、error）及 0–99 的編號。0 表示不顯示編號。成功時回傳同一序號，無效輸入回傳 -1。dp_status 回傳「3,序號,狀態碼,編號,畫格計數,逾時計數」。dp_frame 回傳由左上逐列排列的 104 個灰階數字，範圍為 0–7。快照在讀取前後均核對序號、狀態和編號。

dp_ping 更新心跳。Linux 每約 650 ms 核對狀態。逾時三秒後 MCU 自行改顯示低亮度叉號，恢復時 Linux 重送目前排程結果。Windows 或 Dot 失聯不一定會中斷板內心跳。

## 選用回覆追蹤

- start_survey 接受 code（大寫字母開頭，含大寫字母、數字或連字號，共 2 到 16 字元）、target_count（1 至 99）和 duration_seconds（1 至 2592000）。板端從建立時計算 Unix 截止時間。進行中的回覆任務不能重用代碼。name 為選填的 1 至 60 個可列印字元，預設為「回覆追蹤」加上代碼。代碼和顯示名稱分開儲存。
- record_reply 只接受 task_id 和 slot（從 1 起的名單序號）。由 Dot 私下核對寄件人及原信串，Linux 依任務及序號去重。重送時 counted 為 false。received 是已登記份數，missing 是缺少的序號。板子無法驗證信件真偽。
- 收齊時 reason 為 full。Linux 的背景迴圈每約 25 毫秒檢查截止時間，開機也會補查。登記時以板端取得鎖後的時間為準，等於截止時間即算到期，reason 為 deadline，不補計未同步回信。兩種情況都進入 decision。狀態頁的讀取不觸發截止。
- 進入 decision 時，requires_confirmation 為 true。板端生成本輪 decision_id 並寫入 SQLite。update_task 無法在此階段改變狀態。收到新回信、逾時、重送、重啟或經過三秒都不代表使用者同意。
- Dot 應先說明提醒原因，等使用者在原對話另行明確回覆。confirm_reply 需要 task_id、該輪 decision_id、owner_confirmed=true 和 action。ack 表示確認已閱並排入完成佇列，process 表示同意處理，處理後再送 done。cancel 表示取消提醒，無完成勾號。confirmed_at 和 decision_action 記錄回報時間與動作。舊紀錄無法補證歷史確認，保留空值。
- extend_survey 需要相同兩個識別碼、owner_confirmed=true 和 duration_seconds。只在到期待決定時可用。已有序號保留，舊確認失效。下次到期或收齊都會產生不同的 decision_id。
- 兩個識別碼防止誤用其他任務或前一輪的確認。owner_confirmed 是本機呼叫端對使用者同意的聲明。板子不能獨立驗證使用者身分或讀取對話，能使用本機工具的程式仍可發出聲明。此限制適用於所有回覆追蹤任務。一般 start_task 任務沿用原五態協定。
- 板端狀態提供 reply_confirmation=true 表示支援本協定。更新時同步更新 PC、板端程式與本機工具。維持板子供電及系統時間準確。CLI 會檢查時差是否在十秒內。請勿將地址或信件內容放入名稱。
