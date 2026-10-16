import { Suspense, lazy } from "react";
import { Route, Routes } from "react-router";

import Layout from "./components/Layout";
import { Loading } from "./components/ui";
import HomePage from "./pages/HomePage";
import NotFoundPage from "./pages/NotFoundPage";

// Route-level code splitting: pages with charts (Recharts) load only when visited.
const PlayersPage = lazy(() => import("./pages/PlayersPage"));
const PlayerPage = lazy(() => import("./pages/PlayerPage"));
const ComparePage = lazy(() => import("./pages/ComparePage"));
const MatchesPage = lazy(() => import("./pages/MatchesPage"));
const MatchDetailPage = lazy(() => import("./pages/MatchDetailPage"));
const CoveragePage = lazy(() => import("./pages/CoveragePage"));

export default function App() {
  return (
    <Suspense fallback={<Loading label="Loading page" rows={4} />}>
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<HomePage />} />
          <Route path="players" element={<PlayersPage />} />
          <Route path="players/:playerId" element={<PlayerPage />} />
          <Route path="compare" element={<ComparePage />} />
          <Route path="matches" element={<MatchesPage />} />
          <Route path="matches/:matchId" element={<MatchDetailPage />} />
          <Route path="coverage" element={<CoveragePage />} />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </Suspense>
  );
}
