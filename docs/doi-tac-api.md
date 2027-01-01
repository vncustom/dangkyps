# Hướng dẫn cho đối tác: đọc phiếu phát sóng, cấp AssetForm ID, sửa Code chương trình

App của đối tác (giao diện tùy bạn) **đọc được** thông tin phiếu và tình trạng duyệt để cấp ID và thống kê, và **chỉ ghi được 3 trường** của phiếu: **AssetForm ID**, **AssetForm Status** và **Code chương trình**. Không tải được file video.

- Địa chỉ gốc của API: `http://<máy chạy app>:8004/api/partner/v1` (hỏi quản trị địa chỉ thật).
- Danh sách trường đọc / ghi, kèm tên bảng và cột: [doi-tac-du-lieu.md](doi-tac-du-lieu.md).
- Code mẫu: thư mục [`partner`](../partner).

> Đối tác **không kết nối thẳng vào cơ sở dữ liệu** (kể cả SQL Server). App đăng ký phát sóng ghi vào SQLite trên máy chủ rồi đẩy một chiều sang SQL Server, nên ghi thẳng vào SQL Server sẽ **không hiện lên app** và có thể bị ghi đè.

## 1. Quy trình cấp AssetForm ID

| Bước | Ai làm | AssetForm ID | AssetForm Status |
|---|---|---|---|
| Phiếu mới, chưa xin cấp | thư ký | rỗng | `False` |
| Bấm **Cấp ID Etere** (bắt buộc đã có Tên chương trình, Code chương trình và Thể loại) | thư ký | rỗng | `True` |
| App đối tác thấy `True`, tạo asset trong Etere, ghi ID về | đối tác | có giá trị | `False` |

1. Hỏi lặp lại (15–30 giây một lần): `GET /tickets?assetFormStatus=1`.
2. Với mỗi phiếu, tạo asset trong Etere. **Tìm trước khi tạo**: nếu lần ghi trước bị lỗi mạng, phiếu vẫn còn trong danh sách.
3. Ghi về: `PATCH /tickets/{soPhieu}/assetform` với `{"assetFormId": "ET-000123", "assetFormStatus": false}`.

Ghi xong, trang phiếu đang mở của thư ký tự hiện ID sau vài giây.

Lúc được xin cấp ID, phiếu chắc chắn có tên chương trình, code chương trình, thể loại, kênh, ngày phát sóng; **file có thể chưa được nạp** (`file` = `null`). Khi đã có ID, nút *Cấp ID Etere* trên web bị khóa.

## 2. Đăng ký máy (thay cho API key)

Chỉ **máy đã đăng ký** mới gọi được, tối đa **3 máy**.

1. Trên máy đối tác chạy app mẫu, bấm **Sao chép mã máy** (hoặc `python dkps_partner.py code`).
2. Gửi mã cho người có vai trò **MOD** (hoặc admin). Mã này không phải bí mật.
3. MOD mở mục **Máy đối tác** trên web, đặt tên máy, dán mã, bấm **Đăng ký máy**. Gọi API được ngay.

Gỡ máy ở cùng trang đó; máy bị gỡ mất quyền ngay.

Khóa gắn với **tài khoản Windows** đã tạo nó: Task Scheduler / dịch vụ phải chạy đúng tài khoản đó. Cài lại Windows hoặc đổi máy thì lấy mã mới và đăng ký lại.

## 3. Các lời gọi

| Lời gọi | Việc |
|---|---|
| `GET /tickets` | danh sách phiếu kèm file và tình trạng duyệt |
| `GET /tickets/{soPhieu}` | một phiếu |
| `GET /files` | mọi file đã upload kèm tình trạng duyệt, kể cả file chưa lên phiếu (thống kê) |
| `PATCH /tickets/{soPhieu}/assetform` | ghi AssetForm ID / AssetForm Status / Code chương trình |

### 3.1 `GET /tickets`

| Tham số | Ý nghĩa |
|---|---|
| `assetFormStatus` | `1` = đang chờ cấp ID; `0` = không chờ |
| `missing` | `1` = chỉ phiếu chưa có AssetForm ID |
| `kenh` | `HTV1`, `HTV7`, `HTV8`, `HTV9`, … |
| `from`, `to` | ngày phát sóng, `YYYY-MM-DD` (tính cả 2 đầu) |
| `page`, `pageSize` | phân trang, `pageSize` tối đa 200 (mặc định 100) |

Kết quả xếp theo ngày phát sóng rồi số phiếu:

```json
{
  "tickets": [{
    "soPhieu": 12,
    "assetFormId": "",
    "assetFormStatus": true,
    "kenh": "HTV7",
    "tenChuongTrinh": "Teaser Ai đúng ai sai",
    "codeChuongTrinh": "02_TTDK_01012027",
    "ngayPhatSong": "2027-01-05",
    "theLoai": "CT",
    "theLoaiMoTa": "…",
    "donVi": "…",
    "nguonCungCap": "HTV",
    "ghiChu": "",
    "createdBy": "thuky1",
    "creatorName": "Nguyễn Văn A",
    "createdAt": "2027-01-04 09:15:00",
    "file": null
  }],
  "total": 1, "page": 1, "pageSize": 100
}
```

Khi lật trang với `assetFormStatus=1` hoặc `missing=1`: phiếu vừa ghi sẽ rời danh sách làm trang sau dịch lên. Hãy **lấy hết các trang trước, rồi mới ghi**.

### 3.2 `GET /files`

| Tham số | Ý nghĩa |
|---|---|
| `reviewState` | `chua`, `dat`, `khong_dat` |
| `videoFormat` | `HD`, `4K` |
| `unit` | tên đơn vị upload |
| `from`, `to` | ngày **upload**, `YYYY-MM-DD` |
| `page`, `pageSize` | như trên |

Trả về `{"files": [...], "total", "page", "pageSize"}`; mỗi file có cấu trúc giống trường `file` của phiếu.

Video cũ có thể được admin dọn khỏi storage: khi đó `videoDeletedAt` có giá trị và `storagePath` rỗng (thông tin file và phiếu vẫn còn).

### 3.3 `PATCH /tickets/{soPhieu}/assetform`

```json
{ "assetFormId": "ET-000123", "assetFormStatus": false }
```

- Body là JSON UTF-8. Gửi một hay nhiều trường; trường không gửi giữ nguyên. **Trường khác bị từ chối** (400).
- `assetFormId`: chuỗi tối đa 100 ký tự; `""` để xóa ID đã cấp.
- `assetFormStatus`: `true` / `false`. Ghi ID khác rỗng thì máy chủ **tự đặt `false`**; gửi ID kèm `true` bị từ chối.
- `codeChuongTrinh`: sửa Code chương trình, ví dụ `{"codeChuongTrinh": "02_TTDK_01012027"}`. Tối đa 32 ký tự, không để trống (400). Code không được trùng phiếu khác, không phân biệt hoa thường (409).
- Ghi đè giá trị đang có. Gọi lại cùng giá trị là an toàn (`"changed": false`).
- Nếu phiếu đã nạp file, file proxy được đổi tên theo AssetForm ID mới.

```json
{ "ok": true, "changed": true, "soPhieu": 12, "assetFormId": "ET-000123", "assetFormStatus": false, "codeChuongTrinh": "02_TTDK_01012027" }
```

## 4. Ký mỗi lời gọi

Bỏ qua mục này nếu dùng lại `dkps_partner.py`. Viết bằng ngôn ngữ khác thì làm đúng như sau.

**Khóa:** ECDSA **P-256**, tạo trong kho khóa Windows (CNG, *Microsoft Software Key Storage Provider*), **không cho xuất**. Không ghi khóa bí mật ra file, cấu hình hay log.

**Mã máy:** `DKPS1-` + base64url (không `=`) của 64 byte X‖Y khóa công khai (tổng 92 ký tự).
**Ký hiệu máy:** 16 ký tự hex thường đầu của `SHA-256(64 byte khóa công khai)`.

Gửi 3 header:

| Header | Giá trị |
|---|---|
| `X-Device-Id` | ký hiệu máy |
| `X-Timestamp` | giờ Unix, tính bằng giây |
| `X-Signature` | base64url (không `=`) của chữ ký ECDSA-SHA256 |

Chuỗi đem ký gồm đúng 5 dòng, nối bằng `\n`, không có `\n` ở cuối:

```
DKPS1
<METHOD viết hoa>
<đường dẫn kèm query, đúng như khi gửi, ví dụ /api/partner/v1/tickets?assetFormStatus=1>
<X-Timestamp>
<SHA-256 của body, hex chữ thường; không có body thì là SHA-256 của chuỗi rỗng>
```

- Chữ ký dạng **r‖s 64 byte** (IEEE P1363), không phải DER. CNG và .NET trả sẵn dạng này.
- Ký lại cho **mỗi** lần gửi, kể cả khi thử lại: máy chủ từ chối chữ ký đã dùng.
- Đồng hồ lệch quá 5 phút bị từ chối.

Ví dụ C# (.NET trên Windows):

```csharp
var provider = CngProvider.MicrosoftSoftwareKeyStorageProvider;
var key = CngKey.Exists("ten-app", provider)
    ? CngKey.Open("ten-app", provider)
    : CngKey.Create(CngAlgorithm.ECDsaP256, "ten-app", new CngKeyCreationParameters {
          Provider = provider, ExportPolicy = CngExportPolicies.None });
var ecdsa = new ECDsaCng(key);

Func<byte[], string> b64 = b => Convert.ToBase64String(b).TrimEnd('=').Replace('+', '-').Replace('/', '_');
Func<byte[], string> hex = b => BitConverter.ToString(b).Replace("-", "").ToLowerInvariant();
var sha = SHA256.Create();

var xy = key.Export(CngKeyBlobFormat.EccPublicBlob).Skip(8).ToArray();   // bỏ 8 byte đầu mục
var machineCode = "DKPS1-" + b64(xy);
var deviceId = hex(sha.ComputeHash(xy)).Substring(0, 16);

var url = new Uri("http://may-chu:8004/api/partner/v1/tickets/12/assetform");
var body = Encoding.UTF8.GetBytes("{\"assetFormId\":\"ET-000123\",\"assetFormStatus\":false}");
var timestamp = DateTimeOffset.UtcNow.ToUnixTimeSeconds().ToString();
var text = string.Join("\n", "DKPS1", "PATCH", url.PathAndQuery, timestamp, hex(sha.ComputeHash(body)));

var request = new HttpRequestMessage(new HttpMethod("PATCH"), url) { Content = new ByteArrayContent(body) };
request.Content.Headers.ContentType = new MediaTypeHeaderValue("application/json");
request.Headers.Add("X-Device-Id", deviceId);
request.Headers.Add("X-Timestamp", timestamp);
request.Headers.Add("X-Signature", b64(ecdsa.SignData(Encoding.UTF8.GetBytes(text), HashAlgorithmName.SHA256)));
var response = await new HttpClient().SendAsync(request);
```

## 5. Code mẫu Python

Để 2 file trong [`partner`](../partner) cùng một thư mục (Windows, Python 3.8+, không cần cài thêm):

| File | Nội dung |
|---|---|
| `dkps_partner.py` | thư viện: khóa máy, ký, gọi API; chế độ dòng lệnh |
| `dkps_partner_gui.pyw` | giao diện: phiếu chờ cấp ID (tự tải lại), cấp ID, sửa Code chương trình, tìm phiếu, thống kê, xuất CSV |

Trỏ app tới máy chủ bằng biến môi trường `DKPS_URL`, hoặc sửa `DEFAULT_URL` trong `dkps_partner.py`:

```powershell
$env:DKPS_URL = "http://may-chu:8004"
```
```powershell
python dkps_partner.py code
```
```powershell
python dkps_partner.py list --cho-cap-id
```

**Sửa theo ý đối tác:** viết hàm `create_in_etere(ticket)` (tạo hoặc tìm asset trong Etere, trả về AssetForm ID), rồi chạy:

```powershell
python dkps_partner.py watch --write
```

Không có `--write` thì chỉ chạy thử, không ghi. Dùng như thư viện:

```python
from dkps_partner import DkpsClient

client = DkpsClient("http://may-chu:8004")
for t in client.id_requests():
    client.issue(t["soPhieu"], "ET-000123")      # ghi ID, AssetForm Status -> False
done = client.files(review_state="dat")          # thống kê
```

Lệnh khác: `list --missing`, `get 12`, `set 12 --asset-id ET-1`, `set 12 --code 02_TTDK_01012027`, `stats --from 2027-01-01 --to 2027-01-31`.

## 6. Mã lỗi

Lỗi trả về dạng `{"detail": "mô tả"}`.

| HTTP | Nguyên nhân | Nên làm |
|---|---|---|
| 400 / 422 | tham số hoặc dữ liệu sai | sửa theo mô tả, không thử lại |
| 401 `Thiếu chữ ký của máy` | thiếu một trong 3 header | kiểm tra mã nguồn |
| 401 `Máy này chưa được đăng ký hoặc đã bị gỡ` | chưa đăng ký, đã gỡ, sai `X-Device-Id` | hiện mã máy, nhờ MOD đăng ký |
| 401 `Giờ trên máy lệch quá 5 phút…` | đồng hồ sai | chỉnh giờ Windows |
| 401 `Chữ ký không hợp lệ` | chuỗi ký khác lời gọi thực, chữ ký dạng DER, hoặc gửi lại chữ ký cũ | xem mục 4 |
| 404 | không có phiếu | bỏ qua |
| 409 | Code chương trình đã dùng ở phiếu khác | đổi code khác |
| 413 | body quá lớn | chỉ gửi các trường ở mục 3.3 |
| 500, 502, 503 | lỗi tạm thời | thử lại sau, giãn dần |

## 7. Lưu ý an toàn

- API chạy trên **HTTP nội bộ**: chữ ký chống giả mạo máy và gửi lại lời gọi, nhưng **không mã hóa** dữ liệu trên đường truyền. Chỉ dùng trong mạng nội bộ; nếu đi qua mạng khác thì đặt app sau HTTPS.
- Ai ngồi vào đúng máy, đúng tài khoản Windows thì dùng được app đối tác: đặt mật khẩu Windows và khóa màn hình.

## 8. Kiểm tra trước khi dùng thật

Lời gọi **ghi vào dữ liệu thật**: hỏi quản trị phiếu nào được dùng để thử.

- [ ] *Ký hiệu máy* trên app trùng cột *Ký hiệu* trên web.
- [ ] Thư ký bấm *Cấp ID Etere*, app thấy phiếu trong danh sách chờ.
- [ ] Ghi ID xong: trang phiếu tự hiện đúng ID (không cần F5), AssetForm Status = False, phiếu rời danh sách chờ.
- [ ] Chép app sang máy chưa đăng ký thì bị từ chối.
- [ ] Nhờ MOD gỡ máy: app báo lỗi rõ ràng, không treo.
