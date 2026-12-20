import { useQuery } from "@tanstack/react-query";
import { Navigate, useParams } from "react-router";
import { t } from "../../i18n";
import { api, call } from "../../lib/api/client";
import { isProjectId } from "../../lib/lastProject";

const SAMPLE_DATA = import.meta.env.MODE === "test" || import.meta.env.VITE_DEMO === "on";

/** Owner report 2026-12-20: a link from the Approval Center (and older notifications) went to
 * `/projects/<id>`, which had no page ("there is no page at this address"). That address now opens
 * the page where the video's next action is (the same page the step guide points to). */
export function ProjectRedirect() {
  const { id = "" } = useParams();
  const query = useQuery({
    queryKey: ["project", "where", id],
    enabled: isProjectId(id) || SAMPLE_DATA,
    retry: false,
    queryFn: () =>
      call(() => api.GET("/api/v1/projects/{project_id}/where", { params: { path: { project_id: id } } })),
  });
  if (query.data) return <Navigate to={query.data.page} replace />;
  // A project the API does not know (or a malformed id): its own page says so, with a way back.
  if (query.isError || !(isProjectId(id) || SAMPLE_DATA))
    return <Navigate to={`/projects/${id}/script`} replace />;
  return (
    <p role="status" data-testid="project-redirect" className="text-sm text-muted">
      {t("states.loading")}
    </p>
  );
}

/** `/channels/<id>` (used by a few notifications) has no page of its own: open the channel list. */
export function ChannelRedirect() {
  return <Navigate to="/channels" replace />;
}
