import "@fontsource-variable/schibsted-grotesk";
import "./styles.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router";
import { Layout } from "./layout";
import { AccountPage } from "./pages/account";
import { DocumentsPage } from "./pages/documents";
import { JoinPage, SignInPage, SignUpPage } from "./pages/entry";
import { NewTeamPage } from "./pages/new-team";
import { RunPage } from "./pages/run";
import { RunsPage, WaitingPage } from "./pages/runs";
import { TeamPage } from "./pages/team";
import { OpenWorkspace, SignedIn } from "./session";
import { applyTheme } from "./theme";

applyTheme();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/sign-in" element={<SignInPage />} />
        <Route path="/sign-up" element={<SignUpPage />} />
        <Route path="/join/:code" element={<JoinPage />} />
        <Route path="/" element={<SignedIn children={<OpenWorkspace />} />} />
        <Route path="/w/:workspaceId" element={<SignedIn children={<Layout />} />}>
          <Route index element={<RunsPage />} />
          <Route path="waiting" element={<WaitingPage />} />
          <Route path="runs/:runId" element={<RunPage />} />
          <Route path="documents" element={<DocumentsPage />} />
          <Route path="team" element={<TeamPage />} />
          <Route path="account" element={<AccountPage />} />
          <Route path="new-team" element={<NewTeamPage />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  </StrictMode>,
);
