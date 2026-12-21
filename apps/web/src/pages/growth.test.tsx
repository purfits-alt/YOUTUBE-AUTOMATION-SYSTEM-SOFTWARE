import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { App, makeQueryClient } from "../app/App";
import { routes } from "../app/routes";
import { resetTestApi } from "../mocks/testApi";

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<App router={router} queryClient={makeQueryClient()} />);
  return router;
}

describe("Growth & Optimization Center (real API, Phase 13 C)", () => {
  it("shows each suggestion with the measured facts it is based on", async () => {
    renderAt("/growth");
    const ok = await screen.findByTestId("state-success");
    expect(ok).toHaveTextContent("Waiting for your decision (2)");
    const cards = screen.getAllByTestId("growth-suggestion");
    const hook = cards[0] as HTMLElement;
    const topic = cards[1] as HTMLElement;
    expect(within(hook).getByText("Hook & retention")).toBeInTheDocument();
    expect(within(hook).getByTestId("growth-evidence")).toHaveTextContent(
      "audience drop at 31% of 'How a calm morning routine changes your focus': -9.5 points of viewers",
    );
    expect(hook).toHaveTextContent("nearest re-hook at 35% (open loop)");
    expect(hook).toHaveTextContent("Try this: In the next script, place a re-hook at about 25%");
    expect(within(topic).getByTestId("growth-idea")).toHaveTextContent(
      "The 90-minute sleep cycle, explained",
    );
    expect(screen.getByRole("tab", { name: "Comments" })).toBeInTheDocument();
  });

  it("accepts a topic into Ideas and rejects another; each moves to Decided", async () => {
    renderAt("/growth");
    await screen.findByTestId("state-success");
    fireEvent.click(screen.getByRole("button", { name: "Accept: add to Ideas" }));
    expect(await screen.findByText("Accepted. The video idea is in Ideas.")).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByTestId("state-success")).toHaveTextContent("Waiting for your decision (1)"),
    );
    expect(screen.getByRole("link", { name: "Open Ideas" })).toHaveAttribute("href", "/channels/ch-1/ideas");
    fireEvent.click(screen.getByRole("button", { name: "Reject" }));
    expect(await screen.findByText("Rejected.")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(/Waiting for your decision/)).not.toBeInTheDocument());
    expect(screen.getByText("Decided earlier")).toBeInTheDocument();
  });

  it("asks for a run now", async () => {
    renderAt("/growth");
    await screen.findByTestId("state-success");
    fireEvent.click(screen.getByTestId("run-growth"));
    expect(await screen.findByText(/The Growth Analyst is working/)).toBeInTheDocument();
  });

  it("explains missing permission and not enough data", async () => {
    resetTestApi({ growth: "permission" });
    renderAt("/growth");
    expect(await screen.findByTestId("growth-permission")).toHaveTextContent("Allow analytics");
    expect(screen.getByRole("link", { name: "Open Analytics" })).toHaveAttribute("href", "/analytics");
    expect(screen.getByTestId("run-growth")).toBeDisabled();
  });

  it("says how much data is still missing", async () => {
    resetTestApi({ growth: "notReady" });
    renderAt("/growth");
    expect(await screen.findByTestId("state-empty")).toHaveTextContent(
      "Not enough data yet: Suggestions need at least 3 videos with 7 days of analytics each (1 so far).",
    );
    expect(screen.getByTestId("run-growth")).toBeDisabled();
  });
});

describe("Comment Assistant tab (real API, Phase 13 D)", () => {
  it("shows each comment as plain text with A28's suggestion, and posts an edited reply", async () => {
    renderAt("/growth?tab=comments");
    const tab = await screen.findByTestId("comments-tab");
    expect(screen.getByRole("tab", { name: "Comments" })).toHaveAttribute("aria-selected", "true");
    expect(within(tab).getByText("Waiting for your decision (2)")).toBeInTheDocument();
    const cards = within(tab).getAllByTestId("comment-suggestion");
    const question = cards[0] as HTMLElement;
    expect(question).toHaveTextContent("Does the 10-minute walk work in winter too?");
    expect(question).toHaveTextContent("on “How a calm morning routine changes your focus”");
    expect(question).toHaveTextContent("Suggested: reply");
    const reply = within(question).getByLabelText("Your reply (you can edit it)");
    expect(reply).toHaveValue("Yes! A short walk in daylight helps in winter too, even on a cloudy day.");
    fireEvent.change(reply, { target: { value: "Yes, it works in winter too." } });
    fireEvent.click(within(question).getByRole("button", { name: "Approve: post reply" }));
    expect(await screen.findByText("Reply posted on YouTube.")).toBeInTheDocument();
    await waitFor(() => expect(within(tab).getByText("Decided earlier")).toBeInTheDocument());
    expect(tab).toHaveTextContent("Reply posted: Yes, it works in winter too.");
  });

  it("asks before removing spam, and ignores without changing YouTube", async () => {
    renderAt("/growth?tab=comments");
    const tab = await screen.findByTestId("comments-tab");
    const spam = within(tab).getAllByTestId("comment-suggestion")[1] as HTMLElement;
    fireEvent.click(within(spam).getByRole("button", { name: "Remove as spam" }));
    const dialog = await screen.findByTestId("comment-spam-dialog");
    expect(dialog).toHaveTextContent("This cannot be undone");
    fireEvent.click(within(dialog).getByRole("button", { name: "Remove as spam" }));
    expect(await screen.findByText("The comment was removed as spam.")).toBeInTheDocument();
    await waitFor(() => expect(within(tab).getByText("Waiting for your decision (1)")).toBeInTheDocument());
    fireEvent.click(within(tab).getByRole("button", { name: "Ignore" }));
    expect(await screen.findByText("Ignored. Nothing was changed on YouTube.")).toBeInTheDocument();
  });

  it("checks now, and turns the assistant off", async () => {
    renderAt("/growth?tab=comments");
    await screen.findByTestId("comments-tab");
    fireEvent.click(screen.getByTestId("run-comments"));
    expect(await screen.findByText(/Checking comments/)).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("comments-enabled"));
    expect(await screen.findByText(/The Comment Assistant is off/)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryAllByTestId("comment-suggestion")).toHaveLength(0));
  });

  it("asks for the comments permission", async () => {
    resetTestApi({ comments: "permission" });
    renderAt("/growth?tab=comments");
    expect(await screen.findByTestId("comments-permission")).toHaveTextContent("Allow comments");
    expect(screen.getByTestId("allow-comments")).toBeEnabled();
  });
});
