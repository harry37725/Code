import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Bot, Check, ChevronRight, Circle, LoaderCircle, Play, Send, Terminal } from "lucide-react";
import "./styles.css";

const agents = [
  ["Supervisor", "planning"],
  ["Requirements", "analysis"],
  ["Architect", "design"],
  ["Planner", "tasks"],
  ["Developer", "code"],
  ["Tester", "validation"],
  ["Reviewer", "quality"],
];

function App() {
  const [prompt, setPrompt] = useState("");
  const [approvalFeedback, setApprovalFeedback] = useState("");
  const [project, setProject] = useState(null);
  const [activeView, setActiveView] = useState("workspace");
  const [projects, setProjects] = useState([]);
  const [activity, setActivity] = useState([]);
  const [config, setConfig] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    fetch("/api/config")
      .then((response) => {
        if (!response.ok) throw new Error("Could not load LLM configuration");
        return response.json();
      })
      .then(setConfig)
      .catch((err) => setError(err.message));
  }, []);

  useEffect(() => {
    const projectId = project?.project_id;
    if (!projectId) return undefined;
    let fallbackTimer;
    let active = true;
    const refreshProject = async () => {
      const response = await fetch(`/api/projects/${projectId}`);
      if (!response.ok) throw new Error(await response.text());
      const updated = await response.json();
      if (active) setProject(updated);
      return updated;
    };
    const events = new EventSource(`/api/projects/${projectId}/events`);
    const onEvent = () => {
      refreshProject().catch((err) => setError(err.message));
    };
    const startPolling = () => {
      if (fallbackTimer) return;
      fallbackTimer = window.setInterval(async () => {
        try {
          const [updated, activityResponse] = await Promise.all([
            refreshProject(),
            fetch("/api/activity"),
          ]);
          if (activityResponse.ok && active) setActivity(await activityResponse.json());
          if (["completed", "failed", "rejected"].includes(updated.status)) {
            window.clearInterval(fallbackTimer);
          }
        } catch (err) {
          if (active) setError(err.message);
        }
      }, 1500);
    };
    events.onmessage = onEvent;
    events.addEventListener("done", onEvent);
    events.onerror = () => {
      events.close();
      startPolling();
    };
    return () => {
      active = false;
      events.close();
      if (fallbackTimer) window.clearInterval(fallbackTimer);
    };
  }, [project?.project_id]);

  async function navigate(view) {
    setActiveView(view);
    setError("");
    if (view === "projects" || view === "activity") {
      try {
        const response = await fetch(`/api/${view}`);
        if (!response.ok) throw new Error(await response.text());
        const data = await response.json();
        if (view === "projects") setProjects(data);
        else setActivity(data);
      } catch (err) {
        setError(err.message);
      }
    }
  }

  async function openProject(projectId) {
    try {
      const response = await fetch(`/api/projects/${projectId}`);
      if (!response.ok) throw new Error(await response.text());
      setProject(await response.json());
      setActiveView("workspace");
      setError("");
    } catch (err) {
      setError(err.message);
    }
  }

  async function createProject(event) {
    event.preventDefault();
    if (prompt.trim().length < 10) return;
    setLoading(true);
    setError("");
    try {
      const response = await fetch("/api/projects", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ prompt }),
      });
      if (!response.ok) throw new Error(await response.text());
      const created = await response.json();
      setProject(created);
      setProjects((current) => [created, ...current]);
      setActiveView("workspace");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function submitDecision(decision) {
    if (!project?.project_id) return;
    setError("");
    try {
      const response = await fetch(`/api/projects/${project.project_id}/${decision}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ feedback: decision === "reject" ? approvalFeedback : "" }),
      });
      if (!response.ok) throw new Error(await response.text());
      setProject((current) => ({ ...current, status: "running", approval_status: "pending" }));
      setApprovalFeedback("");
    } catch (err) {
      setError(err.message);
    }
  }

  const updates = project?.updates || [];
  const progress = Math.min(100, updates.filter((item) => item.status === "complete").length * 14);

  return (
    <div className="shell">
      <aside>
        <div className="brand"><div className="brandmark"><Terminal size={17} /></div><span>FORGE</span></div>
        <nav>
          <button className={activeView === "workspace" ? "active" : ""} onClick={() => navigate("workspace")}><Bot size={17} /> Workspace</button>
          <button className={activeView === "projects" ? "active" : ""} onClick={() => navigate("projects")}><Circle size={16} /> Projects</button>
          <button className={activeView === "activity" ? "active" : ""} onClick={() => navigate("activity")}><Play size={16} /> Activity</button>
        </nav>
        <div className="agent-list">
          <p>AGENTS</p>
          {agents.map(([name, role]) => (
            <div className="agent-row" key={name}>
              <div className="agent-icon"><Bot size={14} /></div>
              <div><strong>{name}</strong><span>{role}</span></div>
              {updates.some((item) => item.agent.toLowerCase() === name.toLowerCase()) ? <Check className="done" size={14} /> : null}
            </div>
          ))}
        </div>
      </aside>

      <main>
        <header>
          <div>
            <span className="eyebrow">AUTONOMOUS WORKSPACE</span>
            <h1>{activeView === "projects" ? "Projects" : activeView === "activity" ? "Activity" : "Build new application"}</h1>
          </div>
          <div className="header-status">
            {config && <span className={config.configured ? "mode-badge llm" : "mode-badge template"}>
              {config.configured
                ? `LLM: ${config.provider} ${config.model}`
                : "Template mode (no API key)"}
            </span>}
            <div className="status"><span /> {project?.status || "System ready"}</div>
          </div>
        </header>

        {activeView === "workspace" && <section className="composer">
          <form onSubmit={createProject}>
            <textarea
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              placeholder="Describe the application you want to build..."
            />
            <div className="composer-footer">
              <span>{prompt.length}/4000</span>
              <button type="submit" disabled={loading || prompt.trim().length < 10}>
                {loading ? <LoaderCircle className="spin" size={16} /> : <Send size={16} />}
                {loading ? "Agents working" : "Start build"}
              </button>
            </div>
          </form>
        </section>}

        {error && <div className="error">{error}</div>}

        {activeView === "workspace" && <section className="workspace">
          <div className="progress-card">
            <div className="section-title">
              <div><span className="index">01</span><h2>Build pipeline</h2></div>
              <strong>{progress}%</strong>
            </div>
            <div className="track"><span style={{ width: `${progress}%` }} /></div>
            <div className="pipeline">
              {updates.length ? updates.map((item, index) => (
                <div className="event" key={`${item.timestamp}-${index}`}>
                  <div className={item.status === "failed" ? "event-dot failed" : "event-dot"}>
                    {item.status === "complete" ? <Check size={12} /> : <Circle size={10} />}
                  </div>
                  <div>
                    <strong>{item.title}</strong>
                    <p>{item.detail}</p>
                  </div>
                  <span>{item.agent}</span>
                </div>
              )) : (
                <div className="empty"><ChevronRight size={18} /> Your agent run will appear here</div>
              )}
            </div>
          </div>

          <div className="details-card">
            <div className="section-title">
              <div><span className="index">02</span><h2>Project state</h2></div>
            </div>
            {project ? (
              <div className="details">
                <div><span>Project ID</span><strong>{project.project_id}</strong></div>
                <div><span>Stage</span><strong>{project.current_stage}</strong></div>
                <div><span>Quality gate</span><strong className={project.quality_gate?.approved ? "green" : ""}>
                  {project.quality_gate?.approved ? "Approved" : "Pending"}
                </strong></div>
                <div><span>Tests</span><strong>{project.test_results?.passed ? "Passing" : "Failed"}</strong></div>
                <div><span>Debug patches applied</span><strong>{project.debug_attempts_applied || 0}</strong></div>
                {project.status === "awaiting_approval" && <div className="approval-actions">
                  <span>Approve implementation plan?</span>
                  <span><input value={approvalFeedback} onChange={(event) => setApprovalFeedback(event.target.value)} placeholder="Feedback (optional)" aria-label="Approval feedback" /><button onClick={() => submitDecision("approve")}>Approve</button><button onClick={() => submitDecision("reject")}>Reject</button></span>
                </div>}
              </div>
            ) : (
              <div className="empty right">Waiting for a project</div>
            )}
          </div>
        </section>}

        {activeView === "projects" && <section className="list-card">
          <div className="section-title"><div><span className="index">01</span><h2>All projects</h2></div><strong>{projects.length} total</strong></div>
          {projects.length ? projects.map((item) => (
            <button className="project-item" key={item.project_id} onClick={() => openProject(item.project_id)}>
              <span className="project-icon"><Bot size={16} /></span>
              <span className="project-copy"><strong>{item.requirements?.project_name || "Generated application"}</strong><small>{item.user_request}</small></span>
              {item.llm_status && item.llm_status !== "llm" && <span className="mode-warning">
                {item.errors?.[0] || `Generation used fallback mode (${item.llm_status}).`}
              </span>}
              <span className="project-stage">{item.current_stage}</span>
              <ChevronRight size={16} />
            </button>
          )) : <div className="empty list-empty">No projects yet. Start a build from Workspace.</div>}
        </section>}

        {activeView === "activity" && <section className="list-card">
          <div className="section-title"><div><span className="index">01</span><h2>Recent agent activity</h2></div><strong>{activity.length} events</strong></div>
          {activity.length ? activity.map((item, index) => (
            <button className="activity-item" key={`${item.project_id}-${item.timestamp}-${index}`} onClick={() => openProject(item.project_id)}>
              <span className={item.status === "failed" ? "event-dot failed" : "event-dot"}>{item.status === "complete" ? <Check size={12} /> : <Circle size={10} />}</span>
              <span className="activity-copy"><strong>{item.title}</strong><small>{item.project_name} · {item.detail}</small></span>
              <span className="activity-agent">{item.agent}</span>
            </button>
          )) : <div className="empty list-empty">No activity yet. Agent events will appear here after a build.</div>}
        </section>}
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")).render(<App />);
