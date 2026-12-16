/* global state */
const state = {
  allSlots: [],
  activeFloor: 'all',
  lastAssignedSlot: null,
  refreshInterval: null,
  adminToken: null,
};

/* ── API helpers ─────────────────────────────────────────────── */
/* Returns the parsed JSON body for any response that has one, including 4xx
   errors (which carry {success:false, error}). Throws only on network errors or
   responses without a JSON body. */
async function api(path, opts = {}) {
  const { headers = {}, ...rest } = opts;
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...headers },
    ...rest,
  });
  let data;
  try { data = await res.json(); } catch { throw new Error(`HTTP ${res.status}`); }
  if (!res.ok && (data === null || typeof data !== 'object' || !('success' in data))) {
    throw new Error(`HTTP ${res.status}`);
  }
  if (data && typeof data === 'object' && !Array.isArray(data)) data.status = res.status;
  return data;
}

function escapeHtml(v) {
  return String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

function fmtHours(h) {
  if (h === null || h === undefined) return '—';
  return h < 1 ? `${Math.round(h * 60)} min` : `${h.toFixed(1)} h`;
}

/* ── Toast ───────────────────────────────────────────────────── */
function toast(msg, type = 'info', duration = 3500) {
  const c = document.getElementById('toastContainer');
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  const icons = { success: '✓', error: '✕', info: 'ℹ' };
  const icon = document.createElement('span');
  icon.textContent = icons[type] || 'ℹ';
  const text = document.createElement('span');
  text.style.flex = '1';
  text.textContent = msg;
  const close = document.createElement('span');
  close.className = 'toast-close';
  close.textContent = '✕';
  el.append(icon, text, close);
  close.onclick = () => el.remove();
  c.appendChild(el);
  setTimeout(() => { el.style.opacity = '0'; el.style.transform = 'translateX(40px)'; el.style.transition = '0.3s'; setTimeout(() => el.remove(), 300); }, duration);
}

/* ── Confirm Modal ───────────────────────────────────────────── */
function confirm(title, body) {
  return new Promise((resolve) => {
    const overlay = document.getElementById('confirmOverlay');
    document.getElementById('modalTitle').textContent = title;
    document.getElementById('modalBody').textContent = body;
    overlay.style.display = 'flex';
    const close = (val) => { overlay.style.display = 'none'; resolve(val); };
    document.getElementById('modalConfirm').onclick = () => close(true);
    document.getElementById('modalCancel').onclick = () => close(false);
  });
}

/* ── Stats & counters ────────────────────────────────────────── */
function animateNum(el, target) {
  const start = parseInt(el.textContent) || 0;
  const dur = 700;
  const s = performance.now();
  const step = (now) => {
    const p = Math.min((now - s) / dur, 1);
    el.textContent = Math.round(start + (target - start) * p);
    if (p < 1) requestAnimationFrame(step);
  };
  requestAnimationFrame(step);
}

function setRing(id, pct) {
  const circ = 2 * Math.PI * 32; // r=32
  const fill = (pct / 100) * circ;
  const el = document.getElementById(id);
  if (el) el.setAttribute('stroke-dasharray', `${fill.toFixed(1)} ${circ.toFixed(1)}`);
}

function buildBreakdown(containerId, rows, totalSlots) {
  const el = document.getElementById(containerId);
  if (!el) return;
  el.innerHTML = rows.map(r => {
    const pct = totalSlots ? Math.round((r.available / r.total) * 100) : 0;
    const label = r.floor || r.zone || r.slot_size;
    return `<div class="breakdown-row">
      <div class="breakdown-row-header">
        <span class="breakdown-row-label">${label}</span>
        <span class="breakdown-row-counts">${r.available}/${r.total} free</span>
      </div>
      <div class="bar-track"><div class="bar-fill" style="width:${pct}%"></div></div>
    </div>`;
  }).join('');
}

async function loadStats() {
  try {
    const d = await api('/api/slots/stats');
    /* hero */
    animateNum(document.getElementById('heroTotal'), d.total);
    animateNum(document.getElementById('heroAvailable'), d.available);
    animateNum(document.getElementById('heroOccupied'), d.occupied);
    /* nav */
    document.getElementById('navAvailable').textContent = `${d.available} available`;
    /* dashboard rings */
    animateNum(document.getElementById('statTotal'), d.total);
    animateNum(document.getElementById('statAvailable'), d.available);
    animateNum(document.getElementById('statOccupied'), d.occupied);
    setRing('ringTotal', 100);
    setRing('ringAvailable', d.total ? (d.available / d.total) * 100 : 0);
    setRing('ringOccupied', d.total ? (d.occupied / d.total) * 100 : 0);
    /* breakdowns */
    buildBreakdown('byFloor', d.by_floor, d.total);
    buildBreakdown('byZone', d.by_zone, d.total);
    buildBreakdown('bySize', d.by_size, d.total);
    /* sessions summary */
    const s = d.sessions || {};
    document.getElementById('kvActive').textContent = s.active ?? '—';
    document.getElementById('kvCompleted').textContent = s.completed ?? '—';
    document.getElementById('kvFallback').textContent = s.fallback_allocations ?? '—';
    document.getElementById('kvObserved').textContent =
      s.observed_mae_hours === null || s.observed_mae_hours === undefined ? 'no data yet' : fmtHours(s.observed_mae_hours);
    document.getElementById('apiStatusDot').classList.remove('offline');
    document.getElementById('lastUpdated').textContent = new Date().toLocaleTimeString();
  } catch (e) {
    console.error('Stats error', e);
    document.getElementById('apiStatusDot').classList.add('offline');
    document.getElementById('navAvailable').textContent = 'server offline';
  }
}

/* ── Recent sessions & model info ────────────────────────────── */
async function loadSessions() {
  try {
    const rows = await api('/api/sessions?limit=8');
    const body = document.getElementById('sessionsBody');
    if (!rows.length) {
      body.innerHTML = '<tr><td colspan="7" class="muted">No sessions yet.</td></tr>';
      return;
    }
    body.innerHTML = rows.map(r => `<tr>
      <td>${r.id}</td>
      <td>${escapeHtml(r.plate || '—')}</td>
      <td>${escapeHtml(r.vehicle_type)}</td>
      <td>${escapeHtml(r.visit_purpose.replace('_', ' '))}</td>
      <td>${escapeHtml(r.slot_id)}${r.fallback ? '<span class="pill pill-fallback" title="Allocated outside the preferred zone or size">fallback</span>' : ''}</td>
      <td>${fmtHours(r.predicted_duration)}</td>
      <td>${r.exited_at ? fmtHours(r.actual_duration) : '<span class="pill pill-active">parked</span>'}</td>
    </tr>`).join('');
  } catch (e) {
    console.error('Sessions error', e);
  }
}

async function loadModelInfo() {
  try {
    const m = (await api('/api/model')).metrics;
    document.getElementById('kvMae').textContent =
      `${fmtHours(m.mae_hours)} (baseline ${fmtHours(m.baseline_mae_hours)})`;
    document.getElementById('kvZoneAcc').textContent =
      `${Math.round(m.zone_accuracy * 100)}% (baseline ${Math.round(m.baseline_zone_accuracy * 100)}%)`;
  } catch (e) {
    console.error('Model info error', e);
  }
}

/* ── Slot grid ───────────────────────────────────────────────── */
async function loadSlots() {
  try {
    state.allSlots = await api('/api/slots');
    renderGrid();
  } catch (e) {
    document.getElementById('slotGrid').innerHTML = '<p style="color:var(--red);padding:2rem">Failed to load slots.</p>';
  }
}

function renderGrid() {
  const grid = document.getElementById('slotGrid');
  const filtered = state.activeFloor === 'all'
    ? state.allSlots
    : state.allSlots.filter(s => s.floor === state.activeFloor);

  if (!filtered.length) { grid.innerHTML = '<p style="color:var(--text2);padding:2rem">No slots found.</p>'; return; }

  const byFloor = {};
  filtered.forEach(s => { (byFloor[s.floor] = byFloor[s.floor] || []).push(s); });

  grid.innerHTML = Object.entries(byFloor).sort().map(([floor, slots]) => `
    <div class="floor-section">
      <div class="floor-label">Floor ${floor} — ${slots.filter(s=>s.is_available).length}/${slots.length} available</div>
      <div class="slots-row">
        ${slots.map(s => {
          const cls = s.is_available ? 'available' : 'occupied';
          const zoneShort = s.zone[0]; // N/M/F
          return `<div class="slot-cell ${cls}" data-id="${s.slot_id}" title="${s.slot_id} · ${s.slot_size} · ${s.zone} zone · ${s.is_available ? 'Available' : 'Occupied'}">
            <span class="slot-cell-id">${s.slot_id}</span>
            <span class="slot-cell-info">${s.slot_size[0]}·${zoneShort}</span>
          </div>`;
        }).join('')}
      </div>
    </div>`).join('');

  /* click-to-release */
  grid.querySelectorAll('.slot-cell.occupied').forEach(el => {
    el.addEventListener('click', () => releaseSlot(el.dataset.id));
  });
}

/* ── Release slot ────────────────────────────────────────────── */
async function releaseSlot(slotId) {
  const ok = await confirm('Release Slot', `Release slot ${slotId} and mark it as available?`);
  if (!ok) return;
  try {
    const res = await api(`/api/release/${encodeURIComponent(slotId)}`, { method: 'POST' });
    if (res.success) {
      const stay = res.actual_duration !== null ? ` after ${fmtHours(res.actual_duration)}` : '';
      toast(`Slot ${slotId} released${stay}.`, 'success');
      if (state.lastAssignedSlot === slotId) {
        document.getElementById('ticketSuccess').style.display = 'none';
        document.getElementById('resultPlaceholder').style.display = 'flex';
        state.lastAssignedSlot = null;
      }
      await refresh();
    } else {
      toast(res.error || 'Could not release slot.', 'error');
    }
  } catch (e) {
    toast('Network error. Please try again.', 'error');
  }
}

/* ── Park form ───────────────────────────────────────────────── */
function initForm() {
  /* Vehicle cards */
  document.querySelectorAll('.vehicle-card').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.vehicle-card').forEach(b => b.classList.remove('selected'));
      btn.classList.add('selected');
      document.getElementById('vehicleType').value = btn.dataset.value;
      document.getElementById('errVehicle').textContent = '';
    });
  });

  /* Entry hour slider */
  const hourSlider = document.getElementById('entryHour');
  const hourDisplay = document.getElementById('hourDisplay');
  const updateHour = () => {
    const h = parseInt(hourSlider.value);
    const suffix = h < 12 ? 'AM' : 'PM';
    const display = h === 12 ? 12 : h > 12 ? h - 12 : h;
    hourDisplay.textContent = `${display}:00 ${suffix}`;
  };
  hourSlider.addEventListener('input', updateHour);
  updateHour();

  /* Day toggle */
  document.querySelectorAll('.toggle-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.toggle-btn').forEach(b => b.classList.remove('active'));
      btn.classList.add('active');
      document.getElementById('dayType').value = btn.dataset.value;
    });
  });

  /* Purpose buttons */
  document.querySelectorAll('.purpose-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.purpose-btn').forEach(b => b.classList.remove('selected'));
      btn.classList.add('selected');
      document.getElementById('visitPurpose').value = btn.dataset.value;
      document.getElementById('errPurpose').textContent = '';
    });
  });

  /* Form submit */
  document.getElementById('parkForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const vehicleType = document.getElementById('vehicleType').value;
    const visitPurpose = document.getElementById('visitPurpose').value;
    let valid = true;

    if (!vehicleType) {
      document.getElementById('errVehicle').textContent = 'Please select a vehicle type.';
      valid = false;
    }
    if (!visitPurpose) {
      document.getElementById('errPurpose').textContent = 'Please select a visit purpose.';
      valid = false;
    }
    const plate = document.getElementById('plateInput').value.trim().toUpperCase().replace(/\s+/g, ' ');
    if (plate && !/^[A-Z0-9][A-Z0-9 -]{0,14}$/.test(plate)) {
      document.getElementById('errPlate').textContent = 'Use letters, digits, spaces or dashes (max 15).';
      valid = false;
    }
    if (!valid) return;

    const btn = document.getElementById('submitBtn');
    btn.classList.add('loading');
    btn.disabled = true;

    const payload = {
      vehicle_type: vehicleType,
      entry_hour: parseInt(document.getElementById('entryHour').value),
      day_type: document.getElementById('dayType').value,
      visit_purpose: visitPurpose,
      plate: plate || null,
    };

    try {
      const res = await api('/api/park', { method: 'POST', body: JSON.stringify(payload) });

      /* Validation problems (400) and a plate that is already parked are
         shown on the form, not as an "unavailable" ticket. */
      if (!res.success && res.predicted_duration === undefined) {
        toast(res.error || 'Request rejected.', 'error', 5000);
        if (/plate/i.test(res.error || '')) document.getElementById('errPlate').textContent = res.error;
        return;
      }

      document.getElementById('resultPlaceholder').style.display = 'none';
      document.getElementById('ticketSuccess').style.display = 'none';
      document.getElementById('ticketError').style.display = 'none';

      if (res.success) {
        state.lastAssignedSlot = res.assigned_slot;
        document.getElementById('ticketSlotId').textContent = res.assigned_slot;
        document.getElementById('ticketFloor').textContent = `Floor ${res.floor}`;

        const zoneEl = document.getElementById('ticketZone');
        zoneEl.textContent = res.zone;
        zoneEl.className = `td-value zone-badge zone-${res.zone}`;

        document.getElementById('ticketSize').textContent = res.slot_size;
        document.getElementById('ticketDuration').textContent = `~${fmtHours(res.predicted_duration)}`;
        document.getElementById('ticketSession').textContent = res.session_id;
        document.getElementById('ticketPlateRow').style.display = res.plate ? 'flex' : 'none';
        document.getElementById('ticketPlate').textContent = res.plate || '—';
        const note = document.getElementById('ticketNote');
        if (res.fallback) {
          note.textContent = `Preferred a ${res.preferred_size} slot in the ${res.preferred_zone} zone: ${res.fallback_reason}.`;
          note.style.display = 'block';
        } else {
          note.style.display = 'none';
        }
        document.getElementById('ticketSuccess').style.display = 'block';
        toast(`Slot ${res.assigned_slot} assigned!`, 'success');
        await refresh();
        document.getElementById('ticketSuccess').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      } else {
        const errDur = document.getElementById('errDuration');
        const errZone = document.getElementById('errZone');
        if (res.predicted_duration) errDur.textContent = `~${fmtHours(res.predicted_duration)}`;
        if (res.zone) {
          errZone.textContent = res.zone;
          errZone.className = `td-value zone-badge zone-${res.zone}`;
        }
        document.getElementById('errorMsg').textContent = res.error || 'No suitable slot available.';
        document.getElementById('ticketError').style.display = 'block';
        toast(res.error || 'No slot available.', 'error');
      }
    } catch (err) {
      toast('Network error. Is the server running?', 'error');
    } finally {
      btn.classList.remove('loading');
      btn.disabled = false;
    }
  });

  /* Plate input */
  document.getElementById('plateInput').addEventListener('input', () => {
    document.getElementById('errPlate').textContent = '';
  });

  /* Ticket buttons */
  document.getElementById('releaseTicketBtn').addEventListener('click', () => {
    if (state.lastAssignedSlot) releaseSlot(state.lastAssignedSlot);
  });
  document.getElementById('parkAnotherBtn').addEventListener('click', resetForm);
  document.getElementById('tryAgainBtn').addEventListener('click', resetForm);
}

function resetForm() {
  document.querySelectorAll('.vehicle-card').forEach(b => b.classList.remove('selected'));
  document.querySelectorAll('.purpose-btn').forEach(b => b.classList.remove('selected'));
  document.getElementById('vehicleType').value = '';
  document.getElementById('visitPurpose').value = '';
  document.getElementById('plateInput').value = '';
  document.getElementById('errPlate').textContent = '';
  document.getElementById('ticketSuccess').style.display = 'none';
  document.getElementById('ticketError').style.display = 'none';
  document.getElementById('resultPlaceholder').style.display = 'flex';
  document.getElementById('errVehicle').textContent = '';
  document.getElementById('errPurpose').textContent = '';
  state.lastAssignedSlot = null;
}

/* ── Floor tabs ──────────────────────────────────────────────── */
function initFloorTabs() {
  document.querySelectorAll('.floor-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      document.querySelectorAll('.floor-tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      state.activeFloor = tab.dataset.floor;
      renderGrid();
    });
  });
}

/* ── Dashboard actions ───────────────────────────────────────── */
function initDashboardActions() {
  document.getElementById('refreshBtn').addEventListener('click', async () => {
    await refresh();
    toast('Dashboard refreshed.', 'info');
  });

  document.getElementById('resetAllBtn').addEventListener('click', async () => {
    const ok = await confirm('Reset All Slots', 'This will mark every slot as available. Are you sure?');
    if (!ok) return;
    try {
      let res = await api('/api/reset', { method: 'POST', headers: state.adminToken ? { 'X-Admin-Token': state.adminToken } : {} });
      if (res.status === 401) {
        const token = window.prompt('This server requires an admin token to reset all slots:');
        if (!token) return;
        res = await api('/api/reset', { method: 'POST', headers: { 'X-Admin-Token': token } });
        if (res.success) state.adminToken = token;
      }
      if (!res.success) { toast(res.error || 'Failed to reset slots.', 'error'); return; }
      toast('All slots have been reset.', 'success');
      resetForm();
      await refresh();
    } catch (e) {
      toast('Failed to reset slots.', 'error');
    }
  });
}

/* ── Full refresh ────────────────────────────────────────────── */
async function refresh() {
  await Promise.all([loadStats(), loadSlots(), loadSessions()]);
}

/* ── Smooth nav scroll ───────────────────────────────────────── */
function initNav() {
  document.querySelectorAll('a[href^="#"]').forEach(a => {
    a.addEventListener('click', e => {
      e.preventDefault();
      const target = document.querySelector(a.getAttribute('href'));
      if (target) target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
  });
}

/* ── Init ────────────────────────────────────────────────────── */
document.addEventListener('DOMContentLoaded', async () => {
  initNav();
  initForm();
  initFloorTabs();
  initDashboardActions();
  loadModelInfo();
  await refresh();
  /* Auto-refresh every 10 seconds */
  state.refreshInterval = setInterval(refresh, 10000);
});
