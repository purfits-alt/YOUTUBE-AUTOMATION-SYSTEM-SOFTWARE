import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { Dialog } from "../../components/Dialog";
import { ProblemDisplay } from "../../components/ProblemDisplay";
import { useToast } from "../../components/Toasts";
import { Badge, Button, Card, type Tone } from "../../components/ui";
import { t } from "../../i18n";
import { api, call, type StrategyOut } from "../../lib/api/client";
import { inputCls, problemText } from "../channels/common";
import { asProblem, LoadingSkeleton, PageTitle } from "../PageView";
import { getPage } from "../registry";
import { ChannelArtPanel } from "../channels/ChannelArt";
import { ScoreFooter } from "./common";
import { SectionMenu } from "../../components/SectionMenu";

interface Idea {
  title: string;
  format: "LONG" | "SHORT";
  pillar: string;
  angle: string;
}
interface Blueprint {
  niche: { name: string; language: string };
  name_ideas: { name: string; reason: string; availability_note: string }[];
  description: string;
  brand: {
    tone: string[];
    palette: { hex: string; role: string }[];
    contrast_pair: { text: string; background: string; ratio: number };
    fonts: { family: string; use: string; licence: string }[];
    logo_brief: string;
    banner_brief: string;
  };
  positioning: string;
  target_audience: { description: string; needs: string[] };
  pillars: { name: string; description: string }[];
  formats: { name: string; format: string; description: string; owner_role: string }[];
  calendar_30d: { day: number; idea_ref: number; format: string }[];
  ideas: Idea[];
  growth_strategy: string[];
  risks: { risk: string; severity: "LOW" | "MEDIUM" | "HIGH"; mitigation: string }[];
  footer: string;
}
const STATUS_TONE: Record<StrategyOut["status"], Tone> = {
  DRAFT: "info",
  PROPOSED: "warn",
  APPROVED: "ok",
  SUPERSEDED: "neutral",
  REJECTED: "neutral",
};

export type ApproveChoice =
  { channel_name: string; is_test_channel: boolean } | { channel_id: string; is_test_channel: boolean };

function ApproveDialog({
  open,
  names,
  ownerName,
  targetChannel,
  channels,
  onClose,
  onApprove,
}: {
  open: boolean;
  names: string[];
  ownerName: string | null;
  targetChannel: string | null;
  channels: { id: string; name: string }[];
  onClose: () => void;
  onApprove: (choice: ApproveChoice) => void;
}) {
  const [mode, setMode] = useState<"new" | "existing">(targetChannel ? "existing" : "new");
  const [name, setName] = useState(ownerName ?? names[0] ?? "");
  const [channelId, setChannelId] = useState(targetChannel ?? "");
  const [test, setTest] = useState(true);
  useEffect(() => {
    setMode(targetChannel ? "existing" : "new");
    setChannelId(targetChannel ?? "");
    setName(ownerName ?? names[0] ?? "");
  }, [ownerName, targetChannel, names]);
  const ready = mode === "new" ? name.trim().length > 0 : channelId.length > 0;
  return (
    <Dialog open={open} title={t("brandingPage.approveTitle")} onClose={onClose} testId="approve-dialog">
      <div className="space-y-3">
        <fieldset>
          <legend className="text-sm font-medium">{t("buildTab.channel")}</legend>
          <div className="mt-1 flex flex-wrap gap-4 text-sm">
            <label className="flex items-center gap-1">
              <input
                type="radio"
                name="approve-mode"
                checked={mode === "new"}
                onChange={() => setMode("new")}
              />
              {t("buildTab.newChannel")}
            </label>
            <label className="flex items-center gap-1">
              <input
                type="radio"
                name="approve-mode"
                checked={mode === "existing"}
                onChange={() => setMode("existing")}
              />
              {t("buildTab.existingChannel")}
            </label>
          </div>
        </fieldset>
        {mode === "new" ? (
          <>
            <p className="text-sm">{t("brandingPage.approveHint")}</p>
            <div>
              <label htmlFor="channel-name" className="block text-sm font-medium">
                {t("brandingPage.channelName")}
              </label>
              <input
                id="channel-name"
                list="name-ideas"
                className={inputCls}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
              <datalist id="name-ideas">
                {[...(ownerName ? [ownerName] : []), ...names].map((n) => (
                  <option key={n} value={n} />
                ))}
              </datalist>
              {ownerName && (
                <p className="mt-1 text-xs text-muted">{t("brandingPage.ownerName", { name: ownerName })}</p>
              )}
            </div>
            <label className="flex items-start gap-2 text-sm">
              <input
                type="checkbox"
                className="mt-1"
                checked={test}
                onChange={(e) => setTest(e.target.checked)}
              />
              {t("brandingPage.testChannel")}
            </label>
          </>
        ) : (
          <div>
            <p className="mb-2 text-sm">{t("brandingPage.attachHint")}</p>
            <label htmlFor="approve-channel" className="block text-sm font-medium">
              {t("buildTab.pickChannel")}
            </label>
            <select
              id="approve-channel"
              className={inputCls}
              value={channelId}
              onChange={(e) => setChannelId(e.target.value)}
            >
              <option value="">{t("buildTab.choose")}</option>
              {channels.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </div>
        )}
        <div className="flex justify-end gap-2">
          <Button onClick={onClose}>{t("actions.cancel")}</Button>
          <Button
            variant="primary"
            disabled={!ready}
            onClick={() =>
              onApprove(
                mode === "new"
                  ? { channel_name: name.trim(), is_test_channel: test }
                  : { channel_id: channelId, is_test_channel: true },
              )
            }
          >
            {mode === "new" ? t("brandingPage.approveCreate") : t("brandingPage.approveAttach")}
          </Button>
        </div>
      </div>
    </Dialog>
  );
}

export function BrandingPage() {
  const page = getPage("branding");
  const { id = "" } = useParams();
  const toast = useToast();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [draft, setDraft] = useState<Blueprint | null>(null);
  const [approving, setApproving] = useState(false);
  const strategy = useQuery({
    queryKey: ["strategy", id],
    queryFn: () =>
      call(() => api.GET("/api/v1/strategies/{strategy_id}", { params: { path: { strategy_id: id } } })),
  });
  const s = strategy.data;
  useEffect(() => {
    if (s) setDraft(s.blueprint as unknown as Blueprint);
  }, [s]);
  const refresh = () => void qc.invalidateQueries({ queryKey: ["strategy", id] });
  const editable = s?.status === "DRAFT";
  const save = async () => {
    if (!s || !draft) return;
    try {
      await call(() =>
        api.PATCH("/api/v1/strategies/{strategy_id}", {
          params: { path: { strategy_id: id }, header: { "If-Match": `"${s.etag}"` } },
          body: { blueprint: draft as unknown as Record<string, unknown> },
        }),
      );
      toast(t("brandingPage.saved"));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const command = async (cmd: "propose" | "reject" | "new-version") => {
    try {
      const out = await call(() =>
        api.POST("/api/v1/strategies/{strategy_id}/commands/{cmd}", {
          params: { path: { strategy_id: id, cmd } },
        }),
      );
      if (cmd === "new-version") void navigate(`/strategies/${out.id}`);
      else refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const candidateId = s?.niche_candidate_id ?? null;
  const candidate = useQuery({
    queryKey: ["candidate", candidateId],
    enabled: candidateId !== null,
    queryFn: () =>
      call(() =>
        api.GET("/api/v1/niches/candidates/{candidate_id}", {
          params: { path: { candidate_id: candidateId ?? "" } },
        }),
      ),
  });
  const channels = useQuery({
    queryKey: ["channels", "approve"],
    enabled: approving,
    queryFn: () => call(() => api.GET("/api/v1/channels", { params: { query: { limit: 200 } } })),
  });
  const approve = async (choice: ApproveChoice) => {
    try {
      const out = await call(() =>
        api.POST("/api/v1/strategies/{strategy_id}/commands/{cmd}", {
          params: { path: { strategy_id: id, cmd: "approve" } },
          body: choice,
        }),
      );
      setApproving(false);
      const attached = "channel_id" in choice;
      const name = attached
        ? (channels.data?.items.find((c) => c.id === choice.channel_id)?.name ?? "")
        : choice.channel_name;
      toast(attached ? t("brandingPage.attached", { name }) : t("brandingPage.approved", { name }));
      void qc.invalidateQueries({ queryKey: ["channels"] });
      if (out.channel_id)
        void navigate(
          attached ? `/channels/${out.channel_id}/ideas` : `/channels/${out.channel_id}/onboarding`,
        );
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const b = draft;
  return (
    <div className="space-y-4" data-testid="page-branding">
      <PageTitle page={page}>
        {s && (
          <div className="flex flex-wrap gap-2">
            {editable && (
              <>
                <Button onClick={() => void save()}>{t("brandingPage.save")}</Button>
                <Button
                  variant="primary"
                  disabled={s.problems.length > 0}
                  onClick={() => void command("propose")}
                >
                  {t("brandingPage.propose")}
                </Button>
              </>
            )}
            {s.status === "PROPOSED" && (
              <Button variant="primary" onClick={() => setApproving(true)}>
                {t("brandingPage.approve")}
              </Button>
            )}
            {(s.status === "DRAFT" || s.status === "PROPOSED") && (
              <Button variant="ghost" onClick={() => void command("reject")}>
                {t("brandingPage.reject")}
              </Button>
            )}
            {s.status !== "SUPERSEDED" && (
              <Button onClick={() => void command("new-version")}>{t("brandingPage.newVersion")}</Button>
            )}
          </div>
        )}
      </PageTitle>
      {strategy.isPending && <LoadingSkeleton />}
      {strategy.isError && (
        <ProblemDisplay problem={asProblem(strategy.error)} onRetry={() => void strategy.refetch()} />
      )}
      {s && b && (
        <div data-testid="state-success" className="space-y-4">
          <p className="flex flex-wrap items-center gap-2 text-sm">
            <Badge tone={STATUS_TONE[s.status]}>{t(`brandingPage.status.${s.status}`)}</Badge>
            {t("researchPage.blueprintVersion", { v: s.version })} · {b.niche.name} ({b.niche.language})
            {s.channel_id && (
              <Link className="text-accent underline" to={`/channels/${s.channel_id}/onboarding`}>
                {t("brandingPage.openChannel")}
              </Link>
            )}
          </p>
          {s.problems.length > 0 ? (
            <div
              data-testid="blueprint-problems"
              className="rounded-lg bg-warn-soft px-3 py-2 text-sm text-warn-text"
            >
              <p className="font-semibold">{t("brandingPage.problems", { n: s.problems.length })}</p>
              <ul className="list-disc pl-5">
                {s.problems.slice(0, 10).map((p) => (
                  <li key={p}>{p}</li>
                ))}
              </ul>
            </div>
          ) : (
            <p data-testid="blueprint-ok" className="rounded-lg bg-ok-soft px-3 py-2 text-sm text-ok-text">
              {t("brandingPage.noProblems")}
            </p>
          )}
          <SectionMenu
            label={t("brandingPage.menu")}
            home="names"
            sections={[
              {
                id: "names",
                label: t("brandingPage.names"),
                icon: "spark",
                content: (
                  <Card title={t("brandingPage.names")}>
                    <ul className="space-y-1 text-sm" data-testid="name-ideas">
                      {b.name_ideas.map((n) => (
                        <li key={n.name}>
                          <span className="font-medium">{n.name}</span>{" "}
                          <span className="text-muted">— {n.reason}</span>
                        </li>
                      ))}
                    </ul>
                    <p className="mt-2 text-xs text-muted">{b.name_ideas[0]?.availability_note}</p>
                  </Card>
                ),
              },
              {
                id: "identity",
                label: t("brandingPage.identity"),
                icon: "palette",
                content: (
                  <Card title={t("brandingPage.identity")}>
                    <p className="text-sm">{t("brandingPage.tone", { words: b.brand.tone.join(", ") })}</p>
                    <ul className="mt-2 flex flex-wrap gap-2" aria-label={t("brandingPage.palette")}>
                      {b.brand.palette.map((c) => (
                        <li key={c.hex} className="flex items-center gap-1 text-xs">
                          <span
                            aria-hidden="true"
                            className="inline-block size-5 rounded border border-line"
                            style={{ background: c.hex }}
                          />
                          {c.hex} · {c.role}
                        </li>
                      ))}
                    </ul>
                    <p
                      className="mt-2 inline-block rounded px-2 py-1 text-sm font-semibold"
                      style={{
                        color: b.brand.contrast_pair.text,
                        background: b.brand.contrast_pair.background,
                      }}
                    >
                      {t("brandingPage.contrast", { ratio: b.brand.contrast_pair.ratio })}
                    </p>
                    <p className="mt-2 text-sm">
                      {t("brandingPage.fonts")}:{" "}
                      {b.brand.fonts.map((f) => `${f.family} (${f.use}, ${f.licence})`).join(" · ")}
                    </p>
                    <p className="mt-2 text-xs text-muted">{b.brand.logo_brief}</p>
                    <p className="mt-1 text-xs text-muted">{b.brand.banner_brief}</p>
                  </Card>
                ),
              },
              {
                id: "channel-art",
                label: t("channelArt.title"),
                icon: "palette",
                content: s.channel_id ? (
                  <ChannelArtPanel channelId={s.channel_id} />
                ) : (
                  <Card title={t("channelArt.title")}>
                    <p className="text-sm text-muted" data-testid="channel-art-later">
                      {t("channelArt.noBlueprint")}
                    </p>
                  </Card>
                ),
              },
              {
                id: "description",
                label: t("brandingPage.description"),
                icon: "mail",
                content: (
                  <Card title={t("brandingPage.description")}>
                    <label htmlFor="bp-description" className="sr-only">
                      {t("brandingPage.description")}
                    </label>
                    <textarea
                      id="bp-description"
                      className={`${inputCls} min-h-24`}
                      readOnly={!editable}
                      value={b.description}
                      onChange={(e) => setDraft({ ...b, description: e.target.value })}
                    />
                    <label htmlFor="bp-positioning" className="mt-3 block text-sm font-medium">
                      {t("brandingPage.positioning")}
                    </label>
                    <textarea
                      id="bp-positioning"
                      className={`${inputCls} min-h-20`}
                      readOnly={!editable}
                      value={b.positioning}
                      onChange={(e) => setDraft({ ...b, positioning: e.target.value })}
                    />
                    <p className="mt-2 text-sm">
                      <span className="font-medium">{t("brandingPage.audience")}:</span>{" "}
                      {b.target_audience.description}
                    </p>
                  </Card>
                ),
              },
              {
                id: "pillars",
                label: t("brandingPage.pillars"),
                icon: "chart",
                content: (
                  <Card title={t("brandingPage.pillars")}>
                    <ul className="list-disc pl-5 text-sm">
                      {b.pillars.map((p) => (
                        <li key={p.name}>
                          <span className="font-medium">{p.name}</span> — {p.description}
                        </li>
                      ))}
                    </ul>
                  </Card>
                ),
              },
              {
                id: "formats",
                label: t("brandingPage.formats"),
                icon: "video",
                content: (
                  <Card title={t("brandingPage.formats")}>
                    <ul className="list-disc pl-5 text-sm">
                      {b.formats.map((f) => (
                        <li key={f.name}>
                          <span className="font-medium">{f.name}</span> ({f.format}) — {f.owner_role}
                        </li>
                      ))}
                    </ul>
                  </Card>
                ),
              },
              {
                id: "ideas",
                label: t("brandingPage.ideasMenu"),
                icon: "spark",
                content: (
                  <Card title={t("brandingPage.ideas", { n: b.ideas.length })}>
                    <div
                      className="max-h-96 overflow-auto"
                      tabIndex={0}
                      role="region"
                      aria-label={t("brandingPage.ideas", { n: b.ideas.length })}
                    >
                      <table className="w-full text-sm" data-testid="ideas-table">
                        <thead className="text-left text-muted">
                          <tr>
                            <th className="py-1 pr-2">#</th>
                            <th className="py-1 pr-2">{t("brandingPage.idea")}</th>
                            <th className="py-1 pr-2">{t("brandingPage.format")}</th>
                            <th className="py-1">{t("brandingPage.pillar")}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {b.ideas.map((idea, n) => (
                            <tr key={n} className="border-t border-line">
                              <td className="py-1 pr-2 text-muted">{n + 1}</td>
                              <td className="py-1 pr-2">
                                {editable ? (
                                  <input
                                    aria-label={t("brandingPage.ideaTitle", { n: n + 1 })}
                                    className="w-full rounded border border-line bg-bg px-2 py-1"
                                    value={idea.title}
                                    onChange={(e) =>
                                      setDraft({
                                        ...b,
                                        ideas: b.ideas.map((x, i) =>
                                          i === n ? { ...x, title: e.target.value } : x,
                                        ),
                                      })
                                    }
                                  />
                                ) : (
                                  idea.title
                                )}
                              </td>
                              <td className="py-1 pr-2">{idea.format}</td>
                              <td className="py-1">{idea.pillar}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </Card>
                ),
              },
              {
                id: "calendar",
                label: t("brandingPage.calendar"),
                icon: "calendar",
                content: (
                  <Card title={t("brandingPage.calendar")}>
                    <ol
                      className="max-h-64 space-y-1 overflow-auto text-sm"
                      data-testid="calendar"
                      tabIndex={0}
                      aria-label={t("brandingPage.calendar")}
                    >
                      {[...b.calendar_30d]
                        .sort((x, y) => x.day - y.day)
                        .map((e) => (
                          <li key={`${String(e.day)}-${String(e.idea_ref)}`}>
                            {t("brandingPage.day", { d: e.day })}: {e.format} —{" "}
                            {b.ideas[e.idea_ref]?.title ?? "?"}
                          </li>
                        ))}
                    </ol>
                  </Card>
                ),
              },
              {
                id: "risks",
                label: t("brandingPage.risks"),
                icon: "shield",
                content: (
                  <Card title={t("brandingPage.risks")}>
                    <ul className="space-y-2 text-sm">
                      {b.risks.map((r) => (
                        <li key={r.risk}>
                          <Badge
                            tone={r.severity === "HIGH" ? "danger" : r.severity === "MEDIUM" ? "warn" : "ok"}
                          >
                            {t(`levels.${r.severity}`)}
                          </Badge>{" "}
                          {r.risk}
                          <p className="text-xs text-muted">{r.mitigation}</p>
                        </li>
                      ))}
                    </ul>
                    <p className="mt-3 text-sm font-medium">{t("brandingPage.growth")}</p>
                    <ul className="list-disc pl-5 text-sm">
                      {b.growth_strategy.map((g) => (
                        <li key={g}>{g}</li>
                      ))}
                    </ul>
                  </Card>
                ),
              },
            ]}
          />
          <ScoreFooter text={b.footer} />
          <ApproveDialog
            open={approving}
            names={b.name_ideas.map((n) => n.name)}
            ownerName={candidate.data?.owner_channel_name ?? null}
            targetChannel={candidate.data?.target_channel_id ?? null}
            channels={(channels.data?.items ?? []).map((c) => ({ id: c.id, name: c.name }))}
            onClose={() => setApproving(false)}
            onApprove={(choice) => void approve(choice)}
          />
        </div>
      )}
    </div>
  );
}
