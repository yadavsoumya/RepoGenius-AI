import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Check, Copy, FileCode2 } from "lucide-react";
import Prism from "prismjs";
import "prismjs/components/prism-clike";
import "prismjs/components/prism-markup";
import "prismjs/components/prism-markup-templating";
import "prismjs/components/prism-javascript";
import "prismjs/components/prism-jsx";
import "prismjs/components/prism-typescript";
import "prismjs/components/prism-tsx";
import "prismjs/components/prism-python";
import "prismjs/components/prism-json";
import "prismjs/components/prism-css";
import "prismjs/components/prism-scss";
import "prismjs/components/prism-markdown";
import "prismjs/components/prism-yaml";
import "prismjs/components/prism-toml";
import "prismjs/components/prism-bash";
import "prismjs/components/prism-sql";
import "prismjs/components/prism-java";
import "prismjs/components/prism-c";
import "prismjs/components/prism-cpp";
import "prismjs/components/prism-csharp";
import "prismjs/components/prism-go";
import "prismjs/components/prism-rust";
import "prismjs/components/prism-php";
import "prismjs/components/prism-docker";
import "prismjs/components/prism-ini";
import styles from "./CodePreview.module.css";

function formatSize(bytes) {
  if (bytes == null) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function CodePreview({ file, isLoading, error, highlight = null }) {
  const highlightRef = useRef(null);
  const range = highlight && highlight.path === file?.path ? highlight : null;
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    setCopied(false);
  }, [file?.path]);

  useEffect(() => {
    if (range && !isLoading) {
      highlightRef.current?.scrollIntoView({ block: "center" });
    }
  }, [range, isLoading]);

  const highlightedHtml = useMemo(() => {
    if (!file || file.is_binary || !file.content) return "";
    const grammar = Prism.languages[file.language];
    if (!grammar) return "";
    return Prism.highlight(file.content, grammar, file.language);
  }, [file]);

  const lineNumbersText = useMemo(() => {
    if (!file || file.is_binary) return "";
    const lines = file.content ? file.content.split(/\r\n|\r|\n/).length : 1;
    return Array.from({ length: lines }, (_, idx) =>
      String(idx + 1).padStart(2, "0")
    ).join("\n");
  }, [file]);

  async function handleCopy() {
    if (!file || file.is_binary || !file.content) return;
    try {
      await navigator.clipboard.writeText(file.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  if (isLoading) {
    return (
      <div className={styles.viewer}>
        <div className={styles.stateBox}>Loading file contents...</div>
      </div>
    );
  }

  if (error) {
    return (
      <div className={styles.viewer}>
        <div className={styles.stateBox}>
          <div className={styles.stateCard}>
            <strong>Unable to read file</strong>
            <span>{error}</span>
          </div>
        </div>
      </div>
    );
  }

  if (!file) {
    return (
      <div className={styles.viewer}>
        <div className={styles.stateBox}>
          <div className={styles.stateCard}>
            <strong>Select a file from the explorer</strong>
            <span>Click any source file in the left panel to inspect its contents.</span>
          </div>
        </div>
      </div>
    );
  }

  return (
    <section className={styles.viewer} aria-label="Read-only code preview">
      <div className={styles.header}>
        <div className={styles.pathGroup}>
          <FileCode2 size={15} style={{ flexShrink: 0 }} />
          <span className={styles.filePath} title={file.path}>
            {file.path}
          </span>
        </div>

        <div className={styles.metaActions}>
          {file.is_sensitive && (
            <span className={styles.warnPill}>
              <AlertTriangle size={11} /> SENSITIVE
            </span>
          )}
          <span className={styles.metaPill}>{file.language}</span>
          <span className={styles.metaPill}>{file.line_count} lines</span>
          <span className={styles.metaPill}>{formatSize(file.size_bytes)}</span>
          {!file.is_binary && (
            <button type="button" className={styles.copyBtn} onClick={handleCopy}>
              {copied ? <Check size={13} /> : <Copy size={13} />}
              {copied ? "Copied" : "Copy"}
            </button>
          )}
        </div>
      </div>

      {file.is_binary ? (
        <div className={styles.stateBox}>
          <div className={styles.stateCard}>
            <strong>Binary file detected</strong>
            <span>
              RepoGenius keeps binary files non-executable and skips inline text preview.
            </span>
          </div>
        </div>
      ) : (
        <div className={styles.codeScroll}>
          {range && (
            <div
              ref={highlightRef}
              className={styles.highlight}
              style={{ "--from": range.start - 1, "--count": range.end - range.start + 1 }}
              aria-label={`Evidence, lines ${range.start} to ${range.end}`}
            />
          )}
          <div className={styles.gutter} aria-hidden="true">
            {lineNumbersText}
          </div>
          {highlightedHtml ? (
            <pre className={styles.codePre}>
              <code dangerouslySetInnerHTML={{ __html: highlightedHtml }} />
            </pre>
          ) : (
            <pre className={styles.codePre}>
              <code>{file.content}</code>
            </pre>
          )}
        </div>
      )}
    </section>
  );
}
