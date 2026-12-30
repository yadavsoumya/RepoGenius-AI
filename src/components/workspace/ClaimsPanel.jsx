import { AlertCircle, BadgeCheck } from "lucide-react";
import shared from "./IntelligencePanels.module.css";
import styles from "./ClaimsPanel.module.css";

const VERDICTS = {
  verified: { label: "Verified", mark: "✓" },
  partly_true: { label: "Partly true", mark: "◐" },
  contradicted: { label: "Contradicted", mark: "✕" },
  not_found: { label: "Not found", mark: "○" },
  not_enough_evidence: { label: "Not enough evidence", mark: "?" },
};

function lineLabel({ start_line: start, end_line: end }) {
  return start === end ? `line ${start}` : `lines ${start}–${end}`;
}

// GitHub archives wrap everything in one "repo-HEAD/" folder; hide it in labels.
function shortPath(path) {
  return path.replace(/^[^/]+-HEAD\//, "");
}

export default function ClaimsPanel({ result, isLoading, error, onCheck, onOpenEvidence }) {
  const report = result?.report;
  const findings = report?.findings || [];
  const counts = Object.keys(VERDICTS)
    .map((key) => [key, findings.filter((f) => f.verdict === key).length])
    .filter(([, count]) => count > 0);

  return (
    <div className={shared.panel}>
      <div>
        <p className={shared.kicker}>README vs CODE</p>
        <h2 className={shared.title}>Claim Check</h2>
        {result && (
          <div className={shared.badgeRow}>
            <span className={shared.badge}>{result.model}</span>
            {result.cached && <span className={shared.badge}>CACHED</span>}
          </div>
        )}
      </div>

      {!report && !isLoading && (
        <div className={shared.emptyCard}>
          <p className={shared.mutedText}>
            Find out which README claims the code backs up. Each result links to the exact lines.
          </p>
          <button type="button" className={shared.primaryBtn} onClick={onCheck}>
            <BadgeCheck size={14} /> Check README Claims
          </button>
        </div>
      )}

      {isLoading && (
        <div className={shared.section} role="status">
          <p className={shared.mutedText}>Reading the README and checking it against the code...</p>
        </div>
      )}

      {error && (
        <div className={shared.errorBox} role="alert">
          <AlertCircle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
          <div>{error}</div>
        </div>
      )}

      {report && (
        <>
          <ul className={styles.summary}>
            {counts.map(([key, count]) => (
              <li key={key}>
                <strong>{count}</strong> {VERDICTS[key].label.toLowerCase()}
              </li>
            ))}
          </ul>

          {report.top_fixes.length > 0 && (
            <div className={shared.section}>
              <h3 className={shared.sectionTitle}>Fix first</h3>
              <ol className={shared.list}>
                {report.top_fixes.map((index) => (
                  <li key={index}>
                    {findings[index].fix}{" "}
                    <span className={styles.meta}>
                      {findings[index].impact} impact, {findings[index].effort} effort
                    </span>
                  </li>
                ))}
              </ol>
            </div>
          )}

          {findings.map((finding, index) => (
            <article key={index} className={shared.section}>
              <p className={styles.verdict} data-verdict={finding.verdict}>
                <span aria-hidden="true">{VERDICTS[finding.verdict].mark}</span>{" "}
                {VERDICTS[finding.verdict].label}
              </p>
              <h3 className={styles.claim}>{finding.claim}</h3>
              <p className={shared.opReason}>{finding.explanation}</p>
              {finding.evidence.length > 0 && (
                <div className={`${shared.linkList} ${styles.evidence}`}>
                  {finding.evidence.map((item, i) => (
                    <button
                      key={i}
                      type="button"
                      className={shared.fileLinkBtn}
                      onClick={() => onOpenEvidence(item)}
                      title={item.path}
                    >
                      <span className={shared.fileLinkPath}>{shortPath(item.path)}</span>
                      <span className={styles.lines}>{lineLabel(item)}</span>
                    </button>
                  ))}
                </div>
              )}
            </article>
          ))}

          <p className={shared.mutedText}>
            Every quoted line was matched to a real file. AI can still misjudge, and "not found" means
            the search did not find it, so check important results yourself.
          </p>
        </>
      )}
    </div>
  );
}
