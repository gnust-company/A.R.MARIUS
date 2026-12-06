# Data Model: Ứng dụng desktop cho Windows và Linux

**Đặc tả**: [spec.md](spec.md) · **Research**: [research.md](research.md)

Hai nhóm thay đổi:
1. **Phía server**: máy được nối cho người và phục vụ nhiều workspace (FR-006 tới FR-006f). Một bảng mới, một cột bỏ,
   một ràng buộc đổi, một cột mới.
2. **Phía máy người dùng**: cấu hình của app và thư mục riêng của daemon trong app. Không có gì trên server.

Mọi đổi schema đi qua Alembic (`backend/armarius/infrastructure/alembic/versions/`), chạy được trên cả SQLite lẫn
Postgres (`render_as_batch` đã bật).

---

## 1. Server

### `machine_workspaces` — mới

Máy nào đang phục vụ workspace nào. Một dòng là một cặp máy × workspace.

| Cột | Kiểu | Ràng buộc | Ghi chú |
| --- | --- | --- | --- |
| `machine_id` | UUID | FK `machines.id`, phần của khoá chính | |
| `workspace_id` | UUID | FK `workspaces.id`, phần của khoá chính, có index | |
| `created_at` | timestamptz | không null | |

**Luật**:
- Nối máy (bằng tay hay qua app) tạo một dòng cho **mọi workspace người nối đang là Chủ workspace** (FR-006). Vai
  đọc từ `workspace_members` (đặc tả 005), không từ `workspaces.owner_user_id` (cột ấy bị bỏ ở T058 của 005).
- Chủ máy tạo thêm workspace → thêm một dòng cho **mọi máy của họ**, cùng giao dịch với việc tạo workspace
  (FR-006).
- **Chủ máy thêm máy vào một workspace mình là thành viên** (FR-006b) → thêm một dòng, rồi tạo chỗ làm và đẩy tin như
  trên. Chỉ chủ máy làm được.
- Nhận lời mời, được nâng vai: **không** thêm dòng nào. Máy chỉ tự vào workspace lúc nối máy và lúc tạo workspace. Sau đó server tạo chỗ làm ở workspace mới từ danh sách agent CLI máy báo lần cuối, và đẩy cho daemon một
  tin để nó gửi lại danh sách (xem [contracts/server-api.md](contracts/server-api.md)).
- **Gỡ máy khỏi một workspace** (FR-006e) = xoá dòng ấy, đóng mọi chỗ làm của máy ở workspace ấy, và agent đặt trên
  đó thành *chưa có chỗ làm* (như FR-001d của đặc tả 002). Máy vẫn sống ở các workspace khác.
- **Gỡ hẳn máy** = như `forget_machine` hôm nay, cộng xoá mọi dòng của máy ở bảng này.
- **Xoá một workspace** = xoá các dòng của workspace ấy ở bảng này. **Không** xoá máy nữa: hôm nay `forget_workspace`
  xoá luôn cả máy, vì máy chỉ thuộc một workspace.
- **Người dùng rời hay bị gỡ khỏi một workspace** (FR-016 của đặc tả 005) → với mỗi máy của họ ở workspace ấy, xoá
  dòng ấy và đóng chỗ làm như *gỡ khỏi một workspace*. **Không** thu giấy tờ của máy: máy vẫn sống ở các workspace
  khác (FR-006b, SC-008). Hôm nay đường gỡ người gọi đường gỡ hẳn máy, đúng khi máy chỉ thuộc một workspace; từ
  migration này thì sai.

### `machines` — sửa

| Thay đổi | Lý do |
| --- | --- |
| **Bỏ** `workspace_id` | thay bằng `machine_workspaces` |
| **Thêm** `linked_by` (`varchar(16)`, không null, mặc định `"manual"`; giá trị `"manual"` hoặc `"desktop"`) | FR-008: màn Máy phân biệt máy do app nối |

`owner_user_id` (thêm ở đặc tả 005) giữ nguyên và từ nay là **danh tính của máy**: máy thuộc người này.
`max_concurrent` giữ nguyên, đếm theo cả máy; chỉ chủ máy chỉnh được (FR-006f).

**Migration**: với mỗi máy đang có, thêm một dòng `machine_workspaces(machine.id, machine.workspace_id)` rồi bỏ cột.
Máy cũ vẫn chỉ phục vụ đúng workspace nó đã phục vụ. Muốn nó phục vụ thêm workspace thì chủ máy bấm thêm máy vào
trên màn Máy của workspace ấy (FR-006b), nối lại máy, hoặc chờ
workspace mới được tạo.

> Lý do không tự tỏa máy cũ ra mọi workspace của chủ lúc migration: người dùng đã nối máy ấy vào **một** workspace
> có chủ ý. Tự mở cho nó nhận việc ở chỗ khác là đổi một quyết định họ đã ra, mà họ không biết.

### `workplaces` — sửa

| Thay đổi | Lý do |
| --- | --- |
| Ràng buộc duy nhất `uq_workplace_machine_cli (machine_id, cli_kind)` → `uq_workplace_machine_ws_cli (machine_id, workspace_id, cli_kind)` | một máy có một chỗ làm cho mỗi cặp workspace × agent CLI (FR-006a) |

Không thêm cột: `workspace_id` đã có. Dữ liệu cũ không vi phạm ràng buộc mới, vì mỗi máy cũ chỉ có một workspace.

**Tỏa chỗ làm**: daemon gửi một danh sách agent CLI, và server làm cho danh sách chỗ làm của máy ở **mỗi** workspace
trong `machine_workspaces` khớp với nó. Thêm chỗ thiếu, cập nhật chỗ đã có. Với CLI đã gỡ và với `stopping`, server
đóng chỗ làm ở **mọi** workspace của máy.

### `daemon_link_codes` — sửa

| Thay đổi | Lý do |
| --- | --- |
| `workspace_id` thôi được ghi khi duyệt (cột giữ lại, nullable, cho tới khi mã cũ hết hạn; migration sau bỏ hẳn) | duyệt mã nối là duyệt **cho người**, không chọn workspace |

### `agent_workplace_bindings`, `run_claims` — không đổi schema

- Một agent vẫn có đúng một chỗ làm. Chỗ làm ấy thuộc đúng một workspace, nên ràng buộc *agent và chỗ làm cùng
  workspace* vẫn đứng.
- `run_claims.workspace_id` vẫn là ranh giới của token lượt chạy và của mọi lời gọi ngược (FR-006d). Không đổi gì
  ở đây.

### Danh tính máy khi gọi `/daemon/*` — sửa trong code, không trong schema

`MachineIdentity` hôm nay mang một `workspace_id`. Từ nay nó mang `owner_user_id` và **tập workspace** máy đang phục
vụ, đọc từ `machine_workspaces` lúc xác thực. Mọi kiểm *"việc này có thuộc workspace của máy không"* đổi từ `==`
thành `in`.

**Trần lượt chạy đồng thời** (`machines.max_concurrent`) đếm **theo máy**, gộp mọi workspace. Hôm nay
`DaemonClaimService._allowance` đếm theo một workspace. Giữ nguyên cách đếm ấy thì một máy phục vụ ba workspace sẽ
chạy gấp ba trần.

### Phép kiểm chủ máy khi đặt agent (FR-006c) — sửa trong code

Khi tạo agent, hoặc đặt người chủ nhà vào chỗ làm, chỗ làm phải thuộc một máy có `owner_user_id` là người gọi, hoặc
người gọi là Chủ workspace của workspace của chỗ làm ấy (FR-025 của đặc tả 005; đặc tả 005 làm trước và đã dựng phép
kiểm này, theo workspace của chỗ làm, nên nó đúng sẵn khi máy phục vụ nhiều workspace). Phép
kiểm nằm ở cổng `placements` (tầng hạ tầng). Tầng nghiệp vụ chỉ nhận về *chỗ đặt không dùng được*, không biết chữ
*máy* (Hiến pháp III, guard trong `backend/tests/test_constitution_guards.py`).

---

## 2. Máy người dùng

### Cấu hình của app — `<userData>/desktop.json`

`<userData>` là thư mục dữ liệu của Electron: `~/.config/Armarius` trên Linux, `%APPDATA%\Armarius` trên Windows.

| Trường | Kiểu | Mặc định | Ghi chú |
| --- | --- | --- | --- |
| `schemaVersion` | số | `1` | |
| `serverUrl` | chuỗi URL `http`/`https` | — | nhập ở trang đầu, kiểm bằng `GET /v1/meta` (research R4) |
| `runAtLogin` | bool | `true` | FR-011: cài hoặc gỡ dịch vụ hệ điều hành cho daemon |
| `stopDaemonOnQuit` | bool | `false` | FR-012 |
| `autoUpdate` | bool | `true` | FR-018 |
| `language` | `"vi"` \| `"en"` | theo hệ điều hành | giao diện web báo sang khi người dùng đổi |

Ghi theo kiểu ghi file tạm rồi đổi tên, để mất điện giữa chừng không để lại file hỏng. File hỏng thì app coi như
lần đầu và hỏi lại địa chỉ, không treo.

### Thư mục riêng của daemon trong app — `<userData>/daemon/`

| Đường dẫn | Ai viết | Nội dung |
| --- | --- | --- |
| `daemon.json` | app (lần đầu), daemon (`login -token-stdin`) | cấu hình daemon **cộng** giấy tờ nối máy, như daemon cài bằng tay. App đặt `auto_update: false`, `auto_reload: true` |
| `bin/armarius-daemon[.exe]`, `bin/armarius[.exe]` | app | bản daemon mang theo, chép ra chỗ cố định (research R7) |
| `state.json`, `daemon.log`, `stop.request`, `work/`, `stores/` | daemon | y như daemon cài bằng tay; đặt cạnh `daemon.json` |
| `owner` | app | id người dùng đã nối máy này. Đăng nhập bằng người khác → dừng daemon, xoá giấy tờ, nối lại (FR-007) |

**Thêm vào `state.json`** (daemon viết, app và `status -json` đọc):

| Trường | Kiểu | Dùng cho |
| --- | --- | --- |
| `running_runs` | số | hộp thoại thoát khi có lượt đang chạy (FR-012); trạng thái trong trang cài đặt |
| `symlink_capable` | bool | hướng dẫn bật Developer Mode trên Windows (FR-016) |
| `token_expires_at` | thời điểm | FR-021: hiện ngày hết hạn và lỗi gia hạn |
| `token_renew_error` | chuỗi | FR-021 |
| `token_rejected` | bool | FR-007a: server trả 401 cho nhịp tim hay gia hạn; app chuyển sang `signed_out` và xin đăng nhập lại |

`workspace_id` trong `state.json` và trong `daemon.json` thôi được dùng: máy không còn thuộc một workspace. Daemon
đọc file cũ có trường này vẫn chạy; trường ấy bị bỏ qua.

### Dịch vụ hệ điều hành (FR-011)

| Nền tảng | Đối tượng | Chạy |
| --- | --- | --- |
| Linux có systemd | `~/.config/systemd/user/armarius-desktop-daemon.service`, `Restart=on-failure` | `<userData>/daemon/bin/armarius-daemon start -foreground -config <userData>/daemon/daemon.json`, `Environment=SHELL=…` |
| Linux không systemd | `~/.config/autostart/armarius-desktop-daemon.desktop` | `… start -config …` (không bật lại khi chết; app bật lại khi đang mở) |
| Windows | Task Scheduler, task `Armarius Desktop Daemon`, trigger *At log on* của người dùng, *restart on failure* | `… start -foreground -config …` |

Tên dịch vụ có chữ `desktop` để không đụng một unit `armarius-daemon` người dùng tự cài theo tài liệu (FR-010).
