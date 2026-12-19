import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AppLayout } from "@/components/layout/AppLayout";
import { Toaster } from "@/components/ui/toaster";
import { OverviewPage } from "@/pages/OverviewPage";
import { SkillsPage } from "@/pages/SkillsPage";
import { SkillDetailPage } from "@/pages/SkillDetailPage";
import { ToolsPage } from "@/pages/ToolsPage";
import { ToolDetailPage } from "@/pages/ToolDetailPage";
import { ConversionsPage } from "@/pages/ConversionsPage";
import { InvocationsPage } from "@/pages/InvocationsPage";
import { MonitoringPage } from "@/pages/MonitoringPage";
import { SettingsPage } from "@/pages/SettingsPage";

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route element={<AppLayout />}>
          <Route index element={<OverviewPage />} />
          <Route path="skills" element={<SkillsPage />} />
          <Route path="skills/:skillId" element={<SkillDetailPage />} />
          <Route path="tools" element={<ToolsPage />} />
          <Route path="tools/:toolId" element={<ToolDetailPage />} />
          <Route path="conversions" element={<ConversionsPage />} />
          <Route path="invocations" element={<InvocationsPage />} />
          <Route path="monitoring" element={<MonitoringPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route
            path="*"
            element={
              <div className="flex min-h-[50vh] items-center justify-center">
                <div className="text-center">
                  <p className="text-sm font-medium">Page not found</p>
                  <p className="mt-1 text-xs text-muted-foreground">Check the address and try again.</p>
                </div>
              </div>
            }
          />
        </Route>
      </Routes>
      <Toaster />
    </BrowserRouter>
  );
}
