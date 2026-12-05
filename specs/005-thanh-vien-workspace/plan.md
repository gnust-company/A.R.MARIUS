# Implementation Plan: Thành viên workspace

**Branch**: `spec005-thanh-vien-workspace` | **Date**: 2026-12-05 | **Spec**: [spec.md](spec.md)

**Input**: `specs/005-thanh-vien-workspace/spec.md`. Đã chốt ngày 2026-12-05:
- ba vai `owner` / `coordinator` / `member`;
- agent mới mặc định *chỉ mình tôi*;
- thư tới nhóm gồm người duyệt dự án, chủ agent liên quan và các owner;
- chat Trưởng dự án dùng chung giữa người duyệt và chủ Trưởng dự án;
- máy chỉ chủ máy và owner đặt agent lên.

Người chủ cho đặc tả này đi **trước** đặc tả 004.

---

## Summary

Biến *một workspace một người* thành *một workspace nhiều thành viên có vai*, theo ba lớp quyền của Multica (thành viên,
agent, máy) với sáu chỗ lệch đã chốt. Thay đổi rộng nhưng nông: phần lớn là thay một phép so sánh chủ bằng một phép kiểm
thành viên, và gom ba chuỗi suy luận *ai nhận thư* về một hàm.

| Thứ đang có | Việc phải làm |
|---|---|
| `workspaces.owner_user_id` + 9 phép so sánh, khoảng 95 chỗ gọi, 8 router | Bảng `workspace_members`; một hàm `require_member` trả 404 / 403 `role_required`; bài quét mọi cửa (R1, R2) |
| Không có lời mời; không gửi được email; không xác minh email | Bảng `workspace_invitations`; link chép tay; nhận cần cả link lẫn email trùng; trong app chỉ báo có lời mời (R3) |
| `inbox_items.recipient_user_id` một người; ba chuỗi suy luận người nhận; `not_the_signing_patron` | Bảng `inbox_recipients`; `recipients_for`; `projects.patron_user_id`; ai trong nhóm cũng ký được (R4, R5) |
| `mariuses.owner_user_id` có mà không đọc | Chủ + `access` + `marius_access_grants`; `can_run` ở năm đường *chạy* và ở việc agent tự khởi xướng (R6) |
| `machines.owner_user_id` có mà không đọc | Kiểm ở cổng chỗ đặt: chủ máy hoặc owner (R7) |
| Chat Trưởng dự án một khung, không ghi người nói | Hai người được phép; `author_user_id` từng tin; agent biết ai nói; `turn_held_by` (R8) |
| Không có đường *người rời đi* | `remove_member` dùng lại `forget_machine`, *agent ngoại tuyến*, thang leo; `suspended_at`; nhận lại agent; cắt luồng sự kiện (R9) |
| Tác giả và người tạo lấy từ thân yêu cầu | Lấy từ phiên; bỏ khỏi schema (R10) |
| Giao diện tự suy chủ, `'u1'`, nhãn *Patron* cứng | `my_role` từ server; trang Thành viên; trang nhận lời mời; khối quyền agent; tên người làm (R11, R12, contracts/user-surface) |

---

## Technical Context

**Language/Version**: Python 3.12 (backend), TypeScript + React 19 / Vite 7 (frontend). Daemon Go: không đổi.

**Primary Dependencies**: FastAPI, SQLAlchemy 2, Alembic, Pydantic (backend); React Router, Zustand, i18next, shadcn/ui
(frontend). Không thêm thư viện nào.

**Storage**: PostgreSQL / SQLite qua Alembic. Bốn bảng mới, năm bảng sửa, hai đợt migration ([data-model.md](data-model.md)).

**Testing**:
- pytest, có migration chạy trên Postgres thật bằng `ARMARIUS_TEST_POSTGRES_URL`;
- bài quét mọi cửa (R2) và guard hiến pháp;
- vitest cho hàm thuần phía giao diện (bảng quyền, bảng tra tên);
- Playwright trên stack thật theo [quickstart.md](quickstart.md) M1–M17.

**Target Platform**: web app chạy bằng docker compose như hôm nay (UI `:3000`).

**Project Type**: web application (backend + frontend). App desktop của đặc tả 004 nạp đúng giao diện này nên không có
gì riêng.

**Performance Goals**:
- `require_member` là một lần đọc theo khoá chính (`workspace_id`, `user_id`), thay cho lần đọc `workspaces` hôm nay,
  nên mỗi cửa không thêm lần gọi cơ sở dữ liệu nào.
- Danh sách agent kèm `can_run` đọc lời cấp quyền trong một truy vấn cho cả trang, không theo từng agent.
- Nhóm nhận thư tính khi tạo thư, không tính khi đọc.

**Constraints**:
- Hiến pháp I: người ngoài luôn nhận 404, có bài quét.
- Hiến pháp III: chữ `machine`, `runtime`, `workplace` không xuất hiện ở `domain/` hay `application/`; luật máy nằm ở
  cổng chỗ đặt.
- Hiến pháp IV: thay đổi thành viên, lời mời, thư đều đẩy tin.
- Hiến pháp VI: mọi chữ mới qua i18n.
- Hiến pháp VII: chữ khung gửi agent về người nói bằng tiếng Anh.
- Không chạy `gemini`, `codex` (R14).

**Scale/Scope**:
- Backend: khoảng 15 cửa mới, khoảng 20 cửa sửa (đa số chỉ đổi phép kiểm), 2 migration, khoảng 6 use case mới hoặc sửa
  lớn (`members`, `invitations`, `recipients_for`, `can_run`, `remove_member`, chat).
- Frontend: 2 màn mới, khoảng 9 màn sửa.
- Tài liệu người dùng: 1 trang mới, sửa 3 trang.

---

## Constitution Check

*GATE: kiểm trước Phase 0, kiểm lại sau Phase 1.*

| Điều | Áp vào đặc tả này | Kết quả |
|------|-------------------|---------|
| **I. Đa tenant** | Đây là đặc tả chạm Điều I nhiều nhất từ trước tới nay. Một hàm kiểm duy nhất; người ngoài 404; bài quét mọi cửa (SC-002); guard cấm so `owner_user_id` ở `presentation/`; luồng sự kiện cắt khi bị gỡ (R9). Nhóm nhận thư chỉ gồm thành viên | ĐẠT |
| **II. Cổng Done** | Đổi *ai* ký nhận, không đổi *điều kiện* ký nhận: vẫn phải có hiện vật | ĐẠT |
| **III. Trung lập adapter** | `can_run` và `recipients_for` không nhánh theo loại CLI. Luật *máy của ai* ở `infrastructure/daemon/placement.py`; tầng nghiệp vụ chỉ thấy *chỗ đặt không dùng được* | ĐẠT |
| **IV. Đẩy, không hỏi vòng** | `member.changed`, `membership.revoked`, `invitation.received`, `inbox.changed` theo từng người nhận; `project.patron_changed` khi đổi người duyệt; `marius.access_changed` khi đổi quyền, đổi chủ, tạm ngừng agent (vá theo `/speckit-analyze`) | ĐẠT |
| **V. Chỉ dẫn thuộc về agent** | Không đổi chỉ dẫn. Chủ agent là người, không phải vai trong dự án; không dựng ghế vai trò nào | ĐẠT |
| **VI. Tiếng Việt cho người dùng** | Hai màn mới, mọi nhãn vai (R12), mọi lỗi mới (`role_required`, `last_owner`, `agent_not_runnable`, `invitation_for_other_email`, `already_answered`) dựng câu qua i18n từ mã | ĐẠT |
| **VII. Tiếng Anh cho agent** | Dòng *"From <name> (project patron):"* và prompt *the people responsible for this project* bằng tiếng Anh; tên người là chữ người nhập, giữ nguyên. Lỗi gọi ngược của agent là mã tiếng Anh | ĐẠT |

**Kiểm lại sau Phase 1**: vẫn đạt cả bảy. Thiết kế có thêm hai chốt cho Điều I:
- nhận lời mời cần cả token trong link lẫn email trùng, vì email không được xác minh; lỗi không nói lời mời dành cho ai,
  và khi chưa có link thì app không lộ tên workspace;
- `MachineOut` và thư không có trường nào lộ người ngoài nhóm.

Phần **Định vị sản phẩm** của Hiến pháp (*"nhiều người ở nhiều team"*) nay mới có code đứng sau.

---

## Project Structure

### Documentation (this feature)

```text
specs/005-thanh-vien-workspace/
├── spec.md
├── plan.md              # file này
├── research.md          # R1–R14
├── data-model.md
├── quickstart.md        # M1–M17
├── contracts/
│   ├── server-api.md
│   └── user-surface.md
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
backend/armarius/
├── domain/entities/
│   ├── membership.py               # MỚI: Role, Membership.can(action) theo FR-010
│   └── invitation.py               # MỚI
├── application/use_cases/
│   ├── members.py                  # MỚI: mời, nhận, đổi vai, gỡ, rời; remove_member (R9)
│   ├── access.py                   # MỚI: can_run, recipients_for
│   ├── workspaces.py               # danh sách theo thành viên; xoá chỉ owner; luật workspace cuối cùng
│   ├── approvals.py, plans.py, projects.py, recovery.py, tasks.py   # gửi thư qua recipients_for
│   ├── inbox.py                    # nhiều người nhận; trả lời một lần
│   ├── leader_chat.py, agent_chat.py   # người nói, người được phép
│   ├── threads.py                  # @tên kiểm can_run; tác giả từ phiên
│   ├── seats.py, enrollment.py, workspace_agent.py   # can_run; chủ agent; Livia access = workspace
│   └── liveness.py / recovery.py   # agent tạm ngừng coi như ngoại tuyến
├── domain/services/leader_chat_prompt.py, agent_chat_prompt.py   # người nói, số nhiều
├── infrastructure/
│   ├── alembic/versions/           # đợt 1, đợt 2
│   ├── database/models.py          # bảng và cột mới
│   ├── persistence/repositories.py # list theo thành viên; members; invitations; recipients
│   ├── daemon/placement.py         # luật máy (R7)
│   ├── daemon/cleanup.py           # forget_machine dùng lại khi gỡ
│   └── events/                     # member.changed, membership.revoked, invitation.received
└── presentation/
    ├── api/access.py               # MỚI: require_member (thay 9 phép so sánh)
    ├── api/members.py, api/invitations.py   # MỚI
    ├── api/{workspaces,projects,tasks,leader_chat,onboarding,events,trace,daemon,inbox}.py   # đổi phép kiểm
    └── schemas.py                  # bỏ danh tính tự khai; thêm my_role, access, can_run…

backend/tests/
├── test_constitution_guards.py     # cấm so owner_user_id ở presentation/
├── test_every_door_refuses_outsiders.py   # MỚI: bài quét (SC-002)
└── test_members_*.py, test_invitations_*.py, test_inbox_recipients.py, test_agent_access.py, test_remove_member.py

frontend/src/
├── pages/Members.tsx, pages/AcceptInvitation.tsx   # MỚI
├── pages/{Workspaces,Account,AgentDetail,ProjectBoard,Inbox,Onboarding}.tsx
├── components/agent/RuntimePicker.tsx, components/chat/…   # lọc, tên người nói
├── lib/{api,mappers,nav,permissions}.ts            # permissions.ts MỚI: bảng FR-010 phía giao diện
├── lib/people.ts                   # MỚI: bảng tra id → tên từ danh sách thành viên
└── i18n/{vi,en}.ts

docs/members.md                     # MỚI: mời người, vai, quyền agent, máy, Hộp thư
```

**Structure Decision**: giữ đúng cấu trúc web app hiện có. Hai module mới ở mỗi tầng (`members`, `access`) gom luật vào
một chỗ thay vì rải trong router.

---

## Thứ tự làm

1. **Nền** (chặn mọi thứ khác):
   - migration đợt 1;
   - `Membership`, `require_member`, bài quét mọi cửa;
   - đổi 9 phép so sánh;
   - `GET /v1/workspaces` theo thành viên.

   Xong bước này, hệ thống cũ chạy y như trước với mỗi workspace một owner (SC-006).
2. **US1 + US2**: lời mời, trang Thành viên, trang nhận lời mời, đổi vai, gỡ (chưa có hệ quả R9), rời.
3. **US3**: `patron_user_id`, `inbox_recipients`, `recipients_for`, trả lời một lần, bỏ `not_the_signing_patron`.
4. **US4 + US5**: chủ agent, `access`, `can_run` ở năm đường và ở việc agent tự khởi xướng; luật máy ở cổng chỗ đặt; ô
   chọn lọc.
5. **Chat** (FR-040, FR-041) và **US6** (ghi đúng người làm).
6. **Hệ quả gỡ thành viên** (R9), vì cần đủ cả 3 và 4.
7. **Migration đợt 2**, tài liệu, quickstart M1–M17 trên stack thật.

Chia PR theo quy ước (khoảng 5 task có nghĩa mỗi PR): nền; lời mời và vai; Hộp thư; quyền agent và máy; chat và ghi
người làm; gỡ thành viên và dọn. [tasks.md](tasks.md) có 60 task (ước lượng ban đầu 40–50; phần thêm là các task kiểm trên
stack thật cho từng story).

---

## Rủi ro

| Rủi ro | Ảnh hưởng | Giảm thế nào |
|---|---|---|
| Sót một phép so sánh chủ trong khoảng 95 chỗ gọi | rò dữ liệu giữa workspace (Điều I) | bài quét mọi cửa tự động; guard cấm `owner_user_id` ở `presentation/` |
| Migration gán sai người duyệt hay chủ agent trên dữ liệu thật | thư đi nhầm, người dùng mất quyền | chạy trên bản sao dữ liệu máy dev (M17) trước; đợt 1 chỉ thêm, không xoá |
| Luồng sự kiện mở trước khi bị gỡ vẫn nghe | người đã đi vẫn thấy thay đổi | `membership.revoked` + luồng tự đóng (R9); kịch bản M13 |
| Đặc tả 004 viết *chỉ chủ máy* đặt agent | lệch luật khi quay lại 004 | đã sửa FR-006c và T008 của 004 theo FR-025 ngay trong PR docs này (T059) |
| Agent cũ lấy `access = workspace` | khác mặc định cho agent mới | cố ý: không ai mất việc đang làm; chủ agent tự thu hẹp được |

---

## Complexity Tracking

Không có vi phạm Hiến pháp cần biện minh. Sáu chỗ lệch Multica đã ghi trong Bối cảnh của đặc tả, kèm quyết định của người
chủ.
