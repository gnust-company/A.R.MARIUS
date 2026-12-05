# Tasks: Thành viên workspace

**Đặc tả**: [spec.md](./spec.md) · **Thiết kế**: [plan.md](./plan.md), [research.md](./research.md) R1–R14,
[data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md) M1–M17.
Hiến pháp **2.1.0**. **Nhánh docs**: `spec005-thanh-vien-workspace`.

Bài kiểm nằm **trong** từng task, như các đặc tả trước: mỗi task có dòng *Đo* nói cái gì phải đỏ trước và xanh sau.
Task nào chạm giao diện thì xong nghĩa là **đã đo trên stack thật** (`armarius-preview`, Playwright): build pass không
thay được. Không chạy `gemini` hay `codex` (R14).

**Định dạng**: `- [ ] T### [P?] [US?] mô tả kèm đường dẫn`. `[P]` = làm song song được (khác file, không chờ task chưa
xong). `[USn]` = thuộc user story n của đặc tả.

**Tài khoản thử** (quickstart): A owner, K coordinator, B member có máy riêng, C người ngoài. Email và mật khẩu ghi ở **một**
chỗ, `backend/tests/support/people.py` (T001), dùng chung cho bộ kiểm backend và cho Playwright trên stack thật; không
nhắc mật khẩu trong PR hay báo cáo.

---

## Phase 1: Setup

**Mục đích**: dụng cụ kiểm cho nhiều người dùng, dùng chung cho mọi phase sau.

- [x] T001 Fixture nhiều người dùng: `backend/tests/support/people.py` khai email và mật khẩu của bốn tài khoản A/K/B/C (Playwright trên stack thật đọc cùng chỗ này), dựng chúng cho bộ kiểm backend, trả JWT của từng người và một hàm `as_(person)` cho `httpx.AsyncClient`. Chưa có bảng thành viên thì K và B tạm là người ngoài; T004 nối họ vào workspace của A. *Đo*: một bài mẫu trong `backend/tests/test_people_fixture.py` gọi `GET /v1/workspaces` bằng bốn JWT, mỗi người chỉ thấy workspace *Personal* của mình.
- [x] T002 [P] Tên vai và mã lỗi mới trong i18n giao diện (R12, Hiến pháp VI): khoá `role.owner` = *Chủ workspace*, `role.coordinator` = *Người quản lý*, `role.member` = *Thành viên*; câu cho `role_required`, `last_owner`, `already_member`, `invitation_for_other_email`, `invitation_gone`, `agent_not_runnable`, `already_answered` ở `frontend/src/i18n/vi.ts`, `frontend/src/i18n/en.ts`, và ánh xạ mã → khoá ở `frontend/src/lib/errors.ts`. Mã lỗi phía server ở `backend/armarius/shared/errors.py`. *Đo*: bài kiểm cùng-bộ-khoá đang có của i18n xanh; `backend/tests/test_error_is_a_code_not_a_sentence.py` thêm bảy mã mới và vẫn xanh.
  - *Làm khác bản viết (2026-12-05)*: bộ kiểm `test_error_is_a_code_not_a_sentence.py` cấm giao diện có câu cho mã mà máy chủ chưa gửi, nên chỉ thêm các mã PR này thật sự ném (`role_required`, `already_member`, `invitation_*`, `too_many_invitations`). `last_owner`, `agent_not_runnable`, `already_answered` vào cùng PR dùng chúng (T018, T034, T024).

---

## Phase 2: Foundational — thành viên thay cho chủ (chặn mọi user story)

**Mục đích**: plan, *Thứ tự làm* bước 1. Xong phase này hệ thống chạy y như trước với mỗi workspace một owner (SC-006),
nhưng mọi cửa đã kiểm *thành viên*.

### Dữ liệu

- [x] T003 Migration đợt 1 ở `backend/armarius/infrastructure/alembic/versions/` theo [data-model.md](./data-model.md): bốn bảng mới `workspace_members`, `workspace_invitations`, `inbox_recipients`, `marius_access_grants`; cột mới `mariuses.access` (mặc định `private`), `mariuses.suspended_at`, `projects.patron_user_id`, `inbox_items.answered_by_user_id`; `mariuses.owner_user_id` sang UUID FK không null; khoá duy nhất của `project_auto_approvals` thành `(project_id)`; ràng buộc duy nhất từng phần `(workspace_id, email) WHERE status = 'pending'`. Điền dữ liệu cũ đúng năm bước của data-model (*Migration đợt 1*), ghi cảnh báo khi `owner_user_id` không khớp người dùng nào. Dùng `batch_alter_table` cho SQLite; `downgrade` đầy đủ. ORM ở `backend/armarius/infrastructure/database/models.py`. *Đo*: bài mới `backend/tests/test_members_migration.py` chạy lên rồi xuống trên SQLite với dữ liệu cũ gồm hai workspace, agent, máy, dự án có và không có `created_by_user_id`, thư chờ: sau khi lên mỗi workspace có đúng một owner, agent cũ `access = workspace`, dự án thiếu người tạo lấy chủ workspace làm người duyệt, mỗi thư có một dòng người nhận. Chạy thêm trên Postgres thật bằng `ARMARIUS_TEST_POSTGRES_URL` như `test_migrations_on_postgres.py`; `test_migration_schema_parity.py` xanh.
  - *Làm khác bản viết (2026-12-05)*: migration `a5c1e9d3b7f2` chỉ tạo `workspace_members`, `workspace_invitations` và điền owner từ `owner_user_id`. Phần còn lại của đợt 1 (`mariuses.access`/`suspended_at`/chủ UUID, `projects.patron_user_id`, `inbox_recipients`, `answered_by_user_id`, khoá `project_auto_approvals`) đi cùng story đầu tiên dùng tới nó, mỗi phần một migration (T023, T024, T026, T031), để không cột nào lên schema khi chưa có code đọc. Thử trên Postgres thật chưa làm được ở PR này: máy dev không có Postgres dành cho bộ kiểm; đã chạy thật trên Postgres 16 với một bản sao dữ liệu của stack `armarius-preview` trước, rồi mới lên cơ sở dữ liệu của stack (T017).
- [x] T004 Thực thể `Membership` và `Role` ở `backend/armarius/domain/entities/membership.py` (R1, data-model *Thực thể nghiệp vụ*): `Role` là enum ba giá trị có thứ bậc; `Membership.can(action)` mã hoá đúng bảng FR-010 ở **một** chỗ, mỗi dòng của bảng là một hằng `Action`. Kho `MembershipRepository` (cổng ở `backend/armarius/domain/repositories/repositories.py` cạnh các kho khác, hiện thực ở `backend/armarius/infrastructure/persistence/repositories.py`): `get(workspace_id, user_id)`, `list(workspace_id)`, `owners(workspace_id)`, `workspaces_of(user_id)`, `add`, `set_role`, `remove`. Fixture T001 thêm hàm cho K và B vào workspace của A. *Đo*: bài mới `backend/tests/test_role_table.py` duyệt mọi `(Role, Action)` và đối chiếu với một bảng chép tay từ FR-010; sửa một ô ở `membership.py` thì đỏ.

### Một cửa kiểm duy nhất

- [x] T005 `require_member(container, user, workspace_id, at_least=Role.MEMBER) -> Role` ở `backend/armarius/presentation/api/access.py` (R2): người ngoài → 404 đúng mã *không tìm thấy* đang dùng; thiếu vai → 403 `role_required` với `params.at_least`. Viết lại `own_project`, `own_task`, `own_run` và hai phép so sánh ở `backend/armarius/presentation/api/scoping.py` dựa trên hàm này. Thay bảy phép so sánh còn lại: `backend/armarius/presentation/api/workspaces.py` (dòng ~88), `backend/armarius/presentation/api/daemon.py` (~820), `backend/armarius/presentation/api/projects.py` (~60, ~70, `_require_owned_project`), `backend/armarius/presentation/api/leader_chat.py` (~39, `_require_owned_project`; luật FR-040 thêm ở T046), `backend/armarius/presentation/api/onboarding.py` (~29), `backend/armarius/presentation/api/events.py` (~61). Mỗi cửa giữ mức `member` trừ khi bảng FR-010 nói khác (T019 siết thêm). *Đo*: toàn bộ `backend/tests` xanh không sửa bài nào (SC-006); bài mới `backend/tests/test_a_member_sees_the_workspace.py`: B (member) đọc được dự án, đầu việc, lượt chạy, Hộp thư của workspace A; C nhận 404 ở cùng các cửa.
- [x] T006 Guard hiến pháp (R2, chốt chống lùi 1): `backend/tests/test_constitution_guards.py` thêm bài quét AST mọi file dưới `backend/armarius/presentation/`, đỏ khi gặp phép so sánh `owner_user_id` với danh tính người gọi. *Đo*: dán lại một dòng `ws.owner_user_id != str(user.id)` vào `projects.py` thì bài đỏ; gỡ ra thì xanh.
- [x] T007 **Bài quét mọi cửa** (SC-002, R2, chốt chống lùi 2): `backend/tests/test_every_door_refuses_outsiders.py` duyệt `app.routes`, chọn mọi cửa dùng JWT người dùng có tham số `workspace_id`, `project_id`, `task_id`, `marius_id`, `run_id`, `machine_id`, `item_id`, điền id thật của workspace A dựng sẵn, gọi bằng JWT của C với mọi phương thức khai báo; mọi câu trả lời phải là 401 hoặc 404. Cửa gọi ngược của agent (`/agent/*`) và của daemon (`/daemon/*`) nằm ngoài bài này vì đã có `test_agent_ws_guard.py`, `test_daemon_tenant_isolation.py`. Bài in ra danh sách cửa đã quét để PR ghi lại. *Đo*: tạm bỏ `require_member` ở một cửa thì bài đỏ và nêu đúng cửa ấy.
- [x] T008 Danh sách và vòng đời workspace theo thành viên (R11): `list_workspaces`, `create_workspace`, `delete_workspace` ở `backend/armarius/application/use_cases/workspaces.py` và cửa ở `backend/armarius/presentation/api/workspaces.py`. Danh sách trả mọi workspace người gọi là thành viên, thêm `my_role`, `owner_names`; tạo thêm dòng owner trong cùng giao dịch (cả lúc đăng ký tạo *Personal*, `backend/armarius/application/use_cases/auth.py`); xoá chỉ owner; luật *không xoá workspace cuối cùng* tính theo số workspace người ấy còn là thành viên; xoá xong phát `membership.revoked` tới mọi thành viên khác (Edge Cases, dùng hàm phát của T009). Thêm cửa `GET /v1/workspaces/{ws}/members` mức member ở `backend/armarius/presentation/api/members.py` (contracts *Thành viên*), vì `people.ts` ở T010 cần nó ngay từ phase này. Schema ở `backend/armarius/presentation/schemas.py`. *Đo*: bài mới `backend/tests/test_workspaces_by_membership.py`: B thấy workspace của A với `my_role = member`; B xoá → 403 `role_required`; B đọc `GET /v1/workspaces/{ws}/members` thấy A và chính mình kèm vai, C nhận 404; A có hai workspace, xoá một được, xoá cái cuối cùng thì bị từ chối như hôm nay; A xoá workspace có B → nghe `patron:{B}` thấy đúng một tin `membership.revoked`.
- [x] T009 Luồng sự kiện kiểm thành viên và tự đóng khi bị gỡ (FR-015, R9 *Ghi chú*, R13): cửa luồng ở `backend/armarius/presentation/api/events.py` (`ws:`, `project:`, `task:`) kiểm qua `require_member` lúc mở; mỗi luồng nghe thêm `patron:{user_id}` và đóng khi nhận `membership.revoked` có đúng `workspace_id`. Hàm phát `member.changed` (`ws:{id}`) và `membership.revoked` ở `backend/armarius/infrastructure/events/workspace_trace.py`. *Đo*: bài mới `backend/tests/test_a_removed_member_stops_hearing.py`: mở luồng `ws:` bằng JWT của B, phát `membership.revoked` cho B → luồng đóng trong 1 giây; phát cho một workspace khác → luồng vẫn mở.

### Giao diện đọc vai từ server

- [x] T010 Giao diện thôi tự suy chủ (R11): bỏ phép suy chủ từ người đăng nhập ở `frontend/src/lib/mappers.ts` và chỗ giữ chỗ `'u1'` ở `frontend/src/pages/Workspaces.tsx`; đọc `my_role` từ `GET /v1/workspaces` vào `frontend/src/store/appStore.ts`. Thêm `frontend/src/lib/permissions.ts` (bảng FR-010 phía giao diện, cùng tên hành động như T004) và `frontend/src/lib/people.ts` (bảng tra id → tên từ `GET /v1/workspaces/{ws}/members`; id không có trong bảng → *Người đã rời*). Hàm gọi API ở `frontend/src/lib/api.ts`. *Đo*: vitest mới `frontend/src/lib/permissions.test.ts` (mọi ô FR-010) và `frontend/src/lib/people.test.ts`; trên stack thật, tài khoản demo vẫn thấy và làm được đúng như trước, chụp màn danh sách workspace.

**Chốt Phase 2**: `backend/tests` xanh toàn bộ; bài quét mọi cửa xanh; chạy lại một vòng dự án của đặc tả 001 trên stack
thật bằng tài khoản demo. Đây là PR thứ nhất.

---

## Phase 3: User Story 1 — Mời một người vào workspace (P1) 🎯 MVP

**Mục tiêu**: A mời email của B và gửi link, B mở link, đăng ký bằng email ấy, nhận lời mời, mở được workspace của A.

**Kiểm độc lập**: quickstart M1–M4.

- [x] T011 [P] [US1] Thực thể `Invitation` ở `backend/armarius/domain/entities/invitation.py` (data-model): trạng thái `pending`/`accepted`/`revoked`, `is_live(now)`, `accept(token, user_email, now)` kiểm token khớp `token_hash` **và** email trùng (so chữ thường), ném lỗi riêng cho *sai email* và *không còn dùng được* (FR-004, cần cả hai); vai chỉ `coordinator` hoặc `member` (FR-003). *Đo*: bài mới `backend/tests/test_invitation_rules.py`: hết hạn đúng 7 ngày, email khác hoa thường vẫn khớp, đúng email mà sai token thì không nhận được, không tạo được lời mời vai owner.
- [x] T012 [US1] Use case lời mời ở `backend/armarius/application/use_cases/members.py` (R3): `invite(ws, inviter, email, role)` (đã là thành viên → `already_member`; còn lời mời `pending` → làm mới token và hạn trên chính dòng ấy; ba trần 10/10 phút mỗi người mời, 50/24 giờ mỗi workspace, 6/24 giờ mỗi email, đếm trên `created_at`), `revoke`, `list_pending(ws)`, `pending_count_for(email)` (chỉ số lượng và hạn gần nhất, FR-004), `accept(token, user)` thêm dòng `workspace_members` trong cùng giao dịch. Không có đường nhận theo id. Token sinh ngẫu nhiên, chỉ lưu SHA-256. Kho ở `backend/armarius/infrastructure/persistence/repositories.py`. *Đo*: bài mới `backend/tests/test_invitations.py`: mời lại không tạo dòng thứ hai và token cũ chết; nhận hai lần lần sau báo đã nhận; quá trần nhận lỗi trần; người nhận có thêm dòng thành viên đúng vai; một tài khoản đúng email mà không có token không nhận được.
- [x] T013 [US1] Cửa lời mời và danh sách thành viên ở `backend/armarius/presentation/api/members.py` và `backend/armarius/presentation/api/invitations.py` (contracts/server-api.md *Thành viên*, *Lời mời*), gắn vào app. `link` dựng từ cùng gốc địa chỉ như `_where_to_approve` (`backend/armarius/presentation/api/daemon.py`; tách hàm dựng gốc ra chỗ dùng chung) và chỉ trả lúc tạo hay làm mới. Sai email → 403 `invitation_for_other_email` không nhắc email của lời mời; hết hạn hay thu hồi → 410 `invitation_gone`; quá trần → 429. (Danh sách thành viên đã có từ T008.) Phát `member.changed` khi tạo, nhận, thu hồi; `invitation.received` tới `patron:{user_id}` nếu email đã có tài khoản, không mang tên workspace (R13). `GET /v1/invitations` chỉ trả `{ pending_count, earliest_expires_at }`. *Đo*: bài mới `backend/tests/test_invitations_api.py` theo từng dòng của contract; bài quét T007 tự quét các cửa mới; M2 bằng API: C gọi `by-token` nhận 403 và thân lỗi không chứa email của B; một tài khoản mới đăng ký bằng email của B gọi `GET /v1/invitations` chỉ thấy số lượng, không thấy tên workspace, id hay người mời; app không có cửa nhận theo id.
- [x] T014 [P] [US1] Trang **Thành viên** `/w/:workspaceId/members` ở `frontend/src/pages/Members.tsx` (contracts/user-surface.md *Màn mới* 1): bảng thành viên, mục *Lời mời đang chờ*, hộp *Mời người* hiện link để chép kèm câu dặn đúng email. Đường dẫn ở `frontend/src/App.tsx`, mục trong nhóm *Đội* ở `frontend/src/components/Sidebar.tsx` và `frontend/src/components/MobileNav.tsx`, link qua `wsHref()`. Nghe `member.changed` qua `frontend/src/lib/sse.ts` để tự đọc lại. Ở phase này mọi người thấy nút mời; T020 ẩn theo vai. *Đo*: Playwright trên stack thật: A mời một email, link hiện và chép được, lời mời có trong mục đang chờ mà không tải lại trang; tự soát như người dùng (bố cục hẹp, bấm sai, email sai dạng).
- [x] T015 [P] [US1] Trang **nhận lời mời** `/invite/:token` ở `frontend/src/pages/AcceptInvitation.tsx` (contracts/user-surface.md *Màn mới* 2): chưa đăng nhập → qua `frontend/src/pages/Login.tsx` (đăng ký hoặc đăng nhập) rồi quay lại đúng link; email trùng → tên workspace, vai, người mời, nút *Vào workspace*; sai email hay hết hạn → câu báo tương ứng. *Đo*: Playwright: một email mới mở link, đăng ký, quay lại trang, nhận, vào thẳng workspace của A; mở link khi đang đăng nhập bằng email khác thì thấy câu sai địa chỉ, không thấy tên workspace.
- [x] T016 [US1] Báo có lời mời trong app (FR-004, contracts/user-surface.md *Màn sửa*): dòng *Bạn có N lời mời đang chờ. Mở link người mời gửi cho bạn để nhận.* ở `frontend/src/pages/Workspaces.tsx` từ `GET /v1/invitations`, nghe `invitation.received`, không hiện tên workspace hay người mời; đăng ký thường mà email có lời mời thì hiện cùng dòng ấy, onboarding đặc tả 003 ở `frontend/src/pages/Onboarding.tsx` chạy như cũ (Edge Cases). *Đo*: Playwright: một tài khoản đăng ký bằng email được mời mà không mở link thấy dòng báo, không thấy tên workspace, không có nút nhận; mở link xong thì nhận được và onboarding không bị chặn.
- [x] T017 [US1] Kiểm trên stack thật quickstart **M1–M4** (SC-001 đo thời gian, M3 sửa `expires_at` bằng SQL trên server dev, M4 chạy T007 và ghi danh sách cửa). Ảnh chụp và câu trả lời API vào PR.
  - *Kết quả 2026-12-05 trên `armarius-preview` dựng từ nhánh `spec005-nen-va-loi-moi`*: M1 từ lúc bấm mời tới lúc người mới vào trong workspace 3,5 giây, không email nào được gửi; M2 người cầm link sai tài khoản thấy *Lời mời này dành cho người khác* không lộ địa chỉ, tài khoản đúng email mà không có link chỉ thấy *Bạn có 1 lời mời đang chờ*; M3 thu hồi và quá hạn (sửa `expires_at` bằng SQL) đều ra *Lời mời không còn dùng được*; M4 bài quét gián tiếp 61 cửa + bài quét theo workspace 33 cửa, người ngoài nhận 401/404 ở mọi cửa. Trang Thành viên tự cập nhật khi có lời mời mới và khi có người vào.

**Chốt US1**: B vào được workspace của A bằng link mời cộng đúng email, không email nào được gửi; người có email mà không có link không vào được; C vẫn nhận *không tìm thấy*.

---

## Phase 4: User Story 2 — Vai trò quyết định ai làm gì (P1)

**Mục tiêu**: ba vai làm đúng bảng FR-010; workspace luôn còn một owner; thành viên rời được.

**Kiểm độc lập**: quickstart M5, M6.

- [x] T018 [US2] Đổi vai, gỡ (chưa có hệ quả R9), rời ở `backend/armarius/application/use_cases/members.py` và `backend/armarius/presentation/api/members.py` (contracts *Thành viên*): coordinator đổi vai giữa coordinator và member, gỡ họ; mọi thao tác dính vai owner chỉ owner; owner cuối cùng hạ vai, rời hay bị gỡ → 409 `last_owner`, kiểm trong cùng giao dịch. Rời và bị gỡ đều phát `member.changed` và `membership.revoked`. `remove_member` để sẵn chỗ gọi các bước hệ quả (T051). *Đo*: bài mới `backend/tests/test_members_roles.py`: K nâng B lên owner → 403 `role_required`; K gỡ A → 403; A là owner duy nhất rời → 409; hai owner cùng hạ nhau trong hai giao dịch song song → còn ít nhất một owner (chạy trên Postgres thật).
  - *Ghi chú 2026-12-05*: luật owner cuối cùng khoá các dòng owner (`SELECT … FOR UPDATE`) trước khi đếm. Đo trên Postgres 16 (`TEST_DATABASE_URL`, cơ sở dữ liệu `armarius_test` tạm trong stack dev): có khoá thì hai owner hạ nhau cùng lúc còn đúng một owner 3/3 lần; bỏ khoá thì đỏ 3/3 lần.
- [x] T019 [US2] Siết vai tối thiểu từng cửa theo FR-010: `PATCH /v1/workspaces/{ws}` mức coordinator, `DELETE /v1/workspaces/{ws}` mức owner, cửa lời mời mức coordinator (đã có ở T013), ở `backend/armarius/presentation/api/workspaces.py`. Cửa máy, agent, dự án theo vai ở các phase US4, US5. *Đo*: bài mới `backend/tests/test_role_matrix.py` (SC-003) gọi mọi dòng FR-010 *đã có cửa* bằng A, K, B và so với bảng trong `membership.py`; các dòng thuộc phase sau đánh dấu `xfail` có lý do, phase ấy gỡ `xfail`.
- [x] T020 [US2] Giao diện theo vai: nút mời, đổi vai, gỡ, thu hồi ở `frontend/src/pages/Members.tsx` chỉ hiện cho vai làm được (qua `permissions.ts`); owner cuối cùng thấy lý do không rời được; nút xoá workspace ở `frontend/src/pages/Workspaces.tsx` chỉ cho owner, workspace còn thành viên khác thì hộp xác nhận (`frontend/src/components/ConfirmDialog.tsx`) bắt gõ đúng tên và nói số người sẽ mất quyền; nhãn *Patron* cứng ở `frontend/src/pages/Account.tsx` thay bằng vai thật trong workspace đang mở (FR-051). Hạ vai thì nút biến mất ngay nhờ `member.changed` (R13). *Đo*: Playwright với ba tài khoản: B không thấy nút quản lý; K thấy mời và gỡ nhưng không thấy nâng owner; A hạ K xuống member trong lúc K đang mở trang → nút của K biến mất không tải lại.
- [x] T021 [US2] Người bị gỡ hay tự rời đang mở workspace (Edge Cases): khi nhận `membership.revoked` hoặc một câu 404 ở workspace đang mở, giao diện đưa về `/workspaces` kèm một câu báo, không treo màn lỗi; ở `frontend/src/store/appStore.ts`, `frontend/src/lib/sse.ts`, `frontend/src/components/Layout.tsx`. *Đo*: Playwright: A gỡ B trong lúc B đang ở trang dự án → B về danh sách workspace với câu báo, workspace của A không còn trong danh sách.
- [x] T022 [US2] Kiểm trên stack thật quickstart **M5, M6**. Ảnh chụp ba vai cạnh nhau vào PR.
  - *Kết quả 2026-12-05 trên `armarius-preview` dựng từ nhánh `spec005-vai-tro`*: M5 qua API — xem dự án: A/K/B đều 200; mời người: A, K 201, B 403; nâng lên owner: A 200, K và B 403; xoá workspace: K và B 403. Giao diện: A thấy nút mời, 4 ô đổi vai, 4 nút gỡ; K thấy nút mời, 3 ô đổi vai, 3 nút gỡ (không có hàng của A); B không thấy nút quản lý nào. M6: owner duy nhất tự hạ vai và rời đều 409 `last_owner`, K gỡ A 403; nút *Rời workspace* của A bị khoá kèm lý do. A hạ K xuống member trong lúc K đang mở trang thì nút mời của K biến mất không tải lại. A gỡ B trong lúc B ở trang dự án thì B về danh sách workspace kèm câu báo. Owner không phải cuối cùng tự hạ vai được ngay trên hàng của mình. Chạy kịch bản hai lần liền để bắt lỗi tin `membership.revoked` cũ được phát lại (đã sửa, xem PR).

**Chốt US2**: các dòng FR-010 về quản lý người và workspace đúng cho cả ba vai, cả ở API lẫn giao diện.

---

## Phase 5: User Story 3 — Hộp thư đi đúng người (P1)

**Mục tiêu**: mỗi dự án có người duyệt; mỗi thư một bản, nhiều người nhận; trả lời một lần là đóng cho cả nhóm.

**Kiểm độc lập**: quickstart M11, M12.

- [x] T023 [US3] Người duyệt dự án và nhóm nhận (R4, R5): thêm `patron_user_id` vào thực thể `backend/armarius/domain/entities/project.py` và mapper; `recipients_for(project, related_agent)` ở `backend/armarius/application/use_cases/access.py` = người duyệt ∪ chủ agent liên quan ∪ owner, bỏ trùng, chỉ gồm thành viên còn trong workspace; rỗng thì trả các owner và log lý do (FR-034). Tạo dự án ghi người tạo làm người duyệt (`backend/armarius/application/use_cases/projects.py`). *Đo*: bài mới `backend/tests/test_who_gets_the_letter.py`: một người ở ba vai chỉ xuất hiện một lần; chủ agent đã rời không có trong nhóm; dự án không có ai hợp lệ → các owner và một dòng log.
- [x] T024 [US3] Thư nhiều người nhận (R4): `InboxItem` ở `backend/armarius/domain/entities/inbox_item.py` thay `recipient_user_id` bằng `recipient_user_ids` và thêm `answered_by_user_id`; kho ở `backend/armarius/infrastructure/persistence/repositories.py` ghi và đọc qua `inbox_recipients` (liệt kê theo người, đếm huy hiệu theo người, FR-032); chống trùng tra theo dự án cộng loại thư (và đầu việc khi có), không theo người. Đóng thư bằng `UPDATE … WHERE status = 'pending'`; không đóng được → `already_answered` (409). `backend/armarius/application/use_cases/inbox.py`: liệt kê theo người gọi, trả lời ghi `answered_by_user_id` từ phiên. *Đo*: bài mới `backend/tests/test_inbox_recipients.py`: một thư ba người nhận, mỗi người đếm một; một người trả lời → cả ba thấy đã đóng, ghi đúng người; `backend/tests/test_inbox_api.py`, `test_inbox_reminders.py` sửa theo kiểu mới và xanh.
- [x] T025 [US3] Mọi chỗ gửi thư đi qua `recipients_for` với *agent liên quan* đúng bảng R4: `backend/armarius/application/use_cases/approvals.py` (ký nhận: agent được giao), `plans.py` (bối cảnh, kế hoạch, chuyển đợt, tóm tắt đợt: Trưởng dự án), `projects.py` (thay đổi lớn, ngoài phạm vi: Trưởng dự án), `recovery.py` (leo thang đầu việc: agent được giao; leo thang cấp dự án và Trưởng dự án ngoại tuyến: Trưởng dự án), `tasks.py` (~1423). Bỏ ba chuỗi suy luận người nhận cũ (*người xếp ghế → người tạo → chủ*, `created_by_user_id`), kể cả nhánh *cột trống thì bỏ qua*. *Đo*: `backend/tests/test_approval_routing.py`, `test_escalation.py`, `test_recovery_ladder.py`, `test_plan_api.py`, `test_project_phases.py` sửa kỳ vọng sang nhóm nhận và xanh; bài mới trong `backend/tests/test_who_gets_the_letter.py`: dự án cũ không có người tạo vẫn có thư tới owner (FR-034).
- [x] T026 [US3] Ai trong nhóm cũng ký được (FR-031): bỏ `not_the_signing_patron` ở `backend/armarius/presentation/api/tasks.py` (~169) và `backend/armarius/shared/errors.py`; bỏ phép tìm *người ký* theo ghế (`ResponsiblePatronUnknown`, `backend/armarius/application/use_cases/approvals.py` ~150) thay bằng kiểm *người gọi nằm trong nhóm nhận của thư ký nhận*; công tắc *tự duyệt* (`backend/armarius/domain/entities/auto_approval.py` và kho) khoá theo dự án, chỉ người duyệt bật tắt. Ký nhận vẫn đòi hiện vật (Hiến pháp II). *Đo*: `backend/tests/test_auto_approval.py`, `test_done_gate_still_holds_under_daemon.py` xanh; bài mới trong `backend/tests/test_inbox_recipients.py`: chủ agent ký được; một member ngoài nhóm ký → 404; A và B ký song song trên Postgres thật → một thành công, một `already_answered`, đầu việc chỉ chuyển trạng thái một lần; `test_role_matrix.py` gỡ `xfail` dòng *Nhận mọi thư chờ duyệt của workspace*.
- [x] T027 [US3] Tin đẩy theo từng người nhận (Hiến pháp IV): `inbox.changed` phát tới `patron:{user_id}` của mọi người trong nhóm khi tạo, trả lời, tính lại nhóm (`backend/armarius/application/use_cases/approvals.py` ~569 và các chỗ gửi khác). *Đo*: bài mới trong `backend/tests/test_inbox_recipients.py` nghe `patron:` của A và B trên bus thật: tạo thư → cả hai nhận; B trả lời → cả hai nhận.
- [x] T028 [US3] Cửa đổi người duyệt `PATCH /v1/projects/{id}/patron` ở `backend/armarius/presentation/api/projects.py` (contracts *Dự án*): owner hoặc người duyệt hiện tại; người được chọn phải là thành viên; nhóm nhận của thư đang chờ trong dự án tính lại (FR-033). `ProjectOut` thêm `patron_user_id`. Phát `project.patron_changed` trên `project:{id}` và `ws:{id}` (hàm phát ở `backend/armarius/infrastructure/events/workspace_trace.py`). *Đo*: bài mới `backend/tests/test_project_patron.py`: member không phải người duyệt đổi → 403 `role_required`; đổi sang người ngoài → 404; đổi xong thư đang chờ có người duyệt mới trong nhóm nhận; nghe `project:{id}` trên bus thật thấy đúng một tin `project.patron_changed` (Hiến pháp IV).
- [x] T029 [US3] Giao diện Hộp thư và dự án (contracts/user-surface.md): thư ghi *Gửi tới: …* (tên qua `people.ts`, đánh dấu *chủ agent*, *owner*) và người đã trả lời ở `frontend/src/components/inbox/InboxDetail.tsx`; trả lời trễ hiện câu `already_answered` thay vì lỗi chung ở `frontend/src/components/inbox/EscalationActions.tsx`, `PhaseDecisionActions.tsx` và nút ký nhận; dòng *Người duyệt: …* đổi được cho owner và người duyệt ở `frontend/src/components/project/ProjectHeader.tsx`, tự cập nhật khi nhận `project.patron_changed`. Huy hiệu đếm theo người (`frontend/src/pages/Inbox.tsx`, chỗ đếm ở `frontend/src/components/Navbar.tsx` hay `TopBar.tsx`); Đài quan sát không đổi (FR-032). *Đo*: Playwright: A và B cùng mở một thư, B ký → thư của A tự chuyển sang đã trả lời có tên B, huy hiệu của A giảm.
  - *Làm khác bản viết (2026-12-05)*: `projects.patron_user_id` để **cho phép rỗng**, không phải *không null* như data-model: dự án do hệ thống hay bài kiểm dựng không có người tạo, và FR-034 đã nói dự án ấy làm gì (thư tới các owner, kèm một dòng log). `inbox_items.recipient_user_id` chuyển sang cho phép rỗng và thôi được ghi; bỏ cột ở đợt 2. Công tắc tự duyệt giữ cột `user_id` để ghi *ai bật tắt lần cuối*.
  - *Làm khác bản viết (2026-12-05)*: `already_answered` có ở hai cửa trả lời *chính thư*: ký nhận và trả lời leo thang (cả *Tôi đã xử lý xong*). Thư kế hoạch, chuyển giai đoạn, mở đợt mới thì câu trả lời là một thao tác trên dự án. Thư ấy đóng với tên người quyết, còn người quyết sau gặp lời từ chối của chính thao tác (ví dụ giai đoạn đã chuyển rồi), không phải `already_answered`.
  - *Kết quả 2026-12-05*: bài mới `test_who_gets_the_letter.py` (8), `test_inbox_recipients.py` (7, gồm bài đua ký trên Postgres), `test_project_patron.py` (7), `test_inbox_recipients_migration.py` (2). Dòng *Nhận mọi thư chờ duyệt của workspace* trong `test_role_matrix.py` đã gỡ `xfail` và xanh. Trên Postgres 16 (`armarius_test` tạm trong stack dev): A và B ký cùng lúc → một thành công, một `already_answered`, đúng một chữ ký của người, qua 3/3 lần. Bỏ điều kiện `WHERE status = 'pending'` thì đỏ 3/3. Migration lên, xuống, lên trên Postgres sạch; trên dữ liệu dev thật 12/12 thư cũ giữ người nhận, 2/2 dự án có người duyệt.
  - *Kết quả 2026-12-05 trên `armarius-preview` dựng từ nhánh `spec005-hop-thu`* (thư ký nhận dựng qua dịch vụ thật của server, agent của B, không chạy agent): A và B cùng mở một thư, B bấm *Công nhận* → thư của A tự chuyển sang *Đã trả lời: Bình Viên*, số thư chờ của A từ 2 xuống 1, K không thấy thư. Trang của B không nghe được tin đẩy mà A ký trước → B bấm thì hiện *Đã có người khác trong nhóm trả lời thư này rồi.*, thư chuyển sang *Đã trả lời: An Chủ*. Đầu trang dự án: A (owner) có ô đổi người duyệt, B và K chỉ đọc tên. Công tắc tự duyệt chỉ bật được cho người duyệt. A đổi người duyệt sang K → đầu trang của K tự đổi, không tải lại.
- [x] T030 [US3] Kiểm trên stack thật quickstart **M11, M12** với agent thật chạy bằng `claude`. Ảnh chụp Hộp thư của A, B, owner và log thư vào PR.
  - *Kết quả 2026-12-05 trên `armarius-preview` dựng từ nhánh `spec005-hop-thu`*, daemon bật bằng `env -i` với cấu hình riêng `~/.armarius/daemon-us3.json` (liên kết cũ không đụng tới), máy do B duyệt vào workspace của A, hai agent của B chạy `claude_code` 2.1.333 với model haiku: Trưởng dự án Lucius và thợ Brutus. A lập dự án *Lời chào*, A trả bối cảnh và kế hoạch trống, Lucius nộp lại hai hạng mục, A duyệt; người duyệt chuyển sang K. Tổng 13 lượt chạy thật.
    - **M11**: Lucius chấm đạt LOIC-1 → thư ký nhận tới đúng K (người duyệt), B (chủ agent), A (owner). Cả ba mở thư; B bấm *Công nhận* → LOIC-1 *xong*, thư của K và A tự chuyển sang *Đã trả lời: Bình Viên*, một chữ ký người (B). Thư duyệt bối cảnh và kế hoạch cũng tới A và B (chủ của Trưởng dự án), đóng cho cả hai với tên A.
    - **M12**: LOIC-2, A và B bấm ký cùng lúc, hai yêu cầu tới server cách nhau 45 ms → A 200, B 409 `already_answered`, màn của B báo *Đã có người khác trong nhóm trả lời thư này rồi.* và chuyển sang *Đã trả lời: An Chủ*; đúng một chữ ký người, đầu việc sang *xong* một lần.
    - *Chỗ hở tìm thấy và sửa trong PR này*: trang duyệt máy cho người thuộc nhiều workspace hiện hai dòng *Personal* giống hệt nhau. Ô chọn giờ ghi thêm *Chủ: …* với workspace không phải của mình.
    - *Chỗ hở ghi lại, chưa sửa*: Trưởng dự án dùng haiku nộp bối cảnh và kế hoạch trống ở lượt đầu, và khi kế hoạch bị trả lại thì chỉ nộp lại kế hoạch, quên bối cảnh, phải nhắc qua chat. Đây là chất lượng chỉ dẫn cho Trưởng dự án, không thuộc đặc tả 005.

**Chốt US3**: không còn đường nào gửi thư tới đúng một người hay bỏ qua thư vì thiếu người nhận.

---

## Phase 6: User Story 4 — Agent có chủ, chủ quyết ai được dùng (P2)

**Mục tiêu**: agent mới riêng của người tạo; chỉ ai `can_run` mới giao việc, xếp ghế, nhắc tên, chat được.

**Kiểm độc lập**: quickstart M7, M8.

- [x] T031 [US4] Chủ, mức truy cập, tạm ngừng trên thực thể `backend/armarius/domain/entities/marius.py` (`owner_user_id` UUID, `access`, `granted_user_ids`, `suspended_at`) và mapper, kho (`marius_access_grants`); `can_run(user_id, marius)` ở `backend/armarius/application/use_cases/access.py` đúng R6: chủ, hoặc `workspace` và là thành viên, hoặc `selected` và có trong danh sách; agent tạm ngừng thì không ai chạy được; vai không mở thêm gì. *Đo*: bài mới `backend/tests/test_agent_access.py`: ma trận chủ / owner / member × ba mức × tạm ngừng; owner không chạy được agent `private` của B.
- [x] T032 [US4] Tạo agent ghi chủ và mức (FR-020, FR-021): `AgentService.create` ở `backend/armarius/application/use_cases/enrollment.py` lấy người gọi làm chủ, `access = private`; người chủ nhà Livia ở `backend/armarius/application/use_cases/workspace_agent.py` lấy `access = workspace` (R6). *Đo*: `backend/tests/test_create_agent.py` thêm ca: agent mới có chủ là người tạo và `private`; workspace mới có Livia `workspace`.
- [x] T033 [US4] Cửa agent (contracts *Agent*, *Sửa*): `GET /v1/workspaces/{ws}/mariuses` thêm `owner_user_id`, `access`, `can_run`, `suspended` đọc lời cấp quyền **một** truy vấn cho cả trang; `PATCH …/mariuses/{id}/access` chỉ chủ agent (owner cũng bị 403); sửa cấu hình agent của người khác chỉ owner (FR-010, FR-022), member và coordinator sửa được agent của chính mình. Đổi mức truy cập phát `marius.access_changed` trên `ws:{id}` (hàm phát ở `backend/armarius/infrastructure/events/workspace_trace.py`, dùng lại ở T051, T052). Ở `backend/armarius/presentation/api/workspaces.py`, `backend/armarius/application/use_cases/mariuses.py`, `backend/armarius/presentation/schemas.py`. *Đo*: `backend/tests/test_mariuses_api.py` thêm ca theo contract; đếm câu SQL khi liệt kê 20 agent không tăng theo số agent; `test_role_matrix.py` gỡ `xfail` dòng *Sửa cấu hình agent của người khác*; đổi mức truy cập thì nghe `ws:{id}` thấy đúng một tin `marius.access_changed`.
- [x] T034 [US4] Kiểm `can_run` ở năm đường *chạy* (R6), lỗi 403 `agent_not_runnable`: giao đầu việc (`backend/armarius/application/use_cases/tasks.py`), xếp ghế và đặt Trưởng dự án (`backend/armarius/application/use_cases/seats.py`, `projects.py`), nhắc tên trong bình luận (`backend/armarius/application/use_cases/threads.py`: `@tên` không chạy được thì không đánh thức và trả lỗi), chat với agent (`backend/armarius/application/use_cases/agent_chat.py`). Chat với Trưởng dự án theo luật riêng ở T046. *Đo*: bài mới `backend/tests/test_only_runnable_agents_answer.py`: A gọi API của cả bốn đường với agent `private` của B → 403 `agent_not_runnable`, không lượt chạy nào được tạo; B đổi sang `workspace` → A làm được.
- [x] T035 [US4] Việc agent tự khởi xướng (FR-024): cửa gọi ngược ở `backend/armarius/presentation/api/agent.py` mà Trưởng dự án dùng để tạo đầu việc có người làm (`POST /agent/projects/{id}/tasks`), giao lại (`/tasks/{id}/request`, `/tasks/{id}/handback`), và đường kế hoạch được duyệt tự xếp ghế (`backend/armarius/application/use_cases/plans.py`) kiểm `can_run(project.patron_user_id, agent_đích)`; từ chối bằng mã tiếng Anh `agent_not_runnable` (Hiến pháp VII). Rà cả `orchestrator.py` và `wake_engine.py` xem còn đường nào giao việc cho agent khác. *Đo*: bài mới `backend/tests/test_the_leader_borrows_the_patrons_rights.py`: Trưởng dự án của dự án do A duyệt giao việc cho agent `private` của B → bị từ chối, không đầu việc nào được giao; B mở cho A → được.
- [x] T036 [P] [US4] Ô chọn agent chỉ liệt kê `can_run` (FR-023): giao việc và xếp ghế ở `frontend/src/pages/ProjectBoard.tsx`, `frontend/src/pages/CreateProject.tsx`, `frontend/src/pages/Roster.tsx`; gợi ý `@tên` ở `frontend/src/components/SuggestBox.tsx`; nút chat ở `frontend/src/components/agent/AgentChatDrawer.tsx`. Danh bạ `frontend/src/pages/Directory.tsx` vẫn hiện mọi agent cho owner quản lý, kèm nhãn chủ. Nghe `marius.access_changed` qua `frontend/src/lib/sse.ts` để đọc lại danh sách agent. *Đo*: Playwright: A không thấy agent `private` của B ở mọi ô chọn, vẫn thấy ở danh bạ; A đang mở ô chọn, B đổi agent sang `workspace` → agent hiện trong ô chọn của A không cần tải lại trang.
- [x] T037 [P] [US4] Khối *Ai được dùng agent này* ở tab Thiết lập (`frontend/src/components/agent/SettingsTab.tsx`, `SettingsSection.tsx`; contracts/user-surface.md): ba mức, chọn người khi *vài người*; chỉ chủ agent sửa được, người khác thấy chỉ đọc kèm tên chủ; owner thấy và sửa cấu hình nhưng khối này chỉ đọc. *Đo*: Playwright: B đổi agent sang *vài người* chọn K → K thấy agent trong ô chọn, A không thấy; A mở trang agent thấy khối chỉ đọc.
- [x] T038 [US4] Kiểm trên stack thật quickstart **M7, M8** (M8 bằng Trưởng dự án thật chạy `claude`). Ảnh chụp và câu trả lời API vào PR.
  - *Làm khác bản viết (2026-12-05)*: `mariuses.owner_user_id` vẫn là chuỗi, không đổi sang UUID FK: mọi cột *người* khác thời này đều là chuỗi, luật đọc qua một hàm. Danh sách người được cấp nằm ở kho riêng `marius_grants`, không nằm trên thực thể. Đổi mức truy cập của agent không phải của mình trả 403 `agent_owner_only` thay vì `role_required` như contract: người bị từ chối có khi chính là owner, nên câu *cần vai owner* sai với họ. Hai cửa của người (tạo đầu việc, bình luận) chuyển sang lấy danh tính từ phiên thay vì thân yêu cầu, vì không thế thì bỏ trống trường đó là lách được cổng — phần này giao với T044. Không có ô gợi ý `@tên` nào trên giao diện (`SuggestBox` là ô gợi ý model), nên lọc `@tên` chỉ ở server. Không có đường kế hoạch được duyệt tự xếp ghế; rà `orchestrator.py`, `wake_engine.py`, `recovery.py`: chỉ `create` và `assign_within` ghi người làm, cả hai đã có cổng. Dự án không có người duyệt thì việc agent khởi xướng được cho qua kèm một dòng log (như trước khi có quyền để mượn). `make_agent` trong bài kiểm mặc định *cả workspace*; bài nào nói về quyền thì truyền `access="private"`.
  - *Kết quả 2026-12-05*: bài mới `test_agent_access.py` (12, gồm ma trận A/K/B/C × ba mức × tạm ngừng và bài đếm câu SQL: 20 agent cùng số câu với 2), `test_only_runnable_agents_answer.py` (2: sáu đường — tạo đầu việc có người làm, giao lại, xếp vào dự án, xếp Trưởng dự án, nhắc tên, chat — đều 403 và không đặt lệnh đánh thức nào; B mở thì A làm được), `test_the_leader_borrows_the_patrons_rights.py` (3), `test_agent_access_migration.py` (2). Dòng *Sửa cấu hình agent của người khác* trong `test_role_matrix.py` đã gỡ `xfail`. Migration lên, xuống, lên trên Postgres sạch; trên dữ liệu dev 22/22 agent cũ thành *cả workspace* và có chủ.
  - *Kết quả trên `armarius-preview` dựng từ nhánh `spec005-quyen-agent`*: **M7** — B tạo Xena (mặc định *chỉ mình tôi*); A đọc danh sách thấy Xena `can_run = false`; A tạo đầu việc giao Xena và chat với Xena qua API → 403 `agent_not_runnable`; A đổi quyền của Xena → 403 `agent_owner_only`. Playwright: danh bạ của A ghi *Chủ agent: Bình Viên · Chỉ mình tôi · Chưa mở cho bạn*; ô *Thêm agent* của A không có Xena, của B có; nút *Chat* của A bị khoá; khối *Ai được dùng agent này* của A chỉ đọc. B chọn *Vài người* là K → ô chọn của K có Xena, của A không; B chọn *Cả workspace* → ô chọn A đang mở có Xena ngay, không tải lại. **M8** — daemon bật lại bằng `env -i`, Trưởng dự án Lucius (haiku) chạy thật trên dự án A duyệt, A nhắn giao việc cho Xena → lệnh của Lucius nhận 403 `agent_not_runnable` bằng tiếng Anh, Lucius chép nguyên văn cho A, không đầu việc nào được tạo. Daemon đã tắt sau khi đo.

**Chốt US4**: SC-005 đạt ở cả ba đường: giao diện, API, qua Trưởng dự án.

---

## Phase 7: User Story 5 — Máy thuộc người thêm nó (P2)

**Mục tiêu**: chỉ chủ máy và owner đặt agent lên runtime của máy; owner dọn được máy của người khác.

**Kiểm độc lập**: quickstart M9, M10.

- [x] T039 [US5] Luật máy ở cổng chỗ đặt (R7, FR-025): `SqlPlacementRepository.get` ở `backend/armarius/infrastructure/daemon/placement.py` nhận thêm id người gọi và cờ *người gọi là owner*, trả *không dùng được* khi máy của chỗ làm không thuộc người gọi và người gọi không là owner. Truyền id người gọi từ `AgentService.create` (`backend/armarius/application/use_cases/enrollment.py`), đổi chỗ làm của agent (`mariuses.py`), `place_host` (`backend/armarius/application/use_cases/workspace_agent.py`) dưới dạng id người dùng, không có chữ `machine` ở tầng nghiệp vụ. *Đo*: bài mới `backend/tests/test_only_the_machine_owner_or_an_owner_places_agents.py`: K tạo agent trên chỗ làm của máy B → lỗi *chỗ đặt không dùng được* đúng như hôm nay, thân lỗi không nhắc B; A làm được; B làm được; guard hiến pháp xanh.
- [x] T040 [US5] Ô chọn runtime lọc theo luật (FR-027, R7): `list_workplaces` ở `backend/armarius/presentation/api/workspaces.py` (~214) và `backend/armarius/infrastructure/daemon/workplaces.py` chỉ trả chỗ làm người gọi dùng được; thêm `machine_owner_name`, `on_someone_elses_machine`. Danh sách máy của chủ máy liệt kê mọi agent đang đặt trên máy mình, kể cả agent owner đặt (FR-026). *Đo*: `backend/tests/test_daemon_workplaces.py` thêm ca: K không thấy chỗ làm của máy B; A thấy kèm `on_someone_elses_machine = true` và tên B; B thấy agent A đặt trên máy mình.
- [x] T041 [US5] Quyền với máy (FR-010, FR-028): đổi tên, đặt trần, gỡ máy ở `backend/armarius/presentation/api/workspaces.py` và `backend/armarius/presentation/api/daemon.py`: chủ máy làm với máy mình, owner làm với mọi máy; còn lại 403 `role_required`. Duyệt mã nối máy (`daemon.py` ~820) mức member, máy thuộc người duyệt. *Đo*: bài mới trong `backend/tests/test_a_machine_can_be_taken_out_of_a_workspace.py`: K gỡ máy của B → 403; A gỡ → được; `test_role_matrix.py` gỡ `xfail` dòng *Đổi tên, gỡ máy của người khác* và *Đặt agent lên máy của người khác*.
- [x] T042 [P] [US5] Giao diện máy và runtime: `frontend/src/components/agent/RuntimePicker.tsx` và `HostRuntimeChooser.tsx` chỉ hiện runtime dùng được; dòng trên máy người khác ghi *Máy của Lan — agent chạy bằng máy và tài khoản CLI của Lan* (FR-026); `frontend/src/pages/Machines.tsx` hiện chủ máy, nút đổi tên và gỡ theo luật T041. *Đo*: Playwright: K mở ô chọn không thấy máy của B; A thấy dòng cảnh báo đúng tên B; B thấy agent A đặt trên máy mình.
- [x] T043 [US5] Kiểm trên stack thật quickstart **M9, M10** với daemon thật của B (một `-config` tạm, chạy bằng `env -i` như daemon dev; không thay daemon dev đang chạy mà không báo). Ảnh chụp vào PR.
  - *Làm khác bản viết (2026-12-05)*: luật nằm trong `SqlPlacementRepository.get(…, for_user_id=…)` và kho tự đọc vai owner từ bảng thành viên, nên tầng nghiệp vụ chỉ truyền id người gọi, không truyền cờ *là owner*. Chỗ làm không dùng được trả `placement_not_ready` với lý do `not_on_your_machine`, không nhắc máy của ai. Không có cửa đổi tên máy (hôm nay máy tự khai tên), nên T041 gắn luật cho đặt trần và gỡ máy. Đổi chỗ làm của agent không có cửa nào (FR-007: chỗ làm cố định suốt đời), nên `mariuses.py` không cần sửa. Bài kiểm gom vào một tệp mới `test_only_the_machine_owner_or_an_owner_places_agents.py` thay vì rải sang `test_daemon_workplaces.py` và `test_a_machine_can_be_taken_out_of_a_workspace.py`. Helper `invite_agent` của bài kiểm giờ dựng máy thuộc chính người tạo agent.
  - *Kết quả 2026-12-05*: bài mới 4 ca (B và A đặt được lên máy B, K bị từ chối không nhắc B; ô chọn runtime của K không có máy B, của A có kèm tên B và cờ; B thấy agent A đặt lên máy mình; K không đặt trần, không gỡ được máy B, A gỡ được, C nhận 404). Ba dòng máy trong `test_role_matrix.py` đã gỡ `xfail`: bảng quyền 30 dòng qua, chỉ còn *nhận lại agent* chờ Phase 9.
  - *Kết quả trên `armarius-preview` dựng từ nhánh `spec005-may`, daemon thật của B (`daemon-us3.json`, `env -i`)*: **M9** — ô chọn runtime của K rỗng, API tạo agent của K trên máy B → 400 `placement_not_ready` (`not_on_your_machine`), không nhắc B; hộp *Tạo agent* của K bảo nối máy của chính mình. **M10** — A thấy ba runtime của máy B, mỗi dòng ghi *Máy của Bình Viên — agent chạy bằng máy và tài khoản CLI của Bình Viên.*; A tạo agent Anna trên máy B; trang Máy của B ghi *Máy của bạn* và có Anna; trang Máy của K ghi *Máy của Bình Viên*, không có nút gỡ, không đặt được trần. Daemon đã tắt sau khi đo.

**Chốt US5**: SC-008 đạt ở giao diện và API.

---

## Phase 8: User Story 6 — Biết ai đã làm gì, và chat có tên người nói (P3)

**Mục tiêu**: mọi thứ người làm ghi từ phiên; chat Trưởng dự án là khung chung của người duyệt và chủ Trưởng dự án
(FR-040, FR-041).

**Kiểm độc lập**: quickstart M15, M16.

- [ ] T044 [US6] Danh tính từ phiên (FR-050, R10): bỏ `created_by_user_id` (`backend/armarius/presentation/schemas.py` ~166, ~577) và `author_user_id` (~722, ~731) khỏi schema vào; điền từ `CurrentUser` ở cửa tạo đầu việc, bình luận (`backend/armarius/presentation/api/tasks.py`, `projects.py`), duyệt kế hoạch và bối cảnh (`plans.decided_by_user_id`, `project_contexts.approved_by_user_id`), ký nhận (`task_approvals.signer_user_id`), nhật ký đầu việc (`task_logs.actor_user_id`), duyệt hay bác đầu việc Trưởng dự án đề xuất (`backend/armarius/presentation/api/leader_chat.py`). *Đo*: bài mới `backend/tests/test_who_did_it_comes_from_the_session.py`: B gửi bình luận tự khai tác giả là A → ghi B; mọi bản ghi tạo trong bài có người làm khác rỗng (SC-007).
- [ ] T045 [US6] Chat với agent ghi người nói: mỗi tin của người trong transcript `agent_chat` (`backend/armarius/domain/entities/agent_chat.py`, `backend/armarius/application/use_cases/agent_chat.py`) thêm `author_user_id`; dòng gửi agent kèm tên người nói bằng khung tiếng Anh *"From <name>:"* (`backend/armarius/domain/services/agent_chat_prompt.py`, Hiến pháp VII). *Đo*: `backend/tests/` bài chat agent đang có thêm ca: A và K (cùng `can_run`) nhắn vào một khung, transcript có hai tác giả, prompt chứa đúng hai tên.
- [ ] T046 [US6] Chat với Trưởng dự án (FR-040, R8): thay `_require_owned_project` ở `backend/armarius/presentation/api/leader_chat.py` bằng luật *người duyệt dự án hoặc chủ agent Trưởng dự án*, cả cửa đọc lẫn cửa gửi; người khác nhận 404 (không lộ cuộc chat). Transcript (`backend/armarius/domain/entities/leader_chat.py`, `backend/armarius/application/use_cases/leader_chat.py`) thêm `author_user_id` mỗi tin người; dòng gửi agent *"From <name> (project patron):"* hoặc *"(owner of this agent)"*; prompt hệ thống ở `backend/armarius/domain/services/leader_chat_prompt.py` đổi *the patron* thành *the people responsible for this project* kèm danh sách tên. *Đo*: `backend/tests/test_leader_chat_api.py`, `test_leader_chat_prompt.py`, `test_integration_leader_chat.py` thêm ca: owner không phải người duyệt nhận 404; người duyệt và chủ Trưởng dự án cùng nhắn, transcript có hai tác giả.
- [ ] T047 [US6] Đến lượt ai (FR-041): lỗi 409 *đang chờ agent trả lời* ở cả hai loại chat thêm `params.turn_held_by` (tên người đang chờ); giữ nguyên một người một lượt. *Đo*: bài trong `backend/tests/test_leader_chat_api.py`: A nhắn, B nhắn ngay sau → 409 có tên A.
- [ ] T048 [P] [US6] Giao diện tên người làm (FR-051): tên cạnh bình luận `frontend/src/components/task/TaskComment.tsx`, nhật ký đầu việc `TraceEventCard.tsx`, quyết định trong Hộp thư, bong bóng chat `frontend/src/components/chat/ChatBubbles.tsx`; *Người đã rời* cho id không còn trong `people.ts`; `frontend/src/components/LeaderChatWidget.tsx` ẩn bong bóng với người không được phép; câu *Đang chờ Trưởng dự án trả lời Lan* từ `turn_held_by` ở `LeaderChatPanel.tsx`, `frontend/src/components/agent/AgentChatPanel.tsx`. *Đo*: Playwright: A và B cùng mở chat Trưởng dự án thấy một mạch có tên; K không thấy bong bóng; B nhắn khi đang tới lượt A thì thấy tên A.
- [ ] T049 [US6] Kiểm trên stack thật quickstart **M15, M16** với Trưởng dự án thật chạy `claude`; xác nhận trong `run_events` rằng prompt gửi agent có dòng *From …*. Ảnh chụp vào PR.

**Chốt US6**: SC-007 đạt; chat Trưởng dự án đúng FR-040, FR-041.

---

## Phase 9: User Story 2 (phần hai) — Hệ quả khi gỡ thành viên

**Mục đích**: FR-015 tới FR-017 và FR-033, R9. Đặt sau US3, US4, US5 vì dùng cả ba. Mỗi bước dùng lại một đường đã có.

**Kiểm độc lập**: quickstart M13, M14; SC-004.

- [ ] T050 [US2] Agent tạm ngừng coi như ngoại tuyến (R9): agent có `suspended_at` đi thẳng vào `agent_went_offline` (`backend/armarius/application/use_cases/recovery.py` ~918) để đầu việc nó giữ theo thang leo; cổng nhận việc của daemon (`backend/armarius/infrastructure/daemon/claim.py`) không giao lượt mới cho agent tạm ngừng; ô chọn đã loại nhờ `can_run` (T031). **Lượt chạy đang chạy** của agent tạm ngừng bị huỷ có lý do (FR-016): luồng *agent ngoại tuyến* hôm nay chỉ xử lý đầu việc, không huỷ lượt chạy, nên phải thêm bước này. Dùng lại đường huỷ đang có: bỏ quyền giữ lượt (`RunClaimModel`) và ghi lượt là huỷ kèm lý do; nhịp tim kế tiếp của daemon nhận lượt ấy trong danh sách `cancel` (`backend/armarius/infrastructure/daemon/workplaces.py`, *Heartbeat*) và dừng tiến trình. Bước huỷ đi qua một cổng không mang chữ `machine` ở tầng nghiệp vụ. *Đo*: bài mới `backend/tests/test_a_suspended_agent_is_offline.py`: tạm ngừng agent đang giữ đầu việc → đầu việc đi đúng nhánh như agent ngoại tuyến (so với `test_daemon_death_reuses_the_offline_flow.py`); daemon claim không nhận lượt của nó; lượt đang chạy chuyển sang huỷ có lý do và nhịp tim kế tiếp của máy trả lượt ấy trong `cancel`.
- [ ] T051 [US2] `remove_member` đủ bước (FR-016, bảng R9) ở `backend/armarius/application/use_cases/members.py`, gọi từ cả *gỡ* lẫn *rời*: máy của người ấy trong workspace → `forget_machine` (`backend/armarius/infrastructure/daemon/cleanup.py` ~89, gọi qua một cổng không mang chữ `machine` ở tầng nghiệp vụ); agent người ấy làm chủ → đặt `suspended_at` rồi T050; Livia → chủ chuyển sang một owner còn lại, không tạm ngừng (FR-017); lượt chat người ấy đang chờ → huỷ có lý do; dự án họ duyệt → người duyệt chuyển sang một owner, phát `project.patron_changed`; agent đổi chủ hay tạm ngừng → phát `marius.access_changed`; xoá họ khỏi `inbox_recipients` và tính lại nhóm nhận mọi thư đang chờ (FR-033, không thư nào bị xoá); phát `membership.revoked`. *Đo*: bài mới `backend/tests/test_remove_member.py` dựng B có máy chở agent của K, agent riêng đang giữ việc, một dự án B duyệt có thư chờ, một lượt chat đang chờ: sau khi gỡ, agent của K *chưa có chỗ làm*, agent của B tạm ngừng, thư có người duyệt mới trong nhóm, 0 thư mất (SC-004), bình luận của B còn nguyên tác giả (FR-015).
- [ ] T052 [US2] Cửa nhận lại agent `POST /v1/workspaces/{ws}/mariuses/{id}/take-over` (contracts *Agent*): chỉ owner; agent đang tạm ngừng hoặc chủ đã rời → chủ mới là người gọi, bỏ `suspended_at`, giữ mức truy cập, chỉ dẫn, skill, lịch sử; nhóm nhận của thư liên quan tính lại; phát `marius.access_changed`. Ở `backend/armarius/presentation/api/workspaces.py`, `backend/armarius/application/use_cases/mariuses.py`. *Đo*: bài trong `backend/tests/test_remove_member.py`: K gọi → 403 `role_required`; A gọi → agent chạy lại được, chỉ dẫn và skill giữ nguyên; `test_role_matrix.py` gỡ `xfail` dòng *Nhận lại agent*.
- [ ] T053 [P] [US2] Giao diện agent tạm ngừng: dải báo *chủ đã rời workspace* và nút *Nhận lại* cho owner ở `frontend/src/pages/AgentDetail.tsx`; nhãn tạm ngừng ở `frontend/src/pages/Directory.tsx`, `frontend/src/pages/Observatory.tsx` (dùng trạng thái ngoại tuyến sẵn có, không thêm bố cục mới). *Đo*: Playwright: sau khi gỡ B, A thấy dải báo trên agent của B, bấm *Nhận lại*, agent về trạng thái thường.
- [ ] T054 [US2] Kiểm trên stack thật quickstart **M13, M14** (B đang mở trang workspace lúc bị gỡ; agent của B đang giữ việc thật). Ảnh chụp, log và kết quả SC-004 vào PR.

**Chốt Phase 9**: gỡ một người không để lại máy mồ côi, thư mất, hay luồng sự kiện còn nghe.

---

## Phase 10: Polish & Cross-Cutting

- [ ] T055 [P] Tài liệu người dùng: trang mới `docs/members.md` (mời người, ba vai, quyền agent, máy, Hộp thư nhiều người nhận, gỡ và nhận lại agent); sửa `docs/agents.md` (chủ và mức truy cập), `docs/machines-and-daemon.md` (máy thuộc người thêm, owner đặt được agent), `docs/inbox.md` (nhóm nhận, trả lời một lần); thêm mục vào `docs/README.md`. Trang tài liệu trong app đọc từ `frontend/src/lib/docs.ts` nếu cần đăng ký trang mới. *Đo*: mở trang tài liệu trong app trên stack thật, link giữa các trang không gãy.
- [ ] T056 [P] Quét i18n tiếng Việt (Hiến pháp VI): mọi chuỗi mới ở Phase 3–9 qua i18n, đủ dấu, không còn chữ *Patron* cứng nào nói về vai của người; tên vai đúng bảng R12. *Đo*: `rg` chuỗi tiếng Anh cứng trong các tệp đã sửa ở `frontend/src/` không ra kết quả mới; bài cùng-bộ-khoá xanh.
- [ ] T057 Kiểm migration trên bản sao dữ liệu máy dev, quickstart **M17** (FR-060, SC-006): sao cơ sở dữ liệu `armarius-preview` sang một cơ sở dữ liệu tạm, chạy migration đợt 1, đối chiếu từng tài khoản thấy đúng workspace, dự án, thư như trước; chạy lại kịch bản kiểm của đặc tả 003 (onboarding) và một vòng dự án của đặc tả 001. Không chạy lên cơ sở dữ liệu dev thật trước khi bản sao qua.
- [ ] T058 Migration đợt 2, **một PR riêng sau khi đợt 1 đã chạy ở bản phát hành trước** (data-model): bỏ `workspaces.owner_user_id`, `inbox_items.recipient_user_id`, ràng buộc và index đi kèm; sửa ORM, mapper, và mọi chỗ còn đọc hai cột ấy. *Đo*: `rg owner_user_id backend/armarius` chỉ còn ở `mariuses`, `machines`; `test_migrations_on_postgres.py` lên xuống xanh.
- [x] T059 Cho khớp đặc tả 004 với FR-025 (plan, *Rủi ro*): FR-006c, `data-model.md`, `contracts/server-api.md`, `research.md`, quickstart D6 và T008 của `specs/004-ung-dung-desktop/` đổi từ *chỉ chủ máy* thành *chủ máy hoặc owner của workspace*, dẫn về FR-025. Làm ngay trong PR docs của đặc tả này, vì PR #301 đã merge vào `main`.
- [ ] T060 Chạy lại trọn quickstart M1–M17 trên stack dựng từ nhánh cuối cùng, ghi kết quả từng kịch bản vào PR cuối; `codegraph sync` và `codegraph status` sau mỗi lần merge.

---

## Dependencies & Execution Order

### Phase

| Phase | Chờ | Ghi chú |
|---|---|---|
| 1 Setup | — | |
| 2 Foundational | 1 | chặn mọi user story |
| 3 US1 | 2 | MVP |
| 4 US2 | 3 | trang Thành viên của US1 là chỗ đặt nút theo vai |
| 5 US3 | 2 | độc lập với US1/US2 về code; kiểm M11 cần B là thành viên, nên làm sau US1 cho tiện |
| 6 US4 | 2 | độc lập với US3 |
| 7 US5 | 2 | độc lập với US3, US4 |
| 8 US6 | 2; T046 cần T023 (`patron_user_id`) | |
| 9 US2 phần hai | 5, 6, 7 | dùng nhóm nhận, `suspended_at`, cổng chỗ đặt |
| 10 Polish | mọi phase cần có | T058 là bản phát hành sau |

### Bên trong mỗi story

Bài *Đo* viết trước và đỏ trước. Dữ liệu và thực thể → use case → cửa API → giao diện → kiểm trên stack thật.

### Chia PR (khoảng 5 task có nghĩa mỗi PR, nhóm có nghĩa được vượt)

1. Phase 1 + 2 (T001–T010): nền.
2. Phase 3 + 4 (T011–T022): lời mời và vai.
3. Phase 5 (T023–T030): Hộp thư.
4. Phase 6 + 7 (T031–T043): quyền agent và máy.
5. Phase 8 (T044–T049): ghi người làm và chat.
6. Phase 9 + T055–T057 (T050–T057): gỡ thành viên, tài liệu, migration trên dữ liệu thật.
7. T058: migration đợt 2, bản phát hành sau.

Mỗi PR thêm `kpollz-agent` làm reviewer và dừng chờ người chủ duyệt.

---

## Parallel Example

```text
# Phase 1:
T001 fixture nhiều người dùng   ||   T002 i18n tên vai và mã lỗi

# US1, sau T013:
T014 trang Thành viên   ||   T015 trang nhận lời mời

# Sau Phase 2, ba story backend tách nhau:
US3 (T023–T028)   ||   US4 (T031–T035)   ||   US5 (T039–T041)

# US4 giao diện:
T036 ô chọn agent   ||   T037 khối quyền agent
```

---

## Implementation Strategy

**MVP = Phase 1 + 2 + 3 (US1)**: nhiều người vào được một workspace và cùng làm việc. Ở mức này mọi thành viên làm được
như member (chưa có quản lý vai), agent cũ đều `workspace`, thư vẫn tới đủ người nhờ migration. Dừng ở đây được, nhưng
không nên cho người ngoài vào thật trước khi xong US4 và US5: agent mới và máy của mỗi người chưa có rào.

**Tăng dần**: US2 (quản lý vai) → US3 (Hộp thư) → US4 + US5 (rào agent và máy: **điều kiện để mời người thật vào**) →
US6 (ghi người làm, chat) → phần hai US2 (gỡ người) → dọn.

**Tổng**: 60 task. US1: 7 · US2: 10 (5 + 5) · US3: 8 · US4: 8 · US5: 5 · US6: 6 · Setup: 2 · Nền: 8 · Dọn: 6.
