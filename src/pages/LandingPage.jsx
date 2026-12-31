import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import claimsShot from "../assets/shot-claims.jpg";
import explainShot from "../assets/shot-explain.jpg";
import filesShot from "../assets/shot-files.jpg";
import importShot from "../assets/shot-import.jpg";
import mapShot from "../assets/shot-map.jpg";
import proofShot from "../assets/shot-proof.jpg";
import { applyTheme, getActiveTheme, THEME_STORAGE_KEY } from "../lib/theme.js";
import "../styles/landing.css";

const SAMPLE_FILE_DATA = {
  "Home.jsx": {
    note: "Home.jsx builds the main page and brings together the shared Header and Footer components.",
    code: `import React from 'react';\nimport Header from '../components/Header';\nimport Footer from '../components/Footer';\n\nfunction Home() {\n  return (\n    <main>\n      <Header />\n      <section>\n        <h1>Welcome</h1>\n      </section>\n      <Footer />\n    </main>\n  );\n}`,
  },
  "Header.jsx": {
    note: "Header.jsx contains the navigation area, including the brand and links reused across the app.",
    code: `import React from 'react';\n\nfunction Header() {\n  return (\n    <header className="site-header">\n      <a href="/" className="brand">My Project</a>\n      <nav>\n        <a href="/about">About</a>\n        <a href="/contact">Contact</a>\n      </nav>\n    </header>\n  );\n}\n\nexport default Header;`,
  },
  "Footer.jsx": {
    note: "Footer.jsx contains the page footer and shared links shown near the bottom of the app.",
    code: `function Footer() {\n  return (\n    <footer className="site-footer">\n      <p>© 2026 My Project</p>\n      <a href="/privacy">Privacy</a>\n    </footer>\n  );\n}\n\nexport default Footer;`,
  },
  "App.jsx": {
    note: "App.jsx is the main application component. It connects the main page and shared layout.",
    code: `import React from 'react';\nimport Home from './pages/Home';\n\nfunction App() {\n  return (\n    <div className="app">\n      <Home />\n    </div>\n  );\n}\n\nexport default App;`,
  },
  "package.json": {
    note: "package.json stores project metadata, available scripts and the packages the application depends on.",
    code: `{\n  "name": "my-project",\n  "version": "1.0.0",\n  "scripts": {\n    "start": "vite",\n    "build": "vite build"\n  },\n  "dependencies": {\n    "react": "^18.0.0",\n    "react-dom": "^18.0.0"\n  }\n}`,
  },
  "README.md": {
    note: "README.md introduces the project and explains how someone can install, run and contribute to it.",
    code: `# My Project\n\nA short description of what this app does.\n\n## Getting started\n\n1. Install dependencies:\n   npm install\n2. Start the development server:\n   npm run start\n\n## Project structure\n\nSource files live inside the src folder.`,
  },
};

function renderFormattedLine(line) {
  const parts = line.split(/('.*?'|".*?")/g);
  return parts.map((part, idx) => {
    if (
      (part.startsWith("'") && part.endsWith("'")) ||
      (part.startsWith('"') && part.endsWith('"'))
    ) {
      return (
        <span key={idx} className="str">
          {part}
        </span>
      );
    }
    return part;
  });
}

export default function LandingPage() {
  const navigate = useNavigate();
  const [theme, setTheme] = useState(() => getActiveTheme());
  const [mobileOpen, setMobileOpen] = useState(false);
  const [repoUrl, setRepoUrl] = useState("");
  const [activeFile, setActiveFile] = useState("Home.jsx");
  const [hasSwitchedFile, setHasSwitchedFile] = useState(false);
  const [hoveredLine, setHoveredLine] = useState(null);
  const [runState, setRunState] = useState("idle"); // idle | running | done

  useEffect(() => {
    applyTheme(getActiveTheme(), false);
    function handleStorage(event) {
      if (
        event.key === THEME_STORAGE_KEY &&
        (event.newValue === "light" || event.newValue === "dark")
      ) {
        setTheme(applyTheme(event.newValue, false));
      }
    }
    window.addEventListener("storage", handleStorage);
    return () => window.removeEventListener("storage", handleStorage);
  }, []);

  function handleThemeSelect(next) {
    setTheme(applyTheme(next, true));
  }

  function handleCheckRepo(event) {
    event.preventDefault();
    navigate("/workspace", { state: { githubUrl: repoUrl.trim(), checkClaims: true } });
  }

  function handleOpenSampleFile(filename) {
    if (!SAMPLE_FILE_DATA[filename]) return;
    setActiveFile(filename);
    setHasSwitchedFile(true);
    setHoveredLine(null);
    if (runState !== "running") {
      setRunState("idle");
    }
  }

  function handleRunDemo() {
    if (runState === "running") return;
    setRunState("running");
    window.setTimeout(() => {
      setRunState("done");
    }, 900);
  }

  const editorStatusText =
    runState === "running"
      ? "● RUNNING"
      : runState === "done"
        ? "● DEMO READY"
        : hasSwitchedFile
          ? "● OPENED"
          : "● ANALYZED";

  const activeSample = SAMPLE_FILE_DATA[activeFile];

  return (
    <>
      <header>
        <div className="container nav">
          <a className="brand" href="#top" aria-label="RepoGenius home">
            <span className="brand-mark">
              <svg
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
              >
                <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z" />
                <path d="M4 5.5v15M8 7h8M8 11h6" />
              </svg>
            </span>
            Repo<span>Genius</span>
            <em>AI</em>
          </a>
          <nav className="nav-links" aria-label="Main navigation">
            <a href="#features">Features</a>
            <a href="#how-it-works">How it works</a>
            <a href="#modes">Modes</a>
            <a href="#faq">FAQ</a>
          </nav>
          <div className="nav-actions">
            <a className="signin" href="#how-it-works">
              Explore
            </a>
            <div className="theme-switch" role="group" aria-label="Color theme">
              <button
                className="theme-btn"
                id="themeDark"
                type="button"
                data-theme="dark"
                aria-label="Dark mode"
                title="Dark mode"
                aria-pressed={theme === "dark"}
                onClick={() => handleThemeSelect("dark")}
              >
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
                </svg>
              </button>
              <button
                className="theme-btn"
                id="themeLight"
                type="button"
                data-theme="light"
                aria-label="Light mode"
                title="Light mode"
                aria-pressed={theme === "light"}
                onClick={() => handleThemeSelect("light")}
              >
                <svg
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  aria-hidden="true"
                >
                  <circle cx="12" cy="12" r="4" />
                  <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M4.93 19.07l1.41-1.41M17.66 6.34l1.41-1.41" />
                </svg>
              </button>
            </div>
            <Link className="btn btn-primary" to="/workspace">
              Try RepoGenius <span>↗</span>
            </Link>
            <button
              className="mobile-toggle"
              id="mobileToggle"
              aria-label="Toggle navigation"
              type="button"
              onClick={() => setMobileOpen((prev) => !prev)}
            >
              ☰
            </button>
          </div>
        </div>
        <nav
          className={`mobile-menu${mobileOpen ? " open" : ""}`}
          id="mobileMenu"
        >
          <a href="#features" onClick={() => setMobileOpen(false)}>
            Features
          </a>
          <a href="#how-it-works" onClick={() => setMobileOpen(false)}>
            How it works
          </a>
          <a href="#modes" onClick={() => setMobileOpen(false)}>
            Modes
          </a>
          <a href="#faq" onClick={() => setMobileOpen(false)}>
            FAQ
          </a>
        </nav>
      </header>

      <main id="top">
        <section className="hero grid-bg">
          <div className="glow one"></div>
          <div className="glow two"></div>
          <div className="container hero-grid">
            <div>
              <div className="eyebrow">
                <span className="pulse"></span> README vs CODE
              </div>
              <h1>
                Does your README
                <br />
                <span className="accent">tell the truth?</span>
              </h1>
              <p className="hero-copy">
                Paste a GitHub link. RepoGenius checks each claim and shows the
                exact lines of code.
              </p>
              <form className="repo-form" onSubmit={handleCheckRepo}>
                <input
                  type="text"
                  inputMode="url"
                  aria-label="GitHub repository link"
                  placeholder="https://github.com/owner/repo"
                  value={repoUrl}
                  onChange={(event) => setRepoUrl(event.target.value)}
                  maxLength={300}
                  required
                />
                <button className="btn btn-primary" type="submit">
                  Check README
                </button>
              </form>
              <div className="hero-actions">
                <Link className="btn btn-ghost" to="/example">
                  Try an example
                </Link>
                <a className="btn btn-ghost" href="#how-it-works">
                  See how it works
                </a>
              </div>
              <div className="hero-note">
                <svg
                  width="15"
                  height="15"
                  viewBox="0 0 24 24"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2"
                >
                  <path d="m5 12 4 4L19 6" />
                </svg>{" "}
                Free, no sign-up. Works with public repositories.
              </div>
            </div>
            <div className="workspace-wrap">
              <div className="float-tag top">
                <span className="tag-dot"></span> Structure detected
              </div>
              <div className="float-tag bottom">
                <span style={{ color: "#8eb1ff" }}>✦</span> AI file explanation
                ready
              </div>
              <div className="workspace">
                <div className="window">
                  <div className="window-bar">
                    <div className="dots">
                      <i></i>
                      <i></i>
                      <i></i>
                    </div>
                    <div className="window-title">REPOGENIUS / PROJECT VIEW</div>
                    <button
                      className="run-demo"
                      id="runDemo"
                      type="button"
                      disabled={runState === "running"}
                      onClick={handleRunDemo}
                    >
                      {runState === "running"
                        ? "RUNNING…"
                        : runState === "done"
                          ? "↻ RUN AGAIN"
                          : "▶ RUN"}
                    </button>
                  </div>
                  <div className="window-body">
                    <aside className="file-pane">
                      <p className="pane-label">PROJECT EXPLORER</p>
                      <div className="tree-row">
                        <span className="folder-icon">▾</span>
                        <strong>my-project</strong>
                      </div>
                      <div className="tree-row indent">
                        <span className="folder-icon">▾</span> src
                      </div>
                      <div className="tree-row deep">
                        <span className="folder-icon">▾</span> components
                      </div>
                      {[
                        { name: "Header.jsx", cls: "deep" },
                        { name: "Footer.jsx", cls: "deep" },
                      ].map((item) => (
                        <div
                          key={item.name}
                          className={`tree-row ${item.cls}${activeFile === item.name ? " active" : ""}`}
                          data-file={item.name}
                          role="button"
                          tabIndex={0}
                          aria-label={`Open ${item.name}`}
                          aria-pressed={activeFile === item.name}
                          onClick={() => handleOpenSampleFile(item.name)}
                          onKeyDown={(event) => {
                            if (event.key === "Enter" || event.key === " ") {
                              event.preventDefault();
                              handleOpenSampleFile(item.name);
                            }
                          }}
                        >
                          <span className="file-icon">◈</span> {item.name}
                        </div>
                      ))}
                      <div className="tree-row indent">
                        <span className="folder-icon">▾</span> pages
                      </div>
                      {[
                        { name: "Home.jsx", cls: "deep" },
                        { name: "App.jsx", cls: "indent" },
                        { name: "package.json", cls: "" },
                        { name: "README.md", cls: "" },
                      ].map((item) => (
                        <div
                          key={item.name}
                          className={`tree-row${item.cls ? ` ${item.cls}` : ""}${activeFile === item.name ? " active" : ""}`}
                          data-file={item.name}
                          role="button"
                          tabIndex={0}
                          aria-label={`Open ${item.name}`}
                          aria-pressed={activeFile === item.name}
                          onClick={() => handleOpenSampleFile(item.name)}
                          onKeyDown={(event) => {
                            if (event.key === "Enter" || event.key === " ") {
                              event.preventDefault();
                              handleOpenSampleFile(item.name);
                            }
                          }}
                        >
                          <span className="file-icon">◈</span> {item.name}
                        </div>
                      ))}
                      <div
                        className="tree-row tree-muted"
                        style={{ marginTop: 10 }}
                      >
                        + 8 more files
                      </div>
                    </aside>
                    <div className="editor-pane">
                      <div className="editor-head">
                        <div className="tab">
                          <span>◈</span> {activeFile}
                        </div>
                        <div className="editor-status">{editorStatusText}</div>
                      </div>
                      <div className="code">
                        {!hasSwitchedFile && activeFile === "Home.jsx" ? (
                          <>
                            <div
                              className={hoveredLine === 0 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(0)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">01</span>
                              <span className="kw">import</span> React{" "}
                              <span className="kw">from</span>{" "}
                              <span className="str">'react'</span>;
                            </div>
                            <div
                              className={hoveredLine === 1 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(1)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">02</span>
                              <span className="kw">import</span> Header{" "}
                              <span className="kw">from</span>{" "}
                              <span className="str">'../components/Header'</span>;
                            </div>
                            <div
                              className={hoveredLine === 2 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(2)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">03</span>
                              <span className="kw">import</span> Footer{" "}
                              <span className="kw">from</span>{" "}
                              <span className="str">'../components/Footer'</span>;
                            </div>
                            <div
                              className={hoveredLine === 3 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(3)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">04</span>
                            </div>
                            <div
                              className={hoveredLine === 4 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(4)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">05</span>
                              <span className="kw">function</span>{" "}
                              <span className="fn">Home</span>() {"{"}
                            </div>
                            <div
                              className={hoveredLine === 5 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(5)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">06</span>
                              {"  "}
                              <span className="kw">return</span> (
                            </div>
                            <div
                              className={hoveredLine === 6 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(6)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">07</span>
                              {"    "}&lt;
                              <span className="type">main</span>&gt;
                            </div>
                            <div
                              className={hoveredLine === 7 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(7)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">08</span>
                              {"      "}&lt;
                              <span className="type">Header</span> /&gt;
                            </div>
                            <div
                              className={hoveredLine === 8 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(8)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">09</span>
                              {"      "}&lt;
                              <span className="type">section</span>&gt;
                            </div>
                            <div
                              className={hoveredLine === 9 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(9)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">10</span>
                              {"        "}&lt;
                              <span className="type">h1</span>&gt;Welcome&lt;/
                              <span className="type">h1</span>&gt;
                            </div>
                            <div
                              className={hoveredLine === 10 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(10)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">11</span>
                              {"      "}&lt;/
                              <span className="type">section</span>&gt;
                            </div>
                            <div
                              className={hoveredLine === 11 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(11)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">12</span>
                              {"      "}&lt;
                              <span className="type">Footer</span> /&gt;
                            </div>
                            <div
                              className={hoveredLine === 12 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(12)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">13</span>
                              {"    "}&lt;/
                              <span className="type">main</span>&gt;
                            </div>
                            <div
                              className={hoveredLine === 13 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(13)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">14</span>
                              {"  "});
                            </div>
                            <div
                              className={hoveredLine === 14 ? "line-active" : undefined}
                              onMouseEnter={() => setHoveredLine(14)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">15</span>
                              {"}"}
                            </div>
                          </>
                        ) : (
                          activeSample.code.split("\n").map((line, idx) => (
                            <div
                              key={idx}
                              className={
                                hoveredLine === idx ? "line-active" : undefined
                              }
                              onMouseEnter={() => setHoveredLine(idx)}
                              onMouseLeave={() => setHoveredLine(null)}
                            >
                              <span className="ln">
                                {String(idx + 1).padStart(2, "0")}
                              </span>
                              {renderFormattedLine(line)}
                            </div>
                          ))
                        )}
                      </div>
                      <div className="file-open-hint">
                        SELECT A FILE IN THE LEFT PANEL TO VIEW ITS CONTENT
                      </div>
                      <div
                        className={`run-output${runState !== "idle" ? " visible" : ""}`}
                        id="runOutput"
                        aria-live="polite"
                      >
                        {runState === "running" ? (
                          <>
                            › Opening sample project preview...
                            <br />› Checking selected file...
                          </>
                        ) : (
                          <>
                            › Sample preview started.
                            <br />› Files available: 6<br />
                            <span className="run-done">
                              ✓ Demo complete — this is a front-end interaction,
                              not real code execution.
                            </span>
                          </>
                        )}
                      </div>
                      <div className="ai-explain">
                        <div className="ai-badge">AI</div>
                        <div>
                          <strong>WHAT THIS FILE DOES</strong>
                          <p>{activeSample.note}</p>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        <section className="trust-band">
          <div className="container trust-grid">
            <div className="trust-item">
              <div className="trust-num">01</div>
              <div>
                <strong>PASTE A LINK</strong>
                <span>Or upload files or a ZIP</span>
              </div>
            </div>
            <div className="trust-item">
              <div className="trust-num">02</div>
              <div>
                <strong>CHECK THE README</strong>
                <span>Each claim gets a verdict</span>
              </div>
            </div>
            <div className="trust-item">
              <div className="trust-num">03</div>
              <div>
                <strong>SEE THE PROOF</strong>
                <span>Open the exact lines</span>
              </div>
            </div>
            <div className="trust-item">
              <div className="trust-num">04</div>
              <div>
                <strong>FIX WHAT IS WRONG</strong>
                <span>Get a short list of fixes</span>
              </div>
            </div>
          </div>
        </section>

        <section className="content-section" id="how-it-works">
          <div className="container">
            <div className="section-head">
              <div className="kicker">A clearer way to work with code</div>
              <h2>From a GitHub link to checked claims.</h2>
              <p>
                The AI has to quote real code. RepoGenius then looks up every
                quote in your files and removes any that do not exist.
              </p>
            </div>
            <div className="steps">
              <article className="step-card">
                <img
                  className="ref-image"
                  src={importShot}
                  alt="RepoGenius page with a box for a GitHub link"
                />
                <div className="step-top">
                  <span className="step-num">STEP / 01</span>
                  <div className="step-icon">
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.8"
                    >
                      <path d="M12 16V4m0 0L7 9m5-5 5 5" />
                      <path d="M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4" />
                    </svg>
                  </div>
                </div>
                <h3>Paste a GitHub link</h3>
                <p>
                  Any public repository works. You can also upload source files
                  or a ZIP. Your code is read, never run.
                </p>
              </article>
              <article className="step-card">
                <img
                  className="ref-image"
                  src={claimsShot}
                  alt="Claim report with a verdict for each README claim"
                />
                <div className="step-top">
                  <span className="step-num">STEP / 02</span>
                  <div className="step-icon">
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.8"
                    >
                      <path d="M4 5h6v6H4zM14 5h6v6h-6zM9 14h6v6H9z" />
                      <path d="M7 11v2h10v-2m-5 2v1" />
                    </svg>
                  </div>
                </div>
                <h3>Get a verdict for each claim</h3>
                <p>
                  Verified, Partly true, Contradicted, Not found or Not enough
                  evidence, each with a short reason.
                </p>
              </article>
              <article className="step-card">
                <img
                  className="ref-image"
                  src={proofShot}
                  alt="Code viewer with the quoted line highlighted"
                />
                <div className="step-top">
                  <span className="step-num">STEP / 03</span>
                  <div className="step-icon">
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.8"
                    >
                      <path d="M12 3 14 9l6 2-6 2-2 6-2-6-6-2 6-2z" />
                      <path d="m19 14 1 3 3 1-3 1-1 3-1-3-3-1 3-1z" />
                    </svg>
                  </div>
                </div>
                <h3>Open the exact lines</h3>
                <p>
                  Select a file name in the report and the quoted lines are
                  highlighted in the code, so you can judge for yourself.
                </p>
              </article>
              <article className="step-card">
                <img
                  className="ref-image"
                  src={explainShot}
                  alt="AI explanation of one file"
                />
                <div className="step-top">
                  <span className="step-num">STEP / 04</span>
                  <div className="step-icon">
                    <svg
                      viewBox="0 0 24 24"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.8"
                    >
                      <path d="M6 3h9l4 4v14H6z" />
                      <path d="M9 11h7m-7 4h7" />
                    </svg>
                  </div>
                </div>
                <h3>Understand every file</h3>
                <p>
                  Open any file and ask AI for a plain explanation of what it
                  does in the project.
                </p>
              </article>
            </div>
          </div>
        </section>

        <section className="content-section features-section" id="features">
          <div className="container">
            <div className="section-head">
              <div className="kicker">Made for the way developers think</div>
              <h2>More than a README check.</h2>
              <p>
                A useful project view should show more than file names. It should
                help you understand what exists, why it exists, and what could
                be missing.
              </p>
            </div>
            <div className="feature-grid">
              <article className="feature-card large">
                <img
                  className="ref-image"
                  src={filesShot}
                  alt="File tree of an imported repository"
                />
                <div className="feature-icon">
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.8"
                  >
                    <path d="M3 6a2 2 0 0 1 2-2h5l2 2h7a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z" />
                    <path d="M8 11h8m-8 4h5" />
                  </svg>
                </div>
                <h3>See how the pieces fit together</h3>
                <p>
                  View every folder, subfolder and file in one place. Select an
                  item to inspect its contents and understand where it belongs.
                </p>
                <div className="mini-tree">
                  <div className="tree-col">
                    <div>
                      <b>▾</b> src/
                    </div>
                    <div>&nbsp;&nbsp;▾ components/</div>
                    <div>&nbsp;&nbsp;&nbsp;&nbsp;◈ Header.jsx</div>
                    <div>&nbsp;&nbsp;&nbsp;&nbsp;◈ Footer.jsx</div>
                  </div>
                  <div className="tree-col">
                    <div>▾ pages/</div>
                    <div>&nbsp;&nbsp;◈ Home.jsx</div>
                    <div>◈ App.jsx</div>
                    <div>◈ package.json</div>
                  </div>
                </div>
              </article>
              <article className="feature-card tall">
                <img
                  className="ref-image"
                  src={explainShot}
                  alt="AI explanation of one file"
                />
                <div className="feature-icon">
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.8"
                  >
                    <path d="M12 3 14 9l6 2-6 2-2 6-2-6-6-2 6-2z" />
                  </svg>
                </div>
                <h3>Know what each file is for</h3>
                <p>
                  Open a file and get a straightforward note about what it does,
                  without losing sight of the code itself.
                </p>
                <div className="explain-preview">
                  <div className="label">✦ AI FILE NOTE · HEADER.JSX</div>
                  <p>
                    This component creates the top navigation area and is reused
                    across the app's main pages.
                  </p>
                </div>
              </article>
              <article className="feature-card small">
                <img
                  className="ref-image"
                  src={proofShot}
                  alt="Code viewer with line numbers"
                />
                <div className="feature-icon">
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.8"
                  >
                    <path d="M4 4h16v16H4zM8 8l-2 4 2 4m8-8 2 4-2 4m-3-9-2 10" />
                  </svg>
                </div>
                <h3>Code preview</h3>
                <p>
                  Inspect source code with readable formatting and syntax
                  highlighting.
                </p>
              </article>
              <article className="feature-card small">
                <img
                  className="ref-image"
                  src={mapShot}
                  alt="List of files and the files they import"
                />
                <div className="feature-icon">
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.8"
                  >
                    <path d="M12 3v18m9-9H3" />
                    <circle cx="12" cy="12" r="9" />
                  </svg>
                </div>
                <h3>File map for four languages</h3>
                <p>
                  See which files import which in Python, JavaScript, TypeScript
                  and Java. README checks also read other text files.
                </p>
                <div className="language-list">
                  <span>Python</span>
                  <span>Java</span>
                  <span>JavaScript</span>
                  <span>TypeScript</span>
                </div>
              </article>
              <article className="feature-card small">
                <div className="feature-icon">
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.8"
                  >
                    <path d="M4 7V4h16v3M12 4v12m-5-5 5 5 5-5M5 20h14" />
                  </svg>
                </div>
                <h3>ZIP export</h3>
                <p>
                  Download the organized project. Needs an account, and accounts
                  are closed on this demo.
                </p>
              </article>
            </div>
          </div>
        </section>

        <section className="content-section" id="modes">
          <div className="container">
            <div className="section-head">
              <div className="kicker">Choose how to work</div>
              <h2>Start with what you have.</h2>
              <p>
                Keep control over what happens to your code. Sometimes you need
                to sort things out. Other times, you need help figuring out what
                might be missing. Both modes need an account, and accounts are
                closed on this demo.
              </p>
            </div>
            <div className="modes">
              <article className="mode-card">
                <div className="mode-label">MODE 01 / RECONSTRUCT</div>
                <h3>Build the missing picture.</h3>
                <p>
                  Start with a single file or a partial codebase. AI can suggest
                  a likely project structure and propose supporting files when
                  they are needed.
                </p>
                <div className="mode-points">
                  <span>Suggested folders</span>
                  <span>Missing-file proposals</span>
                  <span>AI explanations</span>
                </div>
              </article>
              <article className="mode-card">
                <div className="mode-label">MODE 02 / ORGANIZE</div>
                <h3>Sort what already exists.</h3>
                <p>
                  Start with multiple existing files. Arrange them into a
                  clearer structure while keeping the original code unchanged.
                </p>
                <div className="mode-points">
                  <span>Existing files</span>
                  <span>Structure mapping</span>
                  <span>Preserve source code</span>
                </div>
              </article>
            </div>
          </div>
        </section>

        <section className="cta" id="get-started">
          <div className="container">
            <div className="cta-box">
              <div className="kicker">WHEN YOU'RE READY</div>
              <h2>Check your own README.</h2>
              <p>
                Find out which claims your code backs up before a recruiter or a
                reviewer does.
              </p>
              <button
                className="btn btn-primary"
                id="uploadButton"
                type="button"
                onClick={() => navigate("/workspace")}
              >
                Check a repository
              </button>
              <div id="uploadFeedback" className="upload-feedback">
                Use a public GitHub link, or upload files or a ZIP.
              </div>
            </div>
          </div>
        </section>

        <section className="content-section" id="faq">
          <div className="container">
            <div
              className="section-head"
              style={{
                marginLeft: "auto",
                marginRight: "auto",
                textAlign: "center",
              }}
            >
              <div className="kicker">Before you dive in</div>
              <h2>Frequently asked questions.</h2>
              <p>A few practical answers before you get started.</p>
            </div>
            <div className="faq">
              <details>
                <summary>How does it check a README?</summary>
                <p>
                  AI lists the claims, searches the code for each one and quotes
                  the lines that prove it. RepoGenius then looks up every quote in
                  the real files. A verdict with no real quote becomes "Not enough
                  evidence".
                </p>
              </details>
              <details>
                <summary>Can the verdict be wrong?</summary>
                <p>
                  Yes. On 43 test claims from 5 public repositories it gave the
                  expected verdict for 37 (86%). It reads code but never runs it, and
                  "Not found" only means the search did not find it.
                </p>
              </details>
              <details>
                <summary>Which programming languages work?</summary>
                <p>
                  The file map covers Python, JavaScript, TypeScript and Java.
                  README checks and the code viewer also read other text files, but
                  they were tested mostly on those four languages.
                </p>
              </details>
              <details>
                <summary>Will it change or keep my code?</summary>
                <p>
                  It never changes your repository. Demo projects are temporary and
                  are not saved to cloud storage. Parts of the code are sent to
                  Google Gemini for the AI checks; files such as .env are left out.
                </p>
              </details>
              <details>
                <summary>What are the limits of the demo?</summary>
                <p>
                  Up to 2 projects at a time, 200 files and 4 MB each, and 5 AI
                  checks an hour. The repository needs a README.
                </p>
              </details>
            </div>
          </div>
        </section>
      </main>

      <footer>
        <div className="container">
          <div className="footer-main">
            <div className="footer-about">
              <a className="brand" href="#top">
                <span className="brand-mark">
                  <svg
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  >
                    <path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15H6.5A2.5 2.5 0 0 0 4 20.5z" />
                    <path d="M4 5.5v15M8 7h8M8 11h6" />
                  </svg>
                </span>
                Repo<span>Genius</span>
                <em>AI</em>
              </a>
              <p>
                Checks what a README says against what the code does, and shows
                the lines that prove it.
              </p>
            </div>
            <div className="footer-links">
              <div>
                <strong>EXPLORE</strong>
                <a href="#features">Features</a>
                <a href="#how-it-works">How it works</a>
                <a href="#modes">Modes</a>
              </div>
              <div>
                <strong>REPOGENIUS</strong>
                <a href="#get-started">Get started</a>
                <a href="#faq">FAQ</a>
                <a href="#top">Back to top ↑</a>
              </div>
            </div>
          </div>
          <div className="copyright">
            <span>© 2026 RepoGenius AI. Built for people who build.</span>
            <span className="mono">MADE TO MAKE CODE EASIER TO FOLLOW</span>
          </div>
        </div>
      </footer>
      <div className="toast" id="toast" role="status" aria-live="polite"></div>
    </>
  );
}
