# Contract: mặt người dùng của Automation

**Đặc tả**: US1–US5 · **Research**: R12, R13, R15

Mọi chữ qua i18n, mục `automation.*` trong `i18n/vi.ts` và `i18n/en.ts`, tiếng Việt đủ dấu (Hiến pháp VI). Prompt, khuôn và chữ
kết quả hiện nguyên văn (chữ của người, hay chữ agent trả).

## Điều hướng

- Mục **Automation** trong nhóm *Vận hành* (`lib/nav.ts`, cạnh Dự án và Hộp thư), cả `MobileNav` (`nav.short.automation`).
- Route `/w/:workspaceId/automation` (danh sách) và `/w/:workspaceId/automation/:id` (chi tiết); `?run=<id>` mở đúng lượt chạy;
  `?tab=runs|deliveries|settings|canvas`.

## Trang danh sách

- Nút **Tạo automation** → hộp chọn dạng *Basic* hay *Workflow*, kèm một dòng giải thích mỗi dạng. Chọn *Workflow* là tạo
  ngay (tên tạm *Workflow chưa đặt tên*) và mở thẳng tab Canvas; tên và cách kích hoạt đặt sau (người chủ, 2026-12-15).
- Bảng: tên, dạng, chế độ kích hoạt (lịch kèm lần chạy kế tiếp, hay webhook), trạng thái, lượt chạy gần nhất (trạng thái, giờ,
  đoạn đầu kết quả), người tạo, biểu tượng mức hiển thị.
- Trống: một câu nói automation làm gì, kèm hai ví dụ (tóm tắt tin mỗi sáng, review PR khi có webhook).
- Tự cập nhật theo `automation.changed`, không tải lại.

## Chi tiết: Basic

Tab **Cài đặt** (người quản sửa được, người xem chỉ đọc):
- Tên; **Chỗ chạy**: `RuntimePicker` + `RuntimeOptionFields` (model). Owner chọn máy của người khác thì có dòng cảnh báo như
  khi tạo agent (FR-026 của đặc tả 005).
- **Skill**: `SkillChips` (tách từ form tạo agent).
- Dải cảnh báo đầu tab khi `config_warnings` có mục, ví dụ *skill X đã bị xoá khỏi workspace*; lưu lại cấu hình thì dải tắt.
- **Prompt**: ô chữ nhiều dòng; dòng giải thích nói chữ này gửi nguyên văn cho agent, và hệ thống thêm dữ liệu kích hoạt bên
  dưới bằng tiếng Anh. Nút *Xem chữ gửi agent* hiện bản dựng mẫu (ngoại lệ hiện nguyên văn của Hiến pháp VII).
- **Kích hoạt**: chọn *Theo lịch* hay *Theo webhook* (phần dưới).
- **Mức hiển thị** (chỉ người tạo): *Chỉ mình tôi* / *Cả workspace xem được*.
- Nút **Chạy thử**: hộp có ô chữ đầu vào không bắt buộc.
- **Tạm dừng / Bật lại / Lưu trữ**.

Tab **Lượt chạy**: danh sách (nguồn, trạng thái, giờ, thời lượng). Mở một lượt:
- trạng thái, lý do dịch từ mã, dữ liệu kích hoạt (chữ, hay payload thu gọn được);
- **Kết quả**: chữ kết quả dạng markdown (`MarkdownText`), nút chép; **Tệp**: danh sách tải về;
- **Log**: `useRunTrace` + `VirtualLog` của `runs` ấy, chạy trực tiếp;
- nút **Huỷ** khi `queued` / `running`.

## Chi tiết: Workflow

Mọi tab của Workflow dùng **một thanh mảnh** thay cho phần đầu trang: nút quay lại, tên (sửa tại chỗ), trạng thái, các tab,
và nút của tab ở bên phải. Tab Canvas chiếm trọn chiều cao còn lại dưới thanh của app.

Tab **Canvas** (`@xyflow/react`):
- Bảng khối là một dock nổi dọc bên trái canvas, đúng mười loại, thêm mục *Ra dữ liệu có cấu trúc* tạo Agent ở chế độ JSON, chỉ biểu tượng (tên và một dòng mô tả hiện khi rê chuột);
  kéo vào canvas, hoặc bấm để thêm vào chỗ trống giữa khung nhìn.
- Bảng cấu hình là một ngăn nổi bên phải, chỉ mở khi chọn khối hay dây (trên điện thoại: ngăn dưới); bản đồ thu nhỏ ở góc dưới khi
  không có ngăn nào mở.
- Bấm một khối: bảng cấu hình bên phải. Khối Agent có cùng ô chỗ chạy, skill, model, prompt như Basic; prompt gợi ý các
  `{{biến}}` sẵn có từ dây.
- Nối dây: canvas chặn nối sai kiểu ngay lúc kéo.
- Thanh trên: **Lưu nháp** (luôn được), **Bật** (chạy kiểm); lỗi kiểm là một nút nổi trên canvas, mở ra danh sách; bấm một lỗi thì
  nhảy tới khối hay dây ấy và tô đỏ.
- Có bản đang bật mà nháp khác đi: nhãn *Nháp chưa bật*.
- Workflow chưa bật lần nào: trạng thái *tạm dừng* kèm lý do *chưa bật lần nào*, nút *Chạy thử* khoá, gợi ý bấm *Bật*.
- Khối Agent có cảnh báo `skill_removed` thì khối mang dấu cảnh báo.
- Xem một lượt chạy trên canvas: khối tô theo trạng thái (đang chạy, xong, hỏng, không chạy tới); bấm khối xem chữ vào, chữ
  ra, log của khối Agent. Khối trong Vòng lặp có ô chọn vòng.

Tab **Lượt chạy**, **Cài đặt** như Basic; thêm phần **API chạy**: công tắc; khi bật: địa chỉ gọi, khoá (che, nút chép, nút
đổi), ví dụ `curl` dùng `x-api-key` và `Accept: text/plain`.

## Kích hoạt

- **Theo lịch**: chọn nhanh *Mỗi ngày lúc…*, *Các ngày trong tuần lúc…* (chọn ngày), *Mỗi N phút*; hay mở *Cron* để gõ 5 trường.
  Ô múi giờ (mặc định `Asia/Ho_Chi_Minh`). Dưới ô: 5 lần chạy kế tiếp (gọi server, R4); cron sai thì báo ngay.
- **Theo webhook**: URL (token che, nút chép không cần hiện, nút hiện, nút *Đổi URL* có hỏi lại); cảnh báo URL là bí mật;
  **Signing secret** (công tắc, chép, đổi); **Lọc event**: các dòng *tên event* + *action*, kèm gợi ý GitHub `pull_request`
  với `opened, synchronize`.
- Tab **Lượt nhận** (chỉ chế độ webhook): danh sách, mở xem payload và header, nút **Phát lại**.

## Hộp thư

- Thư `automation_run_ended`: *"<tên automation>: lượt chạy <nguồn> đã <xong / hỏng / bị bỏ qua>"*, kèm lý do và số tệp; nút
  **Mở automation** tới `/w/:ws/automation/:id?run=:runId` (FR-076).
- Thư `automation_paused`: tên, lý do (`creator_left`, `failing_too_often`), nút mở automation.
- Trang Hộp thư xếp hai loại này vào nhóm **Automation**.

## Trang Máy

Mục **Automation đang chạy trên máy này** cho chủ máy: tên automation, người tạo (FR-011).

## Trạng thái trống, đang tải, lỗi

- Đang tải: khung xương như các trang khác.
- Mất quyền xem giữa chừng (`automation.access_revoked`): đưa về danh sách kèm một dòng báo.
- Lưu trữ: trang chỉ đọc, nhãn *Đã lưu trữ*, không có nút chạy.
