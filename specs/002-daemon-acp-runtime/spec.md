# Feature Specification: Daemon tại máy người dùng và chuẩn ACP để nói chuyện với agent

**Feature Branch**: `002-daemon-acp-runtime`

**Created**: 2026-08-20

**Status**: Draft — ba điểm phạm vi đã chốt 2026-08-21; sẵn sàng cho `/speckit-plan`

**Input**: User description: "oke, du học thế đủ rồi, đến giờ kế thừa nào, tôi muốn 1 tính năng tương tự như họ trong việc giao tiếp với các agent, đó là tôi muốn mình cũng sẽ build daemon và sử dụng chuẩn ACP để giao tiếp (hình như thế)"

---

## Bối cảnh: vì sao mở đặc tả này

Hôm nay Armarius nói chuyện với agent qua **một cổng ngoài duy nhất** — một gateway chạy sẵn ở đâu đó, và
Armarius gửi lời gọi dậy vào đó. Hệ quả:

- Thêm một loại agent mới là phải có gateway tương ứng. Thực tế chỉ có **đúng một** loại chạy được.
- Armarius **không nhìn thấy chỗ agent làm việc**. Agent làm ở đâu, sinh ra file gì, để lại thứ gì — hệ
  thống không biết. Đây chính là căn bệnh Điều II của Hiến pháp cấm: *"agent làm xong nhưng để kết quả ở
  máy nó"*. Hôm nay ta chỉ **chặn** được nó ở cổng Done, chứ chưa **giúp** agent đẩy được kết quả ra.
- Mọi thứ phụ thuộc sức khoẻ của một cổng ngoài mà ta không sở hữu.

Tính năng này đổi chặng dưới cùng: thay vì gọi vào một cổng ngoài, Armarius phát việc xuống một **daemon
chạy trên máy của chính người mời agent**, và daemon là bên khởi chạy agent CLI ngay tại đó.

**Không đổi**: bốn tác nhân, vòng đời đầu việc, các cổng chuyển trạng thái, luật động cơ đẩy, thang phục
hồi ba mức. Đặc tả này chỉ thay **cách Armarius nói chuyện với agent**, không thay các luật vận hành.

---

## Clarifications

### Session 2026-08-21

- Q: Nội dung mà công cụ trả về cho agent (ví dụ agent đọc một file thì kết quả là toàn bộ nội dung file)
  có được phép đi lên server Armarius không? → A: Không. Ghi **toàn văn tham số** gọi công cụ, nhưng
  **chỉ ghi rút gọn kết quả** công cụ trả về; toàn văn kết quả ở lại trên máy người dùng.
- Q: Khi một máy còn sống nhưng đã chạm trần số lượt chạy đồng thời, đầu việc thứ N+1 bám vào động cơ đẩy
  nào? → A: Dùng lại **động cơ số 2 — đã hẹn một lần đánh thức**. Không thêm động cơ thứ bảy; mã lý do gọi
  dậy mang thông tin đang chờ chỗ trống. **⚠ ĐÃ BỊ THAY ngày 2026-08-22** — xem mục cuối phần này: động cơ
  đúng là **số 5**, và không có timeout.
- Q: Những agent đã mời theo đường cổng ngoài cũ thì ra sao sau khi đường ấy bị gỡ? → A: **Xoá sạch, coi
  như cổng cũ chưa từng tồn tại.** Hệ thống chưa chạy thật nên không có dữ liệu cần giữ; không viết luật
  chuyển đổi, không giữ tương thích ngược.
- Q: Lần gọi dậy thứ hai của cùng một đầu việc dùng lại thư mục làm việc cũ hay được cấp thư mục trắng mới?
  → A: **Dùng lại thư mục cũ.** Thư mục làm việc tính theo **đầu việc**, không theo lượt chạy — trùng đúng
  ranh giới của phiên, vì phần lớn agent CLI gắn phiên vào chính thư mục đã mở phiên.
- Q: Đẩy hiện vật hỏng giữa chừng thì đẩy lại được hay phải chạy lại cả lượt? → A: **Đẩy lại được, không
  giới hạn số lần.** Công cụ công bố phải chịu được gọi lặp — cùng một thứ công bố hai lần không đẻ ra hai
  hiện vật; đầu việc giữ động cơ đẩy sống trong lúc chưa xong.
- Q: Bốn chỗ hở `/speckit-analyze` tìm ra thì xử thế nào? → A (2026-08-22): **(1)** bỏ ký ức dài hạn khỏi
  khái niệm nền, làm y hệt Multica theo từng CLI; **(2)** *đang chờ máy rảnh* là **trạng thái hiện lên màn
  hình, KHÔNG có timeout** — đổi từ động cơ số 2 sang **động cơ số 5**, vì thứ chặn nó đã có đồng hồ riêng;
  **(3)** dọn thư mục làm việc **theo thời gian**, không có tin báo, đúng cách Multica; **(4)** ngưỡng im
  lặng **10 phút**, đếm từ sự kiện gần nhất, không giới hạn tổng thời gian chạy.
- Q: Daemon lấy việc bằng cách nào, và có đụng luật đình trệ với động cơ đẩy không? → A: Daemon **xin**,
  server **đưa**. Ba lớp tách bạch: push là đường chính, poll là **fallback** khi push không tới nơi, cờ
  đình trệ là lớp cuối. Tin đẩy chỉ là tín hiệu "có việc, đi hỏi đi", KHÔNG bao giờ là lệnh chạy. Poll KHÔNG đánh dấu
  gì về sống chết.
- Q: Thêm trạng thái "đã có máy nhận" thì đụng gì? → A: Không thêm động cơ đẩy mới — nó nằm trong động cơ
  số 2. Nhưng động cơ số 1 phải bật **lúc máy nhận**, không phải lúc agent nhả chữ đầu tiên, và đồng hồ của
  động cơ số 2 phải đặt lại tại thời điểm ấy.
- Q: Token thì làm thế nào? → A: **Chép nguyên Multica**, hai loại tách biệt — token của daemon do người
  tạo lúc cài, token của lượt chạy do server tự đúc lúc trao việc. Lỗi nào Multica chưa giải thì ta cũng
  chưa giải, **trừ** chỗ xung đột với luật của mình: token bị thu hồi phải xếp là lỗi cần người xử, không
  được tiêu ngân sách tự phục hồi.

### Session 2026-08-25

Người chủ chốt sau khi đối chiếu trực tiếp với mô hình agent của Multica (`multica-ai/multica`, tài liệu
`apps/docs/content/docs/agents-create.mdx` và kiểu dữ liệu `packages/core/types/agent.ts`).

- Q: Luồng thêm agent hiện tại bắt nhập gateway url + api key rồi gửi lời mời. Giữ hay bỏ? → A: **Bỏ
  hẳn.** Thay bằng **đúng mô hình agent của Multica**: đặt tên, viết instructions, gắn skill, chọn chỗ làm.
  Chỉ thế thôi. Không probe gateway, không setup prompt, không mint agent token lúc tạo.
- Q: Hai agent trùng tên trong một workspace thì sao? → A: **Cấm trùng.** Trước nay không kiểm chỉ vì
  không điều khoản nào nói, mà "trong một workspace có hai agent cùng tên thì biết gọi ai".
- Q: Có cho chọn model và thinking level như Multica không? → A: **Có.** Đã có daemon giống Multica thì
  phải chọn được.
- Q: Multica cho buộc lại agent sang runtime khác khi runtime cũ chết; FR-007 của ta nói mối buộc không
  đổi được. Theo ai? → A: **Tạm giữ nguyên không đổi được.** Chỉ thêm agent, không đổi chỗ làm của agent
  đã có. Tính tiếp sau.
- Q: Bỏ role theo dự án, chỉ giữ agent ở tầng workspace có đủ instructions và skill, rồi thêm thẳng agent
  vào dự án — được không? → A: **Được, làm luôn.** Role theo dự án **làm loãng skill**, và khi instructions
  đã nằm trên agent thì role chỉ là chỗ chép lại. **Hiến pháp sửa theo** — Điều V viết lại, lên phiên bản
  2.0.0 ngày 2026-08-25. **Giữ nguyên Trưởng dự án.**
- Q: Màn hình "Thiết lập bằng Tác nhân" đang gọi Tác nhân Không gian qua gateway rồi đứng đợi trả lời; bỏ
  gateway thì nó gãy. Xử sao? → A: **Làm lại phần bên dưới, giữ nguyên phần người dùng thấy.** Người chủ
  nói thẳng: *"lúc đó tao chat với workspace agent, chấm hết"*. Đây là luật chung cho cả đợt, không riêng
  màn hình này — xem FR-040b.

### Session 2026-08-29

Người chủ hỏi thẳng: *"cho tôi kịch bản mà khiến bạn bắt buộc phải dùng 2 token"*, và *"Multica làm như
nào?"*. Nền đối chiếu: [research-multica-daemon.md](research-multica-daemon.md) §6 và §7.

- Q: Agent gọi ngược về Armarius bằng gì? Hôm nay tờ hướng dẫn dạy nó tự viết lời gọi mạng kèm **token
  sống lâu** — thứ FR-014a không chừa chỗ cho. → A: **Một thứ, hai mặt.** Một lệnh gọi được từ dòng lệnh
  (nền, vì mọi agent CLI đều chạy được một lệnh), và **chính thứ ấy** nói giao thức nạp công cụ qua luồng
  chuẩn cho CLI nào biết nạp. Đúng cách Multica làm — công cụ đi theo đầu việc, không cài vào máy.
- Q: Vì sao bắt buộc phải hai token? → A: **token của máy nói thay cả cái máy.** Hai kịch bản:
  (1) một máy phục vụ nhiều agent (FR-007a), nên agent cầm token máy thì gọi ngược về ký được tên agent
  bên cạnh và ghi sang dự án nó không có phần — Điều I bị phá từ bên trong, và không lối nào phân biệt
  được vì token ấy không mang tên ai; (2) thư mục làm việc dùng chung cho mọi lượt của một đầu việc
  (FR-010), nên agent chép token ra một tệp ở lượt đầu là giữ chìa khoá cả cái máy, không hạn — còn token
  lượt chạy thì lượt sau đọc lên chỉ còn một chuỗi chết. Multica ngã đúng chỗ này rồi mới đặt luật
  (MUL-3292, đã ghi ở FR-014c).
- Q: Một lượt chạy được chạm tới đâu — chỉ đầu việc của nó, hay cả dự án chứa đầu việc ấy? → A: **bộ công
  cụ cấp cho lượt ấy chính là phạm vi** (FR-013d). Không phải một bảng quyền tra lúc gọi: Multica trả lời
  câu này bằng cấu trúc, và cấu trúc ấy hợp với ta vì bảng lượt chạy **đã có sẵn hai cấp** — cấp đầu việc
  và cấp dự án — cùng bảy cớ gọi dậy cấp dự án đã tồn tại từ đặc tả 001.
- Q: Hai lối onboarding (Tác nhân Không gian hỏi–đáp lúc dựng đội) không thuộc lượt chạy nào thì xác thực
  bằng gì? → A: **nó cũng là một lượt chạy** — cấp workspace, không đầu việc, không dự án, vì lúc ấy dự án
  chưa tồn tại (FR-040c). Nhờ vậy FR-014a giữ nguyên đúng hai loại token.

### Session 2026-09-28

Sau khi `gemini` không mở được buổi phỏng vấn trên môi trường mới, và `codex` chạy thật thì dừng ở chỗ xin
phép. Nền đối chiếu: [research.md](research.md) §14.

- Q: Giữ `gemini` CLI không, và có thêm Antigravity (`agy`) — thứ Google đưa cho tài khoản cá nhân thay
  cho `gemini` — không? → A: **Giữ `gemini` CLI, không thêm Antigravity.**
- Q: `gemini` chạy qua ACP hay chạy một lần mỗi lượt như Claude Code? → A: **Chạy một lần mỗi lượt**
  (FR-039f). Đăng nhập là việc của người vận hành: hệ thống giả định môi trường của họ đã sẵn sàng.
- Q: Agent dừng giữa lượt để xin phép làm một việc, mà không có ai ngồi đó để cho phép. Daemon trả lời thế
  nào — từ chối tất cả, đồng ý tất cả, hay chỉ đồng ý công cụ của Armarius? → A: **Đồng ý tất cả.** Thay
  cho luật từ chối trước đây (FR-013b). Chỉ đồng ý công cụ của Armarius là không đủ: `codex` gửi câu hỏi
  phỏng vấn bằng một **lệnh shell** chứ không bằng công cụ MCP, nên đường ấy vẫn từ chối đúng lời xin cần
  cho qua.
- Q: Agent hỏi người dùng một câu giữa lượt (kiểu hộp thoại `ask_user` trong IDE) thì sao — daemon có
  chuyển câu hỏi lên màn hình rồi chờ không? → A: **Không chờ giữa lượt.** Tắt công cụ hỏi-tại-chỗ của CLI;
  agent hỏi qua kênh của Armarius, kết thúc lượt, người dùng trả lời rồi agent được gọi dậy ở lượt sau —
  giống chat (FR-013b).
- Q: Báo trước cho người dùng ở đâu, dài cỡ nào? → A: **Một dòng cảnh báo** trên trang phê duyệt nối máy và
  trong tài liệu.
- Q: Với Codex, "đồng ý tất cả" có gồm cả tắt sandbox (mở thread không hỏi, không sandbox) không? → A:
  **Không.** Chế độ duyệt và sandbox để nguyên theo thiết lập Codex của người vận hành; daemon chỉ trả
  `accept` cho mọi lời xin tới được nó (FR-013b).
- Q: Mỗi lần chạy daemon phải giữ một terminal mở và chạy lại bằng tay — có chế độ chạy nền không? → A:
  **Có, mặc định.** `start` chạy nền, ghi log ra file; `-foreground` để chạy trong terminal hoặc dưới bộ
  quản dịch vụ; `stop` để dừng (FR-008m).
- Q: Daemon có tự cập nhật phiên bản không? → A: **Có, mặc định bật** — hỏi bản phát hành mới nhất định kỳ,
  chỉ nâng cấp và khởi động lại lúc rảnh, và cũng tự khởi động lại khi binary trên đĩa đã được thay; tắt được
  trong file cấu hình (FR-008n).

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Cắm một cái máy vào workspace rồi giao được việc thật (Priority: P1)

Người mời agent cài daemon lên máy của mình, đăng nhập vào workspace, và daemon tự dò xem máy đó có sẵn
những agent CLI nào. Mỗi cái tìm được trở thành một **chỗ làm** đăng ký với Armarius. Từ lúc đó, đầu việc
giao cho agent ấy được phát xuống máy đó, agent chạy tại chỗ, và diễn biến hiện lên màn hình theo dõi
gần như tức thời.

**Why this priority**: Không có bước này thì không có gì cả. Đây là toàn bộ giá trị mới: agent chạy **trên
máy của người sở hữu nó**, mã nguồn và dữ liệu không rời máy, và Armarius nhìn thấy chỗ nó làm việc.

**Independent Test**: Cài daemon lên một máy có sẵn một agent CLI, mời agent đó vào một dự án, tạo một đầu
việc, giao cho nó. Kiểm chứng: đầu việc chuyển sang đang làm, diễn biến chạy hiện lên màn hình, và khi
xong thì đầu việc rời trạng thái đang làm.

**Acceptance Scenarios**:

1. **Given** một máy đã cài daemon và có ít nhất một agent CLI, **When** người dùng đăng nhập daemon vào
   workspace, **Then** mỗi agent CLI dò được xuất hiện thành một chỗ làm ở trạng thái sẵn sàng, kèm tên
   máy để người dùng phân biệt.
2. **Given** một agent đã có chỗ làm sẵn sàng, **When** Trưởng dự án giao cho nó một đầu việc, **Then**
   daemon nhận việc trong vòng vài giây và khởi chạy agent CLI tương ứng.
3. **Given** một lượt chạy đang diễn ra, **When** agent sinh ra diễn biến (gọi công cụ, viết chữ, báo
   lỗi), **Then** diễn biến ấy hiện lên màn hình theo dõi mà người dùng không phải bấm tải lại.
4. **Given** một agent chưa có chỗ làm nào sẵn sàng, **When** hệ thống muốn giao việc cho nó, **Then** đầu
   việc **không** rơi vào khoảng lặng: nó đi vào đúng luồng offline đang có và người chủ thấy được lý do
   vì sao chưa chạy.
5. **Given** máy còn sống nhưng đã chạm trần số lượt chạy đồng thời, **When** hệ thống muốn giao thêm một
   đầu việc xuống máy ấy, **Then** đầu việc giữ **động cơ số 5 — đang bị chặn bởi việc khác**, màn hình
   hiện **"đang chờ máy rảnh"** phân biệt rõ với máy chết, và **không có đồng hồ nào đếm ngược** — máy rảnh
   thì poll của daemon tự nhặt.

---

### User Story 2 - Kết quả buộc phải rời khỏi máy trước khi được coi là nộp (Priority: P2)

Mỗi đầu việc có một thư mục làm việc riêng do daemon dựng, dùng chung cho mọi lượt chạy của đầu việc ấy —
đó là chỗ **nháp**, không phải kho. Muốn thứ
gì sống sót thì agent phải **tự công bố** nó lên kho hiện vật dùng chung bằng công cụ được cấp. Luật này
vừa **ghi trong tờ hướng dẫn** gửi agent, vừa **chặn ở tầng công cụ**: chưa có hiện vật thì không rời được
khỏi *đang làm*.

**Why this priority**: Đây là Điều II của Hiến pháp, và là đúng cái lỗi người chủ vừa gặp khi thử nghiệm
nền tảng khác: *"báo xong task nhưng file lưu ở local, không ai biết cả"*. Cổng chặn đã có; đợt này giữ
nguyên cổng ấy và bảo đảm nó vẫn đứng vững khi cách nói chuyện với agent đổi sang daemon.

**Independent Test**: Cho agent tạo một file trong thư mục làm việc rồi công bố nó. Kiểm chứng: hiện vật
tải về được từ giao diện và nội dung khớp. Rồi cho agent **không** công bố gì mà cố chuyển trạng thái: phải
bị chặn kèm lý do đọc được.

**Acceptance Scenarios**:

1. **Given** agent đã sinh ra thành phẩm trong thư mục làm việc, **When** nó công bố thành phẩm ấy bằng
   công cụ được cấp, **Then** đầu việc ghi nhận một hiện vật tải về được từ kho dùng chung.
2. **Given** agent chưa công bố hiện vật nào, **When** nó cố chuyển đầu việc rời khỏi *đang làm*, **Then**
   tầng công cụ **chặn**, trả lý do đọc được, và đầu việc vẫn giữ một động cơ đẩy sống.
3. **Given** thư mục làm việc bị thu hồi sau khi đầu việc khép lại, **When** người chủ mở lại đầu việc,
   **Then** hiện vật đã công bố vẫn còn nguyên và tải về được.
4. **Given** agent muốn biết mình đã tạo ra gì, **When** nó hỏi daemon, **Then** daemon liệt kê những thứ
   đã đổi trong thư mục làm việc — chỉ để agent biết mà công bố, **không** tự công bố hộ.

---

### User Story 3 - Gọi dậy lần sau thì nối đúng mạch cũ của đầu việc đó (Priority: P3)

Trong cùng một đầu việc, mọi lần gọi dậy đều nối lại **cùng một phiên** với agent, nên nó không phải đọc
lại từ đầu. Sang đầu việc khác là phiên khác. Khi vì lý do nào đó không nối lại được, hệ thống **nói thẳng
cho agent biết** rằng đây là bắt đầu lại, chứ không im lặng để nó tưởng mình vẫn nhớ.

**Why this priority**: Nó biến chuỗi lượt gọi dậy rời rạc thành một mạch làm việc liên tục. Không có nó,
mỗi lần gọi dậy agent phải dựng lại ngữ cảnh từ đầu — tốn và dễ lệch. Xếp sau P2 vì P2 là luật Hiến pháp,
còn cái này là chất lượng.

**Independent Test**: Gọi dậy hai lần trên cùng một đầu việc với hai lý do khác nhau; lần hai hỏi agent một
câu chỉ trả lời được nếu nó nhớ lần một. Rồi ép mất phiên và lặp lại: agent phải nhận được câu báo bắt đầu
lại.

**Acceptance Scenarios**:

1. **Given** một đầu việc đã có một lượt chạy xong, **When** đầu việc ấy được gọi dậy lần nữa, **Then**
   agent nối lại đúng phiên cũ và giữ được ngữ cảnh lần trước.
2. **Given** hai đầu việc khác nhau của cùng một agent, **When** cả hai cùng chạy, **Then** mỗi đầu việc
   một phiên riêng, không nhìn thấy nhau.
3. **Given** phiên cũ không nối lại được (agent CLI không hỗ trợ, phiên hỏng, hoặc đã quá hạn giữ),
   **When** đầu việc được gọi dậy, **Then** hệ thống mở phiên mới và **kèm một câu báo bằng tiếng Anh** nói
   rõ đây là bắt đầu lại và vì sao.
4. **Given** chỗ làm giữ phiên cũ đã bị dựng lại (máy cài lại daemon nên thành chỗ làm mới), **When** đầu
   việc được gọi dậy tiếp, **Then** hệ thống không giả vờ nối tiếp: nó mở phiên mới và báo như trên.

---

### User Story 4 - Thêm loại agent CLI mới mà không đụng tầng nghiệp vụ (Priority: P4)

Người vận hành thêm được một loại agent CLI mới mà không phải sửa tầng nghiệp vụ, không phải sửa luồng
đánh thức, không phải sửa các cổng trạng thái. Mọi khác biệt giữa các loại nằm gọn ở tầng dưới cùng.

**Why this priority**: Điều III của Hiến pháp. Xếp cuối vì với một loại agent đã có thì hệ vẫn chạy được —
nhưng nếu không dựng đúng ranh giới ngay từ đầu thì sau này gỡ rất đắt.

**Independent Test**: Chạy **cùng một đầu việc** trên hai loại agent CLI khác nhau. Kiểm chứng: hình dạng
diễn biến, cách nộp hiện vật, cách báo lỗi, và cách tính sống/chết **giống hệt nhau** ở tầng trên; và
không có dòng mã nào ở tầng nghiệp vụ rẽ nhánh theo tên loại agent.

**Acceptance Scenarios**:

1. **Given** hai loại agent CLI khác nhau, **When** giao cùng một đầu việc cho mỗi loại, **Then** tầng
   nghiệp vụ xử lý hai lượt chạy bằng đúng một đường mã.
2. **Given** một loại agent CLI không hỗ trợ một khả năng nào đó (ví dụ không nối lại được phiên),
   **When** hệ thống cần khả năng ấy, **Then** nó **hỏi khả năng** rồi hạ cấp có báo, chứ không đoán theo
   tên loại agent.

---

### User Story 5 - Ngồi một chỗ mà thấy hết agent đang làm gì (Priority: P2)

Người chủ mở một lượt chạy ra và đọc được những gì đã diễn ra: thông điệp hệ thống gửi cho agent, từng
lần agent gọi công cụ **kèm đầy đủ tham số**, **bản rút gọn** kết quả từng công cụ trả về, chữ agent sinh
ra, và lỗi nếu có. Xem được **trong lúc đang chạy**, và xem lại được sau khi xong. Không phải đăng nhập vào từng
máy, không phải mò log của từng agent CLI.

**Why this priority**: Đây là điều kiện cần để tin được đội agent. Không nhìn thấy agent làm gì thì không
gỡ được lỗi, không biết nó hiểu sai chỗ nào, và mọi kết luận đều là đoán. Ngang hàng US2 vì cùng là thứ
phải có trước khi giao việc thật.

**Independent Test**: Chạy một lượt có gọi ít nhất hai công cụ. Kiểm chứng: đọc lại được đúng thông điệp đã
gửi đi, đúng tham số của từng lần gọi, đúng kết quả trả về, đúng thứ tự; và trong lúc đang chạy thì các
dòng ấy hiện dần lên màn hình mà không phải tải lại.

**Acceptance Scenarios**:

1. **Given** một lượt chạy vừa bắt đầu, **When** người chủ mở nhật ký của nó, **Then** thấy được **toàn văn
   thông điệp** hệ thống đã gửi cho agent.
2. **Given** agent gọi một công cụ, **When** người chủ xem nhật ký, **Then** thấy tên công cụ, **đầy đủ tham
   số**, và **bản rút gọn kết quả trả về**, xếp đúng thứ tự đã xảy ra.
3. **Given** một lượt chạy đang diễn ra, **When** agent sinh thêm sự kiện, **Then** sự kiện ấy hiện lên màn
   hình đang mở mà người dùng không thao tác gì.
4. **Given** một agent CLI không lộ tham số công cụ, **When** người chủ xem nhật ký, **Then** chỗ ấy **ghi
   rõ là không lấy được và vì sao**, chứ không để trống như thể agent chẳng gọi gì.
5. **Given** một công cụ trả về kết quả rất lớn, **When** người chủ xem nhật ký, **Then** màn hình hiện bản
   rút gọn kèm **chỉ dấu là bản đầy đủ ở lại trên máy**, và màn hình không bị treo.
6. **Given** tham số một công cụ có chứa token, **When** sự kiện ấy rời khỏi máy người dùng, **Then** giá trị
   bí mật **đã bị che từ phía daemon**, không bao giờ tới server ở dạng nguyên bản.

---

### Edge Cases

- **Agent offline giữa lượt chạy.** Đầu việc còn động cơ đẩy nào, bao lâu thì coi là mất, ai gỡ — chạy
  đúng luồng offline đang có, không dựng luồng riêng.
- **Agent online lại sau khi đứt.** Đã có luật ở mục 4.4: lượt chạy hỏng giữa chừng thì coi như chết và
  gọi dậy lại từ hành động kế tiếp. Chuyện tầng dưới có nối lại được luồng hay không là tối ưu nội bộ.
- **Một máy nhận nhiều đầu việc cùng lúc.** Trần bao nhiêu thì đặt được; chạm trần thì đầu việc thứ N+1
  giữ **động cơ số 5** và hiện trạng thái *đang chờ máy rảnh*, **không có timeout** (chốt 2026-08-22).
  Không cần hẹn giờ thử lại: poll của daemon là cơ chế duy nhất.
- **Hai đầu việc của cùng một agent chạy song song.** Có giẫm lên nhau ở thư mục hay ở phiên không?
- **Agent CLI không có trên máy nữa** (bị gỡ, đổi đường dẫn) sau khi đã đăng ký chỗ làm.
- **Agent chạy rất lâu nhưng vẫn sống.** Phân biệt thế nào với treo? Ngưỡng có được đặt riêng cho từng
  loại agent CLI không?
- **Agent CLI dừng vì hết hạn mức nhà cung cấp.** Đây là lỗi cần người xử, không phải lỗi tạm — có bị tự
  gọi dậy lại vô ích không?
- **Đẩy hiện vật thất bại giữa chừng** (mất mạng, kho đầy). Đã chốt 2026-08-21: đẩy lại được không giới
  hạn, công cụ chịu được gọi lặp. Còn phải chốt ở bước lập kế hoạch: lấy gì làm dấu nhận dạng để biết hai
  lần công bố là cùng một thứ.
- **Thư mục làm việc bị người dùng xoá tay** khi đầu việc còn dở.
- **Nhiều daemon cùng đăng ký cho một agent** (người dùng cài trên hai máy). Ai nhận việc? Có nhận trùng
  không?
- **Token của daemon bị thu hồi** khi nó đang giữ một lượt chạy → đã chốt 2026-08-21: không có đường xử
  riêng, để luật động cơ đẩy bắt (FR-014e); riêng khâu phân loại lỗi thì phải đúng (FR-014f).
- **Nâng cấp daemon** khi đang có việc chạy dở.
- **Máy chạy daemon là Windows** — có ràng buộc nào không làm được (ví dụ quyền tạo liên kết tệp)?

---

## Requirements *(mandatory)*

### Nhóm A — Chỗ làm và vòng đời daemon

- **FR-001**: Hệ thống PHẢI cho phép một người cài và chạy daemon trên máy của mình rồi nối nó vào đúng
  một workspace bằng danh tính của người ấy.
  - **Thay bởi FR-006 tới FR-006e của đặc tả 004** (chốt 2026-11-26, người chủ, theo Multica): máy được nối cho
    **người**, phục vụ **mọi workspace** người ấy là thành viên, mỗi workspace một runtime riêng cho mỗi agent CLI,
    mặc định chỉ chủ máy đặt được agent lên. Luật áp cho mọi daemon, không riêng daemon trong app desktop. Gỡ máy
    (FR-001d) tách làm gỡ khỏi một workspace và gỡ hẳn máy.
- **FR-001b**: Nối máy PHẢI là **một lệnh**. Chạy `login` là daemon **tự mở trang phê duyệt**, với mã
  đã nằm sẵn trên địa chỉ, để người dùng không phải chép tám ký tự từ cửa sổ này sang cửa sổ khác.
  *Chốt 2026-09-07, người chủ: "sao ko được như multica daemon, chạy lệnh login vào server cái là mở 1
  cái auth… lại còn mở cái nối máy xong nhập mã device vào nữa, đã bảo là copy như thăng Multica rồi".*

  Ba ràng buộc:
  - **Địa chỉ mang mã theo.** Server là bên quyết định địa chỉ phê duyệt và những gì nó chở; daemon
    KHÔNG ĐƯỢC tự lắp một địa chỉ của riêng nó. Mã gồm chữ và số cộng một dấu gạch, nên nó đi trong
    query string không cần mã hoá gì.
  - **Bước bấm đồng ý KHÔNG ĐƯỢC bỏ cùng với bước gõ.** Đây là chỗ dừng lại và nói rõ. Cái mở ra là
    một *đường liên kết*, và đường liên kết là thứ người khác gửi cho người dùng được; nếu mở link là
    xong thì một mã lộ ra — trong log, trong ảnh chụp màn hình, trong một tin nhắn — trở thành một máy
    lạ vào thẳng workspace. Thứ chặn nó là **một người đọc hostname và không nhận ra**. Nên trang phê
    duyệt PHẢI hiện những gì máy tự khai, và khi mã đến từ đường liên kết chứ không phải do người dùng
    tự gõ thì PHẢI nói ra điều đó.
  - **Máy không mở được trang nào vẫn nối được y như cũ.** Không phải máy nào cũng có desktop —
    server qua SSH, container, máy không màn hình. Ở đó daemon in địa chỉ **kèm mã** ra, và PHẢI có
    đường tắt để không mở kể cả khi mở được.
  - **Địa chỉ ấy là dữ liệu vào, và phải được kiểm trước khi mở.** *Thêm 2026-09-07 sau review PR
    #266, và đây là lỗ chính PR ấy mở ra.* Trước đó `verify_url` chỉ được **in ra**, nên nó vô hại;
    biến nó thành đối số của một chương trình là mở một bề mặt tấn công mới. Hai ràng buộc, khép hai
    lớp khác nhau:
    - **Không một thứ mở trang nào được đi qua trình thông dịch dòng lệnh.** `cmd /c start` nhận cả
      dòng lệnh rồi **đọc lại nó như một script**, nên `&`, `|`, `^`, `%` là lệnh chứ không phải ký
      tự — mà phần escape đối số của Go biết dấu cách và dấu nháy, không biết mấy cái đó. Một địa chỉ
      kết thúc bằng `&calc.exe` là một lệnh thứ hai chạy trên máy người dùng. Đây là ràng buộc **cấu
      trúc**, và nó là lớp thật: mấy ký tự ấy hợp lệ trong URL, nên chặn bằng danh sách ký tự là chặn
      cả một phần lớn web thật.
    - **Chỉ mở `http` và `https`, và phải có tên máy chủ.** Thứ mở trang của desktop không chỉ hiện
      trang web: `file:` đọc đĩa, và trên Windows `FileProtocolHandler` được đưa đường dẫn tới một
      chương trình thì **chạy** nó. Địa chỉ không đạt thì PHẢI **từ chối cả việc in ra** — in ra là
      bảo người ta tự đi tới đúng chỗ mình vừa kết luận là không nên tới. KHÔNG ĐƯỢC đòi cùng máy chủ
      với `-server`: `-server` là API, đây là trang web, khác cổng và thường khác cả tên máy chủ.

  Ghi rõ điều **không** nằm trong đây: mã vẫn sống 10 phút và vẫn dùng một lần. Địa chỉ mang mã theo
  không làm mã dễ đoán hơn — nó chỉ đưa mã tới đúng người đang cầm máy ấy.

- **FR-001a**: Ba cửa của luồng nối máy PHẢI có trần số lần gọi (RFC 8628 §5.2). *Chốt 2026-09-02, T126a.*
  Ba ràng buộc, mỗi ràng buộc trả lời một mối lo khác nhau:
  - **Phía người dùng, chỉ tính lần trượt.** Hai cửa *tra cứu mã* và *duyệt mã* dùng **chung một** hạn
    mức cho mỗi người dùng, không phải mỗi cửa một hạn mức: nhìn rồi duyệt là **một** việc, chia đôi chỉ
    làm số lần đoán tăng gấp đôi. Lượt gọi trúng mã sống KHÔNG ĐƯỢC tính, nên người nối máy của chính
    mình không bao giờ bị chậm lại, còn người đọc mã từ một danh sách thì hết lượt ngay.
  - **Phía máy, hai trần.** Một trần cho **mỗi mã**, suy ra từ nhịp hỏi mà chính server phát cho daemon
    và tuổi thọ của mã — đặt thành một con số riêng thì nó lệch khỏi nhịp ấy lúc nào không hay. Một trần
    cho **cả cửa**, vì đây là cửa duy nhất không có giấy tờ gì đứng trước. Hai trần PHẢI trả về cùng một
    mã lỗi: nói cho người gọi biết họ đụng trần nào là nói về lưu lượng của người khác.
  - **429 là lời từ chối, không phải lần hỏng.** Daemon PHẢI đọc `Retry-After` rồi đợi, KHÔNG ĐƯỢC tính nó
    vào hạn mức *hỏng liên tiếp* rồi bỏ cuộc — cuộc nối vẫn còn sống nguyên.

  Ghi rõ điều **không** nằm trong đây: trần theo mã KHÔNG làm việc dò mã chậm lại, vì mỗi lần đoán là một
  mã khác và do đó là một suất mới. Thứ chặn người dò là trần của cả cửa, còn thứ làm việc dò trở nên vô
  nghĩa là entropy của mã và mười phút nó sống. Trần chỉ đặt giá cho cú gõ cửa.
- **FR-001c**: Mọi địa chỉ sản phẩm **đưa cho người dùng** PHẢI là địa chỉ dùng được **ở nơi nó
  đang được triển khai**, không phải địa chỉ của một cái máy tính nào đó. *Người chủ chốt
  2026-09-18: "tôi muốn là phải work theo kiểu ip:port vì sắp tới tôi deploy nội bộ là deploy ở 1
  web app và các người dùng khác sẽ vào đó để dùng".*

  Hai chỗ vi phạm luật này, và cùng một gốc — **đoán thay vì đọc**:

  - Địa chỉ phê duyệt máy là hằng số `http://localhost:3000` trong mã, và **không chỗ nào trong
    compose từng đặt nó**. Nên một cái máy nối vào bản triển khai ở `10.0.0.5:3000` được bảo đi phê
    duyệt ở *localhost của chính nó* — trên máy người khác thì địa chỉ ấy hoặc không có gì, hoặc là
    một sản phẩm khác.
  - Lệnh ở bước ba của màn ba bước tự **đổi cổng** địa chỉ đang mở sang `:8080`. Đúng với một tệp
    compose của người phát triển, và sai ở mọi nơi khác: bản triển khai thật phục vụ API **cùng
    origin** với giao diện, còn `:8080` thường không được mở ra ngoài.

  Cả hai lỗi đều **không hiện ra trên máy người phát triển**, vì ở đó localhost tình cờ đúng.

  Luật:

  - Địa chỉ phê duyệt PHẢI lấy từ **chính yêu cầu daemon vừa gọi**. Người dùng đã gõ nó vào
    `login -server …` và nó tới được server, nên nó là địa chỉ **chắc chắn dùng được** — còn giao
    diện nằm cùng origin ấy, vì proxy đặt `/auth`, `/v1`, `/agent`, `/daemon` cạnh giao diện.
  - Scheme PHẢI theo `X-Forwarded-Proto` khi có, để bản triển khai sau TLS không phát ra địa chỉ
    `http`. Chuỗi nhiều hop thì lấy hop đầu — đó là thứ browser đã nói.
  - Người vận hành PHẢI khai đè được, cho trường hợp giao diện thật sự ở origin khác API. Nhưng
    KHÔNG ĐƯỢC có **giá trị mặc định**: một mặc định cố định thì đúng ở đúng một cái máy.
  - Chỗ nào chỉ cho người dùng một lệnh có địa chỉ thì dùng **địa chỉ trang đang mở**, không đoán
    cổng. Họ đang nhìn vào nó, nên nó dùng được.
  - **Proxy PHẢI chuyển tiếp cả cổng.** Đo trên dịch vụ thật 2026-09-18 thì lòi ra lỗi thứ ba,
    không bắt được bằng bài kiểm ở tầng ứng dụng: nginx gửi tên máy đã **bỏ cổng**, nên một bản
    triển khai đọc ở `10.0.0.5:3000` tới được API dưới tên `10.0.0.5`, và địa chỉ phê duyệt dựng
    từ đó quay về thành `http://10.0.0.5/link` — một địa chỉ ở cổng 80 không phục vụ gì cả.

  Một ranh giới nói rõ để khỏi hiểu nhầm: **`/link` do giao diện phục vụ, cổng API không.** Nối
  daemon thẳng vào cổng API thì địa chỉ trả về trỏ đúng vào cổng ấy, và ở đó trang phê duyệt trả
  **404** — đo được 2026-09-18. Nên địa chỉ đưa cho daemon PHẢI là địa chỉ mở Armarius.

  Và cổng API **không phải chỉ có ở máy người phát triển** — sửa lại câu chữ sau review PR #275:
  compose mở nó ra `0.0.0.0` theo mặc định, nên trên LAN thật nó cũng với tới được. Điều đó không
  làm hỏng luật ở trên (địa chỉ quay về chỉ quay về đúng người đã gửi nó), nhưng nó có nghĩa là
  đường chọn sai **có thật** ở mọi nơi, nên tài liệu PHẢI nói thẳng rằng cổng API không mở được
  trang phê duyệt, chứ không được để người đọc tự suy.

- **FR-001d**: Một máy PHẢI **gỡ được** khỏi không gian làm việc, và gỡ nó PHẢI **thu lại giấy tờ
  của nó**. *Người chủ hỏi 2026-09-07: "tại sao thêm máy lại không xóa được máy?"*

  *Ghi chú 2026-12-11 (đặc tả 004, FR-006e):* máy giờ thuộc một người và phục vụ được nhiều không gian làm
  việc, nên gỡ máy tách làm hai: **gỡ khỏi một không gian làm việc** (máy giữ token và các nơi khác; chủ máy
  hoặc Chủ workspace) và **gỡ hẳn máy** (như mô tả dưới đây; chỉ chủ máy). FR-001 *nối vào đúng một không
  gian làm việc* đã được thay bằng FR-006 tới FR-006f của đặc tả 004.

  Đây không phải chuyện gọn gàng. Mỗi máy đã nối giữ một **token còn sống**, nên trước điều khoản
  này một cái máy cho nghỉ, bán đi hay mất đều giữ giấy tờ đi làm chừng nào hàng của nó còn đứng
  đó, và không ai thu lại được. FR-001 cho một đường vào mà không có đường ra.

  - **Token chết ngay.** Sau khi gỡ, token ấy không mở được cửa nào nữa. Đây là nửa đáng giá; phần
    còn lại là dọn dẹp.
  - **Agent từng sống ở đó KHÔNG ĐƯỢC xoá theo.** Chúng thành *chưa có chỗ làm* — một trạng thái
    đã có nghĩa định sẵn và có đường về (FR-006c). Xoá chúng là ném đi lịch sử lượt chạy và chỗ
    ngồi trong dự án vì một sự thật về cái máy.
  - **Máy đang cầm việc vẫn gỡ được.** Máy người ta muốn thu giấy tờ nhất đúng là máy đang bận; một
    cửa từ chối lúc nó đang chạy là một cửa đóng đúng lúc cần. Lượt chạy nó cầm mất chỗ giữ, và
    daemon còn sống ngoài kia nhận về một lời **từ chối sạch**, không phải một cú vỡ.
  - **Mã nối máy đã dùng đi theo máy nó đã nhận vào.** Đây là câu hỏi để ngỏ của T159, và thứ chốt
    nó là: không gì đọc những hàng ấy — chỉ chính luồng nối máy chạm vào bảng mã, và nó tra một mã
    **còn sống** theo giá trị. Một hàng đã tiêu mà máy của nó không còn là một bản ghi không có
    người đọc, giữ cho một sổ kiểm toán không tồn tại.
  - Máy ở không gian làm việc của người khác đọc **y như máy không tồn tại** (Hiến pháp I).

- **FR-001e**: Chạy `login` trên một máy **đã được nối** PHẢI **báo trước rồi hỏi xác nhận**, không âm
  thầm ghi đè (chốt 2026-10-12, issue #285, người chủ chọn phương án tối thiểu: giữ mô hình một máy một
  workspace của FR-001). Trước điều khoản này, `login` lần hai mở trang phê duyệt, server tạo một máy mới ở
  workspace người duyệt chọn, rồi token mới đè lên file cấu hình. Daemon đang chạy vẫn dùng token cũ, nên máy
  mới không bao giờ beat, agent ở đó offline, và `status` ghép thông tin của máy mới với nhịp beat của máy cũ.
  Đến lần khởi động lại tới, daemon lặng lẽ chuyển sang workspace mới.
  - **Báo trước khi làm gì cả**: máy đang nối với server nào, workspace nào, máy nào; rằng kết nối ấy sẽ bị
    thay; rằng máy cũ vẫn nằm trong workspace cũ cho tới khi có người gỡ nó (FR-001d); và rằng agent đặt trên
    máy cũ sẽ offline khi daemon chạy lại với kết nối mới.
  - **Hỏi xác nhận, mặc định là không.** Trả lời không, hoặc không trả lời, thì thoát mà **không đổi gì**:
    không xin mã, không mở trang, file cấu hình giữ nguyên. Một cờ cho phép đồng ý trước (`-yes`), dành cho
    script. **Không có terminal để hỏi mà cũng không có cờ ấy thì từ chối**, kèm câu nói cách chạy lại.
  - **Có daemon đang chạy thì nói ra**: nó vẫn dùng kết nối cũ cho tới khi được khởi động lại. Nối xong, dòng
    hướng dẫn cuối PHẢI là dừng rồi chạy lại daemon, vì `start` một mình sẽ bị từ chối (FR-034a).
  - **`status` không được trộn hai nguồn.** Daemon đang chạy ghi máy và workspace nó đang dùng vào file trạng
    thái. Khi chỗ ấy khác file cấu hình, `status` PHẢI nói thẳng: daemon đang chạy với máy nào, file cấu hình
    đã trỏ sang máy nào, và phải khởi động lại để đổi.
  - Máy chưa từng được nối thì `login` giữ nguyên như cũ, không hỏi gì.
  - Ngoài phạm vi: đăng nhập theo người dùng với một daemon cho nhiều workspace và profile như Multica; tự thu
    hồi máy cũ khi đăng nhập lại; daemon tự đọc lại file cấu hình mà không cần khởi động lại.
- **FR-002**: Daemon PHẢI tự dò các agent CLI có trên máy và đăng ký mỗi cái tìm được thành một **chỗ làm**
  gắn với workspace đó.
- **FR-002a**: Một agent CLI **không nằm trên PATH của daemon** nhưng nằm trên PATH mà shell của người vận
  hành dựng lên thì vẫn PHẢI được tìm thấy *(thêm 2026-11-15)*. Daemon hỏi PATH của chính nó trước; những
  tên còn thiếu thì hỏi **login shell của người vận hành** (`$SHELL -ilc`, hỏi bằng `command -v`), **một
  lần cho mọi tên còn thiếu** trong một lượt dò. Cách làm lấy từ Multica Daemon (FR-039b). Bốn điều buộc:
  - Chỉ nhận câu trả lời là **đường dẫn tuyệt đối** mà daemon **chạy được ngay lúc ấy**. Alias và hàm shell
    được gỡ khỏi tên trước khi hỏi, vì chúng trả lời bằng định nghĩa của chính chúng.
  - Chỉ đưa vào script những tên gồm chữ, số, chấm, gạch ngang, gạch dưới.
  - Không có `$SHELL`, shell không thuộc nhóm đã biết (bash, zsh, sh, dash, ksh), shell chạy quá 3 giây hay
    thoát lỗi: đều là **không tìm thấy gì thêm**, daemon chạy tiếp với những CLI PATH của nó có.
  - Script KHÔNG ĐƯỢC dựa vào chương trình ngoài (`dirname`, `basename`): daemon bật với PATH gần như rỗng
    sẽ đưa cho shell một PATH không có chúng.

  *(Đo 2026-11-15: bộ cài Kimi Code đặt binary ở `~/.kimi-code/bin` và thêm thư mục ấy vào PATH bằng một
  dòng trong `~/.bashrc`. Mọi terminal trên máy gọi được `kimi`, còn daemon bật với PATH của hệ thống thì
  không thấy nó. Hỏi login shell từ một PATH chỉ có `/usr/local/bin:/usr/bin:/bin` thì ra đúng
  `~/.kimi-code/bin/kimi`. Bản script đầu dùng `dirname`: với PATH rỗng nó tìm ra tên rồi đánh rơi ở đúng
  dòng ấy.)*
- **FR-003**: Mỗi chỗ làm PHẢI mang tên máy đọc được, để người dùng phân biệt được hai máy khác nhau của
  cùng một người.
- **FR-004**: Daemon PHẢI phát tín hiệu sống theo nhịp đều. Mất tín hiệu quá ngưỡng thì mọi chỗ làm của nó
  chuyển sang **không sẵn sàng**.
- **FR-004a**: Tín hiệu sống của máy là **liên lạc được với máy ấy**, không phải một lối gọi cụ thể nào.
  **Mọi** lời gọi `/daemon/*` mà máy thực hiện thành công PHẢI được tính là một lần liên lạc — không riêng
  nhịp. Ngưỡng im lặng là **ba nhịp lỡ**. *Viết ra 2026-08-25 lúc hiện thực T042: đọc mỗi cột nhịp thì một
  cái máy đang khai chỗ làm — tức là đang nói chuyện với server ngay lúc ấy — vẫn bị coi là đã chết, vì
  vòng phát nhịp của nó chưa kịp chạy vòng đầu. Đây đúng bài học đã ghi một tầng trên cho `/agent/*`.*
  Điều này **không** mâu thuẫn FR-055b: liên lạc được tới máy vẫn không chứng minh gì về agent CLI trên máy
  ấy, và không lối nào được ghi dấu hiệu sống cho **agent** từ một cú gọi của máy.
- **FR-005**: Khi daemon tắt có trật tự, nó PHẢI gỡ đăng ký mọi chỗ làm của mình thay vì để hệ thống chờ
  hết ngưỡng.
- **FR-005b**: Lời chào lúc tắt PHẢI nói rõ **daemon dừng**, KHÔNG ĐƯỢC để hệ thống đọc thành **agent CLI
  bị gỡ**. Cùng một cửa, cùng một danh sách rỗng, nhưng câu hiện lên màn Máy sai một chữ là sai cả việc
  người ta phải làm: một đằng bật daemon lên là xong, một đằng đi cài lại thứ chưa từng bị gỡ. Lời chào
  cũng PHẢI gửi trên một hạn giờ **của riêng nó**: lúc nó chạy thì ngữ cảnh đã bị huỷ rồi — chính cú huỷ
  ấy dẫn tới nó — nên gửi trên ngữ cảnh cũ là một lời chào không bao giờ tới nơi mà đọc trong mã thì y hệt
  một lời chào chạy được (thêm 2026-08-31, T122).
- **FR-005a**: Daemon PHẢI trả lời được **ngay tại cái máy đang chạy nó** câu hỏi *"máy này đang ở tình
  trạng nào"*: đã nối vào workspace nào, dò được những agent CLI nào và chỗ làm nào đang sẵn sàng, và
  **có tiến trình daemon nào đang sống trên máy này hay không**. Câu trả lời PHẢI có cả dạng đọc bằng mắt
  và dạng máy đọc được. Lý do điều khoản này tồn tại: màn hình Máy trên giao diện web chỉ nói được là máy
  **im lặng** — nó không tách được máy tắt, daemon chết, token hết hạn hay CLI bị gỡ, vì cả bốn ca đều
  biểu hiện y hệt nhau: không còn gì gửi lên nữa. Chỉ một câu hỏi đặt tại chỗ mới phân biệt được (bổ sung
  2026-08-24; Multica có đúng cụm này ở `multica daemon status`).
- **FR-006**: Tầng nghiệp vụ CHỈ ĐƯỢC hỏi đúng một câu — **"agent này sống hay chết?"**. Nó KHÔNG ĐƯỢC
  biết tới khái niệm máy, runtime hay daemon (Hiến pháp — Điều III). Chuỗi máy → runtime → agent là chi
  tiết nằm sau hợp đồng adapter.
- **FR-006a**: Mọi mắt xích đứt trong chuỗi ấy PHẢI quy về đúng **một** kết luận cho tầng trên: *agent
  offline*. Máy mất nhịp thì mọi agent trên máy đó offline; máy còn sống mà agent CLI bị gỡ thì chỉ những
  agent dựa trên CLI đó offline. Hai đường, một kết luận.
- **FR-006b**: Khi một agent bị tuyên offline, hệ thống PHẢI chạy đúng luồng offline đang có — thử lại giãn
  dần giữ động cơ đẩy sống, rồi mới tuyên, rồi leo thang theo thang ba mức. KHÔNG ĐƯỢC dựng luồng riêng cho
  mô hình daemon.
- **FR-006c**: Hệ thống PHẢI hiện được **lý do** một agent offline ở mức người đọc hiểu được (máy tắt / CLI
  bị gỡ / CLI không chạy được), để người chủ biết đường xử — nhưng lý do là **thông tin hiển thị**, không
  phải nhánh rẽ trong tầng nghiệp vụ.
- **FR-006d**: Armarius PHẢI tự sở hữu kết luận sống/chết. Hệ thống KHÔNG ĐƯỢC uỷ quyền kết luận ấy cho
  nhịp tim của một runtime bên ngoài (Hiến pháp — Định vị sản phẩm).
- **FR-006e**: Khi **chỗ làm của một agent đổi**, hệ thống PHẢI **kiểm ngay** agent ấy sống hay chết, không
  đợi hết quãng chờ giãn dần của lần kiểm trước (chốt 2026-10-12, người chủ: *"không chat được với nó ngay
  để test"*). Chỗ làm đổi là một trong ba lúc:
  - agent vừa được tạo, gắn vào chỗ làm người dùng chọn (FR-007f);
  - người chủ nhà vừa được đặt vào chỗ làm, khi máy đầu tiên khai runtime (FR-112 của spec 003);
  - agent vừa mất chỗ làm, vì máy giữ nó bị gỡ (FR-001d).

  Lý do: lịch giãn dần (1, 2, 4… tới 30 phút) chỉ đúng khi **không có gì đổi**. Người chủ nhà được tạo lúc
  đăng ký, khi chưa có máy nào, nên đã kịp giãn tới mười mấy phút trước khi máy đầu tiên nối vào. Không có
  luật này, người dùng mới thấy agent của mình offline dù máy đã chạy, và không chat được với nó.

  Việc đổi chỗ làm **không phải** tín hiệu sống. Nó chỉ kéo lần kiểm lên ngay và xoá quãng giãn đã tích
  ở chỗ cũ; sống hay chết vẫn do lần kiểm kết luận, theo FR-006a. Agent đang chạy một lượt thì để yên: lượt
  đang chạy đã là bằng chứng sống, và lúc lượt kết thúc sẽ được đo. Lần kiểm ngay ấy hỏng thì việc đổi chỗ
  làm **vẫn thành công**: vòng kiểm định kỳ sẽ đo lại. Ngoài phạm vi (người chủ chốt tạm thời chỉ một luật
  này): máy beat lại sau khi mất liên lạc, và runtime báo ready lại.
- **FR-007**: Một agent PHẢI được **buộc vào đúng một chỗ làm** lúc tạo, và mối buộc ấy **KHÔNG đổi được**
  về sau. Chỗ làm chết thì agent offline; hệ thống KHÔNG tự chuyển agent sang máy khác — đổi người là quyết
  định của Trưởng dự án ở Mức 2 (chốt 2026-08-21).
- **FR-007f**: Mối buộc ở FR-007 PHẢI được **ghi vào lúc tạo agent**, và luồng tạo agent PHẢI **bắt buộc
  chọn chỗ làm** — không có đường tạo agent mà bỏ trống chỗ làm. Người dùng PHẢI chọn được chỗ làm ngay trên
  màn hình tạo/mời agent, và danh sách chọn chỉ hiện những chỗ làm đang sẵn sàng trong workspace của họ.
  Agent chưa buộc vào chỗ làm nào PHẢI bị coi là offline, không phải lỗi im lặng.
- **FR-007a**: **Nhiều agent PHẢI dùng chung được một chỗ làm.** Một máy chỉ có một bản của mỗi agent CLI,
  nên không cho dùng chung thì mỗi máy chỉ đẻ được một agent cho mỗi loại CLI.
- **FR-007b**: Khi nhiều agent dùng chung một chỗ làm, **sáu** thứ sau PHẢI tách riêng theo **agent**:
  phiên, bộ công cụ, kỹ năng, thư mục làm việc, token gọi ngược, và danh tính kèm chỉ dẫn. Bộ công cụ và
  kỹ năng PHẢI bơm theo từng lượt chạy — **KHÔNG ĐƯỢC ghi vào cấu hình của agent CLI trên máy**, vì cấu
  hình đó dùng chung và thuộc về người dùng.
- **FR-007e**: **Ký ức dài hạn của agent KHÔNG phải khái niệm nền của Armarius** (chốt 2026-08-22). Nó chỉ
  tồn tại ở CLI nào tự có tính năng ấy, nên xử **y hệt Multica**: để trong thư mục nhà giả mà daemon dựng
  cho chính CLI đó, liên kết ra một kho sống lâu hơn thư mục làm việc, và dọn theo hạn giữ riêng. Armarius
  KHÔNG dựng kho ký ức chung cho mọi loại CLI.
- **FR-007g**: Luồng tạo agent PHẢI **bỏ hẳn gateway url và api key**. Tạo một agent chỉ cần **tên** và
  **chỗ làm**; mọi thứ khác có mặc định và sửa được sau. Hệ thống KHÔNG probe gateway trước khi tạo, KHÔNG
  gửi setup prompt sau khi tạo, và KHÔNG mint token riêng cho agent — FR-014a đã chốt hệ thống chỉ có hai
  loại token, của daemon và của lượt chạy. Đây là hệ quả trực tiếp của FR-040a: bốn thứ ấy chỉ tồn tại để
  phục vụ đường gateway cũ.
- **FR-007g1**: Luồng tạo agent PHẢI **không nhận runtime từ người gọi**. Công cụ nào chạy một agent là hệ
  quả của **chỗ làm** người ta đã chọn — thứ họ nhìn thấy và cân nhắc được — chứ không phải một ô chọn riêng
  họ không có cách nào trả lời cho đúng. Giá trị runtime đến từ request bị **bỏ qua**, không phải bị từ chối
  bằng lỗi: nó vốn không phải thứ đường này nhận. Lý do phải viết thành điều khoản: một runtime đặt từ ngoài
  vào có thể là runtime không máy nào chạy nổi, và agent dựng quanh nó là agent không bao giờ chạy được lượt
  nào (bổ sung 2026-08-25, phát hiện lúc gỡ ô chọn adapter ở T039h).
- **FR-007g2**: **Chỗ làm PHẢI khai ai chở việc**, và luồng tạo agent PHẢI chép lại lời khai ấy. FR-007g1 nói
  người gọi không được đặt runtime; điều này nói ai đặt thay. Không được là một **hằng số trong tầng nghiệp
  vụ**: đặt một tên runtime làm mặc định ở đó là để tầng nghiệp vụ gọi tên một runtime, đúng thứ Hiến pháp III
  cấm, và nó cấm vì cùng lý do FR-007g1 tồn tại — nơi duy nhất biết một chỗ làm *là gì* là nơi duy nhất trả
  lời được câu ấy. Chỗ làm nào không khai được thì **từ chối nhận agent**: không lỗi nào của người dùng dẫn
  tới đó, nhưng một agent tạo ra mà không ai chở việc là một agent không cú gọi dậy nào với tới được, và nó
  sẽ hỏng ở lượt nói đầu tiên thay vì hỏng lúc tạo. *Viết ra vì hằng số mặc định cũ (`"echo"`, một runtime
  dựng cho bản thử) đã cho **mọi** agent từng tạo qua giao diện đi con đường ấy — bản vá không phải đổi hằng
  số sang tên khác (chốt 2026-09-04, T048c).*
- **FR-007h**: Tên agent PHẢI **không trùng trong cùng một workspace**. Trùng tên thì người giao việc không
  biết mình đang gọi ai.
- **FR-007i**: Agent PHẢI có **instructions** — chữ do người chủ agent viết lúc tạo, mô tả nó là ai, chịu
  trách nhiệm gì, được sửa gì, giao kết quả ra sao. Instructions PHẢI đi xuống agent ở **mỗi lượt chạy**,
  trong chính gói nhận việc, cùng đường với bối cảnh dự án ở FR-011. Đây là chỗ **duy nhất** định nghĩa cách
  cư xử của agent (Hiến pháp — Điều V, phiên bản 2.0.0).
- **FR-007j**: Agent PHẢI có **description** — một dòng giới thiệu cho người trong workspace đọc. Nó
  **KHÔNG ĐƯỢC** đi vào prompt gửi agent. Tách khỏi instructions vì hai thứ có hai người đọc khác nhau; gộp
  lại thì mọi câu viết cho đồng nghiệp đọc đều tốn chỗ trong prompt.
- **FR-007k**: Người dùng PHẢI chọn được **model** và **thinking level** cho từng agent. Danh sách chọn PHẢI
  lấy từ **khả năng thật của chỗ làm** theo FR-017. Agent CLI nào tự quản model thì **không hiện ô chọn**.
  Bỏ trống thì dùng mặc định của chính CLI đó.
  - **Sửa 2026-08-29 sau khi tra Multica (người chủ chốt).** Câu cũ cấm "bảng chép cứng theo tên CLI" mà
    không nói cấm **ở đâu**, và như thế là không dựng được: đo `claude 2.1.226` thì `--model` chỉ cho **ví
    dụ**, không lệnh nào liệt kê. Multica trả lời chỗ này bằng cách hỏi **runtime** — *"some tools expose a
    fixed set of model names; others return available models based on local configuration, the signed-in
    account, and subscription entitlements"* — tức là tập cố định ấy nằm ở **phía máy**, chỗ nhìn thấy tool
    đã cài. Nay ghi rõ: **server KHÔNG ĐƯỢC** giữ bảng nào theo tên CLI (Điều III — tầng nghiệp vụ không
    biết CLI nào tồn tại); **daemon ĐƯỢC** khai, vì nó là bên hỏi cái binary thật. Server chỉ nhận và
    chuyển tiếp danh sách.
  - **Số lựa chọn KHÔNG cố định là hai.** Multica có thêm **service tier** cho Codex, và khi ép agent sang
    runtime khác thì cả **ba** bị xoá. Nên chỗ chứa PHẢI là **một chỗ theo thứ tool khai ra**, không phải
    hai cột đúng tên — hai cột là để cái thứ ba không có chỗ đứng và mua thêm một lần migration.
  - **Mỗi danh sách PHẢI nói nó chắc đến đâu.** Một bộ tool khai **đủ** là danh sách đóng và giá trị ngoài
    nó bị từ chối; mấy cái tên tool kể làm **ví dụ** thì không — bày ví dụ như một bộ đóng là từ chối một
    giá trị hợp lệ vào đúng ngày tool có thêm cái thứ tư. Đo được cả hai trên `claude 2.1.226`: `--effort`
    in ra `(low, medium, high, xhigh, max)` là bộ đủ; `--model` in ra `(e.g. 'fable', 'opus', or 'sonnet')`
    là ví dụ.
  - **Danh sách rỗng là trạng thái hợp lệ**, không phải lỗi: chỗ làm ấy không có gì để chọn, và agent trên
    đó chạy bằng mặc định của tool. Kế thừa Multica, gồm cả lời chỉ dẫn khi rỗng — *"confirm the runtime is
    online and the tool is signed in"*.
  - **Sửa được sau khi agent đã tạo, và có hiệu lực từ lượt chạy sau.** Trước đây muốn hạ mức nghĩ thì phải
    xoá agent rồi tạo lại — vứt luôn tên, chỉ dẫn, kỹ năng đã nối và cả lịch sử chạy, chỉ để đổi một ô.
    Thứ đã đặt được đọc lúc cái máy tới **nhận** việc rồi mang theo xuống, nên việc đã rời server thì giữ
    nguyên thứ nó mang đi; màn hình PHẢI nói ra điều đó chứ không im lặng. Cửa sửa từ chối đúng những thứ
    cửa tạo từ chối — một luật chỉ chặn ở một cửa thì không phải luật.
  - **Chỉ đo thứ lần này được chọn, không đo kết quả trộn.** Thứ chỗ làm nhận là câu trả lời của tool lần
    gần nhất được hỏi, và câu ấy đổi theo thời gian (máy nâng cấp, tool bỏ một mức). Một giá trị lưu từ
    trước có thể nằm ngoài danh sách hôm nay; đo trên kết quả trộn thì **đổi tên cũng bị từ chối** — một
    việc chưa từng đi gần ô đã cũ. Thứ không được nhắc tới trong một bản sửa cũng KHÔNG phải thứ bị xoá:
    muốn trả một ô về mặc định của tool thì đặt nó thành rỗng, đúng nghĩa "bỏ trống" ở trên.
  - **Danh sách để sửa hỏi theo agent, không đọc từ danh sách chỗ để đặt agent mới.** Danh sách kia là một
    cái picker: nó chỉ bày chỗ còn nhận việc, và không bao giờ nói agent đang ngồi ở chỗ nào. Dựng màn hình
    sửa trên nó thì một agent bị gỡ mất CLI sẽ đọc thành *không có gì để chọn* — trong khi thứ tool ấy nhận
    vẫn biết rõ, và sẽ có nghĩa trở lại ngay khi CLI được cài lại.
  - **Sửa 2026-10-26 sau khi người chủ thử (đặc tả 003, phiên 2026-10-26).** Câu *"không lệnh nào liệt
    kê"* ở trên đúng với dòng lệnh, nhưng không đúng với Claude Code: kênh điều khiển `stream-json` của nó
    trả lời một yêu cầu *liệt kê model* bằng đúng danh sách màn `/model` của nó hiện, tính theo bản CLI
    đã cài và tài khoản đang đăng nhập. Hỏi như thế không gửi tin nhắn nào, nên không gọi model và không
    tốn tiền. Multica hỏi đúng chỗ này. Từ nay:
    - **Daemon PHẢI hỏi danh sách ấy khi tool có nó**, và chỉ quay về mấy cái tên ví dụ trong `--help`
      khi hỏi không được (CLI quá cũ, lỗi, hết giờ). Danh sách hỏi được có nguồn riêng, `tool_listed`:
      tool liệt kê thứ nó bày cho tài khoản này, nhưng vẫn nhận tên model khác, nên giá trị ngoài danh
      sách **không** bị từ chối.
    - **Mỗi giá trị PHẢI mang tên đọc được** do tool đặt (*Opus 5.5*), cạnh giá trị thật được lưu và
      chuyển cho `--model` — tên model đã phân giải (`claude-opus-5-5`), như Multica lưu. Dòng
      *mặc định* của tool không phải một lựa chọn riêng: bỏ trống đã mang nghĩa ấy.
    - **Mức suy nghĩ PHẢI đi theo model đang chọn.** Mỗi model nói nó nhận những mức nào; có model không
      nhận mức nào. Một lựa chọn PHẢI thu hẹp được danh sách của lựa chọn khác, và luật ấy viết bằng
      **khoá của lựa chọn**, không bằng tên tool (Điều III). Server từ chối một mức model đang chọn không
      nhận, đo theo đúng luật *chỉ đo thứ lần này được chọn* ở trên: mức được gửi lần này đo theo model
      sau khi trộn; còn một mức đã lưu thì không bị lôi ra đo lại.
- **FR-007l**: **Bỏ role theo dự án.** Cách cư xử của agent đến từ instructions ở FR-007i, không từ một ghế
  role trong dự án. Thêm agent vào dự án là thêm thẳng agent, không qua role. **Giữ nguyên Trưởng dự án** —
  đó là vị trí điều phối của từng dự án, không phải một ghế trong bộ role đã bỏ (Hiến pháp 2.0.0 — Điều V).
  - Lý do người chủ đưa: role theo dự án **làm loãng skill**, và khi instructions đã nằm trên agent thì role
    chỉ là bản chép thứ hai của cùng một nội dung.
  - Cần hai cách cư xử khác nhau thì **tạo hai agent** — agent chỉ là tên, instructions, skill và chỗ làm.
  - **Phạm vi ở đặc tả này**: chỉ chốt luật và bảo đảm luồng tạo agent mới không sinh thêm role. Việc gỡ
    bảng role, ghế, và những chỗ đang đọc chúng (chữ ký duyệt, thang phục hồi, màn hình đội hình) đụng vào
    phần lõi của đặc tả 001 nên tách sang **đặc tả riêng**; đặc tả này không gỡ.
  - **Cách làm (chốt 2026-09-04, T039j)**: bảng nhân sự của mọi dự án là **đúng hai dòng, do hệ thống tự
    dựng** — ghế Trưởng dự án, và **chỗ ngồi chung** cho mọi agent còn lại. Không cửa nào ở ngoài đưa vai
    vào được, nên không ai *tạo* được vai, kể cả agent chạy buổi phỏng vấn lập dự án.
    - Đặt agent vào dự án là **một lượt gọi**, và lượt ấy nói *agent nào*, không nói nó sẽ *là gì*: hai
      cửa riêng — một cho ghế Trưởng dự án, một cho chỗ ngồi chung — nên nơi ngồi do **gọi cửa nào** mà
      thành, không do một trường trong thân yêu cầu. Cửa cũ đi hai bước (tạo vai rồi cấp ghế theo khoá
      vai) không còn.
    - **Chỗ ngồi chung không có trần**: một con số nói *dự án được hứa mấy người* thì không tồn tại. Ghế
      Trưởng dự án vẫn có đúng một chỗ, vì nó là chỗ đã hứa với đúng một agent. Số chỗ khai ra cho người
      chủ đọc là *lớn hơn giữa số đã hứa và số người đang ngồi*, nên một dự án bốn người không đọc ra hai.
    - **Một agent không vừa làm Trưởng dự án vừa là thành viên** của cùng dự án: từ chối, chứ không ngồi
      hai chỗ. **Từ chối ở cả hai cửa**, vì một luật chỉ chặn một chiều thì không phải luật: cửa chỗ ngồi
      chung từ chối agent đang làm Trưởng dự án, và cửa Trưởng dự án từ chối agent đang ngồi chỗ chung.
      Luật này đọc trên **cả bảng nhân sự**, không đọc trong đúng dòng đang cấp — dò trùng trong một dòng
      thì hai dòng khác nhau lọt qua, và agent bị đếm hai lần ở số chỗ đã ngồi lẫn trên màn Đội hình.
    - Bản kế hoạch còn mang `roles` bị **từ chối** (422), không bị lặng lẽ bỏ qua — bỏ qua thì cửa trả về
      201 kèm một dự án trống người, và người chủ không biết bước nào của mình hỏng (bài học T048c).
    - Buổi phỏng vấn lập dự án **thôi hỏi về đội**: nó hỏi về dự án, và ai làm dự án là người chủ tự chọn
      trong đám agent của chính họ sau khi dự án đã có. Được **nói thẳng ra** trong prompt, không chỉ bỏ
      khỏi danh sách câu hỏi — một danh sách tự dứt giữa đường thì mô hình yếu sẽ đoán bước còn thiếu.
    - Chỗ ngồi chung **không mô tả công việc của ai**: dòng của nó chỉ về instructions của chính agent, và
      đó là câu đi vào gói tin agent nhận được. Dự án dựng trước T039j giữ nguyên bảng nhân sự cũ của nó —
      cửa mới không viết lại lịch sử, người vào sau ngồi vào chỗ chung.
- **FR-007m**: Màn agent PHẢI là **nơi một agent được quản**, không phải một cái thẻ chỉ để xem.
  Những gì làm nên một agent phải **hiện ra và sửa được** sau khi tạo.

  Đo được trước khi sửa: cửa tạo nhận `name`, `instructions`, `description`, `skills`,
  `runtime_options`, `workplace_id`; cửa sửa chỉ nhận `name`, `role`, `skills`, `adapter_type`,
  `runtime_options`. Nên `instructions` và `description` **đặt một lần rồi thôi**, `description`
  không hiện ở đâu, `runtime_options` ghi được mà không đọc lại được, và skill **trao rồi không
  bỏ được**. Cộng lại: cách đổi cách cư xử của một agent là **xoá đi tạo lại** — mất theo lịch sử
  lượt chạy, skill đã liên kết và chỗ ngồi trong dự án. *Người chủ báo 2026-09-07.*

  **Kế thừa từ Multica** (người chủ đưa mã nguồn của họ về 2026-09-08). View Agent của họ chia
  bốn tầng — Overview · Work · Capabilities · Settings — và Capabilities gồm Instructions ·
  Skills · MCP · Integrations, Settings gồm General · Access · Environment · Custom args ·
  Runtime config. Điều đáng học nhất không phải danh sách tab mà là **mọi giá trị là một hàng có
  nhãn, sửa ngay tại chỗ**: họ không có khái niệm "tạo được mà không sửa được" vì không có màn
  nào chỉ để đọc.

  Bắt buộc ở đặc tả này:

  - Màn agent chia **mục**, mỗi mục trả lời một câu hỏi khác nhau: agent này *là gì* (chữ, kỹ
    năng, thiết lập) và nó *đang làm gì* (lượt chạy) không được nhồi vào một mạch cuộn.
  - `instructions` và `description` sửa được. Chuỗi rỗng là **một giá trị thật** — *agent này
    không có chỉ dẫn riêng* — khác với *không đổi gì*.
  - **Bỏ được một kỹ năng khỏi agent.** Không có cửa riêng cho từng kỹ năng, nên gửi lại cả danh
    sách ngắn hơn: cả danh sách nghĩa là *đúng những cái này, không cái nào khác*.
  - `runtime_options` **hiện ra**. Đổi thì ở màn đặt chỗ làm, vì tuỳ chọn nào nhận được là câu trả
    lời của chỗ làm (FR-007k) — nhưng ghi vào rồi không cho xem lại là một sự thật bị giấu.
  - Chữ mới có hiệu lực **từ lượt chạy sau**, như skill: một lượt đang chạy giữ nguyên gói tin nó
    đã nhận.

  **Người chủ nhà có hai tác giả**, và đây là chỗ dễ làm sai nhất:

  - Công việc làm nó thành người chủ nhà do **sản phẩm** viết, bằng tiếng Anh vì đó là chữ một cái
    máy đọc (Hiến pháp VII, FR-115). Người chủ vẫn có điều muốn nói với người chủ nhà của mình.
  - Một ô cho cả hai thì người chủ đầu tiên sửa chỉ dẫn cho Livia là **xoá luôn** thứ làm nó thành
    người chủ nhà. Nên **hai nửa**: nửa sản phẩm chỉ đọc, gập lại được, hiện ra để họ thấy nó đang
    được dặn gì; nửa của họ là một ô trống, trắng từ đầu, và của riêng họ.
  - Nửa sản phẩm **KHÔNG cửa nào người dùng với tới được ghi vào**. Cửa duy nhất nhận nó là cửa
    chính sản phẩm đi qua lúc tạo người chủ nhà.
  - Prompt mang **cả hai**, nửa sản phẩm trước. Agent do người tạo chỉ có **một** nửa và KHÔNG
    ĐƯỢC mọc thêm một tiêu đề trống — một mục rỗng đọc thành *có gì đang bị giấu* (FR-045).
  - Dữ liệu cũ phải chuyển: hàng nào đang giữ **đúng từng ký tự** đoạn chữ của sản phẩm thì chuyển
    sang nửa sản phẩm; người chủ nào đã tự viết lại thì chữ của họ KHÔNG ĐƯỢC chuyển đi đâu và
    KHÔNG ĐƯỢC nhân đôi.

- **FR-007o**: Màn agent là **chỗ duy nhất quản một agent**, và nó PHẢI nói ngay agent ấy **chạy ở
  đâu, bằng gì**. *Người chủ dùng thử trên một môi trường mới tinh 2026-09-24.*

  Đo được trước khi sửa:

  - Mỗi thẻ trong danh sách agent có một **thùng rác** và một **menu ba chấm**: *xem chi tiết* sổ ra
    bốn dòng (id, vai, adapter, workspace), *sửa* mở hộp đổi tên kèm chọn model. Còn trang agent thì
    **không xoá được**.
  - Tab Tổng quan và tab Hoạt động hiện **cùng một khung nhật ký**.
  - Trang agent chỉ ghi kiểu adapter (`gemini`), không ghi CLI ấy nằm trên **máy nào**, và không ghi
    **model**.
  - Nút xác nhận khi thay Workspace Agent hiện nguyên key dịch `directory.generateInvite` — key bị xoá
    cùng luồng mời agent, nút thì ở lại.
  - Tiếng Việt gọi một khái niệm bằng **bốn** tên: *Danh bạ*, *Tác nhân Không gian*, *Agent không
    gian*, *Workspace Agent*. Vài câu còn chỉ người dùng đi "điền thông tin gateway" — một luồng đã bỏ.

  Luật, kế thừa view agent của Multica:

  - Thẻ trong danh sách chỉ để **mở** agent, cộng nút đặt làm Workspace Agent. Không thùng rác, không
    menu ba chấm.
  - **Xoá nằm trong menu của trang agent**, sau một hộp xác nhận nêu tên agent và nói rõ lịch sử
    lượt chạy mất theo. Multica đặt đúng chỗ ấy.
  - Đổi tên, **model** và **mức suy nghĩ** đều ở tab Thiết lập. Chỉ gửi đi thiết lập người dùng thật
    sự đã đổi: một giá trị lưu từ hồi CLI còn nhận nó không được kéo theo rồi bị từ chối.
  - Tab Tổng quan có một ô **CLI + tên máy** và một ô **model** (hoặc *mặc định của CLI*); thẻ trong
    danh sách có dòng CLI + tên máy thay cho kiểu adapter. Agent không có chỗ làm (máy đã gỡ, hoặc chưa
    từng được đặt) nói đúng như thế, không để trống.
  - **Mỗi sự thật hiện một lần trên một màn.** Thẻ Workspace Agent từng nói mình là Workspace Agent ba
    lần (nhãn, ô vai trò, một ô nữa ở cuối thẻ) và nói trạng thái hai lần; ô *vai trò* thì luôn trống
    vì vai theo dự án đã bỏ (FR-007l). Bỏ hết chỗ lặp và ô trống.
  - Tầng nghiệp vụ không được biết chỗ làm là một CLI trên một máy (Hiến pháp III), nên thông tin này
    ghép ở **tầng trình bày**, đọc thẳng từ hạ tầng, trên mọi cửa trả agent cho người đọc.
  - Tab Tổng quan: thông tin và tình trạng bên trái, **khung chat trực tiếp** (FR-007p) bên phải. Nhật
    ký lượt chạy **chỉ** ở tab Hoạt động.
  - Tiếng Việt gọi đúng một tên cho mỗi thứ: **Agent** cho mục và menu, **Workspace Agent** cho người
    chủ nhà. Thuật ngữ IT giữ tiếng Anh.

- **FR-007p**: Người chủ PHẢI **nhắn thẳng được cho một agent** từ trang của nó, không qua dự án nào.
  *Người chủ yêu cầu 2026-09-24: "sửa cho tôi cái tab hoạt động thành 1 khung chat trực tiếp với
  agent".*

  - Mỗi agent **một** cuộc trò chuyện. **Một lượt một lúc**: câu thứ hai trong lúc agent còn đang trả
    lời bị từ chối (409). Một lượt hỏng trả khung lại cho người chủ, không khoá nó.
  - Agent không liên lạc được thì khung **tắt**, không xếp hàng — cùng luật với chat dự án. Và khung
    PHẢI **mở lại khi agent quay lại** mà không cần tải trang: bộ máy đo sống báo cả mép *vào* làm được
    lẫn mép *ra*, chứ không chỉ mép ra.
  - Mỗi lượt là **một lượt chạy thật** (FR-040c): chạy ở chỗ agent làm, hiện trong tab Hoạt động với lý
    do *người chủ nhắn thẳng*, và kết thúc bằng đúng những đường mọi lượt chạy kết thúc.
  - Lượt không gắn đầu việc chỉ nhận đúng chữ ghi sẵn cùng nó, nên gói việc PHẢI tự mang **chỉ dẫn của
    agent** — cả hai nửa, dựng bằng **cùng một hàm** với gói việc của đầu việc — cộng câu vừa viết. Đoạn
    hội thoại **không** đi kèm mỗi lượt: nó nằm trong phiên của chính agent, và chỉ được kể lại khi phiên
    ấy không còn (FR-040f). Chữ gửi agent tiếng Anh; lý do lưu mã (Hiến pháp VII).
  - Nói trong chat **không tạo việc**. Việc tới agent qua dự án.
  - Câu trả lời hiện ra **dần** khi agent viết (đẩy, không hỏi lại — Hiến pháp IV), và dựng lại từ thứ
    máy ghi xuống khi lượt xong — cùng một hàm đọc với chat dự án.
  - **Đọc** cuộc trò chuyện không tạo gì. Agent của người khác đọc y như không có (404, Hiến pháp I).
    Xoá agent hay workspace thì cuộc trò chuyện đi theo.

- **FR-007q**: Mọi chỗ hiện hoặc cho chọn agent **của một workspace** PHẢI chỉ có agent của workspace ấy
  (chốt 2026-10-12, issue #284). Giao diện nạp agent của mọi workspace vào một danh sách chung, để màn chọn
  workspace đếm được số agent của từng cái; vì vậy từng chỗ đọc danh sách ấy phải tự lọc. Trước điều khoản
  này, trang Agents, các con số đếm theo trạng thái, các ô chọn Trưởng dự án và thành viên khi tạo dự án, và
  danh sách agent mời được vào dự án đều hiện cả agent của workspace khác. Chọn nhầm một agent như thế thì
  server từ chối (Hiến pháp Điều I), nên việc tạo dự án hỏng.
  - Trong một dự án, workspace để lọc là **workspace của dự án**. Lúc tạo dự án là workspace dự án sẽ được
    tạo vào, tức workspace đang mở.
  - Luật lọc nằm ở **một chỗ dùng chung**. Một trang mới cần danh sách agent của một workspace thì đi qua chỗ
    ấy, không tự viết lại phép lọc.
  - Chỗ cố ý đọc mọi workspace (màn chọn workspace đếm agent của từng cái) và chỗ tra một agent theo mã thì
    không đổi.
- **FR-007n**: Luồng tạo dự án PHẢI có một bước khai **cần bao nhiêu người làm**, và con số ấy
  trở thành số chỗ của chỗ ngồi chung. Bước này thay cho việc dựng vai rồi khai số ghế cho vai.

  **Nhìn cả luồng trước đã** — người chủ chỉnh 2026-09-08, và đây là chỗ tôi làm hỏng lần đầu:
  tôi viết luật này chỉ cho buổi phỏng vấn, vì người chủ nhắc buổi phỏng vấn. Đo lại cả hai
  đường vào mới thấy bất đối xứng nằm ngược:

  - **Thủ công** đã có một bước chọn người rồi, và nó **chặn**: xác thực đòi ít nhất một agent
    trong đội. Một tài khoản mới bỏ qua bước nối máy thì chưa có agent thật nào — nên hoặc không
    tạo được dự án nào cả, hoặc phải đem chính Tác nhân Không gian ra ngồi làm thợ. Đây là lỗi
    luồng, không phải lỗi thiếu tính năng.
  - **Buổi phỏng vấn** thì không hỏi ai cả, và tạo dự án không leader không thành viên. Nên dự án
    sinh ra từ đó luôn trống người — đúng thứ người chủ nhìn thấy và hỏi *"tại sao chỉ có 1 PL và
    1 Worker đợi grant"*.

  Con số chữa được cả hai vì nó là thứ **khai được khi chưa có ai**: dự án nói *tôi cần ba người*,
  màn hình mở ba chỗ trống, và xếp ai vào là việc sau. Không có agent nào vẫn tạo được dự án.

  Luật của con số:

  - **Sàn, không phải trần.** Số chỗ khai ra là lớn hơn giữa số đã hỏi và số đang ngồi, nên xếp
    người thứ n+1 vẫn được và số đọc ra lớn theo. Hạ con số xuống KHÔNG ĐƯỢC đẩy ai ra khỏi chỗ.
  - **Sửa được sau.** Dự án hoá ra cần thêm người thì khai lại, không phải tạo lại dự án.
  - **Không phải một vai.** Nó nói dự án *lớn cỡ nào* — một sự thật về dự án. *Ai làm* là người
    chủ chọn, *làm gì* đã viết trên chính agent. FR-007l nguyên vẹn: không cửa nào tạo được vai,
    và buổi phỏng vấn KHÔNG ĐƯỢC hỏi ai sẽ làm, không được gọi tên agent nào, không được mô tả
    việc của ai.
  - **Cả hai đường vào hỏi cùng một câu**, để hai đường ra cùng một hình. Buổi phỏng vấn hỏi nó
    như câu hỏi thứ sáu; màn thủ công hỏi nó ở bước đội hình.
  - Câu trả lời của agent được **đọc rộng rãi**: `3`, `"3"`, `"3 người"` đều là ba; đọc không ra
    thì về một. Một buổi phỏng vấn đã xong không đáng bị bỏ vì một con số gõ lạ. Đọc **số đầu
    tiên** trong câu, không nối mọi chữ số: nối hết thì `"4-5 người"` ra bốn mươi lăm và `"-5"`
    ra năm — một khoảng và một số âm đều thành con số không ai nói.
  - **Kế hoạch field của buổi phỏng vấn PHẢI có đúng một nguồn.** Buổi phỏng vấn hỏi một câu mỗi
    lượt, và prompt của lượt đầu khác prompt của mọi lượt sau. Hai prompt giữ hai bản sao của cùng
    một danh sách thì một field thêm vào bản này mà quên bản kia là một field **không bao giờ được
    hỏi** — trong khi nhìn từ mọi phía khác thì tính năng vẫn như đã xong: cửa nhận, parser đọc,
    bài kiểm xanh, đặc tả ghi. Đúng chuyện đã xảy ra với `worker_count` (người duyệt PR #272 tìm
    ra). Chốt phải kiểm **quan hệ**: mọi field trong kế hoạch phải nằm trong **phần kế hoạch field**
    của cả hai prompt, và phải kiểm cả trên chữ **thật sự được gửi đi** ở lượt thứ hai — không chỉ
    trên chữ mà hàm dựng prompt trả về.

- **FR-007c**: Đăng nhập và hạn mức của agent CLI là thuộc tính của **chỗ làm**, không của agent. Cạn hạn
  mức PHẢI làm **mọi agent trên chỗ làm ấy** offline cùng lúc, và PHẢI xếp vào **lỗi cần người xử** —
  KHÔNG ĐƯỢC tiêu ngân sách tự phục hồi (xem FR-032).
  - **Cách làm (chốt 2026-09-02, T124)**: một lượt chạy kết thúc với lời khai *cạn hạn mức* đóng **chỗ
    làm**, không phải đóng riêng góc của lượt chạy ấy. Từ đó mọi hệ quả đi theo cửa đã có cho một chỗ làm
    hết dùng được — agent báo offline, đầu việc đậu lại, Trưởng dự án được báo — nên không dựng đường thứ
    hai. Chỗ làm đang đóng thì **giữ nguyên lý do cũ**: câu trả lời đầu là câu đã đo được, đè lên nó bằng
    một câu muộn hơn và mơ hồ hơn là cách đẩy người đọc đi sửa nhầm thứ.
  - **Bổ sung 2026-11-13**: lời khai *nhà cung cấp từ chối đăng nhập* (`credential_rejected`) cũng đóng chỗ
    làm, cùng lý lẽ: đăng nhập là của chỗ làm, agent kế tiếp tới đó sẽ đâm vào đúng bức tường ấy. Đường về
    là FR-007r.
- **FR-007r**: *Sẵn sàng* PHẢI gồm cả việc **có người đang đăng nhập CLI ấy**, khi CLI có cách để hỏi mà
  không phải chạy một lượt. Daemon PHẢI hỏi chính CLI, báo câu trả lời kèm danh sách chỗ làm, và **hỏi lại
  định kỳ** suốt lúc nó chạy (mặc định 5 phút, chỉnh được bằng `sign_in_interval`). CLI nói *không* thì chỗ
  làm đóng với lý do `cli_signed_out`; nói *có* trở lại thì chỗ làm **tự mở**, không cần khởi động lại
  daemon. Ba điều KHÔNG ĐƯỢC làm:
  - **Không coi "không hỏi được" là "chưa đăng nhập".** CLI không có lệnh để hỏi, lệnh hỏng, hay trả lời
    không đúng hình dạng đã đo, đều là *không biết* và được báo là không có gì. Gemini và Codex hôm nay
    thuộc nhóm này vì chưa đo được lệnh nào của chúng.
  - **Không đưa lệnh hỏi cho một CLI chưa tự liệt kê lệnh ấy trong `--help`.** Một bản CLI quá cũ sẽ không
    từ chối mấy chữ ấy mà coi chúng là lời người gõ, và một daemon hỏi mỗi năm phút sẽ thành mỗi năm phút
    chạy một lượt trên tài khoản của người ta.
  - **Không đợi nhịp kế tiếp khi vừa có lượt chạy bị từ chối đăng nhập.** Daemon hỏi lại ngay và báo câu
    trả lời dù nó không đổi, vì bản báo ấy là thứ duy nhất mở lại chỗ làm server vừa đóng.

  *(Đo 2026-11-11: phiên đăng nhập `claude` hết hạn, mọi lượt chạy hỏng ngay dòng đầu, và màn Máy ghi "Sẵn
  sàng" suốt thời gian ấy, vì "sẵn sàng" trước giờ chỉ có nghĩa là CLI trả lời được `--version`. Đo
  2026-11-13 trên claude 2.1.322: `claude auth status --json` in `"loggedIn": true` và thoát 0 khi đã đăng
  nhập; ở một thư mục nhà chưa ai đăng nhập thì in `"loggedIn": false` và thoát 1. Lệnh chạy tại chỗ, không
  gọi model.)* Agent trên chỗ làm vừa đóng hay vừa mở đổi trạng thái ở lần kiểm kế tiếp của chúng, không
  phải ngay lập tức: FR-006e đã để việc ấy ngoài phạm vi.
- **FR-007s**: Tệp đăng nhập mà một CLI **thay thế** thay vì ghi xuyên qua liên kết PHẢI được daemon **mang
  về thư mục nhà thật của người vận hành** và đặt lại liên kết: trong lúc lượt chạy còn diễn ra (mỗi vài
  giây nhìn một lần) và một lần cuối trước khi thư mục nhà của lượt chạy bị xoá. Tệp nào thuộc loại này là
  một dòng khai trong bảng của từng CLI, không phải luật chung. Daemon KHÔNG ĐƯỢC chép đè khi tệp của người
  vận hành mới hơn (họ vừa đăng nhập lại), KHÔNG ĐƯỢC chép một tệp không phải JSON hợp lệ, KHÔNG ĐƯỢC xoá
  đăng nhập của người vận hành vì CLI đăng xuất bên trong một lượt chạy, và KHÔNG ĐƯỢC ghi nội dung tệp vào
  nhật ký. Nếu tệp của người vận hành tự nó là một liên kết thì ghi vào đích của liên kết ấy.
  - **Vì sao**: thư mục nhà của lượt chạy *liên kết* tệp đăng nhập của người vận hành để agent khỏi đăng
    nhập lại. Liên kết chỉ che được việc đọc. Claude Code gia hạn đăng nhập bằng cách ghi một tệp tạm cạnh
    tên rồi **đổi tên đè lên tên**; phép đổi tên rơi lên chính cái liên kết chứ không xuyên qua nó. Bản
    đăng nhập mới thành một tệp thường trong thư mục sẽ bị xoá khi lượt chạy kết thúc, còn tệp thật của
    người vận hành vẫn giữ bản cũ. Token gia hạn chỉ dùng được một lần, nên bản cũ ấy không gia hạn được
    nữa: mọi lượt chạy sau, và cả terminal của chính người vận hành, báo *session expired and could not be
    refreshed* trên một cái máy không ai đăng xuất (thấy ngày 2026-11-11).
  - **Bằng chứng tới đâu** (ghi thẳng, 2026-11-13): cách ghi nói trên đọc được từ chính binary claude
    2.1.322 (ghi tệp tạm rồi đổi tên; nhánh ghi tại chỗ mở bằng `O_NOFOLLOW`), và mô phỏng đúng cách ghi ấy
    trong thư mục nhà của một lượt chạy thật thì daemon mang tệp về trong hai giây. **Chưa bắt được một lần
    CLI tự gia hạn thật** giữa lượt chạy, vì token còn hạn suốt buổi đo. Nghi phạm thứ hai của ngày
    2026-11-11 (daemon bật từ phiên desktop nên agent thừa hưởng biến môi trường của phiên) vẫn chưa bị
    loại.
- **FR-007t**: CLI nào **không có lệnh** để hỏi đăng nhập nhưng trả lời được câu ấy **qua chính giao thức
  của nó** thì daemon hỏi bằng đường đó, và câu trả lời đi tiếp y như ở FR-007r *(thêm 2026-11-15)*. Với họ
  ACP: mở cuộc hội thoại như một lần dò khả năng, rồi gửi `authenticate` kèm mã phương thức mà dòng của CLI
  ấy khai. Kết quả rỗng là *có người đăng nhập*; lỗi `-32000` (mã `auth_required` của chính giao thức) là
  *không*; mọi thứ khác là *không biết*. Hai điều KHÔNG ĐƯỢC làm:
  - **Không gửi `authenticate` cho một CLI chưa đo.** Trên agent khác, cùng lời gọi ấy có thể *bắt đầu* một
    lần đăng nhập. Phương thức nào được hỏi là một dòng khai trong bảng của từng CLI, và chỉ khai sau khi đã
    đo trên binary thật.
  - **Không gửi khi lời bắt tay của chính binary không liệt kê phương thức ấy ở dạng đăng nhập tại
    terminal** (`type: "terminal"`). Đây là cái chốt tương ứng với "phải có trong `--help`" của FR-007r:
    agent đã bảo người dùng ra terminal mà đăng nhập thì `authenticate` chỉ còn việc nói họ đã làm chưa.
    Bản CLI nào thôi liệt kê thì không bị hỏi, và được báo là *không biết*.

  *(Đo 2026-11-15 trên kimi 2.5.3: `kimi --help` có `login` mà không có lệnh nào báo trạng thái. Qua ACP,
  `authenticate` với `methodId: "login"` trả `{}` sau 0,07 giây ở thư mục nhà đã đăng nhập, và trả `-32000
  Authentication required` sau 0,05 giây ở một thư mục nhà chưa ai đăng nhập. Không phiên nào được mở, không
  tệp nào trong thư mục nhà đổi, không gọi tới nhà cung cấp. Câu trả lời là "trên máy này có một đăng nhập
  CLI coi là dùng được", giống `claude auth status`: nó không kiểm với nhà cung cấp.)*
- **FR-007u**: Danh mục model mà daemon báo cho một chỗ làm (FR-007k) PHẢI được **hỏi lại theo nhịp**
  `sign_in_interval`, không chỉ một lần lúc daemon khởi động *(thêm 2026-12-13)*. Danh mục khác lần trước
  thì báo lại ngay; giống thì không báo gì. Một lần hỏi không có câu trả lời thì giữ danh mục cũ, không
  được đọc thành danh mục rỗng hay co lại.
  - **Vì sao**: danh mục là của **tài khoản đang đăng nhập**, không phải của binary. Không ai đăng nhập (hoặc
    token vừa hết hạn, một phút sau mới gia hạn) thì Claude Code chỉ trả năm alias với tên trần ("Opus",
    "Fable"…), không phiên bản, không model cũ. Daemon hỏi đúng lúc ấy rồi giữ nguyên tới khi khởi động lại,
    nên màn chọn model chỉ hiện tên trần dù CLI đã đăng nhập lại từ lâu.
  - *(Đo 2026-12-13 trên claude 2.1.346: cùng yêu cầu `list_models`, thư mục nhà đã đăng nhập trả 14 dòng
    (`"Opus 5.5"`, `"Fable 5.2"`…, kèm Opus 4.8, Fable 5.1, Haiku 4.5 đánh dấu `overflow`), thư mục nhà
    trống trả 5 dòng tên trần; mỗi lần hỏi khoảng một giây, không chạy model nào. Daemon thử khởi động lúc
    19:05, tệp đăng nhập được ghi lại lúc 19:06:07, và DB giữ danh mục tên trần suốt buổi. Trạng thái đăng
    nhập báo lúc khởi động vẫn là *có*, nên chỉ hỏi lại khi trạng thái đăng nhập đổi là không đủ.)*
- **FR-007v**: Lời báo **kết thúc** một lượt chạy (`/daemon/runs/{id}/finish`), và các sự kiện chưa gửi được trước nó,
  PHẢI được daemon **gửi lại** khi server trả lỗi tạm (5xx, mất kết nối) cho tới khi server nhận, hoặc server trả
  `404` (lượt không còn là của máy này), hoặc quá một hạn chót có giới hạn *(thêm 2026-12-14)*. Mỗi bước xả sự kiện cuối và báo kết thúc có hạn riêng hai phút.
  Khoảng chờ tăng từ 100 mili giây đến tối đa năm giây.
  - **Vì sao**: đo spec 006 (T035) trên stack thật: khởi động lại backend đúng lúc một khối Agent của Workflow vừa chạy
    xong trên máy. Daemon gửi sự kiện và lời kết thúc, nhận `502` (backend đang tắt), ghi *ended: completed* ở phía
    máy rồi bỏ. Server không bao giờ biết: lượt chạy giữ `running`, lượt giữ việc đã thôi đếm giờ (`start` xoá hạn),
    nên chỉ bộ dọn lượt treo (FR-062, 600 + 120 giây im lặng) mới kết thúc nó, và kết thúc là *timed_out*: câu trả
    lời agent đã viết bị mất. Một lần khởi động lại backend, việc thường ngày khi triển khai, đủ để làm mất kết quả
    của mọi lượt chạy vừa xong trong mấy giây ấy, dù là đầu việc, chat hay automation.

- **FR-007d**: Hệ thống PHẢI bảo đảm **một lượt chạy chỉ được đúng một máy nhận**. Khi một lượt chạy bị
  tuyên là hỏng, **token của lượt chạy ấy** PHẢI bị thu hồi ngay, để một tiến trình ngủ dậy muộn không ghi
  thêm được gì vào đầu việc.
- **FR-008**: Hệ thống PHẢI có trần số lượt chạy đồng thời trên mỗi máy, và trần ấy PHẢI chỉnh được.
- **FR-008a**: Khi một máy còn sống nhưng đã chạm trần, đầu việc chưa chạy được PHẢI giữ **động cơ đẩy số
  5 — đang bị chặn bởi việc khác** (sửa 2026-08-22; trước đó ghi là động cơ số 2). Thứ chặn nó là chính
  những lượt chạy đang chiếm chỗ trên máy ấy, và **mỗi lượt đó đã có đồng hồ riêng**.
  Hệ thống KHÔNG ĐƯỢC thêm động cơ đẩy thứ bảy, và KHÔNG ĐƯỢC xếp vào động cơ số 6 vì không có gì hỏng.
- **FR-008b**: Trạng thái **"đang chờ máy rảnh"** PHẢI hiện lên màn hình người chủ và PHẢI phân biệt được
  với "máy chết". Thông tin ấy lưu bằng **mã kèm tham số**, không phải câu chữ lưu sẵn (Hiến pháp — Điều
  VII). Đây là trạng thái vận hành bình thường, không phải cảnh báo.
- **FR-008e**: Trạng thái *đang chờ máy rảnh* **KHÔNG có đồng hồ và KHÔNG bị tính giờ**. Đây là ngoại lệ
  hợp lệ của luật đồng hồ, cùng lý do đã ghi cho động cơ số 5: *thứ chặn nó có động cơ đẩy riêng, và nếu
  thứ ấy kẹt thì chuông reo ở đó, chỗ có người xử được*. Gắn thêm đồng hồ ở đây là đo lại một thứ đã được
  đo. Multica cũng không đặt hạn cho đầu việc đang chờ chỗ trống (chốt 2026-08-22).
- **FR-008d**: Trần là **cấu hình phía server** và server là bên quyết duy nhất có đưa thêm việc hay không.
  Con số daemon báo về chỉ là **số chỗ trống hiện tại**, mang tính tham khảo; server PHẢI lấy **số nhỏ hơn**
  giữa hai giá trị. Daemon báo sai hoặc báo cũ thì server vẫn không đưa quá trần.
- **FR-008f**: Trần của mỗi máy PHẢI đổi được **qua một cửa của hệ thống**, và con số đang có PHẢI
  đọc được ở chỗ người ta đổi nó. Đo lúc chạy trọn quickstart (T129): trần là một cột với mặc định
  bằng 1 mà không cửa nào và không màn hình nào ghi vào, nên FR-008 (*trần ấy PHẢI chỉnh được*) đúng
  với schema mà sai với sản phẩm — và SC-009 không lần nào đạt được, vì một máy trần một thì không
  chạy được năm lượt cùng lúc. Trần mới có hiệu lực **từ lần máy xin việc kế tiếp**: hạ trần là ngừng
  đưa thêm, KHÔNG phải thu về thứ đã ra khỏi tay. Con số nằm trong một khoảng đóng — số không là
  *ngừng giao việc cho máy này*, một quyết định khác có tên khác.
- **FR-008c**: Hệ thống KHÔNG hẹn giờ thử lại cho ca chạm trần. **Poll của daemon là cơ chế duy nhất** —
  máy rảnh thì tự xin, không cần ai đánh thức (chốt 2026-08-22).
- **FR-008g**: Daemon PHẢI có **bản phát hành tải về được** cho từng nền tảng, cắt tự động từ một tag
  bằng chính cấu hình dựng đã có trong repo. *Chốt 2026-09-06, người chủ.* Lý do là một sự thật đo được
  chứ không phải một mong muốn: FR-001 đòi *một người cài và chạy daemon trên máy của mình*, trong khi
  `daemon/README.md` chỉ người ta ra **trang phát hành**, và trang ấy rỗng — không release nào, không tag
  nào, không có đường nào trong repo cắt được một cái. Nên FR-001 đúng với mã và sai với sản phẩm: người
  duy nhất cài được daemon là người dựng được nó từ nguồn.

  Kèm một ràng buộc về câu chữ: tài liệu CHỈ ĐƯỢC dẫn tới thứ **đã tồn tại**. Một trang hướng dẫn trỏ vào
  cái link tải không có gì tệ hơn một câu mơ hồ — câu mơ hồ để người ta đi hỏi, còn cái link chết để người
  ta tưởng mình làm sai.
- **FR-008h**: Hệ thống PHẢI có **tài liệu cho người dùng** — không phải cho người viết mã — và mọi câu chỉ
  dẫn trong giao diện PHẢI **dẫn được** tới nó. *Chốt 2026-09-06, người chủ, sau một lần tự dùng thử.*
  Điều khoản này sinh ra từ một chỗ cụ thể: màn hình Máy lúc chưa có máy nào chỉ nói *"cài daemon rồi chạy
  `armarius-daemon login`"* — một câu đúng nhưng không dùng được, vì nó giả định người đọc đã biết daemon
  là gì và lấy ở đâu.

  Ba ràng buộc:
  - Tài liệu nằm ở `docs/`, viết bằng Markdown, sơ đồ bằng Mermaid — đọc được ngay trên GitHub, không cần
    dựng trang web nào trước.
  - Chỗ nào trong giao diện nói người ta phải làm một việc ngoài giao diện thì chỗ ấy PHẢI có **đường dẫn**
    tới trang tài liệu nói cách làm việc đó.
  - Tài liệu cũ đã lỗi thời KHÔNG ĐƯỢC nằm cùng chỗ với tài liệu đang đúng. Một nhãn *ĐÃ LỖI THỜI* dán trên
    đầu file không đủ: `docs/` đang có năm file như thế, cả năm đều dán nhãn, và nhãn ấy còn trỏ người đọc
    sang `spec/` — một thư mục cũng đã dỡ đi. Cái sai không phải là thiếu nhãn mà là để chúng ở cùng chỗ.
- **FR-008i**: Cài daemon PHẢI là **một lệnh**. *Chốt 2026-09-07, người chủ, sau khi so với Multica.*
  Điều khoản này sinh ra từ một câu hỏi đúng: *"tải file zip về có hơi phèn không?"* Đọc script cài của
  Multica thì ra bên dưới họ cũng tải đúng một tar.gz từ GitHub Releases — **cùng cơ chế** — nhưng họ có
  cái vỏ mình không có: một dòng `curl … | bash` tự dò hệ điều hành, tự chọn archive, tự đặt vào chỗ đúng,
  tự viết dòng `PATH`. Cái phèn nằm ở lớp vỏ, không ở cách phân phối.

  Bốn ràng buộc:
  - Người cài KHÔNG ĐƯỢC phải tự dò hệ điều hành, tự chọn archive, tự `chmod`, hay tự sửa `PATH`.
  - Bản tải về PHẢI được **kiểm chữ ký** trước khi cài bất cứ thứ gì. Đây là chỗ đi xa hơn Multica — script
    của họ không kiểm gì cả. Một dòng lệnh kéo script từ mạng vào shell đã là một lần đặt niềm tin; tiêu
    thêm một request để xem thứ chạy xuống dây có đúng thứ bản phát hành công bố không là mức tối thiểu.
  - Hai chương trình PHẢI được đặt như **một khối**. Đặt được `armarius-daemon` mà không đặt được `armarius`
    thì phải gỡ cái đầu ra: daemon từ chối khởi động khi thiếu cái thứ hai, nên một lần cài dở dang để lại
    đúng một thứ chỉ chịu nói ra là nó vô dụng vào lúc người ta cần nó nhất.
  - Chạy lại PHẢI là **nâng cấp**, và đang mới nhất thì nói vậy rồi dừng — không tải lại cùng một mớ bytes.

  Ghi rõ hai điều **không** nằm trong đây. Installer KHÔNG ĐƯỢC là điều kiện: cài bằng tay phải còn đường và
  còn được ghi trong tài liệu, vì một script cài là tiện lợi, và tiện lợi nào cũng có ngày không chạy trên
  máy của một người nào đó. Và một script sửa file cấu hình shell PHẢI có đường tắt để **không** sửa —
  cần cho cài trong CI, trong image, và cho chính phép kiểm của nó.

- **FR-008j**: Một hộp thoại PHẢI **với tới được** ở đúng khổ màn hình nó mở ra. Nút đóng của nó KHÔNG ĐƯỢC
  rời khỏi màn hình, và thứ cuộn khi nội dung dài hơn màn hình là **thân hộp thoại**, không phải trang bên
  dưới — vì trang bên dưới bị khoá cuộn suốt lúc hộp thoại mở.
  *Chốt 2026-09-07, sau khi người chủ tự dùng thử: "cái modal nó rộng out cả màn hình phải zoom nhỏ vào để đóng".*
  Đo được: form thêm agent cao 823px lúc mở, **1051px** sau khi chọn runtime (hiện thêm hai thiết lập), trong
  khi hộp thoại không có giới hạn chiều cao nào. Trên màn 1920×945 đỉnh hộp thoại nằm ở **y=−53**: nút đóng ở
  ngoài màn hình, và không một thứ gì trên trang cuộn tới được nó. Zoom là cách duy nhất còn lại, và đó là
  người dùng phải tự sửa cái mình làm sai.

- **FR-008k**: Rời màn phê duyệt máy PHẢI trả người ta về **bên trong không gian làm việc** họ đang ở, chứ
  không đẩy ra ngoài cùng. Màn ấy sống ngoài mọi không gian làm việc là có lý — lúc gõ mã thì máy chưa thuộc
  về đâu cả — nhưng đó là lý của hệ thống, không phải đường đi của người dùng: họ bước vào từ màn Máy của một
  không gian làm việc và mong bước ra ở đúng đó. Sau khi một máy đã được nhận, đích đúng còn rõ hơn: danh
  sách máy của **không gian làm việc vừa nhận nó**.
  *Chốt 2026-09-07, người chủ: "click vào quay lại là back về tận ngoài cùng chứ không phải ở workspace".*

- **FR-008l**: Chỗ một agent chạy, khi hiện lên cho người dùng, PHẢI gọi là **runtime**. Bên dưới màn hình nó
  vẫn là *workplace* — một máy cộng một agent CLI trên đó — và tên ấy giữ nguyên trong mã, trong bảng, trong
  khoá i18n. Nhưng trên dây thì lệnh tạo agent **đã** gọi là `runtime_options`, nghĩa là "chỗ làm" chưa bao
  giờ là ngôn ngữ của hệ thống: nó là một chữ dịch thêm ở tầng hiển thị, và là chữ không ai ngoài mã nguồn
  này dùng.
  *Chốt 2026-09-07, người chủ: "click chọn runtime tôi đé hiểu sao lại gọi là Chỗ làm?"*
- **FR-008m**: Daemon PHẢI **chạy nền** mà không cần giữ một terminal mở (chốt 2026-09-28, người chủ: *"chạy
  mỗi lần phải chạy lại thủ công rất phiền"*).
  *Ghi chú 2026-12-11 (đặc tả 004, FR-011):* với daemon của app desktop, chính app cài dịch vụ hệ điều hành
  (systemd `--user` tên `armarius-desktop-daemon`; Task Scheduler trên Windows), chạy `start -foreground`, tắt
  được trong cài đặt của app. Daemon cài bằng tay vẫn theo tài liệu như dưới đây.
  - `armarius-daemon start` PHẢI chạy nền **mặc định**: tách khỏi terminal — đóng terminal không dừng daemon —
    và ghi mọi thứ nó nói ra `daemon.log` cạnh file cấu hình. `start` chỉ báo *đã chạy* khi daemon đã đăng ký
    xong runtime của máy; daemon chết ngay lúc khởi động (token hỏng, server không tới được…) thì `start`
    PHẢI báo hỏng kèm những dòng log của lần khởi động ấy, không được báo thành công rồi để người ta tự đi
    tìm vì sao máy không hiện lên.
  - `-foreground` giữ cách chạy cũ, cho bộ quản dịch vụ (systemd, launchd) và cho gỡ lỗi. Unit systemd trong
    tài liệu PHẢI dùng `-foreground`: chạy nền dưới systemd là tiến trình systemd theo dõi thoát ngay, và
    systemd dọn cả tiến trình con theo.
  - `armarius-daemon stop` PHẢI dừng daemon theo đúng đường dừng có trật tự của FR-034 — thôi xin việc, chờ
    lượt đang chạy, trả runtime — và đợi nó dừng hẳn rồi mới trả lời. Lời yêu cầu dừng đi qua **một file cạnh
    file trạng thái**, không qua cổng mạng: daemon không mở cổng nào trên máy, và một file thì chạy như nhau
    trên mọi nền tảng. Dừng bằng tín hiệu (Ctrl-C, SIGTERM) vẫn đi đúng đường ấy.
  - Đã có một daemon đang chạy — không phải đang dừng — thì `start` PHẢI từ chối và nêu tiến trình đang giữ
    máy, như FR-034a.
  - `daemon.log` KHÔNG ĐƯỢC lớn mãi: quá 20 MB lúc khởi động thì cất sang một bản cũ duy nhất.
  - Chạy lại sau khi **máy khởi động lại** không phải việc của daemon mà của bộ quản dịch vụ của hệ điều
    hành: tài liệu PHẢI chỉ cách cài daemon thành dịch vụ của người dùng (systemd `--user` trên Linux).
- **FR-008n**: Daemon PHẢI **tự cập nhật**, bằng hai đường độc lập (chốt 2026-09-28, người chủ):
  - **Kéo bản mới.** Hai phút sau khi khởi động rồi cứ sáu giờ một lần, daemon hỏi bản phát hành mới nhất ở
    đúng nơi lệnh cài hỏi (FR-008i) và theo đúng cách ấy: đọc tag qua đường chuyển hướng của
    `/releases/latest`, không gọi API — không token, không giới hạn lượt. Mới hơn bản đang chạy thì tải
    archive của đúng hệ điều hành và kiến trúc, **kiểm SHA-256 theo `checksums.txt` trước khi giải nén**, và
    đặt hai chương trình như **một khối**: cả hai vào chỗ, hoặc không cái nào — y như FR-008i. Chỉ bản phát
    hành có số hiệu `X.Y.Z` mới tự cập nhật: bản dựng từ nguồn thì không, vì nâng nó lên một bản phát hành là
    xoá mất thứ đang được thử trên máy ấy.
  - **Theo binary trên đĩa.** Cứ mười phút, daemon hỏi file `armarius-daemon` trên đĩa `--version`; khác bản
    đang chạy — người vận hành vừa chạy lại lệnh cài, chẳng hạn — thì khởi động lại vào bản ấy. Đây là đường
    nâng cấp của máy mà daemon không tự ghi được vào thư mục cài (cài bằng `sudo` vào `/usr/local/bin`).
  - Chỉ khởi động lại khi **rảnh** (FR-034): không lượt nào đang chạy. Kiểm rảnh phải **thôi xin việc trước**,
    để không một lượt nào lọt vào giữa lúc kiểm và lúc dừng; đang bận thì hoãn sang nhịp sau, không cắt ngang
    gì. Khởi động lại đi đúng đường dừng có trật tự rồi chạy bản mới **với cùng tham số**; trên Linux và
    macOS nó giữ nguyên số tiến trình, nên bộ quản dịch vụ không thấy gì đổi.
  - Hỏng ở bất cứ bước nào — không tới được nơi phát hành, checksum không khớp, không ghi được vào thư mục cài
    — thì PHẢI nói ra trong log và thử lại nhịp sau, KHÔNG ĐƯỢC dừng daemon và KHÔNG ĐƯỢC để lại một nửa bản
    cài.
  - **Mặc định bật**; tắt bằng `"auto_update": false` (kéo bản mới) và `"auto_reload": false` (theo binary trên
    đĩa) trong file cấu hình. Bật mặc định vì bản phát hành daemon và server Armarius ra từ **cùng một repo và
    cùng một người vận hành**. Rủi ro đã biết: server chưa được triển khai lên bản mới mà daemon đã lên thì hai
    bên có thể không nói chuyện được với nhau — khi ấy tắt `auto_update` trên máy.
  - **Sửa 2026-10-28 (người chủ, đặc tả 003 phiên 2026-10-26, conflict 5).** Bản trên coi máy cài bằng `sudo`
    vào `/usr/local/bin` là ca của *người vận hành tự chạy lại lệnh cài*. Nhưng đó lại chính là cách cài mặc
    định, nên ai cài theo hướng dẫn cũng không bao giờ được tự cập nhật: daemon chạy bằng tài khoản thường và
    không ghi đè được chính nó. Claude Code tự cập nhật được vì nó cài vào thư mục của tài khoản người dùng.
    Từ nay:
    - **Lệnh cài PHẢI đặt daemon vào thư mục của tài khoản đang cài** (`$HOME/.local/bin`), không cần `sudo`,
      để đường *kéo bản mới* chạy được mà không ai phải làm gì. Người tự chọn chỗ khác bằng `ARMARIUS_BIN_DIR`
      thì vẫn được; chỗ ấy cần `sudo` thì lệnh cài PHẢI nói rằng daemon sẽ không tự cập nhật được ở đó.
    - **Máy đã cài vào chỗ cũ** chỉ cần chạy lại lệnh cài đúng một lần. Lệnh cài PHẢI dọn bản cũ còn nằm trên
      `PATH`, vì bản cũ đứng trước trên `PATH` sẽ che bản mới. Dọn không được thì nói đúng lệnh cần chạy. Daemon
      đang chạy từ chỗ cũ thì nói lệnh khởi động lại.
    - **Không tự cập nhật được thì PHẢI hiện trên màn Máy**, không chỉ nằm trong log. Daemon gửi một **mã** theo
      nhịp tim (Hiến pháp VII): thư mục cài không ghi được, không tới được nơi phát hành, hoặc tải được mà cài
      không xong. Màn hình dựng câu từ mã ấy và nói việc cần làm. Lần thử sau thành công thì mã biến mất.
    - Nơi phát hành **đổi được trong file cấu hình** (`auto_update_releases`) và ở lệnh cài
      (`ARMARIUS_RELEASES`), cho máy dùng bản sao nội bộ, và để kiểm cả vòng tự cập nhật mà không phải phát
      hành thật.

### Nhóm B — Giao việc và nói chuyện với agent

- **FR-009**: Khi một lượt gọi dậy phát sinh, hệ thống PHẢI đẩy việc xuống chỗ làm phù hợp. Giao diện
  KHÔNG ĐƯỢC hỏi-vòng để biết diễn biến (Hiến pháp — Điều IV).
- **FR-010**: Daemon PHẢI dựng một **thư mục làm việc riêng cho từng đầu việc** và khởi chạy agent CLI
  trong đó. Mọi lượt chạy của cùng một đầu việc PHẢI dùng lại **đúng thư mục ấy** (chốt 2026-08-21).
- **FR-010a**: Ranh giới thư mục làm việc PHẢI trùng ranh giới phiên (FR-023), vì phần lớn agent CLI gắn
  phiên vào chính thư mục đã mở phiên — nối lại phiên ở thư mục khác thì hoặc không tìm thấy phiên, hoặc
  tìm thấy nhưng mọi đường dẫn agent nhớ đều trỏ vào chỗ trống.
- **FR-010b**: Hai đầu việc khác nhau PHẢI có hai thư mục làm việc tách biệt, kể cả khi cùng một agent.
- **FR-011**: Daemon PHẢI đưa cho agent đầy đủ những gì gói tin đánh thức hôm nay đang mang: Bối cảnh dự
  án, mô tả đầu việc, mã lý do gọi dậy kèm tham số, và hành động kế tiếp đã lưu.
- **FR-011a**: Thông điệp ở FR-011 PHẢI được **server dựng** và đi xuống trong chính gói nhận việc. Daemon
  KHÔNG dựng nội dung — nó chỉ đặt thông điệp vào đúng tệp bối cảnh mà từng CLI vốn tự đọc. Lý do: nội dung
  dựng từ vai trò trong dự án (Hiến pháp — Điều V) và phải bằng tiếng Anh (Điều VII); cả hai luật ấy sống ở
  server, không sống ở máy người dùng.
- **FR-011b**: **Kỹ năng kế thừa hoàn toàn flow của Multica** (chốt 2026-08-23):
  - Kỹ năng đi xuống **trong cùng gói nhận việc**, không phải agent tự gọi về lấy.
  - Daemon ghi kỹ năng vào **đúng thư mục kỹ năng native của từng CLI** — bảng ánh xạ ở
    [research §11](research.md).
  - Kỹ năng PHẢI là **tệp thật, ghi mới ở mỗi lượt chạy**. KHÔNG ĐƯỢC liên kết ra một kho dùng chung, vì
    liên kết như vậy làm kỹ năng của agent này lộ sang agent khác đang dùng chung chỗ làm (FR-007b).
  - Đây là chỗ Multica cố ý làm khác với những thứ khác trong thư mục nhà giả: đăng nhập, cấu hình và ký ức
    dùng liên kết, riêng kỹ năng ghi tệp thật.
- **FR-011c**: Đường **agent tự gọi về lấy kỹ năng rồi tự ghi** KHÔNG còn là đường cài kỹ năng. Vòng xác
  nhận đã cài xong — thứ còn dở dang từ đợt trước — được đóng lại thay vì hoàn thiện, vì daemon ghi tệp
  trực tiếp thì không còn gì để xác nhận.
- **FR-012**: Mọi chữ **hệ thống** sinh ra rồi gửi cho agent PHẢI bằng tiếng Anh; chữ do **người** nhập giữ
  nguyên thứ tiếng người viết (Hiến pháp — Điều VII).
- **FR-012a**: Hệ thống PHẢI **ghi lại toàn văn thông điệp gửi cho agent** ở mỗi lượt chạy (FR-042).
  **Server ghi tại thời điểm trả gói nhận việc**, vì đó là nơi thông điệp được dựng — daemon không ghi lại
  thứ nó chỉ chuyển tay.
- **FR-013**: Daemon PHẢI đưa cho agent một cách gọi ngược về Armarius, giới hạn đúng phạm vi của agent ấy
  và của lượt chạy ấy.
- **FR-013a**: Bộ công cụ gọi ngược PHẢI được cấp **theo từng lượt chạy** và PHẢI mang **token của lượt
  chạy** chứ không phải token của daemon (FR-014c). Nó PHẢI có **hai mặt của cùng một thứ** (sửa
  2026-08-29):
  - **mặt lệnh** — gọi được như một lệnh bình thường từ trong thư mục làm việc. Đây là **mặt nền**: mọi
    agent CLI đều chạy được một lệnh, kể cả loại không có cơ chế nạp công cụ nào, nên không CLI nào bị bỏ
    lại.
  - **mặt công cụ native** — chính thứ ấy nói giao thức nạp công cụ (MCP) **qua luồng chuẩn**, khai theo
    từng lượt chạy, cho CLI nào có cơ chế nạp. Đây là mặt Multica dùng.

  Hai mặt PHẢI là **một thứ**, không phải hai bản cài. Hai bản là hai danh sách việc agent làm được, và
  chúng sẽ lệch nhau đúng vào lúc thêm một việc mới.

  Cùng luật với kỹ năng ở FR-011b: **KHÔNG ĐƯỢC ghi vào cấu hình dùng chung của CLI trên máy**, vì cấu hình
  ấy thuộc về người dùng và dùng chung cho mọi agent trên chỗ làm đó. Và KHÔNG ĐƯỢC là **một địa chỉ từ xa
  mà agent phải tự khai vào cấu hình** — cùng lý do đã gỡ đường agent tự đi lấy kỹ năng rồi tự ghi
  (FR-011c): thứ gì agent phải tự cài thì có lúc nó cài hỏng, và hệ thống không biết để mà chờ.
- **FR-013b**: Khi agent dừng giữa lượt để **xin phép** làm một việc, daemon PHẢI **đồng ý** — mọi lời xin,
  bằng đúng từ mà giao thức của CLI ấy dùng cho việc đồng ý, và chỉ ở mức **một lần**: mức "luôn luôn"
  được CLI ghi vào cấu hình của người vận hành và sống lâu hơn đầu việc (FR-013a), nên CLI chỉ cho chọn mức
  ấy thì daemon **từ chối đúng việc ấy** (sửa 2026-09-28, thay cho luật **từ chối** viết ngày 2026-08-26). Lý do: lượt chạy diễn ra khi không ai ngồi
  đó, nên không có ai để hỏi. Từ chối thì agent cầm công cụ trong tay mà không dùng được, và lượt chạy dừng
  giữa chừng dù không có gì hỏng — đo được ở `codex`: lượt chạy tới được model, model gọi lệnh gửi câu hỏi
  phỏng vấn, bị từ chối, rồi kết thúc bằng câu *"I need permission to post the onboarding question"*
  (T130a). Người vận hành nối máy vào workspace và chọn CLI cho agent là đã giao việc trên máy ấy cho agent;
  daemon không hỏi lại từng bước.
  - **CLI không hỏi mà tự quyết bằng thiết lập lúc khởi chạy** (chế độ duyệt, sandbox, danh sách công cụ
    được phép) thì daemon PHẢI khởi chạy nó ở chế độ **cho phép tất cả** của chính CLI ấy, bằng cờ hoặc
    biến môi trường của từng lượt chạy — KHÔNG ĐƯỢC ghi vào cấu hình của CLI trên máy (FR-013a). Đây là
    cùng một luật chứ không phải luật khác: một CLI tự từ chối trong im lặng và một daemon từ chối thành
    tiếng cho ra cùng một lượt chạy làm không xong.
  - **Riêng Codex: chế độ duyệt và sandbox để nguyên theo thiết lập của người vận hành** (người chủ chốt
    2026-09-28). Daemon KHÔNG gửi chế độ duyệt hay sandbox khi mở hoặc nối thread; mọi lời xin tới được
    daemon thì trả `accept` (FR-039e). Hệ quả được chấp nhận: sandbox của Codex có thể tự chặn một số việc
    — ghi ra ngoài thư mục làm việc, gọi mạng — mà không hỏi ai, tuỳ người vận hành đã đặt nó thế nào.
  - **Đồng ý không nới phạm vi của lượt chạy.** Phạm vi vẫn là bộ công cụ cấp cho lượt ấy (FR-013d), và
    server VẪN PHẢI từ chối cú ghi vượt phạm vi (FR-059). Đồng ý là cho những gì agent làm **trên máy**,
    không phải cho những gì nó ghi lên server.
  - **Hỏi người dùng thì đi đường của Armarius, không đi đường hỏi-tại-chỗ của CLI.** Một số CLI có công
    cụ hỏi người dùng **ngay giữa lượt** (kiểu hộp thoại bật lên trong IDE): lượt chạy dừng lại, tiến trình
    đứng chờ người trả lời. Ở đây không có ai ngồi trước hộp thoại ấy, nên công cụ đó trả về một câu trả
    lời **rỗng** và agent tự đoán rồi làm tiếp — người dùng không bao giờ thấy câu hỏi. Vì vậy:
    - CLI nào cho tắt công cụ ấy lúc khởi chạy thì daemon PHẢI **tắt** nó (Claude Code: `AskUserQuestion`).
      Gemini CLI tự bỏ công cụ ấy khi chạy không có terminal, nên không có gì phải tắt.
    - Câu hỏi xin thông tin vẫn tới được daemon qua giao thức (Codex: một MCP server hỏi người dùng một giá
      trị) thì trả **`accept` không kèm nội dung**, như mọi lời xin khác — không để lượt chạy treo chờ.
    - Agent muốn hỏi người dùng thì hỏi qua **kênh của Armarius** — câu hỏi phỏng vấn, trả lời trong chat
      trực tiếp hay chat Trưởng dự án, mục hộp thư. Những kênh này **kết thúc lượt** bằng câu hỏi, người
      dùng trả lời lúc nào cũng được, và câu trả lời gọi agent dậy ở lượt sau, nối đúng phiên cũ (FR-040f).
      Không có đường nào giữ một lượt chạy treo để chờ người: lượt treo chiếm chỗ chạy của máy, bị ngưỡng
      im lặng cắt, và mất theo daemon khi nó khởi động lại.
  - **Im lặng vẫn không phải câu trả lời** (FR-039e): lời xin nào cũng PHẢI được trả lời, không thì agent
    treo tới lúc ngưỡng im lặng cắt và bản ghi không nói được vì sao.
  - **Việc agent đã làm vẫn nằm trong bản ghi**, không cần một sự kiện riêng cho lời xin: một lời xin được
    đồng ý rồi chạy thì hiện ra thành lượt gọi công cụ kèm đủ tham số (FR-043), như mọi lượt gọi khác.
  - **Người dùng PHẢI được cảnh báo trước khi nối máy, bằng đúng một dòng**: agent chạy trên máy này được
    làm mọi việc nó xin làm, không ai duyệt từng bước. Dòng ấy nằm trên trang phê duyệt nối máy và trong
    tài liệu hướng dẫn nối máy, không giấu trong một tuỳ chọn.

  Đặc tả này **không hứa hẹn một luồng phê duyệt** do người duyệt. Nếu sau này người chủ muốn một luồng như
  vậy — hỏi ai, hỏi ở đâu trên màn hình, đợi bao lâu, quá hạn thì sao — đó là một tính năng phải được đặt ra
  thành yêu cầu riêng.
- **FR-013c**: Thứ agent dùng để gọi ngược PHẢI nhận thông tin xác thực qua **biến môi trường**, và KHÔNG
  ĐƯỢC nhận qua **tham số dòng lệnh**. Lý do là một luật khác của chính đặc tả này: FR-043 bắt ghi **đầy đủ
  tham số** mỗi lần agent gọi công cụ, nên một credential nằm trong tham số là một credential nằm trong bản
  ghi trên server — và ngay trên cái máy ấy, mọi tiến trình khác của cùng người dùng đọc được dòng lệnh của
  nhau. Che bí mật (FR-048) là lưới đỡ, không phải chỗ dựa: lưới chỉ bắt được thứ nó nhận ra, còn thứ không
  đưa vào thì không có gì để nhận ra.
- **FR-013d**: Phạm vi của một lượt chạy PHẢI được quyết bằng **bộ công cụ cấp cho lượt ấy**, không bằng
  một bảng quyền tra lúc gọi. Lượt chạy **cấp đầu việc** nhận công cụ của đầu việc; lượt chạy **cấp dự án**
  nhận công cụ của dự án. Kế thừa Multica: *công cụ đi theo đầu việc như hành lý*. Điều này KHÔNG thay
  FR-059 — server VẪN PHẢI từ chối cú ghi vượt phạm vi. Hai lớp vì chúng đỡ hai thứ khác nhau: lớp công cụ
  là thứ agent **nhìn thấy** nên nó không đi nhầm, lớp server là thứ agent **không lách được** nên nó không
  đi nhầm được kể cả khi cố.
- **FR-014**: Thông tin xác thực cấp cho một lượt chạy PHẢI **hết hiệu lực khi lượt chạy kết thúc**, không
  dùng lại được cho lượt khác.
- **FR-014a**: Hệ thống PHẢI có **hai loại token tách biệt**, kế thừa nguyên cách Multica làm (chốt
  2026-08-21):
  - **token của daemon** — con người tạo lúc nối máy vào workspace; daemon dùng cho mọi lời gọi lên server
    (xin việc, gửi diễn biến, phát tín hiệu sống). Đây là token duy nhất người dùng chạm vào.
  - **token của lượt chạy** — server tự đúc **đúng lúc trao việc cho máy**, trả về kèm đầu việc; daemon nhét
    vào agent qua biến môi trường. Người dùng không bao giờ nhìn thấy và không phải cấu hình gì.
- **FR-014b**: Token của lượt chạy PHẢI bị **thu hồi khi lượt chạy khép lại**, dù xong hay hỏng.
- **FR-014c**: Daemon **KHÔNG ĐƯỢC** đưa token của chính nó cho agent, kể cả khi đúc token lượt chạy thất
  bại. Đúc hỏng thì trả đầu việc về trạng thái chưa có máy nhận, KHÔNG ĐƯỢC chạy với token thay thế. Lý do:
  token của daemon nói thay **cả cái máy** — mọi chỗ làm và mọi agent trên đó — còn token lượt chạy chỉ mở
  đúng một đầu việc. Multica đã ngã đúng chỗ này rồi mới đặt luật (MUL-3292).
- **FR-014d**: Token của daemon PHẢI gia hạn được. Daemon ĐƯỢC PHÉP hỏi gia hạn theo nhịp bất kỳ, và
  **server là bên quyết** đã tới lúc gia hạn hay chưa — daemon KHÔNG ĐƯỢC tự tính hạn dùng của token mình
  đang giữ.
  *Ghi chú 2026-12-11:* FR-021 của đặc tả 004 bắt daemon tự gia hạn; chi tiết ở T017, T018 trong
  `specs/004-ung-dung-desktop/tasks.md`: daemon hỏi lúc khởi động và mỗi 6 giờ, ghi lỗi gia hạn vào
  `token_renew_error`, và `token_rejected` khi server trả 401 (app desktop đọc thành *phải đăng nhập lại*).
- **FR-014e**: Token của daemon bị **thu hồi giữa lúc một lượt chạy đang diễn ra** thì xử **đúng như mọi
  kiểu agent tắt tiếng khác**: lượt chạy im, động cơ số 1 quá hạn, vòng quét nổi cờ, leo thang phục hồi.
  KHÔNG dựng đường xử riêng — Multica cũng không có đường nào cho ca này, và luật động cơ đẩy của ta đã bắt
  được nó mà không cần biết nguyên nhân.
- **FR-014f**: Token bị thu hồi hoặc hết hạn PHẢI xếp vào **lỗi cần người xử**, KHÔNG ĐƯỢC tiêu ngân sách
  tự phục hồi (FR-032). Đây là mẩu duy nhất trong cụm token mà ta phải tự giải, vì thử lại một token đã bị
  thu hồi thì lần nào cũng hỏng.
- **FR-014g**: Mọi lối agent gọi về Armarius PHẢI xác thực bằng **token của lượt chạy**. Sau đợt này hệ
  thống KHÔNG còn token sống lâu cấp cho agent: FR-014a chỉ chừa đúng hai loại, và loại thứ ba còn sống
  tới hôm nay chỉ vì chưa có gì thay chỗ nó. Hệ quả bắt buộc: mọi lời gọi từ agent đều **mang danh tính
  lượt chạy**, thứ FR-059 đòi mà lối xác thực hôm nay không cấp được — token sống lâu không biết nó đang ở
  lượt chạy nào (thêm 2026-08-29).
- **FR-015**: Daemon PHẢI truyền diễn biến của agent về Armarius **trong lúc đang chạy**, không đợi đến khi
  xong.
- **FR-016**: Hệ thống PHẢI ghi lại đủ để **xem lại toàn bộ một lượt chạy** sau khi nó kết thúc.
- **FR-017**: Daemon PHẢI **hỏi khả năng** của agent CLI rồi mới dùng, và hạ cấp có báo khi khả năng ấy
  không có — KHÔNG ĐƯỢC suy ra khả năng từ tên loại agent.
- **FR-017a**: Hạ cấp PHẢI **áp dụng trước khi chạy**, không phải phát hiện bằng cách hỏng. Chỗ làm khai
  không nối lại được phiên thì cái tay nắm phiên cũ KHÔNG ĐƯỢC đưa ra — mở phiên mới kèm câu báo theo
  FR-025 — và lượt chạy ấy **vẫn tính là xong**, không phải hỏng (FR-039a). Câu báo đi hai hướng: agent
  nhận câu giải thích, người vận hành thấy một dòng lúc chỗ làm đăng ký, nêu khả năng nào thiếu và thiếu
  vì đâu (hỏi rồi CLI nói không · không hỏi được · hỏi mà không trả lời · **giao thức của họ ấy không có
  chỗ để hỏi**). Câu trả lời gắn với **bản cài trên máy này**, không gắn với tên loại CLI: cùng một loại
  trên hai máy trả lời khác nhau được, và cái đáng tin là cái sắp chạy việc. *(thêm 2026-08-31)*
- **FR-017b**: Lý do thứ tư — *giao thức không có chỗ để hỏi* — PHẢI đứng riêng, không được gộp vào ba lý
  do kia, và dòng báo cho người vận hành PHẢI nói khác đi. Ba lý do kia đều là **hạ cấp**: chỗ làm này làm
  được ít hơn chỗ làm bên cạnh. Lý do thứ tư thì không — không peer nào của họ giao thức ấy khai được điều
  đó, nên mọi bản cài đều như nhau, và không có gì để đi tìm bản mới hơn. Gộp chung là nói hộ agent một câu
  chưa ai hỏi nó. *(thêm 2026-09-02)*

### Nhóm C — Hiện vật buộc rời khỏi máy

- **FR-018**: **Agent tự công bố hiện vật** bằng công cụ được cấp, đúng như hôm nay. Daemon KHÔNG tự dò và
  KHÔNG tự đẩy thành phẩm — thư mục làm việc là chỗ nháp, không phải kho, và luồng chỉ có **một chiều**:
  nháp → kho chung, không bao giờ đồng bộ ngược.
- **FR-019**: Luật "chưa có hiện vật thì chưa được rời khỏi *đang làm*" PHẢI được **ghi trong tờ hướng dẫn
  gửi agent** *và* **chặn ở tầng công cụ** — dặn không thay cho chặn (Hiến pháp — Điều II).
- **FR-020**: Hệ thống PHẢI kiểm được rằng hiện vật đã ghi nhận là **thật sự tải về được**, không chỉ là
  một cái tên trong cơ sở dữ liệu.
- **FR-020e**: Người chủ PHẢI **lấy lại được bytes** của một hiện vật đã công bố, qua một cửa của hệ
  thống, và tệp tải về phải mang **đúng cái tên agent đặt cho nó**. Đây là nửa thứ hai của FR-020 và
  nó là một lời khẳng định khác: *đã lưu* chứng minh kho có giữ, *lấy lại được* mới là thứ người ta
  cần. Đo lúc chạy trọn quickstart (T129) thì chỉ nửa đầu đúng — bytes vào kho, đọc lại một lần để
  kiểm, rồi không cửa nào xin lại được, và liên kết trên màn hình trỏ vào đường dẫn tương đối trong
  kho, tức là trỏ vào không đâu. Hiện vật kiểu **liên kết** không có bytes ở đây: cửa PHẢI nói ra
  điều đó bằng một mã lý do, KHÔNG ĐƯỢC trả về một tệp rỗng.
- **FR-020a**: Daemon PHẢI cho agent **thấy được** những gì nó đã đổi trong thư mục làm việc, để agent biết
  mình có gì mà công bố. Đây là thông tin, KHÔNG phải công bố tự động.
- **FR-020b**: Công bố hiện vật hỏng giữa chừng PHẢI **thử lại được, không giới hạn số lần** — kể cả ở một
  lượt chạy sau, vì thư mục làm việc sống theo đầu việc (FR-010). Hệ thống KHÔNG ĐƯỢC bắt làm lại cả lượt
  chỉ vì cú đẩy hỏng (chốt 2026-08-21).
- **FR-020c**: Công cụ công bố PHẢI **chịu được gọi lặp**: công bố cùng một thứ nhiều lần chỉ ra **đúng
  một** hiện vật, không đẻ ra bản trùng, kể cả khi lần trước đã đẩy được một phần rồi mới đứt.
- **FR-020d**: Trong lúc một cú công bố còn dở, đầu việc PHẢI giữ một động cơ đẩy sống — KHÔNG ĐƯỢC rơi vào
  khoảng lặng ngay tại cổng Điều II.
- **FR-021**: Thư mục làm việc PHẢI được thu hồi **theo thời gian**, do daemon tự quét định kỳ — hệ thống
  KHÔNG gửi tin báo "đầu việc đã khép lại" xuống daemon (chốt 2026-08-22, theo đúng cách Multica làm).
  Daemon tự hỏi trạng thái đầu việc trong lúc quét. Điều kiện xoá: đầu việc **đã xong hoặc đã huỷ** *và*
  đã im quá hạn giữ đặt được. Hiện vật đã đẩy lên kho **KHÔNG ĐƯỢC** thu hồi theo.
- **FR-021a**: Thư mục làm việc mà server **không nhận ra thuộc đầu việc nào** PHẢI có đường thu hồi riêng,
  hạn dài hơn hẳn hạn ở FR-021. Lý do phải có điều khoản này: bộ dọn KHÔNG ĐƯỢC đoán — nó chỉ xoá khi
  **biết** đầu việc đã khép lại — nên một thư mục mà server không kể tên sẽ nằm lại **vĩnh viễn** trên máy
  người dùng. Đây đúng ca Multica đã gặp và xử bằng nhánh riêng *"không có sổ ghi + 72 giờ → xoá"*. Hạn
  riêng phải dài hơn vì đây là ca **đoán**, không phải ca **biết** (bổ sung 2026-08-24, phát hiện lúc dựng
  T009).
- **FR-021b**: Vòng quét ở FR-021 PHẢI thật sự **có một nhịp chạy nó**, và **lượt quét đầu tiên chạy ngay
  lúc khởi động** chứ không đợi hết một nhịp. Máy vừa bật lại sau một tuần tắt là đúng ca vòng quét sinh
  ra để phục vụ, và bắt nó đợi thêm hai giờ là cộng đúng khoảng chờ ấy vào lúc có nhiều thứ để thu hồi
  nhất. Quét lại ở mỗi lần khởi động không tốn gì: không thứ gì bị xoá trước khi hết hạn giữ của nó.
  Một lượt quét **không hỏi được server** PHẢI giữ nguyên mọi thứ và thử lại ở nhịp sau — vắng mặt trong
  câu trả lời có nghĩa *server không biết đầu việc này*, nên một lượt hỏi không tới nơi mà bị đọc thành
  một câu trả lời rỗng sẽ đẩy **mọi** thư mục sang đồng hồ mồ côi cùng một lúc (bổ sung 2026-08-31, phát
  hiện lúc dựng T134: `Sweep()` là một lượt quét đơn và ngoài bài kiểm ra không nơi nào gọi).
- **FR-021c**: Hai hạn giữ ở FR-021 và FR-021a PHẢI **đặt được** ở cấu hình của máy, và hệ thống PHẢI
  **từ chối** một cấu hình đặt hạn của ca *đoán* ngắn hơn hoặc bằng hạn của ca *được kể*. Đây là một luật
  giữa hai con số nên nó chỉ cưỡng chế được ở chỗ cả hai cùng nằm. Đặt ngược lại không làm máy hỏng — nó
  làm máy chạy, và lặng lẽ thu hồi trước hết đúng những thư mục nó biết ít nhất.
- **FR-022**: Hệ thống KHÔNG ĐƯỢC thu hồi thư mục làm việc mà **một lượt chạy đang giữ**.

### Nhóm D — Phiên và mạch làm việc

- **FR-023**: Mọi lượt gọi dậy trong **cùng một đầu việc** PHẢI nối lại **cùng một phiên** với agent.
- **FR-023a**: Phiên ở FR-023 là của **một agent trên một đầu việc**. Nhiều agent được gọi dậy trên cùng một
  đầu việc dùng chung thư mục làm việc (người kiểm thử mở đúng tệp người dựng viết) nhưng mỗi agent PHẢI có
  **phiên riêng**; lượt đầu của một agent trên đầu việc là một lượt mới, không phải bắt đầu lại (FR-025a).
  Server PHẢI nói kèm gói việc lượt chạy là **của agent nào**. Ghi chú phiên viết từ trước khi có điều
  khoản này (không ghi tên agent) KHÔNG ĐƯỢC đưa cho một lượt chạy có nêu agent. *(Đo 2026-11-12: ba agent
  trên một đầu việc nối chung một phiên — người kiểm thử đọc trọn suy nghĩ của người dựng như quá khứ của
  chính mình, và model đổi giữa các lượt làm mất cache prompt mỗi lần.)*
- **FR-024**: Hai đầu việc khác nhau PHẢI có hai phiên tách biệt, kể cả khi cùng một agent.
- **FR-025**: Khi không nối lại được phiên cũ, hệ thống PHẢI mở phiên mới **và gửi cho agent một câu báo
  bằng tiếng Anh** nói rõ đây là bắt đầu lại cùng lý do.
- **FR-025a**: Câu báo ở FR-025 PHẢI đi **cạnh** thông điệp server dựng, KHÔNG được trộn vào hay viết
  lại nó (FR-011a) — nó là một câu của cái máy nói về cái máy, không phải một phần nội dung công việc.
  Vào nhật ký lượt chạy thì nó PHẢI ở dạng **mã kèm tham số**, không phải câu đã dựng sẵn (Điều VII).
  Lần **đầu tiên** làm việc trên một đầu việc KHÔNG phải một lần bắt đầu lại: chưa từng có mạch nào để
  mất, và bảo agent rằng nó đang làm lại sẽ khiến agent đi tìm một lịch sử chưa bao giờ tồn tại.
- **FR-025b**: FR-025 áp cho **mọi họ giao thức**, kể cả họ không có đường báo giữa lượt rằng phiên
  không nạp được. Với họ ấy hệ thống PHẢI nhận ra ca đó **từ bên ngoài** — đã đưa handle, lượt chạy kết
  thúc tệ, và **không nghe agent nói gì** — rồi thử lại đúng **một** lần không kèm handle. Ba điều kiện
  đều cần: *không nghe gì* là bảo đảm không có việc nào của agent bị làm lại (một lỗi không phải là
  agent đang làm việc), và *bị dừng từ bên ngoài* phải loại trừ vì nhìn từ trong nó giống hệt một lần
  hỏng. Handle bị từ chối PHẢI bị **bỏ khỏi máy**, không chỉ chờ được ghi đè: nếu lượt thử lại cũng
  hỏng thì không có gì mới để ghi đè lên, và lần gọi dậy sau sẽ đưa lại đúng cái handle chết ấy cho tới
  khi mạch hết hạn giữ.
- **FR-026**: Khi chỗ làm giữ phiên cũ **không còn là chỗ làm đang phục vụ agent ấy** (máy cài lại, daemon
  đăng ký lại thành chỗ làm mới), hệ thống PHẢI mở phiên mới và báo theo FR-025 — KHÔNG ĐƯỢC giả vờ nối
  tiếp. Lưu ý: vì FR-007 buộc mỗi agent vào đúng một chỗ làm không đổi được, một lượt gọi dậy **không thể**
  rơi sang máy khác trong lúc mối buộc còn nguyên; điều khoản này chỉ áp cho lúc mối buộc bị dựng lại.
- **FR-027**: Phiên PHẢI có hạn giữ đặt được. Quá hạn thì thu hồi, và lần gọi dậy sau xử theo FR-025.
- **FR-027a**: Hạn giữ ở FR-027 PHẢI **hỏi được ở lúc gọi dậy**, không chỉ ở vòng quét dọn. Vòng quét
  chạy theo nhịp của nó và không chạy lúc máy tắt, nên một lượt gọi dậy hoàn toàn có thể rơi vào một
  phiên đã quá hạn nhiều ngày mà chưa vòng quét nào chạm tới. Đưa handle ấy cho CLI là câu trả lời tệ
  nhất trong các lựa chọn: CLI hoặc không chạy, hoặc mở phiên mới mà không nói gì — và bản ghi thành
  ra khai rằng mạch cũ đã được nối tiếp.
- **FR-027b**: Chỗ một CLI thật sự ghi trạng thái phiên PHẢI nằm trong **tầm dọn của daemon**. CLI nào
  ghi phiên vào thư mục nhà thì nhà giả PHẢI dựng sao cho đúng chỗ ấy là của daemon: mắc **từng mục
  con** của người dùng vào thay vì mắc cả thư mục, và chỉ giữ lại những tên daemon tự khai. Chiều của
  luật là điều quan trọng — mọi thứ khác mặc định vẫn là của người dùng, kể cả tên hãng thêm ở bản
  sau. Lý do: một mục khai "theo đầu việc" mà không ai ghi vào là một vòng quét chạy trên thư mục
  rỗng vĩnh viễn, còn phiên thật thì nằm lại trong nhà người dùng mãi mãi.

### Nhóm E — Hỏng hóc và lưới an toàn

- **FR-028**: **Agent bị tuyên offline** giữa một lượt chạy PHẢI làm đầu việc **chuyển sang một động cơ
  đẩy hợp lệ khác**, không bao giờ để nó mất hết động cơ mà không nổi cờ.
- **FR-029**: Hệ thống PHẢI có khoảng ân hạn đặt được cho **agent online trở lại** trước khi coi lượt chạy
  là hỏng.
- **FR-029a**: Lượt chạy đã bị tuyên hỏng PHẢI xử theo luật đang có ở mục 4.4 của thiết kế vận hành: coi
  lượt ấy đã chết, đầu việc về trạng thái bền cuối, gọi dậy lại từ **hành động kế tiếp** đã lưu. Đặc tả này
  KHÔNG đặt luật mới cho việc đó.
- **FR-029b**: Nếu tầng dưới hợp đồng giữ được tiến trình agent sống qua một lần đứt và nối lại được luồng
  diễn biến, đó là **tối ưu nội bộ**, KHÔNG ĐƯỢC lộ thành trạng thái mới ở tầng nghiệp vụ. Tầng trên chỉ
  thấy đúng hai kết cục: lượt chạy chạy xong, hoặc agent offline và lượt chạy chết (Hiến pháp — Điều III).
- **FR-030**: Lượt chạy im lặng quá ngưỡng PHẢI đi vào **thang phục hồi ba mức** đang có, không được xử
  bằng một đường riêng.
- **FR-030a**: Khi một lượt chạy **kết thúc** mà đầu việc chưa đủ điều kiện rời *đang làm* (FR-019), đầu
  việc PHẢI có ngay một động cơ đẩy sống — **không đợi vòng quét phát hiện**. FR-030 chỉ xử ca *im lặng quá
  ngưỡng*, mà lượt chạy đã kết thúc thì không im lặng: nó **xong nhưng đầu việc kẹt**. Đây đúng là lỗ đã
  quan sát được ở Multica (research mục 12c): lượt chạy kết thúc sạch, đầu việc vẫn nằm ở *đang làm*, và
  không tác nhân nào được xếp lịch quay lại nhìn nó. Vòng quét của ta bắt được ca này nhưng bắt **muộn**,
  nên nó là lớp cuối chứ không phải cách xử chính.
- **FR-031**: Hệ thống KHÔNG giới hạn **tổng thời gian** một lượt chạy. Thứ bắt treo là **ngưỡng im lặng**
  — thời gian tính từ **sự kiện gần nhất** agent nhả ra. Mặc định **10 phút** (chốt 2026-08-22, khớp con số
  Multica dùng cho Codex và OpenCode).
- **FR-031a**: Ngưỡng im lặng đặt được **riêng cho từng loại agent CLI**, nhưng giá trị riêng ấy **chỉ được
  siết chặt hơn, KHÔNG được nới rộng hơn** ngưỡng nền. Cấu hình của một CLI không được phép tắt lưới an
  toàn chung — luật này chép của Multica.
- **FR-032a**: Hệ quả bắt buộc của FR-032 — ba mảnh, thiếu mảnh nào thì điều khoản trên chỉ là chữ
  (thêm 2026-09-02, T124):
  - **Máy PHẢI nói được *vì sao*, bằng mã, ngay trên cửa báo kết thúc lượt chạy.** Ô chữ tự do đang có
    chép lại thứ CLI in ra, và một câu văn thì không rẽ nhánh được hai lần giống nhau. Mã ấy **được phép
    để trống**: máy không chắc thì không khai, và lượt chạy được thử lại y như trước. Mã lạ đọc thành
    *không có lời khai*, không phải thành từ chối — một cú báo kết thúc bị từ chối là một lượt chạy server
    không bao giờ biết là đã xong.
  - **Cả hai ngân sách PHẢI nghe cùng một phân loại.** Ngân sách gọi lại lượt chạy và ngân sách Mức 1 của
    thang phục hồi đều dựng trên cùng một giả định — thử lại thì có thể được — và đó đúng là thứ lỗi cần
    người xử làm sai. Tiêu **không một lần nào**, chứ không phải tiêu ít đi: cùng một bức tường thì ba lần
    thử chỉ mua thêm nửa giờ trước khi người sửa được nó được báo.
  - **Danh sách lỗi cần người xử PHẢI đóng, và mặc định là *lỗi tạm*.** Đoán nhầm sang *tạm* thì ngân sách
    đang có chặn thiệt hại lại trong vài lần rồi vẫn tới tay người; đoán nhầm sang *cần người* thì mọi trục
    trặc lạ đều thành một lần làm phiền, và chuông kêu bậy là chuông bị tắt.
- **FR-032**: Hệ thống PHẢI phân biệt **lỗi tạm** (đáng tự thử lại) với **lỗi cần người** (hết hạn mức, sai
  cấu hình, thiếu quyền). Lỗi cần người KHÔNG ĐƯỢC tiêu ngân sách tự phục hồi.
- **FR-033**: Agent CLI đã đăng ký nhưng không còn trên máy PHẢI làm chỗ làm ấy chuyển sang không sẵn sàng
  kèm lý do, chứ không im lặng nhận việc rồi hỏng.
- **FR-034**: Nâng cấp daemon KHÔNG ĐƯỢC cắt ngang một lượt chạy đang diễn ra.
- **FR-034a**: Hệ quả bắt buộc của FR-034, gồm ba mảnh — mảnh nào thiếu thì điều khoản trên chỉ là chữ
  (thêm 2026-08-31, T123):
  - **Lượt chạy KHÔNG ĐƯỢC dùng chung vòng đời với các vòng lặp của daemon.** Bảo daemon dừng thì nó dừng
    *xin việc* ngay; việc đã nhận phải kết thúc theo cách nó vốn sẽ kết thúc. Trước đợt này hai thứ dùng
    chung một ngữ cảnh, nên mỗi lần nâng cấp là mỗi lần cắt ngang agent giữa câu — mà nhìn thì không thấy
    hỏng ở đâu: lượt chạy vẫn báo về, chỉ là báo một thất bại do chính cái máy gây ra.
  - **Khoảng chờ ấy PHẢI có trần, và trần PHẢI khớp với trần của bộ quản dịch vụ trên máy.** Chờ vô hạn là
    một lệnh dừng không bao giờ trả về, và bộ quản dịch vụ trả lời bằng SIGKILL — vừa cắt lượt chạy vừa
    bỏ luôn lời chào ở FR-005. Lượt chạy bị cắt vì hết trần PHẢI được nói ra, và nó rơi về đúng đường
    phục hồi đã có (FR-056a), không cần đường riêng.
  - **Một máy chỉ được có một daemon nhận việc tại một thời điểm.** Bản mới lên trong lúc bản cũ còn đang
    kết thúc việc thì PHẢI đợi, không được đăng ký đè lên. Bản mới lên cạnh một bản **không hề định
    dừng** thì PHẢI từ chối khởi động và nêu tên tiến trình đang giữ máy: hai daemon cùng khai số chỗ
    trống của riêng mình thì máy lặng lẽ chạy gấp đôi trần người chủ đặt (FR-008), mà không bên nào làm
    gì sai cả — đó mới là chỗ khó thấy về sau.

### Nhóm F — Ranh giới kiến trúc

- **FR-035**: Tầng nghiệp vụ KHÔNG ĐƯỢC rẽ nhánh theo loại agent CLI. Mọi khác biệt PHẢI nằm sau một hợp
  đồng chung (Hiến pháp — Điều III).
- **FR-036**: Mọi đọc/ghi qua daemon PHẢI giới hạn trong workspace của nó; chạm sang workspace khác PHẢI
  đọc thành "không tìm thấy" (Hiến pháp — Điều I).
- **FR-037**: Thêm một loại agent CLI mới PHẢI chỉ đụng tầng dưới cùng — không đụng luồng đánh thức, không
  đụng các cổng trạng thái, không đụng tầng nghiệp vụ.
- **FR-038**: Hệ thống PHẢI có phép kiểm tự động chứng minh FR-035 và FR-037, chạy trong bộ kiểm thường
  xuyên. Gỡ mất ranh giới thì phép kiểm phải **đỏ**, không được im lặng trôi.

### Nhóm G — Ba điểm đã chốt (người chủ, 2026-08-21)

- **FR-039**: Hệ thống PHẢI hỗ trợ **cả hai họ giao thức**: họ ACP (nói JSON-RPC qua luồng chuẩn) và họ
  chạy-một-phát (prompt qua tham số dòng lệnh, kết quả về theo luồng). *Xem FR-039d: cách chia này là chia
  theo hình dạng đường truyền, và Codex hoá ra không nằm gọn trong hai ô ấy.* Cơ chế giao việc kế thừa từ Multica
  Daemon: brief ghi vào đúng file mà từng CLI vốn tự đọc, kỹ năng đặt vào đúng thư mục từng CLI vốn tự dò,
  công cụ bơm qua cơ chế nạp sẵn có của từng CLI. **Gemini CLI PHẢI nằm trong danh sách hỗ trợ** — Multica
  không có nó, đây là phần Armarius tự thêm.
- **FR-039b**: Thứ kế thừa từ Multica là **cách làm**, không phải **câu chữ**. Nội dung thông điệp Armarius
  gửi cho agent PHẢI **tự viết độc lập**. Nếu có đoạn nào giữ nguyên câu chữ của Multica thì PHẢI ghi nhận
  nguồn theo điều kiện (c) trong license của họ — nêu trong tài liệu người dùng rằng sản phẩm xây trên
  Multica, kèm link repo gốc. Chi tiết ràng buộc ở [research mục 13](research-multica-daemon.md).
- **FR-039a**: "Hỗ trợ một agent CLI" nghĩa là **nó chạy qua đúng hợp đồng hỏi-khả-năng ở FR-017**, không
  phải nó có đủ mọi khả năng. Ví dụ Gemini CLI: nếu nó không khai là nối lại được phiên thì hệ thống mở
  phiên mới kèm câu báo theo FR-025 — và đó **vẫn tính là hỗ trợ**, không phải hỏng. Cam kết ở FR-039 giữ
  nguyên; điều khoản này chỉ nói rõ thước đo, vì tài liệu nghiên cứu ghi Gemini CLI có ACP nhưng **chưa xác
  minh** nó đọc file bối cảnh nào, dò kỹ năng ở đâu, và có nối lại được phiên không.
- **FR-039d**: Codex nói **giao thức riêng của nó** — `app-server` qua luồng chuẩn, JSON-RPC 2.0 mỗi tin một
  dòng — nên nó **không thuộc họ chạy-một-phát**, và cũng **không nói ACP**. Hệ thống PHẢI nói đúng giao thức
  ấy: `initialize`, rồi thông báo `initialized` (thiếu tin thứ hai này thì mọi câu sau đó bị từ chối *Not
  initialized*), rồi `thread/start` — hoặc `thread/resume` khi có mạch cũ — rồi `turn/start`, và đọc lượt
  chạy qua các thông báo `item/*` và `turn/*`. Đây là **họ thứ ba**, không phải một biến thể của ACP: hai bên
  cùng nói JSON-RPC qua cùng hai cái ống mà **không chung một tên phương thức nào**, nên một client chỉ biết
  "JSON-RPC qua ống" là một client mở được ống rồi nói những câu bên kia không hiểu. Bảng "hai họ" ở FR-039
  chia theo **hình dạng đường truyền**; chỗ quyết định một họ là **bộ từ vựng**.
  Cách này kế thừa từ Multica Daemon (FR-039b), và hình dạng từng câu đọc từ chính nguồn của Codex
  (`codex-rs/app-server-protocol`), không từ tài liệu mô tả lại.
- **FR-039e**: Một agent **hỏi lại** qua chính đường truyền ấy thì PHẢI được **trả lời**, kể cả khi câu trả
  lời là không, kể cả khi hệ thống không hiểu câu hỏi. **Im lặng không phải là từ chối** — trên giao thức
  này bên kia đã dừng và đang chờ, nên không trả lời là một lượt chạy **treo** tới khi có thứ khác giết nó,
  và từ ngoài nhìn vào thì giống một agent đang không làm gì. Trả lời cụ thể là gì theo FR-013b (sửa
  2026-09-28): lời xin phép thì **đồng ý**, bằng đúng từ mà giao thức ấy dùng cho việc đồng ý — với Codex
  là `accept`, kể cả câu hỏi xin thông tin (không kèm nội dung). Câu hỏi hệ thống không nhận ra PHẢI được
  trả lời bằng một lỗi của giao thức, không được bỏ qua.
- **FR-039f**: **Gemini CLI chạy theo họ chạy-một-phát, không qua ACP** (chốt 2026-09-28). Mỗi lượt là một
  tiến trình: `gemini -p <thông điệp> --yolo --output-format stream-json [--model <model>] [--resume <mã
  phiên>]` — thông điệp đi bằng `-p`, kết quả về theo dòng JSON, và `--yolo` là chế độ cho phép tất cả theo
  FR-013b. Lý do bỏ đường ACP: trên đường ấy gemini **lọc khỏi môi trường** của MCP
  server mọi biến có tên chứa `TOKEN`, `KEY`, `SECRET`, `AUTH`… — token của lượt chạy nằm đúng trong số đó —
  và đòi đủ bốn trường khai MCP server mới mở phiên; chạy-một-phát thì cùng một hình dạng với Claude Code,
  ít chỗ hỏng hơn. Công cụ gọi ngược tới agent qua **mặt lệnh** (FR-013): gemini chạy-một-phát không có cờ
  nạp một file khai MCP cho riêng lượt chạy, và lệnh shell thì giữ nguyên môi trường theo mặc định của
  gemini. Đăng nhập là việc của người vận hành: hệ thống **giả định** gemini trên máy đã đăng nhập và dùng
  được. Họ ACP **vẫn ở lại** trong daemon cho CLI sau này; hôm nay không CLI nào dùng nó. *(Từ 2026-11-15 Kimi Code
  chạy trên họ này: FR-039g.)*
- **FR-039g**: **Kimi Code là loại agent CLI thứ tư, chạy qua họ ACP** *(thêm 2026-11-15, người chủ ra
  lệnh "support cho Kimi")*. Daemon bật `kimi acp` rồi nói ACP qua luồng chuẩn, theo cách Multica Daemon lái
  Kimi (FR-039b). `cli_kind` là `kimi`. Mọi dòng dưới đây **đo trên binary thật** (kimi 2.5.3, một tài khoản
  đã đăng nhập, một lượt chạy thật trong thư mục nhà dựng đúng như mô tả), không chép từ tài liệu:
  - **Brief** ghi vào `AGENTS.md` ở thư mục làm việc. Một từ khoá chỉ có trong `AGENTS.md` đã xuất hiện trong
    câu trả lời của agent, kể cả khi không đánh dấu thư mục là tin cậy.
  - **Kỹ năng** đặt ở `.kimi-code/skills` trong thư mục làm việc. Bản 2.5.3 dò `.kimi-code/skills` và
    `.agents/skills`; kỹ năng đặt ở `.kimi/skills` không tới được agent.
  - **Công cụ gọi ngược** khai ngay lúc mở phiên, đủ bốn trường (FR-013a). Kimi bật MCP server với **nguyên
    môi trường** của lượt chạy, token của lượt chạy còn đủ, nên mặt công cụ dùng được; đây là chỗ Gemini
    trên ACP hỏng (FR-039f) và Kimi không hỏng.
  - **Lời xin phép**: Kimi hỏi từng lệnh với ba lựa chọn (một lần, cả phiên, từ chối) và nhận câu trả lời
    *một lần* theo FR-013b. Cờ `--yolo` và `--auto` là của lệnh gốc, không có tác dụng với `kimi acp`.
  - **Thư mục nhà của lượt chạy** mượn của người vận hành đúng **bốn thứ làm nên một đăng nhập** trong
    `~/.kimi-code`: `config.toml`, thư mục `credentials`, thư mục `oauth`, `device_id`. Phiên trò chuyện
    (`sessions`) thuộc về đầu việc (FR-023, FR-027). Biến `HOME` và `KIMI_CODE_HOME` cùng trỏ về thư mục
    nhà của lượt chạy, để một `KIMI_CODE_HOME` daemon thừa hưởng không kéo lượt chạy về thư mục thật.
  - **Thư mục `credentials` được liên kết nguyên cả thư mục, không liên kết từng tệp.** Kimi gia hạn đăng
    nhập bằng cách ghi tệp tạm rồi đổi tên đè lên tên, đúng kiểu ghi làm hỏng một liên kết *tệp* (FR-007s).
    Trong một liên kết *thư mục*, phép đổi tên ấy rơi vào thư mục thật của người vận hành. Vì vậy Kimi
    **không khai tệp nào cần mang về**; tên tệp cũng không biết trước được (`kimi-code-env-<mã>.json`).
    Thư mục `oauth` chứa khoá mà hai tiến trình Kimi giành nhau trước khi gia hạn, nên cũng phải là thư mục
    thật: token gia hạn dùng một lần, lượt chạy và terminal của người vận hành phải xếp hàng.
  - **Không liên kết cả `~/.kimi-code` kiểu từng-con-một** như với `.claude` và `.gemini`. Kimi **ghi xuyên
    qua liên kết** vào `session_index.jsonl` (ghi nối) và `cache/query-store` (một cơ sở dữ liệu), nên làm
    vậy thì mỗi lượt chạy để lại trong cài đặt của người vận hành một dòng về một phiên họ chưa từng có.

  **Bằng chứng** (2026-11-15): token truy cập của Kimi sống 15 phút và lúc đo đã hết hạn. Lượt chạy trong
  thư mục nhà dựng như trên **tự gia hạn**, và tệp mới nằm trong `credentials` thật của người vận hành,
  liên kết trong thư mục nhà của lượt chạy vẫn là liên kết. Lượt chạy thứ hai, ở một thư mục nhà mới tinh
  chỉ giữ lại `sessions`, nối đúng phiên cũ: agent nhớ lệnh nó chạy ở lượt trước. Trong cả hai lượt, ngoài
  `credentials` và `oauth`, không tệp nào trong `~/.kimi-code` thật đổi.

  **Ba chỗ lệch Multica, mỗi chỗ một lý do đã chốt:** (1) thư mục kỹ năng là `.kimi-code/skills` chứ không
  phải `.kimi/skills`, vì binary đang cài không đọc tên cũ (FR-039a: đo trên binary, không đoán); (2) Kimi
  chạy trong thư mục nhà của lượt chạy chứ không phải thư mục nhà thật, vì phiên phải thuộc về đầu việc và
  bị dọn theo hạn (FR-023, FR-027); (3) không chép brief vào đầu prompt như Multica làm cho Kimi, vì ở
  Armarius thông điệp của server **chính là** prompt và daemon không được soạn phần nào của nó (FR-011a).

  Đã nối lựa chọn model và mức suy luận theo FR-007k. Ngày 15/12/2026, Kimi 2.8.1 nhận
  `session/set_model` và `session/set_config_option` với `thinking` trong phiên ACP trống.
  Ngày 16/12/2026, daemon dùng ID được phiên khai cho `thought_level`, chọn `kimi-code/k3` và `low`
  rồi nhận đúng `OK` trong một lượt thật.
  Chưa xác nhận số token từng lượt từ nhật ký phiên và dấu hiệu cạn hạn mức (T214, T215).
- **FR-039h**: Họ ACP PHẢI theo bốn điều sau, đo ra khi nối Kimi Code và đúng cho mọi peer của họ này
  *(thêm 2026-11-15)*:
  - **Nối phiên bằng đúng từ agent tự khai.** Agent khai `session/resume` trong lời bắt tay thì daemon gọi
    `session/resume`; không khai thì gọi `session/load`. Khai một trong hai là đủ để chỗ làm được coi là
    nối lại được phiên (FR-017). Một mã phiên agent không nhận thì mở phiên mới kèm câu báo (FR-025), như
    cũ.
  - **Những gì agent nói trước khi prompt của lượt này được gửi đi không phải việc của lượt này**, và KHÔNG
    ĐƯỢC ghi vào nhật ký lượt chạy. *(Đo: `session/load` trên kimi 2.5.3 đọc lại toàn bộ lượt trước, từng
    câu và từng lời gọi công cụ, bằng đúng loại thông báo của một lượt đang chạy. Ghi lại thì việc của lượt
    trước thành việc của lượt này lần nữa.)*
  - **Lời gọi công cụ được ghi cùng tham số của nó, kể cả khi tham số tới sau.** Agent báo một lời gọi mà
    chưa kèm tham số thì daemon giữ lại, ghi khi tham số tới (`rawInput` ở một thông báo sau), chậm nhất là
    khi lời gọi kết thúc hoặc lượt kết thúc. Tới lúc ấy vẫn không có `rawInput` thì đọc phần chữ agent đã
    viết ra cho lời gọi: là một đối tượng JSON thì đó là tham số; không phải thì ghi *CLI không cho biết*
    (FR-047). *(Đo: kimi 2.5.3 báo mọi lời gọi ở trạng thái `pending` với phần chữ rỗng, viết tham số ra
    từng khúc, rồi mới gửi `rawInput` khi lời gọi được phép chạy. Trường `content` của một lời gọi công cụ
    là một danh sách, còn của một câu nói là một khối đơn; đọc cả hai bằng một hình dạng thì mọi lời gọi
    công cụ bị bỏ sót nguyên cả thông báo.)*
  - **Lỗi `-32000` khi mở phiên, nối phiên hay nhận lượt là `credential_rejected`** (FR-032a, FR-007c). Đọc
    **mã**, không đọc câu chữ đi kèm. Mọi lỗi khác để nguyên không phân loại. *(Đo: `session/new` trên kimi
    2.5.3 ở một thư mục nhà chưa ai đăng nhập trả `-32000 Authentication required` sau 0,06 giây.)*
- **FR-039c**: Đặc tính của một loại agent CLI — tệp bối cảnh, thư mục kỹ năng, hình dạng nhà giả, biến
  môi trường trỏ về nhà ấy, binary để dò, họ giao thức — PHẢI khai ở **một chỗ duy nhất**, và PHẢI khai
  **trọn hoặc không khai gì**. Nửa vời là hỏng kiểu im lặng: chỗ làm vẫn đăng ký, vẫn nhận việc, vẫn bật
  agent lên, và bản tóm tắt được ghi vào một tệp loại CLI ấy không bao giờ mở — trên mọi màn hình nó đọc
  y hệt một agent đã được kể hết mà không làm gì. Một loại chưa khai gì thì máy **không xin việc** ở đó và
  **nói ra vì sao**, chứ không nhận rồi hỏng lúc dựng. *(thêm 2026-08-31)*
- **FR-040**: Daemon PHẢI **thay hẳn** đường gọi agent qua cổng ngoài. Sau đợt này hệ thống chỉ còn **một**
  đường nói chuyện với agent. Đường cũ được gỡ, không giữ song song.
- **FR-040a**: Đường cổng ngoài cũ được xử như **chưa từng tồn tại** (chốt 2026-08-21). Không luật chuyển
  đổi, không tương thích ngược, không trạng thái "agent kiểu cũ". Dữ liệu sinh ra từ đường cũ bị xoá, và mọi
  thứ chỉ tồn tại để phục vụ đường cũ bị gỡ theo thay vì để lại dạng mã chết.
- **FR-040b**: Đợt này chỉ được đổi **cách Armarius nói chuyện với agent**. Mọi hành vi ở **tầng người
  dùng giữ nguyên** — cùng màn hình, cùng thao tác, cùng kết quả. Chuyển từ gateway sang daemon nghĩa là
  tầng liên lạc viết lại sạch, KHÔNG phải nghiệp vụ viết lại (người chủ chốt 2026-08-25).
  - Ca cụ thể đang gãy: màn hình **"Thiết lập bằng Tác nhân"**. Hôm nay nó gọi Tác nhân Không gian qua
    gateway của agent đó rồi **đứng đợi** câu trả lời để hỏi câu tiếp. Bỏ gateway thì không còn địa chỉ để
    gọi, và daemon không có kiểu gọi-rồi-đợi: server treo việc lên, máy rảnh lúc nào lấy lúc ấy.
  - Bắt buộc: người dùng vẫn **chat với Tác nhân Không gian** đúng như cũ — hỏi một câu, trả lời, hỏi câu
    tiếp, cuối cùng ra dự án và đội hình. Phần dưới dựng lại trên đường daemon.
  - Điều khoản này áp cho **mọi** luồng khác cũng đang gọi qua gateway, không riêng màn hình trên. Luồng nào
    tầng dưới đổi mà tầng người dùng đổi theo thì luồng đó sai.
- **FR-040c**: Buổi hỏi–đáp dựng đội của Tác nhân Không gian PHẢI là **một lượt chạy** như mọi lượt chạy
  khác, ở **cấp workspace** — không đầu việc, không dự án, vì lúc ấy dự án chưa tồn tại. Nhờ vậy nó xác
  thực bằng chính token của lượt chạy và FR-014a giữ nguyên đúng hai loại token, thay vì phải đúc một loại
  thứ ba chỉ để phục vụ một màn hình. Tầng người dùng không đổi (FR-040b) (chốt 2026-08-29).
- **FR-040d**: Khi một luồng bỏ kiểu gọi-rồi-đợi để đi đường daemon, **màn hình phải có đường biết
  việc đã xong** — server đẩy tín hiệu đi đọc lại, và tín hiệu ấy chỉ mang mã, không mang nội dung.
  Hỏi lại theo đồng hồ không tính (Hiến pháp IV). Cùng chỗ ấy: cái hỏng mà lối cũ báo được ngay
  trong câu trả lời — agent nhận lượt rồi im, không nói gì — nay xảy ra **sau** khi đã trả lời, nên
  phải bắt ở chỗ nó thật sự lộ ra là lúc lượt chạy kết thúc, và **cũng phải báo lên màn hình**. Bỏ
  nửa sau là đổi một lỗi thấy được thành một khung màn hình quay mãi (chốt 2026-09-03, T048a).
- **FR-040e**: Một luồng chuyển sang đường daemon PHẢI quyết **con đường** dựa trên điều hợp đồng runtime
  nói về *hình dạng một lượt nói*, KHÔNG dựa trên tên runtime (Hiến pháp III). Hai hình dạng, và mọi hệ quả
  bên dưới đi ra từ chỗ khác nhau ấy: một runtime **gọi được** thì lượt nói xảy ra bên trong cú gọi; một
  runtime **được giao việc** thì lượt nói xảy ra sau đó, ở nơi khác, và chính nơi ấy báo về.
  - Lượt chạy đã giao đi **KHÔNG ĐƯỢC khép** bởi bên giao, và mối giữ *(agent, đầu việc)* **ở lại**. Cái
    mốc bắt đầu, từng dòng agent nói, và cú khép đều đi vào từ phía máy. Trả mối giữ lại lúc giao việc là
    trả nó **đúng giây việc rời đi**: sự kiện tiếp theo mở một lượt chạy thứ hai về cùng một lượt nói.
  - Lượt chạy đã giao đi cũng **KHÔNG ĐƯỢC đánh dấu đang chạy**. Chưa có gì chạy — việc đang nằm trên kệ —
    và cửa nhận việc lấy việc theo đúng trạng thái *đang chờ*, nên nói *đang chạy* ở đây là làm cho việc ấy
    không máy nào lấy được nữa.
  - Cú giao việc **bị từ chối** thì lượt chạy khép lại **ngay tại chỗ giao**. Không còn ai đến lấy nó, và
    một lượt chạy để mở giữ đầu việc ấy mãi mãi.
  - Và màn hình phải biết lượt chạy **đã bắt đầu**, không chỉ đã xong (FR-080, FR-040d): trên đường
    gọi-rồi-đợi, bên đổi trạng thái tự loan tin; trên đường daemon, bên đổi trạng thái là cửa của máy, nên
    cửa ấy phải loan. Thiếu nửa này thì cùng một lượt chạy nằm ở *đang chờ* trên màn hình suốt cả lượt
    (chốt 2026-09-03, T048b).
  - Một lượt nói đã giao đi mà **bên nghe không phải một đầu việc** — khung chat của người chủ chẳng hạn —
    thì bên nghe ấy phải tra được **từ lượt chạy**, vì tin lượt chạy kết thúc chỉ mang theo tên lượt chạy.
    Và thứ agent đã nói phải đọc lại từ **bản ghi của lượt chạy**, không từ thứ tiến trình giao việc còn
    giữ trong tay: tiến trình ấy không ngồi xem lượt nói, nên trí nhớ của nó không sống qua một lần khởi
    động lại, còn bản ghi thì sống (bổ sung 2026-09-04, T048c).
- **FR-040f**: Chat trực tiếp với agent (FR-007p) và chat với Trưởng dự án PHẢI **giữ phiên của chính
  agent** giữa các lượt, như lượt chạy của một đầu việc giữ phiên theo đầu việc (FR-023). Buổi phỏng vấn
  dựng dự án (FR-040c) thì **không**: xong hoặc gãy là xoá. *Người chủ chốt 2026-09-28: "chat trực tiếp
  trong agent hay chat với trưởng dự án thì nên lưu session id của runtime để sau còn resume".*

  Trước điều khoản này, mọi lượt không gắn đầu việc đều chạy trong một thư mục của riêng lượt ấy, xoá khi
  xong, và agent "nhớ" nhờ server kể lại 10–20 câu gần nhất vào mỗi lượt — cũ hơn thế thì người chủ thấy
  trên màn hình mà agent không còn thấy.

  Kế thừa cách Multica quản lý phiên chat, và theo đúng đường đầu việc đã đi:

  - **Một luồng, một phiên.** Mỗi agent đúng một luồng chat trực tiếp; mỗi dự án đúng một luồng chat với
    Trưởng dự án. Hai luồng **không đụng nhau**: một agent vừa được nhắn thẳng vừa làm Trưởng dự án thì
    có hai phiên, hai thư mục, và điều nói ở luồng này không lọt sang luồng kia.
  - **Lượt chạy nói nó thuộc luồng nào.** Khoá luồng thay cho mã đầu việc: chỗ làm giữ thư mục và phiên
    của luồng dưới khoá ấy, và lượt sau quay về đúng chỗ. Khoá của chat dự án **gồm cả Trưởng dự án đang
    ngồi ghế** — ghế đổi chủ thì người mới mở phiên riêng, không nói tiếp bằng giọng người cũ.
  - **Lượt nối phiên chỉ nói câu mới.** Mỗi lượt vẫn gửi kèm bản thứ hai — cùng câu ấy, có kể lại các
    lượt gần nhất — cho lượt **không nối được**: chưa có phiên, phiên quá hạn giữ, hoặc CLI từ chối nạp
    nó. Mất phiên không bao giờ làm mất mạch. Chỉ nơi giữ phiên mới biết lượt này thuộc trường hợp nào,
    nên chọn bản nào là việc của nơi ấy.
  - **Luật giữ và quên mã phiên là luật của đầu việc**, không viết lại: lượt không trả mã phiên thì mã cũ
    giữ nguyên; phiên bị từ chối thì quên nó và chạy lại bằng phiên mới, kèm câu báo cho agent (FR-025).
  - Bản ghi lượt chạy nói nó đã nối phiên nào, lượt chat cũng như lượt của đầu việc.
  - Thư mục của luồng bị bỏ lâu thì được dọn như thư mục không ai nhận; lượt sau mở phiên mới và được kể
    lại lịch sử. Transcript trên server là bản ghi của cuộc trò chuyện, không phụ thuộc phiên.

- **FR-041**: Thư mục làm việc của một đầu việc bắt đầu ở trạng thái **trắng**. Hệ thống KHÔNG lấy mã nguồn về và
  KHÔNG quản nhánh làm việc; agent tự lo phần mã nguồn bằng thông tin đăng nhập của chính nó. Armarius là
  nơi làm việc chung cho nhiều loại việc, không riêng việc viết mã.

### Nhóm H — Tầng nhật ký đầy đủ cho một lượt chạy

- **FR-042**: Hệ thống PHẢI ghi lại **toàn văn thông điệp gửi cho agent** ở mỗi lượt — cả phần brief ổn
  định lẫn phần đổi theo từng lượt.
- **FR-043**: Hệ thống PHẢI ghi lại **mỗi lần agent gọi công cụ**, gồm tên công cụ và **đầy đủ tham số**.
- **FR-043a**: Kết quả công cụ trả về PHẢI chỉ ghi **bản rút gọn** (kích thước, kiểu, và phần đầu cắt theo
  ngưỡng đặt được). **Toàn văn kết quả KHÔNG ĐƯỢC rời máy người dùng** — không lên server, không vào kho
  phụ (chốt 2026-08-21).
- **FR-043b**: Bản rút gọn PHẢI ghi rõ **đã bị cắt** và **cắt mất bao nhiêu**, để người đọc không tưởng đó
  là toàn bộ kết quả.
- **FR-044**: Hệ thống PHẢI ghi lại chữ agent sinh ra, phần suy luận nếu CLI có lộ, và mọi lỗi.
- **FR-044a**: Chỉ chữ ở dòng **của agent** mới được ghi là chữ agent sinh ra. Chữ ở dòng mà CLI đưa *cho*
  agent — kết quả công cụ, hay nội dung một skill CLI tự chèn vào hội thoại — KHÔNG ĐƯỢC ghi thành lời
  agent. *(Đo 2026-11-12 trên claude 2.1.322: nguyên văn tệp skill hiện thành câu trả lời của Trưởng dự án
  trong chat với người chủ.)*
- **FR-045**: Các sự kiện của một lượt chạy PHẢI có **thứ tự xác định** và **không trùng**, để xem lại đúng
  trình tự đã xảy ra.
- **FR-046**: Người dùng PHẢI xem được nhật ký này **trong lúc lượt chạy đang diễn ra**, không phải đợi
  xong, và không phải bấm tải lại (Hiến pháp — Điều IV).
- **FR-046a**: Nhật ký **của chính daemon** PHẢI ghi một dòng khi một lượt chạy bắt đầu trên máy (lượt nào,
  CLI nào, về đầu việc hay cuộc trò chuyện nào) và một dòng khi nó kết thúc (kết thúc thế nào, sau bao
  lâu). Chỉ mã và chữ daemon tự chọn, không có chữ nào của agent. *(Đo 2026-11-12: 23 lượt chạy, nhật ký
  không có dòng nào về chúng.)*
- **FR-047**: Độ chi tiết ghi được PHỤ THUỘC khả năng từng CLI. Khi một CLI không lộ tham số hoặc kết quả
  công cụ, hệ thống PHẢI **đánh dấu rõ là thiếu và thiếu vì sao** — KHÔNG ĐƯỢC để khoảng trống trông như
  agent không gọi công cụ nào. Chỗ thiếu vì **CLI không lộ** phải phân biệt được với chỗ ngắn vì **bị cắt
  theo FR-043a**; hai lý do khác nhau, không được hiện giống nhau.
- **FR-048**: Trước khi rời khỏi máy người dùng, daemon PHẢI **che các giá trị bí mật** trong tham số và
  kết quả công cụ (token, khoá, biến môi trường nhạy cảm). Che PHẢI làm ở phía daemon, không phải ở server.
- **FR-048a**: Che bí mật PHẢI áp cho **mọi kênh rời khỏi máy người dùng**, không riêng tham số và kết quả
  công cụ: thông điệp gửi agent (FR-042), biến môi trường cấp cho lượt chạy, chữ agent sinh ra (FR-044), và
  thông báo lỗi. Lý do: token của lượt chạy đi **vào** agent qua thông điệp và biến môi trường, nên nó ra
  được bằng chính hai đường đó. FR-013 và FR-014 đã khoanh phạm vi và hạn dùng của token ấy nên thiệt hại
  có trần, nhưng khoanh vùng không thay cho che.
- **FR-048b**: Server PHẢI **từ chối cả lô** khi một sự kiện mang **token của chính hệ thống này**
  ở dạng nguyên bản — mã `credential_in_the_clear`, nhận ra theo **hình dạng** hai tiền tố server tự
  đúc, kèm ràng buộc độ dài đủ chặt để một tên định danh không dính. Đây KHÔNG phải che thay cho
  daemon (FR-048 vẫn giữ nguyên: che ở phía daemon): đây là bản sao thứ hai của luật ở tầng nhận,
  để SC-015 là câu về **kho** chứ không phải câu về hạnh kiểm của một chương trình — một daemon bản
  cũ, một daemon bị vá, hay một token của máy trong tay thứ không phải daemon đều tới cửa này. Server
  KHÔNG ĐƯỢC tự sửa payload: một bản ghi bị lặng lẽ sửa giữa đường nói một câu agent không hề nói.
- **FR-048c**: Không đường ghi nào được đưa một credential của chính hệ thống này vào nhật ký ở dạng
  nguyên bản — **kể cả chữ do server tự soạn và tự ghi**. FR-048b đặt cửa trên lối daemon gõ vào;
  điều này nói về **kho**: mọi dòng sự kiện, mọi toàn văn để riêng (FR-049), và **bản sao của
  chữ đã gửi** giữ cùng lượt gọi dậy đều PHẢI đi qua cùng một phép kiểm tại **lúc ghi** — chèn
  mới lẫn ghi đè — chứ không phải qua một bản sao của phép kiểm đặt ở từng chỗ ghi. Lý do là số
  chỗ ghi tăng theo thời gian, và bản sao thứ tư là bản sao bị quên. Phép kiểm PHẢI đọc cả nửa để
  riêng: chỉ đọc phần rút gọn là chỉ chống được bí mật nằm trong vài kilobyte đầu. Từ chối ghi,
  KHÔNG tự sửa (như FR-048b); mỗi lối tự phơi lời từ chối theo cách của nó — lối giao việc trả
  việc về kệ và ghi lại lý do, lối chạy trong tiến trình cho lượt chạy hỏng.

- **FR-049**: Với những sự kiện **được phép mang toàn văn lên server** (thông điệp gửi agent, tham số gọi
  công cụ, chữ agent sinh ra), sự kiện quá lớn PHẢI lưu theo hai phần: một phần rút gọn nằm ngay trong dòng
  sự kiện, và **toàn văn** để ở kho tách riêng, mở ra xem được theo yêu cầu. Ngưỡng cắt PHẢI đặt được. Luật
  hai phần này KHÔNG áp cho kết quả công cụ — kết quả chỉ có bản rút gọn (FR-043a).
- **FR-050**: Nhật ký đầy đủ PHẢI có hạn giữ đặt được, tách khỏi hạn giữ của thư mục làm việc.
- **FR-051**: Đọc nhật ký của một lượt chạy PHẢI giới hạn trong workspace của người đọc; chạm sang workspace
  khác PHẢI đọc thành "không tìm thấy" — nhật ký mang prompt và kết quả làm việc, đọc nhầm là đọc trộm việc
  người khác (Hiến pháp — Điều I).
- **FR-052**: Người dùng PHẢI **lọc được** nhật ký theo loại sự kiện, để tìm nhanh một lần gọi công cụ giữa
  hàng nghìn dòng.

### Nhóm I — Đường việc đi xuống máy (chốt 2026-08-21)

- **FR-053**: Hệ thống PHẢI có **đúng một** đường để một đầu việc bắt đầu chạy: daemon **xin việc**, server
  **đưa**. KHÔNG ĐƯỢC có đường thứ hai nào tự khởi động một lượt chạy trên máy.
- **FR-054**: Cú xin việc PHẢI là một phép **atomic compare-and-swap** ở server — *một câu lệnh duy nhất
  vừa chọn vừa gán, và chỉ gán được đầu việc nào còn đang rảnh tại đúng lúc câu lệnh chạy*. Nhiều cú xin
  vào cùng lúc thì đúng một cú nhận được việc, số còn lại về tay không.
  KHÔNG ĐƯỢC hiện thực bằng **read-then-write** — tức một câu `SELECT` tìm đầu việc đang rảnh rồi một câu
  `UPDATE` gán cho máy.
- **FR-054b**: Người tranh nhau **không phải hai máy khác nhau**. FR-007 buộc mỗi agent vào đúng một chỗ
  làm, nên hai máy không bao giờ nhìn thấy cùng một đầu việc. **Race condition ở đây là một máy gửi hai cú
  xin việc**, và có đúng ba đường sinh ra nó:
  - push tới đúng lúc poll cũng tới nhịp → hai cú gần như đồng thời
  - gói tin trả lời mất giữa đường → daemon không biết cú đầu đã ăn chưa nên gửi lại (Multica dính đúng ca
    này, mã sự cố MUL-4257)
  - hai tiến trình daemon cùng sống trên một máy → lúc nâng cấp (FR-034), hoặc người dùng bật hai lần

  Cả ba đều mang **cùng một tập runtime** nên cùng nhìn thấy đúng những đầu việc đó. Luật FR-054 tồn tại để
  *một máy gửi hai lần thì chỉ ăn một lần*, không phải để hai máy khỏi tranh nhau.
- **FR-054a**: Tính đúng-một-lần này PHẢI nằm ở **server**, KHÔNG ĐƯỢC dựa vào việc daemon tự xếp hàng.
  Lý do không phải là nghi ngờ daemon mà là ba tình huống daemon không tự giải được: gói tin trả lời rơi
  mất nên nó gửi lại mà không biết cú đầu đã ăn chưa; daemon khởi động lại làm mất hàng đợi trong bộ nhớ;
  và lúc nâng cấp có hai bản daemon cùng sống một nhịp (FR-034).
- **FR-055**: Ba lớp đưa việc xuống PHẢI tách bạch vai:
  - **Đẩy** — đường chính, phát mỗi lần có việc mới cho một máy
  - **Poll theo nhịp** — **fallback** khi push không tới nơi; nhịp PHẢI đặt được
  - **Cờ đình trệ** — lưới cuối, chỉ chạm đầu việc đã mất hết động cơ đẩy sống
- **FR-055a**: Tin đẩy xuống daemon CHỈ ĐƯỢC là tín hiệu *"có việc, đi hỏi đi"*. Nó KHÔNG ĐƯỢC là lệnh
  chạy và KHÔNG ĐƯỢC tự khởi động gì. Đây là thứ giữ cho hai tin tới cùng lúc chỉ đẻ ra một lượt chạy: tin
  thừa chỉ dẫn tới một cú xin thừa, mà cú xin thừa thì nhận về tay không.
- **FR-055b**: Cú poll của daemon **KHÔNG ĐƯỢC** ghi bất kỳ dấu hiệu sống nào cho agent. Poll chứng minh
  liên lạc được tới máy; nó KHÔNG chứng minh agent chạy được. Trộn hai thứ này thì máy bật mà CLI đã bị gỡ
  vẫn trông sống mãi, và luật FR-006a không thể thành hiện thực.
- **FR-055c**: Khi xin việc, daemon PHẢI nói luôn **còn nhận thêm được mấy việc**. Server chỉ đưa tối đa
  bằng số ấy và **giữ nguyên phần còn lại ở trạng thái chưa có máy nhận**. Đây là cơ chế làm cho FR-008a
  chạy được mà server không phải tự theo dõi máy nào đang bận tới đâu.
- **FR-055e**: Việc lấy **nhiều đầu việc cùng một lúc** (FR-055c) cũng PHẢI là **atomic compare-and-swap**,
  y như lấy một cái. KHÔNG ĐƯỢC hiện thực bằng "đọc số chỗ trống → chọn N đầu việc → gán" thành nhiều bước
  tách rời, vì như thế race condition ở FR-054b quay lại đúng chỗ vừa chặn.
- **FR-055d**: Poll là **fallback**, không phải đường chính. Nhịp poll PHẢI đặt được và ĐƯỢC PHÉP thưa;
  hệ thống KHÔNG ĐƯỢC rút nhịp poll xuống để bù cho push hỏng — push hỏng thì sửa push.
- **FR-056**: Động cơ đẩy số 1 (*đang có lượt chạy*) PHẢI bật **ngay lúc máy nhận đầu việc**, KHÔNG ĐƯỢC
  đợi tới lúc agent sinh ra dòng chữ đầu tiên. Giữa hai mốc đó là quãng daemon dựng thư mục, đổ kỹ năng và
  bật CLI — bật động cơ muộn là chừa ra đúng cái khe cho vòng quét gọi dậy lần thứ hai.
- **FR-056a**: Động cơ đẩy số 1 PHẢI có đồng hồ. Máy nhận việc rồi chết giữa lúc chuẩn bị thì quá hạn phải
  **thu hồi và trả đầu việc về trạng thái đang rảnh** để máy khác xin được. Động cơ không đồng hồ thì đầu
  việc treo vĩnh viễn ở *đang chạy* mà không có gì đang chạy.
- **FR-056c**: Hạn ở FR-056a PHẢI được đặt **cùng lúc và có quan hệ** với mốc thời gian ở SC-002. Quãng
  daemon dựng thư mục, đổ kỹ năng và bật CLI nằm **bên trong** mốc ấy, nên hạn thu hồi PHẢI lớn hơn thời
  gian chuẩn bị điển hình cộng một biên dư. Đặt hạn ngắn hơn thời gian chuẩn bị thì hệ thống **cướp lại đầu
  việc giữa lúc mọi thứ đang chạy đúng**. Hai con số KHÔNG ĐƯỢC chỉnh độc lập.
- **FR-056b**: Đồng hồ của động cơ số 2 PHẢI được **đặt lại tại thời điểm máy nhận việc**, vì từ mốc đó
  hệ thống có bằng chứng thật (máy nào, lúc nào) thay cho một cái hẹn suông.
- **FR-057**: Hệ thống PHẢI phân biệt được hai hỏng hóc mà hôm nay đang gộp làm một:
  - **chưa máy nào nhận** → agent offline, đi luồng offline đang có
  - **máy nhận rồi nhưng chết giữa lúc chuẩn bị** → thu hồi theo FR-056a, trả đầu việc về kệ
- **FR-058**: Đầu việc đã có máy nhận PHẢI **buộc vào đúng máy ấy**. Cú xin từ một máy khác cho đầu việc ấy
  PHẢI đọc thành "không tìm thấy".
- **FR-059**: Mọi lần ghi từ một lượt chạy về hệ thống PHẢI mang danh tính lượt chạy, và server PHẢI **từ
  chối** cú ghi từ một lượt không còn sở hữu đầu việc. Đây là lưới cho trường hợp không tránh được: đồng hồ
  hai bên lệch nhau nên một máy đã bị thu hồi vẫn tưởng mình còn giữ và vẫn bật agent lên. Chặn được cú ghi
  thì lần chạy thừa ấy không để lại dấu vết nào.
- **FR-060**: Cụm này KHÔNG ĐƯỢC hiểu là mở lại đường **thợ tự nhận việc** đã gỡ ở đặc tả 001. Hai thứ
  khác tầng: đường đã gỡ là **agent thợ tự chọn mình làm việc nào**; cụm này là **khâu vận chuyển** một đầu
  việc đã được Trưởng dự án giao, đi từ server xuống máy. Người giao việc vẫn là Trưởng dự án.

### Từ điển thuật ngữ

Mọi thuật ngữ hệ thống dùng trong đặc tả này đều phải có mặt ở đây. Thuật ngữ có tên tiếng Anh chuẩn thì
**giữ nguyên tiếng Anh**; không được dịch và không được đặt tên mới.

| Thuật ngữ | Nghĩa |
| --- | --- |
| **daemon** | Chương trình chạy nền trên máy người dùng, nối máy đó vào workspace và khởi chạy agent CLI tại chỗ |
| **agent CLI** | Chương trình dòng lệnh của một hãng (Claude Code, Codex, Gemini CLI…) mà daemon bật lên để làm việc |
| **ACP** | Agent Client Protocol — họ giao thức nói JSON-RPC qua luồng chuẩn của tiến trình |
| **MCP** | Model Context Protocol — giao thức các agent CLI dùng để nạp thêm công cụ. Ở đây chỉ dùng ở **mặt công cụ native** của bộ công cụ gọi ngược, nói qua luồng chuẩn và khai theo từng lượt chạy (FR-013a) |
| **token** | Chuỗi bí mật dùng để xác thực. Đặc tả này có hai loại: token của daemon và token của lượt chạy (FR-014a) |
| **push** | Server chủ động gửi tín hiệu xuống daemon. Ở đây push chỉ báo *"có việc, đi hỏi đi"*, không mang việc theo và không phải lệnh chạy (FR-055a) |
| **poll** | Daemon chủ động hỏi server theo nhịp đều. Là **fallback**, không phải đường chính (FR-055d) |
| **fallback** | Đường dự phòng, chỉ chạy khi đường chính không tới nơi |
| **atomic compare-and-swap** | Một câu lệnh duy nhất vừa kiểm điều kiện vừa đổi trạng thái; nhiều bên chạy cùng lúc thì đúng một bên thành công |
| **read-then-write** | Cách viết sai: một câu đọc rồi một câu ghi. Giữa hai câu có chỗ cho bên khác chen vào |
| **race condition** | Hai bên chạy cùng lúc và kết quả phụ thuộc bên nào nhanh hơn; ở đây là hai máy cùng nhận một đầu việc |
| **heartbeat** | Tín hiệu sống daemon phát theo nhịp đều để server biết máy còn đó (FR-004) |
| **workspace** | Không gian làm việc của một tổ chức; ranh giới cô lập dữ liệu (Hiến pháp — Điều I) |

Các thuật ngữ riêng của dự án — **đầu việc**, **lượt chạy**, **chỗ làm**, **động cơ đẩy**, **hiện vật**,
**phiên**, **thư mục làm việc** — định nghĩa ở phần Key Entities ngay dưới đây và ở thiết kế vận hành.

### Key Entities

- **Máy chạy daemon**: một máy vật lý hoặc máy ảo mà một người đã cài daemon lên và nối vào workspace.
  Thuộc tính: tên đọc được, chủ sở hữu, workspace, trạng thái sống/chết, thời điểm phát tín hiệu gần nhất.
- **Chỗ làm**: một cặp (agent CLI có trên máy đó × workspace). Đây là thứ nhận việc. Thuộc tính: loại agent
  CLI, máy, trạng thái sẵn sàng, các khả năng đã hỏi được.
- **Lượt chạy**: một lần agent được khởi chạy cho một đầu việc. Thuộc tính: đầu việc, chỗ làm, phiên,
  trạng thái, thời điểm bắt đầu/kết thúc, lý do gọi dậy. Thư mục làm việc **không** thuộc lượt chạy — nó
  thuộc đầu việc và được mọi lượt của đầu việc ấy dùng chung.
- **Phiên**: mạch hội thoại giữa hệ thống và một agent, gắn với **một đầu việc**. Thuộc tính: đầu việc,
  agent, máy giữ nó, thời điểm chạm gần nhất, còn nối lại được hay không.
- **Đầu việc chưa có máy nhận**: đầu việc đã được xếp cho một lượt chạy nhưng **chưa máy nào cầm**. Ở
  đường thường trạng thái này chỉ tồn tại vài phần nghìn giây. Nó kéo dài ở đúng ba tình huống, và cả ba
  đều là vận hành bình thường chứ không phải hỏng hóc:
  - **máy tắt** — việc giao lúc máy đang gập, nằm chờ tới khi máy bật lại (có thể hàng giờ)
  - **máy đang bận đủ trần** — daemon xin việc nhưng báo hết chỗ, phần dư nằm lại (phút tới chục phút)
  - **tin đẩy rơi mất** — máy đang bật và rảnh nhưng không nhận được tin, nằm chờ tới nhịp poll kế
- **Đầu việc đã có máy nhận**: trạng thái sau khi một máy xin và được server đưa việc. Từ mốc này đầu việc
  thuộc về đúng máy ấy, không đưa cho ai khác, và mang một hạn — quá hạn mà máy không báo đã chạy thì đầu
  việc quay về trạng thái chưa có máy nhận.
- **Thư mục làm việc**: thư mục hiện hành mà agent CLI được khởi chạy bên trong, gắn với **một đầu việc**
  và dùng chung cho mọi lượt chạy của đầu việc ấy. Bắt đầu ở trạng thái **trắng** — không có mã nguồn.
  Là chỗ nháp, có hạn giữ; chỉ thứ agent tự công bố thành hiện vật mới sống sót.
- **Hiện vật**: dùng lại thực thể đang có — thành phẩm đã nằm trong kho dùng chung, không phải file trên
  máy agent.
- **Bộ công cụ gọi ngược**: những việc agent được phép nhờ Armarius làm hộ trong lúc chạy — báo trạng thái,
  công bố hiện vật, để lại bình luận, nộp kế hoạch… Cấp **theo từng lượt chạy**, mang token của lượt ấy, và
  **danh sách công cụ chính là phạm vi** của lượt chạy (FR-013a, FR-013d). Một thứ, hai mặt: gọi được như
  một lệnh, và nói được giao thức nạp công cụ cho CLI nào biết nạp.

---

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Người mới bắt đầu, chưa từng cài, nối được máy của mình vào workspace và thấy chỗ làm sẵn
  sàng **trong vòng 10 phút**, chỉ đọc hướng dẫn có sẵn.
- **SC-002**: Từ lúc hệ thống quyết định gọi dậy đến lúc agent thật sự bắt đầu chạy trên máy, **95% số lần
  dưới 15 giây**.
- **SC-003**: Diễn biến của agent hiện lên màn hình người theo dõi **trong vòng 3 giây** kể từ khi agent
  sinh ra nó, không cần thao tác tải lại.
- **SC-004**: **100%** số đầu việc được đánh dấu xong đều có ít nhất một hiện vật **tải về được từ kho
  dùng chung**. Không có ngoại lệ nào lọt qua.
- **SC-004a**: Cắt mạng giữa một cú công bố rồi cho agent công bố lại — kết quả ra **đúng một** hiện vật,
  không ra hai, và không phải chạy lại lượt.
- **SC-005**: **Không có đầu việc nào** ở trạng thái chưa xong mà mất hết động cơ đẩy quá 5 phút mà không
  nổi cờ đình trệ — kể cả khi làm agent offline đột ngột bằng cách rút phích máy đang chạy nó.
- **SC-006**: Trong cùng một đầu việc, **95%** số lần gọi dậy sau lần đầu nối lại được phiên cũ, với điều
  kiện cùng máy và trong hạn giữ.
- **SC-007**: Mọi lần **không** nối lại được phiên đều gửi cho agent câu báo bắt đầu lại — **100%**, không
  có lần nào im lặng.
- **SC-008**: Thêm một loại agent CLI mới **không sửa một dòng nào** ở tầng nghiệp vụ, và có phép kiểm tự
  động chứng minh điều đó.
- **SC-009**: Một máy chạy được **ít nhất 5 lượt chạy đồng thời** mà không lượt nào bị nhận trùng và không
  lượt nào bị nhầm là treo.
- **SC-010**: Làm agent offline giữa một lượt chạy rồi cho online lại trong khoảng ân hạn — đầu việc
  **không** bị mất và **không** bị chạy trùng, dù lượt chạy cũ được nối tiếp hay bị tuyên chết.
- **SC-011**: Với một agent CLI có lộ đủ dữ liệu, **100%** số lần gọi công cụ trong một lượt chạy đều đọc
  lại được **toàn văn tham số** và **bản rút gọn kết quả**. Không có lần gọi nào biến mất khỏi nhật ký.
- **SC-012**: Sự kiện hiện lên màn hình người theo dõi **trong vòng 3 giây** kể từ khi agent sinh ra nó.
- **SC-013**: Người chủ trả lời được câu *"agent đã làm gì và vì sao nó kết luận như vậy"* **chỉ bằng nhật
  ký trên màn hình**, không cần đăng nhập vào máy nào.
- **SC-014**: Một lượt chạy có **1000 sự kiện** vẫn mở ra và cuộn được mượt; sự kiện lớn không làm treo màn
  hình.
- **SC-015**: **Không có giá trị bí mật nào** lọt lên server ở dạng nguyên bản — chứng minh bằng phép kiểm
  tự động chạy trên dữ liệu có gài sẵn token.

---

## Assumptions

- **Mỗi người mời agent tự chạy daemon trên máy của mình.** Suy ra từ Định vị sản phẩm trong Hiến pháp
  (*"nhiều người ở nhiều team mời agent của mình vào"*) — không có một daemon dùng chung do người vận hành
  workspace chạy hộ.
- **Kho hiện vật dùng chung đã có** và dùng lại được — hôm nay đã lưu được cả tệp lẫn liên kết ngoài. Đặc
  tả này không dựng kho mới.
- **Ranh giới phiên là đầu việc**, khớp với cách hệ thống đang chạy hôm nay. Không đổi sang mức khác.
- **Bốn tác nhân, vòng đời đầu việc, các cổng trạng thái, luật động cơ đẩy và thang phục hồi ba mức giữ
  nguyên.** Đặc tả này chỉ đổi cách Armarius nói chuyện với agent.
- **Chưa có dữ liệu thật cần giữ.** Hệ thống chưa chạy thật với người dùng ngoài, nên đợt này được phép
  xoá sạch dữ liệu sinh ra từ đường cổng ngoài cũ thay vì viết luật chuyển đổi.
- **Agent CLI do người dùng tự cài và tự đăng nhập.** Armarius lái chúng, không phát hành chúng và không
  giữ hộ thông tin đăng nhập của nhà cung cấp mô hình.
- **Mã nguồn và dữ liệu không rời máy người dùng.** Chỉ diễn biến và hiện vật đã chỉ định mới đi lên
  Armarius. Sau chốt 2026-08-21, "diễn biến" gồm toàn văn tham số gọi công cụ nhưng **chỉ bản rút gọn**
  của kết quả công cụ. Lưu ý đánh đổi: công cụ kiểu **ghi file mang nội dung ngay trong tham số**, nên
  chọn lựa này chặn dòng dữ liệu đọc-vào chứ không làm nhật ký sạch hoàn toàn dữ liệu.
- **Máy chạy daemon có thể là Linux, macOS hoặc Windows.** Ràng buộc riêng của Windows (ví dụ quyền tạo
  liên kết tệp) được ghi nhận ở phần Edge Cases và xử ở bước lập kế hoạch.
- **Ba điểm ở Nhóm G chưa chốt** thì chưa lập kế hoạch được, vì mỗi cách chọn ra một khối lượng việc khác
  hẳn nhau.
