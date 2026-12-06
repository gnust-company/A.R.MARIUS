# Quickstart: kiểm chứng ứng dụng desktop

**Đặc tả**: [spec.md](spec.md) · **Plan**: [plan.md](plan.md)

Các kịch bản dưới đây là bằng chứng *"xong"* của đặc tả này. Mỗi kịch bản chạy trên **service thật**: stack
`armarius-preview` trên máy dev (UI `:3000`, API qua nginx cùng origin), daemon thật, agent CLI thật (`claude`; không
chạy `gemini` hay `codex` ở đây). Build pass hay test đơn vị pass **không** thay được kịch bản nào.

## Chuẩn bị

- Stack chạy từ nhánh đang kiểm; kiểm bằng `curl -s http://localhost:3000/v1/meta`, phải có `"service": "armarius"`.
- Dựng app: trong `desktop/`, chạy lệnh đóng gói cho Linux x64. Ra một AppImage, một deb, một rpm trong
  `desktop/dist/`.
- **Cô lập khỏi máy thật**: mọi kịch bản chạy app với `ARMARIUS_DESKTOP_HOME=<thư mục tạm>`. Biến này đổi
  `<userData>` của app, và đổi tên dịch vụ hệ điều hành thành `armarius-desktop-daemon-test-<hash>` để không đụng
  dịch vụ thật. Daemon dev đang chạy ở `~/.armarius` không được dừng hay sửa trong lúc kiểm (SC-003 kiểm đúng điều
  này).
- Tài khoản: tài khoản demo của dự án (README). Không lặp lại mật khẩu ở báo cáo.

## Kịch bản

| # | Kịch bản | Làm | Kết quả phải thấy | Đặc tả |
| --- | --- | --- | --- | --- |
| D1 | Địa chỉ sai | Mở app, nhập lần lượt: một cổng không ai nghe, `https://example.com`, rồi địa chỉ đúng | Hai lần đầu: hai câu báo **khác nhau** (không tới được / không phải Armarius). Lần ba đi tiếp | FR-004, Edge Case 1 |
| D2 | Lần đầu trên Linux | Đăng nhập trong cửa sổ, bấm giờ từ lúc mở bộ cài | Giao diện giống bản web; màn Máy hiện máy **trực tuyến**, đánh dấu *app desktop*, có `claude_code`; dưới 5 phút; không gõ lệnh nào | US1, SC-001, FR-008 |
| D3 | Mở từ menu | Gỡ `~/.local/bin` khỏi PATH của phiên desktop, mở app từ menu ứng dụng | `claude_code` vẫn hiện trên màn Máy | FR-015, SC-006 |
| D4 | Chạy một lượt thật | Tạo agent trên runtime của máy này, giao một đầu việc nhỏ | Lượt chạy xong, có hiện vật, y như daemon cài bằng tay | US1 kịch bản 4 |
| D5 | Hai workspace | Tạo workspace thứ hai bằng cùng tài khoản khi app đang chạy (người tạo là Chủ workspace) | Không nối lại máy, trong 1 phút workspace mới có runtime của máy. Màn Máy của mỗi workspace không lộ workspace kia | FR-006a, FR-006b, FR-006d, SC-007 |
| D6 | Chủ máy và Chủ workspace mới đặt được | Gọi API tạo agent bằng JWT của một *Thành viên* khác lên id chỗ làm của máy này; rồi bằng JWT của Chủ workspace | Thành viên bị từ chối như chỗ đặt không dùng được, không lộ chủ máy; Chủ workspace làm được | FR-006c, SC-007 |
| D7 | Gỡ khỏi một workspace | Gỡ máy khỏi workspace thứ hai, giữ ở workspace đầu | Runtime ở workspace hai đóng, agent ở đó thành *chưa có chỗ làm*; workspace một vẫn chạy | FR-006e |
| D21 | Lời mời không mở máy | Tài khoản của app nhận lời mời vào workspace của một tài khoản thử khác, vai *Thành viên*; mở màn Máy ở đó; bấm thêm máy | Trước khi bấm: máy không có ở workspace ấy, có nút thêm kèm câu nói Chủ workspace ở đó sẽ đặt được agent lên máy. Sau khi bấm: trong 1 phút có runtime, không nối lại máy | FR-006, FR-006b, SC-007, SC-008 |
| D22 | Gỡ người không giết máy | Máy phục vụ workspace của mình và workspace ở D21; Chủ workspace kia gỡ tài khoản của app; rồi thử gỡ hẳn máy và chỉnh trần lượt chạy của máy ấy bằng JWT của một Chủ workspace không phải chủ máy | Máy rời workspace kia, **vẫn trực tuyến** ở workspace của mình, token không đổi. Gỡ hẳn và chỉnh trần bị từ chối `machine_owner_required`; *gỡ khỏi workspace này* thì được | FR-006b, FR-006f, SC-008 |
| D8 | Daemon bị giết | `kill -9` pid daemon của app, có app mở; rồi lặp lại khi app đã thoát | Cả hai lần máy trở lại trực tuyến dưới 1 phút | US2, FR-011, FR-013, SC-002 |
| D9 | Daemon hỏng liên tục | Làm hỏng file cấu hình daemon của app rồi giết daemon | App thử theo bậc thang rồi dừng, hiện lý do kèm log cuối | FR-013 |
| D10 | Thoát app | Đang có lượt chạy, thoát app với cài đặt mặc định; rồi bật *dừng daemon khi thoát* và thoát lại | Lần một: daemon chạy tiếp, lượt chạy xong. Lần hai: app báo số lượt đang chạy và hỏi trước | FR-012 |
| D11 | Khởi động lại máy | Khởi động lại máy dev, đăng nhập, **không** mở app | Máy trực tuyến | FR-011 |
| D12 | Đăng xuất, đổi tài khoản | Đăng xuất trong app; rồi đăng nhập bằng tài khoản khác | Lần một: daemon dừng, máy ngoại tuyến. Lần hai: máy cũ không nhận việc; máy mới thuộc tài khoản mới; không còn dấu vết tài khoản cũ trong app | FR-007 |
| D13 | Không đụng daemon tay | Trước và sau D2–D12, lấy checksum mọi file trong `~/.armarius` (trừ `daemon.log` và `state.json` mà daemon tay tự ghi) | Không file nào đổi; daemon tay trực tuyến suốt | US5, FR-010, SC-003 |
| D14 | Cập nhật không cắt ngang | Cài bản N, phát hành bản N+1 lên một kho phát hành thử, đang có lượt chạy | App tải, cài khi khởi động lại; lượt chạy xong; daemon chuyển sang N+1 chỉ sau khi rảnh | US4, FR-018, SC-004 |
| D15 | deb/rpm | Cài bằng deb, có bản mới | App báo có bản mới và chỉ cách cài đè, không tự cài | FR-019 |
| D16 | Gia hạn token | Đặt `token_expires_at` của máy trên server lùi về còn 10 ngày | Trong một nhịp, daemon gia hạn; `status -json` có hạn mới | FR-021 |
| D17 | Không có GPU | Chạy app với `--disable-gpu` | Đài quan sát hiện đường dự phòng không WebGL, không trắng màn | research R14 |
| D18 | Đóng cửa sổ | Đóng cửa sổ | Không còn tiến trình Electron nào; daemon vẫn chạy | research R14 |
| D19 | Token máy bị từ chối | Gỡ hẳn máy trên màn Máy rồi nối lại bằng cách đăng nhập lại trong app; lặp lại với token máy hết hạn (sửa hạn trên server) | App báo phải đăng nhập lại; sau khi đăng nhập, ca hết hạn được cấp lại cho **cùng** máy (không có máy mới trên màn Máy), ca gỡ hẳn thì thành một máy mới | FR-007a |
| D20 | Tài khoản mới trong app | Đăng ký một tài khoản mới ngay trong cửa sổ app, đi hết onboarding | Không màn nào hiện lệnh `armarius-daemon`; bước nối máy tự đi tiếp khi máy báo runtime | FR-005a, SC-001 |

## Windows (chặn phát hành bản Windows — FR-020)

| # | Kịch bản | Nơi chạy | Kết quả phải thấy |
| --- | --- | --- | --- |
| W0 | Daemon trên Windows trong CI | job `windows-latest` | dựng, `start`, tạo được symlink, đăng ký chỗ làm với server dựng trong job, `stop` có trật tự |
| W1 | Chưa bật Developer Mode | máy Windows thật | App báo việc phải làm, nút mở trang cài đặt; máy không nhận việc |
| W2 | D2, D4, D8, D10, D11, D14 lặp lại | máy Windows thật, có `claude` đã đăng nhập | như Linux. **Đây là FR-020.** |
| W3 | Defender cách ly binary | máy Windows thật, xoá tay binary daemon trong `<userData>\daemon\bin` | App báo đúng chuyện binary mất, chỉ cách khôi phục |

## Bằng chứng

Mỗi kịch bản để lại: ảnh chụp màn hình từ Playwright hoặc từ máy thật, đoạn `status -json`, và dòng log liên quan. Lưu
trong PR, không lưu trong repo.
