/* Video Pilot Studio V5 — Modular 38-Channel Focus & Short V4 Control Center */

const ARCHETYPE_LABELS = {
  archetype_1_forensic_noir: '1. Điều Tra Noir & Luật Ngầm',
  archetype_2_geopolitics_history: '2. Sử, Địa Chính Trị & Thảm Họa',
  archetype_3_science_xray: '3. Khoa Học, Cơ Thể & Vũ Trụ',
  archetype_4_doodle_explainer: '4. Tâm Lý, Tài Chính, Luật & AI',
  archetype_5_mindful_healing: '5. Chánh Niệm & Minh Triết',
};

const WAVE_LABELS = {
  wave_0: 'Sóng 0 (Chủ lực)',
  wave_1: 'Sóng 1 (VN 3D/GIS)',
  wave_2: 'Sóng 2 (VN Tín hiệu cao)',
  wave_3: 'Sóng 3 (VN Mở rộng)',
  wave_4: 'Sóng 4 (EN Mũi nhọn)',
  wave_5: 'Sóng 5 (EN Mở rộng)',
};

const TWIN_DEFAULTS = {
  ban_do_quyen_luc: 'en_choke_point',
  ho_so_ky_la: 'en_cold_case_ink',
  co_the_ke: 'en_inside_vessel',
  su_ke_lai: 'en_parable_lamp',
  chanh_niem_ke: 'en_parable_lamp',
  banh_rang: 'en_macro_gears',
  luat_ngam: 'en_crowd_strings',
  nghe_song_sot: 'en_career_leverage',
  vu_tru_ti_hon: 'en_pocket_cosmos',
  ai_binh_dan: 'en_plain_sight_ai',
  dia_com: 'en_kitchen_molecules',
  ua_sao_vay: 'en_wait_how',
  nao_luoi: 'en_lazy_brain',
  tui_tien: 'en_wallet_anatomy',
  luat_doi_thuong: 'en_fine_print',
  thuong_cho_kheo: 'en_kindred_sketch',
  la_ban_hoc_thuat: 'en_first_principles',
  loi_sang_soi: 'en_second_arrow',
  minh_triet_song: 'en_second_arrow',
  tam_tinh_dem: 'en_bamboo_marble',
};

const v5State = {
  data: null,
  health: null,
  activeTab: 'tab-fleet',
  reviewFilter: 'PENDING_REVIEW',
  lastScaffoldedPath: '',
  specs: [],
  seriesGroups: [],
  specCounts: { ready: 0, running: 0, rendered: 0, failed: 0 },
  specStatusFilter: 'READY',
  specFilterInitialized: false,
  selectedSpecIds: new Set(),
  highlightSpecId: '',
  runner: { state: 'IDLE', active: null, queued: [], log_tail: [], recent: [] },
  runnerPollTimer: null,
  editingSpec: null,
  oneClickChannelId: 'su_ke_lai',
  oneClickRenderMode: true,
};

function escHtml(s) {
  return String(s == null ? '' : s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function fmtNum(n) {
  return Number(n || 0).toLocaleString('en-US');
}

function showToast(msg, ms = 3500) {
  const el = document.getElementById('v5-toast');
  if (!el) return;
  el.textContent = msg;
  el.style.display = 'block';
  clearTimeout(window.__v5ToastTimer);
  window.__v5ToastTimer = setTimeout(() => { el.style.display = 'none'; }, ms);
}

function copyText(txt, toastMsg = '✓ Đã sao chép lệnh!') {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    return navigator.clipboard.writeText(txt).then(() => {
      showToast(toastMsg);
      return true;
    }).catch(() => _fallbackCopyText(txt, toastMsg));
  }
  return Promise.resolve(_fallbackCopyText(txt, toastMsg));
}

function _fallbackCopyText(txt, toastMsg) {
  try {
    const ta = document.createElement('textarea');
    ta.value = txt;
    ta.style.position = 'fixed';
    ta.style.opacity = '0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(ta);
    showToast(ok ? toastMsg : txt);
    return ok;
  } catch (e) {
    showToast(txt);
    return false;
  }
}

function switchTab(tabId) {
  v5State.activeTab = tabId;
  document.querySelectorAll('.v5-tab-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.tab === tabId);
  });
  document.querySelectorAll('.tab-pane').forEach(pane => {
    pane.classList.toggle('active', pane.id === tabId);
  });
  if (tabId === 'tab-review') {
    renderReviewTheater();
  }
  if (typeof window.onV7TabActivated === 'function' && String(tabId || '').startsWith('tab-v7-')) {
    window.onV7TabActivated(tabId);
  }
}

function getLifecycleChannelMap(data) {
  return ((data && data.fleet_lifecycle && data.fleet_lifecycle.channels) || {});
}

function getDiagnosticsMap(data) {
  const out = {};
  const list = (data && data.fleet_diagnostics && data.fleet_diagnostics.channels) || [];
  list.forEach(d => { if (d && d.channel_id) out[d.channel_id] = d; });
  return out;
}

function buildUnifiedChannels(data) {
  const lcMap = getLifecycleChannelMap(data);
  const diagMap = getDiagnosticsMap(data);
  const rawChannels = (data && data.channels) || [];
  const byId = {};

  rawChannels.forEach(c => {
    if (!c || !c.channel_id) return;
    const cid = c.channel_id;
    const lc = lcMap[cid] || {};
    const dg = diagMap[cid] || {};
    byId[cid] = {
      ...c,
      state: lc.state || dg.lifecycle_state || (cid === 'su_ke_lai' ? 'ACTIVE' : 'STANDBY'),
      rollout_wave: lc.rollout_wave || dg.rollout_wave || 'wave_3',
      archetype_id: dg.archetype_id || c.archetype_id || '',
      twin_channel_id: lc.twin_channel_id || dg.twin_channel_id || TWIN_DEFAULTS[cid] || '',
      fresh_topic_queue: dg.fresh_topic_queue || c.fresh_topic_queue || [],
      verdict_label: dg.verdict_label || '',
    };
  });

  Object.keys(lcMap).forEach(cid => {
    if (byId[cid]) return;
    const lc = lcMap[cid];
    const dg = diagMap[cid] || {};
    byId[cid] = {
      channel_id: cid,
      channel_name: dg.channel_name || cid,
      handle: dg.handle || '',
      language: lc.language || (cid.startsWith('en_') ? 'en' : 'vi'),
      channel_views: dg.channel_views || 0,
      subscriber_count: dg.subscriber_count || 0,
      videos: [],
      state: lc.state || 'STANDBY',
      rollout_wave: lc.rollout_wave || 'wave_3',
      archetype_id: dg.archetype_id || '',
      twin_channel_id: lc.twin_channel_id || TWIN_DEFAULTS[cid] || '',
      fresh_topic_queue: dg.fresh_topic_queue || [],
      verdict_label: dg.verdict_label || '',
    };
  });

  return Object.values(byId);
}

function renderPulseBar() {
  const data = v5State.data || {};
  const channels = buildUnifiedChannels(data);
  const counts = { ACTIVE: 0, CANARY: 0, STANDBY: 0, NEEDS_AUTH: 0 };
  channels.forEach(c => { counts[c.state] = (counts[c.state] || 0) + 1; });

  const h = v5State.health || {};
  const flow = h.flow_pool || { eligible_profiles: 0, profiles_tracked: 0, total_credits: 0 };
  const colab = h.colab_pool || { healthy_idle: 0, total_accounts: 0 };
  const pending = Object.values((data.review_queue && data.review_queue.items) || {})
    .filter(x => x && x.status === 'PENDING_REVIEW').length;

  const setTxt = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = val; };
  setTxt('pulse-valves', `🟢 ${counts.ACTIVE} Active · 🟡 ${counts.CANARY} Canary · ⏸️ ${counts.STANDBY} Standby`);
  setTxt('pulse-flow', `🎬 Flow: ${flow.eligible_profiles}/${flow.profiles_tracked} profile (${fmtNum(flow.total_credits)} cr)`);
  setTxt('pulse-colab', `⚡ Colab T4 rảnh: ${colab.healthy_idle}/${colab.total_accounts}`);
  const mem = h.host_memory || {};
  if (Number(mem.available_mb || 0) > 0 && Number(mem.total_mb || 0) > 0) {
    setTxt('pulse-ram', `🧠 RAM trống: ${(Number(mem.available_mb) / 1024).toFixed(1)} / ${(Number(mem.total_mb) / 1024).toFixed(1)} GB`);
  } else {
    setTxt('pulse-ram', '🧠 RAM: ổn định');
  }
  setTxt('badge-focus-count', String(counts.ACTIVE + counts.CANARY));
  setTxt('badge-review-count', String(pending));
  setTxt('badge-channels-count', String(channels.length || 38));
  setTxt('badge-videos-count', String(((data && data.all_videos) || []).length));
}

function renderFocusMode() {
  const root = document.getElementById('focus-active-grid');
  const wave1Root = document.getElementById('focus-wave1-grid');
  const kpiRoot = document.getElementById('focus-kpi-grid');
  if (!root || !wave1Root || !kpiRoot) return;

  const data = v5State.data || {};
  const channels = buildUnifiedChannels(data);
  const openCh = channels.filter(c => c.state === 'ACTIVE' || c.state === 'CANARY');
  const wave1Standby = channels.filter(c => c.rollout_wave === 'wave_1' && c.state === 'STANDBY');
  const allVideos = data.all_videos || [];
  const totalViews = channels.reduce((s, c) => s + Number(c.channel_views || 0), 0);
  const activeViews = openCh.reduce((s, c) => s + Number(c.channel_views || 0), 0);
  const activeShare = totalViews > 0 ? Math.round((activeViews / totalViews) * 100) : 0;

  kpiRoot.innerHTML = `
    <div class="kpi-card">
      <div class="kpi-label">Kênh Đang Mở (Focus)</div>
      <div class="kpi-val">${openCh.length} / ${channels.length || 38}</div>
      <div class="kpi-note">Đóng gọn ${channels.length - openCh.length} kênh Standby</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Lượt Xem Kênh Mở</div>
      <div class="kpi-val">${fmtNum(activeViews)}</div>
      <div class="kpi-note">Chiếm ${activeShare}% tổng ${fmtNum(totalViews)} views</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Sóng 1 Chờ Bật Canary</div>
      <div class="kpi-val">${wave1Standby.length} kênh</div>
      <div class="kpi-note">3D/GIS mũi nhọn sẵn sàng nhân bản Short V4</div>
    </div>
    <div class="kpi-card">
      <div class="kpi-label">Tổng Kho Video</div>
      <div class="kpi-val">${fmtNum(allVideos.length)}</div>
      <div class="kpi-note">Tất cả 20 VN + 18 EN được bảo toàn</div>
    </div>
  `;

  if (!openCh.length) {
    root.innerHTML = '<div class="card">Chưa có kênh nào ở trạng thái ACTIVE hoặc CANARY. Hãy bật kênh từ Sóng 1 bên dưới.</div>';
  } else {
    root.innerHTML = openCh.map(c => {
      const vids = [...(c.videos || [])].sort((a, b) => Number(b.view_count || 0) - Number(a.view_count || 0));
      const topShorts = vids.filter(v => v.is_short || v.format === 'short_9x16').slice(0, 4);
      const topics = (c.fresh_topic_queue || []).slice(0, 3);
      return `
        <div class="card">
          <div class="section-head">
            <div>
              <span class="valve-badge valve-${escHtml(c.state)}">${escHtml(c.state)}</span>
              <span class="pill-tag">${escHtml(WAVE_LABELS[c.rollout_wave] || c.rollout_wave)}</span>
              <div style="font-size:17px;font-weight:800;color:#fff;margin-top:6px;">
                ${escHtml(c.channel_name)} <span style="font-size:12px;color:var(--muted);">${escHtml(c.handle || c.channel_id)}</span>
              </div>
              <div class="section-sub">${escHtml(ARCHETYPE_LABELS[c.archetype_id] || c.archetype_id)} · Song sinh EN: <strong>${escHtml(c.twin_channel_id || '—')}</strong></div>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <button class="btn btn-sm btn-emerald" onclick="openOneClickSeriesModal('${escHtml(c.channel_id)}', true)">🚀 Làm Nguyên Series</button>
              <button class="btn btn-sm btn-primary" onclick="openStudioForChannel('${escHtml(c.channel_id)}')">⚡ Tạo Short V4</button>
              <button class="btn btn-sm" onclick="openYoutubeStudio('${escHtml(c.channel_id)}')">Mở YT Studio</button>
              ${c.channel_id !== 'su_ke_lai' ? `<button class="btn btn-sm" onclick="updateChannelValve('${escHtml(c.channel_id)}','STANDBY')">Đưa về Standby</button>` : ''}
            </div>
          </div>
          <div style="display:flex;gap:14px;flex-wrap:wrap;margin-bottom:12px;font-size:13px;">
            <span>👁️ <strong>${fmtNum(c.channel_views)}</strong> views</span>
            <span>👥 <strong>${fmtNum(c.subscriber_count)}</strong> subs</span>
            <span>🎬 <strong>${vids.length}</strong> videos (${vids.filter(v => v.is_short || v.format === 'short_9x16').length} Shorts)</span>
          </div>
          ${topShorts.length ? `
            <div style="margin-bottom:10px;">
              <div class="field-lbl">Top Shorts Đang Kéo View</div>
              ${topShorts.map(v => `
                <div style="display:flex;justify-content:space-between;gap:8px;padding:4px 0;border-bottom:1px dashed var(--border);font-size:12.5px;">
                  <span>${escHtml(v.title || v.video_id)}</span>
                  <strong style="color:var(--primary);white-space:nowrap;">${fmtNum(v.view_count)} views</strong>
                </div>
              `).join('')}
            </div>` : ''}
          ${topics.length ? `
            <div>
              <div class="field-lbl">Chủ Đề Đề Xuất Kế Tiếp</div>
              <div style="display:flex;gap:6px;flex-wrap:wrap;">
                ${topics.map(t => `<button class="btn btn-sm" onclick="prefillShortStudio('${escHtml(c.channel_id)}', '${escHtml((t.short_title || t.long_title || '').replace(/'/g, ''))}')">+ ${escHtml((t.short_title || t.long_title || '').slice(0, 44))}</button>`).join('')}
              </div>
            </div>` : ''}
        </div>
      `;
    }).join('');
  }

  wave1Root.innerHTML = wave1Standby.length
    ? wave1Standby.map(c => `
        <div class="card">
          <div style="display:flex;justify-content:space-between;align-items:flex-start;gap:8px;margin-bottom:8px;">
            <div>
              <span class="valve-badge valve-STANDBY">STANDBY · Sóng 1</span>
              <div style="font-size:15px;font-weight:800;color:#fff;margin-top:5px;">${escHtml(c.channel_name)}</div>
              <div class="section-sub">${escHtml(c.handle || c.channel_id)} · ${fmtNum(c.channel_views)} views</div>
            </div>
          </div>
          <div style="font-size:12px;color:var(--muted);margin-bottom:10px;">
            Ngách: ${escHtml(ARCHETYPE_LABELS[c.archetype_id] || c.archetype_id)}<br/>
            Song sinh EN: <strong>${escHtml(c.twin_channel_id)}</strong>
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            <button class="btn btn-sm btn-emerald" onclick="openOneClickSeriesModal('${escHtml(c.channel_id)}', true)">🚀 Làm Nguyên Series</button>
            <button class="btn btn-sm btn-amber" onclick="updateChannelValve('${escHtml(c.channel_id)}','CANARY')">🟡 Bật Canary</button>
            <button class="btn btn-sm btn-emerald" onclick="updateChannelValve('${escHtml(c.channel_id)}','ACTIVE')">🟢 Bật Active</button>
            <button class="btn btn-sm" onclick="openStudioForChannel('${escHtml(c.channel_id)}')">Thử Tạo Spec</button>
          </div>
        </div>
      `).join('')
    : '<div class="card">Tất cả 4 kênh Sóng 1 đã được mở sang Canary/Active!</div>';
}

function populateShortStudioSelectors() {
  const sel = document.getElementById('studio-channel');
  const heroSel = document.getElementById('oneclick-channel');
  const channels = buildUnifiedChannels(v5State.data || {});
  const order = { ACTIVE: 0, CANARY: 1, STANDBY: 2, NEEDS_AUTH: 3 };
  channels.sort((a, b) => (order[a.state] ?? 9) - (order[b.state] ?? 9) || a.rollout_wave.localeCompare(b.rollout_wave));
  const optionsHtml = channels.map(c =>
    `<option value="${escHtml(c.channel_id)}">[${escHtml(c.state)} · ${escHtml(c.rollout_wave)}] ${escHtml(c.channel_name)} (${escHtml(c.language.toUpperCase())})</option>`
  ).join('');
  const curVal = (heroSel && heroSel.value) || (sel && sel.value) || v5State.oneClickChannelId || 'su_ke_lai';

  if (sel) {
    sel.innerHTML = optionsHtml;
    if (channels.some(c => c.channel_id === curVal)) sel.value = curVal;
  }
  if (heroSel) {
    heroSel.innerHTML = optionsHtml;
    if (channels.some(c => c.channel_id === curVal)) heroSel.value = curVal;
  }

  const specChSel = document.getElementById('spec-filter-channel');
  if (specChSel) {
    const prevF = specChSel.value || 'ALL';
    specChSel.innerHTML = '<option value="ALL">Tất cả 38 kênh</option>' + channels.map(c =>
      `<option value="${escHtml(c.channel_id)}">${escHtml(c.channel_name)} (${escHtml(c.language.toUpperCase())})</option>`
    ).join('');
    specChSel.value = channels.some(c => c.channel_id === prevF) ? prevF : 'ALL';
  }
  renderStudioTopicChips();
  updateWorkflowPrompt();
}

function syncOneClickChannel(channelId) {
  v5State.oneClickChannelId = channelId || 'su_ke_lai';
  const sel = document.getElementById('studio-channel');
  const heroSel = document.getElementById('oneclick-channel');
  if (sel && sel.value !== v5State.oneClickChannelId) {
    sel.value = v5State.oneClickChannelId;
    renderStudioTopicChips();
  }
  if (heroSel && heroSel.value !== v5State.oneClickChannelId) {
    heroSel.value = v5State.oneClickChannelId;
  }
  updateWorkflowPrompt();
}

function buildOneClickSeriesCommand(channelId, topic, doRender) {
  const ch = channelId || 'su_ke_lai';
  const cleanTopic = String(topic || '').trim();
  const topicPart = cleanTopic ? `, 'series_topic': ${_pyStr(cleanTopic)}` : '';
  const pyRender = doRender ? 'True' : 'False';
  return `/run-workflow Chạy .agents/skills/vp-production/scripts/wf_series_shorts.py với args={'channel': ${_pyStr(ch)}, 'episodes': 'auto_3_5'${topicPart}, 'mode': 'serialized_detail_short', 'render': ${pyRender}}`;
}

function _refreshOneClickModalUi() {
  const channels = buildUnifiedChannels(v5State.data || {});
  const chObj = channels.find(c => c.channel_id === v5State.oneClickChannelId);
  const chLabel = chObj ? `${chObj.channel_name} (${chObj.language.toUpperCase()})` : v5State.oneClickChannelId;
  const topic = (document.getElementById('oneclick-topic')?.value || '').trim();
  const cmd = buildOneClickSeriesCommand(v5State.oneClickChannelId, topic, v5State.oneClickRenderMode);

  const sub = document.getElementById('oneclick-modal-channel-sub');
  if (sub) {
    sub.textContent = `Kênh: ${chLabel}` + (topic ? ` · Chủ đề: "${topic}"` : ' · AI tự chọn Bộ Series hay nhất chưa trùng');
  }
  const box = document.getElementById('oneclick-cmd-box');
  if (box) box.value = cmd;

  const btnRender = document.getElementById('btn-oneclick-mode-render');
  const btnScript = document.getElementById('btn-oneclick-mode-script');
  if (btnRender) btnRender.classList.toggle('btn-primary', Boolean(v5State.oneClickRenderMode));
  if (btnScript) btnScript.classList.toggle('btn-primary', !v5State.oneClickRenderMode);

  const step3 = document.getElementById('oneclick-step3-li');
  if (step3) {
    step3.innerHTML = v5State.oneClickRenderMode
      ? '3️⃣ AI tự chạy lồng tiếng Colab T4, dựng hình Flow CDP &amp; ghép ra file MP4 hoàn chỉnh vào mục <strong>✅ Duyệt MP4</strong>.'
      : '3️⃣ AI dừng lại ngay sau khi viết xong trọn bộ kịch bản để bạn xem/sửa trên web trước khi bấm Xuất MP4.';
  }
  return cmd;
}

function openOneClickSeriesModal(channelIdOpt, doRenderOpt = true) {
  const heroSel = document.getElementById('oneclick-channel');
  const targetCh = channelIdOpt || (heroSel && heroSel.value) || v5State.oneClickChannelId || 'su_ke_lai';
  syncOneClickChannel(targetCh);
  v5State.oneClickRenderMode = Boolean(doRenderOpt);
  const cmd = _refreshOneClickModalUi();
  document.getElementById('oneclick-ai-modal')?.classList.add('open');
  copyText(cmd, '✅ Đã tự động Copy lệnh! Dán vào Chat AI rồi bấm Enter.');
}

function setOneClickModalMode(doRender) {
  v5State.oneClickRenderMode = Boolean(doRender);
  const cmd = _refreshOneClickModalUi();
  copyText(cmd, '✅ Đã cập nhật & Copy lại lệnh!');
}

function copyOneClickModalCommand() {
  const box = document.getElementById('oneclick-cmd-box');
  const cmd = (box && box.value) || _refreshOneClickModalUi();
  copyText(cmd, '✅ Đã sao chép lệnh! Dán vào Chat AI rồi bấm Enter.');
}

function closeOneClickSeriesModal() {
  document.getElementById('oneclick-ai-modal')?.classList.remove('open');
}

function _pyStr(s) {
  return `'${String(s || '').replace(/\\/g, '\\\\').replace(/'/g, "\\'")}'`;
}

function updateWorkflowPrompt() {
  const inp = document.getElementById('wf-prompt-preview');
  const sumBox = document.getElementById('wf-human-summary');
  const presetEl = document.getElementById('wf-preset');
  const chEl = document.getElementById('studio-channel');
  const cntEl = document.getElementById('wf-count');
  const smEl = document.getElementById('wf-series-mode');
  const stopicEl = document.getElementById('wf-series-topic');
  const cloneEl = document.getElementById('clone-vn-spec-path');
  if (!inp || !presetEl) return;

  const ch = (chEl && chEl.value) || 'su_ke_lai';
  const chLabel = (chEl && chEl.options && chEl.selectedIndex >= 0) ? chEl.options[chEl.selectedIndex].text : ch;
  const count = Math.max(1, Math.min(20, Number((cntEl && cntEl.value) || 4)));
  const seriesMode = (smEl && smEl.value) || 'auto_3_5';
  const seriesTopic = (stopicEl && stopicEl.value.trim()) || '';
  const epArg = seriesMode === 'auto_3_5' ? "'auto_3_5'" : String(count);
  const epLabel = seriesMode === 'auto_3_5' ? '3–5 tập (tự cân đối theo tình tiết)' : `${count} tập`;
  const selectedVnPaths = (v5State.specs || [])
    .filter(s => v5State.selectedSpecIds.has(s.spec_id) && s.language !== 'en')
    .map(s => s.spec_path);
  const vnSpec = (cloneEl && cloneEl.value.trim()) || selectedVnPaths[0] || v5State.lastScaffoldedPath || 'sys/runs/<job_id>/short_spec.json';
  const preset = presetEl.value;

  let cmd = '';
  let humanHtml = '';
  if (preset === 'series_specs' || preset === 'series_render') {
    const doRender = preset === 'series_render' ? 'True' : 'False';
    const topicPart = seriesTopic ? `, 'series_topic': ${_pyStr(seriesTopic)}` : '';
    cmd = `/run-workflow Chạy .agents/skills/vp-production/scripts/wf_series_shorts.py với args={'channel': ${_pyStr(ch)}, 'episodes': ${epArg}${topicPart}, 'mode': 'serialized_detail_short', 'render': ${doRender}}`;
    const topicNote = seriesTopic ? ` về chủ đề <strong>${escHtml(seriesTopic)}</strong>` : ' mới phù hợp nhất và chưa trùng kênh';
    humanHtml = preset === 'series_render'
      ? `AI sẽ tìm 1 Bộ Series${topicNote} cho kênh <strong>${escHtml(chLabel)}</strong>, chia thành <strong>${epLabel}</strong> (20 cảnh/tập, tiêu đề độc lập chuẩn V4), viết xong toàn bộ kịch bản rồi <strong>render hàng loạt ra MP4</strong>.`
      : `AI sẽ tìm 1 Bộ Series${topicNote} cho kênh <strong>${escHtml(chLabel)}</strong>, chia thành <strong>${epLabel}</strong> (20 cảnh/tập ~100s, nối mạch truyện nhưng tiêu đề vẫn độc lập), rồi <strong>dừng ở khâu kịch bản</strong> đưa lên bảng trên để bạn xem &amp; render sau.`;
  } else if (preset === 'batch_specs' || preset === 'batch_render') {
    const doRender = preset === 'batch_render' ? 'True' : 'False';
    cmd = `/run-workflow Chạy .agents/skills/vp-production/scripts/wf_batch_shorts.py với args={'channels': [${_pyStr(ch)}], 'count_per_channel': ${count}, 'render': ${doRender}}`;
    humanHtml = `AI sẽ viết <strong>${count} tập Short độc lập</strong> (mỗi tập 1 chủ đề riêng) cho kênh <strong>${escHtml(chLabel)}</strong> và đưa vào bảng <em>Kho Kịch Bản</em> ở trên.`;
  } else if (preset === 'selected_clone_en' || preset === 'clone_en') {
    const targets = selectedVnPaths.length ? selectedVnPaths : [vnSpec];
    const pyList = JSON.stringify(targets);
    cmd = `/run-workflow Chạy .agents/skills/vp-production/scripts/wf_clone_en_twins.py với args={'spec_paths': ${pyList}, 'render': False}`;
    humanHtml = selectedVnPaths.length
      ? `AI sẽ dịch tự nhiên <strong>${selectedVnPaths.length} kịch bản VN bạn đang tick chọn</strong> sang kênh Tiếng Anh song sinh để bạn kiểm tra hoặc bấm sản xuất ngay.`
      : `Mẹo: Hãy tick chọn 1 hoặc nhiều tập VN ở bảng trên trước rồi copy! (Hiện đang trỏ tới: <code>${escHtml(vnSpec)}</code>)`;
  } else if (preset === 'wave1_specs') {
    cmd = `/run-workflow Chạy .agents/skills/vp-production/scripts/wf_batch_shorts.py với args={'channels': 'wave_1', 'count_per_channel': 1, 'render': False}`;
    humanHtml = `AI sẽ viết sẵn <strong>4 kịch bản thử nghiệm</strong> cho cả 4 kênh Sóng 1 cùng lúc.`;
  } else {
    cmd = `/run-workflow Chạy .agents/skills/vp-production/scripts/wf_qa_and_publish.py với args={'channel': ${_pyStr(ch)}, 'job_dir': 'video/<job_id>', 'auto_publish': False}`;
    humanHtml = `Hội đồng 3 AI sẽ kiểm tra lại giọng đọc, phụ đề và hình ảnh các tập đã render của kênh <strong>${escHtml(chLabel)}</strong> trước khi đăng lên YouTube.`;
  }
  inp.value = cmd;
  if (sumBox) sumBox.innerHTML = humanHtml;
}

function copyWorkflowPrompt() {
  updateWorkflowPrompt();
  const inp = document.getElementById('wf-prompt-preview');
  if (inp && inp.value) copyText(inp.value);
}

/* ============================================================================
 * Studio V5 Spec Queue, 1-Click Production Runner, Inline Editor & Quick Player
 * ============================================================================ */

function setSpecStatusFilter(statusVal) {
  v5State.specStatusFilter = statusVal;
  v5State.specFilterInitialized = true;
  document.querySelectorAll('.spec-filter-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.specStatus === statusVal);
  });
  renderSpecQueue();
}

function updateSelectedCounter() {
  const n = v5State.selectedSpecIds.size;
  const badge = document.getElementById('spec-selected-badge');
  const btnCnt = document.getElementById('btn-produce-count');
  if (badge) badge.textContent = `Đã chọn: ${n} tập`;
  if (btnCnt) btnCnt.textContent = String(n);
  updateWorkflowPrompt();
}

function populateSpecSeriesFilter() {
  const sel = document.getElementById('spec-filter-series');
  if (!sel) return;
  const chF = (document.getElementById('spec-filter-channel')?.value || 'ALL');
  const prev = sel.value || 'ALL';
  const groups = (v5State.seriesGroups || []).filter(g => chF === 'ALL' || g.channel_id === chF);
  sel.innerHTML = [
    '<option value="ALL">Tất cả Bộ Series &amp; Tập lẻ</option>',
    ...groups.map(g => `<option value="${escHtml(g.series_id)}">📚 ${escHtml(g.series_title)} (${g.drafted_count}/${g.total_planned})</option>`),
    '<option value="STANDALONE">📄 Chỉ tập lẻ (Không thuộc Series)</option>',
  ].join('');
  if ([...sel.options].some(o => o.value === prev)) sel.value = prev;
  else sel.value = 'ALL';
}

function renderSeriesCardsStrip() {
  const strip = document.getElementById('series-cards-strip');
  if (!strip) return;
  const chF = (document.getElementById('spec-filter-channel')?.value || 'ALL');
  const curSer = (document.getElementById('spec-filter-series')?.value || 'ALL');
  const groups = (v5State.seriesGroups || []).filter(g => chF === 'ALL' || g.channel_id === chF);
  if (!groups.length) {
    strip.innerHTML = '';
    return;
  }

  strip.innerHTML = groups.map(g => {
    const activeCls = curSer === g.series_id ? 'series-active' : '';
    const statusParts = [
      `✅ ${g.rendered_count}/${g.total_planned} đã có MP4`,
      g.ready_count ? `📝 ${g.ready_count} chờ render` : '',
      g.missing_spec_count ? `✍️ ${g.missing_spec_count} tập chưa viết` : '',
    ].filter(Boolean).join(' · ');

    return `
      <div class="series-card ${activeCls}">
        <div>
          <div style="display:flex;justify-content:space-between;align-items:center;gap:6px;margin-bottom:4px;">
            <span class="series-pill">📚 ${escHtml(g.channel_name || g.channel_id)} · ${g.total_planned} tập</span>
            ${g.historical_span ? `<span style="font-size:11px;color:var(--dim);">${escHtml(g.historical_span)}</span>` : ''}
          </div>
          <div style="font-weight:700;color:#fff;font-size:13.5px;line-height:1.35;">${escHtml(g.series_title)}</div>
          <div style="font-size:12px;color:var(--muted);margin-top:4px;">${escHtml(statusParts)}</div>
        </div>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          ${g.ready_count > 0 ? `
            <button type="button" class="btn btn-sm" data-series-id="${escHtml(g.series_id)}" onclick="selectSeriesReadySpecs(this)">☑️ Chọn ${g.ready_count} tập chờ</button>
            <button type="button" class="btn btn-sm btn-primary" data-series-id="${escHtml(g.series_id)}" onclick="produceSeriesReady(this)">🎬 Render Cả Bộ (${g.ready_count})</button>
          ` : ''}
          ${g.missing_spec_count > 0 ? `
            <button type="button" class="btn btn-sm btn-amber" data-series-id="${escHtml(g.series_id)}" onclick="copyMissingSeriesWorkflow(this)">🤖 Copy Lệnh Viết ${g.missing_spec_count} Tập Thiếu</button>
          ` : ''}
          <button type="button" class="btn btn-sm" data-series-id="${escHtml(g.series_id)}" onclick="filterBySeriesId('${escHtml(g.series_id)}')">Xem trọn bộ</button>
        </div>
      </div>
    `;
  }).join('');
}

function filterBySeriesId(seriesId) {
  const sel = document.getElementById('spec-filter-series');
  if (sel) sel.value = seriesId;
  setSpecStatusFilter('ALL');
}

function selectSeriesReadySpecs(btnEl) {
  const sid = btnEl.getAttribute('data-series-id');
  const g = (v5State.seriesGroups || []).find(x => x.series_id === sid);
  if (!g) return;
  const sel = document.getElementById('spec-filter-series');
  if (sel) sel.value = sid;
  v5State.selectedSpecIds.clear();
  (g.ready_spec_ids || []).forEach(id => v5State.selectedSpecIds.add(id));
  setSpecStatusFilter('READY');
  showToast(`☑️ Đã chọn ${g.ready_spec_ids.length} tập chờ của bộ "${g.series_title}"`);
}

function produceSeriesReady(btnEl) {
  const sid = btnEl.getAttribute('data-series-id');
  const g = (v5State.seriesGroups || []).find(x => x.series_id === sid);
  if (!g || !(g.ready_spec_ids || []).length) return;
  produceSpecIds(g.ready_spec_ids, false);
}

function copyMissingSeriesWorkflow(btnEl) {
  const sid = btnEl.getAttribute('data-series-id');
  const g = (v5State.seriesGroups || []).find(x => x.series_id === sid);
  if (!g) return;
  const cmd = `/run-workflow Chạy .agents/skills/vp-production/scripts/wf_series_shorts.py với args={'channel': ${_pyStr(g.channel_id)}, 'existing_series_id': ${_pyStr(g.series_id)}, 'mode': 'serialized_detail_short', 'render': False}`;
  const inp = document.getElementById('wf-prompt-preview');
  if (inp) inp.value = cmd;
  copyText(cmd);
  showToast(`📋 Đã copy lệnh viết ${g.missing_spec_count} tập thiếu cho bộ "${g.series_title}" — dán vào ô Chat AI!`);
}

function getVisibleSpecs() {
  const specs = v5State.specs || [];
  const chF = (document.getElementById('spec-filter-channel')?.value || 'ALL');
  const srF = (document.getElementById('spec-filter-series')?.value || 'ALL');
  const stF = v5State.specStatusFilter || 'ALL';
  const q = (document.getElementById('spec-search')?.value || '').trim().toLowerCase();

  const out = specs.filter(s => {
    if (chF !== 'ALL' && s.channel_id !== chF) return false;
    if (srF === 'STANDALONE' && s.series_id) return false;
    if (srF !== 'ALL' && srF !== 'STANDALONE' && s.series_id !== srF) return false;
    if (stF !== 'ALL') {
      if (stF === 'RUNNING') {
        if (s.prod_status !== 'RUNNING' && s.prod_status !== 'QUEUED') return false;
      } else if (s.prod_status !== stF) {
        return false;
      }
    }
    if (q && !(`${s.title} ${s.job_id} ${s.channel_name} ${s.series_title} ${s.hook_preview}`.toLowerCase().includes(q))) return false;
    return true;
  });

  if (srF !== 'ALL' && srF !== 'STANDALONE') {
    out.sort((a, b) => (Number(a.series_order || 999) - Number(b.series_order || 999)) || (Number(a.episode_num || 999) - Number(b.episode_num || 999)));
  }
  return out;
}

function toggleSpecCheck(el) {
  const sid = el.getAttribute('data-spec-id');
  if (!sid) return;
  if (el.checked) v5State.selectedSpecIds.add(sid);
  else v5State.selectedSpecIds.delete(sid);
  updateSelectedCounter();
}

function toggleSelectAllVisibleSpecs(checked) {
  const visible = getVisibleSpecs();
  visible.forEach(s => {
    if (checked) v5State.selectedSpecIds.add(s.spec_id);
    else v5State.selectedSpecIds.delete(s.spec_id);
  });
  renderSpecQueue();
}

function renderRunnerBanner() {
  const panel = document.getElementById('studio-runner-panel');
  if (!panel) return;
  const r = v5State.runner || { state: 'IDLE' };
  const active = r.active;
  const queued = r.queued || [];
  const latest = (r.recent && r.recent[0]) || null;

  if (!active && !queued.length) {
    if (latest && (Date.now() - Date.parse(latest.finished_at || 0)) < 180000) {
      const ok = latest.status === 'DONE';
      panel.innerHTML = `
        <div class="runner-banner ${ok ? '' : 'runner-error'}">
          <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
            <div>
              <strong>${ok ? '✅ Hoàn tất:' : '❌ Lỗi sản xuất:'} ${escHtml(latest.title)}</strong>
              <div class="section-sub">${ok ? (latest.prep_only ? 'Kiểm tra nhanh hợp lệ.' : 'Đã xuất MP4 xong — bấm ▶️ Xem MP4 hoặc mở tab Duyệt MP4!') : escHtml(latest.error || 'Xem nhật ký chi tiết.')} (${latest.elapsed_sec || 0}s)</div>
            </div>
            <button type="button" class="btn btn-sm" onclick="document.getElementById('studio-runner-panel').innerHTML=''">Ẩn</button>
          </div>
        </div>
      `;
    } else {
      panel.innerHTML = '';
    }
    return;
  }

  const logs = (r.log_tail || []).slice(-18).join('\n');
  panel.innerHTML = `
    <div class="runner-banner">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap;">
        <div>
          <span class="valve-badge valve-CANARY">⏳ ĐANG SẢN XUẤT</span>
          ${queued.length ? `<span class="pill-tag">Chờ nối tiếp: ${queued.length} tập</span>` : ''}
          <div style="font-size:15px;font-weight:800;color:#fff;margin-top:4px;">${escHtml(active ? active.title : '')}</div>
          <div class="section-sub">${escHtml(active ? active.stage_label : '')} · Đã chạy ${active ? active.elapsed_sec : 0}s</div>
        </div>
        <button type="button" class="btn btn-sm btn-rose" onclick="cancelProduction()">⏹️ Dừng Sản Xuất</button>
      </div>
      ${logs ? `<details style="margin-top:8px;"><summary style="cursor:pointer;font-size:12px;color:var(--primary);">Xem nhật ký chạy trực tiếp (${(r.log_tail || []).length} dòng)</summary><pre class="runner-log-pre">${escHtml(logs)}</pre></details>` : ''}
    </div>
  `;
}

function renderSpecQueue() {
  const tbody = document.getElementById('studio-specs-tbody');
  if (!tbody) return;
  const c = v5State.specCounts || { ready: 0, running: 0, rendered: 0, failed: 0 };
  const total = (v5State.specs || []).length;

  const setTxt = (id, val) => { const el = document.getElementById(id); if (el) el.textContent = String(val); };
  setTxt('badge-specs-ready', c.ready || 0);
  setTxt('spec-cnt-ready', c.ready || 0);
  setTxt('spec-cnt-running', c.running || 0);
  setTxt('spec-cnt-rendered', c.rendered || 0);
  setTxt('spec-cnt-all', total);

  document.querySelectorAll('.spec-filter-btn').forEach(btn => {
    btn.classList.toggle('active', btn.dataset.specStatus === v5State.specStatusFilter);
  });

  populateSpecSeriesFilter();
  renderSeriesCardsStrip();
  renderRunnerBanner();

  const visible = getVisibleSpecs();
  const selAllBox = document.getElementById('spec-select-all');
  if (selAllBox) {
    selAllBox.checked = visible.length > 0 && visible.every(s => v5State.selectedSpecIds.has(s.spec_id));
  }

  if (!visible.length) {
    tbody.innerHTML = `
      <tr>
        <td colspan="4" style="text-align:center;padding:24px;color:var(--muted);">
          Không có kịch bản nào ở mục này. Hãy bấm tab <strong>Tất cả</strong> hoặc tạo kịch bản mới ở khung bên dưới!
        </td>
      </tr>
    `;
    updateSelectedCounter();
    return;
  }

  tbody.innerHTML = visible.map(s => {
    const checked = v5State.selectedSpecIds.has(s.spec_id) ? 'checked' : '';
    const hiClass = v5State.highlightSpecId === s.spec_id ? 'spec-row-highlight' : '';
    const statusMap = {
      RUNNING: '<span class="valve-badge valve-CANARY">⏳ Đang chạy</span>',
      QUEUED: '<span class="valve-badge valve-STANDBY">🕒 Đang chờ</span>',
      READY: '<span class="valve-badge valve-CANARY">📝 Chờ sản xuất</span>',
      RENDERED: '<span class="valve-badge valve-ACTIVE">✅ Đã có MP4</span>',
      FAILED: '<span class="valve-badge valve-NEEDS_AUTH">❌ Lỗi</span>',
    };
    const stBadge = statusMap[s.prod_status] || escHtml(s.prod_status);
    const isBusy = s.prod_status === 'RUNNING' || s.prod_status === 'QUEUED';
    const showClone = s.language !== 'en' && s.twin_channel_id;

    return `
      <tr class="${hiClass}">
        <td>
          <input type="checkbox" class="spec-checkbox" data-spec-id="${escHtml(s.spec_id)}" ${checked} onchange="toggleSpecCheck(this)" />
        </td>
        <td>
          <div style="display:flex;gap:6px;flex-wrap:wrap;align-items:center;margin-bottom:4px;">
            <span class="pill-tag">${escHtml(s.channel_name || s.channel_id)}</span>
            ${s.series_id
              ? `<span class="series-pill">📚 ${escHtml(s.series_title || s.series_id)} · Tập ${s.series_order || '?'}/${s.series_total || '?'}</span>`
              : '<span class="pill-tag">📄 Tập lẻ</span>'}
            <span class="pill-tag">${escHtml(s.format_label || s.engine_type)}</span>
            <span style="font-size:11.5px;color:var(--dim);">${s.beats_count} cảnh · ~${s.est_duration_sec}s</span>
          </div>
          <div style="font-weight:700;color:#fff;font-size:14px;">${escHtml(s.title)}</div>
          ${s.hook_preview ? `<div class="spec-hook-line">“${escHtml(s.hook_preview)}”</div>` : ''}
          ${s.last_error ? `<div style="font-size:11.5px;color:var(--rose);margin-top:3px;">${escHtml(s.last_error)}</div>` : ''}
        </td>
        <td>${stBadge}</td>
        <td>
          <div style="display:flex;gap:6px;flex-wrap:wrap;">
            ${s.mp4_relpath
              ? `<button type="button" class="btn btn-sm btn-emerald" data-mp4-rel="${escHtml(s.mp4_relpath)}" data-title="${escHtml(s.title)}" data-job="${escHtml(s.job_id)}" onclick="openQuickVideoModal(this)">▶️ Xem MP4</button>
                 <button type="button" class="btn btn-sm" data-spec-id="${escHtml(s.spec_id)}" ${isBusy ? 'disabled' : ''} onclick="produceSingleSpec(this,false)">🔄 Làm Lại</button>`
              : `<button type="button" class="btn btn-sm btn-primary" data-spec-id="${escHtml(s.spec_id)}" ${isBusy ? 'disabled' : ''} onclick="produceSingleSpec(this,false)">🎬 Sản Xuất Ngay</button>`
            }
            <button type="button" class="btn btn-sm" data-spec-id="${escHtml(s.spec_id)}" onclick="openSpecEditor(this)">✏️ Sửa</button>
            <button type="button" class="btn btn-sm v7-btn-inline-gold" data-spec-id="${escHtml(s.spec_id)}" onclick="if(typeof openSpecInV7Director==='function') openSpecInV7Director(this.getAttribute('data-spec-id'))">🎞️ Đạo Diễn V7</button>
            ${showClone ? `<button type="button" class="btn btn-sm" data-spec-id="${escHtml(s.spec_id)}" data-title="${escHtml(s.title)}" onclick="cloneSpecFromQueue(this)">🌐 Nhân Bản EN</button>` : ''}
            ${(!s.mp4_relpath && !isBusy) ? `<button type="button" class="btn btn-sm btn-rose" data-spec-id="${escHtml(s.spec_id)}" data-title="${escHtml(s.title)}" onclick="deleteSingleDraft(this)">🗑️ Xóa nháp</button>` : ''}
          </div>
        </td>
      </tr>
    `;
  }).join('');

  updateSelectedCounter();
}

function refreshSpecQueue() {
  return fetch(`${API_BASE}/api/specs`)
    .then(r => (r.ok ? r.json() : null))
    .then(res => {
      if (!res || res.status !== 'ok') return;
      v5State.specs = res.specs || [];
      v5State.seriesGroups = res.series_groups || [];
      v5State.specCounts = res.counts || { ready: 0, running: 0, rendered: 0, failed: 0 };
      if (res.runner) v5State.runner = res.runner;
      if (!v5State.specFilterInitialized) {
        v5State.specStatusFilter = (v5State.specCounts.ready > 0 || v5State.specCounts.running > 0) ? 'READY' : 'ALL';
        v5State.specFilterInitialized = true;
      }
      renderSpecQueue();
      if (v5State.runner && v5State.runner.state === 'RUNNING') startRunnerPolling();
    })
    .catch(() => {});
}

function _pollRunnerOnce() {
  return fetch(`${API_BASE}/api/production-jobs`)
    .then(r => (r.ok ? r.json() : null))
    .then(res => {
      if (!res || !res.runner) return;
      const prevActive = v5State.runner && v5State.runner.active && v5State.runner.active.spec_id;
      const nextActive = res.runner.active && res.runner.active.spec_id;
      v5State.runner = res.runner;
      if (prevActive !== nextActive || res.runner.state !== 'RUNNING') {
        refreshSpecQueue();
        fetch(`${API_BASE}/api/review-queue`)
          .then(rq => (rq.ok ? rq.json() : null))
          .then(qd => {
            if (qd && v5State.data) {
              v5State.data.review_queue = qd;
              renderPulseBar();
              renderReviewTheater();
            }
          })
          .catch(() => {});
      } else {
        renderRunnerBanner();
      }
      if (res.runner.state !== 'RUNNING') stopRunnerPolling();
    })
    .catch(() => {});
}

function startRunnerPolling() {
  if (!window.__vpVisBound && typeof document !== 'undefined' && document.addEventListener) {
    window.__vpVisBound = true;
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden && v5State.runnerPollTimer) {
        _pollRunnerOnce();
      }
    });
  }
  if (v5State.runnerPollTimer) return;
  v5State.runnerPollTimer = setInterval(() => {
    if (typeof document !== 'undefined' && document.hidden) return;
    _pollRunnerOnce();
  }, 3000);
}

function stopRunnerPolling() {
  if (v5State.runnerPollTimer) {
    clearInterval(v5State.runnerPollTimer);
    v5State.runnerPollTimer = null;
  }
}

function produceSpecIds(specIds, prepOnly) {
  if (!specIds || !specIds.length) {
    showToast('⚠️ Hãy tick chọn ít nhất 1 kịch bản ở bảng trên trước!');
    return;
  }
  fetch(`${API_BASE}/api/produce-specs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ spec_ids: specIds, visual_mode: 'hybrid_2k', prep_only: Boolean(prepOnly) }),
  })
    .then(r => r.json())
    .then(res => {
      if (res.status !== 'ok') throw new Error(res.message || 'Không khởi động được tiến trình');
      v5State.runner = res.runner || v5State.runner;
      showToast(prepOnly
        ? `🧪 Đang kiểm tra nhanh ${specIds.length} kịch bản...`
        : `🎬 Đã đưa ${specIds.length} kịch bản vào hàng đợi sản xuất!`);
      startRunnerPolling();
      refreshSpecQueue();
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function produceSingleSpec(btnEl, prepOnly) {
  const sid = btnEl.getAttribute('data-spec-id');
  if (sid) produceSpecIds([sid], prepOnly);
}

function produceSelectedSpecs(prepOnly) {
  const ids = Array.from(v5State.selectedSpecIds);
  produceSpecIds(ids, prepOnly);
}

function cancelProduction() {
  fetch(`${API_BASE}/api/production-cancel`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ stop_active: true }),
  })
    .then(r => r.json())
    .then(res => {
      if (res.runner) v5State.runner = res.runner;
      stopRunnerPolling();
      refreshSpecQueue();
      showToast('⏹️ Đã dừng tiến trình sản xuất.');
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function openSpecEditor(btnEl) {
  const sid = btnEl.getAttribute('data-spec-id');
  if (!sid) return;
  fetch(`${API_BASE}/api/spec-detail?spec_id=${encodeURIComponent(sid)}`)
    .then(r => r.json())
    .then(res => {
      if (res.status !== 'ok') throw new Error(res.message || 'Không đọc được kịch bản');
      v5State.editingSpec = res;
      const s = res.summary || {};
      document.getElementById('editor-modal-heading').textContent = `✏️ Sửa Kịch Bản: ${s.channel_name || s.channel_id}`;
      document.getElementById('editor-modal-sub').textContent = `${s.job_id} · ${s.beats_count} cảnh · ~${s.est_duration_sec}s`;
      const warnBox = document.getElementById('editor-modal-warnings');
      if (warnBox) {
        warnBox.textContent = (res.v4_warnings || []).length
          ? `Lưu ý V4: ${(res.v4_warnings || []).join(', ')}`
          : '✓ Kịch bản hợp lệ chuẩn V4.';
      }
      const body = document.getElementById('editor-modal-body');
      body.innerHTML = `
        <div>
          <label class="field-lbl" for="ed-title">Tên Video YouTube (<span id="ed-title-len">${(res.title || '').length}</span>/55 ký tự)</label>
          <input id="ed-title" class="v5-input" value="${escHtml(res.title || '')}" oninput="const c=document.getElementById('ed-title-len'); if(c) c.textContent=this.value.length" />
        </div>
        <div class="form-row-2">
          <div>
            <label class="field-lbl" for="ed-thumb">Chữ Lớn Trên Ảnh Bìa (2–4 chữ)</label>
            <input id="ed-thumb" class="v5-input" value="${escHtml(res.thumbnail_text || '')}" />
          </div>
          <div>
            <label class="field-lbl" for="ed-pin">Câu Hỏi Ghim Bình Luận</label>
            <input id="ed-pin" class="v5-input" value="${escHtml(res.pinned_comment || '')}" />
          </div>
        </div>
        <div class="field-lbl" style="margin-top:4px;">Lời Thoại Từng Cảnh (${(res.beats || []).length} cảnh)</div>
        ${(res.beats || []).map(b => `
          <div class="beat-edit-row">
            <div style="display:flex;justify-content:space-between;font-size:11.5px;color:var(--primary);margin-bottom:5px;">
              <strong>${escHtml(b.beat_id)} · ${escHtml(b.role || '')}</strong>
              <span style="color:var(--dim);">${b.duration_sec}s</span>
            </div>
            <textarea class="v5-textarea ed-beat-spoken" data-beat-idx="${b.index}" rows="2">${escHtml(b.spoken_text || '')}</textarea>
            <details style="margin-top:4px;">
              <summary style="cursor:pointer;font-size:11px;color:var(--dim);">Mô tả hình ảnh (tiếng Anh cho Flow)</summary>
              <textarea class="v5-textarea ed-beat-visual" data-beat-idx="${b.index}" rows="2" style="margin-top:4px;font-size:12px;">${escHtml(b.visual_prompt || '')}</textarea>
            </details>
          </div>
        `).join('')}
      `;
      document.getElementById('spec-editor-modal').classList.add('open');
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function closeSpecEditor() {
  document.getElementById('spec-editor-modal')?.classList.remove('open');
  v5State.editingSpec = null;
}

function saveSpecEditor(andProduce) {
  const ed = v5State.editingSpec;
  if (!ed || !ed.summary) return;
  const specId = ed.summary.spec_id;
  const spokenEls = Array.from(document.querySelectorAll('#editor-modal-body .ed-beat-spoken'));
  const visualMap = {};
  document.querySelectorAll('#editor-modal-body .ed-beat-visual').forEach(el => {
    visualMap[el.getAttribute('data-beat-idx')] = el.value;
  });
  const beats = spokenEls.map(el => {
    const idx = Number(el.getAttribute('data-beat-idx'));
    return {
      index: idx,
      spoken_text: el.value,
      visual_prompt: visualMap[String(idx)] ?? '',
    };
  });
  const payload = {
    spec_id: specId,
    title: document.getElementById('ed-title')?.value || '',
    thumbnail_text: document.getElementById('ed-thumb')?.value || '',
    pinned_comment: document.getElementById('ed-pin')?.value || '',
    beats,
  };
  fetch(`${API_BASE}/api/spec-save`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
    .then(r => r.json())
    .then(res => {
      if (res.status !== 'ok') throw new Error(res.message || 'Lưu thất bại');
      v5State.highlightSpecId = specId;
      closeSpecEditor();
      refreshSpecQueue();
      showToast('✓ Đã lưu chỉnh sửa kịch bản!');
      if (andProduce) produceSpecIds([specId], false);
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function cloneSpecFromQueue(btnEl) {
  const sid = btnEl.getAttribute('data-spec-id');
  const curTitle = btnEl.getAttribute('data-title') || '';
  if (!sid) return;
  const enTitle = window.prompt(
    `Nhân bản "${curTitle}" sang kênh Tiếng Anh song sinh.\nNhập tiêu đề Tiếng Anh (<=55 ký tự) hoặc để trống rồi nhờ AI dịch sau:`,
    ''
  );
  if (enTitle === null) return;
  fetch(`${API_BASE}/api/clone-twin-spec`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ spec_id: sid, translated_title: enTitle.trim() }),
  })
    .then(r => r.json())
    .then(res => {
      if (res.status !== 'ok') throw new Error(res.message || 'Nhân bản thất bại');
      v5State.highlightSpecId = res.spec_id || '';
      v5State.specStatusFilter = 'READY';
      refreshSpecQueue();
      showToast(`✓ Đã tạo bản Tiếng Anh cho kênh ${res.target_channel_id} — xem ở đầu bảng!`);
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function openQuickVideoModal(btnEl) {
  const rel = btnEl.getAttribute('data-mp4-rel');
  const title = btnEl.getAttribute('data-title') || 'Video MP4';
  const jid = btnEl.getAttribute('data-job') || '';
  if (!rel) return;
  const player = document.getElementById('quick-video-player');
  document.getElementById('quick-video-title').textContent = `▶️ ${title}`;
  document.getElementById('quick-video-sub').textContent = jid;
  if (player) {
    player.src = `${API_BASE}/media/${encodeURI(rel)}?t=${Date.now()}`;
    player.play().catch(() => {});
  }
  document.getElementById('quick-video-modal')?.classList.add('open');
}

function closeQuickVideoModal() {
  const player = document.getElementById('quick-video-player');
  if (player) {
    player.pause();
    player.removeAttribute('src');
  }
  document.getElementById('quick-video-modal')?.classList.remove('open');
}

function renderStudioTopicChips() {
  const sel = document.getElementById('studio-channel');
  const box = document.getElementById('studio-topic-chips');
  if (!sel || !box) return;
  const channels = buildUnifiedChannels(v5State.data || {});
  const ch = channels.find(c => c.channel_id === sel.value);
  const topics = (ch && ch.fresh_topic_queue) || [];
  box.innerHTML = topics.length
    ? topics.map(t => `<button type="button" class="btn btn-sm" onclick="document.getElementById('studio-topic').value='${escHtml((t.short_title || t.long_title || '').replace(/'/g, ''))}'">+ ${escHtml((t.short_title || t.long_title || '').slice(0, 50))}</button>`).join('')
    : '<span class="section-sub">Nhập trực tiếp tiêu đề chủ đề ở ô bên dưới (tối đa 55 ký tự).</span>';
  updateWorkflowPrompt();
}

function openStudioForChannel(channelId) {
  syncOneClickChannel(channelId);
  switchTab('tab-studio');
}

function prefillShortStudio(channelId, topicTitle) {
  openStudioForChannel(channelId);
  const inp = document.getElementById('studio-topic');
  if (inp) inp.value = topicTitle;
}

function submitScaffoldShort(ev) {
  ev.preventDefault();
  const channelId = document.getElementById('studio-channel').value;
  const formatProfile = document.getElementById('studio-mode').value;
  const seriesTitle = (document.getElementById('studio-series-title')?.value || '').trim();
  const seriesEpisodesRaw = (document.getElementById('studio-series-episodes')?.value || '').trim();

  if (seriesTitle || seriesEpisodesRaw) {
    if (!seriesTitle || !seriesEpisodesRaw) {
      showToast('⚠️ Để tạo Bộ Series, hãy nhập đủ Tên Series VÀ ít nhất 2 dòng tên tập!');
      return;
    }
    fetch(`${API_BASE}/api/scaffold-series`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        channel_id: channelId,
        series_title: seriesTitle,
        format_profile: formatProfile,
        episode_titles: seriesEpisodesRaw,
      }),
    })
      .then(r => r.json())
      .then(res => {
        if (res.status !== 'ok') throw new Error(res.message || 'Lỗi tạo Bộ Series');
        v5State.selectedSpecIds.clear();
        (res.spec_ids || []).forEach(id => v5State.selectedSpecIds.add(id));
        v5State.highlightSpecId = (res.spec_ids && res.spec_ids[0]) || '';
        const serSel = document.getElementById('spec-filter-series');
        v5State.specStatusFilter = 'READY';
        refreshSpecQueue().then(() => {
          if (serSel && res.series_id) {
            serSel.value = res.series_id;
            renderSpecQueue();
          }
        });
        document.getElementById('studio-result-box').innerHTML = `
          <div class="section-title" style="color:var(--emerald);font-size:14px;">✓ Đã tạo Bộ Series "${escHtml(res.series_title)}" (${res.count} tập)!</div>
          <div class="section-sub" style="margin:6px 0;">Đã tự động lọc &amp; tick chọn ${res.count} tập ở bảng trên. Sửa lời thoại từng tập hoặc bấm Render Cả Bộ bên dưới.</div>
          <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap;">
            <button type="button" class="btn btn-sm btn-primary" onclick="produceSelectedSpecs(false)">🎬 Sản Xuất Cả Bộ (${res.count} tập)</button>
          </div>
        `;
        showToast(`✓ Đã tạo Series "${res.series_title}" (${res.count} tập)`);
      })
      .catch(err => showToast(`❌ ${err.message}`));
    return;
  }

  const payload = {
    channel_id: channelId,
    topic_title: document.getElementById('studio-topic').value.trim(),
    format_profile: formatProfile,
    hook_line: document.getElementById('studio-hook').value.trim(),
    option_a: document.getElementById('studio-opt-a').value.trim(),
    option_b: document.getElementById('studio-opt-b').value.trim(),
  };
  if (!payload.topic_title) {
    showToast('⚠️ Vui lòng nhập Tên Bộ Series hoặc Tên 1 Tập Lẻ!');
    return;
  }
  fetch(`${API_BASE}/api/scaffold-short`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
    .then(r => r.json())
    .then(res => {
      if (res.status !== 'ok') throw new Error(res.message || 'Lỗi tạo spec');
      v5State.lastScaffoldedPath = res.spec_path;
      v5State.highlightSpecId = res.spec_id || '';
      v5State.selectedSpecIds.add(res.spec_id || '');
      const cloneInp = document.getElementById('clone-vn-spec-path');
      if (cloneInp) cloneInp.value = res.spec_path;
      document.getElementById('studio-result-box').innerHTML = `
        <div class="section-title" style="color:var(--emerald);font-size:14px;">✓ Đã đưa kịch bản "${escHtml(res.job_id)}" lên bảng Chọn Để Sản Xuất!</div>
        <div class="section-sub" style="margin:6px 0;">Bạn có thể bấm Sản Xuất Ngay bên dưới hoặc sửa lời thoại ở bảng trên.</div>
        <div style="margin-top:8px;display:flex;gap:8px;flex-wrap:wrap;">
          <button type="button" class="btn btn-sm btn-primary" data-spec-id="${escHtml(res.spec_id || '')}" onclick="produceSingleSpec(this,false)">🎬 Sản Xuất Video Ngay</button>
          <button type="button" class="btn btn-sm" data-spec-id="${escHtml(res.spec_id || '')}" onclick="openSpecEditor(this)">✏️ Sửa Lời Thoại</button>
        </div>
      `;
      v5State.specStatusFilter = 'READY';
      refreshSpecQueue();
      showToast(`✓ Đã tạo kịch bản ${res.job_id}`);
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function deleteDraftIds(specIds, confirmMsg) {
  if (!specIds || !specIds.length) {
    showToast('⚠️ Hãy chọn ít nhất 1 bản nháp chưa render để xóa.');
    return;
  }
  if (!window.confirm(confirmMsg)) return;
  fetch(`${API_BASE}/api/spec-delete`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ spec_ids: specIds }),
  })
    .then(r => r.json())
    .then(res => {
      if (res.status !== 'ok') throw new Error(res.message || 'Không xóa được bản nháp');
      specIds.forEach(id => v5State.selectedSpecIds.delete(id));
      refreshSpecQueue();
      showToast(`🗑️ Đã đưa ${res.count || specIds.length} bản nháp vào lưu trữ dự phòng.`);
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function deleteSingleDraft(btnEl) {
  const sid = btnEl.getAttribute('data-spec-id');
  const title = btnEl.getAttribute('data-title') || sid;
  if (!sid) return;
  deleteDraftIds([sid], `Chuyển bản nháp "${title}" vào thùng lưu trữ dự phòng (chỉ xóa nháp chưa có MP4)?`);
}

function deleteSelectedDrafts() {
  const ids = Array.from(v5State.selectedSpecIds);
  if (!ids.length) {
    showToast('⚠️ Hãy tick chọn các tập nháp chưa render trước!');
    return;
  }
  const hasRendered = ids.some(id => {
    const it = (v5State.specs || []).find(s => s.spec_id === id);
    return it && Boolean(it.mp4_relpath);
  });
  if (hasRendered) {
    showToast('⚠️ Trong danh sách đang chọn có tập đã render MP4 — hãy bỏ tick tập đã có MP4 trước.');
    return;
  }
  deleteDraftIds(ids, `Chuyển ${ids.length} kịch bản nháp đã chọn vào lưu trữ dự phòng?`);
}

function submitCloneTwin() {
  const specPath = (document.getElementById('clone-vn-spec-path').value || '').trim();
  const title = (document.getElementById('clone-en-title').value || '').trim();
  if (!specPath) {
    showToast('⚠️ Nhập đường dẫn file short_spec.json bản Việt trước!');
    return;
  }
  fetch(`${API_BASE}/api/clone-twin-spec`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ spec_path: specPath, translated_title: title }),
  })
    .then(r => r.json())
    .then(res => {
      if (res.status !== 'ok') throw new Error(res.message || 'Clone thất bại');
      v5State.highlightSpecId = res.spec_id || '';
      v5State.specStatusFilter = 'READY';
      refreshSpecQueue();
      document.getElementById('clone-result-box').innerHTML = `
        <div class="section-title" style="color:var(--primary);">✓ Đã nhân bản sang kênh EN: ${escHtml(res.target_channel_id)}</div>
        <div class="section-sub" style="margin:6px 0;">File: <code>${escHtml(res.spec_path)}</code></div>
        <div class="code-box">${escHtml(res.command)}</div>
      `;
      showToast(`✓ Đã clone sang ${res.target_channel_id}`);
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function renderReviewTheater() {
  const grid = document.getElementById('review-grid');
  if (!grid) return;
  const reviewPane = document.getElementById('tab-review');
  if (reviewPane && !reviewPane.classList.contains('active') && v5State.activeTab !== 'tab-review') {
    return;
  }
  const items = Object.values((v5State.data && v5State.data.review_queue && v5State.data.review_queue.items) || {});
  const filter = v5State.reviewFilter;
  const filtered = items.filter(it => filter === 'ALL' || String(it.status || 'PENDING_REVIEW').toUpperCase() === filter);

  if (!filtered.length) {
    grid.innerHTML = `<div class="card">Không có video nào ở trạng thái <strong>${escHtml(filter)}</strong>.</div>`;
    return;
  }

  grid.innerHTML = filtered.map(it => {
    const jid = it.job_id || '';
    const vRel = it.video_relpath || `${jid}/${jid}.mp4`;
    const mediaUrl = `${API_BASE}/media/${encodeURI(vRel)}?t=${it.media_mtime || 0}`;
    const title = it.title || it.youtube_title || jid;
    return `
      <div class="card">
        <div class="section-head">
          <div>
            <span class="valve-badge valve-${it.status === 'APPROVED' ? 'ACTIVE' : (it.status === 'REJECTED' ? 'NEEDS_AUTH' : 'CANARY')}">${escHtml(it.status || 'PENDING_REVIEW')}</span>
            <span class="pill-tag">${escHtml(it.channel_id || '')}</span>
          </div>
          <code style="font-size:11px;color:var(--dim);">${escHtml(jid)}</code>
        </div>
        <video class="review-video" controls preload="none" src="${escHtml(mediaUrl)}"></video>
        <div style="font-weight:700;color:#fff;margin-bottom:4px;">${escHtml(title)}</div>
        <div class="section-sub" style="margin-bottom:8px;">Độ dài tiêu đề: ${title.length}/55 ký tự</div>
        <input class="v5-input" id="note-${escHtml(jid)}" placeholder="Ghi chú duyệt hoặc chỉnh sửa..." value="${escHtml(it.review_notes || '')}" style="margin-bottom:10px;"/>
        <div style="display:flex;gap:8px;flex-wrap:wrap;">
          <button class="btn btn-sm btn-emerald" onclick="submitReviewDecision('${escHtml(jid)}','APPROVED')">✅ Duyệt Đăng</button>
          <button class="btn btn-sm btn-rose" onclick="submitReviewDecision('${escHtml(jid)}','REJECTED')">❌ Yêu Cầu Sửa</button>
        </div>
      </div>
    `;
  }).join('');
}

function submitReviewDecision(jobId, status) {
  const noteEl = document.getElementById(`note-${jobId}`);
  const notes = noteEl ? noteEl.value : '';
  fetch(`${API_BASE}/api/review-decision`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ job_id: jobId, status, review_notes: notes }),
  })
    .then(r => r.json())
    .then(res => {
      if (res.status !== 'ok') throw new Error(res.message || 'Lỗi lưu trạng thái');
      if (v5State.data) v5State.data.review_queue = res.review_queue;
      renderPulseBar();
      renderReviewTheater();
      showToast(`✓ ${jobId} -> ${status}`);
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function renderChannelsMatrix() {
  const tbody = document.getElementById('v5-channels-tbody');
  if (!tbody) return;
  const channels = buildUnifiedChannels(v5State.data || {});
  const q = (document.getElementById('ch-search')?.value || '').trim().toLowerCase();
  const stF = document.getElementById('ch-state-filter')?.value || 'ALL';
  const wvF = document.getElementById('ch-wave-filter')?.value || 'ALL';
  const arF = document.getElementById('ch-arch-filter')?.value || 'ALL';
  const lgF = document.getElementById('ch-lang-filter')?.value || 'ALL';

  const filtered = channels.filter(c => {
    if (stF === 'OPEN' && c.state !== 'ACTIVE' && c.state !== 'CANARY') return false;
    if (stF !== 'ALL' && stF !== 'OPEN' && c.state !== stF) return false;
    if (wvF !== 'ALL' && c.rollout_wave !== wvF) return false;
    if (arF !== 'ALL' && c.archetype_id !== arF) return false;
    if (lgF !== 'ALL' && c.language !== lgF) return false;
    if (q && !(`${c.channel_id} ${c.channel_name} ${c.handle}`.toLowerCase().includes(q))) return false;
    return true;
  });

  filtered.sort((a, b) => Number(b.channel_views || 0) - Number(a.channel_views || 0));

  tbody.innerHTML = filtered.map(c => `
    <tr>
      <td>
        <div style="font-weight:700;color:#fff;">${escHtml(c.channel_name)}</div>
        <div style="font-size:11.5px;color:var(--muted);">${escHtml(c.channel_id)} · ${escHtml(c.handle || '')}</div>
      </td>
      <td><span class="pill-tag">${escHtml(WAVE_LABELS[c.rollout_wave] || c.rollout_wave)}</span></td>
      <td>
        <div style="font-size:12px;">${escHtml(ARCHETYPE_LABELS[c.archetype_id] || c.archetype_id || '—')}</div>
        <div style="font-size:11px;color:var(--dim);">Song sinh: ${escHtml(c.twin_channel_id || '—')}</div>
      </td>
      <td><strong>${fmtNum(c.channel_views)}</strong><div style="font-size:11px;color:var(--dim);">${fmtNum(c.subscriber_count)} subs · ${(c.videos || []).length} vids</div></td>
      <td>
        <select class="v5-select" style="width:136px;padding:5px 8px;" onchange="updateChannelValve('${escHtml(c.channel_id)}', this.value)">
          ${['ACTIVE', 'CANARY', 'STANDBY', 'NEEDS_AUTH'].map(s => `<option value="${s}" ${c.state === s ? 'selected' : ''}>${s}</option>`).join('')}
        </select>
      </td>
      <td>
        <div style="display:flex;gap:6px;flex-wrap:wrap;">
          <button class="btn btn-sm btn-emerald" onclick="openOneClickSeriesModal('${escHtml(c.channel_id)}', true)">🚀 Series</button>
          <button class="btn btn-sm btn-primary" onclick="openStudioForChannel('${escHtml(c.channel_id)}')">Short V4</button>
          <button class="btn btn-sm" onclick="openYoutubeStudio('${escHtml(c.channel_id)}')">Studio</button>
        </div>
      </td>
    </tr>
  `).join('');
}

function renderVideoCatalog() {
  const tbody = document.getElementById('v5-catalog-tbody');
  if (!tbody) return;
  const videos = [...((v5State.data && v5State.data.all_videos) || [])];
  const q = (document.getElementById('cat-search')?.value || '').trim().toLowerCase();
  const fmtF = document.getElementById('cat-format-filter')?.value || 'ALL';
  const sortF = document.getElementById('cat-sort-filter')?.value || 'views';

  const filtered = videos.filter(v => {
    const isShort = Boolean(v.is_short || v.format === 'short_9x16');
    if (fmtF === 'short' && !isShort) return false;
    if (fmtF === 'long' && isShort) return false;
    if (q && !(`${v.title} ${v.channel_name} ${v.channel_id} ${v.video_id}`.toLowerCase().includes(q))) return false;
    return true;
  });

  if (sortF === 'views') {
    filtered.sort((a, b) => Number(b.view_count || 0) - Number(a.view_count || 0));
  } else {
    filtered.sort((a, b) => String(b.published_at || '').localeCompare(String(a.published_at || '')));
  }

  tbody.innerHTML = filtered.slice(0, 120).map(v => {
    const isShort = Boolean(v.is_short || v.format === 'short_9x16');
    const url = v.video_url || (v.video_id ? `https://youtu.be/${v.video_id}` : '#');
    return `
      <tr>
        <td>
          <div style="font-weight:600;color:#fff;">${escHtml(v.title || v.video_id)}</div>
          <div style="font-size:11px;color:var(--dim);">${escHtml(v.video_id || '')}</div>
        </td>
        <td><span class="pill-tag">${isShort ? 'Short 9:16' : 'Long 16:9'}</span></td>
        <td>${escHtml(v.channel_name || v.channel_id)}</td>
        <td><strong style="color:var(--primary);">${fmtNum(v.view_count)}</strong></td>
        <td>${fmtNum(v.like_count)}</td>
        <td><a href="${escHtml(url)}" target="_blank" rel="noopener">Xem trên YouTube ↗</a></td>
      </tr>
    `;
  }).join('');
}

function updateChannelValve(channelId, stateVal) {
  fetch(`${API_BASE}/api/channel-lifecycle`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ channel_id: channelId, state: stateVal }),
  })
    .then(r => r.json())
    .then(res => {
      if (res.status !== 'ok') throw new Error(res.message || 'Cập nhật thất bại');
      if (v5State.data) v5State.data.fleet_lifecycle = res.fleet_lifecycle;
      renderAll();
      showToast(`✓ ${channelId} -> ${stateVal}`);
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function updateWaveValve(waveId, stateVal) {
  fetch(`${API_BASE}/api/channel-lifecycle`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ wave_id: waveId, state: stateVal }),
  })
    .then(r => r.json())
    .then(res => {
      if (res.status !== 'ok') throw new Error(res.message || 'Cập nhật sóng thất bại');
      if (v5State.data) v5State.data.fleet_lifecycle = res.fleet_lifecycle;
      renderAll();
      showToast(`✓ ${waveId} -> ${stateVal}`);
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function openYoutubeStudio(channelId) {
  fetch(`${API_BASE}/api/open-studio`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ channel_id: channelId }),
  })
    .then(r => r.json())
    .then(res => showToast(res.message || (res.status === 'ok' ? 'Đã mở Chrome Studio!' : 'Lỗi mở Studio')))
    .catch(err => showToast(`❌ ${err.message}`));
}

function refreshLiveMetrics(forceFull = false) {
  showToast('⏳ Đang cập nhật số liệu YouTube...');
  fetch(`${API_BASE}/api/refresh`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ force_full: forceFull }),
  })
    .then(r => r.json())
    .then(data => {
      v5State.data = data;
      window.__VP_STUDIO_DATA__ = data;
      renderAll();
      showToast('✓ Đã làm mới số liệu thành công!');
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function syncYoutubeMap() {
  showToast('⏳ Đang đồng bộ video mới...');
  fetch(`${API_BASE}/api/sync-map`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  })
    .then(r => r.json())
    .then(res => {
      if (res.metrics) {
        v5State.data = res.metrics;
        window.__VP_STUDIO_DATA__ = res.metrics;
      }
      renderAll();
      showToast(`✓ Đã đồng bộ (${res.synced_count || 0} video mới)!`);
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function freeSystemRam() {
  showToast('🧹 Đang dọn Chrome mồ côi & thu hồi RAM...');
  fetch(`${API_BASE}/api/free-ram`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{}',
  })
    .then(r => r.json())
    .then(res => {
      if (res.status !== 'ok') throw new Error(res.message || 'Không dọn được RAM');
      fetchSystemHealth();
      const availGb = (Number(res.after_available_mb || 0) / 1024).toFixed(1);
      showToast(`🧹 Đã dọn ${res.reaped_chrome_orphans || 0} Chrome thừa · RAM trống: ${availGb} GB (Studio chỉ dùng ${res.studio_rss_mb || 0} MB)!`, 5000);
    })
    .catch(err => showToast(`❌ ${err.message}`));
}

function fetchSystemHealth() {
  fetch(`${API_BASE}/api/system-health`)
    .then(r => (r.ok ? r.json() : null))
    .then(h => {
      if (h) {
        v5State.health = h;
        renderPulseBar();
      }
    })
    .catch(() => {});
}

function exportFilteredVideosCsv() {
  const videos = (v5State.data && v5State.data.all_videos) || [];
  const headers = ['video_id', 'title', 'format', 'channel_id', 'view_count', 'like_count', 'video_url'];
  const csv = [
    headers.join(','),
    ...videos.map(v => headers.map(k => `"${String(v[k] ?? '').replace(/"/g, '""')}"`).join(',')),
  ].join('\r\n');
  const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'video_pilot_38_catalog.csv';
  a.click();
}

function renderAll() {
  renderPulseBar();
  renderFocusMode();
  populateShortStudioSelectors();
  renderSpecQueue();
  renderReviewTheater();
  renderChannelsMatrix();
  renderVideoCatalog();
  if (typeof renderReferencesTab === 'function') renderReferencesTab();
}

function renderDashboard(data) {
  v5State.data = data || {};
  window.__VP_STUDIO_DATA__ = v5State.data;
  if (data && data.studio_specs && Array.isArray(data.studio_specs.specs)) {
    v5State.specs = data.studio_specs.specs;
    v5State.seriesGroups = data.studio_specs.series_groups || [];
    v5State.specCounts = data.studio_specs.counts || v5State.specCounts;
    if (!v5State.specFilterInitialized) {
      v5State.specStatusFilter = (v5State.specCounts.ready > 0 || v5State.specCounts.running > 0) ? 'READY' : 'ALL';
      v5State.specFilterInitialized = true;
    }
  }
  if (data && data.production_runner) {
    v5State.runner = data.production_runner;
    if (v5State.runner.state === 'RUNNING') startRunnerPolling();
  }
  renderAll();
  if (typeof window.ingestV7EmbeddedSnapshot === 'function') {
    window.ingestV7EmbeddedSnapshot(data);
  }
}

document.addEventListener('DOMContentLoaded', () => {
  if (window.__INITIAL_DASHBOARD_DATA__) {
    renderDashboard(window.__INITIAL_DASHBOARD_DATA__);
  } else {
    renderAll();
  }
  fetchSystemHealth();
  refreshSpecQueue();
  fetch(`${API_BASE}/api/metrics`)
    .then(r => (r.ok ? r.json() : null))
    .then(d => { if (d) renderDashboard(d); })
    .catch(() => {});
});
