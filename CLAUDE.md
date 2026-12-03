# CLAUDE.md — hermes-business-kit 工作指南

這份檔案告訴 Claude Code 這個專案是什麼、怎麼分會話做、在哪裡必須停下來等 Samuel。
Samuel 會用「照 CLAUDE.md 開始會話 A／B／C／D」來啟動一個會話。

## 專案是什麼

- 倉庫：https://github.com/samuelchen-ai/hermes-business-kit（作者 Samuel Chen，後端工程師）
- 目的：作品倉庫，用來在 Upwork 接 Hermes Agent 相關的單
- 形式：Hermes Agent 的 **profile distribution**，客戶一條指令安裝：
  `hermes profile install github.com/samuelchen-ai/hermes-business-kit --alias`
- 定位：Self-hosted, enterprise-ready Hermes Agent — secure on your own infrastructure, answering from your docs, asking before it acts.
- 兩條服務線：
  1. 企業自架部署（安全、權限、稽核、成本控制）
  2. 客製化助手：用使用者本人的權限替他辦事（回覆、開權限、排行程），每個敏感動作都要本人批准
- 本機已測試的 Hermes 版本：v0.23.5（macOS），`distribution.yaml` 的 `hermes_requires` 已鎖定

## 必讀的官方文件（寫之前先讀，不要憑印象猜格式和指令）

- Profile distributions：https://hermes-agent.nousresearch.com/docs/user-guide/profile-distributions
- 建立 skills（SKILL.md 格式）：https://hermes-agent.nousresearch.com/docs/developer-guide/creating-skills
- 安全（危險操作確認、使用者授權、容器隔離）：https://hermes-agent.nousresearch.com/docs/user-guide/security
- Slack（Socket Mode）：https://hermes-agent.nousresearch.com/docs/user-guide/messaging/slack
- 飛書／Lark（官方 plugin）：https://hermes-agent.nousresearch.com/docs/user-guide/messaging/feishu
- Docker：https://hermes-agent.nousresearch.com/docs/user-guide/docker
- 網路出口隔離：https://hermes-agent.nousresearch.com/docs/user-guide/egress/network-isolation
- Managed Scope：https://hermes-agent.nousresearch.com/docs/user-guide/managed-scope
- Secrets：https://hermes-agent.nousresearch.com/docs/user-guide/secrets
- Gateway 監控：https://hermes-agent.nousresearch.com/docs/developer-guide/gateway-monitoring
- 一台機器一個 gateway（多 profile）：https://hermes-agent.nousresearch.com/docs/user-guide/multi-profile-gateways
- Plugins 與 hooks：https://hermes-agent.nousresearch.com/docs/user-guide/features/plugins 、https://hermes-agent.nousresearch.com/docs/user-guide/features/hooks
- 文件索引（找其他頁面用）：https://hermes-agent.nousresearch.com/docs/llms.txt
- 本機也有一份完整文件：`~/.hermes/hermes-agent/website/docs/`，和已安裝的版本一致，查格式時優先看這份

## 規則（每個會話都必須遵守）

1. **只 commit，不 push。** push 由 Samuel 在檢查後自己做。
2. **每完成一個可用的小步驟就 commit**，commit message 用英文、簡短說明做了什麼。
3. **絕不提交任何密鑰、token、`.env`、`auth.json`。** 提交前檢查 `git status` 和 diff。範例設定一律用 `.example` 檔、佔位值。
4. **README 只勾真正跑通的項目。** 寫了但沒用真實模型或真實平台驗證過的，標成「not yet verified」，不要打勾。
5. **遇到下面任何一種情況就停下來**，用清楚的編號步驟告訴 Samuel 要做什麼，等他回覆「繼續」：
   - 需要註冊帳號、登入、或在網頁上點同意（Slack App、飛書應用、OAuth 授權）
   - 需要付款或會產生費用（VPS、充值）
   - 需要花 API 額度跑一批測試（先估算大約要跑多少次呼叫）
   - 需要 Samuel 填入密鑰（請他自己填進 `.env` 或 `hermes setup`，不要讓他把密鑰貼進對話）
6. **最小權限：** OAuth 只申請需要的 scope；`config.yaml` 只開放需要的工具；不啟用 browser 和 computer-use。
7. **安全設計是賣點，不是附加：** 任何「代表使用者行動」的功能，都必須是「別人提出 → 主人批准 → 執行 → 寫稽核日誌」，別人的訊息永遠不能直接觸發。
8. 每個會話結束時，用一段簡短摘要告訴 Samuel：完成了什麼、哪些已驗證、哪些還沒、他需要做什麼、建議 push 前怎麼自己檢查。

## 目前狀態（2026-12-03 更新；開始會話前仍先用 `git log` 和 README 的 Progress 確認）

四個會話都做過一輪。每一項驗證到什麼程度，以 README 的 Progress 和各目錄的 README 為準，這裡只列大方向。

| 部分 | 位置 | 狀態 |
|---|---|---|
| 文件問答 | `SOUL.md`、`skills/docs-qa/`（0.1.3） | 30 題評測最新一輪 26/30 |
| Slack | `docs/slack-setup.md`、`docs/slack-app-manifest.example.json` | 接通並實測，精簡權限 App（9 個 bot scope） |
| 權限申請 | `plugins/access-request/`、`skills/access-request/`、`docs/access-request.md` | 四種情況都在 Slack 跑過，含一次真實授權；43 個單元測試 |
| 防護 plugin | `plugins/read-only/`、`plugins/finish-answer/` | `read-only` 預設開啟（只有單元測試）；`finish-answer` 預設關閉（Slack 實測過一次刻意安排的停頓） |
| 部署 | `deploy/` | 在一台真實伺服器上跑過；不是乾淨的 2 GB 機器 |
| 評測 | `evals/` | 30 題、固定規則評分、兩輪結果公開 |
| 控制面 | `control-plane/`（Go） | 22 個測試；本機接過真實供應商和 Hermes；Compose 裡用假金鑰驗證過接線 |
| 發佈 | `docs/releases/v0.2.0.md`、`distribution.yaml`（0.2.0） | GitHub release v0.2.0 已發佈（tag 在 `1507738`）；`v0.1.0` 從未發佈 |
| 對外門面 | `README.md` 開頭；個人主頁倉庫 `samuelchen-ai/samuelchen-ai`（本機在 `~/code-repos/samuelchen-ai`） | README 影片下方有四行「In short」摘要；個人主頁的 Projects 那行已改成 v0.2.0 的現況（2026-12-03，皆已 push） |
| 示範影片 | `docs/demo/`、`docs/demo-video.md` | 90 秒無聲字幕版已完成並 push（真實 Slack 截圖合成），已嵌在 README 開頭，未登入也能播放（已驗證）；旁白版腳本寫好，還沒錄 |

### Samuel 的決定

- **飛書先不做**（2026-12-02）：海外客戶不知道飛書。Slack 是唯一在範圍內的平台，除非 Samuel 重新提起。會話 B 原本的飛書步驟（6、7、檢查點 B2）因此擱置。
- 測試用模型是阿里雲 DashScope 的 `qwen-plus`（`qwen-max` 的 context 太小，Hermes 不接受）。

### 還沒做或還沒驗證的

- 乾淨的 2 GB VPS 實測、防火牆步驟、容器內從 GitHub 安裝、Bitwarden、更新和備份步驟。
- 控制面的併發負載、長時間執行、費用對帳。
- `read-only` 在真實對話中擋下寫檔；`finish-answer` 攔下自然發生的停頓。
- 已知的模型問題：英文問中文文件時把「來回運費」翻成「回程運費」；偶爾說完「我來列出檔案」就停。
- 示範影片的旁白實錄版（照 `docs/demo-video.md`，1920×1080）。無聲版沒拍到申請人那一側的畫面，偽造「老闆說可以」也只用文字帶過。
- README 的 Progress 還有三項沒打勾：`SOUL.md` 的「先批准再行動」規則、Slack 設定指南（頻道限制未驗證）、部署指南。
- 個人主頁寫著「each user only sees what they're allowed to see」，kit 目前沒有按使用者區分的文件權限；要不要改寫由 Samuel 決定。
- 🛑 Samuel 自己要做：重新產生 Slack 的三個 token（示範時經過剪貼簿）；測試完刪掉本機的 `hbk-eval` profile。

## 做過之後才知道的事（下次不要再踩）

這些都是在 Hermes v0.23.5 上實際遇到的，換版本要重新確認。

- **一台機器只有一個 gateway。** `hermes -p <profile> gateway run` 會被拒絕；要從預設 profile 執行 `hermes gateway run`，它會服務所有 profile。改了某個 profile 的設定後用 `hermes -p <profile> gateway restart`；改了 plugin 的程式碼要重啟整個 gateway。
- **所有工具都在 gateway 程序裡執行**，包括終端機的 `hermes chat -q`。從指令列帶環境變數進去，工具看不到；`evals/run_eval.py` 因此自己啟動 gateway。
- **具名 profile 只讀自己的 `.env`。** 用 `hermes -p <profile> config set KEY value` 填，shell 的環境變數不會被讀到。
- **`file` 工具集把讀和寫綁在一起**，無法只開讀取。`plugins/read-only` 就是為了擋掉 `write_file` 和 `patch`。
- **發訊者身分要從平台取**：plugin 用 `get_session_env("HERMES_SESSION_ACTOR_ID")`，不要讓模型傳。
- **不要把批准這類決定交給模型。** 模型會猶豫、反問或被說服；用 `pre_gateway_dispatch` hook 在訊息到模型之前處理。
- **Hermes 內建的停滯防護接不住我們遇到的停頓**（回覆太長、而且已經執行過工具）。`tool_use_enforcement` 對 `qwen` 本來就是開的，改它沒用。
- **本機目錄安裝會把沒進 git 的檔案也複製進 profile**（包括這份 `CLAUDE.md`），助手的檔案工具讀得到。測試前把它從測試 profile 刪掉；正式安裝由 `distribution.yaml` 的 `distribution_owned` 清單控制要複製什麼。
- **Skill 的範例不要寫真實的檔名和數字**，模型會直接照抄當答案；也不要把評測題的答案寫進 skill。
- **遮蔽會連工具讀回來的文件一起遮**，控制面要把公司自己的網域放進 `redaction.email_allow_domains`。
- **中國大陸的伺服器**連不到 Docker Hub、`gcr.io`、GitHub；映像檔要走鏡像站，kit 要從本機副本安裝。
- **zsh 不會把變數拆成多個參數**（`$CMD args` 會失敗），要用函式或小腳本；SSH 的 `ControlPath` 不能放在很長的暫存路徑下。
- **`gh` 在這台機器上登入的是另一個帳號，對這個倉庫只有讀取權限。** 建 release 這類操作要在已登入 Samuel 帳號的瀏覽器裡做；`git push` 走 SSH 別名，不受影響。
- **內建瀏覽器的截圖大約只有 750–800 px 寬**，放大後文字會糊，改 viewport 或 CSS zoom 都救不了；要清晰的畫面只能實際錄影。Homebrew 的 ffmpeg 沒有 `drawtext`，字幕畫面是用 Swift 畫的（`docs/demo/source/`）。
- **README 要內嵌影片，只能用 GitHub 附件網址**（`https://github.com/user-attachments/assets/...`，單獨一行）。倉庫裡的 mp4 不會內嵌。重做影片後要在已登入的瀏覽器裡把新檔拖進任一個 issue 編輯框取得新網址（不用送出 issue），再換掉 README 裡那一行。未登入直接抓這個網址會回 404，這是正常的，要看的是頁面上的播放器。
- **摘要和主頁的數字要跟著 README 的 Progress 走。** 評測分數、記憶體、版本號變了，`README.md` 的「In short」和個人主頁的 Projects 那行要一起改；寫法要帶條件（單一模型、一次測試），控制面只遮 email 和金鑰格式，不要寫成「PII masking」。
- **新 clone 的倉庫會用這台機器的預設身分 commit。** 先在該倉庫 `git config user.name` / `user.email` 設成和這個倉庫相同的值再提交。
- **填密鑰的指令容易按錯。** 一次只給一條、用 `"$(pbpaste)"` 讀剪貼簿（不要給帶佔位字的指令），填完後檢查值的開頭和長度（不要印出內容）。

## 各會話的原始目標與現況

原本的逐步清單已經做完，保留目標和檢查點供對照。要接著做某一塊時，從上面的「還沒做或還沒驗證的」挑。

### 會話 A：核心功能驗證與 v0.1 — 完成

用真實模型確認助手能根據文件、附出處回答，並能從 GitHub 安裝。release 已用 v0.2.0 發佈，示範影片（無聲版）已完成。

### 會話 B：Slack 與權限申請演示 — Slack 完成，飛書擱置

在 Slack 上跑通「別人提出 → 主人批准 → 執行 → 寫稽核日誌」。四種情況（正常申請、主人拒絕、白名單外的人申請、偽造「老闆說可以」）都在 Slack 上跑過。飛書依 Samuel 的決定擱置。

### 會話 C：企業級部署與 30 題評測 — 完成，但不是在乾淨的 2 GB VPS 上

`deploy/` 和 `evals/` 都完成並實測。剩下：🛑 租一台乾淨的 2 GB VPS（會產生費用，先確認價格）照 `deploy/README.md` 完整跑一次，包含防火牆步驟。

### 會話 D：v1.1 Go 控制面 — 完成

`control-plane/` 完成並接進 `deploy/` 的 Compose。🛑 檢查點 D1 仍在：Samuel 審查程式碼，決定要不要用真實金鑰部署到 VPS。
