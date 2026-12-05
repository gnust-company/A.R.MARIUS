# Tasks: Ứng dụng desktop cho Windows và Linux

**Đặc tả**: [spec.md](./spec.md) · **Thiết kế**: [plan.md](./plan.md), [research.md](./research.md) R1–R15,
[data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md) D1–D20, W0–W3.
Hiến pháp **2.1.0**. **Nhánh docs**: `spec004-ung-dung-desktop`.

Bài kiểm nằm **trong** từng task, như các đặc tả trước: mỗi task có dòng *Đo* nói cái gì phải đỏ trước và xanh
sau. Task nào chạm giao diện hay daemon thì xong nghĩa là **đã đo trên dịch vụ thật**: build pass không thay được.
Không chạy `gemini` hay `codex` ở môi trường này (R15). Kiểm app trên máy dev luôn với `ARMARIUS_DESKTOP_HOME` để
không đụng daemon dev đang chạy.

**Định dạng**: `- [ ] T### [P?] [US?] mô tả kèm đường dẫn`. `[P]` = làm song song được (khác file, không chờ task
chưa xong). `[USn]` = thuộc user story n của đặc tả.

---

## Phase 1: Setup

**Mục đích**: khung thư mục `desktop/` dựng và chạy được, chưa có tính năng nào.

- [ ] T001 Dựng khung `desktop/` theo plan: `desktop/package.json` (electron dòng ổn định 45.x, electron-vite, electron-builder, electron-updater, vitest, typescript, eslint), `desktop/tsconfig.json`, `desktop/electron.vite.config.ts` (chỉ `main` và `preload`, mỗi cái gói thành **một** file; preload ra CJS vì chạy sandbox), `desktop/src/main/index.ts` mở một cửa sổ trống, `desktop/.gitignore` (`out/`, `dist/`, `node_modules/`). Thêm mục `desktop/` vào `README.md` gốc. *Đo*: `npm ci && npm run build` trong `desktop/` ra `out/main/index.js` và `out/preload/bridge.js`; `npx electron .` mở được cửa sổ trên máy dev.
- [ ] T002 [P] Bộ kiểm và lint cho `desktop/`: `desktop/vitest.config.ts` (môi trường node, `tests/**/*.test.ts`), `desktop/eslint.config.js` kế thừa luật của `frontend/eslint.config.js`. Thêm luật cấm gọi thẳng `shell.openExternal` ngoài `desktop/src/main/window.ts` (như Multica cấm, research R3). *Đo*: `npm test` chạy một bài mẫu; một lời gọi `shell.openExternal` đặt ở file khác làm lint đỏ.
- [ ] T003 [P] Bộ i18n cho trang cục bộ của app (R10, Hiến pháp VI): `desktop/src/main/i18n/vi.ts`, `desktop/src/main/i18n/en.ts`, `desktop/src/main/i18n/index.ts` (`t(key, params)`, ngôn ngữ lấy từ `desktop.json`, mặc định theo `app.getLocale()`). Bài `desktop/tests/i18n-parity.test.ts`: hai bản cùng bộ khoá, bản Việt không có chuỗi nào trùng y bản Anh trừ danh sách cho phép (tên riêng, `Armarius`). *Đo*: xoá một khoá ở `vi.ts` thì bài đỏ.

---

## Phase 2: Foundational — máy thuộc người, phục vụ mọi workspace (chặn mọi user story)

**Mục đích**: phần chung không dính nền tảng (plan, *Thứ tự làm* bước 1). App không nối máy được nếu server chưa
nối máy cho người. Mọi task ở đây có lợi ngay cho daemon cài bằng tay, kể cả khi chưa có app.

**Chốt**: xong phase này thì daemon cài bằng tay nối một lần, phục vụ hai workspace, và tự gia hạn token.

### Server: dữ liệu và danh tính máy

- [ ] T004 Migration Alembic mới ở `backend/armarius/infrastructure/alembic/versions/` theo [data-model.md](./data-model.md) §1: bảng `machine_workspaces (machine_id, workspace_id, created_at)` khoá chính kép; backfill một dòng cho mỗi máy từ `machines.workspace_id`; bỏ `machines.workspace_id`; thêm `machines.linked_by varchar(16) not null default 'manual'`; đổi `uq_workplace_machine_cli` thành `uq_workplace_machine_ws_cli (machine_id, workspace_id, cli_kind)`. Dùng `batch_alter_table` (SQLite). `downgrade` khôi phục `machines.workspace_id` từ dòng `machine_workspaces` cũ nhất của mỗi máy. Sửa ORM ở `backend/armarius/infrastructure/daemon/models.py` (thêm `MachineWorkspaceModel`, bỏ cột, thêm `linked_by`, đổi ràng buộc, sửa docstring *"exactly one workspace"*). *Đo*: bài mới `backend/tests/test_machine_serves_many_workspaces_migration.py` chạy lên và xuống trên SQLite; chạy thêm trên Postgres thật bằng `ARMARIUS_TEST_POSTGRES_URL` như `test_migrations_on_postgres.py`. Máy cũ sau migration vẫn phục vụ đúng một workspace cũ của nó (data-model: không tự tỏa máy cũ).
- [ ] T005 Danh tính máy mang **tập workspace** (data-model §1, *Danh tính máy*): `MachineIdentity` ở `backend/armarius/infrastructure/daemon/enrollment.py` thay `workspace_id` bằng `owner_user_id` và `workspace_ids: frozenset[UUID]`, đọc từ `machine_workspaces` trong `authenticate()`. Sửa mọi chỗ đọc `machine.workspace_id` thành phép kiểm `in machine.workspace_ids`: `backend/armarius/infrastructure/daemon/workplaces.py` (nhịp tim, việc đang chờ, lệnh huỷ), `backend/armarius/infrastructure/daemon/claim.py` (`_workplaces_of`, `_release_expired`, `_dress`, `_swap`, start, record, finish), `backend/armarius/infrastructure/daemon/housekeeping.py` (`/daemon/tasks/states`). Không đổi hợp đồng HTTP nào. *Đo*: toàn bộ bài `backend/tests/test_daemon_*.py`, `test_run_claim_*.py`, `test_full_machine_just_waits.py` xanh; bài mới trong `backend/tests/test_daemon_tenant_isolation.py`: máy phục vụ workspace A và B nhận được việc của cả hai; máy chỉ phục vụ A gọi start/finish trên một lượt của B thì bị từ chối như hôm nay.
- [ ] T006 Trần lượt chạy đồng thời đếm **theo máy**, gộp mọi workspace (data-model, research R5 mục 4): `_allowance` ở `backend/armarius/infrastructure/daemon/claim.py`. *Đo*: bài mới trong `backend/tests/test_full_machine_just_waits.py`: máy trần 1 phục vụ hai workspace, mỗi workspace có một việc chờ → chỉ một lượt được nhận; lượt ấy xong thì lượt kia mới được nhận. Thử phá (đếm theo một workspace) thì đỏ.
- [ ] T007 Tỏa chỗ làm ra mọi workspace của máy (FR-006a, contracts/server-api.md `PUT /daemon/workplaces`): `_sync_once` ở `backend/armarius/infrastructure/daemon/workplaces.py` làm cho danh sách chỗ làm ở **mỗi** workspace trong `machine_workspaces` khớp với danh sách CLI daemon gửi; CLI đã gỡ và `stopping` đóng chỗ làm ở mọi workspace. `WorkplaceOut` ở `backend/armarius/presentation/api/daemon.py` thêm `workspace_id`. `announce_workplaces_reported` và `announce_machine_linked` (`backend/armarius/infrastructure/events/workspace_trace.py`, gọi từ `daemon.py` và `enrollment.py`) phát tới **mọi** workspace máy phục vụ. *Đo*: bài mới trong `backend/tests/test_daemon_workplaces.py`: máy hai workspace, hai CLI → bốn chỗ làm, mỗi workspace hai; gửi lại thiếu một CLI → hai chỗ làm đóng; `stopping` → cả bốn đóng; `backend/tests/test_a_machine_reporting_its_runtimes_is_announced.py` thêm ca hai kênh cùng nhận.
- [ ] T008 Phép kiểm chủ máy khi đặt agent (FR-006c): đặc tả 005 làm trước và đã dựng phép kiểm này ở T039 của nó (chủ máy **hoặc owner của workspace**). Task này chỉ còn: cho phép kiểm ấy đúng khi một máy phục vụ nhiều workspace (owner của workspace nào thì đặt được ở workspace ấy, không đặt được ở workspace khác của cùng máy). Ở cổng chỗ đặt `backend/armarius/infrastructure/daemon/placement.py`, `get(workspace_id, placement_id)` nhận người gọi và trả *không dùng được* khi máy của chỗ làm không thuộc người ấy và người ấy không là owner của `workspace_id`. Truyền người gọi từ `AgentService.create` (`backend/armarius/application/use_cases/enrollment.py`) và `place_host` (`backend/armarius/application/use_cases/workspace_agent.py`) dưới dạng id người dùng, không có chữ `machine` ở tầng nghiệp vụ (guard `backend/tests/test_constitution_guards.py`). *Đo*: bài mới `backend/tests/test_only_the_machine_owner_places_agents.py`: chủ máy tạo agent được; owner của workspace tạo được; một member khác gọi với id chỗ làm ấy nhận lỗi *chỗ đặt không dùng được*, không lộ chủ máy; owner của workspace B không đặt được lên chỗ làm của cùng máy ở workspace A mà họ chỉ là member; guard hiến pháp vẫn xanh.
- [ ] T009 Workspace mới tự có máy của chủ (FR-006b, contracts *Tạo workspace*): `create_workspace` ở `backend/armarius/application/use_cases/workspaces.py` gọi một hàm mới của cổng chỗ đặt (`offer_owner_places(owner_id, workspace_id)`, hiện thực ở `backend/armarius/infrastructure/daemon/placement.py`) trong cùng giao dịch: thêm `machine_workspaces` cho mọi máy của chủ, tạo chỗ làm từ danh sách CLI mỗi máy báo lần cuối. Sau commit phát `workplaces.resync` cho từng máy (T011). *Đo*: bài mới `backend/tests/test_a_new_workspace_gets_the_owners_machines.py`: chủ có một máy hai CLI, tạo workspace mới → hai chỗ làm ở workspace mới, chưa sẵn sàng cho tới khi daemon gửi lại danh sách; người khác tạo workspace thì không có máy của chủ này.
- [ ] T010 Gỡ máy hai kiểu (FR-006e, contracts): cửa mới `DELETE /v1/workspaces/{workspace_id}/machines/{machine_id}/membership` ở `backend/armarius/presentation/api/workspaces.py`, hiện thực `leave_workspace(machine_id, workspace_id)` ở `backend/armarius/infrastructure/daemon/cleanup.py` (xoá dòng, đóng chỗ làm ở đó, agent thành *chưa có chỗ làm*, phát `workplaces.resync`). `DELETE …/machines/{machine_id}` giữ nghĩa gỡ hẳn, chỉ cho chủ máy. `forget_workspace` thôi xoá máy, chỉ xoá dòng `machine_workspaces` của workspace ấy. *Đo*: `backend/tests/test_a_machine_can_be_taken_out_of_a_workspace.py` thêm ba ca: gỡ khỏi B thì A vẫn nhận việc; agent ở B thành chưa có chỗ làm, không bị xoá; xoá hẳn workspace B không xoá máy.
- [ ] T011 Tin `workplaces.resync` trên kênh `GET /daemon/events` (contracts/server-api.md): hàm phát ở `backend/armarius/infrastructure/events/workspace_trace.py` (hoặc chỗ đang phát tin cho `machine_topic`), gọi từ T009 và T010. *Đo*: bài mới trong `backend/tests/test_a_wake_reaches_the_machine.py`: nghe `machine_topic` trên bus thật, tạo workspace mới → đúng một tin `workplaces.resync`, không mang dữ liệu.
- [ ] T012 Luồng mã nối máy duyệt **cho người** (contracts *approve*, *poll*): `POST /v1/machines/link/{code}/approve` ở `backend/armarius/presentation/api/daemon.py` nhận thân rỗng, bỏ qua `workspace_id` nếu có; `enrollment.py` khi đổi mã lấy token thì tạo máy với `owner_user_id` và dòng `machine_workspaces` cho mọi workspace người duyệt sở hữu; câu trả lời poll bỏ `workspace_id`. *Đo*: `backend/tests/test_daemon_enrollment.py` sửa theo hợp đồng mới; thêm ca: người có hai workspace duyệt một mã → máy phục vụ cả hai; thân cũ có `workspace_id` vẫn duyệt được.
- [ ] T013 [P] `POST /v1/machines/self-link` (FR-006, research R6, contracts): ở `backend/armarius/presentation/api/daemon.py` (router người dùng), hiện thực ở `backend/armarius/infrastructure/daemon/enrollment.py`. `machine_id` của chính người gọi → cấp lại token, token cũ chết; của người khác hoặc không tồn tại → 404; null → máy mới, `linked_by` theo thân, thêm `machine_workspaces` cho mọi workspace người gọi sở hữu. Trần số lần gọi bằng `link_guard.py` như ba cửa nối máy. *Đo*: bài mới `backend/tests/test_a_signed_in_app_links_its_own_machine.py`: ba nhánh trên; token cũ sau khi cấp lại gọi `/daemon/heartbeat` nhận 401; gọi dồn quá trần nhận 429.
- [ ] T014 [P] `/v1/meta` thêm `service: "armarius"` (research R4): `MetaOut` ở `backend/armarius/presentation/schemas.py`, `meta()` ở `backend/armarius/presentation/api/health.py`. *Đo*: `curl -s http://localhost:3000/v1/meta` trên stack thật có `"service":"armarius"`.
- [ ] T015 `MachineOut` thêm `linked_by`; danh sách máy của một workspace đọc qua `machine_workspaces` và không có trường nào về workspace khác (FR-006d, FR-008): `list_machines`, `set_ceiling`, `remove` ở `backend/armarius/infrastructure/daemon/workplaces.py`, schema ở `backend/armarius/presentation/api/workspaces.py`. *Đo*: `backend/tests/test_the_machines_screen_has_something_to_read.py` thêm ca: máy phục vụ A và B hiện ở cả hai, câu trả lời ở A không chứa id của B.

### Daemon: dòng lệnh, trạng thái, token

- [ ] T016 `armarius-daemon login -token-stdin -server … -machine … -config …` (contracts/daemon-cli.md): đọc token từ stdin, ghi bằng `SaveCredentials` ở `daemon/internal/client/enroll.go`, không mở trình duyệt, không hỏi. Cờ ở `daemon/cmd/armarius-daemon/main.go`. Câu tóm tắt `login` đổi thành *link this machine to your account*. *Đo*: bài mới `daemon/cmd/armarius-daemon/main_test.go`: token qua stdin ghi đúng ba trường, file 0600; token rỗng thoát khác 0; token không bao giờ xuất hiện trong đối số tiến trình.
- [ ] T017 Trường mới trong `state.json` và `status -json` (data-model §2, contracts): `RunState` ở `daemon/internal/client/status.go` thêm `running_runs`, `symlink_capable`, `token_expires_at`, `token_renew_error`, `token_rejected` (đặt `true` khi nhịp tim hay gia hạn nhận 401, xoá khi một nhịp thành công: app dựa vào đây để biết phải nối lại, FR-007a); mỗi chỗ làm thêm `workspace_id`; thôi ghi `workspace_id` ở gốc (đọc file cũ có trường ấy vẫn chạy). `runStatus` ở `daemon/cmd/armarius-daemon/main.go` thêm cờ `-json`; bản chữ thôi in `Workspace:`, in chỗ làm theo từng workspace. *Đo*: `daemon/internal/client/status_test.go` thêm ca đọc file cũ; `status -json` khi daemon không chạy vẫn thoát 0 với `"running": false`.
- [ ] T018 Daemon tự gia hạn token (FR-021, contracts *Gia hạn token*): vòng mới trong `daemon/cmd/armarius-daemon/main.go`, gọi `POST /daemon/token/renew` qua hàm mới ở `daemon/internal/client/enroll.go` khi còn dưới 14 ngày, lúc khởi động và mỗi 6 giờ; ghi token mới bằng ghi tạm rồi đổi tên; hỏng thì ghi `token_renew_error`, giữ token cũ. *Đo*: bài `daemon/internal/client/enroll_test.go` với server giả: còn 20 ngày thì không gọi; còn 10 ngày thì gọi và file có token mới; server trả lỗi thì token cũ còn nguyên và state có lỗi. Trên stack thật: quickstart D16. Sửa luôn comment ở `daemon/internal/client/runs.go` (quanh dòng 236) đang nói token máy *"is renewed on a schedule"* và dẫn một FR-062 không tồn tại.
- [ ] T019 Nhận `workplaces.resync` (contracts): bộ đọc tin ở `daemon/internal/client/events.go` nhận loại tin mới; vòng chính ở `daemon/cmd/armarius-daemon/main.go` gửi lại `PUT /daemon/workplaces` ngay, ghi danh sách mới (kèm `workspace_id`) vào state. *Đo*: `daemon/internal/client/events_test.go` thêm ca; `go test -race ./...` và `make check` xanh.

### Frontend: duyệt mã không chọn workspace

- [ ] T020 [P] `frontend/src/pages/LinkMachine.tsx` bỏ bước chọn workspace: duyệt là duyệt cho tài khoản; câu xác nhận nói máy sẽ phục vụ mọi workspace của bạn. `approveLink` ở `frontend/src/lib/api.ts` gửi thân rỗng. Chuỗi ở `frontend/src/i18n/vi.ts`, `frontend/src/i18n/en.ts`. *Đo*: trên stack thật, `armarius-daemon login` với `-config` tạm, duyệt trong trình duyệt, máy hiện ở màn Máy của **cả hai** workspace của tài khoản demo; chụp màn hình cả hai.

**Chốt Phase 2**: chạy quickstart D5–D7, D16 bằng daemon cài bằng tay (chưa có app). Ghi kết quả vào PR.

---

## Phase 3: User Story 1 — Cài app trên Linux là có một máy chạy agent, không mở terminal (P1) 🎯 MVP

**Mục tiêu**: FR-001 (Linux), FR-003, FR-004, FR-005, FR-006, FR-009, FR-010, FR-015.

**Kiểm độc lập**: quickstart D1–D4 trên máy dev, với `ARMARIUS_DESKTOP_HOME` tạm.

- [ ] T021 [P] [US1] Cấu hình app (data-model §2): `desktop/src/main/config.ts` đọc, ghi `desktop.json` (ghi tạm rồi đổi tên; file hỏng → coi như lần đầu); `ARMARIUS_DESKTOP_HOME` đổi `userData` bằng `app.setPath` **trước** `ready`. *Đo*: `desktop/tests/config.test.ts`: file hỏng, thiếu trường, `serverUrl` không phải http/https đều cho về *chưa cấu hình*.
- [ ] T022 [P] [US1] Kiểm địa chỉ server (FR-004, research R4): `desktop/src/main/server-probe.ts`, `GET {url}/v1/meta` timeout 5 giây, ba kết cục `unreachable` / `not_armarius` / `ok(version)`. *Đo*: `desktop/tests/server-probe.test.ts` với server HTTP giả cho ba ca, kể cả trang HTML trả 200 (đúng chuyện nginx trả `index.html` cho đường lạ).
- [ ] T023 [US1] Cửa sổ chính an toàn (FR-003, research R3): `desktop/src/main/window.ts`. `webPreferences`: `sandbox: true`, `contextIsolation: true`, `nodeIntegration: false`, giữ `webSecurity`, preload là bridge. `will-navigate` chỉ cho origin server; `setWindowOpenHandler` từ chối và mở ra trình duyệt hệ thống (`http`/`https`); `setPermissionRequestHandler` chỉ cho `notifications` và `clipboard-sanitized-write`; `did-fail-load` chuyển sang trang *không tới được* (T025). `Menu.setApplicationMenu(null)` trước `ready`, `show: false` rồi hiện ở `ready-to-show`, `app.requestSingleInstanceLock()` (lần mở thứ hai đưa cửa sổ đang có lên trước), đóng cửa sổ là `app.quit()` (R8). *Đo*: `desktop/tests/window.test.ts` cho hàm quyết định điều hướng (cùng origin, khác origin, `file:`, `javascript:`); trên máy dev: bấm một link ngoài trong giao diện mở trình duyệt hệ thống, cửa sổ không đi đâu.
- [ ] T024 [US1] Cầu nối (contracts/desktop-bridge.md): `desktop/src/preload/bridge.ts` đặt `window.armariusDesktop` **chỉ khi** `location.origin` đúng origin đã lưu (truyền qua `additionalArguments`); `desktop/src/main/bridge.ts` đăng ký các kênh IPC, kiểm người gửi là cửa sổ chính và `senderFrame.origin` đúng origin server, sai thì bỏ qua. Không đưa ra `ipcRenderer` hay kênh tổng quát nào. *Đo*: `desktop/tests/bridge.test.ts` cho hàm kiểm người gửi; trên máy dev: mở `https://example.com` trong cửa sổ (bằng devtools) thì `window.armariusDesktop` không tồn tại.
- [ ] T025 [P] [US1] Hai trang cục bộ (research R10): `desktop/src/pages/setup.html` + `setup.ts` (nhập địa chỉ, gọi T022, báo đúng một trong hai câu lỗi), `desktop/src/pages/unreachable.html` + `unreachable.ts` (thử lại, đổi địa chỉ). HTML và TypeScript thuần, chữ qua i18n của T003, token màu sáng/tối theo hệ điều hành, khổ hẹp 375px không tràn ngang. *Đo*: quickstart D1 trên máy dev, chụp cả hai ngôn ngữ.
- [ ] T026 [US1] Chép daemon mang theo ra chỗ cố định (research R7): `desktop/scripts/bundle-daemon.mjs` đặt `armarius-daemon` và `armarius` đúng OS/arch vào `desktop/resources/bin/` (lấy từ `dist/` của goreleaser khi có, không thì `go build` với `CGO_ENABLED=0` và ldflags phiên bản như `.goreleaser.yml`); `desktop/src/main/daemon/install.ts` chép từ gói (`app.asar.unpacked`) ra `<userData>/daemon/bin/` khi chưa có hoặc khác phiên bản (hỏi `--version`), bằng ghi tạm rồi đổi tên. Viết `daemon.json` lần đầu với `auto_update: false`, `auto_reload: true`. *Đo*: `desktop/tests/daemon-install.test.ts` (cùng bản thì không chép; khác bản thì thay; tệp đích đang mở vẫn thay được trên Linux); trên máy dev chạy từ AppImage, thoát app, binary ở `<userData>/daemon/bin` vẫn chạy được.
- [ ] T027 [US1] Bật daemon khi chưa có dịch vụ hệ điều hành: `desktop/src/main/daemon/supervise.ts` phần *bật*: chạy `<userData>/daemon/bin/armarius-daemon start -config <userData>/daemon/daemon.json` (lệnh tự tách nền, FR-008m), `windowsHide: true`, chờ tới khi `state.json` có pid sống và nhịp tim đầu, tối đa 45 giây; quá thì báo kèm log. (Bộ quản dịch vụ ở T036; bậc thang bật lại ở T034.) *Đo*: quickstart D2, D4 trên máy dev.
- [ ] T028 [US1] Module cầu nối phía web (FR-005, contracts/desktop-bridge.md *Luật*): `frontend/src/lib/desktop.ts` (không-làm-gì khi không có `window.armariusDesktop` hoặc `bridgeVersion` lạ); gọi `signedIn` sau `login`/`register`/`refreshAccessToken` và `signedOut` trong `logout` ở `frontend/src/lib/auth.ts`; gọi `setLanguage` khi ngôn ngữ đổi ở `frontend/src/i18n.ts`. Mục *Ứng dụng desktop* ở `frontend/src/pages/Account.tsx` chỉ hiện khi có cầu nối, gọi `openSettings()`. Chuỗi ở `frontend/src/i18n/vi.ts`, `en.ts`. *Đo*: `frontend/src/lib/desktop.test.ts` (không có cầu nối thì mọi hàm trả về ngay; `bridgeVersion` 99 thì không gọi); trên trình duyệt thường, mục *Ứng dụng desktop* không hiện.
- [ ] T028a [US1] Onboarding trong app không bảo gõ lệnh (FR-005a, US1 kịch bản 6): ở `frontend/src/pages/Onboarding.tsx`, khi `frontend/src/lib/desktop.ts` báo có cầu nối, bước nối máy thay ba lệnh (dòng `armarius-daemon login -server …` hiện ở khoảng dòng 568) bằng tiến độ đọc từ `onDaemonState` (*đang nối máy này* → *daemon đang chạy* → *đã báo runtime*), và đi tiếp bằng đúng tin đẩy `machine.workplaces_reported` mà bước ấy đang nghe; trên trình duyệt thường giữ nguyên ba lệnh. Chuỗi ở `frontend/src/i18n/vi.ts`, `en.ts`. *Đo*: Playwright `_electron` đăng ký một tài khoản mới **trong app** trên stack thật, đi hết onboarding mà không màn nào hiện chữ `armarius-daemon`; cùng luồng ấy trên trình duyệt thường vẫn hiện ba lệnh (quickstart D20).
- [ ] T029 [US1] PATH cho agent CLI trên Linux (FR-015, research R9): khi bật daemon, `desktop/src/main/daemon/` truyền môi trường của app cộng `SHELL` lấy từ `os.userInfo().shell` khi thiếu. Không dùng `fix-path`. *Đo*: quickstart D3 (mở từ menu với PATH đã bỏ `~/.local/bin`, `claude_code` vẫn hiện).
- [ ] T030 [US1] Nối máy từ phiên đăng nhập (FR-006, FR-007, FR-007a, research R6): `desktop/src/main/daemon/link.ts`. Khi `signedIn(userId, accessToken)`: nếu `<userData>/daemon/owner` đúng người này, có token và trạng thái daemon **không** phải `signed_out` thì thôi; nếu đúng người này mà `signed_out` (server từ chối token, T033) thì gọi `self-link` **kèm `machine_id` cũ** để cấp lại token cho chính máy ấy rồi bật lại daemon (FR-007a); server trả 404 (máy đã bị gỡ hẳn) thì xoá `machine_id` cũ và nối như máy mới; nếu khác người thì dừng daemon, xoá giấy tờ và `work/`, `stores/` rồi nối lại; nếu chưa có thì gọi `POST /v1/machines/self-link` (gửi `machine_id` cũ nếu có), rồi `armarius-daemon login -token-stdin` (T016), ghi `owner`, rồi bật daemon (T027). Access token chỉ dùng trong lời gọi ấy, không ghi đĩa. *Đo*: `desktop/tests/link.test.ts` với server và daemon giả cho bốn nhánh (chưa nối, đúng người, đổi người, đúng người nhưng `signed_out` → cấp lại cùng `machine_id`, không có máy mới); trên máy dev: quickstart D2 và D19.
- [ ] T031 [US1] Đóng gói Linux (FR-001, research R13): `desktop/electron-builder.yml`: `appId`, `productName: Armarius`, `executableName: armarius-desktop`, `linux.target: [AppImage, deb, rpm]` cho x64 và arm64, `desktop.entry.StartupWMClass` khớp `app.setName('Armarius')`, icon hicolor dựng sẵn ở `desktop/build/icons/`, rpm `_build_id_links none`, `asarUnpack: resources/bin/**`, tên file `armarius-desktop-${version}-linux-${arch}.${ext}`. Script `desktop/scripts/package.mjs` lấy phiên bản từ `git describe --tags --match 'v[0-9]*'`. *Đo*: dựng trên máy dev ra ba gói x64; cài deb trong một container Ubuntu sạch thì `armarius-desktop` có trong menu, icon đúng.
- [ ] T032 [US1] Kiểm trên dịch vụ thật quickstart **D1–D4, D20** trên máy dev, bằng Playwright `_electron` lái AppImage vừa dựng (`desktop/tests/e2e/us1.spec.ts`) cộng một lượt người dùng thật cho D4. Ghi thời gian SC-001. Chụp màn hình Việt và Anh.

**Chốt US1**: một máy Linux sạch cài app, đăng nhập, chạy một lượt agent, không gõ lệnh nào.

---

## Phase 4: User Story 2 — App giữ cho máy sống (P1)

**Mục tiêu**: FR-007, FR-011, FR-012, FR-013, FR-014.

**Kiểm độc lập**: quickstart D8–D12, D18.

- [ ] T033 [P] [US2] Đọc trạng thái daemon (research R7): `desktop/src/main/daemon/state.ts` đọc `state.json` (T017), `fs.watch` thư mục chứa nó (file bị thay bằng đổi tên), kiểm pid sống mỗi 5 giây, phát ra `DaemonState` của contracts/desktop-bridge.md; đẩy sang cửa sổ qua `onDaemonState`, không để giao diện hỏi. *Đo*: `desktop/tests/state.test.ts`: file thiếu → `not_linked`; pid chết → `stopped`; `token_rejected: true` → `signed_out` (cầu nối báo cho giao diện, trang cài đặt hiện nút đăng nhập lại; FR-007a); `symlink_capable: false` → `needs_developer_mode`; file ghi dở (JSON hỏng) không làm sập, giữ trạng thái trước.
- [ ] T034 [US2] Bậc thang bật lại (FR-013, research R7): phần *giữ* của `desktop/src/main/daemon/supervise.ts`: ba lần kiểm liền thấy chết mới tính; bật lại sau 15 s, 30 s, 2 phút, 10 phút; tối đa 5 lần trong 30 phút rồi `recovery_paused` kèm 20 dòng log cuối; chạy ổn 60 s thì xoá đếm; `last_beat_error` là lỗi mạng **không** tính là chết; có dịch vụ hệ điều hành (T036) thì không tự bật mà để bộ quản dịch vụ làm. Đồng hồ tiêm vào để kiểm. *Đo*: `desktop/tests/supervise.test.ts` đi hết bậc thang bằng đồng hồ giả; quickstart D9.
- [ ] T035 [US2] Trang cài đặt của app (FR-014, research R10): `desktop/src/pages/settings.html` + `settings.ts`: trạng thái daemon (pha, phiên bản, số lượt đang chạy, nhịp tim cuối, ngày hết hạn token và lỗi gia hạn), 200 dòng log cuối (đọc file, có nút mở thư mục log), ba công tắc (`runAtLogin`, `stopDaemonOnQuit`, `autoUpdate`), đổi địa chỉ server, nút **bật lại daemon** luôn có (để daemon dò lại agent CLI vừa cài, Edge Case *Agent CLI cài sau*), kể cả khi `recovery_paused`. Mở bằng `openSettings()` của cầu nối, trong một cửa sổ con. Chữ qua i18n T003. *Đo*: trên máy dev mở từ mục *Ứng dụng desktop* (T028), đổi từng công tắc thì `desktop.json` đổi theo; chụp Việt và Anh.
- [ ] T036 [US2] Dịch vụ hệ điều hành cho daemon (FR-011, research R8, data-model *Dịch vụ hệ điều hành*): `desktop/src/main/daemon/os-service.ts`. Linux có systemd: viết `~/.config/systemd/user/armarius-desktop-daemon.service` (`ExecStart=… start -foreground -config …`, `Restart=on-failure`, `Environment=SHELL=…`), `systemctl --user daemon-reload` rồi `enable --now`; không có systemd: `~/.config/autostart/armarius-desktop-daemon.desktop`. Khi có dịch vụ, *bật/dừng* daemon đi qua `systemctl --user start|stop`. `runAtLogin: false` thì gỡ. Tên dịch vụ có hậu tố khi chạy với `ARMARIUS_DESKTOP_HOME` (quickstart *Chuẩn bị*). (Windows ở T045.) *Đo*: `desktop/tests/os-service.test.ts` cho nội dung unit sinh ra; trên máy dev: quickstart D8 (giết daemon khi app đã thoát) và D11 (khởi động lại máy, không mở app).
- [ ] T037 [US2] Thoát app (FR-012): `before-quit` ở `desktop/src/main/index.ts`. Mặc định không đụng daemon. `stopDaemonOnQuit: true` thì đọc `running_runs`; lớn hơn 0 thì hộp thoại nói số lượt và hỏi; đồng ý thì `armarius-daemon stop -config …` (đường dừng có trật tự, FR-034 của đặc tả 002). Mở lại app thì nhận lại daemon đang chạy, không bật cái thứ hai (state có pid sống). *Đo*: quickstart D10, D18 (không còn tiến trình Electron sau khi đóng cửa sổ: `pgrep -f armarius-desktop`).
- [ ] T038 [US2] Đăng xuất, hết phiên, đổi tài khoản (FR-007): `signedOut()` trong `desktop/src/main/daemon/link.ts` dừng daemon (qua T036 nếu có dịch vụ), xoá token trong `daemon.json`, xoá `owner`, xoá dữ liệu phiên Electron của origin (`session.clearStorageData`) để người đăng nhập sau không thấy gì sót lại. Hết hạn phiên web (401) **không** dừng daemon: daemon cầm token máy riêng. *Đo*: quickstart D12; `desktop/tests/link.test.ts` thêm ca đăng xuất và ca đổi tài khoản.
- [ ] T039 [US2] Kiểm trên dịch vụ thật quickstart **D8–D12, D18, D19** (`desktop/tests/e2e/us2.spec.ts` cho phần lái được; D11 làm tay vì cần khởi động lại máy). Ghi thời gian SC-002.

**Chốt US2**: daemon của app sống qua giết, qua thoát app, qua khởi động lại máy; app nói đúng trạng thái.

---

## Phase 5: User Story 3 — Cài app trên Windows là có một máy chạy agent (P2)

**Mục tiêu**: FR-001 (Windows), FR-015 trên Windows, FR-016, FR-017, FR-020.

**Kiểm độc lập**: quickstart W0 trong CI, W1–W3 trên máy Windows thật.

**Làm được ngay, song song với Phase 3–4** (plan, *Thứ tự làm* bước 3): T040, T041. Phần còn lại cần máy Windows.

- [ ] T040 [P] [US3] Job CI `daemon-windows-smoke` (research R11, quickstart W0) ở `.github/workflows/`: trên `windows-latest`, dựng daemon, dựng backend (SQLite) chạy trong job, nối máy bằng `self-link` (T013) + `login -token-stdin` (T016), `start`, kiểm `status -json` có `symlink_capable: true` và chỗ làm đã đăng ký, `stop` thoát có trật tự trong 60 giây. Chạy trên PR chạm `daemon/` và trên tag. *Đo*: job xanh; cố ý làm hỏng (bỏ quyền symlink bằng một cờ thử) thì job đỏ đúng chỗ.
- [ ] T041 [P] [US3] Tìm agent CLI trong `Path` của registry trên Windows (FR-015, research R9, contracts/daemon-cli.md): `daemon/internal/discovery/path_windows.go` (và `path_other.go` không làm gì), gọi từ `discover.go` sau `exec.LookPath`. Thêm `golang.org/x/sys` vào `daemon/go.mod`. *Đo*: `daemon/internal/discovery/path_windows_test.go` (chỉ chạy trên Windows, nên chạy trong job T040): một thư mục chỉ có trong `HKCU\Environment\Path` thì CLI trong đó được thấy; `go vet` chéo `GOOS=windows` xanh trên máy dev.
- [ ] T042 [US3] Developer Mode và binary mất (FR-016, FR-017): khi `DaemonState` là `needs_developer_mode`, cửa sổ chính hiện một dải báo kèm nút mở `ms-settings:developers` (qua `shell.openExternal` trong `desktop/src/main/window.ts`); khi binary ở `<userData>\daemon\bin` mất hoặc không chạy được (Defender cách ly), `binary_missing` kèm hướng dẫn và nút chép lại từ gói. Chữ i18n T003. Phía giao diện web hiện dải ấy qua `onDaemonState` trong `frontend/src/lib/desktop.ts` + một component nhỏ ở `frontend/src/components/DesktopNotice.tsx`. *Đo*: `desktop/tests/state.test.ts` thêm ca `binary_missing`; W1, W3 trên máy thật.
- [ ] T043 [US3] Đóng gói Windows (FR-001): `desktop/electron-builder.yml` thêm `win.target: nsis` x64 và arm64, NSIS cài cho người dùng (không đòi quyền quản trị), tên file `armarius-desktop-${version}-windows-${arch}.exe`. *Đo*: dựng trong job CI `windows-latest` (T049), cài thử trong chính job ấy ở chế độ im lặng, file chạy được.
- [ ] T044 [US3] Bật daemon không hiện console trên Windows: kiểm `detach_windows.go` (`DETACHED_PROCESS`) cộng `windowsHide: true` ở T027; nếu console vẫn nháy thì dựng binary Windows với `-ldflags -H=windowsgui` trong `.goreleaser.yml` cho riêng bản kèm app. *Đo*: W2 trên máy thật, quay màn hình lúc bật.
- [ ] T045 [US3] Dịch vụ hệ điều hành trên Windows (FR-011): `desktop/src/main/daemon/os-service.ts` nhánh Windows: Task Scheduler `Armarius Desktop Daemon`, trigger *At log on* của người dùng hiện tại, *restart on failure* (3 lần, mỗi 1 phút), chạy `start -foreground -config …`; tạo bằng `schtasks /Create /XML` không cần quyền quản trị; bật/dừng qua `schtasks /Run` và `armarius-daemon stop`. *Đo*: `desktop/tests/os-service.test.ts` cho XML sinh ra; W2 (D8, D11) trên máy thật.
- [ ] T046 [US3] **FR-020** — kiểm trên máy Windows thật quickstart **W1–W3** (W2 = D2, D4, D8, D10, D11, D14 với `claude` đã đăng nhập). Ghi kết quả, ảnh chụp và log vào PR. **Bản Windows không được phát hành trước khi task này xong.** Nếu dùng chung máy đo thì làm cùng T156 của đặc tả 002 (bộ cài Windows cho daemon, issue #263).

**Chốt US3**: một lượt chạy thật xong trên Windows thật; chỉ sau đó mới bật phát hành Windows ở T049.

---

## Phase 6: User Story 4 — App tự cập nhật, daemon đi cùng (P2)

**Mục tiêu**: FR-002, FR-009, FR-018, FR-019.

**Kiểm độc lập**: quickstart D14, D15.

- [ ] T047 [US4] Bộ cập nhật (FR-018, FR-019, research R12): `desktop/src/main/updater.ts`, electron-updater đọc GitHub Releases của repo. Kiểm 10 s sau khi mở rồi mỗi 6 giờ, tải ngầm, `autoInstallOnAppQuit`, hỏi *khởi động lại để cài* khi tải xong. Windows arm64 dùng kênh `latest-arm64`. Cài bằng deb hoặc rpm (đọc từ `process.env.APPIMAGE` không có và đường dẫn cài) thì chỉ báo có bản mới, kèm link tải đúng gói. `autoUpdate: false` thì chỉ kiểm khi người dùng bấm. Hiện trong trang cài đặt (T035). *Đo*: `desktop/tests/updater.test.ts` cho hàm chọn kênh và chọn *tự cài / chỉ báo*; quickstart D15.
- [ ] T048 [US4] Daemon đi theo app khi cập nhật (FR-009, FR-018, research R7): sau khi app bản mới khởi động, T026 thấy bản daemon trong gói khác bản ở `<userData>/daemon/bin` thì thay; daemon đang chạy với `auto_reload: true` tự chuyển sang bản mới **khi rảnh** (FR-008n của đặc tả 002). Không dừng daemon trước khi cài (research R12). *Đo*: quickstart D14 trên máy dev với một kho phát hành thử (bản N → N+1, có một lượt đang chạy): lượt xong rồi daemon mới báo phiên bản N+1.
- [ ] T049 [US4] Phát hành app trong CI (FR-002, research R13): job `desktop` trong `.github/workflows/release.yml`, chạy sau goreleaser (`needs`), lấy binary daemon từ artifact `dist/`, ma trận `ubuntu-latest` (linux x64), `ubuntu-24.04-arm` (linux arm64), `windows-latest` (win x64), `windows-11-arm` (win arm64); đẩy gói, `latest*.yml`, blockmap và checksum lên cùng GitHub Release của tag. Nhánh Windows tắt bằng một biến cho tới khi T046 xong. Thêm job `desktop-check` chạy `npm test` và `npm run build` của `desktop/` trên PR chạm `desktop/`. *Đo*: một tag thử trên fork (hoặc tag `v0.0.0-desktop-test` xoá sau) ra đủ gói Linux trên Release; `desktop-check` đỏ khi một bài kiểm của `desktop/` đỏ.

**Chốt US4**: app N tự lên N+1, daemon theo sau khi rảnh, không lượt nào bị cắt ngang.

---

## Phase 7: User Story 5 — Không đụng tới daemon người dùng tự cài (P3)

**Mục tiêu**: FR-008, FR-010.

**Kiểm độc lập**: quickstart D13.

- [ ] T050 [P] [US5] Màn Máy phân biệt máy do app nối (FR-008) và gỡ hai kiểu (FR-006e): `frontend/src/pages/Machines.tsx` hiện dấu *Ứng dụng desktop* khi `linked_by == "desktop"`; nút gỡ hỏi *gỡ khỏi workspace này* hay *gỡ hẳn máy* (T010), gỡ hẳn chỉ hiện cho chủ máy. `frontend/src/lib/api.ts` thêm `leaveWorkspace`. Chuỗi ở `vi.ts`, `en.ts`. *Đo*: trên stack thật, một máy nối bằng tay và một máy nối qua app cùng hiện, phân biệt được; gỡ khỏi một workspace thì máy còn ở workspace kia; khổ 375px không tràn ngang; chụp sáng và tối.
- [ ] T051 [US5] Bài kiểm cô lập (FR-010, SC-003, quickstart D13): `desktop/tests/e2e/isolation.spec.ts`: lấy checksum mọi file trong `~/.armarius` (trừ `daemon.log`, `state.json`), chạy trọn D2–D12, lấy lại checksum; daemon dev ở `~/.armarius` trực tuyến suốt (đọc `status -json` của nó mỗi bước). Rà mã: không đường dẫn nào trong `desktop/src/` trỏ tới `~/.armarius` hay tên dịch vụ `armarius-daemon` trơn. *Đo*: bài xanh trên máy dev với daemon dev đang chạy.

**Chốt US5**: daemon cài bằng tay trên máy dev không đổi một file nào sau khi app chạy hết kịch bản.

---

## Phase 8: Polish

- [ ] T052 [P] Tài liệu người dùng `docs/desktop-app.md` (mới): cài trên Linux và Windows; lần đầu (địa chỉ server); máy phục vụ mọi workspace; thoát app và daemon; chạy cùng hệ điều hành; cập nhật (AppImage/NSIS tự, deb/rpm cài đè); ép X11 (`--ozone-platform=x11`) khi gặp lỗi Wayland; mục **Windows: Developer Mode** và mục **Defender báo nhầm** (kiểm checksum, khôi phục, loại trừ `<userData>\daemon\bin`, gửi báo nhầm), như tài liệu Multica. Sửa `docs/machines-and-daemon.md` (máy thuộc người, gỡ hai kiểu, token tự gia hạn, `login -token-stdin`, `status -json`), `docs/quickstart.md` và `docs/README.md` (thêm đường app desktop). Tiếng Việt đủ dấu.
- [ ] T053 [P] Sửa đặc tả 002 cho khớp: `specs/002-daemon-acp-runtime/spec.md` FR-001d (gỡ hai kiểu, trỏ FR-006e của 004), FR-008m (dịch vụ hệ điều hành do app cài), thêm FR-021 của 004 vào chỗ nói về token; `specs/002-daemon-acp-runtime/tasks.md` ghi chú T156 gộp với T046.
- [ ] T054 Migration dọn `daemon_link_codes.workspace_id` (data-model, *`daemon_link_codes`*) ở `backend/armarius/infrastructure/alembic/versions/`, sau khi T012 đã chạy trên mọi môi trường đủ lâu để mã cũ hết hạn (mã sống vài phút; một bản phát hành sau là đủ). *Đo*: migration lên xuống trên SQLite và Postgres thật.
- [ ] T055 Đo hiệu năng theo research R14 trên máy dev và ghi vào PR: thời gian mở app tới cửa sổ hiện; giao diện vẽ lần đầu khi mở lại (cache ấm); RAM của daemon sau 1 giờ rảnh; số tiến trình Electron sau khi đóng cửa sổ (phải là 0); Đài quan sát với `--disable-gpu` hiện đường dự phòng (quickstart D17). Vượt ngân sách thì mở task sửa ngay trong file này.
- [ ] T056 `/speckit-analyze` trên đặc tả 004 sau khi tasks xong; sửa mọi chỗ lệch giữa spec, plan, tasks trước khi bắt đầu Phase 3.

---

## Dependencies & thứ tự

- **Phase 1** (T001–T003) không chờ gì. **Phase 2** (T004–T020) chặn mọi user story; trong Phase 2: T004 → T005 → (T006, T007, T008, T010, T012, T015); T009 cần T007 và T011; T013, T014 làm song song với các task server khác; daemon T016–T019 cần T007 (hình dạng câu trả lời) và T011 (tin resync) cho phần phía server, nhưng code daemon làm song song được; T020 cần T012.
- **US1** (T021–T032) cần Phase 2. **US2** (T033–T039) cần T026, T027, T030 của US1. **US3**: T040, T041 làm được ngay sau T013, T016, song song với US1; T042–T046 cần US1, US2 và một máy Windows. **US4** (T047–T049) cần US1; nhánh Windows của T049 cần T046. **US5**: T050 cần T010, T015; T051 cần US1, US2.
- **Polish** sau các story liên quan; T056 chạy ngay sau khi tasks.md được duyệt.

```text
Phase 1 ──► Phase 2 ──► US1 ──► US2 ──► US4 (Linux) ──► phát hành Linux
                 │        └────────► US5
                 └─► US3: T040, T041 (CI, song song)
                                 └─► T042–T046 (máy Windows) ──► T049 nhánh Windows ──► phát hành Windows
```

## Song song

- Phase 2: T013, T014 song song với T005–T012; nhóm daemon T016–T019 song song với nhóm server; T020 song song khi T012 xong.
- US1: T021, T022, T025 cùng lúc (khác file); T023 → T024; T026 → T027 → T030.
- US2: T033 song song với T035; T036 song song với T037.
- US3: T040 và T041 chạy ngay từ đầu, độc lập với app.

## Chiến lược

1. **MVP = Phase 1 + Phase 2 + US1** trên Linux. Riêng Phase 2 đã có giá trị: daemon cài bằng tay phục vụ mọi workspace và không còn rơi ra sau 90 ngày.
2. Thêm **US2**, rồi **US4**, rồi **US5** → phát hành bản Linux.
3. **US3** chạy song song phần CI từ đầu; phần trên máy thật làm khi có máy Windows; phát hành Windows sau T046.

Chia PR theo quy ước (khoảng 5 task có nghĩa mỗi PR):
- **PR A**: server dữ liệu và danh tính (T004–T008);
- **PR B**: server nối máy, gỡ, resync (T009–T015);
- **PR C**: daemon (T016–T019, T041);
- **PR D**: frontend (T020, T028, T028a, T050);
- **PR E**: app khung và nối máy (T001–T003, T021–T027, T029–T032); T028, T028a ở PR D vì là code frontend;
- **PR F**: app giữ daemon và bài cô lập (T033–T039, T051);
- **PR G**: cập nhật, đóng gói, CI (T040, T043, T047–T049);
- **PR H**: Windows trên máy thật (T042, T044–T046);
- **PR I**: tài liệu và dọn dẹp (T052–T055); T056 chạy trước khi bắt đầu.

Tổng: **57 task** (Setup 3, Foundational 17, US1 13, US2 7, US3 7, US4 3, US5 2, Polish 5). T028a thêm sau `/speckit-analyze` 2026-12-05.
