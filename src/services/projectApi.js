import { getGuestSession, MAX_RETRIES, RETRY_DELAY_MS } from "../lib/guestSession.js";
import { buildApiUrl } from "../lib/apiConfig.js";
import { requireAuthHeader } from "../lib/supabaseClient.js";
import {
  authorizedFetch,
  authorizedJson,
  extractErrorMessage,
} from "./apiClient.js";

/**
 * List saved projects owned by the currently authenticated user.
 */
export async function listProjects() {
  return authorizedJson("/api/projects", "Failed to load saved projects.");
}

/**
 * Upload either a ZIP archive or multiple source files with real upload progress events.
 */
export async function uploadProject({
  zipFile = null,
  files = [],
  projectName = "",
  onProgress,
}) {
  const authHeaders = await requireAuthHeader();

  return new Promise((resolve, reject) => {
    const formData = new FormData();
    if (zipFile) {
      formData.append("zip", zipFile, zipFile.name);
    } else {
      for (const file of files) {
        const relativeName = file.webkitRelativePath || file.name;
        formData.append("files", file, relativeName);
      }
    }

    if (projectName.trim()) {
      formData.append("project_name", projectName.trim());
    }

    const send = (retriesLeft) => {
      const xhr = new XMLHttpRequest();
      xhr.open("POST", buildApiUrl("/api/projects/upload"));
      xhr.setRequestHeader("Authorization", authHeaders.Authorization);

      xhr.upload.onprogress = (event) => {
        if (
          typeof onProgress === "function" &&
          event.lengthComputable &&
          event.total > 0
        ) {
          const percent = Math.min(100, Math.round((event.loaded / event.total) * 100));
          onProgress({
            percent,
            phase: percent >= 100 ? "processing" : "uploading",
          });
        }
      };

      xhr.onload = () => {
        let payload = null;
        try {
          payload = xhr.responseText ? JSON.parse(xhr.responseText) : null;
        } catch {
          payload = null;
        }

        if (xhr.status >= 200 && xhr.status < 300) {
          resolve(payload);
        } else if (xhr.status === 401 && retriesLeft > 0 && getGuestSession()) {
          setTimeout(() => send(retriesLeft - 1), RETRY_DELAY_MS);
        } else {
          const err = new Error(
            extractErrorMessage(payload, `Upload failed with status ${xhr.status}.`)
          );
          err.status = xhr.status;
          reject(err);
        }
      };

      xhr.onerror = () => {
        reject(
          new Error(
            "Could not reach the RepoGenius server. Please try again in a minute."
          )
        );
      };

      xhr.send(formData);
    };
    send(MAX_RETRIES);
  });
}

export async function importGithubProject(url, projectName = "") {
  return authorizedJson("/api/projects/import-github", "Failed to import repository.", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url, project_name: projectName.trim() || null }),
  });
}

export async function getProjectTree(projectId, snapshot = "auto") {
  const query = new URLSearchParams({ snapshot }).toString();
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}/tree?${query}`,
    "Failed to load project tree."
  );
}

export async function getProjectFile(projectId, filePath, snapshot = "auto") {
  const query = new URLSearchParams({ path: filePath, snapshot }).toString();
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}/file?${query}`,
    "Failed to load file content."
  );
}

export async function deleteProject(projectId) {
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}`,
    "Failed to delete workspace.",
    { method: "DELETE" }
  );
}

function parseFilenameFromHeader(contentDisposition, fallbackName) {
  if (!contentDisposition) {
    return fallbackName;
  }
  const utf8Match = contentDisposition.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match?.[1]) {
    try {
      return decodeURIComponent(utf8Match[1].trim());
    } catch {
      return utf8Match[1].trim();
    }
  }
  const basicMatch = contentDisposition.match(/filename="?([^";]+)"?/i);
  return basicMatch?.[1]?.trim() || fallbackName;
}

/**
 * Download clean repository ZIP archive (and trigger browser save dialog).
 */
export async function downloadProjectExport(projectId, includeReport = true) {
  const query = new URLSearchParams({
    include_report: includeReport ? "true" : "false",
  }).toString();
  const response = await authorizedFetch(
    `/api/projects/${encodeURIComponent(projectId)}/export?${query}`
  );

  if (!response.ok) {
    let payload = null;
    try {
      payload = await response.json();
    } catch {
      payload = null;
    }
    throw new Error(
      extractErrorMessage(payload, `Export failed with status ${response.status}.`)
    );
  }

  const blob = await response.blob();
  const filename = parseFilenameFromHeader(
    response.headers.get("Content-Disposition"),
    `${projectId}-export.zip`
  );

  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);

  return { filename, size: blob.size };
}
