# Chuyển app sang server chính thức 10.1.1.211

Hướng dẫn riêng cho lần chuyển từ máy đang test (**PHTL-KT02**) sang **10.1.1.211**. Làm lần lượt từ bước 1 đến bước 7. Giải thích chung xem [van hanh.md](van%20hanh.md).

## Hiện trạng trước khi chuyển (kiểm tra ngày 30/12/2026)

| Thứ | Đang ở đâu | Khi chuyển |
|---|---|---|
| Source code | `D:\Kythuat\dangkyps` trên PHTL-KT02, đã commit và push GitHub | Chép sang 10.1.1.211 |
| Database chính | SQL Server trên **10.1.1.211**, database `DangKyPhatSong` | Giữ nguyên, **đang chứa dữ liệu test** (7 file, 4 phiếu, 1 máy đối tác) cùng 457 user và vai trò đã gán |
| Video, thumbnail, proxy | FTP `10.1.1.104:2121`, thư mục `/FTP_Upload` | Giữ nguyên |
| Cấu hình FTP / proxy | Lưu **trong database** (không nằm trong `.env`) | Server mới tự lấy được. Proxy cho file 4K đang **tắt** |

## Trả lời nhanh về `.env`

**Chép `.env` từ máy này sang, rồi thêm 2 dòng** (`SECRET_KEY`, `DEFAULT_PASSWORD`). Không cần viết lại từ đầu: thông tin SQL Server và SSO dùng y như cũ. Chi tiết ở [bước 4](#bước-4--sửa-env-trên-101-1211).

---

## Bước 1 – Kiểm tra server 10.1.1.211

Mở PowerShell **trên 10.1.1.211**:

```powershell
python --version
```
```powershell
Get-OdbcDriver -Name "ODBC Driver 1* for SQL Server"
```
```powershell
netstat -ano | findstr ":8004"
```
```powershell
Test-NetConnection 10.1.1.104 -Port 2121
```
```powershell
Test-NetConnection ttphtl.htv.com.vn -Port 80
```

| Kiểm tra | Cần đạt | Nếu không đạt |
|---|---|---|
| Python | 3.11 trở lên, cài cho **mọi người dùng** | `setup.bat` tự cài (cần internet), hoặc cài tay từ python.org |
| ODBC Driver | có `ODBC Driver 18 for SQL Server` (x64) | cài từ trang tải của Microsoft |
| Cổng 8004 | lệnh `netstat` không in gì | dùng cổng khác: `setup.bat 8080` |
| FTP | `TcpTestSucceeded : True` | nhờ mở firewall từ 10.1.1.211 đến 10.1.1.104 |
| SSO | `TcpTestSucceeded : True` | nhờ mở mạng đến máy SSO |

**Server không có internet:** cài Python **3.14 (64-bit)** – cùng phiên bản máy này – cho mọi người dùng, và chạy thêm lệnh này **trên máy này** trước bước 3 để gói sẵn thư viện:

```powershell
cd D:\Kythuat\dangkyps; .\.venv\Scripts\python -m pip wheel -r requirements.txt -w wheels
```

## Bước 2 – Dọn dữ liệu test (làm trên máy này)

Server mới dùng **chung database** với máy này, nên phải dọn trước, nếu không dữ liệu test sẽ hiện trên bản chính thức. User, vai trò, cấu hình FTP được giữ lại.

1. App máy này đang chạy: vào trang **Máy đối tác**, gỡ máy thử.
2. Tắt app (Ctrl+C ở cửa sổ `run.bat`) và báo mọi người ngừng dùng bản test.
3. Backup: chép thư mục `D:\Kythuat\dangkyps\data` ra nơi khác.
4. Xóa dữ liệu test (gõ `XOA` khi được hỏi):

```powershell
cd D:\Kythuat\dangkyps; .\.venv\Scripts\python scripts\reset_test_data.py
```

5. Chạy lại app một lần để việc xóa được đẩy lên SQL Server:

```powershell
cd D:\Kythuat\dangkyps; .\run.bat
```

6. Mở cửa sổ PowerShell khác, kiểm tra: `files`, `reviews`, `tickets`, `partner_devices` phải là **0**, `users` vẫn 457.

```powershell
cd D:\Kythuat\dangkyps; .\.venv\Scripts\python scripts\check_sqlserver.py
```

7. Tắt app (Ctrl+C).
8. Vào FTP `10.1.1.104`, thư mục `/FTP_Upload`, xóa **video test** và nội dung `thumbs\`, `proxy\`. Chỉ xóa nếu chắc chắn thư mục này không chứa dữ liệu khác.

## Bước 3 – Chép source code

**Trên máy này**, gom đúng những gì cần vào một thư mục (khoảng 230 MB, gồm cả `ffmpeg`, file CSV user và `.env`):

```powershell
robocopy D:\Kythuat\dangkyps D:\dangkyps_chuyen /E /XD D:\Kythuat\dangkyps\.venv D:\Kythuat\dangkyps\data D:\Kythuat\dangkyps\.git D:\Kythuat\dangkyps\logs D:\Kythuat\dangkyps\.claude __pycache__ .pytest_cache /XF *.mp4 *.mxf *.log *.pdf .may-test
```

Chép thư mục `D:\dangkyps_chuyen` sang 10.1.1.211, đặt tên **`D:\dangkyps`** (USB, hoặc Remote Desktop rồi copy / paste).

Không chép `.venv` (tạo lại trên server) và `data` (dữ liệu lấy từ SQL Server).

> Thư mục này có **mật khẩu** (`.env`) và **danh sách nhân viên** (CSV). Chép xong thì xóa `D:\dangkyps_chuyen` và xóa khỏi USB.

<details>
<summary>Cách khác: lấy code bằng git (tiện cập nhật về sau, cần internet và git trên server)</summary>

```powershell
cd D:\; git clone https://github.com/vncustom/dangkyps.git
```

Sau đó chép tay 3 thứ không có trên GitHub: thư mục `ffmpeg\`, file `tailieu chuan bi lam app\Danh sách_user.csv`, và file `.env`.

</details>

## Bước 4 – Sửa `.env` trên 10.1.1.211

`.env` là file chữ chứa cấu hình riêng của từng máy, mỗi dòng dạng `TÊN=giá trị`. App đọc file này **lúc khởi động**, nên sửa xong phải khởi động lại app.

Sửa **trước khi** chạy `setup.bat`:

```powershell
notepad D:\dangkyps\.env
```

Nội dung sau khi sửa (dòng `<giữ nguyên>` là giá trị đã có sẵn trong file chép sang, không đụng vào):

```
# Cau hinh server chinh thuc 10.1.1.211
SECRET_KEY=<chuỗi ngẫu nhiên mới, xem bên dưới>
DEFAULT_PASSWORD=<mật khẩu mặc định mới do bạn chọn>

HTV_SSO_SECRET=<giữ nguyên>
HTV_SSO_SERVER_URL=http://ttphtl.htv.com.vn,http://10.1.1.215

MSSQL_SERVER=10.1.1.211,1433
MSSQL_DATABASE=DangKyPhatSong
MSSQL_USER=web_htv
MSSQL_PASSWORD=<giữ nguyên>
MSSQL_DRIVER=ODBC Driver 18 for SQL Server
```

| Dòng | Làm gì | Vì sao |
|---|---|---|
| `SECRET_KEY` | **Thêm mới** | Khóa để app ký phiên đăng nhập. Máy này đang thiếu nên dùng khóa mặc định nằm trong mã nguồn: ai biết có thể giả làm admin |
| `DEFAULT_PASSWORD` | **Thêm mới** | Mật khẩu gán khi nạp user hoặc đặt lại. Giá trị mặc định cũng nằm trong mã nguồn |
| `HTV_SSO_*` | Giữ nguyên | Cùng một Dashboard SSO |
| `MSSQL_*` | Giữ nguyên | App nằm chung máy với SQL Server nhưng địa chỉ `10.1.1.211,1433` vẫn dùng được |

Tạo `SECRET_KEY` (chạy trên máy này, rồi dán kết quả vào sau `SECRET_KEY=`):

```powershell
cd D:\Kythuat\dangkyps; .\.venv\Scripts\python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Quy tắc khi sửa:

- Không bọc giá trị trong dấu nháy; không để khoảng trắng quanh dấu `=`.
- **Thêm một dòng ghi chú bắt đầu bằng `#` lên đầu file** (như mẫu trên). Một số bản Notepad chèn ký tự ẩn ở đầu file làm hỏng dòng đầu tiên.

**Không cần thêm** vào `.env`: thông tin FTP và proxy (đã lưu trong database, sửa ở trang **Storage**), `DB_PATH`, `FFMPEG_DIR` (để mặc định).

## Bước 5 – Cài đặt và chạy

Trên 10.1.1.211, **bấm đúp `D:\dangkyps\setup.bat`** và bấm Yes khi Windows hỏi quyền Administrator. File này tạo `.venv`, cài thư viện, mở firewall cổng 8004, đặt app tự chạy khi bật máy, rồi chạy luôn. `.env` đã có sẵn nên được giữ nguyên.

Kiểm tra:

```powershell
cd D:\dangkyps; .\.venv\Scripts\python scripts\check_sqlserver.py
```

Thấy `[OK]` là đã nối được SQL Server. Sau đó mở `http://10.1.1.211:8004` **từ một máy khác**, đăng nhập admin (lúc này vẫn dùng **mật khẩu cũ**, vì user lấy từ database):

- Trang **Storage**: khung **Cơ sở dữ liệu** báo đang kết nối SQL Server; bấm **Kiểm tra kết nối** FTP; muốn có proxy cho file 4K thì tick **Tạo bản proxy** rồi **Lưu**.
- Trang **Người dùng**: vai trò vẫn còn như bản test.

## Bước 6 – Đặt lại mật khẩu

Thêm `DEFAULT_PASSWORD` vào `.env` **không** đổi mật khẩu của user đã có. Trên 10.1.1.211, mở PowerShell bằng quyền Administrator:

```powershell
schtasks /end /tn DangKyPhatSong
```
```powershell
cd D:\dangkyps; .\.venv\Scripts\python scripts\import_users.py --reset
```
```powershell
schtasks /run /tn DangKyPhatSong
```

Lệnh `--reset` đặt **mọi user** về `DEFAULT_PASSWORD` mới. Đăng nhập SSO không bị ảnh hưởng.

Admin cần mật khẩu riêng: thêm dòng `ALLOW_PASSWORD_CHANGE=1` vào `.env`, khởi động lại app (`schtasks /end` rồi `/run`), admin đăng nhập và đổi mật khẩu, sau đó xóa dòng đó và khởi động lại lần nữa.

## Bước 7 – Ngăn máy test đụng vào dữ liệu chính thức

**Quan trọng.** Nếu máy PHTL-KT02 còn dùng để thử, làm cả 2 việc, đúng thứ tự:

1. Mở `D:\Kythuat\dangkyps\.env` trên máy này, thêm `#` trước dòng `MSSQL_SERVER`:

```
#MSSQL_SERVER=10.1.1.211,1433
```

2. Chạy app trên máy này, vào **Storage**, đổi thư mục FTP từ `/FTP_Upload` sang `/FTP_Test` rồi **Lưu**.

Lý do: hai máy cùng thư mục FTP thì file test **ghi đè thumbnail, proxy** của bản chính thức (đặt tên theo File ID, mà hai bên đánh số độc lập), và nút Xóa trên bản test có thể xóa video thật.

> Về sau muốn bật lại `MSSQL_SERVER` trên máy test (trỏ database thử khác thì tốt nhất): **xóa `data\dkps.db*` trước**. Nếu không, những thay đổi lúc thử đang xếp hàng sẽ bị đẩy lên database và đè dữ liệu thật.

## Sau khi chuyển

- **Đối tác:** đặt `DKPS_URL=http://10.1.1.211:8004`; MOD đăng ký máy thật ở trang **Máy đối tác**.
- **Người dùng:** đổi địa chỉ truy cập sang `http://10.1.1.211:8004`.
- **Nghiệm thu:** 1 file HD và 1 file 4K đi hết quy trình (Check → Upload → duyệt → phiếu → Cấp ID → in). Muốn File ID, số phiếu bắt đầu lại từ 1 thì tắt app trên server, chạy `scripts\reset_test_data.py`, chạy lại app, rồi xóa file thử trên FTP.
- **Backup** hằng ngày database trên SQL Server ([sql server.md](sql%20server.md) mục 5).

## Lỗi thường gặp

| Hiện tượng | Xử lý |
|---|---|
| `setup.bat` báo lỗi cài thư viện | Server không có internet: làm phần gói `wheels` ở bước 1 rồi chép lại |
| `check_sqlserver.py` báo `IM002` | Thiếu ODBC Driver 18 |
| Đăng nhập được nhưng không có vai trò, không có cấu hình FTP | App chưa nối được SQL Server, đang chạy bằng dữ liệu cục bộ. Xem `logs\app.log`, sửa `MSSQL_*`, khởi động lại |
| Máy khác không vào được web | Xem `logs\app.log` và `logs\console.log`; kiểm tra `schtasks /query /tn DangKyPhatSong` và firewall cổng 8004 |
