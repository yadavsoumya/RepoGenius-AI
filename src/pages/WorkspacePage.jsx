import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  BadgeCheck,
  FolderTree,
  GitBranch,
  Layers,
  Lock,
  LogOut,
  Moon,
  Plus,
  RotateCcw,
  Sparkles,
  Sun,
  Trash2,
  UserPlus,
  Wrench,
} from "lucide-react";
import AiExplanationPanel from "../components/workspace/AiExplanationPanel.jsx";
import ClaimsPanel from "../components/workspace/ClaimsPanel.jsx";
import CodePreview from "../components/workspace/CodePreview.jsx";
import DependenciesPanel from "../components/workspace/DependenciesPanel.jsx";
import ExportButton from "../components/workspace/ExportButton.jsx";
import OrganizePanel from "../components/workspace/OrganizePanel.jsx";
import ProjectOverviewPanel from "../components/workspace/ProjectOverviewPanel.jsx";
import ReconstructPanel from "../components/workspace/ReconstructPanel.jsx";
import RepoExplorer from "../components/workspace/RepoExplorer.jsx";
import UploadPanel from "../components/workspace/UploadPanel.jsx";
import {
  clearGuestSession,
  fetchGuestStatus,
  getGuestSession,
} from "../lib/guestSession.js";
import { isSupabaseConfigured, supabase } from "../lib/supabaseClient.js";
import {
  applyTheme,
  getActiveTheme,
  THEME_STORAGE_KEY,
} from "../lib/theme.js";
import {
  analyzeProject,
  checkClaims,
  explainFile,
  getProjectDependencies,
  getProjectUnderstanding,
} from "../services/analysisApi.js";
import {
  deleteProject,
  getProjectFile,
  getProjectTree,
  importGithubProject,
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

// The files stay in this tab, so a guest whose session is lost does not have to pick them again.
let recentUpload = null;

export default function WorkspacePage({ session = null }) {
  const { projectId } = useParams();
  const location = useLocation();
  const navigate = useNavigate();

  const isGuest = Boolean(session?.isGuest);
  const activeGuestSession = isGuest ? session?.guest || getGuestSession() : null;
  const [guestStatus, setGuestStatus] = useState(null);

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
  const [activeTab, setActiveTab] = useState("claims"); // claims | explain | dependencies | overview | organize | reconstruct
  const [dependencies, setDependencies] = useState(null);
  const [isLoadingDeps, setIsLoadingDeps] = useState(false);
  const [depsError, setDepsError] = useState("");

  const [claimsResult, setClaimsResult] = useState(null);
  const [isCheckingClaims, setIsCheckingClaims] = useState(false);
  const [claimsError, setClaimsError] = useState("");
  const [highlight, setHighlight] = useState(null);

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

  // The server no longer knows this guest: start again with the same link or files.
  const pageState = useRef(null);
  pageState.current = location.state;
  const runningImport = useRef(null);
  const guestToken = session?.guest?.guest_token;
  const endLostGuest = useCallback((checkAfter = false) => {
    const current = getGuestSession();
    if (current && current.guest_token !== guestToken) return; // Already replaced.
    const { githubUrl, checkClaims: wasChecking } = pageState.current || {};
    const source =
      runningImport.current ||
      (githubUrl && { githubUrl, checkClaims: wasChecking }) ||
      (recentUpload && recentUpload.projectId === projectId && { restoreUpload: true });
    const state = source ? { ...source, checkClaims: checkAfter || source.checkClaims } : null;
    clearGuestSession();
    navigate(isSupabaseConfigured ? "/auth" : "/workspace", { replace: true, state });
  }, [guestToken, navigate, projectId]);

  const loadSavedProjects = useCallback(async () => {
    setIsLoadingProjects(true);
    setProjectsError("");
    try {
      const result = await listProjects();
      setSavedProjects(Array.isArray(result?.projects) ? result.projects : []);
      setPersistenceMode(result?.persistence || "");
    } catch (err) {
      if (isGuest && err?.status === 401) {
        endLostGuest();
        return;
      }
      setProjectsError(err?.message || "Failed to load saved projects.");
    } finally {
      setIsLoadingProjects(false);
    }
  }, [isGuest, endLostGuest]);

  const refreshGuestQuota = useCallback(async () => {
    if (!isGuest) {
      setGuestStatus(null);
      return;
    }
    const statusData = await fetchGuestStatus();
    if (statusData === null) {
      endLostGuest();
      return;
    }
    if (statusData) setGuestStatus(statusData);
  }, [isGuest, endLostGuest]);

  useEffect(() => {
    loadSavedProjects();
    refreshGuestQuota();
  }, [loadSavedProjects, refreshGuestQuota, session?.user?.id, activeGuestSession?.guest_id]);

  useEffect(() => {
    setSnapshotView("auto");
    setDependencies(null);
    setDepsError("");
    setClaimsResult(null);
    setClaimsError("");
    setHighlight(null);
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
      if (location.state.checkClaims) {
        handleCheckClaims(projectId);
      }
      if (!isGuest) {
        loadDiff(projectId);
      }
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
        if (!isGuest) {
          loadDiff(projectId);
        }
      })
      .catch((err) => {
        if (cancelled) return;
        if (isGuest && err?.status === 401) {
          endLostGuest();
          return;
        }
        setProject(null);
        setTreeError(err.message || "Failed to load project workspace.");
      })
      .finally(() => {
        if (!cancelled) setIsLoadingTree(false);
      });

    return () => {
      cancelled = true;
    };
  }, [projectId, location.state, handleSelectFile, loadDependencies, loadDiff, isGuest, navigate]);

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

  async function handleUploadSubmit({ zipFile, files, projectName, checkClaims: thenCheck = false }) {
    const upload = { zipFile, files, projectName };
    recentUpload = upload;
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
      if (isGuest && getGuestSession()?.guest_token !== guestToken) return;
      upload.projectId = created.project_id;
      navigate(`/workspace/${created.project_id}`, {
        state: { initialProject: created, checkClaims: thenCheck },
      });
      loadSavedProjects();
      refreshGuestQuota();
    } catch (err) {
      if (isGuest && err?.status === 401) {
        endLostGuest();
        return;
      }
      recentUpload = null;
      setUploadError(err.message || "Upload failed.");
    } finally {
      setIsUploading(false);
    }
  }

  async function handleGithubImport({ url, projectName, checkClaims: thenCheck = false }) {
    runningImport.current = { githubUrl: url, checkClaims: thenCheck };
    setIsUploading(true);
    setUploadError("");
    setUploadProgress({ percent: 100, phase: "importing" });
    try {
      const created = await importGithubProject(url, projectName);
      if (isGuest && getGuestSession()?.guest_token !== guestToken) return;
      runningImport.current = null;
      navigate(`/workspace/${created.project_id}`, {
        replace: Boolean(pageState.current?.githubUrl), // So Back does not import it again.
        state: { initialProject: created, checkClaims: thenCheck, githubUrl: url },
      });
      loadSavedProjects();
      refreshGuestQuota();
    } catch (err) {
      if (isGuest && err?.status === 401) {
        endLostGuest();
        return;
      }
      runningImport.current = null;
      setUploadError(err.message || "Import failed.");
    } finally {
      setIsUploading(false);
    }
  }

  // Work that arrives with the page: a link pasted on the homepage, or what a lost session was doing.
  const importStarted = useRef(false);
  useEffect(() => {
    const { githubUrl, restoreUpload, checkClaims: thenCheck } = location.state || {};
    if (projectId || importStarted.current) return;
    if (githubUrl) {
      importStarted.current = true;
      handleGithubImport({ url: githubUrl, checkClaims: thenCheck });
    } else if (restoreUpload && recentUpload) {
      importStarted.current = true;
      handleUploadSubmit({ ...recentUpload, checkClaims: thenCheck });
    }
  }, []);

  async function handleCheckClaims(targetProjectId) {
    if (isCheckingClaims) return;
    setIsCheckingClaims(true);
    setClaimsError("");
    try {
      setClaimsResult(await checkClaims(targetProjectId));
    } catch (err) {
      if (isGuest && err?.status === 401) {
        endLostGuest(true);
        return;
      }
      setClaimsError(err.message || "Failed to check README claims.");
    } finally {
      setIsCheckingClaims(false);
      refreshGuestQuota();
    }
  }

  function handleOpenEvidence({ path, start_line: start, end_line: end }) {
    setHighlight({ path, start, end });
    if (path !== selectedPath) handleSelectFile(path, project.project_id);
  }

  async function handleDeleteCurrent() {
    if (!project?.project_id || isDeleting) return;
    setIsDeleting(true);
    try {
      await deleteProject(project.project_id);
      await Promise.all([loadSavedProjects(), refreshGuestQuota()]);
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
    clearGuestSession();
    navigate("/", { replace: true });
  }

  function handleExitGuest() {
    clearGuestSession();
    navigate("/auth", { replace: true });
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
      refreshGuestQuota();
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
      refreshGuestQuota();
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
      refreshGuestQuota();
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
  const guestLimits = guestStatus?.limits || activeGuestSession?.limits || null;
  const guestAiRemaining =
    guestStatus?.ai_remaining ?? guestLimits?.ai_max_requests ?? null;
  const guestAiLimit =
    guestStatus?.ai_limit ?? guestLimits?.ai_max_requests ?? null;

  function renderGuestFeatureGate(featureTitle, description) {
    return (
      <div className={styles.gatedPanel}>
        <div className={styles.gatedIcon}>
          <Lock size={16} />
        </div>
        <h3>{featureTitle}</h3>
        <p>{isSupabaseConfigured ? description : "Accounts are closed on this demo."}</p>
        {isSupabaseConfigured && (
          <div className={styles.gatedActions}>
            <button
              type="button"
              className={styles.primaryActionBtn}
              onClick={() => navigate("/auth?mode=signup")}
            >
              <UserPlus size={13} /> Sign Up to Unlock
            </button>
            <button
              type="button"
              className={styles.actionBtn}
              onClick={() => navigate("/auth")}
            >
              Sign In
            </button>
          </div>
        )}
      </div>
    );
  }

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
              {isGuest ? (
                <span className={styles.projectBadge}>GUEST · TEMPORARY</span>
              ) : hasWorking ? (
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
          {isGuest && guestAiRemaining !== null && guestAiLimit !== null && (
            <span className={styles.projectBadge} title="Server-enforced guest AI quota per hour">
              AI {guestAiRemaining}/{guestAiLimit} left
            </span>
          )}
          {project && (
            <>
              {hasWorking && !isGuest && (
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
              {(!isGuest || isSupabaseConfigured) && (
                <ExportButton
                  projectId={project.project_id}
                  isGuest={isGuest}
                  onRequireAccount={() => navigate("/auth?mode=signup")}
                />
              )}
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

          {isGuest ? (
            <>
              {isSupabaseConfigured && (
                <button
                  type="button"
                  className={styles.primaryActionBtn}
                  onClick={() => navigate("/auth?mode=signup")}
                >
                  <UserPlus size={13} /> Sign Up to Save
                </button>
              )}
              {isSupabaseConfigured && (
                <button
                  type="button"
                  className={styles.actionBtn}
                  onClick={handleExitGuest}
                >
                  <LogOut size={13} /> Exit Guest
                </button>
              )}
            </>
          ) : session?.user ? (
            <button
              type="button"
              className={styles.actionBtn}
              onClick={handleSignOut}
              title={session.user.email || "Sign out"}
            >
              <LogOut size={13} /> Sign Out
            </button>
          ) : null}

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
          {isGuest && (
            <section className={styles.guestBanner} aria-label="Guest mode limits">
              <div className={styles.guestBannerCopy}>
                <strong>Guest Mode (Temporary Sandbox)</strong>
                <span>
                  Uploads are temporary (up to {guestLimits?.max_projects ?? 2} projects,{" "}
                  {guestLimits?.max_upload_mb ?? 5} MB / {guestLimits?.max_file_count ?? 200} files
                  each, {guestLimits?.ai_max_requests ?? 5} AI calls/hr) and are not saved to
                  cloud storage.
                  {isSupabaseConfigured &&
                    " Sign up to save projects and unlock Organize Mode, Reconstruct Mode, and ZIP Export."}
                </span>
              </div>
              {isSupabaseConfigured && (
                <button
                  type="button"
                  className={styles.primaryActionBtn}
                  onClick={() => navigate("/auth?mode=signup")}
                >
                  <UserPlus size={13} /> Create Free Account
                </button>
              )}
            </section>
          )}
          <UploadPanel
            onUploadSubmit={handleUploadSubmit}
            onGithubImport={handleGithubImport}
            initialGithubUrl={location.state?.githubUrl}
            isUploading={isUploading}
            progress={uploadProgress}
            error={uploadError}
            guestLimits={isGuest ? guestLimits : null}
          />
          <section className={styles.savedSection} aria-label="Saved repositories">
            <div className={styles.savedHeader}>
              <h2 className={styles.savedTitle}>
                {isGuest ? "Temporary Guest Repositories" : "Your Saved Repositories"}
              </h2>
              <span className={styles.savedTag}>
                {isGuest || persistenceMode === "guest"
                  ? "Temporary · Not Saved"
                  : persistenceMode === "supabase"
                    ? "Supabase Synced"
                    : "Workspace History"}
              </span>
            </div>
            {isLoadingProjects ? (
              <div className={styles.savedNotice}>Loading repositories...</div>
            ) : projectsError ? (
              <div className={styles.savedNotice}>{projectsError}</div>
            ) : savedProjects.length === 0 ? (
              <div className={styles.savedNotice}>
                {isGuest
                  ? "No temporary repositories yet. Upload a small project above to explore and run limited AI analysis."
                  : "No saved repositories yet. Upload a ZIP archive or project folder above to start."}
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
            highlight={highlight}
          />
          <aside className={styles.intelPane} aria-label="Code intelligence panels">
            <div className={styles.tabBar} role="tablist">
              <button
                type="button"
                role="tab"
                aria-selected={activeTab === "claims"}
                className={`${styles.tabBtn} ${activeTab === "claims" ? styles.tabBtnActive : ""}`}
                onClick={() => setActiveTab("claims")}
              >
                <BadgeCheck size={11} /> Claims
              </button>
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
              {activeTab === "claims" && (
                <ClaimsPanel
                  result={claimsResult?.project_id === projectId ? claimsResult : null}
                  isLoading={isCheckingClaims}
                  error={claimsError}
                  onCheck={() => handleCheckClaims(project.project_id)}
                  onOpenEvidence={handleOpenEvidence}
                />
              )}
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
              {activeTab === "organize" &&
                (isGuest ? (
                  renderGuestFeatureGate(
                    "Organize Mode requires an account",
                    "Create a free RepoGenius account to generate AI folder organization plans, rewrite relative imports, save projects persistently, and export ZIP archives."
                  )
                ) : (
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
                ))}
              {activeTab === "reconstruct" &&
                (isGuest ? (
                  renderGuestFeatureGate(
                    "Reconstruct Mode requires an account",
                    "Create a free RepoGenius account to restructure architecture, fix circular dependencies with AST diffs, save repositories, and export updated ZIPs."
                  )
                ) : (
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
                ))}
            </div>
          </aside>
        </main>
      ) : null}
    </div>
  );
}
