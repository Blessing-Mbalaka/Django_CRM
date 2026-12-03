(() => {
  'use strict';
  const latitude = document.getElementById('id_latitude');
  const longitude = document.getElementById('id_longitude');
  const holder = document.getElementById('matching-location-map');
  if (!latitude || !longitude || !holder) return;
  const status = document.getElementById('matching-gps-status');
  const mapStatus = document.getElementById('matching-map-status');
  const gpsButton = document.getElementById('matching-gps');
  let map, marker;
  const valid = () => latitude.value !== '' && longitude.value !== '' && Number.isFinite(Number(latitude.value)) && Number.isFinite(Number(longitude.value)) && Math.abs(Number(latitude.value)) <= 90 && Math.abs(Number(longitude.value)) <= 180;
  function draw() {
    if (!map || !valid()) return;
    const point = [Number(latitude.value), Number(longitude.value)];
    if (marker) marker.setLatLng(point);
    else {
      marker = L.marker(point, {draggable: true}).addTo(map);
      marker.on('dragend', () => { const p = marker.getLatLng(); set(p.lat, p.lng, 'Pin moved. Save the form to keep this location.'); });
    }
    map.setView(point, 13);
  }
  function set(lat, lng, message) {
    latitude.value = Number(lat).toFixed(6);
    longitude.value = Number(lng).toFixed(6);
    status.textContent = message;
    draw();
  }
  if (window.L) {
    map = L.map(holder).setView([-28.5, 24.5], 5);
    // Match the working Find SMEs map's provider and z/y/x tile ordering.
    const tiles = L.tileLayer('https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}', {attribution: 'Tiles &copy; Esri', maxZoom: 19}).addTo(map);
    tiles.on('tileerror', () => {
      if (mapStatus) mapStatus.textContent = 'Map tiles could not load. You can still capture GPS or enter coordinates manually.';
    });
    tiles.on('tileload', () => { if (mapStatus) mapStatus.textContent = ''; });
    map.on('click', event => set(event.latlng.lat, event.latlng.lng, 'Pin placed. Save the form to keep this location.'));
    draw();
    holder.closest('details')?.addEventListener('toggle', () => { map.invalidateSize(); draw(); });
  } else if (mapStatus) mapStatus.textContent = 'The map library could not load. Enter coordinates manually or try refreshing the page.';
  latitude.addEventListener('change', draw);
  longitude.addEventListener('change', draw);
  document.getElementById('matching-clear-location').addEventListener('click', () => {
    latitude.value = ''; longitude.value = '';
    if (marker && map) { map.removeLayer(marker); marker = null; }
    status.textContent = 'Coordinates cleared. Save the form to keep this change.';
  });
  gpsButton.addEventListener('click', () => {
    if (!navigator.geolocation) { status.textContent = 'GPS is unavailable. Place a pin or enter coordinates.'; return; }
    if (!window.isSecureContext) { status.textContent = 'GPS needs HTTPS or localhost. Open the app securely, or place a pin manually.'; return; }
    gpsButton.disabled = true;
    status.textContent = 'Waiting for your location permission…';
    navigator.geolocation.getCurrentPosition(position => {
      gpsButton.disabled = false;
      set(position.coords.latitude, position.coords.longitude,
        `Location captured (accuracy about ${Math.round(position.coords.accuracy)} m). Check the pin before saving.`);
    }, error => {
      gpsButton.disabled = false;
      status.textContent = error.code === 1
        ? 'Location permission was denied. Allow location access in your browser and try again, or place a pin manually.'
        : 'GPS location is unavailable or timed out. Enable location services and retry, or place a pin manually.';
    },
      {enableHighAccuracy: true, timeout: 15000, maximumAge: 0});
  });
})();
