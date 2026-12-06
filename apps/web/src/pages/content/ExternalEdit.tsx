import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useFieldArray, useForm } from "react-hook-form";
import { Link } from "react-router";
import { z } from "zod";
import { useToast } from "../../components/Toasts";
import { Badge, Button, Card } from "../../components/ui";
import { t } from "../../i18n";
import { api, call, idempotencyKey, type RenderOut, type Schemas } from "../../lib/api/client";
import { inputCls, problemText } from "../channels/common";

type EditorOut = Schemas["EditorOut"];
type EditSession = Schemas["EditSessionOut"];

const KINDS = [
  "MUSIC",
  "SOUND_EFFECT",
  "EFFECT",
  "TEMPLATE",
  "STOCK",
  "FONT",
  "AI_VOICE",
  "AI_IMAGE",
  "OTHER",
] as const;
const PROOF_TYPES = "application/pdf,image/png,image/jpeg";
const VIDEO_TYPES = ".mp4,.m4v,.mov,.webm,video/mp4,video/quicktime,video/webm";

function useEditors() {
  return useQuery({
    queryKey: ["external-editors"],
    queryFn: () => call(() => api.GET("/api/v1/external-editors")),
  });
}

function mb(bytes: number): string {
  return `${(bytes / 1_000_000).toFixed(1)} MB`;
}

// ------------------------------------------------------------------------------ Settings section
/** One editor in Settings: on/off and, for an installed app, where its .exe is (ADR-0021). */
function EditorRow({ editor }: { editor: EditorOut }) {
  const toast = useToast();
  const qc = useQueryClient();
  const [path, setPath] = useState(editor.exe_path ?? "");
  const [url, setUrl] = useState(editor.url ?? "");
  const save = async (patch: { enabled?: boolean; exe_path?: string; url?: string }) => {
    try {
      await call(() =>
        api.PATCH("/api/v1/external-editors/{code}", {
          params: { path: { code: editor.code } },
          body: patch,
        }),
      );
      toast(t("externalEdit.settings.saved", { app: editor.name }));
      void qc.invalidateQueries({ queryKey: ["external-editors"] });
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const id = `editor-${editor.code.replace(/[^a-z0-9-]/gi, "-")}`;
  const changed = path.trim() !== (editor.exe_path ?? "") || url.trim() !== (editor.url ?? "");
  return (
    <li className="space-y-2 border-b border-line py-3 last:border-0" data-testid={id}>
      <div className="flex flex-wrap items-center gap-2">
        <label className="flex items-center gap-2 font-medium" htmlFor={`${id}-on`}>
          <input
            id={`${id}-on`}
            type="checkbox"
            checked={editor.enabled}
            onChange={(e) => void save({ enabled: e.target.checked })}
          />
          {editor.name}
        </label>
        <Badge tone="neutral">{t(`externalEdit.kind.${editor.kind}`)}</Badge>
        {editor.supports_video && <Badge tone="info">{t("externalEdit.settings.video")}</Badge>}
        {editor.supports_thumbnail && <Badge tone="info">{t("externalEdit.settings.pictures")}</Badge>}
        {editor.watermark_on_free_plan && <Badge tone="warn">{t("externalEdit.settings.watermark")}</Badge>}
      </div>
      {editor.licence_notes && <p className="text-xs text-muted">{editor.licence_notes}</p>}
      {(editor.launch_type === "EXE" || editor.launch_type === "URL") && (
        <div className="flex flex-wrap items-end gap-2 text-sm">
          {editor.launch_type === "EXE" ? (
            <label className="min-w-64 flex-1" htmlFor={`${id}-exe`}>
              {t("externalEdit.settings.exe")}
              <input
                id={`${id}-exe`}
                className={inputCls}
                value={path}
                placeholder="C:\Program Files\…\app.exe"
                onChange={(e) => setPath(e.target.value)}
              />
            </label>
          ) : (
            <label className="min-w-64 flex-1" htmlFor={`${id}-url`}>
              {t("externalEdit.settings.url")}
              <input
                id={`${id}-url`}
                className={inputCls}
                value={url}
                placeholder="https://"
                onChange={(e) => setUrl(e.target.value)}
              />
            </label>
          )}
          {changed && (
            <Button
              onClick={() =>
                void save(editor.launch_type === "EXE" ? { exe_path: path.trim() } : { url: url.trim() })
              }
            >
              {t("externalEdit.settings.save")}
            </Button>
          )}
        </div>
      )}
    </li>
  );
}

const customSchema = z.object({
  name: z.string().trim().min(2).max(60),
  kind: z.enum(["DESKTOP", "WEB", "MOBILE"]),
  where: z.string().trim().max(500),
});
type CustomForm = z.infer<typeof customSchema>;

/** Settings › External editors: every app is off until the owner turns it on (password again). */
export function ExternalEditorsSettings() {
  const toast = useToast();
  const qc = useQueryClient();
  const editors = useEditors();
  const form = useForm<CustomForm>({
    resolver: zodResolver(customSchema),
    defaultValues: { name: "", kind: "DESKTOP", where: "" },
  });
  const add = form.handleSubmit(async (v) => {
    const launch = v.where ? (v.kind === "DESKTOP" ? "EXE" : "URL") : "MANUAL";
    try {
      await call(() =>
        api.POST("/api/v1/external-editors", {
          body: {
            name: v.name,
            kind: v.kind,
            launch_type: launch,
            supports_video: true,
            supports_thumbnail: false,
            ...(launch === "EXE" ? { exe_path: v.where } : launch === "URL" ? { url: v.where } : {}),
          },
        }),
      );
      toast(t("externalEdit.settings.added", { app: v.name }));
      form.reset();
      void qc.invalidateQueries({ queryKey: ["external-editors"] });
    } catch (e) {
      toast(problemText(e), "danger");
    }
  });
  return (
    <Card title={t("externalEdit.settings.title")}>
      <div id="external-editors" className="space-y-2 text-sm" data-testid="settings-external-editors">
        <p className="text-muted">{t("externalEdit.settings.intro")}</p>
        {editors.isError && <p className="text-danger-text">{problemText(editors.error)}</p>}
        <ul>
          {(editors.data ?? []).map((e) => (
            <EditorRow key={e.code} editor={e} />
          ))}
        </ul>
        <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => void add(e)}>
          <label htmlFor="custom-editor-name">
            {t("externalEdit.settings.customName")}
            <input id="custom-editor-name" className={inputCls} {...form.register("name")} />
          </label>
          <label htmlFor="custom-editor-kind">
            {t("externalEdit.settings.customKind")}
            <select id="custom-editor-kind" className={inputCls} {...form.register("kind")}>
              {(["DESKTOP", "WEB", "MOBILE"] as const).map((k) => (
                <option key={k} value={k}>
                  {t(`externalEdit.kind.${k}`)}
                </option>
              ))}
            </select>
          </label>
          <label className="min-w-64 flex-1" htmlFor="custom-editor-where">
            {t("externalEdit.settings.customWhere")}
            <input id="custom-editor-where" className={inputCls} {...form.register("where")} />
          </label>
          <Button type="submit">{t("externalEdit.settings.add")}</Button>
        </form>
        {form.formState.errors.name && (
          <p className="text-danger-text">{t("externalEdit.settings.nameNeeded")}</p>
        )}
      </div>
    </Card>
  );
}

// ------------------------------------------------------------------------------ Video Studio
const declarationSchema = z.object({
  file_name: z.string().min(1),
  app: z.string().trim().min(1).max(100),
  plan: z.enum(["FREE", "PAID"]),
  ai_content: z.enum(["NONE", "NOT_REALISTIC", "REALISTIC"]),
  ai_note: z.string().max(500),
  assets: z
    .array(
      z.object({
        kind: z.enum(KINDS),
        name: z.string().trim().min(1).max(200),
        licence: z.string().max(300),
      }),
    )
    .max(50),
  confirm: z.literal(true),
});
type DeclarationForm = z.infer<typeof declarationSchema>;

/** ADR-0021 step 3: the returned file and the owner's declaration, then the same quality check. */
function ReturnForm({ session, onChanged }: { session: EditSession; onChanged: () => void }) {
  const toast = useToast();
  const stable = session.files.filter((f) => f.stable);
  const form = useForm<DeclarationForm>({
    resolver: zodResolver(declarationSchema),
    defaultValues: {
      file_name: stable[0]?.name ?? "",
      app: session.editor.name,
      plan: "FREE",
      ai_content: "NONE",
      ai_note: "",
      assets: [],
      confirm: false as unknown as true,
    },
  });
  const items = useFieldArray({ control: form.control, name: "assets" });
  const flagged = Object.values(session.editor.flagged_library);
  const send = form.handleSubmit(async ({ file_name, confirm, ...decl }) => {
    try {
      await call(() =>
        api.POST("/api/v1/external-edit-sessions/{session_id}/return", {
          params: { path: { session_id: session.id } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { file_name, declaration: { ...decl, confirm } },
        }),
      );
      toast(t("externalEdit.returned"));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  });
  const proof = async (file: File) => {
    try {
      await call(() =>
        api.PUT("/api/v1/external-edit-sessions/{session_id}/proof", {
          params: { path: { session_id: session.id } },
          headers: { "Content-Type": file.type || "application/octet-stream" },
          body: file as unknown as string,
          bodySerializer: (b: unknown) => b as BodyInit,
        }),
      );
      toast(t("externalEdit.proofSaved"));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const err = form.formState.errors;
  if (stable.length === 0) return null;
  return (
    <form className="space-y-3 text-sm" onSubmit={(e) => void send(e)} data-testid="external-return">
      <h3 className="font-semibold">{t("externalEdit.declare")}</h3>
      <fieldset>
        <legend className="font-medium">{t("externalEdit.whichFile")}</legend>
        {stable.map((f) => (
          <label key={f.name} className="flex items-center gap-2">
            <input type="radio" value={f.name} {...form.register("file_name")} />
            <span dir="auto">{f.name}</span>
            <span className="text-muted">{mb(f.size_bytes)}</span>
          </label>
        ))}
      </fieldset>
      <div className="grid gap-3 sm:grid-cols-3">
        <label htmlFor="decl-app">
          {t("externalEdit.app")}
          <input id="decl-app" className={inputCls} {...form.register("app")} />
        </label>
        <label htmlFor="decl-plan">
          {t("externalEdit.plan")}
          <select id="decl-plan" className={inputCls} {...form.register("plan")}>
            <option value="FREE">{t("externalEdit.plans.FREE")}</option>
            <option value="PAID">{t("externalEdit.plans.PAID")}</option>
          </select>
        </label>
        <label htmlFor="decl-ai">
          {t("externalEdit.ai")}
          <select id="decl-ai" className={inputCls} {...form.register("ai_content")}>
            {(["NONE", "NOT_REALISTIC", "REALISTIC"] as const).map((x) => (
              <option key={x} value={x}>
                {t(`externalEdit.aiContent.${x}`)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {form.watch("ai_content") === "REALISTIC" && (
        <label className="block" htmlFor="decl-ai-note">
          {t("externalEdit.aiNote")}
          <input id="decl-ai-note" className={inputCls} {...form.register("ai_note")} />
        </label>
      )}
      <fieldset className="space-y-2">
        <legend className="font-medium">{t("externalEdit.library")}</legend>
        <p className="text-muted">{t("externalEdit.libraryHint")}</p>
        {flagged.length > 0 && (
          <p className="text-warn-text" data-testid="external-flagged">
            {t("externalEdit.flagged", { items: flagged.join(", ") })}
          </p>
        )}
        {items.fields.map((field, i) => (
          <div key={field.id} className="flex flex-wrap items-end gap-2">
            <label htmlFor={`decl-item-${String(i)}-kind`}>
              {t("externalEdit.itemKind")}
              <select
                id={`decl-item-${String(i)}-kind`}
                className={inputCls}
                {...form.register(`assets.${i}.kind`)}
              >
                {KINDS.map((k) => (
                  <option key={k} value={k}>
                    {t(`externalEdit.itemKinds.${k}`)}
                  </option>
                ))}
              </select>
            </label>
            <label className="flex-1" htmlFor={`decl-item-${String(i)}-name`}>
              {t("externalEdit.itemName")}
              <input
                id={`decl-item-${String(i)}-name`}
                className={inputCls}
                {...form.register(`assets.${i}.name`)}
              />
            </label>
            <label className="flex-1" htmlFor={`decl-item-${String(i)}-licence`}>
              {t("externalEdit.itemLicence")}
              <input
                id={`decl-item-${String(i)}-licence`}
                className={inputCls}
                {...form.register(`assets.${i}.licence`)}
              />
            </label>
            <Button variant="ghost" onClick={() => items.remove(i)}>
              {t("externalEdit.removeItem")}
            </Button>
          </div>
        ))}
        <Button onClick={() => items.append({ kind: "MUSIC", name: "", licence: "" })}>
          {t("externalEdit.addItem")}
        </Button>
        {err.assets && <p className="text-danger-text">{t("externalEdit.itemNeeded")}</p>}
      </fieldset>
      <label className="block" htmlFor="decl-proof">
        {t("externalEdit.proof")}{" "}
        {session.has_proof && <Badge tone="ok">{t("externalEdit.proofOnFile")}</Badge>}
        <input
          id="decl-proof"
          type="file"
          className="mt-1 block"
          accept={PROOF_TYPES}
          onChange={(e) => {
            const f = e.target.files?.[0];
            if (f) void proof(f);
          }}
        />
      </label>
      <label className="flex items-start gap-2" htmlFor="decl-confirm">
        <input id="decl-confirm" type="checkbox" {...form.register("confirm")} />
        <span>{t("externalEdit.confirm")}</span>
      </label>
      {err.confirm && <p className="text-danger-text">{t("externalEdit.confirmNeeded")}</p>}
      <Button type="submit" variant="primary">
        {t("externalEdit.bringBack")}
      </Button>
    </form>
  );
}

/** The open hand-off: where the files are, how to send the edit back, and cancel. */
function SessionCard({ session, onChanged }: { session: EditSession; onChanged: () => void }) {
  const toast = useToast();
  const editor = session.editor;
  const params = { params: { path: { session_id: session.id } } };
  const post = async (what: "open" | "cancel") => {
    try {
      if (what === "open") {
        const res = await call(() => api.POST("/api/v1/external-edit-sessions/{session_id}/open", params));
        toast(res.opened ? t("externalEdit.opened") : t("externalEdit.openYourself"));
      } else {
        await call(() => api.POST("/api/v1/external-edit-sessions/{session_id}/cancel", params));
        toast(t("externalEdit.cancelled"));
      }
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const upload = async (file: File) => {
    try {
      await call(() =>
        api.PUT("/api/v1/external-edit-sessions/{session_id}/upload", {
          params: { path: { session_id: session.id }, query: { name: file.name } },
          headers: { "Content-Type": file.type || "application/octet-stream" },
          body: file as unknown as string,
          bodySerializer: (b: unknown) => b as BodyInit,
        }),
      );
      toast(t("externalEdit.uploaded", { name: file.name }));
      onChanged();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  return (
    <Card
      title={t("externalEdit.editingIn", { app: editor.name })}
      actions={
        <Badge tone={session.ready ? "ok" : "info"}>
          {session.ready ? t("externalEdit.ready") : t("externalEdit.preparing")}
        </Badge>
      }
    >
      <div className="space-y-3 text-sm" data-testid="external-session">
        <p>{t("externalEdit.folder")}</p>
        <code className="block rounded bg-surface-2 p-2 break-all" dir="ltr">
          {session.handoff_path}
        </code>
        <p>{t(editor.kind === "MOBILE" ? "externalEdit.howPhone" : "externalEdit.how")}</p>
        <code className="block rounded bg-surface-2 p-2 break-all" dir="ltr">
          {session.return_path}
        </code>
        {editor.licence_notes && <p className="text-muted">{editor.licence_notes}</p>}
        <div className="flex flex-wrap gap-2">
          {editor.launch_type === "EXE" && session.ready && (
            <Button onClick={() => void post("open")}>{t("externalEdit.openAgain")}</Button>
          )}
          {editor.launch_type === "URL" && editor.url && (
            <a className="text-accent underline" href={editor.url} target="_blank" rel="noopener noreferrer">
              {t("externalEdit.website", { app: editor.name })}
            </a>
          )}
          <Button variant="ghost" onClick={() => void post("cancel")}>
            {t("externalEdit.cancel")}
          </Button>
        </div>
        <label className="block" htmlFor="external-upload">
          {t("externalEdit.upload")}
          <input
            id="external-upload"
            type="file"
            className="mt-1 block"
            accept={VIDEO_TYPES}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) void upload(f);
            }}
          />
        </label>
        {session.files.length === 0 ? (
          <p className="text-muted" data-testid="external-waiting">
            {t("externalEdit.waiting")}
          </p>
        ) : (
          <ul className="list-disc ps-5" data-testid="external-files">
            {session.files.map((f) => (
              <li key={f.name}>
                <span dir="auto">{f.name}</span> · {mb(f.size_bytes)}
                {!f.stable && <span className="text-muted"> · {t("externalEdit.stillWriting")}</span>}
              </li>
            ))}
          </ul>
        )}
        <ReturnForm
          key={session.files.map((f) => f.name).join("|")}
          session={session}
          onChanged={onChanged}
        />
      </div>
    </Card>
  );
}

/** Video Studio: "Edit in another app", the open hand-off, and back to TubeForge's own final. */
export function ExternalEditPanel({
  projectId,
  projectState,
  finals,
  onChanged,
}: {
  projectId: string;
  projectState: string;
  finals: RenderOut[];
  onChanged: () => void;
}) {
  const toast = useToast();
  const qc = useQueryClient();
  const editors = useEditors();
  const sessions = useQuery({
    queryKey: ["external-sessions", projectId],
    queryFn: () =>
      call(() => api.GET("/api/v1/external-edit-sessions", { params: { query: { project_id: projectId } } })),
    refetchInterval: (q) => ((q.state.data ?? []).some((s) => s.state === "HANDED_OFF") ? 5000 : false),
  });
  const [code, setCode] = useState("");
  const refresh = () => {
    void qc.invalidateQueries({ queryKey: ["external-sessions", projectId] });
    onChanged();
  };
  const usable = (editors.data ?? []).filter((e) => e.enabled && e.supports_video);
  const chosen = code || usable[0]?.code || "";
  const start = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/external-edit", {
          params: { path: { project_id: projectId } },
          headers: { "Idempotency-Key": idempotencyKey() },
          body: { editor_code: chosen },
        }),
      );
      toast(t("externalEdit.started"));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const builtIn = async () => {
    try {
      await call(() =>
        api.POST("/api/v1/projects/{project_id}/use-built-in-final", {
          params: { path: { project_id: projectId } },
        }),
      );
      toast(t("externalEdit.builtInChosen"));
      refresh();
    } catch (e) {
      toast(problemText(e), "danger");
    }
  };
  const open = (sessions.data ?? []).find((s) => s.state === "HANDED_OFF");
  const masterIsExternal = finals.some((r) => r.is_master && r.editor_name);
  if (projectState === "EXTERNAL_EDITING" && open) return <SessionCard session={open} onChanged={refresh} />;
  if (projectState !== "ROUGH_CUT_REVIEW" && projectState !== "PACKAGING") return null;
  return (
    <Card title={t("externalEdit.title")}>
      <div className="space-y-2 text-sm" data-testid="external-edit">
        <p className="text-muted">{t("externalEdit.intro")}</p>
        {usable.length === 0 ? (
          <p>
            {t("externalEdit.noneEnabled")}{" "}
            <Link className="text-accent underline" to="/settings#external-editors">
              {t("externalEdit.toSettings")}
            </Link>
          </p>
        ) : (
          <div className="flex flex-wrap items-end gap-2">
            <label htmlFor="external-editor">
              {t("externalEdit.editWith")}
              <select
                id="external-editor"
                className={inputCls}
                value={chosen}
                onChange={(e) => setCode(e.target.value)}
              >
                {usable.map((e) => (
                  <option key={e.code} value={e.code}>
                    {e.name}
                  </option>
                ))}
              </select>
            </label>
            <Button onClick={() => void start()}>{t("externalEdit.start")}</Button>
          </div>
        )}
        {projectState === "PACKAGING" && masterIsExternal && (
          <Button onClick={() => void builtIn()}>{t("externalEdit.useBuiltIn")}</Button>
        )}
      </div>
    </Card>
  );
}
