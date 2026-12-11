# App desktop

App desktop là cách ngắn nhất để có một máy chạy agent: cài app, nhập địa chỉ server, đăng nhập.
App mở đúng giao diện web của server bạn, tự nối máy này vào tài khoản của bạn và tự chạy daemon
cho máy, không phải mở terminal hay gõ lệnh nào.

Hiện có bản cho **Linux** (x64 và arm64). Bản cho Windows chưa phát hành.

---

## Cài trên Linux

Tải ở trang [Releases](https://github.com/gnust-company/A.R.MARIUS/releases) của dự án. Có ba dạng,
chọn một:

| Dạng | Cài thế nào | Tự cập nhật |
| --- | --- | :---: |
| **AppImage** | Tải về, `chmod +x armarius-desktop-*.AppImage`, rồi mở | ✓ |
| **deb** (Ubuntu, Debian) | `sudo apt install ./armarius-desktop-*-linux-amd64.deb` | — |
| **rpm** (Fedora, RHEL) | `sudo dnf install ./armarius-desktop-*-linux-x86_64.rpm` | — |

Cài bằng deb hay rpm thì app có trong menu ứng dụng với tên **Armarius**.

> **AppImage báo thiếu FUSE.** Ubuntu từ 22.04 không cài sẵn `libfuse2`. Cài nó
> (`sudo apt install libfuse2t64` trên Ubuntu 24.04), hoặc mở AppImage với
> `APPIMAGE_EXTRACT_AND_RUN=1` (chậm hơn vài giây mỗi lần mở, vì app được giải nén ra trước).

---

## Lần đầu mở app

App hỏi **địa chỉ server**: đúng địa chỉ bạn vẫn mở Armarius trên trình duyệt, ví dụ
`http://10.0.0.5:3000`. App kiểm địa chỉ ấy trước khi đi tiếp và nói rõ nếu có gì sai:

- *Không có gì trả lời ở …*: sai địa chỉ, sai cổng, hoặc server đang tắt;
- *… có trả lời, nhưng đó không phải server Armarius*: địa chỉ ấy là một trang khác.

Đổi địa chỉ về sau ở **cài đặt của app** (xem dưới).

Rồi bạn **đăng nhập** ngay trong cửa sổ, như trên trình duyệt. Đăng nhập xong là app tự nối máy này.
Màn **Máy** hiện máy của bạn *trực tuyến*, kèm dấu **Ứng dụng desktop** và các agent CLI có trên máy.
Không có trang phê duyệt, không có mã để chép.

Đăng ký tài khoản mới ngay trong app thì bước *nối máy* của phần **Bốn bước đầu** hiện tiến độ app
đang nối máy (nối máy → daemon chạy → máy báo runtime) thay cho các lệnh, và tự đi tiếp khi xong.

---

## Máy của app phục vụ những không gian làm việc nào

Máy được nối **cho bạn**, không cho một không gian làm việc. Nó tự phục vụ:

- mọi không gian làm việc bạn là **Chủ workspace**, lúc app nối máy;
- mọi không gian làm việc bạn **tạo mới** về sau.

Không gian làm việc bạn được **mời vào** thì máy không tự vào. Ở màn **Máy** của nơi ấy, bấm
**Thêm máy này vào workspace**. Chủ workspace ở đó sẽ đặt được agent lên máy bạn, và agent ấy chạy
bằng tài khoản agent CLI của bạn trên máy này. Gỡ máy khỏi một nơi, hay gỡ hẳn, xem
[Máy và daemon](machines-and-daemon.md#một-máy-nhiều-không-gian-làm-việc).

---

## Daemon của app

App mang theo daemon đúng phiên bản của nó và chạy daemon ấy trong thư mục riêng của app
(`~/.config/Armarius/daemon/`). Nó **không đọc, không sửa, không dừng** daemon bạn tự cài trong
`~/.armarius`. Hai cái chạy cạnh nhau được.

- **Đóng cửa sổ là thoát app, daemon vẫn chạy.** Lượt agent đang chạy không bị cắt ngang.
- **Chạy cùng hệ điều hành.** App cài daemon thành một dịch vụ systemd của người dùng
  (`armarius-desktop-daemon`). Dịch vụ bật daemon khi bạn đăng nhập vào máy, kể cả khi không mở app,
  và bật lại khi daemon chết. Tắt được ở cài đặt của app. Máy không có systemd thì app dùng tệp
  autostart: daemon tự bật khi bạn đăng nhập, và app bật lại nó khi app đang mở.
- **Daemon chết liên tục.** Khi không có dịch vụ giữ daemon, app bật lại sau 15 giây, 30 giây,
  2 phút, rồi 10 phút. Quá 5 lần trong 30 phút thì app thôi, và trang cài đặt hiện lý do kèm những
  dòng log cuối.
- **Agent CLI.** Daemon tìm các agent CLI mà terminal của bạn thấy, kể cả khi app được mở từ menu.
  Cài thêm một CLI khi app đang chạy thì bấm **Bật lại daemon** ở cài đặt của app để daemon thấy nó.

---

## Cài đặt của app

Mở từ mục **Ứng dụng desktop** trong trang tài khoản. Ở đó có:

- trạng thái daemon: đang chạy hay không, phiên bản, số lượt đang chạy, lần cuối server nghe thấy
  máy, ngày token của máy hết hạn;
- nút **Bật lại daemon**, luôn có;
- ba tuỳ chọn: *chạy daemon khi tôi đăng nhập vào máy*, *dừng daemon khi thoát ứng dụng*, *tự cập
  nhật ứng dụng*;
- mục **Cập nhật**: kiểm bản mới, cài bản đã tải;
- đổi địa chỉ server;
- 200 dòng log cuối của daemon, và nút mở thư mục log.

**Dừng daemon khi thoát ứng dụng** mặc định tắt. Bật nó lên thì thoát app sẽ dừng daemon. Nếu
daemon đang chạy dở lượt nào, app hỏi trước và nói số lượt; đồng ý thì daemon chạy nốt các lượt ấy
rồi mới dừng.

---

## Cập nhật

App tự kiểm bản mới 10 giây sau khi mở và mỗi 6 giờ (tắt được).

- **AppImage** tải bản mới ở nền, rồi hỏi *khởi động lại để cài*; bấm *để sau* thì bản mới được cài
  lúc bạn thoát app.
- **deb, rpm** chỉ báo có bản mới, kèm nút mở trang tải: cài gói mới theo cùng cách bạn đã cài.

Cập nhật app **không dừng daemon**. App bản mới đặt daemon bản mới vào chỗ của nó; daemon đang chạy
chuyển sang bản mới khi không còn lượt nào đang chạy, nên không lượt nào bị cắt ngang.

---

## Đăng xuất, đổi tài khoản

- **Đăng xuất** trong app: daemon dừng, giấy tờ của máy và dữ liệu của bạn trong app bị xoá, máy
  ngoại tuyến. Đăng nhập lại cùng tài khoản thì máy cũ được nối lại, không thành máy mới.
- **Người khác đăng nhập** vào app trên cùng máy: họ có máy của riêng họ, không thấy gì của người
  trước.
- **Phiên web hết hạn** không dừng daemon: daemon cầm token máy riêng.
- **App báo *server không còn nhận máy này***: token của máy hết hạn hoặc máy bị gỡ hẳn. Đăng nhập
  lại trong app là xong; token hết hạn thì cùng máy được cấp lại token.

---

## Khi có trục trặc

| Thấy gì | Làm gì |
| --- | --- |
| Cửa sổ trắng hoặc nháy trên Wayland | Mở app với `--ozone-platform=x11` |
| Đài quan sát báo *cần WebGL* | Máy không có GPU dùng được (máy ảo, RDP). Mọi màn khác vẫn dùng bình thường |
| Runtime báo *không ai đăng nhập vào agent CLI* | Mở terminal, chạy CLI ấy và đăng nhập lại; runtime tự mở lại sau vài phút |
| App báo *daemon đi kèm ứng dụng bị mất* | Thoát app rồi mở lại: lúc mở, app chép daemon ra chỗ của nó. Vẫn mất (phần mềm diệt virus xoá lại) thì cài lại app |
| Daemon dừng liên tục | Đọc lý do và log cuối ở cài đặt của app, sửa rồi bấm **Bật lại daemon** |

---

## Đọc thêm

- [Máy và daemon](machines-and-daemon.md) — máy, runtime, ai dùng được máy nào, gỡ máy
- [Quickstart](quickstart.md) — dựng Armarius lên và giao đầu việc đầu tiên
- [`desktop/`](../desktop/) — mã của app, cách dựng và cách kiểm
