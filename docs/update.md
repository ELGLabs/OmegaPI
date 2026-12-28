# Update the OmegaPI console

**Use this folder only on a board already running Debian from a Persistent card.** Keep your current microSD and U-Boot. This updates the web apps and command-line tools. It leaves the kernel, Arduino sketch, network profiles, accounts and files in place.

1. Get [OmegaPI-update.zip](https://github.com/ELGLabs/OmegaPI/releases/download/v0.7.0/OmegaPI-update.zip) and [SHA256SUMS](https://github.com/ELGLabs/OmegaPI/releases/download/v0.7.0/SHA256SUMS) from the same release. Check the ZIP against the matching line in SHA256SUMS. For an Actions build, use its own checksum from the run summary. Extract it and keep the files together. On the board, leave at least 48 MiB free.
2. Join the Omega Wi-Fi. Use a computer that has already connected to the board over SSH. On a new computer, first compare the board's SSH host key fingerprint through UART. Stop if the keys differ.
3. On a Mac, open **Update OmegaPI.command**. On Linux, open Terminal in this folder and run `python3 -IB scripts/console_update.py --folder .`. Both need Python 3.9 or newer and OpenSSH.
4. Choose **1** to check the board. Enter the board password when SSH prompts you. Wait for `OMEGAPI-CONSOLE-CHECK-OK`.
5. Save your files and close web terminals. Open the helper again and choose **2**. Type `UPDATE`. Keep the power connected. Wait for `OMEGAPI-CONSOLE-INSTALLED` and [sign in again](https://192.168.3.1/OnionOS/).

To undo the update, use this same folder, choose **3** and type `RESTORE`. The installer checks the current files and saved copies before restoring the application. It leaves installed Debian packages in place. If the installer reports a mismatch, stop and check your local modifications.

Changed the board address? Add `--address 192.168.9.1` to the Terminal command with your own address. Use `--check` for a local archive check without contacting a board. [Full instructions](https://github.com/ELGLabs/OmegaPI/blob/main/docs/console.md#use-the-mac-updater).

## Cập nhật web và dòng lệnh

**Chỉ dùng khi bo đã chạy Debian trên thẻ lưu dữ liệu.** Giữ nguyên thẻ, U-Boot, kernel và chương trình Arduino. Tải [OmegaPI-update.zip](https://github.com/ELGLabs/OmegaPI/releases/download/v0.7.0/OmegaPI-update.zip) và [SHA256SUMS](https://github.com/ELGLabs/OmegaPI/releases/download/v0.7.0/SHA256SUMS) cùng bản. Kiểm tra SHA-256 rồi giải nén ZIP. Cần ít nhất 48 MiB trống trên thẻ.

1. Nối máy tính vào Wi-Fi Omega. Dùng máy đã kết nối SSH với bo. Nếu dùng máy mới, đối chiếu dấu vân tay khóa máy chủ SSH qua UART trước. Dừng nếu khóa khác.
2. Trên Mac, mở **Update OmegaPI.command**. Trên Linux, mở Terminal trong thư mục này và chạy `python3 -IB scripts/console_update.py --folder . --vi`. Cần Python từ 3.9 và OpenSSH.
3. Chọn **1** để kiểm tra. Nhập mật khẩu bo khi SSH hỏi. Chờ `OMEGAPI-CONSOLE-CHECK-OK`.
4. Lưu tệp đang sửa, đóng Terminal trên web. Mở lại công cụ, chọn **2** và gõ `UPDATE`. Giữ nguồn đến khi hiện `OMEGAPI-CONSOLE-INSTALLED`. [Đăng nhập lại](https://192.168.3.1/OnionOS/).

Giữ lại thư mục này. Để quay về bản trước, chọn **3** và gõ `RESTORE`. Nếu đã đổi địa chỉ Wi-Fi, thêm `--address 192.168.9.1` vào lệnh Terminal và thay địa chỉ bằng IP của bo. [Hướng dẫn chi tiết](https://github.com/ELGLabs/OmegaPI/blob/main/docs/install.vi.md).
