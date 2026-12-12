# Contract: cầu nối giữa giao diện web và app desktop

**Đặc tả**: [../spec.md](../spec.md) · **Research**: R2, R3, R10

Giao diện web chạy trong cửa sổ app y như trên trình duyệt. Thứ duy nhất khác là preload của app đặt một đối tượng
`window.armariusDesktop`. Trên trình duyệt đối tượng ấy không tồn tại, và mọi code dùng nó phải là không-làm-gì.

Preload chỉ đặt đối tượng này khi trang đang ở **đúng origin server đã lưu** (research R3). Không có kênh IPC nào
khác cho trang web.

## Hình dạng

```ts
interface ArmariusDesktop {
  /** Phiên bản của cầu nối. Tăng khi đổi hình dạng không tương thích. Hôm nay: 1. */
  readonly bridgeVersion: number;
  /** Phiên bản app, để màn Máy hiện được "app 0.3.0". */
  readonly appVersion: string;

  /** Người dùng vừa đăng nhập, hoặc vừa có access token mới. App dùng token đúng một lần để nối máy
   *  (POST /v1/machines/self-link) khi chưa nối hoặc khi người dùng đổi; không lưu token. */
  signedIn(session: { userId: string; accessToken: string }): Promise<void>;
  /** Người dùng đăng xuất. App dừng daemon và xoá giấy tờ của máy (FR-007). */
  signedOut(): Promise<void>;
  /** Ngôn ngữ giao diện đổi, để trang cục bộ của app nói cùng thứ tiếng (R10). */
  setLanguage(lang: 'vi' | 'en'): void;

  /** Mở trang cài đặt của app (trạng thái daemon, log, lựa chọn, cập nhật, đổi server). */
  openSettings(): void;

  /** Trạng thái daemon do main process đẩy sang. Trả về hàm huỷ đăng ký. Không hỏi vòng (Hiến pháp IV). */
  onDaemonState(listener: (state: DaemonState) => void): () => void;

  /** Thêm sau khi bản 1 đã phát hành (T058), nên có thể vắng: giao diện kiểm có hàm rồi mới gọi.
   *  Danh sách workspace người đang đăng nhập thấy, chỉ `id` và `name`, để trang cài đặt gọi tên các
   *  workspace máy này phục vụ (FR-014). App chỉ giữ trong bộ nhớ, xoá khi `signedOut` (FR-007). */
  knownWorkspaces?(list: { id: string; name: string }[]): void;
}

interface DaemonState {
  phase: 'not_linked' | 'starting' | 'running' | 'stopped' | 'recovering' | 'recovery_paused'
       | 'signed_out' | 'needs_developer_mode' | 'binary_missing';
  machineId: string | null;
  runningRuns: number;
  lastBeatOkAt: string | null;
  lastError: string | null;   // mã, không phải câu (Hiến pháp VII đối với chữ hiện lên màn)
}
```

## Luật

- **Giao diện web không bao giờ phải có app mới chạy được.** Mọi chỗ gọi đi qua `frontend/src/lib/desktop.ts`, trả về
  sớm khi `window.armariusDesktop` không có, hoặc khi `bridgeVersion` lớn hơn bản frontend biết.
- **Lệch phiên bản**: server nâng cấp trước app → giao diện mới gặp cầu nối cũ; app nâng cấp trước server → giao diện
  cũ gặp cầu nối mới. Hàm chỉ được **thêm**; đổi nghĩa một hàm thì tăng `bridgeVersion`.
- `signedIn` được gọi sau đăng nhập và sau mỗi lần làm mới token. App bỏ qua khi máy đã nối đúng người ấy, nên gọi
  nhiều lần là vô hại.
- `lastError` và `phase` là mã. Câu hiện lên do giao diện tự dựng qua i18n.
- `signed_out` nghĩa là **server từ chối token của daemon** (FR-007a), không phải phiên web hết hạn. Lần `signedIn` kế tiếp làm app cấp lại token cho chính máy ấy.
- Main process kiểm người gửi của mọi lời gọi: đúng cửa sổ chính, đúng origin server. Sai thì bỏ qua, không trả lỗi
  có nội dung.
