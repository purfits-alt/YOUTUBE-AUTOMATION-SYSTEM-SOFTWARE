import type { RouteObject } from "react-router";
import { AgentsPage } from "../pages/agents/AgentsPage";
import { AssetsPage } from "../pages/AssetsPage";
import { ChannelsPage } from "../pages/channels/ChannelsPage";
import { OnboardingPage } from "../pages/channels/OnboardingPage";
import { NotFound } from "../pages/NotFound";
import { RouteError } from "../pages/RouteError";
import { NotificationsPage } from "../pages/NotificationsPage";
import { OverviewPage } from "../pages/OverviewPage";
import { PipelinePage } from "../pages/PipelinePage";
import { PageView } from "../pages/PageView";
import { PAGES } from "../pages/registry";
import { ChannelTrendingPage } from "../pages/ChannelTrendingPage";
import { AnalyticsPage } from "../pages/AnalyticsPage";
import { GrowthPage } from "../pages/GrowthPage";
import { ApprovalsPage } from "../pages/ApprovalsPage";
import { PolicyPage } from "../pages/PolicyPage";
import { SecurityPage } from "../pages/SecurityPage";
import { SettingsPage } from "../pages/SettingsPage";
import { UsagePage } from "../pages/usage/UsagePage";
import { BrandingPage } from "../pages/research/BrandingPage";
import { DiscoveryPage } from "../pages/research/DiscoveryPage";
import { LookupPage } from "../pages/research/LookupPage";
import { BlueprintsIndexPage, NichesIndexPage } from "../pages/research/IndexPages";
import { NichePage } from "../pages/research/NichePage";
import { TrendsPage } from "../pages/research/TrendsPage";
import { CalendarPage } from "../pages/content/CalendarPage";
import { IdeasPage } from "../pages/content/IdeasPage";
import { ProjectsIndexPage } from "../pages/content/ProjectsIndexPage";
import { ChannelRedirect, ProjectRedirect } from "../pages/content/ProjectRedirect";
import { ScriptStudioPage } from "../pages/content/ScriptStudioPage";
import { StoryboardPage, VisualsPage } from "../pages/content/StoryboardPages";
import { RendersPage } from "../pages/content/RendersPage";
import { SchedulePage, UploadsPage } from "../pages/content/PublishingPages";
import { StudioPage } from "../pages/content/StudioPage";
import { SeoPage } from "../pages/content/SeoPage";
import { CaptionsPage } from "../pages/content/CaptionsPage";
import { ThumbnailsPage } from "../pages/content/ThumbnailsPage";
import { VoicePage } from "../pages/content/VoicePage";
import { AuthGate } from "./AuthGate";
import { Layout } from "./Layout";

/** Pages with their own component: real API pages (Phase 3: Security, Settings; Phase 4: Channels,
 * Onboarding, Notifications) and Channel Trending (US-4.6). */
const REAL_PAGES: Record<string, () => React.JSX.Element> = {
  channels: () => <ChannelsPage />,
  onboarding: () => <OnboardingPage />,
  notifications: () => <NotificationsPage />,
  usage: () => <UsagePage />,
  agents: () => <AgentsPage />,
  discovery: () => <DiscoveryPage />,
  niche: () => <NichePage />,
  trends: () => <TrendsPage />,
  lookup: () => <LookupPage />,
  branding: () => <BrandingPage />,
  approvals: () => <ApprovalsPage />,
  analytics: () => <AnalyticsPage />,
  growth: () => <GrowthPage />,
  policy: () => <PolicyPage />,
  security: () => <SecurityPage />,
  trending: () => <ChannelTrendingPage />,
  settings: () => <SettingsPage />,
  ideas: () => <IdeasPage />,
  calendar: () => <CalendarPage />,
  script: () => <ScriptStudioPage />,
  storyboard: () => <StoryboardPage />,
  visuals: () => <VisualsPage />,
  voice: () => <VoicePage />,
  thumbnails: () => <ThumbnailsPage />,
  seo: () => <SeoPage />,
  captions: () => <CaptionsPage />,
  studio: () => <StudioPage />,
  renders: () => <RendersPage />,
  uploads: () => <UploadsPage />,
  schedule: () => <SchedulePage />,
  pipeline: () => <PipelinePage />,
  assets: () => <AssetsPage />,
};

export const routes: RouteObject[] = [
  {
    element: (
      <AuthGate>
        <Layout />
      </AuthGate>
    ),
    errorElement: <RouteError />,
    children: [
      ...PAGES.map((page) =>
        page.id === "overview"
          ? { index: true, element: <OverviewPage /> }
          : { path: page.path, element: REAL_PAGES[page.id]?.() ?? <PageView key={page.id} page={page} /> },
      ),
      { path: "/strategies", element: <BlueprintsIndexPage /> },
      { path: "/research/niches", element: <NichesIndexPage /> },
      { path: "/projects", element: <ProjectsIndexPage /> },
      // Owner report 2026-12-20: links to these two addresses opened "no page at this address".
      { path: "/projects/:id", element: <ProjectRedirect /> },
      { path: "/channels/:id", element: <ChannelRedirect /> },
      { path: "*", element: <NotFound /> },
    ],
  },
];
