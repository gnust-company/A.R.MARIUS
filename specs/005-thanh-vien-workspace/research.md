# Research: Thành viên workspace

**Đặc tả**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

Mỗi mục ghi: quyết định, lý do, và những cách đã cân nhắc rồi bỏ. Nguồn: code Armarius trên `main` (`deae986`) đọc
ngày 2026-12-05, và tài liệu Multica bản `main` cùng ngày (`dc72cd3`: `members-roles`, `agents`, `daemon-runtimes`,
`inbox`, `team-agent-pool`, `auth-setup`). Chỗ nào là suy luận thì ghi *(suy luận)*.

Không còn mục nào chờ chốt.

---

## R1 — Thành viên là một bảng, chủ workspace thôi là một cột

**Quyết định**:
- Bảng mới `workspace_members (workspace_id, user_id, role, invited_by, joined_at)`. Khoá chính kép; `user_id` là UUID
  có FK tới `users`.
- Cột `workspaces.owner_user_id` giữ lại một bản phát hành để đọc lùi, **không** dùng cho phân quyền nữa, rồi bỏ ở
  migration sau.
- Vai là một chuỗi trong ba giá trị `owner`, `coordinator`, `member`, có ràng buộc kiểm ở tầng cơ sở dữ liệu.

**Lý do**:
- FR-001 cần nhiều người và nhiều owner. Một cột không chứa được.
- Hôm nay các cột người dùng là chuỗi tự do không FK: `workspaces.owner_user_id`, `mariuses.owner_user_id`,
  `projects.created_by_user_id`… Riêng `machines.owner_user_id` là UUID có FK. Bảng mới theo kiểu UUID có FK, để gỡ
  một người dùng không bao giờ để lại dòng thành viên trỏ vào khoảng trống.

**Đã bỏ**:
- *Dùng cột `users.role` có sẵn*: vai là của một người **trong một workspace**, không phải của người ấy nói chung.
  Cột ấy hôm nay không dùng để phân quyền ở đâu cả, nên cứ để nguyên.
- *Mảng thành viên dạng JSON trên `workspaces`*: không đánh index được, không có FK.

---

## R2 — Một cửa kiểm duy nhất thay cho khoảng 95 chỗ so sánh chủ

**Quyết định**:
- Một hàm `require_member(workspace_id, user, at_least=…)` trong `presentation/api/` (cạnh `scoping.py`), trả về vai.
- Không phải thành viên → **404**, như hôm nay (Hiến pháp I).
- Là thành viên nhưng vai thấp hơn mức cần → **403** kèm mã `role_required` và vai cần có (FR-002).
- Viết lại 9 chỗ so sánh `owner_user_id != user.id` trong 8 router thành lời gọi hàm này. Mỗi cửa ghi rõ mức tối thiểu
  của nó theo bảng FR-010.

**Chốt chống lùi**: thêm hai bài kiểm vào `backend/tests/test_constitution_guards.py`:
1. Không file nào dưới `presentation/` còn so `owner_user_id` với người gọi.
2. **Bài quét mọi cửa** (SC-002): duyệt `app.routes`, gọi mọi cửa cho người có tham số workspace, dự án, đầu việc, agent
   hay lượt chạy bằng JWT của một tài khoản ngoài workspace, với id thật của workspace thử; mọi câu trả lời phải là 401
   hoặc 404. Cửa mới thêm sau này tự rơi vào bài quét, không cần ai nhớ viết thêm.

**Lý do**: 95 chỗ gọi viết tay là 95 cơ hội quên. Một hàm cộng một bài quét tự động thì lỗ mới không lọt được.

**Đã bỏ**:
- *Middleware tự suy workspace từ URL*: đường dẫn hôm nay có cửa theo dự án, theo đầu việc, theo lượt chạy. Suy ngược
  về workspace cần đọc cơ sở dữ liệu theo từng loại; làm trong middleware là giấu logic ấy khỏi người đọc router.
- *403 cho người ngoài*: lộ sự tồn tại của tài nguyên (Hiến pháp I).

**Bổ sung sau `/speckit-analyze`**: với thành viên, thứ họ không được thấy (thư ngoài nhóm nhận, chat Trưởng dự án không
dành cho họ) cũng trả 404; thứ họ thấy mà không được làm trả 403 kèm mã. Luật ghi ở đầu contracts/server-api.md.

---

## R3 — Lời mời không cần email

**Quyết định**:
- Bảng `workspace_invitations`: workspace, email (chữ thường), vai, `token_hash`, người mời, hạn, trạng thái, người
  nhận, lúc nhận.
- Đường link `/<web_base_url>/invite/<token>`. Gốc địa chỉ dựng giống `_where_to_approve` của luồng nối máy (dùng
  `settings.web_base_url`, không có thì lấy từ Host), để đúng cho cả máy LAN lẫn Tailscale.
- Server chỉ lưu SHA-256 của token, như token máy.
- **Nhận lời mời đòi cả token lẫn email** (FR-004, chốt 2026-12-05 sau `/speckit-analyze`): chỉ có cửa nhận theo token;
  email của tài khoản phải trùng email của lời mời, so chữ thường. Sai email thì 403 `invitation_for_other_email`, không
  nói lời mời dành cho ai. Không có cửa nhận theo id.
- **Báo có lời mời trong app, không lộ gì thêm**: `GET /v1/invitations` chỉ trả **số** lời mời còn hạn của email người
  đang đăng nhập và hạn gần nhất. Giao diện hiện một câu *bạn có lời mời đang chờ, hãy mở link người mời gửi cho bạn*.
- **Trần**: mỗi người mời 10 lời mời trong 10 phút, mỗi workspace 50 trong 24 giờ, mỗi email 6 trong 24 giờ (số của
  Multica). Đếm thẳng trên bảng lời mời bằng `created_at`, không cần hạ tầng thêm.
- Mời lại email đang có lời mời còn hạn thì làm mới hạn và token, trả link mới.

**Lý do**:
- Armarius không có cách gửi email nào (đã tìm `smtp`, `mail`, `sendgrid`: không có). Lời mời gắn email cộng link chép
  tay là cách duy nhất không cần hạ tầng mới.
- Armarius cũng **không xác minh email**: cột `users.is_verified` có nhưng không chỗ nào đặt nó thành đúng. Nếu chỉ kiểm
  email trùng, người lạ biết email được mời có thể đăng ký trước bằng email ấy và vào workspace. Token trong link là thứ
  người lạ không có, nên cam kết *chỉ đúng người nhận được* đứng trên token, còn email là chốt thứ hai.

**Đã bỏ**:
- *Link chia sẻ ai có cũng vào được* (Multica có thêm loại này): ai cầm link là vào, mà link thì dán nhầm chỗ được. Để
  sau nếu cần.
- *Thêm SMTP ngay*: là việc riêng (Giả định trong đặc tả).
- *Nhận theo email trùng, không cần link* (bản đầu của research này): lỗ ở trên. Bỏ sau `/speckit-analyze`.
- *Nhận xong chờ người mời xác nhận*: chặn được người lạ nhưng thêm một bước chờ cho mọi lời mời đúng. Người chủ chọn
  cần link.

---

## R4 — Thư chờ duyệt: một thư, nhiều người nhận

**Quyết định**:
- Bảng mới `inbox_recipients (item_id, user_id)`. Một thư (`inbox_items`) có nhiều người nhận. Cột
  `inbox_items.recipient_user_id` thôi được dùng: migration chép nó sang bảng mới, rồi một migration sau bỏ cột.
- Thư có thêm `answered_by_user_id`.
- **Nhóm nhận** (FR-031) do một hàm duy nhất ở tầng nghiệp vụ tính: `recipients_for(project, related_agent)` =
  người duyệt dự án ∪ chủ agent liên quan ∪ các owner của workspace.
- *Agent liên quan* theo loại thư:

  | Loại thư | Agent liên quan |
  |---|---|
  | Ký nhận kết quả | agent được giao đầu việc |
  | Leo thang của một đầu việc | agent được giao đầu việc |
  | Leo thang cấp dự án, Trưởng dự án ngoại tuyến | Trưởng dự án |
  | Duyệt bối cảnh, duyệt kế hoạch, chuyển đợt, tóm tắt đợt, thay đổi lớn, đầu việc ngoài phạm vi | Trưởng dự án (người đề xuất) |

- **Trả lời** giữ nguyên trình tự "đóng thư trước, rồi mới hành động, trong cùng một giao dịch" mà `answer_escalation`
  đang có. Đóng thư là `UPDATE … WHERE status = 'pending'`: người thứ hai trả lời cùng lúc không đóng được, nhận
  `already_answered`, và không hành động nào chạy hai lần.
- Bỏ lỗi `not_the_signing_patron`. Ai trong nhóm nhận cũng ký nhận được.
- **Chống trùng**: hôm nay việc chống gửi trùng tra theo một người nhận. Từ nay tra theo dự án cộng loại thư, không
  theo người.
- **Tin đẩy**: `inbox.changed` phát tới `patron:{user_id}` của **từng** người nhận, để huy hiệu của mỗi người tự cập nhật
  (Hiến pháp IV).

**Lý do**:
- Một thư nhiều người nhận thì *trả lời một lần, đóng cho cả nhóm* là một câu lệnh, không phải đồng bộ nhiều bản sao.
- Hành động sau khi trả lời (ký nhận, giao lại, huỷ) chạy đúng một lần, vì chỉ có một dòng để khoá.

**Đã bỏ**: *nhân bản thư cho từng người cùng một khoá nhóm*. Trả lời phải khoá cả nhóm bản sao; nhắc lại, đếm huy hiệu,
dọn thư đều phải nghĩ tới bản sao. Mỗi chỗ là một lỗi đang chờ xảy ra.

---

## R5 — Người duyệt của dự án

**Quyết định**:
- Cột `projects.patron_user_id` (UUID, FK). Migration lấy `created_by_user_id`; trống thì lấy chủ workspace hiện tại
  (FR-034).
- Cửa đổi người duyệt dành cho owner và chính người duyệt (bảng FR-010). Người được chọn phải là thành viên.
- `project_auto_approvals` đổi khoá từ (dự án, người) thành (dự án): công tắc *tự duyệt* là của dự án, do người duyệt
  bật hay tắt. Migration giữ dòng của người duyệt.
- Mọi chỗ hôm nay gửi thư theo `created_by_user_id` (`plans.py`, `projects.py`, `tasks.py`) và theo chuỗi *người xếp
  ghế → người tạo → chủ* (`recovery.py`, `approvals.py`) gọi `recipients_for` (R4).

**Lý do**: một trường rõ tên thay cho ba chuỗi suy luận khác nhau đang nằm rải rác. Chuỗi suy luận ấy là lý do có lỗi
*cột trống thì thư lặng lẽ không gửi*.

---

## R6 — Chủ agent và mức truy cập

**Quyết định**:
- `mariuses.owner_user_id` đổi sang UUID có FK. Thêm `mariuses.access` (`private` / `workspace` / `selected`) và bảng
  `marius_access_grants (marius_id, user_id)`.
- Agent mới tạo: `access = private` (FR-021).
- Agent cũ: chủ = chủ workspace hiện tại (`owner_user_id` hôm nay chính là người ấy), `access = workspace` để không ai
  mất việc.
- **Người chủ nhà (Livia)** tạo mới lấy `access = workspace`: nó là agent của cả workspace, ai cũng dùng được để dựng dự
  án (*suy luận* từ vai của nó ở đặc tả 003).
- Một hàm duy nhất ở tầng nghiệp vụ `can_run(user_id, marius)`: là chủ, hoặc `workspace` và là thành viên, hoặc
  `selected` và có trong danh sách. Vai không mở thêm gì, kể cả owner (FR-022).
- **Chỗ phải kiểm**, đủ năm đường *chạy* (FR-021):
  - giao đầu việc (`tasks.assign`);
  - xếp ghế và đặt làm Trưởng dự án (`seats`, `designate`);
  - nhắc tên trong bình luận (`threads.py`: `@tên` hôm nay đánh thức agent);
  - chat với agent (`agent_chat`);
  - chat với Trưởng dự án (luật riêng ở R8).
- **Việc agent tự khởi xướng** (FR-024): khi Trưởng dự án giao việc hay mời agent khác vào dự án qua cửa gọi ngược, kiểm
  `can_run(project.patron_user_id, agent_đích)`.
- **Ô chọn**: danh sách agent trả về cho người xem kèm cờ `can_run`; ô chọn chỉ hiện những agent có cờ ấy. Owner vẫn thấy
  mọi agent ở trang danh bạ để quản lý (FR-022), nhưng ô chọn của họ vẫn lọc.

**Lý do**: `can_run` là luật nghiệp vụ không dính runtime, nên đặt ở `application/` không phạm Điều III. Một hàm duy
nhất thì không có đường nào quên kiểm.

---

## R7 — Máy thuộc người thêm; chỉ chủ máy và owner đặt agent lên

**Quyết định**:
- `machines.owner_user_id` có sẵn (UUID, FK; là người duyệt mã nối). Phép kiểm ở cổng chỗ đặt
  `infrastructure/daemon/placement.py`: chỗ làm dùng được cho người gọi nếu máy của nó thuộc người gọi, **hoặc** người
  gọi là owner của workspace (FR-025).
- Tầng nghiệp vụ chỉ nhận về *chỗ đặt không dùng được* (`PlacementNotReady`), không biết chữ *máy* (Điều III).
- **Ô chọn runtime** (`listWorkplaces`) lọc theo cùng luật.
- Khi owner đặt agent lên máy người khác, câu trả lời có cờ `on_someone_elses_machine` cùng tên chủ máy để giao diện nói
  rõ (FR-026). Trang Máy của chủ máy liệt kê agent đang đặt trên máy mình như hôm nay.

**Ăn khớp với đặc tả 004**: T008 của 004 kiểm *chỉ chủ máy*. Khi quay lại 004, sửa thành luật này. Ghi ở phần Rủi ro
của plan.

---

## R8 — Chat với Trưởng dự án và với agent

**Quyết định**:
- **Ai chat với Trưởng dự án**: người duyệt dự án và chủ agent Trưởng dự án (FR-040). Kiểm ở `leader_chat.py`, thay cho
  `_require_owned_project`.
- **Ai chat với agent khác**: những người `can_run` agent ấy.
- **Một khung chung**: mỗi phần tử `transcript` của người thêm `author_user_id`. Vai `patron` trong transcript giữ
  nguyên nghĩa *người*, không phải *người duyệt*.
- **Agent biết ai đang nói**: dòng tin gửi agent đi kèm tên người nói và vai của họ với dự án. Câu khung bằng tiếng Anh
  (Điều VII), vd *"From Lan (project patron):"*; tên là chữ người nhập nên giữ nguyên.
- **Đến lượt ai** (FR-041): lỗi 409 đang có mang thêm `turn_held_by` (tên người đang chờ agent trả lời). Giao diện nói rõ
  *Đang chờ Trưởng dự án trả lời Lan*.
- Prompt hệ thống của Trưởng dự án (`domain/services/leader_chat_prompt.py`) hôm nay nói *the patron* số ít. Đổi thành
  *the people responsible for this project*, kèm danh sách tên.

**Đã bỏ**: *mỗi người một phiên riêng với Trưởng dự án*. Người chủ đã chọn khung chung (FR-040).

---

## R9 — Gỡ thành viên: dùng lại những đường đã có

**Quyết định**: một use case `remove_member(workspace, user)`, mỗi bước dùng lại thứ đã có:

| Bước (FR-016) | Dùng lại |
|---|---|
| Máy của người ấy thôi phục vụ workspace | `forget_machine` (FR-001d của đặc tả 002): hôm nay máy thuộc đúng một workspace, nên gỡ hẳn máy là đúng *thôi phục vụ workspace này*. Token chết, agent người khác trên máy thành *chưa có chỗ làm* |
| Agent của người ấy ngừng | thêm `mariuses.suspended_at`; agent tạm ngừng được coi như **ngoại tuyến**, nên đi thẳng vào `agent_went_offline` (`recovery.py`): đầu việc nó giữ theo thang leo đã có |
| Owner nhận lại agent | cửa đổi chủ agent: chủ mới là owner, xoá `suspended_at`, mức truy cập giữ nguyên |
| Livia | chủ chuyển sang một owner còn lại, không tạm ngừng (FR-017) |
| Lượt chạy người ấy khởi động | lượt chat người ấy đang chờ thì huỷ; lượt chạy khác do hệ thống đánh thức nên không thuộc ai |
| Thư | xoá người ấy khỏi `inbox_recipients`; tính lại nhóm nhận (FR-033); dự án họ duyệt chuyển người duyệt sang một owner |
| Cắt luồng sự kiện | phát `membership.revoked` tới `patron:{user_id}`; mọi luồng `ws:`, `project:`, `task:` đang mở của người ấy tự đóng khi nhận tin này |

**Lý do**: mỗi hệ quả đã có một đường được kiểm kỹ. Viết đường mới cho *người rời đi* là có hai cách cho cùng một kết
cục.

**Ghi chú về luồng sự kiện**: hôm nay luồng chỉ kiểm quyền lúc mở. Không có tin `membership.revoked` thì người bị gỡ vẫn
nghe được tới khi tự tải lại trang. Đây là chỗ FR-015 dễ hở nhất.

---

## R10 — Ghi đúng người làm

**Quyết định**:
- `comments.author_user_id`, `tasks.created_by_user_id`, `plans.decided_by_user_id`,
  `project_contexts.approved_by_user_id`, `task_approvals.signer_user_id`, `task_logs.actor_user_id` và người trả lời
  thư đều lấy từ `CurrentUser`.
- Hai schema đang nhận danh tính từ thân yêu cầu (`schemas.py`: tạo đầu việc, bình luận) bỏ hẳn trường ấy. Thân yêu cầu
  còn gửi thì Pydantic bỏ qua: không lỗi, không dùng.
- Duyệt hay bác một đầu việc Trưởng dự án đề xuất (`leader_chat.py`) ghi người làm.
- **Tên hiện trên giao diện**: `GET /v1/workspaces/{id}/members` trả tên của mọi thành viên. Giao diện dựng một bảng tra
  id → tên từ đó. Người đã rời workspace hiện là *Người đã rời*, vì không còn trong danh sách.

**Lý do**: hôm nay hai trường ấy trống vì giao diện không gửi. Bỏ hẳn chúng khỏi schema thì không ai tự xưng được nữa,
kể cả một client viết tay.

---

## R11 — Danh sách workspace và vòng đời

**Quyết định**:
- `GET /v1/workspaces` trả mọi workspace người gọi là thành viên, kèm `my_role` và tên các owner.
- **Tạo** workspace: người tạo là owner.
- **Xoá**: chỉ owner (FR-010). Luật *không xoá workspace cuối cùng* đổi nghĩa thành *không xoá workspace cuối cùng người
  ấy còn là thành viên*.
- **Rời**: mọi vai, trừ owner cuối cùng (FR-011). Đăng ký vẫn tạo *Personal* với Livia như hôm nay.
- Giao diện thôi tự suy chủ từ người đang đăng nhập (`mappers.ts`) và thôi dùng chỗ giữ chỗ `'u1'` (`Workspaces.tsx`);
  đọc `my_role` từ server.

---

## R12 — Tên vai trên giao diện tiếng Việt

**Quyết định**:

| Khoá | Tiếng Việt | Tiếng Anh |
|---|---|---|
| `owner` | Chủ workspace | Owner |
| `coordinator` | Người quản lý | Coordinator |
| `member` | Thành viên | Member |

**Lý do**: không dùng chữ *điều phối*. Hiến pháp Điều V gọi Trưởng dự án là *vị trí điều phối của dự án*; dịch
coordinator là *điều phối viên* sẽ làm người đọc lẫn một người với một agent. Người chủ đã duyệt bảng này (2026-12-05, PR #302).

---

## R13 — Tin đẩy khi thành viên thay đổi

**Quyết định**:
- Phát `member.changed` trên `ws:{id}` khi có người vào, đổi vai, rời hay bị gỡ, và khi lời mời được tạo, nhận hay thu
  hồi. Trang Thành viên và mọi nút theo vai đọc lại khi nhận tin.
- Người được mời nhận `invitation.received` trên `patron:{user_id}` nếu đã có tài khoản và đang mở app.
- Phát `project.patron_changed` trên `project:{id}` và `ws:{id}` khi người duyệt đổi, để dòng *Người duyệt* và quyền chat
  Trưởng dự án của người khác tự đúng.
- Phát `marius.access_changed` trên `ws:{id}` khi mức truy cập, chủ, hay trạng thái tạm ngừng của agent đổi. Ô chọn agent
  của mọi người đọc lại danh sách agent, nên `can_run` mới tới ngay.

**Lý do**: Hiến pháp IV. Một người bị hạ vai phải thấy nút quản lý biến mất mà không phải tải lại trang. Một agent vừa
bị đóng lại cũng phải biến khỏi ô chọn của người khác mà không ai phải tải lại trang.

---

## R14 — Không chạy gemini và codex ở môi trường này

Như các đặc tả trước: mọi phép đo dùng `claude`. Không chạy binary `gemini` hay `codex`, kể cả để dò.
