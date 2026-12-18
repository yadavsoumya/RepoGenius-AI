import { useEffect, useMemo, useState } from "react";
import { AlertCircle, AlertTriangle, Check, Wrench } from "lucide-react";
import DiffSection, { ImportRewritesPreview } from "./DiffSection.jsx";
import styles from "./IntelligencePanels.module.css";

export default function ReconstructPanel({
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
          <p className={styles.kicker}>MODE 01 / RECONSTRUCT</p>
          <h2 className={styles.title}>Reconstruct Architecture</h2>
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
            Generate a restructuring plan targeting circular dependencies, orphan modules,
            and modular boundaries. Nothing is written until you explicitly approve.
          </p>
          <button
            type="button"
            className={styles.primaryBtn}
            onClick={onGeneratePlan}
            disabled={isPlanning}
          >
            <Wrench size={14} /> Generate Reconstruct Plan
          </button>
        </div>
      )}

      {isPlanning && (
        <div className={styles.section}>
          <p className={styles.mutedText}>Analyzing structure and drafting reconstruction plan...</p>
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
            <h3 className={styles.sectionTitle}>Architectural Rationale</h3>
            <p className={styles.bodyText}>{plan.rationale}</p>
          </div>

          {plan.operations.length > 0 && (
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
                        <span
                          className={`${styles.badge} ${op.risk_level !== "low" ? styles.badgeStrong : ""}`}
                        >
                          risk: {op.risk_level}
                        </span>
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
                  ? "Applying Reconstruction..."
                  : `Approve & Apply Reconstruction (${approvedOperations.length})`}
              </button>
            </>
          )}

          <ImportRewritesPreview rewrites={plan.import_rewrites_preview || []} />

          {(plan.recommendations || []).length > 0 && (
            <div className={styles.section}>
              <h3 className={styles.sectionTitle}>
                Advisory Split &amp; Cleanup Guidance
              </h3>
              <ul className={styles.list}>
                {plan.recommendations.map((rec, idx) => (
                  <li key={idx}>
                    <strong>[{rec.priority}] {rec.title}</strong> (<code>{rec.target_path}</code>):{" "}
                    {rec.rationale}
                  </li>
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
