(() => {
  'use strict';
  const bell = document.querySelector('#funding-notifications');
  const views = document.querySelector('.funding-views');
  const mobile = window.matchMedia('(max-width:620px)');
  function setActiveView() {
    if (!views) return;
    const active = views.dataset.viewMode === 'auto' ? (mobile.matches ? 'tiles' : 'table') : views.dataset.viewMode;
    document.querySelectorAll('[data-funding-view-link]').forEach(link => {
      if (link.dataset.fundingViewLink === active) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
  }
  setActiveView();
  mobile.addEventListener('change', setActiveView);
  let queue = Promise.resolve();
  const pending = new Set();
  function markViewed(element) {
    const item = element.closest('[data-funding-opportunity]');
    if (!item || !item.querySelector('[data-funding-new]:not([hidden])')) return;
    const id = item.dataset.fundingOpportunity;
    if (pending.has(id)) return;
    pending.add(id);
    queue = queue.then(async () => {
      try {
        const csrf = document.querySelector('input[name="csrfmiddlewaretoken"]')?.value;
        const response = await fetch(item.dataset.fundingReadUrl, {
          method:'POST', credentials:'same-origin', keepalive:true,
          headers:{'X-CSRFToken':csrf || '', 'Accept':'application/json'}
        });
        if (!response.ok) return;
        const data = await response.json();
        document.querySelectorAll(`[data-funding-opportunity="${id}"] [data-funding-new]`).forEach(badge => { badge.hidden = true; });
        document.querySelectorAll(`[data-funding-notification="${id}"]`).forEach(link => link.remove());
        if (bell) {
          const count = bell.querySelector('.funding-notification-count');
          count.textContent = data.unread_count;
          count.hidden = !data.unread_count;
          bell.querySelector('summary').setAttribute('aria-label', `Funding and tender notifications: ${data.unread_count} unread`);
          bell.querySelector('[data-funding-unread-total]').textContent = `${data.unread_count} new`;
          bell.querySelector('.funding-notification-empty').hidden = Boolean(data.unread_count);
        }
      } catch (_) {
        // Retain the badge if saving fails; the next view can retry.
      } finally {
        pending.delete(id);
      }
    });
  }
  document.addEventListener('toggle', event => {
    if (event.target.matches('details[data-funding-read-details]') && event.target.open) markViewed(event.target);
  }, true);
  document.addEventListener('click', event => {
    const notice = event.target.closest('[data-funding-open-notice]');
    if (notice) markViewed(notice);
    if (bell && !bell.contains(event.target)) bell.open = false;
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && bell?.open) { bell.open = false; bell.querySelector('summary').focus(); }
  });
})();
