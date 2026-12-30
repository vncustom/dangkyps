# Chạy app với SQL Server (song song SQLite local)

## 1. App làm gì

| Tình huống | App làm |
|---|---|
| Khởi động, SQL Server kết nối được | Đẩy các thay đổi còn tồn lên, rồi **nạp dữ liệu từ SQL Server** về SQLite local |
| Khởi động, SQL Server lỗi | Chạy bằng **SQLite local**, 30 giây thử kết nối lại một lần |
| Đang chạy | Ghi vào SQLite, vài giây sau đẩy lên SQL Server |
| SQL Server rớt giữa chừng | Người dùng vẫn thao tác bình thường; thay đổi được xếp hàng, có kết nối thì đẩy tiếp |

Lưu ý:

- **Chỉ một máy chạy app** được ghi vào database này (số phiếu và File ID do máy chạy app cấp).
- Sửa dữ liệu trực tiếp bằng SSMS chỉ được app thấy **sau khi khởi động lại app**. Nếu app sửa đúng dòng đó trước khi khởi động lại, bản của app sẽ ghi đè.
- Database còn trống thì **máy chạy app đầu tiên** chép dữ liệu SQLite của nó lên làm dữ liệu gốc. Hãy chạy máy chính thức đầu tiên, hoặc xóa dữ liệu test trước (`van hanh.md` mục 4).
- Máy chưa từng đồng bộ mà kết nối vào database đã có dữ liệu thì **lấy theo SQL Server**; bản SQLite cũ được lưu thành `data\dkps-truoc-dong-bo-<ngày giờ>.db`.
- Video, thumbnail, proxy vẫn nằm trên storage (FTP), không vào SQL Server.
- App đối tác ghi AssetForm ID **qua API của app**, không ghi thẳng vào SQL Server (ghi thẳng thì app không thấy).
- Cập nhật phiên bản có bảng / cột mới: app tự thêm vào SQL Server khi khởi động (user `web_htv` cần quyền tạo bảng, `sqlserver_setup.sql` đã cấp).
- Đã chạy thật thì máy thử nghiệm **không được trỏ vào cùng database**.

## 2. Cài đặt trên máy SQL Server (10.1.1.211)

Làm bằng tài khoản Administrator trên máy đó.

### 2.1 Cho phép đăng nhập bằng user/mật khẩu

SSMS → kết nối `.\SQLEXPRESS` → chuột phải tên server → **Properties** → **Security** →
chọn **SQL Server and Windows Authentication mode** → OK.

### 2.2 Bật TCP/IP, cố định cổng 1433

Mở **SQL Server Configuration Manager** → **SQL Server Network Configuration** → **Protocols for SQLEXPRESS**:

1. **TCP/IP** → Enable.
2. Chuột phải TCP/IP → Properties → tab **IP Addresses** → kéo xuống **IPAll**:
   **TCP Dynamic Ports** để trống, **TCP Port** = `1433`.

Nếu cổng 1433 đã bị một instance SQL Server khác trên máy này dùng, chọn cổng khác (vd `14330`)
và sửa `MSSQL_SERVER` cùng luật firewall theo cổng đó.

### 2.3 Khởi động lại SQL Server (bắt buộc sau 2.1 và 2.2)

PowerShell (Run as administrator):

```powershell
Restart-Service 'MSSQL$SQLEXPRESS' -Force
```

### 2.4 Mở firewall, chỉ cho máy chạy app

Thay `IP_MAY_CHAY_APP`:

```powershell
New-NetFirewallRule -DisplayName "SQL Server 1433" -Direction Inbound -Protocol TCP -LocalPort 1433 -RemoteAddress IP_MAY_CHAY_APP -Action Allow
```

### 2.5 Tạo database và user

Mở `scripts\sqlserver_setup.sql` trong SSMS, thay `DIEN_MAT_KHAU_O_DAY`, bấm **Execute**.
Script tạo database `DangKyPhatSong`, login `web_htv` (nếu chưa có) và cấp quyền đọc, ghi, tạo bảng
trong database đó. Dòng kết quả cuối phải là `0`.

## 3. Cài đặt trên máy chạy app

### 3.1 ODBC Driver và thư viện Python

Kiểm tra driver:

```powershell
Get-OdbcDriver -Name "ODBC Driver 1* for SQL Server"
```

Chưa có thì cài **Microsoft ODBC Driver 18 for SQL Server** (bản x64) từ trang tải của Microsoft.
Cài thư viện (chạy trong thư mục app; `setup.bat` cũng cài):

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 3.2 File `.env`

```
MSSQL_SERVER=10.1.1.211,1433
MSSQL_DATABASE=DangKyPhatSong
MSSQL_USER=web_htv
MSSQL_PASSWORD=<mật khẩu của web_htv>
MSSQL_DRIVER=ODBC Driver 18 for SQL Server
```

Dùng `IP,cổng` thì không cần dịch vụ SQL Server Browser (khác với dạng `PHTL-KTWEB\SQLEXPRESS`).
`.env` không được đưa lên git. Tùy chọn thêm:

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `MSSQL_SYNC_SECONDS` | `3` | Chu kỳ đẩy thay đổi lên SQL Server |
| `MSSQL_RETRY_SECONDS` | `30` | Chu kỳ thử lại khi mất kết nối |
| `MSSQL_TIMEOUT` | `5` | Số giây chờ kết nối |
| `MSSQL_TRUST_CERT` | `1` | `1` = chấp nhận chứng chỉ tự ký của SQL Server |

Để `MSSQL_SERVER=` trống thì app chỉ dùng SQLite như trước.

### 3.3 Kiểm tra rồi chạy

```powershell
.venv\Scripts\python.exe scripts\check_sqlserver.py
```

Thấy `[OK]` thì khởi động lại app. Trên web, đăng nhập admin → trang cấu hình storage, khung
**Cơ sở dữ liệu** cho biết đang kết nối SQL Server hay đang dùng SQLite local, và còn bao nhiêu thay đổi chờ đẩy.

## 4. Sự cố thường gặp

| Thông báo | Cách xử lý |
|---|---|
| `08001`, hết thời gian chờ | SQL Server chưa chạy, TCP/IP chưa bật, sai cổng hoặc firewall chặn (mục 2.2 – 2.4) |
| `Cannot open database ... (4060)` | Chưa chạy `sqlserver_setup.sql`, hoặc sai `MSSQL_DATABASE` (mục 2.5) |
| `28000 Login failed (18456)`, không kèm `4060` | Sai mật khẩu, hoặc chưa bật mixed mode và khởi động lại (mục 2.1, 2.3) |
| `IM002 Data source name not found` | Thiếu ODBC Driver, hoặc sai tên trong `MSSQL_DRIVER` |

## 5. Backup và xóa dữ liệu

- Backup trên máy SQL Server (bản Express không có lịch tự động, dùng Task Scheduler nếu muốn định kỳ):

  ```sql
  BACKUP DATABASE [DangKyPhatSong] TO DISK = N'D:\Backup\DangKyPhatSong.bak' WITH INIT;
  ```

- Xóa `data\dkps.db` **không** xóa dữ liệu: lần chạy sau app nạp lại từ SQL Server.
- Xóa dữ liệu test: dùng `scripts\reset_test_data.py`, việc xóa được đẩy lên SQL Server khi app chạy lại. Trình tự đầy đủ khi đưa vào production: `van hanh.md` mục 4.
- Muốn làm lại hoàn toàn: dừng app, `DROP DATABASE [DangKyPhatSong]`, chạy lại `sqlserver_setup.sql`,
  rồi mới khởi động app.
