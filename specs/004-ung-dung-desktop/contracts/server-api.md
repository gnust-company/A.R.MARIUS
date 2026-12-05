# Contract: thay đổi ở API của server

**Đặc tả**: [../spec.md](../spec.md) · **Data model**: [../data-model.md](../data-model.md)

Chỉ ghi phần **đổi** hoặc **mới**. Mọi cửa khác giữ nguyên hợp đồng của đặc tả 002. Cửa cho người dùng JWT
(`Authorization: Bearer`); cửa `/daemon/*` dùng token máy, như hôm nay.

---

## Mới

### `POST /v1/machines/self-link` — nối máy từ phiên đăng nhập (FR-006, research R6)

Người gọi: app desktop, bằng JWT của người dùng vừa đăng nhập trong cửa sổ.

Vào:
```json
{
  "machine_id": "uuid | null",
  "display_name": "gnust-Nitro-AN515-55",
  "platform": "linux/amd64",
  "linked_by": "desktop"
}
```

- `machine_id` có giá trị **và** là máy của chính người gọi → cấp lại token cho máy ấy (token cũ chết ngay), không
  tạo máy mới.
- `machine_id` có giá trị nhưng không phải máy của người gọi, hoặc không tồn tại → **404**, như máy không tồn tại
  (Hiến pháp I).
- `machine_id` null → tạo máy mới, thêm `machine_workspaces` cho mọi workspace người gọi sở hữu.
- App nhận 404 cho một `machine_id` nó từng giữ (máy đã bị gỡ hẳn) thì gọi lại với `machine_id` null (FR-007a).

Ra **201** (máy mới) hoặc **200** (cấp lại):
```json
{ "machine_id": "uuid", "token": "<token máy>", "token_expires_at": "2027-02-24T…Z" }
```

Lỗi: 401 nếu JWT không hợp lệ. Có trần số lần gọi như ba cửa nối máy (FR-001a của đặc tả 002).

Phát `machine.linked` tới **mọi** workspace máy phục vụ.

### `DELETE /v1/workspaces/{workspace_id}/machines/{machine_id}/membership` — gỡ máy khỏi một workspace (FR-006e)

Xoá dòng `machine_workspaces`, đóng chỗ làm của máy ở workspace ấy, agent đặt trên đó thành *chưa có chỗ làm*. Máy
vẫn phục vụ các workspace khác. **204**. Máy không thuộc workspace này, hoặc người gọi không sở hữu workspace → 404.

### Tin đẩy cho daemon: `workplaces.resync` (FR-006b)

Đi trên kênh `GET /daemon/events` đã có, chủ đề `machine_topic(machine_id)`. Không mang dữ liệu:
```json
{ "type": "workplaces.resync" }
```
Daemon nhận thì gửi lại `PUT /daemon/workplaces` ngay. Server phát tin này khi máy vừa được thêm vào hoặc gỡ khỏi một
workspace.

---

## Sửa

### `GET /v1/meta` — thêm `service` (research R4)

```json
{ "service": "armarius", "version": "0.3.0", "public_base_url": "…", "adapters": ["…"] }
```

### `POST /v1/machines/link/{code}/approve` — bỏ `workspace_id`

Hôm nay: `{ "workspace_id": "uuid" }`, bắt người gọi sở hữu workspace ấy. Từ nay thân rỗng `{}`. Duyệt mã là duyệt
**cho người gọi**; máy được thêm vào mọi workspace người ấy sở hữu. Thân còn `workspace_id` (giao diện cũ) thì bỏ
qua trường ấy, không lỗi, để giao diện cũ trong cache không gãy giữa lúc nâng cấp.

### `POST /daemon/link/poll` — câu trả lời khi đã duyệt

Bỏ `workspace_id` khỏi câu trả lời 200: `{ "status": "approved", "machine_id": "…", "token": "…" }`. Daemon mới
không đọc nó; daemon cũ đọc không thấy thì để trống, vô hại.

### `PUT /daemon/workplaces` — câu trả lời mang `workspace_id`

Vào: không đổi. Ra: mỗi phần tử thêm `workspace_id`.
```json
{ "workplaces": [
  { "id": "…", "workspace_id": "…", "cli_kind": "claude_code", "ready": true, "not_ready_reason": null, "machine_name": "…" }
] }
```
Server tỏa danh sách CLI ra mọi workspace trong `machine_workspaces` (data-model). Bảng runnable của daemon khoá
theo `id`, nên nhiều phần tử cùng `cli_kind` không cần sửa gì ở daemon ngoài việc ghi thêm trường vào `state.json`.

### `POST /daemon/token/renew` — được gọi (FR-021)

Hợp đồng không đổi. Đổi ở chỗ daemon **gọi** nó: khi còn ít hơn 14 ngày tới hạn, kiểm mỗi 6 giờ. Hỏng thì ghi
`token_renew_error` vào state và thử lại nhịp sau.

### `/daemon/heartbeat`, `/daemon/runs/claim`, `/runs/{id}/start|events|finish`, `/daemon/tasks/states`

Hợp đồng không đổi. Đổi bên trong: mọi phép kiểm *"thuộc workspace của máy"* đổi từ một workspace thành tập workspace
máy phục vụ. Trần lượt chạy đếm theo máy (data-model).

### `GET /v1/workspaces/{workspace_id}/machines` — `MachineOut` thêm `linked_by`

```json
{ "id": "…", "display_name": "…", "linked_by": "desktop", "…": "…" }
```
Chỉ liệt kê máy có dòng `machine_workspaces` ở workspace này. **Không** có trường nào cho biết máy còn phục vụ
workspace nào khác (FR-006d).

### `DELETE /v1/workspaces/{workspace_id}/machines/{machine_id}` — gỡ hẳn máy

Giữ nguyên nghĩa của FR-001d (thu giấy tờ, gỡ khỏi **mọi** workspace). Giao diện hỏi rõ người dùng muốn gỡ khỏi
workspace này hay gỡ hẳn (FR-006e). Cửa này chỉ cho chủ máy.

### Tạo agent và đặt người chủ nhà — thêm phép kiểm chủ máy (FR-006c)

`POST /v1/workspaces/{ws}/mariuses` và `POST /v1/workspaces/{ws}/mariuses/{id}/placement`: chỗ làm phải thuộc một máy
có `owner_user_id` là người gọi, hoặc người gọi là owner của workspace (FR-025 của đặc tả 005). Không thì trả đúng lỗi *chỗ đặt không dùng được* đang có (`PlacementNotReady`), để
không lộ máy ấy là của ai.

### Tạo workspace — thêm máy của chủ vào (FR-006b)

`POST /v1/workspaces`: trong cùng giao dịch, thêm `machine_workspaces` cho mọi máy của người tạo. Sau commit: tạo chỗ
làm từ danh sách CLI mỗi máy báo lần cuối, và phát `workplaces.resync` cho từng máy.
