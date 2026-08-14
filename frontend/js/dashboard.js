// ══════════════════════════════════════════════════════════════
//  SMARRTIF CV Analyzer — Dashboard JS (Dark Mode Edition)
//  Features: Analysis, Compare, AI Resume Builder, Job Search,
//            Candidate Search, Auto-save, MongoDB + Pinecone
// ══════════════════════════════════════════════════════════════

const API_URL = (() => {
  const host = window.location.hostname;
  if (host === 'localhost' || host === '127.0.0.1') return 'http://127.0.0.1:5000/api';
  return '/api'; // production: served behind the same origin / reverse proxy as the API
})();

// ── Identity ──────────────────────────────────────────────────
if (!localStorage.getItem('smarrtif_user_id')) {
  window.location.replace('index.html');
}

function handleSignOut() {
  localStorage.removeItem('smarrtif_user_id');
  localStorage.removeItem('smarrtif_user_name');
  localStorage.removeItem('smarrtif_user_email');
  localStorage.removeItem('smarrtif_user_role');
  window.location.href = 'index.html';
}

async function apiFetch(url, options = {}) {
  return fetch(url, options);
}

// ── HTML escaping (XSS defense) ──────────────────────────────
// Every piece of text that ultimately comes from a resume upload, an LLM
// response, or free-text user input MUST go through esc() before being
// concatenated into an innerHTML template string below.
function esc(value) {
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// Only allow http(s) URLs through into href attributes — blocks javascript:
// and data: URIs that could otherwise execute on click.
function safeUrl(url) {
  if (!url) return '#';
  try {
    const parsed = new URL(String(url), window.location.href);
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') return parsed.href;
  } catch (e) { /* fall through */ }
  return '#';
}

// ── Global State ──────────────────────────────────────────────
const STATE = {
  verdicts: { resume: null, github: null, linkedin: null, tableau: null, powerbi: null },
  lastAnalyzedProfile: null,   // extracted_profile from last resume analysis
  userId: localStorage.getItem('smarrtif_user_id') || '',
  selectedTemplate: 'pristine',
};

// ── Init ──────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  const nameEl = document.getElementById('user-display-name');
  if (nameEl) nameEl.textContent = localStorage.getItem('smarrtif_user_name') || 'SMARRTIF Candidate';
  const emailEl = document.getElementById('user-display-email');
  if (emailEl) emailEl.textContent = localStorage.getItem('smarrtif_user_email') || '';
  const avatarEl = document.getElementById('user-avatar-letter');
  if (avatarEl) {
    const n = localStorage.getItem('smarrtif_user_name') || 'S';
    avatarEl.textContent = n.charAt(0).toUpperCase();
  }

  renderOverview();
  loadCourses();
  renderTemplatePicker();
});

// ══════════════════════════════════════════════════════════════
//  NAVIGATION
// ══════════════════════════════════════════════════════════════
function navigate(targetId) {
  document.querySelectorAll('.nav-link').forEach(l => l.classList.remove('active'));
  const target = document.querySelector(`[data-target="${targetId}"]`);
  if (target) target.classList.add('active');

  document.querySelectorAll('.content-section').forEach(s => s.classList.remove('active'));
  const section = document.getElementById(`section-${targetId}`);
  if (section) section.classList.add('active');

  // If navigating to resume-builder, check if we have a profile
  if (targetId === 'resume-builder') {
    updateBuilderStatus();
  }
  if (targetId === 'platform-jobs') {
    loadPlatformJobs();
  }
}

// ══════════════════════════════════════════════════════════════
//  LOADING & TOAST
// ══════════════════════════════════════════════════════════════
function showLoading(text = 'Analyzing...') {
  const el = document.getElementById('loading-text');
  if (el) el.innerText = text;
  document.getElementById('loading-overlay').classList.add('active');
}
function hideLoading() {
  document.getElementById('loading-overlay').classList.remove('active');
}

function showToast(msg, type = 'success') {
  const container = document.getElementById('toast-container');
  if (!container) return;
  const toast = document.createElement('div');
  toast.className = `toast ${type}`;
  toast.textContent = msg;
  container.appendChild(toast);
  setTimeout(() => toast.remove(), 3500);
}

// ══════════════════════════════════════════════════════════════
//  HELPERS
// ══════════════════════════════════════════════════════════════
function verdictBadgeClass(verdict) {
  if (!verdict) return 'badge-neutral';
  const v = verdict.toLowerCase();
  if (v.includes('accepted') || v.includes('strong') || v.includes('enterprise') || v.includes('active')) return 'badge-success';
  if (v.includes('borderline') || v.includes('moderate') || v.includes('basic') || v.includes('developing')) return 'badge-warning';
  if (v.includes('rejected') || v.includes('improvement') || v.includes('needs')) return 'badge-danger';
  return 'badge-neutral';
}

function atsBarColor(score) {
  if (score >= 75) return 'var(--success)';
  if (score >= 50) return 'var(--warning)';
  return 'var(--danger)';
}

function externalLink(url, label) {
  if (!url) return '';
  const safe = safeUrl(url);
  const display = label || String(url).replace(/https?:\/\/(www\.)?/, '').split('/')[0];
  return `<a href="${esc(safe)}" target="_blank" rel="noopener noreferrer" class="link-item">
    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"/><polyline points="15 3 21 3 21 9"/><line x1="10" y1="14" x2="21" y2="3"/></svg>
    ${esc(display)}
  </a>`;
}

function setMetric(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = val;
}

function capitalize(str) {
  return str.charAt(0).toUpperCase() + str.slice(1);
}

async function safeResponseJSON(res) {
  const contentType = res.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    return await res.json();
  }
  const text = await res.text();
  if (res.status === 404) {
    throw new Error(`Endpoint not found (404). Please ensure the backend is running and reachable at ${API_URL}`);
  }
  throw new Error(`Server returned HTML error (HTTP ${res.status}). Check server logs for details.`);
}

function platformLabel(p) {
  return { resume: 'Resume', github: 'GitHub', linkedin: 'LinkedIn', tableau: 'Tableau', powerbi: 'Power BI' }[p] || p;
}

function platformSVG(p) {
  const svgs = {
    resume:   `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>`,
    github:   `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 19c-5 1.5-5-2.5-7-3m14 6v-3.87a3.37 3.37 0 0 0-.94-2.61c3.14-.35 6.44-1.54 6.44-7A5.44 5.44 0 0 0 20 4.77 5.07 5.07 0 0 0 19.91 1S18.73.65 16 2.48a13.38 13.38 0 0 0-7 0C6.27.65 5.09 1 5.09 1A5.07 5.07 0 0 0 5 4.77a5.44 5.44 0 0 0-1.5 3.78c0 5.42 3.3 6.61 6.44 7A3.37 3.37 0 0 0 9 18.13V22"/></svg>`,
    linkedin: `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M16 8a6 6 0 0 1 6 6v7h-4v-7a2 2 0 0 0-2-2 2 2 0 0 0-2 2v7h-4v-7a6 6 0 0 1 6-6z"/><rect x="2" y="9" width="4" height="12"/><circle cx="4" cy="4" r="2"/></svg>`,
    tableau:  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><line x1="18" y1="20" x2="18" y2="10"/><line x1="12" y1="20" x2="12" y2="4"/><line x1="6" y1="20" x2="6" y2="14"/></svg>`,
    powerbi:  `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="3" width="6" height="18"/><rect x="9" y="8" width="6" height="13"/><rect x="16" y="12" width="6" height="9"/></svg>`,
  };
  return `<div style="margin-bottom:.375rem">${svgs[p] || ''}</div>`;
}

// ══════════════════════════════════════════════════════════════
//  PLATFORM ANALYSIS
// ══════════════════════════════════════════════════════════════
async function analyzePlatform(event, platform) {
  event.preventDefault();

  let url = platform === 'resume' ? `${API_URL}/analyze` : `${API_URL}/analyze/${platform}`;
  let fetchOptions = { method: 'POST' };

  if (platform === 'resume' || platform === 'linkedin') {
    const fileInput = document.getElementById(`${platform}-file`);
    if (!fileInput || !fileInput.files[0]) { showToast('Please select a file.', 'warning'); return; }
    const formData = new FormData();
    formData.append(platform, fileInput.files[0]);
    formData.append('user_id', STATE.userId);
    fetchOptions.body = formData;
  } else {
    let payload = {};
    if (platform === 'github')  payload.username  = document.getElementById('github-username').value.trim();
    if (platform === 'tableau') payload.username  = document.getElementById('tableau-username').value.trim();
    if (platform === 'powerbi') payload.workspace = document.getElementById('powerbi-workspace').value.trim();
    fetchOptions.headers = { 'Content-Type': 'application/json' };
    fetchOptions.body = JSON.stringify(payload);
  }

  showLoading(`Analyzing ${platformLabel(platform)}...`);
  const resultDiv = document.getElementById(`result-${platform}`);
  if (resultDiv) resultDiv.innerHTML = '';

  try {
    const response = await apiFetch(url, fetchOptions);
    const data = await safeResponseJSON(response);
    if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);

    STATE.verdicts[platform] = data;

    // Store extracted_profile for resume builder
    if (platform === 'resume' && data.extracted_profile) {
      STATE.lastAnalyzedProfile = data.extracted_profile;
      updateBuilderStatus();
      renderProfileSection(data);
    }

    // Badge in nav
    const badge = document.getElementById(`nav-badge-${platform}`);
    if (badge) { badge.style.display = 'inline-flex'; badge.textContent = '✓'; }

    if (resultDiv) renderPlatformResult(platform, data, resultDiv);
    renderOverview();
    showToast(`${platformLabel(platform)} analysis complete!`, 'success');

  } catch (err) {
    if (resultDiv) resultDiv.innerHTML = `
      <div class="card" style="border-color:var(--danger)">
        <div class="card-body" style="color:var(--danger);display:flex;align-items:center;gap:.5rem">
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="width:18px;height:18px"><circle cx="12" cy="12" r="10"/><line x1="15" y1="9" x2="9" y2="15"/><line x1="9" y1="9" x2="15" y2="15"/></svg>
          <strong>Error:</strong> ${esc(err.message)}
        </div>
      </div>`;
    showToast(err.message, 'danger');
  } finally {
    hideLoading();
  }
}

// ══════════════════════════════════════════════════════════════
//  RENDER PLATFORM RESULT
// ══════════════════════════════════════════════════════════════
function renderPlatformResult(platform, data, container) {
  const vClass = verdictBadgeClass(data.verdict);
  const score = data.overall_score ?? '--';
  const profile = data.extracted_profile;

  let html = `
    <div class="card mb-6">
      <div class="card-header">
        <div>
          <div style="font-size:1.1rem;font-weight:700;color:var(--text)">${esc(platformLabel(platform))} Analysis Complete</div>
          <span class="badge ${vClass}" style="margin-top:.375rem">${esc(data.verdict || 'Evaluated')}</span>
        </div>
        <div style="text-align:right">
          <div style="font-size:2.25rem;font-weight:800;background:linear-gradient(135deg,var(--primary-light),var(--accent));-webkit-background-clip:text;-webkit-text-fill-color:transparent;background-clip:text">${esc(score)}</div>
          <div style="font-size:.75rem;color:var(--text-2)">/100</div>
        </div>
      </div>
      <div class="card-body">
        <p style="margin-bottom:1rem;color:var(--text-2)"><strong style="color:var(--text)">Verdict:</strong> ${esc(data.verdict_reason || 'N/A')}</p>`;

  // ATS (resume only)
  if (platform === 'resume' && data.ats_compatibility) {
    const ats = data.ats_compatibility;
    html += `
      <div style="margin-bottom:1.25rem;padding:1rem;background:var(--glass);border:1px solid var(--glass-border);border-radius:var(--radius-sm)">
        <div style="font-weight:600;font-size:.875rem;margin-bottom:.5rem;color:var(--text)">🤖 ATS Compatibility</div>
        <div class="ats-bar-container">
          <div class="ats-bar-label"><span>Score</span><strong>${esc(ats.score ?? '--')} / 100</strong></div>
          <div class="ats-bar-track"><div class="ats-bar-fill" style="width:${Number(ats.score) || 0}%;background:${atsBarColor(ats.score||0)}"></div></div>
        </div>
        ${ats.issues && ats.issues.length ? `<ul style="margin-top:.625rem;padding-left:1.25rem;font-size:.8125rem;color:var(--text-2)">${ats.issues.map(i => `<li>${esc(i)}</li>`).join('')}</ul>` : ''}
      </div>`;
  }

  // GitHub portfolio quality
  if (platform === 'github' && data.portfolio_quality) {
    const pq = data.portfolio_quality;
    html += `
      <div style="margin-bottom:1.25rem;padding:1rem;background:var(--glass);border:1px solid var(--glass-border);border-radius:var(--radius-sm)">
        <div style="font-weight:600;font-size:.875rem;margin-bottom:.75rem;color:var(--text)">📊 Portfolio Quality</div>
        <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:.75rem">
          ${renderMiniBar('Documentation', pq.documentation_score)}
          ${renderMiniBar('Code Diversity', pq.code_diversity_score)}
          ${renderMiniBar('Commit Consistency', pq.commit_consistency_score)}
        </div>
      </div>`;
  }

  // Priority Fixes
  if (data.top_3_priority_fixes && data.top_3_priority_fixes.length) {
    html += `<div style="margin-bottom:1.25rem"><div style="font-weight:600;font-size:.875rem;margin-bottom:.5rem;color:var(--text)">🚀 Top Priority Fixes</div>`;
    data.top_3_priority_fixes.forEach((fix, i) => {
      html += `<div class="priority-fix"><div class="priority-fix-num">${i+1}</div><p>${esc(fix)}</p></div>`;
    });
    html += `</div>`;
  }

  // Candidate Stage & Eligible Roles
  if (platform === 'resume') {
    if (data.candidate_stage) {
      const cs = data.candidate_stage;
      html += `<div style="margin-bottom:1.25rem;padding:.875rem 1rem;background:var(--primary-dim);border:1px solid rgba(99,102,241,.3);border-radius:var(--radius-sm);display:flex;align-items:center;gap:.75rem">
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="width:20px;height:20px;color:var(--primary-light);flex-shrink:0"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
        <div>
          <div style="font-weight:700;font-size:.875rem;color:var(--primary-light)">Candidate Stage: ${esc(cs.stage || 'Unknown')}</div>
          <div style="font-size:.8125rem;color:var(--text-2)">${esc(cs.reasoning || cs.signal || '')}</div>
        </div>
      </div>`;
    }
    if (data.eligible_roles && data.eligible_roles.length) {
      html += `<div style="margin-bottom:1.25rem"><div style="font-weight:600;font-size:.875rem;margin-bottom:.5rem;color:var(--text)">🎯 You're Eligible For</div><div style="display:flex;flex-wrap:wrap;gap:.375rem">`;
      data.eligible_roles.forEach(r => {
        const role = typeof r === 'string' ? r : (r.role || JSON.stringify(r));
        html += `<span class="badge badge-primary" style="font-size:.8rem">${esc(role)}</span>`;
      });
      html += `</div></div>`;
    }
  }

  // Strengths
  if (data.strengths && data.strengths.length) {
    html += `<div style="margin-bottom:1.25rem"><div style="font-weight:600;font-size:.875rem;margin-bottom:.5rem;color:var(--text)">✅ Strengths</div>`;
    data.strengths.forEach(s => {
      html += `<div class="feedback-item">
        <div class="feedback-icon success"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="20 6 9 17 4 12"/></svg></div>
        <div class="feedback-content">
          <h4>${esc(s.point || s)}</h4>
          ${s.why_it_matters ? `<p>${esc(s.why_it_matters)}</p>` : ''}
          ${s.rule_citation ? `<p style="font-size:.72rem;color:var(--text-3);margin-top:.125rem"><em>${esc(s.rule_citation)}</em></p>` : ''}
        </div>
      </div>`;
    });
    html += `</div>`;
  }

  // Flaws
  if (data.flaws && data.flaws.length) {
    html += `<div style="margin-bottom:1.25rem"><div style="font-weight:600;font-size:.875rem;margin-bottom:.5rem;color:var(--text)">⚠️ Areas for Improvement</div>`;
    data.flaws.forEach(f => {
      const cls = f.severity?.toLowerCase() === 'critical' ? 'danger' : 'warning';
      html += `<div class="feedback-item">
        <div class="feedback-icon ${cls}"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg></div>
        <div class="feedback-content">
          <h4 style="display:flex;align-items:center;gap:.375rem;flex-wrap:wrap">${esc(f.issue)} <span class="badge badge-${cls}">${esc(f.severity)}</span></h4>
          ${f.fix ? `<p><strong style="color:var(--text)">Fix:</strong> ${esc(f.fix)}</p>` : ''}
          ${f.rule_citation ? `<p style="font-size:.72rem;color:var(--text-3);margin-top:.125rem"><em>${esc(f.rule_citation)}</em></p>` : ''}
        </div>
      </div>`;
    });
    html += `</div>`;
  }

  // Section Feedback (resume)
  if (platform === 'resume' && data.section_feedback) {
    const sf = data.section_feedback;
    const keys = Object.keys(sf).filter(k => sf[k]);
    if (keys.length) {
      html += `<div style="margin-bottom:1.25rem">
        <div style="font-weight:600;font-size:.875rem;margin-bottom:.625rem;color:var(--text)">📋 Section-by-Section Feedback</div>
        <div class="section-tabs">`;
      keys.forEach((k, i) => {
        html += `<button class="section-tab ${i===0?'active':''}" onclick="switchSectionTab(this,'sf-tab-${esc(k)}')">${esc(capitalize(k))}</button>`;
      });
      html += `</div>`;
      keys.forEach((k, i) => {
        html += `<div id="sf-tab-${esc(k)}" class="section-tab-content ${i===0?'active':''}" style="padding:.75rem;background:var(--glass);border:1px solid var(--glass-border);border-radius:var(--radius-sm);font-size:.875rem;color:var(--text-2)">${esc(sf[k])}</div>`;
      });
      html += `</div>`;
    }
  }

  // Extracted Profile
  if (platform === 'resume' && profile) {
    html += renderExtractedProfile(profile);
  }

  // Action Buttons
  if (platform === 'resume' && profile) {
    html += `
      <div style="border-top:1px solid var(--glass-border);padding-top:1rem;display:flex;justify-content:flex-end;gap:.625rem;flex-wrap:wrap;margin-top:1rem">
        <button class="btn btn-ghost btn-sm" onclick="navigate('profile')">
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
          View Profile
        </button>
        <button class="btn btn-outline btn-sm" onclick="saveUserProfile(this)">
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/><polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/></svg>
          Save to DB
        </button>
        <button class="btn btn-primary btn-sm" onclick="navigate('resume-builder')">
          <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M9 21V9"/></svg>
          🎨 Build New Resume
        </button>
      </div>`;
  }

  html += `</div></div>`;
  container.innerHTML = html;
}

// ══════════════════════════════════════════════════════════════
//  EXTRACTED PROFILE RENDERER
// ══════════════════════════════════════════════════════════════
function renderExtractedProfile(profile) {
  let html = `
    <div style="margin-top:1.5rem;border-top:1px solid var(--glass-border);padding-top:1.25rem">
      <div style="font-size:1rem;font-weight:700;margin-bottom:1rem;display:flex;align-items:center;gap:.5rem;color:var(--text)">
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="width:18px;height:18px;color:var(--primary-light)"><path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>
        Extracted Profile${profile.candidate_name ? ` — ${esc(profile.candidate_name)}` : ''}
      </div>
      <div class="profile-grid">`;

  if (profile.education && profile.education.length) {
    html += `<div><div class="profile-section-title">🎓 Education</div>`;
    profile.education.forEach(e => {
      html += `<div class="edu-item"><div class="inst">${esc(e.institution||'Unknown')}</div><div class="degree">${esc(e.degree||'')}</div><div class="year">${esc(e.year||'')}</div></div>`;
    });
    html += `</div>`;
  }

  if (profile.skills_by_category && Object.keys(profile.skills_by_category).length) {
    html += `<div><div class="profile-section-title">💡 Skills</div>`;
    const tagCls = { 'Languages': 'lang', 'Frameworks & Tools': 'fw', 'Databases & Cloud': 'db' };
    Object.entries(profile.skills_by_category).forEach(([cat, skills]) => {
      if (!skills || !skills.length) return;
      html += `<div style="margin-bottom:.5rem"><div style="font-size:.72rem;font-weight:600;color:var(--text-3);margin-bottom:.25rem">${esc(cat)}</div><div>`;
      skills.forEach(s => { html += `<span class="skill-tag ${tagCls[cat]||''}">${esc(s)}</span>`; });
      html += `</div></div>`;
    });
    html += `</div>`;
  }

  if (profile.work_experience && profile.work_experience.length) {
    html += `<div><div class="profile-section-title">💼 Experience</div>`;
    profile.work_experience.forEach(w => {
      html += `<div class="exp-item">
        <div class="company">${esc(w.company||'Unknown')}</div>
        <div class="role">${esc(w.role||'')}</div>
        <div class="duration">${esc(w.duration||'')}</div>
        ${w.key_responsibilities ? `<div style="font-size:.8125rem;color:var(--text-2);margin-top:.25rem">${esc(w.key_responsibilities)}</div>` : ''}
      </div>`;
    });
    html += `</div>`;
  }

  if (profile.projects && profile.projects.length) {
    html += `<div><div class="profile-section-title">🛠 Projects</div>`;
    profile.projects.forEach(p => {
      html += `<div class="proj-item">
        <div class="title">${esc(p.title||'Untitled')}</div>
        ${p.based_on ? `<div style="font-size:.72rem;color:var(--primary-light);margin:.125rem 0">${esc(p.based_on)}</div>` : ''}
        ${p.description ? `<div style="font-size:.8125rem;color:var(--text-2)">${esc(p.description)}</div>` : ''}
      </div>`;
    });
    html += `</div>`;
  }

  if (profile.achievements && profile.achievements.length) {
    html += `<div><div class="profile-section-title">🏆 Achievements</div><ul style="padding-left:1.25rem;font-size:.8125rem;color:var(--text-2)">`;
    profile.achievements.forEach(a => { html += `<li style="margin-bottom:.25rem">${esc(a)}</li>`; });
    html += `</ul></div>`;
  }

  if (profile.extracted_links) {
    const links = profile.extracted_links;
    const allLinks = [
      ...(links.linkedin||[]).map(u => ({u, label:'LinkedIn'})),
      ...(links.github||[]).map(u => ({u, label:'GitHub'})),
      ...(links.portfolio_and_others||[]).map(u => ({u, label:null})),
    ].filter(x => x.u);
    if (allLinks.length) {
      html += `<div><div class="profile-section-title">🔗 Links</div><div>`;
      allLinks.forEach(({u, label}) => { html += externalLink(u, label); });
      html += `</div></div>`;
    }
  }

  html += `</div></div>`;
  return html;
}

// ══════════════════════════════════════════════════════════════
//  PROFILE SECTION
// ══════════════════════════════════════════════════════════════
function renderProfileSection(data) {
  const profile = data.extracted_profile;
  if (!profile) return;
  const container = document.getElementById('profile-content');
  let html = `
    <div class="card mb-6">
      <div class="card-header">
        <div>
          <div style="font-size:1.125rem;font-weight:700;color:var(--text)">${esc(profile.candidate_name || 'Your Profile')}</div>
          ${data.candidate_stage ? `<span class="badge badge-primary" style="margin-top:.25rem">${esc(data.candidate_stage.stage||'')}</span>` : ''}
        </div>
        <button class="btn btn-outline btn-sm" onclick="saveUserProfile(this)">💾 Save to DB</button>
      </div>
      <div class="card-body">${renderExtractedProfile(profile)}</div>
    </div>`;

  if (data.eligible_roles && data.eligible_roles.length) {
    html += `<div class="card mb-6">
      <div class="card-header"><span class="font-semibold">🎯 Eligible Roles</span></div>
      <div class="card-body" style="display:flex;flex-wrap:wrap;gap:.375rem">`;
    data.eligible_roles.forEach(r => {
      const role = typeof r === 'string' ? r : (r.role || JSON.stringify(r));
      html += `<span class="badge badge-primary" style="font-size:.875rem;padding:.375rem .75rem">${esc(role)}</span>`;
    });
    html += `</div></div>`;
  }

  if (profile.candidate_name) {
    const el = document.getElementById('user-display-name');
    if (el) el.textContent = profile.candidate_name.split(' ')[0];
    const av = document.getElementById('user-avatar-letter');
    if (av) av.textContent = profile.candidate_name[0].toUpperCase();
  }
  container.innerHTML = html;
}

// ══════════════════════════════════════════════════════════════
//  SAVE PROFILE
// ══════════════════════════════════════════════════════════════
async function saveUserProfile(btn) {
  if (!STATE.verdicts.resume || !STATE.verdicts.resume.extracted_profile) {
    showToast('Analyze a resume first!', 'warning'); return;
  }
  const profile = STATE.verdicts.resume.extracted_profile;
  const orig = btn.innerHTML; btn.innerHTML = 'Saving...'; btn.disabled = true;
  try {
    const res = await apiFetch(`${API_URL}/user/profile`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ user_id: STATE.userId, extracted_profile: profile }),
    });
    const data = await safeResponseJSON(res);
    if (res.ok) {
      btn.innerHTML = '✓ Saved!';
      btn.style.background = 'var(--success)';
      showToast('Profile saved to MongoDB & Pinecone! 🎉', 'success');
    } else { throw new Error(data.error || 'Save failed'); }
  } catch (err) {
    showToast(err.message, 'danger'); btn.innerHTML = orig; btn.disabled = false;
  }
}

// ══════════════════════════════════════════════════════════════
//  OVERVIEW
// ══════════════════════════════════════════════════════════════
function renderOverview() {
  const platforms = [
    { id:'resume',   name:'Resume'   },
    { id:'github',   name:'GitHub'   },
    { id:'linkedin', name:'LinkedIn' },
    { id:'tableau',  name:'Tableau'  },
    { id:'powerbi',  name:'Power BI' },
  ];

  let connected=0, strengths=0, critical=0, allS=[], allF=[];

  const tilesHtml = platforms.map(p => {
    const data = STATE.verdicts[p.id];
    const isConn = !!data;
    if (isConn) {
      connected++;
      (data.strengths||[]).forEach(s => { strengths++; allS.push({...s, platform:p.name}); });
      (data.flaws||[]).forEach(f => { allF.push({...f, platform:p.name}); if (f.severity?.toLowerCase()==='critical') critical++; });
    }
    return `<div class="platform-tile ${isConn?'connected':''}" onclick="navigate('${p.id}')">
      ${platformSVG(p.id)}
      <div class="platform-tile-name">${esc(p.name)}</div>
      <div class="platform-tile-status">${isConn?'Analyzed':'Not linked'}</div>
      ${isConn ? `<div class="platform-tile-score">${esc(data.overall_score??'--')}</div>` : ''}
    </div>`;
  }).join('');

  const tilesEl = document.getElementById('platform-tiles');
  if (tilesEl) tilesEl.innerHTML = tilesHtml;

  setMetric('metric-connected', `${connected} / 5`);
  setMetric('metric-critical', critical);
  setMetric('metric-strengths', strengths);
  setMetric('metric-rules', allS.length + allF.length);

  const sEl = document.getElementById('overview-strengths');
  if (sEl) {
    sEl.innerHTML = allS.length ? allS.slice(0,5).map(s => `
      <div class="feedback-item">
        <div class="feedback-icon success"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><polyline points="20 6 9 17 4 12"/></svg></div>
        <div class="feedback-content"><h4>${esc(s.point||s)}</h4><span class="badge badge-neutral" style="font-size:.7rem">${esc(s.platform)}</span></div>
      </div>`).join('') :
      `<div class="empty-state"><p>Complete an analysis to see your strengths.</p></div>`;
  }

  const fEl = document.getElementById('overview-flaws');
  if (fEl) {
    const critF = allF.filter(f => f.severity?.toLowerCase()==='critical');
    const show = (critF.length ? critF : allF).slice(0,5);
    fEl.innerHTML = show.length ? show.map(f => `
      <div class="feedback-item">
        <div class="feedback-icon danger"><svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg></div>
        <div class="feedback-content">
          <h4>${esc(f.issue)}</h4>
          <div style="display:flex;gap:.375rem;margin-top:.125rem">
            <span class="badge badge-danger" style="font-size:.7rem">${esc(f.severity)}</span>
            <span class="badge badge-neutral" style="font-size:.7rem">${esc(f.platform)}</span>
          </div>
        </div>
      </div>`).join('') :
      `<div class="empty-state"><p>Complete an analysis to see areas for improvement.</p></div>`;
  }
}

// ══════════════════════════════════════════════════════════════
//  COMPOSITE SCORE
// ══════════════════════════════════════════════════════════════
async function refreshCompositeScore() {
  const payload = {
    resume_verdict: STATE.verdicts.resume,
    github_verdict: STATE.verdicts.github,
    linkedin_verdict: STATE.verdicts.linkedin,
    tableau_verdict: STATE.verdicts.tableau,
    powerbi_verdict: STATE.verdicts.powerbi,
  };
  showLoading('Calculating Composite Score...');
  try {
    const res = await apiFetch(`${API_URL}/analyze/composite`, {
      method: 'POST', headers: {'Content-Type':'application/json'},
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error('Failed to fetch composite score');
    const data = await safeResponseJSON(res);
    const score = data.composite_score;
    document.getElementById('composite-score-val').textContent = score ?? '--';
    const ring = document.getElementById('composite-ring-fill');
    if (ring && score) {
      const circ = 213.6;
      ring.style.strokeDashoffset = circ - (circ * score / 100);
      ring.style.stroke = score>=75 ? 'var(--success)' : score>=50 ? 'var(--warning)' : 'var(--danger)';
    }
    const badgeClass = score>=80 ? 'badge-success' : score>=60 ? 'badge-warning' : 'badge-danger';
    const badgeText  = score>=80 ? 'Strong Candidate' : score>=60 ? 'Borderline' : 'Needs Improvement';

    let salaryHtml = `<span class="badge ${badgeClass}">${esc(badgeText)}</span>`;
    if (data.salary_estimate) {
      const sal = data.salary_estimate;
      salaryHtml += `
        <div style="margin-top:.75rem;padding:.75rem;background:var(--glass);border:1px solid var(--glass-border);border-radius:var(--radius-sm)">
          <div style="font-size:.72rem;font-weight:700;color:var(--accent);text-transform:uppercase;letter-spacing:.05em">💰 Estimated Compensation Range</div>
          <div style="display:flex;gap:1.5rem;margin-top:.25rem;align-items:center;flex-wrap:wrap">
            <div><span style="font-size:1.1rem;font-weight:800;color:var(--success)">${esc(sal.inr_range_lpa)}</span> <span style="font-size:.75rem;color:var(--text-2)">(India)</span></div>
            <div><span style="font-size:1.1rem;font-weight:800;color:var(--primary-light)">${esc(sal.usd_range_annual)}</span> <span style="font-size:.75rem;color:var(--text-2)">(Global)</span></div>
            <div style="font-size:.75rem;color:var(--text-2)">Confidence: <strong>${esc(sal.market_confidence)}</strong></div>
          </div>
          ${sal.high_demand_skills_detected && sal.high_demand_skills_detected.length ? `<div style="margin-top:.375rem;font-size:.72rem;color:var(--text-2)">High Demand Drivers: ${esc(sal.high_demand_skills_detected.join(', '))}</div>` : ''}
          ${sal.methodology ? `<div style="margin-top:.375rem;font-size:.68rem;color:var(--text-3);font-style:italic">${esc(sal.methodology)}</div>` : ''}
        </div>`;
    }

    document.getElementById('composite-badge-container').innerHTML = salaryHtml;
    showToast(`Composite score: ${score}`, 'success');
  } catch (err) { showToast(err.message, 'danger'); }
  finally { hideLoading(); }
}

// ══════════════════════════════════════════════════════════════
//  JOBS
// ══════════════════════════════════════════════════════════════
async function loadJobs() {
  if (!STATE.verdicts.resume) { showToast('Analyze a resume first!', 'warning'); return; }
  showLoading('Finding Job Matches...');
  const container = document.getElementById('jobs-container');
  if (STATE.verdicts.resume.open_opportunities && STATE.verdicts.resume.open_opportunities.length) {
    renderJobs(STATE.verdicts.resume.open_opportunities, container); hideLoading(); return;
  }
  const rawText = STATE.verdicts.resume._meta?.raw_text || '';
  try {
    const res = await apiFetch(`${API_URL}/recommendations`, {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({ candidate_text: rawText }),
    });
    if (!res.ok) throw new Error('Recommendations failed');
    const data = await safeResponseJSON(res);
    renderJobs(data.open_opportunities || [], container);
  } catch (err) {
    container.innerHTML = `<div class="card"><div class="card-body" style="color:var(--danger)">Error: ${esc(err.message)}</div></div>`;
  } finally { hideLoading(); }
}

function renderJobs(jobs, container) {
  if (!jobs.length) {
    container.innerHTML = `<div class="card"><div class="card-body empty-state"><p>No specific opportunities found. Try connecting more platforms.</p></div></div>`;
    return;
  }
  container.innerHTML = jobs.map(j => `
    <div class="job-card">
      <div>
        <div class="job-title">${esc(j.title||j.role||'Role')}</div>
        <div class="job-meta">${esc(j.company||'Company')} ${j.location?'· '+esc(j.location):''}</div>
        ${j.skills_required&&j.skills_required.length ? `<div style="margin-top:.5rem;display:flex;flex-wrap:wrap;gap:.25rem">${j.skills_required.map(s=>`<span class="badge badge-neutral">${esc(s)}</span>`).join('')}</div>` : ''}
      </div>
      <div style="text-align:right;flex-shrink:0">
        <div class="job-match">${esc(j.match_percent||j.match||'--')}%</div>
        <div style="font-size:.75rem;color:var(--text-2)">match</div>
      </div>
    </div>`).join('');
}

// ══════════════════════════════════════════════════════════════
//  PLATFORM JOBS (recruiter-posted, internal to SMARRTIF)
// ══════════════════════════════════════════════════════════════
async function loadPlatformJobs() {
  const container = document.getElementById('platform-jobs-container');
  if (!container) return;
  try {
    const res = await apiFetch(`${API_URL}/jobs`);
    const data = await safeResponseJSON(res);
    if (!res.ok) throw new Error(data.error || 'Failed to load jobs.');
    renderPlatformJobs(data.jobs || [], container);
  } catch (err) {
    container.innerHTML = `<div class="card"><div class="card-body" style="color:var(--danger)">Error: ${esc(err.message)}</div></div>`;
  }
}

function renderPlatformJobs(jobs, container) {
  if (!jobs.length) {
    container.innerHTML = `<div class="card"><div class="card-body empty-state"><p>No recruiter postings yet — check back soon, or try the Tavily Job Search tab for live web results.</p></div></div>`;
    return;
  }

  // Cheap client-side match % against the candidate's own analyzed skills, if available.
  const mySkills = new Set();
  if (STATE.lastAnalyzedProfile?.skills_by_category) {
    Object.values(STATE.lastAnalyzedProfile.skills_by_category).forEach(list => {
      (list || []).forEach(s => mySkills.add(String(s).toLowerCase()));
    });
  }

  container.innerHTML = jobs.map(j => {
    const required = j.skills_required || [];
    const matched = required.filter(s => mySkills.has(String(s).toLowerCase()));
    const matchPct = required.length && mySkills.size ? Math.round((matched.length / required.length) * 100) : null;
    return `
    <div class="job-card" style="align-items:flex-start;margin-bottom:.75rem">
      <div>
        <div class="job-title">${esc(j.title)}</div>
        <div class="job-meta">${esc(j.company)} ${j.location ? '· ' + esc(j.location) : ''} · ${esc(j.employment_type || 'Full-time')}${j.salary_range ? ' · ' + esc(j.salary_range) : ''}</div>
        <div style="font-size:.8125rem;color:var(--text-2);margin-top:.5rem">${esc((j.description || '').slice(0, 240))}${(j.description || '').length > 240 ? '...' : ''}</div>
        ${required.length ? `<div style="margin-top:.5rem;display:flex;flex-wrap:wrap;gap:.25rem">${required.map(s => `<span class="badge ${mySkills.has(String(s).toLowerCase()) ? 'badge-success' : 'badge-neutral'}">${esc(s)}</span>`).join('')}</div>` : ''}
        <div style="font-size:.72rem;color:var(--text-3);margin-top:.5rem">Posted by ${esc(j.recruiter_name || 'a recruiter')}</div>
      </div>
      <div style="text-align:right;flex-shrink:0;display:flex;flex-direction:column;align-items:flex-end;gap:.5rem">
        ${matchPct !== null ? `<div><div class="job-match">${matchPct}%</div><div style="font-size:.75rem;color:var(--text-2)">match</div></div>` : ''}
        ${j.apply_url ? `<a href="${esc(safeUrl(j.apply_url))}" target="_blank" rel="noopener noreferrer" class="btn btn-primary btn-sm">Apply →</a>` : `<span class="badge badge-neutral">No apply link</span>`}
      </div>
    </div>`;
  }).join('');
}

// ══════════════════════════════════════════════════════════════
//  SKILL GAPS
// ══════════════════════════════════════════════════════════════
async function loadSkillGaps() {
  if (!STATE.verdicts.resume) { showToast('Analyze a resume first!', 'warning'); return; }
  const targetJob = document.getElementById('target-job').value.trim();
  const rawText = STATE.verdicts.resume._meta?.raw_text || '';
  showLoading('Analyzing Skill Gaps...');
  const gapsResult = document.getElementById('gaps-result');
  try {
    const res = await apiFetch(`${API_URL}/recommendations`, {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({ candidate_text: rawText, target_role: targetJob }),
    });
    if (!res.ok) throw new Error('Skill gap analysis failed');
    const data = await safeResponseJSON(res);
    let html = '';
    if (data.missing_skills && data.missing_skills.length) {
      html += `<div class="card mb-6"><div class="card-header"><span class="font-semibold">❌ Missing Skills</span></div><div class="card-body" style="display:flex;flex-wrap:wrap;gap:.375rem">`;
      data.missing_skills.forEach(s => { html += `<span class="badge badge-danger">${esc(s)}</span>`; });
      html += `</div></div>`;
    }
    if (data.present_skills && data.present_skills.length) {
      html += `<div class="card mb-6"><div class="card-header"><span class="font-semibold">✅ Skills You Have</span></div><div class="card-body" style="display:flex;flex-wrap:wrap;gap:.375rem">`;
      data.present_skills.forEach(s => { html += `<span class="badge badge-success">${esc(s)}</span>`; });
      html += `</div></div>`;
    }
    if (data.personalized_recommendations && data.personalized_recommendations.length) {
      html += `<div class="card mb-6"><div class="card-header"><span class="font-semibold">💡 Personalized Recommendations</span></div><div class="card-body">`;
      data.personalized_recommendations.forEach((rec, i) => {
        const r = typeof rec === 'string' ? { action: rec } : rec;
        html += `<div class="priority-fix"><div class="priority-fix-num">${i+1}</div><p>${esc(r.action||r.recommendation||JSON.stringify(r))}</p></div>`;
      });
      html += `</div></div>`;
    }
    if (!html) html = `<div class="card"><div class="card-body empty-state"><p>No specific gaps found. Your profile looks strong! 🎉</p></div></div>`;
    gapsResult.innerHTML = html;
    if (data.missing_skills) loadCoursesFromGaps(data.missing_skills);
  } catch (err) {
    gapsResult.innerHTML = `<div class="card"><div class="card-body" style="color:var(--danger)">Error: ${esc(err.message)}</div></div>`;
  } finally { hideLoading(); }
}

// ══════════════════════════════════════════════════════════════
//  COURSES
// ══════════════════════════════════════════════════════════════
function loadCoursesFromGaps(missingSkills) {
  const courseMap = {
    'Python': { title:'Python for Everybody', provider:'Coursera', url:'https://www.coursera.org/specializations/python' },
    'SQL': { title:'SQL for Data Analysis', provider:'Udacity', url:'https://www.udacity.com/course/sql-for-data-analysis--ud198' },
    'Machine Learning': { title:'Machine Learning Specialization', provider:'Coursera', url:'https://www.coursera.org/specializations/machine-learning-introduction' },
    'React': { title:'React — The Complete Guide', provider:'Udemy', url:'https://www.udemy.com/course/react-the-complete-guide-incl-redux/' },
    'AWS': { title:'AWS Cloud Practitioner Essentials', provider:'AWS', url:'https://aws.amazon.com/training/' },
    'Docker': { title:'Docker & Kubernetes: Practical Guide', provider:'Udemy', url:'https://www.udemy.com/course/docker-kubernetes-the-practical-guide/' },
    'Deep Learning': { title:'Deep Learning Specialization', provider:'Coursera', url:'https://www.coursera.org/specializations/deep-learning' },
    'System Design': { title:'Grokking System Design Interview', provider:'Educative', url:'https://www.educative.io' },
  };
  const suggested = missingSkills.map(s => {
    const key = Object.keys(courseMap).find(k => s.toLowerCase().includes(k.toLowerCase()));
    return key ? { ...courseMap[key], reason:`Addresses your gap in "${s}"` } : null;
  }).filter(Boolean);
  if (suggested.length) renderCourses(suggested);
}

function loadCourses() {
  renderCourses([
    { title:'Advanced React Patterns', provider:'FrontendMasters', url:'https://frontendmasters.com', reason:'Gap in modern frontend state management.' },
    { title:'System Design Interview Prep', provider:'Educative', url:'https://www.educative.io', reason:'For moving from Mid to Senior engineering roles.' },
    { title:'AWS Cloud Practitioner Essentials', provider:'AWS Training', url:'https://aws.amazon.com/training/', reason:'Cloud deployment gap noted in most resumes.' },
    { title:'SQL for Data Analysis', provider:'Udacity', url:'https://www.udacity.com', reason:'High-demand across Data Science and Backend roles.' },
  ]);
}

function renderCourses(courses) {
  const container = document.getElementById('courses-container');
  if (!container) return;
  container.innerHTML = courses.map(c => `
    <div class="course-card">
      <div class="course-provider">${esc(c.provider)}</div>
      <div class="course-title">${esc(c.title)}</div>
      <p class="course-reason">${esc(c.reason)}</p>
      <a href="${esc(safeUrl(c.url))}" target="_blank" rel="noopener noreferrer" class="btn btn-outline btn-sm" style="margin-top:.75rem">View Course →</a>
    </div>`).join('');
}

// ══════════════════════════════════════════════════════════════
//  COMPARE — GITHUB
// ══════════════════════════════════════════════════════════════
async function compareGithub(event) {
  event.preventDefault();
  const ua = document.getElementById('compare-gh-a').value.trim();
  const ub = document.getElementById('compare-gh-b').value.trim();
  if (!ua || !ub) { showToast('Enter both usernames!', 'warning'); return; }

  showLoading(`Comparing ${ua} vs ${ub}...`);
  const result = document.getElementById('compare-github-result');
  result.innerHTML = '';

  try {
    const res = await apiFetch(`${API_URL}/compare/github`, {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({ username_a: ua, username_b: ub }),
    });
    const data = await safeResponseJSON(res);
    if (!res.ok) throw new Error(data.error || 'Compare failed');

    const cmp = data.comparison || {};
    const pa = data.profile_a;
    const pb = data.profile_b;

    const winnerBg = (profile) => {
      if (!cmp.winner) return '';
      if (cmp.winner.includes('A') && profile === 'a') return 'box-shadow:0 0 20px rgba(16,185,129,.35);border-color:var(--success)';
      if (cmp.winner.includes('B') && profile === 'b') return 'box-shadow:0 0 20px rgba(16,185,129,.35);border-color:var(--success)';
      return '';
    };

    const scoreColor = s => s >= 75 ? 'var(--success)' : s >= 50 ? 'var(--warning)' : 'var(--danger)';

    result.innerHTML = `
      <!-- Winner Banner -->
      ${cmp.winner && cmp.winner !== 'N/A' ? `
      <div style="background:linear-gradient(135deg,rgba(16,185,129,.1),rgba(16,185,129,.05));border:1px solid rgba(16,185,129,.3);border-radius:var(--radius);padding:1rem 1.25rem;margin-bottom:1.5rem;display:flex;align-items:center;gap:1rem">
        <span style="font-size:1.5rem">🏆</span>
        <div>
          <div style="font-weight:700;font-size:1rem;color:var(--success)">${esc(cmp.winner)} Wins</div>
          <div style="font-size:.875rem;color:var(--text-2)">${esc(cmp.winner_reason||'')}</div>
        </div>
      </div>` : ''}

      <!-- Side by Side -->
      <div class="compare-grid">
        <div class="card" style="${winnerBg('a')}">
          <div class="card-header">
            <div>
              <div style="font-weight:700;color:var(--text)">@${esc(pa.username)}</div>
              <span class="badge ${verdictBadgeClass(pa.verdict)}">${esc(pa.verdict||'')}</span>
            </div>
            <div style="font-size:2rem;font-weight:800;color:${scoreColor(pa.overall_score)}">${esc(pa.overall_score)}</div>
          </div>
          <div class="card-body">
            <div style="font-size:.8rem;color:var(--text-2);margin-bottom:.75rem">${esc(pa.verdict_reason||'')}</div>
            <div style="font-size:.75rem;color:var(--text-3);font-weight:600;text-transform:uppercase;letter-spacing:.06em;margin-bottom:.375rem">Repos: ${esc(pa._meta.total_repos)} | Original: ${esc(pa._meta.original_repos)} | README: ${esc(pa._meta.readme_completeness)}</div>
            ${pa.strengths.slice(0,2).map(s=>`<div class="badge badge-success" style="margin:.15rem;font-size:.72rem">✓ ${esc(s.point||s)}</div>`).join('')}
            ${pa.top_3_priority_fixes.slice(0,2).map(f=>`<div class="badge badge-warning" style="margin:.15rem;font-size:.72rem">→ ${esc(f)}</div>`).join('')}
          </div>
        </div>

        <div class="compare-vs">VS</div>

        <div class="card" style="${winnerBg('b')}">
          <div class="card-header">
            <div>
              <div style="font-weight:700;color:var(--text)">@${esc(pb.username)}</div>
              <span class="badge ${verdictBadgeClass(pb.verdict)}">${esc(pb.verdict||'')}</span>
            </div>
            <div style="font-size:2rem;font-weight:800;color:${scoreColor(pb.overall_score)}">${esc(pb.overall_score)}</div>
          </div>
          <div class="card-body">
            <div style="font-size:.8rem;color:var(--text-2);margin-bottom:.75rem">${esc(pb.verdict_reason||'')}</div>
            <div style="font-size:.75rem;color:var(--text-3);font-weight:600;text-transform:uppercase;letter-spacing:.06em;margin-bottom:.375rem">Repos: ${esc(pb._meta.total_repos)} | Original: ${esc(pb._meta.original_repos)} | README: ${esc(pb._meta.readme_completeness)}</div>
            ${pb.strengths.slice(0,2).map(s=>`<div class="badge badge-success" style="margin:.15rem;font-size:.72rem">✓ ${esc(s.point||s)}</div>`).join('')}
            ${pb.top_3_priority_fixes.slice(0,2).map(f=>`<div class="badge badge-warning" style="margin:.15rem;font-size:.72rem">→ ${esc(f)}</div>`).join('')}
          </div>
        </div>
      </div>

      <!-- Dimension Comparison -->
      ${cmp.dimensions ? `
      <div class="card mt-4">
        <div class="card-header"><span class="font-semibold">📊 Dimension-by-Dimension Comparison</span></div>
        <div class="card-body">
          ${Object.entries(cmp.dimensions).map(([dim, d]) => `
          <div style="margin-bottom:1rem">
            <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:.375rem">
              <span style="font-size:.8rem;font-weight:600;color:var(--text);text-transform:capitalize">${esc(dim.replace('_',' '))}</span>
              <span style="font-size:.72rem;color:var(--text-2)">${esc(d.insight||'')}</span>
            </div>
            <div style="display:grid;grid-template-columns:1fr auto 1fr;gap:.5rem;align-items:center">
              <div>
                <div style="text-align:right;font-size:.8rem;font-weight:700;color:${scoreColor(d.a_score)};margin-bottom:.2rem">${esc(d.a_score)}</div>
                <div style="height:6px;background:var(--bg-4);border-radius:3px;overflow:hidden"><div style="height:100%;width:${Number(d.a_score)||0}%;background:${scoreColor(d.a_score)};border-radius:3px;float:right"></div></div>
              </div>
              <div style="font-size:.7rem;color:var(--text-3);text-align:center;padding:0 .25rem">—</div>
              <div>
                <div style="font-size:.8rem;font-weight:700;color:${scoreColor(d.b_score)};margin-bottom:.2rem">${esc(d.b_score)}</div>
                <div style="height:6px;background:var(--bg-4);border-radius:3px;overflow:hidden"><div style="height:100%;width:${Number(d.b_score)||0}%;background:${scoreColor(d.b_score)};border-radius:3px"></div></div>
              </div>
            </div>
          </div>`).join('')}
        </div>
      </div>` : ''}

      <!-- Summary -->
      ${cmp.comparison_summary ? `
      <div class="card mt-4" style="background:var(--primary-dim);border-color:rgba(99,102,241,.3)">
        <div class="card-body">
          <div style="font-size:.875rem;font-weight:600;color:var(--primary-light);margin-bottom:.375rem">💬 AI Analysis Summary</div>
          <p style="font-size:.875rem;color:var(--text-2);margin:0">${esc(cmp.comparison_summary)}</p>
        </div>
      </div>` : ''}
    `;
    showToast('GitHub comparison complete! 🚀', 'success');
  } catch (err) {
    result.innerHTML = `<div class="card"><div class="card-body" style="color:var(--danger)">Error: ${esc(err.message)}</div></div>`;
    showToast(err.message, 'danger');
  } finally { hideLoading(); }
}

// ══════════════════════════════════════════════════════════════
//  COMPARE — RESUME
// ══════════════════════════════════════════════════════════════
async function compareResume(event) {
  event.preventDefault();
  const fa = document.getElementById('compare-resume-a').files[0];
  const fb = document.getElementById('compare-resume-b').files[0];
  if (!fa || !fb) { showToast('Upload both resume PDFs!', 'warning'); return; }

  showLoading('Comparing resumes...');
  const result = document.getElementById('compare-resume-result');
  result.innerHTML = '';

  const fd = new FormData();
  fd.append('resume_a', fa);
  fd.append('resume_b', fb);

  try {
    const res = await apiFetch(`${API_URL}/compare/resume`, { method:'POST', body: fd });
    const data = await safeResponseJSON(res);
    if (!res.ok) throw new Error(data.error || 'Compare failed');

    const cmp = data.comparison || {};
    const ca = data.candidate_a;
    const cb = data.candidate_b;
    const winnerBg = (side) => {
      if (!cmp.winner) return '';
      if (cmp.winner.includes('A') && side==='a') return 'box-shadow:0 0 20px rgba(16,185,129,.3);border-color:var(--success)';
      if (cmp.winner.includes('B') && side==='b') return 'box-shadow:0 0 20px rgba(16,185,129,.3);border-color:var(--success)';
      return '';
    };
    const scoreColor = s => s>=75 ? 'var(--success)' : s>=50 ? 'var(--warning)' : 'var(--danger)';

    result.innerHTML = `
      ${cmp.winner && cmp.winner !== 'N/A' ? `
      <div style="background:linear-gradient(135deg,rgba(16,185,129,.1),rgba(16,185,129,.05));border:1px solid rgba(16,185,129,.3);border-radius:var(--radius);padding:1rem 1.25rem;margin-bottom:1.5rem;display:flex;align-items:center;gap:1rem">
        <span style="font-size:1.5rem">🏆</span>
        <div>
          <div style="font-weight:700;font-size:1rem;color:var(--success)">${esc(cmp.winner)} is Stronger</div>
          <div style="font-size:.875rem;color:var(--text-2)">${esc(cmp.winner_reason||'')}</div>
        </div>
      </div>` : ''}
      <div class="compare-grid">
        <div class="card" style="${winnerBg('a')}">
          <div class="card-header">
            <div><div style="font-weight:700;color:var(--text)">${esc(ca.label)}</div><span class="badge ${verdictBadgeClass(ca.verdict)}">${esc(ca.verdict||'')}</span></div>
            <div style="font-size:2rem;font-weight:800;color:${scoreColor(ca.overall_score)}">${esc(ca.overall_score)}</div>
          </div>
          <div class="card-body">
            <div style="font-size:.8rem;font-weight:600;color:var(--text-2);margin-bottom:.5rem">ATS: ${esc(ca.ats_compatibility?.score??'--')}/100</div>
            ${ca.strengths.slice(0,2).map(s=>`<div class="badge badge-success" style="margin:.15rem;font-size:.72rem;display:inline-flex">✓ ${esc(s.point||s)}</div>`).join('')}
            ${ca.flaws.slice(0,2).map(f=>`<div class="badge badge-danger" style="margin:.15rem;font-size:.72rem;display:inline-flex">✗ ${esc(f.issue||f)}</div>`).join('')}
          </div>
        </div>
        <div class="compare-vs">VS</div>
        <div class="card" style="${winnerBg('b')}">
          <div class="card-header">
            <div><div style="font-weight:700;color:var(--text)">${esc(cb.label)}</div><span class="badge ${verdictBadgeClass(cb.verdict)}">${esc(cb.verdict||'')}</span></div>
            <div style="font-size:2rem;font-weight:800;color:${scoreColor(cb.overall_score)}">${esc(cb.overall_score)}</div>
          </div>
          <div class="card-body">
            <div style="font-size:.8rem;font-weight:600;color:var(--text-2);margin-bottom:.5rem">ATS: ${esc(cb.ats_compatibility?.score??'--')}/100</div>
            ${cb.strengths.slice(0,2).map(s=>`<div class="badge badge-success" style="margin:.15rem;font-size:.72rem;display:inline-flex">✓ ${esc(s.point||s)}</div>`).join('')}
            ${cb.flaws.slice(0,2).map(f=>`<div class="badge badge-danger" style="margin:.15rem;font-size:.72rem;display:inline-flex">✗ ${esc(f.issue||f)}</div>`).join('')}
          </div>
        </div>
      </div>
      ${cmp.dimensions ? `
      <div class="card mt-4">
        <div class="card-header"><span class="font-semibold">📊 Detailed Comparison</span></div>
        <div class="card-body">
          <table style="width:100%;border-collapse:collapse;font-size:.875rem">
            <thead><tr>
              <th style="text-align:left;padding:.5rem;color:var(--text-3);font-weight:600;font-size:.75rem;text-transform:uppercase">Dimension</th>
              <th style="text-align:center;padding:.5rem;color:var(--primary-light)">${esc(ca.label.split('.')[0])}</th>
              <th style="text-align:center;padding:.5rem;color:var(--accent)">${esc(cb.label.split('.')[0])}</th>
              <th style="text-align:left;padding:.5rem;color:var(--text-3);font-weight:600;font-size:.75rem">Insight</th>
            </tr></thead>
            <tbody>${Object.entries(cmp.dimensions).map(([dim,d])=>`
              <tr style="border-top:1px solid var(--glass-border)">
                <td style="padding:.5rem;color:var(--text);text-transform:capitalize">${esc(dim.replace('_',' '))}</td>
                <td style="padding:.5rem;text-align:center;font-weight:700;color:${scoreColor(d.a_score)}">${esc(d.a_score)}</td>
                <td style="padding:.5rem;text-align:center;font-weight:700;color:${scoreColor(d.b_score)}">${esc(d.b_score)}</td>
                <td style="padding:.5rem;color:var(--text-2);font-size:.8rem">${esc(d.insight||'')}</td>
              </tr>`).join('')}
            </tbody>
          </table>
        </div>
      </div>` : ''}
      ${cmp.comparison_summary ? `
      <div class="card mt-4" style="background:var(--primary-dim);border-color:rgba(99,102,241,.3)">
        <div class="card-body">
          <div style="font-size:.875rem;font-weight:600;color:var(--primary-light);margin-bottom:.375rem">💬 AI Analysis Summary</div>
          <p style="font-size:.875rem;color:var(--text-2);margin:0">${esc(cmp.comparison_summary)}</p>
        </div>
      </div>` : ''}
    `;
    showToast('Resume comparison complete!', 'success');
  } catch (err) {
    result.innerHTML = `<div class="card"><div class="card-body" style="color:var(--danger)">Error: ${esc(err.message)}</div></div>`;
    showToast(err.message, 'danger');
  } finally { hideLoading(); }
}

// ══════════════════════════════════════════════════════════════
//  AI RESUME BUILDER
// ══════════════════════════════════════════════════════════════
const TEMPLATES = [
  { id:'pristine', name:'Pristine Classic', desc:'Clean white, ATS-optimized, perfect for corporate & finance', icon:'📄', cls:'tpl-pristine' },
  { id:'stellar',  name:'Stellar Dark',     desc:'Sleek dark theme with indigo accents, ideal for tech roles',  icon:'✨', cls:'tpl-stellar'  },
  { id:'gradient', name:'Gradient Creative',desc:'Two-column with violet gradient header, great for design/PM',  icon:'🎨', cls:'tpl-gradient' },
];

function renderTemplatePicker() {
  const container = document.getElementById('template-picker');
  if (!container) return;
  container.innerHTML = `<div class="template-grid">` + TEMPLATES.map(t => `
    <div class="template-card ${t.cls}" id="tpl-card-${t.id}" onclick="selectTemplate('${t.id}')">
      <div class="template-preview">
        ${getTemplatePreviewHTML(t.id)}
      </div>
      <div class="template-info">
        <div class="template-name">${esc(t.icon)} ${esc(t.name)}</div>
        <div class="template-desc">${esc(t.desc)}</div>
      </div>
    </div>`).join('') + `</div>`;
  selectTemplate('pristine');
}

function getTemplatePreviewHTML(id) {
  if (id === 'stellar') return `
    <div class="tl-name" style="width:60%;height:12px;background:#E2E8F0;border-radius:2px;margin-bottom:4px"></div>
    <div class="tl-sub"  style="width:45%;height:7px;background:#6366F1;border-radius:2px;opacity:.8;margin-bottom:8px"></div>
    <div class="tl-bar"  style="height:2px;background:#6366F1;border-radius:2px;margin-bottom:8px"></div>
    <div class="tl-line" style="height:5px;border-radius:2px;background:rgba(255,255,255,.15);margin-bottom:4px"></div>
    <div class="tl-line" style="height:5px;border-radius:2px;background:rgba(255,255,255,.1);width:80%;margin-bottom:8px"></div>
    <div style="display:flex;gap:3px"><div style="height:7px;width:28px;background:rgba(99,102,241,.5);border-radius:10px"></div><div style="height:7px;width:22px;background:rgba(99,102,241,.4);border-radius:10px"></div><div style="height:7px;width:35px;background:rgba(99,102,241,.3);border-radius:10px"></div></div>`;
  if (id === 'pristine') return `
    <div style="height:14px;width:55%;background:#1E3A5F;border-radius:2px;margin-bottom:4px"></div>
    <div style="height:6px;width:40%;background:#64748B;border-radius:2px;margin-bottom:6px"></div>
    <div style="height:1px;background:#1E3A5F;margin:6px 0"></div>
    <div style="height:4px;background:#E2E8F0;border-radius:2px;margin-bottom:3px"></div>
    <div style="height:4px;background:#E2E8F0;border-radius:2px;width:80%;margin-bottom:3px"></div>
    <div style="height:1px;background:#CBD5E1;margin:6px 0"></div>
    <div style="height:4px;background:#E2E8F0;border-radius:2px;margin-bottom:3px"></div>
    <div style="height:4px;background:#E2E8F0;border-radius:2px;width:70%"></div>`;
  if (id === 'gradient') return `
    <div style="height:40px;background:linear-gradient(135deg,#7C3AED,#4F46E5);border-radius:4px;margin-bottom:8px"></div>
    <div style="display:flex;gap:6px;flex:1">
      <div style="width:35%;display:flex;flex-direction:column;gap:4px">
        <div style="height:8px;background:rgba(124,58,237,.3);border-radius:2px"></div>
        <div style="height:5px;background:#E2E8F0;border-radius:2px"></div>
        <div style="height:5px;background:#E2E8F0;border-radius:2px;width:80%"></div>
      </div>
      <div style="flex:1;display:flex;flex-direction:column;gap:4px">
        <div style="height:8px;background:rgba(124,58,237,.3);border-radius:2px;width:60%"></div>
        <div style="height:5px;background:#E2E8F0;border-radius:2px"></div>
        <div style="height:5px;background:#E2E8F0;border-radius:2px"></div>
      </div>
    </div>`;
}

function selectTemplate(id) {
  STATE.selectedTemplate = id;
  document.querySelectorAll('.template-card').forEach(c => c.classList.remove('selected'));
  const card = document.getElementById(`tpl-card-${id}`);
  if (card) card.classList.add('selected');
}

function updateBuilderStatus() {
  const statusEl = document.getElementById('builder-status');
  const buildBtn = document.getElementById('build-resume-btn');
  if (!statusEl) return;
  if (STATE.lastAnalyzedProfile) {
    const name = STATE.lastAnalyzedProfile.candidate_name || 'your analyzed profile';
    statusEl.innerHTML = `<div style="display:flex;align-items:center;gap:.75rem;padding:.875rem 1rem;background:var(--success-dim);border:1px solid rgba(16,185,129,.3);border-radius:var(--radius-sm)">
      <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="width:18px;height:18px;color:var(--success);flex-shrink:0"><polyline points="20 6 9 17 4 12"/></svg>
      <div>
        <div style="font-weight:600;color:var(--success)">Profile Ready: ${esc(name)}</div>
        <div style="font-size:.8rem;color:var(--text-2)">All extracted data will be used — skills, experience, projects, achievements, links</div>
      </div>
    </div>`;
    if (buildBtn) { buildBtn.disabled = false; buildBtn.style.opacity = '1'; }
  } else {
    statusEl.innerHTML = `<div style="display:flex;align-items:center;gap:.75rem;padding:.875rem 1rem;background:var(--warning-dim);border:1px solid rgba(245,158,11,.3);border-radius:var(--radius-sm)">
      <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="width:18px;height:18px;color:var(--warning);flex-shrink:0"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>
      <div>
        <div style="font-weight:600;color:var(--warning)">No profile yet</div>
        <div style="font-size:.8rem;color:var(--text-2)">Go to Resume tab and analyze your PDF first — all data will be auto-filled</div>
      </div>
    </div>`;
    if (buildBtn) { buildBtn.disabled = true; buildBtn.style.opacity = '.5'; }
  }
}

async function buildResume() {
  if (!STATE.lastAnalyzedProfile) {
    showToast('Analyze your resume first!', 'warning');
    navigate('resume'); return;
  }

  showLoading(`Generating ${TEMPLATES.find(t=>t.id===STATE.selectedTemplate)?.name} resume...`);

  try {
    const res = await apiFetch(`${API_URL}/resume/build`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        extracted_profile: STATE.lastAnalyzedProfile,
        template: STATE.selectedTemplate,
      }),
    });
    const data = await safeResponseJSON(res);
    if (!res.ok) throw new Error(data.error || 'Build failed');

    showResumePreview(data.html, data.template);
    showToast(`${data.template} resume generated! 🎉`, 'success');
  } catch (err) {
    showToast(err.message, 'danger');
    document.getElementById('build-result').innerHTML = `
      <div class="card"><div class="card-body" style="color:var(--danger)">Error: ${esc(err.message)}</div></div>`;
  } finally { hideLoading(); }
}

async function buildCustomResume() {
  if (!STATE.lastAnalyzedProfile) {
    showToast('Analyze your resume first!', 'warning');
    navigate('resume'); return;
  }
  const fileInput = document.getElementById('custom-template-file');
  const file = fileInput?.files[0];
  if (!file) { showToast('Choose a PDF or image template first.', 'warning'); return; }

  showLoading('Analyzing your template and generating a matching resume...');

  const fd = new FormData();
  fd.append('template_file', file);
  fd.append('extracted_profile', JSON.stringify(STATE.lastAnalyzedProfile));

  try {
    const res = await apiFetch(`${API_URL}/resume/build/custom`, { method: 'POST', body: fd });
    const data = await safeResponseJSON(res);
    if (!res.ok) throw new Error(data.error || 'Custom template generation failed');

    showResumePreview(data.html, data.template);
    showToast('Resume generated from your template! 🎉', 'success');
  } catch (err) {
    showToast(err.message, 'danger');
    document.getElementById('build-result').innerHTML = `
      <div class="card"><div class="card-body" style="color:var(--danger)">Error: ${esc(err.message)}</div></div>`;
  } finally {
    hideLoading();
  }
}

function showResumePreview(html, templateName) {
  const modal = document.getElementById('resume-preview-modal');
  const titleEl = document.getElementById('preview-template-name');
  const frame = document.getElementById('resume-iframe');

  if (titleEl) titleEl.textContent = `${templateName} — Preview`;
  if (frame) {
    // Rendered inside a sandboxed iframe so any stray markup in the
    // LLM-generated resume HTML can't reach the parent dashboard's DOM/cookies.
    frame.setAttribute('sandbox', 'allow-same-origin allow-modals allow-popups');
    frame.srcdoc = html;
  }

  // Store for download
  window._lastResumeHTML = html;
  window._lastTemplateName = templateName;

  if (modal) modal.classList.add('active');
}

function closeResumePreview() {
  const modal = document.getElementById('resume-preview-modal');
  if (modal) modal.classList.remove('active');
}

function printResume() {
  const frame = document.getElementById('resume-iframe');
  if (frame && frame.contentWindow) {
    frame.contentWindow.print();
  }
}

function downloadResumeHTML() {
  if (!window._lastResumeHTML) return;
  const blob = new Blob([window._lastResumeHTML], { type: 'text/html' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `resume_${STATE.selectedTemplate}_${Date.now()}.html`;
  a.click();
  URL.revokeObjectURL(url);
  showToast('HTML resume downloaded!', 'success');
}

// ══════════════════════════════════════════════════════════════
//  CANDIDATE SEARCH (HR / Pinecone)
// ══════════════════════════════════════════════════════════════
async function searchCandidates(event) {
  event.preventDefault();
  const jd = document.getElementById('candidate-jd').value.trim();
  const topK = parseInt(document.getElementById('candidate-topk')?.value || 5);
  if (!jd) { showToast('Enter a job description!', 'warning'); return; }

  showLoading('Searching candidates via Pinecone...');
  const result = document.getElementById('candidate-search-result');
  result.innerHTML = '';

  try {
    const res = await apiFetch(`${API_URL}/search/candidates`, {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({ job_description: jd, top_k: topK }),
    });
    const data = await safeResponseJSON(res);
    if (!res.ok) throw new Error(data.error || 'Search failed');

    if (!data.candidates || !data.candidates.length) {
      result.innerHTML = `<div class="card"><div class="card-body empty-state"><p>No matching candidates found. Save some profiles first via the Resume tab → Save to DB.</p></div></div>`;
      return;
    }

    result.innerHTML = `<div style="font-size:.8rem;color:var(--text-2);margin-bottom:.75rem">Found ${data.candidates.length} matching candidates for: <em>"${esc(data.query)}"</em></div>` +
      data.candidates.map((c, i) => {
        const profile = c.profile?.profile || {};
        const name = profile.candidate_name || c.user_id;
        const initial = String(name).charAt(0).toUpperCase();
        const skills = Object.values(profile.skills_by_category||{}).flat().slice(0,5);
        return `<div class="candidate-card">
          <div class="candidate-avatar">${esc(initial)}</div>
          <div style="flex:1">
            <div style="font-weight:700;color:var(--text)">${esc(name)}</div>
            <div style="font-size:.8rem;color:var(--text-2)">ID: ${esc(c.user_id)}</div>
            ${skills.length ? `<div style="margin-top:.375rem;display:flex;flex-wrap:wrap;gap:.2rem">${skills.map(s=>`<span class="skill-tag">${esc(s)}</span>`).join('')}</div>` : ''}
          </div>
          <div class="candidate-sim-score">
            <div class="sim-badge">${Math.round(c.similarity_score*100)}%</div>
            <div style="font-size:.72rem;color:var(--text-3)">match</div>
          </div>
        </div>`;
      }).join('');
    showToast(`Found ${data.candidates.length} matching candidates!`, 'success');
  } catch (err) {
    result.innerHTML = `<div class="card"><div class="card-body" style="color:var(--danger)">Error: ${esc(err.message)}</div></div>`;
    showToast(err.message, 'danger');
  } finally { hideLoading(); }
}

// ══════════════════════════════════════════════════════════════
//  JOB SEARCH (Tavily)
// ══════════════════════════════════════════════════════════════
async function searchJobs(event) {
  event.preventDefault();
  const targetRole = document.getElementById('job-target-role').value.trim();
  const location = document.getElementById('job-location').value.trim() || 'remote';
  const extra = document.getElementById('job-extra-text').value.trim();

  showLoading('Searching jobs via Tavily...');
  const result = document.getElementById('job-search-result');
  result.innerHTML = '';

  // Build platforms_data from whatever we have
  const platformsData = {};
  if (STATE.verdicts.resume) platformsData.resume = STATE.verdicts.resume;
  if (STATE.verdicts.github) platformsData.github = STATE.verdicts.github;
  if (STATE.verdicts.linkedin) platformsData.linkedin = STATE.verdicts.linkedin;

  try {
    const res = await apiFetch(`${API_URL}/search/jobs`, {
      method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({ target_role: targetRole, location, candidate_text: extra, platforms_data: platformsData }),
    });
    const data = await safeResponseJSON(res);
    if (!res.ok) throw new Error(data.error || 'Job search failed');

    const usedBadges = data.platforms_used?.map(p=>`<span class="badge badge-primary" style="font-size:.72rem">${esc(p)}</span>`).join('') || '';

    result.innerHTML = `
      <div style="margin-bottom:1rem">
        <div style="font-size:.8rem;color:var(--text-2);margin-bottom:.375rem">Query used: <em>"${esc(data.query_used)}"</em></div>
        ${usedBadges ? `<div style="display:flex;gap:.25rem;flex-wrap:wrap">Platforms used: ${usedBadges}</div>` : ''}
      </div>
      ${data.tavily_answer ? `<div class="card mb-4" style="background:var(--primary-dim);border-color:rgba(99,102,241,.3)"><div class="card-body"><div style="font-size:.8rem;font-weight:600;color:var(--primary-light);margin-bottom:.375rem">💡 AI Summary</div><p style="font-size:.875rem;color:var(--text-2);margin:0">${esc(data.tavily_answer)}</p></div></div>` : ''}
      ${data.jobs && data.jobs.length ? data.jobs.map(j=>`
        <div class="job-card" style="margin-bottom:.75rem">
          <div>
            <div class="job-title">${esc(j.title||'Job Opening')}</div>
            <div class="job-meta">${esc(j.source||'')}</div>
            <div style="font-size:.8rem;color:var(--text-2);margin-top:.375rem">${esc((j.snippet||'').slice(0,150))}...</div>
          </div>
          <a href="${esc(safeUrl(j.url))}" target="_blank" rel="noopener noreferrer" class="btn btn-outline btn-sm" style="flex-shrink:0">Apply →</a>
        </div>`).join('') : '<div class="card"><div class="card-body empty-state"><p>No results found. Try a different role or location.</p></div></div>'}`;
    showToast(`Found ${data.jobs?.length||0} job listings!`, 'success');
  } catch (err) {
    result.innerHTML = `<div class="card"><div class="card-body" style="color:var(--danger)">Error: ${esc(err.message)}<br><small>Make sure TAVILY_API_KEY is set on the server</small></div></div>`;
    showToast(err.message, 'danger');
  } finally { hideLoading(); }
}

// ══════════════════════════════════════════════════════════════
//  MINI BAR & SECTION TABS
// ══════════════════════════════════════════════════════════════
function renderMiniBar(label, score) {
  const s = score ?? 0;
  const col = s>=75 ? 'var(--success)' : s>=50 ? 'var(--warning)' : 'var(--danger)';
  return `<div>
    <div style="font-size:.72rem;font-weight:500;margin-bottom:.25rem;color:var(--text-2)">${esc(label)}</div>
    <div style="font-size:1rem;font-weight:700;color:${col}">${esc(s)}</div>
    <div style="height:4px;background:var(--bg-4);border-radius:2px;margin-top:.25rem;overflow:hidden">
      <div style="height:100%;width:${Number(s)||0}%;background:${col};border-radius:2px;transition:width .6s ease"></div>
    </div>
  </div>`;
}

function switchSectionTab(btn, targetId) {
  btn.parentElement.querySelectorAll('.section-tab').forEach(t => t.classList.remove('active'));
  btn.classList.add('active');
  const wrapper = btn.closest('.card-body') || document.getElementById('result-resume');
  if (wrapper) wrapper.querySelectorAll('.section-tab-content').forEach(t => t.classList.remove('active'));
  const target = document.getElementById(targetId);
  if (target) target.classList.add('active');
}

// Legacy compatibility for old analysisResults references
const analysisResults = STATE.verdicts;
