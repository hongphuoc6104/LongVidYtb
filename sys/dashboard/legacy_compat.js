/* Legacy compatibility helpers kept in sync with VP Studio V5 */
const REVIEW_STORAGE_KEY = 'VP_VIDEO_REVIEW_QUEUE_V1';
const API_BASE = window.location.protocol === 'file:' ? 'http://127.0.0.1:8765' : '';
const REPO_CD_PREFIX = 'cd /home/hongphuoc6104/Desktop/vp-agent-core && ';
const state = {
  waveFilter: 'all',
  langFilter: 'all',
  styleFilter: 'all',
  removedAliases: ['en_scale_and_bone', 'en_root_and_canopy', 'en_spawn_to_apex', 'en_deep_time_strata'],
};

function isTopicPublishedInChannel(title, chObj) {
  const vids = (chObj && (chObj.videos || chObj.published_videos)) || [];
  const norm = String(title || '').toLowerCase().trim();
  if (!norm) return false;
  return vids.some(v => String((v && v.title) || '').toLowerCase().includes(norm));
}

function getLangBadgeHtml(lang) {
  const isEn = String(lang || '').toLowerCase() === 'en';
  return `<span class="badge-lang">${isEn ? '🇺🇸 EN' : '🇻🇳 VN'}</span>`;
}

function getStyleBadgeAndSwatchesHtml(styleLabel, palette) {
  const dots = (palette || []).map(c => `<span class="swatch-dot" style="background:${c}"></span>`).join('');
  return `<span class="style-badge-swatch-wrap">${styleLabel || ''}${dots}</span>`;
}

function toggleReferencesExpand(channelId) {
  const el = document.getElementById(`ref-drawer-${channelId}`);
  if (el) el.style.display = el.style.display === 'none' ? 'block' : 'none';
}

function renderReferencesTab() {
  const tbody = document.getElementById('references-table-body');
  if (!tbody || !window.__VP_STUDIO_DATA__) return;
  let channels = window.__VP_STUDIO_DATA__.channels || [];
  if (state.waveFilter && state.waveFilter !== 'all') {
    channels = channels.filter(c => String(c.wave || '') === String(state.waveFilter));
  }
  if (state.langFilter && state.langFilter !== 'all') {
    channels = channels.filter(c => String(c.language || '').toLowerCase() === String(state.langFilter));
  }
  if (state.styleFilter && state.styleFilter !== 'all') {
    channels = channels.filter(c => String(c.visual_archetype_id || '') === String(state.styleFilter));
  }
  tbody.innerHTML = channels.map(c => `<tr><td>${c.channel_name || c.channel_id}</td><td>${c.email || ''}</td><td>${c.niche || ''}</td><td>${getLangBadgeHtml(c.language)}</td></tr>`).join('');
}

function renderSimpleHub() {
  return document.getElementById('simple-command-hub');
}

function buildOfflineFallbackPlan(mode, channelsArg) {
  return {
    status: 'OFFLINE_FALLBACK',
    mode: mode || 'single',
    channels: channelsArg || 'su_ke_lai',
    active_command: `${REPO_CD_PREFIX}./vp status`,
  };
}

function renderSimpleActionResultPanel(plan) {
  const el = document.getElementById('simple-action-result-panel');
  if (el) el.textContent = JSON.stringify(plan || {}, null, 2);
}

function setJobDecision(jobId, status) {
  if (typeof submitReviewDecision === 'function') return submitReviewDecision(jobId, status);
  return null;
}

function triggerSimpleFleetAction(mode, channelsArg) {
  const channels = channelsArg || 'su_ke_lai';
  return fetch(`${API_BASE}/api/fleet-action`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ mode, channels }),
  })
    .then(r => r.json())
    .then(data => {
      renderSimpleActionResultPanel(data.fleet_queue || data);
      return data;
    })
    .catch(() => {
      const fb = buildOfflineFallbackPlan(mode, channels);
      renderSimpleActionResultPanel(fb);
      return fb;
    });
}
