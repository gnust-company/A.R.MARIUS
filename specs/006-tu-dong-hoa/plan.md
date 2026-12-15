# Implementation Plan: Automation — Basic và Workflow, kích hoạt theo lịch hay webhook

**Branch**: `spec006-tu-dong-hoa` | **Date**: 2026-12-12 | **Spec**: [spec.md](spec.md)

**Input**: `specs/006-tu-dong-hoa/spec.md`. Đã chốt ngày 2026-12-12:
- quyền chọn chỗ chạy y luật tạo agent (FR-025–027 của đặc tả 005);
- Workflow chỉ có khối nội bộ;
- mỗi automation một chế độ kích hoạt (lịch hay webhook), chạy tay luôn có;
- webhook chỉ chiều vào;
- API chạy kiểu Langflow;
- người tạo đặt mức hiển thị;
- thư Hộp thư cho mọi lượt chạy;
- Basic nộp được tệp;
- khoá API riêng từng workflow.

---

## Summary

Thêm **Automation** ở cấp workspace, ngoài mọi dự án. Phần lớn là **nối lại thứ đã có** chứ không dựng mới:

- automation tự giữ cấu hình chạy (chỗ đặt, skill, prompt) và **không phải agent** (R1);
- mỗi lần gửi việc xuống chỗ đặt là một `runs` không có agent, theo đúng đường chat với agent đang dùng (R2);
- log, trần lượt chạy, huỷ lượt chạy dùng lại của lượt chạy hiện có.

Phần thật sự mới: lịch, cửa webhook, bộ thông dịch Workflow, API chạy, canvas.

| Thứ đang có | Việc phải làm |
|---|---|
| Lượt chạy không đầu việc đã có (chat với agent, onboarding: `agent_chat._hand_over`) | `AutomationRunner` theo đúng mẫu ấy; bên nghe mới trong `run_is_over` (R2) |
| Đường chạy đòi agent ở ba chỗ: `DaemonAdapter.dispatch` tìm chỗ đặt qua binding, `compose_packet` đọc skill và tuỳ chọn từ agent, cửa gọi ngược đọc agent | Lượt chạy không có agent: chỗ đặt đi trong `ExecContext`, gói việc đọc từ automation hay khối Agent, cửa nộp tệp chỉ cần `get_current_run` (R1) |
| `placement.get(…, for_user_id)` kiểm FR-025 | Gọi khi lưu chỗ chạy của automation hay khối Agent (R13) |
| Không có cột kết quả cuối; `said_in` ghép mọi tin | Chụp tin `assistant.message` cuối vào lượt chạy automation (R3) |
| Vòng nền trong `lifespan`; không có thư viện cron | Vòng `automation_scheduler` 15 giây; `croniter`; `next_run_at` + compare-and-swap (R4) |
| Không có cửa không-JWT nào kiểu webhook; có `FixedWindow`, mẫu token băm có tiền tố | `/v1/hooks/automations/{token}`; token dẫn xuất HMAC; bảng phản hồi Multica (R7, R10) |
| `artifacts` buộc có đầu việc và dự án; lượt chạy không đầu việc không có tool nộp | Bảng `automation_run_files`; cửa `/agent/automation-run/files`; nhóm tool `GroupAutomation` ở daemon (R6) |
| Không có cửa huỷ lượt chạy cho người dùng; có `stop_runs` | Cửa huỷ lượt chạy automation gọi `stop_runs` (R5) |
| Hộp thư gắn theo dự án; đường mở chỉ tới đầu việc | Hai loại thư mới, người nhận tường minh, đường mở tới automation (R12) |
| `own_run` kiểm theo dự án | Thêm nhánh *xem được automation* (R13) |
| Giao diện: `RuntimePicker`, `RuntimeOptionFields`, chip skill trong form tạo agent, `useRunTrace`, `MarkdownText`, `subscribeSSE` | Hai trang mới; canvas `@xyflow/react`; tách `SkillChips` (R15) |

---

## Technical Context

**Language/Version**: Python 3.12 (backend), TypeScript + React 19 / Vite 7 (frontend), Go (daemon: chỉ thêm một nhóm tool và
một trường trong lượt chạy được cấp).

**Primary Dependencies**: FastAPI, SQLAlchemy 2 (async), Alembic, Pydantic, sse-starlette (backend); React Router, Zustand,
i18next, shadcn/ui (frontend). **Thêm ba thư viện**:
- `croniter` (backend, R4);
- `regex` (backend, timeout cho biểu thức người dùng viết, R9);
- `@xyflow/react` (frontend, canvas, R15).

**Storage**: PostgreSQL (thật) / SQLite (test) qua Alembic. Năm bảng mới, ba bảng thêm cột, một migration chỉ thêm
([data-model.md](data-model.md)). Tệp kết quả vào kho lưu hiện vật có sẵn (local store hay MinIO).

**Testing**:
- pytest + pytest-asyncio trên SQLite như hôm nay; migration chạy thêm trên Postgres thật bằng `ARMARIUS_TEST_POSTGRES_URL`.
- Bài quét mọi cửa của đặc tả 005 tự phủ các cửa mới.
- Test thuần cho bộ kiểm đồ thị và bộ thông dịch khối (không cần daemon).
- `go test ./...` cho nhóm tool mới của daemon.
- Vitest cho hàm thuần phía giao diện (dựng cron từ chọn nhanh, luật nối dây theo kiểu).
- Playwright trên stack thật theo [quickstart.md](quickstart.md) Q1–Q32, daemon thật với `claude`.

**Target Platform**: web app chạy bằng docker compose như hôm nay (UI `:3000`, API `:8080`); app desktop của đặc tả 004 nạp
cùng giao diện.

**Project Type**: web application (backend + frontend), kèm một thay đổi nhỏ ở daemon.

**Performance Goals**:
- Lịch kích hoạt trong vòng 1 phút (SC-002): nhịp 15 giây, trễ tối đa khoảng 20 giây.
- Webhook trả lời dưới 2 giây ở 95% lượt nhận (SC-003): chỉ ghi lượt nhận, tạo lượt chạy và gửi `runs` rồi trả lời; không
  chờ agent.
- Trạng thái lượt chạy và khối lên giao diện dưới 2 giây (SC-009): đẩy qua bus sự kiện có sẵn.

**Constraints**:
- Hiến pháp I: mọi truy vấn lọc theo workspace; người ngoài 404; webhook và API chạy trả 404 cho mọi thứ không nhận ra.
- Hiến pháp III: `domain/` và `application/` chỉ biết `place_id` mờ; không nhánh theo loại CLI.
- Hiến pháp IV: không hỏi-vòng; API chạy chờ bằng cách nghe bus trong tiến trình.
- Hiến pháp VI, VII: chữ giao diện qua i18n; khung gửi agent bằng tiếng Anh; lý do lưu mã + tham số.
- Một tiến trình server; lịch vẫn đúng nếu sau này chạy nhiều bản (compare-and-swap, R4).
- Không chạy `gemini`, `codex` (R17).

**Scale/Scope**:
- Backend: khoảng 25 cửa mới, 3 cửa sửa (`own_run`, Hộp thư, Máy), 1 migration. Module mới: `automations`,
  `automation_runner`, `automation_scheduler`, `automation_webhook`, `workflow_graph`, `workflow_blocks`, `automation_prompt`.
- Daemon: 1 nhóm tool, 1 trường.
- Frontend: 2 trang mới (danh sách, chi tiết có canvas), khoảng 4 chỗ sửa (điều hướng, Hộp thư, trang Máy, tách `SkillChips`).
- Tải mong đợi: vài chục automation một workspace, mỗi cái vài lượt chạy mỗi ngày.

---

## Constitution Check

*GATE: kiểm trước Phase 0, kiểm lại sau Phase 1.*

| Điều | Áp vào đặc tả này | Kết quả |
|------|-------------------|---------|
| **I. Đa tenant** | Mọi bảng mới có `workspace_id` hay đi qua `automations.workspace_id`. Cửa người dùng qua `require_member` rồi `may_view` / `may_manage`; không xem được → 404. Cửa webhook và API chạy: token hay khoá không nhận ra → 404, không nói tồn tại. Log lượt chạy qua `own_run` có nhánh automation. Bài quét mọi cửa phủ các cửa mới | ĐẠT |
| **II. Cổng Done** | Lượt chạy automation không phải đầu việc nên cổng không áp trực tiếp. Tinh thần được giữ: lượt chạy *xong* khi chữ kết quả đã nằm trên server (FR-014); tệp chỉ tính khi đã nộp lên (FR-015). Bảng `artifacts` và cổng của dự án **không đổi** (R6) | ĐẠT |
| **III. Trung lập adapter** | Lượt chạy automation đi qua cùng `adapter.dispatch`; tin cuối đọc từ sự kiện đã chuẩn hoá. `domain/`, `application/` chỉ thấy `place_id` | ĐẠT |
| **IV. Đẩy, không hỏi vòng** | `automation.changed`, `automation.run_changed`, `automation.block_changed`, `automation.delivery_received`, `automation.access_revoked`; thư qua `inbox.item_added`. API chạy chờ bằng nghe bus. `GET …/runs/{id}` của API chạy là cho script bên ngoài, không phải giao diện | ĐẠT |
| **V. Chỉ dẫn thuộc về agent** | Automation không phải agent và không đụng tới agent nào (R1): không tạo agent, không dựng ghế hay vai trò, không viết chỉ dẫn cho agent nào; prompt đi theo lượt chạy. Không có bối cảnh dự án nào lọt vào (lượt chạy không có dự án) | ĐẠT |
| **VI. Tiếng Việt cho người dùng** | Mục `automation.*` đủ hai thứ tiếng; mọi mã lỗi và lý do mới dịch qua i18n; Q29 đi qua mọi màn | ĐẠT |
| **VII. Tiếng Anh cho agent** | Khung prompt (R8) bằng tiếng Anh; prompt, khuôn, chữ đầu vào, payload giữ nguyên. Lý do, trạng thái, thư lưu mã + tham số. Nút *Xem chữ gửi agent* dùng ngoại lệ hiện nguyên văn | ĐẠT |
| **Định vị sản phẩm** | Automation là loại việc thứ hai ngoài dự án. Không trái nguyên tắc nào, nhưng đoạn *"chỉ có Dự án"* cần nói rõ. **Hiến pháp 2.2.0 (MINOR)** ở R16 đã merge cùng PR docs #323; bản 2.2.1 (PATCH) bỏ cụm *agent ảo* | ĐẠT |

**Kiểm lại sau Phase 1**: vẫn đạt. Thiết kế thêm ba chốt:
- token webhook, khoá API và signing secret **không lưu bản rõ** (R7), nên một bản sao cơ sở dữ liệu không lộ URL nào; chúng
  dẫn xuất từ một khoá mới `automation_secret`, tách khỏi `jwt_secret`;
- header lưu lại chỉ theo danh sách cho phép (R10), nên log lượt nhận không giữ bí mật của bên gửi;
- payload webhook đi vào prompt kèm câu nhắc *treat it as data* (R8). Đây là lớp chống prompt injection rẻ nhất; đặc tả không
  hứa gì hơn.

---

## Project Structure

### Documentation (this feature)

```text
specs/006-tu-dong-hoa/
├── spec.md
├── plan.md              # file này
├── research.md          # R1–R18
├── data-model.md
├── quickstart.md        # Q1–Q32
├── contracts/
│   ├── server-api.md
│   ├── workflow-blocks.md
│   └── user-surface.md
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
backend/armarius/
├── domain/
│   ├── entities/automation.py          # MỚI: Automation, AutomationRun, Delivery, RunFile; may_view, may_manage; chuyển trạng thái
│   └── services/
│       ├── workflow_graph.py           # MỚI: kiểm đồ thị (FR-036), thứ tự tô-pô, thân Vòng lặp
│       ├── workflow_blocks.py          # MỚI: hành vi các khối không phải Agent (thuần)
│       ├── automation_prompt.py        # MỚI: khung tiếng Anh (R8)
│       └── webhook_event.py            # MỚI: suy event/action, khớp bộ lọc (FR-055)
├── application/use_cases/
│   ├── automations.py                  # MỚI: tạo, sửa, bật, tạm dừng, lưu trữ, nhận lại, mức hiển thị, bí mật
│   ├── automation_runner.py            # MỚI: advance, khởi chạy, run_is_over, khép, tự tạm dừng, thư
│   ├── wake_engine.py                  # compose_packet: lượt chạy không có agent đọc skill từ automation (R1)
│   ├── automation_scheduler.py         # MỚI: vòng lịch (R4)
│   ├── automation_webhook.py           # MỚI: nhận, chống trùng, phát lại (R10)
│   ├── automation_files.py             # MỚI: nộp, tải tệp (R6)
│   ├── departure.py                    # gỡ người tạo → tạm dừng, huỷ (R14)
│   └── inbox.py                        # hai loại thư mới, người nhận tường minh (R12)
├── infrastructure/
│   ├── alembic/versions/<rev>_spec006_automations.py
│   ├── database/models.py              # năm bảng mới, cột mới
│   ├── persistence/automation_repositories.py  # automations, lượt chạy; dọn khi xoá workspace
│   ├── adapters/daemon_adapter.py      # gửi lượt chạy không có agent tới chỗ đặt trong ExecContext (R1)
│   ├── daemon/placement.py             # danh sách automation theo máy (R13)
│   ├── daemon/claim.py                 # GrantedRunOut.tool_groups (R6)
│   ├── security/automation_secrets.py  # MỚI: dẫn xuất HMAC (R7)
│   └── events/                         # topic automation:{id}
├── presentation/api/
│   ├── automations.py                  # MỚI: cửa người dùng
│   ├── hooks.py                        # MỚI: webhook (không JWT)
│   ├── flows.py                        # MỚI: API chạy (khoá API)
│   ├── agent.py                        # cửa nộp tệp
│   ├── trace.py                        # own_run thêm nhánh automation
│   └── events.py                       # luồng automation:{id}
├── shared/credentials.py, shared/errors.py   # tiền tố armh_/armk_/whsec_; mã mới
└── main.py                             # khởi động automation_scheduler

backend/tests/
├── test_automation_*.py, test_workflow_graph_*.py, test_webhook_*.py, test_flow_run_api_*.py
└── support/github/                               # payload mẫu pull_request

daemon/internal/
├── callback/automation.go              # MỚI: GroupAutomation, tool `automation publish`
├── callback/registry.go                # chọn nhóm theo tool_groups
└── client/runs.go                      # trường tool_groups

frontend/src/
├── pages/Automations.tsx, pages/AutomationDetail.tsx   # MỚI
├── components/automation/              # MỚI: ScheduleEditor, WebhookPanel, ApiPanel, RunList, RunView
├── components/automation/workflow/     # MỚI (PR #331): WorkflowEditor, WorkflowCanvas, BlockPalette, BlockInspector, BlockNode, WorkflowRunMap, blockMeta
├── components/skills/SkillChips.tsx    # tách từ pages/Directory.tsx
├── components/inbox/InboxDetail.tsx, pages/Inbox.tsx   # đường mở, nhóm Automation
├── pages/Machines.tsx                  # mục Automation đang chạy trên máy này
├── lib/{api,nav,sse}.ts, lib/cron.ts   # cron.ts MỚI: dựng cron từ chọn nhanh
├── App.tsx                             # hai route
└── i18n/{vi,en}.ts                     # mục automation.*

docs/automation.md                      # MỚI: tài liệu người dùng
.specify/memory/constitution.md         # 2.2.0 (R16, đã merge); 2.2.1 bỏ cụm agent ảo
```

**Structure Decision**: giữ đúng cấu trúc web app hiện có. Luật thuần (đồ thị, khối, prompt, suy event) ở `domain/services/`
để test không cần cơ sở dữ liệu hay daemon. Ba cửa ra ngoài (người dùng, webhook, API chạy) là ba router riêng, vì ba cách xác
thực khác nhau.

---

## Thứ tự làm

1. **Nền** (chặn mọi thứ khác):
   - migration;
   - thực thể, repository (automation tự giữ chỗ đặt, skill, tuỳ chọn);
   - quyền xem / quản, mức hiển thị;
   - CRUD Basic, xem trước lịch;
   - trang danh sách và tab Cài đặt (chưa chạy).
2. **US1 Basic chạy được**:
   - `AutomationRunner` (Basic), bên nghe `run_is_over`, chụp kết quả;
   - chạy thử, vòng lịch, hàng đợi, huỷ;
   - `own_run`, luồng `automation:{id}`, tab Lượt chạy với log trực tiếp;
   - thư Hộp thư;
   - nộp tệp (backend + daemon);
   - trang Máy: automation đặt trên máy này (FR-011).
3. **US2 Webhook**: bí mật dẫn xuất, cửa webhook, chữ ký, bộ lọc, chống trùng, lượt nhận, phát lại, tab Lượt nhận.
4. **US3 Workflow**: bộ kiểm đồ thị, các khối, bộ thông dịch, kiểm chỗ đặt của khối Agent khi bật, canvas, xem lượt chạy trên canvas.
5. **US4 API chạy**.
6. **US5**: tạm dừng (huỷ hàng đợi), lưu trữ, tự tạm dừng, gỡ người tạo và nhận lại, máy rời đi, skill bị xoá.
7. Tài liệu người dùng, quickstart Q1–Q32 trên stack thật.

Chia PR theo quy ước (khoảng 5 task có nghĩa mỗi PR, nhóm có nghĩa được vượt):
- nền;
- Basic chạy được;
- tệp kết quả và Hộp thư;
- webhook;
- Workflow backend;
- canvas;
- API chạy và vòng đời;
- dọn và kiểm trọn.

---

## Rủi ro

| Rủi ro | Ảnh hưởng | Giảm thế nào |
|---|---|---|
| Một chỗ của đường chạy còn ngầm đòi agent mà R1 chưa kể (liveness, thu hồi lượt treo, đếm lượt chạy…) | lượt chạy automation hỏng hay bị bỏ qua lặng lẽ | US1 có bài kiểm trọn vòng một lượt chạy không có agent qua kệ việc, nhận việc, gọi ngược và khép (T014, T018) |
| Một runtime gộp mọi tin vào một sự kiện, hay tách tin cuối khác đi | chữ kết quả lẫn phần kể giữa chừng | R3 kiểm từng họ runtime khi làm; xử lý ở adapter, không ở automation |
| Payload webhook chứa lời lừa agent dùng skill ghi ra ngoài | agent làm điều người dựng không muốn | câu *treat it as data* (R8); signing secret và bộ lọc event; tài liệu người dùng nói rõ rủi ro |
| Thư cho mọi lượt chạy làm ngập Hộp thư khi chạy dày | người dùng bỏ qua Hộp thư | đã ghi trong Assumptions của đặc tả; thêm tuỳ chọn báo sau nếu người chủ thấy phiền |
| Đổi `automation_secret` làm đổi mọi URL webhook và khoá API | script và cấu hình GitHub gãy | khoá riêng, tách khỏi `jwt_secret`, nên đăng xuất mọi người không chạm tới webhook (R7); chỉ đổi khi nghi lộ; ghi trong tài liệu vận hành |
| Workflow dài chiếm máy cả giờ | lượt chạy khác của chủ máy chờ | trần 60 phút một lượt, 50 phần tử Vòng lặp, chạy tuần tự (R5, R9) |
| Hai bản server chạy cùng lúc sau này | lịch kích hoạt hai lần | compare-and-swap trên `next_run_at` (R4); chống trùng webhook bằng ràng buộc duy nhất (R10) |

---

## Complexity Tracking

Không có vi phạm Hiến pháp cần biện minh. Năm chỗ lệch Multica và Langflow đã ghi trong Bối cảnh của đặc tả, kèm quyết định của
người chủ. Đề xuất sửa phần Định vị sản phẩm (R16) không phải vi phạm: nó làm rõ phần định vị để khớp với tính năng.
