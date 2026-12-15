# Contract: server API của Automation

**Đặc tả**: [spec.md](../spec.md) · **Research**: R2–R14 · **Data model**: [data-model.md](../data-model.md)

## Luật chung

- Cửa cho người dùng nằm dưới `/v1`, xác thực bằng JWT như mọi cửa, rồi `require_member`.
  - Không phải thành viên, hay không *xem được* automation (FR-060a) → **404**.
  - Xem được mà không *quản* được → **403** `automation_manage_required`.
- Lỗi trả `{detail, code, params}` như hôm nay (`presentation/errors.py`); mã mới ghi ở cuối file.
- Cửa webhook và API chạy **không** dùng JWT; bí mật nằm ở URL hay header (R7). Mọi trường hợp *không nhận ra* đều 404.
- Trường bí mật (`webhook_url`, `api_key`, `signing_secret`) **không bao giờ** có trong danh sách hay chi tiết. Chúng chỉ có ở
  cửa `…/secrets/{loại}`, cho người quản; danh sách và chi tiết chỉ có `has_webhook`, `webhook_hint` (4 ký tự cuối), v.v.

## Cửa cho người dùng

| Phương thức + đường dẫn | Ai | Làm gì | Đặc tả |
|---|---|---|---|
| `GET /v1/workspaces/{ws}/automations` | thành viên | danh sách xem được: `id, name, kind, trigger_mode, status, visibility, created_by, can_manage, last_run{status, finished_at, excerpt}, next_run_at` | FR-001 |
| `POST /v1/workspaces/{ws}/automations` | thành viên | tạo; thân theo dạng: Basic `{name, kind:"basic", place_id, skill_ids, options, prompt, trigger_mode, cron?, timezone}`; Workflow `{name, kind:"workflow", trigger_mode, cron?, timezone}` (đồ thị trống, `paused` mã `not_enabled_yet`) | FR-002, FR-005, FR-010–FR-012 |
| `GET /v1/automations/{id}` | xem được | chi tiết: cấu hình (Basic: chỗ đặt, skill, prompt; Workflow: `draft_graph`, `live_graph`, `graph_version`, `draft_errors[]`), lịch, bộ lọc event, trạng thái, mức hiển thị, `config_warnings[]`, `can_manage` | FR-060a |
| `PATCH /v1/automations/{id}` | quản | sửa tên, prompt, chỗ đặt, skill, model, lịch, múi giờ, chế độ kích hoạt, bộ lọc, mức hiển thị (**chỉ người tạo** đổi được `visibility`) | FR-003, FR-060a |
| `PUT /v1/automations/{id}/graph` | quản | lưu `draft_graph`; luôn 200, trả `errors[]` theo [workflow-blocks.md](workflow-blocks.md) | FR-036 |
| `POST /v1/automations/{id}/enable` | quản | Workflow: kiểm `draft_graph`, thay `live_graph`, kiểm chỗ đặt của khối Agent đổi so với bản trước; mọi loại: `paused → active`. Lỗi kiểm → 422 `workflow_invalid` kèm `errors[]` | FR-005, FR-036 |
| `POST /v1/automations/{id}/pause` | quản | `active → paused`; huỷ các lượt `queued` với mã `automation_paused`, lượt `running` chạy tới hết | US5, FR-005a |
| `POST /v1/automations/{id}/archive` | quản | lưu trữ (R14) | FR-064 |
| `POST /v1/automations/{id}/take-over` | owner | nhận lại automation của người đã rời: đổi nonce webhook và khoá API, giữ `paused` (R14) | FR-062 |
| `POST /v1/workspaces/{ws}/automations/schedule-preview` | thành viên | `{cron, timezone}` → `{next: [5 thời điểm ISO]}` hay 422 `cron_invalid` / `timezone_unknown` | FR-040 |
| `POST /v1/automations/{id}/runs` | quản | chạy thử `{input_text?}` → `automation_run` (có thể `queued`); 409 `automation_paused` khi tạm dừng | FR-004 |
| `GET /v1/automations/{id}/runs?before=&limit=` | xem được | lịch sử, mới trước | FR-070 |
| `GET /v1/automation-runs/{run_id}` | xem được | chi tiết: nguồn, dữ liệu kích hoạt, trạng thái, lý do, `output_text`, `files[]`, `agent_run_ids[]` (Basic), `blocks[]` (Workflow: `block_key, iteration, status, input, output, run_id, reason`) | FR-071 |
| `POST /v1/automation-runs/{run_id}/cancel` | quản | huỷ lượt `queued` / `running` (R5); không sinh thư | FR-073 |
| `GET /v1/automation-runs/{run_id}/files/{file_id}/content` | xem được | tải tệp, `application/octet-stream`, đính kèm | FR-015 |
| `GET /v1/automations/{id}/deliveries?before=&limit=` | xem được | lượt nhận webhook: `received_at, event, action, signature, response_status, http_status, reason, automation_run_id` | FR-056 |
| `GET /v1/automation-deliveries/{id}` | xem được | thêm `payload`, `headers` | FR-056 |
| `POST /v1/automation-deliveries/{id}/replay` | quản | phát lại; 409 `delivery_not_replayable` khi sai chữ ký hay chưa xử lý xong | FR-056 |
| `GET /v1/automations/{id}/secrets/{webhook\|api_key\|signing}` | quản | giá trị đầy đủ để chép (R7) | FR-050, FR-042 |
| `POST /v1/automations/{id}/secrets/{webhook\|api_key\|signing}/rotate` | quản | nonce mới; giá trị cũ thôi khớp ngay | SC-005 |
| `PUT /v1/automations/{id}/signing` | quản | `{enabled}` bật tắt signing secret | FR-054 |
| `PUT /v1/automations/{id}/api` | quản | `{enabled}` bật tắt API chạy (Workflow) | FR-042 |
| `GET /v1/machines/{machine_id}/automations` | chủ máy | automation có chỗ đặt trên máy này (Basic hay khối Agent): `name, created_by` | FR-011 |

Các cửa log có sẵn `GET /v1/runs/{run_id}`, `/events`, `/stream` mở thêm cho `runs` của automation: `own_run` kiểm *xem được*
automation khi `runs.automation_run_id` có giá trị (R13).

## Sự kiện đẩy (SSE)

| Topic | Loại | Dữ liệu | Ai nghe |
|---|---|---|---|
| `ws:{ws}` (luồng workspace có sẵn) | `automation.changed` | `{automation_id}` | danh sách; trang tự lọc theo quyền khi đọc lại |
| `automation:{id}` — `GET /v1/automations/{id}/events` | `automation.run_changed` | `{automation_run_id, status}` | chi tiết |
| | `automation.block_changed` | `{automation_run_id, block_key, iteration, status}` | canvas |
| | `automation.delivery_received` | `{delivery_id}` | tab lượt nhận |
| | `automation.access_revoked` | `{}` | luồng của người không quản tự đóng (R13) |
| `patron:{user}` (có sẵn) | `inbox.item_added` | như hôm nay | Hộp thư |

Sự kiện chỉ mang mã; trang đọc lại dữ liệu qua REST (cách làm hiện có, Hiến pháp IV).

## Webhook

`POST /v1/hooks/automations/{token}` — không xác thực JWT. Header đọc: `Content-Type`, `Idempotency-Key`, `X-GitHub-Event`,
`X-GitHub-Delivery`, `X-Hub-Signature-256`, `X-Gitlab-Event`, `X-Event-Type`.

| HTTP | Thân | Khi nào |
|---|---|---|
| 200 | `{"status":"accepted","delivery_id","run_id","run_status":"running"\|"queued"}` | tạo lượt chạy |
| 200 | `{"status":"skipped","delivery_id","run_id","reason_code"}` | `runtime_offline`, `runtime_gone`, `queue_full` |
| 200 | `{"status":"ignored","delivery_id","reason_code"}` | `automation_paused`, `event_filtered` |
| 200 | `{"status":"duplicate","delivery_id","duplicate_of"}` | trùng khoá |
| 400 | `{"code":"payload_invalid"}` | thân rỗng, không phải JSON, không phải object hay mảng |
| 401 | `{"status":"rejected","code":"signature_invalid"}` | thiếu hay sai chữ ký |
| 404 | `{"code":"not_found"}` | token sai, đã đổi, không phải chế độ webhook, đã lưu trữ |
| 413 | `{"code":"payload_too_large"}` | >256 KiB |
| 429 | `{"code":"rate_limited"}` + `Retry-After` | >60 yêu cầu một phút |

Suy event (FR-055): `body.event` (chuỗi) → `github.<X-GitHub-Event>.<body.action>` → `gitlab.<X-Gitlab-Event>` →
`X-Event-Type` → `body.type` / `body.action` → `webhook.received`.

## API chạy Workflow

`POST /v1/flows/{automation_id}/run` — header `x-api-key: armk_…`; thân `{"input_value": "…"}` (≤64 KiB).

| Accept | HTTP | Thân |
|---|---|---|
| `text/plain` | 200 | chữ đầu ra, nguyên vẹn |
| `text/plain` | 502 | mã lý do (`failed:<code>` / `skipped:<code>`) |
| `text/plain` | 202 | mã lượt chạy (chờ quá 300 giây) |
| mặc định (`application/json`) | 200 / 502 / 202 | `{"run_id","status","output_text","reason_code","reason_params"}` |
| — | 404 | khoá sai, API tắt, không phải Workflow, đã lưu trữ |
| — | 409 | `automation_paused` |
| — | 429 | quá 60 lời gọi một phút |

`GET /v1/flows/{automation_id}/runs/{run_id}` — cùng khoá; cùng hình dạng, không chờ.

## Gọi ngược của agent

`POST /agent/automation-run/files` — token lượt chạy (như mọi cửa `/agent/*`); chỉ hợp lệ với `runs` của automation Basic
(lượt chạy khác → 404 `run_not_found`).

Thân `{name, content? | content_b64?, content_sha256?}`; trả `{file_id, name, byte_size, duplicate: bool}`.
Lỗi: 413 `file_too_large` (>25 MiB), 409 `too_many_files` (>10), 422 `checksum_mismatch`, 409 `automation_run_closed`.

Daemon: `GrantedRunOut` thêm `tool_groups: list[str]`; `["automation"]` cho Basic. Tool `automation publish` thuộc
`GroupAutomation` gọi cửa này.

## Mã mới (`shared/errors.py`, tiếng Anh; giao diện dịch qua i18n)

Lỗi cửa: `automation_manage_required`, `automation_paused`, `workflow_invalid`, `cron_invalid`, `timezone_unknown`,
`delivery_not_replayable`, `payload_invalid`, `payload_too_large`, `signature_invalid`, `rate_limited`, `file_too_large`,
`too_many_files`, `checksum_mismatch`, `automation_run_closed`.

Lý do lượt chạy (`reason_code`): `runtime_offline`, `runtime_gone`, `previous_still_running`, `queue_full`, `schedule_missed`,
`automation_run_timeout`, `no_output_reached`, `block_failed`, `agent_run_failed`, `regex_timeout`, `input_too_large`,
`structured_output_invalid` (FR-039, `params.field` / `params.detail`),
`loop_truncated` (cảnh báo, không hỏng), `cancelled_by_user`, `automation_paused`, `creator_left`, `archived`.

Lý do tạm dừng: `not_enabled_yet`, `creator_left`, `failing_too_often`.

Cảnh báo cấu hình (`config_warnings`): `skill_removed` kèm `name` và `block` (khối Agent, Workflow).
