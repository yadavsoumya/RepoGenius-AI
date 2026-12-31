import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import example from "../assets/example-report.json";
import ClaimsPanel from "../components/workspace/ClaimsPanel.jsx";
import CodePreview from "../components/workspace/CodePreview.jsx";
import styles from "./WorkspacePage.module.css";

// A real report, saved with the files it quotes, so it opens at once and uses no AI checks.
export default function ExamplePage() {
  const [highlight, setHighlight] = useState(null);
  const file = example.files.find((item) => item.path === highlight?.path) || example.files[0];
  const repoName = example.repo.replace("https://github.com/", "");

  return (
    <div className={styles.shell}>
      <div className={styles.topbar} role="banner">
        <div className={styles.leftGroup}>
          <Link to="/" className={styles.backLink}>
            <ArrowLeft size={13} /> Home
          </Link>
          <span className={styles.brandText}>RepoGenius AI</span>
        </div>
        <div className={styles.rightGroup}>
          <Link to="/workspace" className={styles.primaryActionBtn}>
            Check your own repo
          </Link>
        </div>
      </div>
      <p className={styles.exampleNote}>
        Example: a real, unedited report for{" "}
        <a href={example.repo} target="_blank" rel="noopener">
          {repoName}
        </a>
        , saved on {example.checked_on}. Select a file name in the report to see the proof.
      </p>
      <main className={`${styles.workspaceGrid} ${styles.exampleGrid}`}>
        <CodePreview file={file} isLoading={false} error="" highlight={highlight} />
        <aside className={styles.intelPane} aria-label="Example claim report">
          <ClaimsPanel
            result={example.result}
            isLoading={false}
            error=""
            onOpenEvidence={({ path, start_line: start, end_line: end }) =>
              setHighlight({ path, start, end })
            }
          />
        </aside>
      </main>
    </div>
  );
}
