# Máy và daemon

Trang này trả lời đúng ba câu: **daemon là gì**, **cài nó thế nào**, và **runtime báo không
nhận việc được thì làm gì**.

---

## daemon là gì

Armarius không nuôi agent. Agent của bạn là những **agent CLI** bạn đã cài trên máy mình —
`claude`, `codex`, `gemini`, `kimi` — đang đăng nhập bằng tài khoản của bạn. Nhưng Armarius chạy ở
một nơi khác và không thể với tay vào máy bạn được.

**daemon là cái bắc cầu.** Một chương trình nhỏ chạy nền trên máy bạn, tự đi hỏi Armarius có
việc gì, rồi bật agent CLI lên ngay tại chỗ.

```mermaid
flowchart LR
    S["Armarius"]
    D["daemon"]
    C["agent CLI"]
    W["Thư mục làm việc"]
    D -->|"1. có việc gì cho tôi không?"| S
    S -->|"2. đây, một lượt chạy"| D
    D -->|"3. dựng"| W
    D -->|"4. bật lên trong thư mục ấy"| C
    C -->|"5. diễn biến"| D
    D -->|"6. báo về"| S
```

Chiều của mũi tên số 1 là cả thiết kế: **daemon là bên gọi đi**, nên máy bạn không cần mở
cổng nào, không cần IP tĩnh, không cần chọc lỗ firewall. Laptop gập lại thì việc nằm chờ, mở
ra thì nó tự đi lấy.

Một máy chạy daemon **không** cần chạy suốt. Việc giao lúc máy tắt sẽ nằm chờ.

---

## Cài daemon

**Linux / macOS** — một dòng:

```sh
curl -fsSL https://raw.githubusercontent.com/gnust-company/A.R.MARIUS/main/scripts/install.sh | bash
```

Nó dò hệ điều hành và kiến trúc, tải đúng archive, **kiểm chữ ký** trước khi cài, đặt cả hai
chương trình vào `$HOME/.local/bin` — thư mục của chính bạn, **không cần `sudo`**, kèm dòng `PATH`
viết hộ khi cần — rồi in ra việc kế tiếp. Chạy lại là nâng cấp; đang mới nhất thì nó nói vậy rồi dừng.

Cài vào thư mục của bạn là để daemon **tự cập nhật được**: nó chạy bằng tài khoản của bạn và tự thay
file của chính nó (xem *Tự cập nhật* bên dưới). Máy từng cài bằng bản cũ của lệnh cài — vào
`/usr/local/bin`, bằng `sudo` — thì chạy lại lệnh cài **một lần**: nó cài vào thư mục của bạn, gỡ bản
cũ khỏi `PATH` (hỏi mật khẩu `sudo` cho việc gỡ ấy), và khởi động lại daemon đang chạy từ chỗ mới.

Bốn biến môi trường nếu bạn cần: `ARMARIUS_BIN_DIR` (cài vào đâu — chọn một chỗ chỉ root ghi được
thì daemon không tự cập nhật được ở đó), `ARMARIUS_VERSION` (một bản cụ thể thay vì bản mới nhất),
`ARMARIUS_RELEASES` (lấy bản phát hành từ một bản sao nội bộ), `ARMARIUS_NO_PATH_EDIT` (in dòng `PATH`
ra thay vì tự ghi vào cấu hình
shell). Xem hết bằng `--help`.

**Windows** — chưa có installer. Tải `.zip` ở
[trang phát hành](https://github.com/gnust-company/A.R.MARIUS/releases/latest), đặt cả hai file
`.exe` vào một thư mục có trong `PATH`, ví dụ `%LOCALAPPDATA%\Programs\Armarius`. Rồi đọc mục
Developer Mode bên dưới — **bắt buộc**.

### Hai file, và vì sao chúng phải đi cùng nhau

| File | Là gì |
| --- | --- |
| `armarius-daemon` | chương trình bạn chạy |
| `armarius` | lệnh nhỏ agent dùng để gọi ngược về Armarius trong lúc làm việc |

daemon tìm `armarius` **ở ngay cạnh chính nó** và **từ chối khởi động** nếu không thấy. Một agent
được đưa đề bài có nhắc tới một lệnh không tồn tại sẽ trượt ở mọi lần gọi, và không bên nào báo
được vì sao — nên thà không chạy.

Vì thế installer coi hai cái là **một khối**: đặt được cái đầu mà không đặt được cái sau thì nó gỡ
cái đầu ra, để bạn không còn lại một daemon chỉ chịu nói ra là nó vô dụng vào lúc bạn cần nó nhất.

### Cài bằng tay

Installer là tiện lợi, không phải điều kiện. Tải archive rồi:

```sh
tar -xzf armarius-daemon_<phiên-bản>_<os>_<arch>.tar.gz
install -m 0755 armarius-daemon armarius ~/.local/bin/
armarius-daemon version
```

### macOS: lần đầu chạy một file tải về chưa ký

Gatekeeper chặn. Vào **System Settings → Privacy & Security** cho phép, hoặc tự xoá cờ cách ly:

```sh
xattr -d com.apple.quarantine ~/.local/bin/armarius-daemon ~/.local/bin/armarius
```

### Windows: phải bật Developer Mode

**Settings → System → For developers → Developer Mode.**

Đây không phải tuỳ chọn. Mỗi lượt chạy được dựng một thư mục home riêng, và những phần phải sống
lâu hơn lượt chạy — nhất là trạng thái phiên của agent — được **nối** ra ngoài chứ không **copy**.
Copy thì mọi thứ lượt chạy ghi ra sẽ bị bỏ đi cùng cái home, agent mất sạch ký ức về đầu việc mà
không ai báo. Không bật thì mọi runtime trên máy báo *không tạo được liên kết tượng trưng*.

## Nối máy vào không gian làm việc

```sh
armarius-daemon login -server <địa-chỉ-bạn-mở-Armarius>
```

> **Đúng cái địa chỉ bạn gõ vào browser.** Ví dụ `http://10.0.0.5:3000`, hay tên miền nội bộ của
> công ty bạn. Trang web phục vụ luôn API bên dưới cùng một origin, nên một địa chỉ là đủ cho cả
> hai việc. Trang phê duyệt daemon mở ra cũng nằm ở chính địa chỉ ấy — server đọc nó từ chính yêu
> cầu daemon vừa gọi, nên nó luôn là địa chỉ bạn tới được.

Nó **tự mở trang phê duyệt** ra, với mã đã nằm sẵn trên địa chỉ. Trên trang ấy bạn thấy máy nào
đang hỏi rồi bấm **Đồng ý**. Không phải chép mã sang đâu cả, và cũng không phải chọn không gian
làm việc: máy được nối **cho bạn**, và tự phục vụ mọi không gian làm việc bạn là **Chủ workspace**.
Không gian làm việc bạn chỉ là thành viên thì bạn tự thêm máy vào ở màn **Máy** của nơi ấy (xem
[Một máy, nhiều không gian làm việc](#một-máy-nhiều-không-gian-làm-việc)).

> Dùng **app desktop** thì không có bước này: đăng nhập trong app là app tự nối máy, không mở
> trang phê duyệt nào ([App desktop](desktop-app.md)).

> ⚠️ **Agent chạy trên máy này được làm mọi việc nó xin làm — chạy lệnh, sửa tệp — không ai duyệt
> từng bước.**

Mã sống **10 phút** và dùng được **một lần**. Hết hạn hoặc đã dùng thì chạy lại `login` để lấy
mã mới.

### Vì sao vẫn phải bấm đồng ý

Vì cái mở ra là một *đường liên kết*, và đường liên kết là thứ người khác gửi cho bạn được. Mã đi
trong địa chỉ chỉ tiết kiệm cho bạn việc gõ; thứ chặn một daemon lạ vào không gian làm việc của
bạn là **một người nhìn tên máy và không nhận ra nó**. Nên trang ấy hiện hostname, hệ điều hành và
phiên bản daemon — máy tự khai, không phải giấy tờ đã kiểm — và nói thẳng ra là mã này đến từ
đường liên kết chứ không phải bạn tự gõ.

### Địa chỉ ấy được kiểm trước khi mở

Địa chỉ phê duyệt là **câu trả lời của server**, tức là dữ liệu vào, không phải hằng số. Và thứ
mở trang trên một desktop làm được nhiều hơn là hiện một trang web: một địa chỉ `file:` đọc đĩa
của bạn, còn trên Windows thì thứ mở trang được đưa đường dẫn tới một chương trình sẽ **chạy**
chương trình ấy. Nên daemon từ chối mở, và từ chối luôn cả việc *in ra*, bất cứ địa chỉ nào
không phải một trang `http`/`https` có tên máy chủ hẳn hoi.

Nó **không** đòi địa chỉ ấy cùng máy chủ với `-server`: `-server` là API còn đây là trang web,
hai cổng khác nhau và thường là hai tên máy chủ khác nhau.

### Máy không mở được trang nào

Server nối qua SSH, container, máy không màn hình: daemon không thử mở gì cả (trên Linux nó xem
`DISPLAY`/`WAYLAND_DISPLAY`, rỗng cả hai thì thôi). Nó in địa chỉ **kèm mã** ra, bạn mở ở máy nào
cũng được — kể cả điện thoại.

Muốn thế kể cả khi máy có desktop:

```sh
armarius-daemon login -no-browser -server <địa-chỉ-API-của-Armarius>
```

Hoặc đặt `ARMARIUS_NO_BROWSER=1` — dùng cho script, cho CI, cho ảnh máy dựng sẵn.

Token của máy được ghi vào `~/.armarius/daemon.json` (`%USERPROFILE%\.armarius\daemon.json`
trên Windows) và **không bao giờ ra khỏi đó**. Agent không bao giờ cầm token này — thứ chúng
cầm là token đúc cho một lượt chạy.

### Chạy `login` trên một máy đã nối

Mỗi máy được nối cho **đúng một** tài khoản. Chạy `login` lần nữa — để chuyển máy sang tài khoản
khác, hay sang server khác — là **thay** kết nối cũ. Nên trước khi làm gì, `login` nói máy đang nối
với đâu, nói điều gì sẽ xảy ra, rồi hỏi:

```
This machine is already linked:
  Server:     https://armarius.example.com
  Machine:    … (tên-máy)
Logging in again replaces that link in ~/.armarius/daemon.json. …
Replace the current link? [y/N]
```

- Mặc định là **không**: Enter, hay gõ bất cứ gì khác `y`, thì không đổi gì cả.
- Máy cũ **vẫn nằm** trong các không gian làm việc cũ cho tới khi bạn gỡ nó ở màn **Máy**; agent
  đặt trên nó sẽ offline khi daemon chạy với kết nối mới.
- **Daemon đang chạy vẫn dùng kết nối cũ** cho tới khi được khởi động lại. Nối xong thì chạy
  `armarius-daemon stop` rồi `armarius-daemon start`. Trong lúc chưa khởi động lại, `status` nói rõ
  daemon đang chạy với máy nào và file cấu hình đã trỏ sang máy nào.
- Script không có ai để hỏi: `login` từ chối và không đổi gì. Muốn thay mà không hỏi thì thêm
  `-yes`.

Rồi bật daemon:

```sh
armarius-daemon start
```

**Đây là bước khai runtime, và nó không nằm trong `login`.** `login` chỉ nối máy; `start` mới dò
agent CLI trên máy và khai chúng lên. Nối mà chưa chạy `start` thì màn Máy hiện máy của bạn kèm
câu *daemon chưa chạy lần nào* và không có runtime nào — đúng sự thật, và không tạo được agent nào.

`start` **chạy nền**: nó bật daemon, đợi daemon khai xong runtime, in ra số tiến trình và chỗ để
log, rồi trả terminal lại cho bạn. Đóng terminal không làm daemon dừng. Daemon hỏng ngay lúc khởi
động (token hết hạn, không tới được server…) thì `start` báo hỏng kèm những dòng log của lần ấy.

```sh
armarius-daemon stop                 # dừng — đợi các lượt đang chạy xong trước
armarius-daemon status               # đang làm gì, log ở đâu, chỗ làm ở từng không gian làm việc
armarius-daemon status -json         # như trên, cho script (in ra cả khi daemon không chạy)
tail -f ~/.armarius/daemon.log       # daemon đang nói gì
armarius-daemon start -foreground    # chạy ngay trong terminal này, Ctrl-C để dừng
```

**Token của máy tự gia hạn.** Daemon hỏi server lúc khởi động và mỗi 6 giờ; server quyết lúc nào
cấp hạn mới, nên máy không tự rơi ra sau 90 ngày. Gia hạn hỏng thì `status` nói lý do, và token cũ
vẫn dùng tới khi hết hạn.

**Nối bằng script.** Có sẵn token máy (ví dụ app desktop vừa xin từ server) thì đưa qua stdin, không
mở trình duyệt, không hỏi gì; token không bao giờ nằm trên dòng lệnh, nên không hiện trong `ps`:

```sh
printf '%s' "$TOKEN" | armarius-daemon login -token-stdin -server <địa-chỉ> -machine <mã-máy> -config <tệp>
```

### Tự bật lại khi máy khởi động lại

> Dùng **app desktop** thì app tự cài dịch vụ này cho daemon của nó (tên
> `armarius-desktop-daemon`, không đụng một dịch vụ `armarius-daemon` bạn tự cài), tắt được trong
> cài đặt của app. Phần dưới đây là cho daemon cài bằng tay.

Chạy nền không có nghĩa là tự bật lại sau khi máy khởi động lại — việc đó là của bộ quản dịch vụ
của hệ điều hành. Trên Linux, cài daemon thành dịch vụ **của chính bạn**, không phải của `root`:
agent CLI trên máy đăng nhập bằng tài khoản của bạn và đọc cấu hình trong thư mục nhà của bạn.

```ini
# ~/.config/systemd/user/armarius-daemon.service
[Unit]
Description=Armarius daemon
After=network-online.target

[Service]
# Đường dẫn theo `command -v armarius-daemon` trên máy bạn.
ExecStart=%h/.local/bin/armarius-daemon start -foreground
# systemd không đọc PATH của shell: dán vào đây kết quả `echo $PATH`, không thì daemon không
# thấy các agent CLI cài trong thư mục nhà (~/.local/bin, nvm…).
Environment=PATH=/home/ban/.local/bin:/usr/local/bin:/usr/bin:/bin
Restart=on-failure
# Phải dài hơn drain_patience (mặc định 60s): quá giới hạn này systemd giết daemon giữa lúc nó
# đang đợi các lượt chạy xong.
TimeoutStopSec=120

[Install]
WantedBy=default.target
```

```sh
systemctl --user daemon-reload
systemctl --user enable --now armarius-daemon
loginctl enable-linger "$USER"   # chạy cả khi bạn chưa đăng nhập vào máy
```

Dưới systemd **phải có `-foreground`**: `start` chạy nền là tiến trình systemd theo dõi thoát ngay,
và systemd dọn luôn tiến trình con của nó. Dừng thì dùng `systemctl --user stop armarius-daemon`.

### Tự cập nhật

Daemon tự giữ mình ở bản mới nhất, theo hai đường:

- **Cứ 6 tiếng** nó hỏi bản phát hành mới nhất. Có bản mới thì tải về, kiểm checksum như lệnh cài,
  thay cả `armarius-daemon` lẫn `armarius`, rồi tự khởi động lại vào bản mới.
- **Cứ 10 phút** nó xem file `armarius-daemon` trên đĩa. Bạn vừa chạy lại lệnh cài — hay thay file
  bằng tay — thì nó tự khởi động lại vào bản ấy, không cần `stop` rồi `start`.

Nó chỉ khởi động lại lúc **không có lượt chạy nào**; đang bận thì đợi nhịp sau, không cắt ngang gì.

**Không tự cập nhật được thì màn Máy nói ra**, ngay trên thẻ của máy ấy, kèm việc cần làm:

- *thư mục chứa daemon không ghi được* — thường do cài bằng `sudo` vào `/usr/local/bin`. Chạy lại lệnh
  cài một lần như nói ở trên.
- *không tới được trang phát hành* — mạng hoặc DNS của máy không cho daemon tới GitHub. Nó tự thử lại.
- *tải được mà cài không xong* — chi tiết trong `~/.armarius/daemon.log`. Nó tự thử lại.

Lần thử sau thành công thì dòng cảnh báo tự biến mất.

Tắt trong `~/.armarius/daemon.json`, cạnh những gì `login` đã ghi:

```json
{ "auto_update": false, "auto_reload": false }
```

Lấy bản phát hành từ một bản sao nội bộ thay vì GitHub: `"auto_update_releases": "https://…/releases"`
— một trang có cùng hình dạng (`<địa chỉ>/latest`, `<địa chỉ>/download/<tag>/<file>`).

Tắt `auto_update` khi server Armarius của bạn chưa lên bản mới mà bạn không muốn daemon đi trước nó.

---

## Runtime là gì, và vì sao nó chứ không phải cái máy

Một **runtime** là một cặp (agent CLI có trên máy đó × không gian làm việc). Máy bạn có cả
`claude`, `codex` và `gemini` thì màn hình **Máy** sẽ hiện một cái máy với **ba** runtime; cài thêm
`kimi` thì thành bốn.

Nhận việc là **runtime**, không phải cái máy. Nên `claude` cạn hạn mức không kéo theo `codex`
trên cùng máy ấy — hai runtime khác nhau, hai tài khoản khác nhau.

Mỗi **máy** có một **trần số lượt chạy đồng thời**, đếm chung cho mọi không gian làm việc máy
phục vụ: một máy phục vụ ba nơi không chạy gấp ba. Chủ máy đổi được ngay trên màn hình Máy. Trần mới
có hiệu lực **từ lần máy xin việc kế tiếp**: hạ trần là ngừng đưa thêm, không phải thu về thứ
đã ra khỏi tay.

---

## Máy thuộc về ai

Người bấm **Đồng ý** trên trang phê duyệt là **chủ máy**. Runtime của máy thuộc về người ấy: agent đặt
lên đó chạy bằng máy của họ và tài khoản agent CLI họ đang đăng nhập.

Vì thế một workspace có nhiều người ([Thành viên](members.md)) thì không phải ai cũng dùng được mọi
runtime:

| Việc | Chủ máy | Chủ workspace | Người khác |
| --- | :---: | :---: | :---: |
| Thấy máy trên màn **Máy** | ✓ | ✓ | ✓ |
| Tạo agent, hay đặt agent, lên runtime của máy | ✓ | ✓ | — |
| Gỡ máy **khỏi không gian làm việc này** | ✓ | ✓ | — |
| Gỡ hẳn máy, đổi trần lượt chạy | ✓ | — | — |
| Thêm máy vào một không gian làm việc mình là thành viên | ✓ | — | — |

Màn **Máy** ghi chủ của từng máy (*Máy của bạn*, *Máy của …*). Ô chọn runtime khi tạo agent chỉ liệt
kê runtime bạn dùng được. Chủ workspace chọn runtime trên máy của người khác thì ô chọn ghi rõ agent sẽ
chạy bằng máy và tài khoản CLI của người ấy. Agent ấy vẫn hiện trong danh sách agent trên máy, để chủ
máy biết máy mình đang chạy agent của ai.

Runtime **không chia sẻ** được cho thành viên khác. Muốn một đồng nghiệp chạy agent của họ thì họ nối
máy của chính họ.

Chủ máy rời workspace, hay bị gỡ, thì máy của họ rời **workspace ấy**, như khi gỡ máy khỏi một
workspace ở màn Máy: agent của người khác đặt trên máy ở đó thành *chưa có chỗ làm*. Máy **không** bị
gỡ hẳn: nó giữ token và vẫn phục vụ các workspace khác của chủ máy.

---

## Một máy, nhiều không gian làm việc

Một máy thuộc về một người và phục vụ được nhiều không gian làm việc. Ở mỗi nơi, mỗi agent CLI trên
máy là **một runtime riêng của nơi ấy**, nên màn Máy của nơi này không cho biết máy còn phục vụ nơi
nào khác.

Máy **tự vào** một không gian làm việc đúng hai lúc:

- **lúc nối máy**: mọi nơi người nối là Chủ workspace;
- **lúc chủ máy tạo không gian làm việc mới**: máy có runtime ở đó ngay, không phải nối lại.

Ngoài hai lúc ấy, kể cả khi bạn nhận lời mời vào một nơi khác, máy **không** tự vào. Ở màn **Máy**
của nơi ấy, mục *Máy của bạn chưa phục vụ workspace này* có nút **Thêm máy này vào workspace**. Bấm
thì máy có runtime ở đó trong vòng một phút, không phải nối lại. Hãy biết trước điều này: Chủ
workspace ở đó sẽ đặt được agent lên máy bạn, và agent ấy chạy bằng tài khoản agent CLI của bạn
trên máy đó.

**Gỡ máy** có hai kiểu, màn Máy hỏi bạn chọn kiểu nào:

| | Gỡ khỏi workspace này | Gỡ hẳn máy |
| --- | --- | --- |
| Ai làm được | Chủ máy, Chủ workspace | Chỉ chủ máy |
| Ở workspace này | Runtime đóng, agent đặt trên đó thành *chưa có chỗ làm* | Như bên trái |
| Ở workspace khác | Không đổi gì | Máy rời mọi nơi |
| Token của máy | Giữ nguyên | Ngừng dùng được; daemon phải nối lại |

Máy do **app desktop** nối có dấu *Ứng dụng desktop* trên màn Máy, để phân biệt với máy cài daemon
bằng tay.

---

## Runtime báo *Không nhận việc được*

Trên màn hình luôn có câu nói vì sao. Bảng đầy đủ:

| Lý do | Nghĩa là | Làm gì |
| --- | --- | --- |
| **Agent CLI này đã bị gỡ khỏi máy** | daemon không còn tìm thấy binary ấy | Cài lại CLI. Runtime sống lại, agent vẫn nguyên chỗ cũ |
| **Daemon trên máy này đã tắt** | daemon chào tạm biệt rồi thoát | `armarius-daemon start`. Không có gì bị gỡ |
| **Máy đã ngừng báo nhịp** | máy tắt, ngủ, hoặc mất mạng | Bật máy lên và chạy lại daemon |
| **Đã cạn hạn mức của nhà cung cấp** | tài khoản của CLI ấy hết lượt | Nạp thêm hoặc đăng nhập tài khoản khác. Mọi agent ở runtime này sống lại cùng lúc |
| **Không tạo được liên kết tượng trưng** | thường là Windows chưa bật Developer Mode | Bật Developer Mode rồi chạy lại daemon |
| **Chưa nhận việc được** (không rõ lý do) | daemon báo về một tình trạng chưa có tên | Xem `armarius-daemon status` trên máy ấy |

Một runtime đóng thì **mọi agent ngồi ở đó** chuyển sang *mất liên lạc* cùng lúc, và Trưởng dự
án của chúng được báo. Không có đầu việc nào biến mất — chúng nằm chờ.

---

## Đọc thêm

- [App desktop](desktop-app.md) — cài app là có một máy chạy agent, không mở terminal
- [`daemon/README.md`](../daemon/README.md) — bảng đầy đủ mọi thiết lập, chạy như dịch vụ hệ
  thống, nâng cấp không cắt ngang lượt chạy đang chạy
- [Agent](agents.md) — vì sao một agent *đang nối* hay *mất liên lạc*
- [Thành viên](members.md) — vai, chủ agent, chủ máy
- [A.R.MARIUS chạy như thế nào](how-armarius-works.md) — đường đi của một lượt chạy
