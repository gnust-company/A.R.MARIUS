# Bàn giao kiểm thử Automation ngày 15/12/2026

Nhánh `codex/006-llm-blocks` bắt đầu tại `b9e47d3` sau khi rebase và merge [#331](https://github.com/gnust-company/A.R.MARIUS/pull/331) và [#332](https://github.com/gnust-company/A.R.MARIUS/pull/332). Dấu chọn trong [tasks.md](tasks.md) ghi nhận phần đã triển khai. Các bước đo trên stack thật của từng task vẫn thuộc đợt nghiệm thu [quickstart](quickstart.md), gồm cả Q25 và Q29.

## Bằng chứng cục bộ

- Backend dùng SQLite. 294 bài chọn lọc qua cho workflow, webhook, automation, quyền, log và onboarding. Sau khi bổ sung kiểm thử cách ly workspace, 48 bài qua gồm cả T049. Sau khi cập nhật quyền phát lại, 31 bài webhook và vòng đời qua. Các nhóm có trùng bài.
- T057 kiểm tra luồng log đóng khi người xem mất quyền và chủ workspace vẫn đọc được. T049 kiểm tra khoá không dùng chéo workspace và URL webhook cũ mất hiệu lực khi đổi. Phản hồi chứa khoá dùng `Cache-Control: no-store`.
- Ruff và ESLint qua trên phần đã sửa. Vitest qua 213 bài trong 22 tệp. Build production qua. Chromium trên máy cục bộ dùng dữ liệu tạm, Uvicorn và SQLite. Đã bật API từ giao diện, chép khoá, gọi curl với workflow Input → Output và nhận đúng “Xin chào”. Đã thêm nhánh Router và trường đầu ra JSON ở 1366×900 và 390×844.
- Tách phần canvas để tải khi cần. Qua hai bản build trong đợt này, riêng tệp JavaScript AutomationDetail giảm từ 93,88 kB gzip xuống khoảng 18,5 kB. Người mở canvas vẫn phải tải phần đó. Nên đo thời gian mở lần đầu và dung lượng toàn trang trước khi tối ưu tiếp.
- Daemon qua `go test -race ./...`. HTTP giả lập kiểm tra hai lần 502 rồi 200 và dừng ngay khi 404. Kimi 2.8.1 nhận đổi model và mức suy luận trong phiên ACP trống. Chưa dùng prompt thật.
- `mypy armarius` còn 258 lỗi so với 262 tại b9e47d3. Đối chiếu bỏ số dòng không thấy lỗi mới. Chưa chạy toàn bộ bộ kiểm thử backend.

## Nghiệm thu còn lại

1. T031 cần PR thử nghiệm được phép đăng bình luận cho Q8–Q13. Chưa đăng bình luận ra ngoài.
2. T061 và T050 cần lượt thật với Claude và Kimi. T041 và T046 cần đối chiếu API và vòng đời trên Docker với daemon thật.
3. T051 chạy Q1–Q32 từ main sau khi mã mới được merge. Kiểm tra cả hai ngôn ngữ và trường hợp máy rời workspace.
4. Trước triển khai, cấu hình AUTOMATION_SECRET ổn định, kiểm tra chính sách giữ log và tránh ghi đường dẫn webhook đầy đủ vào log proxy. Xem [hướng dẫn vận hành](../../docs/automation.md).
