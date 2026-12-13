<!--
Sync Impact Report
- Phiên bản: 2.2.0 → 2.2.1
- Loại bump: PATCH — sửa chữ trong đoạn Automation của **Định vị sản phẩm**: bỏ cụm *"do một agent ảo"*.
  Automation không phải agent và không có khái niệm agent ảo (người chủ, 2026-12-13, khi duyệt PR #325);
  dạng Basic chạy một prompt trên runtime người dùng chọn. Nghĩa của đoạn không đổi.
- Phần thêm: không có. Phần bớt: không có. TODO: không có.
- Template phụ thuộc: không phải sửa.
-->

<!--
Sync Impact Report
- Phiên bản: 2.1.0 → 2.2.0
- Loại bump: MINOR — mở rộng phần **Định vị sản phẩm** bằng một đoạn về Automation. Không nguyên
  tắc nào bị thêm, bỏ hay định nghĩa lại.
- Phần sửa: **Định vị sản phẩm** — thêm đoạn *Ngoài dự án, một workspace có Automation…*.
- Lý do: đặc tả 006 (2026-12-12) thêm việc nhỏ lặp lại theo lịch hay theo webhook, do một agent ảo
  hay một workflow làm, nằm ngoài mọi dự án. Câu *"chỉ có Dự án, các agent được thêm vào dự án"*
  đọc theo nghĩa hẹp sẽ chặn tính năng ấy. Đoạn mới nói rõ đây là ngoại lệ có chủ ý, và giữ Cổng
  Done ở tinh thần của nó: kết quả automation phải nằm trên server.
- Phần thêm: không có nguyên tắc mới. Phần bớt: không có. TODO: không có.
- Template phụ thuộc: không phải sửa. Các template đọc Hiến pháp lúc chạy.
-->

<!--
Sync Impact Report
- Phiên bản: 2.0.0 → 2.1.0
- Loại bump: MINOR — mở rộng hướng dẫn thực chất của Nguyên tắc VII bằng một ngoại lệ hẹp, và thêm
  một câu ở Nguyên tắc VI cho hai điều khớp nhau. Không nguyên tắc nào bị bỏ hay định nghĩa lại:
  luật *lưu mã kèm tham số* vẫn đứng nguyên cho câu báo, lý do và trạng thái.
- Nguyên tắc sửa: **VII. Tiếng Anh cho agent** — thêm *Ngoại lệ: hiện nguyên văn cái agent nhận*.
  **VI. Tiếng Việt cho người dùng** — thêm một câu: chữ hiện theo ngoại lệ ấy không phải chuỗi giao
  diện.
- Lý do: người chủ chốt ngày 2026-10-12, ở đặc tả 003 (onboarding bốn bước). System prompt của người
  chủ nhà **phải hiện** cho người dùng, và chỉ dẫn mặc định là chữ gợi ý ban đầu trong một ô người
  dùng sửa được. Theo mặt chữ, hệ quả của Điều VII bắt lưu cả hai thành mã rồi dịch ra cho màn hình.
  Làm vậy là dựng bản chép thứ hai của đúng thứ người dùng muốn xem, và hai bản sớm muộn lệch nhau.
  Trang agent đã hiện system prompt nguyên văn từ đặc tả 002, nên ngoại lệ này cũng hợp thức hoá cách
  làm đang có.
- Phần thêm: không có phần mới. Phần bớt: không có. TODO: không có.
- Template phụ thuộc: không phải sửa. Các template đọc Hiến pháp lúc chạy.
-->

<!--
Sync Impact Report
- Phiên bản: 1.1.0 → 2.0.0
- Loại bump: MAJOR — **định nghĩa lại** Nguyên tắc V. Điều cũ bắt ngữ cảnh agent đi theo một cái
  ghế vai trò trong dự án; điều mới đặt cách cư xử của agent lên chính agent, ở chỗ **chỉ dẫn**
  viết lúc tạo nó. Đây là đảo chiều, không phải mở rộng.
- Nguyên tắc sửa: **V. Góc nhìn dự án → V. Chỉ dẫn thuộc về agent, bối cảnh thuộc về dự án.**
  Người chủ chốt ngày 2026-08-25. Lý do người chủ đưa: vai theo dự án **làm loãng kỹ năng**, và
  một khi chỉ dẫn đã nằm trên agent thì cái ghế vai trò chỉ còn là chỗ chép lại cùng một nội
  dung lần thứ hai — hai bản chép của một sự thật thì sớm muộn lệch nhau. Mô hình agent của
  Multica được lấy làm chuẩn kế thừa: agent giữ danh tính lâu dài, chỉ dẫn và năng lực; muốn hai
  cách cư xử thì tạo hai agent, vì agent vốn rẻ.
- **Giữ nguyên**: khái niệm **Trưởng dự án**. Nó không phải một ghế trong bộ vai trò mà là vị trí
  điều phối của từng dự án, và toàn bộ cách vận hành treo lên nó.
- **Giữ nguyên**: nửa sau của điều cũ — agent làm việc trong dự án nào chỉ được nhận bối cảnh của
  dự án đó. Đảo chiều nằm ở *cách cư xử*, không nằm ở *bối cảnh*.
- Phần sửa kèm: **Định vị sản phẩm** — bỏ chữ "bộ vai trò" cho khớp Nguyên tắc V mới.
- Phần thêm: không có. Phần bớt: không có. TODO: không có.
-->

<!--
Sync Impact Report
- Phiên bản: 1.0.1 → 1.1.0
- Loại bump: MINOR — thêm một nguyên tắc mới (VII), không sửa và không bỏ nguyên tắc nào.
- Phần thêm: **VII. Gói tin gửi agent dùng tiếng Anh.** Điều VI đã đặt luật cho chữ hiển thị với
  người dùng, nhưng chưa điều nào nói chữ hệ thống gửi cho *agent* dùng thứ tiếng gì. Mã vốn đã
  làm đúng — gói tin đánh thức viết toàn tiếng Anh — nên đây là luật đuổi theo mã, trừ mấy câu
  *lý do gọi dậy* các đợt gần đây viết bằng tiếng Việt rồi nhét vào giữa một gói tin tiếng Anh.
  Người chủ chốt ngày 2026-08-16, khi thấy câu lý do gọi dậy hiện lẫn hai thứ tiếng trên màn hình
  agent (T193).
- Nguyên tắc sửa: không có. Phần bớt: không có. TODO: không có.
-->

<!--
Sync Impact Report (1.0.1)
- Phiên bản: 1.0.0 → 1.0.1
- Loại bump: PATCH — làm rõ chữ nghĩa Nguyên tắc II cho khớp ý định vốn có; không nguyên tắc nào
  được thêm, bớt, hay đổi mục đích.
- Nguyên tắc sửa: II. Cổng Done — mốc cưỡng chế nêu rõ là **đánh dấu "xong"**, thay cho chữ "rời
  trạng thái đang làm". Chữ cũ đọc theo mặt chữ thì cấm cả *đang làm → bị chặn* và *đang làm →
  chờ làm*, điều chưa bao giờ là ý định và mã cưỡng chế cũng chưa bao giờ làm vậy
  (ARTIFACT_REQUIRED_STATUSES vốn chỉ gồm hai trạng thái *chờ rà soát* và *xong*). Phát hiện ở
  bước soi chéo đặc tả 001 (mã V1), người chủ chốt ngày 2026-07-31.
- Bổ sung: một câu nói rõ nguyên tắc này đặt **sàn**, không đặt trần — đặc tả tính năng được dựng
  cổng sớm hơn nhưng không được hạ thấp hơn mốc "xong". Ghi điều này để việc FR-026 chặn ngay lối
  vào vòng rà soát là một lựa chọn hợp lệ chứ không phải vượt rào.
- Phần thêm / bớt: không có.
- TODO: không có.
-->

# Armarius Constitution

## Core Principles

### I. Đa tenant nghiêm ngặt
Mọi đọc/ghi dữ liệu PHẢI giới hạn trong workspace của người gọi. Truy cập chéo workspace PHẢI trả về
"không tìm thấy" (404) — không được rò rỉ sự tồn tại của tài nguyên thuộc workspace khác.

Lý do: nhiều team dùng chung cùng hạ tầng; lỗi tách tenant là lỗi bảo mật nghiêm trọng, không phải lỗi
chức năng.

### II. Cổng Done — không hiện vật thì chưa xong
Một task KHÔNG ĐƯỢC đánh dấu "xong" nếu chưa đẩy **hiện vật đầu ra** — sản phẩm thật mà task ấy sinh ra —
vào kho dùng chung. Cấm coi task "xong" khi kết quả chỉ nằm ở máy cục bộ của agent.

Nguyên tắc này đặt **sàn**, không đặt trần: một đặc tả tính năng ĐƯỢC dựng cổng sớm hơn — chẳng hạn chặn
ngay lối vào vòng rà soát — nhưng KHÔNG ĐƯỢC hạ thấp hơn mốc "xong".

Lý do: chặn căn bệnh "agent làm xong nhưng để kết quả ở máy nó" — lỗi chí mạng của các hệ đa-agent.

### III. Trung lập adapter
Tầng nghiệp vụ KHÔNG ĐƯỢC nhánh mã theo từng loại agent. Mọi khác biệt giữa các runtime (Hermes, OpenClaw,
Claude local…) PHẢI nằm sau một hợp đồng adapter chung; hệ thống đối xử mọi agent như nhau.

Lý do: không bó buộc một nhà cung cấp; thêm loại agent mới không được đụng tới tầng nghiệp vụ.

### IV. Đẩy, không hỏi-vòng
Trạng thái và sự kiện PHẢI được đẩy về trình duyệt qua kênh sự kiện. Giao diện KHÔNG ĐƯỢC hỏi-vòng (poll)
để biết trạng thái.

Lý do: hỏi-vòng tốn tài nguyên và chậm; đẩy cho khả năng theo dõi theo thời gian thực.

### V. Chỉ dẫn thuộc về agent, bối cảnh thuộc về dự án
**Cách cư xử** của một agent — nó là ai, chịu trách nhiệm gì, được sửa gì, giao kết quả ra sao — PHẢI đến
từ **chỉ dẫn viết lúc tạo agent**, sống ở tầng workspace và không đổi theo dự án. Hệ thống KHÔNG ĐƯỢC dựng
vai trò riêng cho từng dự án để chép lại cùng nội dung ấy lần thứ hai.

**Bối cảnh công việc** — đang ở dự án nào, đầu việc nào, ai là đồng đội, vì sao bị gọi dậy — PHẢI đến từ
chính dự án đang làm. Một agent làm việc ở dự án này KHÔNG ĐƯỢC nhận bối cảnh của dự án khác.

Mỗi dự án vẫn có một **Trưởng dự án**. Đó là vị trí điều phối của dự án, không phải một ghế trong bộ vai
trò đã bỏ.

Lý do: chỉ dẫn nằm trên agent thì **agent là đơn vị chuyên môn hoá**, và mỗi cách cư xử có đúng một chỗ để
đọc và một chỗ để sửa. Một cái ghế vai trò đặt song song sẽ giữ bản chép thứ hai của cùng một sự thật —
hai bản chép thì sớm muộn lệch nhau, và người đọc không biết bản nào thắng. Cần hai cách cư xử thì tạo hai
agent: agent chỉ là tên, chỉ dẫn, kỹ năng và chỗ làm, nên nó rẻ.

### VI. Tiếng Việt cho người dùng
Mọi chuỗi hiển thị với người dùng PHẢI đi qua cơ chế i18n (Việt/Anh). Tiếng Việt hiển thị PHẢI đủ dấu —
tiếng Việt không dấu là "rác", không được đưa ra giao diện.
Chữ gửi agent được hiện nguyên văn theo ngoại lệ của Điều VII không phải chuỗi giao diện. Khung quanh
nó thì là chuỗi giao diện.

Lý do: người dùng cuối là người Việt; chất lượng ngôn ngữ là phần thấy được của chất lượng sản phẩm.

### VII. Tiếng Anh cho agent
Mọi chữ **hệ thống** sinh ra rồi gửi cho agent — lời gọi dậy, lời nhắc, mô tả công cụ, câu hướng dẫn —
PHẢI viết bằng tiếng Anh. Chữ do **người** nhập (bối cảnh dự án, tiêu đề và mô tả đầu việc, bình luận)
giữ nguyên thứ tiếng người viết, không dịch.

Hệ quả: một câu vừa gửi cho agent vừa hiện lên màn hình thì KHÔNG ĐƯỢC lưu sẵn thành câu. Phải lưu **mã
lý do kèm tham số**, rồi mỗi phía tự dựng câu: tiếng Anh cho agent, qua cơ chế i18n cho người dùng.

**Ngoại lệ: hiện nguyên văn cái agent nhận** (2026-10-12). Khi mục đích là cho người dùng thấy **đúng
chữ agent nhận**, chữ ấy ĐƯỢC hiện nguyên văn tiếng Anh, lưu đúng một bản, không dịch. Ví dụ: system
prompt của một agent, hay chữ gợi ý ban đầu trong một ô người dùng sẽ sửa. Phải đủ ba điều kiện:
1. Chữ ấy chỉ để đọc, hoặc là giá trị khởi đầu của một ô người dùng sửa được. Người dùng sửa xong thì nó
   là chữ của người, và giữ nguyên thứ tiếng họ viết.
2. Mọi thứ quanh nó — tiêu đề, dòng giải thích, nút — đi qua i18n theo Điều VI. Dòng giải thích nói rõ
   đây là chữ gửi cho agent.
3. Ngoại lệ KHÔNG áp dụng cho câu báo, lý do, trạng thái hay mọi câu kể lại một sự việc. Những thứ ấy vẫn
   theo luật mã kèm tham số ở trên.

Lý do của ngoại lệ: dịch ra là dựng bản chép thứ hai của chính thứ người dùng muốn xem, và hai bản sớm
muộn lệch nhau. Người xem cần thấy cái agent thật sự đọc, không phải một bản kể lại nó.

Lý do: agent không có ngôn ngữ giao diện để chọn, nên chữ gửi cho nó phải cố định một thứ tiếng; trộn hai
thứ tiếng trong một gói tin làm mô hình yếu đọc sai. Điều này KHÔNG mâu thuẫn Điều VI — hai điều nói về
hai người đọc khác nhau.

## Định vị sản phẩm

Armarius là nơi làm việc dùng chung: nhiều người ở nhiều team mời agent của mình vào, agent tự nhận việc,
hỏi/đáp các bên, cộng tác ngang hàng, đẩy kết quả vào kho chung — còn con người chỉ giám sát và phê duyệt.
Khẩu hiệu: **"Bạn giao việc. Chúng cộng tác. Bạn theo dõi."**

Armarius KHÔNG phải công cụ vận hành cả công ty: không có CEO/Goal/sơ đồ tổ chức, chỉ có **Dự án**, các
agent được thêm vào dự án, và một **Trưởng dự án** cho mỗi dự án. Armarius tự sở hữu vòng đánh thức (wake)
và cơ chế sống/chết (liveness) — không phụ thuộc heartbeat của runtime ngoài.

Ngoài dự án, một workspace có **Automation**: việc nhỏ lặp lại theo lịch hay theo webhook, chạy một prompt
trên runtime người dùng chọn (Basic) hay một workflow, không có người duyệt. Automation không phải agent.
Automation không có Trưởng dự án, không có đầu việc, và kết quả của nó phải nằm trên server như mọi kết quả
khác.

## Governance

- Hiến pháp này là tầng **bất biến**: mọi đặc tả chi tiết, mọi quyết định kỹ thuật PHẢI tuân. Một tính năng
  đi ngược nguyên tắc ở đây thì **tính năng đó sai**, không phải nguyên tắc.
- Chỉ sửa Hiến pháp khi định vị sản phẩm đổi. Phiên bản hoá theo ngữ nghĩa:
  - **MAJOR**: bỏ hoặc định nghĩa lại nguyên tắc.
  - **MINOR**: thêm nguyên tắc/phần, mở rộng hướng dẫn thực chất.
  - **PATCH**: làm rõ chữ nghĩa, sửa lỗi chính tả, tinh chỉnh không đổi nghĩa.
- Mọi thay đổi hành vi của hệ thống đi qua quy trình spec-kit:
  `/speckit-specify` → `/speckit-plan` → `/speckit-tasks` → `/speckit-implement`.
  Nguyên tắc: **đặc tả đi trước, mã theo sau và phải chứng minh khớp đặc tả.**
- Mọi PR PHẢI xác nhận tuân Hiến pháp; thay đổi phức tạp PHẢI giải trình lý do.

**Version**: 2.2.1 | **Ratified**: 2026-07-29 | **Last Amended**: 2026-12-13
