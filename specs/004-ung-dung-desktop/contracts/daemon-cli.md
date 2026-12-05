# Contract: thay đổi ở dòng lệnh và file trạng thái của daemon

**Đặc tả**: [../spec.md](../spec.md) · **Research**: R7, R9, R11 · **Data model**: [../data-model.md](../data-model.md)

Daemon trong app là **đúng binary** daemon cài bằng tay. Mọi thay đổi dưới đây dùng được cho cả hai.

## `armarius-daemon login -token-stdin`

```bash
printf '%s' "$TOKEN" | armarius-daemon login -token-stdin -server https://server -machine <uuid> -config <path>
```

- Đọc token máy từ stdin (không bao giờ từ đối số, để token không hiện trong `ps`). Ghi `server`, `token`,
  `machine_id` vào file cấu hình, quyền 0600, như `SaveCredentials` hôm nay.
- Không mở trình duyệt, không hỏi gì, không kiểm *đã nối chưa* (FR-001e chỉ áp cho `login` có người ngồi trước
  terminal).
- Thoát 0 khi ghi xong; thoát khác 0 kèm một dòng lý do trên stderr.

## `armarius-daemon status -json`

In một đối tượng JSON lên stdout rồi thoát 0, kể cả khi daemon không chạy:

```json
{
  "running": true,
  "pid": 12345,
  "version": "0.3.0",
  "server": "https://server",
  "machine_id": "…",
  "last_beat_ok_at": "…",
  "last_beat_error": "",
  "running_runs": 1,
  "symlink_capable": true,
  "token_expires_at": "…",
  "token_renew_error": "",
  "token_rejected": false,
  "workplaces": [ { "id": "…", "workspace_id": "…", "cli_kind": "claude_code", "ready": true, "not_ready_reason": null } ],
  "clis": [ { "kind": "claude_code", "version": "2.1.322", "path": "…", "problem": "" } ]
}
```

App dùng cùng dữ liệu bằng cách đọc thẳng `state.json` (research R7). `status -json` là để người vận hành và test đọc
cùng một dạng.

## `state.json` — thêm trường

`running_runs`, `symlink_capable`, `token_expires_at`, `token_renew_error`, `token_rejected` (data-model). Mỗi phần tử `workplaces`
thêm `workspace_id`. Trường `workspace_id` ở gốc thôi được ghi.

## Tin `workplaces.resync`

Nhận trên `GET /daemon/events` → gọi lại `PUT /daemon/workplaces` ngay với danh sách CLI hiện có (server-api).

## Gia hạn token (FR-021)

Mỗi 6 giờ, và một lần lúc khởi động: còn dưới 14 ngày tới hạn thì gọi `POST /daemon/token/renew`, ghi token mới vào
file cấu hình theo kiểu ghi tạm rồi đổi tên. Hỏng thì ghi `token_renew_error`, giữ token cũ, thử lại nhịp sau.

## Windows: tìm agent CLI trong `Path` của registry (research R9)

Trên Windows, mỗi lần dò CLI: sau `exec.LookPath`, đọc `HKCU\Environment\Path` và
`HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment\Path`, mở biến môi trường, tìm theo `PATHEXT`.
Không đổi gì trên Linux; Linux vẫn hỏi login shell như hôm nay.

## Chữ hiện ra khi chạy `login` bằng tay

Câu `link this machine to a workspace` đổi thành `link this machine to your account`. `status` thôi in dòng
`Workspace:`, thay bằng danh sách workspace kèm chỗ làm theo từng workspace.
