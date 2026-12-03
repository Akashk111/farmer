// Geographically Accurate Interactive Karnataka 31-District Leaflet GeoJSON Map
(function () {
  const ZONE_FILL_COLORS = {
    'Coastal': '#A7F3D0',
    'Malnad / Hilly': '#86EFAC',
    'Southern Plains': '#DCFCE7',
    'Northern Plains': '#ECFCCB',
  };

  function initKarnatakaLeafletMap() {
    const mapContainer = document.getElementById('karnatakaLeafletMap');
    const selectEl = document.getElementById('districtExplorerSelect');
    const searchEl = document.getElementById('districtExplorerSearch');
    const talukEl = document.getElementById('districtExplorerTaluk');
    const villageEl = document.getElementById('districtExplorerVillage');
    if (!mapContainer || !selectEl || typeof L === 'undefined') return;

    const lang = document.documentElement.lang === 'kn' ? 'kn' : 'en';
    const districtsData = window.KARNATAKA_DISTRICTS || [];
    const byName = {};
    districtsData.forEach((d) => {
      byName[d.name] = d;
    });

    // Initialize Leaflet map with pure white cartographic background & preserved geographic projection
    const map = L.map(mapContainer, {
      zoomControl: false,
      attributionControl: false,
      minZoom: 5.5,
      maxZoom: 10.5,
      zoomSnap: 0.25,
      scrollWheelZoom: false,
    });

    let stateLayer = null;
    let districtsLayer = null;
    let stateBounds = null;
    const layerByDistrict = {};
    const labelMarkers = {};

    function getBaseStyle(distName) {
      const info = byName[distName];
      const isSelected = selectEl.value === distName;
      const fill = isSelected
        ? '#16A34A'
        : (info && ZONE_FILL_COLORS[info.region]) ? ZONE_FILL_COLORS[info.region] : '#DCFCE7';
      return {
        color: isSelected ? '#EAB308' : '#14532D',
        weight: isSelected ? 2.8 : 1.2,
        opacity: 1,
        fillColor: fill,
        fillOpacity: isSelected ? 0.85 : 0.9,
      };
    }

    function refreshAllPolygonStyles(activeName) {
      Object.keys(layerByDistrict).forEach((name) => {
        const layer = layerByDistrict[name];
        layer.setStyle(getBaseStyle(name));
        if (name === activeName && layer.bringToFront) {
          layer.bringToFront();
        }
      });
      if (stateLayer && stateLayer.bringToFront) {
        stateLayer.bringToFront();
      }
      Object.keys(labelMarkers).forEach((name) => {
        const marker = labelMarkers[name];
        const tooltip = marker.getTooltip();
        if (tooltip && tooltip._container) {
          tooltip._container.classList.toggle('active-label', name === activeName);
        }
      });
    }

    function updateTalukAndVillageDropdowns(dObj) {
      if (!talukEl || !dObj) return;
      const taluks = dObj.taluks || [];
      talukEl.innerHTML = '<option value="">-- Select Taluk --</option>';
      taluks.forEach((t, idx) => {
        const opt = document.createElement('option');
        opt.value = t;
        opt.textContent = t;
        if (idx === 0) opt.selected = true;
        talukEl.appendChild(opt);
      });
      updateVillageOptions(dObj);
    }

    function updateVillageOptions(dObj) {
      if (!villageEl || !dObj || !talukEl) return;
      const tName = talukEl.value;
      const villagesMap = dObj.villages || {};
      const list = (tName && villagesMap[tName]) ? villagesMap[tName] : [];
      villageEl.innerHTML = '';
      if (list.length === 0) {
        const opt = document.createElement('option');
        opt.value = '';
        opt.textContent = 'Village list not preloaded for this taluk';
        villageEl.appendChild(opt);
      } else {
        list.forEach((v) => {
          const opt = document.createElement('option');
          opt.value = v;
          opt.textContent = v;
          villageEl.appendChild(opt);
        });
      }
    }

    function renderDistrictPanel(data) {
      const setTxt = (id, txt) => {
        const el = document.getElementById(id);
        if (el) el.textContent = txt;
      };
      const setHtml = (id, html) => {
        const el = document.getElementById(id);
        if (el) el.innerHTML = html;
      };

      setTxt('distInfoName', `${data.name} (${data.name_kn})`);
      setTxt('distInfoZone', `${lang === 'kn' ? data.agro_climatic_zone_kn : data.agro_climatic_zone} • ${data.region}`);
      setTxt('distInfoRain', `${data.avg_annual_rainfall_mm} mm / year`);

      const sr = data.seasonal_rainfall || {};
      setTxt('distInfoSeasonalRain', `Kharif: ${sr.Kharif || 0} mm | Rabi: ${sr.Rabi || 0} mm | Summer: ${sr.Summer || 0} mm`);
      setTxt('distInfoTemp', `${data.temperature_range_c} °C`);
      setTxt('distInfoClimate', lang === 'kn' ? data.climate_summary_kn : data.climate_summary);
      setTxt('distInfoWater', `${data.irrigation_level} (${(data.water_sources || []).join(', ')}) — ${data.water_summary}`);
      setTxt('distInfoSeasons', (data.suitable_seasons || []).join(', '));
      setTxt('distInfoRecommendation', lang === 'kn' ? data.recommendations_kn : data.recommendations_en);

      setHtml(
        'distInfoCrops',
        (data.major_crops || [])
          .map((c) => `<span class="badge badge-suitable-high me-1 mb-1 px-2 py-1">${c}</span>`)
          .join('')
      );
      setHtml(
        'distInfoSoils',
        (data.soil_types || [])
          .map((s) => `<span class="badge bg-light text-dark border me-1 mb-1 px-2 py-1">${s}</span>`)
          .join('')
      );

      const challenges = lang === 'kn' ? (data.challenges_kn || []) : (data.challenges_en || []);
      setHtml('distInfoChallenges', challenges.map((ch) => `<li>${ch}</li>`).join(''));

      const mktBody = document.getElementById('distInfoMarketBody');
      const mktNote = document.getElementById('distInfoMarketNote');
      if (mktBody) {
        const rows = data.db_market_prices || [];
        if (rows.length === 0) {
          mktBody.innerHTML = '<tr><td colspan="4" class="text-muted text-center">No APMC market price records currently available for this district.</td></tr>';
        } else {
          mktBody.innerHTML = rows
            .slice(0, 5)
            .map(
              (m) => `<tr>
                <td class="fw-semibold">${m.crop_name}</td>
                <td>${m.market_name} (${m.district})</td>
                <td class="fw-bold text-success">&#8377;${Math.round(m.modal_price)} / Qtl</td>
                <td><small class="text-muted">${m.recorded_date}</small></td>
              </tr>`
            )
            .join('');
        }
      }
      if (mktNote) {
        mktNote.textContent =
          data.db_market_scope === 'district'
            ? `Showing demonstration APMC prices recorded in ${data.name}.`
            : data.db_market_scope === 'reference_apmc'
              ? `District-specific APMC feed unavailable; showing demonstration Karnataka APMC reference prices for ${data.name}'s major crops.`
              : 'Market price records unavailable.';
      }

      const weatherLink = document.getElementById('distWeatherLink');
      if (weatherLink) weatherLink.href = `/weather?district=${encodeURIComponent(data.name)}`;
      const planLink = document.getElementById('distPlanLink');
      if (planLink) {
        const base = planLink.getAttribute('data-base-url') || '/recommend';
        planLink.href = base.includes('/recommend') ? `/recommend?district=${encodeURIComponent(data.name)}` : base;
      }

      const photoGal = document.getElementById('distPhotoGallery');
      if (photoGal) {
        const photos = data.photo_gallery || [];
        if (photos.length === 0) {
          photoGal.innerHTML = '<div class="col-12 small text-muted">District agricultural reference photos loading...</div>';
        } else {
          photoGal.innerHTML = photos
            .map(
              (ph) => `<div class="col-6 col-sm-3">
                <div class="border rounded-3 overflow-hidden h-100 bg-light">
                  <div class="ag-photo-box dist-photo-wrap" style="border-radius:0;">
                    <img src="/static/images/${ph.image}" alt="${ph.caption}" loading="lazy" onerror="this.src='/static/images/default_crop.svg'">
                    <span class="ag-photo-badge" style="font-size:0.62rem;">${ph.badge}</span>
                  </div>
                  <div class="p-1 px-2" style="font-size:0.7rem;">
                    <div class="fw-bold text-truncate">${ph.title}</div>
                    <div class="text-muted text-truncate" title="${ph.caption}">${ph.caption}</div>
                  </div>
                </div>
              </div>`
            )
            .join('');
        }
      }
    }

    function selectDistrict(districtName, zoomToPoly) {
      if (!districtName) return;
      if (selectEl.value !== districtName) {
        selectEl.value = districtName;
      }
      refreshAllPolygonStyles(districtName);

      if (zoomToPoly && layerByDistrict[districtName]) {
        map.fitBounds(layerByDistrict[districtName].getBounds(), { padding: [32, 32], maxZoom: 8.5 });
      }

      if (byName[districtName]) {
        updateTalukAndVillageDropdowns(byName[districtName]);
      }

      fetch(`/api/districts/${encodeURIComponent(districtName)}`)
        .then((r) => (r.ok ? r.json() : null))
        .then((data) => {
          if (data) renderDistrictPanel(data);
        })
        .catch(() => {});
    }

    // Load Official Karnataka District & State GeoJSON Layers
    Promise.all([
      fetch('/api/geojson/karnataka-districts').then((r) => r.json()),
      fetch('/api/geojson/karnataka-state').then((r) => r.json()),
    ])
      .then(([districtsGeo, stateGeo]) => {
        districtsLayer = L.geoJSON(districtsGeo, {
          style: (feature) => getBaseStyle(feature.properties.district),
          onEachFeature: (feature, layer) => {
            const dName = feature.properties.district;
            const info = byName[dName];
            layerByDistrict[dName] = layer;

            const hoverText = info
              ? `<strong>${dName}</strong> (${info.name_kn})<br><small>${info.agro_climatic_zone}<br>Avg Rain: ${info.avg_annual_rainfall_mm} mm/yr</small>`
              : `<strong>${dName}</strong>`;
            layer.bindTooltip(hoverText, { sticky: true, direction: 'top' });

            layer.on('mouseover', () => {
              if (selectEl.value !== dName) {
                layer.setStyle({ fillColor: '#4ADE80', weight: 2.2, color: '#14532D' });
              }
            });
            layer.on('mouseout', () => {
              layer.setStyle(getBaseStyle(dName));
            });
            layer.on('click', () => {
              selectDistrict(dName, true);
            });

            // Permanent crisp label at geometric representative point
            const cLat = feature.properties.centroid_lat;
            const cLng = feature.properties.centroid_lng;
            if (cLat && cLng) {
              const lblText = lang === 'kn' && info ? info.name_kn : dName;
              const marker = L.marker([cLat, cLng], {
                interactive: false,
                opacity: 0,
              }).addTo(map);
              marker.bindTooltip(lblText, {
                permanent: true,
                direction: 'center',
                className: `ka-district-label${selectEl.value === dName ? ' active-label' : ''}`,
              });
              labelMarkers[dName] = marker;
            }
          },
        }).addTo(map);

        stateLayer = L.geoJSON(stateGeo, {
          interactive: false,
          style: {
            color: '#14532D',
            weight: 3,
            fill: false,
            opacity: 1,
          },
        }).addTo(map);

        stateBounds = stateLayer.getBounds();
        map.fitBounds(stateBounds, { padding: [14, 14] });
        map.setMaxBounds(stateBounds.pad(0.25));
        refreshAllPolygonStyles(selectEl.value);
      })
      .catch(() => {});

    // Map Zoom & Reset Controls
    const zoomInBtn = document.getElementById('kaZoomInBtn');
    const zoomOutBtn = document.getElementById('kaZoomOutBtn');
    const resetBtn = document.getElementById('kaResetMapBtn');
    if (zoomInBtn) zoomInBtn.addEventListener('click', () => map.zoomIn());
    if (zoomOutBtn) zoomOutBtn.addEventListener('click', () => map.zoomOut());
    if (resetBtn) {
      resetBtn.addEventListener('click', () => {
        if (stateBounds) map.fitBounds(stateBounds, { padding: [14, 14] });
      });
    }

    if (searchEl) {
      initSearchableDistrictSelect('districtExplorerSearch', 'districtExplorerSelect');
    }

    selectEl.addEventListener('change', () => {
      if (selectEl.value) selectDistrict(selectEl.value, true);
    });

    if (talukEl) {
      talukEl.addEventListener('change', () => {
        if (byName[selectEl.value]) updateVillageOptions(byName[selectEl.value]);
      });
    }

    // Initial Panel Populate
    if (selectEl.value) {
      selectDistrict(selectEl.value, false);
    }
  }

  document.addEventListener('DOMContentLoaded', initKarnatakaLeafletMap);
})();
