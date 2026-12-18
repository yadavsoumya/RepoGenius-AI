import { authorizedJson } from "./apiClient.js";

export async function createOrganizePlan(projectId) {
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}/organize/plan`,
    "Failed to generate Organize plan.",
    { method: "POST" }
  );
}

export async function applyOrganizePlan(projectId, operations) {
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}/organize/apply`,
    "Failed to apply Organize plan.",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ operations }),
    }
  );
}

export async function createReconstructPlan(projectId) {
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}/reconstruct/plan`,
    "Failed to generate Reconstruct plan.",
    { method: "POST" }
  );
}

export async function applyReconstructPlan(projectId, operations) {
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}/reconstruct/apply`,
    "Failed to apply Reconstruct plan.",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ operations }),
    }
  );
}

export async function getProjectDiff(projectId) {
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}/diff`,
    "Failed to load workspace diff."
  );
}

export async function resetWorkingSnapshot(projectId) {
  return authorizedJson(
    `/api/projects/${encodeURIComponent(projectId)}/reset-working`,
    "Failed to reset working snapshot.",
    { method: "POST" }
  );
}
