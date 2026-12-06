# Implementation Plan: Ứng dụng desktop cho Windows và Linux

**Branch**: `spec004-ung-dung-desktop` | **Date**: 2026-11-26 | **Spec**: [spec.md](spec.md)

**Input**: `specs/004-ung-dung-desktop/spec.md`, đã chốt hai câu ngày 2026-11-26 (FR-006 mọi workspace, thu hẹp ngày 2026-12-06 sau đặc tả 005; FR-012 thoát
app thì daemon chạy tiếp). Người chủ dặn khi mở plan: *"research cả công nghệ sao cho tối ưu và thông minh, đảm bảo
performance"*.

---

## Summary

Một app Electron cho Linux và Windows. Cửa sổ chính **nạp thẳng giao diện web từ server** của người dùng. App mang
theo đúng bản daemon của nó, tự nối máy từ phiên đăng nhập, và giao daemon cho **bộ quản dịch vụ của hệ điều hành**
giữ sống. Kèm theo là đổi luật **một máy một workspace** thành **máy thuộc người, phục vụ nhiều workspace**, áp cho
mọi daemon: máy tự vào các workspace người ấy là Chủ workspace, workspace khác thì chủ máy tự thêm (sửa 2026-12-06
sau đặc tả 005).

Năm quyết định làm nên hình dạng của plan (lý do đầy đủ ở [research.md](research.md)):

| # | Quyết định | Vì sao | So với Multica |
| --- | --- | --- | --- |
| 1 | **Electron**, không Tauri hay Wails | Trên Linux, Tauri và Wails vẽ bằng WebKitGTK: WebGL chậm 2–4 lần và có lỗi cửa sổ trắng trên card NVIDIA. Đài quan sát và Landing là WebGL (R1) | giống |
| 2 | **Nạp giao diện từ server**, không đóng gói | Giao diện luôn cùng phiên bản server (FR-003), không phải tắt `webSecurity`, không cần giao thức riêng cho đăng nhập. Cache `immutable` của nginx giữ lần mở sau nhanh (R2) | **khác**: Multica đóng gói và phải tắt `webSecurity` |
| 3 | **Daemon chạy từ một chỗ cố định**, cập nhật bằng đường *theo binary trên đĩa* đã có | AppImage gỡ mount khi app thoát; `.exe` đang chạy bị khoá; đường `auto_reload` của FR-008n đã biết chờ rảnh rồi mới chuyển (R7) | **khác**: Multica chạy daemon từ trong gói, phải dừng nó trước khi cài bản mới |
| 4 | **Dịch vụ hệ điều hành giữ daemon**: systemd `--user`, Task Scheduler | Daemon sống qua khởi động lại và được bật lại khi chết, kể cả lúc app không mở; đóng cửa sổ là thoát hẳn app, 0 tiến trình Electron thường trực (R8) | **khác**: Multica không có chạy cùng hệ điều hành |
| 5 | **Không mở cổng nào trên máy**; theo dõi qua `state.json` | Giữ đúng FR-008m. File trạng thái đã có đủ (R7) | **khác**: Multica dò cổng `/health` |

| Thứ đang có | Việc phải làm |
| --- | --- |
| `machines.workspace_id`, `MachineIdentity.workspace_id`, mọi dịch vụ `/daemon/*` | Bảng nối `machine_workspaces`; danh tính máy mang tập workspace; trần lượt chạy đếm theo máy ([data-model](data-model.md)) |
| Luồng mã nối máy (`/daemon/link/*`, `LinkMachine.tsx`) | Duyệt cho người, bỏ chọn workspace. Thêm `POST /v1/machines/self-link` cho app |
| `_sync_once` (tỏa chỗ làm cho một workspace) | Tỏa ra mọi workspace của máy; tin `workplaces.resync` khi máy vào hoặc rời một workspace |
| Tạo agent, đặt người chủ nhà | Phép kiểm chủ máy ở cổng `placements` đã có từ 005; chỉ thêm bài kiểm hai workspace (FR-006c) |
| Gỡ người khỏi workspace (005, `DepartureService` qua cổng chỗ làm) | Gỡ máy khỏi **workspace ấy**, không gỡ hẳn, không thu token (FR-006b) |
| Cửa máy của 005: chỉnh trần, gỡ máy | Gỡ hẳn và chỉnh trần chỉ chủ máy; Chủ workspace chỉ gỡ khỏi workspace của mình (FR-006f) |
| (chưa có) | `GET /v1/me/machines`, `PUT …/machines/{id}/membership`: chủ máy tự thêm máy vào một workspace (FR-006b) |
| Màn Máy | Dấu *app desktop*; gỡ khỏi workspace này / gỡ hẳn; nút thêm máy của tôi vào workspace này |
| Daemon: `login`, `status`, state, dò CLI | `login -token-stdin`, `status -json`, thêm trường state, tự gia hạn token (FR-021), tìm CLI trong `Path` registry trên Windows, nhận `workplaces.resync` |
| (chưa có) | Thư mục `desktop/`: app Electron, ba trang cục bộ, quản daemon, dịch vụ hệ điều hành, cập nhật |
| `frontend/` | `lib/desktop.ts` (cầu nối) và một mục *Ứng dụng desktop* trong phần tài khoản |
| `.github/workflows/release.yml` | Job `desktop` (bốn máy chạy); job thử daemon trên `windows-latest` |

---

## Technical Context

**Language/Version**: TypeScript (Node theo Electron) cho `desktop/`; Python 3.12 (backend); Go (daemon, giữ phiên bản
trong `daemon/go.mod`); TypeScript, React 19 (frontend).

**Primary Dependencies**:
- Thêm mới ở `desktop/`: `electron` (dòng ổn định 45.x lúc bắt đầu làm), `electron-vite`, `electron-builder`,
  `electron-updater`. Không thêm thư viện giao diện nào: trang cục bộ là HTML và TypeScript thuần.
- Daemon: thêm `golang.org/x/sys` (gói `windows/registry`, do chính nhóm Go giữ) để đọc `Path` trên Windows. Hôm nay
  `daemon/go.mod` chưa có nó.
- Backend, frontend: không thêm thư viện.

**Storage**: PostgreSQL / SQLite qua Alembic: một bảng mới, một cột bỏ, một cột thêm, một ràng buộc đổi. Phía máy
người dùng: `desktop.json` và thư mục `daemon/` trong `<userData>`.

**Testing**:
- `desktop/`: vitest cho logic main process (bậc thang bật lại daemon, đọc state, kiểm địa chỉ, chọn kênh cập nhật,
  kiểm người gửi IPC, i18n hai bản đủ khoá). Playwright `_electron` lái app thật cho quickstart D1–D22.
- Backend: pytest, có migration chạy trên Postgres thật. Daemon: `make check`, `go test -race ./...`. Frontend: vitest.
- Windows: job CI `windows-latest` (W0), rồi máy Windows thật (W1–W3, FR-020).

**Target Platform**: Linux x64/arm64 (AppImage, deb, rpm), Windows 10/11 x64/arm64 (NSIS). Server tự host như hôm nay.

**Project Type**: thêm một ứng dụng desktop (`desktop/`) cạnh web app và daemon đang có; sửa cả ba phần cũ.

**Performance Goals** (research R14):
- mở app tới cửa sổ hiện < 1,5 s; giao diện vẽ lần đầu khi mở lại, server trong LAN < 2 s;
- máy trở lại trực tuyến sau khi daemon bị giết < 1 phút (SC-002);
- từ lúc cài tới máy trực tuyến < 5 phút (SC-001).

**Constraints**:
- Không cổng mạng nào trên máy (FR-008m của đặc tả 002).
- Không hỏi vòng từ giao diện (Điều IV). Trạng thái daemon đi tới giao diện bằng sự kiện IPC.
- Tầng nghiệp vụ không có chữ `machine`, `runtime`, `workplace` (Điều III, guard trong
  `backend/tests/test_constitution_guards.py`). Việc thêm máy của chủ vào workspace mới đi qua cổng `placements`.
- Không chạy `gemini`, `codex` (R15). Kiểm trên máy dev không được dừng hay sửa daemon dev đang chạy
  (`ARMARIUS_DESKTOP_HOME`, quickstart).

**Scale/Scope**:
- Mới: `desktop/` (main process khoảng 8–10 module, preload một file, ba trang cục bộ).
- Backend: 2 cửa mới, khoảng 8 cửa và dịch vụ sửa bên trong, 1 migration schema.
- Daemon: 2 cờ lệnh, 1 vòng gia hạn token, 1 tin đẩy, dò CLI trên Windows, thêm trường state.
- Frontend: 1 module, 1 mục menu, màn Máy (dấu + gỡ hai kiểu), `LinkMachine` bỏ chọn workspace.
- CI: 2 job. Tài liệu người dùng: 1 trang mới (app desktop), sửa trang máy và daemon.

---

## Constitution Check

*GATE: kiểm trước Phase 0, kiểm lại sau Phase 1.*

| Điều | Áp vào đặc tả này | Kết quả |
|------|-------------------|---------|
| **I. Đa tenant** | Máy phục vụ nhiều workspace là chỗ dễ rò nhất. Danh sách máy của một workspace đọc qua `machine_workspaces` của đúng workspace ấy, `MachineOut` không có trường nào nói về workspace khác. Token lượt chạy và lời gọi ngược vẫn khoá theo `claim.workspace_id`. `self-link` với `machine_id` không phải của người gọi trả 404. Thêm sau 005: Chủ workspace của một workspace không gỡ hẳn và không chỉnh trần máy của người khác, vì hai việc ấy tác động sang workspace khác (FR-006f); gỡ người khỏi một workspace không thu token máy (FR-006b). Có kịch bản D5, D6, D21, D22 | ĐẠT |
| **II. Cổng Done** | Không đụng vòng đời đầu việc | KHÔNG ÁP |
| **III. Trung lập adapter** | Không use case nào nhánh theo loại CLI. Máy, chỗ làm, dịch vụ hệ điều hành nằm ở `infrastructure/daemon/` và trong app. Phép kiểm chủ máy ở cổng `placements`; tầng nghiệp vụ chỉ thấy *chỗ đặt không dùng được* | ĐẠT |
| **IV. Đẩy, không hỏi vòng** | Giao diện nhận trạng thái daemon qua `onDaemonState` (IPC đẩy). Máy vào workspace mới: server đẩy `workplaces.resync`, daemon không hỏi định kỳ. Main process kiểm pid mỗi 5 giây là hỏi một tiến trình trên cùng máy, không phải giao diện hỏi server (R7) | ĐẠT |
| **V. Chỉ dẫn thuộc về agent** | Không đụng | KHÔNG ÁP |
| **VI. Tiếng Việt cho người dùng** | Ba trang cục bộ dùng bộ i18n Việt/Anh riêng trong `desktop/`, có test hai bản đủ khoá. Mục menu mới và chữ màn Máy đi qua i18n của frontend. `phase` và `lastError` của cầu nối là mã, giao diện tự dựng câu. Mã lỗi mới `machine_owner_required` có câu ở cả hai bản | ĐẠT |
| **VII. Tiếng Anh cho agent** | Không có chữ mới gửi cho agent | KHÔNG ÁP |

**Kiểm lại sau Phase 1**: vẫn đạt. Thiết kế thêm hai chốt cho Điều I:
- cầu nối chỉ có mặt khi trang ở đúng origin server đã lưu (R3);
- migration **không** tự mở máy cũ ra workspace khác của chủ: máy cũ được nối vào một workspace có chủ ý
  ([data-model](data-model.md)).

---

## Project Structure

### Documentation (this feature)

```text
specs/004-ung-dung-desktop/
├── spec.md
├── plan.md              # file này
├── research.md          # R1–R15
├── data-model.md
├── quickstart.md        # D1–D22, W0–W3
├── contracts/
│   ├── server-api.md
│   ├── desktop-bridge.md
│   └── daemon-cli.md
├── checklists/requirements.md
└── tasks.md             # /speckit-tasks
```

### Source Code (repository root)

```text
desktop/                                  # MỚI — app Electron
├── package.json                          # electron, electron-vite, electron-builder, electron-updater
├── electron.vite.config.ts               # main + preload, mỗi cái một file
├── electron-builder.yml                  # AppImage/deb/rpm, nsis; asarUnpack bin/; executableName armarius-desktop
├── scripts/bundle-daemon.mjs             # lấy binary daemon đúng OS/arch từ dist/ của goreleaser
├── src/main/
│   ├── index.ts                          # vòng đời, khoá một instance, cửa sổ, menu null
│   ├── config.ts                         # desktop.json, ARMARIUS_DESKTOP_HOME
│   ├── server-probe.ts                   # GET /v1/meta → ba kết cục (R4)
│   ├── window.ts                         # webPreferences, điều hướng, quyền, did-fail-load (R3)
│   ├── bridge.ts                         # IPC của cầu nối, kiểm người gửi + origin
│   ├── daemon/
│   │   ├── install.ts                    # chép binary ra <userData>/daemon/bin (R7)
│   │   ├── link.ts                       # self-link + login -token-stdin; đổi tài khoản (FR-007)
│   │   ├── state.ts                      # đọc state.json, fs.watch, pid
│   │   ├── supervise.ts                  # bậc thang bật lại (FR-013)
│   │   └── os-service.ts                 # systemd --user / XDG autostart / Task Scheduler (FR-011)
│   ├── updater.ts                        # electron-updater, kênh theo arch, deb/rpm chỉ báo (R12)
│   └── i18n/{vi,en}.ts
├── src/preload/bridge.ts                 # window.armariusDesktop, không gì khác
├── src/pages/{setup,unreachable,settings}.{html,ts}
└── tests/

backend/armarius/
├── infrastructure/alembic/versions/      # machine_workspaces, bỏ machines.workspace_id, linked_by, ràng buộc workplaces
├── infrastructure/daemon/                # models, enrollment (self-link), workplaces (tỏa), claim, housekeeping, cleanup
├── infrastructure/daemon/placement.py       # kiểm chủ máy (FR-006c)
├── presentation/api/{daemon,workspaces,health}.py
└── application/use_cases/                # tạo workspace gọi cổng placements để thêm máy của chủ

daemon/
├── cmd/armarius-daemon/                  # login -token-stdin, status -json, resync, gia hạn token
├── internal/client/                      # state mới, renew, workplaces kèm workspace_id
└── internal/discovery/                   # path_windows.go: Path từ registry

frontend/src/
├── lib/desktop.ts                        # cầu nối, không-làm-gì trên trình duyệt
├── pages/{Machines,LinkMachine}.tsx      # dấu app desktop, gỡ hai kiểu, duyệt không chọn workspace
└── i18n/{vi,en}.ts

.github/workflows/release.yml             # job desktop (4 máy chạy), job daemon-windows-smoke
docs/desktop-app.md                       # MỚI — tài liệu người dùng, có mục Defender và Developer Mode
```

**Structure Decision**: app đứng riêng ở `desktop/`, không biến repo thành monorepo nhiều package. Lý do: app không
dùng chung code giao diện nào với `frontend/` (giao diện nạp từ server, R2), nên chẳng có package nào để chia.

---

## Thứ tự làm

Theo đúng thứ tự đã nói với người chủ ngày 2026-11-26: phần chung trước, Linux trọn vòng rồi phát hành, Windows đo
song song và phát hành sau.

1. **Phần chung, không dính nền tảng** (đo hết được trên Linux):
   1. Server: `machine_workspaces` và migration; danh tính máy mang tập workspace; tỏa chỗ làm; nhận việc và trần
      theo máy; kiểm chủ máy; gỡ hai kiểu; `self-link`; `/v1/meta.service`; `workplaces.resync`.
   2. Daemon: `login -token-stdin`, `status -json`, trường state mới, tự gia hạn token (FR-021, lợi cho mọi máy ngay
      cả khi chưa có app), nhận `workplaces.resync`.
   3. Frontend: duyệt mã nối không chọn workspace, màn Máy (dấu + gỡ hai kiểu).
2. **App, trọn vòng trên Linux**: khung app và trang cục bộ → nối máy → quản daemon và dịch vụ systemd → cập nhật →
   đóng gói → quickstart D1–D22 → phát hành Linux.
3. **Windows, song song với bước 1–2**:
   - ngay từ đầu: job CI W0 (daemon trên `windows-latest`); dò CLI qua `Path` registry;
   - khi có máy Windows thật: W1–W3. **Bản Windows chỉ phát hành sau W2 (FR-020).** Gộp với bộ cài Windows của
     daemon (T156, issue #263) nếu dùng chung máy đo.

Chia PR theo quy ước (khoảng 5 task có nghĩa mỗi PR):
- server: một hoặc hai PR (migration và danh tính máy; rồi nối máy, gỡ, resync);
- daemon: một PR;
- frontend: một PR;
- app: hai hoặc ba PR (khung và trang cục bộ; daemon và dịch vụ; cập nhật, đóng gói, CI);
- Windows: một PR (dò CLI, CI smoke).

Ước lượng ban đầu là 30–35 task; `tasks.md` chốt **59** sau khi tách mỗi task đủ nhỏ để kiểm được riêng (57, cộng hai task sau `/speckit-analyze` 2026-12-06).

---

## Rủi ro

| Rủi ro | Ảnh hưởng | Giảm thế nào |
| --- | --- | --- |
| Chưa có máy Windows thật | Bản Windows đứng chờ | W0 trong CI bắt phần lớn lỗi sớm; Linux không phụ thuộc |
| Đổi luật một máy một workspace chạm hầu hết dịch vụ `/daemon/*` | Hỏi nhầm workspace là rò dữ liệu (Điều I) | Test theo từng cửa với hai workspace; D5, D6 trên dịch vụ thật |
| Bộ quản dịch vụ khác nhau giữa các distro | FR-011 không giữ được trên distro không systemd | Rơi về XDG autostart; app bật lại daemon khi đang mở |
| Bộ cài không ký số | Cảnh báo SmartScreen, Defender báo nhầm | Mục tài liệu như Multica; mua chứng chỉ là quyết định riêng của người chủ |
| Bộ cài lớn (Electron) | Tải lâu hơn | Chấp nhận (R1); cập nhật vi sai blockmap giữ các lần sau nhỏ |

---

## Complexity Tracking

Không có vi phạm Hiến pháp cần biện minh.

Hai chỗ **lệch Multica** đã ghi lý do ở research (R2, R7, R8) chứ không phải vi phạm. Hai chỗ **sửa đặc tả** trong
bước plan, chờ người chủ duyệt trong PR docs:
- **FR-011**: từ *app tự bật cùng hệ điều hành* thành *daemon của app chạy lại sau khởi động lại, không cần mở app*
  (R8);
- **FR-021 mới**: daemon tự gia hạn token, sau khi tìm ra daemon không bao giờ gọi cửa gia hạn (R6).
