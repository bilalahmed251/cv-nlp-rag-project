"use client";

import {
  LayoutDashboard,
  Camera,
  ScanEye,
  ClipboardCheck,
  FileText,
  Bot,
  Workflow,
  Settings,
  ShieldCheck,
  LogOut,
} from "lucide-react";

export type TabId =
  | "overview"
  | "monitoring"
  | "analyze"
  | "reviews"
  | "rag"
  | "assistant"
  | "automations"
  | "settings";

interface SidebarProps {
  activeTab: TabId;
  onTabChange: (tab: TabId) => void;
  onLogout: () => void;
}

const navigation = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "monitoring", label: "Live Monitoring", icon: Camera },
  { id: "analyze", label: "AI Analysis", icon: ScanEye },
  { id: "reviews", label: "Review Queue", icon: ClipboardCheck },
  { id: "rag", label: "Safety Policies", icon: FileText },
  { id: "assistant", label: "AI Assistant", icon: Bot },
  { id: "automations", label: "Automations", icon: Workflow },
  { id: "settings", label: "Settings", icon: Settings },
] as const;

export default function Sidebar({
  activeTab,
  onTabChange,
  onLogout,
}: SidebarProps) {
  return (
    <aside className="flex h-screen w-64 flex-col border-r border-slate-800 bg-[#0b1220] px-4 py-6 text-slate-300">
      <div className="mb-10 flex items-center gap-3 px-2">
        <div className="rounded-xl bg-cyan-500/15 p-2 text-cyan-400">
          <ShieldCheck size={25} />
        </div>
        <div>
          <h1 className="text-lg font-bold text-white">SafetyOps AI</h1>
          <p className="text-xs text-slate-500">Compliance Platform</p>
        </div>
      </div>

      <p className="mb-3 px-3 text-xs font-semibold uppercase tracking-wider text-slate-500">
        Workspace
      </p>

      <nav className="flex-1 space-y-1">
        {navigation.map((item) => {
          const Icon = item.icon;
          const isActive = activeTab === item.id;

          return (
            <button
              key={item.id}
              onClick={() => onTabChange(item.id)}
              className={`flex w-full items-center gap-3 rounded-lg px-3 py-3 text-sm font-medium transition ${
                isActive
                  ? "bg-cyan-500/10 text-cyan-400"
                  : "text-slate-400 hover:bg-slate-800 hover:text-white"
              }`}
            >
              <Icon size={19} />
              {item.label}
            </button>
          );
        })}
      </nav>

      <button
        onClick={onLogout}
        className="flex items-center gap-3 rounded-lg px-3 py-3 text-sm text-slate-400 transition hover:bg-red-500/10 hover:text-red-400"
      >
        <LogOut size={19} />
        Sign Out
      </button>
    </aside>
  );
}
