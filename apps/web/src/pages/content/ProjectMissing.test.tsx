import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";
import { ProblemError } from "../../lib/api/client";
import { lastProject, rememberProject } from "../../lib/lastProject";
import { getPage, navHref } from "../registry";
import { ProjectProblem } from "./ProjectMissing";

const REAL = "01a21dee-c82b-7c2d-b9cc-1384dc71bf37";

describe("project pages from the menu (owner report 2026-11-29)", () => {
  afterEach(() => localStorage.clear());

  it("open the last real project, or the project list, never a sample id", () => {
    expect(navHref(getPage("storyboard"))).toBe("/projects/choose/storyboard");
    expect(navHref(getPage("voice"))).toBe("/projects/choose/voice");
    rememberProject("p-101"); // a sample id is never remembered
    expect(lastProject()).toBeNull();
    rememberProject(REAL);
    expect(navHref(getPage("visuals"))).toBe(`/projects/${REAL}/visuals`);
    expect(navHref(getPage("script"))).toBe(`/projects/${REAL}/script`);
    expect(navHref(getPage("studio"))).toBe("/projects/p-101/studio"); // still on sample data
  });

  it("shows 'choose a project' for an unknown project instead of a technical error", () => {
    const error = new ProblemError({
      title: "Invalid request",
      status: 400, // what the API sends for a bad path value
      code: "VALIDATION_ERROR",
      detail: "x",
    });
    render(
      <MemoryRouter>
        <ProjectProblem id="choose" error={error} onRetry={() => undefined} />
      </MemoryRouter>,
    );
    expect(screen.getByTestId("project-missing")).toHaveTextContent("Choose a project first");
    expect(screen.getByRole("button", { name: "Open my projects" })).toBeInTheDocument();
  });

  it("keeps the real error for a real project id", () => {
    const error = new ProblemError({
      title: "Invalid request",
      status: 400,
      code: "VALIDATION_ERROR",
      detail: "x",
    });
    render(
      <MemoryRouter>
        <ProjectProblem id={REAL} error={error} onRetry={() => undefined} />
      </MemoryRouter>,
    );
    expect(screen.queryByTestId("project-missing")).not.toBeInTheDocument();
    expect(screen.getByText("Invalid request")).toBeInTheDocument();
  });
});
