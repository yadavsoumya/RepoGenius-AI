import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  FolderTree,
  GitBranch,
  Layers,
  LogOut,
  Moon,
  Plus,
  RotateCcw,
  Sparkles,
  Sun,
  Trash2,
  Wrench,
} from "lucide-react";
import AiExplanationPanel from "../components/workspace/AiExplanationPanel.jsx";
import CodePreview from "../components/workspace/CodePreview.jsx";
import DependenciesPanel from "../components/workspace/DependenciesPanel.jsx";
import ExportButton from "../components/workspace/ExportButton.jsx";
import OrganizePanel from "../components/workspace/OrganizePanel.jsx";
import ProjectOverviewPanel from "../components/workspace/ProjectOverviewPanel.jsx";
import ReconstructPanel from "../components/workspace/ReconstructPanel.jsx";
import RepoExplorer from "../components/workspace/RepoExplorer.jsx";
import UploadPanel from "../components/workspace/UploadPanel.jsx";
import { supabase } from "../lib/supabaseClient.js";
import {
  applyTheme,
  getActiveTheme,
  THEME_STORAGE_KEY,
} from "../lib/theme.js";
import {
  analyzeProject,
  explainFile,
  getProjectDependencies,
  getProjectUnderstanding,
} from "../services/analysisApi.js";
import {
  deleteProject,
  getProjectFile,
  getProjectTree,
  listProjects,
  uploadProject,
} from "../services/projectApi.js";
import {
  applyOrganizePlan,
  applyReconstructPlan,
  createOrganizePlan,
  createReconstructPlan,
  getProjectDiff,
  resetWorkingSnapshot,
} from "../services/transformApi.js";
import styles from "./WorkspacePage.module.css";

function findDefaultFilePath(nodes) {
  if (!Array.isArray(nodes) || !nodes.length) return null;
  const preferredNames = ["readme.md", "package.json", "requirements.txt", "main.py", "app.py"];
  const allFiles = [];

  function walk(items) {
    for (const item of items) {
      if (item.type === "file") {
        allFiles.push(item);
      } else if (item.children) {
        walk(item.children);
      }
    }
  }
  walk(nodes);

  for (const name of preferredNames) {
    const match = allFiles.find((f) => f.name.toLowerCase() === name && !f.is_sensitive);
    if (match) return match.path;
  }
  const safeFile = allFiles.find((f) => !f.is_sensitive);
  return safeFile ? safeFile.path : allFiles[0]?.path || null;
}

function collectAllFilePaths(nodes) {
  const paths = [];
  for (const node of nodes || []) {
    if (node.type === "file") paths.push(node.path);
    else if (node.children) paths.push(...collectAllFilePaths(node.children));
  }
  return paths;
}

export default function WorkspacePage({ session = null }) {
  const { projectId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();

  const [theme, setTheme] = useState(() => getActiveTheme());
  const [savedProjects, setSavedProjects] = useState([]);
  const [persistenceMode, setPersistenceMode] = useState("");
  const [isLoadingProjects, setIsLoadingProjects] = useState(false);
  const [projectsError, setProjectsError] = useState("");

  const [project, setProject] = useState(
    () => location.state?.initialProject || null
  );
  const [snapshotView, setSnapshotView] = useState("auto"); // auto | original | working
  const [isLoadingTree, setIsLoadingTree] = useState(false);
  const [treeError, setTreeError] = useState("");

  const [selectedPath, setSelectedPath] = useState(null);
  const [fileData, setFileData] = useState(null);
  const [isLoadingFile, setIsLoadingFile] = useState(false);
  const [fileError, setFileError] = useState("");

  const [isUploading, setIsUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState({ percent: 0, phase: "uploading" });
  const [uploadError, setUploadError] = useState("");
  const [isDeleting, setIsDeleting] = useState(false);

  // Phase 3 Intelligence state
  const [activeTab, setActiveTab] = useState("explain"); // explain | dependencies | overview | organize | reconstruct
  const [dependencies, setDependencies] = useState(null);
  const [isLoadingDeps, setIsLoadingDeps] = useState(false);
  const [depsError, setDepsError] = useState("");

  const [understandingResult, setUnderstandingResult] = useState(null);
  const [isLoadingOverview, setIsLoadingOverview] = useState(false);
  const [overviewError, setOverviewError] = useState("");

  const [fileExplanations, setFileExplanations] = useState({});
  const [isLoadingExplain, setIsLoadingExplain] = useState(false);
  const [explainError, setExplainError] = useState("");

  // Phase 4 Transform state
  const [organizePlan, setOrganizePlan] = useState(null);
  const [isPlanningOrganize, setIsPlanningOrganize] = useState(false);
  const [isApplyingOrganize, setIsApplyingOrganize] = useState(false);
  const [organizeError, setOrganizeError] = useState("");
  const [organizeApplyMsg, setOrganizeApplyMsg] = useState("");

  const [reconstructPlan, setReconstructPlan] = useState(null);
  const [isPlanningReconstruct, setIsPlanningReconstruct] = useState(false);
  const [isApplyingReconstruct, setIsApplyingReconstruct] = useState(false);
  const [reconstructError, setReconstructError] = useState("");
  const [reconstructApplyMsg, setReconstructApplyMsg] = useState("");

  const [diffData, setDiffData] = useState(null);
  const [isResetting, setIsResetting] = useState(false);

  useEffect(() => {
    window.scrollTo(0, 0);
  }, [projectId]);

  useEffect(() => {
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

  const handleSelectFile = useCallback(
    async (targetPath, explicitProjectId = projectId, explicitSnapshot = snapshotView) => {
      if (!explicitProjectId || !targetPath) return;
      setSelectedPath(targetPath);
      setIsLoadingFile(true);
      setFileError("");
      setExplainError("");
      try {
        const result = await getProjectFile(explicitProjectId, targetPath, explicitSnapshot);
        setFileData(result);
      } catch (err) {
        setFileData(null);
        setFileError(err.message || "Failed to load file contents.");
      } finally {
        setIsLoadingFile(false);
      }
    },
    [projectId, snapshotView]
  );

  const loadDependencies = useCallback(async (targetProjectId) => {
    if (!targetProjectId) return;
    setIsLoadingDeps(true);
    setDepsError("");
    try {
      const result = await getProjectDependencies(targetProjectId);
      setDependencies(result);
    } catch (err) {
      setDepsError(err.message || "Failed to load dependency graph.");
    } finally {
      setIsLoadingDeps(false);
    }
  }, []);

  const loadDiff = useCallback(async (targetProjectId) => {
    if (!targetProjectId) return;
    try {
      const result = await getProjectDiff(targetProjectId);
      setDiffData(result);
    } catch {
      setDiffData(null);
    }
  }, []);

  const loadSavedProjects = useCallback(async () => {
    setIsLoadingProjects(true);
    setProjectsError("");
    try {
      const result = await listProjects();
      setSavedProjects(Array.isArray(result?.projects) ? result.projects : []);
      setPersistenceMode(result?.persistence || "");
    } catch (err) {
      setProjectsError(err?.message || "Failed to load saved projects.");
    } finally {
      setIsLoadingProjects(false);
    }
  }, []);

  useEffect(() => {
    loadSavedProjects();
  }, [loadSavedProjects, session?.user?.id]);

  useEffect(() => {
    setSnapshotView("auto");
    setDependencies(null);
    setDepsError("");
    setUnderstandingResult(null);
    setOverviewError("");
    setFileExplanations({});
    setExplainError("");
    setOrganizePlan(null);
    setOrganizeError("");
    setOrganizeApplyMsg("");
    setReconstructPlan(null);
    setReconstructError("");
    setReconstructApplyMsg("");
    setDiffData(null);

    if (!projectId) {
      setProject(null);
      setSelectedPath(null);
      setFileData(null);
      setTreeError("");
      setFileError("");
      return;
    }

    const initial = location.state?.initialProject;
    if (initial && initial.project_id === projectId) {
      setProject(initial);
      setTreeError("");
      const firstPath = findDefaultFilePath(initial.tree);
      if (firstPath) {
        handleSelectFile(firstPath, projectId, "auto");
      }
      loadDependencies(projectId);
      loadDiff(projectId);
      return;
    }

    let cancelled = false;
    setIsLoadingTree(true);
    setTreeError("");
    setSelectedPath(null);
    setFileData(null);

    getProjectTree(projectId, "auto")
      .then((loaded) => {
        if (cancelled) return;
        setProject(loaded);
        const firstPath = findDefaultFilePath(loaded.tree);
        if (firstPath) {
          handleSelectFile(firstPath, projectId, "auto");
        }
        loadDependencies(projectId);
        loadDiff(projectId);
      })
      .catch((err) => {
        if (cancelled) return;
        setProject(null);
        setTreeError(err.message || "Failed to load project workspace.");
      })
      .finally(() => {
        if (!cancelled) setIsLoadingTree(false);
      });

    return () => {
      cancelled = true;
    };
  }, [projectId, location.state, handleSelectFile, loadDependencies, loadDiff]);

  const availableFiles = useMemo(
    () => collectAllFilePaths(project?.tree),
    [project?.tree]
  );

  function handleThemeSwitch(next) {
    setTheme(applyTheme(next, true));
  }

  async function refreshWorkspaceSnapshot(targetSnapshot = snapshotView) {
    if (!project?.project_id) return;
    const loaded = await getProjectTree(project.project_id, targetSnapshot);
    setProject(loaded);
    const paths = collectAllFilePaths(loaded.tree);
    const nextFile =
      selectedPath && paths.includes(selectedPath)
        ? selectedPath
        : findDefaultFilePath(loaded.tree);
    if (nextFile) {
      await handleSelectFile(nextFile, project.project_id, targetSnapshot);
    } else {
      setSelectedPath(null);
      setFileData(null);
    }
    await Promise.all([loadDependencies(project.project_id), loadDiff(project.project_id)]);
  }

  async function handleSwitchSnapshot(nextSnapshot) {
    if (!project?.project_id) return;
    setSnapshotView(nextSnapshot);
    try {
      await refreshWorkspaceSnapshot(nextSnapshot);
    } catch (err) {
      setTreeError(err.message || "Failed to switch workspace snapshot.");
    }
  }

  async function handleResetToOriginal() {
    if (!project?.project_id || isResetting) return;
    setIsResetting(true);
    setOrganizeApplyMsg("");
    setReconstructApplyMsg("");
    try {
      await resetWorkingSnapshot(project.project_id);
      setSnapshotView("original");
      setOrganizePlan(null);
      setReconstructPlan(null);
      await Promise.all([refreshWorkspaceSnapshot("original"), loadSavedProjects()]);
    } catch (err) {
      setTreeError(err.message || "Failed to reset working snapshot.");
    } finally {
      setIsResetting(false);
    }
  }

  async function handleUploadSubmit({ zipFile, files, projectName }) {
    setIsUploading(true);
    setUploadError("");
    setUploadProgress({ percent: 0, phase: "uploading" });
    try {
      const created = await uploadProject({
        zipFile,
        files,
        projectName,
        onProgress: setUploadProgress,
      });
      await loadSavedProjects();
      navigate(`/workspace/${created.project_id}`, {
        state: { initialProject: created },
      });
    } catch (err) {
      setUploadError(err.message || "Upload failed.");
    } finally {
      setIsUploading(false);
    }
  }

  async function handleDeleteCurrent() {
    if (!project?.project_id || isDeleting) return;
    setIsDeleting(true);
    try {
      await deleteProject(project.project_id);
      await loadSavedProjects();
      navigate("/workspace", { replace: true });
    } catch (err) {
      setTreeError(err.message || "Failed to delete workspace.");
    } finally {
      setIsDeleting(false);
    }
  }

  async function handleSignOut() {
    if (supabase) {
      await supabase.auth.signOut();
    }
    navigate("/", { replace: true });
  }

  async function handleRunFullAnalyze() {
    if (!project?.project_id) return;
    setActiveTab("overview");
    setIsLoadingDeps(true);
    setIsLoadingOverview(true);
    setDepsError("");
    setOverviewError("");
    try {
      const res = await analyzeProject(project.project_id);
      setDependencies(res.dependencies);
      if (res.ai_status === "ready" && res.understanding) {
        setUnderstandingResult({
          project_id: res.project_id,
          model: res.model,
          cached: res.cached,
          understanding: res.understanding,
        });
      } else {
        setUnderstandingResult(null);
        setOverviewError(
          res.ai_message || "Gemini project understanding is unavailable."
        );
      }
    } catch (err) {
      setOverviewError(err.message || "Failed to analyze project.");
    } finally {
      setIsLoadingDeps(false);
      setIsLoadingOverview(false);
    }
  }

  async function handleGenerateOverview() {
    if (!project?.project_id || isLoadingOverview) return;
    setIsLoadingOverview(true);
    setOverviewError("");
    try {
      const result = await getProjectUnderstanding(project.project_id);
      setUnderstandingResult(result);
    } catch (err) {
      setOverviewError(err.message || "Failed to generate overview.");
    } finally {
      setIsLoadingOverview(false);
    }
  }

  async function handleExplainSelectedFile() {
    if (!project?.project_id || !selectedPath || isLoadingExplain) return;
    setIsLoadingExplain(true);
    setExplainError("");
    try {
      const result = await explainFile(project.project_id, selectedPath, snapshotView);
      setFileExplanations((prev) => ({
        ...prev,
        [`${snapshotView}:${selectedPath}`]: result,
      }));
    } catch (err) {
      setExplainError(err.message || "Failed to explain selected file.");
    } finally {
      setIsLoadingExplain(false);
    }
  }

  async function handleGenerateOrganizePlan() {
    if (!project?.project_id || isPlanningOrganize) return;
    setIsPlanningOrganize(true);
    setOrganizeError("");
    setOrganizeApplyMsg("");
    try {
      const res = await createOrganizePlan(project.project_id);
      setOrganizePlan(res);
    } catch (err) {
      setOrganizeError(err.message || "Failed to generate Organize plan.");
    } finally {
      setIsPlanningOrganize(false);
    }
  }

  async function handleApplyOrganize(approvedOps) {
    if (!project?.project_id || !approvedOps.length || isApplyingOrganize) return;
    setIsApplyingOrganize(true);
    setOrganizeError("");
    setOrganizeApplyMsg("");
    try {
      const res = await applyOrganizePlan(project.project_id, approvedOps);
      setDiffData(res.diff);
      setSnapshotView("working");
      setOrganizeApplyMsg(
        `Applied ${res.applied_moves_count} move(s) to working/ (${res.rewritten_files_count} file(s) with rewritten imports).`
      );
      await Promise.all([refreshWorkspaceSnapshot("working"), loadSavedProjects()]);
    } catch (err) {
      setOrganizeError(err.message || "Failed to apply Organize plan.");
    } finally {
      setIsApplyingOrganize(false);
    }
  }

  async function handleGenerateReconstructPlan() {
    if (!project?.project_id || isPlanningReconstruct) return;
    setIsPlanningReconstruct(true);
    setReconstructError("");
    setReconstructApplyMsg("");
    try {
      const res = await createReconstructPlan(project.project_id);
      setReconstructPlan(res);
    } catch (err) {
      setReconstructError(err.message || "Failed to generate Reconstruct plan.");
    } finally {
      setIsPlanningReconstruct(false);
    }
  }

  async function handleApplyReconstruct(approvedOps) {
    if (!project?.project_id || !approvedOps.length || isApplyingReconstruct) return;
    setIsApplyingReconstruct(true);
    setReconstructError("");
    setReconstructApplyMsg("");
    try {
      const res = await applyReconstructPlan(project.project_id, approvedOps);
      setDiffData(res.diff);
      setSnapshotView("working");
      setReconstructApplyMsg(
        `Applied ${res.applied_moves_count} reconstruction move(s) to working/ (${res.rewritten_files_count} file(s) updated).`
      );
      await Promise.all([refreshWorkspaceSnapshot("working"), loadSavedProjects()]);
    } catch (err) {
      setReconstructError(err.message || "Failed to apply Reconstruct plan.");
    } finally {
      setIsApplyingReconstruct(false);
    }
  }

  const activeSnapshot = project?.active_snapshot || "original";
  const hasWorking = Boolean(project?.has_working_snapshot);

  return (
    <div className={styles.shell}>
      <div className={styles.topbar} role="banner">
        <div className={styles.leftGroup}>
          <Link to="/" className={styles.backLink}>
            <ArrowLeft size={13} /> Home
          </Link>
          <span className={styles.brandText}>RepoGenius AI</span>
          {savedProjects.length > 0 && (
            <select
              aria-label="Switch saved project"
              className={styles.projectSelect}
              value={projectId || ""}
              onChange={(event) => {
                const nextId = event.target.value;
                if (nextId) {
                  navigate(`/workspace/${nextId}`);
                } else {
                  navigate("/workspace");
                }
              }}
            >
              <option value="">Saved projects ({savedProjects.length})</option>
              {savedProjects.map((item) => (
                <option key={item.project_id} value={item.project_id}>
                  {item.name} ({item.file_count} files)
                </option>
              ))}
            </select>
          )}
          {project && (
            <>
              <div className={styles.projectBadge} title={project.name}>
                <span>{project.name}</span>
                <span className={styles.sourceTag}>· {project.source_type}</span>
              </div>
              {hasWorking ? (
                <div className={styles.snapshotSwitch} role="group" aria-label="Snapshot selector">
                  <button
                    type="button"
                    className={`${styles.snapshotBtn} ${activeSnapshot === "original" ? styles.snapshotBtnActive : ""}`}
                    onClick={() => handleSwitchSnapshot("original")}
                  >
                    Original
                  </button>
                  <button
                    type="button"
                    className={`${styles.snapshotBtn} ${activeSnapshot === "working" ? styles.snapshotBtnActive : ""}`}
                    onClick={() => handleSwitchSnapshot("working")}
                  >
                    Working{project.transform_mode ? ` · ${project.transform_mode}` : ""}
                  </button>
                </div>
              ) : (
                <span className={styles.projectBadge}>SNAPSHOT · ORIGINAL</span>
              )}
            </>
          )}
        </div>

        <div className={styles.rightGroup}>
          {project && (
            <>
              {hasWorking && (
                <button
                  type="button"
                  className={styles.actionBtn}
                  onClick={handleResetToOriginal}
                  disabled={isResetting}
                >
                  <RotateCcw size={13} /> {isResetting ? "Resetting..." : "Reset to Original"}
                </button>
              )}
              <button
                type="button"
                className={styles.actionBtn}
                onClick={handleRunFullAnalyze}
                disabled={isLoadingOverview || isLoadingDeps}
              >
                <Sparkles size={13} />{" "}
                {isLoadingOverview ? "Analyzing..." : "Analyze Repo"}
              </button>
              <ExportButton projectId={project.project_id} />
              <button
                type="button"
                className={styles.actionBtn}
                onClick={() => navigate("/workspace")}
              >
                <Plus size={13} /> New Upload
              </button>
              <button
                type="button"
                className={styles.actionBtn}
                onClick={handleDeleteCurrent}
                disabled={isDeleting}
              >
                <Trash2 size={13} /> {isDeleting ? "Deleting..." : "Delete"}
              </button>
            </>
          )}

          {session?.user && (
            <button
              type="button"
              className={styles.actionBtn}
              onClick={handleSignOut}
              title={session.user.email || "Sign out"}
            >
              <LogOut size={13} /> Sign Out
            </button>
          )}

          <div className={styles.themeSwitch} role="group" aria-label="Color theme">
            <button
              type="button"
              className={`${styles.themeBtn} ${theme === "dark" ? styles.themeBtnActive : ""}`}
              onClick={() => handleThemeSwitch("dark")}
              aria-label="Dark mode"
              title="Dark mode"
              aria-pressed={theme === "dark"}
            >
              <Moon size={13} />
            </button>
            <button
              type="button"
              className={`${styles.themeBtn} ${theme === "light" ? styles.themeBtnActive : ""}`}
              onClick={() => handleThemeSwitch("light")}
              aria-label="Light mode"
              title="Light mode"
              aria-pressed={theme === "light"}
            >
              <Sun size={13} />
            </button>
          </div>
        </div>
      </div>

      {!projectId ? (
        <main className={styles.mainUpload}>
          <UploadPanel
            onUploadSubmit={handleUploadSubmit}
            isUploading={isUploading}
            progress={uploadProgress}
            error={uploadError}
          />
          <section className={styles.savedSection} aria-label="Saved repositories">
            <div className={styles.savedHeader}>
              <h2 className={styles.savedTitle}>Your Saved Repositories</h2>
              <span className={styles.savedTag}>
                {persistenceMode === "supabase" ? "Supabase Synced" : "Workspace History"}
              </span>
            </div>
            {isLoadingProjects ? (
              <div className={styles.savedNotice}>Loading saved repositories...</div>
            ) : projectsError ? (
              <div className={styles.savedNotice}>{projectsError}</div>
            ) : savedProjects.length === 0 ? (
              <div className={styles.savedNotice}>
                No saved repositories yet. Upload a ZIP archive or project folder above to start.
              </div>
            ) : (
              <div className={styles.savedList}>
                {savedProjects.map((item) => (
                  <button
                    key={item.project_id}
                    type="button"
                    className={styles.savedCard}
                    onClick={() => navigate(`/workspace/${item.project_id}`)}
                  >
                    <span className={styles.savedCardName}>{item.name}</span>
                    <span className={styles.savedCardMeta}>
                      {item.file_count} files · {item.status}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </section>
        </main>
      ) : isLoadingTree ? (
        <main className={styles.centerState}>
          <div className={styles.stateBox}>
            <h2>Loading repository...</h2>
            <p>Fetching project structure and file metadata from workspace.</p>
          </div>
        </main>
      ) : treeError ? (
        <main className={styles.centerState}>
          <div className={styles.stateBox}>
            <h2>Workspace unavailable</h2>
            <p>{treeError}</p>
            <button
              type="button"
              className={styles.actionBtn}
              onClick={() => navigate("/workspace", { replace: true })}
            >
              Upload a new project
            </button>
          </div>
        </main>
      ) : project ? (
        <main className={styles.workspaceGrid}>
          <RepoExplorer
            project={project}
            selectedPath={selectedPath}
            onSelectFile={(path) => handleSelectFile(path, project.project_id)}
          />
          <CodePreview
            file={fileData}
            isLoading={isLoadingFile}
            error={fileError}
          />
          <aside className={styles.intelPane} aria-label="Code intelligence panels">
            <div className={styles.tabBar} role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "explain"}
                className={`${styles.tabBtn} ${activeTab === "explain" ? styles.tabBtnActive : ""}`}
                onClick={() => setActiveTab("explain")}
              >
                <Sparkles size={11} /> Explain
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "dependencies"}
                className={`${styles.tabBtn} ${activeTab === "dependencies" ? styles.tabBtnActive : ""}`}
                onClick={() => setActiveTab("dependencies")}
              >
                <GitBranch size={11} /> Deps
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "overview"}
                className={`${styles.tabBtn} ${activeTab === "overview" ? styles.tabBtnActive : ""}`}
                onClick={() => setActiveTab("overview")}
              >
                <Layers size={11} /> Overview
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "organize"}
                className={`${styles.tabBtn} ${activeTab === "organize" ? styles.tabBtnActive : ""}`}
                onClick={() => setActiveTab("organize")}
              >
                <FolderTree size={11} /> Organize
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "reconstruct"}
                className={`${styles.tabBtn} ${activeTab === "reconstruct" ? styles.tabBtnActive : ""}`}
                onClick={() => setActiveTab("reconstruct")}
              >
                <Wrench size={11} /> Reconst.
              </button>
            </div>
            <div className={styles.tabBody}>
              {activeTab === "explain" && (
                <AiExplanationPanel
                  selectedPath={selectedPath}
                  selectedFile={fileData}
                  explanationResult={
                    selectedPath ? fileExplanations[`${snapshotView}:${selectedPath}`] : null
                  }
                  isLoading={isLoadingExplain}
                  error={explainError}
                  onExplain={handleExplainSelectedFile}
                />
              )}
              {activeTab === "dependencies" && (
                <DependenciesPanel
                  dependencies={dependencies}
                  selectedPath={selectedPath}
                  isLoading={isLoadingDeps}
                  error={depsError}
                  onRefresh={() => loadDependencies(project.project_id)}
                  onSelectFile={(path) => handleSelectFile(path, project.project_id)}
                />
              )}
              {activeTab === "overview" && (
                <ProjectOverviewPanel
                  understandingResult={understandingResult}
                  isLoading={isLoadingOverview}
                  error={overviewError}
                  onGenerate={handleGenerateOverview}
                  onSelectFile={(path) => handleSelectFile(path, project.project_id)}
                  availableFiles={availableFiles}
                />
              )}
              {activeTab === "organize" && (
                <OrganizePanel
                  availableFiles={availableFiles}
                  plan={organizePlan}
                  diff={diffData}
                  isPlanning={isPlanningOrganize}
                  isApplying={isApplyingOrganize}
                  error={organizeError}
                  applyMessage={organizeApplyMsg}
                  onGeneratePlan={handleGenerateOrganizePlan}
                  onApplySelected={handleApplyOrganize}
                />
              )}
              {activeTab === "reconstruct" && (
                <ReconstructPanel
                  plan={reconstructPlan}
                  diff={diffData}
                  isPlanning={isPlanningReconstruct}
                  isApplying={isApplyingReconstruct}
                  error={reconstructError}
                  applyMessage={reconstructApplyMsg}
                  onGeneratePlan={handleGenerateReconstructPlan}
                  onApplySelected={handleApplyReconstruct}
                />
              )}
            </div>
          </aside>
        </main>
      ) : null}
    </div>
  );
}
