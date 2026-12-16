# Feature Specification: Automation — việc tự chạy theo lịch hay theo webhook, dạng Basic và dạng Workflow

**Feature Branch**: `spec006-tu-dong-hoa`

**Created**: 2026-12-12

**Status**: Draft

**Input**: Người chủ, 2026-12-12: *"hãy check multica của họ có tính năng automation rất hay"*. Hai nhu cầu:
(1) tự động hoá một việc như tổng hợp tin tức hay daily report, có dùng skill, ở hai dạng: **Basic** (không thuộc project
nào, chọn runtime mình có quyền, chọn skill, viết prompt, đặt lịch) và **Workflow** (lấy ý từ Langflow nhưng
gọn hơn nhiều, chỉ có khối logic); cả hai chạy theo lịch hoặc theo trigger; (2) **webhook** để hook vào cả hai dạng.

---

## Bối cảnh: vì sao mở đặc tả này

Hôm nay mọi việc agent làm trong Armarius đều đi qua **dự án**: có đầu việc, có Trưởng dự án, có người duyệt. Không có
chỗ cho một việc nhỏ lặp lại đều đặn mà không cần ai duyệt: *"8 giờ sáng tóm tắt tin về X"*, *"có PR mới thì review"*.
Người vận hành phải tự gõ lại yêu cầu mỗi lần, hoặc dựng nguyên một dự án cho một việc chỉ cần chạy rồi xem kết quả.

### Học từ Multica: Autopilot

Đọc tài liệu `autopilots` của Multica (bản `095c79f2c`, 2026-11-15). Một autopilot gồm tên, Runbook (prompt), assignee (một
agent hay một squad), project (không bắt buộc), chế độ chạy và trigger.

- **Chế độ chạy**: *Create issue* (mỗi lần chạy tạo một issue rồi giao cho agent) hoặc *Run only* (chạy thẳng, kết quả chỉ
  nằm trong lịch sử chạy; runtime offline lúc kích hoạt thì lượt chạy là *skipped*).
- **Trigger theo lịch**: cron 5 trường kèm múi giờ IANA, xem trước các lần chạy kế tiếp.
- **Trigger webhook**: mỗi trigger một URL riêng chứa token. Thân là JSON, tối đa 256 KiB. Có `Idempotency-Key` (và
  `X-GitHub-Delivery` với GitHub) để chống chạy trùng, có lọc theo event và action, có signing secret, có nút đổi URL.
  Phản hồi *accepted / skipped / ignored / duplicate* đều là HTTP 200 để bên gửi không thử lại mãi.
- **Nút Run now**, lịch sử lượt chạy, lịch sử lượt nhận webhook có thể phát lại (replay).
- **Tự tạm dừng** khi 7 ngày qua có ít nhất 50 lượt chạy xong hoặc hỏng và tỉ lệ hỏng từ 90%.
- **Quyền**: người tạo và owner/admin sửa, chạy, quản trigger; quản được autopilot không có nghĩa là chạy được agent của nó.

Lưu ý: trang *Workflows* của Multica là chuyện khác (luồng chuyển trạng thái issue giữa các agent). Dạng Workflow ở đây là
thiết kế riêng của Armarius, ý lấy từ Langflow.

### Học từ Langflow: khối lõi và API chạy flow

Đọc tài liệu Langflow 1.14 ngày 2026-12-12.

- **Chạy flow qua API**: một lời gọi gửi chữ đầu vào (`input_value`), **chờ flow chạy xong** rồi trả về một thân JSON có chữ
  đầu ra. Đây là thứ người chủ muốn có: *"giống cái tính năng call api với workflow của langflow"*.
- **Webhook của Langflow** thì ngược lại: nhận xong trả ngay *"đã bắt đầu chạy"*, không trả kết quả.
- **Khối lõi**: Langflow trộn hai loại khối. Loại **chạy trong nội bộ** (Prompt Template, If-Else, Loop, Parser, Split
  Text, Data Operations, Current Date…) và loại **chạm ra ngoài** (API Request, URL, Web Search, File, SQL Database, MCP
  Tools, Python Interpreter…). Đặc tả này chỉ lấy loại thứ nhất.

### Lệch Multica và Langflow có chủ ý

1. **Không có chế độ *Create issue***. Automation không tạo đầu việc trong dự án; mọi lượt chạy giống *Run only* của
   Multica. Người cần duyệt thì vẫn dùng dự án như hôm nay.
2. **Không có assignee**. Automation không giao cho agent nào: dạng Basic tự giữ cấu hình chạy của nó (runtime, skill,
   prompt), và mỗi lượt chạy gửi thẳng xuống runtime ấy. Automation không phải agent, và không tạo agent nào.
3. **Một automation chọn đúng một chế độ kích hoạt**: theo lịch, hoặc theo webhook (người chủ: *"khi build ra 1 automation
   mini-app thì chọn chế độ kích hoạt cho nó"*). Chạy tay trên giao diện thì luôn có.
4. **Workflow không có khối nào chạm ra ngoài**. Bộ não của khối agent là các runtime Armarius đã hỗ trợ, chạy trên máy
   của người dùng. Muốn đọc cơ sở dữ liệu hay gọi dịch vụ ngoài thì làm qua skill của agent (người chủ: *"muốn db hay gì
   thì tự build"*).
5. **Webhook chỉ có chiều vào**. Armarius không đẩy kết quả đi đâu; muốn kết quả ra ngoài thì người dựng tự quyết, ví dụ
   prompt bảo agent đăng bình luận lên PR bằng skill của nó.

### Định vị sản phẩm

Hiến pháp nói Armarius *"chỉ có Dự án, các agent được thêm vào dự án"*. Automation là loại việc thứ hai, nằm ngoài dự án.
Nó không trái nguyên tắc nào trong Hiến pháp (Hiến pháp chỉ loại CEO, Goal, sơ đồ tổ chức) nhưng mở rộng phần định vị.
Bước plan PHẢI xét có cần bản Hiến pháp MINOR thêm một dòng về automation hay không.

---

## Clarifications

### Session 2026-12-12

- Q: Ai chọn được runtime nào cho automation? → A: **Y hệt luật tạo agent hôm nay** (FR-025, FR-027 của đặc tả 005). Người
  chủ: *"quyền set up runtime ko khác gì hiện tại với tính năng Basic thôi"*. Không thêm luật mới.
- Q: Workflow có khối kết nối ra bên thứ ba không? → A: **Không**. Chỉ khối nội bộ, kiểu khối lõi của Langflow; bộ não LLM là
  runtime Armarius hỗ trợ. Người chủ không muốn hệ thống phình như Langflow: chỉ vài workflow nhỏ.
- Q: Trigger gồm những gì? → A: **Theo lịch hoặc theo webhook**, mỗi automation chọn một. Chạy tay có sẵn trên giao diện.
- Q: Webhook có chiều ra không? → A: **Chỉ chiều vào**. Người dùng xem log; kết quả đi đâu là do người dựng quyết. Ví dụ
  người chủ đưa: GitHub có PR thì gọi webhook cho agent làm việc.
- Q: "Get plain text qua API" là kiểu nào? → A: **Như API chạy flow của Langflow**: gọi một lần, chờ chạy xong, nhận chữ
  đầu ra.
- Q: Ngoài người tạo và owner, thành viên khác có xem được automation và kết quả không? → A: **Người tạo cấu hình mức
  hiển thị** cho từng automation: *chỉ mình tôi* (mặc định) hoặc *cả workspace xem được*. Sửa, chạy, xem URL webhook và
  khoá API vẫn chỉ người tạo và owner.
- Q: Lượt chạy kết thúc thì người tạo có nhận thư trong Hộp thư không? → A: **Có, như thư Hộp thư bình thường, cho cả lượt
  chạy xong lẫn lượt chạy hỏng**; bấm vào thì mở chi tiết của automation ấy.
- Q: Kết quả lượt chạy chỉ là chữ, hay agent được nộp kèm tệp? → A: **Automation Basic được nộp kèm tệp** qua cơ chế nộp hiện
  vật đang có; tệp hiện và tải được ở chi tiết lượt chạy. Workflow vẫn chỉ ra chữ.
- Q: Khoá gọi API chạy là khoá riêng của từng workflow hay khoá cá nhân của người dùng? → A: **Khoá riêng của từng workflow**,
  bật tắt và đổi được trên trang workflow; không có khoá cá nhân.

### Session 2026-12-13

- Q: Automation Basic có phải là một agent (ẩn khỏi đội) không? → A: **Không.** Automation không phải agent và không có
  khái niệm *agent ảo*. Basic tự giữ runtime, skill, prompt như cấu hình của chính nó; mỗi lượt chạy gửi thẳng xuống runtime
  đã chọn. Vì vậy luật *agent gắn với chỗ làm suốt đời* (FR-007 của đặc tả 002) không dính gì tới automation, và đổi runtime
  của automation chỉ là sửa một cấu hình (người chủ, khi duyệt PR #325).

### Session 2026-12-15

- Q: Bảng khối của Workflow có thêm khối nào từ nhóm khối dùng LLM của Langflow không? → A: Thêm **hai**: *Rẽ nhánh bằng
  LLM* (như Smart Router của Langflow: agent đọc chữ rồi chọn một trong các nhánh khai sẵn, không khớp thì đi nhánh
  *Khác*) và *Ra dữ liệu có cấu trúc* (như Structured Output: agent trả JSON theo các trường khai sẵn). Các khối còn lại
  của Langflow (xử lý chữ, lọc danh sách, số học, gọi workflow khác, chờ người duyệt…) chưa thêm (người chủ, 2026-12-15).

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Automation Basic chạy theo lịch (Priority: P1)

An, người vận hành, muốn mỗi sáng 8 giờ có bản tóm tắt tin tức về năng lượng mặt trời. An mở trang Automation, tạo một
automation dạng Basic: đặt tên, chọn runtime trên máy của mình, chọn skill có sẵn trong workspace, viết prompt, chọn chế độ
*theo lịch* lúc 8:00 các ngày trong tuần theo giờ Hà Nội. Trang xem trước 5 lần chạy kế tiếp. An bấm *Chạy thử* để xem
ngay, rồi để nó tự chạy mỗi sáng. Mỗi lượt chạy có log trực tiếp và chữ kết quả cuối cùng trên giao diện.

**Why this priority**: đây là nhu cầu gốc (tổng hợp tin, daily report) và là lát mỏng nhất mang lại giá trị. Webhook và
Workflow đều dựng trên cùng nền: lượt chạy, lịch sử, log, luật runtime.

**Independent Test**: tạo một automation Basic với lịch mỗi phút, chờ hai lượt chạy tự động và một lượt chạy tay; cả ba có
trong lịch sử, đúng nguồn kích hoạt, có log và chữ kết quả.

**Acceptance Scenarios**:

1. **Given** An có máy đang online, **When** An tạo automation Basic và chọn runtime, **Then** ô chọn chỉ có runtime An được
   dùng theo FR-025 của đặc tả 005, và chỉ có skill của workspace hiện tại.
2. **Given** lịch `0 8 * * 1-5` múi giờ `Asia/Ho_Chi_Minh`, **When** An lưu, **Then** trang hiện 5 lần chạy kế tiếp theo giờ
   ấy, và automation ở trạng thái *đang bật*.
3. **Given** đến giờ chạy và runtime online, **When** lịch kích hoạt, **Then** một lượt chạy bắt đầu; An thấy trạng thái và
   log chạy theo thời gian thực mà không phải tải lại trang; xong thì chữ kết quả hiện trong chi tiết lượt chạy, và An nhận một thư trong Hộp thư; bấm thư thì mở đúng lượt chạy ấy.
4. **Given** đến giờ chạy mà máy offline, **When** lịch kích hoạt, **Then** lượt chạy được ghi là *bỏ qua* với lý do
   *runtime offline*; không có gì xếp hàng chờ máy lên.
5. **Given** automation đang bật, **When** An bấm *Chạy thử* và gõ thêm một dòng chữ đầu vào, **Then** một lượt chạy bắt đầu
   ngay với nguồn *chạy tay*, chữ đầu vào đi kèm prompt, và lịch không bị xê dịch.
6. **Given** C là member khác trong workspace và automation của An ở mức *chỉ mình tôi*, **When** C mở trang Automation,
   **Then** C không thấy automation ấy.
7. **Given** An đổi mức hiển thị thành *cả workspace xem được*, **When** C mở trang Automation, **Then** C thấy automation,
   lịch sử, log và kết quả của nó, nhưng không có nút sửa, chạy, tạm dừng, và không thấy URL webhook hay khoá API.
8. **Given** prompt bảo agent làm báo cáo PDF, **When** agent nộp tệp trong lượt chạy, **Then** chi tiết lượt chạy có tệp ấy
   để tải, bên cạnh chữ kết quả.

---

### User Story 2 - Webhook kích hoạt automation (Priority: P2)

Bình muốn mỗi khi GitHub có PR mới thì một agent review PR ấy. Bình tạo automation Basic với chế độ *theo webhook*, lấy URL
Armarius sinh ra, dán vào cài đặt webhook của repo kèm signing secret, và lọc chỉ nhận event `pull_request` với action
`opened, synchronize`. Prompt bảo agent đọc PR trong payload và đăng bình luận review bằng skill GitHub của nó. Bình xem
lịch sử lượt nhận webhook để biết GitHub đã gửi gì và Armarius trả lời ra sao.

**Why this priority**: người chủ coi webhook là nhu cầu thứ hai, ngang hàng với tự động hoá; nó mở đường cho mọi hệ thống
bên ngoài gọi vào. Nó dùng chung cho Basic và Workflow nên đứng trước Workflow cũng được.

**Independent Test**: tạo automation webhook, gửi một JSON hợp lệ có `Idempotency-Key`, rồi gửi lại đúng thân và khoá ấy;
lần một là *accepted* có mã lượt chạy, lần hai là *duplicate* và không có lượt chạy thứ hai.

**Acceptance Scenarios**:

1. **Given** automation chế độ webhook, **When** Bình lưu, **Then** Armarius sinh một URL riêng; giao diện che phần token,
   chép được mà không phải hiện ra.
2. **Given** URL hợp lệ và runtime online, **When** bên ngoài gửi JSON đúng, **Then** Armarius trả *accepted* kèm mã lượt nhận
   và mã lượt chạy ngay, không chờ agent chạy xong; payload đi kèm prompt của lượt chạy.
3. **Given** trigger có signing secret, **When** yêu cầu thiếu chữ ký hay chữ ký sai, **Then** Armarius từ chối, không có lượt
   chạy, lượt nhận ghi *rejected*.
4. **Given** bộ lọc `pull_request: opened, synchronize`, **When** GitHub gửi `pull_request` action `closed`, **Then** phản hồi
   là *ignored* kèm lý do, không có lượt chạy.
5. **Given** Bình bấm *Đổi URL*, **When** bên ngoài gửi vào URL cũ, **Then** nhận *không tìm thấy* ngay lập tức.
6. **Given** một lượt nhận đã xử lý xong, **When** Bình bấm *Phát lại*, **Then** có một lượt nhận mới và một lượt chạy mới
   với cùng payload; bản ghi cũ giữ nguyên.

---

### User Story 3 - Workflow từ các khối logic (Priority: P2)

Chi muốn một bản tin tuần: lấy danh sách chủ đề từ đầu vào, với mỗi chủ đề cho một agent tóm tắt, rồi một agent khác viết
lời mở đầu, cuối cùng ghép thành một bài. Chi tạo automation dạng Workflow, kéo khối vào canvas, nối dây, đặt chế độ kích
hoạt, rồi chạy thử. Chi xem kết quả cuối trên giao diện, và với từng khối thì thấy chữ vào, chữ ra, trạng thái.

**Why this priority**: Basic đã phủ phần lớn việc đơn giản; Workflow dành cho việc cần nhiều bước có nhánh hay vòng lặp.
Đây là phần lớn nhất của đặc tả nên đứng sau Basic.

**Independent Test**: dựng workflow *Đầu vào → Tách chữ → Vòng lặp(Agent) → Gộp → Đầu ra* với 3 dòng đầu vào; chạy tay; kết
quả có đúng 3 phần, chi tiết lượt chạy cho thấy khối agent chạy 3 lần.

**Acceptance Scenarios**:

1. **Given** canvas trống, **When** Chi mở bảng khối, **Then** chỉ có các khối trong FR-030; không có khối nào gọi ra ngoài.
2. **Given** workflow thiếu khối Đầu ra, có dây nối sai kiểu, hay có vòng không qua khối Vòng lặp, **When** Chi bấm bật,
   **Then** Armarius không cho bật và chỉ ra đúng khối và dây lỗi; bản nháp vẫn lưu được.
3. **Given** một khối Rẽ nhánh, **When** điều kiện đúng, **Then** chỉ nhánh *đúng* chạy; các khối ở nhánh kia ghi *không
   chạy tới*.
4. **Given** workflow có hai khối Agent dùng hai runtime khác nhau, **When** lượt chạy bắt đầu mà một runtime offline,
   **Then** lượt chạy là *bỏ qua* với lý do chỉ ra khối nào thiếu runtime; không khối nào chạy.
5. **Given** lượt chạy đang chạy, **When** Chi mở chi tiết, **Then** trạng thái từng khối cập nhật trực tiếp trên canvas.
6. **Given** Chi vừa tạo Workflow, **When** Chi mở danh sách, **Then** nó ở *tạm dừng* với lý do *chưa bật lần nào*; lịch,
   webhook và *Chạy thử* chưa chạy gì cho tới khi Chi bấm *Bật* và đồ thị qua kiểm.
7. **Given** workflow nhận webhook PR với khối Rẽ nhánh bằng LLM có ba nhánh *bug*, *feature*, *docs*, **When** một PR sửa
   lỗi tới, **Then** chỉ nhánh *bug* chạy, chi tiết lượt chạy cho thấy nhánh đã chọn và câu trả lời gốc; một PR không thuộc
   nhánh nào đi nhánh *Khác*.
8. **Given** khối Agent ở chế độ Ra dữ liệu có cấu trúc với trường `title` (chữ, bắt buộc) và `score` (số), **When** lượt
   chạy xong, **Then** khối sau đọc được `score` bằng khối Trích dữ liệu; nếu agent trả thiếu `title` thì khối hỏng với lý
   do nêu `title`.

---

### User Story 4 - Gọi API lấy chữ kết quả của Workflow (Priority: P3)

Dũng có một script nội bộ cần bản tóm tắt. Dũng bật *API chạy* cho workflow của mình, lấy khoá API, rồi gọi một lần với
chữ đầu vào; lời gọi chờ workflow chạy xong và trả về chữ của khối Đầu ra.

**Why this priority**: người chủ cần nó, nhưng nó chỉ là một cửa khác vào cùng lượt chạy của Workflow.

**Independent Test**: gọi API với khoá đúng và chữ đầu vào; nhận đúng chữ mà giao diện hiện ở chi tiết lượt chạy ấy.

**Acceptance Scenarios**:

1. **Given** API chạy đang tắt, **When** ai đó gọi, **Then** nhận *không tìm thấy*.
2. **Given** khoá đúng, **When** Dũng gọi và xin dạng plain text, **Then** thân phản hồi là đúng chữ đầu ra, không bọc thêm gì.
3. **Given** lượt chạy lâu hơn thời gian chờ tối đa (FR-043), **When** hết thời gian, **Then** API trả mã lượt chạy và trạng
   thái *đang chạy*; Dũng lấy chữ kết quả sau bằng mã ấy.
4. **Given** lượt chạy hỏng, **When** API trả lời, **Then** phản hồi báo hỏng kèm mã lý do, không trả chữ rỗng như thể thành
   công.

---

### User Story 5 - Quản lý: tạm dừng, lưu trữ, tự dừng khi hỏng liên tục (Priority: P3)

An tạm dừng automation trong kỳ nghỉ, bật lại sau. Một automation hỏng liên tục thì Armarius tự tạm dừng và báo cho người
tạo. Xoá automation thì nó vào lưu trữ, lịch sử vẫn còn.

**Why this priority**: không có thì automation hỏng cứ đốt quota của runtime mãi; nhưng không chặn giá trị đầu tiên.

**Independent Test**: tạm dừng một automation webhook rồi gửi webhook: phản hồi *ignored*, không có lượt chạy; bật lại thì
lượt sau chạy.

**Acceptance Scenarios**:

1. **Given** automation tạm dừng, **When** đến giờ lịch, gửi webhook, hay gọi API chạy, **Then** không có lượt chạy; webhook
   trả *ignored*; nút *Chạy thử* bị khoá.
2. **Given** 7 ngày qua có ít nhất 50 lượt chạy kết thúc và từ 90% là hỏng, **When** lượt hỏng tiếp theo kết thúc,
   **Then** automation tự tạm dừng và người tạo nhận một thư trong Hộp thư.
3. **Given** An xoá automation, **When** An mở mục lưu trữ, **Then** thấy nó cùng toàn bộ lịch sử; URL webhook và khoá API
   của nó thôi dùng được ngay.
4. **Given** automation có một lượt đang chạy và hai lượt đang xếp hàng, **When** An bấm tạm dừng, **Then** hai lượt xếp hàng
   bị huỷ với lý do *automation tạm dừng*, lượt đang chạy chạy tới hết, và không có thư nào cho hai lượt bị huỷ.

---

### Edge Cases

- **Lịch tới khi lượt trước còn chạy**: mỗi automation chạy một lượt một lúc. Lượt theo lịch ghi *bỏ qua, lượt trước chưa
  xong*. Lượt từ webhook và API thì xếp hàng (FR-052).
- **Máy đầy chỗ** (đã chạm trần lượt chạy của máy): lượt chạy chờ chỗ như mọi lượt chạy khác trên máy ấy; máy offline thì
  *bỏ qua*.
- **Máy rời workspace hay bị gỡ**: automation dùng runtime ấy không chạy được nữa; mọi lượt sau ghi *bỏ qua, runtime không
  còn*, và trang automation báo cần chọn runtime khác.
- **Người tạo bị gỡ khỏi workspace**: automation của họ tạm dừng; owner nhận lại được (FR-062).
- **Skill bị xoá khỏi workspace**: automation bỏ skill ấy khỏi cấu hình (cả khối Agent của Workflow, ở bản nháp lẫn bản đang
  bật) và hiện cảnh báo nêu tên skill cho tới khi người quản lưu lại cấu hình; lượt chạy vẫn chạy với các skill còn lại.
- **Payload webhook không phải JSON, rỗng, hay quá 256 KiB**: từ chối, không có lượt chạy, lượt nhận vẫn ghi (trừ khi token
  sai).
- **Gửi webhook dồn dập**: quá trần tốc độ thì trả *quá nhiều yêu cầu* kèm thời gian nên thử lại.
- **Vòng lặp nhận danh sách quá dài**: dừng ở trần số phần tử (FR-034) và ghi rõ đã cắt.
- **Không khối Đầu ra nào được chạy tới** (mọi nhánh dẫn tới chỗ khác): lượt chạy hỏng với lý do *không có kết quả*.
- **Đổi múi giờ hay sửa lịch khi đang bật**: các lần chạy kế tiếp tính lại ngay; lượt đang chạy không bị huỷ.
- **Giờ chạy bị lỡ vì server tắt**: khi server lên lại, không chạy bù các giờ đã lỡ; ghi một dòng *đã lỡ* cho mỗi automation.
- **Agent trả kết quả rỗng**: lượt chạy vẫn *xong* nếu runtime báo xong, chữ kết quả rỗng hiện rõ là rỗng.

## Requirements *(mandatory)*

### Functional Requirements

**Automation chung**

- **FR-001**: Workspace PHẢI có trang **Automation**, nằm ngoài mọi dự án, liệt kê automation người đang xem quản hay xem
  được (FR-060), mỗi dòng có tên, dạng (Basic hay Workflow), chế độ kích hoạt, trạng thái, lượt chạy gần nhất và kết quả của nó.
- **FR-002**: Một automation PHẢI có đúng một **dạng** lúc tạo, *Basic* hoặc *Workflow*, và không đổi được sau đó.
- **FR-003**: Một automation PHẢI có đúng một **chế độ kích hoạt**: *theo lịch* hoặc *theo webhook*. Đổi chế độ được. Đổi
  sang chế độ khác thì trigger cũ thôi hiệu lực ngay (URL webhook cũ thành *không tìm thấy*).
- **FR-004**: Mọi automation PHẢI có nút **Chạy thử** trên giao diện, chạy ngay một lượt bất kể chế độ kích hoạt, kèm một ô
  chữ đầu vào không bắt buộc.
- **FR-005**: Automation PHẢI có trạng thái *đang bật*, *tạm dừng*, *lưu trữ*. Automation Basic mặc định *đang bật* sau khi lưu
  (y Multica). Workflow mới tạo ở *tạm dừng* với lý do *chưa bật lần nào*, và chỉ thành *đang bật* qua nút **Bật** khi đồ thị
  hợp lệ (FR-036). Mọi lượt chạy của Workflow (lịch, webhook, chạy thử, API chạy) chạy theo bản đang bật; sửa bản nháp không
  đổi gì cho tới lần bật sau.
- **FR-005a**: Tạm dừng, tay hay tự động (FR-065), PHẢI huỷ mọi lượt chạy đang xếp hàng với lý do *automation tạm dừng* và
  không khởi chạy lượt nào nữa cho tới khi bật lại; lượt đang chạy thì chạy tới hết. Lượt bị huỷ kiểu này không sinh thư
  (FR-076).

**Dạng Basic: cấu hình chạy**

- **FR-010**: Automation Basic PHẢI tự giữ **cấu hình chạy** của nó: một runtime, một danh sách skill (có thể trống), một
  prompt. Đây là cấu hình của automation, không phải một agent: tạo hay sửa automation KHÔNG tạo agent nào, và đội agent, ô
  chọn agent, Đài quan sát hay dự án KHÔNG có gì thay đổi. Người quản automation đổi được runtime bất cứ lúc nào (FR-011).
- **FR-011**: Ô chọn runtime PHẢI theo **đúng** FR-025, FR-026, FR-027 của đặc tả 005, không thêm luật nào: người tạo chọn
  runtime trên máy của chính mình; owner của workspace chọn được runtime trên máy của người khác, giao diện nói rõ nó chạy
  bằng máy và tài khoản agent CLI của chủ máy, và chủ máy thấy automation ấy trong danh sách đang đặt trên máy mình. Server
  PHẢI từ chối cả khi ô chọn bị bỏ qua, bằng đúng lỗi *chỗ đặt không dùng được* đang có.
- **FR-012**: Ô chọn skill PHẢI chỉ liệt kê skill của workspace hiện tại (Skill Shop), cùng cách chọn skill khi tạo agent.
- **FR-013**: Mỗi lượt chạy Basic PHẢI gửi cho runtime: prompt của người dùng giữ nguyên thứ tiếng họ viết, kèm **dữ liệu kích
  hoạt** (chữ đầu vào của lượt chạy tay, payload của webhook, giờ kích hoạt của lịch) trong một khung chữ do hệ thống viết
  bằng tiếng Anh (Hiến pháp VII).
- **FR-014**: Lượt chạy Basic **xong** khi server đã nhận chữ kết quả cuối cùng của agent. Kết quả PHẢI nằm trên server, không
  chỉ ở máy chạy (tinh thần Hiến pháp II).
- **FR-015**: Agent của automation Basic PHẢI nộp được **tệp kết quả** (ví dụ báo cáo PDF, bảng tính, ảnh) lên Armarius qua cơ
  chế nộp hiện vật đang có, trong lúc lượt chạy còn chạy. Tệp gắn với đúng lượt chạy ấy, hiện và tải được ở chi tiết lượt chạy,
  tối đa 25 MiB một tệp và 10 tệp một lượt chạy (kho hiện vật hôm nay không có giới hạn nào để theo; chốt ở plan, R6). Ai xem được lượt chạy (FR-060, FR-060a) thì tải được tệp
  của nó. Tệp chỉ nằm trên máy, không nộp lên, thì không thuộc kết quả. Nộp một tệp hỏng thì lượt chạy vẫn kết thúc theo kết
  quả của agent, kèm cảnh báo nêu tệp nào nộp không được. Thư Hộp thư của lượt chạy (FR-076) nêu số tệp đã nộp.
- **FR-016**: Khối Agent trong Workflow KHÔNG nộp tệp: kết quả của nó chỉ là chữ, để chữ chảy qua các khối sau và API chạy trả
  plain text.

**Dạng Workflow: khối và dây**

- **FR-030**: Bảng khối của Workflow PHẢI có đúng các khối sau, và chỉ các khối sau. Không khối nào gọi mạng, đọc ghi tệp,
  truy vấn cơ sở dữ liệu hay chạy mã do người dùng viết:

  | Khối | Làm gì |
  |---|---|
  | **Đầu vào** | Đưa dữ liệu kích hoạt vào workflow: chữ (chạy tay, API chạy), payload JSON (webhook), giờ kích hoạt. |
  | **Agent** | Một cấu hình chạy như FR-010 (runtime, skill, prompt), giữ trong khối; prompt dùng được biến lấy từ dây nối vào; ra chữ kết quả, hoặc JSON theo các trường khai sẵn (*Ra dữ liệu có cấu trúc*, FR-039). |
  | **Mẫu chữ** | Dựng một đoạn chữ từ khuôn có biến, biến lấy từ dây nối vào. |
  | **Rẽ nhánh** | So một chữ (bằng, chứa, bắt đầu bằng, khớp regex, rỗng); hai cửa ra *đúng* và *sai*. |
  | **Rẽ nhánh bằng LLM** | Một agent đọc chữ vào rồi chọn một trong các nhánh khai sẵn theo mô tả; mỗi nhánh một cửa ra, thêm cửa *Khác* (FR-038). |
  | **Trích dữ liệu** | Lấy trường theo đường dẫn trong JSON, lấy phần khớp regex, hoặc tách chữ thành danh sách. |
  | **Vòng lặp** | Chạy chuỗi khối bên trong cho từng phần tử của một danh sách; ra danh sách kết quả. |
  | **Gộp** | Nối một danh sách hay nhiều chữ thành một chữ, có ký tự ngăn cách. |
  | **Ngày giờ** | Ra ngày giờ hiện tại theo múi giờ của automation, theo khuôn chọn được. |
  | **Đầu ra** | Chữ kết quả của lượt chạy: hiện trên giao diện và trả qua API chạy. |

- **FR-031**: Khối Agent trong Workflow PHẢI theo cùng luật runtime và skill như FR-011, FR-012. Mỗi khối Agent chọn runtime
  riêng.
- **FR-032**: Mỗi cửa vào và cửa ra của khối PHẢI có **kiểu** (chữ, danh sách, JSON). Canvas PHẢI chặn nối hai cửa khác kiểu,
  trừ khi chuyển kiểu là hiển nhiên và được ghi rõ (ví dụ JSON sang chữ).
- **FR-033**: Workflow PHẢI không có vòng, trừ thân của khối Vòng lặp.
- **FR-034**: PHẢI có trần: số khối mỗi workflow, số phần tử mỗi Vòng lặp, thời gian tối đa một lượt chạy. Con số do bước plan
  chốt; chạm trần thì ghi rõ lý do.
- **FR-035**: Khối không nằm trên nhánh được chọn PHẢI ghi *không chạy tới*, không ghi *hỏng*. Một khối hỏng thì lượt chạy
  dừng và hỏng, kèm khối hỏng và lý do.
- **FR-036**: Lưu bản nháp PHẢI luôn được. Bật workflow PHẢI chỉ được khi: có đúng một khối Đầu vào, ít nhất một khối Đầu ra,
  mọi cửa vào bắt buộc đã nối, không sai kiểu, không vòng trái phép (FR-033), mọi khối Agent có runtime dùng được. Lỗi PHẢI
  chỉ ra đúng khối và dây.
- **FR-037**: Lúc lượt chạy bắt đầu, nếu runtime của **bất kỳ** khối Agent nào offline thì lượt chạy PHẢI là *bỏ qua* với lý do
  nêu khối ấy; không khối nào chạy. Runtime rớt giữa chừng thì khối đang chạy hỏng và lượt chạy hỏng.
- **FR-038**: Khối **Rẽ nhánh bằng LLM** PHẢI:
  - Có từ 2 đến 8 nhánh. Mỗi nhánh có một tên (cũng là tên cửa ra, duy nhất trong khối, trừ `else` và `none`) và một mô tả không bắt buộc. Luôn
    có thêm cửa ra *Khác*.
  - Chạy một lượt agent trên runtime của khối (cùng luật FR-031, không có skill), với câu hỏi bằng tiếng Anh liệt kê các
    nhánh và mô tả, bảo agent chỉ trả tên một nhánh. Người dùng thêm được hướng dẫn riêng vào sau câu hỏi.
  - Chuyển chữ vào **nguyên vẹn** sang đúng một cửa ra: nhánh có tên trùng câu trả lời của agent (không phân biệt hoa
    thường, bỏ dấu nháy và dấu chấm cuối), hoặc *Khác* khi agent trả tên không có hay trả lời tự do. Các nhánh không được
    chọn ghi *không chạy tới* (FR-035). Agent trả lời lệch **không** làm khối hỏng; lượt agent tự hỏng thì khối hỏng.
  - Cho xem nhánh đã chọn và câu trả lời gốc của agent ở chi tiết lượt chạy.
  - Tính như một khối Agent ở FR-036 (bật chỉ được khi runtime dùng được) và FR-037 (runtime offline thì lượt chạy *bỏ
    qua*).
- **FR-039**: Khối Agent PHẢI có chế độ **Ra dữ liệu có cấu trúc**:
  - Người dùng khai 1–20 trường, mỗi trường có tên, kiểu (chữ, số, đúng/sai), cờ *danh sách*, mô tả và cờ *bắt buộc*. Cửa
    ra của khối đổi từ chữ sang JSON.
  - Khung prompt (tiếng Anh) bảo agent chỉ trả **một** đối tượng JSON đúng các trường ấy.
  - Câu trả lời PHẢI được kiểm trước khi đi tiếp: đọc được JSON, đủ trường bắt buộc, đúng kiểu; trường không khai bị bỏ.
    Sai thì khối hỏng với lý do nêu đúng trường sai, không thử lại (mỗi lần thử là một lượt agent đầy đủ).
  - Bảng khối có mục *Ra dữ liệu có cấu trúc* thêm sẵn một khối Agent ở chế độ này.

**Kích hoạt theo lịch**

- **FR-040**: Chế độ theo lịch PHẢI nhận một lịch dạng cron 5 trường (không có giây) kèm múi giờ IANA. Giao diện PHẢI có cách
  chọn nhanh (giờ, ngày trong tuần) cho người không viết cron, và PHẢI xem trước ít nhất 5 lần chạy kế tiếp trước khi lưu.
- **FR-041**: Lịch PHẢI kích hoạt trong vòng 1 phút quanh giờ đã định. Giờ lỡ vì server tắt KHÔNG được chạy bù; mỗi
  automation lỡ giờ ghi một dòng *đã lỡ*.

**Kích hoạt theo webhook (chỉ chiều vào)**

- **FR-050**: Chế độ webhook PHẢI sinh một **URL riêng** chứa token cho automation. Giao diện che token mặc định; chép được mà
  không cần hiện; chỉ người quản automation (FR-060) xem được URL đầy đủ. Có nút **Đổi URL**: URL cũ thôi dùng được ngay.
- **FR-051**: Webhook PHẢI nhận thân JSON (object hoặc mảng) tối đa 256 KiB, và trả lời **ngay khi nhận** (không chờ lượt
  chạy xong), theo bảng của Multica:

  | Tình huống | Phản hồi |
  |---|---|
  | Nhận và tạo lượt chạy (hay xếp hàng) | 200 *accepted*, kèm mã lượt nhận và mã lượt chạy |
  | Nhận nhưng bỏ qua lượt chạy (runtime offline, hàng đợi đầy theo FR-052) | 200 *skipped*, kèm mã lý do |
  | Automation tạm dừng hay event bị lọc | 200 *ignored*, kèm mã lý do |
  | Khoá chống trùng đã gặp | 200 *duplicate*, kèm mã lượt nhận cũ |
  | Thân rỗng, không phải JSON, không phải object hay mảng | 400 |
  | Có signing secret mà thiếu hay sai chữ ký | 401 *rejected* |
  | Token sai, đã đổi, automation không ở chế độ webhook, hay đã lưu trữ (FR-064) | 404 |
  | Thân quá 256 KiB | 413 |
  | Quá trần tốc độ | 429, kèm thời gian nên thử lại |

- **FR-052**: Lượt chạy từ webhook (và từ API chạy, FR-043) đến khi automation đang có lượt chạy PHẢI **xếp hàng** và chạy lần
  lượt. Hàng có trần (bước plan chốt); đầy thì *skipped* với lý do *hàng đợi đầy*.
- **FR-053**: Chống trùng PHẢI theo `Idempotency-Key`, và với GitHub theo `X-GitHub-Delivery`. Không có khoá ổn định thì
  Armarius không hứa chỉ chạy một lần.
- **FR-054**: Trigger PHẢI cho đặt **signing secret** không bắt buộc, kiểm chữ ký theo kiểu GitHub (HMAC-SHA256 của thân).
- **FR-055**: Trigger PHẢI cho đặt **bộ lọc event**: mỗi dòng một tên event kèm danh sách action không bắt buộc; khớp một dòng
  là chạy; không có dòng nào thì nhận mọi event. Event và action suy ra theo đúng thứ tự của Multica: trường `event` trong
  thân → `X-GitHub-Event` ghép `action` trong thân → `X-Gitlab-Event` → `X-Event-Type` → trường `event`, `type`, `action`
  trong thân → `webhook.received`.
- **FR-056**: Mỗi **lượt nhận** PHẢI được ghi: lúc nhận, event và action suy ra, kết quả kiểm chữ ký, khoá chống trùng,
  phản hồi đã trả, lượt chạy sinh ra (nếu có), payload. Lượt nhận đã xử lý xong PHẢI **phát lại** được thành lượt nhận mới và
  lượt chạy mới, không sửa bản ghi cũ; lượt nhận sai chữ ký thì không phát lại được; phát lại không qua chống trùng.

**API chạy Workflow (lấy plain text)**

- **FR-042**: Workflow PHẢI có công tắc **API chạy**, mặc định tắt, độc lập với chế độ kích hoạt. Bật thì sinh một **khoá API**
  riêng của workflow ấy, che mặc định, đổi được (khoá cũ thôi dùng ngay). Khoá của workflow này KHÔNG gọi được workflow
  khác; không có khoá cá nhân dùng chung cho nhiều workflow. Tắt thì mọi lời gọi nhận *không tìm thấy*.
- **FR-043**: Một lời gọi API chạy PHẢI nhận chữ đầu vào, chạy workflow với chữ ấy vào khối Đầu vào, **chờ chạy xong** rồi
  trả chữ của khối Đầu ra; người gọi xin được dạng plain text (thân chỉ có chữ ấy) hoặc dạng có cấu trúc (chữ, mã lượt chạy,
  trạng thái). Chờ quá thời gian tối đa (bước plan chốt) thì trả mã lượt chạy và trạng thái *đang chạy*.
- **FR-044**: PHẢI có cách lấy trạng thái và chữ kết quả của một lượt chạy theo mã của nó, bằng cùng khoá API.
- **FR-045**: Lượt chạy hỏng hay bị bỏ qua PHẢI được API báo là hỏng hay bỏ qua kèm mã lý do; KHÔNG được trả chữ rỗng như thể
  thành công.
- **FR-046**: Lượt chạy qua API PHẢI ghi trong lịch sử với nguồn *API* như mọi lượt chạy khác.

**Lượt chạy, log, kết quả**

- **FR-070**: Mỗi **lượt chạy** PHẢI ghi: nguồn kích hoạt (lịch, webhook, chạy tay, phát lại, API), người khởi động nếu có, dữ
  liệu kích hoạt, lúc bắt đầu và kết thúc, trạng thái (*đang chờ*, *đang chạy*, *xong*, *hỏng*, *bỏ qua*, *huỷ*), mã lý do
  kèm tham số khi hỏng hay bỏ qua (Hiến pháp VII), và chữ kết quả.
- **FR-071**: Chi tiết lượt chạy Basic PHẢI có log của agent như log lượt chạy hiện có. Chi tiết lượt chạy Workflow PHẢI có,
  cho từng khối: trạng thái, chữ vào, chữ ra, và log của agent với khối Agent.
- **FR-072**: Trạng thái lượt chạy, log, và trạng thái từng khối PHẢI được đẩy về giao diện theo thời gian thực; giao diện
  KHÔNG ĐƯỢC hỏi-vòng (Hiến pháp IV).
- **FR-073**: Người quản automation PHẢI **huỷ** được lượt chạy đang chờ hay đang chạy.
- **FR-074**: Lịch sử lượt chạy và lượt nhận PHẢI được giữ, kể cả khi automation vào lưu trữ.
- **FR-075**: Lượt chạy của automation PHẢI đi qua cùng hợp đồng adapter và cùng trần lượt chạy của máy như mọi lượt chạy
  khác; tầng nghiệp vụ không rẽ nhánh theo loại runtime (Hiến pháp III).
- **FR-076**: Mỗi lượt chạy kết thúc ở trạng thái *xong*, *hỏng* hay *bỏ qua* PHẢI gửi **người tạo** automation một thư Hộp
  thư bình thường, nêu tên automation, nguồn kích hoạt, trạng thái, và mã lý do kèm tham số khi hỏng hay bỏ qua (Hiến pháp
  VII). Bấm vào thư PHẢI mở chi tiết của automation ấy, tại đúng lượt chạy đó. Lượt chạy do người dùng tự huỷ (FR-073) không
  sinh thư. Sau khi owner nhận lại automation (FR-062), thư đi tới người tạo mới.

**Quyền và vòng đời**

- **FR-060**: Mọi thành viên workspace (owner, coordinator, member) PHẢI tạo được automation (y Multica). **Người quản** một
  automation là người tạo nó và các owner của workspace: chỉ họ sửa, chạy, huỷ lượt chạy, tạm dừng, lưu trữ, xem URL
  webhook và khoá API.
- **FR-060a**: Mỗi automation PHẢI có **mức hiển thị** do **người tạo** đặt: *chỉ mình tôi* (mặc định) hoặc *cả workspace xem
  được*. Ở mức *chỉ mình tôi*, ngoài người quản thì ai cũng nhận *không tìm thấy*. Ở mức *cả workspace xem được*, mọi thành
  viên thấy automation trong danh sách và xem được cấu hình (trừ URL webhook, khoá API, signing secret), lịch sử lượt chạy,
  lượt nhận, log và kết quả; mọi thao tác ở FR-060 vẫn chỉ người quản làm được, server từ chối cả khi giao diện bị bỏ qua.
  Đổi về *chỉ mình tôi* có hiệu lực ngay, kể cả với luồng sự kiện đang mở của người xem.
- **FR-061**: Mọi truy cập chéo workspace (trang, lượt chạy, URL webhook, khoá API) PHẢI nhận *không tìm thấy* (Hiến pháp I).
- **FR-062**: Khi người tạo bị gỡ khỏi workspace hay tự rời (FR-016 của đặc tả 005): automation của họ PHẢI tạm dừng
  (webhook trả *ignored*, API chạy từ chối như với mọi automation tạm dừng), và mọi lượt đang xếp hàng lẫn đang chạy bị huỷ với
  lý do *người tạo đã rời*. Owner PHẢI **nhận lại** được (chuyển người tạo sang mình, giữ cấu hình và lịch sử) rồi chọn lại runtime
  nếu cần. Nhận lại PHẢI đổi URL webhook và khoá API: giá trị cũ, mà người đã rời có thể còn giữ, nhận *không tìm thấy* ngay.
- **FR-063**: Khi một máy rời workspace hay bị gỡ, automation dùng runtime của máy ấy PHẢI hiện cảnh báo cần chọn runtime khác;
  lượt chạy sau ghi *bỏ qua, runtime không còn*.
- **FR-064**: Xoá automation PHẢI là đưa vào lưu trữ: không còn kích hoạt nào chạy, URL webhook và khoá API thôi dùng được
  ngay, lịch sử giữ nguyên.
- **FR-065**: Armarius PHẢI tự tạm dừng automation khi 7 ngày qua có ít nhất 50 lượt chạy kết thúc (xong hoặc hỏng) và từ 90%
  là hỏng, rồi gửi người tạo một thư trong Hộp thư (y Multica). Bật lại do người quản làm tay.

**Ngôn ngữ**

- **FR-080**: Mọi chữ giao diện của tính năng PHẢI đi qua i18n, tiếng Việt đủ dấu (Hiến pháp VI). Khung chữ hệ thống gửi agent
  PHẢI bằng tiếng Anh; prompt, khuôn Mẫu chữ và chữ đầu vào giữ nguyên thứ tiếng người viết (Hiến pháp VII).

### Key Entities

- **Automation**: một việc tự chạy của workspace. Có tên, dạng (Basic hay Workflow), người tạo, chế độ kích hoạt, trạng thái
  (*đang bật*, *tạm dừng*, *lưu trữ*), mức hiển thị (*chỉ mình tôi*, *cả workspace xem được*), múi giờ. Không thuộc dự án nào.
- **Cấu hình chạy**: runtime, danh sách skill, prompt. Là một phần của automation Basic, hay của một khối Agent trong
  Workflow; không phải agent, không có trong đội agent.
- **Đồ thị Workflow**: các khối (loại, cấu hình, vị trí trên canvas) và các dây nối cửa ra với cửa vào; có bản nháp và bản đang
  bật.
- **Trigger lịch**: biểu thức cron và múi giờ.
- **Trigger webhook**: token (đổi được), signing secret không bắt buộc, bộ lọc event.
- **Khoá API chạy**: thuộc một Workflow; bật tắt và đổi được.
- **Lượt nhận webhook**: một yêu cầu bên ngoài gửi vào, với event suy ra, kết quả kiểm, phản hồi, lượt chạy sinh ra.
- **Tệp kết quả**: tệp agent của automation Basic nộp lên trong một lượt chạy; thuộc đúng lượt chạy ấy, nằm trong kho hiện vật.
- **Lượt chạy**: một lần automation chạy, với nguồn, dữ liệu kích hoạt, trạng thái, mã lý do, chữ kết quả, tệp kết quả (Basic); với Workflow thêm
  kết quả từng khối.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Một người vận hành chưa từng dùng tính năng tạo được automation Basic chạy theo lịch và thấy kết quả lượt chạy
  thử đầu tiên trong vòng 5 phút, không tính thời gian agent làm việc.
- **SC-002**: 99% lượt kích hoạt theo lịch bắt đầu trong vòng 1 phút quanh giờ đã định, khi server và máy đều online.
- **SC-003**: Webhook trả lời trong vòng 2 giây ở 95% lượt nhận, kể cả khi lượt chạy kéo dài nhiều phút.
- **SC-004**: Gửi lại cùng một lượt nhận có khoá chống trùng 10 lần thì có đúng 1 lượt chạy.
- **SC-005**: Đổi URL webhook hay khoá API thì 100% yêu cầu dùng giá trị cũ, gửi từ ngay sau lúc đổi, nhận *không tìm thấy*.
- **SC-006**: Một người dựng được workflow 6–10 khối có rẽ nhánh và vòng lặp trong 15 phút; 100% workflow không hợp lệ theo
  FR-036 bị chặn bật và chỉ ra đúng chỗ lỗi.
- **SC-007**: Chữ API chạy trả về giống hệt từng ký tự với chữ giao diện hiện ở cùng lượt chạy.
- **SC-008**: Ở mọi đường (giao diện, API), coordinator hay member không đặt được automation lên runtime trên máy của người
  khác; người không quản automation không sửa, chạy hay xem được URL hay khoá của nó, và không thấy nó khi mức hiển thị là
  *chỉ mình tôi*.
- **SC-009**: Trạng thái lượt chạy và trạng thái từng khối trên giao diện đổi trong vòng 2 giây sau khi đổi trên server, không
  tải lại trang.

## Assumptions

- **Phạm vi người dùng**: tính năng cho người vận hành trong workspace; không có trang công khai cho người ngoài workspace,
  ngoài URL webhook và API chạy.
- **Mức hiển thị có hai nấc** (FR-060a), giống mức *chỉ mình tôi* / *cả workspace* của agent. Chưa có nấc *vài người cụ thể*;
  thêm sau nếu cần.
- **Một lịch mỗi automation**. Multica cho nhiều lịch; ở đây một biểu thức cron đủ cho việc nhỏ. Cần hai giờ khác nhau thì
  dùng cron phức hơn hoặc hai automation.
- **API chạy chỉ cho Workflow** theo lời người chủ (*"Riêng với workflow..."*). Basic xem kết quả trên giao diện. Thêm API chạy
  cho Basic về sau là việc nhỏ vì dùng chung lượt chạy.
- **Không chạy bù** giờ lỡ, **không tự thử lại** lượt hỏng (y *Run only* của Multica): lịch kế tiếp vẫn chạy như thường.
- **Mỗi lượt chạy là một phiên mới** của agent CLI trên runtime đã chọn: không nhớ gì từ lượt trước. Muốn so với hôm qua thì
  prompt bảo nó đọc lại qua skill.
- **Khối Agent là một lượt chạy agent CLI đầy đủ**, không phải một lời gọi LLM nhẹ: chậm và tốn quota hơn khối LLM của Langflow.
  Đây là cái giá của việc dùng runtime Armarius đã hỗ trợ làm bộ não.
- **Lịch sử giữ mãi** trong bản đầu; chính sách dọn dẹp để sau.
- **Thư cho mọi lượt chạy** (FR-076) không có công tắc tắt ở bản đầu. Automation chạy dày (webhook dồn dập, cron mỗi vài phút)
  sẽ sinh nhiều thư; nếu thành phiền thì thêm tuỳ chọn báo sau.
- **Phụ thuộc**: đặc tả 005 (vai trò, chủ máy, FR-025–027, gỡ thành viên); đặc tả 002 (daemon, runtime, trần lượt chạy của
  máy); Skill Shop đang có; kênh sự kiện đẩy đang có; Hộp thư đang có.
- **Ngoài phạm vi**: khối gọi ra ngoài (HTTP, web, tệp, cơ sở dữ liệu, chạy mã), webhook chiều ra, chế độ tạo đầu việc trong
  dự án, chat với workflow, workflow lồng workflow, kích hoạt theo sự kiện bên trong Armarius, mẫu automation dựng sẵn.
