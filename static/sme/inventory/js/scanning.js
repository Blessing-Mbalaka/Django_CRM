(() => {
  document.querySelector('[data-print-label]')?.addEventListener('click', () => window.print());
  const dialog = document.getElementById('scan-action-dialog');
  if (!dialog) return;
  const form = document.getElementById('scan-action-form');
  const action = form.elements.action;
  const invoice = form.elements.create_invoice;
  let submitting = false;
  function update() {
    const sale = action.value === 'sale';
    const transfer = action.value === 'transfer';
    form.querySelectorAll('[data-sale-field]').forEach(el => { el.hidden = !sale; });
    form.querySelectorAll('[data-invoice-field]').forEach(el => { el.hidden = !(sale && invoice?.checked); });
    form.querySelectorAll('[data-transfer-field]').forEach(el => { el.hidden = !transfer; });
    document.getElementById('scan-confirm-button').textContent = sale ? 'Confirm sale' : transfer ? 'Confirm transfer' : 'Confirm stock out';
    document.getElementById('scan-confirm-summary').textContent = sale
      ? `Confirming records the sale and removes stock${invoice?.checked ? ', then issues an invoice' : ''}. Payment is recorded separately.`
      : transfer ? 'Confirming moves this quantity between locations. Your total stock value stays the same.'
      : 'Confirming removes this quantity and records the reason, with accounting entries when accounts are configured.';
  }
  function open() { if (!dialog.open) dialog.showModal(); }
  document.querySelectorAll('[data-open-scan]').forEach(el => el.addEventListener('click', open));
  document.querySelectorAll('[data-close-scan]').forEach(el => el.addEventListener('click', () => { if (!submitting) dialog.close(); }));
  dialog.addEventListener('cancel', event => { if (submitting) event.preventDefault(); });
  action.addEventListener('change', update);
  invoice?.addEventListener('change', update);
  form.addEventListener('submit', event => {
    if (submitting) { event.preventDefault(); return; }
    submitting = true;
    const button = document.getElementById('scan-confirm-button');
    button.disabled = true;
    button.textContent = 'Recording…';
    form.setAttribute('aria-busy', 'true');
  });
  window.addEventListener('pageshow', event => { if (event.persisted) { submitting = false; document.getElementById('scan-confirm-button').disabled = false; form.removeAttribute('aria-busy'); update(); } });
  update();
  if (dialog.hasAttribute('data-auto-open')) open();
})();
