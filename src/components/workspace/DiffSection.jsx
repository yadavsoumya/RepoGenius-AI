import { GitCompare } from "lucide-react";
import styles from "./IntelligencePanels.module.css";

function renderUnifiedDiffLines(unifiedText) {
  if (!unifiedText) return null;
  return unifiedText.split("\n").map((line, idx) => {
    if (line.startsWith("+") && !line.startsWith("+++")) {
      return (
        <span key={idx} className={styles.diffLineAdd}>
          {line}
        </span>
      );
    }
    if (line.startsWith("-") && !line.startsWith("---")) {
      return (
        <span key={idx} className={styles.diffLineDel}>
          {line}
        </span>
      );
    }
    if (line.startsWith("@@") || line.startsWith("---") || line.startsWith("+++")) {
      return (
        <span key={idx} className={styles.diffLineHunk}>
          {line}
        </span>
      );
    }
    return `${line}\n`;
  });
}

export function ImportRewritesPreview({ rewrites = [] }) {
  if (!rewrites.length) return null;
  return (
    <div className={styles.section}>
      <h3 className={styles.sectionTitle}>
        Affected Import Rewrites Preview ({rewrites.length})
      </h3>
      <ul className={styles.list}>
        {rewrites.map((rw, idx) => (
          <li key={idx}>
            <code>{rw.file_path}</code>: <code>{rw.old_import}</code> →{" "}
            <code>{rw.new_import}</code>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function DiffSection({ diff }) {
  if (!diff?.has_working_snapshot) {
    return null;
  }

  return (
    <div className={styles.section}>
      <h3 className={styles.sectionTitle}>
        <GitCompare size={12} /> Unified Diff (original/ vs working/)
      </h3>
      <p className={styles.mutedText} style={{ marginBottom: 8 }}>
        {diff.moved_count} moved · {diff.modified_count} modified ·{" "}
        {diff.import_rewrites_count} import rewrites
      </p>
      {diff.files.length === 0 ? (
        <p className={styles.mutedText}>No file differences recorded.</p>
      ) : (
        <div className={styles.opList}>
          {diff.files.map((entry) => (
            <div key={entry.new_path} className={styles.opCard}>
              <div className={styles.opPaths}>
                <span className={styles.opOld}>{entry.old_path}</span> →{" "}
                <strong>{entry.new_path}</strong>
              </div>
              <div className={styles.badgeRow}>
                <span className={styles.badge}>{entry.change_type}</span>
              </div>
              {entry.unified_diff && (
                <pre className={styles.diffBlock}>
                  {renderUnifiedDiffLines(entry.unified_diff)}
                </pre>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
