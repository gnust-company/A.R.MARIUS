# Contract: các khối của Workflow

**Đặc tả**: FR-030 – FR-037 · **Research**: R9

Đúng chín loại khối, không hơn. Không khối nào gọi mạng, đọc ghi tệp, truy vấn cơ sở dữ liệu hay chạy mã người dùng viết.
Mọi thứ chạm ra ngoài đi qua skill của khối Agent.

## Kiểu cửa

| Kiểu | Giá trị | Đổi ngầm sang |
|---|---|---|
| `text` | một chuỗi | — |
| `list` | mảng chuỗi | `text` (nối bằng `\n`) |
| `json` | giá trị JSON bất kỳ | `text` (in JSON gọn) |

Không có đổi ngầm `text → list` hay `text → json`: phải qua khối Trích dữ liệu. Nối hai cửa không đổi được sang nhau thì
canvas chặn (`isValidConnection`) và server báo lỗi `edge_type_mismatch`.

Một cửa vào nhận **đúng một** dây. Một cửa ra nối được nhiều dây.

## Danh mục

| `type` | Cửa vào | Cửa ra | Cấu hình | Hành vi |
|---|---|---|---|---|
| `input` | — | `text: text`, `payload: json`, `time: text` | — | `text` = chữ chạy tay hay `input_value` của API chạy, rỗng nếu không có; `payload` = thân webhook, `null` nếu không có; `time` = giờ kích hoạt ISO 8601 theo múi giờ của automation |
| `agent` | các biến khai trong prompt, kiểu `text` | `result: text` | `place_id`, `skill_ids[]`, `options{}`, `prompt` | dựng prompt theo R8 (thay `{{biến}}`), gửi một `runs`, chờ xong; `result` = tin `assistant.message` cuối (R3). Không nộp tệp (FR-016) |
| `template` | các biến khai trong khuôn, kiểu `text` | `text: text` | `template` | thay `{{biến}}` bằng chữ; biến thiếu dây là lỗi kiểm `unbound_variable` |
| `condition` | `value: text` | `true: text`, `false: text` | `operator` ∈ `equals`, `contains`, `starts_with`, `matches_regex`, `is_empty`; `operand`; `case_sensitive` | chuyển `value` nguyên vẹn sang đúng một cửa ra; nhánh kia ghi `not_reached` |
| `extract` | `value: json` hoặc `text` | `result: text` / `list` / `json` (theo chế độ) | `mode` ∈ `json_path`, `regex`, `split`; `path` / `pattern` / `separator` | `json_path` (`a.b[0].c`) ra `json`; `regex` ra nhóm 1 (hay cả chỗ khớp) dạng `text`; `split` ra `list`, bỏ phần tử rỗng. Không tìm thấy thì ra rỗng, không hỏng |
| `loop` | `list: list`, `collect: text` | `item: text`, `done: list` | — | với từng phần tử (tối đa 50, R9): đưa ra `item`, chạy các khối thân, nhận chữ ở `collect`; hết thì `done` = danh sách các chữ đã nhận |
| `join` | `values: list` hoặc nhiều cửa `text` | `text: text` | `separator` (mặc định `\n\n`) | nối theo thứ tự |
| `datetime` | — | `text: text` | `format` ∈ `iso`, `date`, `datetime`, `weekday` | giờ hiện tại theo múi giờ của automation |
| `output` | `text: text` | — | — | chữ kết quả của lượt chạy; hiện trên giao diện, trả qua API chạy |

## Luật kiểm khi bật (FR-036)

Mỗi lỗi có `code`, `block` và (nếu có) `edge`; giao diện dựng câu qua i18n từ mã. `edge` là vị trí của dây trong mảng
`edges` của đồ thị.

| Mã | Điều kiện |
|---|---|
| `input_missing` / `input_duplicated` | không có hay có hơn một khối `input` |
| `output_missing` | không có khối `output` nào |
| `port_unbound` | cửa vào bắt buộc chưa nối |
| `edge_type_mismatch` | nối hai kiểu không đổi được |
| `cycle_outside_loop` | có vòng mà không đi qua cặp `item → … → collect` của một khối `loop` |
| `loop_body_escapes` | khối thân Vòng lặp nối ra ngoài thân, trừ qua `collect` |
| `unbound_variable` | `{{biến}}` trong prompt hay khuôn không có dây |
| `place_unusable` | chỗ đặt của khối Agent không dùng được với người bật (FR-011) |
| `skill_not_in_workspace` | skill không thuộc workspace |
| `invalid_regex` | biểu thức không dịch được |
| `schema_invalid` | không đọc được hình dạng đồ thị (thiếu `schema: 1`, `blocks`, `edges`, dây thiếu đầu) |
| `block_invalid` | khoá khối sai khuôn hay trùng, loại khối lạ, cấu hình sai; `params.field` nêu mục sai |
| `unknown_port` | dây nối tới khối hay cửa không có |
| `port_overbound` | một cửa vào có hơn một dây |
| `loop_nested` | một khối Vòng lặp nằm trong thân một Vòng lặp khác (mỗi kết quả khối chỉ có một số `iteration`) |

Năm mã cuối thêm khi làm T032 (2026-12-14): bảng gốc chưa nói gì về đồ thị đọc không được, dây tới cửa lạ, hai dây vào
một cửa, hay Vòng lặp lồng nhau.
| `too_many_blocks` | hơn 40 khối |

## Chi tiết hành vi chốt khi làm T033 (2026-12-14)

- `separator` của Trích dữ liệu (tách) và Gộp: hai ký tự `\n` và `\t` gõ trong ô nghĩa là xuống dòng và tab. Mặc định
  tách theo dòng, gộp bằng một dòng trống. Phần tử sau khi tách được cắt khoảng trắng hai đầu rồi bỏ phần tử rỗng.
- Gộp có `inputs` = 0 (mặc định, một cửa `values: list`) hoặc 2–10 (các cửa `t1`…`tN`, kiểu `text`).
- Đổi `json → text`: một chuỗi JSON giữ nguyên chuỗi, không thêm ngoặc kép; giá trị khác in JSON gọn.
- `case_sensitive` của Rẽ nhánh mặc định là `false`.
- `datetime` khuôn `weekday` ra tên thứ tiếng Anh (`Monday`): chữ này thường đi vào prompt, mà chữ gửi agent là tiếng Anh.
- Khối nhận một giá trị *không có* (nhánh không chọn, khối không chạy tới) thì cũng *không chạy tới*. Trong thân Vòng
  lặp, vòng nào không đưa được giá trị về `collect` thì không góp phần tử vào `done`: Rẽ nhánh trong thân thành bộ lọc.

## Luật khi chạy

- Tuần tự theo thứ tự tô-pô; khối không nằm trên nhánh được chọn ghi `not_reached` (FR-035).
- Một khối hỏng → lượt chạy hỏng, mã của khối, dừng ngay.
- Không khối `output` nào được chạy tới → lượt chạy hỏng, mã `no_output_reached`.
- Nhiều khối `output` cùng được chạy tới: lấy khối chạy tới **cuối cùng** theo thứ tự chạy.
- Regex chạy với `timeout = 1s` và chữ vào ≤1 MiB; quá → khối hỏng, mã `regex_timeout` / `input_too_large`.
