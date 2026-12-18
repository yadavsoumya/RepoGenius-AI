import { useEffect, useMemo, useState } from "react";
import { AlertCircle, AlertTriangle, Check, FolderTree } from "lucide-react";
import DiffSection, { ImportRewritesPreview } from "./DiffSection.jsx";
import styles from "./IntelligencePanels.module.css";

function renderPathPreviewLines(paths) {
  if (!paths.length) return "(empty)";
  return paths.slice().sort().join("\n");
}

export default function OrganizePanel({
  availableFiles = [],
  plan,
  diff,
  isPlanning,
  isApplying,
  error,
  applyMessage,
  onGeneratePlan,
  onApplySelected,
}) {
  const [selectedIds, setSelectedIds] = useState(() => new Set());

  useEffect(() => {
    if (plan?.operations) {
      setSelectedIds(new Set(plan.operations.map((op) => op.id)));
    } else {
      setSelectedIds(new Set());
    }
  }, [plan]);

  const approvedOperations = useMemo(() => {
    if (!plan?.operations) return [];
    return plan.operations.filter((op) => selectedIds.has(op.id));
  }, [plan, selectedIds]);

  const afterPaths = useMemo(() => {
    const moveMap = new Map();
    for (const op of approvedOperations) {
      moveMap.set(op.old_path, op.new_path);
    }
    return availableFiles.map((filePath) => moveMap.get(filePath) || filePath);
  }, [availableFiles, approvedOperations]);

  function toggleOperation(id) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  return (
    <div className={styles.panel}>
      <div className={styles.headerRow}>
        <div>
          <p className={styles.kicker}>MODE 02 / ORGANIZE</p>
          <h2 className={styles.title}>Organize Structure</h2>
          {plan?.model && (
            <div className={styles.badgeRow}>
              <span className={styles.badge}>{plan.model}</span>
            </div>
          )}
        </div>
        {plan && (
          <button
            type="button"
            className={styles.secondaryBtn}
            onClick={onGeneratePlan}
            disabled={isPlanning || isApplying}
          >
            Re-plan
          </button>
        )}
      </div>

      {!plan && !isPlanning && (
        <div className={styles.emptyCard}>
          <p className={styles.mutedText}>
            Ask Gemini to suggest cleaner folder organization for existing files.
            Original files are never modified; approved moves apply to a separate{" "}
            <code>working/</code> snapshot with automatic import rewrites.
          </p>
          <button
            type="button"
            className={styles.primaryBtn}
            onClick={onGeneratePlan}
            disabled={isPlanning}
          >
            <FolderTree size={14} /> Generate Organize Plan
          </button>
        </div>
      )}

      {isPlanning && (
        <div className={styles.section}>
          <p className={styles.mutedText}>Generating organization plan with Gemini...</p>
        </div>
      )}

      {error && (
        <div className={styles.errorBox} role="alert">
          <AlertCircle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{error}</span>
        </div>
      )}

      {applyMessage && (
        <div className={styles.successBox} role="status">
          {applyMessage}
        </div>
      )}

      {plan && (
        <>
          <div className={styles.section}>
            <h3 className={styles.sectionTitle}>Plan Summary</h3>
            <p className={styles.bodyText}>{plan.summary}</p>
          </div>

          <div className={styles.section}>
            <h3 className={styles.sectionTitle}>Before vs After Preview</h3>
            <div className={styles.treeCompare}>
              <div>
                <p className={styles.kicker}>BEFORE</p>
                <div className={styles.treeColBox}>
                  {renderPathPreviewLines(availableFiles)}
                </div>
              </div>
              <div>
                <p className={styles.kicker}>AFTER ({approvedOperations.length} MOVES)</p>
                <div className={styles.treeColBox}>
                  {renderPathPreviewLines(afterPaths)}
                </div>
              </div>
            </div>
          </div>

          {plan.operations.length === 0 ? (
            <div className={styles.section}>
              <p className={styles.mutedText}>
                No file moves were recommended—the current layout is already well structured.
              </p>
            </div>
          ) : (
            <>
              <div className={styles.opList}>
                {plan.operations.map((op) => {
                  const checked = selectedIds.has(op.id);
                  return (
                    <label key={op.id} className={styles.opCard}>
                      <div className={styles.opTop}>
                        <input
                          type="checkbox"
                          className={styles.opCheckbox}
                          checked={checked}
                          onChange={() => toggleOperation(op.id)}
                          disabled={isApplying}
                        />
                        <div className={styles.opPaths}>
                          <span className={styles.opOld}>{op.old_path}</span> →{" "}
                          <strong>{op.new_path}</strong>
                        </div>
                      </div>
                      <p className={styles.opReason}>{op.reason}</p>
                      <div className={styles.badgeRow}>
                        <span className={styles.badge}>risk: {op.risk_level}</span>
                        {(op.affected_importers || []).length > 0 && (
                          <span className={styles.badge}>
                            updates {op.affected_importers.length} importer
                            {op.affected_importers.length === 1 ? "" : "s"}
                          </span>
                        )}
                        {op.conflict_warning && (
                          <span className={`${styles.badge} ${styles.badgeStrong}`}>
                            <AlertTriangle size={10} /> {op.conflict_warning}
                          </span>
                        )}
                      </div>
                    </label>
                  );
                })}
              </div>

              <button
                type="button"
                className={styles.primaryBtn}
                disabled={approvedOperations.length === 0 || isApplying}
                onClick={() => onApplySelected(approvedOperations)}
              >
                <Check size={14} />{" "}
                {isApplying
                  ? "Applying to working/..."
                  : `Approve & Apply Selected (${approvedOperations.length})`}
              </button>
            </>
          )}

          <ImportRewritesPreview rewrites={plan.import_rewrites_preview || []} />

          {(plan.rejected_suggestions || []).length > 0 && (
            <div className={styles.section}>
              <h3 className={styles.sectionTitle}>Filtered Unsafe Suggestions</h3>
              <ul className={styles.list}>
                {plan.rejected_suggestions.map((msg, idx) => (
                  <li key={idx}>{msg}</li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}

      <DiffSection diff={diff} />
    </div>
  );
}
