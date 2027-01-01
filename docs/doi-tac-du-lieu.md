# Dữ liệu đối tác đọc và ghi được

Danh sách **toàn bộ** trường mà app đối tác đọc / ghi được qua API, kèm tên bảng và cột trong cơ sở dữ liệu (SQLite và SQL Server dùng cùng tên). Cách gọi: [doi-tac-api.md](doi-tac-api.md).

## 1. Ghi được (chỉ 3 trường)

| Trường JSON | Bảng.cột | Kiểu | Ý nghĩa |
|---|---|---|---|
| `assetFormId` | `tickets.assetform_id` | chuỗi ≤ 100 | mã do Etere cấp |
| `assetFormStatus` | `tickets.assetform_status` | đúng/sai (0/1) | `true` = đang chờ cấp ID |
| `codeChuongTrinh` | `tickets.code_chuong_trinh` | chuỗi 1–32 | Code chương trình, không trùng giữa các phiếu |

Ghi ID khác rỗng thì `assetform_status` tự về `false`. Ngoài ra hệ thống tự cập nhật `partner_devices.last_seen_at`, `last_ip`, đổi tên file proxy theo ID mới (`files.proxy_path`) và ghi một dòng log máy nào đã sửa phiếu nào.

## 2. Đọc được

### 2.1 Phiếu (`tickets`)

| Trường JSON | Bảng.cột | Ý nghĩa |
|---|---|---|
| `soPhieu` | `tickets.so_phieu` | số phiếu (khóa đối chiếu) |
| `assetFormId` | `tickets.assetform_id` | AssetForm ID |
| `assetFormStatus` | `tickets.assetform_status` | đang chờ cấp ID |
| `kenh` | `tickets.kenh` | kênh sóng |
| `tenChuongTrinh` | `tickets.ten_chuong_trinh` | tên chương trình |
| `codeChuongTrinh` | `tickets.code_chuong_trinh` | Code chương trình (rỗng ở phiếu lập trước khi có trường này) |
| `ngayPhatSong` | `tickets.ngay_phat_song` | `YYYY-MM-DD` |
| `theLoai` | `tickets.the_loai` | mã thể loại, ví dụ `CT` |
| `theLoaiMoTa` | (theo mã thể loại) | mô tả thể loại |
| `donVi` | (theo mã thể loại) | đơn vị in trên phiếu |
| `nguonCungCap` | `tickets.nguon_cung_cap` | nguồn cung cấp |
| `ghiChu` | `tickets.ghi_chu` | ghi chú |
| `createdBy` | `tickets.created_by` | tên đăng nhập người tạo |
| `creatorName` | `users.full_name` | họ tên người tạo |
| `createdAt` | `tickets.created_at` | giờ máy chủ, `YYYY-MM-DD HH:MM:SS` |
| `file` | `tickets.file_id` | file đã nạp vào phiếu (mục 2.2), `null` nếu chưa |

### 2.2 File (`files`)

| Trường JSON | Bảng.cột | Ý nghĩa |
|---|---|---|
| `fileId` | `files.file_id` | File ID |
| `fileName` | `files.file_name` | tên file |
| `videoFormat` | `files.video_format` | `HD` hoặc `4K` |
| `md5` | `files.md5` | MD5 của file gốc |
| `sizeBytes` | `files.size_bytes` | dung lượng |
| `durationSec`, `durationTc` | `files.duration_sec`, `duration_tc` | thời lượng (giây, timecode) |
| `width`, `height`, `fps`, `codec` | cùng tên | thông số hình |
| `unit` | `files.unit` | đơn vị upload |
| `storagePath` | `files.storage_path` | đường dẫn trong storage (không tải được qua API) |
| `uploadedBy`, `uploadedAt` | `files.uploaded_by`, `uploaded_at` | người / lúc upload |
| `techCheckedBy`, `techCheckedAt` | `files.tech_checked_by`, `tech_checked_at` | người / lúc kiểm kỹ thuật |
| `status` | `files.status` | `processing` (đang xử lý), `ready`, `error` |
| `qcResult` | `files.qc_result` | kết quả kiểm tra kỹ thuật khi upload |
| `reviewState` | (tính từ `reviews`) | `dat` khi cả hai bên Đạt; `khong_dat` khi một bên Không đạt; còn lại `chua` |
| `soPhieu` | `tickets.so_phieu` | phiếu đang dùng file, `null` nếu chưa lên phiếu |
| `videoDeletedAt` | `files.video_deleted_at` | lúc admin / tự dọn xóa video khỏi storage (khi đó `storagePath` rỗng); rỗng = video còn |
| `reviews` | `reviews` | các lượt duyệt (mục 2.3) |

### 2.3 Lượt duyệt (`reviews`)

| Trường JSON | Bảng.cột | Ý nghĩa |
|---|---|---|
| `kind` | `reviews.reviewer_kind` | `ban_phu_trach` hoặc `bien_tap_vien` |
| `result` | `reviews.result` | `chua`, `dat`, `khong_dat` |
| `reviewer`, `reviewerName` | `reviews.reviewer`, `users.full_name` | người duyệt |
| `comment` | `reviews.comment` | nhận xét |
| `reviewedAt` | `reviews.reviewed_at` | lúc duyệt |

## 3. Không đọc được

Mật khẩu, tài khoản, vai trò, cấu hình storage, nội dung video, ảnh thumbnail.

Sau này có thể thêm trường mới; app đối tác nên bỏ qua trường không biết.
