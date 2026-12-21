# AS API Console

## 專案簡介
AS API Console 是一套 API Key 申請與管理系統，提供從申請、核發、查詢到停用的完整流程。系統以「研究人員名單（職稱代碼）」與「特殊人員名單（原白名單）」做資格檢查，申請成功後即時核發並一次性顯示明文 API Key，一般使用者僅可查看本人紀錄，並可自行停用已生效 Key。API key lifecycle 採 external provider 為主權威，本地僅保存 encrypted secret material（`key_hash`、`key_ciphertext`、`key_kek_version`）。

目前未登入使用者也可透過 `/` 或 `/usage-examples` 查看 repo 內維護的「服務使用說明」與 Python 範例，並可在頁面上切換中英文；點選登入時才會依上線狀態決定是否先顯示 `/login-coming-soon`。登入成功後預設導向「系統公告」頁，登出後回到未登入公開首頁。已登入的 `user` 與 `admin` 可在 `/usage-examples` 額外查看 provider 提供的可用模型清單，也可透過 `/usage` 查看指定 API Key 在自訂日期區間內的每日 token / spend 使用量。系統公告集中顯示於「系統公告」頁，並以表格列示，點擊標題後以彈窗顯示公告內文，而「服務使用說明」固定常駐於該頁；主導覽列中的「系統公告」與「服務使用說明」維持相鄰共享入口，且在小螢幕下需改用 responsive 導覽而非擁擠的單列按鈕。詳細契約與頁面行為以 `docs/SPEC.md` 為準。

## 文件入口
- 產品/API/data 契約：`docs/SPEC.md`
- 服務使用說明文件：`docs/service-usage-guide.zh-TW.md`、`docs/service-usage-guide.en.md`
- DB schema、migration、seed 與驗證流程：`docs/runbook-db.md`
- Ubuntu + Nginx 部署：`docs/deploy-ubuntu-nginx.md`
- Provider API 對接摘要：`docs/provider_api_doc.md`
- 到期提醒信與信件內容：`docs/mail.md`

## 目前頁面與表格模式
- `Apply Page`：申請 API Key；`admin` 可代他人送件。
- `My API Keys Page`：`server-side table`。
- `Usage Page`：依 API Key 與日期區間查看每日使用量圖表。
- `Whitelist Admin Page`：主表格為 `server-side table`，查詢候選表格為 `local-full-dataset table`。
- `Admin List Page`：管理者名單主表格為 `server-side table`，新增管理者查詢候選表格為 `local-full-dataset table`。
- `Admin Dashboard Page`：`server-side table`，並支援圖表/表格切換。
- `System Announcements Page`：`user` 與 `admin` 都可進入，且主導覽列入口位於最左側。
  - `user` 僅可查看目前有效公告，並可用頁面外搜尋欄位查標題；`admin` 可管理公告 CRUD，管理列表仍為 `server-side table`。
  - `user` 與 `admin` 都以表格查看公告，點擊標題後才以彈窗查看公告內文。
- `Institute View Page`：`local-full-dataset table`。
- `Service Usage Guide Page`：登入後的 `user` 與 `admin` 都可使用，整合模型清單與服務串接說明。
- `Operation Audit Logs Page`、`Auth Audit Logs Page`：`server-side table`。
  - `Operation Audit Logs Page` 規格包含既有操作稽核、登入稽核，以及規劃中的 `Scheduler Logs` 第三個 tab。
- 共用主導覽列：桌機維持頂部導覽列；較小寬度需切換為 hamburger menu + Drawer，避免導覽文字在窄畫面擠壓。

## 技術棧
- Backend
  - Python `>=3.12,<3.14`
  - FastAPI（API 與 OpenAPI 文件）
  - SQLAlchemy（ORM）
  - Alembic（資料庫 migration）
- Frontend
  - React
  - MUI
  - Vite
- Database
  - MariaDB
  - PostgreSQL

## 契約重點
- 產品/API/data 行為以 `docs/SPEC.md` 為唯一契約來源。
- Auth identity source of truth：`account`、`name`、`email`、`department`、`sysid`（由 auth context 提供；`sysid` 為純數字）。
- FISA claims 映射：`account<-cn`、`name<-chName`、`email<-email`、`department<-instCode`、整數 `sysid<-sysid`；另保留原始 `sysid` 字串供 DataHub 精確比對。
- 角色模型僅 `user` 與 `admin`。
- `admin` 可在申請 API 時代他人送件（`target_identity.account`）；姓名、Email、單位、sysid 由後端查詢目錄服務補齊，並保留操作者稽核欄位。
- 系統公告由 `admin` 管理；`user` 與 `admin` 都可從主導覽列進入系統公告頁查看目前有效公告。
- 「服務使用說明」提示卡固定顯示於系統公告頁，連到 `/usage-examples`；同一路由在未登入時會顯示公開靜態說明文件，不顯示模型清單。
- application row 僅保存申請人快照（`account`、`name`、`email`、`department`、`sysid`）、`is_proxy_submission`，以及必要時的 `proxy_operator_account`；完整操作者身份改由 audit logs 追蹤。
- API 路徑維持 resource-oriented（避免 `/my/*`、`/admin/*` 命名）；受保護 API surface 以 `docs/SPEC.md` 為準。
- API key lifecycle 採 `External SoT + Encrypted Local Secret`；`applications/create`、`renew`、`extend`、`revoke` 皆先以 provider 結果為準，再同步本地資料。
- `renew` 允許 `revoked|expired` key；`active` key 不可 `renew`。
- `extend` 僅允許 `active` key；`expired|revoked` key 不可 `extend`。
- 讀取 API 的時間欄位語意固定為：`application_date`=最近一次申請或展延後的起算日、`duration_days`=目前這一輪有效期時長、`expires_at`=目前有效到期時間。
- `expires_at` 採 fixed-day 規則：生效時長固定僅允許 `30|180|360` 天。初次核發與後續每次 `extend` 都以當次起算日重新計算 `expires_at = application_date + effective_duration_days`；`duration_days` 不做累加。
- `POST /main/api/v1/api-keys/{id}/reveal` 僅供 `admin` 受控 break-glass 使用，不屬一般 lifecycle 流程。
- 金鑰條件術語：
  - `budget`=額度；`max_budget`=總金額額度（USD）；`budget_duration`=重置週期（`daily|weekly|monthly`）。
  - `rate_limit`=速度；`tpm_limit`=每分鐘 Token 數限制；`rpm_limit`=每分鐘請求數限制。
- `max_parallel_requests`=最大平行請求數限制；預設 `0`，表示不限制，本地維持 `0`、送往 provider 時轉為 `null`。
- 金鑰條件套用規則：每把 API Key 需同時套用 `budget + rate_limit + max_parallel_requests`，不使用二選一 `issuance_mode`。
- 不提供 pending 補發端點；前端不提供待審申請頁面入口。

## 啟動方式

前端開發與建置建議使用 Node.js 20.x（與 CI 設定一致）及 npm 10.x。安裝依賴前先確認版本：

```bash
node --version
npm --version
```

1. 安裝依賴
```bash
brew install mariadb-connector-c

cd backend
uv sync
cd ../frontend
npm install
```
若環境沒有 `uv`，可改用：
```bash
brew install mariadb-connector-c

cd backend
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
cd ../frontend
npm install
```

2. 建置前端
```bash
cd frontend
npm run build
```

3. 設定後端環境變數
```bash
mkdir -p /home/app/config
cp -n backend/.env.example /home/app/config/.env
export ENV_FILE=/home/app/config/.env
```
- 環境檔載入順序：`ENV_FILE`（若有設定）→ `/home/app/config/.env`（若存在）→ `backend/.env`（開發預設）
- `APP_DOMAIN`：目前環境對外基底網址；dev/test/prod 建議分別為 `http://localhost:8000/dev`、`http://localhost:8000/test`、`https://api.ascs.sinica.edu.tw/main`
- `DB_USER` / `DB_PASSWORD` / `DB_HOST` / `DB_PORT` / `DB_NAME`：MariaDB 連線組件（程式會自動組成 `DATABASE_URL`）
- 建議命名規則：`DB_USER` 與 `DB_NAME` 使用相同名稱（例如都用 `as_api_console`），方便權限管理與維運
- `DATABASE_URL`：可選，若提供會覆蓋 `DB_*` 組合結果
- `TEST_DB_USER` / `TEST_DB_PASSWORD` / `TEST_DB_HOST` / `TEST_DB_PORT` / `TEST_DB_NAME`：僅測試（pytest）使用的資料庫連線組件（程式會自動組成 `TEST_DATABASE_URL`）
- 建議命名規則：`TEST_DB_USER` 與 `TEST_DB_NAME` 使用相同名稱（例如都用 `as_api_console_test`）
- `TEST_DATABASE_URL`：僅測試（pytest）使用；若提供會覆蓋 `TEST_DB_*` 組合結果
- 啟用 `pytest-xdist` 平行測試時，測試基礎設施會依 worker 自動改寫為獨立 DB：例如基底 `as_api_console_test` 會分流成 `as_api_console_test_gw0`、`as_api_console_test_gw1`；各 worker 啟動時會自動 `CREATE DATABASE IF NOT EXISTS`
- 若要使用上述平行測試模式，需先安裝 `pytest-xdist`，且 `TEST_DATABASE_URL` / `TEST_DB_*` 對應的資料庫帳號需能連到基底 test DB，並具備建立 worker DB 的 `CREATE DATABASE` 權限
- 若缺少上述權限，`uv run pytest -n auto` 會在 worker DB 準備階段直接失敗；這屬測試環境阻塞，不會自動降級回共用 DB 或序列模式
- `LOGIN_ALLOWED_TITLE_CODES`：可選，登入資格補充放行職稱代碼清單（逗號分隔，例如 `A01,A02,A03,A06,A11,A15,A1A,A1I,B01,B02,B03,B03,B04,B11,B12,B13,B14,B21`；解析時會做 `trim + upper`，空值略過且重複值去重）
- `PERSNL_SOAP_URL`：可選，Persnl SOAP runtime endpoint（設定時會優先作為實際呼叫位址）
- `PERSNL_SOAP_WSDL_URL`：可選，Persnl SOAP WSDL URL（設定後可使用 WSDL client）
- `PERSNL_SOAP_USER` / `PERSNL_SOAP_PASSWORD`：單位主檔同步（`sync_institutes.py`）使用的 SOAP 帳密
- `PERSNL_SOAP_TIMEOUT_SECONDS`：可選，SOAP 呼叫 timeout 秒數（預設 `3.0`）
- `API_KEY_ENCRYPTION_SECRET`：必填（正式環境），用於 API key 密文加解密的主密鑰來源
- `API_KEY_KEK_VERSION`：可選，金鑰版本標記（預設 `v1`）
- `PROVIDER_BASE_URL`：可選，外部 key provider base URL（例如 `https://provider.internal`）；系統會用於 `POST /key/generate`、`/key/update`、`/key/delete`、`/team/key/bulk_update`、`GET /spend/keys`、`GET /spend/logs/v2`
- `GET /main/api/v1/models` 在 `APP_ENV=dev/test` 會直接回內建測試資料 `gpt-4o`、`gpt-4o-mini`；`APP_ENV=prod` 才會讀取 provider `/models`
- `PROVIDER_MASTER_KEY`：可選，provider Bearer token 值；系統會送出 `Authorization: Bearer ${PROVIDER_MASTER_KEY}`
- `PROVIDER_TEAM_ID`：external provider mode 必填；create/renew 的 `POST /key/generate` payload 與 `PATCH /main/api/v1/limit-strategy-config` 對應的 `POST /team/key/bulk_update` payload 都會帶此值。若缺少此設定，系統需 fail fast，且不得呼叫 provider
- `PROVIDER_TIMEOUT_SECONDS`：可選，provider timeout 秒數（預設 `3.0`）
- `PROVIDER_DEBUG_LOGGING`：可選，啟用 provider outbound debug log；僅記錄 path、status code、payload keys、request_id / operation_id 等非敏感摘要，不記錄 Bearer token 或 key/token 明文
- application create 與 renew 的 generate-based flow 成功時，後端會自 provider response `key` 讀取新明文 key，再轉成對外 API 的一次性 `api_key_plaintext`
- `extend` 呼叫 `POST /key/update` 時，`duration` 一律直接送該 key 的 `original_duration_days` 對應值（`30d|180d|360d`），不再依 `api_keys.created_at` 累算總天數
- `APP_ENV`：`prod` 時新配發 key 與對外 `masked_key` 使用 `sk-` / `sk-...XXXX`；`dev/test` 維持既有 `AS-` / `AS-...XXXX`
- `SESSION_SECRET_KEY`：正式環境必填非占位且至少 32 字元的隨機 Session 簽章密鑰；缺少或使用範例值會拒絕啟動。
- `ALLOW_HEADER_AUTH`：可選；僅供 `dev` 使用的 header auth bootstrap，test/prod 應為 `false`
- `ALLOWED_HOSTS`：可選；允許的 Host 清單（逗號分隔）。部署 `api.ascs.sinica.edu.tw` 時建議設為 `api.ascs.sinica.edu.tw,localhost,127.0.0.1`
- `SESSION_MAX_AGE_SECONDS`：可選；session 有效秒數
- `OAUTH_AUTH_URI` / `OAUTH_TOKEN_URI` / `OAUTH_BASIC_URI` / `OAUTH_CLIENT_ID` / `OAUTH_CLIENT_SECRET`：FISA Authorization Code Flow 後端設定，不得放入前端。
- `OAUTH_SCOPE`：FISA scope，預設 `basic`；`OAUTH_TIMEOUT_SECONDS`：外部請求 timeout，預設 `10` 秒。
- FISA callback URI 僅供 `prod` 使用，由 `APP_DOMAIN` 產生，預設路徑為 `/main/auth/callback`，須與 FISA 註冊值一致。
- `FISA_SYSID_IS_DATAHUB_SSO_CONFIRMED`：需求方已確認 FISA 原始 `sysid` 精確對應 DataHub `sso`；部署時須明確設為 `true`，預設 `false` 以 fail-closed。
- `DATAHUB_CLIENT_ID` 預設 `learnpoints`；`DATAHUB_CLIENT_SECRET` 無預設值，部署 `prod/dev/test` 時都必須提供。DataHub Token API 以 GET 請求搭配 JSON body 傳送 `clientId`、`clientSecret`，分別使用這兩項設定，與 FISA SSO 的 `OAUTH_CLIENT_ID`、`OAUTH_CLIENT_SECRET` 完全獨立。缺少必要設定時登入會 fail-closed，不會略過未完訓檢查。
- `DATAHUB_TOKEN_URL` / `DATAHUB_LIST_URL` / `DATAHUB_CLIENT_ID` / `DATAHUB_CLIENT_SECRET`：未完訓查詢需填的四項設定。正式名單 URL 為 `https://datahub.its.sinica.edu.tw/datahubcenter/read/notfinish.json`；名單請求帶 Bearer Token、`Accept: application/json` 與 multipart/form-data 欄位。`DATAHUB_LIST_METHOD` 可留空，預設 `GET`；若名單 API 要求 `POST` 才需填入。`DATAHUB_TIMEOUT_SECONDS` 預設 `3` 秒。設定完成後直接執行 `./scripts/test_datahub_connectivity.sh`（預設直連）；診斷時先輸出遮蔽敏感字元的 Token 回應預覽，再解析 Token，取得名單後先輸出原始內容再檢查 JSON 語法。名單欄位驗證暫緩，JSON 有效時整體狀態為 `PARTIAL`。`APP_ENV=prod` 時，腳本會先核對正式 Token／名單網址，不符即中止並提示修正。可用 `ENV_FILE=/path/to/.env` 指定設定檔。名單原始回應可能含個資，分享前須審查。模式、敏感資訊與正式主機驗收方式見 [Issue #57 DataHub 診斷指引](docs/datahub-connectivity-issue-57.md)。

- `DEV_LOGIN_ACCOUNT` / `DEV_LOGIN_NAME` / `DEV_LOGIN_EMAIL` / `DEV_LOGIN_DEPARTMENT` / `DEV_LOGIN_SYSID`：`APP_ENV=dev/test` 本機登入表單的可編輯預設值；未設定可在表單中輸入
- `DEV_LOGIN_ROLE`：可選，`dev/test` 本機登入表單預選角色（僅允許 `user` 或 `admin`，預設 `user`）
- `SCHEDULER_LOG_ROOT`：可選，排程腳本日誌根目錄（預設 `/home/app/log`，實際會寫入子目錄如 `sync_api_key_usage/`、`sync_expired_api_keys/`、`send_expiration_reminders/`）
- `MAIL_ENABLED`：可選，是否啟用 Email 發送（預設 `false`）
- `MAIL_SERVER` / `MAIL_PORT`：可選，SMTP 主機與連接埠
- `MAIL_USERNAME` / `MAIL_PASSWORD`：可選，SMTP 認證資訊
- `MAIL_FROM_NAME`：可選，寄件者顯示名稱
- 寄件者地址固定為 `noreply@as.edu.tw`，不透過環境變數覆寫
- `MAIL_STARTTLS` / `MAIL_SSL_TLS` / `MAIL_VALIDATE_CERTS`：可選，SMTP 傳輸安全參數

4. 啟動後端（同時提供 API + 前端頁面）
```bash
cd backend
export ENV_FILE=/home/app/config/.env
uv run uvicorn app.main:app --reload
```
若環境沒有 `uv`：
```bash
cd backend
export ENV_FILE=/home/app/config/.env
. .venv/bin/activate
python -m uvicorn app.main:app --reload
```

5. 開啟系統
- 前端頁面：`http://127.0.0.1:8000/main/`
- API 文件：`http://127.0.0.1:8000/main/docs`
- 登入入口：test 使用本機身分 `http://localhost:8000/test/login`；prod 使用 FISA SSO `https://api.ascs.sinica.edu.tw/main/login`

若 server 無法從本機直連，請依 [Ubuntu 部署指南的 SSH 本機轉發快速測試](docs/deploy-ubuntu-nginx.md#81-無法直連-server-時快速測試) 操作。

## 前端更新流程
- 修改前端後重新執行：
```bash
cd frontend
npm run build
```
- 回到瀏覽器重新整理 `http://127.0.0.1:8000/main/` 即可看到更新。

## 開發備註

`prod` 登入使用 FISA SSO，並在建立 session 前查詢 DataHub 未完訓名單。FISA 原始 `sysid` 字串精確比對 DataHub `sso`，保留前導零；資料庫與既有准入仍使用整數 `sysid`。未完訓命中時所有身分拒絕，服務故障 fail-closed。正式啟用須配置已確認的 FISA/DataHub 端點與映射旗標，詳見 `backend/.env.example` 與 `docs/SPEC.md`。

- 後端登入入口：
  - `APP_ENV=prod`：`GET /main/login` 走 FISA；callback 依序執行 DataHub 未完訓及 whitelist/admin/title-code 准入檢查。
- `APP_ENV=test`：`GET /test/login` 開啟本機登入表單；以 `DEV_LOGIN_*` 預填帳號、姓名、Email、單位、SysID 及角色。不呼叫 FISA；每次送出表單都查詢 DataHub 未完訓名單，網路連線失敗或逾時時顯示警示並繼續登入，未完訓命中或其他 DataHub 錯誤時拒絕登入。
- `APP_ENV=dev`：`GET /dev/login` 開啟相同表單，沿用 test 的 DataHub 檢查與警示規則。角色可用單選切換 `user` 或 `admin`。
  - `GET/POST {path_base}/auth/local-login` 僅供 `dev/test` 取得預設值與建立本機 session；`prod` 回 `404`。
- 前端公開拒絕頁：各環境的 `{path_base}/login-denied` 為不符登入資格時的公開頁，不需 session 即可顯示。
- 前端公開錯誤頁：各環境的 `{path_base}/login-error` 用於登入流程非預期失敗，顯示失敗路由、簡短原因與 `request_id`。
- 前端啟動時會呼叫 `GET {path_base}/api/v1/users/me` 取得目前 session 使用者資訊與 `csrf_token`。
- `POST/PATCH` API 會以 `X-CSRF-Token` 搭配 session 驗證；正式環境不得以前端自送 header 當作正式認證來源。
- 若在 `dev` 啟用 `ALLOW_HEADER_AUTH=true`，前端可用開發身分 bootstrap session（需包含 `account`、`name`、`email`、`department`、`sysid`、`role`）：
  - `window.__AS_AUTH_CONTEXT__ = { ... }`，或
  - `sessionStorage["as-api-console-auth-context"] = JSON.stringify({ ... })`
- Vite dev server 會依 `APP_ENV` 將 `{path_base}/api` 與登入相關路徑 proxy 到 `http://127.0.0.1:8000`（若需 `npm run dev` 分離開發可直接使用）。
- 前端預設使用 real API（HTTP provider）；建議搭配本機 DB seed 資料進行整合開發。

## 測試資料生成（本機 DB）
1. 一鍵初始化本機開發 DB（migration + seed）：
```bash
cd backend
uv run python scripts/setup_dev_db.py
```
若環境沒有 `uv`：
```bash
. .venv/bin/activate
python scripts/setup_dev_db.py
```
2. 只重建小型測試資料集（預設會先清除既有 seed 範圍再重建）：
```bash
uv run python scripts/seed_test_data.py
```
若環境沒有 `uv`：
```bash
. .venv/bin/activate
python scripts/seed_test_data.py
```
3. 保留既有 seed 資料並追加：
```bash
uv run python scripts/seed_test_data.py --no-reset
```
若環境沒有 `uv`：
```bash
. .venv/bin/activate
python scripts/seed_test_data.py --no-reset
```
- 成功輸出範例：
```text
Seed completed: admins=2, whitelists=8, applications=20, api_keys=20, reset=True
```
- `reset=True` 代表本次先清除既有 seed 範圍再重建；`reset=False` 代表追加模式（`--no-reset`）。
- 詳細驗證與常見錯誤處理請見 `docs/runbook-db.md` 的「測試資料（seed）操作」章節。

## API Key Expired 回填排程
- 狀態策略採混合模式：
  - API 查詢端以 effective status 即時計算（`active` 且 `expires_at` 已過，對外視為 `expired`）。
  - 背景排程將符合條件資料回填落地為 `expired`（條件：`api_keys.status=active` 且 `expires_at` 已過，不要求 application 狀態），提升資料一致性與查詢效率。
- 內建腳本：
```bash
cd backend
ENV_FILE=/home/app/config/.env ./scripts/run_expire_sync.sh
```
- 參數範例：
```bash
cd backend
ENV_FILE=/home/app/config/.env ./scripts/run_expire_sync.sh --batch-size 2000
ENV_FILE=/home/app/config/.env ./scripts/run_expire_sync.sh --dry-run
```
- 執行日誌：
  - 會寫入專案根目錄 `log/sync_expired_api_keys/`。
  - 依 `Asia/Taipei` 日期切日，每日一檔：`YYYY-MM-DD.log`。
  - 會保留既有終端輸出，並同步寫入檔案。
- 預設建議頻率：每日 `00:10`。
- 正式部署排程設定請見 `docs/deploy-ubuntu-nginx.md`（systemd timer 與 cron 兩種方案）。
- 部署端排程指令與驗證步驟以 `docs/deploy-ubuntu-nginx.md` 第 16 節為準。

## API Key Usage 同步排程
- 目的：每 `5` 分鐘同步 `active` keys 的 current-cycle summary 與最近 `30` 天 usage history，寫回本地最新快取與每日歷史表 `api_key_usage_snapshots`。
- summary 來源：provider `/spend/keys`，提供 `spend`、`budget_duration`、`budget_reset_at`、`updated_at` 等 current-cycle metadata。
- history 來源：provider `/spend/logs/v2`，提供逐筆 usage logs，作為 `prompt_tokens`、`completion_tokens`、`total_tokens` 與 daily bucket 歷史來源。
- 歷史模型：`api_key_usage_snapshots` 現在同時承擔 `/usage` 與 `GET /main/api/v1/api-keys/usage-series` 的 daily usage history；既有 `api_keys.usage_*` 欄位則保留作為 `My API Keys` 的最新快取鏡像。
- 聚合規則：只累計 `status=success` 的 logs；`failure` logs 不納入 `usage_summary.spend`，也不納入 `prompt_tokens`、`completion_tokens`、`total_tokens` 歷史快照。
- current-cycle summary 規則：
  - `budget_reset_at` 直接表示 provider 回傳的下一次重置時間，不做本地推算
  - 列表 `usage_summary` 顯示時，後端需先依 `budget_reset_at` + 目前生效的 `budget_duration` 推回 current-cycle window
  - `spend` 與 token totals 都需只加總本地 daily buckets 中符合 current-cycle window 的資料，不得直接把舊 `api_keys.usage_*` mirror 視為最終 truth source
  - usage sync 腳本覆寫 current-cycle token cache 時，也需使用本地 `limit_strategy_config.budget_duration`，provider `/spend/keys.budget_duration` 僅作為同步一致性觀測用途
- 同步視窗：每次同步重抓最近 `30` 天資料，按 `Asia/Taipei` 日曆日聚合成 daily bucket。
- 分頁完整性：provider `/spend/logs/v2` 回傳的 `total`、`page`、`page_size`、`total_pages` 會一併檢查；若 metadata 與 request 或實際 records 明顯不一致，該 key 本次同步會被跳過，既有快取與歷史不覆蓋。
- 覆寫規則：同一日 bucket 會以 upsert 方式覆寫更新，不會重複累加出多筆同日資料。
- 內建腳本：
```bash
cd backend
ENV_FILE=/home/app/config/.env ./scripts/run_usage_sync.sh
```
- 前置條件：部署或升版後需先完成 `cd backend && uv run alembic upgrade head`；若 `api_key_usage_snapshots` 尚未套用 daily bucket schema（`0044_usage_daily_buckets`），腳本會明確失敗並提示先補 migration。
- 參數範例：
```bash
cd backend
ENV_FILE=/home/app/config/.env ./scripts/run_usage_sync.sh --batch-size 200
ENV_FILE=/home/app/config/.env ./scripts/run_usage_sync.sh --dry-run
```
- 執行日誌：
  - 會寫入專案根目錄 `log/sync_api_key_usage/`。
  - 依 `Asia/Taipei` 日期切日，每日一檔：`YYYY-MM-DD.log`。
- 容錯：
  - `/spend/keys` 失敗時，仍會繼續執行 `/spend/logs/v2` history sync
  - `/spend/logs/v2` 失敗時，不會回滾已成功同步的 summary mirror
  - 日誌會區分 summary 與 history 階段錯誤
  - 管理端更新全域金鑰條件設定後，系統會立即回讀 provider `/spend/keys` 驗證目前 active keys 的 `budget_duration` 是否已一致；若更新失敗或驗證不一致，該次設定更新會直接失敗
- 預設建議頻率：每 `5` 分鐘一次。
- 部署端排程指令與驗證步驟以 `docs/deploy-ubuntu-nginx.md` 對應 usage sync 章節為準。

## API Key 多段式到期提醒排程
- 目的：針對即將於 `30`、`14`、`7`、`3`、`1` 天後到期的 `active` API Key 寄送提醒信給申請者本人，提醒正確剩餘天數、到期時間與可展延。
- 提醒用途：提醒信僅供通知，不作為 `extend` eligibility 的判定依據；`extend` 是否允許仍以 key 當下有效狀態判定，僅 `active` 可展延。
- 判定口徑：以 UTC 日期窗口判定；當 `expires_at` 落在 `now(UTC)+N days` 的當日區間時，觸發對應 `N` 天提醒。
- 信件顯示：提醒信內的到期時間顯示為 `Asia/Taipei`；排程判定與資料儲存仍維持 UTC。
- 去重規則：同一把 key 在同一輪 `expires_at`、同一提醒時段最多成功寄送一次；不同提醒時段可並存。
- 週期規則：同一把 key 若 extend 後 `expires_at` 改變，新的到期日會重新啟動完整提醒週期。
- 單一入口：維持使用同一支 `run_expiration_reminder.sh`，單次執行會一併處理 `30|14|7|3|1` 全部提醒時段。
- 內建腳本：
```bash
cd backend
ENV_FILE=/home/app/config/.env ./scripts/run_expiration_reminder.sh
```
- 參數範例：
```bash
cd backend
ENV_FILE=/home/app/config/.env ./scripts/run_expiration_reminder.sh --batch-size 2000
ENV_FILE=/home/app/config/.env ./scripts/run_expiration_reminder.sh --dry-run
```
- 執行日誌：
  - 會寫入專案根目錄 `log/send_expiration_reminders/`。
  - 依 `Asia/Taipei` 日期切日，每日一檔：`YYYY-MM-DD.log`。
- `--dry-run` 會檢查是否命中任一 `30|14|7|3|1` 提醒時段，不會實際寄信。
- 預設建議頻率：每日 `08:30`、`12:30`、`16:30`。

## 單位主檔同步排程
- 單位主檔同步來源為 `Persnl.getInstitutes`，使用背景排程執行差異同步（新增/更新/停用）。
- 內建腳本：
```bash
cd backend
ENV_FILE=/home/app/config/.env python scripts/sync_institutes.py
```
- dry-run 驗證：
```bash
cd backend
ENV_FILE=/home/app/config/.env python scripts/sync_institutes.py --dry-run
```
- 預設建議頻率：每日 `00:20`（與 expired 回填 `00:10` 錯峰）。
- 前置條件：需先設定 `PERSNL_SOAP_*`；未設定時 `sync_institutes.py` 會以 `persnl soap is not configured` 失敗退出。
- 正式部署排程設定請見 `docs/deploy-ubuntu-nginx.md`（systemd timer 與 cron 兩種方案）。
- 部署端排程指令與驗證步驟以 `docs/deploy-ubuntu-nginx.md` 第 17 節為準。

## Persnl 連線測試（正式環境）
- 目的：快速驗證正式環境是否可連線並查詢 Persnl SOAP（登入、存在/不存在人員、單位清單）。
- 必要環境變數：`PERSNL_SOAP_URL`、`PERSNL_SOAP_USER`、`PERSNL_SOAP_PASSWORD`（可選：`PERSNL_SOAP_TIMEOUT_SECONDS`）。
- 腳本會自動依序嘗試載入：`ENV_FILE`（若已設定且存在）→ `/home/app/config/.env` → `backend/.env`。
- Python 執行器優先順序：`backend/.venv/bin/python` → `uv run python` → `python3`。
- 根目錄直接執行：
```bash
./scripts/test_persnl_connectivity.sh
```
- 回傳碼：`0` 代表全部檢查通過；非 `0` 代表至少一項失敗。

## 測試
Backend：
```bash
cd backend
uv run pytest
```
若要跑平行測試：
```bash
cd backend
uv run pytest -n auto
```
前提：已安裝 `pytest-xdist`，且 `TEST_DATABASE_URL` / `TEST_DB_*` 對應帳號具備 worker DB 建立權限。
若環境沒有 `uv`：
```bash
cd backend
. .venv/bin/activate
python -m pytest
```

Frontend：
```bash
cd frontend
npm run test
```

Security validation：
- CI `security-scan` workflow now includes:
  - baseline scanners: `Bandit`, `pip-audit`, `npm audit`, `gitleaks`, `Trivy`
  - extended SAST: `Semgrep`
  - API dynamic validation: `Schemathesis` + custom API DAST smoke
- Any automated PR merge flow must wait for reported PR checks to finish and pass before merging; the duplicate `push` run on `main` is not a reason to skip a still-running `pull_request` check.
- Test-only session bootstrap endpoint `POST /main/test/session-login` is available only when `APP_ENV=test`; it is intended for CI / automated API security validation, not for production use.

## 規格文件
- 產品與功能規格：`docs/SPEC.md`
- DB 操作與 migration runbook：`docs/runbook-db.md`
  - `alembic current` 的 head 判讀請以 runbook 內「最新 head revision」為準，不使用固定舊 revision 範例
- Mail 設定與測試速查（SMTP 驗證與到期提醒信）：`docs/mail.md`
- Ubuntu + Nginx 部署指南：`docs/deploy-ubuntu-nginx.md`
- 一鍵部署腳本（預設來源 `/root/AS-API-Console`，可用 `--source-dir` 覆蓋；此路徑為 root 下 `git clone` 來源目錄；搬遷到 `/home/app/AS-API-Console`（可用 `--app-dir` 覆蓋）；若目標已存在會先備份到 `APP_DIR` 父目錄下的 `AS-API-Console_YYYYMMDD_HHMMSS.tar.gz`（每次部署會帶時間戳產生新備份）；完成安裝與設定後才清理 clone 來源目錄；安裝 backend 套件 + frontend `npm install`/`npm run build` + migration + crontab 補齊；`ENV_FILE` 可用 `--env-file` 指定，預設 `/home/app/config/.env`，缺檔時 fallback 到 `backend/.env`）：`scripts/deploy_full.sh`
