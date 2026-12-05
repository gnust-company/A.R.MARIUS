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

### Ba chỗ lệch Multica có chủ ý

1. **Không cần gửi email để mời.** Armarius tự host và hôm nay không có khả năng gửi email nào. Lời mời là một bản ghi
   gắn với địa chỉ email: người được mời đăng ký hoặc đăng nhập bằng đúng địa chỉ ấy thì thấy lời mời ngay trong
   app. Kèm một đường link để người mời tự chép gửi. Multica giấu đường link trong email; Armarius không có email để
   giấu vào.
2. **Có khái niệm người duyệt (Patron) của dự án.** Multica không có đối tượng *chờ duyệt*: duyệt là giao issue cho
   một người. Armarius có Hộp thư Patron, ký nhận kết quả, duyệt kế hoạch. Đây là trái tim của sản phẩm, nên phải có
   luật ai nhận và ai trả lời (FR-030 tới FR-034).
3. **Chưa làm khách (guest) và dự án riêng tư** ở đặc tả này. Hai thứ ấy chỉ có nghĩa khi đã có thành viên; làm sau
   không phải đập đi phần nào ở đây.

## Clarifications

*(Chưa có phiên nào. Ba câu cần người chủ chốt nằm ở chỗ đánh dấu [NEEDS CLARIFICATION] bên dưới.)*

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Mời một người vào workspace và cùng làm việc (Priority: P1)

Chủ workspace mời một đồng nghiệp bằng địa chỉ email, chọn vai *admin* hoặc *member*. Người được mời đăng ký (hoặc
đăng nhập nếu đã có tài khoản) bằng đúng email ấy, thấy lời mời, bấm nhận, và workspace hiện trong danh sách của họ.
Từ đó cả hai cùng thấy dự án, đầu việc, agent, máy của workspace.

**Why this priority**: không có bước này thì mọi phần khác không có ai để áp vào. Đây là lời hứa của Hiến pháp.

**Independent Test**: tạo tài khoản A (chủ), mời email của B làm *member*. B đăng ký bằng email ấy, nhận lời mời, mở
workspace của A và thấy đúng các dự án của A. Tài khoản C không được mời mở đường dẫn workspace ấy thì nhận *không tìm
thấy*.

**Acceptance Scenarios**:

1. **Given** A là owner, **When** A mời `b@…` làm member, **Then** lời mời hiện trong danh sách *đang chờ* của
   workspace, có đường link để chép, hết hạn sau 7 ngày.
2. **Given** lời mời còn hạn, **When** B đăng ký bằng `b@…`, **Then** ngay sau khi đăng ký B thấy lời mời và nhận được
   bằng một cú bấm. Nhận xong, workspace của A hiện trong danh sách workspace của B với vai *member*.
3. **Given** B đã có tài khoản, **When** B đăng nhập, **Then** lời mời còn hạn hiện ra như ở kịch bản 2.
4. **Given** đường link mời, **When** một người đăng nhập bằng **email khác** mở link ấy, **Then** họ không vào được và
   được báo lời mời dành cho địa chỉ khác.
5. **Given** C không phải thành viên, **When** C mở bất cứ đường dẫn nào trong workspace của A, **Then** C nhận *không
   tìm thấy*, như hôm nay (Hiến pháp I).
6. **Given** A thu hồi lời mời, hoặc lời mời quá hạn, **When** B mở link, **Then** B được báo lời mời không còn dùng
   được.

---

### User Story 2 - Vai trò quyết định ai được làm gì (Priority: P1)

Owner, admin và member cùng làm việc hằng ngày như nhau: tạo dự án, giao việc, trả lời Hộp thư. Họ khác nhau ở việc quản
lý workspace và quản lý người.

**Why this priority**: mời người vào mà không có vai trò thì hoặc ai cũng xoá được workspace, hoặc không ai làm được gì.

**Independent Test**: với ba tài khoản owner, admin, member trong một workspace, gọi lần lượt mọi thao tác ở bảng
FR-010 và đối chiếu kết quả từng ô.

**Acceptance Scenarios**:

1. **Given** một member, **When** họ thử đổi tên workspace, mời người, hay xoá workspace, **Then** đều bị từ chối, và
   giao diện không hiện các nút ấy cho họ.
2. **Given** một admin, **When** họ mời một member hoặc admin, đổi vai giữa hai vai ấy, hay gỡ một member, **Then** đều
   làm được; đổi bất cứ gì dính tới vai owner thì bị từ chối.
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

1. **Given** dự án P có người duyệt A, **When** một agent nộp kết quả ở P, **Then** thư chờ ký nhận đi tới đúng người
   theo FR-030, và huy hiệu Hộp thư của người ấy tăng một.
2. **Given** thư chờ trong Hộp thư của A, **When** B (không phải người nhận) mở Hộp thư, **Then** B thấy hay không thấy
   thư ấy, và trả lời được hay không, đúng theo FR-031.
3. **Given** A bị gỡ khỏi workspace, **When** việc gỡ xong, **Then** mọi thư đang chờ của A trong workspace ấy chuyển
   sang người duyệt mới của dự án tương ứng (FR-033), và đầu việc A từng phải ký vẫn ký được.
4. **Given** một dự án chưa từng ghi người tạo (dữ liệu cũ), **When** hệ thống cần gửi thư, **Then** thư vẫn tới một
   người (FR-034), không bị bỏ qua.

---

### User Story 4 - Agent có chủ, và chủ quyết ai được dùng nó (Priority: P2)

Người tạo agent là chủ của nó. Chủ chọn ai được giao việc, nhắc tên, chat với agent ấy. Người không được cấp thì không
thấy agent ấy trong ô chọn và không gọi được nó, kể cả owner hay admin.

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

### User Story 5 - Máy có chủ, và chủ quyết ai được đặt agent lên đó (Priority: P2)

Người nối máy là chủ máy. Mặc định chỉ chủ máy đặt được agent lên runtime của máy mình. Chủ máy mở được cho cả
workspace hoặc cho vài người.

**Why this priority**: lượt chạy dùng chính máy, chính file, chính tài khoản agent CLI của chủ máy. Đây là ranh giới an
toàn thật duy nhất (Multica ghi rõ điều này trong mô hình an toàn của họ).

**Independent Test**: B nối máy M. A tạo agent và chọn runtime: không thấy runtime của M. B mở M cho cả workspace: A
chọn được. B thu hẹp lại: agent của A trên M ngừng nhận việc và B được báo trước.

**Acceptance Scenarios**:

1. **Given** B vừa nối máy M, **When** A mở ô chọn runtime, **Then** runtime của M không có trong đó.
2. **Given** B mở M cho cả workspace, **When** A tạo agent, **Then** A chọn được runtime của M.
3. **Given** agent của A đang đặt trên M, **When** B thu hẹp quyền dùng M, **Then** B thấy trước danh sách agent và lượt
   chạy bị ảnh hưởng; xác nhận xong, các agent ấy thành *chưa có chỗ làm* và lượt chạy của chúng bị huỷ có lý do.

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

- **FR-001**: Một workspace PHẢI có được **nhiều thành viên**, mỗi người một vai trong `owner`, `admin`, `member`. Người
  tạo workspace là `owner` đầu tiên. Một tài khoản PHẢI thuộc được nhiều workspace, và danh sách workspace của họ PHẢI
  gồm mọi workspace họ là thành viên, không chỉ những cái họ tạo.
- **FR-002**: Mọi cửa và mọi luồng sự kiện cho người PHẢI kiểm **thành viên** thay cho **chủ**. Người không phải thành
  viên PHẢI nhận *không tìm thấy*, như hôm nay (Hiến pháp I). Thao tác cần vai cao hơn vai của người gọi PHẢI bị từ
  chối, kèm mã lý do.
- **FR-003**: Owner và admin PHẢI mời được người bằng **địa chỉ email**, với vai `admin` hoặc `member`. Không ai được
  mời thẳng làm `owner`: người ấy vào trước rồi một owner nâng vai.
- **FR-004**: Lời mời PHẢI dùng được **không cần gửi email** (lệch Multica có chủ ý, xem Bối cảnh): người có đúng địa chỉ
  ấy đăng ký hoặc đăng nhập thì thấy lời mời ngay trong app; người mời chép được một đường link để tự gửi. Link chỉ
  nhận được bởi tài khoản có **đúng địa chỉ email** của lời mời.
- **FR-005**: Lời mời PHẢI hết hạn sau **7 ngày**, thu hồi được, và mời lại thì làm mới lời mời cũ thay vì tạo lời mời
  thứ hai. Lời mời PHẢI có trần số lần tạo (mỗi người mời, mỗi workspace) để không thành công cụ dò email.
- **FR-006**: Trang **Thành viên** của workspace PHẢI liệt kê thành viên (tên, email, vai, ngày vào) và lời mời đang chờ;
  owner và admin thấy các thao tác mời, đổi vai, gỡ, thu hồi; member chỉ xem.

**Vai trò**

- **FR-010**: Quyền theo vai PHẢI đúng bảng sau (y Multica):

  | Thao tác | owner | admin | member |
  |---|:---:|:---:|:---:|
  | Xem workspace, tạo và làm việc với dự án, đầu việc, Hộp thư | ✓ | ✓ | ✓ |
  | Nối máy, tạo agent | ✓ | ✓ | ✓ |
  | Đổi tên và cài đặt workspace | ✓ | ✓ | — |
  | Mời `admin` hoặc `member`; đổi vai giữa hai vai ấy; gỡ họ | ✓ | ✓ | — |
  | Nâng lên, hạ xuống hay gỡ `owner` | ✓ | — | — |
  | Xoá workspace | ✓ | — | — |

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
  - cho owner và admin **nhận lại** các agent ấy (chuyển chủ sang mình), để giữ được chỉ dẫn, skill và lịch sử;
  - huỷ các lượt chạy chính người ấy khởi động;
  - chuyển thư đang chờ của người ấy theo FR-033.
- **FR-017**: Agent chủ nhà của workspace (Livia) KHÔNG ĐƯỢC ngừng theo FR-016: chủ của nó chuyển sang một owner còn lại
  (như Multica chuyển Mika cho một admin).

**Agent: chủ và mức truy cập**

- **FR-020**: Mỗi agent PHẢI có đúng một **chủ** là thành viên của workspace: người tạo nó. Agent đã có trước đặc tả này
  lấy chủ là chủ workspace hiện tại.
- **FR-021**: Mỗi agent PHẢI có một **mức truy cập**: *chỉ mình tôi*, *cả workspace*, hoặc *vài người cụ thể*. *Chạy*
  một agent gồm: giao đầu việc, nhắc tên, chat, xếp ghế trong dự án, đặt làm Trưởng dự án. Mức mặc định khi tạo:
  [NEEDS CLARIFICATION: mặc định là *chỉ mình tôi* như Multica (an toàn: agent dùng máy và tài khoản CLI của chủ), hay
  *cả workspace* (đúng tinh thần agent là đội làm việc chung của workspace, người chủ đã nói ở Đài quan sát: *"agent là
  workpool chung"*)?]
- **FR-022**: Chỉ **chủ agent** đổi được mức truy cập. Owner và admin xem và sửa được cấu hình của mọi agent (tên, chỉ
  dẫn, skill, model, runtime) nhưng KHÔNG chạy được agent không được cấp cho họ (y Multica).
- **FR-023**: Mọi ô chọn agent (giao việc, xếp ghế, nhắc tên, chat) PHẢI chỉ liệt kê agent người đang xem được chạy.
  Server PHẢI từ chối cả khi ô chọn bị bỏ qua.
- **FR-024**: Việc do **agent** khởi xướng (Trưởng dự án giao việc, đội agent mời nhau vào) PHẢI được phép như thể do
  **người duyệt của dự án** làm (FR-030): agent không được dùng một agent mà người duyệt dự án không được chạy.

**Máy: chủ và chia sẻ**

- **FR-025**: Người nối máy là **chủ máy**. Runtime của máy PHẢI mặc định là **riêng của chủ máy**: chỉ chủ máy đặt được
  agent lên, kể cả owner hay admin cũng không (y Multica; trùng FR-006c của đặc tả 004).
- **FR-026**: Chủ máy (và chỉ chủ máy) PHẢI mở được runtime của máy cho *cả workspace* hoặc *vài người cụ thể*. Mở máy
  KHÔNG chia sẻ tài khoản đăng nhập agent CLI của máy với ai; giao diện PHẢI nói rõ điều đó lúc mở: lượt chạy của người
  khác sẽ chạy bằng máy và tài khoản của chủ máy.
- **FR-027**: Thu hẹp quyền dùng máy PHẢI cho chủ máy thấy trước agent và lượt chạy bị ảnh hưởng; xác nhận xong thì agent
  của người mất quyền thành *chưa có chỗ làm* và lượt chạy của chúng bị huỷ có lý do.
- **FR-028**: Owner và admin PHẢI đổi được tên và gỡ được máy của người khác trong workspace (để dọn máy của người đã đi),
  nhưng KHÔNG mở rộng được quyền dùng máy ấy.

**Người duyệt (Patron) và Hộp thư**

- **FR-030**: Mỗi dự án PHẢI có đúng một **người duyệt**: mặc định là người tạo dự án; owner, admin, và chính người
  duyệt đổi được sang một thành viên khác. Thư chờ quyết định của dự án (ký nhận kết quả, duyệt bối cảnh, duyệt kế
  hoạch, chuyển đợt, đầu việc ngoài phạm vi, leo thang, Trưởng dự án ngoại tuyến) PHẢI đi tới người duyệt. *Ký nhận kết
  quả* hôm nay đi tới **người xếp ghế** cho agent; từ nay đi tới người duyệt của dự án, để một dự án có một Hộp thư.
- **FR-031**: Ai **thấy** và ai **trả lời** được thư của một dự án: [NEEDS CLARIFICATION: (A) chỉ người duyệt thấy và trả
  lời, owner và admin trả lời thay được khi mở đúng dự án; (B) mọi thành viên thấy hàng chờ của dự án, chỉ người duyệt
  trả lời; (C) như A, nhưng thư quá hạn nhắc thì tự leo lên owner và admin?]
- **FR-032**: Huy hiệu Hộp thư PHẢI đếm thư **của người đang xem** trong workspace đang mở. Đài quan sát (bàn CEO) giữ
  nghĩa *mọi báo cáo chờ duyệt của workspace*, không đổi theo người xem.
- **FR-033**: Người duyệt bị gỡ hay tự rời thì người duyệt của các dự án ấy PHẢI chuyển sang một owner còn lại, và mọi
  thư đang chờ của họ PHẢI chuyển theo. Không thư nào bị xoá.
- **FR-034**: Thư KHÔNG ĐƯỢC lặng lẽ bị bỏ qua vì thiếu người nhận. Dự án cũ không ghi người tạo thì người duyệt là chủ
  workspace (khi migration). Không tìm ra ai thì thư PHẢI đi tới các owner, và log ghi lý do.

**Chat với Trưởng dự án và với agent**

- **FR-040**: Khi workspace có nhiều người: [NEEDS CLARIFICATION: (A) mỗi dự án vẫn một cuộc chat với Trưởng dự án,
  **dùng chung** cho mọi người được phép, mỗi lời ghi tên người nói, và agent biết ai đang nói (như một kênh nhóm);
  (B) mỗi người **một cuộc chat riêng** với Trưởng dự án, người khác không đọc được (y Multica: chat riêng tư, kể cả
  với admin)?] Chat với một agent bất kỳ (không phải Trưởng dự án) theo cùng lựa chọn ấy.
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

- **Thành viên workspace**: một người trong một workspace, với một vai (`owner`/`admin`/`member`), ngày vào, người mời.
  Thay cho cột chủ duy nhất của workspace.
- **Lời mời**: workspace, địa chỉ email, vai, người mời, hạn, trạng thái (đang chờ / đã nhận / đã thu hồi / hết hạn),
  một mã bí mật cho đường link.
- **Chủ và mức truy cập của agent**: chủ (một thành viên), mức (*chỉ mình tôi* / *cả workspace* / *vài người*), danh sách
  người được cấp khi chọn *vài người*.
- **Chia sẻ của máy**: chủ máy, mức (*riêng* / *cả workspace* / *vài người*), danh sách người.
- **Người duyệt của dự án**: một thành viên, đổi được.
- **Người làm** trên bình luận, đầu việc, quyết định, lời chat: luôn là người đăng nhập.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Từ lúc owner gửi lời mời tới lúc người được mời (chưa có tài khoản) mở được workspace: **dưới 3 phút**, không
  cần email nào được gửi.
- **SC-002**: **Không cửa nào** trả dữ liệu của workspace cho người không phải thành viên: bộ kiểm gọi mọi cửa cho người
  bằng tài khoản ngoài workspace và nhận *không tìm thấy* ở 100% cửa.
- **SC-003**: Với ba tài khoản owner, admin, member, **mọi ô** của bảng FR-010 cho đúng kết quả.
- **SC-004**: Gỡ một thành viên đang là người duyệt của dự án có thư chờ: **0 thư mất**, mọi thư tới được người duyệt
  mới trong cùng thao tác gỡ.
- **SC-005**: Một thành viên **không** giao việc, nhắc tên, hay chat được với agent không mở cho họ, ở mọi đường (giao
  diện, API, qua Trưởng dự án).
- **SC-006**: Sau migration, mỗi người dùng hiện có làm lại được đúng việc họ làm hôm qua: kiểm bằng chạy lại các kịch
  bản kiểm của đặc tả 001 và 003 trên dữ liệu đã migration.
- **SC-007**: Mọi bình luận, quyết định và lời chat tạo sau đặc tả này ghi đúng người làm (0 bản ghi trống tác giả).

## Assumptions

- **Phạm vi**: ba vai `owner`/`admin`/`member`. **Khách (guest)** và **dự án riêng tư** để đặc tả sau.
- **Không gửi email** trong đặc tả này (FR-004). Thêm SMTP là việc riêng nếu người chủ muốn.
- **Một tài khoản, một mật khẩu** như hôm nay. Không SSO, không đổi hay đặt lại mật khẩu trong đặc tả này.
- **Đăng ký vẫn mở** như hôm nay.
- **Máy vẫn thuộc một workspace** như hôm nay. Đặc tả 004 đổi sang *máy thuộc người, phục vụ mọi workspace*, và đã viết
  theo thành viên nên khớp với đặc tả này khi làm sau.
- **Ranh giới an toàn thật là tài khoản hệ điều hành của chủ máy** (như Multica ghi). Mở máy cho người khác là cho agent
  của họ chạy với mọi quyền của tài khoản ấy; FR-026 bắt giao diện nói ra điều này.
- **Không** đổi gì trong cách agent nói chuyện với server (token lượt chạy vẫn khoá theo workspace và lượt chạy).
