# Data Model: Thành viên workspace

**Đặc tả**: [spec.md](spec.md) · **Research**: [research.md](research.md)

Mọi đổi schema đi qua Alembic (`backend/armarius/infrastructure/alembic/versions/`), chạy được trên SQLite lẫn Postgres
(`render_as_batch` bật cho SQLite). Chia hai đợt migration:
- **Đợt 1** thêm và điền: bảng, cột mới, chép dữ liệu cũ sang.
- **Đợt 2**, một bản phát hành sau: bỏ các cột cũ đã thôi dùng.

Lý do chia đợt: một server đang chạy bản cũ trong lúc nâng cấp vẫn đọc được dữ liệu.

---

## Bảng mới

### `workspace_members`

| Cột | Kiểu | Ràng buộc |
|---|---|---|
| `workspace_id` | UUID | FK `workspaces.id`, phần của khoá chính |
| `user_id` | UUID | FK `users.id`, phần của khoá chính, có index |
| `role` | varchar(16) | `owner` \| `coordinator` \| `member` (CHECK) |
| `invited_by` | UUID null | FK `users.id` |
| `joined_at` | timestamptz | không null |

**Luật**:
- Mỗi workspace luôn có ít nhất một dòng `role = 'owner'` (FR-011). Kiểm ở tầng nghiệp vụ, trong cùng giao dịch với lệnh
  hạ vai, gỡ, hay rời.
- Đổi vai và gỡ theo bảng FR-010.

### `workspace_invitations`

| Cột | Kiểu | Ràng buộc |
|---|---|---|
| `id` | UUID | khoá chính |
| `workspace_id` | UUID | FK, có index |
| `email` | varchar(320) | chữ thường, có index |
| `role` | varchar(16) | `coordinator` \| `member` (không có `owner`, FR-003) |
| `token_hash` | char(64) | SHA-256 của token trong link, duy nhất |
| `invited_by` | UUID | FK `users.id` |
| `status` | varchar(16) | `pending` \| `accepted` \| `revoked` |
| `expires_at` | timestamptz | `created_at + 7 ngày` |
| `accepted_by` | UUID null | FK `users.id` |
| `created_at`, `updated_at` | timestamptz | |

**Trạng thái**: `pending` → `accepted` (người có đúng email nhận) | `revoked` (owner hay coordinator thu hồi). *Hết hạn*
không phải một trạng thái lưu: là `pending` có `expires_at < now`. Mời lại email đang `pending` thì làm mới `token_hash`
và `expires_at` trên chính dòng ấy. Ràng buộc duy nhất từng phần: `(workspace_id, email) WHERE status = 'pending'`.

### `inbox_recipients`

| Cột | Kiểu | Ràng buộc |
|---|---|---|
| `item_id` | UUID | FK `inbox_items.id`, phần của khoá chính |
| `user_id` | UUID | FK `users.id`, phần của khoá chính, có index |

Thay cho `inbox_items.recipient_user_id` (R4). Thư được liệt kê cho một người khi có dòng của họ ở đây.

### `marius_access_grants`

| Cột | Kiểu | Ràng buộc |
|---|---|---|
| `marius_id` | UUID | FK `mariuses.id`, phần của khoá chính |
| `user_id` | UUID | FK `users.id`, phần của khoá chính |

Chỉ có nghĩa khi `mariuses.access = 'selected'`.

---

## Bảng sửa

| Bảng | Thay đổi | Đợt | Lý do |
|---|---|---|---|
| `workspaces` | `owner_user_id` thôi dùng để phân quyền; bỏ ở đợt 2 | 2 | R1 |
| `mariuses` | `owner_user_id` → UUID FK, không null | 1 | FR-020 |
| `mariuses` | thêm `access` varchar(16) không null, mặc định `private` | 1 | FR-021 |
| `mariuses` | thêm `suspended_at` timestamptz null | 1 | FR-016, R9 |
| `projects` | thêm `patron_user_id` UUID FK không null | 1 | FR-030 |
| `inbox_items` | thêm `answered_by_user_id` UUID null; `recipient_user_id` thôi dùng, bỏ ở đợt 2 | 1, 2 | R4 |
| `project_auto_approvals` | khoá duy nhất `(project_id, user_id)` → `(project_id)` | 1 | R5 |
| `comments`, `tasks` | không đổi cột; thôi nhận danh tính từ thân yêu cầu | — | FR-050 |

Các cột *ai làm* có sẵn (`plans.decided_by_user_id`, `project_contexts.approved_by_user_id`,
`task_approvals.signer_user_id`, `task_logs.actor_user_id`) giữ kiểu chuỗi; từ nay luôn được điền từ phiên đăng nhập. Đổi
kiểu chúng sang UUID không cần cho đặc tả này.

---

## Migration đợt 1: điền dữ liệu cũ (FR-060)

Theo thứ tự, trong một migration:

1. Mỗi workspace có `owner_user_id` trỏ tới một người dùng tồn tại → một dòng `workspace_members(role='owner')`,
   `joined_at = workspaces.created_at`. `owner_user_id` không khớp người dùng nào thì ghi cảnh báo, không tạo dòng.
2. `mariuses.owner_user_id` = `workspaces.owner_user_id` của workspace chứa nó (hôm nay hai giá trị ấy trùng);
   `access = 'workspace'`.
3. `projects.patron_user_id` = `created_by_user_id` nếu trỏ tới một thành viên, không thì chủ workspace.
4. Mỗi `inbox_items.recipient_user_id` → một dòng `inbox_recipients`.
5. `project_auto_approvals`: giữ dòng của người duyệt (bước 3), bỏ các dòng khác (hôm nay không có).

**Kiểm**: chạy lên rồi xuống trên SQLite và Postgres thật. Sau khi lên, mọi người dùng thấy đúng những workspace, dự án,
thư họ thấy trước đó (SC-006).

---

## Thực thể nghiệp vụ

- **`Membership`** (domain): `workspace_id`, `user_id`, `role`. Có `can(action)` theo bảng FR-010, một chỗ duy nhất.
- **`Invitation`** (domain): trạng thái, `is_live(now)`, `accept(token, user)` kiểm token khớp `token_hash` **và** email
  trùng (FR-004).
- **`recipients_for(project, related_agent)`** (application): người duyệt ∪ chủ agent ∪ các owner, bỏ trùng (R4).
- **`can_run(user_id, marius)`** (application): R6.
