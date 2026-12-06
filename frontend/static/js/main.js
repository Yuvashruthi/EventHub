/* EventHub client-side interactions */
(function () {
  'use strict';

  const csrf = () => document.querySelector('meta[name="csrf-token"]').content;

  function toast(message, type) {
    const box = document.getElementById('toastBox');
    const el = document.createElement('div');
    el.className = 'toast align-items-center text-bg-' + (type || 'dark') + ' border-0';
    el.setAttribute('role', 'status');
    el.innerHTML = '<div class="d-flex"><div class="toast-body"></div>' +
      '<button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Close"></button></div>';
    el.querySelector('.toast-body').textContent = message;
    box.appendChild(el);
    const t = new bootstrap.Toast(el, { delay: 2500 });
    t.show();
    el.addEventListener('hidden.bs.toast', () => el.remove());
  }

  async function postToggle(btn) {
    btn.disabled = true;
    try {
      const res = await fetch(btn.dataset.url, {
        method: 'POST',
        headers: { 'X-CSRFToken': csrf(), 'X-Requested-With': 'fetch' },
        credentials: 'same-origin'
      });
      if (res.status === 401) {
        const data = await res.json();
        window.location.href = data.login_url + '?next=' + encodeURIComponent(window.location.pathname);
        return null;
      }
      if (!res.ok) throw new Error('Request failed');
      return await res.json();
    } catch (err) {
      toast('Something went wrong. Please try again.', 'danger');
      return null;
    } finally {
      btn.disabled = false;
    }
  }

  document.addEventListener('click', async function (e) {
    const like = e.target.closest('.like-btn');
    const save = e.target.closest('.save-btn');
    const share = e.target.closest('.share-btn');

    if (like) {
      const data = await postToggle(like);
      if (!data) return;
      like.classList.toggle('active', data.active);
      like.querySelector('i').className = 'bi ' + (data.active ? 'bi-heart-fill' : 'bi-heart');
      like.querySelector('.count').textContent = data.count;
    } else if (save) {
      const data = await postToggle(save);
      if (!data) return;
      save.classList.toggle('active', data.active);
      save.querySelector('i').className = 'bi ' + (data.active ? 'bi-bookmark-fill' : 'bi-bookmark');
      const label = save.querySelector('.label');
      if (label) label.textContent = data.active ? 'Saved' : 'Save';
      toast(data.active ? 'Saved to your events' : 'Removed from saved', 'dark');
    } else if (share) {
      const url = share.dataset.url, title = share.dataset.title;
      if (navigator.share) {
        try { await navigator.share({ title: title, text: 'Check out this event on EventHub: ' + title, url: url }); } catch (_) { /* cancelled */ }
      } else {
        try { await navigator.clipboard.writeText(url); toast('Event link copied to clipboard', 'success'); }
        catch (_) { window.prompt('Copy this link:', url); }
      }
    }
  });

  // Confirm dialogs for destructive forms
  document.querySelectorAll('form[data-confirm]').forEach(function (form) {
    form.addEventListener('submit', function (ev) {
      if (!window.confirm(form.dataset.confirm)) ev.preventDefault();
    });
  });

  // Event form: poster preview + mode toggle
  const poster = document.getElementById('poster');
  if (poster) {
    poster.addEventListener('change', function () {
      const file = poster.files[0];
      const box = document.getElementById('posterPreview');
      const img = document.getElementById('posterImg');
      if (!file) return;
      if (file.size > 5 * 1024 * 1024) {
        toast('Poster must be 5 MB or smaller.', 'danger');
        poster.value = '';
        return;
      }
      img.src = URL.createObjectURL(file);
      box.classList.remove('d-none');
    });
  }
  const mode = document.getElementById('mode');
  if (mode) {
    const venue = document.getElementById('venueGroup');
    const link = document.getElementById('linkGroup');
    const sync = function () {
      venue.style.display = mode.value === 'online' ? 'none' : '';
      link.style.display = mode.value === 'offline' ? 'none' : '';
    };
    mode.addEventListener('change', sync);
    sync();
  }

  // Keep date range filters consistent
  const from = document.getElementById('f-from'), to = document.getElementById('f-to');
  if (from && to) {
    from.addEventListener('change', function () { to.min = from.value; });
  }
})();
