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
    connect: 'Kết nối',
    checking: 'Đang kiểm tra {{url}}…',
  },
  unreachable: {
    title: 'Không tới được server',
    lead: 'Ứng dụng không tới được {{url}}.',
    notArmarius: '{{url}} có trả lời, nhưng đó không phải server Armarius.',
    retry: 'Thử lại',
    changeServer: 'Đổi địa chỉ server',
  },
  settings: {
    title: 'Cài đặt ứng dụng desktop',
  },
}
