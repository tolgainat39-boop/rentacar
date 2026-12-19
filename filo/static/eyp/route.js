(() => {
  const panel = document.querySelector('.route-panel')
  const data = JSON.parse(document.getElementById('route-data')?.textContent || 'null')
  if (panel.dataset.watch) {
    setInterval(async () => {
      if (document.hidden) return
      try {
        const response = await fetch('?tracking=1', {cache:'no-store'})
        if (response.status === 404) return location.reload()
        if (response.ok) {
          const latest = await response.json()
          if (latest.state !== data.state || (data.route && latest.revision !== data.revision)) location.reload()
        }
      } catch { /* Retry on the next tick. */ }
    }, data.route ? 5000 : 30000)
  }
  const info = document.getElementById('route-info')
  if (!info) return
  const enabled = document.getElementById('simulate')
  if (!window.L) {
    info.textContent = 'Harita yüklenemedi.'
    if (enabled) enabled.disabled = true
    return
  }
  const map = L.map('delivery-map', {scrollWheelZoom:false}).setView([39,35],5)
  const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    maxZoom:19, referrerPolicy:'origin', attribution:'© <a href="https://www.openstreetmap.org/copyright" rel="noreferrer">OpenStreetMap</a> · OSRM'
  }).addTo(map)
  tiles.once('tileerror', () => {
    const warning = document.createElement('p')
    warning.textContent = 'Harita görüntüsü eksik olabilir. İnternet bağlantınızı kontrol edip sayfayı yenileyin.'
    info.after(warning)
  })
  const layers = L.layerGroup().addTo(map)
  function pin(point, html, car=false) {
    const icon = L.divIcon({className:'route-pin'+(car?' car-pin':''), html, iconSize:car?[36,36]:[26,26]})
    return L.marker(point,{icon,zIndexOffset:car?500:0}).addTo(layers)
  }
  function draw(route) {
    const path = L.polyline(route.line,{weight:5,color:'#3365cf'}).addTo(layers)
    map.fitBounds(path.getBounds(),{paddingTopLeft:[64,105],paddingBottomRight:[64,40],maxZoom:16})
    return (route.meters/1000).toLocaleString('tr-TR',{maximumFractionDigits:1})+' km · '+Math.ceil(route.seconds/60)+' dk tahmini sürüş'
  }
  if (enabled) {
    const planner = document.getElementById('planner')
    const plan = document.getElementById('plan')
    const calculate = document.getElementById('get-plan')
    const preset = JSON.parse(document.getElementById('default-origin').textContent)
    const label = document.getElementById('origin-label')
    let automatic = false
    let points = []
    const destinationLabel = document.getElementById('destination-label')
    const changeDestination = document.getElementById('manual-destination')
    async function findDestination() {
      const selection = points
      destinationLabel.textContent = 'B · Adres aranıyor…'
      try {
        const response = await fetch(panel.dataset.destination, {method:'POST',
          headers:{'X-CSRFToken':enabled.form.elements.csrfmiddlewaretoken.value}})
        if (!response.ok) throw Error()
        const result = await response.json()
        if (selection !== points || points.length !== 1) return
        if (!result.point) {
          destinationLabel.textContent = 'Adres eşleşmedi. Haritadan varışı seçin.'
          return
        }
        points.push(result.point)
        pin(result.point, 'B')
        map.fitBounds(points, {padding:[40,60],maxZoom:16,animate:false})
        destinationLabel.textContent = 'B · ' + result.label + ' · Teslim noktasını kontrol edin.'
        info.textContent = 'Rotayı hesaplayın veya haritadan varışı değiştirin.'
        calculate.disabled = false
      } catch {
        if (selection === points && points.length === 1)
          destinationLabel.textContent = 'Adres servisine ulaşılamadı. Haritadan varışı seçin.'
      }
    }
    changeDestination.onclick = () => {
      points = points.slice(0,1)
      plan.value = ''
      calculate.disabled = true
      layers.clearLayers()
      if (points.length) pin(points[0], 'A')
      destinationLabel.textContent = 'Manuel varış'
      info.textContent = 'B · Teslim noktasını seçin.'
    }
    function reset(usePreset = true) {
      destinationLabel.textContent = ''
      automatic = Boolean(usePreset && preset)
      points = []
      layers.clearLayers()
      plan.value = ''
      calculate.disabled = true
      label.textContent = automatic ? 'Otomatik çıkış · ' + preset.name : 'Manuel çıkış'
      changeDestination.disabled = !automatic
      if (automatic) {
        points.push(preset.point)
        pin(preset.point, 'A')
        map.setView(preset.point, 10, {animate:false})
        info.textContent = 'B · Haritadan da seçim yapabilirsiniz.'
        if (enabled.checked) findDestination()
      } else {
        info.textContent = 'A · Çıkış noktasını seçin.'
      }
    }
    enabled.onchange = () => {
      planner.hidden = !enabled.checked
      map.invalidateSize()
      reset()
    }
    enabled.onchange()
    document.getElementById('reset-plan').onclick = () => reset()
    document.getElementById('manual-origin')?.addEventListener('click', () => reset(false))
    map.on('click', ({latlng}) => {
      if (points.length >= 2) return
      if (points.length) destinationLabel.textContent = 'B · Manuel varış'
      changeDestination.disabled = false
      points.push([latlng.lat,latlng.lng])
      pin(latlng, points.length === 1 ? 'A':'B')
      calculate.disabled = points.length !== 2
      if (points.length === 1) findDestination()
      info.textContent = calculate.disabled ? 'B · Teslim noktasını seçin.' : 'Rotayı hesaplayın.'
    })
    calculate.onclick = async () => {
      const selection = points
      calculate.disabled = true
      info.textContent = 'Rota hesaplanıyor…'
      try {
        const response = await fetch(panel.dataset.preview, {method:'POST',body:new URLSearchParams({
          automatic:automatic?'1':'0',origin:points[0].join(','),destination:points[1].join(','),
          csrfmiddlewaretoken:enabled.form.elements.csrfmiddlewaretoken.value
        })})
        const result = await response.json()
        if (selection !== points) return
        if (!response.ok) throw Error(result.error || 'Rota alınamadı.')
        layers.clearLayers()
        pin(result.route.line[0], 'A')
        pin(result.route.line.at(-1), 'B')
        info.textContent = draw(result.route)+' · Aracı teslim ettiğinizde simülasyon başlar.'
        plan.value = result.signature
      } catch (error) {
        if (selection === points) {
          info.textContent = error.message
          calculate.disabled = false
        }
      }
    }
    enabled.form.addEventListener('submit',event=>{
      if (enabled.checked && !plan.value) {
        event.preventDefault()
        info.textContent = 'Önce iki noktayı seçip rotayı hesaplayın.'
        info.scrollIntoView({block:'center'})
      }
    })
    return
  }
  const route = data.route
  const summary = draw(route)
  const line = route.line.map(p=>L.latLng(p))
  pin(line[0],'A')
  pin(line.at(-1),'B')
  const lengths = [0]
  for (let i=1;i<line.length;i++) lengths.push(lengths[i-1]+line[i-1].distanceTo(line[i]))
  const vehicle = pin(line[0],'<svg viewBox="0 0 24 24"><path fill-rule="evenodd" d="M5 5h14l3 8v7h-3v-2H5v2H2v-7zm2 2-2 5h14l-2-5zM5 14v2h3v-2zm11 0v2h3v-2z"/></svg>',true)
  if (data.plate) {
    const plate = document.createElement('span')
    plate.textContent = data.plate.replace(/^(\d{2})([A-Z]+)(\d+)$/, '$1 $2 $3')
    vehicle.bindTooltip(plate, {
      permanent:true, direction:'top', offset:[0,-17],
      className:'vehicle-plate', opacity:1
    })
  }
  const started = Date.now()/1000
  const copy = document.getElementById('route-copy').dataset
  function animate() {
    const elapsed = data.paused ? 0 : Math.max(0,Date.now()/1000-started)
    if (elapsed >= data.remaining) {
      layers.removeLayer(vehicle)
      info.textContent = summary+' · Simülasyon sona erdi. '+copy.end
      return
    }
    const target = lengths.at(-1)*(data.fraction+(1-data.fraction)*elapsed/data.remaining)
    const i = lengths.findIndex(n=>n>target)
    if (i<1) return
    const f = (target-lengths[i-1])/(lengths[i]-lengths[i-1])
    const a = line[i-1], b = line[i]
    vehicle.setLatLng([a.lat+(b.lat-a.lat)*f,a.lng+(b.lng-a.lng)*f])
    info.textContent = summary+' · '+copy.left+' '+Math.ceil((data.remaining-elapsed)/60)+' dk'+(data.paused?' · Duraklatıldı':'')
    if (data.paused) return
    setTimeout(animate,250)
  }
  animate()
})()
