import { AlertCircle, AlertTriangle, GitBranch, RefreshCw } from "lucide-react";
import styles from "./IntelligencePanels.module.css";

export default function DependenciesPanel({
  dependencies,
  selectedPath,
  isLoading,
  error,
  onRefresh,
  onSelectFile,
}) {
  const fileInfo = selectedPath ? dependencies?.files?.[selectedPath] : null;
  const parsedDetail = selectedPath ? dependencies?.parsed_details?.[selectedPath] : null;
  const cycles = dependencies?.circular_dependencies || [];
  const orphans = dependencies?.orphan_files || [];
  const entries = dependencies?.entry_points || [];

  return (
    <div className={styles.panel}>
      <div className={styles.headerRow}>
        <div>
          <p className={styles.kicker}>TREE-SITTER AST GRAPH</p>
          <h2 className={styles.title}>Dependencies &amp; Symbols</h2>
        </div>
        <button
          type="button"
          className={styles.secondaryBtn}
          onClick={onRefresh}
          disabled={isLoading}
        >
          <RefreshCw size={12} /> Re-scan
        </button>
      </div>

      {isLoading && (
        <div className={styles.section}>
          <p className={styles.mutedText}>Parsing AST imports and building graph...</p>
        </div>
      )}

      {error && (
        <div className={styles.errorBox} role="alert">
          <AlertCircle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
          <span>{error}</span>
        </div>
      )}

      {dependencies && (
        <>
          <div className={styles.statsGrid}>
            <div className={styles.statBox}>
              <span className={styles.statVal}>{dependencies.parsed_file_count}</span>
              <span className={styles.statLbl}>AST PARSED</span>
            </div>
            <div className={styles.statBox}>
              <span className={styles.statVal}>{dependencies.edges.length}</span>
              <span className={styles.statLbl}>INTERNAL EDGES</span>
            </div>
            <div className={styles.statBox}>
              <span className={styles.statVal}>{cycles.length}</span>
              <span className={styles.statLbl}>CYCLES</span>
            </div>
            <div className={styles.statBox}>
              <span className={styles.statVal}>{orphans.length}</span>
              <span className={styles.statLbl}>ORPHAN FILES</span>
            </div>
          </div>

          {selectedPath && (
            <div className={styles.section}>
              <h3 className={styles.sectionTitle}>
                <GitBranch size={12} /> Selected: {selectedPath}
              </h3>

              {!parsedDetail?.parsed && parsedDetail?.reason && (
                <p className={styles.mutedText} style={{ marginBottom: 10 }}>
                  {parsedDetail.reason}
                </p>
              )}

              <p className={styles.sectionTitle} style={{ marginTop: 6 }}>
                Imports ({fileInfo?.imports?.length || 0})
              </p>
              {fileInfo?.imports?.length ? (
                <div className={styles.linkList} style={{ marginBottom: 10 }}>
                  {fileInfo.imports.map((target) => (
                    <button
                      key={target}
                      type="button"
                      className={styles.fileLinkBtn}
                      onClick={() => onSelectFile(target)}
                    >
                      <span className={styles.fileLinkPath}>{target}</span>
                      <span>Open →</span>
                    </button>
                  ))}
                </div>
              ) : (
                <p className={styles.mutedText} style={{ marginBottom: 10 }}>
                  No internal imports resolved.
                </p>
              )}

              <p className={styles.sectionTitle}>
                Imported By ({fileInfo?.imported_by?.length || 0})
              </p>
              {fileInfo?.imported_by?.length ? (
                <div className={styles.linkList} style={{ marginBottom: 10 }}>
                  {fileInfo.imported_by.map((caller) => (
                    <button
                      key={caller}
                      type="button"
                      className={styles.fileLinkBtn}
                      onClick={() => onSelectFile(caller)}
                    >
                      <span className={styles.fileLinkPath}>{caller}</span>
                      <span>Open →</span>
                    </button>
                  ))}
                </div>
              ) : (
                <p className={styles.mutedText} style={{ marginBottom: 10 }}>
                  No internal files import this file.
                </p>
              )}

              {((parsedDetail?.functions?.length || 0) > 0 ||
                (parsedDetail?.classes?.length || 0) > 0) && (
                <>
                  <p className={styles.sectionTitle}>AST Symbols</p>
                  <div className={styles.chipWrap}>
                    {(parsedDetail.classes || []).map((cls) => (
                      <span key={`c-${cls}`} className={styles.symbolChip}>
                        class {cls}
                      </span>
                    ))}
                    {(parsedDetail.functions || []).map((fn) => (
                      <span key={`f-${fn}`} className={styles.symbolChip}>
                        fn {fn}()
                      </span>
                    ))}
                  </div>
                </>
              )}
            </div>
          )}

          {cycles.length > 0 && (
            <div className={styles.section}>
              <h3 className={styles.sectionTitle}>
                <AlertTriangle size={12} /> Circular Dependencies ({cycles.length})
              </h3>
              <div className={styles.linkList}>
                {cycles.map((cycle, idx) => (
                  <div key={idx} className={styles.cycleBox}>
                    {cycle.map((nodePath, stepIdx) => (
                      <span key={`${nodePath}-${stepIdx}`}>
                        <button
                          type="button"
                          className={styles.cycleNode}
                          onClick={() => onSelectFile(nodePath)}
                        >
                          {nodePath}
                        </button>
                        {stepIdx < cycle.length - 1 ? " → " : ""}
                      </span>
                    ))}
                  </div>
                ))}
              </div>
            </div>
          )}

          {entries.length > 0 && (
            <div className={styles.section}>
              <h3 className={styles.sectionTitle}>Entry Points ({entries.length})</h3>
              <div className={styles.linkList}>
                {entries.map((entryPath) => (
                  <button
                    key={entryPath}
                    type="button"
                    className={styles.fileLinkBtn}
                    onClick={() => onSelectFile(entryPath)}
                  >
                    <span className={styles.fileLinkPath}>{entryPath}</span>
                    <span>Open →</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          <div className={styles.section}>
            <h3 className={styles.sectionTitle}>Orphan Files ({orphans.length})</h3>
            {orphans.length ? (
              <div className={styles.linkList}>
                {orphans.map((orphanPath) => (
                  <button
                    key={orphanPath}
                    type="button"
                    className={styles.fileLinkBtn}
                    onClick={() => onSelectFile(orphanPath)}
                  >
                    <span className={styles.fileLinkPath}>{orphanPath}</span>
                    <span>Open →</span>
                  </button>
                ))}
              </div>
            ) : (
              <p className={styles.mutedText}>No orphan source files detected.</p>
            )}
          </div>
        </>
      )}
    </div>
  );
}
