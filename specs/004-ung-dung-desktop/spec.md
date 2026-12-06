# Feature Specification: Ứng dụng desktop cho Windows và Linux

**Feature Branch**: `spec004-ung-dung-desktop`

**Created**: 2026-11-26

**Status**: Draft

**Input**: Người chủ, 2026-11-14, khi chia sẻ lộ trình trước khi đưa Armarius vào sử dụng: *"2. SUpport
desktop cả wwindow với linux"*. Làm rõ ngày 2026-11-15: *"tham khảo công nghệ của Multica về Linux & Window
Desktop app của họ, của mình dev thằng daemon là tham khảo họ á"*. Mở đặc tả ngày 2026-11-26.

---

## Bối cảnh: vì sao mở đặc tả này

Hôm nay muốn một máy chạy được agent cho Armarius, người dùng phải làm năm việc, đều trong terminal hoặc
trên trình duyệt:

1. chạy lệnh cài daemon (FR-008i của đặc tả 002);
2. chạy `armarius-daemon login`, trình duyệt mở trang phê duyệt, bấm đồng ý (FR-001b);
3. chạy `armarius-daemon start` (FR-008m);
4. muốn daemon chạy lại sau khi khởi động lại máy thì tự cài nó thành dịch vụ của hệ điều hành;
5. mở trình duyệt, gõ địa chỉ server để dùng giao diện.

Với người dùng Linux quen terminal thì năm bước ấy chịu được. Với người dùng Windows thì không có bước nào
được làm sẵn: bộ cài Windows cho daemon còn mở ở issue #263 (T156), và **daemon chưa từng chạy trên một máy
Windows thật**.

Multica đã đi đúng con đường này và đã ra bản desktop cho cả Linux lẫn Windows. Ứng dụng của họ mang sẵn
daemon. Đăng nhập vào app xong là máy tự thành một máy chạy agent, không phải gõ lệnh nào. Daemon của Armarius
vốn đã học theo daemon của Multica, nên đặc tả này đi tiếp con đường ấy: **làm y cách Multica, trừ chỗ đặc tả
này nói rõ lệch và vì sao.**

### Hai chỗ lệch Multica có chủ ý

1. **Địa chỉ server hỏi ở màn đầu tiên, không đọc từ một tệp người dùng tự viết.** Multica mặc định nối
   tới dịch vụ đám mây của họ; muốn nối bản tự host thì phải tự tạo một tệp cấu hình trong thư mục nhà, và
   tài liệu của họ dành hẳn một mục cho những cách tạo tệp ấy hỏng trên Windows. Armarius **chỉ có bản tự
   host**: không có địa chỉ mặc định nào để rơi về. Bắt người dùng viết tệp thì lần mở đầu tiên của *mọi*
   người dùng là một màn báo lỗi.
2. **Nối máy không cần bấm đồng ý lần thứ hai.** FR-001b của đặc tả 002 giữ bước bấm đồng ý vì cái mở ra là
   một *đường liên kết*, mà đường liên kết thì gửi cho người khác được. Trong app, yêu cầu nối máy đi ra từ
   chính phiên đăng nhập của người dùng trên chính máy ấy. Không có đường liên kết nào lộ ra để ai khác bấm,
   nên lý do của bước đồng ý không còn. Multica cũng tự cấp giấy tờ cho daemon từ phiên đăng nhập của app.

## Clarifications

### Session 2026-11-26

- Q: Thoát app thì daemon mang theo ra sao? → A: **Chạy tiếp, chỉnh được** — y mặc định của Multica. Daemon chạy
  nền sau khi cửa sổ đã đóng, agent vẫn làm việc; trong cài đặt có tuỳ chọn dừng daemon khi thoát (FR-012).
- Q: Người dùng có nhiều workspace thì máy của app thuộc workspace nào? → A: **Mọi workspace, y Multica.** Một máy
  phục vụ mọi workspace người dùng được nối, mỗi workspace thấy runtime riêng của nó. Luật này áp cho **mọi** daemon,
  không riêng daemon trong app, nên nó thay FR-001 của đặc tả 002 (FR-006 tới FR-006e). *Thu hẹp ngày 2026-12-06,
  xem phiên dưới.*

### Session 2026-12-06 (sau `/speckit-analyze`, khi đặc tả 005 đã xong)

- Q: Câu trả lời *mọi workspace* được chốt khi mỗi workspace còn một chủ. Từ đặc tả 005, người dùng **được mời** vào
  workspace của người khác, và Chủ workspace ở đó đặt được agent lên máy của thành viên (FR-025 của 005). Giữ *mọi
  workspace* thì nhận một lời mời là máy tự mở cho người khác chạy agent bằng máy và tài khoản agent CLI của mình,
  mà chưa ai hỏi. Máy tự vào những workspace nào? → A: **Chỉ những workspace người ấy là Chủ workspace.** Workspace
  khác (vai *Người quản lý* hay *Thành viên*) thì chủ máy tự thêm máy vào bằng một nút trên màn Máy, không phải nối
  lại máy (FR-006, FR-006b). Đây là chỗ lệch Multica thứ ba: Multica không có luật Chủ workspace đặt agent lên máy
  người khác. *Người chủ duyệt đề xuất 2026-12-06.*
- Q: Một máy phục vụ nhiều workspace thì Chủ workspace của **một** workspace được làm gì với máy của người khác?
  (FR-028 của 005 cho Chủ workspace gỡ máy và chỉnh trần lượt chạy của mọi máy, nhưng trần ấy tính chung cho cả máy.)
  → A: Chủ workspace chỉ **gỡ máy khỏi workspace của mình**. Gỡ hẳn máy và chỉnh trần lượt chạy là của riêng chủ máy
  (FR-006f).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Cài app trên Linux là có một máy chạy agent, không mở terminal (Priority: P1)

Người dùng tải bộ cài cho Linux, cài, mở app từ menu. Lần đầu, app hỏi địa chỉ server Armarius. Người dùng
đăng nhập ngay trong app. App tự bật daemon mang theo, tự nối máy vào workspace, và màn Máy hiện máy này
**trực tuyến**, kèm các agent CLI đã cài trên máy. Người dùng giao việc cho một agent chạy trên máy ấy và
agent làm việc, mà người dùng chưa gõ một lệnh nào.

**Why this priority**: Đây là toàn bộ lý do có app. Linux là nền tảng duy nhất đo được ngay trên máy dev,
nên nó là lát cắt đầu tiên dựng và kiểm được trọn vòng.

**Independent Test**: Trên một máy Linux chưa từng cài daemon, cài app, đi hết luồng trên, rồi giao một đầu
việc cho một agent đặt trên máy ấy và thấy lượt chạy xong.

**Acceptance Scenarios**:

1. **Given** máy Linux chưa có daemon, **When** người dùng cài app và mở lần đầu, **Then** app hỏi địa chỉ
   server, kiểm địa chỉ ấy tới được và đúng là một server Armarius trước khi đi tiếp.
2. **Given** đã có địa chỉ, **When** người dùng đăng nhập trong app, **Then** họ thấy giao diện Armarius
   giống hệt bản web của server ấy, và trong vòng một phút màn Máy hiện máy này trực tuyến.
3. **Given** máy đã được nối, **When** người dùng mở app từ menu (không phải từ terminal), **Then** các agent
   CLI người dùng đã cài và chạy được trong terminal đều hiện trên màn Máy.
4. **Given** máy đã trực tuyến, **When** người dùng giao một đầu việc cho agent chạy trên máy này, **Then**
   lượt chạy diễn ra y như với daemon cài bằng tay.
5. **Given** người dùng là Chủ workspace của hai workspace, **When** máy đã nối, **Then** màn Máy của **cả hai**
   workspace đều hiện máy này với runtime riêng của từng workspace, và không màn nào cho biết máy còn phục vụ
   workspace kia.
6. **Given** một tài khoản **mới đăng ký ngay trong app**, **When** họ tới bước nối máy của onboarding (đặc tả
   003), **Then** bước ấy hiện tiến độ app đang tự nối chính máy này, không hiện lệnh terminal nào, và tự đi
   tiếp khi máy đã chạy (FR-005a).
7. **Given** người dùng còn là *Thành viên* của một workspace thứ ba (được mời vào), **When** máy đã nối, **Then** máy
   **không** tự có mặt ở workspace ấy; màn Máy của workspace ấy cho người dùng một nút thêm máy của mình vào, nói rõ
   rằng Chủ workspace ở đó sẽ đặt được agent lên máy này, và bấm xong thì máy có runtime ở đó mà không phải nối lại
   (FR-006, FR-006b).

---

### User Story 2 - App giữ cho máy sống (Priority: P1)

Daemon do app mang theo là trách nhiệm của app: app bật nó, theo dõi nó, cho người dùng biết nó đang thế nào,
và tự dựng lại nó khi nó chết. Người dùng không phải biết có một tiến trình nào chạy nền.

**Why this priority**: Một máy chạy agent mà lặng lẽ chết là tệ hơn không có máy. Agent đang đặt trên đó sẽ
ngoại tuyến và đầu việc đậu lại, trong khi người dùng tưởng mọi thứ vẫn chạy.

**Independent Test**: Với máy đang trực tuyến, giết tiến trình daemon, một lần khi app đang mở và một lần khi app
đã thoát, rồi xem daemon được dựng lại và máy trở lại trực tuyến mà không ai làm gì.

**Acceptance Scenarios**:

1. **Given** app đang chạy, **When** người dùng mở phần trạng thái máy trong app, **Then** họ thấy daemon
   đang chạy hay không, phiên bản của nó, và đọc được log của nó.
2. **Given** daemon chết ngoài ý muốn, **When** app phát hiện ra, **Then** app tự bật lại nó; bật lại hỏng
   nhiều lần liền thì app thôi thử và nói rõ cho người dùng, kèm những dòng log cuối.
3. **Given** có lượt chạy đang chạy trên máy, **When** người dùng thoát app, **Then** app làm theo FR-012
   và không cắt ngang một lượt chạy mà người dùng không biết.
4. **Given** server từ chối giấy tờ của daemon (token máy hết hạn hay bị thu), **When** app thấy điều ấy, **Then**
   app nói cho người dùng và đưa họ đăng nhập lại; đăng nhập lại xong thì **chính máy ấy** được cấp lại giấy tờ
   và trở lại trực tuyến, không thành một máy mới trên màn Máy (FR-007a). Phiên web hết hạn mà token máy còn tốt
   thì daemon cứ chạy, không ai phải làm gì.

---

### User Story 3 - Cài app trên Windows là có một máy chạy agent (Priority: P2)

Như User Story 1, trên Windows. Khác biệt duy nhất người dùng gặp: nếu Windows chưa bật những gì daemon cần
để chạy lượt (Developer Mode, để tạo liên kết tượng trưng), app nói ra **trước** khi máy nhận việc, nói cách
bật, và không để máy nhận việc rồi hỏng ở từng lượt chạy.

**Why this priority**: Đây là nửa còn lại của yêu cầu người chủ, nhưng xếp sau Linux vì nó vướng một việc chưa
ai làm: **daemon chưa từng chạy trên Windows thật**, và chưa có máy Windows nào để đo (FR-020).

**Independent Test**: Trên một máy Windows thật, chưa bật Developer Mode, cài app, thấy app báo đúng việc phải
làm; bật lên, thấy máy trực tuyến; giao một đầu việc và thấy lượt chạy xong.

**Acceptance Scenarios**:

1. **Given** máy Windows chưa bật Developer Mode, **When** app bật daemon, **Then** app báo rõ việc phải làm
   và cách làm, và máy không nhận việc cho tới khi điều kiện ấy đủ.
2. **Given** điều kiện đã đủ, **When** người dùng đi hết luồng của User Story 1, **Then** kết quả y như trên
   Linux.
3. **Given** phần mềm diệt virus của Windows chặn hoặc cách ly chương trình daemon mang theo, **When** app
   không tìm thấy hoặc không chạy được nó, **Then** app nói ra đúng chuyện ấy, không báo một lỗi chung chung.

---

### User Story 4 - App tự cập nhật, daemon đi cùng (Priority: P2)

App tự tìm bản mới, tải về và cài khi người dùng đồng ý hoặc lúc thoát. Daemon mang theo luôn cùng phiên bản
với app. Cập nhật không cắt ngang lượt chạy đang chạy.

**Why this priority**: Server và daemon ra từ cùng một repo và đổi cùng nhau. Một app đứng yên trong khi server
tiến lên thì sớm muộn daemon trong đó không còn nói chuyện được với server.

**Independent Test**: Cài một bản cũ, phát hành một bản mới hơn, thấy app tự nhận ra, cài, và sau khi chạy lại
thì cả app lẫn daemon đều ở bản mới.

**Acceptance Scenarios**:

1. **Given** có bản mới, **When** app kiểm cập nhật, **Then** app tải về ngầm và hỏi người dùng có muốn khởi
   động lại để cài ngay không; không thì cài lúc thoát.
2. **Given** có lượt chạy đang chạy, **When** đến lúc cài bản mới, **Then** app chờ máy rảnh theo đúng cách
   daemon tự cập nhật đang làm (FR-008n của đặc tả 002), không cắt ngang.
3. **Given** người dùng cài bằng gói deb hoặc rpm, **When** có bản mới, **Then** app báo có bản mới và chỉ
   cách cài đè, vì kiểu cài này không tự cập nhật được.

---

### User Story 5 - Không đụng tới daemon người dùng tự cài (Priority: P3)

Người dùng đã cài daemon bằng tay và nối nó vào một workspace. Họ cài thêm app. Daemon cũ vẫn chạy như trước,
với cấu hình, giấy tờ và log của nó; app có một bộ riêng của mình.

**Why this priority**: Đây là ràng buộc người chủ nêu ngay từ đầu, và là cách Multica làm. Nó ít người gặp
hơn hai story trên, nhưng gặp mà sai thì mất một máy đang chạy.

**Independent Test**: Trên một máy đang có daemon cài bằng tay và trực tuyến, cài app và đăng nhập; kiểm rằng
không tệp nào của daemon cũ bị đổi, và daemon cũ vẫn trực tuyến.

**Acceptance Scenarios**:

1. **Given** máy có daemon cài bằng tay đang chạy, **When** app bật daemon của nó, **Then** hai daemon chạy
   song song, mỗi cái một thư mục cấu hình riêng, và daemon cũ không bị dừng, sửa hay đọc giấy tờ.
2. **Given** cả hai cùng nối vào một workspace, **When** người dùng mở màn Máy, **Then** họ thấy hai máy và
   biết máy nào là của app.

---

### Edge Cases

- **Địa chỉ server sai, server tắt, hay là một trang không phải Armarius**: app nói rõ là chuyện nào trong ba,
  không đưa người dùng vào một giao diện trắng.
- **Server đổi địa chỉ**: người dùng đổi được địa chỉ trong app mà không phải gỡ cài đặt.
- **Đổi tài khoản trong app**: máy đang nối theo tài khoản cũ thì sao — xem FR-007.
- **Người dùng có nhiều workspace**: máy tự phục vụ những workspace người ấy là Chủ workspace; workspace khác thì
  chủ máy tự thêm máy vào bằng một nút. Thêm vào hay rời, bị gỡ khỏi một workspace thì runtime của máy ở đó hiện ra
  hay thôi nhận việc mà không phải nối lại máy, và máy vẫn sống ở các workspace còn lại (FR-006b).
- **Được nâng lên Chủ workspace sau khi máy đã nối**: máy **không** tự vào workspace ấy. Máy chỉ tự vào workspace
  vào đúng hai lúc: lúc nối máy, và lúc người ấy tạo workspace mới (FR-006). Lúc khác, máy vào workspace chỉ khi chủ
  máy bấm thêm vào.
- **Phiên bản app và server lệch nhau** (server nâng cấp trước app, hoặc ngược lại): giao diện trong app không
  được lệch với API của server — xem FR-003.
- **Máy chưa cài agent CLI nào**: app vẫn nối máy, và màn Máy nói ra việc phải làm, như FR-008h của đặc tả 002.
- **Agent CLI cài sau khi app đã chạy**: máy nhận ra CLI mới sau khi người dùng bấm *bật lại daemon* trong cài
  đặt của app, không phải khởi động lại app hay máy. Daemon chỉ dò agent CLI lúc khởi động; Multica cũng bảo
  người dùng khởi động lại daemon trong trường hợp này (FR-014).
- **App mở hai lần**: chỉ một bản chạy; lần mở thứ hai đưa cửa sổ đang có lên trước.
- **Khởi động lại máy tính**: daemon của app tự chạy lại khi người dùng đăng nhập hệ điều hành, không cần mở app
  (FR-011).
- **Mất mạng giữa chừng**: daemon giữ nguyên cách nó vẫn làm khi mất server (đặc tả 002); app không tự giết và
  dựng lại daemon chỉ vì server tạm không tới được.

## Requirements *(mandatory)*

### Functional Requirements

**Cài đặt và phát hành**

- **FR-001**: Hệ thống PHẢI phát hành app cho **Linux** (dạng AppImage, deb và rpm) và **Windows** (một bộ cài),
  mỗi dạng cho cả x64 lẫn arm64. macOS ngoài phạm vi đặc tả này.
- **FR-002**: Bản phát hành của app PHẢI cắt tự động từ cùng repo và cùng nhịp phát hành với server và daemon,
  kèm tệp checksum để người dùng tự kiểm được thứ mình tải về.

**Giao diện và server**

- **FR-003**: App PHẢI hiện giao diện Armarius **cùng phiên bản với server nó nối tới**. Người dùng KHÔNG ĐƯỢC
  gặp một giao diện cũ hơn hoặc mới hơn API mà nó đang gọi.
- **FR-004**: Lần mở đầu tiên, app PHẢI hỏi địa chỉ server và kiểm rằng địa chỉ ấy tới được và là một server
  Armarius, trước khi đi tiếp. Người dùng PHẢI đổi được địa chỉ ấy về sau ngay trong app. *(Lệch Multica có
  chủ ý, xem Bối cảnh.)*
- **FR-005**: Đăng nhập, đăng xuất và mọi màn hình PHẢI hoạt động trong app y như trên trình duyệt. Chuỗi riêng
  của app (màn hỏi địa chỉ, trạng thái máy, hộp thoại thoát, cập nhật) PHẢI đi qua i18n Việt/Anh theo Điều VI.

- **FR-005a**: Trong app, bước nối máy của onboarding (đặc tả 003) KHÔNG ĐƯỢC bảo người dùng gõ lệnh: nó PHẢI hiện
  tiến độ app đang tự nối chính máy này, và tự đi tiếp khi máy đã báo runtime, như khi daemon cài bằng tay báo
  runtime hôm nay. Trên trình duyệt thường, bước ấy giữ nguyên. *(Tìm ra ở `/speckit-analyze` 2026-12-05: tài
  khoản mới đăng ký trong app sẽ gặp bước nối máy cũ, trái với SC-001.)*

**Nối máy**

- **FR-006**: Đăng nhập xong, app PHẢI tự nối máy này mà không cần người dùng chạy lệnh hay bấm đồng ý trên một
  trang phê duyệt (lệch FR-001b của đặc tả 002 có chủ ý, xem Bối cảnh). Máy được nối **cho người dùng**, không cho
  một workspace. Lúc nối, máy **tự** phục vụ mọi workspace người ấy đang là **Chủ workspace**; người ấy tạo
  workspace mới thì máy cũng tự phục vụ workspace mới. Workspace người ấy chỉ là *Người quản lý* hay *Thành viên* thì
  máy **không** tự vào: chủ máy thêm vào theo FR-006b. *Chốt 2026-11-26 theo Multica (mọi workspace), thu hẹp ngày
  2026-12-06 sau khi đặc tả 005 cho mời người vào workspace (xem Clarifications): ở workspace của người khác, Chủ
  workspace đặt được agent lên máy của thành viên (FR-025 của 005), nên máy chỉ vào đó khi chủ máy đồng ý.*
- **FR-006a**: Ở mỗi workspace máy phục vụ, mỗi agent CLI trên máy PHẢI là **một runtime riêng của workspace ấy**.
  Một máy có hai agent CLI, phục vụ hai workspace, thì có bốn runtime. Chạy lại daemon cập nhật các runtime đã có,
  không đẻ thêm bản mới cho cùng một cặp workspace × agent CLI.
- **FR-006b**: Ở một workspace người dùng là thành viên mà máy chưa phục vụ, màn Máy PHẢI cho **chủ máy** thêm máy
  của mình vào bằng một nút, **không phải nối lại máy**. Trước khi thêm, màn ấy PHẢI nói rằng Chủ workspace ở đó sẽ
  đặt được agent lên máy này, và agent ấy chạy bằng tài khoản hệ điều hành và tài khoản agent CLI của chủ máy, nên
  đọc được những gì tài khoản ấy đọc được. Không ai khác thêm được máy của một người vào workspace. Người dùng rời
  một workspace, hay bị gỡ khỏi đó, thì runtime của máy ở workspace ấy PHẢI thôi nhận việc, và giấy tờ của máy KHÔNG
  ĐƯỢC mở được cửa nào của workspace ấy nữa; nhưng máy và giấy tờ của nó PHẢI còn nguyên ở các workspace khác (khác
  FR-016 của đặc tả 005 hôm nay, nơi gỡ người là gỡ hẳn máy, vì máy khi ấy chỉ thuộc một workspace).
- **FR-006c**: Runtime trên máy của một người PHẢI **thuộc về người ấy**: chỉ **chủ máy** và các **Chủ workspace**
  của workspace ấy đặt được agent lên đó, theo FR-025 của đặc tả 005 (người chủ chốt 2026-12-05, lệch Multica có chủ
  ý). Lý do: máy là máy của người ta, và một lượt chạy trên đó dùng chính máy và chính tài khoản agent CLI của họ.
  Runtime không chia sẻ được cho thành viên khác (FR-026 của đặc tả 005).
- **FR-006d**: Một máy phục vụ nhiều workspace KHÔNG ĐƯỢC làm rò gì giữa các workspace ấy (Hiến pháp I). Thành viên
  của workspace này KHÔNG ĐƯỢC biết máy còn phục vụ workspace nào khác. Server KHÔNG ĐƯỢC đưa cho lượt chạy của
  workspace này thư mục làm việc, phiên hay dữ liệu của lượt chạy thuộc workspace khác trên cùng máy. Trên đĩa thì
  đây không phải hàng rào: mọi lượt chạy trên máy đều chạy bằng tài khoản hệ điều hành của chủ máy (research R5),
  nên máy chỉ vào workspace của người khác khi chủ máy đồng ý (FR-006b).
- **FR-006e**: Luật FR-006 tới FR-006f áp cho **mọi** daemon, kể cả daemon cài bằng tay. Nó **thay FR-001** của
  đặc tả 002 (*"nối nó vào đúng một workspace"*). Gỡ máy (FR-001d của đặc tả 002) PHẢI tách làm hai: gỡ máy khỏi
  **một** workspace (runtime ở đó thôi nhận việc, máy vẫn phục vụ các workspace khác), và gỡ hẳn máy (thu giấy tờ
  của nó, như FR-001d hôm nay). Agent từng đặt trên runtime bị gỡ vẫn theo FR-001d: thành *chưa có chỗ làm*, không
  bị xoá.
- **FR-006f**: Với máy của người khác, Chủ workspace chỉ được **gỡ máy khỏi workspace của mình**. **Gỡ hẳn máy** và
  **chỉnh trần lượt chạy đồng thời** PHẢI là của riêng chủ máy, vì trần ấy tính chung cho cả máy và gỡ hẳn thì máy
  mất giấy tờ ở mọi workspace: để Chủ workspace của một workspace làm hai việc ấy là để họ tác động vào workspace
  khác (FR-006d). Luật này thu hẹp FR-028 của đặc tả 005 (Chủ workspace *gỡ máy của người khác*) cho đúng với máy
  phục vụ nhiều workspace.
- **FR-007**: Đăng xuất hoặc đổi tài khoản trong app PHẢI dừng daemon của app và không để máy tiếp tục nhận việc
  bằng giấy tờ của tài khoản cũ. Người khác đăng nhập vào app trên cùng máy KHÔNG ĐƯỢC thấy gì còn sót lại của
  tài khoản trước.
- **FR-007a**: Khi server từ chối giấy tờ của daemon trong app (token hết hạn, bị thu, máy bị gỡ hẳn), app PHẢI nói
  cho người dùng biết và đưa họ đăng nhập lại; đăng nhập lại xong PHẢI cấp lại giấy tờ cho **chính máy ấy** nếu nó
  còn, không tạo máy mới. Phiên web hết hạn mà token máy còn tốt KHÔNG PHẢI là lý do dừng daemon. *(Tìm ra ở
  `/speckit-analyze` 2026-12-05: bản trước không có đường về khi token máy chết.)*
- **FR-008**: Máy do app nối PHẢI phân biệt được với máy cài daemon bằng tay trên màn Máy.

**Daemon mang theo**

- **FR-009**: App PHẢI mang theo daemon của đúng phiên bản của nó, và chỉ dùng bản ấy. Daemon của app KHÔNG ĐƯỢC
  tự **kéo** bản phát hành mới (đường thứ nhất của FR-008n, đặc tả 002): phiên bản của nó đi theo app. Đường thứ
  hai của FR-008n (*theo binary trên đĩa*, khởi động lại vào bản mới khi rảnh) thì giữ, và chính app là bên đặt
  binary mới vào (research R7).
- **FR-010**: Daemon của app PHẢI dùng **một bộ cấu hình, giấy tờ, log và thư mục làm việc riêng**, và KHÔNG ĐƯỢC
  đọc, sửa hay dừng daemon người dùng cài bằng tay (User Story 5).
- **FR-011**: Daemon của app PHẢI **chạy lại sau khi máy khởi động lại** và người dùng đăng nhập hệ điều hành, mà
  **không cần mở app**, và PHẢI được bật lại khi nó chết bất thường cả lúc app không mở. Mặc định bật, người dùng
  tắt được. Đây là việc FR-008m của đặc tả 002 giao cho người dùng tự cài; app làm hộ. *(Sửa ở bước plan
  2026-11-26: bản trước viết "app tự bật cùng hệ điều hành". Thứ cần sống qua lần khởi động lại là daemon, không
  phải cửa sổ; giữ app nằm khay chỉ để giữ daemon thì tốn RAM thường trực. Lý do đầy đủ ở research R8.)*
- **FR-012**: Thoát app PHẢI **giữ daemon chạy nền** theo mặc định, để agent tiếp tục làm việc khi cửa sổ đã đóng
  (mặc định của Multica, người chủ chốt 2026-11-26). Cài đặt của app PHẢI có tuỳ chọn *dừng daemon khi thoát*; bật
  tuỳ chọn ấy thì thoát app đi đúng đường dừng có trật tự (FR-034 của đặc tả 002), và nếu còn lượt đang chạy thì PHẢI
  nói số lượt ấy và hỏi trước khi cắt ngang. Mở lại app thì app nhận lại daemon đang chạy nền của nó, không bật cái
  thứ hai.
- **FR-013**: Daemon của app chết ngoài ý muốn thì PHẢI được bật lại: bởi **dịch vụ hệ điều hành** app đã cài
  (FR-011), hoặc bởi **app** khi không có dịch vụ ấy. App PHẢI theo dõi daemon lúc nó đang mở, thôi thử sau một số
  lần hỏng liên tiếp, và khi ấy nói rõ cho người dùng kèm những dòng log cuối. Server tạm không tới được KHÔNG PHẢI
  là daemon chết.
- **FR-014**: App PHẢI cho người dùng xem trạng thái daemon (đang chạy hay không, phiên bản, máy đã nối vào
  workspace nào) và đọc log của nó, mà không phải mở terminal.
- **FR-015**: Daemon bật từ app PHẢI tìm thấy các agent CLI người dùng đã cài và chạy được trong terminal của họ,
  kể cả khi app được mở từ menu hệ điều hành chứ không phải từ terminal.

**Windows**

- **FR-016**: Trên Windows, trước khi máy nhận việc, app PHẢI kiểm những điều kiện hệ điều hành mà một lượt chạy
  cần (hôm nay: được tạo liên kết tượng trưng, tức Developer Mode), và nếu thiếu thì nói việc phải làm và cách
  làm. Máy KHÔNG ĐƯỢC nhận việc rồi hỏng ở từng lượt vì thiếu điều kiện ấy.
- **FR-017**: Khi chương trình daemon mang theo bị mất hoặc không chạy được (phần mềm diệt virus cách ly, tệp
  hỏng), app PHẢI nói đúng chuyện ấy và chỉ cách khôi phục, không báo một lỗi chung.

**Cập nhật**

- **FR-018**: App PHẢI tự kiểm và tải bản mới ở nền, mặc định bật, người dùng tắt được và kiểm tay được. Cài bản
  mới PHẢI chờ máy rảnh theo đúng luật của FR-008n (đặc tả 002): không cắt ngang lượt chạy đang chạy.
- **FR-019**: Với kiểu cài không tự cập nhật được (deb, rpm), app PHẢI báo có bản mới và chỉ cách cài đè.

**Điều kiện trước**

- **FR-020**: Bản Windows của app KHÔNG ĐƯỢC phát hành trước khi daemon đã chạy **trọn một lượt chạy thật** trên
  một máy Windows thật, với ít nhất một agent CLI. Đây là việc chưa ai làm; nó đi trước mọi phần Windows của đặc
  tả này, và gộp với bộ cài Windows của daemon (T156, issue #263) nếu hai việc dùng chung một máy đo.

**Giấy tờ của máy**

- **FR-021**: Daemon PHẢI **tự gia hạn token máy** trước khi nó hết hạn, trong khoảng cửa gia hạn của server cho phép,
  và PHẢI nói ra trong log và trạng thái khi gia hạn hỏng. Áp cho **mọi** daemon, không riêng daemon trong app.
  *(Tìm ra ở bước plan 2026-11-26: token máy sống 90 ngày, cửa gia hạn đã có ở server, nhưng daemon không chỗ nào gọi
  nó. Sau 90 ngày mọi máy tự rơi ra. Người dùng app desktop không bao giờ mở terminal để `login` lại, nên với họ đây
  là lỗi chắc chắn.)*

### Key Entities *(include if feature involves data)*

- **Cấu hình của app**: địa chỉ server người dùng đã nhập, các lựa chọn của người dùng (daemon chạy lại sau khi
  khởi động lại máy, thoát app thì làm gì với daemon, tự cập nhật). Nằm trên máy người dùng, không trên server.
- **Bộ riêng của daemon trong app**: cấu hình, giấy tờ nối máy, log, thư mục làm việc của daemon do app quản; tách
  hẳn với bộ của daemon cài bằng tay.
- **Máy** (đã có, đặc tả 002; chủ máy có từ đặc tả 005): đổi từ *thuộc một workspace* thành *thuộc một người*, phục
  vụ những workspace người ấy là Chủ workspace lúc nối hay lúc tạo, cộng những workspace chủ máy tự thêm vào; thêm một
  dấu cho biết máy được nối bởi app hay bằng tay.
- **Runtime** (đã có, đặc tả 002, ở dưới gọi là *chỗ làm*): một cặp máy × agent CLI **trong một workspace**; chỉ
  chủ máy và Chủ workspace của workspace ấy đặt được agent lên (FR-006c).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Trên một máy Linux chưa từng có Armarius, người dùng đi từ lúc mở bộ cài tới lúc máy hiện trực tuyến
  trên màn Máy trong **dưới 5 phút**, mà **không gõ lệnh nào**.
- **SC-002**: Daemon của app bị giết thì máy trở lại trực tuyến trong **dưới 1 phút**, không ai làm gì.
- **SC-003**: Trên một máy đang có daemon cài bằng tay, cài và dùng app **không đổi một tệp nào** của daemon ấy, và
  daemon ấy trực tuyến liên tục trong suốt lúc đó.
- **SC-004**: Cập nhật app **không cắt ngang lượt chạy nào**: mọi lượt đang chạy lúc có bản mới đều chạy xong.
- **SC-005**: Trên một máy Windows thật thiếu Developer Mode, **không lượt chạy nào** được gửi tới máy trước khi điều
  kiện ấy đủ; người dùng đọc thông báo của app là làm được, không phải tra cứu thêm.
- **SC-006**: Mọi agent CLI chạy được trong terminal của người dùng đều hiện trên màn Máy khi app được mở từ menu.
- **SC-007**: Người dùng tạo một workspace mới, hay bấm thêm máy vào một workspace mình là thành viên, thì máy có
  runtime ở đó **mà không phải nối lại máy**, và một thành viên khác của workspace ấy **không đặt được agent** lên
  runtime của máy này.
- **SC-008**: Nhận một lời mời vào workspace của người khác **không làm máy của người được mời có mặt ở đó**; và bị gỡ
  khỏi một workspace **không làm máy rơi ra** ở bất cứ workspace nào khác: máy trực tuyến liên tục ở các workspace
  còn lại.

## Assumptions

- **Phạm vi:** Linux và Windows, x64 và arm64. macOS ngoài phạm vi, dù Multica có; thêm sau là một đặc tả khác.
- **Ký số:** bản Windows và Linux **chưa ký số** ở bản đầu, như Multica. Hệ quả người dùng sẽ gặp: Windows hiện
  cảnh báo khi mở bộ cài, và phần mềm diệt virus có thể nhận nhầm daemon là mã độc (Multica gặp đúng chuyện này và
  có hẳn một mục hướng dẫn). Tài liệu PHẢI có mục tương tự. Mua chứng chỉ ký số là quyết định riêng của người chủ.
- **Server:** người dùng đã có một server Armarius chạy và tới được từ máy cài app. App không dựng hay chạy server.
- **Tính năng riêng của app desktop Multica không nằm trong phạm vi**: tab theo workspace, nhập bằng giọng nói,
  cài lệnh `multica` ra terminal. Thêm sau nếu người chủ muốn.
- **Máy đo:** máy dev là Linux, nên mọi phần Linux đo được tại chỗ. Phần Windows cần một máy Windows thật, chưa có.
- **Daemon cài bằng tay vẫn được hỗ trợ đầy đủ**: app là thêm một đường, không thay đường cũ.
