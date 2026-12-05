import React, { useState } from "react";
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
  const [project, setProject] = useState(null);
  const [activeView, setActiveView] = useState("workspace");
  const [projects, setProjects] = useState([]);
  const [activity, setActivity] = useState([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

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
          <div className="status"><span /> System ready</div>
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
