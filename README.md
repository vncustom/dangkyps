# Đăng ký Phát sóng TTPHTL

Web FastAPI + SQLite (tùy chọn đồng bộ SQL Server, xem [docs/sql server.md](docs/sql%20server.md)) cho Đài truyền hình, phục vụ cả **File HD** (.mxf) và **File 4K** (.mp4), quy trình:

1. **Kỹ thuật** — Check file (thông số + MD5 trên file gốc) → Upload lên storage
2. **Ban phụ trách + Biên tập viên** — xem file bằng player, đánh giá Đạt / Không đạt
3. **Thư ký** — tạo phiếu đăng ký phát sóng, nạp file đã kiểm duyệt vào phiếu
4. **In phiếu** theo mẫu

## Chạy

Cài trên máy mới: chép source rồi bấm đúp **`setup.bat`** (tự cài Python, thư viện, ffmpeg, `.env`, mở firewall, đặt app tự chạy khi bật máy) – xem `docs/van hanh.md`.

Chạy tay: bấm đúp **`run.bat`** (hoặc `run.bat 8080` để đổi cổng). Mặc định chạy tại **http://localhost:8004**.
Nếu chưa có `.venv`, `run.bat` tự tạo và cài thư viện (cần Python 3.11+ và mạng). Dừng app bằng Ctrl+C.

Chạy tay tương đương:

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 0.0.0.0 --port 8004
```

FTP local để thử (cửa sổ khác, user `dkps` / pass `dkps`, cổng 2121):

```powershell
.\.venv\Scripts\python scripts\dev_ftp.py
```

### Cài trên máy mới (clone từ GitHub)

Các thành phần bị `.gitignore` loại nên phải chép thêm:

| Cần | Chép / cấu hình thế nào |
|---|---|
| `ffmpeg/` (ffmpeg.exe, ffprobe.exe + DLL) | Chép thư mục vào cạnh app, hoặc cài ffmpeg vào PATH, hoặc đặt `FFMPEG_DIR` trong `.env` |
| `tailieu chuan bi lam app/Danh sách_user.csv` | Chép đúng đường dẫn đó, hoặc đặt `USERS_CSV` trong `.env`. Không có CSV thì bảng user trống, không ai đăng nhập được |
| `.env` | `copy .env.example .env`, **đổi `SECRET_KEY`** |

Lần chạy đầu app tự nạp CSV (mật khẩu mặc định `14dth@HTV`, lưu dạng hash). Nạp lại thủ công:
`python scripts\import_users.py [--reset]` (`--reset` đặt lại mật khẩu mặc định cho user đã có).

Lưu ý khi triển khai:
- Mở cổng 8004 trên firewall. App chạy HTTP thường (chưa có HTTPS).
- Chỉ chạy **một worker** uvicorn (trạng thái MD5 của upload đang dở nằm trong bộ nhớ).
- `scripts\dev_ftp.py` chỉ để thử nghiệm; production trỏ **Storage** (admin) tới FTP thật của đài.

Hướng dẫn triển khai lên server chính thức, xóa dữ liệu test, backup và xử lý sự cố: xem [`docs/van hanh.md`](docs/van%20hanh.md).

## Cấu hình (`.env`, tất cả tùy chọn)

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `SECRET_KEY` | `dev-secret-change-me` | Khóa ký phiên đăng nhập — **phải đổi** khi chạy thật |
| `ADMIN_USERS` | `admin,adminxe` | Tài khoản admin của app (xem Phân quyền) |
| `DEFAULT_PASSWORD` | `14dth@HTV` | Mật khẩu mặc định khi nạp CSV / đặt lại mật khẩu |
| `ALLOW_PASSWORD_CHANGE` | `0` | `1` = cho người dùng tự đổi mật khẩu (hiện link "Đổi mật khẩu"). Mặc định tắt: chỉ admin đặt lại mật khẩu ở trang Người dùng |
| `FORCE_PASSWORD_CHANGE` | `0` | `1` = bắt đổi mật khẩu ở lần đăng nhập đầu (chỉ có tác dụng khi `ALLOW_PASSWORD_CHANGE=1`) |
| `USERS_CSV`, `DB_PATH`, `FFMPEG_DIR` | xem `.env.example` | Đường dẫn file CSV user, SQLite, ffmpeg |
| `STORAGE_TYPE`, `FTP_*` | `ftp`, `127.0.0.1:2121` | Giá trị khởi tạo của cấu hình storage (sửa sau ở trang **Storage**) |
| `CREATE_PROXY` | `1` | `1` = tạo bản proxy H.264 720p khi upload (player duyệt xem bản này); `0` = xem trực tiếp file gốc |
| `LOG_MAX_MB`, `LOG_BACKUPS` | `10`, `5` | Giới hạn `logs\app.log` khi chạy tự động: dung lượng mỗi file và số file cũ giữ lại |
| `TMP_KEEP_DAYS` | `7` | Số ngày giữ bản tạm của file xử lý lỗi để còn **Xử lý lại** (file tạm không còn dùng tự xóa sau 1 ngày) |
| `TICKET_START`, `FILE_ID_START` | `1` | Số phiếu / File ID bắt đầu (chỉ áp dụng khi bảng còn trống) |
| `MSSQL_*` | trống | Đồng bộ SQL Server, xem [docs/sql server.md](docs/sql%20server.md) |
| `HTV_SSO_*` | trống | Đăng nhập SSO HTV, xem `.env.example` |

## Tài liệu

| File | Nội dung |
|---|---|
| [`docs/van hanh.md`](docs/van%20hanh.md) | Cài đặt server, **đưa vào production sau giai đoạn test** (mục 4), backup, cập nhật, sự cố |
| [`docs/chuyen server 10.1.1.211.md`](docs/chuyen%20server%2010.1.1.211.md) | Chuyển từ máy test sang server chính thức, sửa `.env` |
| [`docs/quy trinh test va trien khai.md`](docs/quy%20trinh%20test%20va%20trien%20khai.md) | Sửa code trên máy test rồi đưa lên server thật một cách an toàn |
| [`docs/sql server.md`](docs/sql%20server.md) | Đồng bộ SQL Server |
| [`docs/doi-tac-api.md`](docs/doi-tac-api.md), [`docs/doi-tac-du-lieu.md`](docs/doi-tac-du-lieu.md) | Gửi cho đối tác: cách gọi API, trường đọc / ghi |

## Phân quyền

- **Admin**: các tài khoản trong `ADMIN_USERS` (mặc định `admin` và `adminxe`) — được cấp quyền admin **mỗi lần app khởi động** nếu user có trong CSV/DB.
  Admin thấy tất cả, gán vai trò ở trang **Người dùng**, đặt lại mật khẩu, cấu hình **Storage**, tìm / xóa video cũ và bật tự dọn ở trang **Dọn video** ([hướng dẫn](docs/van%20hanh.md), mục 7.9).
  Vì cấp lại khi khởi động nên bỏ tick admin của các tài khoản này trên giao diện chỉ có tác dụng đến lần restart sau; muốn bỏ hẳn thì sửa `ADMIN_USERS`.
- **Vai trò chức năng gán trong app** (trang Người dùng): `mod` (MOD), `ky_thuat` (upload), `bien_tap_vien` (duyệt), `thu_ky` (phiếu + in).
- **MOD** hỗ trợ admin: có quyền của Ban phụ trách (mọi đơn vị), Kỹ thuật, Biên tập viên, Thư ký và đăng ký **Máy đối tác**, nhưng **không** vào được trang Người dùng, Storage và Dọn video, và **không** đổi được file đã nạp vào phiếu (chỉ admin).
- **Ban phụ trách** suy ra từ cột `ds_vai_tro` của CSV (`truong_ban`, `pho_ban`, `truong_phong`, `pho_phong`); chỉ duyệt file thuộc đơn vị của mình (`ds_ban` được quy đổi sang tên đơn vị chính thức qua `DS_BAN_TO_UNIT` trong `app/config.py`).
- File được lập phiếu khi **cả** Ban phụ trách và Biên tập viên đánh giá Đạt; mỗi file chỉ gắn vào một phiếu.

## Code chương trình

Mỗi phiếu bắt buộc có **Code chương trình** (tối đa 32 ký tự, ví dụ `02_TTDK_01012027`), không được trùng với phiếu khác (không phân biệt hoa thường). Thư ký nhập trên trang phiếu; đối tác sửa được qua app của họ. Phiếu lập trước khi có trường này phải bổ sung code ở lần Cập nhật kế tiếp.

## Cấp AssetForm ID và app đối tác

AssetForm ID không bắt buộc khi lập phiếu. Thư ký bấm **Cấp ID Etere** (bắt buộc đã có Tên chương trình, Code chương trình và Thể loại) → **AssetForm Status** = `True`. App của đối tác thấy phiếu đang chờ, ghi AssetForm ID về và Status trở lại `False`.

- Trong lúc chờ, trang phiếu và danh sách phiếu tự hỏi lại 5 giây một lần và hiện ID, không cần F5.
- Đối tác gọi qua API `/api/partner/v1`, đọc phiếu và tình trạng duyệt, chỉ ghi được AssetForm ID, AssetForm Status và Code chương trình.
- Chỉ máy đã đăng ký ở trang **Máy đối tác** (MOD / admin, tối đa 3 máy) mới gọi được; mỗi lời gọi được ký bằng khóa nằm trong kho khóa Windows của máy đó.
- Tài liệu gửi đối tác: [`docs/doi-tac-api.md`](docs/doi-tac-api.md), [`docs/doi-tac-du-lieu.md`](docs/doi-tac-du-lieu.md); code mẫu: thư mục [`partner`](partner).

## Check file (iCheck) và MD5

Ở bước Upload, kỹ thuật chọn loại **File HD** (mặc định, chỉ nhận `.mxf`) hoặc **File 4K** (chỉ nhận `.mp4`) → chọn file → **Check file**: trình duyệt (Web Worker) đọc thông số và tính **MD5 trên file gốc** ngay tại máy kỹ thuật, hiện bảng **PASS / FAIL / INFO**.
Kỹ thuật xem kết quả rồi mới bấm **Upload** (file có mục FAIL vẫn upload được sau khi xác nhận).

- MD5 lưu vào CSDL (và in lên phiếu) là MD5 lúc Check. Khi nhận đủ file, server tính lại và **từ chối** nếu không khớp (file lỗi khi truyền hoặc bị đổi sau Check).
- Báo cáo QC được lưu kèm file; người duyệt xem lại ở trang duyệt.
- File 4K: chỉ đọc được MP4 thường (không hỗ trợ fragmented MP4).

Yêu cầu thông số **File 4K** (tạm thời) nằm ở `QC_SPEC` trong `app/config.py`:

| Mục | Điều kiện đạt hiện tại |
|---|---|
| Video compression | `h264` hoặc `hevc`/`h265` (danh sách `video_codecs` trong `QC_SPEC`) |
| Video profile | Main, Main 10 hoặc High (`video_profiles`) |
| Video level | ≥ 4.0 (`video_level_min`) |
| Resolution / Aspect / Frame rate | 3840 × 2160 / 16:9 / 50 fps, cadence constant |
| Scan, Chroma / bit depth | Progressive, 4:2:0 / 8-bit |
| Audio format | AAC LC (nén) **hoặc** PCM (không nén) (`audio_formats`, `audio_aac_profile`) |
| Audio sample rate / channels | 48 kHz / stereo |
| Start timecode | 00:00:00:00 |

Các mục còn lại (tên file, dung lượng, bitrate, GOP, loudness, MD5...) chỉ hiển thị (INFO).
Yêu cầu thông số **File HD** (1080i50: 25 khung hình xen kẽ = 50 field mỗi giây) nằm ở `QC_SPEC_HD`:

| Mục | Điều kiện đạt |
|---|---|
| Container / Video compression | MXF / MPEG-2 |
| Resolution / Aspect / Frame rate | 1920 × 1080 / 16:9 / 25 fps |
| Scan / Field order | Interlaced / Top (Upper) field first |
| Color sampling | 4:2:2 hoặc 4:2:0 |
| Video bitrate | 25–50 Mb/s (trung bình đo trên toàn file, dung sai 0,5%) |
| Audio | PCM (không nén), 48 kHz, 16/24/32-bit. Số kênh / track chỉ hiển thị (INFO) |

File MXF có 4 hay 8 track mono (kiểu XDCAM đủ kênh) không bị báo FAIL; bản proxy để duyệt lấy 2 track đầu ghép thành stereo.

Code: `app/static/js/qc-core.js` (MP4), `qc-mxf.js` (MXF), `md5.js`, `qc-worker.js`. DB cũ tự được bổ sung cột mới khi khởi động lại app (file đã upload trước đó được coi là 4K).

## Storage và player

Cấu hình ở **Storage** (admin): FTP hoặc thư mục cục bộ. Thêm backend mới = viết lớp kế thừa `StorageBackend` trong `app/services/storage.py`.
Upload gửi nguyên file một lần (không chia chunk; mất kết nối thì upload lại từ đầu), server vừa nhận vừa tính MD5 để đối chiếu với MD5 lúc Check; file được staging ở `data/tmp` cho đến khi ffprobe/thumbnail xong và đã đẩy lên storage (ổ cần trống ≥ 1 file).

Thumbnail và proxy cũng nằm **trên storage**, mỗi loại một folder riêng cạnh các folder đơn vị: `thumbs/<file_id>.jpg` và `proxy/<tên file>_proxy.mp4`. Khi nạp file vào phiếu, proxy được đổi tên thành `proxy/<AssetFormID>_<tên file>_proxy.mp4` (bỏ file ra khỏi phiếu hoặc sửa AssetForm ID thì tên đổi theo).

Player duyệt **xem bản proxy** H.264 720p (HTTP Range, có -1/+1 frame, timecode, thanh kéo theo frame) để nhẹ băng thông. File HD **luôn** được tạo proxy (trình duyệt không phát được MXF; proxy đã khử xen kẽ, ghép L/R thành stereo). File 4K: chỉ khi không có proxy (tắt `CREATE_PROXY` hoặc file cũ) hoặc proxy lỗi mới xem file gốc.

## Thể loại và đơn vị

Danh sách mã và mô tả thể loại (hiện trong dropdown dạng `CT (Chương Trình)`) nằm ở `THE_LOAI`; mục "Đơn vị" trên phiếu in lấy từ `THE_LOAI_DON_VI` (mã chưa gán đơn vị thì in chính mã đó).

Đơn vị (ban phụ trách duyệt) là trường **bắt buộc** khi Upload, chọn từ danh sách `UNITS` trong `app/config.py`. File được lưu trên storage trong folder theo tên đơn vị: `<ftp_base_dir>/<TenDonViKhongDau>/<HD|4K>/<tên file>` (tên folder bỏ dấu tiếng Việt, viết liền, bỏ dấu `-`, ví dụ `BanChuyendeKhoagiao/HD`; hai folder con `HD` và `4K` được tạo cùng lúc; trùng tên trong cùng folder thì thêm hậu tố `_<file_id>`). File đã upload trước đây vẫn nằm ở vị trí cũ.

## Test

```powershell
.\.venv\Scripts\python -m pytest -q
```

Gồm test API/quy trình và test code Check file (chạy chính file JS bằng Node.js — cần `node` trong PATH, thiếu thì các test đó tự bỏ qua).
