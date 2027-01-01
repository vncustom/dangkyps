// Tu hien AssetForm ID khi doi tac cap, khong can F5. Cap nhat tai cho nen noi dung dang go khong bi mat.
// Phan tu co data-waiting="<so phieu>" la phieu dang cho (o trong danh sach, hoac khung thong bao tren phieu).
(function () {
  const EVERY_MS = 5000;
  let timer = null;
  let busy = false;

  function showInList(cell, t) {
    cell.textContent = t.assetFormId;
  }

  function showInForm(note, t) {
    const form = note.closest('form');
    const input = form.assetform_id, loaded = form.assetform_id_loaded;
    form.querySelector('#assetform-status').value = 'False';
    const code = form.code_chuong_trinh, codeLoaded = form.code_chuong_trinh_loaded;
    if (code.value.trim() === codeLoaded.value.trim()) code.value = codeLoaded.value = t.codeChuongTrinh;
    if (!t.assetFormId) {   // doi tac bo yeu cau ma khong cap ID
      form.querySelector('#request-etere').disabled = false;
      note.textContent = 'Đối tác đã bỏ yêu cầu cấp ID. Có thể bấm Cấp ID Etere lại.';
      return;
    }
    if (input.value.trim() === loaded.value.trim()) {
      input.value = loaded.value = t.assetFormId;
      note.className = 'span-3 alert ok';
      note.textContent = `Đã được cấp AssetForm ID: ${t.assetFormId}`;
    } else {   // thu ky dang tu go ID khac: khong ghi de
      note.textContent = `Đối tác vừa cấp ID ${t.assetFormId}, nhưng ô AssetForm ID đang có nội dung bạn gõ. Bấm Cập nhật sẽ lấy nội dung bạn gõ.`;
    }
  }

  async function check() {
    if (busy) return;
    clearTimeout(timer);
    const waiting = [...document.querySelectorAll('[data-waiting]')];
    if (!waiting.length) return;
    busy = true;
    if (!document.hidden) {
      try {
        const query = waiting.map((el) => 'so=' + encodeURIComponent(el.dataset.waiting)).join('&');
        const r = await fetch('/api/tickets/assetform-status?' + query, { cache: 'no-store' });
        if (r.ok) {
          const data = await r.json();
          waiting.forEach((el) => {
            const t = data[el.dataset.waiting];
            if (!t || t.waiting) return;
            delete el.dataset.waiting;
            (el.tagName === 'TD' ? showInList : showInForm)(el, t);
          });
        }
      } catch (e) { /* mat mang tam thoi: lan sau hoi lai */ }
    }
    busy = false;
    timer = setTimeout(check, EVERY_MS);
  }

  document.addEventListener('visibilitychange', () => { if (!document.hidden) check(); });
  timer = setTimeout(check, EVERY_MS);
})();
