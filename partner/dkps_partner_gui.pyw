#!/usr/bin/env python3
"""Giao diện mẫu cho đối tác: xem phiếu chờ cấp ID, cấp AssetForm ID, sửa Code chương trình, tra phiếu,
thống kê, xuất CSV.

Chạy: bấm đúp file này, hoặc: python dkps_partner_gui.pyw
Cần Windows + Python 3.8+ (bộ cài python.org đã có Tkinter) và file dkps_partner.py cùng thư mục.
"""
import csv
import os
import queue
import sys
import threading
import tkinter as tk
from datetime import date
from tkinter import filedialog, messagebox, ttk

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import dkps_partner as api  # noqa: E402

REFRESH_MS = 20_000   # tự tải lại danh sách chờ cấp ID
STATE = {"chua": "Chưa duyệt", "dat": "Đạt", "khong_dat": "Không đạt"}

# (tiêu đề, độ rộng, cách lấy giá trị từ phiếu)
COLUMNS = [
    ("Số phiếu", 70, lambda t: t["soPhieu"]),
    ("Chờ cấp ID", 80, lambda t: "Đang chờ" if t["assetFormStatus"] else ""),
    ("AssetForm ID", 110, lambda t: t["assetFormId"]),
    ("Ngày phát", 85, lambda t: "/".join(reversed(t["ngayPhatSong"].split("-")))),
    ("Kênh", 65, lambda t: t["kenh"]),
    ("Tên chương trình", 260, lambda t: t["tenChuongTrinh"]),
    ("Code chương trình", 170, lambda t: t.get("codeChuongTrinh", "")),
    ("Thể loại", 70, lambda t: t["theLoai"]),
    ("Đơn vị", 150, lambda t: t["donVi"]),
    ("Định dạng", 70, lambda t: (t["file"] or {}).get("videoFormat", "")),
    ("Duyệt", 90, lambda t: STATE.get((t["file"] or {}).get("reviewState"), "")),
    ("File", 260, lambda t: (t["file"] or {}).get("fileName", "")),
    ("MD5", 230, lambda t: (t["file"] or {}).get("md5", "")),
]


def clean(value):
    """Chặn Excel hiểu nội dung là công thức khi mở file CSV."""
    text = " ".join(str(value).split())
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


class App:
    def __init__(self, root):
        self.root = root
        self.tickets = {}
        self.busy = False
        self.mode = "waiting"
        root.title("Đối tác – Đăng ký Phát sóng TTPHTL")
        root.geometry("1100x620")

        self.v_url = tk.StringVar(value=os.environ.get("DKPS_URL") or api.DEFAULT_URL)
        self.v_from = tk.StringVar(value=date.today().isoformat())
        self.v_to = tk.StringVar(value=date.today().isoformat())
        self.v_asset = tk.StringVar()
        self.v_code = tk.StringVar()
        self.status = tk.StringVar()

        top = ttk.Frame(root, padding=8)
        top.pack(fill="x")
        ttk.Label(top, text="Địa chỉ").pack(side="left")
        ttk.Entry(top, textvariable=self.v_url, width=34).pack(side="left", padx=4)
        ttk.Button(top, text="Sao chép mã máy", command=self.copy_code).pack(side="left", padx=4)

        bar = ttk.Frame(root, padding=(8, 0))
        bar.pack(fill="x")
        ttk.Button(bar, text="Phiếu chờ cấp ID", command=self.load_waiting).pack(side="left")
        ttk.Label(bar, text="Phát sóng từ").pack(side="left", padx=(16, 4))
        ttk.Entry(bar, textvariable=self.v_from, width=11).pack(side="left")
        ttk.Label(bar, text="đến").pack(side="left", padx=4)
        ttk.Entry(bar, textvariable=self.v_to, width=11).pack(side="left")
        ttk.Button(bar, text="Tìm phiếu", command=self.search).pack(side="left", padx=4)
        ttk.Button(bar, text="Thống kê", command=self.show_stats).pack(side="left", padx=4)
        ttk.Button(bar, text="Xuất CSV…", command=self.export).pack(side="left", padx=4)

        table = ttk.Frame(root, padding=8)
        table.pack(fill="both", expand=True)
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=[c[0] for c in COLUMNS], show="headings", selectmode="browse")
        for name, width, _ in COLUMNS:
            self.tree.heading(name, text=name, anchor="w")
            self.tree.column(name, width=width, stretch=False, anchor="w")
        ys = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        xs = ttk.Scrollbar(table, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.on_select())

        give = ttk.Frame(root, padding=(8, 0))
        give.pack(fill="x")
        ttk.Label(give, text="AssetForm ID cho phiếu đang chọn").pack(side="left")
        entry = ttk.Entry(give, textvariable=self.v_asset, width=30)
        entry.pack(side="left", padx=4)
        entry.bind("<Return>", lambda e: self.issue())
        ttk.Button(give, text="Cấp ID", command=self.issue).pack(side="left")
        ttk.Label(give, text="Code chương trình").pack(side="left", padx=(16, 0))
        code_entry = ttk.Entry(give, textvariable=self.v_code, width=36)
        code_entry.pack(side="left", padx=4)
        code_entry.bind("<Return>", lambda e: self.save_code())
        ttk.Button(give, text="Lưu code", command=self.save_code).pack(side="left")
        ttk.Label(root, textvariable=self.status, padding=8, anchor="w").pack(fill="x")

        if self.has_key():
            self.load_waiting()
        else:
            self.status.set("Máy chưa có mã. Bấm 'Sao chép mã máy' và gửi cho MOD để đăng ký.")
        root.after(REFRESH_MS, self.auto_refresh)

    def has_key(self):
        try:
            return api.device_id() is not None
        except api.DkpsError as e:
            self.status.set(f"Lỗi: {e}")
            return False

    def run_bg(self, work, done, quiet=False):
        """Gọi work(client) ở luồng phụ để cửa sổ không bị đứng; kết quả xử lý ở luồng giao diện."""
        if self.busy:
            return
        try:  # Tkinter chỉ được đọc từ luồng giao diện nên tạo client ở đây
            client = api.DkpsClient(self.v_url.get().strip(), retries=1)
        except api.DkpsError as e:
            self.status.set(f"Lỗi: {e}")
            return
        self.busy = True
        result = queue.Queue()

        def target():
            try:
                result.put((True, work(client)))
            except Exception as e:  # mọi lỗi đều phải hiện cho người dùng
                result.put((False, e))

        def poll():
            try:
                ok, value = result.get_nowait()
            except queue.Empty:
                self.root.after(100, poll)
                return
            self.busy = False
            if ok:
                done(value)
            else:
                self.status.set(f"Lỗi: {value}")
                if not quiet:
                    messagebox.showerror("Lỗi", str(value), parent=self.root)

        threading.Thread(target=target, daemon=True).start()
        poll()

    def fill(self, tickets):
        keep = self.tree.selection()
        # ô Code chưa bị sửa thì sau khi tải lại phải theo giá trị mới trên phiếu, tránh lưu đè bằng giá trị cũ
        old = self.tickets.get(keep[0], {}).get("codeChuongTrinh", "") if keep else ""
        if keep and self.v_code.get() == old:
            new = next((t.get("codeChuongTrinh", "") for t in tickets if str(t["soPhieu"]) == keep[0]), old)
            self.v_code.set(new)
        self.tickets = {str(t["soPhieu"]): t for t in tickets}
        self.tree.delete(*self.tree.get_children())
        for iid, t in self.tickets.items():
            self.tree.insert("", "end", iid=iid, values=[get(t) for _, _, get in COLUMNS])
        if keep and keep[0] in self.tickets:
            self.tree.selection_set(keep[0])

    def on_select(self):
        sel = self.tree.selection()
        # tự tải lại giữ nguyên dòng đang chọn thì không xóa chữ đang gõ
        if sel and sel[0] != getattr(self, "selected_iid", None):
            self.v_asset.set(self.tickets[sel[0]]["assetFormId"])
            self.v_code.set(self.tickets[sel[0]].get("codeChuongTrinh", ""))
        self.selected_iid = sel[0] if sel else None

    def load_waiting(self, quiet=False):
        def done(tickets):
            self.mode = "waiting"
            self.fill(tickets)
            self.status.set(f"{len(tickets)} phiếu đang chờ cấp ID (tự tải lại mỗi {REFRESH_MS // 1000} giây).")

        self.run_bg(lambda client: client.id_requests(), done, quiet)

    def auto_refresh(self):
        if self.mode == "waiting" and self.has_key():
            self.load_waiting(quiet=True)
        self.root.after(REFRESH_MS, self.auto_refresh)

    def search(self):
        date_from, date_to = self.v_from.get().strip(), self.v_to.get().strip()

        def done(tickets):
            self.mode = "search"
            self.fill(tickets)
            self.status.set(f"Tìm thấy {len(tickets)} phiếu.")

        self.run_bg(lambda client: client.tickets(date_from=date_from, date_to=date_to), done)

    def show_stats(self):
        date_from, date_to = self.v_from.get().strip(), self.v_to.get().strip()

        def done(s):
            line = lambda d: ", ".join(f"{STATE.get(k, k)}: {v}" for k, v in d.items()) or "(không có)"
            t, f = s["tickets"], s["files"]
            messagebox.showinfo(
                "Thống kê",
                f"Phiếu phát sóng {date_from} → {date_to}: {t['total']}\n"
                f"  Đang chờ cấp ID: {t['waitingForId']}; chưa có ID: {t['withoutId']}\n"
                f"  Theo kênh: {line(t['byChannel'])}\n  Theo thể loại: {line(t['byGenre'])}\n\n"
                f"File upload trong khoảng ngày: {f['total']}\n"
                f"  Tình trạng duyệt: {line(f['byReviewState'])}\n  Định dạng: {line(f['byFormat'])}\n"
                f"  Đơn vị: {line(f['byUnit'])}",
                parent=self.root,
            )

        self.run_bg(lambda client: api.stats(client, date_from, date_to), done)

    def issue(self):
        sel = self.tree.selection()
        asset_id = self.v_asset.get().strip()
        if not sel or not asset_id:
            self.status.set("Chọn một phiếu và nhập AssetForm ID.")
            return
        ticket = self.tickets[sel[0]]
        if ticket["assetFormId"] and ticket["assetFormId"] != asset_id and not messagebox.askyesno(
            "Ghi đè", f"Phiếu {ticket['soPhieu']} đã có ID {ticket['assetFormId']}. Ghi đè bằng {asset_id}?", parent=self.root
        ):
            return

        def done(saved):
            ticket["assetFormId"], ticket["assetFormStatus"] = saved["assetFormId"], saved["assetFormStatus"]
            if self.mode == "waiting":
                self.tickets.pop(sel[0], None)
                self.tree.delete(sel[0])
                self.v_asset.set("")
                self.v_code.set("")
            else:
                self.tree.item(sel[0], values=[get(ticket) for _, _, get in COLUMNS])
            self.status.set(f"Đã cấp {asset_id} cho phiếu {ticket['soPhieu']}.")

        self.run_bg(lambda client: client.issue(ticket["soPhieu"], asset_id), done)

    def save_code(self):
        sel = self.tree.selection()
        code = self.v_code.get().strip()
        if not sel or not code:
            self.status.set("Chọn một phiếu và nhập Code chương trình.")
            return
        ticket = self.tickets[sel[0]]
        if code == ticket.get("codeChuongTrinh", ""):
            self.status.set("Code chương trình không đổi.")
            return

        def done(saved):
            ticket["codeChuongTrinh"] = saved["codeChuongTrinh"]
            if self.tree.exists(sel[0]):
                self.tree.item(sel[0], values=[get(ticket) for _, _, get in COLUMNS])
            self.status.set(f"Đã đổi Code chương trình của phiếu {ticket['soPhieu']} thành {code}.")

        self.run_bg(lambda client: client.write(ticket["soPhieu"], code=code), done)

    def export(self):
        if not self.tickets:
            self.status.set("Chưa có phiếu nào để xuất.")
            return
        path = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".csv", filetypes=[("CSV (Excel)", "*.csv")],
            initialfile=f"phieu_{date.today().isoformat()}.csv",
        )
        if not path:
            return
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                out = csv.writer(f)
                out.writerow([c[0] for c in COLUMNS])
                out.writerows([clean(get(t)) for _, _, get in COLUMNS] for t in self.tickets.values())
        except OSError as e:
            messagebox.showerror("Xuất CSV", f"Không ghi được file: {e}", parent=self.root)
            return
        self.status.set(f"Đã xuất {len(self.tickets)} phiếu ra {path}")

    def copy_code(self):
        try:
            code = api.machine_code()
        except api.DkpsError as e:
            messagebox.showerror("Lỗi", str(e), parent=self.root)
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(code)
        self.root.update()  # giữ nội dung trong clipboard kể cả khi đóng app
        messagebox.showinfo(
            "Mã máy", f"Đã sao chép. Gửi cho MOD để đăng ký (mã này không phải mật khẩu):\n\n{code}\n\n"
                      f"Ký hiệu máy: {api.device_id()}", parent=self.root)


def main():
    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # chữ không bị nhòe khi phóng to màn hình
        except (AttributeError, OSError):
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
