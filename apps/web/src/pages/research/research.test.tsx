import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { App, makeQueryClient } from "../../app/App";
import { routes } from "../../app/routes";
import { research } from "../../mocks/researchApi";

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<App router={router} queryClient={makeQueryClient()} />);
  return router;
}

describe("Channel Discovery (real API)", () => {
  it("shows candidates with score band, footer and the dropped list; shortlists and queues a blueprint", async () => {
    renderAt("/discovery");
    const table = await screen.findByTestId("candidates-table");
    expect(table).toHaveTextContent("Student budgets with real numbers");
    expect(table).toHaveTextContent("72.5 ± 10");
    expect(screen.getByTestId("score-footer")).toHaveTextContent("Not a prediction of views");
    expect(screen.getByTestId("safety-note")).toBeInTheDocument();
    expect(within(table).getByTestId("recommended")).toHaveTextContent("Recommended");
    const remarks = within(table).getByTestId("remarks");
    expect(remarks).toHaveTextContent("Strengths: Audience demand 70");
    expect(remarks).toHaveTextContent("Watch: Doable on this PC 90 (little evidence)");
    fireEvent.click(within(table).getByRole("button", { name: "Shortlist" }));
    const generate = await within(screen.getByTestId("candidates-table")).findByRole("button", {
      name: "Generate blueprint",
    });
    fireEvent.click(generate);
    expect(await screen.findByText(/Blueprint queued/)).toBeInTheDocument();
  });

  it("runs a discovery with 'let TubeForge suggest' and manages research sources", async () => {
    renderAt("/discovery");
    fireEvent.click(await screen.findByRole("button", { name: "Run discovery" }));
    const dialog = await screen.findByTestId("discovery-dialog");
    expect(within(dialog).getByLabelText("English")).toBeChecked();
    fireEvent.click(within(dialog).getByRole("button", { name: "Start discovery" }));
    expect(await screen.findByText(/Discovery queued/)).toBeInTheDocument();
    const wiki = await screen.findByTestId("source-WIKIPEDIA_PAGEVIEWS");
    expect(wiki).toHaveTextContent("Terms not checked yet");
    fireEvent.click(within(wiki).getByRole("button", { name: "I checked the terms" }));
    await waitFor(() =>
      expect(screen.getByTestId("source-WIKIPEDIA_PAGEVIEWS")).toHaveTextContent("Terms checked"),
    );
  });

  it("builds a niche without discovery: own channel name, TubeForge's names or an existing channel", async () => {
    renderAt("/discovery");
    fireEvent.click(await screen.findByRole("tab", { name: "Build" }));
    const form = await screen.findByTestId("build-form");
    const submit = screen.getByRole("button", { name: "Build blueprint" });
    expect(submit).toBeDisabled();
    fireEvent.change(within(form).getByLabelText("Niche"), { target: { value: "Open source AI tools" } });
    fireEvent.click(within(form).getByLabelText("I have a name"));
    expect(submit).toBeDisabled();
    fireEvent.change(within(form).getByLabelText("Channel name"), { target: { value: "Open Node AI" } });
    fireEvent.click(submit);
    expect(await screen.findByTestId("build-done")).toHaveTextContent("“Open source AI tools” added");
    expect(research.built).toEqual({
      name: "Open source AI tools",
      channel_name: "Open Node AI",
      channel_id: null,
    });
    fireEvent.click(within(form).getByLabelText("A channel I already have"));
    expect(within(form).getByLabelText("Choose the channel")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Run discovery" }));
    expect(await screen.findByTestId("candidates-table")).toBeInTheDocument();
  });

  it("shows the evidence behind each criterion on the niche page", async () => {
    renderAt("/research/niches/c-1");
    const table = await screen.findByTestId("criteria-table");
    expect(within(table).getByRole("link", { name: "Pageviews · Budget · en.wikipedia" })).toHaveAttribute(
      "rel",
      "noopener noreferrer",
    );
    expect(table).toHaveTextContent("Downgraded to LOW");
    expect(await screen.findByTestId("blueprints")).toHaveTextContent("Blueprint v1");
  });
});

describe("Menu entries for pages that need an ID", () => {
  it("lists blueprints and niches, and opens the chosen one", async () => {
    const router = renderAt("/strategies");
    const blueprints = await screen.findByTestId("blueprint-list");
    const [link] = within(blueprints).getAllByRole("link");
    if (!link) throw new Error("no blueprint link");
    fireEvent.click(link);
    await waitFor(() => expect(router.state.location.pathname).toMatch(/^\/strategies\/.+/));
  });

  it("lists the niches of the latest discovery run", async () => {
    renderAt("/research/niches");
    const niches = await screen.findByTestId("niche-list");
    expect(niches).toHaveTextContent("Student budgets with real numbers");
    expect(within(niches).getAllByRole("link")[0]).toHaveAttribute(
      "href",
      expect.stringMatching(/^\/research\/niches\/.+/),
    );
  });

  it("points the menu at the list pages, not at a sample ID", async () => {
    renderAt("/");
    const nav = await screen.findAllByRole("link", { name: /Channel Branding Studio/ });
    expect(nav[0]).toHaveAttribute("href", "/strategies");
    expect((await screen.findAllByRole("link", { name: /Niche Research/ }))[0]).toHaveAttribute(
      "href",
      "/research/niches",
    );
  });
});

describe("Competitor Research (real API)", () => {
  it("shows the policy banner and one result with the not-combined notice", async () => {
    renderAt("/research/lookup");
    expect(await screen.findByTestId("policy-banner")).toHaveTextContent("never combined");
    expect(await screen.findByTestId("state-empty")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Channel link, @handle or ID"), {
      target: { value: "@BudgetBros" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Look up" }));
    const result = await screen.findByTestId("lookup-result");
    expect(within(result).getAllByTestId("lookup-item")).toHaveLength(1);
    expect(result).toHaveTextContent("12,000 subscribers");
    expect(within(result).getByTestId("lookup-notice")).toHaveTextContent("not combined with others");
  });
});

describe("Trend Intelligence (real API)", () => {
  it("lists trends, turns one into an idea and dismisses", async () => {
    renderAt("/trends");
    const card = await screen.findByTestId("trend-t-1");
    expect(card).toHaveTextContent("Signal 2.4");
    fireEvent.click(within(card).getByRole("button", { name: "Turn into idea" }));
    expect(await screen.findByText(/Idea created in the Idea Generator/)).toBeInTheDocument();
    expect(research.trends[0]?.status).toBe("USED");
  });
});

describe("Channel Branding Studio (real API)", () => {
  it("edits a draft, proposes and approves it, which creates the channel", async () => {
    const router = renderAt("/strategies/st-9");
    expect(await screen.findByTestId("blueprint-ok")).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("section-tab-ideas"));
    expect(within(await screen.findByTestId("ideas-table")).getByLabelText("Title of idea 50")).toHaveValue(
      "Idea number 50",
    );
    // The idea edits stay while another section opens (the draft lives in the page).
    fireEvent.click(screen.getByTestId("section-tab-description"));
    fireEvent.change(await screen.findByLabelText("Channel description", { selector: "textarea" }), {
      target: { value: "My own budgets." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
    await waitFor(() => expect(research.strategy.etag).toBe("e2"));
    expect((research.strategy.blueprint as { description: string }).description).toBe("My own budgets.");
    fireEvent.click(screen.getByRole("button", { name: "Propose" }));
    fireEvent.click(await screen.findByRole("button", { name: "Approve" }));
    const dialog = await screen.findByTestId("approve-dialog");
    expect(within(dialog).getByLabelText(/test channel/)).toBeChecked();
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve and create channel" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/channels/ch-1/onboarding"));
    expect(research.approvedChannel).toBe("Budget Lab 1");
  });
});
