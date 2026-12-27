/* ============================================================
   Tạo database cho app Đăng ký phát sóng.
   Chạy trên máy SQL Server (10.1.1.211) bằng SSMS, đăng nhập tài khoản quản trị
   (Windows Administrator hoặc sa). Chạy lại nhiều lần được.

   TRƯỚC KHI CHẠY: thay DIEN_MAT_KHAU_O_DAY bằng mật khẩu của web_htv
   (chỉ dùng khi login web_htv chưa có; đừng lưu file đã điền mật khẩu vào git).
   Các bảng do app tự tạo ở lần kết nối đầu tiên.
   ============================================================ */

IF DB_ID(N'DangKyPhatSong') IS NULL
    CREATE DATABASE [DangKyPhatSong] COLLATE Vietnamese_CI_AS;
GO

IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = N'web_htv')
    CREATE LOGIN [web_htv] WITH PASSWORD = N'DIEN_MAT_KHAU_O_DAY',
        DEFAULT_DATABASE = [DangKyPhatSong], CHECK_EXPIRATION = OFF;
GO

/* Login đã có nhưng quên mật khẩu thì bỏ dấu chú thích dòng dưới:
   ALTER LOGIN [web_htv] WITH PASSWORD = N'DIEN_MAT_KHAU_O_DAY' UNLOCK; */

USE [DangKyPhatSong];
GO

IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'web_htv')
    CREATE USER [web_htv] FOR LOGIN [web_htv] WITH DEFAULT_SCHEMA = dbo;
GO

/* Chỉ cấp quyền trong database này: đọc, ghi, tạo/sửa bảng. */
ALTER ROLE db_datareader ADD MEMBER [web_htv];
ALTER ROLE db_datawriter ADD MEMBER [web_htv];
ALTER ROLE db_ddladmin  ADD MEMBER [web_htv];
GO

/* Kiểm tra: phải thấy SQL Server cho phép đăng nhập bằng mật khẩu (giá trị 0 = đúng). */
SELECT SERVERPROPERTY('IsIntegratedSecurityOnly') AS chi_cho_dang_nhap_windows;
GO
