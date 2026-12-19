(() => {
  const banner = document.getElementById('payment-update')
  let page = document.querySelector('[data-version]')
  let pending = false, stopped = false, offline = false, selected = null
  function show(message) {
    banner.textContent = message
    banner.hidden = !message
  }
  function bindForm() {
    const input = page.querySelector('#id_belge')
    if (!input) return
    input.accept = 'image/jpeg,image/png'
    if (selected) {
      input.replaceWith(selected)
      page.querySelector('#filename').textContent = selected.files[0].name
    }
  }
  bindForm()
  document.addEventListener('change', event => {
    if (event.target.id !== 'id_belge') return
    selected = event.target.files.length ? event.target : null
    page.querySelector('#filename').textContent = selected?.files[0].name || 'Dekont dosyasını seçin'
  })
  document.addEventListener('click', async event => {
    const button = event.target.closest('.transfer button')
    if (!button) return
    const row = button.parentElement
    const value = row.querySelector('b')
    const notice = page.querySelector('.transfer output')
    try {
      await navigator.clipboard.writeText(value.dataset.amount || value.textContent)
      notice.textContent = row.querySelector('small').textContent + ' kopyalandı.'
    } catch {
      window.getSelection().selectAllChildren(value)
      notice.textContent = 'Pano erişimi yok. Seçili metni elle kopyalayın.'
    }
  })
  async function refresh() {
    if (pending || document.hidden || stopped) return
    pending = true
    const controller = new AbortController()
    const timeout = setTimeout(() => controller.abort(), 8000)
    try {
      const response = await fetch(location.href, {
        cache:'no-store', signal:controller.signal, headers:{'X-Payment-Version':page.dataset.version}
      })
      if (response.status === 404 || response.status === 410) {
        stopped = true
        selected = null
        page.remove()
        show('Bu bağlantı artık geçerli değil. Ödeme yapmayın. Güncel bilgi için ekibimizle iletişime geçin.')
        return
      }
      if (!response.ok) throw Error()
      if (offline) show('')
      offline = false
      if (response.status === 204) return
      if (page.classList.contains('journey')) {
        location.replace(response.url)
        return
      }
      const doc = new DOMParser().parseFromString(await response.text(), 'text/html')
      const next = doc.querySelector('.payment-page[data-version]')
      if (!next) throw Error()
      const transfer = root => root.querySelector('.transfer')?.textContent
      const changed = transfer(page) !== transfer(next)
      page.replaceWith(next)
      page = next
      bindForm()
      document.querySelector('.wa-help')?.remove()
      const help = doc.querySelector('.wa-help')
      if (help) document.body.append(help)
      show(changed && transfer(next)
        ? 'Ödeme bilgileri güncellendi. Havale öncesinde alıcıyı, IBAN’ı ve tutarı tekrar kontrol edin.'
        : 'Rezervasyon bilgileri güncellendi.')
    } catch {
      offline = true
      show('Güncel bilgiler alınamadı. Ödeme yapmadan önce bağlantının yenilenmesini bekleyin.')
    } finally {
      clearTimeout(timeout)
      pending = false
    }
  }
  setInterval(refresh, 2000)
  document.addEventListener('visibilitychange', refresh)
  window.addEventListener('online', refresh)
  window.addEventListener('pageshow', event => { if (event.persisted) refresh() })
})()
