# Tasks: Automation — Basic và Workflow, kích hoạt theo lịch hay webhook

[Kết quả kiểm thử và phần còn lại ngày 16/12/2026](verification.md)

**Đặc tả**: [spec.md](./spec.md) · **Thiết kế**: [plan.md](./plan.md), [research.md](./research.md) R1–R18,
[data-model.md](./data-model.md), [contracts/](./contracts/), [quickstart.md](./quickstart.md) Q1–Q32.
Hiến pháp **2.1.0** (đề xuất 2.2.0 ở T053). **Nhánh docs**: `spec006-tu-dong-hoa`.

Bài kiểm nằm **trong** từng task, như các đặc tả trước: mỗi task có dòng *Đo* nói cái gì phải đỏ trước và xanh sau.
Task nào chạm giao diện thì xong nghĩa là **đã đo trên stack thật** (docker compose, Playwright): build pass không thay được.
Không chạy `gemini` hay `codex` (R17).

**Định dạng**: `- [ ] T### [P?] [US?] mô tả kèm đường dẫn`. `[P]` = làm song song được (khác file, không chờ task chưa
xong). `[USn]` = thuộc user story n của đặc tả.

**Tài khoản thử** (quickstart): A owner có máy MA, B member có máy MB, C member không có máy, X người ngoài. Dùng lại
`backend/tests/support/people.py` của đặc tả 005; không nhắc mật khẩu trong PR hay báo cáo.

**Mã lỗi giao diện**: chỉ thêm câu i18n cho một mã trong cùng PR với chỗ server ném mã ấy, vì
`test_error_is_a_code_not_a_sentence.py` cấm câu cho mã chưa ai gửi (bài học của đặc tả 005, T002).

---

## Phase 1: Setup

**Mục đích**: thư viện, dụng cụ kiểm, và một lần soát chéo trước khi viết code.

- [x] T001 Chạy `/speckit-analyze` trên `specs/006-tu-dong-hoa/` (spec, plan, tasks) trước khi viết dòng code nào; sửa chỗ lệch ngay trong các file ấy. *Đo*: báo cáo không còn mục CRITICAL hay HIGH.
  - *Kết quả 2026-12-13*: 0 CRITICAL, 3 HIGH, 4 MEDIUM, 6 LOW. Đã sửa cả 3 HIGH và 4 MEDIUM trong một PR docs riêng: webhook của automation lưu trữ trả 404 (FR-051); Workflow mới tạo ở *tạm dừng* (FR-005); tạm dừng huỷ hàng đợi (FR-005a); FR-062 nói đúng hành vi; trang Máy dời sang US1 (T054); skill bị xoá (T055); bài kiểm chỗ đặt của T009. 6 mục LOW để lại.
- [x] T002 Thêm thư viện: `croniter` và `regex` vào `backend/pyproject.toml` (cập nhật `backend/uv.lock`); `@xyflow/react` vào `frontend/package.json` (cập nhật lockfile, nhớ các bẫy lockfile/BuildKit của frontend docker). *Đo*: `pytest -q` vẫn xanh; `docker compose build frontend` xong; `import croniter, regex` chạy trong container backend.
  - *Kết quả 2026-12-13*: `backend/uv.lock` bị gitignore trong repo nên không có gì để commit; `croniter`, `regex` import được trong container backend; `docker compose build frontend` xanh.
- [x] T003 [P] Dụng cụ kiểm automation ở `backend/tests/support/automations.py`: hàm dựng automation Basic và Workflow cho một người; một adapter giả kết thúc `runs` với danh sách tin `assistant.message` cho trước (và với hỏng, với im lặng); đồng hồ đặt được cho vòng lịch. Payload mẫu `backend/tests/support/github/pull_request_opened.json`, `pull_request_closed.json`, `push.json`. *Đo*: một bài mẫu `backend/tests/test_automation_support.py` dựng một automation Basic và cho adapter giả trả hai tin.
  - *Kết quả*: `ScriptedAdapter` (nói đúng các tin cho trước rồi xong, hỏng, hoặc im lặng), `SettableClock`, `a_basic_automation`, `github_payload`; bài mẫu `test_automation_support.py` xanh.
- [x] T004 [P] Khung i18n: mục `nav.automation`, `nav.short.automation`, `automation.title`, `automation.empty.*`, `automation.kind.*`, `automation.trigger.*`, `automation.status.*` ở `frontend/src/i18n/vi.ts` và `frontend/src/i18n/en.ts` (tiếng Việt đủ dấu). Chưa thêm câu cho mã lỗi (xem đầu file). *Đo*: `npm run build` xanh.

---

## Phase 2: Foundational — automation tồn tại, có quyền, chưa chạy (chặn mọi user story)

**Mục đích**: plan, *Thứ tự làm* bước 1. Xong phase này người dùng tạo, xem, sửa được automation Basic và thấy lịch xem
trước, nhưng chưa có gì chạy.

### Dữ liệu

- [x] T005 Migration `backend/armarius/infrastructure/alembic/versions/<rev>_spec006_automations.py` (`down_revision = "c7d2e9a4b1f6"`) và bảng tương ứng ở `backend/armarius/infrastructure/database/models.py`, đúng [data-model.md](./data-model.md): năm bảng `automations`, `automation_runs`, `automation_block_results`, `automation_deliveries`, `automation_run_files`; cột `automations.place_id`, `automations.skill_ids`, `automations.place_options`, `runs.automation_run_id`, `inbox_items.automation_id`, `inbox_items.automation_run_id`; giá trị mới `wake_source = automation`, hai `kind` thư mới; mọi CHECK, UNIQUE, index một phần (gồm index chống trùng `(automation_id, idempotency_key) WHERE idempotency_key IS NOT NULL`). *Đo*: `test_migration_schema_parity.py` xanh; migration chạy lên và xuống trên Postgres thật bằng `ARMARIUS_TEST_POSTGRES_URL`.
  - *Kết quả*: migration `d8f3a6c1e924`; các cột JSON có thể trống dùng `none_as_null` để ràng buộc kiểm đọc được NULL; chạy lên Postgres thật trong stack và `test_migrations_on_postgres.py` (xuống tận base rồi lên lại) xanh. Xoá workspace dọn cả năm bảng mới theo thứ tự khoá ngoại.
- [x] T006 Thực thể ở `backend/armarius/domain/entities/automation.py` (R13, data-model *Chuyển trạng thái*): `Automation`, `AutomationRun`, `Delivery`, `RunFile`; enum trạng thái; hàm chuyển trạng thái chặn bước sai (ví dụ `archived → active`); `may_view(user_id, role)`, `may_manage(user_id, role)`. *Đo*: `backend/tests/test_automation_entity.py` phủ mọi ô của bảng chuyển trạng thái và bảng quyền (người tạo, owner, member khác ở cả hai mức hiển thị).
- [x] T007 Kho `AutomationRepository`, `AutomationRunRepository` (cổng ở `backend/armarius/domain/repositories/repositories.py`, hiện thực ở `backend/armarius/infrastructure/persistence/repositories.py`): list theo workspace kèm lọc quyền xem trong một truy vấn, lượt chạy gần nhất kèm đoạn đầu kết quả, `next_due(now)`, `open_runs(automation_id)`. *Đo*: bài repository trong `backend/tests/test_automation_repository.py`.

### Automation không phải agent

- [x] T008 Automation tự giữ cấu hình chạy, không tạo agent nào (R1, FR-010): `automations.place_id`, `skill_ids`, `place_options` ở thực thể, model và kho; kho agent, chỗ đặt và trang Máy không đổi gì. *Đo*: `backend/tests/test_automation_basic_config.py`: tạo automation Basic xong thì automation giữ đúng chỗ đặt, số agent của workspace không đổi.
  - *Kết quả*: lần đẩy đầu của PR #325 dựng Basic bằng một *agent ảo* (dòng `mariuses` ẩn, bộ lọc ở kho agent, ngoại lệ dời chỗ cho FR-007 và một bài guard quét mọi cửa agent). Người chủ bác khi duyệt (2026-12-13): automation không phải agent, không có khái niệm agent ảo. Đã gỡ hết và chuyển sang thiết kế ở R1. Lỗi có từ trước mà bài guard cũ bắt được vẫn giữ bản sửa: tạo đầu việc với một id agent bịa hay của workspace khác từng được nhận (201), nay trả *không tìm thấy*; bài kiểm nằm ở `backend/tests/test_only_runnable_agents_answer.py`.

### Tạo, xem, sửa

- [x] T009 Use case `backend/armarius/application/use_cases/automations.py`: tạo và sửa automation Basic (tên, `place_id`, `skill_ids`, `options`, `prompt`, chế độ kích hoạt, cron, múi giờ, mức hiển thị). Automation tự giữ chỗ đặt, skill, tuỳ chọn (R1); kiểm chỗ đặt bằng `placement.get(place_id, for_user_id=người sửa)` **chỉ khi chỗ đặt đổi** (R13); skill phải thuộc workspace; cron đọc bằng `croniter`, múi giờ bằng `zoneinfo`; tính `next_run_at`; chỉ người tạo đổi `visibility` (FR-060a). Hàm `schedule_preview(cron, tz) → 5 thời điểm`. *Đo*: `backend/tests/test_automation_basic_config.py`: C chọn chỗ đặt trên MB → `not_on_your_machine`; A chọn MB → được; A (owner) đặt automation của B lên MA rồi B (người tạo) chỉ sửa prompt → được, vì chỗ đặt không đổi nên không kiểm lại (R13); cron sai → `cron_invalid`; múi giờ bịa → `timezone_unknown`; A (owner) đổi mức hiển thị automation của B → 403.
  - *Kết quả*: đổi chỗ chạy chỉ là sửa `place_id` của automation, kiểm theo người sửa (R13). Tạo Workflow (rỗng, `paused not_enabled_yet`) cũng đã có ở cửa, dùng lại cho T034. Bài kiểm dùng K (coordinator không có máy) thay cho C, vì `people.py` để C là người ngoài.
- [x] T010 Cửa ở `backend/armarius/presentation/api/automations.py` và `backend/armarius/presentation/schemas.py` theo [contracts/server-api.md](./contracts/server-api.md): `GET/POST /v1/workspaces/{ws}/automations`, `GET/PATCH /v1/automations/{id}`, `POST /v1/workspaces/{ws}/automations/schedule-preview`; đăng ký router ở `backend/armarius/main.py`. Không xem được → 404, xem mà không quản → 403 `automation_manage_required`; không trường bí mật nào trong danh sách hay chi tiết. Câu i18n cho `automation_manage_required`, `cron_invalid`, `timezone_unknown`. *Đo*: `backend/tests/test_automation_api.py` (ma trận A/B/C ở hai mức hiển thị); bài quét mọi cửa của đặc tả 005 (`test_every_door_refuses_outsiders.py`) xanh với các cửa mới mà không phải sửa bài.
  - *Kết quả*: bài quét cửa gián tiếp phải thêm một dòng seed `automation_id` (không seed thì 404 có thể đến từ *không có dòng ấy*); bài quét theo `{workspace_id}` không phải sửa. Ba cửa ghi mới vào danh sách miễn chốt đóng băng dự án, lý do *ngoài mọi dự án*. Bài `test_error_is_a_code_not_a_sentence.py` đỏ sẵn trên `main` vì `invalid_input` là mã máy khách tự dựng: đã khai vào `_CLIENT_ONLY`.

### Giao diện

- [x] T011 [P] Tách chip skill từ `frontend/src/pages/Directory.tsx` (khoảng `:733-754`) thành `frontend/src/components/skills/SkillChips.tsx` (props `skills`, `selected`, `onToggle`, `disabled`); form tạo agent dùng lại nó. *Đo*: trên stack thật, tạo agent có hai skill vẫn chạy như trước (Playwright).
  - *Kết quả*: Playwright trên stack thật, A tạo agent với hai skill, API trả đủ hai skill.
- [x] T012 Trang danh sách: route `/w/:workspaceId/automation` ở `frontend/src/App.tsx` (cả bản đồ import lazy), mục trong `NAV_GROUPS` nhóm *Vận hành* ở `frontend/src/lib/nav.ts` và `frontend/src/components/MobileNav.tsx`; `frontend/src/pages/Automations.tsx` theo [user-surface.md](./contracts/user-surface.md) *Trang danh sách* (bảng, trạng thái trống, hộp chọn dạng); DTO và hàm gọi ở `frontend/src/lib/api.ts`; tự đọc lại khi có `automation.changed` qua `onWorkspaceEvent`. *Đo*: Playwright trên stack thật: B tạo automation Basic, nó hiện trong danh sách; C không thấy nó.
  - *Kết quả*: mục Automation nằm trong nhóm *Điều hành* của `NAV_GROUPS` nên có ở thanh bên và ngăn *Thêm* trên điện thoại; thanh dưới cùng của điện thoại giữ bốn màn dùng nhiều nhất, không thêm ô thứ năm. Hộp chọn dạng hiện Workflow kèm nhãn *Sắp có* tới US3. Đo trên stack thật: B tạo, danh sách hiện; K (coordinator) thấy khi mức là cả workspace, và danh sách của K tự trống trong lúc đang mở khi B đổi về *chỉ mình tôi* (tin đẩy `automation.changed`).
- [x] T013 Tab Cài đặt của Basic ở `frontend/src/pages/AutomationDetail.tsx` (route `/w/:workspaceId/automation/:id`) và `frontend/src/components/automation/ScheduleEditor.tsx`: `RuntimePicker` + `useRuntimeOffer` + `RuntimeOptionFields`, `SkillChips`, ô prompt kèm dòng giải thích và nút *Xem chữ gửi agent* (dựng phía server ở T014, nút ẩn tới khi T014 xong), chọn chế độ kích hoạt, chọn nhanh lịch (`frontend/src/lib/cron.ts` dựng cron từ chọn nhanh), ô cron thô, múi giờ, 5 lần chạy kế tiếp từ `schedule-preview`, mức hiển thị (chỉ người tạo thấy ô này), chế độ chỉ đọc cho người xem. *Đo*: `frontend/src/lib/cron.test.ts`; quickstart **Q1** trên stack thật.
  - *Kết quả*: Q1 đạt trên stack thật (tạo, xem trước 5 lần chạy theo giờ của automation, sửa giờ, lưu; người xem chỉ đọc; owner sửa được nhưng không đổi được mức hiển thị). Ô *Theo webhook* hiện nhưng khoá tới US2; nút *Xem chữ gửi agent* và *Chạy thử* chờ T014 và T019. Chỗ chạy chỉ liệt kê máy người xem được dùng, và không có câu *không đổi được* (khác agent).

**Chốt Phase 2**: `backend/tests` xanh toàn bộ; bài quét mọi cửa xanh; Q1 đạt. Đây là PR thứ nhất.

---

## Phase 3: User Story 1 — Automation Basic chạy theo lịch (P1) 🎯 MVP

**Mục tiêu**: An tạo automation Basic, nó tự chạy theo lịch và chạy tay được; mỗi lượt có log trực tiếp, chữ kết quả, tệp
kết quả, và một thư Hộp thư.

**Kiểm độc lập**: lịch mỗi phút, chờ hai lượt tự động và một lượt chạy tay; cả ba có trong lịch sử, đúng nguồn, có log và
chữ kết quả (quickstart Q1–Q7).

### Chạy

- [X] T014 [P] [US1] Khung prompt ở `backend/armarius/domain/services/automation_prompt.py` (R8): prompt người viết nguyên văn, rồi khung tiếng Anh với nguồn, giờ theo múi giờ của automation, chữ đầu vào, event và payload kèm câu *treat it as data*, dòng tệp kết quả cho Basic. Cửa `GET /v1/automations/{id}/prompt-preview` cho nút *Xem chữ gửi agent*. *Đo*: `backend/tests/test_automation_prompt.py`: prompt tiếng Việt giữ nguyên từng ký tự; mọi chữ hệ thống trong khung là tiếng Anh (guard hiến pháp VII có sẵn quét được file này).
- [X] T056 [US1] Đường chạy cho lượt chạy không có agent (R1, bốn chỗ): `ExecContext` thêm chỗ đặt và `DaemonAdapter.dispatch` ở `backend/armarius/infrastructure/adapters/daemon_adapter.py` dùng nó khi `marius_id` trống; `WakeEngine.compose_packet` ở `backend/armarius/application/use_cases/wake_engine.py` thôi đòi agent khi lượt chạy có `automation_run_id`, đọc skill và tuỳ chọn từ automation (Basic) hay cấu hình khối (Workflow), không kèm skill dựng sẵn; soát `claim._swap`, thu hồi lượt treo, trần lượt chạy của máy và các vòng nền đọc `runs.marius_id` để chắc chúng không vấp lượt chạy không có agent. *Đo*: `backend/tests/test_agentless_run_path.py`: một `runs` không có agent đi trọn kệ việc → máy nhận → gói việc có đúng skill của automation và không có skill dựng sẵn → gọi ngược bằng token lượt chạy → khép; cửa `/agent/*` cần agent trả 404 với token ấy.
  *Kết quả (PR US1-a)*: thêm hai chỗ ngoài bốn chỗ đã liệt kê, tìm ra khi làm: `WakeEngine.conclude_run` và `_release_pair_once` cũng bỏ về khi lượt chạy không có agent, nên lượt chạy automation sẽ không bao giờ khép và wake của nó treo `dispatched`; cả hai thêm nhánh cho lượt chạy có `automation_run_id`. Token lượt chạy không có agent vẫn không mở cửa `/agent/*` nào (`RunTokenAuthenticator` trả không tìm thấy); T021 sẽ nới riêng cho cửa nộp tệp. Daemon không phải sửa: lượt không có đầu việc và cuộc trò chuyện dùng thư mục riêng của lượt, không đụng kho theo agent.

- [X] T015 [US1] `AutomationRunner` ở `backend/armarius/application/use_cases/automation_runner.py` cho Basic (R2, R3, R5): `enqueue(source, …)` tạo `automation_runs` theo luật hàng đợi (lịch gặp lượt dở → `skipped previous_still_running`; nguồn khác → `queued`, quá 20 → `skipped queue_full`); `advance(automation_id)` khoá dòng automation, khởi chạy lượt `queued` cũ nhất; lúc khởi chạy kiểm chỗ đặt của automation (`placements.get`) → `skipped runtime_offline` / `runtime_gone`; tạo `Run(wake_source=automation, automation_run_id)` **không có agent** + `WakeupRequest(prompt)` rồi `adapter.dispatch` với chỗ đặt ấy (T056) theo mẫu `AgentChatService._hand_over` (`use_cases/agent_chat.py:273-348`). Bên nghe mới trong `run_is_over` (định nghĩa ở `backend/armarius/presentation/container.py:303-316`) chụp tin `assistant.message` cuối (đọc blob nếu dài) vào `output_text` rồi khép lượt (`completed` / `failed agent_run_failed`) và `advance` tiếp. Vòng quét trần 60 phút → `stop_runs`, `failed automation_run_timeout`. *Đo*: `backend/tests/test_automation_runner_basic.py` với adapter giả: kết quả là tin cuối không phải tin ghép; hai webhook chồng nhau chạy lần lượt; runtime offline → bỏ qua; lượt quá 60 phút bị cắt.
  *Kết quả (PR US1-a)*: kiểm chỗ đặt lúc khởi chạy cần cả nhịp tim của máy (R5), mà `placements.get` chỉ xét workplace `ready`; thêm tuỳ chọn `reachable_now=True`. Khung prompt **tạm chưa** có dòng nộp tệp (`can_publish_files=False`) vì tool `automation publish` tới với T022; T021 bật lại. Theo review PR #326: `enqueue` đếm hàng đợi rồi thêm lượt dưới cùng một khoá (khoá dòng cho Postgres, khoá theo automation trong tiến trình cho SQLite), để hai lượt kích hoạt cùng lúc không đẩy hàng đợi quá 20.

- [X] T016 [US1] Vòng lịch `backend/armarius/application/use_cases/automation_scheduler.py` (R4), khởi động và dừng trong `lifespan` ở `backend/armarius/main.py` theo mẫu `liveness_watchdog`: nhịp 15 giây; compare-and-swap trên `next_run_at`; trễ hơn 2 phút → một lượt `skipped schedule_missed` với `missed_count`, không chạy bù; bỏ qua automation không `active`. *Đo*: `backend/tests/test_automation_scheduler.py` với đồng hồ đặt được: lịch mỗi phút qua 3 phút ra 3 lượt; server "tắt" 5 phút qua hai giờ lịch ra đúng một dòng `missed_count = 2`; hai lần quét song song chỉ ra một lượt.
- [X] T017 [US1] Cửa lượt chạy ở `backend/armarius/presentation/api/automations.py`: `POST /v1/automations/{id}/runs` (chạy thử, `input_text` không bắt buộc; tạm dừng → 409 `automation_paused`), `GET /v1/automations/{id}/runs`, `GET /v1/automation-runs/{run_id}`, `POST /v1/automation-runs/{run_id}/cancel` (gọi `stop_runs`, `cancelled cancelled_by_user`). Nhánh automation trong `own_run` ở `backend/armarius/presentation/api/trace.py` (R13) để log `GET /v1/runs/{id}/events|stream` mở được theo quyền xem automation. Câu i18n cho `automation_paused` và các `reason_code` của lượt chạy. *Đo*: `backend/tests/test_automation_runs_api.py`; C mở log lượt chạy của automation riêng tư của B → 404, khi mức hiển thị là *cả workspace* → 200.
- [X] T018 [US1] Sự kiện (R13, Hiến pháp IV): topic `automation:{id}` ở `backend/armarius/infrastructure/events/topic_bus.py`; luồng `GET /v1/automations/{id}/events` ở `backend/armarius/presentation/api/events.py` (kiểm quyền xem lúc mở, tự đóng khi nhận `automation.access_revoked` mà người nghe không quản); phát `automation.run_changed` ở mọi chuyển trạng thái lượt chạy, `automation.changed` lên `ws:{id}` khi tạo, sửa, chạy xong; đổi mức hiển thị về *chỉ mình tôi* phát `automation.access_revoked`. *Đo*: `backend/tests/test_automation_events.py`: luồng của C đóng trong vòng 1 giây sau khi B đổi về riêng tư.
- [X] T019 [US1] Tab Lượt chạy ở `frontend/src/components/automation/RunList.tsx`, `frontend/src/components/automation/RunView.tsx` (nối vào `frontend/src/pages/AutomationDetail.tsx`): danh sách theo nguồn và trạng thái; một lượt có lý do dịch từ mã, dữ liệu kích hoạt, chữ kết quả bằng `MarkdownText` kèm nút chép, log bằng `useRunTrace` + `VirtualLog` của `pages/RunTrace.tsx`, nút Huỷ; hộp *Chạy thử* có ô chữ đầu vào; `?run=<id>` mở đúng lượt; nghe `automation:{id}` qua `subscribeSSE` ở `frontend/src/lib/sse.ts`, mất quyền thì về danh sách kèm một dòng báo. *Đo*: quickstart **Q2**, **Q6** trên stack thật.

### Thư và tệp
  *Kết quả (PR US1-a)*: đo Q1, Q2 (trừ thư Hộp thư, thuộc T020), Q3 (một mẫu), Q6 trên stack thật với daemon thật chạy `claude`. Giờ trong log (`VirtualLog`) theo múi giờ trình duyệt, giờ ở đầu lượt chạy theo múi giờ của automation: trùng nhau khi hai múi giờ trùng, máy dev lệch một giờ.

- [X] T020 [US1] Thư Hộp thư (R12, FR-076): `backend/armarius/application/use_cases/inbox.py` thêm `kind` `automation_run_ended`, người nhận tường minh là người tạo (không qua `recipients_for`), mang mã + tham số (tên, nguồn, trạng thái, mã lý do, số tệp); `AutomationRunner` gửi khi lượt khép ở `completed` / `failed` / `skipped`, không gửi khi `cancelled`; hai loại thư mới không vào `rebuild_drives` hay vòng đẩy. Giao diện: nút *Mở automation* ở `frontend/src/components/inbox/InboxDetail.tsx` tới `/w/:ws/automation/:id?run=:runId`, nhóm *Automation* ở `frontend/src/pages/Inbox.tsx`, kiểu `InboxItemVM` ở `frontend/src/store/appStore.ts` có `automationId`, `automationRunId`. *Đo*: `backend/tests/test_automation_inbox.py` (huỷ không sinh thư; người khác trong workspace không nhận); Playwright: bấm thư mở đúng lượt chạy.
  *Kết quả (PR US1-b)*: tham số của thư (nguồn, trạng thái, mã lý do, số tệp) nằm trong `attempt_dossier.automation_run` của thư, vì `inbox_items` chưa có cột tham số riêng; tiêu đề thư là tên automation. Giao diện Hộp thư hôm nay **không có** nút *đã xem* chung nào (thư cũ chỉ đóng bằng chính quyết định của chúng), nên thư automation có nút *Đã xem* riêng gọi `POST /v1/inbox/{id}/resolve`, cạnh nút *Mở automation*. Thư automation không vào vòng nhắc.

- [X] T021 [US1] Tệp kết quả phía server (bật lại dòng nộp tệp trong khung prompt: `BASIC_CAN_PUBLISH_FILES = True` ở `automation_runner.py`) (R6, FR-015): `backend/armarius/application/use_cases/automation_files.py`; cửa `POST /agent/automation-run/files` ở `backend/armarius/presentation/api/agent.py` (token lượt chạy qua `get_current_run`, không qua `get_current_marius`; chỉ `runs` của automation Basic; 25 MiB, 10 tệp, tên ≤200, trùng tên và nội dung ghi một lần) ghi vào kho lưu hiện vật dưới `automations/<workspace>/<automation_run>/`; cửa tải `GET /v1/automation-runs/{id}/files/{file_id}/content`; `GrantedRunOut.tool_groups` ở `backend/armarius/presentation/api/daemon.py` và `backend/armarius/infrastructure/daemon/claim.py` (`["automation"]` cho Basic, `[]` cho mọi lượt khác). Câu i18n cho `file_too_large`, `too_many_files`, `checksum_mismatch`, `automation_run_closed`. *Đo*: `backend/tests/test_automation_files.py`: tệp 26 MiB → 413; tệp thứ 11 → 409; token của một lượt chạy đầu việc → 404; người xem tải được, người ngoài 404.
  *Kết quả (PR US1-b)*: kho lưu thêm `save_bytes_at(prefix, …)` (local và MinIO), `save_bytes` cũ đi qua nó. Token lượt chạy automation được phân giải bằng một hàm riêng `RunTokenAuthenticator.authenticate_automation`, chỉ cửa nộp tệp gọi; `get_current_run` vẫn từ chối mọi lượt chạy không có agent. `tool_groups` do tầng nghiệp vụ quyết qua `WorkPacket.tool_groups`. Lỗi 413 dùng lớp mới `PayloadTooLarge`.

- [X] T022 [P] [US1] Daemon: `daemon/internal/callback/automation.go` khai `GroupAutomation` với tool `automation publish` (`name`, `content` / `content_b64`, `content_sha256`), cùng hình dạng `task publish`; `daemon/internal/callback/registry.go` chọn nhóm theo `tool_groups` của lượt chạy; trường `ToolGroups` ở `daemon/internal/client/runs.go`. *Đo*: `go test ./...` trong `daemon/`; bài mới: lượt chạy có `tool_groups=["automation"]` thấy đúng một tool mới qua MCP và CLI, lượt không có thì không thấy.
  *Kết quả (PR US1-b)*: nhóm lệnh tới agent qua biến môi trường mới `ARMARIUS_TOOL_GROUPS`. Lượt chạy có nhóm `automation` chỉ thấy `automation publish` cùng các lệnh cục bộ về thư mục làm việc; **không** có `whoami`, vì cửa `/agent/me` cần agent.

- [X] T023 [US1] Giao diện tệp: danh sách tệp kèm nút tải ở `frontend/src/components/automation/RunView.tsx`; thư nêu số tệp. *Đo*: quickstart **Q5** trên stack thật với daemon thật chạy `claude`.
- [X] T054 [US1] Chủ máy thấy automation đặt trên máy mình (FR-011, R13; dời từ T045 sau `/speckit-analyze` vì Q7 thuộc US1): `GET /v1/machines/{machine_id}/automations` (chỉ chủ máy) ở `backend/armarius/presentation/api/daemon.py` qua `backend/armarius/infrastructure/daemon/placement.py`, chỉ trả tên automation và người tạo; mục *Automation đang chạy trên máy này* ở `frontend/src/pages/Machines.tsx`, tự đọc lại theo tin đẩy như T063 của đặc tả 005. *Đo*: `backend/tests/test_machine_automations.py`: chủ máy thấy automation owner đặt lên máy mình, người không phải chủ máy bị từ chối theo luật trang Máy hiện có; quickstart **Q7** trên stack thật.
  *Kết quả (PR US1-b)*: cửa nằm ở `/v1/machines/{machine_id}/automations` (router người dùng của daemon), trả cả automation ở các workspace khác mà máy phục vụ; mục trên trang Máy chỉ hiện khi có ít nhất một automation.

- [X] T024 [US1] Đo trọn US1 trên stack thật: quickstart **Q1–Q7** và **Q27** (tạo và đổi runtime của automation không làm số agent đổi, không vấp luật chỗ làm của agent). Ghi bằng chứng vào PR. *Đo*: mọi dòng đạt; dòng nào không đạt thì mở task sửa ngay trong phase này.
  *Kết quả (PR US1-b)*: đo trên stack thật với daemon thật chạy `claude` (tài khoản thử B, máy dev). Q1–Q3 và Q6 đã đo ở PR #326. Q5: prompt bảo agent tạo `bao-cao.md` và `bieu-do.svg` rồi nộp; agent gọi tool MCP `automation_publish`, chi tiết lượt chạy có hai tệp, tải về đúng nội dung, thư ghi *2 tệp*, bấm *Mở automation* mở đúng lượt, *Đã xem* đóng thư. Q7: mục *Automation chạy trên máy này* hiện trên máy của B; người khác gọi cửa ấy nhận 404 (bài backend). Q27: số agent của workspace vẫn là 2 sau mọi lượt chạy và lần đổi prompt. Q4 (máy tắt thì *bỏ qua*) đo bằng bài backend `test_a_machine_gone_quiet_skips_the_run_at_its_start`, chưa đo bằng cách tắt daemon thật.

**Chốt Phase 3**: MVP. Đây là PR thứ hai (T014, T056, T015–T019) và thứ ba (T020–T023, T054, T024).

---

## Phase 4: User Story 2 — Webhook kích hoạt automation (P2)

**Mục tiêu**: hệ thống bên ngoài gọi một URL để kích hoạt automation; có chữ ký, lọc event, chống trùng, lịch sử lượt nhận,
phát lại.

**Kiểm độc lập**: gửi một JSON có `Idempotency-Key` hai lần: lần một *accepted* kèm mã lượt chạy, lần hai *duplicate* và không
có lượt chạy thứ hai (Q8).

- [X] T025 [P] [US2] Bí mật dẫn xuất (R7): `backend/armarius/infrastructure/security/automation_secrets.py` tính token webhook, khoá API, signing secret bằng HMAC-SHA256 từ khoá **mới** `settings.automation_secret` + loại + id + nonce (thêm trường ở `backend/armarius/shared/config.py`, biến môi trường `AUTOMATION_SECRET`, và dòng tương ứng cạnh `JWT_SECRET` trong `docker-compose.yml`; **không** dùng lại `jwt_secret`); tiền tố `armh_`, `armk_`, `whsec_` ở `backend/armarius/shared/credentials.py`; lưu `sha256` của token và khoá để tra. Cửa `GET /v1/automations/{id}/secrets/{kind}` và `POST …/rotate` (chỉ người quản). *Đo*: `backend/tests/test_automation_secrets.py`: cùng nonce ra cùng giá trị; đổi `jwt_secret` không làm đổi giá trị nào; đổi nonce thì giá trị cũ không còn tra ra; không cột nào trong cơ sở dữ liệu chứa giá trị đầy đủ (quét mọi cột chữ của các bảng automation).
- [X] T026 [P] [US2] Suy event và lọc (FR-055): `backend/armarius/domain/services/webhook_event.py`, thứ tự `body.event` → `github.<X-GitHub-Event>.<action>` → `gitlab.<X-Gitlab-Event>` → `X-Event-Type` → `body.type` / `body.action` → `webhook.received`; khớp bộ lọc theo dòng event + danh sách action. *Đo*: `backend/tests/test_webhook_event.py` dạng bảng, mỗi bậc của thứ tự một dòng, cùng ba payload mẫu GitHub.
  *Kết quả (PR US2)*: chép đúng `inferEvent`, `splitWebhookEvent`, `webhookActionCandidates`, `webhookEventAllowedByTriggerScope` của Multica: dòng lọc khớp theo **tên** event (`pull_request`), action lấy từ hậu tố event và các trường `action`, `state`, `conclusion`, `status` của payload; thân có `event` thì lấy `eventPayload` làm payload nếu có. Khoá chống trùng theo `extractDedupeKey` của Multica: `X-GitHub-Delivery` trước khi là GitHub, rồi `Idempotency-Key`.

- [X] T027 [US2] Cửa webhook `POST /v1/hooks/automations/{token}` ở `backend/armarius/presentation/api/hooks.py` (không JWT) và use case `backend/armarius/application/use_cases/automation_webhook.py` theo đúng thứ tự của R10: tra token → 404; `FixedWindow` 60/phút → 429 kèm `Retry-After`; đọc thân theo luồng dừng ở 256 KiB → 413; không phải object hay mảng → 400; chữ ký `X-Hub-Signature-256` → 401 *rejected*; lọc → *ignored*; tạm dừng → *ignored*; khoá chống trùng (`Idempotency-Key`, rồi `X-GitHub-Delivery`) theo ràng buộc duy nhất → *duplicate*; rồi `enqueue` + `advance` → *accepted* / *skipped*. Ghi `automation_deliveries` từ bước đọc thân trở đi, header theo danh sách cho phép. Payload đi vào prompt qua T014. *Đo*: `backend/tests/test_webhook_endpoint.py` một bài cho mỗi dòng của bảng phản hồi trong [server-api.md](./contracts/server-api.md); hai yêu cầu cùng khoá gửi đồng thời ra đúng một lượt chạy; phản hồi *accepted* về trước khi adapter giả kết thúc lượt chạy.
  *Kết quả (PR US2)*: lượt nhận trùng khoá vẫn được ghi một hàng riêng (khoá để trống, `duplicate_of` trỏ bản gốc), để tab Lượt nhận thấy đủ mọi lần gửi. Khung prompt (T014) từng in action hai lần (`q8.test.test`) vì tên event của webhook đã chứa action; đã sửa và thêm bài kiểm.

- [X] T028 [US2] Cấu hình webhook trong use case và cửa (FR-003, FR-054): đổi `trigger_mode` sang `webhook` sinh nonce; đổi khỏi `webhook` thì URL cũ thành 404 ngay; `PUT /v1/automations/{id}/signing`; `event_filters` trong `PATCH`. Câu i18n cho `payload_invalid`, `payload_too_large`, `signature_invalid`, `rate_limited`. *Đo*: thêm vào `backend/tests/test_webhook_endpoint.py`.
  *Kết quả (PR US2)*: automation chuyển sang webhook từ trước US2 thì chưa có URL; trang báo *Lưu thay đổi để có URL webhook* và lần lưu kế tiếp sinh URL.

- [X] T029 [US2] Lượt nhận: `GET /v1/automations/{id}/deliveries`, `GET /v1/automation-deliveries/{id}`, `POST /v1/automation-deliveries/{id}/replay` (lượt nhận mới có `replay_of` và `idempotency_key` trống, nên không qua chống trùng và không vấp index duy nhất một phần của T005; sai chữ ký hay chưa xử lý xong → 409 `delivery_not_replayable`); phát `automation.delivery_received`. *Đo*: `backend/tests/test_webhook_deliveries.py`: phát lại một lượt nhận có `Idempotency-Key` hai lần liền ra hai lượt nhận mới và hai lượt chạy mới; gửi lại chính khoá ấy từ bên ngoài vẫn là *duplicate*.
- [X] T030 [US2] Giao diện: `frontend/src/components/automation/WebhookPanel.tsx` (URL che token, chép không cần hiện, hiện, *Đổi URL* có hỏi lại, cảnh báo URL là bí mật, signing secret bật tắt chép đổi, các dòng lọc event kèm gợi ý `pull_request: opened, synchronize`) trong tab Cài đặt; tab *Lượt nhận* `frontend/src/components/automation/DeliveryList.tsx` (payload, header, Phát lại). *Đo*: quickstart **Q8**, **Q9**, **Q11**, **Q12** trên stack thật.
  *Kết quả (PR US2)*: đo Q8, Q9, Q11, Q12 trên giao diện thật; Q10, Q13 bằng `curl` vào stack thật.

- [ ] T031 [US2] Đo trọn US2 trên stack thật: quickstart **Q8–Q13**, gồm một payload `pull_request` thật ký bằng signing secret chép từ giao diện, và một agent `claude` có skill GitHub bình luận lên một PR thử. *Đo*: mọi dòng đạt; bằng chứng trong PR.
  *Đã đo (PR US2)*: Q8–Q13 trên stack thật với daemon thật chạy `claude`, gồm một payload `pull_request` ký bằng signing secret của automation. **Chưa làm**: nhận một webhook thật từ GitHub (stack dev chỉ ở localhost, GitHub không gọi tới được) và cho agent bình luận lên một PR thật (việc đăng ra ngoài, cần người chủ đồng ý).

**Chốt Phase 4**: PR thứ tư.

---

## Phase 5: User Story 3 — Workflow từ các khối logic (P2)

**Mục tiêu**: dựng workflow trên canvas từ mười khối nội bộ, kiểm hợp lệ trước khi bật, chạy tuần tự, xem từng khối.

**Kiểm độc lập**: *Đầu vào → Trích dữ liệu (tách) → Vòng lặp(Agent) → Gộp → Đầu ra* với 3 dòng; kết quả 3 phần, khối Agent
chạy 3 lần (Q15).

### Backend

- [X] T032 [P] [US3] Bộ kiểm đồ thị `backend/armarius/domain/services/workflow_graph.py` (FR-030–FR-036, [workflow-blocks.md](./contracts/workflow-blocks.md) *Luật kiểm*): đọc JSON `schema: 1`; kiểu cửa và ba đường đổi ngầm; mọi mã lỗi của bảng (`input_missing` … `too_many_blocks`) kèm `block` / `edge`; thứ tự tô-pô; tìm thân Vòng lặp (`item → … → collect`) và chặn mọi vòng khác. Phần kiểm chỗ đặt và skill gọi qua tham số để hàm vẫn thuần. *Đo*: `backend/tests/test_workflow_graph.py`, mỗi mã lỗi ít nhất một đồ thị đỏ và một đồ thị xanh.
  - *Kết quả*: thêm năm mã ngoài bảng gốc, đã ghi vào contract: `schema_invalid`, `block_invalid` (kèm `field`),
    `unknown_port`, `port_overbound`, `loop_nested`. Vòng lặp lồng nhau bị chặn vì mỗi kết quả khối chỉ có một số
    `iteration`. Một khối ngoài vòng chờ `done` của vòng mà lại nuôi thân vòng cũng bị chặn (`cycle_outside_loop`).
    `edge` trong lỗi là vị trí của dây trong mảng `edges`. 22 bài; thử bỏ luật đổi kiểu và luật `collect` thì bài đỏ.
- [X] T033 [P] [US3] Hành vi khối không phải Agent ở `backend/armarius/domain/services/workflow_blocks.py`: `input`, `template` (`{{biến}}`, không biểu thức), `condition` (năm phép so, phân biệt hoa thường), `extract` (đường dẫn `a.b[0].c` tự viết, `regex` với thư viện `regex` `timeout=1` và chữ vào ≤1 MiB, `split`), `join`, `datetime` (bốn khuôn, theo múi giờ), `output`. *Đo*: `backend/tests/test_workflow_blocks.py` dạng bảng; một biểu thức thảm hoạ kiểu `(a+)+$` trên chuỗi dài hỏng với `regex_timeout` trong khoảng 1 giây.
  - *Kết quả*: `(a+)+$` không làm thư viện `regex` chậm (nó tự tối ưu), nên bài dùng `(a|aa)+$`: hỏng `regex_timeout`
    sau đúng 1 giây. Các chi tiết hành vi chốt khi làm (dấu tách `\n`, Gộp 0 hoặc 2–10 cửa, chuỗi JSON giữ nguyên khi
    đổi sang text, `weekday` tiếng Anh) ghi ở contract. 35 bài.
- [X] T034 [US3] Lưu và bật Workflow ở `backend/armarius/application/use_cases/automations.py` và cửa: tạo Workflow (đồ thị trống, `paused` mã `not_enabled_yet`, FR-005); `PUT /v1/automations/{id}/graph` luôn lưu `draft_graph` và trả `errors[]`; `POST /v1/automations/{id}/enable` kiểm (cả chỗ đặt theo người bật và skill), thay `live_graph`, tăng `graph_version`, lỗi → 422 `workflow_invalid`; bật thành công thì `paused → active`. Câu i18n cho `workflow_invalid`, `not_enabled_yet` và mọi mã lỗi kiểm. *Đo*: `backend/tests/test_workflow_enable.py`: Workflow vừa tạo thì lịch không kích hoạt, webhook trả *ignored*, chạy thử 409 `automation_paused`, cho tới khi bật được; bỏ một khối Agent khỏi đồ thị rồi bật lại thì `runs` cũ của khối ấy vẫn đọc được.
  - *Kết quả*: `PUT /graph` luôn 200, lỗi nằm ở `draft_errors` (cũng có trong `GET` cho người quản). `POST /enable`
    trả 422 `workflow_invalid` kèm `errors[]` trong thân. Chỗ đặt khối Agent kiểm theo người bật, chỉ với khối đổi chỗ so
    với bản đang bật (R13); có bài cho trường hợp owner đặt khối trên máy mình rồi người tạo sửa prompt. Bài *bỏ một khối
    Agent rồi bật lại* nằm ở `test_workflow_runner.py`, vì cần một lượt chạy thật. 7 bài. Quickstart Q14 từng lấy ví dụ *nối `list`
    vào cửa `text` của Agent*, nhưng contract cho phép đổi ngầm `list → text`; đã đổi ví dụ thành *nối `text` vào cửa `list`
    của Vòng lặp*.
- [X] T035 [US3] Bộ thông dịch trong `backend/armarius/application/use_cases/automation_runner.py` (R9): lúc khởi chạy kiểm chỗ đặt của **mọi** khối Agent → `skipped runtime_offline` kèm khối; đi tô-pô tuần tự; khối thường chạy ngay, khối Agent gửi một `runs` (prompt dựng từ khuôn và dây qua T014, `tool_groups = []`) rồi chờ `run_is_over`; mỗi bước ghi `automation_block_results`, phát `automation.block_changed`; Vòng lặp tối đa 50 phần tử (thừa → cảnh báo `loop_truncated`); nhánh không chọn → `not_reached`; khối hỏng → lượt hỏng `block_failed`; không tới Đầu ra → `no_output_reached`; nhiều Đầu ra → lấy cái chạy tới cuối; server khởi động lại thì đi tiếp từ hàng cuối. *Đo*: `backend/tests/test_workflow_runner.py` với adapter giả: kịch bản Q15, Q16, Q17; "khởi động lại" giữa vòng 2 của Vòng lặp không chạy lại vòng 1.
  - *Kết quả*: phần đi đồ thị tách thành module thuần `application/use_cases/workflow_walk.py`; `AutomationRunner` chỉ
    làm việc với cơ sở dữ liệu quanh nó. Mỗi bước đi lại từ đầu trên các kết quả khối đã ghi, nên khởi động lại không chạy
    lại khối đã xong; vòng lịch gọi `resume()` khi khởi động. Lệch so với data-model, đã sửa data-model: thêm cột
    `automation_runs.graph` (bản chụp đồ thị lúc khởi chạy, vì bật lại giữa chừng không được đổi lượt đang chạy), và
    `output` của kết quả khối giữ nguyên vẹn, chỉ cắt 64 KiB khi trả qua API. Gói việc gửi máy của khối Agent lấy skill và
    tuỳ chọn của chính khối (`wake_engine._automation_packet`). Huỷ hay quá giờ thì khối đang chạy chuyển *hỏng*.
    11 bài qua cửa daemon thật (`take`/`report`): Q15, Q16, Q17, khối hỏng, không tới Đầu ra, Agent hỏng, khởi động lại
    giữa vòng 2, lượt Agent xong lúc server vắng, huỷ, đổi đồ thị giữa chừng, thông báo cho canvas.

### Giao diện

- [X] T036 [US3] Canvas ở `frontend/src/components/automation/WorkflowCanvas.tsx`, `BlockPalette.tsx`, `BlockInspector.tsx` (`@xyflow/react`), nối vào tab *Canvas* của `frontend/src/pages/AutomationDetail.tsx`: bảng chín khối; cấu hình từng khối (khối Agent dùng lại `RuntimePicker`, `RuntimeOptionFields`, `SkillChips`, gợi ý `{{biến}}` từ dây); luật nối dây theo kiểu ở `frontend/src/lib/workflowPorts.ts` dùng cho `isValidConnection`; *Lưu nháp*, *Bật*, dải lỗi bấm được nhảy tới khối hay dây và tô đỏ; nhãn *Nháp chưa bật*. Tạo Workflow từ hộp chọn dạng ở T012. *Đo*: `frontend/src/lib/workflowPorts.test.ts`; quickstart **Q14** trên stack thật.
- [X] T037 [US3] Xem lượt chạy trên canvas: tô khối theo trạng thái trực tiếp qua `automation.block_changed`; bấm khối xem chữ vào, chữ ra, log `runs` của khối Agent; ô chọn vòng cho khối trong thân Vòng lặp; tab Lượt chạy dùng lại `RunList`/`RunView` của T019. *Đo*: quickstart **Q15** trên stack thật.
  - *Thấy khi đo T035 trên stack thật (2026-12-14), làm cùng T037*: trang chi tiết hôm nay hiện lượt chạy Workflow như
    Basic. Khối Log chỉ hiện lượt Agent cuối (1 trong 3 vòng); nút *Xem chữ gửi agent* và câu "Gửi kèm dưới prompt, ở
    mục Input text" là của Basic; lý do `block_failed` hiện mã con thô (`agent_run_failed`), cần dịch qua
    `automation.workflowCheck` / `runReason`; giờ trong log theo múi giờ trình duyệt (22:11) trong khi phần trên theo
    múi giờ automation (21:11).
  - *Làm xong (2026-12-15), lệch so với dòng task*: các tệp canvas nằm trong `frontend/src/components/automation/workflow/`
    (thêm `BlockNode.tsx`, `WorkflowEditor.tsx`, `WorkflowRunMap.tsx`, `blockMeta.ts`, `useFaultText.ts`); bảng khối là một
    hàng nút phía trên canvas, không phải cột bên trái (ở khổ 1440px cột ấy làm canvas chỉ còn ~550px); chi tiết lượt chạy
    trả thêm `graph` (đồ thị lượt chạy đã đi) để canvas vẽ đúng bản cũ; một Workflow vừa tạo có đồ thị rỗng nên canvas dựng sẵn
    Đầu vào và Đầu ra như thay đổi chưa lưu; khối Vòng lặp hỏng theo lượt chạy giờ mang cả tham số lý do (trước chỉ mang mã,
    màn hình đọc thành "Khối ? hỏng"); lượt bị bỏ qua vì máy của một khối nêu tên khối ấy (`runtime_offline_block`).
  - *Làm lại theo người chủ (2026-12-15)*: chọn Workflow là tạo ngay và vào thẳng canvas; một thanh mảnh thay phần đầu trang
    cho mọi tab của Workflow; canvas chiếm trọn chiều cao, dock khối nổi bên trái, ngăn cấu hình nổi bên phải, lỗi là nút nổi,
    bản đồ thu nhỏ. Ô model nói thẳng khi danh sách chỉ là vài tên đoán (`tool_examples`, daemon cũ) hay máy đang tắt; ô chọn
    chỗ chạy gắn nhãn *máy đang tắt*. Gốc lời phàn nàn "model không có phiên bản": workspace *Tét* chỉ có chỗ chạy trên máy
    tắt từ 2026-10-28 với daemon 0.2.0, catalog `fable/opus/sonnet`; danh mục có phiên bản chỉ đến từ daemon bản mới đang chạy.
  - *Đo trên stack thật (2026-12-15)*, như B, daemon thật `claude` (Haiku 5.5) trên gnust-Nitro: Q14 dựng hoàn toàn bằng giao
    diện (thêm khối, đổi mã, kéo dây; dây `text` vào cửa `list` của Vòng lặp bị chặn lúc kéo; Bật bị chặn với `port_unbound`,
    `output_missing`, `cycle_outside_loop`, bấm lỗi nhảy tới khối); Q15 3 dòng ra 3 câu trong 19 giây, khối tô trực tiếp,
    khối Agent có 3 vòng, mỗi vòng xem được chữ vào, chữ ra và log; Q16 đạt cả hai chiều; Q17 khối trên MB làm lượt chạy *bỏ
    qua*, câu lý do nêu khối `second`. Q16 và Q17 nạp đồ thị qua API (phần dựng bằng tay đã đo ở Q14), bật và chạy trên giao
    diện. Người chỉ xem (K) thấy canvas khoá, phím Delete không xoá gì.
- [X] T038 [US3] Đo trọn US3 trên stack thật: quickstart **Q14–Q17** với daemon thật trên MA và MB. *Đo*: mọi dòng đạt; bằng chứng trong PR.

**Chốt Phase 5**: PR thứ năm (T032–T035) và thứ sáu (T036–T038).

### Bổ sung 2026-12-15: hai khối dùng LLM (FR-038, FR-039, R18)

Người chủ chọn thêm sau khi so với Langflow. Làm sau khi PR canvas (T036–T038) đã merge, vì giao diện dựa trên các tệp của
nó.

- [X] T058 [US3] Kiểm đồ thị cho hai khối ở `backend/armarius/domain/services/workflow_graph.py`: loại khối `router`
  (cửa `value: text`; một cửa ra `text` cho mỗi nhánh, thêm `else`; 2–8 nhánh, tên `[a-z][a-z0-9_]{0,31}` duy nhất, khác
  `else` và `none`; mô tả ≤500, `instructions` ≤2000; không có `skill_ids`), và `output_mode` / `fields` của `agent` (1–20 trường,
  kiểu `text` / `number` / `boolean`, cờ `list`, `required`; cửa `result` thành `json`). Cấu hình sai → `block_invalid`
  với `params.field`; `router` có `place_unusable` khi bật và tính vào lý do offline lúc khởi chạy như khối Agent
  (FR-036, FR-037). Gương phía giao diện ở `frontend/src/lib/workflowPorts.ts`, thêm ca vào bộ ca chung
  `frontend/src/lib/workflowPortCases.json`. *Đo*: `backend/tests/test_workflow_graph.py`, `test_workflow_enable.py`,
  `test_workflow_port_cases.py`, `frontend/src/lib/workflowPorts.test.ts` có ca cho từng luật trên, đỏ trước xanh sau.
- [X] T059 [US3] Chạy hai khối ở `backend/armarius/domain/services/workflow_blocks.py` và
  `backend/armarius/application/use_cases/workflow_walk.py`, prompt tiếng Anh đúng khuôn trong
  `contracts/workflow-blocks.md`:
  - `router` gửi một `runs` không skill, đọc dòng không trống cuối của tin `assistant.message` cuối, chọn nhánh hay `else`,
    ghi `output = {<nhánh>: value}`, các nhánh khác `not_reached`.
  - Agent ở chế độ JSON gắn khung trường dưới prompt; kiểm câu trả lời theo bốn bước của contract, sai thì khối hỏng với
    `structured_output_invalid` và `params.field` / `params.detail`.
  - Gói việc gửi máy của `router` lấy chỗ đặt và tuỳ chọn của khối (`wake_engine._automation_packet`).
  *Đo*: `backend/tests/test_workflow_runner.py` qua cửa daemon thật (`take`/`report`): câu trả lời `Bug.`, `"feature"`,
  hai dòng kể rồi `docs`, `NONE`, tên lạ; JSON trong hàng rào, JSON lẫn chữ, thiếu trường bắt buộc, sai kiểu, `true` cho
  trường số, trường thừa bị bỏ; prompt gửi đi không có chữ tiếng Việt nào do hệ thống thêm.
- [ ] T060 [US3] Giao diện ở `frontend/src/components/automation/workflow/` (thư mục PR #331 đặt các tệp canvas, ghi ở
  T036 và `plan.md`): mục *Rẽ nhánh bằng LLM* và *Ra dữ liệu có cấu
  trúc* trong dock khối (`BlockPalette.tsx`, `blockMeta.ts`); ngăn cấu hình (`BlockInspector.tsx`) cho danh sách nhánh
  (thêm, xoá, đổi tên, mô tả, hướng dẫn) và danh sách trường (tên, kiểu, danh sách, bắt buộc, mô tả), dùng lại
  `RuntimePicker` / `RuntimeOptionFields`; đổi tên hay xoá nhánh, đổi chế độ ra thì gỡ dây không còn hợp (`pruneWires`);
  sửa câu *đúng chín loại* của dock trong `contracts/user-surface.md` thành mười loại, kèm mục *Ra dữ liệu có cấu
  trúc* (không sửa ở PR docs vì PR #331 đang viết lại đúng dòng ấy); canvas lượt chạy tô cửa của nhánh đã chọn, bấm khối thấy nhánh đã chọn và mở được log có câu trả lời gốc; câu cho
  `structured_output_invalid` trong `frontend/src/i18n/vi.ts`, `en.ts`. *Đo*: Vitest cho `pruneWires` khi đổi
  nhánh và đổi chế độ; dùng thử trên stack thật như người dùng, khổ máy tính và điện thoại.
- [ ] T061 [US3] Đo trên stack thật với daemon thật `claude`: quickstart **Q31**, **Q32**. *Đo*: mọi dòng đạt; bằng chứng
  trong PR.

**Chốt bổ sung**: một PR (T058–T061).

---

## Phase 6: User Story 4 — Gọi API lấy chữ kết quả của Workflow (P3)

**Mục tiêu**: một script gọi một lần, chờ workflow chạy xong, nhận đúng chữ của khối Đầu ra.

**Kiểm độc lập**: gọi với khoá đúng và chữ đầu vào; chữ trả về giống từng ký tự với chữ giao diện hiện ở cùng lượt chạy (Q18).

- [X] T039 [US4] API chạy ở `backend/armarius/presentation/api/flows.py` (R11): `POST /v1/flows/{automation_id}/run` (`x-api-key`, thân `{"input_value"}` ≤64 KiB), tạo lượt nguồn `api`, chờ bằng nghe topic `automation:{id}` trên bus trong tiến trình tối đa 300 giây (cấu hình được ở `backend/armarius/shared/config.py` để kiểm); `Accept: text/plain` → thân chỉ có chữ, 502 kèm mã khi hỏng hay bỏ qua, 202 kèm mã lượt chạy khi hết giờ chờ; JSON mặc định cùng mã trạng thái; khoá sai, API tắt, không phải Workflow, đã lưu trữ → 404; tạm dừng → 409; 60 lời gọi một phút. `GET /v1/flows/{automation_id}/runs/{run_id}` cùng khoá. `PUT /v1/automations/{id}/api` bật tắt (Basic → 422). *Đo*: `backend/tests/test_flow_run_api.py`: mọi dòng bảng *API chạy Workflow* của [server-api.md](./contracts/server-api.md); chờ không hỏi-vòng cơ sở dữ liệu (đếm truy vấn trong lúc chờ).
- [X] T040 [US4] Giao diện `frontend/src/components/automation/ApiPanel.tsx` trong tab Cài đặt của Workflow: công tắc, địa chỉ gọi, khoá che kèm chép và đổi, ví dụ `curl` với `x-api-key` và `Accept: text/plain`. *Đo*: Playwright bật API, chép khoá, gọi `curl` bằng khoá ấy.
  - Đã đo ngày 16/12/2026. Playwright trên Chromium, Uvicorn và SQLite tạm đã bật API, chép khoá và gọi curl. Q18–Q20 trên Docker thuộc T041.
- [ ] T041 [US4] Đo trọn US4 trên stack thật: quickstart **Q18–Q20**. *Đo*: mọi dòng đạt; bằng chứng trong PR.

---

## Phase 7: User Story 5 — Quản lý: tạm dừng, lưu trữ, tự dừng khi hỏng liên tục (P3)

**Mục tiêu**: automation dừng được, lưu trữ được, tự dừng khi hỏng liên tục; người tạo rời đi hay máy rời đi không để lại
automation chạy mồ côi.

**Kiểm độc lập**: tạm dừng một automation webhook rồi gửi webhook: *ignored*, không lượt chạy; bật lại thì lượt sau chạy (Q21).

- [X] T042 [US5] Tạm dừng, bật lại, lưu trữ ở `backend/armarius/application/use_cases/automations.py` và cửa `POST …/pause|enable|archive`: tạm dừng huỷ các lượt `queued` mã `automation_paused` (không sinh thư) và để lượt `running` chạy tới hết; `advance` không khởi chạy gì khi automation không `active` (FR-005a); lưu trữ huỷ lượt dở (không sinh thư), vòng lịch bỏ qua, webhook và API chạy trả 404; danh sách có bộ lọc *đã lưu trữ*. Giao diện: nút ở `frontend/src/pages/AutomationDetail.tsx`, trang chỉ đọc nhãn *Đã lưu trữ*, mục lưu trữ ở `frontend/src/pages/Automations.tsx`. *Đo*: `backend/tests/test_automation_lifecycle.py`: tạm dừng khi có một lượt đang chạy và hai lượt xếp hàng thì hai lượt `cancelled automation_paused`, lượt đang chạy xong, không thư nào cho hai lượt huỷ; webhook vào automation đã lưu trữ → 404; quickstart **Q21**, **Q23**.
- [X] T043 [US5] Tự tạm dừng (FR-065): sau mỗi lần khép lượt, `AutomationRunner` đếm lượt `completed` + `failed` 7 ngày; ≥50 và ≥90% hỏng → `paused failing_too_often` qua cùng đường tạm dừng của T042, gửi thư `automation_paused` (kind mới ở `backend/armarius/application/use_cases/inbox.py`, nút mở automation ở `InboxDetail`). *Đo*: `backend/tests/test_automation_autopause.py`: 49 lượt hỏng không dừng, lượt thứ 50 dừng; 50 lượt với 89% hỏng không dừng.
  - Đã đo ngày 16/12/2026. `test_threshold` đã kiểm 49/49, 44/50, 45/50, 50/50 và 89/100 lượt hỏng. Q22 đã qua trên Docker trong T046.
- [X] T044 [US5] Người tạo rời đi (FR-062, R14): `backend/armarius/application/use_cases/departure.py` tạm dừng automation của người ấy (`creator_left`), huỷ lượt dở; cửa `POST /v1/automations/{id}/take-over` (chỉ owner) đổi người tạo sang owner, **đổi nonce** webhook và khoá API, giữ `paused`. Giao diện: nút *Nhận lại* cho owner trên automation có lý do `creator_left`. *Đo*: `backend/tests/test_automation_departure.py`; quickstart **Q24**.
- [X] T045 [US5] Máy rời đi (FR-063): cảnh báo *cần chọn chỗ chạy khác* ở tab Cài đặt khi chỗ đặt không còn (đọc trạng thái chỗ đặt có sẵn); lượt sau `skipped runtime_gone` (T015). Mục trên trang Máy đã dời sang T054. *Đo*: quickstart **Q25** trên stack thật.
- [X] T055 [US5] Skill bị xoá (Edge Cases, R14): `SkillService._forget_everywhere` ở `backend/armarius/application/use_cases/skills.py` hôm nay chỉ đi qua agent (`uow.mariuses.list_by_workspace`); thêm một lượt đi qua automation của workspace, bỏ skill khỏi `automations.skill_ids` và khỏi `skill_ids` của khối Agent trong `draft_graph` và `live_graph`, ghi `automations.config_warnings` mã `skill_removed` kèm tên skill và khối, phát `automation.changed`; người quản lưu lại cấu hình thì xoá cảnh báo. Giao diện: dải cảnh báo ở tab Cài đặt của `frontend/src/pages/AutomationDetail.tsx` và dấu cảnh báo trên khối Agent ở `frontend/src/components/automation/WorkflowCanvas.tsx`. Câu i18n cho `skill_removed`. *Đo*: `backend/tests/test_automation_skill_removed.py`: xoá skill X mà một automation Basic và một khối Agent đang dùng thì cả hai mất X và có cảnh báo, lượt chạy kế tiếp gửi gói skill không có X và vẫn chạy, Workflow bật lại không vấp `skill_not_in_workspace`; quickstart **Q30** trên stack thật.
- [X] T057 [US5] Luồng log của một lượt chạy đóng khi người xem mất quyền (R13; góp ý review PR #326): `GET /v1/runs/{id}/stream` ở `backend/armarius/presentation/api/trace.py` hôm nay chỉ kiểm `own_run` lúc mở rồi chạy tới khi lượt chạy xong, nên trang *Mở log đầy đủ* của một lượt automation vẫn chạy tới 60 phút sau khi automation bị đặt về *chỉ mình tôi* (log nhúng trong tab Lượt chạy không bị, vì trang tự về danh sách). Lỗ có từ trước và áp cho mọi lượt chạy: với lượt automation thì nghe thêm `automation.access_revoked` trên `automation:{id}` (khi người mở không quản automation), với mọi lượt thì nghe `membership.revoked` như các luồng trong `events.py`, và đóng luồng. *Đo*: `backend/tests/test_run_stream_revoked.py`: K đang mở luồng log của lượt chạy automation mở cho cả workspace, B đổi về riêng tư thì luồng của K đóng trong vòng 1 giây, luồng của A (owner) vẫn chạy.
  - Đã đo ngày 16/12/2026. `test_private_then_membership_revoked` kiểm luồng SSE trực tiếp trong ứng dụng, gồm hạn một giây và luồng owner. Chưa kiểm qua proxy trên Docker.
- [X] T046 [US5] Đo trọn US5 trên stack thật: quickstart **Q21–Q25**, **Q28** và **Q30**. *Đo*: mọi dòng đạt; bằng chứng trong PR.

**Kết quả Phase 7 ngày 16/12/2026**. Đã đo Q21–Q25, Q28 và Q30 trên Docker với Playwright và daemon Claude.
Xem [bằng chứng cho từng kịch bản](verification.md#phase-7). Phần tích hợp qua proxy của T057 vẫn chỉ được kiểm ở mức ứng dụng.

**Chốt Phase 6 + 7**: PR thứ bảy (T039–T046, T055, T057).

---

## Phase 8: Polish & cross-cutting

- [ ] T047 [P] Tài liệu người dùng `docs/automation.md`: Basic và Workflow, mười khối (Agent có chế độ ra JSON), lịch và múi giờ, webhook (GitHub từng bước, signing secret, lọc event), API chạy (`curl`), quyền và mức hiển thị, thư Hộp thư. Mục *Rủi ro*: payload webhook là chữ người ngoài viết và agent có skill ghi ra ngoài (R8); đổi `AUTOMATION_SECRET` đổi mọi URL và khoá (R7), và phải đặt biến ấy khi chạy thật. *Đo*: người đọc làm lại Q1 và Q8 chỉ theo tài liệu.
- [ ] T048 [P] Soát i18n (FR-080, Q29): mọi chuỗi mới qua `frontend/src/i18n/{vi,en}.ts`, tiếng Việt đủ dấu; bài mới `frontend/src/i18n/automation-keys.test.ts` bắt mục `automation.*` của hai thứ tiếng có cùng bộ khoá. *Đo*: bài xanh; quickstart **Q29** trên stack thật.
- [X] T049 [P] Soát Hiến pháp I trọn tính năng (Q26): bài quét mọi cửa của đặc tả 005 phủ mọi cửa JWT mới; thêm `backend/tests/test_automation_outsider_tokens.py` cho hai cửa không JWT: token, khoá bịa hay của workspace khác → 404, không phân biệt được với id không tồn tại. *Đo*: hai bài xanh.
- [ ] T050 Kiểm hai họ runtime cho R3: chạy một automation Basic bằng `claude` và bằng `kimi` (họ ACP) trên stack thật, xác nhận chữ kết quả là tin cuối, không lẫn câu kể giữa chừng; lệch thì sửa ở adapter chuẩn hoá sự kiện, không ở automation (Hiến pháp III). *Đo*: bằng chứng hai lượt trong PR.
- [ ] T051 Chạy lại trọn quickstart **Q1–Q32** trên stack thật dựng từ `main` sau khi mọi PR code đã vào. *Đo*: mọi dòng đạt; bằng chứng trong PR cuối.
- [ ] T052 Cập nhật bộ nhớ dự án và `codegraph sync` sau mỗi lần merge (quy ước của repo). *Đo*: `codegraph status` sạch.

### Trong PR docs này

- [x] T053 Hiến pháp **2.2.0** (MINOR, R16): thêm đoạn Automation vào *Định vị sản phẩm* ở `.specify/memory/constitution.md`, cập nhật dòng phiên bản và *Last Amended*, kèm báo cáo đồng bộ ở đầu file như các lần sửa trước. Làm thành **một commit riêng** trong PR docs để người chủ duyệt hay bỏ riêng.
  - *Kết quả 2026-12-12*: đã làm trong PR docs, chờ người chủ duyệt. Người chủ bỏ thì revert đúng commit ấy và sửa dòng *Định vị sản phẩm* của bảng Constitution Check trong `plan.md`.

---

## Dependencies & Execution Order

### Giữa các phase

| Phase | Cần xong | Ghi chú |
|---|---|---|
| 1 Setup | — | T001 chạy trước mọi code |
| 2 Foundational | 1 | chặn mọi user story |
| 3 US1 | 2 | MVP; `AutomationRunner`, prompt, sự kiện, tab Lượt chạy là nền cho mọi story sau |
| 4 US2 | 3 (T014, T056, T015, T018) | webhook đổ vào cùng `enqueue` / `advance` |
| 5 US3 | 3 (T014, T056, T015, T018, T019) | độc lập với US2 về code |
| 6 US4 | 5 | API chạy chỉ cho Workflow |
| 7 US5 | 3; T044 cần 4 (nonce) | |
| 8 Polish | mọi phase cần có | T053 đã làm trong PR docs |

### Bên trong mỗi story

Bài *Đo* viết trước và đỏ trước. Thực thể và luật thuần → use case → cửa API → giao diện → kiểm trên stack thật.

### Chia PR (khoảng 5 task có nghĩa mỗi PR, nhóm có nghĩa được vượt)

1. Phase 1 + 2 (T001–T013): nền.
2. T014–T019: Basic chạy được.
3. T020–T024, T054: thư Hộp thư, tệp kết quả, trang Máy, đo trọn US1.
4. Phase 4 (T025–T031): webhook.
5. T032–T035: Workflow backend.
6. T036–T038: canvas.
7. Bổ sung US3 (T058–T061): Rẽ nhánh bằng LLM, Agent ra JSON.
8. Phase 6 + 7 (T039–T046, T055, T057): API chạy và vòng đời.
9. Phase 8 (T047–T052): dọn và kiểm trọn.

Mỗi PR thêm `kpollz-agent` làm reviewer và dừng chờ người chủ duyệt.

---

## Parallel Example

```text
# Phase 1:
T003 dụng cụ kiểm automation   ||   T004 khung i18n

# Phase 2, sau T005–T007:
T008 cấu hình chạy của automation   ||   T011 tách SkillChips

# US1:
T014 khung prompt   ||   T022 tool daemon `automation publish`

# US2:
T025 bí mật dẫn xuất   ||   T026 suy event và lọc

# Sau US1, hai story backend tách nhau:
US2 (T025–T029)   ||   US3 backend (T032–T035)

# US3:
T032 bộ kiểm đồ thị   ||   T033 hành vi khối

# Phase 8:
T047 tài liệu   ||   T048 soát i18n   ||   T049 soát Hiến pháp I
```

---

## Implementation Strategy

**MVP = Phase 1 + 2 + 3 (US1)**: automation Basic chạy theo lịch và chạy tay, có log, kết quả, tệp, thư. Đó đã là nhu cầu
gốc của người chủ (tổng hợp tin, daily report). Dừng ở đây được.

**Tăng dần**: US2 (webhook, mở đường cho GitHub và hệ thống khác) → US3 (Workflow) → US4 (API chạy) → US5 (vòng đời) → dọn.
US2 và US3 làm song song được sau MVP.

**Tổng**: 61 task. Setup: 4 · Nền: 9 · US1: 13 · US2: 7 · US3: 11 · US4: 3 · US5: 7 · Dọn: 6 · Trong PR docs: 1. T054 và T055 thêm sau `/speckit-analyze`, T056 thêm khi bỏ agent ảo (2026-12-13), T057 thêm theo review PR #326, T058–T061 thêm khi người chủ chọn hai khối dùng LLM (2026-12-15), nên số không theo thứ tự làm.
