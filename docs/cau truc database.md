# Cấu trúc database `DangKyPhatSong` (SQL Server)

Đọc từ server 10.1.1.211 ngày 30/12/2026. **PK** = khóa chính. Ngày giờ lưu dạng chữ `YYYY-MM-DD HH:MM:SS`, đúng / sai lưu dạng `int` 0/1.

## users — Người dùng

| Cột | Kiểu dữ liệu | Null |
|---|---|---|
| `username` **PK** | nvarchar(150) | không |
| `full_name` | nvarchar(max) | có |
| `ds_ban` | nvarchar(max) | có |
| `ds_phong` | nvarchar(max) | có |
| `ds_to` | nvarchar(max) | có |
| `ds_vai_tro` | nvarchar(max) | có |
| `job_title` | nvarchar(max) | có |
| `email` | nvarchar(max) | có |
| `phone` | nvarchar(max) | có |
| `pw_hash` | nvarchar(max) | có |
| `must_change_pw` | int | có |
| `active` | int | có |

## user_roles — Vai trò gán trong app

| Cột | Kiểu dữ liệu | Null |
|---|---|---|
| `username` **PK** | nvarchar(150) | không |
| `role` **PK** | nvarchar(50) | không |

## files — File upload

| Cột | Kiểu dữ liệu | Null |
|---|---|---|
| `file_id` **PK** | int | không |
| `file_name` | nvarchar(max) | có |
| `md5` | nvarchar(max) | có |
| `duration_tc` | nvarchar(max) | có |
| `codec` | nvarchar(max) | có |
| `unit` | nvarchar(max) | có |
| `storage_path` | nvarchar(max) | có |
| `proxy_path` | nvarchar(max) | có |
| `proxy_base` | nvarchar(max) | có |
| `thumb_path` | nvarchar(max) | có |
| `uploaded_by` | nvarchar(max) | có |
| `uploaded_at` | nvarchar(max) | có |
| `tech_checked_by` | nvarchar(max) | có |
| `tech_checked_at` | nvarchar(max) | có |
| `status` | nvarchar(max) | có |
| `status_msg` | nvarchar(max) | có |
| `qc_result` | nvarchar(max) | có |
| `qc_json` | nvarchar(max) | có |
| `size_bytes` | bigint | có |
| `proxy_size` | bigint | có |
| `duration_sec` | float | có |
| `fps` | float | có |
| `width` | int | có |
| `height` | int | có |
| `video_format` | nvarchar(max) | có |
| `video_deleted_at` | nvarchar(max) | có |
| `video_deleted_by` | nvarchar(max) | có |

## reviews — Kết quả duyệt

| Cột | Kiểu dữ liệu | Null |
|---|---|---|
| `file_id` **PK** | int | không |
| `reviewer_kind` **PK** | nvarchar(30) | không |
| `reviewer` | nvarchar(max) | có |
| `result` | nvarchar(max) | có |
| `comment` | nvarchar(max) | có |
| `reviewed_at` | nvarchar(max) | có |

## tickets — Phiếu đăng ký phát sóng

| Cột | Kiểu dữ liệu | Null |
|---|---|---|
| `so_phieu` **PK** | int | không |
| `file_id` | int | có |
| `assetform_id` | nvarchar(max) | có |
| `kenh` | nvarchar(max) | có |
| `ten_chuong_trinh` | nvarchar(max) | có |
| `ngay_phat_song` | nvarchar(max) | có |
| `the_loai` | nvarchar(max) | có |
| `nguon_cung_cap` | nvarchar(max) | có |
| `ghi_chu` | nvarchar(max) | có |
| `created_by` | nvarchar(max) | có |
| `created_at` | nvarchar(max) | có |
| `assetform_status` | int | có |
| `code_chuong_trinh` | nvarchar(max) | có |

## partner_devices — Máy đối tác

| Cột | Kiểu dữ liệu | Null |
|---|---|---|
| `id` **PK** | nvarchar(16) | không |
| `name` | nvarchar(max) | có |
| `public_key` | nvarchar(max) | có |
| `registered_by` | nvarchar(max) | có |
| `registered_at` | nvarchar(max) | có |
| `last_seen_at` | nvarchar(max) | có |
| `last_ip` | nvarchar(max) | có |

## settings — Cấu hình (storage, proxy, tự dọn)

| Cột | Kiểu dữ liệu | Null |
|---|---|---|
| `key` **PK** | nvarchar(100) | không |
| `value` | nvarchar(max) | có |

## sync_meta — Thông tin đồng bộ (app tự quản lý)

| Cột | Kiểu dữ liệu | Null |
|---|---|---|
| `name` **PK** | nvarchar(50) | không |
| `value` | nvarchar(200) | không |
