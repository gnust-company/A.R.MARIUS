# Contract: API của server

**Đặc tả**: [../spec.md](../spec.md) · **Data model**: [../data-model.md](../data-model.md)

Mọi cửa dưới đây dùng JWT của người dùng. **Người ngoài workspace nhận 404** ở mọi cửa có workspace, dự án, đầu việc,
agent hay lượt chạy trong đường dẫn (Hiến pháp I, R2). Thành viên thiếu vai nhận **403**:
`{ "code": "role_required", "params": { "at_least": "coordinator" } }`.

**Luật chọn 404 hay 403** cho một thành viên:
- Thứ họ **không được thấy** thì trả **404**, như với người ngoài, để không lộ nó tồn tại: thư mà họ không nằm trong
  nhóm nhận (FR-031), cuộc chat Trưởng dự án khi họ không là người duyệt hay chủ Trưởng dự án (FR-040).
- Thứ họ **thấy được mà không được làm** thì trả **403** kèm mã: thiếu vai (`role_required`), agent không mở cho họ
  (`agent_not_runnable`), đổi quyền agent không phải của mình (`role_required`).

---

## Mới

### Thành viên

| Cửa | Vai tối thiểu | Ghi chú |
|---|---|---|
| `GET /v1/workspaces/{ws}/members` | member | `[{ user_id, name, email, role, joined_at }]`; tên dùng làm bảng tra id → tên cho giao diện (R10) |
| `PATCH /v1/workspaces/{ws}/members/{user_id}` `{ role }` | coordinator; owner khi dính vai `owner` | FR-010, FR-011. Hạ owner cuối cùng → 409 `last_owner` |
| `DELETE /v1/workspaces/{ws}/members/{user_id}` | coordinator; owner khi gỡ owner | chạy hệ quả R9; owner cuối cùng → 409 `last_owner` |
| `POST /v1/workspaces/{ws}/leave` | member | FR-012; owner cuối cùng → 409 `last_owner` |

### Lời mời

| Cửa | Ai | Ghi chú |
|---|---|---|
| `POST /v1/workspaces/{ws}/invitations` `{ email, role }` | coordinator | trả `{ id, email, role, expires_at, link }`; `link` chỉ trả **lúc tạo hay làm mới**, server không giữ token gốc. Đã là thành viên → 409 `already_member`. Quá trần → 429 |
| `GET /v1/workspaces/{ws}/invitations` | coordinator | lời mời `pending`, không có link |
| `DELETE /v1/workspaces/{ws}/invitations/{id}` | coordinator | thu hồi |
| `GET /v1/invitations` | đã đăng nhập | chỉ `{ pending_count, earliest_expires_at }` cho **email người gọi**; không có tên workspace, người mời, hay id (FR-004) |
| `GET /v1/invitations/by-token/{token}` | đã đăng nhập | cho trang `/invite/<token>`: `{ workspace_name, role, invited_by_name, expires_at }` nếu email trùng; 403 `invitation_for_other_email` nếu không; 410 `invitation_gone` nếu hết hạn hay thu hồi |
| `POST /v1/invitations/by-token/{token}/accept` | đã đăng nhập | **cửa nhận duy nhất**: cần token **và** email trùng; lỗi như trên. Không có cửa nhận theo id |

### Agent

| Cửa | Ai | Ghi chú |
|---|---|---|
| `PATCH /v1/workspaces/{ws}/mariuses/{id}/access` `{ access, user_ids? }` | **chủ agent** | FR-022: owner cũng không đổi được |
| `POST /v1/workspaces/{ws}/mariuses/{id}/take-over` | owner | agent đang `suspended` hoặc chủ đã rời → chủ mới là người gọi, bỏ `suspended_at` (FR-016) |

### Dự án

| Cửa | Ai | Ghi chú |
|---|---|---|
| `PATCH /v1/projects/{id}/patron` `{ user_id }` | owner, hoặc người duyệt hiện tại | người được chọn phải là thành viên (FR-030) |

---

## Sửa

| Cửa | Thay đổi |
|---|---|
| `GET /v1/workspaces` | mọi workspace người gọi là thành viên; thêm `my_role`, `owner_names` |
| `PATCH /v1/workspaces/{ws}` | vai tối thiểu coordinator |
| `DELETE /v1/workspaces/{ws}` | chỉ owner; luật *workspace cuối cùng* tính theo thành viên (R11); phát `membership.revoked` tới **mọi** thành viên khác để luồng sự kiện của họ đóng và giao diện đưa họ về danh sách workspace (Edge Cases) |
| `GET /v1/workspaces/{ws}/mariuses` | thêm `owner_user_id`, `access`, `can_run`, `suspended` cho mỗi agent |
| `GET /v1/workspaces/{ws}/workplaces` (ô chọn runtime) | chỉ chỗ làm người gọi dùng được (FR-025, FR-027); thêm `machine_owner_name`, `on_someone_elses_machine` |
| Tạo agent, đặt người chủ nhà | chỗ đặt phải dùng được theo FR-025, không thì lỗi *chỗ đặt không dùng được* đang có |
| Giao đầu việc, xếp ghế, đặt Trưởng dự án, chat agent | 403 `agent_not_runnable` khi `can_run` sai (R6) |
| `POST /v1/projects/{id}/leader-chat/messages` (và cửa đọc) | chỉ người duyệt và chủ agent Trưởng dự án (FR-040); 409 lượt nói thêm `turn_held_by` (FR-041) |
| Tạo đầu việc, bình luận | bỏ `created_by_user_id`, `author_user_id` khỏi thân; lấy từ phiên (FR-050) |
| `POST /v1/tasks/{id}/approval` | bỏ 403 `not_the_signing_patron`; người trong nhóm nhận ký được |
| `GET /v1/inbox`, trả lời thư | theo `inbox_recipients`; thư thêm `answered_by_name`; trả lời trễ → 409 `already_answered` |
| Cửa gọi ngược của agent mời agent khác vào dự án hay giao việc | kiểm `can_run(người duyệt dự án, agent đích)`, từ chối bằng mã tiếng Anh cho agent (Điều VII) |

---

## Tin đẩy

| Tin | Kênh | Khi |
|---|---|---|
| `member.changed` | `ws:{id}` | vào, đổi vai, rời, bị gỡ; lời mời tạo, nhận, thu hồi |
| `membership.revoked` `{ workspace_id }` | `patron:{user_id}` | người ấy rời hay bị gỡ; luồng `ws:`/`project:`/`task:` của họ tự đóng khi nhận |
| `invitation.received` | `patron:{user_id}` | có lời mời mới cho email của người ấy; không mang tên workspace, chỉ báo để giao diện đọc lại số lời mời |
| `inbox.changed` | `patron:{user_id}` của **từng** người nhận | như hôm nay, nhân theo nhóm nhận |
| `project.patron_changed` `{ project_id, patron_user_id }` | `project:{id}` và `ws:{id}` | đổi người duyệt (FR-030), kể cả khi tự chuyển lúc gỡ thành viên (FR-033) |
| `marius.access_changed` `{ marius_id }` | `ws:{id}` | đổi mức truy cập hay danh sách người được cấp; đổi chủ (nhận lại); tạm ngừng hay bỏ tạm ngừng. Giao diện đọc lại danh sách agent nên `can_run` của từng người tự đúng |
