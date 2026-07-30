/* script.js — SMARRTIF CV Analyzer Multi-Platform UI Controller */

const API_BASE = "http://localhost:5000";

// State Objects
let connectedSources = {
  resume: null,     // File object
  github: "",       // Username
  linkedin: null,   // File object
  tableau: "",      // Username
  powerbi: "",      // Workspace name
};

// Power BI extra fields
let powerbiFields = {
  report_names: "",
  kpis_tracked: "",
  data_sources: "",
  dax_level: "intermediate",
};

let evaluationResults = {
  resume: null,
  github: null,
  linkedin: null,
  tableau: null,
  powerbi: null,
  composite: null,
  recommendations: null,
};

// UI Elements — Intake
const caseNumber = document.getElementById("caseNumber");
const liveSourcesHint = document.getElementById("liveSourcesHint");
const evaluateBtn = document.getElementById("evaluateBtn");
const wizardBackBtn = document.getElementById("wizardBackBtn");
const wizardSkipBtn = document.getElementById("wizardSkipBtn");

// Resume Card
const fileResume = document.getElementById("fileResume");
const browseResumeBtn = document.getElementById("browseResumeBtn");
const dropzoneResume = document.getElementById("dropzoneResume");
const pillResume = document.getElementById("pillResume");
const nameResume = document.getElementById("nameResume");
const removeResume = document.getElementById("removeResume");
const chipResume = document.getElementById("chipResume");

// GitHub Card
const inputGithub = document.getElementById("inputGithub");
const chipGithub = document.getElementById("chipGithub");
const githubPreview = document.getElementById("githubPreview");
const githubAvatar = document.getElementById("githubAvatar");
const githubPreviewName = document.getElementById("githubPreviewName");
const githubPreviewRepos = document.getElementById("githubPreviewRepos");
const btnGithubOAuth = document.getElementById("btnGithubOAuth");

// LinkedIn Card
const fileLinkedin = document.getElementById("fileLinkedin");
const browseLinkedinBtn = document.getElementById("browseLinkedinBtn");
const dropzoneLinkedin = document.getElementById("dropzoneLinkedin");
const pillLinkedin = document.getElementById("pillLinkedin");
const nameLinkedin = document.getElementById("nameLinkedin");
const removeLinkedin = document.getElementById("removeLinkedin");
const chipLinkedin = document.getElementById("chipLinkedin");
const helpLinkedinBtn = document.getElementById("helpLinkedinBtn");
const helpLinkedinBox = document.getElementById("helpLinkedinBox");

// Tableau Card
const inputTableau = document.getElementById("inputTableau");
const chipTableau = document.getElementById("chipTableau");
const tableauPreview = document.getElementById("tableauPreview");
const tableauPreviewName = document.getElementById("tableauPreviewName");
const tableauPreviewVizzes = document.getElementById("tableauPreviewVizzes");

// Power BI Card
const inputPowerbi = document.getElementById("inputPowerbi");
const inputPowerbiReports = document.getElementById("inputPowerbiReports");
const inputPowerbiKpis = document.getElementById("inputPowerbiKpis");
const inputPowerbiSources = document.getElementById("inputPowerbiSources");
const inputPowerbiDax = document.getElementById("inputPowerbiDax");
const chipPowerbi = document.getElementById("chipPowerbi");
const btnPowerbiOAuth = document.getElementById("btnPowerbiOAuth");

// Sections
const intakeFolder = document.getElementById("intakeFolder");
const processing = document.getElementById("processing");
const processingLine = document.getElementById("processingLine");
const pipelineContainer = document.getElementById("pipelineContainer");
const errorCard = document.getElementById("errorCard");
const errorMessage = document.getElementById("errorMessage");
const errorRetry = document.getElementById("errorRetry");
const resultsSection = document.getElementById("results");

// Results Elements
const dynamicResultsTabs = document.getElementById("dynamicResultsTabs");
const subscoreBarsContainer = document.getElementById("subscoreBarsContainer");
const dynamicDetailViewsContainer = document.getElementById("dynamicDetailViewsContainer");
const dynamicFooter = document.getElementById("dynamicFooter");

// Case Number Initialization
caseNumber.textContent = `CASE No. SM-${Math.floor(100000 + Math.random() * 900000)}`;

/* ============================================================
   0. WIZARD STEP CONTROLLER & NAVIGATION
   ============================================================ */

let currentStep = 1;

const wizardSteps = [
  { step: 1, id: "stepScreen1", name: "RESUME", required: true },
  { step: 2, id: "stepScreen2", name: "GITHUB", required: true },
  { step: 3, id: "stepScreen3", name: "LINKEDIN", required: false },
  { step: 4, id: "stepScreen4", name: "TABLEAU", required: false },
  { step: 5, id: "stepScreen5", name: "POWER BI", required: false },
];

function goToStep(stepNum) {
  if (stepNum < 1 || stepNum > 5) return;
  currentStep = stepNum;
  updateWizardUI();
}

function updateProgressIndicator() {
  for (let i = 1; i <= 5; i++) {
    const stepEl = document.getElementById(`pStep${i}`);
    if (!stepEl) continue;
    stepEl.className = "wizard-progress__step";

    if (i < currentStep) {
      stepEl.classList.add("wizard-progress__step--completed");
    } else if (i === currentStep) {
      stepEl.classList.add("wizard-progress__step--active");
    } else {
      // Upcoming
      const isReq = (i === 1 || i === 2);
      if (isReq) {
        stepEl.classList.add("wizard-progress__step--upcoming-required");
      } else {
        stepEl.classList.add("wizard-progress__step--upcoming-optional");
      }
    }
  }
}

function updateWizardUI() {
  // Show active step screen, hide others
  wizardSteps.forEach((s) => {
    const el = document.getElementById(s.id);
    if (el) el.hidden = (s.step !== currentStep);
  });

  updateProgressIndicator();

  // Navigation Links / Buttons state
  if (currentStep === 1) {
    wizardBackBtn.style.display = "none";
  } else {
    wizardBackBtn.style.display = "inline-block";
  }

  if (currentStep <= 2) {
    wizardSkipBtn.style.display = "none";
  } else {
    wizardSkipBtn.style.display = "inline-block";
  }

  if (currentStep === 5) {
    evaluateBtn.textContent = "Evaluate Candidate";
  } else {
    evaluateBtn.textContent = "Next →";
  }

  // Next / Evaluate Button Enabled/Disabled rules per step
  if (currentStep === 1) {
    evaluateBtn.disabled = !connectedSources.resume;
  } else if (currentStep === 2) {
    evaluateBtn.disabled = !connectedSources.github;
  } else {
    // Optional steps (3, 4, 5) — Next/Evaluate is always clickable
    evaluateBtn.disabled = false;
  }

  updateLiveSourcesHint();
}

function updateLiveSourcesHint() {
  const connected = [];
  if (connectedSources.resume) connected.push("Resume");
  if (connectedSources.github) connected.push("GitHub");
  if (connectedSources.linkedin) connected.push("LinkedIn");
  if (connectedSources.tableau) connected.push("Tableau");
  if (connectedSources.powerbi) connected.push("Power BI");

  if (connected.length > 0) {
    liveSourcesHint.textContent = `${connected.length} of 5 sources connected — ${connected.join(", ")}`;
  } else {
    liveSourcesHint.textContent = `0 of 5 sources connected — connect a platform to evaluate.`;
  }
}

// Navigation Click Handlers
wizardBackBtn.addEventListener("click", () => {
  if (currentStep > 1) goToStep(currentStep - 1);
});

wizardSkipBtn.addEventListener("click", () => {
  if (currentStep < 5) {
    goToStep(currentStep + 1);
  } else if (currentStep === 5) {
    runMultiPlatformEvaluation();
  }
});

evaluateBtn.addEventListener("click", () => {
  if (currentStep < 5) {
    goToStep(currentStep + 1);
  } else {
    runMultiPlatformEvaluation();
  }
});

/* ============================================================
   1. INTAKE EVENT HANDLERS & STATE UPDATES
   ============================================================ */

// Resume Events
browseResumeBtn.addEventListener("click", () => fileResume.click());
fileResume.addEventListener("change", (e) => {
  if (e.target.files.length > 0) {
    connectedSources.resume = e.target.files[0];
    nameResume.textContent = connectedSources.resume.name;
    dropzoneResume.hidden = true;
    pillResume.hidden = false;
    updateConnectorState();
  }
});
removeResume.addEventListener("click", () => {
  connectedSources.resume = null;
  fileResume.value = "";
  pillResume.hidden = true;
  dropzoneResume.hidden = false;
  updateConnectorState();
});

// ---- GitHub: Real-time avatar preview ----
let githubDebounceTimer = null;
inputGithub.addEventListener("input", (e) => {
  const username = e.target.value.trim();
  connectedSources.github = username;
  githubPreview.hidden = true;

  clearTimeout(githubDebounceTimer);
  if (!username) {
    updateConnectorState();
    return;
  }
  githubDebounceTimer = setTimeout(() => fetchGithubPreview(username), 700);
  updateConnectorState();
});

if (btnGithubOAuth) {
  btnGithubOAuth.addEventListener("click", () => {
    if (!inputGithub.value) {
      inputGithub.value = "torvalds";
    }
    connectedSources.github = inputGithub.value.trim();
    fetchGithubPreview(connectedSources.github);
    updateConnectorState();
  });
}

async function fetchGithubPreview(username) {
  try {
    const resp = await fetch(`https://api.github.com/users/${encodeURIComponent(username)}`);
    if (!resp.ok) {
      githubPreview.hidden = true;
      return;
    }
    const data = await resp.json();
    githubAvatar.src = data.avatar_url || "";
    githubPreviewName.textContent = data.name || data.login;
    githubPreviewRepos.textContent = `${data.public_repos} public repos · ${data.followers} followers`;
    githubPreview.hidden = false;
    setChip(chipGithub, "✓ Verified", true);
  } catch (_) {
    githubPreview.hidden = true;
  }
}

// ---- LinkedIn Events ----
browseLinkedinBtn.addEventListener("click", () => fileLinkedin.click());
fileLinkedin.addEventListener("change", (e) => {
  if (e.target.files.length > 0) {
    connectedSources.linkedin = e.target.files[0];
    nameLinkedin.textContent = connectedSources.linkedin.name;
    dropzoneLinkedin.hidden = true;
    pillLinkedin.hidden = false;
    updateConnectorState();
  }
});
removeLinkedin.addEventListener("click", () => {
  connectedSources.linkedin = null;
  fileLinkedin.value = "";
  pillLinkedin.hidden = true;
  dropzoneLinkedin.hidden = false;
  updateConnectorState();
});
helpLinkedinBtn.addEventListener("click", () => {
  helpLinkedinBox.hidden = !helpLinkedinBox.hidden;
});

// ---- Tableau: Input + live preview via Tableau Public API ----
let tableauDebounceTimer = null;
inputTableau.addEventListener("input", (e) => {
  const username = e.target.value.trim();
  connectedSources.tableau = username;
  tableauPreview.hidden = true;

  clearTimeout(tableauDebounceTimer);
  if (!username) {
    updateConnectorState();
    return;
  }
  tableauDebounceTimer = setTimeout(() => fetchTableauPreview(username), 900);
  updateConnectorState();
});

async function fetchTableauPreview(username) {
  try {
    const resp = await fetch(
      `https://public.tableau.com/public/apis/workbooks?username=${encodeURIComponent(username)}&count=1&start=0`
    );
    if (!resp.ok) {
      tableauPreview.hidden = true;
      return;
    }
    const data = await resp.json();
    const wbList = Array.isArray(data) ? data : data.workbooks || [];
    tableauPreviewName.textContent = username;
    tableauPreviewVizzes.textContent = wbList.length > 0
      ? `${wbList.length >= 1 ? "Has published vizzes" : "No vizzes found"}`
      : "Profile found";
    tableauPreview.hidden = false;
    setChip(chipTableau, "✓ Found", true);
  } catch (_) {
    tableauPreview.hidden = true;
  }
}

// ---- Power BI: Structured form events ----
function updatePowerbiState() {
  const workspace = inputPowerbi ? inputPowerbi.value.trim() : "";
  connectedSources.powerbi = workspace;
  powerbiFields.report_names = inputPowerbiReports ? inputPowerbiReports.value.trim() : "";
  powerbiFields.kpis_tracked = inputPowerbiKpis ? inputPowerbiKpis.value.trim() : "";
  powerbiFields.data_sources = inputPowerbiSources ? inputPowerbiSources.value.trim() : "";
  powerbiFields.dax_level = inputPowerbiDax ? inputPowerbiDax.value : "intermediate";
  updateConnectorState();
}

if (btnPowerbiOAuth) {
  btnPowerbiOAuth.addEventListener("click", () => {
    if (!inputPowerbi.value) {
      inputPowerbi.value = "Enterprise Power BI Workspace";
    }
    connectedSources.powerbi = inputPowerbi.value.trim();
    updatePowerbiState();
  });
}

if (inputPowerbi) inputPowerbi.addEventListener("input", updatePowerbiState);
if (inputPowerbiReports) inputPowerbiReports.addEventListener("input", updatePowerbiState);
if (inputPowerbiKpis) inputPowerbiKpis.addEventListener("input", updatePowerbiState);
if (inputPowerbiSources) inputPowerbiSources.addEventListener("input", updatePowerbiState);
if (inputPowerbiDax) inputPowerbiDax.addEventListener("change", updatePowerbiState);

// Updates Chips & Wizard Step State
function updateConnectorState() {
  if (connectedSources.resume) {
    setChip(chipResume, "Connected", true);
  } else {
    setChip(chipResume, "Not connected", false);
  }

  if (connectedSources.github) {
    if (githubPreview && !githubPreview.hidden) {
      setChip(chipGithub, "✓ Verified", true);
    } else {
      setChip(chipGithub, "Connected", true);
    }
  } else {
    setChip(chipGithub, "Not connected", false);
  }

  if (connectedSources.linkedin) {
    setChip(chipLinkedin, "Connected", true);
  } else {
    setChip(chipLinkedin, "Not connected", false);
  }

  if (connectedSources.tableau) {
    if (tableauPreview && !tableauPreview.hidden) {
      setChip(chipTableau, "✓ Found", true);
    } else {
      setChip(chipTableau, "Connected", true);
    }
  } else {
    setChip(chipTableau, "Not connected", false);
  }

  if (connectedSources.powerbi) {
    setChip(chipPowerbi, "Self-Declared", true);
  } else {
    setChip(chipPowerbi, "Not connected", false);
  }

  updateWizardUI();
}

function setChip(el, text, isConnected) {
  el.textContent = text;
  if (isConnected) {
    el.className = "status-chip status-chip--connected";
  } else {
    el.className = "status-chip status-chip--unconnected";
  }
}

// Initial wizard step render on load
updateWizardUI();

/* ============================================================
   2. EVALUATION PIPELINE & DYNAMIC ANIMATED PROCESSING
   ============================================================ */

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function runMultiPlatformEvaluation() {
  intakeFolder.hidden = true;
  errorCard.hidden = true;
  processing.hidden = false;

  // Reset evaluation results
  evaluationResults = { resume: null, github: null, linkedin: null, tableau: null, powerbi: null, composite: null, recommendations: null };

  // Define dynamic stages based ONLY on platforms the user actually connected
  const stages = [];
  if (connectedSources.resume) {
    stages.push({ id: "resume", name: "Parsing resume PDF", subtext: "Extracting work history, skills & ATS layout structure" });
  }
  if (connectedSources.github) {
    stages.push({ id: "github", name: "Fetching GitHub activity", subtext: "Auditing public repositories, commit frequency & README completeness" });
  }
  if (connectedSources.linkedin) {
    stages.push({ id: "linkedin", name: "Auditing LinkedIn export", subtext: "Analyzing profile summary, experience history & recommendations" });
  }
  if (connectedSources.tableau) {
    stages.push({ id: "tableau", name: "Retrieving Tableau Public vizzes", subtext: "Inspecting published dashboards & visualization metadata" });
  }
  if (connectedSources.powerbi) {
    stages.push({ id: "powerbi", name: "Evaluating Power BI workspace", subtext: "Checking DAX complexity, KPI tracking & data model design" });
  }

  // Core systemic scoring stages
  stages.push({ id: "rag_rules", name: "Retrieving scoring rules", subtext: "Loading RAG domain knowledge base guidelines & rubrics" });
  stages.push({ id: "composite", name: "Generating composite verdict", subtext: "Weighting platform contributions and calculating overall score" });
  stages.push({ id: "recommendations", name: "Preparing candidate report", subtext: "Structuring skill gap analysis & actionable recommendations" });

  // Render initial pipeline stages HTML
  pipelineContainer.innerHTML = stages.map(s => `
    <div class="pipeline-stage" id="pStage_${s.id}">
      <div class="stage-icon-slot">
        <div class="stage-icon--upcoming"></div>
      </div>
      <div class="stage-info">
        <span class="stage-name">${s.name}</span>
        <span class="stage-subtext">${s.subtext}</span>
      </div>
    </div>
  `).join("");

  function setStageStatus(stageId, status) {
    const stageEl = document.getElementById(`pStage_${stageId}`);
    if (!stageEl) return;
    const iconSlot = stageEl.querySelector(".stage-icon-slot");
    stageEl.className = "pipeline-stage";

    if (status === "active") {
      stageEl.classList.add("pipeline-stage--active");
      iconSlot.innerHTML = `<div class="stage-icon--spinner"></div>`;
    } else if (status === "done") {
      stageEl.classList.add("pipeline-stage--done");
      iconSlot.innerHTML = `<div class="stage-icon--done">✓</div>`;
    } else {
      iconSlot.innerHTML = `<div class="stage-icon--upcoming"></div>`;
    }
  }

  try {
    // 1. Resume
    if (connectedSources.resume) {
      setStageStatus("resume", "active");
      processingLine.textContent = "Parsing resume document structure...";
      const fd = new FormData();
      fd.append("resume", connectedSources.resume);
      const res = await fetch(`${API_BASE}/api/analyze`, { method: "POST", body: fd });
      if (!res.ok) throw new Error("Resume parsing failed.");
      evaluationResults.resume = await res.json();
      await delay(500);
      setStageStatus("resume", "done");
    }

    // 2. GitHub
    if (connectedSources.github) {
      setStageStatus("github", "active");
      processingLine.textContent = "Fetching GitHub activity & README completeness...";
      const res = await fetch(`${API_BASE}/api/analyze/github`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: connectedSources.github }),
      });
      if (!res.ok) throw new Error("GitHub evaluation failed.");
      evaluationResults.github = await res.json();
      await delay(500);
      setStageStatus("github", "done");
    }

    // 3. LinkedIn
    if (connectedSources.linkedin) {
      setStageStatus("linkedin", "active");
      processingLine.textContent = "Auditing LinkedIn profile export headlines...";
      const fd = new FormData();
      fd.append("linkedin", connectedSources.linkedin);
      const res = await fetch(`${API_BASE}/api/analyze/linkedin`, { method: "POST", body: fd });
      if (!res.ok) throw new Error("LinkedIn evaluation failed.");
      evaluationResults.linkedin = await res.json();
      await delay(500);
      setStageStatus("linkedin", "done");
    }

    // 4. Tableau
    if (connectedSources.tableau) {
      setStageStatus("tableau", "active");
      processingLine.textContent = "Retrieving Tableau Public visualization data...";
      const res = await fetch(`${API_BASE}/api/analyze/tableau`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: connectedSources.tableau }),
      });
      if (!res.ok) throw new Error("Tableau evaluation failed.");
      evaluationResults.tableau = await res.json();
      await delay(500);
      setStageStatus("tableau", "done");
    }

    // 5. Power BI
    if (connectedSources.powerbi) {
      setStageStatus("powerbi", "active");
      processingLine.textContent = "Evaluating Power BI workspace best practices...";
      const res = await fetch(`${API_BASE}/api/analyze/powerbi`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          workspace: connectedSources.powerbi,
          report_names: powerbiFields.report_names,
          kpis_tracked: powerbiFields.kpis_tracked,
          data_sources: powerbiFields.data_sources,
          dax_level: powerbiFields.dax_level,
        }),
      });
      if (!res.ok) throw new Error("Power BI evaluation failed.");
      evaluationResults.powerbi = await res.json();
      await delay(500);
      setStageStatus("powerbi", "done");
    }

    // RAG Rules Stage
    setStageStatus("rag_rules", "active");
    processingLine.textContent = "Retrieving RAG rules & rubric guidelines...";
    await delay(500);
    setStageStatus("rag_rules", "done");

    // Composite Stage
    setStageStatus("composite", "active");
    processingLine.textContent = "Calculating composite portfolio score...";
    const compRes = await fetch(`${API_BASE}/api/analyze/composite`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        resume_verdict: evaluationResults.resume,
        github_verdict: evaluationResults.github,
        linkedin_verdict: evaluationResults.linkedin,
        tableau_verdict: evaluationResults.tableau,
        powerbi_verdict: evaluationResults.powerbi,
      }),
    });
    evaluationResults.composite = await compRes.json();
    await delay(400);
    setStageStatus("composite", "done");

    // Recommendations Stage
    setStageStatus("recommendations", "active");
    processingLine.textContent = "Preparing candidate report & recommendations...";
    const targetRole = document.getElementById("targetRole").value.trim() || "Software Engineer";
    const aggregatedText = JSON.stringify(evaluationResults);
    const recRes = await fetch(`${API_BASE}/api/recommendations`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ target_role: targetRole, candidate_text: aggregatedText }),
    });
    evaluationResults.recommendations = await recRes.json();
    await delay(400);
    setStageStatus("recommendations", "done");

    await delay(300);
    processing.hidden = true;
    renderResultsView();
  } catch (err) {
    processing.hidden = true;
    showError(err.message);
  }
}

/* ============================================================
   3. RESULTS RENDERING — COMPOSITE-FIRST & DRILL-DOWN TABS
   ============================================================ */

/**
 * Builds the full "Extracted Profile" HTML panel from the LLM-returned
 * extracted_profile object merged with regex/annotation parsed links.
 */
function buildExtractedProfileView(ep, res = {}) {
  const name = ep.candidate_name || 'Candidate';
  const stage = res.candidate_stage || {};
  const eligibleRoles = res.eligible_roles || [];
  const trending = res.market_trending_roles || {};
  const opps = res.open_opportunities || {};
  const rawText = (res._meta && res._meta.raw_text) || '';

  // --- Education ---
  const eduList = (ep.education || []);
  const eduHTML = eduList.length
    ? eduList.map(e => `
        <div class="edu-entry">
          <div class="edu-entry__institution">🎓 ${e.institution || '—'}</div>
          <div class="edu-entry__degree">${e.degree || ''}</div>
          ${e.year ? `<div class="edu-entry__year">📅 ${e.year}</div>` : ''}
        </div>`).join('')
    : `<p style="color:var(--ink-soft);font-size:13px;">No education info detected.</p>`;

  // --- Skills ---
  const skillsObj = ep.skills_by_category || {};
  const skillsHTML = Object.entries(skillsObj).length
    ? Object.entries(skillsObj).map(([cat, items]) => `
        <div class="skills-category-block">
          <div class="skills-category-title">${cat}</div>
          <div class="skills-tags">
            ${(items || []).map(s => `<span class="skill-tag">${s}</span>`).join('')}
          </div>
        </div>`).join('')
    : `<p style="color:var(--ink-soft);font-size:13px;">No skills detected.</p>`;

  // --- Work Experience ---
  const expList = (ep.work_experience || []);
  const expHTML = expList.length
    ? expList.map(e => `
        <div class="exp-entry">
          <div class="exp-entry__role">💼 ${e.role || 'Role not specified'}</div>
          <div class="exp-entry__company-duration">${[e.company, e.duration].filter(Boolean).join(' · ')}</div>
          ${e.key_responsibilities ? `<div class="exp-entry__responsibilities">${e.key_responsibilities}</div>` : ''}
        </div>`).join('')
    : `<p style="color:var(--ink-soft);font-size:13px;">No work experience detected.</p>`;

  // --- Projects ---
  const projList = (ep.projects || []);
  const projHTML = projList.length
    ? projList.map(p => `
        <div class="project-entry">
          <div class="project-entry__title">🚀 ${p.title || 'Untitled Project'}</div>
          ${p.based_on ? `<span class="project-entry__tech">⚙️ ${p.based_on}</span>` : ''}
          ${p.description ? `<div class="project-entry__description">${p.description}</div>` : ''}
        </div>`).join('')
    : `<p style="color:var(--ink-soft);font-size:13px;">No projects detected.</p>`;

  // --- Achievements ---
  const achList = (ep.achievements || []);
  const achHTML = achList.length
    ? achList.map(a => `<div class="achievement-pill">${a}</div>`).join('')
    : `<p style="color:var(--ink-soft);font-size:13px;">No achievements detected.</p>`;

  // --- Links ---
  const links = ep.extracted_links || {};
  const liChips = (arr, icon) => (arr || [])
    .filter(u => u && !u.startsWith('<') && u.startsWith('http'))
    .map(u => `<a class="link-chip" href="${u}" target="_blank" rel="noopener">${icon} ${u}</a>`)
    .join('');

  const liHtml = liChips(links.linkedin, '🔗 LinkedIn');
  const ghHtml = liChips(links.github, '🐙 GitHub');
  const otHtml = liChips(links.portfolio_and_others, '🌐');
  const anyLinks = liHtml || ghHtml || otHtml;

  const linksHTML = anyLinks
    ? `
      ${liHtml ? `<div><div class="link-group-label">LinkedIn</div>${liHtml}</div>` : ''}
      ${ghHtml ? `<div><div class="link-group-label">GitHub</div>${ghHtml}</div>` : ''}
      ${otHtml ? `<div><div class="link-group-label">Portfolio & Other</div>${otHtml}</div>` : ''}`
    : `<p style="color:var(--ink-soft);font-size:13px;">No links detected in the resume.</p>`;

  // Stage Badge HTML
  const stageBadgeHTML = stage.stage
    ? `<span class="stage-badge stage-badge--${stage.stage.toLowerCase()}" style="margin-left:8px; padding:3px 8px; border-radius:12px; font-size:11px; font-weight:600; text-transform:uppercase; background:${stage.stage === 'student' ? '#e0f2fe; color:#0369a1;' : '#dcfce7; color:#15803d;'}">🎓 ${stage.stage} (${stage.confidence || 'medium'} conf)</span>`
    : '';

  // Eligible Roles HTML
  const eligibleHTML = eligibleRoles.length
    ? `<div class="eligible-roles-grid" style="display:grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap:12px; margin-top:8px;">
        ${eligibleRoles.map(r => `
          <div class="role-card" style="background:var(--bg-card, #ffffff); border:1px solid var(--border-subtle, #e2e8f0); border-radius:8px; padding:12px;">
            <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
              <strong style="font-size:14px;">${r.role}</strong>
              <span style="font-size:12px; font-weight:600; color:var(--accent-blue, #2563eb);">${r.match_percentage}% Fit</span>
            </div>
            <div style="background:#e2e8f0; height:6px; border-radius:3px; overflow:hidden; margin-bottom:8px;">
              <div style="background:var(--accent-blue, #2563eb); height:100%; width:${r.match_percentage}%;"></div>
            </div>
            <div style="font-size:12px; margin-bottom:4px;"><strong>Matched:</strong> ${(r.matched_skills || []).map(s => `<span class="skill-tag" style="background:#dcfce7; color:#166534; margin:2px;">${s}</span>`).join('') || '<em style="color:var(--ink-soft)">None</em>'}</div>
            <div style="font-size:12px;"><strong>Missing:</strong> ${(r.missing_skills || []).map(s => `<span class="skill-tag" style="background:#fee2e2; color:#991b1b; margin:2px;">${s}</span>`).join('') || '<em style="color:var(--ink-soft)">None</em>'}</div>
          </div>
        `).join('')}
      </div>`
    : `<p style="color:var(--ink-soft);font-size:13px;">No role ranking available.</p>`;

  // Market Trending Roles HTML
  const trendingHTML = `
    ${trending.summary ? `<p style="font-size:13px; line-height:1.5; margin-bottom:8px;">${trending.summary}</p>` : ''}
    ${trending.fallback_list && trending.fallback_list.length ? `
      <ul style="margin:0; padding-left:18px; font-size:13px; color:var(--ink-base);">
        ${trending.fallback_list.map(t => `<li style="margin-bottom:4px;"><strong>${t.role}:</strong> ${t.why_trending}</li>`).join('')}
      </ul>
    ` : ''}
    ${trending.sources && trending.sources.length ? `
      <div style="font-size:12px; color:var(--ink-soft); margin-top:8px;">
        <strong>Sources:</strong> ${trending.sources.map(s => `<a href="${s.url}" target="_blank" rel="noopener" style="margin-right:8px; color:var(--accent-blue, #2563eb);">${s.title || s.url}</a>`).join('')}
      </div>
    ` : ''}`;

  // Open Opportunities HTML
  const oppsTypeLabel = opps.posting_type === 'internship' ? 'Internships' : 'Jobs';
  const oppsHTML = `
    ${opps.note ? `<div style="padding:8px 12px; background:#fffbeb; border:1px solid #fef08a; border-radius:6px; color:#854d0e; font-size:13px; margin-bottom:10px;">⚠️ ${opps.note}</div>` : ''}
    ${opps.summary ? `<p style="font-size:13px; line-height:1.5; margin-bottom:10px;">${opps.summary}</p>` : ''}
    <div style="display:grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap:12px;">
      ${(opps.listings || []).length ? opps.listings.map(l => `
        <div style="background:var(--bg-card, #ffffff); border:1px solid var(--border-subtle, #e2e8f0); border-radius:8px; padding:12px; display:flex; flex-direction:column; justify-content:space-between;">
          <div>
            <a href="${l.url}" target="_blank" rel="noopener" style="font-weight:600; font-size:13px; color:var(--accent-blue, #2563eb); text-decoration:none; display:block; margin-bottom:4px;">🔗 ${l.title}</a>
            <p style="font-size:12px; color:var(--ink-soft, #64748b); margin:0 0 10px 0; line-height:1.4;">${l.snippet}</p>
          </div>
          <a href="${l.url}" target="_blank" rel="noopener" style="display:inline-block; align-self:flex-start; padding:4px 10px; background:#e0f2fe; color:#0369a1; border-radius:4px; font-size:12px; font-weight:600; text-decoration:none;">Apply Now ↗</a>
        </div>
      `).join('') : '<p style="color:var(--ink-soft);font-size:13px;">No live postings returned or API key missing.</p>'}
    </div>`;

  return `
    <div class="platform-view" id="viewExtractedProfile" hidden>

      <!-- Header banner -->
      <div class="profile-extract-header">
        <div class="profile-extract-header__icon">📄</div>
        <div class="profile-extract-header__info">
          <div class="profile-extract-header__name">${name} ${stageBadgeHTML}</div>
          <div class="profile-extract-header__sub">${stage.signal ? `Signal: ${stage.signal} • ` : ''}Extracted directly from your resume PDF — verify accuracy below</div>
        </div>
      </div>

      <!-- Education + Skills side by side -->
      <div class="extract-grid">

        <!-- Education -->
        <div class="card">
          <p class="profile-section-label">Education</p>
          ${eduHTML}
        </div>

        <!-- Skills -->
        <div class="card">
          <p class="profile-section-label">Skills by Category</p>
          ${skillsHTML}
        </div>

      </div>

      <!-- Work Experience (full width) -->
      <div class="card" style="margin-bottom:var(--space-2);">
        <p class="profile-section-label">Work Experience</p>
        ${expHTML}
      </div>

      <!-- Projects (full width) -->
      <div class="card" style="margin-bottom:var(--space-2);">
        <p class="profile-section-label">Projects & Tech Stack</p>
        ${projHTML}
      </div>

      <!-- Achievements + Links side by side -->
      <div class="extract-grid" style="margin-bottom:var(--space-2);">

        <!-- Achievements -->
        <div class="card">
          <p class="profile-section-label">Key Achievements</p>
          ${achHTML}
        </div>

        <!-- Links -->
        <div class="card">
          <p class="profile-section-label">Extracted Links</p>
          <div class="links-section">${linksHTML}</div>
        </div>

      </div>

      <!-- Eligible Roles (full width) -->
      <div class="card" style="margin-bottom:var(--space-2);">
        <p class="profile-section-label">🎯 Eligible Job Roles (Ranked by Skill Fit)</p>
        ${eligibleHTML}
      </div>

      <!-- Market Trending Roles (full width) -->
      <div class="card" style="margin-bottom:var(--space-2);">
        <p class="profile-section-label">📈 Market Trending Roles (Live Market Insights)</p>
        ${trendingHTML}
      </div>

      <!-- Open Opportunities (full width) -->
      <div class="card" style="margin-bottom:var(--space-2);">
        <p class="profile-section-label">💼 Open ${oppsTypeLabel} (Live Web Search)</p>
        ${oppsHTML}
      </div>

      <!-- Collapsible Extracted Raw Resume Text -->
      <div class="card" style="margin-top:var(--space-2);">
        <details style="cursor:pointer;">
          <summary class="profile-section-label" style="display:list-item;">🔍 Extracted Raw Resume Text (Click to inspect)</summary>
          <pre style="white-space:pre-wrap; word-break:break-word; background:var(--bg-subtle, #f8fafc); padding:12px; border-radius:6px; font-size:12px; color:var(--ink-base); max-height:300px; overflow-y:auto; margin-top:8px;">${rawText || 'No raw text available.'}</pre>
        </details>
      </div>

    </div>`;
}

/* ============================================================
   3. RESULTS RENDERING — COMPOSITE-FIRST & DRILL-DOWN TABS
   ============================================================ */

/**
 * Builds the full "Extracted Profile" HTML panel from the LLM-returned
 * extracted_profile object merged with regex/annotation parsed links.
 */


function renderResultsView() {
  resultsSection.hidden = false;

  const composite = evaluationResults.composite;
  const score = composite.composite_score || 0;

  // Stamp verdict
  document.getElementById("scoreNumber").textContent = score;
  const dialFill = document.getElementById("dialFill");
  dialFill.style.strokeDashoffset = 251 - (251 * score) / 100;

  const stamp = document.getElementById("stamp");
  const stampText = document.getElementById("stampText");
  if (score >= 80) {
    stamp.className = "stamp stamp--green";
    stampText.textContent = "LIKELY ACCEPTED";
  } else if (score >= 50) {
    stamp.className = "stamp stamp--amber";
    stampText.textContent = "BORDERLINE";
  } else {
    stamp.className = "stamp stamp--red";
    stampText.textContent = "LIKELY REJECTED";
  }
  document.getElementById("verdictReason").textContent = `Evaluated across ${composite.connected_platforms_count} connected platforms. Composite Audit Score: ${score}/100.`;

  // Render Horizontal Sub-Score Contribution Bars sitting under dial
  subscoreBarsContainer.innerHTML = "";
  const breakdowns = composite.platform_breakdowns || {};
  for (const [platformKey, info] of Object.entries(breakdowns)) {
    const pScore = info.score || 0;
    subscoreBarsContainer.innerHTML += `
      <div class="subscore-row">
        <div class="subscore-label">
          <span class="subscore-name">${platformKey.toUpperCase()}</span>
          <span class="subscore-val">${pScore}/100</span>
        </div>
        <div class="subscore-track">
          <div class="subscore-fill" style="width: ${pScore}%;"></div>
        </div>
      </div>
    `;
  }

  // Generate DYNAMIC Result Navigation Tabs (Only connected platforms!)
  dynamicResultsTabs.innerHTML = `<button class="p-tab active" data-target="viewComposite">Composite Summary</button>`;

  if (evaluationResults.resume) dynamicResultsTabs.innerHTML += `<button class="p-tab" data-target="viewExtractedProfile">📋 Extracted Profile</button>`;
  if (evaluationResults.resume) dynamicResultsTabs.innerHTML += `<button class="p-tab" data-target="viewResume">Resume Score</button>`;
  if (evaluationResults.github) dynamicResultsTabs.innerHTML += `<button class="p-tab" data-target="viewGithub">GitHub Audit</button>`;
  if (evaluationResults.linkedin) dynamicResultsTabs.innerHTML += `<button class="p-tab" data-target="viewLinkedin">LinkedIn Audit</button>`;
  if (evaluationResults.tableau) dynamicResultsTabs.innerHTML += `<button class="p-tab" data-target="viewTableau">Tableau Audit</button>`;
  if (evaluationResults.powerbi) dynamicResultsTabs.innerHTML += `<button class="p-tab" data-target="viewPowerbi">Power BI Audit</button>`;
  dynamicResultsTabs.innerHTML += `<button class="p-tab" data-target="viewRecommendations">Recommendations & Gaps</button>`;

  // Build Dynamic Detail Views Container
  dynamicDetailViewsContainer.innerHTML = "";

  // Extracted Profile View
  if (evaluationResults.resume) {
    const res = evaluationResults.resume;
    const ep = res.extracted_profile || {};
    dynamicDetailViewsContainer.innerHTML += buildExtractedProfileView(ep, res);
  }

  // Resume View
  if (evaluationResults.resume) {
    const res = evaluationResults.resume;
    dynamicDetailViewsContainer.innerHTML += `
      <div class="platform-view" id="viewResume" hidden>
        <div class="card card--wide">
          <div class="card__tab">RESUME ATS & STRUCTURAL AUDIT</div>
          <div class="ats__score">${res.ats_compatibility?.score || 0}<span>/100</span></div>
          <ul class="priority-list">${(res.top_3_priority_fixes || []).map(f => `<li>${f}</li>`).join("")}</ul>
        </div>
        <div class="grid grid--two">
          <div class="card card--green">
            <div class="card__tab card__tab--green">STRENGTHS</div>
            <ul class="strengths">${(res.strengths || []).map(s => `<li><strong>${s.point}</strong> — <em>${s.why_it_matters}</em>${formatCitation(s.rule_citation)}</li>`).join("")}</ul>
          </div>
          <div class="card card--red">
            <div class="card__tab card__tab--red">FLAGGED ISSUES</div>
            <ul class="flaws">${(res.flaws || []).map(f => `<li><span class="badge badge--${(f.severity||'minor').toLowerCase()}">${f.severity}</span> <strong>${f.issue}</strong><br><small>Fix: ${f.fix}</small>${formatCitation(f.rule_citation)}</li>`).join("")}</ul>
          </div>
        </div>
      </div>
    `;
  }

  // GitHub View
  if (evaluationResults.github) {
    const gh = evaluationResults.github;
    dynamicDetailViewsContainer.innerHTML += `
      <div class="platform-view" id="viewGithub" hidden>
        <div class="card card--wide">
          <div class="card__tab">GITHUB PORTFOLIO AUDIT</div>
          <div class="github-metrics-grid">
            <div class="metric-box"><span>Public Repos</span><strong>${gh._meta?.total_repos || 0}</strong></div>
            <div class="metric-box"><span>Original Repos</span><strong>${gh._meta?.original_repos || 0}</strong></div>
            <div class="metric-box"><span>README Completeness</span><strong>${Math.round((gh._meta?.readme_completeness || 0) * 100)}%</strong></div>
          </div>
        </div>
        <div class="grid grid--two">
          <div class="card card--green">
            <div class="card__tab card__tab--green">GITHUB STRENGTHS</div>
            <ul class="strengths">${(gh.strengths || []).map(s => `<li><strong>${s.point}</strong> — ${s.why_it_matters}${formatCitation(s.rule_citation)}</li>`).join("")}</ul>
          </div>
          <div class="card card--red">
            <div class="card__tab card__tab--red">GITHUB RED FLAGS</div>
            <ul class="flaws">${(gh.flaws || []).map(f => `<li><span class="badge badge--${(f.severity||'minor').toLowerCase()}">${f.severity}</span> <strong>${f.issue}</strong><br><small>Fix: ${f.fix}</small>${formatCitation(f.rule_citation)}</li>`).join("")}</ul>
          </div>
        </div>
      </div>
    `;
  }

  // LinkedIn View
  if (evaluationResults.linkedin) {
    const li = evaluationResults.linkedin;
    dynamicDetailViewsContainer.innerHTML += `
      <div class="platform-view" id="viewLinkedin" hidden>
        <div class="card card--wide">
          <div class="card__tab">LINKEDIN EXPORT AUDIT</div>
          <p><strong>Candidate:</strong> ${li._meta?.name} | <strong>Headline:</strong> "${li._meta?.headline}"</p>
        </div>
        <div class="grid grid--two">
          <div class="card card--green">
            <div class="card__tab card__tab--green">LINKEDIN STRENGTHS</div>
            <ul class="strengths">${(li.strengths || []).map(s => `<li><strong>${s.point}</strong> — ${s.why_it_matters}${formatCitation(s.rule_citation)}</li>`).join("")}</ul>
          </div>
          <div class="card card--red">
            <div class="card__tab card__tab--red">PROFILE GAPS</div>
            <ul class="flaws">${(li.flaws || []).map(f => `<li><span class="badge badge--${(f.severity||'minor').toLowerCase()}">${f.severity}</span> <strong>${f.issue}</strong><br><small>Fix: ${f.fix}</small>${formatCitation(f.rule_citation)}</li>`).join("")}</ul>
          </div>
        </div>
      </div>
    `;
  }

  // Tableau View
  if (evaluationResults.tableau) {
    const tb = evaluationResults.tableau;
    dynamicDetailViewsContainer.innerHTML += `
      <div class="platform-view" id="viewTableau" hidden>
        <div class="card card--wide">
          <div class="card__tab">TABLEAU PUBLIC AUDIT</div>
          <p>${tb.verdict_reason}</p>
          <ul class="strengths">${(tb.strengths || []).map(s => `<li><strong>${s.point}</strong>${formatCitation(s.rule_citation)}</li>`).join("")}</ul>
        </div>
      </div>
    `;
  }

  // Power BI View
  if (evaluationResults.powerbi) {
    const pb = evaluationResults.powerbi;
    dynamicDetailViewsContainer.innerHTML += `
      <div class="platform-view" id="viewPowerbi" hidden>
        <div class="card card--wide">
          <div class="card__tab">POWER BI SERVICE AUDIT</div>
          <p>${pb.verdict_reason}</p>
          <ul class="strengths">${(pb.strengths || []).map(s => `<li><strong>${s.point}</strong>${formatCitation(s.rule_citation)}</li>`).join("")}</ul>
        </div>
      </div>
    `;
  }

  // Recommendations View
  const recs = evaluationResults.recommendations;
  dynamicDetailViewsContainer.innerHTML += `
    <div class="platform-view" id="viewRecommendations" hidden>
      <div class="card card--wide">
        <div class="card__tab">TARGET ROLE SKILL GAP ANALYSIS</div>
        <p><strong>Target Role:</strong> ${recs.target_role} (${recs.match_percentage}% Skill Alignment)</p>
        <p><strong>Missing Skills:</strong> <span style="color: #b91c1c;">${recs.missing_skills.join(", ") || "None"}</span></p>
      </div>
      <div class="card card--wide">
        <div class="card__tab">EVIDENCE-BASED RECOMMENDATIONS</div>
        <ul class="priority-list">
          ${(recs.personalized_recommendations || []).map(r => `
            <li>
              <span class="source-pill">[via Candidate Evaluation]</span>
              <strong>Bridge Skill Gap: ${r.gap}</strong><br>${r.action_item}<br>
              <em>Recommended SMARRTIF Track: ${r.smarrtif_service_suggestion}</em>
            </li>
          `).join("")}
        </ul>
      </div>
    </div>
  `;

  // Attach Result Tab Switcher Handlers
  const tabButtons = dynamicResultsTabs.querySelectorAll(".p-tab");
  tabButtons.forEach(btn => {
    btn.addEventListener("click", () => {
      tabButtons.forEach(b => b.classList.remove("active"));
      document.getElementById("viewComposite").hidden = true;
      document.querySelectorAll(".platform-view").forEach(v => v.hidden = true);

      btn.classList.add("active");
      const targetId = btn.getAttribute("data-target");
      const targetView = document.getElementById(targetId);
      if (targetView) targetView.hidden = false;
    });
  });

  // Footer metadata
  const activeNames = Object.keys(breakdowns).map(k => k.toUpperCase()).join(", ");
  dynamicFooter.textContent = `SMARRTIF CV Analyzer v2.0 — Evaluated: ${activeNames}. Stored audit profiles obey 30-day data retention policy.`;
  document.getElementById("evidenceTag").textContent = `Audited using SMARRTIF RAG Pipeline across ${composite.connected_platforms_count} connected platform exhibits.`;
}

function formatCitation(cit) {
  if (!cit) return "";
  return `<div class="rule-citation">📜 ${cit}</div>`;
}

function showError(msg) {
  resultsSection.hidden = true;
  processing.hidden = true;
  intakeFolder.hidden = true;
  errorCard.hidden = false;
  errorMessage.textContent = msg;
}

errorRetry.addEventListener("click", () => {
  errorCard.hidden = true;
  intakeFolder.hidden = false;
  goToStep(1);
});

document.getElementById("startOverBtn").addEventListener("click", () => {
  resultsSection.hidden = true;
  intakeFolder.hidden = false;
  goToStep(1);
});
