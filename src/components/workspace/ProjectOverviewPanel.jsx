import { AlertCircle, RefreshCw, Sparkles } from "lucide-react";
import styles from "./IntelligencePanels.module.css";

export default function ProjectOverviewPanel({
  understandingResult,
  isLoading,
  error,
  onGenerate,
  onSelectFile,
  availableFiles = [],
}) {
  const data = understandingResult?.understanding;
  const availableSet = new Set(availableFiles);

  return (
    <div className={styles.panel}>
      <div className={styles.headerRow}>
        <div>
          <p className={styles.kicker}>PROJECT INTELLIGENCE</p>
          <h2 className={styles.title}>Architecture Overview</h2>
          {understandingResult && (
            <div className={styles.badgeRow}>
              <span className={styles.badge}>{understandingResult.model}</span>
              {understandingResult.cached && (
                <span className={`${styles.badge} ${styles.badgeStrong}`}>CACHED</span>
              )}
            </div>
          )}
        </div>
        {data && (
          <button
            type="button"
            className={styles.secondaryBtn}
            onClick={onGenerate}
            disabled={isLoading}
          >
            <RefreshCw size={12} /> Refresh
          </button>
        )}
      </div>

      {!data && !isLoading && !error && (
        <div className={styles.emptyCard}>
          <p className={styles.mutedText}>
            Generate an architecture summary grounded in Tree-sitter AST structure,
            manifests, and entry files using Google Gemini.
          </p>
          <button
            type="button"
            className={styles.primaryBtn}
            onClick={onGenerate}
            disabled={isLoading}
          >
            <Sparkles size={14} /> Generate Project Overview
          </button>
        </div>
      )}

      {isLoading && (
        <div className={styles.section}>
          <p className={styles.mutedText}>
            Analyzing repository architecture with Gemini...
          </p>
        </div>
      )}

      {error && (
        <div className={styles.errorBox} role="alert">
          <AlertCircle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>
            <div>{error}</div>
            {!data && (
              <button
                type="button"
                className={styles.secondaryBtn}
                style={{ marginTop: 10 }}
                onClick={onGenerate}
                disabled={isLoading}
              >
                Retry Overview
              </button>
            )}
          </div>
        </div>
      )}

      {data && (
        <>
          <div className={styles.section}>
            <h3 className={styles.sectionTitle}>Architecture Summary</h3>
            <p className={styles.bodyText}>{data.architecture_summary}</p>
          </div>

          {(data.detected_stack || []).length > 0 && (
            <div className={styles.section}>
              <h3 className={styles.sectionTitle}>Detected Stack</h3>
              <div className={styles.chipWrap}>
                {data.detected_stack.map((item) => (
                  <span key={item} className={styles.symbolChip}>
                    {item}
                  </span>
                ))}
              </div>
            </div>
          )}

          {(data.entry_points || []).length > 0 && (
            <div className={styles.section}>
              <h3 className={styles.sectionTitle}>Entry Points</h3>
              <div className={styles.linkList}>
                {data.entry_points.map((ep) => {
                  const isKnownFile = availableSet.has(ep);
                  return isKnownFile ? (
                    <button
                      key={ep}
                      type="button"
                      className={styles.fileLinkBtn}
                      onClick={() => onSelectFile(ep)}
                    >
                      <span className={styles.fileLinkPath}>{ep}</span>
                      <span>Open →</span>
                    </button>
                  ) : (
                    <span key={ep} className={styles.symbolChip}>
                      {ep}
                    </span>
                  );
                })}
              </div>
            </div>
          )}

          {(data.key_flows || []).length > 0 && (
            <div className={styles.section}>
              <h3 className={styles.sectionTitle}>Key Flows</h3>
              <ul className={styles.list}>
                {data.key_flows.map((flow, idx) => (
                  <li key={idx}>{flow}</li>
                ))}
              </ul>
            </div>
          )}

          {(data.structural_weak_spots || []).length > 0 && (
            <div className={styles.section}>
              <h3 className={styles.sectionTitle}>Structural Weak Spots</h3>
              <ul className={styles.list}>
                {data.structural_weak_spots.map((spot, idx) => (
                  <li key={idx}>{spot}</li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </div>
  );
}
