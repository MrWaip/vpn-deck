import {
  ButtonItem,
  DialogBody,
  DialogButton,
  DialogButtonPrimary,
  DialogFooter,
  DialogHeader,
  DropdownItem,
  Field,
  ModalRoot,
  PanelSection,
  PanelSectionRow,
  showModal,
  staticClasses,
  TextField,
  ToggleField,
} from "@decky/ui";
import {
  callable,
  definePlugin,
  FileSelectionType,
  openFilePicker,
  toaster,
} from "@decky/api";
import { useState, useEffect, useCallback, useMemo, useRef, ReactNode } from "react";
import { FaNetworkWired, FaQrcode } from "react-icons/fa";
import qrcode from "qrcode-generator";

interface VPNError {
  timestamp: number;
  operation: string;
  error_type: string;
  message: string;
  details: Record<string, any>;
}

// Mirrors py_modules/vpn_deck/models.py (ConfigKind, ConnectionStatus, ...).
type ConfigKind = "awg" | "vless" | "hysteria2" | "singbox" | "subscription";

interface ConfigInfo {
  name: string;
  kind: ConfigKind;
  label: string; // e.g. "AWG", "VLESS REALITY"
  interface: string;
  active: boolean;
  managed_by: string;
  server: string | null; // subscription: picked server
  server_latency_ms: number | null; // subscription: last measured ping for picked server
}

interface SubscriptionServerItem {
  name: string;
  latency_ms: number | null;
  tested: boolean;
  favorite: boolean;
}

interface SubscriptionServersResponse extends RpcResult {
  servers?: string[];
  items?: SubscriptionServerItem[];
  current?: string | null;
  checked_at?: number | null;
  sort_by?: "speed" | "original";
  fastest?: string | null;
}

interface ExitInfo {
  ip: string;
  country: string | null;
  checked_at: number;
}

interface ConnectionStatus {
  name: string;
  kind: ConfigKind;
  interface: string;
  addresses: string[];
  latest_handshake: number | null; // unix time, AWG only
  rx_bytes_per_sec: number | null;
  tx_bytes_per_sec: number | null;
  exit: ExitInfo | null;
}

interface RpcResult {
  success: boolean;
  error: string | null;
}

interface ImportInspection extends RpcResult {
  kind?: ConfigKind;
  label?: string;
  mtu?: number | null;
  mtu_warning?: boolean;
  warnings?: string[];
  servers?: string[]; // subscription only
}

interface ImportResult extends RpcResult {
  kind?: ConfigKind;
  warnings?: string[];
}

interface PluginSettings {
  restore_on_boot: boolean;
  vless_dns_server: string;
  vless_ipv4_only: boolean;
  auto_update: boolean;
}

interface UpdateInfo extends RpcResult {
  current_version: string;
  latest_version: string | null;
  update_available: boolean;
  download_url: string | null;
  release_url: string | null;
  notes: string;
  checked_at: number;
}

interface InstallUpdateResult extends RpcResult {
  version: string | null;
  restarting: boolean;
}

interface VPNOpResult {
  success: boolean;
  error: string | null;
  interface: string;
}

const listConfigsWithStatus = callable<[], ConfigInfo[]>(
  "list_configs_with_status",
);
const vpnStartConfig = callable<[{ config_name: string }], VPNOpResult>(
  "vpn_start_config",
);
const vpnStopConfig = callable<[{ config_name: string }], VPNOpResult>(
  "vpn_stop_config",
);
const getConnectionStatus = callable<[], ConnectionStatus | null>("get_connection_status");
const inspectImport = callable<[string], ImportInspection>("inspect_import");
const inspectText = callable<[string], ImportInspection>("inspect_text");
const importText = callable<[string, string, number | null, string | null], ImportResult>("import_text");
const importVpnConfig = callable<[string, string, number | null, string | null], ImportResult>(
  "import_vpn_config",
);
const getSubscriptionServers = callable<
  [string] | [{ name: string; refresh?: boolean }],
  SubscriptionServersResponse
>("get_subscription_servers");
const pingSubscriptionServers = callable<
  [{ name: string; refresh?: boolean }],
  SubscriptionServersResponse
>("ping_subscription_servers");
const setSubscriptionPrefs = callable<
  [{ name: string; sort_by?: "speed" | "original"; toggle_favorite?: string }],
  SubscriptionServersResponse
>("set_subscription_prefs");
const setSubscriptionServer = callable<[string, string], RpcResult>("set_subscription_server");
const getSettings = callable<[], PluginSettings>("get_settings");
const setSetting = callable<[string, PluginSettings[keyof PluginSettings]], RpcResult>("set_setting");
const checkForUpdates = callable<[boolean], UpdateInfo>("check_for_updates");
const installUpdate = callable<[], InstallUpdateResult>("install_update");
const getErrors = callable<[], VPNError[]>("get_errors");
const clearErrors = callable<[], boolean>("clear_errors");

interface DeleteConfigResult {
  success: boolean;
  config_name: string | null;
  error?: string | null;
}
const deleteVpnConfig = callable<[{ name: string }] | [string], DeleteConfigResult>(
  "delete_vpn_config"
);

interface SymlinkRepairItem {
  name: string;
  interface: string;
  ok: boolean;
  action: "none" | "created" | "replaced" | "error";
  error: string | null;
}
interface SymlinkRepairResult {
  total: number;
  repaired: number;
  results: SymlinkRepairItem[];
}
const repairSymlinks = callable<[], SymlinkRepairResult>("repair_symlinks");

interface LanImportedItem {
  name: string;
  kind: string;
  label: string;
  at: number;
}

interface LanImportStatus extends RpcResult {
  active: boolean;
  url: string | null;
  host: string | null;
  port: number | null;
  token: string | null;
  vpn_active: boolean;
  active_config: string | null;
  imported: LanImportedItem[];
  expires_in: number;
}

const startLanImport = callable<[], LanImportStatus>("start_lan_import");
const getLanImportStatus = callable<[], LanImportStatus>("get_lan_import_status");
const stopLanImport = callable<[], RpcResult>("stop_lan_import");

interface DiagnosticsProbe {
  name: string;
  kind: "ping" | "http" | "trace";
  target: string;
  ok: boolean;
  detail: string;
  latency_ms: number | null;
}
const diagnoseConnectivity = callable<[], DiagnosticsProbe[]>("diagnose_connectivity");

// Config name validation: matches awg-quick and config_manager (interface = vd-<name>, max 15 chars)
const CONFIG_NAME_MAX_LEN = 12; // 3 ("vd-" prefix) + 12 = 15
const CONFIG_NAME_REGEX = /^[a-zA-Z0-9_=+.-]+$/;

const STACK = { display: "flex", flexDirection: "column", gap: "12px" } as const;
const TEXT = { fontSize: "13px" } as const;
const HINT = { marginTop: "6px", fontSize: "12px", color: "#8b929a" } as const;
const COLOR_ERROR = "#f87171";
const COLOR_WARNING = "#fbbf24";
const COLOR_OK = "#4ade80";

type LatencyTier = {
  color: string;
  label: string;
  shortLabel: string;
};

function latencyTier(ms: number): LatencyTier {
  if (ms < 150) return { color: COLOR_OK, label: "Fast", shortLabel: "fast" };
  if (ms < 300) return { color: COLOR_WARNING, label: "Medium", shortLabel: "medium" };
  return { color: COLOR_ERROR, label: "Slow", shortLabel: "slow" };
}

function latencyColor(ms: number | null, tested: boolean): string {
  if (!tested) return "#8b929a";
  if (ms === null) return COLOR_ERROR;
  return latencyTier(ms).color;
}

function formatLatency(ms: number | null, tested: boolean): string {
  if (!tested) return "Not tested";
  if (ms === null) return "Unreachable";
  return `● ${latencyTier(ms).label} · ${ms} ms`;
}

function formatLatencyShort(ms: number): string {
  return `${latencyTier(ms).shortLabel} · ${ms} ms`;
}

/**
 * Modal footer with buttons in a row, primary action first (as in Steam's own
 * dialogs). DialogFooter alone stacks full-width buttons with no gap.
 */
function ModalActions({
  primary,
  onPrimary,
  primaryDisabled,
  onCancel,
  cancelLabel = "Cancel",
}: {
  primary?: string;
  onPrimary?: () => void;
  primaryDisabled?: boolean;
  onCancel?: () => void;
  cancelLabel?: string;
}) {
  return (
    <DialogFooter>
      <div style={{ display: "flex", gap: "8px" }}>
        {primary && (
          <DialogButtonPrimary style={{ flex: 1 }} onClick={onPrimary} disabled={primaryDisabled}>
            {primary}
          </DialogButtonPrimary>
        )}
        <DialogButton style={{ flex: 1 }} onClick={onCancel}>
          {cancelLabel}
        </DialogButton>
      </div>
    </DialogFooter>
  );
}

const RECOMMENDED_AWG_MTU = 1280; // keep in sync with defaults.RECOMMENDED_AWG_MTU
const IMPORT_EXTENSIONS = ["conf", "txt", "vpn", "json"];

function formatTimestamp(timestamp: number): string {
  return new Date(timestamp * 1000).toLocaleString();
}

function formatSpeed(bytesPerSec: number | null): string {
  if (bytesPerSec === null) return "—";
  const units = ["B/s", "KB/s", "MB/s", "GB/s"];
  let value = bytesPerSec;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit++;
  }
  return `${value.toFixed(unit === 0 ? 0 : 1)} ${units[unit]}`;
}

function formatAgo(unixTime: number | null): string {
  if (unixTime === null) return "never";
  const sec = Math.max(0, Math.round(Date.now() / 1000 - unixTime));
  if (sec < 60) return `${sec}s ago`;
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
  return `${Math.floor(sec / 3600)}h ago`;
}

/** "NL" -> 🇳🇱 */
function countryFlag(code: string | null): string {
  if (!code || !/^[A-Z]{2}$/.test(code)) return "";
  return String.fromCodePoint(...[...code].map((c) => 0x1f1e6 + c.charCodeAt(0) - 65));
}

/** Config name suggested from a file name: extension dropped, cut to the limit. */
function nameFromFile(path: string): string {
  const base = path.split("/").pop() ?? "";
  return base.replace(/\.(conf|txt|vpn|json)$/i, "").slice(0, CONFIG_NAME_MAX_LEN);
}

const DEFAULT_NAMES: Record<ConfigKind, string> = {
  awg: "awg",
  vless: "vless",
  hysteria2: "hy2",
  singbox: "singbox",
  subscription: "sub",
};

/** `base`, or `base2`, `base3`… if taken. */
function uniqueName(base: string, taken: string[]): string {
  if (!taken.includes(base)) return base;
  for (let i = 2; ; i++) {
    const candidate = `${base.slice(0, CONFIG_NAME_MAX_LEN - String(i).length)}${i}`;
    if (!taken.includes(candidate)) return candidate;
  }
}

/** Where the config comes from: text in the field, or a picked file. */
type ImportSource = { kind: "text"; text: string } | { kind: "file"; path: string };

function validateConfigName(name: string): { valid: boolean; error?: string } {
  const trimmed = name.trim();
  if (!trimmed) {
    return { valid: false, error: "Enter a config name" };
  }
  if (trimmed.length > CONFIG_NAME_MAX_LEN) {
    return {
      valid: false,
      error: `Max ${CONFIG_NAME_MAX_LEN} characters (interface name limit)`,
    };
  }
  if (!CONFIG_NAME_REGEX.test(trimmed)) {
    return {
      valid: false,
      error: "Only letters, digits, and _ = + . - are allowed",
    };
  }
  return { valid: true };
}

function QrCodeSvg({ value, size = 188 }: { value: string; size?: number }) {
  const { total, cells } = useMemo(() => {
    const qr = qrcode(0, "M");
    qr.addData(value);
    qr.make();
    const count = qr.getModuleCount();
    const margin = 2;
    const rects: ReactNode[] = [];

    for (let row = 0; row < count; row++) {
      for (let col = 0; col < count; col++) {
        if (!qr.isDark(row, col)) continue;
        rects.push(<rect key={`${row}-${col}`} x={col} y={row} width={1} height={1} fill="#0e141b" />);
      }
    }

    return { total: count + margin * 2, cells: rects };
  }, [value]);

  const margin = 2;
  return (
    <svg
      width={size}
      height={size}
      viewBox={`${-margin} ${-margin} ${total} ${total}`}
      shapeRendering="crispEdges"
      style={{ display: "block", background: "#ffffff", borderRadius: "10px", flexShrink: 0 }}
    >
      <rect x={-margin} y={-margin} width={total} height={total} fill="#ffffff" />
      {cells}
    </svg>
  );
}

function QrImportModal({
  closeModal,
  onSuccess,
}: {
  closeModal?: () => void;
  onSuccess: () => void;
}) {
  const [session, setSession] = useState<LanImportStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [expired, setExpired] = useState(false);
  const [stoppingVpn, setStoppingVpn] = useState(false);
  const [restartNonce, setRestartNonce] = useState(0);
  const seenCountRef = useRef(0);
  const aliveRef = useRef(true);

  useEffect(() => {
    aliveRef.current = true;
    let activeEffect = true;
    let pollTimer: ReturnType<typeof setInterval> | undefined;

    const clearPoll = () => {
      if (pollTimer !== undefined) {
        clearInterval(pollTimer);
        pollTimer = undefined;
      }
    };

    const begin = async () => {
      setError(null);
      setExpired(false);
      setSession(null);
      try {
        const started = await startLanImport();
        if (!activeEffect) {
          stopLanImport().catch((e) => console.error("Failed to stop LAN import after close:", e));
          return;
        }
        if (!started.success) {
          setError(started.error ?? "Failed to start import server");
          return;
        }
        seenCountRef.current = started.imported.length;
        setSession(started);

        pollTimer = setInterval(async () => {
          try {
            const current = await getLanImportStatus();
            if (!activeEffect) return;
            setSession(current);
            if (current.imported.length > seenCountRef.current) {
              const latest = current.imported[current.imported.length - 1];
              seenCountRef.current = current.imported.length;
              toaster.toast({ title: "Config received", body: latest.name });
              onSuccess();
            }
            if (!current.active) {
              clearPoll();
              setExpired(true);
            }
          } catch (e) {
            console.error("LAN import poll failed:", e);
          }
        }, 1500);
      } catch (e) {
        if (activeEffect) setError(String(e));
      }
    };

    begin();
    return () => {
      aliveRef.current = false;
      activeEffect = false;
      clearPoll();
      stopLanImport().catch((e) => console.error("Failed to stop LAN import:", e));
    };
  }, [onSuccess, restartNonce]);

  const turnOffVpn = async () => {
    if (!session?.active_config) return;
    setStoppingVpn(true);
    try {
      const res = await vpnStopConfig({ config_name: session.active_config });
      if (!aliveRef.current) return;
      if (!res.success) {
        toaster.toast({ title: "Error", body: res.error ?? "Failed to turn off VPN" });
        return;
      }
      toaster.toast({ title: "VPN turned off", body: session.active_config });
      const refreshed = await getLanImportStatus();
      if (!aliveRef.current) return;
      setSession(refreshed);
      onSuccess();
    } catch (e) {
      if (aliveRef.current) {
        toaster.toast({ title: "Error", body: String(e) });
      }
    } finally {
      if (aliveRef.current) setStoppingVpn(false);
    }
  };

  const importedItems = session?.imported ?? [];
  const hasUrl = Boolean(session?.active && session.url);

  return (
    <ModalRoot onCancel={closeModal} closeModal={closeModal}>
      <DialogHeader>Import from Phone or PC</DialogHeader>
      <DialogBody>
        <div style={STACK}>
          <div
            style={{
              ...TEXT,
              padding: "10px 12px",
              borderRadius: "8px",
              backgroundColor: "rgba(26, 159, 255, 0.14)",
              border: "1px solid rgba(26, 159, 255, 0.35)",
              color: "#cfe9ff",
            }}
          >
            Works only on the same local Wi-Fi network without VPN enabled.
          </div>

          {session?.vpn_active && (
            <div
              style={{
                padding: "10px 12px",
                borderRadius: "8px",
                backgroundColor: "rgba(251, 191, 36, 0.12)",
                border: "1px solid rgba(251, 191, 36, 0.4)",
                display: "flex",
                flexDirection: "column",
                gap: "8px",
              }}
            >
              <div style={{ ...TEXT, color: COLOR_WARNING }}>
                ⚠ VPN ("{session.active_config}") is currently active — your phone may not reach this link.
              </div>
              <DialogButton onClick={turnOffVpn} disabled={stoppingVpn}>
                {stoppingVpn ? "Turning off…" : "Turn off VPN"}
              </DialogButton>
            </div>
          )}

          {error && <div style={{ ...TEXT, color: COLOR_ERROR }}>{error}</div>}
          {!error && expired && (
            <div style={{ display: "flex", flexDirection: "column", gap: "8px" }}>
              <div style={HINT}>Import session timed out (5 min idle).</div>
              <DialogButtonPrimary onClick={() => setRestartNonce((n) => n + 1)}>
                Start again
              </DialogButtonPrimary>
            </div>
          )}
          {!error && !expired && !hasUrl && <div style={HINT}>Starting local page…</div>}

          {hasUrl && session?.url && (
            <div style={{ display: "flex", gap: "16px", alignItems: "center" }}>
              <QrCodeSvg value={session.url} size={172} />
              <div style={{ display: "flex", flexDirection: "column", gap: "8px", minWidth: 0 }}>
                <div style={TEXT}>
                  1. Scan the QR code with your phone or open the link on your PC:
                </div>
                <div
                  style={{
                    fontFamily: "monospace",
                    fontSize: "15px",
                    fontWeight: "bold",
                    padding: "8px 10px",
                    borderRadius: "6px",
                    backgroundColor: "rgba(255, 255, 255, 0.08)",
                    wordBreak: "break-all",
                  }}
                >
                  {session.url}
                </div>
                <div style={HINT}>
                  2. Paste vless://, hy2://, subscription URL, vpn://, or pick a file — the config appears automatically.
                </div>
              </div>
            </div>
          )}

          {importedItems.length > 0 && (
            <div
              style={{
                padding: "10px 12px",
                borderRadius: "8px",
                backgroundColor: "rgba(74, 222, 128, 0.12)",
                border: "1px solid rgba(74, 222, 128, 0.35)",
                display: "flex",
                flexDirection: "column",
                gap: "4px",
              }}
            >
              {importedItems.map((item) => (
                <div key={`${item.name}-${item.at}`} style={{ ...TEXT, color: "#bbf7d0" }}>
                  ✓ Config received: <strong>{item.name}</strong>
                  {item.label ? ` (${item.label})` : ""}
                </div>
              ))}
            </div>
          )}
        </div>
      </DialogBody>
      <ModalActions onCancel={closeModal} cancelLabel="Done" />
    </ModalRoot>
  );
}

function ImportConfigModal({
  existingNames,
  closeModal,
  onSuccess,
}: {
  existingNames: string[];
  closeModal?: () => void;
  onSuccess: () => void;
}) {
  const [text, setText] = useState("");
  const [source, setSource] = useState<ImportSource | null>(null);
  const [name, setName] = useState("");
  const [nameTouched, setNameTouched] = useState(false);
  const [inspection, setInspection] = useState<ImportInspection | null>(null);
  const [checking, setChecking] = useState(false);
  const [fixMtu, setFixMtu] = useState(true);
  const [server, setServer] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const applyInspection = (inspected: ImportInspection, suggested: string) => {
    setInspection(inspected);
    setServer(inspected.servers?.[0] ?? null);
    if (!nameTouched) setName(uniqueName(suggested, existingNames));
  };

  // Typed/pasted text is checked once the user stops typing.
  useEffect(() => {
    if (source?.kind === "file" || !text.trim()) {
      if (source?.kind !== "file") setInspection(null);
      return;
    }
    let cancelled = false; // a newer edit superseded this check
    const timer = setTimeout(async () => {
      setChecking(true);
      try {
        const inspected = await inspectText(text);
        if (cancelled) return;
        setSource({ kind: "text", text });
        applyInspection(inspected, DEFAULT_NAMES[inspected.kind ?? "awg"]);
      } finally {
        if (!cancelled) setChecking(false);
      }
    }, 600);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [text]);

  const handlePickFile = async () => {
    try {
      const res = await openFilePicker(
        FileSelectionType.FILE,
        "/home/deck/Downloads",
        true,
        true,
        undefined,
        IMPORT_EXTENSIONS,
      );
      setText("");
      setSource({ kind: "file", path: res.realpath });
      setChecking(true);
      applyInspection(await inspectImport(res.realpath), nameFromFile(res.realpath));
    } catch (e) {
      console.error(e);
    } finally {
      setChecking(false);
    }
  };

  const handleImport = async () => {
    if (!source) return;
    const validation = validateConfigName(name);
    if (!validation.valid) {
      toaster.toast({ title: "Error", body: validation.error ?? "Invalid config name" });
      return;
    }
    const trimmedName = name.trim();
    const mtu = inspection?.mtu_warning && fixMtu ? RECOMMENDED_AWG_MTU : null;
    setLoading(true);
    try {
      const result =
        source.kind === "text"
          ? await importText(trimmedName, source.text, mtu, server)
          : await importVpnConfig(trimmedName, source.path, mtu, server);
      if (!result.success) {
        toaster.toast({ title: "Import error", body: result.error ?? "Unknown error" });
        return;
      }
      toaster.toast({ title: "Config imported", body: trimmedName });
      for (const warning of result.warnings ?? []) {
        toaster.toast({ title: "Warning", body: warning });
      }
      onSuccess();
      closeModal?.();
    } catch (e) {
      toaster.toast({ title: "Error", body: String(e) });
    } finally {
      setLoading(false);
    }
  };

  const sourceName = source?.kind === "file" ? source.path.split("/").pop() : "Link";
  const canImport = !loading && !checking && !!inspection?.success;

  return (
    <ModalRoot onCancel={closeModal} closeModal={closeModal}>
      <DialogHeader>Import Config</DialogHeader>
      <DialogBody>
        <div style={STACK}>
          <TextField
            label="Share link or subscription URL"
            description="vpn://, vless://, hy2://, https://… subscription, or sing-box JSON"
            value={text}
            onChange={(e) => {
              setText(e.target.value);
              if (source?.kind === "file") setSource(null);
            }}
            disabled={loading}
          />
          <div>
            <DialogButton onClick={handlePickFile} disabled={loading}>
              {source?.kind === "file" ? "Choose another file" : "…or choose a file"}
            </DialogButton>
            <div style={HINT}>.conf, .txt with link, or .json — e.g. from Downloads</div>
          </div>
          {checking && <div style={HINT}>Checking…</div>}
          {inspection && !inspection.success && (
            <div style={{ ...TEXT, color: COLOR_ERROR }}>
              {sourceName}: {inspection.error}
            </div>
          )}
          {inspection?.success && (
            <>
              <div style={TEXT}>
                {sourceName} — {inspection.label}
              </div>
              <TextField
                label="Config name"
                value={name}
                onChange={(e) => {
                  setName(e.target.value);
                  setNameTouched(true);
                }}
                description="up to 12 characters: a-z, 0-9, _ = + . -"
              />
              {(inspection.servers?.length ?? 0) > 0 && (
                <ButtonItem
                  layout="below"
                  description="Can be changed later in the config list"
                  onClick={() =>
                    showModal(
                      <ServerPickerModal
                        load={async () => ({ success: true, error: null, servers: inspection.servers ?? [] })}
                        current={server}
                        onPick={async (s) => {
                          setServer(s);
                          return true;
                        }}
                      />,
                    )
                  }
                >
                  Server: {server ?? "—"}
                </ButtonItem>
              )}
              {inspection.mtu_warning && (
                <ToggleField
                  label={`Set MTU ${RECOMMENDED_AWG_MTU}`}
                  description={
                    inspection.mtu
                      ? `Current MTU is ${inspection.mtu}, which is often too high for AWG`
                      : "MTU is not set (defaults to ~1420), often too high for AWG"
                  }
                  checked={fixMtu}
                  onChange={setFixMtu}
                  bottomSeparator="none"
                />
              )}
              {(inspection.warnings ?? []).map((w) => (
                <div key={w} style={{ ...HINT, color: COLOR_WARNING }}>
                  ⚠ {w}
                </div>
              ))}
            </>
          )}
        </div>
      </DialogBody>
      <ModalActions
        primary={loading ? "Importing…" : "Import"}
        onPrimary={handleImport}
        primaryDisabled={!canImport}
        onCancel={closeModal}
      />
    </ModalRoot>
  );
}

/**
 * A config and the rows under it render as one group: only the group's last
 * element draws the separator line (Decky draws one under every field).
 */
type Separator = "none" | "standard";

function StatusRows({ status, separator }: { status: ConnectionStatus; separator: Separator }) {
  const exit = status.exit
    ? `${countryFlag(status.exit.country)} ${status.exit.ip}`.trim()
    : "checking…";

  const rows: { label: string; value: ReactNode }[] = [
    { label: "Exit IP", value: exit },
  ];
  if (status.addresses.length > 0) {
    rows.push({ label: "VPN IP", value: status.addresses[0] });
  }
  rows.push({
    label: "Speed",
    value: (
      <span style={{ display: "inline-flex", gap: "8px", alignItems: "baseline", fontSize: "12px" }}>
        <span>
          <span style={{ color: COLOR_OK }}>↓</span> {formatSpeed(status.rx_bytes_per_sec)}
        </span>
        <span>
          <span style={{ color: "#60a5fa" }}>↑</span> {formatSpeed(status.tx_bytes_per_sec)}
        </span>
      </span>
    ),
  });
  if (status.kind === "awg") {
    rows.push({ label: "Handshake", value: formatAgo(status.latest_handshake) });
  }

  return (
    <div
      style={{
        width: "100%",
        boxSizing: "border-box",
        display: "flex",
        flexDirection: "column",
        gap: "4px",
        padding: "2px 0 10px",
        borderBottom: separator === "standard" ? "1px solid rgba(255, 255, 255, 0.1)" : undefined,
      }}
    >
      {rows.map((row) => (
        <div
          key={row.label}
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "baseline",
            gap: "8px",
            fontSize: "12.5px",
            lineHeight: "1.35",
          }}
        >
          <span style={{ color: "#8b929a", flexShrink: 0, whiteSpace: "nowrap" }}>{row.label}</span>
          <span
            style={{
              color: "#dcdedf",
              fontVariantNumeric: "tabular-nums",
              whiteSpace: "nowrap",
              overflow: "hidden",
              textOverflow: "ellipsis",
              textAlign: "right",
              minWidth: 0,
            }}
          >
            {row.value}
          </span>
        </div>
      ))}
    </div>
  );
}

function SettingsTab() {
  const [settings, setSettings] = useState<PluginSettings | null>(null);
  const [repairing, setRepairing] = useState(false);
  const [updateInfo, setUpdateInfo] = useState<UpdateInfo | null>(null);
  const [checkingUpdate, setCheckingUpdate] = useState(false);
  const [updating, setUpdating] = useState(false);

  const aliveRef = useRef(true);

  useEffect(() => {
    aliveRef.current = true;
    getSettings()
      .then((res) => {
        if (aliveRef.current) setSettings(res);
      })
      .catch((e) => console.error("Failed to load settings:", e));
    checkForUpdates(false)
      .then((res) => {
        if (aliveRef.current) setUpdateInfo(res);
      })
      .catch((e) => console.error("Update check failed:", e));
    return () => {
      aliveRef.current = false;
    };
  }, []);

  const update = async <K extends keyof PluginSettings>(key: K, value: PluginSettings[K]) => {
    const res = await setSetting(key, value);
    if (!res.success) {
      toaster.toast({ title: "Error", body: res.error ?? "Failed to save" });
      return;
    }
    setSettings((prev) => (prev ? { ...prev, [key]: value } : prev));
  };

  const repair = async () => {
    setRepairing(true);
    try {
      const res = await repairSymlinks();
      toaster.toast({ title: "Symlinks", body: `Repaired ${res.repaired} of ${res.total}` });
    } catch (e) {
      toaster.toast({ title: "Repair error", body: String(e) });
    } finally {
      setRepairing(false);
    }
  };

  const handleCheckUpdate = async () => {
    setCheckingUpdate(true);
    try {
      const res = await checkForUpdates(true);
      if (!aliveRef.current) return;
      setUpdateInfo(res);
      if (!res.success) {
        toaster.toast({ title: "Update check failed", body: res.error ?? "Could not check for updates" });
      } else if (res.update_available && res.latest_version) {
        toaster.toast({ title: "Update available", body: `v${res.latest_version}` });
      } else {
        toaster.toast({ title: "VPN Deck is up to date", body: `Version v${res.current_version}` });
      }
    } catch (e) {
      if (aliveRef.current) toaster.toast({ title: "Error", body: String(e) });
    } finally {
      if (aliveRef.current) setCheckingUpdate(false);
    }
  };

  const handleInstallUpdate = async () => {
    setUpdating(true);
    try {
      const res = await installUpdate();
      if (!aliveRef.current) return;
      if (!res.success) {
        toaster.toast({ title: "Update error", body: res.error ?? "Failed to update" });
        return;
      }
      toaster.toast({ title: "Update staged", body: `v${res.version ?? ""} — requesting Decky restart…` });
    } catch (e) {
      if (aliveRef.current) toaster.toast({ title: "Update error", body: String(e) });
    } finally {
      if (aliveRef.current) setUpdating(false);
    }
  };

  if (!settings) return null;
  let versionDesc = "Checking version…";
  if (updateInfo) {
    if (!updateInfo.success) {
      versionDesc = `v${updateInfo.current_version} · update check failed`;
    } else if (updateInfo.update_available && updateInfo.latest_version) {
      versionDesc = `Current: v${updateInfo.current_version} → available v${updateInfo.latest_version}`;
    } else {
      const checkedSuffix = updateInfo.checked_at ? ` · checked ${formatAgo(updateInfo.checked_at)}` : "";
      versionDesc = `Installed v${updateInfo.current_version} (up to date)${checkedSuffix}`;
    }
  }

  return (
    <>
      <ToggleField
        label="Reconnect after reboot"
        description="Automatically enable the VPN config that was active before shutdown"
        checked={settings.restore_on_boot}
        onChange={(v) => update("restore_on_boot", v)}
      />
      <ToggleField
        label="Auto-update on startup"
        description="Automatically install new VPN Deck releases on startup"
        checked={settings.auto_update}
        onChange={(v) => update("auto_update", v)}
      />
      <ToggleField
        label="VLESS: IPv4 only"
        description={`DNS ${settings.vless_dns_server} via proxy. Turn off if your server supports IPv6`}
        checked={settings.vless_ipv4_only}
        onChange={(v) => update("vless_ipv4_only", v)}
      />
      {updateInfo?.update_available && updateInfo.latest_version ? (
        <ButtonItem
          layout="inline"
          label={`Update to v${updateInfo.latest_version}`}
          description={versionDesc}
          disabled={updating}
          onClick={handleInstallUpdate}
        >
          {updating ? "Updating…" : "Update"}
        </ButtonItem>
      ) : (
        <ButtonItem
          layout="inline"
          label="Plugin updates"
          description={versionDesc}
          disabled={checkingUpdate}
          onClick={handleCheckUpdate}
        >
          {checkingUpdate ? "Checking…" : "Check"}
        </ButtonItem>
      )}
      <ButtonItem
        layout="inline"
        label="Repair AWG symlinks"
        description="Use if AWG configs stop starting after a SteamOS update"
        disabled={repairing}
        onClick={repair}
      >
        {repairing ? "Repairing…" : "Repair"}
      </ButtonItem>
    </>
  );
}

function ErrorsTab() {
  const [errors, setErrors] = useState<VPNError[] | null>(null);

  const load = useCallback(async () => {
    try {
      setErrors(await getErrors());
    } catch (e) {
      console.error("Failed to load errors:", e);
    }
  }, []);

  useEffect(() => {
    load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, [load]);

  const clear = async () => {
    await clearErrors();
    setErrors([]);
    toaster.toast({ title: "Error history cleared", body: "" });
  };

  if (errors === null) return null;
  if (errors.length === 0) return <div style={{ ...TEXT, color: "#8b929a" }}>No errors</div>;
  return (
    <>
      <ButtonItem layout="inline" label={`Errors: ${errors.length}`} onClick={clear}>
        Clear
      </ButtonItem>
      {errors
        .slice()
        .reverse()
        .map((error) => (
          <div
            key={`${error.timestamp}-${error.operation}`}
            style={{
              padding: "12px",
              marginTop: "8px",
              backgroundColor: "rgba(255, 0, 0, 0.1)",
              borderRadius: "4px",
              fontSize: "13px",
            }}
          >
            <div style={{ fontWeight: "bold" }}>
              {formatTimestamp(error.timestamp)} · {error.operation} · {error.error_type}
            </div>
            <div style={{ marginTop: "4px", whiteSpace: "pre-wrap" }}>{error.message}</div>
            {Object.keys(error.details).length > 0 && (
              <pre style={{ marginTop: "8px", fontSize: "11px", whiteSpace: "pre-wrap", color: "#8b929a" }}>
                {JSON.stringify(error.details, null, 2)}
              </pre>
            )}
          </div>
        ))}
    </>
  );
}

/**
 * Settings and errors open as modals over the panel (not as a Steam route):
 * B closes a modal back into the Decky panel, a route would go back to the
 * library instead.
 */
function InfoModal({ title, children, closeModal }: { title: string; children: ReactNode; closeModal?: () => void }) {
  return (
    <ModalRoot onCancel={closeModal} closeModal={closeModal}>
      <DialogHeader>{title}</DialogHeader>
      <DialogBody>{children}</DialogBody>
      <ModalActions onCancel={closeModal} cancelLabel="Close" />
    </ModalRoot>
  );
}

/** Whole-row link in the panel, like Steam's settings entries. */
function LinkRow({ label, description, onOpen }: { label: string; description?: string; onOpen: () => void }) {
  return (
    <Field
      label={label}
      description={description}
      focusable
      highlightOnFocus
      onActivate={onOpen}
      onClick={onOpen}
      bottomSeparator="none"
    >
      <span style={{ fontSize: "20px", color: "#8b929a" }}>›</span>
    </Field>
  );
}

function DeleteConfigModal({
  configs,
  closeModal,
  onSuccess,
}: {
  configs: ConfigInfo[];
  closeModal?: () => void;
  onSuccess: () => void;
}) {
  const [configName, setConfigName] = useState(configs[0]?.name ?? "");
  const [loading, setLoading] = useState(false);
  const active = configs.find((c) => c.name === configName)?.active;

  const handleDelete = async () => {
    try {
      setLoading(true);
      const result = await deleteVpnConfig({ name: configName });
      if (result.success) {
        toaster.toast({ title: "Config deleted", body: configName });
        onSuccess();
        closeModal?.();
      } else {
        toaster.toast({ title: "Delete error", body: result.error ?? "Unknown error" });
      }
    } catch (e) {
      toaster.toast({ title: "Error", body: String(e) });
    } finally {
      setLoading(false);
    }
  };

  return (
    <ModalRoot onCancel={closeModal} closeModal={closeModal}>
      <DialogHeader>Delete Config</DialogHeader>
      <DialogBody>
        <div style={STACK}>
          <DropdownItem
            label="Config"
            rgOptions={configs.map((c) => ({ data: c.name, label: `${c.name} (${c.label})` }))}
            selectedOption={configName}
            onChange={(opt) => setConfigName(opt.data)}
            bottomSeparator="none"
          />
          {active && <div style={TEXT}>This config is currently active; VPN will disconnect.</div>}
        </div>
      </DialogBody>
      <ModalActions
        primary={loading ? "Deleting…" : "Delete"}
        onPrimary={handleDelete}
        primaryDisabled={loading || !configName}
        onCancel={closeModal}
      />
    </ModalRoot>
  );
}

/** Full-size list of subscription servers with ping, speed sort, and favorites. */
function ServerPickerModal({
  configName,
  load,
  current,
  onPick,
  closeModal,
}: {
  configName?: string;
  load: () => Promise<SubscriptionServersResponse>;
  current: string | null;
  onPick: (server: string) => Promise<boolean>;
  closeModal?: () => void;
}) {
  const [data, setData] = useState<SubscriptionServersResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [pinging, setPinging] = useState(false);
  const aliveRef = useRef(true);

  const applyResponse = (res: SubscriptionServersResponse) => {
    if (!aliveRef.current) return;
    if (!res.success) {
      setError(res.error ?? "Failed to load servers");
      return;
    }
    setError(null);
    setData(res);
  };

  useEffect(() => {
    aliveRef.current = true;
    load()
      .then(applyResponse)
      .catch((e) => {
        if (aliveRef.current) setError(String(e));
      });
    return () => {
      aliveRef.current = false;
    };
  }, []);

  const pick = async (server: string) => {
    if (server === current) {
      closeModal?.();
      return;
    }
    setBusy(true);
    try {
      if (await onPick(server)) {
        if (aliveRef.current) closeModal?.();
      }
    } finally {
      if (aliveRef.current) setBusy(false);
    }
  };

  const handlePing = async () => {
    if (!configName) return;
    setPinging(true);
    try {
      const res = await pingSubscriptionServers({ name: configName, refresh: true });
      if (!aliveRef.current) return;
      applyResponse(res);
      if (res.success && res.items) {
        let okCount = 0;
        for (const item of res.items) {
          if (item.latency_ms !== null) okCount++;
        }
        toaster.toast({
          title: "Ping complete",
          body: res.fastest ? `${okCount}/${res.items.length} reachable, fastest: ${res.fastest}` : `${okCount}/${res.items.length} reachable`,
        });
      }
    } catch (e) {
      if (aliveRef.current) setError(String(e));
    } finally {
      if (aliveRef.current) setPinging(false);
    }
  };

  const handleToggleSort = async () => {
    if (!configName || !data) return;
    const nextSort = data.sort_by === "original" ? "speed" : "original";
    setBusy(true);
    try {
      applyResponse(await setSubscriptionPrefs({ name: configName, sort_by: nextSort }));
    } catch (e) {
      if (aliveRef.current) setError(String(e));
    } finally {
      if (aliveRef.current) setBusy(false);
    }
  };

  const handleToggleFavorite = async (server: string) => {
    if (!configName) return;
    setBusy(true);
    try {
      applyResponse(await setSubscriptionPrefs({ name: configName, toggle_favorite: server }));
    } catch (e) {
      if (aliveRef.current) setError(String(e));
    } finally {
      if (aliveRef.current) setBusy(false);
    }
  };

  const items: SubscriptionServerItem[] = [];
  if (data?.items && data.items.length > 0) {
    for (const item of data.items) {
      items.push(item);
    }
  } else if (data?.servers) {
    for (const name of data.servers) {
      items.push({ name, latency_ms: null, tested: false, favorite: false });
    }
  }

  const controlsDisabled = busy || pinging;
  const sortLabel = data?.sort_by === "original" ? "Original order" : "By speed";

  return (
    <ModalRoot onCancel={closeModal} closeModal={closeModal}>
      <DialogHeader>Subscription Server</DialogHeader>
      <DialogBody>
        <div style={STACK}>
          {configName && (
            <div style={{ display: "flex", gap: "8px", flexWrap: "wrap" }}>
              <DialogButtonPrimary
                style={{ flex: 1, minWidth: "120px" }}
                disabled={controlsDisabled}
                onClick={handlePing}
              >
                {pinging ? "Pinging…" : "Ping servers"}
              </DialogButtonPrimary>
              {data?.fastest && (
                <DialogButton
                  style={{ flex: 1, minWidth: "120px" }}
                  disabled={controlsDisabled}
                  onClick={() => pick(data.fastest!)}
                >
                  ⚡ Pick fastest
                </DialogButton>
              )}
              <DialogButton
                style={{ flex: 1, minWidth: "120px" }}
                disabled={controlsDisabled || !data}
                onClick={handleToggleSort}
              >
                {sortLabel}
              </DialogButton>
            </div>
          )}

          {configName && data && (
            <div style={HINT}>
              {data.checked_at
                ? `Checked ${formatAgo(data.checked_at)} · fastest servers on top (lower ms = faster)`
                : "Click \"Ping servers\" to find the fastest node (lower ms = faster)"}
            </div>
          )}

          {data === null && !error && <div style={TEXT}>Loading server list…</div>}
          {error && <div style={{ ...TEXT, color: COLOR_ERROR }}>{error}</div>}
          {data && (
            <div style={{ display: "flex", flexDirection: "column", gap: "6px" }}>
              {items.map((item) => {
                const isCurrent = item.name === current;
                const badgeColor = latencyColor(item.latency_ms, item.tested);
                const badgeText = formatLatency(item.latency_ms, item.tested);
                return (
                  <div key={item.name} style={{ display: "flex", gap: "6px", alignItems: "stretch" }}>
                    <DialogButton
                      disabled={controlsDisabled}
                      onClick={() => pick(item.name)}
                      style={{
                        flex: 1,
                        display: "flex",
                        justifyContent: "space-between",
                        alignItems: "center",
                        gap: "8px",
                        textAlign: "left",
                        fontWeight: isCurrent ? "bold" : undefined,
                      }}
                    >
                      <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {isCurrent ? "✓ " : ""}
                        {item.favorite ? "★ " : ""}
                        {item.name}
                      </span>
                      <span style={{ color: badgeColor, fontFamily: "monospace", fontSize: "12px", flexShrink: 0 }}>
                        {badgeText}
                      </span>
                    </DialogButton>
                    {configName && (
                      <DialogButton
                        disabled={controlsDisabled}
                        onClick={() => handleToggleFavorite(item.name)}
                        style={{
                          width: "44px",
                          minWidth: "44px",
                          padding: "0",
                          color: item.favorite ? COLOR_WARNING : "#8b929a",
                        }}
                      >
                        {item.favorite ? "★" : "☆"}
                      </DialogButton>
                    )}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </DialogBody>
      <ModalActions onCancel={closeModal} cancelLabel="Close" />
    </ModalRoot>
  );
}

/** "Server: X" row under a subscription; opens ServerPickerModal. */
function SubscriptionServerButton({
  cfg,
  onChanged,
  separator,
}: {
  cfg: ConfigInfo;
  onChanged: () => void;
  separator: Separator;
}) {
  const load = async () => getSubscriptionServers({ name: cfg.name, refresh: false });
  const pick = async (server: string) => {
    const res = await setSubscriptionServer(cfg.name, server);
    toaster.toast(res.success ? { title: "Server changed", body: server } : { title: "Error", body: res.error ?? "" });
    onChanged();
    return res.success;
  };
  const open = () =>
    showModal(<ServerPickerModal configName={cfg.name} load={load} current={cfg.server} onPick={pick} />);

  const serverName = cfg.server ?? "—";
  const desc: ReactNode =
    cfg.server && cfg.server_latency_ms !== null ? (
      <span style={{ display: "inline-flex", flexWrap: "wrap", alignItems: "baseline", gap: "0 6px" }}>
        <span>{serverName}</span>
        <span style={{ color: latencyTier(cfg.server_latency_ms).color, whiteSpace: "nowrap" }}>
          · {formatLatencyShort(cfg.server_latency_ms)}
        </span>
      </span>
    ) : (
      serverName
    );

  // A whole-row link like Steam's settings entries, not a big button.
  return (
    <Field
      label="Server"
      description={desc}
      bottomSeparator={separator}
      focusable
      highlightOnFocus
      onActivate={open}
      onClick={open}
    >
      <span style={{ fontSize: "20px", color: "#8b929a" }}>›</span>
    </Field>
  );
}

function Content() {
  const [configs, setConfigs] = useState<ConfigInfo[]>([]);
  const [status, setStatus] = useState<ConnectionStatus | null>(null);
  const [loadingMap, setLoadingMap] = useState<Record<string, boolean>>({});
  const [errorCount, setErrorCount] = useState(0);
  const [probes, setProbes] = useState<DiagnosticsProbe[] | null>(null);
  const [probesLoading, setProbesLoading] = useState<boolean>(false);
  const [updateInfo, setUpdateInfo] = useState<UpdateInfo | null>(null);
  const [updating, setUpdating] = useState<boolean>(false);

  const refreshConfigs = useCallback(async () => {
    try {
      const result = await listConfigsWithStatus();
      setConfigs(result);
      setStatus(result.some((c) => c.active) ? await getConnectionStatus() : null);
    } catch (error) {
      console.error("Failed to refresh configs:", error);
    }
  }, []);

  const loadErrors = useCallback(async () => {
    try {
      setErrorCount((await getErrors()).length);
    } catch (error) {
      console.error("Failed to load errors:", error);
    }
  }, []);

  const handleToggle = useCallback(
    async (configName: string, enabled: boolean) => {
      setLoadingMap((prev) => ({ ...prev, [configName]: true }));
      try {
        const result = enabled
          ? await vpnStartConfig({ config_name: configName })
          : await vpnStopConfig({ config_name: configName });

        if (!result.success) {
          toaster.toast({
            title: "Error",
            body: result.error ?? "Unknown error",
          });
          await loadErrors();
        } else {
          toaster.toast({
            title: enabled ? "VPN connected" : "VPN disconnected",
            body: configName,
          });
        }
      } catch (error) {
        toaster.toast({
          title: "Error",
          body: String(error),
        });
        await loadErrors();
      } finally {
        setLoadingMap((prev) => ({ ...prev, [configName]: false }));
        await refreshConfigs();
      }
    },
    [refreshConfigs, loadErrors],
  );

  const handleDiagnose = useCallback(async () => {
    setProbesLoading(true);
    try {
      const res = await diagnoseConnectivity();
      setProbes(res);
      const ok = res.filter((p) => p.ok).length;
      toaster.toast({
        title: "Connectivity check",
        body: `${ok}/${res.length} reachable`,
      });
    } catch (e) {
      toaster.toast({ title: "Diagnostics error", body: String(e) });
    } finally {
      setProbesLoading(false);
    }
  }, []);

  const handleQuickUpdate = useCallback(async () => {
    if (!updateInfo?.update_available) return;
    setUpdating(true);
    try {
      const res = await installUpdate();
      if (!res.success) {
        toaster.toast({ title: "Update error", body: res.error ?? "Failed to update" });
        return;
      }
      toaster.toast({ title: "Update staged", body: `v${res.version ?? ""} — requesting Decky restart…` });
    } catch (e) {
      toaster.toast({ title: "Update error", body: String(e) });
    } finally {
      setUpdating(false);
    }
  }, [updateInfo]);

  useEffect(() => {
    let alive = true;
    refreshConfigs();
    loadErrors();
    checkForUpdates(false)
      .then((res) => {
        if (alive && res.success && res.update_available) setUpdateInfo(res);
      })
      .catch((e) => console.error("Background update check failed:", e));

    const configsInterval = setInterval(refreshConfigs, 3000);
    const errorsInterval = setInterval(loadErrors, 10000);

    return () => {
      alive = false;
      clearInterval(configsInterval);
      clearInterval(errorsInterval);
    };
  }, [refreshConfigs, loadErrors]);

  return (
    <>
      {updateInfo?.update_available && updateInfo.latest_version && (
        <PanelSection title="Update">
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              description={`Current v${updateInfo.current_version} → new v${updateInfo.latest_version}`}
              disabled={updating}
              onClick={handleQuickUpdate}
            >
              {updating ? "Updating…" : `Update to v${updateInfo.latest_version}`}
            </ButtonItem>
          </PanelSectionRow>
        </PanelSection>
      )}

      <PanelSection title="VPN Configs">
        {configs.length === 0 && (
          <PanelSectionRow>
            <div style={{ color: "#888", fontSize: "14px" }}>
              No imported configs
            </div>
          </PanelSectionRow>
        )}
        {configs.map((cfg) => {
          const isSub = cfg.kind === "subscription";
          const showStatus = cfg.active && status?.name === cfg.name;
          return (
            <PanelSectionRow key={cfg.interface}>
              <ToggleField
                label={cfg.name}
                description={isSub ? "Subscription" : cfg.label}
                checked={cfg.active}
                disabled={!!loadingMap[cfg.name]}
                onChange={(val) => handleToggle(cfg.name, val)}
                bottomSeparator={isSub || showStatus ? "none" : "standard"}
              />
              {isSub && (
                <SubscriptionServerButton
                  cfg={cfg}
                  onChanged={refreshConfigs}
                  separator={showStatus ? "none" : "standard"}
                />
              )}
              {showStatus && status && <StatusRows status={status} separator="standard" />}
            </PanelSectionRow>
          );
        })}
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            onClick={() => showModal(<QrImportModal onSuccess={refreshConfigs} />)}
          >
            <span style={{ display: "inline-flex", alignItems: "center", gap: "8px" }}>
              <FaQrcode /> Import via QR
            </span>
          </ButtonItem>
        </PanelSectionRow>
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            onClick={() =>
              showModal(
                <ImportConfigModal existingNames={configs.map((c) => c.name)} onSuccess={refreshConfigs} />,
              )
            }
          >
            Manual / From File
          </ButtonItem>
        </PanelSectionRow>
        {configs.length > 0 && (
          <PanelSectionRow>
            <ButtonItem
              layout="below"
              onClick={() => showModal(<DeleteConfigModal configs={configs} onSuccess={refreshConfigs} />)}
            >
              Delete Config…
            </ButtonItem>
          </PanelSectionRow>
        )}
      </PanelSection>

      <PanelSection title="Diagnostics">
        <PanelSectionRow>
          <ButtonItem
            layout="below"
            disabled={probesLoading}
            onClick={handleDiagnose}
          >
            {probesLoading ? "Checking…" : "Check Connectivity"}
          </ButtonItem>
        </PanelSectionRow>
        {probes && probes.map((p, i) => (
          <PanelSectionRow key={`${p.name}-${i}`}>
            <div
              style={{
                padding: "8px",
                fontSize: "12px",
                borderLeft: `3px solid ${p.ok ? "#4ade80" : "#f87171"}`,
                paddingLeft: "10px",
                marginBottom: "4px",
              }}
            >
              <div style={{ fontWeight: "bold" }}>
                {p.ok ? "✓" : "✗"} {p.name}
              </div>
              <div style={{ color: "#8b929a", overflowWrap: "anywhere" }}>{p.detail}</div>
            </div>
          </PanelSectionRow>
        ))}
      </PanelSection>

      <PanelSection>
        <PanelSectionRow>
          <LinkRow
            label="Settings"
            onOpen={() =>
              showModal(
                <InfoModal title="Settings">
                  <SettingsTab />
                </InfoModal>,
              )
            }
          />
        </PanelSectionRow>
        <PanelSectionRow>
          <LinkRow
            label="Errors"
            description={errorCount > 0 ? `Errors: ${errorCount}` : "None"}
            onOpen={() =>
              showModal(
                <InfoModal title="Errors">
                  <ErrorsTab />
                </InfoModal>,
              )
            }
          />
        </PanelSectionRow>
      </PanelSection>
    </>
  );
}

export default definePlugin(() => {
  console.log("VPN Deck plugin initializing");

  return {
    name: "VPN Deck",
    titleView: <div className={staticClasses.Title}>VPN Deck</div>,
    content: <Content />,
    icon: <FaNetworkWired />,
    onDismount() {
      console.log("VPN Deck plugin unloading");
    },
  };
});
