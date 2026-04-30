import { Routes, Route, Navigate } from 'react-router-dom';
import { lazy, Suspense } from 'react';
import { Spinner } from '@/components/Spinner';

// Lazy load page components for code splitting
const WikiListPage = lazy(() => import('@/pages/WikiListPage'));
const WikiBrowserPage = lazy(() => import('@/pages/WikiBrowser/WikiBrowserPage'));
const PageDetailPage = lazy(() => import('@/pages/WikiBrowser/PageDetailPage'));
const SearchResultsPage = lazy(() => import('@/pages/SearchResults/SearchResultsPage'));
const PendingReviewPage = lazy(() => import('@/pages/PendingReviewPage'));
const CostDashboardPage = lazy(() => import('@/pages/CostDashboardPage'));
const ChatPanelPage = lazy(() => import('@/pages/ChatPanel/ChatPanelPage'));
const GraphViewPage = lazy(() => import('@/pages/GraphView/GraphViewPage'));
const OnboardingPage = lazy(() => import('@/pages/Onboarding/OnboardingPage'));
const SchemaEditorPage = lazy(() => import('@/pages/SchemaEditor/SchemaEditorPage'));
const SourceManagerPage = lazy(() => import('@/pages/SourceManager/SourceManagerPage'));

function PageLoader() {
  return (
    <div className="flex items-center justify-center h-full min-h-[300px]">
      <Spinner size="lg" />
    </div>
  );
}

export function AppRoutes() {
  return (
    <Suspense fallback={<PageLoader />}>
      <Routes>
        <Route path="/" element={<WikiListPage />} />
        <Route path="/wikis/:wikiId" element={<WikiBrowserPage />} />
        <Route path="/wikis/:wikiId/pages/*" element={<PageDetailPage />} />
        <Route path="/search" element={<SearchResultsPage />} />
        <Route path="/pending" element={<PendingReviewPage />} />
        <Route path="/costs" element={<CostDashboardPage />} />
        <Route path="/chat" element={<ChatPanelPage />} />
        <Route path="/wikis/:wikiId/graph" element={<GraphViewPage />} />
        <Route path="/wikis/:wikiId/schema" element={<SchemaEditorPage />} />
        <Route path="/wikis/:wikiId/sources" element={<SourceManagerPage />} />
        <Route path="/onboarding" element={<OnboardingPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </Suspense>
  );
}

export default AppRoutes;
