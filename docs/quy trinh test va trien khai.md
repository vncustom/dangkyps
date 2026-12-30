# Quy trình an toàn: sửa code trên máy test, đưa lên server thật 10.1.1.211

## Nguyên tắc

1. **Code** đi một chiều: máy test (PHTL-KT02) → server thật (10.1.1.211).
2. **Dữ liệu** không bao giờ đi từ máy test sang server thật.
3. Máy test **không giữ địa chỉ và mật khẩu** của server thật.

## Vì sao chỉ chặn mạng là chưa đủ

| Điều cần biết | Hậu quả |
|---|---|
| App ghi mọi thay đổi vào hàng chờ trong `data\dkps.db`, có mạng lại là **đẩy hết lên SQL Server** | Chặn cổng rồi mở lại: phiếu, file test lúc bị chặn sẽ **đè lên dữ liệu thật** |
| Video nằm ở FTP `10.1.1.104`, không phải 211; cấu hình FTP nằm trong database | Chặn 211 rồi, app test vẫn ghi đè / xóa được video thật |
| PHTL-KT02 ở trong domain và **tường lửa profile Domain đang tắt** (kiểm tra ngày 30/12/2026) | Luật chặn của Windows Firewall không có tác dụng |

Cách "cắt" chắc chắn là cấu hình: máy test dùng `.env` riêng, database riêng, lưu file cục bộ, và bật **chốt chế độ test**.

## Chốt chế độ test

Bật khi có `APP_ENV=test` trong `.env`, **hoặc** có file `.may-test` (ghi tên máy) ở thư mục app. File `.may-test` giữ chốt kể cả khi `.env` bị thay bằng `.env` của server thật.

Khi bật:

- App **không khởi động** nếu `MSSQL_SERVER` trỏ sang máy khác.
- FTP ở máy khác bị bỏ qua, file lưu vào thư mục cục bộ; trang **Storage** báo rõ.
- Mọi trang có nhãn **BẢN TEST**, tiêu đề tab có `[TEST]`, phiếu in ra ghi không có giá trị.

Server thật không có cả hai dấu hiệu nên chạy như cũ. `.may-test` không nằm trong git; nếu lỡ chép sang máy khác tên thì cũng không bật.

Chốt **không** chặn đăng nhập HTV SSO (máy test vẫn hỏi máy chủ SSO) và không chặn được việc bạn mở SSMS hay trình duyệt vào server thật.

---

## A. Chuẩn bị máy test (làm một lần)

> Máy **PHTL-KT02 đã làm xong A1–A5 ngày 30/12/2026**: `.env` cũ ở `D:\Kythuat\env-server-that.bak`, database cũ ở `data\cu-noi-211`. Còn lại bước A6.

**1.** Tắt app (Ctrl+C ở cửa sổ `run.bat`). Nếu từng chạy `setup.bat` trên máy này thì tắt cả tác vụ nền: `schtasks /end /tn DangKyPhatSong`.

**2.** Cất `.env` đang trỏ vào server thật ra ngoài thư mục code:

```powershell
cd D:\Kythuat\dangkyps; Move-Item .env D:\Kythuat\env-server-that.bak
```

**3.** Cất database cũ (đang gắn với server thật, **không dùng lại**):

```powershell
cd D:\Kythuat\dangkyps; New-Item -ItemType Directory -Force data\cu-noi-211 | Out-Null; Move-Item data\dkps*.db* data\cu-noi-211
```

**4.** Tạo `.env` mới cho bản test:

```powershell
notepad D:\Kythuat\dangkyps\.env
```

```
# BAN TEST - may nay KHONG noi server that
APP_ENV=test
SECRET_KEY=chi-dung-cho-may-test
DB_PATH=data/test/dkps.db
MSSQL_SERVER=
STORAGE_TYPE=local
HTV_SSO_SERVER_URL=http://ttphtl.htv.com.vn,http://10.1.1.215
HTV_SSO_SECRET=<chép từ env-server-that.bak>
```

Giữ dòng `#` ở đầu file. Muốn test đăng nhập bằng mật khẩu thì mật khẩu là `DEFAULT_PASSWORD` (chưa khai báo thì là mật khẩu mặc định trong mã).

Rồi tạo file đánh dấu máy test:

```powershell
Set-Content -Path D:\Kythuat\dangkyps\.may-test -Value $env:COMPUTERNAME
```

**5.** Chạy `.\run.bat`. Lần đầu app tự nạp user từ file CSV (đợi khoảng một phút). Đăng nhập admin, vào **Storage** và kiểm tra, thiếu một điều thì tắt app ngay:

- Đầu trang có nhãn **BẢN TEST**.
- Loại storage là **Thư mục cục bộ**.
- Khung Cơ sở dữ liệu ghi **Đang dùng SQLite local**.

**Mang vai trò đã gán sang.** Database mới chỉ có tài khoản `admin` mặc định, các vai trò gán trong app còn nằm ở database cũ. Chép riêng bảng vai trò (chỉ đọc database cũ), rồi nhấn F5:

```powershell
cd D:\Kythuat\dangkyps
@'
import sqlite3
c = sqlite3.connect("file:data/test/dkps.db", uri=True)
c.execute("attach database 'file:data/cu-noi-211/dkps.db?mode=ro' as cu")
with c:
    print("them vai tro:", c.execute("insert or ignore into user_roles select username, role from cu.user_roles").rowcount)
'@ | .\.venv\Scripts\python -
```

**6.** (Nên làm) Khóa từ phía server: **đổi mật khẩu `web_htv`** và chỉ ghi mật khẩu mới vào `.env` trên 211. Khi đó dù máy test cấu hình nhầm cũng không đăng nhập được. Chạy trong SSMS trên 211:

```sql
ALTER LOGIN [web_htv] WITH PASSWORD = N'<mật khẩu mới>';
```

Sửa `MSSQL_PASSWORD` trong `D:\dangkyps\.env` trên 211, khởi động lại app, rồi xóa `D:\Kythuat\env-server-that.bak` (hoặc cất nơi an toàn).

---

## B. Vòng làm việc hằng ngày (máy test)

**1.** Sửa code.

**2.** Chạy test tự động (test dùng database tạm, không đụng server thật):

```powershell
cd D:\Kythuat\dangkyps; .\.venv\Scripts\python -m pytest -q
```

**3.** Chạy `.\run.bat`, thử tay đúng chức năng vừa sửa tại `http://localhost:8004`.

**4.** Ổn thì commit:

```powershell
cd D:\Kythuat\dangkyps; git add -A; git commit -m "mo ta thay doi"
```

Thử app đối tác thì đặt `DKPS_URL=http://localhost:8004`, không dùng địa chỉ 211.

---

## C. Đưa lên server thật

Chọn lúc không ai upload.

**1. Trên máy test – đóng gói code đã commit:**

```powershell
cd D:\Kythuat\dangkyps; git archive --format=zip -o D:\Kythuat\dkps-ban-moi.zip HEAD
```

Gói này chỉ có file trong git: **không có** `.env`, `data\`, `ffmpeg\`, file CSV, nên không thể đè cấu hình và dữ liệu trên server. Code chưa commit cũng không vào gói.

**2. Chép `dkps-ban-moi.zip` sang 211** (Remote Desktop copy / paste hoặc USB), để ở `D:\`.

**3. Trên 211 – PowerShell chạy bằng quyền Administrator:**

```powershell
schtasks /end /tn DangKyPhatSong
```

Nếu đang chạy tay bằng `run.bat` thì Ctrl+C ở cửa sổ đó.

**4. Backup** code, cấu hình và dữ liệu cục bộ:

```powershell
robocopy D:\dangkyps "D:\dkps-backup\$(Get-Date -Format yyyyMMdd-HHmm)" /E /XD .venv ffmpeg __pycache__ tmp
```

Backup database (SSMS trên 211):

```sql
BACKUP DATABASE [DangKyPhatSong] TO DISK = N'D:\Backup\DangKyPhatSong.bak' WITH INIT;
```

**5. Chép code mới vào:**

```powershell
Expand-Archive -Path D:\dkps-ban-moi.zip -DestinationPath D:\dangkyps -Force
```
```powershell
cd D:\dangkyps; .\.venv\Scripts\python -m pip install -r requirements.txt
```

(Dòng `pip` chỉ cần khi `requirements.txt` đổi; server không có internet thì xem [chuyen server 10.1.1.211.md](chuyen%20server%2010.1.1.211.md).)

**6. Chạy lại và kiểm tra:**

```powershell
schtasks /run /tn DangKyPhatSong
```

- `D:\dangkyps\logs\app.log` không có dòng lỗi.
- Mở `http://10.1.1.211:8004`, đăng nhập được; danh sách file, phiếu còn nguyên.
- Trang **Storage**: đã kết nối SQL Server, FTP kiểm tra thành công.
- Thử đúng chức năng vừa cập nhật.

## D. Lỗi thì quay lại bản cũ

Tắt app, chép code từ thư mục backup ở bước C4 (thay `<ngày-giờ>`), rồi chạy lại:

```powershell
robocopy "D:\dkps-backup\<ngày-giờ>" D:\dangkyps /E /XD data logs /XF .env
```

Cột mới mà bản mới đã thêm vào database vẫn giữ lại; bản cũ bỏ qua chúng. Chỉ khôi phục database khi dữ liệu bị hỏng.

## Cần xem dữ liệu thật

- Xem trên web: mở `http://10.1.1.211:8004` bằng trình duyệt – an toàn, máy test chỉ là người dùng.
- Truy vấn database: dùng SSMS với tài khoản **chỉ đọc**, không dùng `web_htv`.
- **Không** đổi `.env` của máy test để trỏ sang server thật, kể cả "chỉ thử một lát".
