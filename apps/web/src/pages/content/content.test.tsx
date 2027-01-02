import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { createMemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { App, makeQueryClient } from "../../app/App";
import { routes } from "../../app/routes";
import { encodeWav } from "../../lib/wav";
import { content, voiceProfileMock } from "../../mocks/contentApi";
import { cueStamp, parseCueStamp } from "./CaptionsPage";
import { bytesOf, parseStamp, stamp, tagChars } from "./SeoPage";
import { reasonNeeded } from "./PackagingCards";
import { resetTestApi, testChannel } from "../../mocks/testApi";

function renderAt(path: string) {
  const router = createMemoryRouter(routes, { initialEntries: [path] });
  render(<App router={router} queryClient={makeQueryClient()} />);
  return router;
}

describe("Cancelled videos (owner report 2027-01-02)", () => {
  it("shows the cancelled videos on the Script Studio page the menu opens", async () => {
    renderAt(`/projects/${content.project.id}/script`);
    const list = await screen.findByTestId("cancelled-list");
    expect(within(list).getByRole("button", { name: "Reopen this video" })).toBeInTheDocument();
  });

  it("lists the chosen channel's cancelled videos with Reopen, and names those of other channels", async () => {
    const router = renderAt("/projects");
    const list = await screen.findByTestId("cancelled-list");
    expect(list).toHaveTextContent("Understanding RAG");
    expect(list).not.toHaveTextContent("Cooking basics"); // another channel's: named, not reopened here
    expect(screen.getByTestId("cancelled-elsewhere")).toHaveTextContent("“Cooking basics”");
    expect(screen.getByTestId("project-list")).not.toHaveTextContent("Understanding RAG");
    fireEvent.click(within(list).getByRole("button", { name: "Reopen this video" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/projects/p-cancelled/script"));
    expect(content.commandRequests.at(-1)?.cmd).toBe("reopen");
  });
});

describe("Idea Generator (real API)", () => {
  it("lists ideas with promise, similarity and owner prompt; shortlists, schedules and approves", async () => {
    const router = renderAt("/channels/ch-1/ideas");
    const first = await screen.findByTestId("idea-i-1");
    expect(within(first).getByTestId("promise")).toHaveTextContent("5 APPS, 1 WINNER");
    expect(first).toHaveTextContent("Your part: Which app did you keep");
    fireEvent.click(within(first).getByRole("button", { name: "Shortlist (decide later)" }));
    expect(await screen.findByText("Shortlisted.")).toBeInTheDocument();
    await waitFor(() => expect(content.ideas[0]?.state).toBe("SHORTLISTED"));

    // The near-duplicate asks for a written reason before approval.
    const dup = screen.getByTestId("idea-i-2");
    expect(dup).toHaveTextContent("Same as “My student budget for 2026, explained” (91% alike)");
    fireEvent.click(within(dup).getByRole("button", { name: "Approve and start research" }));
    const reason = within(dup).getByLabelText(/Why make it anyway/);
    const anyway = within(dup).getByRole("button", { name: "Approve with this reason" });
    expect(anyway).toBeDisabled();
    fireEvent.change(reason, { target: { value: "A yearly update with this year's real numbers." } });
    fireEvent.click(anyway);
    await waitFor(() => expect(router.state.location.pathname).toBe("/projects/p-101/script"));
  });

  it("starts a new idea in one press: the project is made and research starts (owner report 2026-12-08)", async () => {
    const router = renderAt("/channels/ch-1/ideas");
    expect(await screen.findByTestId("idea-steps")).toHaveTextContent("press Start this video");
    const first = await screen.findByTestId("idea-i-1");
    expect(within(first).getByTestId("idea-next")).toHaveTextContent("Next: press Start this video");
    fireEvent.click(within(first).getByTestId("idea-start"));
    await waitFor(() => expect(router.state.location.pathname).toBe("/projects/p-101/script"));
    expect(content.ideas.find((i) => i.id === "i-1")).toMatchObject({
      state: "IN_PRODUCTION",
      project_id: "p-101",
    });
  });

  it("asks for a reason first when the new idea repeats an older one", async () => {
    content.ideas = content.ideas.map((i) => (i.id === "i-2" ? { ...i, state: "SUGGESTED" } : i));
    renderAt("/channels/ch-1/ideas");
    const dup = await screen.findByTestId("idea-i-2");
    fireEvent.click(within(dup).getByTestId("idea-start"));
    expect(await within(dup).findByLabelText(/Why make it anyway/)).toBeInTheDocument();
    expect(content.ideas.find((i) => i.id === "i-2")?.state).toBe("SHORTLISTED");
  });

  it("adds an owner idea (forbidden promises refused) and queues generation", async () => {
    renderAt("/channels/ch-1/ideas");
    fireEvent.click(await screen.findByRole("button", { name: "New idea" }));
    const dialog = await screen.findByTestId("new-idea-dialog");
    fireEvent.change(within(dialog).getByLabelText("Title"), {
      target: { value: "A guaranteed budget trick" },
    });
    fireEvent.change(within(dialog).getByLabelText(/Angle/), { target: { value: "My spending log" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add idea" }));
    expect(await screen.findByText(/makes a promise TubeForge cannot keep/)).toBeInTheDocument();
    fireEvent.change(within(dialog).getByLabelText("Title"), { target: { value: "My real student budget" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Add idea" }));
    expect(await screen.findByText("Idea added.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Generate ideas" }));
    const gen = await screen.findByTestId("generate-dialog");
    fireEvent.click(within(gen).getByRole("button", { name: "Generate ideas" }));
    await waitFor(() => expect(content.generated).toBe(1));
    expect(await screen.findByTestId("ideas-waiting")).toBeInTheDocument();
  });
});

describe("Content Calendar (real API)", () => {
  it("shows scheduled ideas in the month and moves one by date", async () => {
    content.ideas = content.ideas.map((i) => (i.id === "i-3" ? { ...i, calendar_date: isoToday() } : i));
    renderAt("/calendar");
    const chip = await screen.findByTestId("cal-item-i-3");
    expect(within(chip).getByRole("link", { name: "Why octopuses dream" })).toHaveAttribute(
      "href",
      "/projects/p-101/script",
    );
    const next = isoToday(1);
    fireEvent.change(within(chip).getByLabelText(/Move “Why octopuses dream”/), { target: { value: next } });
    await waitFor(() => expect(content.ideas.find((i) => i.id === "i-3")?.calendar_date).toBe(next));
  });
});

function isoToday(plusDays = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + plusDays);
  return `${String(d.getFullYear())}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

describe("Script Studio (real API)", () => {
  it("shows the gates, timing, claims; value-add unlocks approval; owner edits make a new version", async () => {
    renderAt("/projects/p-101/script");
    const header = await screen.findByTestId("project-header");
    expect(within(header).getByText("Script review").closest("li")).toHaveAttribute("aria-current", "step");
    expect(within(header).getByTestId("packaging-promise")).toHaveTextContent("THEY DREAM?");
    expect(within(header).getByTestId("checks")).toHaveTextContent("Add your own value");
    const timing = await screen.findByTestId("timing");
    expect(timing).toHaveTextContent("12.4 s (aim 10–15 s)");
    expect(screen.getByTestId("findings")).toHaveTextContent("All craft checks pass.");
    expect(await screen.findByTestId("owner-parts")).toHaveTextContent("Your parts (2) — optional");

    // A contradicted script fact can be accepted with a reason.
    fireEvent.click(screen.getByRole("button", { name: "Accept with a reason" }));
    const od = await screen.findByTestId("override-dialog");
    fireEvent.change(within(od).getByLabelText(/Why is it fine/), {
      target: { value: "I will say it is one lab study, not all octopuses." },
    });
    fireEvent.click(within(od).getByRole("button", { name: "Accept with a reason" }));
    await waitFor(() => expect(content.claims[1]?.owner_override_reason).toMatch(/one lab study/));

    // Approval is refused until the owner adds value; then it goes through.
    fireEvent.click(within(header).getByRole("button", { name: "Approve script" }));
    expect(await screen.findByText(/Add your own value: 0 of 1/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Your experience"), {
      target: { value: "I watched our neighbour's octopus tank change colour at night." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(screen.getByTestId("value-score")).toHaveTextContent("25 / 100"));

    // Owner edit → version 2.
    fireEvent.change(screen.getByLabelText("Payoff"), {
      target: { value: "What it may mean, in plain words." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save as new version" }));
    expect(await screen.findByText(/Saved as version 2/)).toBeInTheDocument();
    await waitFor(() => expect(content.versions.length).toBe(2));
    expect((content.versions[1]?.body as { payoff: string }).payoff).toBe(
      "What it may mean, in plain words.",
    );
  });
});

describe("Missing facts for the script (owner report 2026-12-06)", () => {
  it("changes the title and promise to match the research", async () => {
    renderAt("/projects/p-101/script");
    const header = await screen.findByTestId("project-header");
    fireEvent.click(within(header).getByTestId("edit-packaging"));
    const form = await within(header).findByTestId("packaging-form");
    fireEvent.change(within(form).getByLabelText("What the viewer will get (one sentence)"), {
      target: { value: "short" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Save title and promise" }));
    expect(await within(form).findByText("At least 10 characters.")).toBeInTheDocument();
    fireEvent.change(within(form).getByLabelText("What the viewer will get (one sentence)"), {
      target: { value: "What scientists saw when sleeping octopuses changed colour." },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Save title and promise" }));
    await waitFor(() =>
      expect(content.project.packaging_promise).toMatchObject({
        title_idea: "Why octopuses dream",
        promise_statement: "What scientists saw when sleeping octopuses changed colour.",
      }),
    );
    expect(content.project.version).toBe(2);
    expect(await screen.findByText(/Title and promise saved/)).toBeInTheDocument();
  });

  it("sends the project back to research with extra search words", async () => {
    renderAt("/projects/p-101/script");
    const box = await screen.findByTestId("redo-research");
    expect(box).toHaveTextContent("Missing facts?");
    fireEvent.change(within(box).getByLabelText(/Extra search words/), {
      target: { value: "food sources of vitamin D, food swaps" },
    });
    fireEvent.click(within(box).getByRole("button", { name: "Research again" }));
    await waitFor(() =>
      expect(content.commandRequests).toContainEqual({
        cmd: "redo-research",
        body: { note: "food sources of vitamin D, food swaps" },
      }),
    );
    expect(await screen.findByText(/Back to research with your extra search words/)).toBeInTheDocument();
  });
});

const SUGGESTION = {
  working_title: "Whisper Explained: Free Speech-to-Text on Your Own PC",
  thumbnail_text: "FREE SPEECH TO TEXT",
  promise_statement:
    "What Whisper is, how it turns speech into text, and which model sizes you can choose from.",
  write_note: "Do not compare speed or error rates between model sizes.",
};

describe("Refused script and unbacked promise (owner request 2026-12-07)", () => {
  it("shows the refusal in red, blocks a repeat press and fills every box from the suggestion", async () => {
    content.project = {
      ...content.project,
      state: "SCRIPTING",
      allowed_commands: ["retry-script", "redo-research", "pause", "cancel"],
      checks: [],
      script_refusal: {
        reason: "The brief lacks benchmarks comparing speed across Whisper model sizes.",
        at: "2026-12-07T19:16:00Z",
        changed: false,
        suggestion: SUGGESTION,
      },
    };
    content.versions = [];
    renderAt("/projects/p-101/script");
    const refusal = await screen.findByTestId("script-refusal");
    expect(refusal).toHaveTextContent("The writer refused this script");
    expect(refusal).toHaveTextContent("lacks benchmarks comparing speed");
    expect(refusal).toHaveTextContent(SUGGESTION.working_title);
    const retry = screen.getByTestId("retry-script");
    const write = within(retry).getByRole("button", { name: "Write again" });
    expect(write).toBeDisabled();
    expect(within(retry).getByTestId("suggest-note")).toHaveTextContent(SUGGESTION.write_note);
    fireEvent.click(within(retry).getByRole("button", { name: "Use this note" }));
    expect(within(retry).getByLabelText(/Instruction for the new draft/)).toHaveValue(SUGGESTION.write_note);
    expect(write).toBeEnabled();

    fireEvent.click(within(refusal).getByTestId("refusal-use-suggestion"));
    const form = await screen.findByTestId("packaging-form");
    expect(within(form).getByTestId("suggest-working_title")).toHaveTextContent(SUGGESTION.working_title);
    expect(within(form).getByTestId("suggest-thumbnail_text_idea")).toHaveTextContent(
      SUGGESTION.thumbnail_text,
    );
    expect(within(form).getByTestId("suggest-promise_statement")).toHaveTextContent(
      SUGGESTION.promise_statement,
    );
    fireEvent.click(within(form).getByTestId("use-all-suggestions"));
    expect(within(form).getByLabelText("Working title")).toHaveValue(SUGGESTION.working_title);
    expect(within(form).getByLabelText("Thumbnail text")).toHaveValue(SUGGESTION.thumbnail_text);
    fireEvent.click(within(form).getByRole("button", { name: "Save title and promise" }));
    await waitFor(() => expect(content.project.working_title).toBe(SUGGESTION.working_title));
    expect(content.project.packaging_promise).toMatchObject({
      thumbnail_text_idea: SUGGESTION.thumbnail_text,
      promise_statement: SUGGESTION.promise_statement,
    });
    expect(await screen.findByText(/You changed the title, promise or research/)).toBeInTheDocument();
  });

  it("shows an automatic change with the old wording, and Undo puts it back (owner request 2026-12-08)", async () => {
    const old = {
      working_title: "Whisper model sizes compared",
      thumbnail_text: "WHICH IS FASTEST?",
      promise_statement: "Speed and accuracy of every Whisper model size, tested.",
    };
    content.project = {
      ...content.project,
      state: "RESEARCH_REVIEW",
      allowed_commands: ["approve-research", "request-research-changes", "pause", "cancel"],
      checks: [],
      working_title: SUGGESTION.working_title,
      packaging_promise: {
        title_idea: SUGGESTION.working_title,
        thumbnail_text_idea: SUGGESTION.thumbnail_text,
        promise_statement: SUGGESTION.promise_statement,
        auto_changes: 1,
        auto_changed: {
          from: old,
          to: {
            working_title: SUGGESTION.working_title,
            thumbnail_text: SUGGESTION.thumbnail_text,
            promise_statement: SUGGESTION.promise_statement,
          },
          stage: "research",
          reason: "the research has no facts for: speed per model size.",
          write_note: SUGGESTION.write_note,
          at: "2026-12-08T03:00:00Z",
        },
      },
    };
    renderAt("/projects/p-101/script");
    const box = await screen.findByTestId("auto-changed");
    expect(box).toHaveTextContent("Title and promise changed automatically");
    expect(box).toHaveTextContent("speed per model size");
    expect(box).toHaveTextContent(old.working_title);
    expect(box).toHaveTextContent(SUGGESTION.working_title);
    fireEvent.click(within(box).getByTestId("auto-undo"));
    await waitFor(() => expect(content.project.working_title).toBe(old.working_title));
    expect(content.project.packaging_promise).toEqual({
      title_idea: old.working_title,
      thumbnail_text_idea: old.thumbnail_text,
      promise_statement: old.promise_statement,
    });
    await waitFor(() => expect(screen.queryByTestId("auto-changed")).not.toBeInTheDocument());
  });

  it("warns at research review when the research does not back the promise", async () => {
    const promise = content.project.packaging_promise as Record<string, string>;
    content.project = {
      ...content.project,
      state: "RESEARCH_REVIEW",
      allowed_commands: ["approve-research", "request-research-changes", "pause", "cancel"],
      checks: [],
    };
    const brief = content.briefs[0];
    if (!brief) throw new Error("no brief in the mock");
    content.briefs = [
      {
        ...brief,
        status: "SUBMITTED",
        content: {
          ...brief.content,
          promise_check: {
            backed: false,
            unsupported: ["what the colour patterns mean"],
            suggestion: SUGGESTION,
            checked: {
              working_title: content.project.working_title,
              thumbnail_text: promise.thumbnail_text_idea,
              promise_statement: promise.promise_statement,
            },
          },
        },
      },
    ];
    renderAt("/projects/p-101/script");
    const warning = await screen.findByTestId("promise-warning");
    expect(warning).toHaveTextContent("what the colour patterns mean");
    fireEvent.click(within(warning).getByTestId("promise-use-suggestion"));
    const form = await screen.findByTestId("packaging-form");
    fireEvent.click(within(form).getByRole("button", { name: "Use the suggestion for Thumbnail text" }));
    expect(within(form).getByLabelText("Thumbnail text")).toHaveValue(SUGGESTION.thumbnail_text);
    expect(within(form).getByLabelText("Working title")).toHaveValue("Why octopuses dream");
  });

  it("drops the warning once the promise it was about has changed", async () => {
    content.project = { ...content.project, state: "RESEARCH_REVIEW", checks: [] };
    const brief = content.briefs[0];
    if (!brief) throw new Error("no brief in the mock");
    content.briefs = [
      {
        ...brief,
        content: {
          ...brief.content,
          promise_check: {
            backed: false,
            unsupported: ["x"],
            suggestion: SUGGESTION,
            checked: {
              working_title: "An older title",
              thumbnail_text: "OLD",
              promise_statement: "An older promise.",
            },
          },
        },
      },
    ];
    renderAt("/projects/p-101/script");
    await screen.findByTestId("project-header");
    expect(await screen.findByText(/Researchers filmed sleeping octopuses/)).toBeInTheDocument();
    expect(screen.queryByTestId("promise-warning")).not.toBeInTheDocument();
  });
});

describe("Script Studio while researching", () => {
  it("runs research again with extra search words", async () => {
    content.project = {
      ...content.project,
      state: "RESEARCHING",
      allowed_commands: ["retry-research", "pause", "cancel"],
      checks: [],
    };
    content.versions = [];
    renderAt("/projects/p-101/script");
    const box = await screen.findByTestId("retry-research");
    fireEvent.change(within(box).getByLabelText(/Extra search words/), {
      target: { value: "Code Llama, VS Code" },
    });
    fireEvent.click(within(box).getByRole("button", { name: "Research again" }));
    expect(await screen.findByText(/Research is running again/)).toBeInTheDocument();
  });
});

describe("Pipeline (ADR-0031)", () => {
  it("shows every station, the live job with its %, and what comes next", async () => {
    renderAt("/pipeline#stations");
    const board = await screen.findByTestId("stations");
    const research = within(board).getByTestId("station-research");
    expect(within(research).getByTestId("box-inbox")).toHaveTextContent("from Approved idea");
    expect(within(research).getByTestId("box-progress")).toHaveTextContent(
      "In progress1Run a code assistant on your own PC · 35%",
    );
    expect(within(research).getByTestId("box-forwarded")).toHaveTextContent("to Check the research");
    // The script under review passed research and script writing: complete there, forwarded on.
    expect(within(research).getByTestId("box-complete")).toHaveTextContent("Complete1");
    const writing = within(board).getByTestId("station-script");
    expect(within(writing).getByTestId("box-forwarded")).toHaveTextContent(
      "Forwarded1to Approve the scriptWhy octopuses dream",
    );
    const review = within(board).getByTestId("station-script_review");
    expect(review).toHaveTextContent("You");
    expect(within(review).getByTestId("box-inbox")).toHaveTextContent(
      "Inbox1from Script writingWhy octopuses dream",
    );
    expect(within(board).getByTestId("station-storyboard")).toHaveTextContent("TubeForge"); // built in Phase 8 B
    expect(within(board).getByTestId("station-voice")).toHaveTextContent("TubeForge"); // built in Phase 8 C
    // Every station up to the upload is built (Phase 12); thumbnails come right after the render.
    expect(within(board).getByTestId("station-edit")).toHaveTextContent("TubeForge");
    expect(within(board).getByTestId("station-package")).toHaveTextContent("from Render");
    expect(within(board).getByTestId("station-upload")).toHaveTextContent("TubeForge");
    expect(within(board).getByTestId("station-analytics")).toHaveTextContent("Phase 13");

    fireEvent.click(screen.getByTestId("section-tab-videos"));
    const working = await screen.findByTestId("pipeline-p-102");
    expect(working).toHaveAttribute("data-activity", "WORKING");
    const bar = within(working).getByRole("progressbar");
    expect(bar).toHaveAttribute("aria-valuenow", "35");
    expect(working).toHaveTextContent("Reading articles (4 of 9)");
    expect(working).toHaveTextContent("about 75 s left");
    expect(within(working).getByTestId("next")).toHaveTextContent("Check the research (your turn)");
    expect(within(working).getByRole("listitem", { current: "step" })).toHaveTextContent("Research: now");

    const waiting = screen.getByTestId("pipeline-p-101");
    expect(waiting).toHaveAttribute("data-activity", "YOUR_TURN");
    expect(within(waiting).getByTestId("next")).toHaveTextContent("Storyboard (starts by itself)");
    fireEvent.click(screen.getByTestId("section-tab-other-work"));
    expect(await screen.findByTestId("pipeline-jobs")).toHaveTextContent("New ideas");
  });

  it("has a card per channel with its state, and the page follows the picked channel", async () => {
    resetTestApi({ channels: [testChannel(), testChannel({ id: "ch-2", name: "Urdu Kahaniyan" })] });
    renderAt("/pipeline#channels");
    const cards = await screen.findByTestId("channel-cards");
    const calm = within(cards).getByTestId("channel-card-ch-1");
    expect(calm).toHaveAttribute("aria-pressed", "true");
    expect(calm).toHaveTextContent("Calm Science");
    expect(calm).toHaveTextContent("Active");
    expect(calm).toHaveTextContent("2 videos on the line");
    expect(calm).toHaveTextContent("1working");
    expect(calm).toHaveTextContent("1your turn");
    const urdu = within(cards).getByTestId("channel-card-ch-2");
    expect(urdu).toHaveTextContent("Setting up");
    expect(urdu).toHaveTextContent("0 videos on the line");
    fireEvent.click(screen.getByTestId("section-tab-stations"));
    expect(await screen.findByRole("heading", { name: "State board — Calm Science" })).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("section-tab-videos"));
    expect((await screen.findByTestId("pipeline-projects")).children).toHaveLength(2);

    // Picking the other channel (here or in the top bar) switches the whole page.
    fireEvent.change(screen.getByLabelText("Channel", { selector: "#pipeline-channel" }), {
      target: { value: "ch-2" },
    });
    expect(await screen.findByText(/No videos are in production yet/)).toBeInTheDocument();
    fireEvent.click(screen.getByTestId("section-tab-stations"));
    expect(await screen.findByRole("heading", { name: "State board — Urdu Kahaniyan" })).toBeInTheDocument();
    expect(screen.queryByTestId("pipeline-projects")).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId("section-tab-channels"));
    fireEvent.click(within(await screen.findByTestId("channel-cards")).getByTestId("channel-card-ch-1"));
    fireEvent.click(screen.getByTestId("section-tab-stations"));
    expect(await screen.findByRole("heading", { name: "State board — Calm Science" })).toBeInTheDocument();
  });

  it("shows the live bar in Script Studio and on the projects list", async () => {
    renderAt("/projects/p-102/script");
    const live = await screen.findByTestId("project-progress");
    expect(within(live).getByRole("progressbar")).toHaveAttribute("aria-valuenow", "35");
    expect(live).toHaveTextContent("Reading articles (4 of 9)");
  });

  it("writes the script again with an instruction", async () => {
    content.project = {
      ...content.project,
      state: "SCRIPTING",
      allowed_commands: ["retry-script", "pause", "cancel"],
      checks: [],
    };
    renderAt("/projects/p-101/script");
    const box = await screen.findByTestId("retry-script");
    fireEvent.change(within(box).getByLabelText(/Instruction for the new draft/), {
      target: { value: "Shorter hook" },
    });
    fireEvent.click(within(box).getByRole("button", { name: "Write again" }));
    expect(await screen.findByText(/The script is being written again/)).toBeInTheDocument();
  });
});

describe("Channel art (Phase 8 step A)", () => {
  it("draws logos and banners, picks one of each, and makes the watermark from the owner's logo", async () => {
    renderAt("/strategies/st-9#channel-art");
    const panel = await screen.findByTestId("channel-art");
    fireEvent.change(await within(panel).findByLabelText("Banner tagline (optional)"), {
      target: { value: "Science, calmly" },
    });
    fireEvent.click(within(panel).getByRole("button", { name: "Draw logo and banner" }));
    const logo2 = await within(panel).findByTestId("logo-2");
    await waitFor(() => expect(content.artRequests).toEqual([{ tagline: "Science, calmly" }]));
    expect(within(panel).getByTestId("banner-1")).toHaveTextContent("Photo centre");
    // Photo designs name the free photo they are drawn on (owner request 2026-12-19).
    expect(within(within(panel).getByTestId("banner-1")).getByTestId("photo-credit")).toHaveTextContent(
      "Photo by Ana Lab on Pexels (Pexels License)",
    );
    expect(within(panel).getByTestId("banner-3")).toHaveTextContent("Band · Hexagons");
    expect(within(panel).getAllByRole("link", { name: "Download PNG" }).length).toBe(6);

    fireEvent.click(within(logo2).getByRole("button", { name: "Pick this one" }));
    await waitFor(() =>
      expect(within(logo2).getByRole("button", { name: "Picked" })).toHaveAttribute("aria-pressed", "true"),
    );
    expect(content.art.chosen_logo?.variant).toBe(2);
    fireEvent.click(
      within(within(panel).getByTestId("banner-3")).getByRole("button", { name: "Pick this one" }),
    );
    await waitFor(() => expect(content.art.chosen_banner?.variant).toBe(3));

    // The watermark needs the owner's file and the "it is mine" confirmation.
    const mark = within(panel).getByTestId("watermark");
    const make = within(mark).getByRole("button", { name: "Make watermark" });
    expect(make).toBeDisabled();
    const file = new File([new Uint8Array([137, 80, 78, 71])], "semrs.png", { type: "image/png" });
    fireEvent.change(within(mark).getByLabelText("Your logo file"), { target: { files: [file] } });
    expect(make).toBeDisabled();
    fireEvent.click(within(mark).getByLabelText("This is my own brand logo"));
    fireEvent.click(make);
    await waitFor(() => expect(content.watermarkUploads).toEqual([{ type: "image/png", confirmed: true }]));
    expect(await within(mark).findByAltText("Your video watermark")).toBeInTheDocument();
  });

  it("Branding Studio: a new channel without a blueprint gets its logo and banner from chosen colours", async () => {
    content.art = { ...content.art, blueprint: null, logos: [], banners: [] };
    content.artRequests = [];
    renderAt("/strategies");
    const section = await screen.findByTestId("channel-branding");
    expect(within(section).getByRole("combobox", { name: "Channel" })).toHaveTextContent("Calm Science");
    const panel = await within(section).findByTestId("channel-art");
    expect(within(panel).getByTestId("art-colours")).toHaveTextContent("no blueprint");
    fireEvent.click(within(panel).getByRole("button", { name: "Draw logo and banner" }));
    await waitFor(() =>
      expect(content.artRequests).toEqual([{ colours: ["#1B1F3B", "#F5F3EE", "#E4572E"] }]),
    );
    expect(await within(panel).findByTestId("logo-1")).toBeInTheDocument();
    expect(within(section).getByRole("link", { name: /Logo, banner and description/ })).toHaveAttribute(
      "href",
      "/channels/ch-1/onboarding",
    );
  });

  it("designs a banner from a free photo with text boxes, previews every device, and takes a Canva design", async () => {
    content.stockReady = true;
    content.bannerDesigns = [];
    content.artUploads = [];
    renderAt("/strategies/st-9#channel-art");
    const designer = await screen.findByTestId("banner-designer");
    fireEvent.change(await within(designer).findByLabelText("Search free photos"), {
      target: { value: "desert night" },
    });
    fireEvent.click(within(designer).getByRole("button", { name: "Search" }));
    const photo = await within(designer).findByRole("button", { name: /Night sky over the valley/ });
    fireEvent.click(photo);
    fireEvent.change(within(designer).getByLabelText("Text box 3"), {
      target: { value: "New video every Friday" },
    });
    fireEvent.change(within(designer).getByLabelText("Layout"), { target: { value: "band" } });
    // Live previews: phone first, then tablet, PC and TV, each with the text boxes.
    const tabs = within(designer).getByTestId("device-tabs");
    expect(within(tabs).getByTestId("preview-phone")).toHaveTextContent("New video every Friday");
    expect(within(tabs).getByTestId("preview-phone")).toHaveTextContent("Phone shows the centre 1546 × 423");
    for (const [tab, caption] of [
      ["Tablet", "1855 × 423"],
      ["PC", "2560 × 423"],
      ["TV", "whole 2560 × 1440"],
    ] as const) {
      fireEvent.click(within(tabs).getByRole("tab", { name: tab }));
      expect(within(tabs).getByRole("tab", { name: tab })).toHaveAttribute("aria-selected", "true");
      expect(tabs).toHaveTextContent(caption);
    }
    const make = within(designer).getByRole("button", { name: "Make my banner" });
    expect(make).toBeDisabled();
    fireEvent.click(within(designer).getByLabelText(/I chose this photo and accept its licence/));
    fireEvent.click(make);
    await waitFor(() => expect(content.bannerDesigns).toHaveLength(1));
    expect(content.bannerDesigns[0]).toMatchObject({
      provider: "pexels",
      item_id: "1002",
      layout: "band",
      align: "centre",
      confirm: true,
      texts: [
        { text: "Calm Science", size: "title" },
        { text: "Calm science, explained in plain words", size: "subtitle" },
        { text: "New video every Friday", size: "small" },
      ],
    });
    const panel = screen.getByTestId("channel-art");
    expect(await within(panel).findByText("Your design · band")).toBeInTheDocument();

    // Canva: download the pick, edit in Canva, bring the PNG back.
    const canva = screen.getByTestId("canva-box");
    expect(within(canva).getByRole("link", { name: "Open Canva" })).toHaveAttribute(
      "href",
      "https://www.canva.com/",
    );
    expect(within(canva).getByRole("link", { name: "Download the picked banner" })).toHaveAttribute(
      "download",
    );
    const file = new File([new Uint8Array([137, 80, 78, 71])], "canva.png", { type: "image/png" });
    fireEvent.change(within(canva).getByLabelText("Your finished file"), { target: { files: [file] } });
    const upload = within(canva).getByRole("button", { name: "Upload my design" });
    expect(upload).toBeDisabled();
    fireEvent.click(within(canva).getByLabelText(/I made this design, or may use every element/));
    fireEvent.click(upload);
    await waitFor(() =>
      expect(content.artUploads).toEqual([{ role: "BANNER", confirmed: true, madeWith: "Canva" }]),
    );
  });

  it("Asset Library is empty until files are made", async () => {
    content.art = { ...content.art, logos: [], banners: [] };
    content.licensed = [];
    renderAt("/assets");
    expect(await screen.findByText(/The library is empty/)).toBeInTheDocument();
  });

  it("Asset Library keeps the licence proof of a bought clip", async () => {
    renderAt("/assets");
    const clip = await screen.findByTestId("asset-as-clip-1");
    expect(clip).toHaveTextContent("Storyblocks subscription licence");
    const file = new File(["%PDF-1.7 receipt"], "receipt.pdf", { type: "application/pdf" });
    fireEvent.change(within(clip).getByLabelText(/Add licence proof/), { target: { files: [file] } });
    expect(await screen.findByText("The proof is kept with the file's rights record.")).toBeInTheDocument();
    expect(await within(clip).findByText("Licence proof kept ✓")).toBeInTheDocument();
  });
});

describe("Your parts (owner decision 2026-11-27: optional, never read aloud)", () => {
  it("puts the owner's words in place of [[OWNER: …]]", async () => {
    renderAt("/projects/p-101/script");
    const parts = await screen.findByTestId("owner-parts");
    expect(parts).toHaveTextContent("the app you kept and why");
    const put = within(parts).getByRole("button", { name: "Put my words in" });
    expect(put).toBeDisabled();
    fireEvent.change(within(parts).getAllByPlaceholderText("Your own words (optional)")[1] as HTMLElement, {
      target: { value: "I kept the notebook app because it was the only one I opened daily." },
    });
    fireEvent.click(put);
    expect(await screen.findByText(/Saved as version 2/)).toBeInTheDocument();
    const saved = content.versions[1]?.body as { sections: { text: string }[] };
    expect(JSON.stringify(saved)).not.toContain("[[OWNER:");
    expect(saved.sections.map((x) => x.text)).toContain(
      "I kept the notebook app because it was the only one I opened daily.",
    );
  });

  it("suggests 3 options; a fill-in needs the owner's real details before it goes in", async () => {
    renderAt("/projects/p-101/script");
    const parts = await screen.findByTestId("owner-parts");
    fireEvent.click(within(parts).getAllByRole("button", { name: "Suggest 3 options" })[1] as HTMLElement);
    const options = await within(parts).findByTestId("part-options-1");
    expect(options).toHaveTextContent("Your sentence");
    expect(options).toHaveTextContent("Ask viewers");
    expect(options).toHaveTextContent("General line");
    const box = within(parts).getAllByPlaceholderText("Your own words (optional)")[1] as HTMLTextAreaElement;
    fireEvent.click(within(options).getByLabelText(/I kept ___ because ___/));
    expect(box.value).toBe("I kept ___ because ___.");
    const put = within(parts).getByRole("button", { name: "Put my words in" });
    expect(put).toBeDisabled();
    expect(within(parts).getByTestId("blanks-left")).toHaveTextContent(
      "TubeForge never invents your experience",
    );
    fireEvent.change(box, { target: { value: "I kept the notebook app because I opened it daily." } });
    expect(put).toBeEnabled();
    fireEvent.click(within(options).getByLabelText(/Which app would you keep/));
    expect(box.value).toBe("Which app would you keep?");
    fireEvent.click(put);
    expect(await screen.findByText(/Saved as version 2/)).toBeInTheDocument();
    expect(JSON.stringify(content.versions[1]?.body)).toContain("Which app would you keep?");
  });

  it("removes empty parts and keeps them as optional suggestions", async () => {
    renderAt("/projects/p-101/script");
    const parts = await screen.findByTestId("owner-parts");
    fireEvent.click(within(parts).getByRole("button", { name: "Remove my empty parts" }));
    expect(await screen.findByText(/Saved as version 2/)).toBeInTheDocument();
    const saved = content.versions[1]?.body as { owner_slots: { prompt: string }[] };
    expect(JSON.stringify(saved)).not.toContain("[[OWNER:");
    expect(saved.owner_slots.map((x) => x.prompt)).toContain("the app you kept and why");
    expect(await screen.findByTestId("owner-suggestions")).toHaveTextContent("the app you kept and why");
    expect(screen.queryByTestId("owner-parts")).not.toBeInTheDocument();
  });

  it("tells the owner to reopen an approved script that still has empty parts", async () => {
    content.project = {
      ...content.project,
      state: "STORYBOARDING",
      allowed_commands: ["reopen-script", "pause", "cancel"],
      checks: [],
    };
    renderAt("/projects/p-101/script");
    expect(await screen.findByTestId("reopen-hint")).toHaveTextContent("2 empty [[OWNER: …]] part(s)");
    expect(
      within(screen.getByTestId("project-header")).getByRole("button", { name: "Reopen the script" }),
    ).toBeInTheDocument();
  });
});

describe("Storyboard and Visual Studio (Phase 8 step B)", () => {
  it("shows the scenes with the hook first; the owner's changes save a new version", async () => {
    renderAt("/projects/p-101/storyboard");
    const hook = await screen.findByTestId("scene-1");
    expect(hook).toHaveTextContent("Hook");
    expect(hook).toHaveTextContent("Your heart slows down at night.");
    expect(screen.getByTestId("scene-3")).toHaveTextContent("Pattern interrupt");
    expect(screen.getByTestId("project-header")).toHaveTextContent("4 scenes");
    const save = screen.getByRole("button", { name: "Save as a new version" });
    expect(save).toBeDisabled();
    const second = screen.getByTestId("scene-2");
    fireEvent.change(within(second).getByLabelText(/Text on screen/), {
      target: { value: "Guaranteed sleep" },
    });
    fireEvent.click(save);
    expect(await screen.findByText(/makes a promise TubeForge cannot keep/)).toBeInTheDocument();
    fireEvent.change(within(second).getByLabelText(/Text on screen/), { target: { value: "Repair time" } });
    fireEvent.click(save);
    expect(await screen.findByText("Saved as a new storyboard version.")).toBeInTheDocument();
    await waitFor(() => expect(content.storyboard.version).toBe(2));
    expect(content.storyboard.scenes[1]?.on_screen_text).toBe("Repair time");
    expect(content.storyboard.scenes[1]?.narration).toBe(
      "Deep sleep is when the body recovers. It mostly happens early in the night.",
    );
  });

  it("shows each scene's picture with its rights and redraws one with another template", async () => {
    renderAt("/projects/p-101/visuals");
    const first = await screen.findByTestId("visual-1");
    expect(within(first).getByRole("img", { name: "Picture for scene 1" })).toBeInTheDocument();
    expect(first).toHaveTextContent("Rights record ✓");
    expect(first).toHaveTextContent("Numbers from research claims c1");
    expect(screen.getByText("4 of 4 scenes have a picture")).toBeInTheDocument();
    expect(screen.getByTestId("visual-2")).toHaveTextContent("TubeForge changed the suggestion");
    expect(screen.getByTestId("visual-3")).toHaveTextContent("dinner table at night");

    const second = screen.getByTestId("visual-2");
    fireEvent.click(within(second).getByRole("button", { name: "Change the picture" }));
    const form = within(second).getByRole("form", { name: "Change the picture of scene 2" });
    // Your own photo (Phase 8 D3): the photo templates open the rights form.
    fireEvent.change(within(form).getByLabelText("Template"), { target: { value: "ken_burns_photo" } });
    const media = within(form).getByTestId("media-upload");
    const pick = within(media).getByLabelText(/Choose the file/);
    expect(pick).toBeDisabled();
    fireEvent.click(within(media).getByLabelText("I took or made this myself."));
    fireEvent.change(pick, {
      target: { files: [new File(["\xff\xd8\xff"], "valley.jpg", { type: "image/jpeg" })] },
    });
    expect(await screen.findByText(/Your file is saved with its rights/)).toBeInTheDocument();
    expect(content.sceneRequests).toContainEqual(
      expect.objectContaining({ scene: "sc-2", template_id: "ken_burns_photo" }) as unknown,
    );
    content.sceneRequests = [];
    fireEvent.click(within(second).getByRole("button", { name: "Change the picture" }));
    const form2 = within(second).getByRole("form", { name: "Change the picture of scene 2" });
    fireEvent.change(within(form2).getByLabelText("Template"), { target: { value: "kinetic_title" } });
    fireEvent.change(within(form2).getByLabelText("Text"), { target: { value: "Repair time" } });
    fireEvent.click(within(form2).getByRole("button", { name: "Draw it" }));
    expect(await screen.findByText("Scene 2 is being drawn again.")).toBeInTheDocument();
    expect(content.sceneRequests).toEqual([
      { scene: "sc-2", template_id: "kinetic_title", params: { text: "Repair time" } },
    ]);
  });
});

describe("Free stock in Visual Studio (Phase 8 step D4)", () => {
  it("searches the switched-on provider, shows the licence and imports one picked photo", async () => {
    content.sceneRequests = [];
    renderAt("/projects/p-101/visuals");
    const third = await screen.findByTestId("visual-3");
    fireEvent.click(within(third).getByRole("button", { name: "Change the picture" }));
    const form = within(third).getByRole("form", { name: "Change the picture of scene 3" });
    fireEvent.change(within(form).getByLabelText("Template"), { target: { value: "ken_burns_photo" } });
    fireEvent.click(within(form).getByRole("button", { name: "Free stock (Pexels / Pixabay)" }));
    const picker = await within(form).findByTestId("stock-picker");
    // Only Pexels is on (with a key) in the sample data, so there is no provider choice.
    expect(within(picker).queryByLabelText("Stock provider")).not.toBeInTheDocument();
    fireEvent.change(within(picker).getByLabelText("Search words"), { target: { value: "desert rocks" } });
    fireEvent.click(within(picker).getByRole("button", { name: "Search" }));
    const results = await within(picker).findByRole("list", { name: "Search results" });
    expect(within(picker).getByText("Photos and videos provided by Pexels")).toBeInTheDocument();
    fireEvent.click(within(results).getByRole("button", { name: /Photo by Ana Ruiz on Pexels/ }));
    const licence = within(picker).getByTestId("stock-licence");
    expect(licence).toHaveTextContent("Pexels License");
    expect(licence).toHaveTextContent("Selling unaltered copies");
    const use = within(licence).getByRole("button", { name: "Use it for this scene" });
    expect(use).toBeDisabled();
    fireEvent.click(within(licence).getByRole("checkbox"));
    fireEvent.click(use);
    expect(await screen.findByText(/downloading the item with its licence/)).toBeInTheDocument();
    expect(content.sceneRequests).toContainEqual(
      expect.objectContaining({
        scene: "sc-3",
        template_id: "ken_burns_photo",
        params: expect.objectContaining({ provider: "pexels", item_id: "1001", confirm: true }) as unknown,
      }) as unknown,
    );
  });
});

describe("Scenes before any picture exists (owner report 2026-12-03)", () => {
  it("lists the scenes with Change the picture and Fill with stock when no picture is drawn yet", async () => {
    content.storyboard = {
      ...content.storyboard,
      project_state: "ASSET_GENERATION",
      job: null,
      scenes: content.storyboard.scenes.map((s) => ({ ...s, visual_url: null })),
    };
    renderAt("/projects/p-101/visuals");
    expect(await screen.findByTestId("no-pictures-yet")).toHaveTextContent("No scene has a picture yet");
    const first = screen.getByTestId("visual-1");
    expect(within(first).getByRole("button", { name: "Change the picture" })).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Fill scenes with stock now" })).toBeInTheDocument();
  });
});

describe("My voice in Settings (owner request 2026-12-04)", () => {
  it("shows My voice on the Settings page, without opening a video project", async () => {
    renderAt("/settings#my-voice");
    const section = await screen.findByTestId("settings-my-voice");
    expect(await within(section).findByTestId("my-voice")).toHaveTextContent("Record about 3 minutes");
    expect(section).toHaveTextContent("My voice (your own voice only)");
    expect(section).toHaveTextContent("Voiceover Studio");
  });
});

describe("Pictures after the narration (owner report 2026-12-04)", () => {
  it("keeps Change the picture and Fill with stock while the video is put together", async () => {
    content.storyboard = {
      ...content.storyboard,
      project_state: "ASSEMBLY",
      editable: false,
      pictures_editable: true,
    };
    renderAt("/projects/p-101/visuals");
    const first = await screen.findByTestId("visual-1");
    expect(within(first).getByRole("button", { name: "Change the picture" })).toBeInTheDocument();
    expect(screen.queryByTestId("pictures-locked")).not.toBeInTheDocument();
  });

  it("says why the pictures are locked when they are", async () => {
    content.storyboard = {
      ...content.storyboard,
      project_state: "PUBLISHED",
      editable: false,
      pictures_editable: false,
    };
    renderAt("/projects/p-101/visuals");
    expect(await screen.findByTestId("pictures-locked")).toHaveTextContent("locked");
    expect(
      within(screen.getByTestId("visual-1")).queryByRole("button", { name: "Change the picture" }),
    ).toBeNull();
  });
});

describe("Several projects per channel (owner request 2026-12-01)", () => {
  it("shows a project picker with the chosen channel's projects on project pages", async () => {
    renderAt("/projects/p-101/visuals");
    const picker = await screen.findByTestId("project-switcher");
    expect(within(picker).getByRole("combobox")).toBeInTheDocument();
    expect(picker).toHaveTextContent(/projects? on this channel/);
  });
});

describe("Stock first in Visual Studio (owner request 2026-11-29)", () => {
  it("connects a free stock site with a test, then fills the scenes with stock", async () => {
    content.stockReady = false;
    content.stockFills = 0;
    renderAt("/projects/p-101/visuals");
    const box = await screen.findByTestId("stock-connect");
    expect(within(box).getByLabelText("Stock provider")).toHaveTextContent(
      "Pexels · videos and photos · free key",
    );
    expect(box).toHaveTextContent("Pexels has paused new API keys");
    const connect = within(box).getByRole("button", { name: "Connect and test" });
    expect(connect).toBeDisabled();
    fireEvent.change(within(box).getByLabelText("Your free API key"), { target: { value: "wrong-key-1" } });
    fireEvent.click(connect);
    expect(await within(box).findByRole("status")).toHaveTextContent("refused the API key");
    fireEvent.change(within(box).getByLabelText("Your free API key"), { target: { value: "good-key-123" } });
    fireEvent.click(within(box).getByRole("button", { name: "Connect and test" }));
    const on = await screen.findByTestId("stock-first");
    expect(on).toHaveTextContent("Stock first is on (Pexels)");
    fireEvent.click(within(on).getByRole("button", { name: "Fill scenes with stock now" }));
    expect(await screen.findByText(/finding stock videos and photos/)).toBeInTheDocument();
    expect(content.stockFills).toBe(1);
  });
});

describe("Voiceover Studio (Phase 8 step C)", () => {
  it("shows each scene's takes, records a take from a WAV file and uses the narration", async () => {
    renderAt("/projects/p-101/voice");
    const third = await screen.findByTestId("narration-3");
    expect(third).toHaveTextContent("No take yet");
    expect(screen.getByTestId("narration-1")).toHaveTextContent("Take 1 · Heart (US English, female)");
    const finish = screen.getByRole("button", { name: "Use this narration" });
    expect(finish).toBeDisabled(); // a scene has no take yet

    const wav = encodeWav(new Float32Array(4800).fill(0.2), 48_000);
    const file = new File([await wav.arrayBuffer()], "scene3.wav", { type: "audio/wav" });
    fireEvent.change(within(third).getByLabelText(/or upload a WAV file/), { target: { files: [file] } });
    expect(
      await screen.findByText("Your take for scene 3 is being checked and levelled."),
    ).toBeInTheDocument();
    expect(content.narrationRequests).toContainEqual({
      kind: "recording",
      body: { scene: "sc-3", bytes: 9644 },
    });
    await waitFor(() => expect(screen.getByTestId("narration-3")).toHaveTextContent("Your recording"));

    fireEvent.click(await screen.findByRole("button", { name: "Use this narration" }));
    expect(await screen.findByText("Narration saved: the video moves on to editing.")).toBeInTheDocument();
  });

  it("a video narrated before the voice changed says so and goes back with one button", async () => {
    // Owner report 2026-12-26: the clone was applied after the narration; the preview kept the old voice.
    content.narration = {
      ...content.narration,
      project_state: "ROUGH_CUT_REVIEW",
      editable: false,
      stale_takes: 3,
      can_revoice: true,
    };
    renderAt("/projects/p-101/voice");
    const stale = await screen.findByTestId("voice-stale");
    expect(stale).toHaveTextContent("3 scene(s) speak in the old voice");
    fireEvent.click(within(stale).getByRole("button", { name: "Narrate again in my voice" }));
    expect(
      await screen.findByText(/Back to the voice-over: the scenes are being narrated again/),
    ).toBeInTheDocument();
    content.narration = { ...content.narration, stale_takes: 0 };
  });

  it("lists licensed voices for the channel's language and saves the choice", async () => {
    renderAt("/projects/p-101/voice");
    const settings = await screen.findByTestId("voice-settings");
    expect(within(settings).getByTestId("voice-kokoro:af_heart")).toHaveTextContent("Commercial use OK");
    expect(within(settings).queryByTestId("voice-piper:ur_PK-fasih-medium")).toBeNull(); // another language
    fireEvent.click(within(settings).getByLabelText(/George/));
    fireEvent.click(
      within(within(settings).getByTestId("voice-kokoro:bm_george")).getByRole("button", { name: "Listen" }),
    );
    expect(
      await screen.findByText("A sample of George (UK English, male) is being made."),
    ).toBeInTheDocument();
    fireEvent.click(within(settings).getByRole("button", { name: "Save the voice choice" }));
    expect(await screen.findByText("Voice choice saved.")).toBeInTheDocument();
    expect(content.narrationRequests).toContainEqual({
      kind: "voice",
      body: { source: "TTS", voice_id: "kokoro:bm_george", speaking_rate: 1, style: "NONE" },
    });
  });
});

describe("Narration styles and My voice (Phase 8 step D)", () => {
  it("offers a nature-documentary style with a reading tip, for the free voices too", async () => {
    renderAt("/projects/p-101/voice");
    const settings = await screen.findByTestId("voice-settings");
    fireEvent.change(within(settings).getByLabelText(/Narration style/), {
      target: { value: "NATURE_DOCUMENTARY" },
    });
    expect(within(settings).getByTestId("style-tip")).toHaveTextContent("Calm and warm");
    expect(within(settings).getByLabelText(/^My cloned voice \(after my consent\)/)).toBeDisabled(); // no READY profile (with a hint where to finish it)
    fireEvent.click(within(settings).getByRole("button", { name: "Save the voice choice" }));
    await waitFor(() =>
      expect(content.narrationRequests).toContainEqual({
        kind: "voice",
        body: { source: "TTS", voice_id: "kokoro:af_heart", speaking_rate: 1, style: "NATURE_DOCUMENTARY" },
      }),
    );
  });

  it("creates your own voice profile; samples need the live microphone (no file upload)", async () => {
    renderAt("/projects/p-101/voice");
    const mine = await screen.findByTestId("my-voice");
    expect(mine).toHaveTextContent("only your own voice can be cloned");
    fireEvent.click(await within(mine).findByRole("button", { name: "Create my voice profile" }));
    const profile = await screen.findByTestId("profile-vp-1");
    expect(profile).toHaveTextContent("Recording samples");
    expect(profile).toHaveTextContent("0:00 of 3 minutes recorded (0 samples)");
    expect(profile).toHaveTextContent("Use a browser and PC with a microphone"); // jsdom has no microphone
    expect(within(profile).queryByLabelText(/upload/i)).toBeNull();
    expect(within(profile).getByRole("button", { name: "I have recorded enough" })).toBeDisabled();
  });

  it("a half-finished recording can be deleted to start over", async () => {
    const confirm = vi.spyOn(window, "confirm").mockReturnValue(true);
    content.profiles = [{ ...voiceProfileMock(), samples: 2, sample_seconds: 70 }];
    renderAt("/settings#my-voice");
    const profile = await screen.findByTestId("profile-vp-1");
    fireEvent.click(within(profile).getByRole("button", { name: "Delete and start over" }));
    await waitFor(() =>
      expect(content.narrationRequests).toContainEqual({ kind: "profile-command", body: "delete" }),
    );
    expect(
      await within(screen.getByTestId("my-voice")).findByRole("button", { name: "Create my voice profile" }),
    ).toBeInTheDocument();
    confirm.mockRestore();
  });
});

describe("My voice: from recording to applying (owner report 2026-12-26)", () => {
  it("plays every recording and removes a sample you did not like", async () => {
    content.profiles = [voiceProfileMock()];
    renderAt("/settings#my-voice");
    const list = await screen.findByTestId("my-recordings");
    const audio = list.querySelectorAll("audio");
    expect(audio).toHaveLength(2);
    expect(audio[0]).toHaveAttribute("src", "/api/v1/voice-profiles/vp-1/recordings/rec-1/audio");
    expect(within(list).getByText("Sample 1 (0:50)")).toBeInTheDocument();
    const [, second] = within(list).getAllByRole("button", { name: "Remove this sample" });
    if (second) fireEvent.click(second);
    await waitFor(() =>
      expect(content.narrationRequests).toContainEqual({ kind: "sample-removed", body: "rec-2" }),
    );
  });

  it("says how to install the clone tools and why the consent was not checked", async () => {
    content.profiles = [
      {
        ...voiceProfileMock("CONSENT_PENDING"),
        clone_installed: false,
        problem: "The voice-clone tools are not installed on this PC.",
      },
    ];
    renderAt("/settings#my-voice");
    const box = await screen.findByTestId("clone-not-installed");
    expect(box).toHaveTextContent("tubeforge.ps1 install-voice-clone");
    expect(screen.getByTestId("voice-problem")).toHaveTextContent("could not be checked");
    expect(screen.queryByRole("button", { name: "Record my consent" })).toBeNull();
  });

  it("the consent shows this recording's one-time code in large digits", async () => {
    content.profiles = [voiceProfileMock("CONSENT_PENDING")];
    class FakeRecorder {
      start() {}
      stop() {}
    }
    vi.stubGlobal("MediaRecorder", FakeRecorder);
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: () => Promise.resolve({ getTracks: () => [] }) },
    });
    renderAt("/settings#my-voice");
    fireEvent.click(await screen.findByRole("button", { name: "Record my consent" }));
    const box = await screen.findByTestId("consent-code");
    expect(box).toHaveTextContent("4 7 1 9 2 0 3 8");
    expect(box).toHaveTextContent("You never need to remember it");
    vi.unstubAllGlobals();
    Reflect.deleteProperty(navigator, "mediaDevices");
  });

  it("a consent that was not accepted says why, and can be recorded again", async () => {
    content.profiles = [
      {
        ...voiceProfileMock("REJECTED"),
        consent: {
          result: "REJECTED",
          code_matched: false,
          speaker_similarity: 0.81,
          threshold: 0.75,
          recorded_at: "2026-12-26T10:00:00Z",
          code_shown: "20413506",
          code_heard: "20413560",
        },
      },
    ];
    renderAt("/settings#my-voice");
    const box = await screen.findByTestId("consent-remarks");
    expect(box).toHaveTextContent("Consent not accepted");
    expect(within(box).getByTestId("remark-code")).toHaveTextContent(
      "✗ Code: not matched. Shown 2 0 4 1 3 5 0 6, TubeForge heard 2 0 4 1 3 5 6 0.",
    );
    expect(within(box).getByTestId("remark-voice")).toHaveTextContent("✓ Voice match: 0.81");
    expect(box).toHaveTextContent("digit by digit");
    expect(box).not.toHaveTextContent("same microphone");
    fireEvent.click(screen.getByTestId("consent-retry"));
    await waitFor(() =>
      expect(content.narrationRequests).toContainEqual({
        kind: "profile-command",
        body: "record-consent-again",
      }),
    );
  });

  it("a stuck check can be recorded again", async () => {
    content.profiles = [voiceProfileMock("VERIFYING")];
    renderAt("/settings#my-voice");
    fireEvent.click(await screen.findByTestId("voice-consent-again"));
    await waitFor(() =>
      expect(content.narrationRequests).toContainEqual({
        kind: "profile-command",
        body: "record-consent-again",
      }),
    );
  });

  it("before Ready, Voice for this video says where your voice is and what to do next", async () => {
    content.profiles = [{ ...voiceProfileMock("CONSENT_PENDING"), clone_installed: false }];
    renderAt("/projects/p-101/voice");
    const step = await screen.findByTestId("clone-next-step");
    await waitFor(() => expect(step).toHaveTextContent("Your voice now: Consent needed."));
    expect(step).toHaveTextContent("install the voice-clone tools");
    expect(
      within(screen.getByTestId("video-voice")).getByRole("radio", { name: /My cloned voice/ }),
    ).toBeDisabled();
    expect(within(step).getByRole("button", { name: "Go to My voice" })).toBeInTheDocument();
  });

  it("the apply controls are always shown, locked with the reason until Ready", async () => {
    content.profiles = [voiceProfileMock("VERIFYING")];
    renderAt("/projects/p-101/voice");
    const use = await screen.findByTestId("use-my-voice");
    expect(within(use).getByTestId("use-my-voice-locked")).toHaveTextContent("Checking");
    expect(within(use).getByRole("button", { name: "Hear my cloned voice" })).toBeDisabled();
    expect(within(use).getByRole("button", { name: "Use my voice for the ticked channels" })).toBeDisabled();
  });

  it("when Ready: hear my cloned voice, use it for a channel, or for this video only", async () => {
    content.profiles = [voiceProfileMock("READY")];
    renderAt("/projects/p-101/voice");
    const use = await screen.findByTestId("use-my-voice");
    fireEvent.click(within(use).getByRole("button", { name: "Hear my cloned voice" }));
    await waitFor(() =>
      expect(content.narrationRequests).toContainEqual(expect.objectContaining({ kind: "clone-preview" })),
    );
    const [first] = await within(use).findAllByRole("checkbox");
    if (first) fireEvent.click(first);
    fireEvent.click(within(use).getByRole("button", { name: "Use my voice for the ticked channels" }));
    await waitFor(() =>
      expect(content.narrationRequests).toContainEqual(expect.objectContaining({ kind: "clone-apply" })),
    );

    const video = screen.getByTestId("video-voice");
    fireEvent.click(within(video).getByRole("radio", { name: "My cloned voice (this video only)" }));
    await waitFor(() =>
      expect(content.narrationRequests).toContainEqual({
        kind: "video-voice",
        body: { use: "OWNER_CLONE", voice_profile_id: "vp-1" },
      }),
    );
  });
});

describe("Background music (Phase 8 step D)", () => {
  it("chooses a TubeForge bed for the video and adds an Audio Library track with its credit", async () => {
    renderAt("/projects/p-101/voice");
    const box = await screen.findByTestId("music");
    expect(within(box).getByTestId("music-chosen")).toHaveTextContent("No music chosen");
    fireEvent.click(await within(box).findByRole("button", { name: "Use for this video" }));
    await waitFor(() =>
      expect(within(box).getByTestId("music-chosen")).toHaveTextContent("Calm documentary bed"),
    );
    await within(box).findByRole("option", { name: "Fear / horror" }); // Phase 15S step S1
    fireEvent.change(within(box).getByLabelText("Mood"), { target: { value: "FEAR_HORROR" } });
    fireEvent.change(within(box).getByLabelText("Variation"), { target: { value: "3" } });
    fireEvent.click(within(box).getByRole("button", { name: "Make a TubeForge music bed" }));
    expect(await screen.findByText(/making a music bed/)).toBeInTheDocument();
    expect(content.narrationRequests).toContainEqual({
      kind: "bed",
      body: { mood: "FEAR_HORROR", seconds: 90, variation: 3 },
    });

    fireEvent.change(within(box).getByLabelText("Track title"), { target: { value: "Morning Mist" } });
    fireEvent.change(within(box).getByLabelText(/Attribution text/), {
      target: { value: "Morning Mist by A Composer" },
    });
    const file = within(box).getByLabelText(/Choose the file/);
    expect(file).toBeDisabled(); // confirm first
    fireEvent.click(within(box).getByLabelText(/I downloaded this from the YouTube Audio Library/));
    fireEvent.change(file, {
      target: { files: [new File(["ID3data"], "mist.mp3", { type: "audio/mpeg" })] },
    });
    expect(await screen.findByText("Track added with its licence.")).toBeInTheDocument();
    expect(content.narrationRequests).toContainEqual({
      kind: "music",
      body: expect.objectContaining({
        title: "Morning Mist",
        source: "YOUTUBE_AUDIO_LIBRARY",
        attribution_text: "Morning Mist by A Composer",
      }) as unknown,
    });
  });
});

describe("Nature and ambience sounds (Phase 15S step S2)", () => {
  it("makes a TubeForge sound and adds a real recording only with its licence", async () => {
    renderAt("/projects/p-101/voice");
    const box = await screen.findByTestId("ambience");
    expect(await within(box).findByTestId("sound-sfx-1")).toHaveTextContent("Made by TubeForge");
    await within(box).findByRole("option", { name: "Waterfall" });
    fireEvent.change(within(box).getByLabelText("Sound"), { target: { value: "WATERFALL" } });
    fireEvent.click(within(box).getByRole("button", { name: "Make this sound" }));
    expect(await screen.findByText(/making the sound/)).toBeInTheDocument();
    expect(content.narrationRequests).toContainEqual({
      kind: "ambience",
      body: { sound: "WATERFALL", seconds: 60 },
    });

    fireEvent.change(within(box).getByLabelText("Sound title"), { target: { value: "Waterfall walk" } });
    const file = within(box).getByLabelText(/Choose the file/);
    expect(file).toBeDisabled(); // confirm the licence first
    fireEvent.click(within(box).getByLabelText(/I downloaded this from the YouTube Audio Library/));
    fireEvent.change(file, {
      target: { files: [new File(["ID3data"], "falls.mp3", { type: "audio/mpeg" })] },
    });
    expect(await screen.findByText("Sound added with its licence.")).toBeInTheDocument();
    expect(await within(box).findByText("Waterfall walk")).toBeInTheDocument();
    expect(content.narrationRequests).toContainEqual({
      kind: "ambience-import",
      body: expect.objectContaining({
        title: "Waterfall walk",
        source: "YOUTUBE_AUDIO_LIBRARY",
        sound: "WATERFALL",
        confirm: "true",
      }) as unknown,
    });
  });
});

describe("Sound studio and the channel's sound style (Phase 15S steps S4–S5)", () => {
  it("adds a sound for the whole video and one for a scene, sets volumes and saves to the cut", async () => {
    renderAt("/projects/p-101/voice");
    const box = await screen.findByTestId("sound-studio");
    expect(await within(box).findByText("No ambience sounds for this video yet.")).toBeInTheDocument();
    await within(box).findByRole("option", { name: "Rain" });
    fireEvent.change(within(box).getByLabelText(/Sound \(from the ambience library/), {
      target: { value: "sfx-1" },
    });
    fireEvent.click(within(box).getByRole("button", { name: "Add this sound" }));
    expect(within(box).getByTestId("layer-0")).toHaveTextContent("Whole video");

    // The scene's words suggest rain: one click adds it for that scene only.
    fireEvent.click(within(within(box).getByTestId("suggest-2")).getByRole("button", { name: "Rain" }));
    expect(within(box).getByTestId("layer-1")).toHaveTextContent("Scenes 2");
    fireEvent.change(within(within(box).getByTestId("layer-1")).getByLabelText("Volume of Rain"), {
      target: { value: "-12" },
    });
    fireEvent.click(within(box).getByRole("button", { name: "Save the sounds" }));
    expect(await screen.findByText(/put on the cut \(version 4\)/)).toBeInTheDocument();
    expect(content.narrationRequests).toContainEqual({
      kind: "layers",
      body: {
        layers: [
          { asset_id: "sfx-1", volume_db: -9, scene_ids: null },
          { asset_id: "sfx-1", volume_db: -12, scene_ids: ["sc-2"] },
        ],
      },
    });
  });

  it("uses TubeForge's suggested sound style for the channel, then turns it off", async () => {
    renderAt("/projects/p-101/voice");
    const box = await screen.findByTestId("sound-style");
    expect(await within(box).findByText("Not set: no automatic sounds")).toBeInTheDocument();
    expect(within(box).getByText(/TubeForge suggests: Calm documentary/)).toBeInTheDocument();
    await within(box).findByRole("option", { name: "Fear / horror" });
    fireEvent.change(within(box).getByLabelText("Music mood"), { target: { value: "FEAR_HORROR" } });
    fireEvent.click(within(box).getByLabelText("Rain"));
    fireEvent.click(within(box).getByRole("button", { name: "Save the sound style" }));
    expect(await screen.findByText(/Sound style saved/)).toBeInTheDocument();
    expect(content.narrationRequests).toContainEqual({
      kind: "style",
      body: { style: { mood: "FEAR_HORROR", ambience: ["FOREST", "RAIN"], scene_sounds: true } },
    });
    fireEvent.click(await within(box).findByRole("button", { name: "Turn off automatic sounds" }));
    expect(await screen.findByText(/Automatic sounds are off/)).toBeInTheDocument();
  });
});

describe("Video Studio (real API, Phase 9 step D)", () => {
  it("shows the cut, edits a scene, sends an instruction and approves the cut", async () => {
    content.project = {
      ...content.project,
      state: "ROUGH_CUT_REVIEW",
      allowed_commands: ["approve-cut", "request-cut-changes", "pause", "cancel"],
    };
    renderAt("/projects/p-101/studio");
    const scene = await screen.findByTestId("studio-scene-2");
    expect(scene).toHaveTextContent("Scientists filmed it in the lab.");
    fireEvent.change(within(scene).getByLabelText("Transition in"), { target: { value: "dissolve" } });
    fireEvent.change(within(scene).getByLabelText("Picture motion"), { target: { value: "pan_left" } });
    fireEvent.click(within(scene).getByRole("button", { name: "Save this scene" }));
    expect(await screen.findByText(/Saved as a new cut/)).toBeInTheDocument();
    const edit = content.timelineEdits[0]?.body as { base_version: number; ops: { op: string }[] };
    expect(edit.base_version).toBe(2);
    expect(edit.ops.map((o) => o.op)).toEqual(["set_transition", "set_motion"]);

    fireEvent.change(screen.getByLabelText("Tell the editor what to change"), {
      target: { value: "Make scene 3 shorter." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText(/The editor is working on it/)).toBeInTheDocument();

    // The preview of the cut plays in the page.
    const proxy = screen.getByTestId("render-r-proxy");
    expect(proxy.querySelector("video")).toHaveAttribute("src", "/api/v1/assets/asset-r-proxy/download");

    fireEvent.click(screen.getByRole("button", { name: "Approve the cut" }));
    expect(await screen.findByText(/Cut approved/)).toBeInTheDocument();
    await waitFor(() => expect(content.project.state).toBe("RENDERING"));
  });

  it("Do this video first puts the video at the front of the line, and back (owner request 2027-01-02)", async () => {
    content.project = { ...content.project, state: "ASSEMBLY", first: false };
    renderAt("/projects/p-101/studio");
    fireEvent.click(await screen.findByRole("button", { name: "Do this video first" }));
    expect(await screen.findByText(/This video goes first: 3 of its waiting jobs/)).toBeInTheDocument();
    expect(await screen.findByTestId("goes-first")).toHaveTextContent("Goes first");
    fireEvent.click(await screen.findByRole("button", { name: "Back to the normal order" }));
    expect(await screen.findByText("Back to the normal order.")).toBeInTheDocument();
    await waitFor(() => expect(content.project.first).toBe(false));
  });

  it("after a failed final: shows the findings, accepts warnings with a reason, or goes back to the cut", async () => {
    content.project = {
      ...content.project,
      state: "FAILED",
      resume_to_state: "RENDERING",
      allowed_commands: ["retry", "choose-fix-path", "cancel"],
    };
    content.timeline = { ...content.timeline, project_state: "FAILED", editable: false };
    renderAt("/projects/p-101/studio");
    const quality = await screen.findByTestId("quality-r-final");
    expect(within(quality).getByTestId("finding-SILENCE_GAP")).toHaveTextContent("02:10.0–02:14.2");
    expect(quality).toHaveTextContent("Score 70/100");
    const accept = within(quality).getByRole("button", { name: "Accept and continue" });
    expect(accept).toBeDisabled();
    fireEvent.change(within(quality).getByRole("textbox"), { target: { value: "too short" } });
    expect(accept).toBeDisabled();
    fireEvent.change(within(quality).getByRole("textbox"), {
      target: { value: "The pause at 2:10 is on purpose, for the reveal." },
    });
    fireEvent.click(accept);
    expect(await screen.findByText(/Accepted. The video moves on/)).toBeInTheDocument();
    expect(content.overrides).toEqual(["The pause at 2:10 is on purpose, for the reveal."]);
    expect(content.project.state).toBe("PACKAGING");
  });

  it("shows pictures per scene, asks for more pictures and turns captions off (gap G7)", async () => {
    content.project = {
      ...content.project,
      state: "ROUGH_CUT_REVIEW",
      allowed_commands: ["approve-cut", "request-cut-changes", "pause", "cancel"],
    };
    renderAt("/projects/p-101/studio");
    expect(await screen.findByTestId("scene-3-shots")).toHaveTextContent("2 pictures");
    fireEvent.click(screen.getByRole("button", { name: "More pictures for long scenes" }));
    expect(await screen.findByText(/Finding more pictures/)).toBeInTheDocument();
    expect(content.timelineEdits[0]).toEqual({ kind: "shots", body: { base_version: 2 } });
    const toggle = screen.getByLabelText("Show captions on the video");
    expect(toggle).toBeChecked();
    fireEvent.click(toggle);
    await waitFor(() => expect(content.timelineEdits).toHaveLength(2));
    const edit = content.timelineEdits[1]?.body as { ops: unknown[] };
    expect(edit.ops).toEqual([{ op: "set_captions", burn_in: false }]);
    await waitFor(() => expect(screen.getByLabelText("Show captions on the video")).not.toBeChecked());
  });

  it("goes back to the cut from packaging", async () => {
    content.project = { ...content.project, state: "PACKAGING", allowed_commands: ["reopen-cut", "cancel"] };
    content.timeline = { ...content.timeline, project_state: "PACKAGING", editable: false };
    renderAt("/projects/p-101/studio");
    fireEvent.click(await screen.findByRole("button", { name: "Back to the cut" }));
    expect(await screen.findByText(/the final video is made again/)).toBeInTheDocument();
    expect(content.commandRequests.at(-1)?.cmd).toBe("reopen-cut");
  });

  it("goes back to the cut from a failed final", async () => {
    content.project = {
      ...content.project,
      state: "FAILED",
      resume_to_state: "RENDERING",
      allowed_commands: ["retry", "choose-fix-path", "cancel"],
    };
    renderAt("/projects/p-101/studio");
    fireEvent.click(await screen.findByRole("button", { name: "Back to the cut" }));
    expect(await screen.findByText(/Back to the cut. Edit it/)).toBeInTheDocument();
    await waitFor(() => expect(content.project.state).toBe("ROUGH_CUT_REVIEW"));
  });
});

describe("External editors (real API, Phase 9 step E, ADR-0021)", () => {
  it("is off until turned on in Settings", async () => {
    renderAt("/settings#external-editors");
    const row = await screen.findByTestId("editor-kdenlive");
    const toggle = within(row).getByLabelText("Kdenlive");
    expect(toggle).not.toBeChecked();
    fireEvent.click(toggle);
    expect(await screen.findByText("Kdenlive saved.")).toBeInTheDocument();
    expect(content.editors.find((e) => e.code === "kdenlive")?.enabled).toBe(true);
    fireEvent.change(within(row).getByLabelText(/full path to the .exe/), {
      target: { value: "C:\\Program Files\\kdenlive\\bin\\kdenlive.exe" },
    });
    fireEvent.click(within(row).getByRole("button", { name: "Save" }));
    await waitFor(() =>
      expect(content.editors.find((e) => e.code === "kdenlive")?.exe_path).toContain("kdenlive.exe"),
    );
  });

  it("hands the cut over, takes the edit back with a declaration, and asks proof for library music", async () => {
    content.project = { ...content.project, state: "ROUGH_CUT_REVIEW" };
    renderAt("/projects/p-101/studio");
    const panel = await screen.findByTestId("external-edit");
    expect(panel).toHaveTextContent("No editing app is turned on yet.");
    content.editors = content.editors.map((e) => (e.code === "capcut" ? { ...e, enabled: true } : e));
    renderAt("/projects/p-101/studio");
    const picker = (await screen.findAllByLabelText("Edit with")).at(-1);
    expect(picker).toHaveValue("capcut");
    fireEvent.click(screen.getAllByRole("button", { name: "Hand it over" }).at(-1) as HTMLElement);
    expect(await screen.findByText(/put in a folder for you/)).toBeInTheDocument();
    expect(content.project.state).toBe("EXTERNAL_EDITING");

    const card = (await screen.findAllByTestId("external-session")).at(-1) as HTMLElement;
    expect(card).toHaveTextContent("handoff");
    expect(within(card).getByTestId("external-waiting")).toBeInTheDocument();
    const video = new File([new Uint8Array(16)], "capcut export.mp4", { type: "video/mp4" });
    fireEvent.change(within(card).getByLabelText("Upload the exported video"), {
      target: { files: [video] },
    });
    expect(await screen.findByText("capcut export.mp4 is in the return folder.")).toBeInTheDocument();

    const form = await within(card).findByTestId("external-return");
    expect(within(form).getByTestId("external-flagged")).toHaveTextContent("CapCut library music");
    fireEvent.click(within(form).getByRole("button", { name: "Add an item" }));
    fireEvent.change(within(form).getByLabelText("Name"), { target: { value: "Happy beat" } });
    fireEvent.click(within(form).getByRole("button", { name: "Bring it back and check it" }));
    expect(await within(form).findByText("Please confirm the declaration.")).toBeInTheDocument();
    fireEvent.click(within(form).getByLabelText(/I confirm this declaration/));
    fireEvent.click(within(form).getByRole("button", { name: "Bring it back and check it" }));
    expect(await screen.findByText(/need licence proof: Happy beat/)).toBeInTheDocument();

    const proof = new File([new Uint8Array(8)], "licence.pdf", { type: "application/pdf" });
    fireEvent.change(within(form).getByLabelText(/Licence proof/), { target: { files: [proof] } });
    expect(await screen.findByText("The licence proof is saved.")).toBeInTheDocument();
    fireEvent.click(within(form).getByRole("button", { name: "Bring it back and check it" }));
    expect(await screen.findByText(/The edit is back/)).toBeInTheDocument();
    expect(content.returned[0]).toMatchObject({
      file_name: "capcut export.mp4",
      declaration: {
        app: "CapCut",
        plan: "FREE",
        ai_content: "NONE",
        confirm: true,
        assets: [{ kind: "MUSIC", name: "Happy beat", licence: "" }],
      },
    });
    expect(content.project.state).toBe("RENDERING");
    expect(await screen.findByText("Edited in CapCut")).toBeInTheDocument();
  });

  it("stops the edit and goes back to the cut", async () => {
    content.editors = content.editors.map((e) => (e.code === "inshot" ? { ...e, enabled: true } : e));
    renderAt("/projects/p-101/studio");
    fireEvent.click(await screen.findByRole("button", { name: "Hand it over" }));
    const card = await screen.findByTestId("external-session");
    expect(card).toHaveTextContent("Copy the files to your phone");
    fireEvent.click(within(card).getByRole("button", { name: "Stop and go back" }));
    expect(await screen.findByText(/You are back where you started/)).toBeInTheDocument();
    await waitFor(() => expect(content.project.state).toBe("ROUGH_CUT_REVIEW"));
  });
});

describe("Render Manager (real API, Phase 9 step D)", () => {
  it("lists renders with their project, starts a waiting one now and filters to active", async () => {
    renderAt("/renders");
    const waiting = await screen.findByTestId("render-r-next");
    expect(within(waiting).getByRole("link", { name: "Why octopuses dream" })).toHaveAttribute(
      "href",
      "/projects/p-101/studio",
    );
    fireEvent.click(within(waiting).getByRole("button", { name: "Start now" }));
    expect(await screen.findByText("Rendering starts now.")).toBeInTheDocument();
    await waitFor(() => expect(content.renders.find((r) => r.id === "r-next")?.start_now).toBe(true));
    fireEvent.click(screen.getByLabelText("Only renders that are running or waiting"));
    expect(await screen.findByTestId("render-r-next")).toBeInTheDocument();
    expect(screen.queryByTestId("render-r-proxy")).not.toBeInTheDocument();
  });

  it("deletes an old render after asking, and never offers it for the final video", async () => {
    renderAt("/renders");
    const old = await screen.findByTestId("render-r-proxy");
    const finalCard = screen.getByTestId("render-r-final");
    expect(within(finalCard).queryByRole("button", { name: "Delete" })).not.toBeInTheDocument();
    fireEvent.click(within(old).getByRole("button", { name: "Delete" }));
    const dialog = await screen.findByTestId("confirm-delete-r-proxy");
    expect(within(dialog).getByText(/removed from the disk/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "Delete" }));
    expect(await screen.findByText("Render deleted: 42 MB freed.")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByTestId("render-r-proxy")).not.toBeInTheDocument());
    expect(content.renders.some((r) => r.id === "r-proxy")).toBe(false);
  });
});

describe("Thumbnail Creator (Phase 10 step A)", () => {
  it("shows the variants with their checks, compares them small, and chooses one", async () => {
    renderAt("/projects/p-101/thumbnails");
    const list = await screen.findByTestId("state-success");
    expect(within(list).getAllByRole("img")).toHaveLength(3);
    const warned = screen.getByTestId("thumb-th-3");
    expect(warned).toHaveTextContent("Phone size");
    expect(warned).toHaveTextContent("8.2 px");
    expect(screen.getByTestId("thumb-compare")).toHaveTextContent("Dark page");
    fireEvent.click(
      within(screen.getByTestId("thumb-th-2")).getByRole("button", { name: "Choose this thumbnail" }),
    );
    await waitFor(() => expect(screen.getByTestId("thumb-th-2").closest("li")).toHaveTextContent("✓Chosen"));
    expect(content.thumbnails.selected_id).toBe("th-2");
    // The next step is spelled out once a thumbnail is chosen (owner report 2027-01-01).
    const next = await screen.findByTestId("thumb-next-step");
    expect(next).toHaveTextContent("press Send to the final checks");
    expect(within(next).getByRole("link", { name: "Open YouTube SEO Studio" })).toHaveAttribute(
      "href",
      "/projects/p-101/seo",
    );
  });

  it("makes a new batch with a wish, and a new variant with my text", async () => {
    renderAt("/projects/p-101/thumbnails");
    await screen.findByTestId("state-success");
    fireEvent.change(screen.getByLabelText("A wish for this batch (optional)"), {
      target: { value: "show the octopus" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Make 3 more" }));
    await waitFor(() =>
      expect(content.thumbRequests).toContainEqual({
        kind: "generate",
        body: { instruction: "show the octopus" },
      }),
    );
    const card = screen.getByTestId("thumb-th-1");
    fireEvent.click(within(card).getByRole("button", { name: "Change the text" }));
    const form = within(card).getByTestId("edit-th-1");
    fireEvent.change(within(form).getByLabelText(/Text on the thumbnail/), {
      target: { value: "Dream colours" },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Make this variant" }));
    await waitFor(() =>
      expect(content.thumbRequests).toContainEqual({
        kind: "edit",
        body: { id: "th-1", overlay_text: "Dream colours", layout: "LEFT_TEXT" },
      }),
    );
  });

  it("uploads my own thumbnail only after I confirm I own it", async () => {
    renderAt("/projects/p-101/thumbnails");
    const box = await screen.findByTestId("thumb-upload");
    const upload = within(box).getByRole("button", { name: "Upload my thumbnail" });
    const file = new File([new Uint8Array([0xff, 0xd8, 0xff])], "mine.jpg", { type: "image/jpeg" });
    fireEvent.change(within(box).getByLabelText(/Your own picture/), { target: { files: [file] } });
    expect(upload).toBeDisabled();
    fireEvent.click(within(box).getByRole("checkbox"));
    fireEvent.click(upload);
    await waitFor(() => expect(content.thumbRequests.some((r) => r.kind === "upload")).toBe(true));
  });

  it("explains why thumbnails cannot be made before the final video", async () => {
    content.thumbnails = {
      ...content.thumbnails,
      project_state: "SCRIPTING",
      can_generate: false,
      why_not: "Thumbnails are made once the final video has passed its quality check (packaging).",
      thumbnails: [],
    };
    renderAt("/projects/p-101/thumbnails");
    expect(await screen.findByText(/passed its quality check/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Make 3 thumbnails" })).not.toBeInTheDocument();
  });
});

describe("YouTube SEO Studio (Phase 10 step B)", () => {
  it("shows the package with counters, what was left out and the AI-label assessment", async () => {
    renderAt("/projects/p-101/seo");
    await screen.findByTestId("state-success");
    expect(screen.getByLabelText("Title 1")).toHaveValue("Why octopuses dream in colour");
    expect(screen.getByTestId("seo-dropped")).toHaveTextContent("you won't believe");
    expect(screen.getByTestId("seo-hints")).toHaveTextContent("Science & Technology");
    const label = screen.getByTestId("seo-disclosure");
    expect(label).toHaveTextContent("No label needed");
    expect(label).toHaveTextContent("Narration by a text-to-speech voice");
    expect(screen.getByLabelText("Chapter 2 time")).toHaveValue("1:10");
    expect(screen.getByText(/\/ 5000 bytes/)).toBeInTheDocument();
  });

  it("saves my edit as a new version with the chosen title and chapter times in seconds", async () => {
    renderAt("/projects/p-101/seo");
    await screen.findByTestId("state-success");
    fireEvent.click(screen.getByLabelText("Use title 2"));
    fireEvent.change(screen.getByLabelText("Chapter 3 title"), { target: { value: "Dreaming?" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as a new version" }));
    await waitFor(() => expect(content.seo.package?.version).toBe(2));
    const saved = content.seoRequests.find((r) => r.kind === "save")?.body as Record<string, unknown>;
    expect(saved).toMatchObject({
      base_version: 1,
      selected_title: "What octopus sleep tells us",
      tags: ["octopus", "animal sleep", "marine biology", "dreams", "science explained"],
      hashtags: ["#octopus", "#science"],
      chapters: [
        { start_s: 0, title: "A colourful night" },
        { start_s: 70, title: "What the lab saw" },
        { start_s: 200, title: "Dreaming?" },
      ],
    });
  });

  it("marks the fields that break a rule", async () => {
    renderAt("/projects/p-101/seo");
    await screen.findByTestId("state-success");
    fireEvent.change(screen.getByLabelText("Chapter 1 time"), { target: { value: "0:05" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as a new version" }));
    expect(await screen.findByTestId("issues-chapters")).toHaveTextContent("must start at 0:00");
    fireEvent.change(screen.getByLabelText("Chapter 1 time"), { target: { value: "soon" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as a new version" }));
    expect(await screen.findByText(/minutes:seconds/)).toBeInTheDocument();
    expect(content.seo.package?.version).toBe(1);
  });

  it("writes a new version with a wish", async () => {
    renderAt("/projects/p-101/seo");
    await screen.findByTestId("state-success");
    fireEvent.change(screen.getByLabelText("A wish for this version (optional)"), {
      target: { value: "shorter titles" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Write a new version" }));
    await waitFor(() =>
      expect(content.seoRequests).toContainEqual({
        kind: "generate",
        body: { instruction: "shorter titles" },
      }),
    );
  });
});

describe("Packaging decisions and checklist (Phase 10 step D)", () => {
  it("has no made-for-kids default and sends the package once both decisions have a reason", async () => {
    content.seo = {
      ...content.seo,
      package: content.seo.package && {
        ...content.seo.package,
        selected_title: "What octopus sleep tells us",
      },
    };
    renderAt("/projects/p-101/seo");
    await screen.findByTestId("packaging-checklist");
    const yes = screen.getByLabelText("Yes, it is made for kids");
    const no = screen.getByLabelText("No, it is not made for kids");
    expect(yes).not.toBeChecked();
    expect(no).not.toBeChecked();
    expect(screen.getByRole("button", { name: "Send to the final checks" })).toBeDisabled();
    expect(screen.getByTestId("check-made_for_kids")).toHaveTextContent("Open");

    fireEvent.click(no);
    fireEvent.click(screen.getByRole("button", { name: "Save my decision" }));
    await waitFor(() => expect(content.seo.package?.made_for_kids).toBe(false));

    fireEvent.click(screen.getByLabelText("No label"));
    const confirm = screen.getByRole("button", { name: "Confirm" });
    fireEvent.change(screen.getByLabelText("Why? (required)"), { target: { value: "tts" } });
    expect(confirm).toBeDisabled();
    fireEvent.change(screen.getByLabelText("Why? (required)"), {
      target: { value: "TTS voice and drawn graphics only." },
    });
    fireEvent.click(confirm);
    await waitFor(() => expect(content.seo.disclosure?.owner_confirmed_value).toBe(false));
    expect(content.packagingRequests).toContainEqual({
      kind: "ai",
      body: { value: false, reason: "TTS voice and drawn graphics only." },
    });

    const send = screen.getByRole("button", { name: "Send to the final checks" });
    await waitFor(() => expect(send).toBeEnabled());
    fireEvent.click(send);
    await waitFor(() => expect(content.seo.project_state).toBe("QC_AUDIT"));
    expect(await screen.findByTestId("packaging-note")).toHaveTextContent("final checks");
    fireEvent.click(await screen.findByRole("button", { name: "Open it again" }));
    await waitFor(() => expect(content.seo.project_state).toBe("PACKAGING"));
  });

  it("shows what the final checks found and sends a blocked package back to fix it", async () => {
    content.seo = { ...content.seo, project_state: "BLOCKED" };
    renderAt("/projects/p-101/seo");
    const audits = await screen.findByTestId("packaging-audits");
    expect(within(audits).getByTestId("audit-COPYRIGHT")).toHaveTextContent("Failed");
    expect(within(audits).getByTestId("audit-COPYRIGHT")).toHaveTextContent(
      "cannot be accepted with a reason",
    );
    expect(within(audits).getByTestId("audit-THUMBNAIL")).toHaveTextContent("Passed with advice");
    expect(within(audits).getByTestId("audit-QUALITY")).toHaveTextContent("score 100");
    expect(within(audits).getByTestId("audit-CONTENT")).toHaveTextContent("Originality is 58");
    expect(
      within(within(audits).getByTestId("audit-CONTENT")).getByRole("link", { name: "Accept with a reason" }),
    ).toHaveAttribute("href", "/policy?report=ar-content");
    expect(within(within(audits).getByTestId("audit-COPYRIGHT")).queryByRole("link")).toBeNull();
    expect(within(audits).getByTestId("packaging-originality")).toHaveTextContent(
      "Originality 58 (this channel needs 70)",
    );
    fireEvent.click(screen.getByRole("button", { name: "Back to packaging to fix it" }));
    await waitFor(() => expect(content.seo.project_state).toBe("PACKAGING"));
  });

  it("shows a package that passed every final check and can still be changed", async () => {
    content.seo = { ...content.seo, project_state: "READY_FOR_APPROVAL" };
    renderAt("/projects/p-101/seo");
    const audits = await screen.findByTestId("packaging-audits");
    expect(within(audits).getAllByText("Passed")).toHaveLength(5);
    expect(within(audits).getByTestId("audit-POLICY")).toHaveTextContent("YouTube policy");
    expect(screen.getByTestId("packaging-originality")).toHaveTextContent("Originality 76");
    expect(screen.getByTestId("packaging-note")).toHaveTextContent("Every final check passed");
    fireEvent.click(screen.getByRole("button", { name: "Open it again" }));
    await waitFor(() => expect(content.seo.project_state).toBe("PACKAGING"));
  });

  it("suggests the AI-label choice and a reason, and saves only when I confirm", async () => {
    renderAt("/projects/p-101/seo");
    const box = await screen.findByTestId("disclosure-suggestion");
    expect(box).toHaveTextContent("TubeForge suggests: No label.");
    expect(box).toHaveTextContent(
      "Nothing realistic that a viewer could take as a real person, place or event: Narration by a text-to-speech voice; Motion graphics, charts and on-screen text drawn by TubeForge.",
    );
    expect(screen.getByRole("button", { name: "Confirm" })).toBeDisabled();
    fireEvent.click(within(box).getByRole("button", { name: "Use this suggestion" }));
    expect(screen.getByLabelText("No label")).toBeChecked();
    expect(content.seo.disclosure?.owner_confirmed_value).toBeNull(); // nothing saved yet
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    await waitFor(() => expect(content.seo.disclosure?.owner_confirmed_value).toBe(false));
    expect(content.seo.disclosure?.owner_reason).toMatch(/^Nothing realistic/);
  });

  it("asks for a longer reason to skip the label TubeForge recommends", async () => {
    const d = content.seo.disclosure;
    if (d) content.seo = { ...content.seo, disclosure: { ...d, recommended_value: true } };
    renderAt("/projects/p-101/seo");
    await screen.findByTestId("disclosure-confirm");
    fireEvent.click(screen.getByLabelText("No label"));
    expect(screen.getByTestId("disclosure-against")).toHaveTextContent("at least 20 characters");
    fireEvent.change(screen.getByLabelText("Why? (required)"), { target: { value: "It is a cartoon." } });
    expect(screen.getByRole("button", { name: "Confirm" })).toBeDisabled();
    expect(reasonNeeded(true, false)).toBe(20);
    expect(reasonNeeded(true, true)).toBe(10);
    expect(reasonNeeded(false, false)).toBe(10);
  });
});

describe("Copyright & Policy Center (real API, Phase 11 step C)", () => {
  it("lists every final check, shows a blocked one and accepts it with a reason", async () => {
    const router = renderAt("/policy");
    const summary = await screen.findByTestId("policy-summary");
    expect(summary).toHaveTextContent("1Videos blocked now");
    expect(screen.getByTestId("audit-row-COPYRIGHT")).toHaveTextContent("Failed");
    fireEvent.click(screen.getByTestId("section-tab-sources"));
    expect((await screen.findAllByRole("link", { name: /monetisation policies/ }))[0]).toHaveAttribute(
      "href",
      "https://support.google.com/youtube/answer/1311392",
    );

    // A must-fix check explains why it cannot be accepted.
    fireEvent.click(screen.getByTestId("section-tab-reports"));
    fireEvent.click(
      within(await screen.findByTestId("audit-row-COPYRIGHT")).getByRole("button", { name: "Details" }),
    );
    await waitFor(() => expect(router.state.location.search).toBe("?report=ar-copyright"));
    const copyright = await screen.findByTestId("report-detail");
    expect(copyright).toHaveTextContent("music bed “Night swim”");
    expect(copyright).toHaveTextContent("Fix it in: A12_MUSIC_SELECTOR");
    expect(copyright).toHaveTextContent("cannot be accepted with a reason: LICENCE_NONCOMMERCIAL");
    expect(screen.queryByTestId("override-form")).toBeNull();

    // Low originality can be accepted, with at least 20 characters.
    fireEvent.click(within(screen.getByTestId("audit-row-CONTENT")).getByRole("button", { name: "Details" }));
    const form = await screen.findByTestId("override-form");
    const accept = within(form).getByRole("button", { name: "Accept with this reason" });
    fireEvent.change(within(form).getByLabelText("Your reason"), { target: { value: "Too short." } });
    expect(accept).toBeDisabled();
    fireEvent.change(within(form).getByLabelText("Your reason"), {
      target: { value: "  This is a commentary series; the stock is licensed and edited by me.  " },
    });
    fireEvent.click(accept);
    expect(await screen.findByTestId("accepted-note")).toHaveTextContent("Accepted by Owner");
    expect(content.packagingRequests.at(-1)).toEqual({
      kind: "override",
      body: {
        id: "ar-content",
        reason: "This is a commentary series; the stock is licensed and edited by me.",
      },
    });
    expect(content.policyAudits.find((a) => a.id === "ar-content")?.overridden).toBe(true);
  });

  it("filters the list and closes the details", async () => {
    const router = renderAt("/policy?report=ar-content");
    await screen.findByTestId("report-detail");
    fireEvent.change(screen.getByLabelText("Result"), { target: { value: "WARNING" } });
    await waitFor(() => expect(screen.queryByTestId("audit-row-COPYRIGHT")).toBeNull());
    expect(await screen.findByTestId("audit-row-THUMBNAIL")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Check"), { target: { value: "QUALITY" } });
    expect(await screen.findByText("No checks match these filters.")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    await waitFor(() => expect(router.state.location.search).toBe(""));
  });
});

describe("SEO helpers", () => {
  it("counts like YouTube", () => {
    expect(bytesOf("ب".repeat(3))).toBe(6);
    expect(tagChars(["Foo Baz"])).toBe(9);
    expect(tagChars(["sleep", "Foo Baz"])).toBe(15);
    expect(stamp(3725)).toBe("1:02:05");
    expect(parseStamp("1:05")).toBe(65);
    expect(parseStamp("1:02:05")).toBe(3725);
    expect(parseStamp("soon")).toBeNull();
  });
});

describe("Caption & Subtitle Manager (Phase 10 step C)", () => {
  it("shows the captions with the sync check and highlights the late one", async () => {
    renderAt("/projects/p-101/captions");
    await screen.findByTestId("state-success");
    expect(screen.getByText("Captions — English")).toBeInTheDocument();
    expect(screen.getByText("Some captions are off the voice")).toBeInTheDocument();
    expect(screen.getByTestId("sync-failed")).toHaveTextContent("420 ms after the voice in scene 3");
    expect(screen.getByLabelText("Caption 1 start")).toHaveValue("0:00.400");
    expect(screen.getByTestId("cue-4").className).toContain("border-danger");
    expect(within(screen.getByTestId("cue-1")).getByText(/Too many words/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Download SRT" })).toHaveAttribute(
      "href",
      "/api/v1/captions/cap-en/file?format=srt",
    );
  });

  it("saves my timing fix as a new version in seconds", async () => {
    renderAt("/projects/p-101/captions");
    await screen.findByTestId("state-success");
    fireEvent.change(screen.getByLabelText("Caption 4 start"), { target: { value: "0:10.900" } });
    fireEvent.change(screen.getByLabelText("Caption 4 text"), { target: { value: "Here is what we saw." } });
    fireEvent.click(screen.getByRole("button", { name: "Save as a new version" }));
    await waitFor(() => expect(content.captions.tracks[0]?.version).toBe(2));
    const saved = content.captionRequests.find((r) => r.kind === "save")?.body as {
      base_version: number;
      cues: { start_s: number; end_s: number; text: string }[];
    };
    expect(saved.base_version).toBe(1);
    expect(saved.cues[3]).toEqual({ start_s: 10.9, end_s: 14.8, text: "Here is what we saw." });
    expect(await screen.findByText("In time with the voice (within 80 ms)")).toBeInTheDocument();
    expect(screen.getByText("Read by you")).toBeInTheDocument();
  });

  it("marks the caption that breaks a rule and refuses a bad time", async () => {
    renderAt("/projects/p-101/captions");
    await screen.findByTestId("state-success");
    fireEvent.change(screen.getByLabelText("Caption 2 start"), { target: { value: "0:02.000" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as a new version" }));
    expect(
      await within(screen.getByTestId("cue-2")).findByText(/starts before the one above/),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Caption 2 start"), { target: { value: "soon" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as a new version" }));
    expect(await within(screen.getByTestId("cue-2")).findByText(/m:ss.mmm/)).toBeInTheDocument();
    expect(content.captions.tracks[0]?.version).toBe(1);
  });

  it("marks them as read and makes them again", async () => {
    renderAt("/projects/p-101/captions");
    await screen.findByTestId("state-success");
    fireEvent.click(screen.getByTestId("mark-reviewed"));
    await waitFor(() => expect(content.captions.tracks[0]?.owner_reviewed).toBe(true));
    expect(content.captionRequests).toContainEqual({ kind: "review", body: { base_version: 1 } });
    fireEvent.click(screen.getByRole("button", { name: "Make the captions again" }));
    await waitFor(() =>
      expect(content.captionRequests).toContainEqual({ kind: "generate", body: { languages: [] } }),
    );
  });
});

describe("Caption helpers", () => {
  it("reads and writes caption times", () => {
    expect(cueStamp(3.1)).toBe("0:03.100");
    expect(cueStamp(3725.5)).toBe("1:02:05.500");
    expect(parseCueStamp("0:03.1")).toBe(3.1);
    expect(parseCueStamp("1:02:05,500")).toBe(3725.5);
    expect(parseCueStamp("3.25")).toBe(3.25);
    expect(parseCueStamp("soon")).toBeNull();
    expect(parseCueStamp("1::2")).toBeNull();
  });
});

describe("Owner Approval Center (real API, Phase 11 step F)", () => {
  it("shows the package and approves it only with every choice made", async () => {
    renderAt("/approvals");
    const review = await screen.findByTestId("approval-review");
    expect(review).toHaveTextContent("How deep is the ocean, really? I measured it");
    expect(within(screen.getByTestId("approval-audits")).getAllByText(/Passed/)).toHaveLength(5);
    const approve = screen.getByTestId("approve");
    expect(approve).toBeDisabled(); // made for kids has no default
    const kids = screen.getByRole("group", { name: "Made for kids?" });
    fireEvent.click(within(kids).getByLabelText("No"));
    expect(approve).toBeEnabled();
    // Phase 12: the channel's playlists can be chosen; "No playlist" is the default.
    fireEvent.change(await screen.findByLabelText("Add to a playlist (optional)"), {
      target: { value: "PLsleep" },
    });
    fireEvent.click(approve);
    await waitFor(() => expect(content.approvals[0]?.approval.state).toBe("APPROVED"));
    expect(content.approvals[0]?.choices?.privacy_status).toBe("private");
    expect(content.approvals[0]?.choices?.playlist_id).toBe("PLsleep");
    expect(await screen.findByText(/All caught up/)).toBeInTheDocument();
  });

  it("needs a comment to request changes", async () => {
    renderAt("/approvals");
    fireEvent.click(await screen.findByTestId("request-changes"));
    expect(await screen.findByText("Write what to change or why first.")).toBeInTheDocument();
    expect(content.approvals[0]?.approval.state).toBe("PENDING");
    fireEvent.change(screen.getByLabelText(/Comment/), { target: { value: "Shorter title, please." } });
    fireEvent.click(screen.getByTestId("request-changes"));
    await waitFor(() => expect(content.approvals[0]?.approval.state).toBe("CHANGES_REQUESTED"));
  });
});

describe("Upload Manager and Publishing Scheduler (real API, Phase 12)", () => {
  it("shows the upload, its steps, the permission hint and retries the steps", async () => {
    renderAt("/uploads");
    const card = await screen.findByTestId("upload-u-2");
    expect(card).toHaveTextContent("Why octopuses dream");
    expect(within(card).getByTestId("step-thumbnail")).toHaveTextContent("Thumbnail: done");
    expect(within(card).getByTestId("step-captions")).toHaveTextContent("Captions: needs your permission");
    expect(card).toHaveTextContent("Renew the channel connection");
    expect(within(card).getByRole("link", { name: "Open in YouTube Studio" })).toHaveAttribute(
      "href",
      "https://studio.youtube.com/video/vid-9/edit",
    );
    expect(screen.getByTestId("upload-u-1")).toHaveTextContent("Test upload (private)");
    fireEvent.click(within(card).getByRole("button", { name: "Try the steps again" }));
    expect(await screen.findByText("The steps will run again.")).toBeInTheDocument();
    expect(content.uploadRequests).toEqual([{ kind: "retry", id: "u-2", body: null }]);
  });

  it("moves a scheduled video to a new time and refuses one too soon", async () => {
    renderAt("/schedule");
    const row = await screen.findByTestId("schedule-u-2");
    expect(row).toHaveTextContent("Why octopuses dream");
    const input = within(row).getByLabelText(/New time/);
    fireEvent.change(input, { target: { value: "2000-01-01T10:00" } });
    fireEvent.click(within(row).getByRole("button", { name: "Move" }));
    expect(await screen.findByText(/at least 15 minutes ahead/)).toBeInTheDocument();
    fireEvent.change(input, { target: { value: "2099-01-05T18:00" } });
    fireEvent.click(within(row).getByRole("button", { name: "Move" }));
    expect(await screen.findByText("The new time is saved on YouTube.")).toBeInTheDocument();
    expect(content.schedule[0]?.publish_at).toBe(new Date("2099-01-05T18:00").toISOString());
  });

  it("shows the empty states", async () => {
    content.uploads = [];
    content.schedule = [];
    renderAt("/uploads");
    expect(await screen.findByText("No uploads yet.")).toBeInTheDocument();
  });
});

describe("Step guide on every project page (owner report 2026-12-19)", () => {
  it("says a later page opens at its own step and links to the current one", async () => {
    content.project = { ...content.project, state: "SCRIPT_REVIEW" };
    renderAt("/projects/p-101/thumbnails");
    const guide = await screen.findByTestId("step-guide");
    expect(within(guide).getByTestId("step-guide-now")).toHaveTextContent("Now: step 4, Approve the script");
    expect(within(guide).getByTestId("step-guide-later")).toHaveTextContent(
      "This page opens at step 11, Thumbnail & SEO",
    );
    expect(within(guide).getByText(/Approve script/)).toBeInTheDocument();
    expect(within(guide).getByTestId("step-guide-go")).toHaveAttribute("href", "/projects/p-101/script");
  });

  it("on the current step's page it says the button is here", async () => {
    content.project = { ...content.project, state: "SCRIPT_REVIEW" };
    renderAt("/projects/p-101/script");
    const guide = await screen.findByTestId("step-guide");
    expect(within(guide).getByTestId("step-guide-here")).toBeInTheDocument();
    expect(within(guide).queryByTestId("step-guide-go")).toBeNull();
  });
});
