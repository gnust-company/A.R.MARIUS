# Quickstart: kiểm chứng Automation

**Đặc tả**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md) · **Contracts**: [server-api.md](contracts/server-api.md),
[workflow-blocks.md](contracts/workflow-blocks.md), [user-surface.md](contracts/user-surface.md)

Mọi kịch bản chạy trên **service thật**:
- stack dựng từ nhánh đang kiểm bằng `docker compose` (UI `:3000`, API `:8080`);
- Playwright lái giao diện;
- daemon thật với `claude` (không chạy `gemini`, `codex`).

Tài khoản thử lấy từ `backend/tests/support/people.py`, không nhắc mật khẩu trong báo cáo:
- **A**: owner, có máy MA;
- **B**: member, có máy MB;
- **C**: member, không có máy;
- **X**: không thuộc workspace.

Webhook gửi bằng `curl` từ máy dev; ví dụ GitHub dùng payload mẫu `pull_request` lưu trong `backend/tests/support/github/`, ký
bằng signing secret chép từ giao diện.

| # | Kịch bản | Kết quả phải thấy | Đặc tả |
|---|---|---|---|
| Q1 | B tạo automation Basic: chỗ chạy trên MB, một skill, prompt *"Tóm tắt 3 tin mới nhất về điện mặt trời"*, lịch `*/1 * * * *` | ô chỗ chạy của B không có MA; trang xem trước 5 lần chạy mỗi phút; tạo xong trong dưới 5 phút | US1, SC-001 |
| Q2 | Chờ 2 phút; B bấm *Chạy thử* với chữ *"chỉ tin tiếng Việt"* | 3 lượt chạy (2 lịch, 1 chạy tay), đúng nguồn; log chạy trực tiếp không tải lại trang; chữ kết quả hiện dạng markdown; B nhận 3 thư Hộp thư, bấm thư mở đúng lượt chạy | US1, FR-070–FR-076, SC-009 |
| Q3 | Đo giờ bắt đầu so với giờ lịch qua 10 lượt | mọi lượt bắt đầu trong vòng 1 phút | SC-002 |
| Q4 | Tắt daemon MB, chờ tới giờ lịch | lượt chạy *bỏ qua*, lý do *runtime offline*, có thư; bật daemon lại, lượt kế chạy bình thường | FR-037, US1 kịch bản 4 |
| Q5 | Prompt bảo agent làm tệp `bao-cao.md` và một ảnh rồi nộp | chi tiết lượt chạy có hai tệp, tải được, đúng nội dung; thư nêu *2 tệp* | FR-015 |
| Q6 | C mở trang Automation khi automation của B ở *chỉ mình tôi*; rồi B đổi sang *cả workspace xem được*; rồi đổi lại trong lúc C đang mở chi tiết | lần một: C không thấy, gọi API chi tiết → 404; lần hai: C xem được lịch sử, log, kết quả, tệp, không có nút sửa hay chạy, API sửa → 403; lần ba: trang của C tự về danh sách | FR-060, FR-060a, SC-008 |
| Q7 | A (owner) tạo một automation của A, đặt chỗ chạy trên MB; C thử API đặt chỗ chạy một automation của C lên MB | A làm được và thấy cảnh báo automation chạy bằng máy và tài khoản CLI của B; B thấy automation ấy trong mục *Automation đang chạy trên máy này* của MB; C nhận *chỗ đặt không dùng được* | FR-011, SC-008 |
| Q8 | Đổi sang chế độ webhook, chép URL; gửi JSON có `Idempotency-Key: k1` hai lần, rồi 10 lần | lần đầu `accepted` kèm mã lượt chạy, phản hồi dưới 2 giây; các lần sau `duplicate`; đúng 1 lượt chạy | US2, SC-003, SC-004 |
| Q9 | Bật signing secret, dán vào cấu hình gửi; gửi payload `pull_request` action `opened` đúng chữ ký, rồi sai chữ ký, rồi action `closed` với bộ lọc `pull_request: opened, synchronize` | `accepted`; `401 rejected` không lượt chạy; `ignored` lý do lọc; ba lượt nhận ghi đủ trong tab Lượt nhận | FR-053–FR-056 |
| Q10 | Gửi thân 300 KiB, thân `"abc"`, 70 yêu cầu trong một phút; gửi vào một token bịa | 413; 400; 429 kèm `Retry-After`; 404 | FR-051 |
| Q11 | Bấm *Đổi URL*, gửi vào URL cũ ngay sau đó | 404 | SC-005 |
| Q12 | Phát lại một lượt nhận đã xong | lượt nhận mới, lượt chạy mới, cùng payload; bản ghi cũ không đổi | FR-056 |
| Q13 | Gửi 3 webhook liên tiếp khi lượt đầu đang chạy; đồng thời tới giờ lịch (automation lịch khác dùng cùng máy) | 3 lượt chạy lần lượt, không chen; lượt lịch gặp lượt trước chưa xong thì *bỏ qua* với lý do | FR-052, Edge Cases |
| Q14 | A tạo Workflow *Đầu vào → Trích dữ liệu (tách theo dòng) → Vòng lặp(Agent tóm tắt) → Gộp → Đầu ra*; thử bật khi thiếu Đầu ra, khi nối `text` vào cửa `list` của Vòng lặp, khi có vòng không qua Vòng lặp | vừa tạo thì ở *tạm dừng*, lý do *chưa bật lần nào*, Chạy thử khoá; mỗi lần bật bị chặn, lỗi chỉ đúng khối hay dây; nháp vẫn lưu; canvas không cho kéo dây sai kiểu | US3, FR-030–FR-036, SC-006 |
| Q15 | Sửa cho hợp lệ, bật, chạy thử với 3 dòng | kết quả 3 phần; canvas tô từng khối theo trạng thái trực tiếp; khối Agent có 3 vòng, mỗi vòng xem được log | US3, FR-071, FR-072 |
| Q16 | Workflow có Rẽ nhánh `contains "khẩn"`; chạy với chữ có và không có từ ấy | chỉ một nhánh chạy, nhánh kia *không chạy tới* | FR-035 |
| Q17 | Workflow có hai khối Agent trên MA và MB; tắt daemon MB rồi chạy | lượt chạy *bỏ qua*, lý do nêu khối trên MB; không khối nào chạy | FR-037 |
| Q18 | Bật API chạy, `curl -H 'x-api-key: …' -H 'Accept: text/plain' -d '{"input_value":"…"}'` | thân trả về giống từng ký tự với chữ kết quả trên giao diện của cùng lượt chạy | US4, SC-007 |
| Q19 | Gọi API với workflow chạy lâu hơn thời gian chờ (đặt tạm trần chờ 10 giây bằng cấu hình thử), rồi `GET …/runs/{id}` sau khi xong; gọi với khoá cũ sau khi đổi; gọi khi API tắt | `202` kèm mã lượt chạy, rồi chữ kết quả; `404`; `404` | FR-043–FR-045, SC-005 |
| Q20 | Workflow có khối Agent hỏng (prompt bảo agent thoát lỗi) gọi qua API | `502`, mã lý do; không trả chữ rỗng với 200 | FR-045 |
| Q21 | Tạm dừng automation webhook, gửi webhook, bấm Chạy thử, gọi API; lặp lại khi automation có một lượt đang chạy và hai lượt xếp hàng | `ignored`; nút Chạy thử khoá; API `409`; hai lượt xếp hàng *huỷ* lý do *automation tạm dừng*, lượt đang chạy xong, không thư nào cho hai lượt huỷ | US5, FR-005a |
| Q22 | Dựng 50 lượt hỏng trong 7 ngày bằng dữ liệu thử (sửa `finished_at` trên server), cho lượt thứ 51 hỏng | automation tự tạm dừng, lý do *hỏng liên tục*, người tạo nhận thư | FR-065 |
| Q23 | Lưu trữ automation | biến khỏi danh sách chính, có trong mục lưu trữ cùng lịch sử; URL webhook và khoá API → 404 ngay | FR-064 |
| Q24 | A gỡ B khỏi workspace khi automation của B đang chạy | lượt chạy *huỷ*; automation *tạm dừng*, lý do *người tạo đã rời*; A *nhận lại*: cấu hình và lịch sử còn, URL webhook đã đổi, A bật lại được | FR-062 |
| Q25 | Gỡ máy MB khỏi workspace | automation dùng MB hiện cảnh báo chọn chỗ chạy khác; lượt sau *bỏ qua*, lý do *runtime không còn* | FR-063 |
| Q26 | Tài khoản X gọi mọi cửa automation, lượt chạy, lượt nhận, tệp, log bằng id thật | 100% trả 401 hoặc 404 (bài quét mọi cửa của đặc tả 005 tự phủ các cửa mới) | FR-061, Hiến pháp I |
| Q27 | Đếm agent của workspace, tạo một automation Basic, đổi runtime của nó, đếm lại; mở thư mục agent, Đài quan sát | số agent không đổi; không chỗ nào có gì mới; đổi runtime không vấp luật chỗ làm của agent | FR-010, FR-011 |
| Q28 | Tắt server 5 phút qua hai giờ lịch, bật lại | một dòng *đã lỡ* với số lần lỡ = 2, không chạy bù; lịch kế tiếp chạy đúng giờ | FR-041 |
| Q29 | Chuyển giao diện sang tiếng Anh rồi tiếng Việt, đi qua mọi màn trên | không chuỗi nào lộ khoá i18n hay tiếng Việt không dấu | FR-080, Hiến pháp VI |
| Q30 | Xoá trong Skill Shop một skill mà một automation Basic và một khối Agent của Workflow đang dùng, rồi chạy thử cả hai | cả hai mất skill ấy, tab Cài đặt và khối Agent hiện cảnh báo nêu tên skill; hai lượt chạy vẫn chạy với các skill còn lại; Workflow bật lại được; lưu lại cấu hình thì cảnh báo tắt | Edge Cases |
| Q31 | Workflow webhook: Đầu vào → Trích dữ liệu (`pull_request.title`) → Rẽ nhánh bằng LLM với ba nhánh `bug`, `feature`, `docs` → mỗi nhánh một Mẫu chữ → Đầu ra. Gửi ba payload PR mẫu (sửa lỗi, tính năng mới, sửa README) và một payload không liên quan ("Bump version") | ba lượt đầu đi đúng nhánh, các nhánh khác *không chạy tới*; lượt thứ tư đi `else`; chi tiết khối cho thấy nhánh đã chọn và log có câu trả lời gốc | FR-038 |
| Q32 | Khối Agent ở chế độ Ra dữ liệu có cấu trúc với `title` (chữ, bắt buộc), `score` (số), `tags` (danh sách chữ) → Trích dữ liệu `score` → Đầu ra; chạy thử với một đoạn tin. Rồi sửa prompt để agent bỏ `title` và chạy lại | lượt đầu: Đầu ra là số `score`, kết quả khối Agent là JSON đúng ba trường; lượt sau: khối Agent hỏng, lý do nêu `title` thiếu | FR-039 |

Bằng chứng mỗi kịch bản: ảnh chụp Playwright, phản hồi API liên quan, dòng log nếu có. Lưu trong PR.
