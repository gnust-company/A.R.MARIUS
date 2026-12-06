import type { Messages } from './en'

// Vietnamese strings for the app's local pages. Full diacritics are required.
export const vi: Messages = {
  app: {
    name: 'Armarius',
  },
  setup: {
    title: 'Kết nối tới server Armarius của bạn',
    lead: 'Nhập địa chỉ bạn vẫn mở Armarius trên trình duyệt.',
    serverLabel: 'Địa chỉ server',
    placeholder: 'https://armarius.vidu.vn',
    connect: 'Kết nối',
    checking: 'Đang kiểm tra {{url}}…',
    invalid: 'Đây không phải một địa chỉ web. Gõ như trên trình duyệt, ví dụ https://armarius.vidu.vn.',
    unreachable: 'Không có gì trả lời ở {{url}}. Xem lại địa chỉ, và xem server có đang chạy không.',
    notArmarius: '{{url}} có trả lời, nhưng đó không phải server Armarius. Xem lại địa chỉ.',
  },
  unreachable: {
    title: 'Không tới được server',
    lead: 'Ứng dụng không tới được {{url}}.',
    hint: 'Xem lại mạng, hoặc xem server có đang chạy không, rồi thử lại.',
    notArmarius: '{{url}} có trả lời, nhưng đó không phải server Armarius.',
    retry: 'Thử lại',
    changeServer: 'Đổi địa chỉ server',
  },
  settings: {
    title: 'Cài đặt ứng dụng desktop',
    serverHeading: 'Server Armarius',
    changeServer: 'Đổi địa chỉ server',
    machineHeading: 'Máy này',
    appVersion: 'Ứng dụng bản {{version}}',
    machineId: 'Mã máy {{id}}',
    runningRuns: 'Lượt đang chạy: {{count}}',
    lastBeat: 'Server nghe thấy lần cuối: {{time}}',
    never: 'chưa lần nào',
  },
  phase: {
    not_linked: 'Chưa nối máy. Đăng nhập ở cửa sổ chính là ứng dụng tự nối máy này.',
    starting: 'Đang bật daemon…',
    running: 'Đang chạy. Máy này nhận việc từ các workspace của bạn.',
    stopped: 'Daemon không chạy.',
    recovering: 'Daemon vừa dừng; ứng dụng đang bật lại.',
    recovery_paused: 'Daemon dừng liên tục, nên ứng dụng thôi bật lại.',
    signed_out: 'Server không còn nhận máy này. Đăng nhập lại ở cửa sổ chính.',
    needs_developer_mode: 'Windows cần bật Developer Mode thì máy này mới nhận việc được.',
    binary_missing: 'Daemon đi kèm ứng dụng bị mất. Cài lại ứng dụng.',
  },
}
