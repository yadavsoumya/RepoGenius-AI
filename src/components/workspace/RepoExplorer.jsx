import { useMemo, useState } from "react";
import {
  AlertTriangle,
  ChevronDown,
  ChevronRight,
  FileCode2,
  Folder,
  FolderOpen,
  Search,
} from "lucide-react";
import styles from "./RepoExplorer.module.css";

function formatSize(bytes) {
  if (bytes == null) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function filterTree(nodes, query) {
  if (!query) return nodes;
  const q = query.toLowerCase();
  return nodes
    .map((node) => {
      if (node.type === "file") {
        return node.path.toLowerCase().includes(q) ? node : null;
      }
      const filteredChildren = filterTree(node.children || [], query);
      if (filteredChildren.length > 0 || node.name.toLowerCase().includes(q)) {
        return { ...node, children: filteredChildren };
      }
      return null;
    })
    .filter(Boolean);
}

function TreeItem({
  node,
  depth,
  selectedPath,
  expandedFolders,
  forceExpand,
  onToggleFolder,
  onSelectFile,
}) {
  const paddingLeft = 8 + depth * 14;

  if (node.type === "folder") {
    const isExpanded = forceExpand || expandedFolders.has(node.path);
    return (
      <div>
        <button
          type="button"
          className={styles.nodeBtn}
          style={{ paddingLeft }}
          onClick={() => onToggleFolder(node.path)}
          aria-expanded={isExpanded}
        >
          {isExpanded ? <ChevronDown size={13} /> : <ChevronRight size={13} />}
          {isExpanded ? <FolderOpen size={14} /> : <Folder size={14} />}
          <span className={styles.nodeName}>{node.name}</span>
          {node.file_count != null && (
            <span className={styles.nodeMeta}>{node.file_count}</span>
          )}
        </button>
        {isExpanded &&
          (node.children || []).map((child) => (
            <TreeItem
              key={child.path}
              node={child}
              depth={depth + 1}
              selectedPath={selectedPath}
              expandedFolders={expandedFolders}
              forceExpand={forceExpand}
              onToggleFolder={onToggleFolder}
              onSelectFile={onSelectFile}
            />
          ))}
      </div>
    );
  }

  const isActive = node.path === selectedPath;
  return (
    <button
      type="button"
      className={`${styles.nodeBtn} ${isActive ? styles.nodeBtnActive : ""}`}
      style={{ paddingLeft }}
      onClick={() => onSelectFile(node.path)}
      aria-current={isActive ? "true" : undefined}
    >
      <FileCode2 size={14} style={{ flexShrink: 0 }} />
      <span className={styles.nodeName}>{node.name}</span>
      {node.is_sensitive && (
        <span className={styles.sensitiveBadge} title="Sensitive file warning">
          <AlertTriangle size={10} /> ENV/KEY
        </span>
      )}
      <span className={styles.nodeMeta}>{formatSize(node.size_bytes)}</span>
    </button>
  );
}

export default function RepoExplorer({ project, selectedPath, onSelectFile }) {
  const [query, setQuery] = useState("");
  const [expandedFolders, setExpandedFolders] = useState(() => {
    const initial = new Set();
    for (const node of project.tree || []) {
      if (node.type === "folder") initial.add(node.path);
    }
    return initial;
  });

  const summary = project.summary || {};
  const filteredTree = useMemo(
    () => filterTree(project.tree || [], query.trim()),
    [project.tree, query]
  );

  function handleToggleFolder(folderPath) {
    setExpandedFolders((prev) => {
      const next = new Set(prev);
      if (next.has(folderPath)) {
        next.delete(folderPath);
      } else {
        next.add(folderPath);
      }
      return next;
    });
  }

  return (
    <aside className={styles.sidebar} aria-label="Repository explorer">
      <div className={styles.summaryBox}>
        <p className={styles.summaryTitle}>Repository Overview</p>
        <div className={styles.statsRow}>
          <div className={styles.statCard}>
            <span className={styles.statValue}>{summary.file_count ?? 0}</span>
            <span className={styles.statLabel}>FILES</span>
          </div>
          <div className={styles.statCard}>
            <span className={styles.statValue}>
              {formatSize(summary.total_bytes ?? 0)}
            </span>
            <span className={styles.statLabel}>SIZE</span>
          </div>
          <div className={styles.statCard}>
            <span className={styles.statValue}>{summary.skipped_noise_count ?? 0}</span>
            <span className={styles.statLabel}>SKIPPED</span>
          </div>
        </div>

        {(summary.detected_frameworks || []).length > 0 && (
          <div className={styles.chipGroup} aria-label="Detected frameworks">
            {summary.detected_frameworks.map((fw) => (
              <span key={fw} className={styles.chip}>
                {fw}
              </span>
            ))}
          </div>
        )}

        {(summary.detected_languages || []).length > 0 && (
          <div className={styles.chipGroup} aria-label="Detected languages">
            {summary.detected_languages.slice(0, 6).map((lang) => (
              <span key={lang.language} className={`${styles.chip} ${styles.chipMuted}`}>
                {lang.language} ({lang.file_count})
              </span>
            ))}
          </div>
        )}
      </div>

      {(summary.sensitive_warnings || []).length > 0 && (
        <div className={styles.warningBox} role="note">
          <div className={styles.warningHead}>
            <AlertTriangle size={13} />
            <span>
              {summary.sensitive_warnings.length} Sensitive File
              {summary.sensitive_warnings.length === 1 ? "" : "s"} Flagged
            </span>
          </div>
          <div className={styles.warningList}>
            {summary.sensitive_warnings.map((warn) => (
              <button
                key={warn.path}
                type="button"
                className={styles.warningLink}
                onClick={() => onSelectFile(warn.path)}
                title={warn.reason}
              >
                • {warn.path}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className={styles.searchWrap}>
        <Search size={13} className={styles.searchIcon} />
        <input
          type="search"
          className={styles.searchInput}
          placeholder="Filter files..."
          aria-label="Filter files"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
        />
      </div>

      <div className={styles.treeScroll}>
        {filteredTree.length === 0 ? (
          <div className={styles.emptyFilter}>No matching files found.</div>
        ) : (
          filteredTree.map((node) => (
            <TreeItem
              key={node.path}
              node={node}
              depth={0}
              selectedPath={selectedPath}
              expandedFolders={expandedFolders}
              forceExpand={Boolean(query.trim())}
              onToggleFolder={handleToggleFolder}
              onSelectFile={onSelectFile}
            />
          ))
        )}
      </div>
    </aside>
  );
}
