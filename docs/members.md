# Thành viên

Một workspace dùng chung được cho nhiều người. Mỗi người có **một vai**. Mỗi agent và mỗi máy có
**một chủ**: người đã tạo agent, người đã nối máy. Vai quyết định bạn **quản lý** được gì trong workspace.
Chủ quyết định ai **dùng** được một agent, và agent ấy chạy trên máy của ai.

---

## Mời người

**Thành viên → Mời người.** Nhập email của người được mời và chọn vai: *Người quản lý* hoặc *Thành
viên*.

**Armarius không gửi email.** Tạo lời mời xong, bạn nhận một **link** để tự gửi cho người ấy qua
chat, email, hay bất cứ đường nào bạn quen. Vài điều về link ấy:

- Link **chỉ hiện một lần**, ngay lúc tạo. Server chỉ giữ dấu của link, không giữ chính link, nên
  không mở lại được. Mất link thì mời lại.
- Người nhận phải đăng ký hoặc đăng nhập bằng **đúng địa chỉ email** của lời mời. Armarius không xác minh
  email lúc đăng ký, nên có link thôi thì chưa đủ.
- Link **hết hạn sau 7 ngày**. Mời lại cùng một địa chỉ thì link cũ thôi dùng được và link mới thay
  vào.
- Lời mời đang chờ nằm ở cuối trang Thành viên, kèm ngày hết hạn và nút **Thu hồi**.

Không ai được mời thẳng vào vai *Chủ workspace*. Người ấy vào với vai khác trước, rồi một Chủ workspace
nâng vai cho họ.

Một tài khoản thuộc được nhiều workspace. Trang chọn workspace liệt kê mọi workspace bạn đang ở, cả
những cái người khác mời bạn vào.

---

## Ba vai

| Việc | Chủ workspace | Người quản lý | Thành viên |
| --- | :---: | :---: | :---: |
| Xem workspace, làm việc với dự án, đầu việc, Hộp thư | ✓ | ✓ | ✓ |
| Nối máy của mình, tạo agent trên máy của mình | ✓ | ✓ | ✓ |
| Đổi tên và cài đặt workspace | ✓ | ✓ | — |
| Mời *Người quản lý* hoặc *Thành viên*, đổi vai giữa hai vai ấy, gỡ họ | ✓ | ✓ | — |
| Nâng lên, hạ xuống hay gỡ *Chủ workspace* | ✓ | — | — |
| Xoá workspace | ✓ | — | — |
| Đặt agent lên máy của người khác | ✓ | — | — |
| Sửa cấu hình agent của người khác | ✓ | — | — |
| Nhận lại agent của người đã rời | ✓ | — | — |
| Gỡ máy của người khác khỏi workspace này | ✓ | — | — |
| Nhận mọi thư chờ duyệt của workspace | ✓ | — | — |

*Người quản lý* chỉ hơn *Thành viên* ở bốn dòng quản lý. Họ không thấy thêm thư nào và không dùng được
thêm agent nào.

Workspace **luôn còn ít nhất một Chủ workspace**. Chủ workspace cuối cùng không tự hạ vai, không rời, không bị gỡ
được. Muốn đi thì nâng một người khác lên trước.

Đổi vai có hiệu lực ngay. Người vừa bị hạ vai thấy các nút quản lý biến mất mà không phải tải lại
trang.

---

## Agent: chủ và ai được dùng

Người tạo agent là **chủ agent**. Ở tab *Cấu hình* của agent có khối **Ai được dùng agent này**, với
ba mức:

| Mức | Ai dùng được |
| --- | --- |
| **Chỉ mình tôi** | Chỉ chủ agent. Agent mới tạo bắt đầu ở mức này |
| **Cả workspace** | Mọi thành viên |
| **Vài người** | Chủ agent, cùng những người được chọn |

*Dùng* một agent là: giao đầu việc cho nó, nhắc tên nó, chat với nó, xếp nó vào đội hình dự án, đặt nó
làm Trưởng dự án.

Ba điều hay gây bất ngờ:

- **Chỉ chủ agent đổi được mức này.** Chủ workspace sửa được tên, chỉ dẫn, kỹ năng, model của mọi agent,
  nhưng không dùng được một agent chưa mở cho mình.
- **Vai không mở agent.** Một agent *Chỉ mình tôi* của người khác không hiện trong ô chọn của bạn, dù
  bạn là Chủ workspace. Trong danh bạ, nó hiện kèm nhãn *Chưa mở cho bạn*.
- **Agent làm việc bằng quyền của người duyệt dự án.** Khi Trưởng dự án tự giao việc hay mời một agent
  khác vào, nó chỉ dùng được những agent mà người duyệt của dự án dùng được.

Đổi mức thì ô chọn agent của mọi người tự cập nhật.

---

## Máy: thuộc người đã nối nó

Người nối máy là **chủ máy**. Agent đặt trên máy ấy chạy bằng **máy và tài khoản agent CLI của chủ
máy**, nên không ai khác tự đặt agent lên máy của bạn được. Có hai ngoại lệ là chính bạn và Chủ workspace.

Chủ workspace đặt agent lên máy của người khác thì ô chọn runtime ghi rõ *Máy của …*, kèm lời nhắc agent sẽ
chạy bằng tài khoản CLI của người ấy. Chủ máy vẫn thấy agent ấy trong danh sách agent trên máy mình.

Chủ workspace chỉ gỡ được máy của người khác **khỏi workspace này**; gỡ hẳn máy và đổi trần lượt chạy
là việc của chủ máy, vì một máy có thể phục vụ nhiều workspace. Máy cũng không tự vào workspace bạn
được mời vào: bạn tự thêm nó ở màn **Máy** của nơi ấy.

Chi tiết ở trang [Máy và daemon](machines-and-daemon.md#máy-thuộc-về-ai).

---

## Hộp thư nhiều người nhận

Mỗi lá thư tới **một nhóm người**, không chỉ một người:

- **người duyệt** của dự án;
- **chủ agent** liên quan: agent đang làm đầu việc ấy, hoặc Trưởng dự án đã gửi thư;
- mọi **Chủ workspace**.

Ai trong nhóm cũng trả lời được, và **trả lời một lần là xong cho cả nhóm**. Lá thư ghi ai đã trả lời.
Chi tiết ở trang [Hộp thư Patron](inbox.md#ai-nhận-một-lá-thư).

Mỗi dự án có đúng một **người duyệt**, mặc định là người tạo dự án. Người duyệt và Chủ workspace đổi được
người duyệt ở đầu trang dự án. Thư đang chờ của dự án tự đi theo người mới.

**Chat với Trưởng dự án** chỉ dành cho người duyệt dự án và chủ của agent Trưởng dự án. Chủ workspace không
tự động chat được; muốn thì nhận vai người duyệt. Hai người cùng chat thì dùng chung một khung, mỗi tin ghi
tên người nói, và Trưởng dự án biết ai đang nói với nó.

---

## Gỡ người, rời workspace

**Thành viên → nút gỡ ở dòng của người ấy.** Hoặc chính họ bấm **Rời workspace** ở cuối trang.
Muốn quay lại thì cần một lời mời mới.

Người bị gỡ mất quyền vào workspace **ngay lập tức**. Nếu họ đang mở app, họ được đưa về danh sách
workspace kèm một dòng báo. Những gì họ đã làm **vẫn giữ nguyên và vẫn ghi tên họ**: bình luận, đầu
việc, quyết định, chữ ký.

Những gì họ mang vào thì đi theo họ:

| Thứ | Sau khi họ đi |
| --- | --- |
| **Máy của họ** | Rời workspace này. Agent của người khác đặt trên máy ấy ở đây thành *chưa có chỗ làm*. Máy không bị gỡ hẳn: vẫn giữ token và vẫn phục vụ các workspace khác của họ |
| **Agent của họ** | **Tạm ngừng**: ngoại tuyến, không nhận việc mới, không hiện trong ô chọn. Lượt chạy đang chạy bị dừng có ghi lý do |
| **Đầu việc agent ấy đang giữ** | Đi đúng đường của đầu việc có agent mất liên lạc: chuyển sang *bị chặn*, rồi thang leo báo Trưởng dự án |
| **Livia** | Không tạm ngừng. Chuyển sang một Chủ workspace còn lại |
| **Dự án họ là người duyệt** | Chuyển sang một Chủ workspace còn lại |
| **Thư đang chờ** | Tính lại nhóm nhận. Không lá thư nào bị xoá |
| **Lượt chat họ đang chờ** | Được giải phóng, người khác nhắn tiếp được |

### Nhận lại agent

Agent tạm ngừng vẫn còn nguyên chỉ dẫn, kỹ năng, mức truy cập và lịch sử. Trang của nó có dải báo
*Chủ của agent đã rời workspace…* và, với Chủ workspace, nút **Nhận lại agent này**. Bấm thì:

- bạn thành chủ agent;
- agent hết tạm ngừng và nhận việc lại được;
- mức truy cập giữ nguyên.

Agent nhận lại vẫn ở đúng chỗ làm cũ. Thường thì chỗ ấy là máy của chủ cũ, và máy ấy đã rời workspace
cùng họ, nên agent hiện *chưa có chỗ làm*. Hôm nay chỉ Livia mới chọn lại được runtime; một agent khác
mất máy thì chưa gắn sang máy khác được.

---

## Đọc thêm

- [Agent](agents.md): tạo agent, trạng thái của agent
- [Máy và daemon](machines-and-daemon.md): nối máy, runtime
- [Hộp thư Patron](inbox.md): các loại thư và cách trả lời
