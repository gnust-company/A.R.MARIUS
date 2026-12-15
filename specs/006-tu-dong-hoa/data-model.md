# Data model: Automation

**Đặc tả**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md) · **Research**: [research.md](research.md)

Năm bảng mới, ba bảng sửa, **một** migration (`<rev>_spec006_automations.py`, `down_revision = "c7d2e9a4b1f6"`). Migration chỉ
**thêm**, không xoá hay đổi nghĩa cột nào đang có, nên dữ liệu cũ không cần chuyển.

Quy ước theo code hôm nay: khoá chính UUID; cột người dùng là UUID có FK tới `users` (như `workspace_members`); thời gian là
`timestamptz` UTC; chữ hệ thống lưu **mã + tham số** (`reason_code`, `reason_params` JSON), không lưu câu (Hiến pháp VII).

---

## Bảng mới

### `automations`

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `id` | UUID PK | |
| `workspace_id` | UUID FK `workspaces` NOT NULL | mọi truy vấn lọc theo cột này (Hiến pháp I) |
| `kind` | text NOT NULL, CHECK `basic` \| `workflow` | không đổi sau khi tạo (FR-002) |
| `name` | text NOT NULL, 1–120 ký tự | |
| `created_by_user_id` | UUID FK `users` NOT NULL | *người tạo*; đổi khi owner nhận lại (FR-062) |
| `status` | text NOT NULL, CHECK `active` \| `paused` \| `archived` | Basic tạo ra `active`; Workflow tạo ra `paused` (FR-005) |
| `status_reason_code` | text NULL | `not_enabled_yet` (Workflow chưa bật lần nào), `creator_left`, `failing_too_often`, hay trống khi người tạm dừng tay |
| `visibility` | text NOT NULL, CHECK `private` \| `workspace` | mặc định `private` (FR-060a) |
| `trigger_mode` | text NOT NULL, CHECK `schedule` \| `webhook` | FR-003 |
| `cron` | text NULL | 5 trường; bắt buộc khi `trigger_mode = schedule` |
| `timezone` | text NOT NULL | tên IANA, mặc định `Asia/Ho_Chi_Minh` |
| `next_run_at` | timestamptz NULL | chỉ có khi `active` + `schedule`; index `(status, trigger_mode, next_run_at)` |
| `prompt` | text NULL | Basic; chữ người viết, giữ nguyên (FR-013) |
| `place_id` | UUID NULL, index | Basic; chỗ đặt các lượt chạy gửi tới (FR-011, R1). Mã trơn, **không** khoá ngoại: chỗ đặt mất theo máy, automation vẫn còn |
| `skill_ids` | JSON NOT NULL default `[]` | Basic; skill của workspace mỗi lượt chạy được giao (FR-012) |
| `place_options` | JSON NOT NULL default `{}` | Basic; thứ chỗ đặt cho chọn, ví dụ model |
| `draft_graph` | JSON NULL | Workflow; bản nháp, lưu mọi lúc |
| `live_graph` | JSON NULL | Workflow; bản đã qua kiểm FR-036 |
| `graph_version` | int NOT NULL default 0 | tăng mỗi lần thay `live_graph` |
| `webhook_nonce` | text NULL | R7; đổi URL = nonce mới |
| `webhook_token_hash` | text NULL, UNIQUE | `sha256` của token dẫn xuất, để tra |
| `signing_nonce` | text NULL | có giá trị = bật signing secret (FR-054) |
| `event_filters` | JSON NOT NULL default `[]` | `[{"event": "pull_request", "actions": ["opened", "synchronize"]}]` (FR-055) |
| `config_warnings` | JSON NOT NULL default `[]` | `[{"code": "skill_removed", "params": {"name": "…", "block": "…"}}]`: mã kèm tham số (Hiến pháp VII); xoá khi người quản lưu lại cấu hình (Edge Cases, R14) |
| `api_enabled` | bool NOT NULL default false | Workflow (FR-042) |
| `api_nonce` | text NULL | |
| `api_key_hash` | text NULL, UNIQUE | |
| `created_at`, `updated_at`, `archived_at` | timestamptz | |

Ràng buộc kiểm:
- `kind = basic` ⇒ `draft_graph`, `live_graph` trống; `api_enabled = false`; `place_id` có giá trị.
- `kind = workflow` ⇒ `prompt`, `place_id` trống (chỗ đặt nằm trong từng khối Agent).
- Automation không phải agent: không có dòng `mariuses` nào gắn với nó (R1).
- `trigger_mode = schedule` ⇒ `cron` có giá trị.

**Chuyển trạng thái**:

```text
       tạo Basic
             │
             ▼
   ┌──── active ◄──── bật lại (người quản) ────┐
   │        │                                   │
   │        ├─ tạm dừng tay ──────────────► paused
   │        ├─ creator_left (R14) ─────────► paused
   │        └─ failing_too_often (R14) ────► paused
   │
   └─ lưu trữ (từ active hay paused) ──► archived   (không quay lại)
```

Workflow tạo ra ở `paused`, mã `not_enabled_yet`; chỉ nút Bật (qua kiểm FR-036, có `live_graph`) đưa nó sang `active`.
Tạm dừng, tay hay `failing_too_often`, huỷ các lượt `queued` với mã `automation_paused`, để lượt `running` chạy tới hết
(FR-005a); `creator_left` và lưu trữ huỷ cả lượt `running`.

### `automation_runs`

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `id` | UUID PK | |
| `automation_id` | UUID FK NOT NULL | index `(automation_id, created_at desc)` |
| `workspace_id` | UUID NOT NULL | |
| `source` | text NOT NULL, CHECK `schedule` \| `webhook` \| `manual` \| `replay` \| `api` | FR-070 |
| `started_by_user_id` | UUID FK NULL | chạy tay, phát lại |
| `delivery_id` | UUID FK `automation_deliveries` NULL | webhook, phát lại |
| `trigger_at` | timestamptz NOT NULL | giờ lịch định (lịch) hay giờ nhận |
| `input_text` | text NULL | chạy tay, API |
| `input_payload` | JSON NULL | webhook |
| `graph_version` | int NULL | Workflow |
| `graph` | JSON NULL | Workflow; bản chụp `live_graph` lúc lượt chạy khởi chạy, lượt chạy đi theo bản này (R9). Thêm khi làm T035 |
| `status` | text NOT NULL, CHECK `queued` \| `running` \| `completed` \| `failed` \| `skipped` \| `cancelled` | |
| `reason_code`, `reason_params` | text NULL, JSON NULL | hỏng, bỏ qua, huỷ |
| `output_text` | text NULL | chữ kết quả (R3) |
| `missed_count` | int NULL | chỉ với `reason_code = schedule_missed` |
| `created_at`, `started_at`, `finished_at` | timestamptz | |

Index một phần: `(automation_id) WHERE status IN ('queued','running')` để `advance` (R5) tìm nhanh.

**Chuyển trạng thái**:

```text
queued ──► running ──► completed
  │           ├──────► failed      (khối hỏng, runs hỏng, automation_run_timeout, no_output_reached)
  │           └──────► cancelled   (người quản huỷ, creator_left, lưu trữ)
  ├──► skipped    (lúc khởi chạy: runtime_offline, runtime_gone)
  └──► cancelled  (người quản huỷ, tạm dừng: automation_paused, creator_left, lưu trữ)
(tạo thẳng) ──► skipped   (previous_still_running, queue_full, schedule_missed)
```

### `automation_block_results` (Workflow)

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `automation_run_id` | UUID FK | khoá chính `(automation_run_id, block_key, iteration)` |
| `block_key` | text | khoá khối trong đồ thị |
| `iteration` | int default 0 | vòng thứ mấy khi khối nằm trong thân Vòng lặp |
| `status` | text CHECK `running` \| `completed` \| `failed` \| `not_reached` | FR-035 |
| `input` | JSON NULL | giá trị các cửa vào, cắt ở 64 KiB một cửa, có cờ đã cắt |
| `output` | JSON NULL | giá trị các cửa ra, giữ **nguyên vẹn**: lượt chạy đi tiếp sau khi server khởi động lại đọc lại từ đây. Chỉ cắt 64 KiB khi trả qua API (đổi khi làm T035) |
| `run_id` | UUID FK `runs` NULL | khối Agent và khối `router` |
| `reason_code`, `reason_params` | | |
| `started_at`, `finished_at` | timestamptz | |

### `automation_deliveries`

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `id` | UUID PK | |
| `automation_id` | UUID FK NOT NULL | index `(automation_id, received_at desc)` |
| `received_at` | timestamptz | |
| `event`, `action` | text | suy theo FR-055; mặc định `webhook.received` |
| `signature` | text CHECK `none` \| `valid` \| `invalid` | |
| `idempotency_key` | text NULL | index duy nhất **một phần** `(automation_id, idempotency_key) WHERE idempotency_key IS NOT NULL`; lượt nhận phát lại **luôn để trống** cột này |
| `response_status` | text CHECK `accepted` \| `skipped` \| `ignored` \| `duplicate` \| `rejected` \| `invalid` | |
| `http_status` | int | |
| `reason_code`, `reason_params` | | |
| `automation_run_id` | UUID NULL | |
| `duplicate_of` | UUID NULL | |
| `replay_of` | UUID NULL | phát lại (FR-056); hàng có `replay_of` thì `idempotency_key` trống, khoá của bản gốc đọc qua `replay_of` |
| `payload` | JSON NULL | trống khi thân không đọc được |
| `headers` | JSON | chỉ các header trong danh sách cho phép (R10) |

Không ghi lượt nhận cho 404 (token sai) và 429 (R10).

### `automation_run_files` (Basic)

| Cột | Kiểu | Ghi chú |
|---|---|---|
| `id` | UUID PK | |
| `automation_run_id` | UUID FK NOT NULL | |
| `workspace_id` | UUID NOT NULL | |
| `name` | text, ≤200 ký tự | UNIQUE `(automation_run_id, name, content_hash)`: gửi lại y hệt thì ghi một lần |
| `content_hash` | text | sha256 |
| `byte_size` | bigint | ≤ 25 MiB |
| `media_type` | text | suy từ tên, mặc định `application/octet-stream` |
| `storage_key` | text | `automations/<workspace_id>/<automation_run_id>/<sha12>-<name>` |
| `created_at` | timestamptz | |

Tối đa 10 hàng một `automation_run_id` (kiểm ở use case, R6).

---

## Bảng sửa

### `runs` (+1 cột, +1 giá trị)

- `automation_run_id` UUID FK `automation_runs` NULL, index. Hàng có cột này thì `marius_id` trống: lượt chạy gửi thẳng
  xuống chỗ đặt của automation, không qua agent nào (R1).
- `wake_source` thêm giá trị `automation`.

### `inbox_items` (+2 cột, +2 loại)

- `automation_id` UUID NULL, `automation_run_id` UUID NULL.
- `kind` thêm `automation_run_ended`, `automation_paused` (R12). Người nhận ghi vào `inbox_recipients` như mọi thư.

---

## Đồ thị Workflow (JSON trong `draft_graph` / `live_graph`)

```json
{
  "schema": 1,
  "blocks": [
    {"key": "in", "type": "input", "position": {"x": 0, "y": 0}, "config": {}},
    {"key": "a1", "type": "agent", "position": {"x": 300, "y": 0},
     "config": {"place_id": "…", "skill_ids": ["…"], "options": {"model": "…"}, "prompt": "Summarise: {{text}}"}},
    {"key": "out", "type": "output", "position": {"x": 600, "y": 0}, "config": {}}
  ],
  "edges": [
    {"from": {"block": "in", "port": "text"}, "to": {"block": "a1", "port": "text"}},
    {"from": {"block": "a1", "port": "result"}, "to": {"block": "out", "port": "text"}}
  ]
}
```

- `key`: duy nhất trong đồ thị, `[a-z0-9_]{1,32}`, không đổi khi kéo khối (khoá cho `automation_block_results`).
- Cửa, kiểu cửa, cấu hình, luật kiểm của từng loại khối: [contracts/workflow-blocks.md](contracts/workflow-blocks.md).
- `place_id` của khối Agent và khối Rẽ nhánh bằng LLM (`router`) là mã chỗ đặt mờ (R13), kiểm theo người bật khi nó đổi; lượt chạy của khối gửi thẳng xuống đó (R1).

---

## Luật kiểm (tóm tắt, nguồn ở đặc tả)

| Luật | Nơi kiểm | Đặc tả |
|---|---|---|
| Chỗ đặt dùng được với người sửa | lưu cấu hình, chỉ khi chỗ đặt đổi | FR-011, FR-031 |
| Skill thuộc workspace | lưu cấu hình | FR-012 |
| Cron đọc được, múi giờ IANA có thật | lưu | FR-040 |
| Đồ thị hợp lệ | bật, và trả lỗi khi lưu nháp (không chặn lưu) | FR-036 |
| ≤40 khối, ≤50 phần tử Vòng lặp, ≤60 phút một lượt chạy | bật / lúc chạy | FR-034 |
| ≤20 lượt `queued` | tạo lượt chạy | FR-052 |
| Thân webhook ≤256 KiB, JSON object hay mảng | cửa webhook | FR-051 |
| ≤25 MiB một tệp, ≤10 tệp một lượt chạy | cửa nộp tệp | FR-015 |
