# Quickstart: kiểm chứng thành viên workspace

**Đặc tả**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

Mọi kịch bản chạy trên **service thật**: stack `armarius-preview` dựng từ nhánh đang kiểm, Playwright lái giao diện,
daemon thật với `claude` (không chạy `gemini`, `codex`). Bốn tài khoản thử đăng ký trên stack trong lúc kiểm, email và
mật khẩu lấy từ `backend/tests/support/people.py` (T001), không nhắc mật khẩu trong báo cáo:
- **A**: owner;
- **K**: coordinator;
- **B**: member, có máy riêng;
- **C**: không thuộc workspace.

| # | Kịch bản | Kết quả phải thấy | Đặc tả |
|---|---|---|---|
| M1 | A mời `b@…` (member), chép link gửi B; B mở link, đăng ký bằng email ấy | B quay lại trang lời mời, nhận bằng một cú bấm; workspace của A có trong danh sách của B; dưới 3 phút; không email nào được gửi | US1, SC-001 |
| M2 | C mở link của B; rồi một tài khoản mới đăng ký bằng `b@…` mà **không** có link | C được báo lời mời dành cho địa chỉ khác, không lộ email; tài khoản không có link chỉ thấy *có lời mời đang chờ*, không thấy tên workspace, không nhận được | FR-004 |
| M3 | Thu hồi; để quá hạn (sửa `expires_at` trên server) | link báo không còn dùng được | FR-005 |
| M4 | Bài quét mọi cửa bằng JWT của C | 100% cửa trả 401 hoặc 404 | SC-002 |
| M5 | Ma trận FR-010 với A, K, B | đúng mọi ô; nút ẩn đúng vai | US2, SC-003 |
| M6 | A là owner duy nhất thử hạ vai, rời; K thử gỡ A | đều bị từ chối với lý do owner cuối cùng | FR-011 |
| M7 | B tạo agent X (mặc định *chỉ mình tôi*); A giao việc cho X qua giao diện và qua API | X không có trong ô chọn của A; API trả `agent_not_runnable` | US4, SC-005 |
| M8 | Trưởng dự án của dự án do A duyệt tìm cách giao việc cho X | bị từ chối như với A | FR-024 |
| M9 | B nối máy M; K tạo agent | K không thấy runtime của M; API trên chỗ làm của M → *chỗ đặt không dùng được* | US5, SC-008 |
| M10 | A tạo agent trên runtime của M | được; giao diện ghi máy và tài khoản CLI của B | FR-025, FR-026 |
| M11 | Agent của B làm việc trong dự án A duyệt và nộp kết quả | thư tới A, B (chủ agent), owner; B ký → thư đóng với cả ba, ghi B | US3, FR-031 |
| M12 | A và B cùng bấm ký trong một giây | một người thắng, người kia nhận *đã có người trả lời*; đầu việc chỉ chuyển một lần | FR-031 |
| M13 | Gỡ B khi B có máy, agent đang giữ việc, thư đang chờ, và đang mở trang workspace | máy B thôi phục vụ, agent khác trên đó *chưa có chỗ làm*; agent của B tạm ngừng, việc theo thang leo; thư tính lại nhóm nhận; luồng sự kiện của B đóng, giao diện đưa B về danh sách workspace; 0 thư mất | FR-015, FR-016, SC-004 |
| M14 | A *nhận lại* agent của B | agent chạy lại dưới chủ A, giữ chỉ dẫn, skill, lịch sử | FR-016 |
| M15 | Chat Trưởng dự án: A (người duyệt) và B (chủ Trưởng dự án) cùng chat; K mở chat | A và B thấy chung một mạch có tên; K không thấy bong bóng chat; người thứ hai nói khi đang tới lượt người kia thì thấy tên người kia | FR-040, FR-041 |
| M16 | B bình luận; gửi API bình luận tự khai tác giả là A bằng phiên của B | cả hai ghi B | US6, FR-050 |
| M17 | Migration trên bản sao dữ liệu máy dev | mỗi tài khoản cũ thấy đúng workspace, dự án, thư như trước; chạy lại các kịch bản kiểm của đặc tả 003 (onboarding) và một vòng dự án của đặc tả 001 | FR-060, SC-006 |

Bằng chứng mỗi kịch bản: ảnh chụp Playwright, câu trả lời API liên quan, và dòng log nếu có. Lưu trong PR.
