# Tự động hoá trong A.R.MARIUS

Dùng **Basic** cho một lời nhắc trên một máy. Dùng **Workflow** khi cần nối nhiều bước, chọn nhánh, chạy trên nhiều máy hoặc trả kết quả qua API. Cả hai nằm trong **Automation** của workspace. Mỗi lượt dùng tài khoản CLI của chủ máy đã chọn.

## Thử một bản tin theo lịch

1. Mở [Máy và daemon](machines-and-daemon.md) và kiểm tra máy của bạn đang nhận việc. Chọn workspace có máy đó.
2. Vào **Automation**, tạo **Basic**, đặt tên *Tin điện mặt trời*. Chọn chỗ chạy và một skill đọc tin đã cài. Thành viên chọn máy của mình. Chủ workspace có thể chọn máy của thành viên khác.
3. Ghi prompt *Tóm tắt 3 tin mới nhất về điện mặt trời bằng tiếng Việt. Ghi ngày và nguồn cho từng tin.*
4. Chọn **Theo lịch**, **Lịch riêng (cron)**, nhập `*/1 * * * *`, chọn `Asia/Ho_Chi_Minh`. Kiểm tra **5 lần chạy kế tiếp** cách nhau một phút rồi bấm **Tạo automation**. Lịch bắt đầu ngay khi tạo và mỗi lượt có thể tiêu hạn mức CLI. Nếu chỉ muốn thử webhook, chuyển sang **Theo webhook** trước mốc đầu tiên.
5. Mở **Lượt chạy** để xem kết quả, log và các tệp agent đã nộp. Dùng **Chạy thử** với đầu vào *Chỉ lấy tin trong nước* để kiểm tra ngay.
6. Sau khi thử, đổi lịch sang `0 8 * * 1-5` để chỉ chạy lúc 8 giờ sáng từ thứ Hai đến thứ Sáu, hoặc tạm dừng để tránh tốn lượt CLI.

Cron có năm trường theo thứ tự phút, giờ, ngày trong tháng, tháng và thứ. Nếu tới giờ mà lượt trước vẫn chạy, hệ thống bỏ qua lượt theo lịch đó. Khi máy chủ hoạt động trở lại, lịch đã lỡ được ghi vào lịch sử.

## Nhận webhook

Trong **Cài đặt**, chọn **Theo webhook**, bấm **Lưu thay đổi** rồi bấm **Chép** cạnh **URL webhook**. Để thử lần đầu, dùng một automation chỉ đọc, chưa bật chữ ký và chưa đặt bộ lọc. Trong Bash, chạy đoạn sau và dán URL khi được hỏi. Lệnh gửi hai lần rồi gửi thêm mười lần để mô phỏng một hệ thống tự thử lại. URL không hiện trong lịch sử lệnh hay danh sách tiến trình.

```bash
read -rs -p 'URL webhook > ' HOOK_URL
printf '\n'
for attempt in {1..12}; do
  printf 'url = "%s"\n' "$HOOK_URL" | curl -sS -K - \
    -H 'Content-Type: application/json' \
    -H 'Idempotency-Key: k1' \
    -d '{"topic":"Tin điện mặt trời"}' -w '\n'
done
unset HOOK_URL
```

Lần đầu trả `accepted` kèm `run_id` nếu máy sẵn sàng. 11 lần sau trả `duplicate`. Kiểm tra **Lượt nhận** và **Lượt chạy** để xác nhận chỉ có một lượt chạy. Dùng mã mới cho sự kiện mới. Nút phát lại tạo một lượt nhận mới từ dữ liệu cũ và có thể lặp lại tác động của công việc.

### Kết nối GitHub

1. Bật **Signing secret** rồi chép giá trị. Lúc này lệnh thử không ký ở trên sẽ bị từ chối.
2. Trong **Lọc event**, nhập `pull_request` và các action `opened, synchronize`. Lưu lại.
3. Trong kho thử có quyền quản trị, mở phần cấu hình webhook và thêm webhook. Dán URL vào **Payload URL**, chọn `application/json`, dán signing secret vào **Secret**.
4. Chọn sự kiện pull request. Lưu và kiểm tra **Lượt nhận**. Một PR mới hoặc commit mới vào PR khớp bộ lọc. Sự kiện đóng PR được ghi là `ignored`. Chữ ký sai trả 401.
5. Nếu thay URL hay signing secret, cập nhật cả phía gửi. Giữ thân JSON trong giới hạn 256 KiB.

## Dựng Workflow

Tạo **Workflow**, mở **Canvas**. Dùng chuột kéo hoặc bấm biểu tượng để thêm khối. Thử nối cổng `text` của **Đầu vào** thẳng sang **Đầu ra**. Lưu nháp rồi **Bật**. Chạy thử với một dòng chữ và kiểm tra đầu ra giống hệt. Nháp chỉ được dùng cho lượt chạy mới sau khi bật thành công.

| Khối | Cách dùng |
| --- | --- |
| Đầu vào | Lấy chữ, payload JSON hoặc thời điểm kích hoạt. |
| Agent | Chọn máy, model, skill và prompt. Dùng `{{title}}` để mở cổng nhận tiêu đề. |
| Mẫu chữ | Thay biến bằng dữ liệu trên dây, chẳng hạn `Tin mới — {{title}}`. |
| Rẽ nhánh | So sánh giá trị với điều kiện để chọn nhánh đúng hoặc sai. |
| Rẽ nhánh bằng LLM | Đặt 2–8 tên kèm mô tả. Hai tên `none` và `else` dành cho nhánh Khác. Agent không dùng skill, chuyển nguyên văn đầu vào sang nhánh phù hợp hoặc `else`. |
| Trích dữ liệu | Lấy một trường JSON như `pull_request.title`, khớp regex hoặc tách dòng. |
| Vòng lặp | Xử lý lần lượt tối đa 50 phần tử. Nối kết quả về `collect`. |
| Gộp | Nối các chuỗi với dấu phân cách đã chọn. |
| Ngày giờ | Định dạng thời gian theo múi giờ của automation. |
| Đầu ra | Trả văn bản trên màn hình và qua API. |

**Ra dữ liệu có cấu trúc** tạo một khối Agent ở chế độ JSON. Khai từ 1 đến 20 trường kiểu chữ, số hoặc đúng/sai. Với danh sách, mọi phần tử phải đúng kiểu. Ví dụ, khai `title` là chữ bắt buộc, `score` là số và `tags` là danh sách chữ. Nối `result` sang **Trích dữ liệu** với đường dẫn `score`. Trường thừa bị bỏ, trường tuỳ chọn thiếu nhận `null`. Thiếu trường bắt buộc hoặc sai kiểu làm khối hỏng. Mở khối trong bản đồ lượt chạy để xem log gốc.

Tên trường và tên nhánh dài tối đa 32 ký tự, bắt đầu bằng chữ thường a–z, sau đó có thể dùng thêm chữ số và dấu gạch dưới. Mỗi tên chỉ dùng một lần trong cùng khối. Tránh dùng `else` và `none` cho nhánh. Kiểm tra lại dây nối sau khi đổi tên hoặc xoá cổng.

## Gọi Workflow từ ứng dụng khác

Trong **Cài đặt**, bật **API chạy Workflow**. Chép địa chỉ gọi vào `FLOW_URL` và khoá riêng vào `FLOW_KEY`. Dùng kho bí mật của môi trường chạy để cấp biến. Giới hạn đầu vào là 64 KiB và giới hạn gọi là 60 lần mỗi phút cho một Workflow trên mỗi tiến trình máy chủ.

```bash
printf 'x-api-key: %s\n' "$FLOW_KEY" | curl -sS -i "$FLOW_URL" -H @- \
  -H 'Accept: text/plain' \
  -H 'Content-Type: application/json' \
  -d '{"input_value":"Xin chào"}'
```

- **200** trả văn bản. Bỏ header `Accept` để nhận JSON có mã lượt chạy, trạng thái và kết quả.
- **202** trả mã lượt chạy khi hết thời gian chờ, mặc định 300 giây. Với `text/plain`, toàn bộ thân phản hồi là mã lượt chạy. Với JSON, lấy trường `run_id`. Gán mã này cho `RUN_ID` và đọc kết quả bằng lệnh dưới. Gửi lại POST sẽ tạo thêm lượt.
- **404** khi API tắt, khoá không khớp, automation đã lưu trữ hoặc không phải Workflow. **409** khi tạm dừng. **429** khi quá giới hạn, xem `Retry-After`.
- **502** khi lượt chạy hỏng, bị bỏ qua hoặc bị huỷ. Kiểm tra mã lý do và log của khối tương ứng.

```bash
printf 'x-api-key: %s\n' "$FLOW_KEY" | curl -sS -H @- "${FLOW_URL%/run}/runs/$RUN_ID"
```

## Quyền, Hộp thư và rủi ro

Người tạo và chủ workspace quản lý automation. Chỉ người tạo đổi được mức hiển thị. **Cả workspace xem được** chia sẻ cấu hình và kết quả, bao gồm log. **Chỉ mình tôi** vẫn cho phép chủ workspace quản lý. Khi thu hồi chia sẻ, luồng log đang mở của người mất quyền sẽ đóng. Dữ liệu họ đã đọc hoặc sao chép trước đó vẫn có thể còn trên máy họ.

Người tạo nhận thư khi lượt chạy hoàn tất, hỏng hoặc bị bỏ qua. Tạm dừng huỷ các lượt đang chờ và để lượt đang chạy hoàn tất. Lưu trữ huỷ cả lượt đang chạy, giữ lịch sử và ngừng nhận yêu cầu mới. Khi người tạo rời workspace, chủ workspace có thể **Nhận lại**, kiểm tra máy, cấp lại URL và khoá cho bên gọi rồi bật lại. Nếu ít nhất 50 lượt hoàn tất hoặc hỏng trong 7 ngày và tỷ lệ hỏng từ 90%, hệ thống tự tạm dừng và gửi thư.

Payload webhook do người ngoài viết. Hạn chế skill có quyền ghi ra ngoài, nhất là khi prompt chứa nội dung PR. Bật chữ ký và lọc sự kiện. Một chữ ký hợp lệ vẫn có thể đi cùng nội dung yêu cầu agent làm việc ngoài dự kiến.

Khi triển khai thật, đặt `AUTOMATION_SECRET` riêng và ổn định cho máy chủ. Thay giá trị này ảnh hưởng toàn bộ URL webhook, khoá API và signing secret dẫn xuất. Lập kế hoạch đổi lại từng giá trị và cập nhật các hệ thống gửi. Tránh ghi URL đầy đủ, header khoá và nội dung riêng tư vào log hoặc ảnh chụp hỗ trợ.
