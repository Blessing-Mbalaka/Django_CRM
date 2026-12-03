(() => {
  'use strict';
  document.addEventListener('click', (event) => {
    const trigger = event.target.closest('[data-mentor-dialog]');
    if (trigger) {
      const dialog = document.getElementById(trigger.dataset.mentorDialog);
      if (dialog && !dialog.open) dialog.showModal();
    }
    if (event.target.matches('dialog.mentor-dialog')) {
      const bounds = event.target.getBoundingClientRect();
      if (event.clientX < bounds.left || event.clientX > bounds.right ||
          event.clientY < bounds.top || event.clientY > bounds.bottom) event.target.close();
    }
  });
})();
