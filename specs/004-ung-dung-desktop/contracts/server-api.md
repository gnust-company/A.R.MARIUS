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
- `machine_id` null → tạo máy mới, thêm `machine_workspaces` cho mọi workspace người gọi đang là **Chủ workspace**
  (FR-006). Workspace người gọi chỉ là *Người quản lý* hay *Thành viên* thì không: chủ máy tự thêm (cửa `PUT …/membership`
  dưới đây).
- Cấp lại token cho máy cũ **không** đổi tập workspace của máy.
- App nhận 404 cho một `machine_id` nó từng giữ (máy đã bị gỡ hẳn) thì gọi lại với `machine_id` null (FR-007a).

Ra **201** (máy mới) hoặc **200** (cấp lại):
```json
{ "machine_id": "uuid", "token": "<token máy>", "token_expires_at": "2027-02-24T…Z" }
```

Lỗi: 401 nếu JWT không hợp lệ. Có trần số lần gọi như ba cửa nối máy (FR-001a của đặc tả 002).

Phát `machine.linked` tới **mọi** workspace máy phục vụ.

### `GET /v1/me/machines` — máy của chính tôi (FR-006b)

Người gọi: màn Máy, để biết máy nào của mình **chưa** phục vụ workspace đang xem. Ra **200**, chỉ máy có
`owner_user_id` là người gọi:
```json
[ { "id": "uuid", "display_name": "…", "platform": "linux/amd64", "linked_by": "desktop", "reachable": true } ]
```
Không có trường nào nói máy đang phục vụ workspace nào; màn Máy so với danh sách máy của workspace đang xem.

### `PUT /v1/workspaces/{workspace_id}/machines/{machine_id}/membership` — chủ máy thêm máy vào một workspace (FR-006b)

Chỉ **chủ máy**, và người ấy phải là thành viên của workspace. Thêm dòng `machine_workspaces` (đã có thì thôi), tạo
chỗ làm từ danh sách CLI máy báo lần cuối, phát `workplaces.resync` cho máy và `machine.linked` tới workspace ấy.
**200**. Người gọi không là thành viên, hoặc máy không phải của người gọi → **404** (Hiến pháp I: không xác nhận máy
của người khác có tồn tại).

### `DELETE /v1/workspaces/{workspace_id}/machines/{machine_id}/membership` — gỡ máy khỏi một workspace (FR-006e)

Xoá dòng `machine_workspaces`, đóng chỗ làm của máy ở workspace ấy, agent đặt trên đó thành *chưa có chỗ làm*. Máy
vẫn phục vụ các workspace khác, giấy tờ còn nguyên. **204**. Được gọi: **chủ máy**, hoặc **Chủ workspace** của
workspace ấy (FR-006f). Người gọi không là thành viên, hoặc máy không phục vụ workspace này → **404**; thành viên
khác → **403** `role_required` như các cửa máy hôm nay.

Gỡ một người khỏi workspace (FR-016 của đặc tả 005) đi đúng đường này cho mỗi máy của người ấy ở workspace ấy, **không**
đi đường gỡ hẳn (FR-006b).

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

Hôm nay: `{ "workspace_id": "uuid" }`, bắt người gọi là thành viên của workspace ấy (đặc tả 005). Từ nay thân rỗng
`{}`. Duyệt mã là duyệt **cho người gọi**; máy được thêm vào mọi workspace người ấy đang là **Chủ workspace** (FR-006). Thân còn `workspace_id` (giao diện cũ) thì bỏ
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
workspace này hay gỡ hẳn (FR-006e). Cửa này **chỉ cho chủ máy** (FR-006f): hôm nay Chủ workspace cũng gọi được (FR-028
của đặc tả 005), từ nay Chủ workspace gọi trên máy người khác nhận **403** `machine_owner_required`. Mã mới, nên giao
diện phải có câu cho nó (Hiến pháp VI).

### `PATCH /v1/workspaces/{workspace_id}/machines/{machine_id}` — trần lượt chạy chỉ chủ máy chỉnh

Hợp đồng không đổi. Đổi người được gọi: trần đếm theo máy, gộp mọi workspace (data-model), nên chỉ **chủ máy** chỉnh
được (FR-006f). Chủ workspace gọi trên máy người khác nhận **403** `machine_owner_required`.

### Tạo agent và đặt người chủ nhà — thêm phép kiểm chủ máy (FR-006c)

`POST /v1/workspaces/{ws}/mariuses` và `POST /v1/workspaces/{ws}/mariuses/{id}/placement`: chỗ làm phải thuộc một máy
có `owner_user_id` là người gọi, hoặc người gọi là Chủ workspace của **chính workspace của chỗ làm ấy** (FR-025 của
đặc tả 005). Phép kiểm này đã có từ 005 và đã kiểm theo workspace của chỗ làm, nên đúng sẵn khi máy phục vụ nhiều
workspace. Không thì trả đúng lỗi *chỗ đặt không dùng được* đang có (`PlacementNotReady`), để
không lộ máy ấy là của ai.

### Tạo workspace — thêm máy của chủ vào (FR-006b)

`POST /v1/workspaces`: trong cùng giao dịch, thêm `machine_workspaces` cho mọi máy của người tạo (người tạo là Chủ
workspace của workspace mới, FR-006). **Nhận lời mời** (`POST /v1/invitations/by-token/{token}/accept`) thì **không** thêm máy
nào: người vào bằng lời mời luôn ở vai *Người quản lý* hay *Thành viên*. Sau commit: tạo chỗ
làm từ danh sách CLI mỗi máy báo lần cuối, và phát `workplaces.resync` cho từng máy.
