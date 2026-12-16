# Kiểm thử PR #333 ngày 16/12/2026

Nhánh `codex/006-llm-blocks` bắt đầu tại `b9e47d3` sau khi rebase và merge [#331](https://github.com/gnust-company/A.R.MARIUS/pull/331) và [#332](https://github.com/gnust-company/A.R.MARIUS/pull/332). [Checklist](tasks.md) ghi riêng các bước đã đo và các bước cần chạy trên stack thật.

## Bằng chứng cục bộ

- Backend qua 1.829 bài khác nhau trong hai đợt. Đợt đầu qua 1.803 bài và bỏ qua 26 bài cần PostgreSQL. Chạy lại 11 tệp liên quan trên PostgreSQL 16 tạm qua 40/40 bài, gồm đủ 26 bài trên. Hai bài canh mã lỗi và bài đối chiếu khoá dịch toàn giao diện đều qua. Giữ nguyên phép kiểm tĩnh.
- Webhook và phát lại được kiểm khi tạm dừng hoặc lưu trữ đúng lúc đã ghi lượt nhận và chưa xếp hàng. Tạm dừng trả 200, trạng thái `ignored`, không tạo lượt chạy. Bật lại cho phép gửi lại cùng khoá. Lưu trữ trả 404.
- T040 dùng Playwright, Chromium, Uvicorn và SQLite tạm. Bật API, chép khoá, gọi curl với workflow Input → Output và nhận đúng “Xin chào”. T060 đã thử thêm nhánh và trường JSON ở 1366×900 và 390×844. Cả hai kích thước đều cảnh báo và chặn bật khi đặt tên nhánh `none` hoặc `else`, cho bật lại khi sửa tên.
- T043 kiểm ngưỡng tự dừng trong ứng dụng với 49/49, 44/50, 45/50, 50/50 và 89/100 lượt hỏng. T057 kiểm thu hồi quyền trên bộ phát SSE, luồng thành viên đóng trong một giây và owner vẫn nhận sự kiện. T049 kiểm cách ly khoá và đổi URL webhook.
- Vitest qua 214 bài trong 22 tệp, TypeScript và Vite build thành công. ESLint còn một cảnh báo ở `RunTrace.tsx` về `useVirtualizer`. Ruff check qua trên phần sửa. `mypy armarius` còn 258 lỗi so với 262 tại b9e47d3, không thấy lỗi mới khi bỏ số dòng.
- Sau khi tách canvas, riêng JavaScript AutomationDetail từ 93,88 kB xuống 18,47 kB gzip. Khi mở canvas vẫn phải tải phần đó. Vite còn cảnh báo các tệp lớn hơn 500 kB.

## Daemon theo spec 002

- `go test -race ./...` và `go vet ./...` qua. Test HTTP giả lập kiểm hai lần 502 rồi 200 và dừng ngay khi 404.
- T213 dùng `TestLiveKimiSelectedModelAndThinking` trên Kimi 2.8.1. Daemon chọn `kimi-code/k3`, lấy ID theo `thought_level`, đặt `low` rồi nhận đúng `OK` sau 8,23 giây trong một lượt thật. Tiến trình dùng thư mục trống. Test mặc định bỏ qua, chỉ chạy khi đặt đủ ba biến `ARMARIUS_LIVE_KIMI_BINARY`, `ARMARIUS_LIVE_KIMI_MODEL`, `ARMARIUS_LIVE_KIMI_LEVEL`. Phiên nối lại và trường hợp đổi ID sau khi chọn model dùng peer giả.
- T217 dùng hai lượt Basic độc lập trên SQLite tạm. Khởi tạo lượt chạy qua dịch vụ nhận việc, dừng backend, gọi mã gửi của daemon Go rồi chờ 12 giây mới khởi động Uvicorn trên cùng cơ sở dữ liệu. Gián đoạn trước sự kiện cuối mất tổng cộng 16,42 giây. Gián đoạn sau sự kiện cuối và trước lời kết thúc mất 21,50 giây. Đọc lại cả hai lượt thấy `completed` và đúng lời đáp `restart-ok`. Dùng máy thử và sự kiện giả lập. Còn kiểm chứng với CLI và toàn bộ tiến trình daemon thật.

## Nghiệm thu còn lại

1. T031 cần PR thử nghiệm được phép đăng bình luận cho Q8–Q13. T047 cần người đọc làm lại Q1 và Q8 theo [hướng dẫn](../../docs/automation.md).
2. T060, T061, T041 và T050 cần kiểm canvas, API và các lượt automation thật với Claude và Kimi. Lượt Kimi trên đây chỉ kiểm giao thức của daemon.
3. T042, T044, T045, T055 và T046 cần kiểm vòng đời, máy rời workspace và xoá skill trên stack thật. T048 cần Q29 ở hai ngôn ngữ.
4. T051 chạy [Q1–Q32](quickstart.md) từ main sau merge. T052 cập nhật ghi chú và đồng bộ CodeGraph sau merge.
