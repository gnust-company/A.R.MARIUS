# Feature Specification: Thành viên workspace — nhiều người dùng chung một workspace và đội agent của nó

**Feature Branch**: `spec005-thanh-vien-workspace`

**Created**: 2026-12-05

**Status**: Draft

**Input**: Người chủ, 2026-12-05, sau khi đọc so sánh logic người dùng – workspace của Armarius với Multica: *"Mở
spec 005 và xoay sang làm nó trước!"*. Trước đó cùng ngày: *"tôi muốn làm rõ thêm 1 vấn đề giữa multi người dùng và
multi workspace, phần này tôi cũng chưa rõ logic như nào cho phù hợp"*.

---

## Bối cảnh: vì sao mở đặc tả này

Hiến pháp định vị Armarius là *"nơi làm việc dùng chung: nhiều người ở nhiều team mời agent của mình vào"*. Code
hôm nay không làm được điều đó.

**Hôm nay một workspace có đúng một người.** Đọc code ngày 2026-12-05:

- Thứ duy nhất nối người với workspace là cột `workspaces.owner_user_id`. Không có bảng thành viên, không có lời mời,
  không có vai trò.
- Mọi cửa cho người đều kiểm *"bạn có phải chủ workspace này không"*. Khoảng **95 chỗ gọi** trong 8 router, sai thì
  trả 404.
- Một tài khoản có nhiều workspace được, nhưng chỉ ở vai chủ của từng cái.

Nhiều chỗ còn **ngầm giả định chỉ có một người**:

- **Thư chờ duyệt** đi tới đúng một người, tìm theo chuỗi *người xếp ghế → người tạo dự án → chủ workspace*. Có loại
  thư chỉ gửi người tạo dự án; cột ấy trống thì thư **lặng lẽ không được gửi**.
- **Ký nhận kết quả** chỉ người xếp ghế cho agent làm được. Người ấy rời đi thì đầu việc không ai ký được nữa.
- **Chat với Trưởng dự án và chat với agent**: mỗi dự án, mỗi agent có một cuộc chat chung, không ghi người nào đang
  nói. Hai người cùng nói sẽ chen vào cùng một phiên của agent.
- **Tác giả bình luận và người tạo đầu việc** lấy từ thân yêu cầu, không lấy từ phiên đăng nhập. Ai cũng tự xưng
  được là người khác. Hôm nay giao diện không gửi nên hai trường ấy luôn trống.
- **Giao diện**: trang tài khoản ghi cứng nhãn *Patron*; chủ workspace phía giao diện được suy ra từ người đang đăng
  nhập, không đọc từ server.
- **Agent và máy** có cột chủ (`owner_user_id`) nhưng không chỗ nào đọc để phân quyền.
- **Hạ tầng tài khoản**: không có gửi email, không có tra cứu người dùng; cột `users.role` có nhưng không dùng.

Đặc tả 004 (app desktop) đã viết luật máy theo *thành viên* để còn đúng vào ngày có thành viên. Người chủ chọn làm
đặc tả này **trước** đặc tả 004.

### Học từ Multica

Theo nguyên tắc chung của dự án: làm y Multica, trừ chỗ đặc tả này nói rõ lệch và vì sao. Multica tách **ba lớp quyền
độc lập** (tài liệu `members-roles`, `agents`, `daemon-runtimes`, `team-agent-pool`, bản `main` ngày 2026-12-05):

1. **Thành viên workspace**: vai `owner` / `admin` / `member` (và `guest`). Mời bằng email hoặc link chia sẻ.
   Workspace luôn còn ít nhất một owner.
2. **Ai được chạy agent nào**: mỗi agent có một chủ và một mức truy cập (*chỉ mình tôi* mặc định / *cả workspace* /
   *vài người cụ thể*). *Chạy* gồm giao việc, nhắc tên, chat. Owner hay admin cũng **không** chạy được agent không cấp
   cho họ.
3. **Ai dùng được máy nào**: mỗi máy có chủ; runtime mặc định là riêng của chủ máy, có thể mở cho cả workspace hoặc vài
   người. Mở máy không chia sẻ tài khoản đăng nhập của agent CLI trên máy ấy.

Gỡ một thành viên thì: runtime của họ thôi nhận việc, agent của họ ngừng, lượt chạy họ khởi động bị huỷ, nội dung họ
viết thì giữ lại.

### Sáu chỗ lệch Multica có chủ ý

1. **Không cần gửi email để mời.** Armarius tự host và hôm nay không có khả năng gửi email nào. Lời mời là một bản ghi
   gắn với địa chỉ email, kèm một đường link để người mời tự chép gửi. Muốn nhận phải có **cả hai**: đường link và một
   tài khoản đúng địa chỉ email ấy. Armarius không xác minh email khi đăng ký, nên chỉ trùng email thì người lạ đăng ký
   trước bằng email ấy là vào được; đường link là thứ chứng minh người nhận đúng là người được mời. Multica giấu đường
   link trong email; Armarius không có email để giấu vào.
2. **Có khái niệm người duyệt (Patron) của dự án.** Multica không có đối tượng *chờ duyệt*: duyệt là giao issue cho
   một người. Armarius có Hộp thư Patron, ký nhận kết quả, duyệt kế hoạch. Đây là trái tim của sản phẩm, nên phải có
   luật ai nhận và ai trả lời (FR-030 tới FR-034).
3. **Chưa làm khách (guest) và dự án riêng tư** ở đặc tả này. Hai thứ ấy chỉ có nghĩa khi đã có thành viên; làm sau
   không phải đập đi phần nào ở đây.
4. **Máy không chia sẻ cho thành viên khác; owner của workspace đặt được agent lên máy của bất kỳ thành viên nào.**
   Multica cho chủ máy mở máy cho cả workspace hay vài người, và cấm cả owner đặt agent lên máy riêng của người khác.
   Người chủ chốt ngược lại (2026-12-05): máy thuộc người thêm nó, chỉ chủ máy và owner của workspace tạo được agent
   trên đó.
5. **Chat với Trưởng dự án là một khung chung của người duyệt dự án và chủ agent Trưởng dự án.** Multica cho mỗi người
   một cuộc chat riêng. Người chủ chốt (2026-12-05): hai người cùng chịu trách nhiệm về dự án thì cùng xem một mạch.
6. **Vai giữa gọi là `coordinator`, không gọi là `admin`, và hẹp hơn admin của Multica.** Người chủ (2026-12-05): tên
   `admin` gây nhầm. Coordinator chỉ làm bốn việc: đổi cài đặt workspace; mời, đổi vai, gỡ coordinator và member. Admin
   của Multica còn sửa mọi agent, đổi tên và gỡ máy người khác; ở Armarius các việc ấy chỉ owner làm.

## Clarifications

### Session 2026-12-05

- Q: Agent mới tạo thì mặc định ai được chạy nó? → A: **Chỉ mình tôi**, y Multica (FR-021).
- Q: Thư chờ duyệt của dự án đi tới ai, ai trả lời? → A: người chủ: *"chủ của agent phải có trách nhiệm theo dõi tình
  trạng của agent cũng như đảm bảo đầu ra của agent => ko chỉ chủ dự án, chủ workspace mà còn chủ của agent đang làm
  task đó hoặc agent đang gây ra thông báo cũng được thông báo"*. Thư đi tới **người duyệt dự án, chủ agent liên quan,
  và các owner của workspace** (FR-031). Multica cũng đặt chủ agent làm người nhận thông báo cho việc của agent mình.
- Q: Chat với Trưởng dự án là chung hay riêng? → A: người chủ: *"Chỉ chủ dự án và owner của agent trưởng dự án mới chat
  được với nó, trong trường hợp chủ dự án và owner là 2 người khác nhau thì là khung chat chung cả 2 cùng chat và cùng
  xem được tin nhắn chung"* (FR-040).
- Thêm, cùng câu trả lời: *"runtime chắc chắn là thuộc về người thêm nhưng agent giờ cũng phải có rule là chỉ owner hoặc
  workspace owner mới tạo được agent từ runtime của owner đó, ko tạo agent từ runtime của người khác, chỉ có workspace
  owner mới làm được thôi"*. Runtime **không chia sẻ** cho thành viên khác; chỉ chủ máy và owner của workspace đặt được
  agent lên đó (FR-025, FR-026). Lệch Multica, xem Bối cảnh.
- Q: Có cần vai giữa owner và member không? → A: **Có**, nhưng người chủ đổi tên và giới hạn: *"bổ sung admin và như bạn nó đó nó chỉ làm những việc này thôi: 'Đổi cài đặt workspace; mời, đổi vai, gỡ admin và
  member. Không đụng được owner, không xoá được workspace' và đổi tên role cho tôi, owner -> coordinator -> member, ai
  lại để admin"*. Ba vai là
  `owner` / `coordinator` / `member` (FR-010).
- Q: Tên tiếng Việt của ba vai? → A: người chủ đồng ý (2026-12-05, PR #302): **Chủ workspace / Người quản lý /
  Thành viên** (research R12).
- Q: Nhận lời mời chỉ cần email trùng, hay cần cả đường link? → A: người chủ chọn (2026-12-05, sau `/speckit-analyze`):
  **cần cả đường link lẫn email trùng**. Lý do: Armarius không xác minh email, nên chỉ kiểm email thì người lạ biết email
  được mời có thể đăng ký trước và vào workspace. Trong app chỉ báo *có lời mời đang chờ*, không lộ tên workspace hay
  người mời (FR-004).
- Q: Ai chat được với một agent **không phải** Trưởng dự án? → A: người chủ đồng ý (2026-12-05, PR #302): những người
  chạy được agent ấy (FR-021), dùng chung một khung có ghi tên người nói (FR-040).

### Session 2026-12-12 (sau `/speckit-converge`, khi đặc tả 004 cho một máy phục vụ nhiều workspace)

- Q: FR-028 cho owner **đổi tên** máy của người khác. Một máy giờ phục vụ nhiều workspace (FR-006 của đặc tả 004), vậy
  tên do người đặt là của ai? → A: người chủ chọn: **tên của máy**. Một tên chung ở mọi workspace máy phục vụ, và
  **chỉ chủ máy** đổi được, cùng lý do với FR-006f của đặc tả 004: owner của một workspace không được đổi thứ hiện ra ở
  workspace khác. Phần *đổi tên* của FR-028 vì thế không còn là quyền của owner với máy của người khác (T062).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Mời một người vào workspace và cùng làm việc (Priority: P1)

Chủ workspace mời một đồng nghiệp bằng địa chỉ email, chọn vai *coordinator* hoặc *member*, rồi gửi đường link mời cho
họ. Người được mời mở link, đăng ký (hoặc đăng nhập nếu đã có tài khoản) bằng đúng email ấy, bấm nhận, và workspace hiện
trong danh sách của họ.
Từ đó cả hai cùng thấy dự án, đầu việc, agent, máy của workspace.

**Why this priority**: không có bước này thì mọi phần khác không có ai để áp vào. Đây là lời hứa của Hiến pháp.

**Independent Test**: tạo tài khoản A (chủ), mời email của B làm *member*. B mở link, đăng ký bằng email ấy, nhận lời
mời, mở workspace của A và thấy đúng các dự án của A. Một tài khoản đăng ký bằng email của B mà không có link thì không
nhận được và không biết lời mời đến từ workspace nào. Tài khoản C không được mời mở đường dẫn workspace ấy thì nhận *không tìm
thấy*.

**Acceptance Scenarios**:

1. **Given** A là owner, **When** A mời `b@…` làm member, **Then** lời mời hiện trong danh sách *đang chờ* của
   workspace, có đường link để chép, hết hạn sau 7 ngày.
2. **Given** lời mời còn hạn, **When** B mở link và đăng ký bằng `b@…`, **Then** ngay sau khi đăng ký B quay lại trang
   lời mời và nhận được bằng một cú bấm. Nhận xong, workspace của A hiện trong danh sách workspace của B với vai *member*.
3. **Given** B đã có tài khoản, **When** B mở link và đăng nhập, **Then** lời mời hiện ra như ở kịch bản 2. **When** B đăng
   nhập mà chưa mở link, **Then** app báo B có một lời mời đang chờ và dặn mở link người mời gửi, không nói tên workspace
   hay người mời.
4. **Given** đường link mời, **When** một người đăng nhập bằng **email khác** mở link ấy, **Then** họ không vào được và
   được báo lời mời dành cho địa chỉ khác.
5. **Given** C không phải thành viên, **When** C mở bất cứ đường dẫn nào trong workspace của A, **Then** C nhận *không
   tìm thấy*, như hôm nay (Hiến pháp I).
6. **Given** A thu hồi lời mời, hoặc lời mời quá hạn, **When** B mở link, **Then** B được báo lời mời không còn dùng
   được.

---

### User Story 2 - Vai trò quyết định ai được làm gì (Priority: P1)

Owner, coordinator và member cùng làm việc hằng ngày như nhau: tạo dự án, giao việc, trả lời Hộp thư. Họ khác nhau ở việc quản
lý workspace và quản lý người.

**Why this priority**: mời người vào mà không có vai trò thì hoặc ai cũng xoá được workspace, hoặc không ai làm được gì.

**Independent Test**: với ba tài khoản owner, coordinator, member trong một workspace, gọi lần lượt mọi thao tác ở bảng
FR-010 và đối chiếu kết quả từng ô.

**Acceptance Scenarios**:

1. **Given** một member, **When** họ thử đổi tên workspace, mời người, hay xoá workspace, **Then** đều bị từ chối, và
   giao diện không hiện các nút ấy cho họ.
2. **Given** một coordinator, **When** họ đổi cài đặt workspace, mời một member hoặc coordinator, đổi vai giữa hai vai ấy,
   hay gỡ một member hoặc coordinator, **Then** đều làm được; đổi bất cứ gì dính tới vai owner, hay xoá workspace, thì bị
   từ chối. Ngoài mấy việc ấy, coordinator làm được đúng những gì member làm được.
3. **Given** workspace chỉ còn một owner, **When** owner ấy tự hạ vai, tự rời đi, hoặc bị gỡ, **Then** bị từ chối, kèm
   lý do *workspace phải còn ít nhất một owner*.
4. **Given** một thành viên bất kỳ, **When** họ tự rời workspace, **Then** họ không còn thấy nó; muốn quay lại cần lời
   mời mới.

---

### User Story 3 - Hộp thư đi đúng người, và không việc nào kẹt vì thiếu người duyệt (Priority: P1)

Mỗi dự án có một **người duyệt (Patron)**. Thư chờ quyết định của dự án đi tới đúng người ấy. Người ấy vắng hay rời đi
thì vẫn có người khác trả lời được, và không lá thư nào bị lặng lẽ bỏ qua.

**Why this priority**: Hộp thư Patron là nơi duy nhất công việc dừng lại chờ con người. Đi sai người, hoặc không đi tới
ai, là dự án đứng im mà không ai biết.

**Independent Test**: với hai thành viên A (người duyệt dự án P) và B, cho một agent nộp kết quả ở dự án P. Thư đi tới
đúng người theo FR-030. Rồi gỡ A khỏi workspace: thư của P chuyển sang người duyệt mới, và đầu việc vẫn ký nhận được.

**Acceptance Scenarios**:

1. **Given** dự án P có người duyệt A, agent X của B đang làm đầu việc, **When** X nộp kết quả, **Then** thư chờ ký nhận
   hiện trong Hộp thư của A, của B (chủ X), và của các owner của workspace; huy hiệu của mỗi người tăng một.
2. **Given** thư ấy, **When** B ký nhận, **Then** thư đóng với cả ba người, ghi B là người trả lời; A và owner không còn
   thấy nó ở mục *đang chờ*.
3. **Given** một thành viên C không phải người duyệt, không phải chủ agent, không phải owner, **When** C mở Hộp thư,
   **Then** C không thấy thư của dự án P.
4. **Given** A bị gỡ khỏi workspace, **When** việc gỡ xong, **Then** mọi thư đang chờ của A trong workspace ấy chuyển
   sang người duyệt mới của dự án tương ứng (FR-033), và đầu việc A từng phải ký vẫn ký được.
5. **Given** một dự án chưa từng ghi người tạo (dữ liệu cũ), **When** hệ thống cần gửi thư, **Then** thư vẫn tới một
   người (FR-034), không bị bỏ qua.

---

### User Story 4 - Agent có chủ, và chủ quyết ai được dùng nó (Priority: P2)

Người tạo agent là chủ của nó. Chủ chọn ai được giao việc, nhắc tên, chat với agent ấy. Người không được cấp thì không
thấy agent ấy trong ô chọn và không gọi được nó, kể cả owner hay coordinator.

**Why this priority**: agent chạy trên máy và bằng tài khoản agent CLI của một người cụ thể. Không có lớp này thì mời
người vào là trao cho họ máy và tài khoản của mình.

**Independent Test**: B tạo agent X với mức *chỉ mình tôi*. A (owner) không thấy X trong ô chọn khi giao việc, và gọi
thẳng API giao việc cho X thì bị từ chối. B đổi X sang *cả workspace* thì A giao việc được.

**Acceptance Scenarios**:

1. **Given** B tạo agent X, **When** tạo xong, **Then** B là chủ của X và X mang mức truy cập mặc định của FR-021.
2. **Given** A không được cấp quyền chạy X, **When** A giao việc, nhắc tên, hay mở chat với X, **Then** đều bị từ chối;
   X không hiện trong ô chọn của A.
3. **Given** A là owner, **When** A mở trang của X, **Then** A xem và sửa được cấu hình của X, nhưng không đổi được mức
   truy cập của X (chỉ chủ X đổi được).
4. **Given** Trưởng dự án (một agent) cần giao việc cho X, **When** X không được mở cho người duyệt của dự án, **Then**
   việc giao bị từ chối như với người (FR-024).

---

### User Story 5 - Máy thuộc người thêm nó (Priority: P2)

Người nối máy là chủ máy. Chỉ chủ máy và owner của workspace tạo được agent trên runtime của máy ấy. Thành viên khác
không thấy runtime ấy trong ô chọn.

**Why this priority**: lượt chạy dùng chính máy, chính file, chính tài khoản agent CLI của chủ máy. Đây là ranh giới an
toàn thật duy nhất (Multica ghi rõ điều này trong mô hình an toàn của họ).

**Independent Test**: B (member) nối máy M. C (member khác) tạo agent: không thấy runtime của M. A (owner) tạo agent:
thấy và chọn được runtime của M. C gọi thẳng API tạo agent trên runtime của M thì bị từ chối như chỗ đặt không dùng được.

**Acceptance Scenarios**:

1. **Given** B vừa nối máy M, **When** C mở ô chọn runtime, **Then** runtime của M không có trong đó.
2. **Given** máy M của B, **When** A (owner) tạo agent, **Then** A chọn được runtime của M; giao diện nói rõ agent ấy sẽ
   chạy bằng máy và tài khoản agent CLI của B.
3. **Given** một coordinator, **When** họ tạo agent, **Then** họ chỉ chọn được runtime trên máy của chính họ.

---

### User Story 6 - Biết ai đã làm gì (Priority: P3)

Bình luận, đầu việc, quyết định duyệt, lời chat với agent đều ghi đúng người đã làm, lấy từ phiên đăng nhập.

**Why this priority**: khi chỉ có một người thì không ai hỏi *ai viết câu này*. Khi có hai người thì câu hỏi ấy xuất
hiện ngay ở lần bình luận đầu tiên.

**Independent Test**: B bình luận trên một đầu việc; A thấy tên B cạnh bình luận. Gửi một yêu cầu bình luận tự điền
tác giả là A bằng phiên của B: bình luận vẫn ghi B.

**Acceptance Scenarios**:

1. **Given** B đăng nhập, **When** B bình luận, tạo đầu việc, duyệt kế hoạch, hay nhắn cho Trưởng dự án, **Then** mỗi
   thứ ghi B là người làm, hiện tên B trên giao diện.
2. **Given** một yêu cầu tự khai tác giả khác người đang đăng nhập, **When** server nhận, **Then** server bỏ qua phần tự
   khai và ghi người đang đăng nhập.

---

### Edge Cases

- **Mời một email đã là thành viên**: từ chối, nói họ đã ở trong workspace.
- **Mời lại khi lời mời cũ còn hạn**: không tạo lời mời thứ hai; làm mới hạn của lời mời cũ.
- **Nhận lời mời khi đang ở giữa onboarding** (đặc tả 003): onboarding của tài khoản mới vẫn chạy như cũ, và workspace
  được mời hiện thêm trong danh sách.
- **Người được mời chưa có tài khoản, và server đóng đăng ký**: hôm nay đăng ký mở. Nếu sau này đóng, lời mời còn hạn
  vẫn cho email ấy đăng ký (như Multica).
- **Owner tự xoá workspace khi còn thành viên khác**: được, sau khi xác nhận có tên workspace, và mọi thành viên mất
  quyền truy cập ngay.
- **Gỡ một thành viên đang có lượt chạy**: lượt chạy do người ấy khởi động bị huỷ có lý do; lượt chạy của agent người
  khác không bị ảnh hưởng.
- **Gỡ chủ của một agent đang ngồi ghế trong dự án**: xem FR-016.
- **Hai người cùng chat với Trưởng dự án một lúc**: xem FR-040.
- **Người dùng đang mở workspace thì bị gỡ**: lần gọi kế tiếp nhận *không tìm thấy*; giao diện đưa họ về danh sách
  workspace của mình kèm một câu báo, không treo ở màn lỗi.
- **Luồng sự kiện đẩy**: mọi luồng sự kiện của workspace kiểm thành viên y như cửa thường. Người bị gỡ thì luồng
  của họ bị cắt.

## Requirements *(mandatory)*

### Functional Requirements

**Thành viên và lời mời**

- **FR-001**: Một workspace PHẢI có được **nhiều thành viên**, mỗi người một vai trong `owner`, `coordinator`, `member`. Người
  tạo workspace là `owner` đầu tiên. Một tài khoản PHẢI thuộc được nhiều workspace, và danh sách workspace của họ PHẢI
  gồm mọi workspace họ là thành viên, không chỉ những cái họ tạo.
- **FR-002**: Mọi cửa và mọi luồng sự kiện cho người PHẢI kiểm **thành viên** thay cho **chủ**. Người không phải thành
  viên PHẢI nhận *không tìm thấy*, như hôm nay (Hiến pháp I). Thao tác cần vai cao hơn vai của người gọi PHẢI bị từ
  chối, kèm mã lý do.
- **FR-003**: Owner và coordinator PHẢI mời được người bằng **địa chỉ email**, với vai `coordinator` hoặc `member`. Không ai được
  mời thẳng làm `owner`: người ấy vào trước rồi một owner nâng vai.
- **FR-004**: Lời mời PHẢI dùng được **không cần gửi email** (lệch Multica có chủ ý, xem Bối cảnh): người mời chép được
  một đường link để tự gửi. Nhận lời mời PHẢI cần **cả** đường link **lẫn** một tài khoản có **đúng địa chỉ email** của
  lời mời (chốt 2026-12-05), vì Armarius không xác minh email khi đăng ký. Người có đúng địa chỉ ấy đăng nhập thì app
  PHẢI báo có lời mời đang chờ và dặn mở link, nhưng KHÔNG ĐƯỢC lộ tên workspace hay người mời khi chưa có link.
- **FR-005**: Lời mời PHẢI hết hạn sau **7 ngày**, thu hồi được, và mời lại thì làm mới lời mời cũ thay vì tạo lời mời
  thứ hai. Lời mời PHẢI có trần số lần tạo (mỗi người mời, mỗi workspace) để không thành công cụ dò email.
- **FR-006**: Trang **Thành viên** của workspace PHẢI liệt kê thành viên (tên, email, vai, ngày vào) và lời mời đang chờ;
  owner và coordinator thấy các thao tác mời, đổi vai, gỡ, thu hồi; member chỉ xem.

**Vai trò**

- **FR-010**: Quyền theo vai PHẢI đúng bảng sau. **Coordinator chỉ hơn member ở bốn dòng quản lý**, không hơn ở chỗ
  nào khác (chốt 2026-12-05):

  | Thao tác | owner | coordinator | member |
  |---|:---:|:---:|:---:|
  | Xem workspace, tạo và làm việc với dự án, đầu việc, Hộp thư | ✓ | ✓ | ✓ |
  | Nối máy của mình, tạo agent trên máy của mình | ✓ | ✓ | ✓ |
  | Đổi tên và cài đặt workspace | ✓ | ✓ | — |
  | Mời `coordinator` hoặc `member`; đổi vai giữa hai vai ấy; gỡ họ | ✓ | ✓ | — |
  | Nâng lên, hạ xuống hay gỡ `owner` | ✓ | — | — |
  | Xoá workspace | ✓ | — | — |
  | Đặt agent lên máy của người khác (FR-025) | ✓ | — | — |
  | Sửa cấu hình agent của người khác (FR-022) | ✓ | — | — |
  | Nhận lại agent của người đã bị gỡ (FR-016) | ✓ | — | — |
  | Gỡ máy của người khác khỏi workspace này (FR-028; đổi tên máy chỉ chủ máy làm, xem Clarifications 2026-12-12) | ✓ | — | — |
  | Nhận mọi thư chờ duyệt của workspace (FR-031) | ✓ | — | — |

- **FR-011**: Workspace PHẢI luôn còn ít nhất một `owner`. Owner cuối cùng KHÔNG ĐƯỢC tự hạ vai, rời đi, hay bị gỡ.
- **FR-012**: Thành viên PHẢI tự rời được workspace (trừ owner cuối cùng). Quay lại cần lời mời mới.

**Gỡ thành viên**

- **FR-015**: Gỡ một thành viên (hay họ tự rời) PHẢI có hiệu lực ngay: mọi lời gọi và luồng sự kiện sau đó của họ vào
  workspace ấy nhận *không tìm thấy*. Bình luận, đầu việc, quyết định họ đã làm PHẢI giữ nguyên, vẫn ghi tên họ.
- **FR-016**: Khi gỡ, hệ thống PHẢI:
  - đóng runtime trên các máy của người ấy **trong workspace này**; agent của người khác đang đặt trên đó thành *chưa
    có chỗ làm*, như khi gỡ máy (FR-001d của đặc tả 002);
  - ngừng các agent người ấy làm chủ: không nhận việc mới, không hiện trong ô chọn, lượt chạy đang chạy bị huỷ có lý
    do; đầu việc chúng đang giữ đi theo đường *đầu việc mất người làm* đã có (thang leo của đặc tả 001);
  - cho owner **nhận lại** các agent ấy (chuyển chủ sang mình), để giữ được chỉ dẫn, skill và lịch sử;
  - huỷ các lượt chạy chính người ấy khởi động;
  - chuyển thư đang chờ của người ấy theo FR-033.

  *Ghi chú 2026-12-11 (đặc tả 004, FR-006b):* từ khi một máy phục vụ được nhiều workspace, *đóng runtime* ở
  đây nghĩa là máy **rời workspace này**: nó **không** bị gỡ hẳn, vẫn giữ token và vẫn phục vụ các workspace
  khác của người ấy.
- **FR-017**: Agent chủ nhà của workspace (Livia) KHÔNG ĐƯỢC ngừng theo FR-016: chủ của nó chuyển sang một owner còn lại
  (như Multica chuyển Mika cho một admin).

**Agent: chủ và mức truy cập**

- **FR-020**: Mỗi agent PHẢI có đúng một **chủ** là thành viên của workspace: người tạo nó. Agent đã có trước đặc tả này
  lấy chủ là chủ workspace hiện tại.
- **FR-021**: Mỗi agent PHẢI có một **mức truy cập**: *chỉ mình tôi*, *cả workspace*, hoặc *vài người cụ thể*. *Chạy*
  một agent gồm: giao đầu việc, nhắc tên, chat (trừ Trưởng dự án, xem FR-040), xếp ghế trong dự án, đặt làm Trưởng dự
  án. Mức mặc định khi tạo là **chỉ mình tôi** (y Multica, chốt 2026-12-05). Agent đã có trước đặc tả này lấy mức *cả
  workspace*, để không ai mất việc đang làm sau migration (FR-060).
- **FR-022**: Chỉ **chủ agent** đổi được mức truy cập. Owner xem và sửa được cấu hình của mọi agent (tên, chỉ
  dẫn, skill, model, runtime) nhưng KHÔNG chạy được agent không được cấp cho họ (y Multica).
- **FR-023**: Mọi ô chọn agent (giao việc, xếp ghế, nhắc tên, chat) PHẢI chỉ liệt kê agent người đang xem được chạy.
  Server PHẢI từ chối cả khi ô chọn bị bỏ qua.
- **FR-024**: Việc do **agent** khởi xướng (Trưởng dự án giao việc, đội agent mời nhau vào) PHẢI được phép như thể do
  **người duyệt của dự án** làm (FR-030): agent không được dùng một agent mà người duyệt dự án không được chạy.

**Máy: chủ và chia sẻ**

- **FR-025**: Người nối máy là **chủ máy**, và runtime của máy thuộc về người ấy. Chỉ **chủ máy** và các **owner của
  workspace** tạo được agent, hay đặt agent, lên runtime của máy ấy (chốt 2026-12-05). Coordinator và member chỉ dùng được
  runtime trên máy của chính mình.
- **FR-026**: Runtime KHÔNG chia sẻ được cho thành viên khác (lệch Multica có chủ ý, xem Bối cảnh). Khi owner của
  workspace đặt agent lên máy của người khác, giao diện PHẢI nói rõ agent ấy sẽ chạy bằng máy và tài khoản agent CLI của
  chủ máy, và chủ máy PHẢI thấy agent ấy trong danh sách agent đang đặt trên máy mình.
- **FR-027**: Mọi ô chọn runtime PHẢI chỉ liệt kê runtime người đang xem được dùng theo FR-025; server PHẢI từ chối cả khi
  ô chọn bị bỏ qua, bằng đúng lỗi *chỗ đặt không dùng được* đang có, không lộ máy ấy của ai.
- **FR-028**: Owner PHẢI đổi được tên và gỡ được máy của người khác trong workspace (để dọn máy của người đã đi).
  *Thu hẹp bởi FR-006f của đặc tả 004 (2026-12-11):* với máy của người khác, owner chỉ gỡ được máy **khỏi
  workspace này**; gỡ hẳn máy và đổi trần lượt chạy là việc của chủ máy, vì máy có thể phục vụ nhiều workspace.

**Người duyệt (Patron) và Hộp thư**

- **FR-030**: Mỗi dự án PHẢI có đúng một **người duyệt**: mặc định là người tạo dự án; owner và chính người
  duyệt đổi được sang một thành viên khác. Thư chờ quyết định của dự án (ký nhận kết quả, duyệt bối cảnh, duyệt kế
  hoạch, chuyển đợt, đầu việc ngoài phạm vi, leo thang, Trưởng dự án ngoại tuyến) PHẢI tới người duyệt, cùng những người
  ở FR-031. *Ký nhận kết quả* hôm nay chỉ tới **người xếp ghế** cho agent; từ nay theo FR-031.
- **FR-031**: Mỗi thư PHẢI tới **một nhóm người nhận** (chốt 2026-12-05):
  - **người duyệt** của dự án;
  - **chủ của agent liên quan**: agent đang làm đầu việc ấy, hoặc agent đã gây ra thư (Trưởng dự án đề xuất kế hoạch,
    agent bị leo thang, Trưởng dự án ngoại tuyến…);
  - các **owner** của workspace.

  Một người ở nhiều vai thì nhận một lần. Bất kỳ ai trong nhóm **trả lời được**; trả lời một lần là thư đóng với cả
  nhóm, ghi người đã trả lời (FR-050). Hai người trả lời cùng lúc thì một người thắng, người kia được báo thư đã có người
  trả lời, và không thao tác nào chạy hai lần. Thành viên ngoài nhóm KHÔNG thấy thư. Ký nhận kết quả không còn bắt buộc
  đúng người xếp ghế (bỏ lỗi `not_the_signing_patron`); công tắc *tự duyệt* của dự án thuộc người duyệt.
- **FR-032**: Huy hiệu Hộp thư PHẢI đếm thư **người đang xem nằm trong nhóm nhận** ở workspace đang mở. Đài quan sát (bàn CEO) giữ
  nghĩa *mọi báo cáo chờ duyệt của workspace*, không đổi theo người xem.
- **FR-033**: Người duyệt bị gỡ hay tự rời thì người duyệt của các dự án ấy PHẢI chuyển sang một owner còn lại; nhóm nhận
  của mọi thư đang chờ PHẢI tính lại theo FR-031. Chủ agent bị gỡ thì agent ấy theo FR-016, và nhóm nhận tính lại theo
  chủ mới khi có. Không thư nào bị xoá.
- **FR-034**: Thư KHÔNG ĐƯỢC lặng lẽ bị bỏ qua vì thiếu người nhận. Dự án cũ không ghi người tạo thì người duyệt là chủ
  workspace (khi migration). Không tìm ra ai thì thư PHẢI đi tới các owner, và log ghi lý do.

**Chat với Trưởng dự án và với agent**

- **FR-040**: Chỉ **người duyệt của dự án** và **chủ agent Trưởng dự án** chat được với Trưởng dự án (chốt 2026-12-05). Hai
  người ấy khác nhau thì dùng **một khung chat chung**: cả hai cùng đọc mọi tin, mỗi tin ghi tên người nói, và Trưởng dự
  án biết ai đang nói. Owner của workspace KHÔNG tự động chat được; muốn thì tự nhận vai người duyệt dự án. Chat với một
  agent không phải Trưởng dự án: những người chạy được agent ấy (FR-021), cũng một khung chung ghi tên người nói.
- **FR-041**: Đến lượt nói thì vẫn một người một lượt như hôm nay; người thứ hai nói khi agent đang trả lời PHẢI được báo
  rõ là đang tới lượt ai, không chỉ một lỗi 409.

**Ai làm gì**

- **FR-050**: Tác giả bình luận, người tạo đầu việc, người duyệt kế hoạch hay bối cảnh, người ký nhận, người nhắn cho
  agent PHẢI lấy từ **phiên đăng nhập** của người gọi. Server PHẢI bỏ qua mọi trường tự khai về danh tính trong thân yêu
  cầu.
- **FR-051**: Giao diện PHẢI hiện tên người cạnh mọi thứ người làm (bình luận, nhật ký đầu việc, quyết định, lời chat).
  Nhãn *Patron* cứng ở trang tài khoản PHẢI thay bằng vai thật của người ấy trong workspace đang mở.

**Dữ liệu cũ**

- **FR-060**: Migration PHẢI biến mỗi `owner_user_id` của workspace thành một thành viên vai `owner`; gán chủ cho agent
  và máy cũ theo FR-020, FR-025; gán người duyệt cho dự án cũ theo FR-034. Sau migration, mọi người dùng hôm nay thấy
  đúng những gì họ thấy trước đó và làm được đúng những gì họ làm được trước đó.

### Key Entities *(include if feature involves data)*

- **Thành viên workspace**: một người trong một workspace, với một vai (`owner`/`coordinator`/`member`), ngày vào, người mời.
  Thay cho cột chủ duy nhất của workspace.
- **Lời mời**: workspace, địa chỉ email, vai, người mời, hạn, trạng thái (đang chờ / đã nhận / đã thu hồi / hết hạn),
  một mã bí mật cho đường link.
- **Chủ và mức truy cập của agent**: chủ (một thành viên), mức (*chỉ mình tôi* / *cả workspace* / *vài người*), danh sách
  người được cấp khi chọn *vài người*.
- **Chủ máy**: người nối máy; quyết định ai được đặt agent lên runtime của máy cùng với owner của workspace (FR-025).
- **Người duyệt của dự án**: một thành viên, đổi được.
- **Nhóm nhận của một thư**: người duyệt, chủ agent liên quan, các owner; người trả lời và lúc trả lời.
- **Người làm** trên bình luận, đầu việc, quyết định, lời chat: luôn là người đăng nhập.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Từ lúc owner gửi lời mời tới lúc người được mời (chưa có tài khoản) mở được workspace: **dưới 3 phút**, không
  cần email nào được gửi.
- **SC-002**: **Không cửa nào** trả dữ liệu của workspace cho người không phải thành viên: bộ kiểm gọi mọi cửa cho người
  bằng tài khoản ngoài workspace và nhận *không tìm thấy* ở 100% cửa.
- **SC-003**: Với ba tài khoản owner, coordinator, member, **mọi ô** của bảng FR-010 cho đúng kết quả.
- **SC-004**: Gỡ một thành viên đang là người duyệt của dự án có thư chờ: **0 thư mất**, mọi thư tới được người duyệt
  mới trong cùng thao tác gỡ.
- **SC-005**: Một thành viên **không** giao việc, nhắc tên, hay chat được với agent không mở cho họ, ở mọi đường (giao
  diện, API, qua Trưởng dự án).
- **SC-008**: Một coordinator hay member **không** tạo hay đặt được agent lên runtime trên máy của người khác, ở mọi đường; owner
  của workspace thì làm được.
- **SC-006**: Sau migration, mỗi người dùng hiện có làm lại được đúng việc họ làm hôm qua: kiểm bằng chạy lại các kịch
  bản kiểm của đặc tả 001 và 003 trên dữ liệu đã migration.
- **SC-007**: Mọi bình luận, quyết định và lời chat tạo sau đặc tả này ghi đúng người làm (0 bản ghi trống tác giả).

## Assumptions

- **Phạm vi**: ba vai `owner`/`coordinator`/`member`. **Khách (guest)**, **dự án riêng tư** và **chia sẻ máy cho thành viên** để
  đặc tả sau (nếu cần).
- **Không gửi email** trong đặc tả này (FR-004). Thêm SMTP là việc riêng nếu người chủ muốn.
- **Một tài khoản, một mật khẩu** như hôm nay. Không SSO, không đổi hay đặt lại mật khẩu trong đặc tả này.
- **Đăng ký vẫn mở** như hôm nay.
- **Máy vẫn thuộc một workspace** như hôm nay. Đặc tả 004 đổi sang *máy thuộc người, phục vụ mọi workspace*, và đã viết
  theo thành viên nên khớp với đặc tả này khi làm sau.
- **Ranh giới an toàn thật là tài khoản hệ điều hành của chủ máy** (như Multica ghi). Mở máy cho người khác là cho agent
  của họ chạy với mọi quyền của tài khoản ấy; FR-026 bắt giao diện nói ra điều này.
- **Không** đổi gì trong cách agent nói chuyện với server (token lượt chạy vẫn khoá theo workspace và lượt chạy).
