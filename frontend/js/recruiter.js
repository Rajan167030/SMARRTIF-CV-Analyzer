// ══════════════════════════════════════════════════════════════
//  SMARRTIF CV Analyzer — Recruiter Panel JS
//  Features: Post/Edit/Close/Delete job postings, Candidate Search
// ══════════════════════════════════════════════════════════════

const API_URL = (() => {
  const host = window.location.hostname;
  if (host === 'localhost' || host === '127.0.0.1') return 'http://127.0.0.1:5000/api';
  return '/api';
})();

// ── Identity ──────────────────────────────────────────────────
const USER_ID = localStorage.getItem('smarrtif_user_id');
if (!USER_ID) {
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
function esc(value) {
  if (value === null || value === undefined) return '';
  return String(value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function safeUrl(url) {
  if (!url) return '#';
  try {
    const parsed = new URL(String(url), window.location.href);
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') return parsed.href;
  } catch (e) { /* fall through */ }
  return '#';
}

async function safeResponseJSON(res) {
  const contentType = res.headers.get('content-type') || '';
  if (contentType.includes('application/json')) return await res.json();
  if (res.status === 404) throw new Error(`Endpoint not found (404). Is the backend running at ${API_URL}?`);
  throw new Error(`Server returned an unexpected response (HTTP ${res.status}).`);
}

// ── Init ──────────────────────────────────────────────────────
document.addEventListener('DOMContentLoaded', () => {
  const nameEl = document.getElementById('user-display-name');
  if (nameEl) nameEl.textContent = localStorage.getItem('smarrtif_user_name') || 'Recruiter';
  const emailEl = document.getElementById('user-display-email');
  if (emailEl) emailEl.textContent = localStorage.getItem('smarrtif_user_email') || '';
  const avatarEl = document.getElementById('user-avatar-letter');
  if (avatarEl) {
    const n = localStorage.getItem('smarrtif_user_name') || 'R';
    avatarEl.textContent = n.charAt(0).toUpperCase();
  }
  loadMyJobs();
});

// ── Navigation ────────────────────────────────────────────────
function navigate(targetId) {
  document.querySelectorAll('.nav-link').forEach(l => l.classList.remove('active'));
  const target = document.querySelector(`[data-target="${targetId}"]`);
  if (target) target.classList.add('active');
  document.querySelectorAll('.content-section').forEach(s => s.classList.remove('active'));
  const section = document.getElementById(`section-${targetId}`);
  if (section) section.classList.add('active');
  if (targetId === 'my-jobs') loadMyJobs();
}

// ── Loading & Toast ───────────────────────────────────────────
function showLoading(text = 'Working...') {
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
//  POST A JOB
// ══════════════════════════════════════════════════════════════
async function submitJobPosting(event) {
  event.preventDefault();
  const payload = {
    user_id: USER_ID,
    user_email: localStorage.getItem('smarrtif_user_email') || '',
    title: document.getElementById('job-title').value.trim(),
    company: document.getElementById('job-company').value.trim(),
    location: document.getElementById('job-location').value.trim(),
    employment_type: document.getElementById('job-employment-type').value,
    salary_range: document.getElementById('job-salary').value.trim(),
    apply_url: document.getElementById('job-apply-url').value.trim(),
    skills_required: document.getElementById('job-skills').value.trim(),
    description: document.getElementById('job-description').value.trim(),
  };

  showLoading('Posting job...');
  try {
    const res = await apiFetch(`${API_URL}/recruiter/jobs`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await safeResponseJSON(res);
    if (!res.ok) throw new Error(data.error || 'Failed to post job.');

    showToast('Job posted! It is now visible to candidates. 🎉', 'success');
    document.getElementById('form-post-job').reset();
    navigate('my-jobs');
  } catch (err) {
    showToast(err.message, 'danger');
  } finally {
    hideLoading();
  }
}

// ══════════════════════════════════════════════════════════════
//  MY POSTINGS
// ══════════════════════════════════════════════════════════════
async function loadMyJobs() {
  const container = document.getElementById('my-jobs-list');
  if (!container) return;
  try {
    const res = await apiFetch(`${API_URL}/recruiter/jobs?user_id=${encodeURIComponent(USER_ID)}`);
    const data = await safeResponseJSON(res);
    if (!res.ok) throw new Error(data.error || 'Failed to load postings.');
    renderMyJobs(data.jobs || [], container);
  } catch (err) {
    container.innerHTML = `<div class="card"><div class="card-body" style="color:var(--danger)">Error: ${esc(err.message)}</div></div>`;
  }
}

function renderMyJobs(jobs, container) {
  if (!jobs.length) {
    container.innerHTML = `<div class="card"><div class="card-body empty-state"><p>You haven't posted any jobs yet. Use "Post a Job" to get started.</p></div></div>`;
    return;
  }
  container.innerHTML = jobs.map(j => `
    <div class="card mb-4">
      <div class="card-header">
        <div>
          <div style="font-weight:700;color:var(--text)">${esc(j.title)}</div>
          <div style="font-size:.8rem;color:var(--text-2)">${esc(j.company)} ${j.location ? '· ' + esc(j.location) : ''} · ${esc(j.employment_type || 'Full-time')}</div>
        </div>
        <span class="badge ${j.status === 'open' ? 'badge-success' : 'badge-neutral'}">${esc(j.status)}</span>
      </div>
      <div class="card-body">
        <p style="font-size:.8125rem;color:var(--text-2);margin-bottom:.75rem">${esc((j.description || '').slice(0, 220))}${(j.description || '').length > 220 ? '...' : ''}</p>
        ${j.skills_required && j.skills_required.length ? `<div style="display:flex;flex-wrap:wrap;gap:.25rem;margin-bottom:.75rem">${j.skills_required.map(s => `<span class="badge badge-neutral">${esc(s)}</span>`).join('')}</div>` : ''}
        <div style="display:flex;gap:.5rem;flex-wrap:wrap;border-top:1px solid var(--glass-border);padding-top:.75rem">
          <button class="btn btn-outline btn-sm" onclick="toggleJobStatus('${esc(j.job_id)}', '${j.status === 'open' ? 'closed' : 'open'}')">
            ${j.status === 'open' ? '⏸ Close Posting' : '▶ Reopen Posting'}
          </button>
          <button class="btn btn-outline btn-sm" style="color:var(--danger);border-color:var(--danger)" onclick="deleteJobPosting('${esc(j.job_id)}')">
            🗑 Delete
          </button>
        </div>
      </div>
    </div>`).join('');
}

async function toggleJobStatus(jobId, newStatus) {
  showLoading('Updating...');
  try {
    const res = await apiFetch(`${API_URL}/recruiter/jobs/${encodeURIComponent(jobId)}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ user_id: USER_ID, status: newStatus }),
    });
    const data = await safeResponseJSON(res);
    if (!res.ok) throw new Error(data.error || 'Update failed.');
    showToast(newStatus === 'open' ? 'Posting reopened.' : 'Posting closed.', 'success');
    loadMyJobs();
  } catch (err) {
    showToast(err.message, 'danger');
  } finally {
    hideLoading();
  }
}

async function deleteJobPosting(jobId) {
  if (!window.confirm('Delete this job posting? This cannot be undone.')) return;
  showLoading('Deleting...');
  try {
    const res = await apiFetch(`${API_URL}/recruiter/jobs/${encodeURIComponent(jobId)}?user_id=${encodeURIComponent(USER_ID)}`, { method: 'DELETE' });
    const data = await safeResponseJSON(res);
    if (!res.ok) throw new Error(data.error || 'Delete failed.');
    showToast('Job posting deleted.', 'success');
    loadMyJobs();
  } catch (err) {
    showToast(err.message, 'danger');
  } finally {
    hideLoading();
  }
}

// ══════════════════════════════════════════════════════════════
//  CANDIDATE SEARCH (Pinecone) — same behavior as the candidate dashboard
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
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ job_description: jd, top_k: topK }),
    });
    const data = await safeResponseJSON(res);
    if (!res.ok) throw new Error(data.error || 'Search failed');

    if (!data.candidates || !data.candidates.length) {
      result.innerHTML = `<div class="card"><div class="card-body empty-state"><p>No matching candidates found yet.</p></div></div>`;
      return;
    }

    result.innerHTML = `<div style="font-size:.8rem;color:var(--text-2);margin-bottom:.75rem">Found ${data.candidates.length} matching candidates for: <em>"${esc(data.query)}"</em></div>` +
      data.candidates.map(c => {
        const profile = c.profile?.profile || {};
        const name = profile.candidate_name || c.user_id;
        const initial = String(name).charAt(0).toUpperCase();
        const skills = Object.values(profile.skills_by_category || {}).flat().slice(0, 5);
        return `<div class="candidate-card">
          <div class="candidate-avatar">${esc(initial)}</div>
          <div style="flex:1">
            <div style="font-weight:700;color:var(--text)">${esc(name)}</div>
            <div style="font-size:.8rem;color:var(--text-2)">ID: ${esc(c.user_id)}</div>
            ${skills.length ? `<div style="margin-top:.375rem;display:flex;flex-wrap:wrap;gap:.2rem">${skills.map(s => `<span class="skill-tag">${esc(s)}</span>`).join('')}</div>` : ''}
          </div>
          <div class="candidate-sim-score">
            <div class="sim-badge">${Math.round(c.similarity_score * 100)}%</div>
            <div style="font-size:.72rem;color:var(--text-3)">match</div>
          </div>
        </div>`;
      }).join('');
    showToast(`Found ${data.candidates.length} matching candidates!`, 'success');
  } catch (err) {
    result.innerHTML = `<div class="card"><div class="card-body" style="color:var(--danger)">Error: ${esc(err.message)}</div></div>`;
    showToast(err.message, 'danger');
  } finally {
    hideLoading();
  }
}
