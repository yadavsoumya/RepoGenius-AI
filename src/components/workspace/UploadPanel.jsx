import { useRef, useState } from "react";
import {
  AlertCircle,
  FileArchive,
  FileCode2,
  FolderUp,
  Upload,
  X,
} from "lucide-react";
import styles from "./UploadPanel.module.css";

function formatBytes(bytes) {
  if (!bytes) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

async function readAllDirectoryEntries(directoryReader) {
  const entries = [];
  while (true) {
    const batch = await new Promise((resolve, reject) => {
      directoryReader.readEntries(resolve, reject);
    });
    if (!batch.length) break;
    entries.push(...batch);
  }
  return entries;
}

async function collectFilesFromEntry(entry, prefix = "") {
  if (!entry) return [];
  if (entry.isFile) {
    const file = await new Promise((resolve, reject) => {
      entry.file(resolve, reject);
    });
    const relPath = prefix ? `${prefix}/${file.name}` : file.name;
    try {
      Object.defineProperty(file, "webkitRelativePath", {
        value: relPath,
        configurable: true,
      });
    } catch {
      // Some browsers lock webkitRelativePath; backend falls back cleanly to file.name
    }
    return [file];
  }
  if (entry.isDirectory) {
    const reader = entry.createReader();
    const children = await readAllDirectoryEntries(reader);
    const nextPrefix = prefix ? `${prefix}/${entry.name}` : entry.name;
    const nested = await Promise.all(
      children.map((child) => collectFilesFromEntry(child, nextPrefix))
    );
    return nested.flat();
  }
  return [];
}

async function extractDroppedFiles(dataTransfer) {
  const items = Array.from(dataTransfer.items || []);
  const hasEntries =
    items.length > 0 && typeof items[0].webkitGetAsEntry === "function";

  if (hasEntries) {
    const collected = await Promise.all(
      items.map((item) => collectFilesFromEntry(item.webkitGetAsEntry()))
    );
    const flattened = collected.flat();
    if (flattened.length > 0) return flattened;
  }
  return Array.from(dataTransfer.files || []);
}

export default function UploadPanel({
  onUploadSubmit,
  onGithubImport,
  isUploading,
  progress,
  error,
  guestLimits = null,
}) {
  const filePickerRef = useRef(null);
  const folderPickerRef = useRef(null);
  const [isDragging, setIsDragging] = useState(false);
  const [selectedFiles, setSelectedFiles] = useState([]);
  const [projectName, setProjectName] = useState("");
  const [githubUrl, setGithubUrl] = useState("");
  const [localError, setLocalError] = useState("");

  function handleSelection(rawList) {
    const list = Array.from(rawList || []);
    if (!list.length) return;
    setLocalError("");

    const zipItems = list.filter((item) => item.name.toLowerCase().endsWith(".zip"));
    if (zipItems.length > 1 || (zipItems.length === 1 && list.length > 1)) {
      setLocalError("Upload either a single .zip archive or source files, not mixed.");
      return;
    }

    setSelectedFiles(list);
  }

  async function handleDrop(event) {
    event.preventDefault();
    setIsDragging(false);
    if (isUploading) return;
    try {
      const dropped = await extractDroppedFiles(event.dataTransfer);
      handleSelection(dropped);
    } catch {
      setLocalError("Failed to read dropped items. Try selecting files or a .zip archive.");
    }
  }

  function clearSelection() {
    setSelectedFiles([]);
    setLocalError("");
    if (filePickerRef.current) filePickerRef.current.value = "";
    if (folderPickerRef.current) folderPickerRef.current.value = "";
  }

  function handleSubmit(event) {
    event.preventDefault();
    if (!selectedFiles.length || isUploading) return;

    const isZip =
      selectedFiles.length === 1 &&
      selectedFiles[0].name.toLowerCase().endsWith(".zip");

    if (guestLimits?.max_upload_mb && totalSize > guestLimits.max_upload_mb * 1024 * 1024) {
      setLocalError(
        `Guest uploads are limited to ${guestLimits.max_upload_mb} MB. Sign up for larger repositories.`
      );
      return;
    }

    if (!isZip && guestLimits?.max_file_count && selectedFiles.length > guestLimits.max_file_count) {
      setLocalError(
        `Guest uploads allow up to ${guestLimits.max_file_count} files per repository. Sign up for higher limits.`
      );
      return;
    }

    onUploadSubmit({
      zipFile: isZip ? selectedFiles[0] : null,
      files: isZip ? [] : selectedFiles,
      projectName,
    });
  }

  function handleGithubSubmit(event) {
    event.preventDefault();
    if (!githubUrl.trim() || isUploading) return;
    setLocalError("");
    onGithubImport({ url: githubUrl.trim(), projectName });
  }

  const totalSize = selectedFiles.reduce((acc, item) => acc + (item.size || 0), 0);
  const isSingleZip =
    selectedFiles.length === 1 &&
    selectedFiles[0].name.toLowerCase().endsWith(".zip");
  const displayError = localError || error;

  return (
    <div className={styles.panel}>
      <div className={styles.header}>
        <div className={styles.kicker}>WORKSPACE / FILE INGESTION</div>
        <h1 className={styles.title}>Add a codebase to check.</h1>
        <p className={styles.subtitle}>
          Paste a public GitHub link, or drop a project <code>.zip</code> archive, a folder, or individual source files.
          Files are stored read-only and never executed.
        </p>
      </div>

      <form className={styles.fieldRow} onSubmit={handleGithubSubmit}>
        <label className={styles.label} htmlFor="workspaceGithubUrl">
          GitHub Repository
        </label>
        <div className={styles.urlRow}>
          <input
            id="workspaceGithubUrl"
            type="text"
            inputMode="url"
            className={styles.input}
            placeholder="https://github.com/owner/repo"
            value={githubUrl}
            onChange={(e) => setGithubUrl(e.target.value)}
            disabled={isUploading}
            maxLength={300}
          />
          <button
            type="submit"
            className={styles.submitBtn}
            disabled={!githubUrl.trim() || isUploading}
          >
            Import
          </button>
        </div>
      </form>

      <form onSubmit={handleSubmit}>
      <div className={styles.fieldRow}>
        <label className={styles.label} htmlFor="workspaceProjectName">
          Project Name (Optional)
        </label>
        <input
          id="workspaceProjectName"
          type="text"
          className={styles.input}
          placeholder="Auto-detected from archive or folder"
          value={projectName}
          onChange={(e) => setProjectName(e.target.value)}
          disabled={isUploading}
          maxLength={80}
        />
      </div>

      <div
        className={`${styles.dropzone} ${isDragging ? styles.dropzoneActive : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          if (!isUploading) setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
      >
        <div className={styles.dropIcon} aria-hidden="true">
          <Upload size={20} />
        </div>
        <p className={styles.dropTitle}>Drag and drop files, a folder, or a .zip</p>
        <p className={styles.dropHint}>
          Ignored folders like <code>node_modules</code>, <code>.git</code>, and{" "}
          <code>dist</code> are automatically filtered out.
        </p>
        <div className={styles.pickerActions}>
          <button
            type="button"
            className={styles.pickBtn}
            onClick={() => filePickerRef.current?.click()}
            disabled={isUploading}
          >
            <FileArchive size={15} /> Choose .zip or files
          </button>
          <button
            type="button"
            className={styles.pickBtn}
            onClick={() => folderPickerRef.current?.click()}
            disabled={isUploading}
          >
            <FolderUp size={15} /> Choose folder
          </button>
        </div>

        <input
          ref={filePickerRef}
          type="file"
          multiple
          className={styles.hiddenInput}
          onChange={(e) => handleSelection(e.target.files)}
        />
        <input
          ref={folderPickerRef}
          type="file"
          multiple
          webkitdirectory=""
          directory=""
          className={styles.hiddenInput}
          onChange={(e) => handleSelection(e.target.files)}
        />
      </div>

      {selectedFiles.length > 0 && (
        <div className={styles.queueBox}>
          <div className={styles.queueInfo}>
            <div className={styles.queueSummary}>
              {isSingleZip ? <FileArchive size={15} /> : <FileCode2 size={15} />}
              {isSingleZip
                ? selectedFiles[0].name
                : `${selectedFiles.length} source file${selectedFiles.length === 1 ? "" : "s"} ready`}
            </div>
            <div className={styles.queueMeta}>
              Total size: {formatBytes(totalSize)}
              {!isSingleZip &&
                ` · ${selectedFiles
                  .slice(0, 3)
                  .map((f) => f.webkitRelativePath || f.name)
                  .join(", ")}${selectedFiles.length > 3 ? ", ..." : ""}`}
            </div>
          </div>
          {!isUploading && (
            <button type="button" className={styles.clearBtn} onClick={clearSelection}>
              <X size={13} /> Clear
            </button>
          )}
        </div>
      )}

      {isUploading && (
        <div className={styles.progressWrap} role="status" aria-live="polite">
          <div className={styles.progressLabel}>
            <span>
              {progress.phase === "importing"
                ? "Importing from GitHub..."
                : progress.phase === "processing"
                ? "Validating and indexing workspace..."
                : "Uploading payload..."}
            </span>
            {progress.phase !== "importing" && <span>{progress.percent}%</span>}
          </div>
          <div className={styles.progressTrack}>
            <div className={styles.progressBar} style={{ width: `${progress.percent}%` }} />
          </div>
        </div>
      )}

      {displayError && (
        <div className={styles.errorBox} role="alert">
          <AlertCircle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{displayError}</span>
        </div>
      )}

      <div className={styles.submitRow}>
        <span className={styles.guardNote}>
          {guestLimits
            ? `Temporary guest sandbox · Max ${guestLimits.max_upload_mb} MB / ${guestLimits.max_file_count} files · ${guestLimits.ai_max_requests} AI calls/hr`
            : "Read-only workspace · Path traversal & zip-bomb protected"}
        </span>
        <button
          type="submit"
          className={styles.submitBtn}
          disabled={!selectedFiles.length || isUploading}
        >
          {isUploading ? "Creating workspace..." : "Open Repository Explorer →"}
        </button>
      </div>
      </form>
    </div>
  );
}
