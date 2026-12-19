(() => {
  const menu = document.querySelector('.eyp-nav details');
  if (menu) {
    document.addEventListener('click', e => { if (!menu.contains(e.target)) menu.open = false; });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') menu.open = false; });
    const current = [...document.querySelectorAll('.eyp-nav > a')].reverse()
      .find(a => location.pathname.startsWith(a.pathname));
    current?.setAttribute('aria-current', 'page');
  }
  const search = document.querySelector("#searchbar");
  if (search) {
    search.placeholder = document.body.classList.contains("model-arac") ? "Model veya plaka" : "Kayıtlarda ara";
    search.setAttribute("aria-label", search.placeholder);
  }
  const filters = document.querySelector('#changelist-filter');
  if (filters) {
    const toggle = document.createElement('button');
    toggle.type = 'button';
    toggle.className = 'button filter-toggle';
    toggle.setAttribute('aria-controls', filters.id);
    function show(open) {
      filters.hidden = !open;
      toggle.setAttribute('aria-expanded', String(open));
      toggle.textContent = open ? "Kapat" : "Filtreler";
    }
    show(!!filters.querySelector('#changelist-filter-clear'));
    toggle.onclick = () => show(filters.hidden);
    const toolbar = document.querySelector('#toolbar');
    if (toolbar) toolbar.append(toggle);
    else document.querySelector('#changelist').before(toggle);
  }
  const table = document.querySelector('#result_list');
  if (!table) return;
  const labels = [...table.querySelectorAll('thead th')].map(th => th.textContent.trim());
  for (const row of table.tBodies[0].rows) {
    [...row.cells].forEach((cell,i) => cell.dataset.label = labels[i] || '');
  }
})();

(() => {
  const root = document.documentElement;
  const button = document.getElementById('night-switch');
  const preference = matchMedia('(prefers-color-scheme: dark)');
  function updateTheme() {
    const night = root.dataset.theme === 'dark' ||
      (root.dataset.theme !== 'light' && preference.matches);
    root.classList.toggle('night', night);
    if (button) {
      button.hidden = false;
      button.setAttribute('aria-pressed', String(night));
      button.textContent = night ? '☀ Gündüz modu' : '☾ Gece modu';
    }
  }
  button?.addEventListener('click', () => {
    root.dataset.theme = root.classList.contains('night') ? 'light' : 'dark';
    updateTheme();
    try { localStorage.setItem('theme', root.dataset.theme); } catch {}
  });
  preference.addEventListener('change', updateTheme);
  updateTheme();
})();
