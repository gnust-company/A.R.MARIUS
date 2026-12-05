# Contract: những gì người dùng thấy

**Đặc tả**: [../spec.md](../spec.md) · **Research**: R10, R11, R12

Mọi chữ qua i18n Việt/Anh, đủ dấu (Hiến pháp VI). Tên vai theo bảng R12.

## Màn mới

1. **Thành viên** — `/w/:workspaceId/members`, trong nhóm *Đội* của thanh bên (cạnh Agent, Máy, Skill).
   - Bảng thành viên: tên, email, vai, ngày vào.
   - Mục *Lời mời đang chờ*: email, vai, hạn, thu hồi.
   - Nút *Mời người*: email + vai → hiện link để chép, kèm câu *Gửi link này cho người được mời; họ cần đăng ký hoặc
     đăng nhập bằng đúng email này*.
   - Đổi vai, gỡ, rời. Mỗi thao tác chỉ hiện cho vai làm được (FR-006, FR-010); owner cuối cùng thấy lý do không rời được.
2. **Nhận lời mời** — `/invite/:token`.
   - Chưa đăng nhập: đưa qua đăng ký hoặc đăng nhập rồi quay lại.
   - Email trùng: tên workspace, vai, người mời, nút *Vào workspace*.
   - Sai email hoặc hết hạn: câu báo đúng chuyện ấy.

## Màn sửa

| Màn | Thay đổi |
|---|---|
| Danh sách workspace (`Workspaces.tsx`) | thêm mục *Lời mời cho bạn* (từ `GET /v1/invitations`); mỗi workspace hiện vai của bạn; xoá chỉ hiện cho owner; thôi dùng `'u1'` |
| Sau đăng ký | có lời mời thì hiện trước bước đầu của onboarding, bỏ qua được |
| Trang tài khoản | nhãn *Patron* cứng → vai của bạn trong workspace đang mở |
| Trang agent, tab Thiết lập | khối *Ai được dùng agent này*: ba mức, danh sách người khi chọn *vài người*; chỉ chủ agent sửa được, người khác thấy chỉ đọc. Khi agent tạm ngừng vì chủ đã rời: dải báo + nút *Nhận lại* cho owner |
| Ô chọn agent (giao việc, xếp ghế, Trưởng dự án) | chỉ agent `can_run` |
| Ô chọn runtime | chỉ runtime dùng được; dòng trên máy người khác ghi *Máy của Lan — agent chạy bằng máy và tài khoản CLI của Lan* (FR-026) |
| Trang dự án | dòng *Người duyệt: Lan*, đổi được cho owner và người duyệt |
| Hộp thư | thư ghi *Gửi tới: bạn, Lan (chủ agent), owner*; thư đã trả lời ghi người trả lời |
| Chat với Trưởng dự án | mỗi tin của người có tên người nói; người không được phép không thấy bong bóng chat; đang tới lượt người khác thì ghi rõ tên |
| Bình luận, nhật ký đầu việc, quyết định | tên người làm; người đã rời ghi *Người đã rời* |
| Đài quan sát | không đổi: bàn CEO vẫn là mọi báo cáo chờ duyệt của workspace (FR-032) |
