"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  Bell,
  Calendar,
  CheckCheck,
  LogOut,
  PanelLeftClose,
  PanelLeftOpen,
  RefreshCw,
  Search,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { api, formatTodayIst, getGreeting } from "@/lib/api";
import type { NotificationItem, Organization, Role, UserProfile } from "@/lib/types";
import { SyntraLogo, SyntraMark } from "./SyntraLogo";

export interface NavItem {
  id: string;
  label: string;
  icon: ReactNode;
  badge?: number;
}

export interface WorkspaceLink {
  id: string;
  label: string;
  dotColor: string;
}

interface DashboardShellProps {
  role: Role;
  user: UserProfile;
  organization: Organization | null;
  navItems: NavItem[];
  activeSection: string;
  onSelectSection: (sectionId: string) => void;
  workspaceLinks?: WorkspaceLink[];
  onSelectWorkspace?: (id: string) => void;
  searchQuery?: string;
  onSearchChange?: (value: string) => void;
  showSearch?: boolean;
  primaryAction?: { label: string; onClick: () => void };
  headerRight?: ReactNode;
  children: ReactNode;
}

const ROLE_BADGE_STYLES: Record<Role, string> = {
  admin: "bg-blue-50 text-blue-700 border-blue-200/80",
  manager: "bg-amber-50 text-amber-700 border-amber-200/80",
  employee: "bg-cyan-50 text-cyan-700 border-cyan-200/80",
};

export function DashboardShell({
  role,
  user,
  organization,
  navItems,
  activeSection,
  onSelectSection,
  workspaceLinks = [],
  onSelectWorkspace,
  searchQuery,
  onSearchChange,
  showSearch,
  primaryAction,
  headerRight,
  children,
}: DashboardShellProps) {
  const isSearchVisible = Boolean(onSearchChange && (showSearch ?? activeSection === "meetings"));
  const router = useRouter();
  const [collapsed, setCollapsed] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const [syncingNotifs, setSyncingNotifs] = useState(false);
  const [pushMessage, setPushMessage] = useState<string | null>(null);

  async function loadNotifications() {
    try {
      const res = await api.listNotifications();
      setNotifications(res.notifications);
      setUnreadCount(res.unread_count);
    } catch {
      // keep silent when offline/unauthenticated
    }
  }

  useEffect(() => {
    loadNotifications();
  }, []);

  async function handleSyncMeetings() {
    setSyncingNotifs(true);
    try {
      await api.syncMeetingNotifications();
      await loadNotifications();
    } catch {
      // ignore
    } finally {
      setSyncingNotifs(false);
    }
  }

  async function handleMarkAllRead() {
    try {
      await api.markAllNotificationsRead();
      await loadNotifications();
    } catch {
      // ignore
    }
  }

  async function handleEnableBrowserPush() {
    setPushMessage(null);
    if (typeof window === "undefined" || !("Notification" in window) || !("serviceWorker" in navigator)) {
      setPushMessage("Browser notifications are not supported on this device.");
      return;
    }
    try {
      const perm = await Notification.requestPermission();
      if (perm !== "granted") {
        setPushMessage("Notification permission was not granted.");
        return;
      }
      const keyRes = await api.getPushPublicKey();
      const reg = await navigator.serviceWorker.register("/sw.js");
      if (!keyRes.configured || !keyRes.public_key) {
        setPushMessage("Browser alerts allowed. VAPID keys are not configured on the server yet for background push.");
        return;
      }
      const sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: keyRes.public_key,
      });
      const jsonSub = sub.toJSON();
      await api.subscribePush(jsonSub.endpoint || "", (jsonSub.keys as Record<string, string>) || {});
      setPushMessage("Browser push notifications enabled.");
    } catch {
      setPushMessage("Could not enable browser push notifications.");
    }
  }

  const firstName = (user.name || user.google_email).split(/[\s@]/)[0];
  const initials = (user.name || user.google_email)
    .split(/\s+/)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase() || "")
    .join("");

  async function handleLogout() {
    setSigningOut(true);
    try {
      await api.logout();
    } catch {
      // redirect regardless
    }
    router.replace("/login");
  }

  return (
    <div className="min-h-screen flex bg-[#F5F6F8] text-slate-900">
      {/* Sidebar */}
      <aside
        className={`sticky top-0 h-screen bg-white border-r border-slate-200/80 flex flex-col transition-all duration-200 shrink-0 ${
          collapsed ? "w-[74px]" : "w-[248px]"
        }`}
      >
        <div
          className={`border-b border-slate-100 shrink-0 transition-all duration-200 ${
            collapsed
              ? "py-3 px-2 flex flex-col items-center justify-center gap-2"
              : "h-16 px-4 flex items-center justify-between"
          }`}
        >
          <Link
            href="/"
            title="Syntra"
            className="flex items-center justify-center shrink-0"
          >
            {collapsed ? <SyntraMark size={22} /> : <SyntraLogo size={24} />}
          </Link>
          <button
            type="button"
            onClick={() => setCollapsed((c) => !c)}
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="p-1.5 rounded-lg text-slate-400 hover:text-slate-700 hover:bg-slate-100 transition-colors shrink-0"
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
          </button>
        </div>

        {primaryAction && !collapsed && (
          <div className="px-4 pt-4">
            <button
              type="button"
              onClick={primaryAction.onClick}
              className="w-full h-9 rounded-full border border-slate-200 bg-white hover:bg-slate-50 text-xs font-medium text-slate-800 flex items-center justify-center gap-2 transition-colors shadow-[0_1px_2px_rgba(0,0,0,0.03)]"
            >
              <span>+</span>
              <span>{primaryAction.label}</span>
            </button>
          </div>
        )}

        <nav className="flex-1 overflow-y-auto px-3 py-5 space-y-6">
          <div>
            {!collapsed && (
              <div className="px-3 mb-2 text-[10px] font-semibold tracking-wider uppercase text-slate-400">
                General
              </div>
            )}
            <ul className="space-y-1">
              {navItems.map((item) => {
                const active = activeSection === item.id;
                return (
                  <li key={item.id}>
                    <button
                      type="button"
                      onClick={() => onSelectSection(item.id)}
                      title={collapsed ? item.label : undefined}
                      className={`w-full flex items-center rounded-xl text-[13px] font-medium transition-colors ${
                        collapsed ? "justify-center px-0 py-2.5" : "justify-between px-3 py-2"
                      } ${
                        active
                          ? "bg-[#EFF1F5] text-slate-950"
                          : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                      }`}
                    >
                      <span className={`flex items-center min-w-0 ${collapsed ? "justify-center" : "gap-2.5"}`}>
                        <span className={`shrink-0 ${active ? "text-slate-900" : "text-slate-400"}`}>
                          {item.icon}
                        </span>
                        {!collapsed && <span className="truncate">{item.label}</span>}
                      </span>
                      {!collapsed && item.badge !== undefined && item.badge > 0 && (
                        <span className="text-[11px] font-semibold text-slate-500 tabular-nums">
                          {item.badge}
                        </span>
                      )}
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>

          {!collapsed && workspaceLinks.length > 0 && (
            <div>
              <div className="px-3 mb-2 text-[10px] font-semibold tracking-wider uppercase text-slate-400">
                Workspace
              </div>
              <ul className="space-y-1">
                {workspaceLinks.map((ws) => (
                  <li key={ws.id}>
                    <button
                      type="button"
                      onClick={() => onSelectWorkspace?.(ws.id)}
                      className="w-full flex items-center gap-2.5 px-3 py-2 rounded-xl text-[13px] text-slate-600 hover:bg-slate-50 hover:text-slate-900 transition-colors"
                    >
                      <span
                        className="h-2 w-2 rounded-full shrink-0"
                        style={{ backgroundColor: ws.dotColor }}
                      />
                      <span className="truncate">{ws.label}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </nav>

        <div className="p-3 border-t border-slate-100">
          {!collapsed && (role === "admin" ? Boolean(organization) : true) && (
            <div className="px-3 py-2 mb-1 rounded-xl bg-slate-50 border border-slate-100">
              <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">
                {role === "admin" ? "Organization" : role === "manager" ? "Workspace" : "Team"}
              </div>
              <div className="text-xs font-medium text-slate-800 truncate mt-0.5">
                {role === "admin"
                  ? organization?.organization_name
                  : role === "manager"
                  ? workspaceLinks.length === 1
                    ? workspaceLinks[0].label
                    : workspaceLinks.length > 1
                    ? `${workspaceLinks.length} Assigned Teams`
                    : "No teams assigned"
                  : workspaceLinks[0]?.label || "No team assigned"}
              </div>
            </div>
          )}
          <button
            type="button"
            onClick={handleLogout}
            disabled={signingOut}
            title={collapsed ? "Sign out" : undefined}
            className={`w-full flex items-center rounded-xl text-[13px] font-medium text-slate-500 hover:bg-red-50 hover:text-red-600 transition-colors ${
              collapsed ? "justify-center px-0 py-2.5" : "gap-2.5 px-3 py-2"
            }`}
          >
            <LogOut className="w-4 h-4 shrink-0" />
            {!collapsed && <span>{signingOut ? "Signing out…" : "Sign out"}</span>}
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 min-w-0 flex flex-col">
        {/* Top bar */}
        <header className="sticky top-0 z-20 h-16 bg-white/85 backdrop-blur-md border-b border-slate-200/70 px-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3 text-[13px] text-slate-600">
            <Calendar className="w-4 h-4 text-slate-400" />
            <span className="font-medium text-slate-800">{formatTodayIst()}</span>
            <span className="hidden sm:inline text-slate-300">|</span>
            <span className="hidden sm:inline text-xs text-slate-500">Asia/Kolkata (IST)</span>
          </div>

          <div className="flex items-center gap-3">
            {isSearchVisible && (
              <div className="hidden md:flex items-center gap-2 h-9 px-3 rounded-xl bg-slate-100/80 border border-transparent focus-within:border-slate-300 focus-within:bg-white transition-colors">
                <Search className="w-3.5 h-3.5 text-slate-400" />
                <input
                  type="text"
                  value={searchQuery || ""}
                  onChange={(e) => onSearchChange?.(e.target.value)}
                  placeholder="Search meetings…"
                  className="bg-transparent text-xs text-slate-800 placeholder:text-slate-400 outline-none w-44"
                />
              </div>
            )}

            <span
              className={`inline-flex items-center px-2.5 py-1 rounded-full border text-[11px] font-semibold uppercase tracking-wide ${ROLE_BADGE_STYLES[role]}`}
            >
              {role}
            </span>

            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setNotifOpen((open) => !open);
                  if (!notifOpen) loadNotifications();
                }}
                className="relative h-9 w-9 rounded-xl hover:bg-slate-100 flex items-center justify-center text-slate-500 transition-colors"
                aria-label="Notifications"
              >
                <Bell className="w-4 h-4" />
                {unreadCount > 0 && (
                  <span className="absolute top-1 right-1 h-4 min-w-[16px] px-1 rounded-full bg-blue-600 text-white text-[10px] font-bold flex items-center justify-center">
                    {unreadCount}
                  </span>
                )}
              </button>

              {notifOpen && (
                <div className="absolute right-0 mt-2 w-80 sm:w-96 rounded-2xl bg-white border border-slate-200 shadow-2xl z-50 overflow-hidden">
                  <div className="px-4 py-3 border-b border-slate-100 flex items-center justify-between">
                    <span className="text-xs font-semibold text-slate-900">Notifications</span>
                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={handleSyncMeetings}
                        disabled={syncingNotifs}
                        className="text-[11px] font-medium text-blue-600 hover:underline inline-flex items-center gap-1"
                      >
                        <RefreshCw className={`w-3 h-3 ${syncingNotifs ? "animate-spin" : ""}`} />
                        Sync Calendar
                      </button>
                      {unreadCount > 0 && (
                        <button
                          type="button"
                          onClick={handleMarkAllRead}
                          className="text-[11px] text-slate-500 hover:text-slate-900"
                          title="Mark all read"
                        >
                          <CheckCheck className="w-3.5 h-3.5" />
                        </button>
                      )}
                    </div>
                  </div>

                  <div className="max-h-72 overflow-y-auto divide-y divide-slate-100">
                    {notifications.length === 0 ? (
                      <div className="p-6 text-center text-xs text-slate-500">
                        No notifications yet. Click <strong>Sync Calendar</strong> to check upcoming meetings.
                      </div>
                    ) : (
                      notifications.map((n) => (
                        <button
                          key={n.notification_id}
                          type="button"
                          onClick={async () => {
                            if (!n.read_status) {
                              await api.markNotificationRead(n.notification_id);
                              await loadNotifications();
                            }
                          }}
                          className={`w-full text-left px-4 py-3 hover:bg-slate-50 transition-colors ${
                            n.read_status ? "opacity-65" : "bg-blue-50/35"
                          }`}
                        >
                          <div className="text-xs font-semibold text-slate-900">{n.title}</div>
                          <div className="text-[11px] text-slate-500 mt-0.5">{n.message}</div>
                        </button>
                      ))
                    )}
                  </div>

                  <div className="px-4 py-2.5 border-t border-slate-100 bg-slate-50 flex flex-col gap-1">
                    <button
                      type="button"
                      onClick={handleEnableBrowserPush}
                      className="text-[11px] font-semibold text-slate-700 hover:text-blue-700 text-left"
                    >
                      Enable browser alerts
                    </button>
                    {pushMessage && (
                      <span className="text-[10px] text-slate-500">{pushMessage}</span>
                    )}
                  </div>
                </div>
              )}
            </div>

            <div className="flex items-center gap-2.5 pl-2 border-l border-slate-200">
              {user.picture ? (
                <img
                  src={user.picture}
                  alt={user.name}
                  className="h-8 w-8 rounded-full object-cover border border-slate-200"
                />
              ) : (
                <span className="h-8 w-8 rounded-full bg-slate-900 text-white text-xs font-semibold flex items-center justify-center">
                  {initials || "U"}
                </span>
              )}
              <div className="hidden sm:block leading-tight">
                <div className="text-xs font-semibold text-slate-900">{user.name}</div>
                <div className="text-[11px] text-slate-500 max-w-[150px] truncate">
                  {user.google_email}
                </div>
              </div>
            </div>
          </div>
        </header>

        {/* Page body */}
        <main className="flex-1 p-6 lg:p-8 max-w-[1380px] w-full mx-auto">
          <div className="flex flex-wrap items-end justify-between gap-4 mb-6">
            <h1 className="text-[32px] lg:text-[36px] font-semibold tracking-tight leading-tight">
              <span className="text-slate-400 font-normal">{getGreeting()}, </span>
              <span className="text-slate-900">{firstName}</span>
            </h1>
            {headerRight}
          </div>

          {children}
        </main>
      </div>
    </div>
  );
}
