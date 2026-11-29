import { useEffect } from "react";
import { useNavigate } from "react-router";
import { ProblemDisplay } from "../../components/ProblemDisplay";
import { StateCard } from "../../components/StateCard";
import { t } from "../../i18n";
import { isProjectId, rememberProject } from "../../lib/lastProject";
import { asProblem } from "../PageView";

/** A project page's main request failed: a project the API does not know (a sample id from the menu,
 * or a deleted project) gets "choose a project" instead of a technical error (owner report 2026-11-29). */
export function ProjectProblem({ id, error, onRetry }: { id: string; error: unknown; onRetry: () => void }) {
  const navigate = useNavigate();
  const problem = asProblem(error);
  // 404: no such project. A validation error on a value that is not a project id (the API answers 400).
  if (problem.status === 404 || (problem.code === "VALIDATION_ERROR" && !isProjectId(id))) {
    return (
      <div data-testid="project-missing">
        <StateCard
          message={t("projectMissing.message")}
          actionLabel={t("projectMissing.action")}
          onAction={() => void navigate("/projects")}
        />
      </div>
    );
  }
  return <ProblemDisplay problem={problem} onRetry={onRetry} />;
}

/** Remember the project once its page loaded, so the menu opens it next time. */
export function useRememberProject(id: string, loaded: boolean): void {
  useEffect(() => {
    if (loaded) rememberProject(id);
  }, [id, loaded]);
}
