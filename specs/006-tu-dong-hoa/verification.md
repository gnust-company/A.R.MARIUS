# Kiểm thử Automation ngày 16/12/2026

Nhánh `codex/006-llm-blocks` bắt đầu tại `b9e47d3` sau khi rebase và merge [#331](https://github.com/gnust-company/A.R.MARIUS/pull/331) và [#332](https://github.com/gnust-company/A.R.MARIUS/pull/332). [Checklist](tasks.md) ghi riêng các bước đã đo và các bước cần chạy trên stack thật.

## Bằng chứng trước khi merge PR #333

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

## Phase 7

[PR #333](https://github.com/gnust-company/A.R.MARIUS/pull/333) đã vào main tại `a4d0640`. Đo trên nhánh
`codex/006-phase-7` từ commit này. Dùng Docker Compose với PostgreSQL 16, MinIO, backend và giao diện
nginx, Playwright trên Chromium, curl cho webhook và hai daemon dựng từ mã nguồn. MA của A và MB của B
là hai tiến trình với thư mục cấu hình riêng trên cùng máy Linux. Claude Code 2.1.346 chạy sáu lượt,
gồm một lượt bị huỷ khi gỡ B. Dùng workspace và dữ liệu tạm.

| Ca | Thao tác và kết quả |
|---|---|
| Q21 · T042 | Ba webhook tạo một lượt chạy và hai lượt chờ. Tạm dừng từ giao diện huỷ đúng hai lượt với mã `automation_paused`. Lượt đầu trả `OK`, chỉ lượt này có thư. Webhook tiếp theo trả 200 `ignored`, API trả 409, nút Chạy thử bị khoá. |
| Q22 · T043 | Dựng 50 lượt hỏng trong giờ qua trên PostgreSQL. Lượt thứ 51 thất bại do không đến khối Đầu ra. Automation chuyển sang `paused` với `failing_too_often`. Hộp thư người tạo nhận `automation_paused`. |
| Q23 · T042 | Lưu trữ từ giao diện. Automation biến khỏi danh sách chính, mục lưu trữ giữ ba lượt. Giao diện chỉ đọc và ẩn biểu mẫu chạy thử. URL webhook và khoá API cũ đều trả 404. |
| Q24 · T044 | Gỡ B khi Claude đang chạy trên MB. Lượt bị huỷ với `creator_left`. Trong lúc tạm dừng, webhook bị bỏ qua và API trả 409. A nhận lại trên giao diện, lịch sử và đồ thị còn nguyên, URL và khoá cũ trả 404. A chọn MA rồi bật lại thành công. |
| Q25 · T045 | Gỡ MB khỏi workspace. Tab Cài đặt yêu cầu chọn chỗ chạy khác. Lượt tiếp theo là `skipped runtime_gone`. Kiểm lại thông báo tiếng Việt và tiếng Anh sau khi bỏ tên chỗ chạy trống. |
| Q28 · T046 | Dừng backend Compose riêng lúc 09:08:37 UTC, chờ 300 giây rồi khởi động lại. Backend sẵn sàng lúc 09:13:43. Hai mốc 09:09 và 09:11 gộp thành một dòng `schedule_missed`, `missed_count=2`. Không có lượt chạy bù. Lượt 09:14 hoàn tất. Workflow chỉ có Đầu vào và Đầu ra. |
| Q30 · T055 | Xoá skill trong Skill Shop. Basic và Workflow hiện tên skill đã xoá trong Cài đặt, khối Agent có dấu cảnh báo. Bản nháp và bản đang bật đều bỏ skill. Workflow bật lại được. Cả hai chạy xong với Claude, lưu lại thì cảnh báo tắt. Lặp lại sau sửa với một skill thứ hai còn nguyên và kiểm cả hai ngôn ngữ. |

Các bài hồi quy bắt được hai chỗ lệch [hợp đồng](contracts/server-api.md) trước khi sửa.
Lượt bị huỷ vì lưu trữ dùng `archived`. Cảnh báo xoá skill dùng `params.name`.
Giao diện vẫn đọc được mã và cảnh báo cũ. Sau sửa, 50 bài backend liên quan và 215 bài Vitest qua.
Ruff check qua, ESLint có một cảnh báo ở RunTrace, build production trong Docker thành công.
Không chạy lại toàn bộ backend của PR #333 trong đợt này.

## Phase 8

[PR #334](https://github.com/gnust-company/A.R.MARIUS/pull/334) đã rebase và merge tại `925b520`.
Nhánh `codex/006-phase-8` dùng backend và daemon từ commit này, giao diện dựng lại sau khi sửa.
Stack Compose riêng trên localhost dùng PostgreSQL, MinIO, nginx, hai daemon Linux trên cùng máy
và hai cấu hình MA, MB. Playwright điều khiển Chromium. Dùng tổng cộng tám lượt Claude Code và
hai lượt Kimi trên MB, với dữ liệu giả lập. Không gửi yêu cầu tới GitHub từ các automation.

| Ca | Kết quả quan sát được |
|---|---|
| Q1 · T047 | Theo [hướng dẫn](../../docs/automation.md), B thấy một lựa chọn Claude trên MB, không có MA. Chọn một skill, nhập prompt về điện mặt trời, lịch `*/1 * * * *` theo `Asia/Ho_Chi_Minh`. [Năm mốc](evidence/phase8/Q1.png) cách nhau 60 giây. Playwright tạo Basic và chuyển sang webhook trong 2,3 giây trước mốc đầu. Đây là thời gian thao tác tự động. |
| Q8 · T047 | Chép URL từ giao diện, giới hạn prompt vào ba tin mẫu. Gửi 12 lần cùng JSON và `Idempotency-Key: k1`. Lần đầu trả `accepted` kèm mã lượt chạy sau 51 ms, 11 lần sau [trùng](evidence/phase8/Q8.png). Một lượt Claude hoàn tất. Chạy lại nguyên đoạn Bash trong tài liệu trên Workflow mới cũng được 1 và 11. |
| Q9, Q11, Q12 · một phần T031 | Dùng Workflow Đầu vào → Đầu ra, ký tệp mẫu bằng signing secret chép từ giao diện. `opened` trả `accepted`, `closed` trả `ignored event_filtered`. Phát lại tạo mã lượt nhận và lượt chạy mới, giữ payload. Sau khi đổi URL trên giao diện, URL cũ trả 404. |
| Q18 · T041 | Bật API và chép khoá từ giao diện. Chuỗi tiếng Việt có dấu và ký hiệu mặt trời từ curl khớp cả 55 byte với [kết quả cùng lượt](evidence/phase8/Q18.png). Chạy riêng các lệnh POST và GET trong tài liệu và ví dụ trên giao diện đều trả đúng đầu vào. |
| Q19 · T041 | Đặt `FLOW_WAIT_SECONDS=10` riêng cho backend thử. Kimi chạy bộ hẹn giờ 13 giây. POST trả 202 và mã lượt sau 10,09 giây. GET sau khi xong trả 200 cùng [TIMER-P8](evidence/phase8/Q19-output.png). GET với khoá cũ sau khi đổi và với khoá mới khi tắt API đều trả 404. |
| Q20, Q32 · T041, T061 | Đặt lại thời gian chờ thử thành 90 giây. Claude trả `{"title":"Solar panels","score":7,"tags":["solar"]}`, Trích dữ liệu lấy [7](evidence/phase8/Q32-output.png). Sửa prompt để cố tình bỏ title, gọi lại qua API. Khối Agent hỏng với `structured_output_invalid`, `field=title`, `detail=missing`. API trả 502 `block_failed`. Giao diện [nêu đúng trường](evidence/phase8/Q32-vi.png) ở cả hai ngôn ngữ. Đây là lỗi kiểm tra kết quả của khối, CLI vẫn trả lời được. |
| Q29 · T048 | Chuyển ngôn ngữ trong Tài khoản. Kiểm 37 trạng thái mỗi thứ tiếng, gồm danh sách, mục lưu trữ, biểu mẫu, lịch, webhook, lượt nhận, API, cấu hình 10 khối và chế độ JSON, [canvas](evidence/phase8/Q29-canvas.png), kết quả và log, Hộp thư, máy, skill, thư mục agent và Đài quan sát. Sau sửa, ba nút trên canvas hiện “Phóng to”, “Thu nhỏ”, “Xem toàn bộ đồ thị”. Không thấy khoá dịch lộ ra. |
| Q31 · T061 | Gửi bốn tiêu đề PR mẫu qua webhook. Claude trả lần lượt `bug`, `feature`, `docs` và [NONE](evidence/phase8/Q31-raw.png) cho “Bump version”. Lượt cuối chọn [else](evidence/phase8/Q31-vi.png). Mỗi lượt chỉ chạy một Mẫu chữ và Đầu ra tương ứng, sáu khối ở ba nhánh khác đều `not_reached`. Kiểm màu cửa ra, tên nhánh và log trong chi tiết khối. |
| T060 | Ở 1366×900 và 390×844, thêm, đổi tên, mô tả và xoá [nhánh](evidence/phase8/router-1366.png) và [trường JSON](evidence/phase8/structured-390.png). Thử tên dành riêng `none`, hướng dẫn, kiểu số và danh sách. Vitest kiểm gỡ dây sau đổi tên và đổi kiểu đầu ra. |
| T050 · R3 | Hai lượt Basic riêng, một Kimi ACP và một Claude Code. Mỗi log có hai sự kiện `assistant.message` cách nhau bởi một lần gọi công cụ. Tin đầu chứa `FIRST-P8`, tin cuối là `FINAL-P8`. Cả hai `output_text` và giao diện đều chỉ có `FINAL-P8`. Giữ nguyên hai adapter. |

Đợt này chạy 256 bài backend liên quan gồm hai bộ kiểm T049 và 217 bài Vitest trong 22 tệp.
Tất cả đều qua. Build TypeScript và Vite trong Docker qua. ESLint còn một cảnh báo cũ
ở `RunTrace.tsx`. Vite cảnh báo về các gói lớn hơn 500 kB. Kích thước gzip của
`AutomationDetail` là 18,49 kB, `WorkflowEditor` 13,11 kB và `WorkflowCanvas` 63,59 kB.

## Nghiệm thu còn lại

1. T031 cần hoàn tất Q8–Q13 trên cùng kịch bản GitHub, gồm chữ ký sai, giới hạn yêu cầu, hàng đợi đồng thời với lịch và một bình luận của agent trên PR thử được phép. Các lượt ở trên chỉ dùng payload giả lập.
2. T051 cần chạy lại trọn [Q1–Q32](quickstart.md) từ main sau khi mọi PR code đã merge. Các lần đo riêng lẻ ở trên chưa thay được lượt chạy cuối này.
3. T052 đã cập nhật ghi chú và chạy `codegraph sync` sau #334, `codegraph status` báo chỉ mục mới nhất. Giữ mở để lặp lại sau khi merge thay đổi Phase 8.
