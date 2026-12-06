# Research: Ứng dụng desktop cho Windows và Linux

**Đặc tả**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

Mỗi mục ghi: quyết định, lý do, và những cách đã cân nhắc rồi bỏ. Ngày đọc: 2026-11-26. Nguồn gồm ba thứ:
source app desktop của Multica (bản `main` cùng ngày, `0c5ee1f`), code Armarius trên `main` (`deae986`), và tài
liệu, bug tracker công khai của Electron, Tauri, Wails, WebKit. Chỗ nào là suy luận chứ không đọc được từ nguồn
thì ghi rõ *(suy luận)*.

Không còn mục nào chờ chốt.

---

## R1 — Vỏ app: Electron

**Quyết định**: Electron (dòng ổn định hiện tại 45.x), dựng bằng electron-vite, đóng gói bằng electron-builder,
tự cập nhật bằng electron-updater. Cùng bộ công cụ với Multica.

**Lý do**, theo thứ tự nặng nhẹ:

1. **WebGL trên Linux.** Tauri, Wails và Neutralino trên Linux đều vẽ bằng WebKitGTK của hệ điều hành.
   - Tài liệu của chính Tauri cảnh báo WebGL trên Linux "có thể lặng lẽ rơi vào đường chậm", và khuyên app có
     sẵn bản không dùng WebGL cùng một cài đặt để chuyển sang
     ([v2.tauri.app/develop/debug/linux-graphics](https://v2.tauri.app/develop/debug/linux-graphics/)).
   - WebKit bug [278695](https://bugs.webkit.org/show_bug.cgi?id=278695) (mở từ 2024-08, vẫn NEW): một bản đồ
     WebGL 3D chạy 10–20 fps trên WebKitGTK, 40–60 fps trên Chromium.
   - WebKitGTK báo tên GPU là "Apple GPU" trên mọi máy Linux, nên app **không tự biết** mình đang ở đường chậm.
   - Đài quan sát và Landing của Armarius đều là WebGL (three.js). Đây là hai màn người chủ đã bỏ nhiều công
     nhất.
2. **Cửa sổ trắng trên card NVIDIA.** Lỗi renderer DMABUF của WebKitGTK cho cửa sổ trắng; cách chữa là tắt dần
   tăng tốc phần cứng. Với RTX 50-series, cách chữa ấy làm hỏng `backdrop-filter`
   ([tauri#9394](https://github.com/tauri-apps/tauri/issues/9394),
   [WebKit 303811](https://bugs.webkit.org/show_bug.cgi?id=303811)). Máy dev của người chủ là laptop Nitro, rất
   có thể có card NVIDIA *(suy luận)*.
3. **Một engine cho mọi máy.** Electron mang Chromium theo app. WebKitGTK là thư viện của distro, nên người cài
   bằng deb hay rpm mỗi người có một engine một phiên bản *(suy luận từ cách thư viện hệ thống hoạt động; tài
   liệu Tauri khuyên dựng trên distro cũ nhất còn WebKitGTK 4.1, cùng ý)*. Giao diện Armarius đang được phát
   triển và kiểm trên Chrome, nên Chromium trong app là đúng thứ đã được kiểm.
4. **Đóng gói và cập nhật đúng bốn dạng cần có.** electron-builder và electron-updater lo được cả AppImage, deb,
   rpm và NSIS, có cập nhật vi sai (blockmap) và phát hành dần (`stagingPercentage`)
   ([electron.build/auto-update](https://www.electron.build/docs/features/auto-update)). Bộ cập nhật của Tauri
   mới thêm deb/rpm từ bản 2.10 (2026-02), tài liệu không nói gì về vi sai hay phát hành dần, và bắt buộc ký.
5. **Có sẵn một bản chạy thật để học**: app desktop của Multica, đúng Linux lẫn Windows.

**Cái giá**: bộ cài lớn hơn (Electron "hello world" khoảng 85 MB; app thật 200–280 MB, theo các bài so sánh có
phương pháp không rõ) và tốn RAM hơn **khi cửa sổ đang mở**. R8 xử lý phần RAM: đóng cửa sổ là tắt hẳn app,
chỉ còn daemon Go chạy.

**Đã bỏ**:
- **Tauri v2**: nhẹ (bộ cài vài MB, RAM thấp hơn), nhưng vướng lý do 1–4. Tauri không có runtime Chromium/CEF
  ([wry#1014](https://github.com/tauri-apps/wry/discussions/1014)).
- **Wails v3** (viết bằng Go, hợp với daemon): bản 3.0.0 mới ra 2026-10-26, dùng GTK4/WebKitGTK 6 nên vẫn vướng
  lý do 1–3. Nó tự tắt DMABUF khi thấy card NVIDIA, tức là tự tắt tăng tốc.
- **Electrobun**: chính họ khuyên mang CEF theo trên Linux, nên nặng ngang Electron mà hệ sinh thái non hơn.

**Nếu sai thì đổi gì**: nếu đo trên máy thật thấy WebKitGTK chạy Đài quan sát mượt trên các distro và card mục
tiêu, Wails v3 thành lựa chọn đáng xét. Chưa ai đo con số three.js trên WebKitGTK năm 2025–2026; tìm không ra.

---

## R2 — Giao diện: nạp từ server, không đóng gói vào app

**Quyết định**: cửa sổ chính mở thẳng địa chỉ server người dùng đã nhập (`https://server/`), tức đúng bản web
nginx đang phục vụ. App chỉ đóng gói vài trang cục bộ nhỏ: nhập địa chỉ, báo không tới được server, cài đặt của
app (R10).

**Lý do**:
- **FR-003 thành hiển nhiên.** Giao diện luôn là bản của server, không bao giờ lệch với API mà nó gọi. Multica
  đóng gói giao diện vào app nên phải lo chuyện lệch phiên bản; Armarius chỉ có bản tự host và server nâng cấp
  độc lập với app của từng người, nên lệch là chuyện chắc chắn xảy ra.
- **Không phải tắt `webSecurity`.** Multica nạp giao diện từ `file://`, origin không có tên, nên họ phải đặt
  `webSecurity:false` và gỡ header `Origin` khỏi WebSocket để server không từ chối. Nạp từ chính server thì giao
  diện và API cùng origin, như trên trình duyệt: không CORS, không gỡ gì.
- **Đăng nhập không cần thêm gì.** Giao diện Armarius tự đăng nhập bằng email/mật khẩu và giữ JWT trong
  localStorage của origin server (`frontend/src/lib/auth.ts`). Multica phải mở trình duyệt hệ thống rồi nhận
  token về qua giao thức `multica://`; Armarius không cần giao thức riêng nào.
- **Hiệu năng**: nginx đã trả `/assets/` với `Cache-Control: public, immutable` một năm, và `index.html` với
  `no-cache` (`frontend/nginx.conf`). Lần mở sau chỉ tải lại `index.html`; JS, CSS, font lấy từ cache đĩa của
  phiên Electron. Server nâng cấp thì `index.html` mới trỏ tới tên file băm mới, và `chunkReload.ts` đã lo trường
  hợp chunk cũ bị xoá giữa chừng.
- **Code frontend gần như không đổi**: router `BrowserRouter`, API đường dẫn tương đối, SSE bằng fetch với header
  Bearer đều chạy y như trên trình duyệt.

**Giá phải trả**: lần mở đầu cần mạng tới server; không tới được thì hiện trang cục bộ (R10). Armarius không có
chế độ ngoại tuyến nào để mất.

**Đã bỏ**:
- *Đóng gói giao diện như Multica*: lệch phiên bản với server, phải tắt `webSecurity`, phải có giao thức riêng cho
  đăng nhập.
- *Đóng gói rồi tự tải bản giao diện mới từ server*: dựng lại đúng việc trình duyệt đã làm với cache HTTP.

---

## R3 — An toàn cho cửa sổ nạp nội dung từ xa

**Quyết định**: làm đúng danh sách an toàn chính thức của Electron
([electronjs.org/docs/latest/tutorial/security](https://www.electronjs.org/docs/latest/tutorial/security)):
- `nodeIntegration: false`, `contextIsolation: true`, `sandbox: true`, giữ `webSecurity: true`.
- **Preload nhỏ nhất có thể**: chỉ một đối tượng `window.armariusDesktop` với đúng những hàm ở
  [contracts/desktop-bridge.md](contracts/desktop-bridge.md). **Không** chép cái `electronAPI` chuyển thẳng mọi
  kênh IPC mà Multica đưa ra. Kênh ấy cho trang web gọi bất cứ kênh nào của main process.
- Main process chỉ nhận lời gọi từ cửa sổ chính, và chỉ khi trang đang ở **đúng origin server** đã lưu.
- `will-navigate` chỉ cho đi trong origin server; `setWindowOpenHandler` luôn từ chối và mở link ra trình duyệt hệ
  thống, chỉ với `http`/`https` (Multica làm y vậy).
- `setPermissionRequestHandler` từ chối mọi quyền trừ thông báo và clipboard. Multica không đặt cái này.

**Lý do**: cửa sổ chạy code do server gửi tới. Nếu server bị chiếm, hoặc người dùng gõ nhầm một địa chỉ lạ, cái
duy nhất đứng giữa trang ấy và máy người dùng là preload. Preload càng nhỏ thì càng ít thứ để lạm dụng.

---

## R4 — Kiểm địa chỉ server ở màn đầu

**Quyết định**: main process gọi `GET {địa chỉ}/v1/meta` trước khi nạp giao diện. Thêm trường
`service: "armarius"` vào câu trả lời ấy.

**Lý do**:
- `/v1/meta` đã có (`backend/armarius/presentation/api/health.py`), và đi qua nginx vì nginx chuyển mọi đường
  `/v1/…` về backend.
- `/healthz` đã có `service: "armarius"` nhưng **không** đi qua nginx của frontend: nginx chỉ chuyển
  `/(auth|v1|agent|daemon)`, còn lại trả `index.html`. Hỏi `/healthz` qua cổng giao diện sẽ nhận về một trang HTML
  và kết luận sai.
- Ba kết cục tách được cho Edge Case thứ nhất: lỗi mạng hoặc quá thời gian → *không tới được*; trả về nhưng không
  phải JSON có `service: "armarius"` → *không phải Armarius*; đúng → đi tiếp.

---

## R5 — Máy phục vụ nhiều workspace: hình dạng dữ liệu

**Phát hiện làm đổi khung bài toán**: Armarius **chưa có khái niệm thành viên workspace**. Bảng `workspaces` chỉ
có một cột `owner_user_id`, và mọi cửa cho người đều kiểm `owner_user_id == user.id`. Vậy hôm nay *mọi workspace
người dùng là thành viên* nghĩa là *mọi workspace người ấy sở hữu*.

> **Cập nhật 2026-12-06, sau đặc tả 005.** Giờ Armarius đã có thành viên, ba vai, lời mời, và luật Chủ workspace đặt
> được agent lên máy của thành viên (FR-025 của 005). *Mọi workspace người ấy là thành viên* thôi trùng với *mọi
> workspace người ấy sở hữu*, và nếu máy tự vào mọi workspace thành viên thì nhận một lời mời là mở máy cho người
> khác chạy agent. Người chủ chốt: máy tự vào workspace người ấy là **Chủ workspace** (lúc nối máy, lúc tạo
> workspace); workspace khác thì chủ máy tự thêm (FR-006, FR-006b). Chủ workspace chỉ gỡ máy của người khác khỏi
> workspace của mình; gỡ hẳn và trần lượt chạy là của chủ máy (FR-006f). Các gạch đầu dòng dưới đây đã sửa theo.

**Quyết định**:
- Thêm bảng nối **`machine_workspaces`** (máy × workspace), bỏ cột `machines.workspace_id`. Chi tiết ở
  [data-model.md](data-model.md).
- Nối máy tạo một dòng cho **mọi workspace người nối đang là Chủ workspace**. Người ấy tạo thêm workspace thì server
  thêm dòng cho mọi máy của họ (FR-006). Workspace khác: chủ máy tự thêm bằng một nút (FR-006b).
- `workplaces` đổi ràng buộc duy nhất từ `(machine_id, cli_kind)` thành `(machine_id, workspace_id, cli_kind)`.
  Daemon vẫn gửi **một** danh sách agent CLI. Server tự **tỏa** danh sách ấy ra từng workspace máy đang phục vụ,
  và trả về mọi chỗ làm kèm `workspace_id`. Bảng runnable của daemon đã khoá theo id chỗ làm
  (`daemon/cmd/armarius-daemon/main.go`), nên nhiều chỗ làm cùng một `cli_kind` đã trỏ về cùng một binary mà
  không cần sửa.
- **FR-006c** (chủ máy và Chủ workspace đặt được agent): đặc tả 005 đã dựng phép kiểm này ở tầng chỗ đặt
  (`placements`), theo workspace của chỗ làm. Một máy phục vụ nhiều workspace thì mỗi chỗ làm vẫn thuộc đúng một
  workspace, nên phép kiểm đúng sẵn; 004 chỉ thêm bài kiểm với hai workspace.
- **FR-006d** (không rò giữa workspace): phía server làm được và kiểm được bằng test. Danh sách máy của workspace
  B chỉ đọc qua `machine_workspaces` của B. Lượt chạy, token lượt chạy và sự kiện vẫn khoá theo
  `claim.workspace_id` như hôm nay. **Phía đĩa thì không phải ranh giới**: agent chạy dưới tài khoản hệ điều hành
  của chủ máy. Thư mục lượt chạy đã là UUID không trùng, nhưng đó không phải hàng rào. Từ đặc tả 005, một agent do
  Chủ workspace của **người khác** đặt lên máy này đọc được mọi thứ tài khoản hệ điều hành của chủ máy đọc được, kể
  cả thư mục lượt chạy của workspace khác. Đây là lý do máy chỉ vào workspace của người khác khi chủ máy tự bấm, và
  màn thêm máy phải nói điều ấy (FR-006b).
  *Ghi lại để không ai tưởng đây là một ranh giới bảo mật giữa những người khác nhau.*

**Đã bỏ**:
- *Suy workspace từ `owner_user_id` lúc chạy, không có bảng nối*: không làm được *gỡ máy khỏi một workspace*
  (FR-006e), vì không có chỗ ghi lại lựa chọn ấy.
- *Daemon gửi danh sách chỗ làm theo từng workspace*: đẩy hiểu biết về workspace xuống máy, trong khi server đã có
  đủ để tự tỏa ra.

**Thứ phải sửa phía server**, xếp từ nặng tới nhẹ (đọc từ code ngày 2026-11-26):
1. `MachineIdentity.workspace_id` mà mọi dịch vụ `/daemon/*` dựa vào: thay bằng tập workspace máy đang phục vụ.
2. Luồng nối máy: bỏ `workspace_id` khỏi lệnh duyệt và khỏi bảng mã nối.
3. Tỏa chỗ làm (`_sync_once`), kể cả đóng chỗ làm khi daemon báo `stopping` hoặc CLI đã gỡ.
4. Nhận việc (`DaemonClaimService`). Trần lượt chạy đồng thời phải đếm **theo máy**, không theo từng workspace;
   đếm theo workspace thì một máy phục vụ ba workspace chạy gấp ba trần.
5. Nhịp tim, việc đang chờ, lệnh huỷ.
6. Quản lý máy: liệt kê, đổi trần, **tách gỡ làm hai** (gỡ khỏi một workspace / gỡ hẳn).
7. Phép kiểm chủ máy khi đặt agent.
8. `/daemon/tasks/states` (dọn việc mồ côi): đang chỉ trả lời cho một workspace.
9. Thông báo `machine.linked` và `machine.workplaces_reported`: phát tới mọi workspace máy phục vụ.

---

## R6 — Nối máy từ phiên đăng nhập của app

**Quyết định**: thêm một cửa cho người đã đăng nhập: `POST /v1/machines/self-link`. Nó trả về token máy ngay,
không qua mã và trang duyệt ([contracts/server-api.md](contracts/server-api.md)). Nếu app gửi kèm `machine_id` của
một máy chính người gọi đã nối thì cửa này **cấp lại token cho máy ấy**, không tạo máy mới.

**Lý do**:
- FR-006 bỏ bước bấm đồng ý (lý do ở Bối cảnh của đặc tả).
- Cấp lại cho máy cũ là để mỗi lần đăng nhập lại không đẻ thêm một dòng máy. Hôm nay **mỗi lần `login` tạo một
  máy mới**.
- JWT của người dùng chỉ dùng một lần, ở cửa này. Từ đó daemon cầm token máy của riêng nó. Multica làm y vậy: họ
  đổi JWT lấy một token riêng cho daemon.

**Đã bỏ**: *app tự đi ba bước start → approve → poll* của luồng mã nối. Ba bước ấy làm được bằng JWT, nhưng mỗi
lần vẫn tạo một máy mới, và lệnh approve gắn liền với một workspace.

**Phát hiện đi kèm**: **daemon không bao giờ gia hạn token.** Token máy sống 90 ngày; cửa
`POST /daemon/token/renew` có sẵn, nhưng trong `daemon/` không chỗ nào gọi nó. Sau 90 ngày mọi máy, cài bằng tay
hay qua app, đều tự rơi ra. Với app desktop, người dùng không bao giờ mở terminal để `login` lại, nên lỗ này thành
lỗi chắc chắn. Đã thêm **FR-021** vào đặc tả: daemon tự gia hạn trong khoảng 14 ngày trước khi hết hạn.

---

## R7 — Daemon trong app: chạy ở đâu, cấu hình thế nào, theo dõi ra sao

**Quyết định**:
- **Thư mục riêng.** App chạy daemon với `-config <userData>/daemon/daemon.json`. Mọi thứ khác của daemon (state,
  log, lệnh dừng, `work/`, `stores/`) đã nằm cạnh file cấu hình, nên thư mục riêng là đủ cho FR-010. Không cần
  khái niệm *profile* như Multica.
- **Binary ở một chỗ cố định.** App chép daemon mang theo ra `<userData>/daemon/bin/` rồi chạy từ đó, không chạy
  thẳng từ trong gói app. Ba lý do:
  - AppImage mount gói vào một thư mục tạm và **gỡ mount khi app thoát**. Daemon chạy tách ra từ thư mục ấy sẽ mất
    binary của chính nó ngay lúc cần khởi động lại *(suy luận từ cách AppImage hoạt động)*.
  - Trên Windows, file `.exe` đang chạy bị khoá. Daemon chạy từ trong thư mục cài thì bộ cài bản mới không ghi đè
    được; Multica phải dừng daemon trước khi cài vì đúng chuyện này.
  - Đường *theo binary trên đĩa* của FR-008n (`auto_reload`) đã làm sẵn việc *khởi động lại vào bản mới khi rảnh*.
    App bản mới chỉ cần đặt binary mới vào chỗ cố định ấy (đổi tên rồi thay, như đường cập nhật của daemon); daemon
    tự chờ hết lượt chạy rồi chuyển sang. Cập nhật không cắt ngang lượt nào (FR-018, SC-004) mà không phải viết
    thêm bộ chờ.
- **Cấu hình app viết cho daemon**: `auto_update: false` (daemon không tự kéo bản phát hành; phiên bản đi theo app,
  FR-009), `auto_reload: true` (theo binary app đặt vào).
- **Ghi token**: thêm cờ `armarius-daemon login -token-stdin -server … -config …`, đọc token từ stdin để token không
  hiện trên dòng lệnh ([contracts/daemon-cli.md](contracts/daemon-cli.md)).
- **Theo dõi**: không mở cổng mạng nào. FR-008m của đặc tả 002 cố ý để daemon không nghe cổng nào. Multica phải có
  cổng `/health` vì daemon của họ có. App đọc `state.json` mà daemon đã viết (pid, nhịp tim cuối, lỗi nhịp tim
  cuối, danh sách chỗ làm), theo dõi file bằng `fs.watch`, và kiểm pid còn sống mỗi 5 giây.
  - Thêm vào `state.json`: số lượt đang chạy (cho hộp thoại thoát và cập nhật), và máy có tạo được liên kết tượng
    trưng không (cho FR-016).
  - Thêm `armarius-daemon status -json`, để app và người vận hành đọc cùng một dạng.
- **Tự bật lại khi daemon chết** (FR-013): chép chính sách của Multica. Ba lần kiểm liền thấy chết thì mới coi là
  chết. Bật lại sau 15 giây, 30 giây, 2 phút, 10 phút. Tối đa 5 lần trong 30 phút; quá thì dừng và nói cho người
  dùng kèm 20 dòng log cuối. Chạy ổn 60 giây thì xoá đếm. Server tạm không tới được **không** phải daemon chết:
  daemon vẫn sống và tự thử lại như hôm nay.

**Về Hiến pháp Điều IV**: kiểm pid mỗi 5 giây là main process hỏi một tiến trình trên chính máy ấy, không phải giao
diện hỏi-vòng server. Giao diện nhận trạng thái daemon qua sự kiện IPC do main process đẩy.

**Đã bỏ**:
- *Mở cổng health như Multica*: đi ngược FR-008m, và state.json đã đủ.
- *App giữ daemon làm tiến trình con*: daemon phải sống sau khi app thoát (FR-012).

---

## R8 — Chạy lại sau khi khởi động lại máy: giao cho hệ điều hành, không giữ app chạy nền

**Quyết định**:
- App cài daemon của nó thành **dịch vụ của người dùng**: unit systemd `--user` trên Linux, Task Scheduler *"At log
  on"* trên Windows. Cả hai đều bật lại daemon khi nó chết bất thường.
- Dịch vụ chạy `start -foreground` (như FR-008m đã dặn cho systemd).
- Đóng cửa sổ là **thoát hẳn app**, không thu xuống khay, như Multica. Daemon vẫn chạy (FR-012).
- Có dịch vụ thì app bật, tắt daemon **qua bộ quản dịch vụ**, để không có hai bên cùng giữ một daemon.
- Linux không có systemd thì rơi về một file XDG autostart chạy `armarius-daemon start`.
- Mặc định bật, tắt được trong cài đặt của app.

**Lý do**:
- Thứ cần sống qua lần khởi động lại là **daemon**, không phải cửa sổ. Một app Electron nằm khay chỉ để giữ daemon
  tốn vài trăm MB RAM cho một việc hệ điều hành làm không tốn gì.
- Bộ quản dịch vụ bật lại daemon cả khi **app không mở**. App chỉ tự bật lại daemon được lúc nó đang chạy.
- FR-008m của đặc tả 002 đã giao việc chạy lại sau khởi động lại cho bộ quản dịch vụ; app chỉ làm hộ người dùng
  việc họ phải tự làm theo tài liệu hôm nay.

**Hệ quả lên đặc tả**: FR-011 sửa lại cho đúng nhu cầu thật: *daemon của app chạy lại sau khi máy khởi động lại và
người dùng đăng nhập, mà không cần mở app*. Edge Case *Khởi động lại máy tính* sửa theo. Người chủ duyệt thay đổi
này trong PR docs.

**Đã bỏ**:
- *App tự bật cùng hệ điều hành rồi nằm khay* (FR-011 bản cũ): tốn RAM thường trực, và daemon vẫn không được giữ
  khi người dùng thoát app.
- *App tự bật cùng hệ điều hành, bật daemon xong thì thoát*: không ai bật lại daemon khi nó chết.

**Ghi chú đường dẫn**: unit hay task trỏ vào binary ở `<userData>/daemon/bin/` (R7), không trỏ vào gói app. Nếu
không, AppImage đổi chỗ mount mỗi lần chạy sẽ làm unit trỏ vào chỗ không còn. Bài học tương tự từ Element và
Mattermost: autostart của AppImage phải dùng `process.env.APPIMAGE`, không dùng `process.execPath`.

---

## R9 — PATH của agent CLI khi app mở từ menu

**Quyết định**:
- **Linux**: không cần `fix-path` trong app. Daemon đã tự hỏi login shell của người dùng cho những CLI không thấy
  trên PATH (`daemon/internal/discovery/loginshell.go`, từ lần làm Kimi). App chỉ bảo đảm daemon nhận được biến
  `SHELL`, lấy từ `os.userInfo().shell` khi môi trường không có. Unit systemd đặt `SHELL` tường minh.
- **Windows**: login shell không dùng được (`SHELL` thường không có). Thêm vào daemon: trên Windows, mỗi lần dò CLI
  thì đọc `Path` của người dùng và của hệ thống trong registry, mở biến, rồi tìm trong đó. Nhờ vậy CLI cài **sau**
  khi daemon đã chạy cũng được thấy mà không phải khởi động lại (Edge Case *Agent CLI cài sau*).

**Lý do**: để daemon tự lo thì cùng một luật áp cho daemon cài bằng tay và daemon trong app, và cho cả lúc dịch vụ
hệ điều hành bật daemon khi không có app nào.

**Đã bỏ**: *`fix-path` trong Electron như Multica*: chỉ sửa PATH cho tiến trình con app bật, không giúp gì khi bộ
quản dịch vụ bật daemon.

---

## R10 — Trang cục bộ và chỗ cho phần riêng của app

**Quyết định**: app mang ba trang cục bộ, HTML và TypeScript thuần, không React:
1. **Nhập địa chỉ server** (lần đầu, và khi người dùng đổi).
2. **Không tới được server / không phải Armarius**, có nút thử lại và nút đổi địa chỉ.
3. **Cài đặt của app**: trạng thái daemon, log, các lựa chọn (chạy cùng hệ điều hành, dừng daemon khi thoát, tự cập
   nhật), đổi địa chỉ server, kiểm cập nhật.

Giao diện web chỉ thêm **một mục** trong phần tài khoản khi thấy `window.armariusDesktop`: *Ứng dụng desktop*, mở
trang cài đặt. Ngoài ra là một module nhỏ `frontend/src/lib/desktop.ts` báo cho app biết đăng nhập, đăng xuất và
ngôn ngữ ([contracts/desktop-bridge.md](contracts/desktop-bridge.md)).

**Lý do**:
- Trang cục bộ phải chạy được khi server không tới được, nên không thể nằm trong giao diện web.
- Không React để trang mở tức thì và gói app không mang thêm một bộ dựng thứ hai.
- Chữ của trang cục bộ đi qua một bộ i18n Việt/Anh nhỏ trong `desktop/`, có test kiểm hai bản đủ khoá như
  `parity` của frontend (Hiến pháp VI). Ngôn ngữ lấy theo lựa chọn người dùng đã đặt trong giao diện web, do module
  `desktop.ts` báo sang.

---

## R11 — Windows: điều kiện trước và đo thật

**Quyết định**:
- **Developer Mode**: không viết phép dò mới. Daemon đã thử tạo symlink lúc khởi động và báo chỗ làm
  `link_unsupported` khi không được (`daemon/internal/execenv/linkprobe*.go`); server đã giữ máy không nhận việc
  trong trường hợp ấy. App đọc lý do này từ state và hiện hướng dẫn, kèm nút mở thẳng trang cài đặt Developer Mode
  (`ms-settings:developers`).
- **Không hiện cửa sổ console**: daemon tách ra bằng `DETACHED_PROCESS` (`detach_windows.go`); app bật nó với
  `windowsHide: true`.
- **Defender báo nhầm**: tài liệu người dùng có một mục như Multica, gồm cách kiểm checksum, khôi phục, loại trừ thư
  mục, gửi báo nhầm cho Microsoft. Go cũng ghi trong FAQ của họ rằng antivirus báo binary Go là *"almost always a
  false positive"*.
- **Đo sớm trong CI**: thêm một job `windows-latest` dựng daemon, chạy `start`, kiểm symlink tạo được, đăng ký với
  một server thật dựng trong job, rồi dừng có trật tự. Job này không thay được FR-020 (một lượt chạy thật với agent
  CLI đã đăng nhập), nhưng bắt được phần lớn lỗi Windows trước khi có máy đo.

**Lý do**: Windows là ẩn số lớn nhất của đặc tả này. Thứ gì đo được trên máy chủ CI của GitHub thì đo ở đó, để FR-020
chỉ còn đúng phần cần một người ngồi trước máy Windows.

---

## R12 — Cập nhật app

**Quyết định**:
- electron-updater đọc GitHub Releases của repo. Kiểm 10 giây sau khi mở, rồi mỗi 6 giờ (cùng nhịp với daemon).
- Tự tải ngầm; cài khi người dùng bấm *khởi động lại* hoặc lúc thoát.
- AppImage và NSIS tự cập nhật. deb và rpm chỉ báo có bản mới và chỉ cách cài đè (FR-019). Đường cài của chúng bắt
  xin quyền quản trị, và electron-updater mặc định không kiểm chữ ký gói.
- Windows arm64 dùng kênh riêng `latest-arm64`, như Multica.
- Cập nhật app không đụng daemon đang chạy. Bản mới đặt binary daemon mới vào chỗ cố định, và daemon tự chuyển khi
  rảnh (R7).

**Đã bỏ**: *dừng daemon trước khi cài như Multica*: không cần, vì daemon không chạy từ thư mục cài.

---

## R13 — Đóng gói và phát hành

**Quyết định**:
- App nằm ở thư mục mới `desktop/` ở gốc repo.
- `release.yml` thêm job `desktop` chạy sau goreleaser, lấy binary daemon đúng nền tảng từ `dist/` của chính lần
  phát hành ấy. Ma trận máy chạy: `ubuntu-latest` (linux x64), `ubuntu-24.04-arm` (linux arm64), `windows-latest`
  (win x64), `windows-11-arm` (win arm64). Dựng trên máy cùng kiến trúc thay vì dựng chéo, để rpm arm64 và NSIS arm64
  không phải vá công cụ.
- Phiên bản app lấy từ cùng tag `vX.Y.Z` với daemon và server. Tên file
  `armarius-desktop-<version>-<linux|windows>-<arch>.<ext>`.
- Chép các sửa lỗi Linux đã ghi trong cấu hình electron-builder của Multica:
  - `executableName: armarius-desktop`, để không trùng tên với CLI `armarius`;
  - `StartupWMClass` khớp `app.setName`;
  - bộ icon hicolor dựng sẵn;
  - rpm `_build_id_links none`.
- Chưa ký số (Giả định trong đặc tả).

---

## R14 — Hiệu năng: ngân sách và cách giữ

| Chỉ số | Ngân sách | Cách giữ |
| --- | --- | --- |
| Mở app tới lúc cửa sổ hiện, máy đã nối, cache ấm | < 1,5 s | main process một file, `require` lười, `Menu.setApplicationMenu(null)` trước `ready`, cửa sổ `show:false` rồi hiện ở `ready-to-show` |
| Giao diện vẽ lần đầu khi mở lại, server trong LAN | < 2 s | `/assets` cache `immutable` một năm; chỉ `index.html` đi mạng |
| Tiến trình còn lại khi cửa sổ đã đóng | 0 tiến trình Electron; chỉ daemon | đóng cửa sổ là thoát app (R8) |
| CPU khi cửa sổ thu nhỏ | Đài quan sát ngừng vẽ | giữ `backgroundThrottling` mặc định bật: `requestAnimationFrame` dừng khi cửa sổ ẩn |
| Máy trở lại trực tuyến sau khi daemon bị giết | < 1 phút (SC-002) | bộ quản dịch vụ bật lại ngay; app bật lại sau 15 s khi không có dịch vụ |

**Rủi ro Chromium trên máy không có GPU** (máy ảo, RDP, driver bị chặn): Chromium đã bỏ đường tự rơi về SwiftShader,
nên WebGL có thể không tạo được. Đài quan sát và Landing **đã có** đường dự phòng khi không có WebGL
(`ObservatoryScene.tsx`, `GalaxyScene.tsx`), nên không phải làm thêm. Không bật `--enable-unsafe-swiftshader`.

**Wayland**: từ Electron 38, `--ozone-platform=auto` là mặc định. Tài liệu ghi cách ép X11
(`--ozone-platform=x11`) cho máy gặp lỗi.

**SSE**: giới hạn sáu kết nối mỗi origin của HTTP/1.1 áp cho app y như cho trình duyệt. Không có gì riêng cho
desktop.

---

## R15 — Không chạy gemini và codex ở môi trường này

Như R10 của đặc tả 003: mọi phép đo dùng `claude` (và `kimi` khi cần). Không chạy binary `gemini` hay `codex`, kể cả
để dò.
