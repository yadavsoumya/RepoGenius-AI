import { AlertCircle, AlertTriangle, RefreshCw, Sparkles } from "lucide-react";
import styles from "./IntelligencePanels.module.css";

export default function AiExplanationPanel({
  selectedPath,
  selectedFile,
  explanationResult,
  isLoading,
  error,
  onExplain,
}) {
  const data = explanationResult?.explanation;
  const isBlocked = Boolean(selectedFile?.is_sensitive || selectedFile?.is_binary);

  return (
    <div className={styles.panel}>
      <div className={styles.headerRow}>
        <div>
          <p className={styles.kicker}>GEMINI FILE INSIGHT</p>
          <h2 className={styles.title}>
            {selectedPath || "Select a file"}
          </h2>
          {explanationResult && (
            <div className={styles.badgeRow}>
              <span className={styles.badge}>{explanationResult.model}</span>
              {explanationResult.cached && (
                <span className={`${styles.badge} ${styles.badgeStrong}`}>CACHED</span>
              )}
            </div>
          )}
        </div>
        {data && !isBlocked && (
          <button
            type="button"
            className={styles.secondaryBtn}
            onClick={onExplain}
            disabled={isLoading}
          >
            <RefreshCw size={12} /> Re-explain
          </button>
        )}
      </div>

      {!selectedPath ? (
        <div className={styles.emptyCard}>
          <p className={styles.mutedText}>
            Select any non-sensitive source file from the explorer to request a Gemini
            explanation.
          </p>
        </div>
      ) : selectedFile?.is_sensitive ? (
        <div className={styles.errorBox} role="note">
          <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>
            Sensitive credential/environment files (such as <code>.env</code> or key
            files) are blocked from being sent to Gemini AI.
          </span>
        </div>
      ) : selectedFile?.is_binary ? (
        <div className={styles.errorBox} role="note">
          <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>Binary files cannot be analyzed by Gemini AI.</span>
        </div>
      ) : (
        <>
          {!data && !isLoading && (
            <div className={styles.emptyCard}>
              <p className={styles.mutedText}>
                Explain <code>{selectedPath}</code> using file source, Tree-sitter AST
                symbols, and project dependency context.
              </p>
              <button
                type="button"
                className={styles.primaryBtn}
                onClick={onExplain}
                disabled={isLoading}
              >
                <Sparkles size={14} /> Explain This File
              </button>
            </div>
          )}

          {isLoading && (
            <div className={styles.section}>
              <p className={styles.mutedText}>
                Generating explanation for <code>{selectedPath}</code>...
              </p>
            </div>
          )}

          {error && (
            <div className={styles.errorBox} role="alert">
              <AlertCircle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
              <div>{error}</div>
            </div>
          )}

          {data && (
            <>
              <div className={styles.section}>
                <h3 className={styles.sectionTitle}>Role</h3>
                <p className={styles.bodyText} style={{ fontWeight: 600, marginBottom: 6 }}>
                  {data.role}
                </p>
                <p className={styles.bodyText}>{data.summary}</p>
              </div>

              {(data.responsibilities || []).length > 0 && (
                <div className={styles.section}>
                  <h3 className={styles.sectionTitle}>Responsibilities</h3>
                  <ul className={styles.list}>
                    {data.responsibilities.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}

              {(data.connections || []).length > 0 && (
                <div className={styles.section}>
                  <h3 className={styles.sectionTitle}>Connections</h3>
                  <ul className={styles.list}>
                    {data.connections.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}

              {(data.improvement_hints || []).length > 0 && (
                <div className={styles.section}>
                  <h3 className={styles.sectionTitle}>Improvement Hints</h3>
                  <ul className={styles.list}>
                    {data.improvement_hints.map((item, idx) => (
                      <li key={idx}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
            </>
          )}
        </>
      )}
    </div>
  );
}
