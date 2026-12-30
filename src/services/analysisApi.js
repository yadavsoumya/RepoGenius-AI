import { authorizedJson } from "./apiClient.js";

export async function analyzeProject(projectId) {
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}/analyze`,
    "Failed to analyze repository.",
    { method: "POST" }
  );
}

export async function getProjectDependencies(projectId) {
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}/dependencies`,
    "Failed to load dependency graph."
  );
}

export async function getProjectUnderstanding(projectId) {
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}/understanding`,
    "Failed to generate project understanding."
  );
}

export async function explainFile(projectId, filePath, snapshot = "auto") {
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}/explain-file`,
    "Failed to explain selected file.",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: filePath, snapshot }),
    }
  );
}

export async function checkClaims(projectId) {
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}/claims`,
    "Failed to check README claims.",
    { method: "POST" }
  );
}
