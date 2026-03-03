/* HPC Job Dashboard – frontend logic */
(function () {
  "use strict";

  let allJobs = [];
  let serverStatus = {};
  let sortCol = "server";
  let sortAsc = true;
  let pollTimer = null;
  const POLL_INTERVAL = 5000; // 5 seconds

  // DOM refs
  const tbody = document.getElementById("job-tbody");
  const serverBar = document.getElementById("server-bar");
  const lastUpdateEl = document.getElementById("last-update");
  const summaryEl = document.getElementById("summary");
  const filterServer = document.getElementById("filter-server");
  const filterStatus = document.getElementById("filter-status");
  const searchInput = document.getElementById("search");
  const autoRefresh = document.getElementById("auto-refresh");
  const btnRefresh = document.getElementById("btn-refresh");

  // ------------------------------------------------------------------
  // Data fetching
  // ------------------------------------------------------------------
  function fetchAll() {
    Promise.all([
      fetch("/api/jobs").then((r) => r.json()),
      fetch("/api/servers").then((r) => r.json()),
    ])
      .then(([jobData, srvData]) => {
        allJobs = jobData.jobs || [];
        serverStatus = srvData.servers || {};
        const ts = jobData.last_update || srvData.last_update;
        if (ts) lastUpdateEl.textContent = "Updated: " + ts;
        updateServerFilter();
        renderServerBar();
        renderTable();
        renderSummary();
      })
      .catch((err) => console.error("Fetch error:", err));
  }

  // ------------------------------------------------------------------
  // Polling
  // ------------------------------------------------------------------
  function startPolling() {
    stopPolling();
    pollTimer = setInterval(fetchAll, POLL_INTERVAL);
  }

  function stopPolling() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
  }

  // ------------------------------------------------------------------
  // Server bar
  // ------------------------------------------------------------------
  function renderServerBar() {
    const names = Object.keys(serverStatus);
    if (names.length === 0) {
      serverBar.innerHTML = '<span class="muted">Polling servers... please wait</span>';
      return;
    }
    serverBar.innerHTML = names
      .map((name) => {
        const s = serverStatus[name];
        const cls = s.online ? "online" : "offline";
        const label = s.online
          ? `${name} (${s.scheduler.toUpperCase()}) \u2013 ${s.job_count} jobs`
          : `${name}: offline`;
        const title = s.error ? `Error: ${s.error}` : "";
        return `<span class="server-badge ${cls}" title="${esc(title)}"><span class="dot"></span>${esc(label)}</span>`;
      })
      .join("");
  }

  // ------------------------------------------------------------------
  // Server filter options
  // ------------------------------------------------------------------
  function updateServerFilter() {
    const servers = [...new Set(allJobs.map((j) => j.server))].sort();
    const current = filterServer.value;
    filterServer.innerHTML = '<option value="">All Servers</option>';
    servers.forEach((s) => {
      const opt = document.createElement("option");
      opt.value = s;
      opt.textContent = s;
      filterServer.appendChild(opt);
    });
    filterServer.value = current;
  }

  // ------------------------------------------------------------------
  // Table rendering
  // ------------------------------------------------------------------
  function getFilteredJobs() {
    const srv = filterServer.value;
    const sts = filterStatus.value;
    const q = searchInput.value.toLowerCase().trim();
    return allJobs.filter((j) => {
      if (srv && j.server !== srv) return false;
      if (sts && j.status !== sts) return false;
      if (q) {
        const hay = [j.server, j.job_id, j.name, j.status, j.queue, j.working_dir]
          .join(" ")
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }

  function sortJobs(jobs) {
    const col = sortCol;
    return jobs.slice().sort((a, b) => {
      let va = a[col] ?? "";
      let vb = b[col] ?? "";
      if (col === "cores") {
        va = Number(va) || 0;
        vb = Number(vb) || 0;
      } else {
        va = String(va).toLowerCase();
        vb = String(vb).toLowerCase();
      }
      if (va < vb) return sortAsc ? -1 : 1;
      if (va > vb) return sortAsc ? 1 : -1;
      return 0;
    });
  }

  function renderTable() {
    const jobs = sortJobs(getFilteredJobs());
    if (jobs.length === 0) {
      tbody.innerHTML =
        '<tr><td colspan="9" class="muted center">No jobs found</td></tr>';
      return;
    }
    tbody.innerHTML = jobs
      .map(
        (j) => `<tr>
        <td>${esc(j.server)}</td>
        <td>${esc(j.job_id)}</td>
        <td title="${esc(j.name)}">${esc(j.name)}</td>
        <td><span class="status-badge status-${j.status}">${esc(j.raw_status)}</span></td>
        <td>${esc(j.queue)}</td>
        <td title="${esc(j.node_list)}">${esc(j.node_list)}</td>
        <td>${j.cores || ""}</td>
        <td>${esc(j.wall_time)}</td>
        <td><span class="copy-dir" title="Click to copy" onclick="copyDir(this)">${esc(j.working_dir)}</span></td>
      </tr>`
      )
      .join("");
  }

  // ------------------------------------------------------------------
  // Summary
  // ------------------------------------------------------------------
  function renderSummary() {
    const jobs = getFilteredJobs();
    const counts = {};
    jobs.forEach((j) => {
      counts[j.status] = (counts[j.status] || 0) + 1;
    });
    const parts = [];
    if (counts.running) parts.push(`${counts.running} running`);
    if (counts.pending) parts.push(`${counts.pending} pending`);
    if (counts.held) parts.push(`${counts.held} held`);
    if (counts.error) parts.push(`${counts.error} error`);
    if (counts.completed) parts.push(`${counts.completed} completed`);
    summaryEl.textContent = parts.length
      ? `${parts.join(", ")}  \u2014  Total: ${jobs.length} jobs`
      : "No jobs";
  }

  // ------------------------------------------------------------------
  // Sorting
  // ------------------------------------------------------------------
  document.querySelectorAll("th.sortable").forEach((th) => {
    th.addEventListener("click", () => {
      const col = th.dataset.sort;
      if (sortCol === col) {
        sortAsc = !sortAsc;
      } else {
        sortCol = col;
        sortAsc = true;
      }
      document.querySelectorAll("th.sortable").forEach((h) => {
        h.classList.remove("sort-asc", "sort-desc");
      });
      th.classList.add(sortAsc ? "sort-asc" : "sort-desc");
      renderTable();
    });
  });

  // ------------------------------------------------------------------
  // Filters & search
  // ------------------------------------------------------------------
  filterServer.addEventListener("change", () => { renderTable(); renderSummary(); });
  filterStatus.addEventListener("change", () => { renderTable(); renderSummary(); });
  searchInput.addEventListener("input", () => { renderTable(); renderSummary(); });

  // ------------------------------------------------------------------
  // Auto-refresh toggle
  // ------------------------------------------------------------------
  autoRefresh.addEventListener("change", () => {
    if (autoRefresh.checked) {
      startPolling();
    } else {
      stopPolling();
    }
  });

  btnRefresh.addEventListener("click", fetchAll);

  // ------------------------------------------------------------------
  // Copy working dir
  // ------------------------------------------------------------------
  window.copyDir = function (el) {
    const text = el.textContent;
    navigator.clipboard.writeText(text).then(() => {
      const orig = el.textContent;
      el.textContent = "Copied!";
      setTimeout(() => { el.textContent = orig; }, 1000);
    });
  };

  // ------------------------------------------------------------------
  // Utils
  // ------------------------------------------------------------------
  function esc(s) {
    if (!s) return "";
    const d = document.createElement("div");
    d.textContent = String(s);
    return d.innerHTML;
  }

  // ------------------------------------------------------------------
  // Init
  // ------------------------------------------------------------------
  fetchAll();
  startPolling();
})();
