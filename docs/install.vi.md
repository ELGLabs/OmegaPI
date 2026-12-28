# Cài Debian cho Onion Omega2+ và Omega2S+

**Bo đã chạy Debian ổn định?** Giữ thẻ đang dùng và [cập nhật riêng giao diện](console.md#update-a-persistent-card). Chỉ làm các bước dưới nếu bạn muốn cài lên thẻ dự phòng.

## Nếu bo đã có Debian

Muốn cập nhật riêng web và các lệnh trên bo đang lưu dữ liệu vào thẻ, hãy giữ nguyên thẻ và U-Boot. Chuẩn bị ít nhất 48 MiB trống trên bo.

1. [Tải bộ công cụ](https://github.com/ELGLabs/OmegaPI/archive/refs/heads/main.zip) và giải nén. Đặt hai tệp `OmegaPI-console.tar.xz` và `SHA256SUMS` cùng bản dựng đáng tin cậy vào cạnh **Update OmegaPI.command**. Bản công khai v0.6.0 dành cho thẻ cũ hơn. Để thử bản đang phát triển trên thẻ v0.6.0, dùng hai tệp trong cùng gói **OmegaPI-boot-kit** của lần build thành công.
2. Kết nối Wi-Fi Omega trên Mac. Nếu đây là lần đầu dùng SSH, hãy [đăng nhập](#đăng-nhập-lần-đầu) và đối chiếu dấu vân tay khóa qua UART trước. Công cụ sẽ dừng nếu máy chưa nhận biết khóa của bo hoặc khóa đã thay đổi.
3. Mở **Update OmegaPI.command** rồi chọn **1** để kiểm tra. Khi SSH hỏi, nhập mật khẩu hiện tại của bo. Chờ `OMEGAPI-CONSOLE-CHECK-OK`.
4. Lưu công việc trên web. Mở lại công cụ, chọn **2** và gõ `UPDATE`. Giữ nguồn đến khi thấy `OMEGAPI-CONSOLE-INSTALLED`. Đăng nhập lại web. Không cần khởi động lại bo.

Giữ lại đúng bộ tệp đã cài. Nếu cần quay lại sau khi thử bản phát triển, mở công cụ, chọn **3** và gõ `RESTORE`. Bản cài cũ chưa có tính năng này. [Xem cách dùng khi đã đổi địa chỉ Wi-Fi](console.md#use-the-mac-updater).

## Chuẩn bị thẻ

1. Kiểm tra tên trên nắp kim loại. Bản v0.6.0 cần **Omega2+ hoặc Omega2S+**, RAM 128 MiB và flash 32 MiB. Nếu thiếu dấu cộng, hãy dừng ở đây. Omega2S+ cần bo đế nối sẵn khe microSD và ăng-ten 2,4 GHz.
2. [Tải hướng dẫn từng bước](https://github.com/ELGLabs/OmegaPI/raw/refs/heads/main/docs/setup.html), mở trong Chrome rồi chọn **Tiếng Việt**. Bạn cũng có thể [tải thẳng bản lưu dữ liệu](https://github.com/ELGLabs/OmegaPI/releases/download/v0.6.0/OmegaPI-persistent.img.zip). Giữ tệp ZIP để kiểm tra trong hướng dẫn.
3. Giải nén ZIP. Dùng [balenaEtcher](https://etcher.balena.io/) → **Flash from file** → chọn tệp `.img`. Cắm thẻ dự phòng từ 4 GB vào đầu đọc.
4. Chọn **Select target**. Đối chiếu tên và dung lượng thẻ. **Bấm Flash! sẽ xóa ổ đã chọn.** Nếu chưa chắc, dừng lại. Khi Etcher kiểm tra xong, đẩy thẻ ra an toàn. Nếu macOS hỏi khởi tạo thẻ, chọn **Ignore**.
5. Tắt nguồn bo rồi lắp thẻ.

## Nếu đã tải nhiều bản trùng tên

[Tải trang kiểm tra tệp](https://github.com/ELGLabs/OmegaPI/raw/refs/heads/main/docs/check-downloads.html) và mở bằng Chrome. Chọn **Tiếng Việt** rồi chọn ZIP thẻ và ZIP U-Boot gốc. Trang nhận diện các tệp công khai từ v0.1.0 đến v0.6.0 bằng SHA-256 ngay trên máy. Nếu báo khác bộ hoặc không nhận diện được, giữ nguyên thẻ đang dùng. Kết quả chỉ áp dụng cho tệp bạn chọn. Muốn biết U-Boot đang cài trên bo, hãy xem lại [thông tin bộ khởi động](boot.md#check-the-bootloader-pairing).

## Bật bo

- **Đã có U-Boot công khai đúng bộ v0.6.0** (`13c9aa8ba83d14fd`) thì bật bình thường và chờ khoảng một phút. Không bấm nút.
- **U-Boot gốc của Onion** thì thử khởi động qua USB serial trên Mac theo các bước dưới đây. Mỗi lần bật cần chạy lại công cụ.
- **Bo dùng bản ghép riêng hoặc U-Boot đời cũ** thì giữ nguyên thẻ gốc. Thay riêng một tệp hoặc chép thẻ khác bộ có thể làm bo quay về OpenWrt.

### Thử một lần qua USB serial trên Mac

1. Dùng cổng console USB của Dock hoặc bộ chuyển serial 3,3 V. Khi bo đang tắt, nối TX với RX0, RX với TX0 và GND với GND. Để trống VCC và cấp nguồn riêng cho bo. Đóng Screen và ứng dụng khác đang dùng cổng.
2. [Tải bộ công cụ](https://github.com/ELGLabs/OmegaPI/archive/refs/heads/main.zip) rồi giải nén. Mở thư mục `OmegaPI-main` và chạy **Start OmegaPI.command**. Cần [Python 3.9 trở lên](https://www.python.org/downloads/macos/). Công cụ dùng hai tệp ZIP của bản v0.6.0 trong Downloads và tự tải tệp còn thiếu từ GitHub.
3. Kiểm tra đúng cổng rồi nhấn Enter. Chờ dòng **Listening** hoặc **Đang nghe**. Giữ SW_RST khi bật nguồn rồi thả sau 2–3 giây. Nếu bo đã vào OpenWrt, không giữ nút Reset vì có thể xóa cài đặt.
4. Công cụ cần đọc được dòng DRAM 128 MB trước khi gửi lệnh. Nếu thiếu dòng này, kiểm tra model rồi thử lại từ lúc bo đang tắt. Bo 64 MB cần bản khác.
5. Chờ công cụ báo đã chạy Debian và trả cổng UART. Truyền kernel bằng serial có thể mất khoảng 10 phút. Nếu công cụ báo RAM dù bạn chọn bản lưu dữ liệu, kiểm tra lại thẻ trước khi lưu tệp.

Nếu macOS chặn công cụ, xem [cách chạy thủ công](install.md#manual-serial-console). Công cụ không ghi U-Boot. Để tự khởi động khi bật nguồn, hãy đọc [hướng dẫn Web Recovery](install.md#install-u-boot-with-web-recovery) và kiểm tra cách cứu bo trước khi ghi flash.

## Đăng nhập lần đầu

1. Kết nối mạng **Omega-XXXX**, mật khẩu ban đầu **12345678**. Nếu điện thoại báo không có Internet, chọn giữ kết nối.
2. Mở Terminal và chạy `ssh root@192.168.3.1`. Đối chiếu dấu vân tay máy chủ qua UART. Bạn cũng có thể nhập `root` tại dấu nhắc đăng nhập trên UART.
3. Nhập `onioneer` ở **Password** rồi nhập lại `onioneer` ở **Current password**. Đặt mật khẩu riêng tại **New password** và nhập lại tại **Retype new password**. Khi gõ sẽ không thấy ký tự. Nếu SSH đóng, kết nối lại bằng mật khẩu mới.
4. Chạy `omega wifi passwd` để đặt mật khẩu Wi-Fi khác rồi kết nối lại. Chạy `omega-web fingerprint` và kiểm tra chứng chỉ trước khi đăng nhập [giao diện web](https://192.168.3.1/OnionOS/).
5. Chọn **Tiếng Việt**. Mở **Wi-Fi**, quét mạng 2,4 GHz, lưu router và áp dụng. Khi mạng Omega xuất hiện lại, kết nối lại để điện thoại nhận địa chỉ mới.

**Tắt bo an toàn** bằng lệnh `sync && /usr/sbin/shutdown -h -H now`. Chờ UART báo `System halted` rồi mới rút nguồn.
