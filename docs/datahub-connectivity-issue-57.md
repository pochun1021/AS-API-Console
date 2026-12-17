# Issue #57：DataHub 連線診斷與正式主機交接

## 診斷契約

執行入口為專案根目錄的 `./scripts/test_datahub_connectivity.sh`。它使用 Backend 的設定檔載入順序（`ENV_FILE`、`/home/app/config/.env`、`backend/.env`），但 HTTP 診斷使用 curl。正式 Backend 使用 httpx 且會繼承環境 Proxy 設定；腳本 Direct Mode 通過不能推論 Backend 的網路路徑也通過。

必備工具：Bash、Python 3.12 與 Backend 已安裝的依賴、curl。DNS/TCP 由 Python 標準函式庫檢查，不需要 `dig` 或 `nc`。無需 `jq`。需要 `DATAHUB_TOKEN_URL`、`DATAHUB_LIST_URL`、`DATAHUB_CLIENT_ID`（預設 `learnpoints`）、`DATAHUB_CLIENT_SECRET`；`DATAHUB_LIST_METHOD` 僅允許 GET/POST，預設 GET。Token 是 JSON POST，名單帶 Bearer Token 與表單欄位 `systemName=opendatacenter`、`user=<client id>`、`action=GET`、`object=/read/sinicacal.json`。正式機診斷使用的 Token URL 為 `https://datahub.its.sinica.edu.tw/datahubcenter/accesstoken`，名單 URL 為 `https://datahub.its.sinica.edu.tw/datahubcenter/read/sinicacal.json`。

| 模式 | 指令參數 | 傳送憑證 | 取得原始名單的條件 |
| --- | --- | --- | --- |
| Direct | 無參數或 `--direct` | 僅直連 | C01–C06 PASS；C06 僅檢查 JSON 語法 |
| Default | `--default` | 經環境預設路徑，可能經 Proxy | C01、C03–C06 PASS；C02 為目標直連診斷，C06 僅檢查 JSON 語法 |
| Compare | `--compare` | 完整 Direct；Default 僅無憑證 GET 探測 | Direct C01–C06 與 Default C03 PASS；C06 僅檢查 JSON 語法 |

取得原始名單後，先印出內容，再於 C06 檢查 JSON 語法。語法有效時，因尚未檢查名單陣列與欄位，整體為 `PARTIAL` 且 shell exit code 為 `1`；語法無效時為 `FAIL`。兩者都不能當作名單契約通過。Compare Mode 若 Direct 取得原始名單、Default 失敗，整體為 FAIL，保留各模式結果。Default Mode 會讓正式憑證及 Token 經過目前環境選用的 Proxy；只有在系統管理者確認 Proxy 信任與允許傳送憑證後才使用。

腳本不更改環境或全域 Proxy。`APP_ENV=prod` 時，C01 在任何網路請求前精確比對上述兩個 URL；不符則回報 `UNEXPECTED_URL` 與正確網址，中止測試並提示修正設定檔，適用於 Direct、Default、Compare 模式。C01 也檢查工具與設定並顯示哪些 Proxy 變數存在（不顯示值）；C02 解析目標 DNS 並做直連 TCP；C03 以 JSON POST 呼叫 Token API 並檢查 TLS/HTTP，先印出最多 4096 位元組、遮蔽敏感字元的回應預覽；C04 才檢查原始回應的 JSON、`errMsg` 及非空 `accessToken`，解析失敗另列位元組數與錯誤位置；C05 帶 Bearer Token 呼叫設定的名單 API 並先輸出原始回應；C06 再檢查名單是否為有效 JSON，暫不驗證陣列與欄位。`--compare` 的 Default 部分僅做無憑證 GET 探測，不代表 Token API 驗證。前置失敗時相依階段 SKIP。curl 輸出的 `dns_at_s`、`tcp_at_s`、`tls_at_s`、`first_byte_at_s` 是請求起點至該事件的累積秒數，不是各階段個別耗時。無充分證據的逾時列為 `TIMEOUT_UNDETERMINED`。所有模式均保持 TLS 憑證驗證。

失敗列會指出固定錯誤分類與檢查提示；缺少設定時列出環境變數名稱。例如 `C01 FAIL MISSING_CONFIGURATION missing=DATAHUB_CLIENT_SECRET` 表示應檢查指定設定檔中的該欄位。名單 API 的原始回應（包含 GET 取得的檔案內容）預設會印出，以供人工診斷；此輸出可能包含個資，僅供執行者在安全環境檢視，分享前須移除敏感資料。Token API 僅顯示遮蔽敏感字元的回應預覽，不顯示原始 Token 或憑證；C04 若解析失敗，另顯示回應位元組數與解析錯誤位置，名單請求仍會 SKIP。

## 正式主機指令（Phase B，待人工審查後執行）

```bash
cd /home/app/AS-API-Console
sudo -u asapic -H bash -lc 'cd /home/app/AS-API-Console && ENV_FILE=/home/app/config/.env ./scripts/test_datahub_connectivity.sh --compare --connect-timeout 3 --total-timeout 10'
```

如只驗證直連，改用 `--direct`；確認 Proxy 可承載憑證後才用 `--default`。腳本不接受命令列 Secret，憑證只從設定檔讀取。不要開啟 `set -x`、curl verbose、`--insecure`，也不要貼出設定檔或完整 HTTP 回應。因名單欄位尚未驗證，JSON 語法通過時 `OVERALL PARTIAL` 的 shell exit code 仍為 `1`；須依 `PARTIAL` 或 `FAIL` 與 C01–C06 的分類判讀，不能把 `PARTIAL` 當成驗收通過。正式 API 認證失敗須分清 401/403、`errMsg`、無效 Token 與網路錯誤。

安全收集診斷紀錄（由執行者保存並審查分享範圍）：

```bash
umask 077
log_file="$(mktemp /tmp/datahub-check.XXXXXX)"
ENV_FILE=/home/app/config/.env ./scripts/test_datahub_connectivity.sh --compare >"$log_file" 2>&1
check_exit=$?
printf 'exit=%s log=%s\n' "$check_exit" "$log_file"
```

腳本輸出固定分類、目標 Host/Port/路徑、IP、HTTP/curl 狀態、累積時間、遮蔽後的 Token 回應預覽及名單 API 原始回應；名單筆數未驗證，不會列出。名單原始回應可能含個資；分享前須人工檢視並移除敏感資料，且避免本機設定的 Host/路徑洩漏內部拓樸。紀錄由系統管理者依其保存政策安全刪除。

若 Backend 實際在 Docker 中，先確認容器名稱、工作目錄與設定檔掛載，再由相同容器及相同執行使用者測試；Host 通過不能代替容器結果：

```bash
docker ps --format '{{.Names}}'
docker exec <backend-container> sh -lc 'pwd; command -v curl; command -v python3'
docker exec <backend-container> sh -lc 'cd /home/app/AS-API-Console && ENV_FILE=/home/app/config/.env ./scripts/test_datahub_connectivity.sh --compare'
```

容器路徑若與範例不同，使用實際掛載路徑。不要使用 `docker inspect`、`env` 或 `set -x` 印出 Secret；腳本 C01 已列出 Proxy 變數名稱。

## 正式主機驗收 Checklist

- [ ] B01：確認執行使用者、設定檔、curl/Python 版本及必要憑證存在。
- [ ] B02：核對 DNS 解析 IP 與實際連線 IP，確認是否為預期 DataHub 位址。
- [ ] B03：C02/C03 取得 TCP、TLS、HTTP 證據；HTTP 的 JWT/OPA 回應不當成 Timeout。
- [ ] B04：Compare Mode 保留 Direct/Default 各自結果；若差異存在，記錄 Proxy 變數名稱及網路路徑。
- [ ] B05：C04 Token API 以正式設定成功取 Token；不分享 Token。
- [ ] B06：C05 正式未完訓名單端點成功；不分享名單。
- [ ] B07：C06 JSON 語法通過；名單陣列與欄位驗證暫緩，需另行確認資料契約後才能完成正式驗收。
- [ ] B08：分享前檢查紀錄沒有 Secret、Token、Authorization 或個資。
- [ ] B09：核對每階段狀態、HTTP/curl exit code、整體結論與 shell exit code。
- [ ] 若 Backend 在容器中，重做同等檢查並比較 Host/容器 DNS、Proxy 變數及路徑。

本文件沒有宣稱正式主機連線、Proxy、Token 或名單驗收通過；正式 Backend 若仍 Timeout，需另行檢查 httpx 的環境 Proxy 使用情況及部署 `NO_PROXY`，本輪不改登入程式。
