import { useState } from "react";
import { Download, Loader2, Lock } from "lucide-react";
import { downloadProjectExport } from "../../services/projectApi.js";
import styles from "./ExportButton.module.css";

export default function ExportButton({
  projectId,
  isGuest = false,
  onRequireAccount = null,
}) {
  const [includeReport, setIncludeReport] = useState(true);
  const [isExporting, setIsExporting] = useState(false);
  const [error, setError] = useState("");

  async function handleExport() {
    if (!projectId || isExporting) return;
    setIsExporting(true);
    setError("");
    try {
      await downloadProjectExport(projectId, includeReport);
    } catch (err) {
      setError(err?.message || "Failed to export project archive.");
    } finally {
      setIsExporting(false);
    }
  }

  if (isGuest) {
    return (
      <div className={styles.wrap}>
        <button
          type="button"
          className={styles.exportBtn}
          onClick={() => onRequireAccount?.()}
          title="Create a free account to export clean repository ZIP archives and reports"
        >
          <Lock size={13} />
          Sign Up to Export
        </button>
      </div>
    );
  }

  return (
    <div className={styles.wrap}>
      <label
        className={styles.reportToggle}
        title="Include REPOGENIUS_REPORT.md in exported archive"
      >
        <input
          type="checkbox"
          className={styles.checkbox}
          checked={includeReport}
          onChange={(event) => setIncludeReport(event.target.checked)}
          aria-label="Include REPOGENIUS_REPORT.md"
        />
        <span>REPOGENIUS_REPORT.md</span>
      </label>

      <button
        type="button"
        className={styles.exportBtn}
        onClick={handleExport}
        disabled={isExporting}
      >
        {isExporting ? <Loader2 size={13} /> : <Download size={13} />}
        {isExporting ? "Exporting..." : "Export ZIP"}
      </button>

      {error && (
        <div className={styles.errorNote} role="alert">
          {error}
        </div>
      )}
    </div>
  );
}
