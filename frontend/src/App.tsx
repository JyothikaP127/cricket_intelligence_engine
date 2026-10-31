import { Suspense, lazy } from "react";
import { Route, Routes } from "react-router";

import RequireAuth from "./auth/RequireAuth";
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
const LoginPage = lazy(() => import("./pages/AuthPages").then((m) => ({ default: m.LoginPage })));
const RegisterPage = lazy(() =>
  import("./pages/AuthPages").then((m) => ({ default: m.RegisterPage })),
);
const ForgotPasswordPage = lazy(() =>
  import("./pages/AuthPages").then((m) => ({ default: m.ForgotPasswordPage })),
);
const ResetPasswordPage = lazy(() =>
  import("./pages/AuthPages").then((m) => ({ default: m.ResetPasswordPage })),
);
const AccountDeletedPage = lazy(() =>
  import("./pages/AuthPages").then((m) => ({ default: m.AccountDeletedPage })),
);
const AccountPage = lazy(() =>
  import("./pages/AccountPages").then((m) => ({ default: m.AccountPage })),
);
const FavoritesPage = lazy(() =>
  import("./pages/AccountPages").then((m) => ({ default: m.FavoritesPage })),
);
const SavedComparisonsPage = lazy(() =>
  import("./pages/AccountPages").then((m) => ({ default: m.SavedComparisonsPage })),
);
const SavedComparisonPage = lazy(() =>
  import("./pages/AccountPages").then((m) => ({ default: m.SavedComparisonPage })),
);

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
          <Route path="login" element={<LoginPage />} />
          <Route path="register" element={<RegisterPage />} />
          <Route path="forgot-password" element={<ForgotPasswordPage />} />
          <Route path="reset-password" element={<ResetPasswordPage />} />
          <Route path="account-deleted" element={<AccountDeletedPage />} />
          <Route
            path="account"
            element={
              <RequireAuth>
                <AccountPage />
              </RequireAuth>
            }
          />
          <Route
            path="favorites"
            element={
              <RequireAuth>
                <FavoritesPage />
              </RequireAuth>
            }
          />
          <Route
            path="saved"
            element={
              <RequireAuth>
                <SavedComparisonsPage />
              </RequireAuth>
            }
          />
          <Route
            path="saved/:comparisonId"
            element={
              <RequireAuth>
                <SavedComparisonPage />
              </RequireAuth>
            }
          />
          <Route path="*" element={<NotFoundPage />} />
        </Route>
      </Routes>
    </Suspense>
  );
}
