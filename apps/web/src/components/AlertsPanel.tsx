import { useCallback, useEffect, useState } from "react";
import { BellRing, CheckCircle2 } from "lucide-react";
import { api } from "../api";
import type { InsightAlert } from "../insightTypes";

interface AlertsPanelProps {
  onOpenCall: (callId: string) => void;
}

/** Smart Alerts: escalation patterns flagged by the pipeline, each linked to its evidence calls. */
export default function AlertsPanel({ onOpenCall }: AlertsPanelProps) {
  const [alerts, setAlerts] = useState<InsightAlert[]>([]);
  const [showDismissed, setShowDismissed] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    api.getAlerts().then((data) => { setAlerts(data.alerts); setError(null); }).catch((err: Error) => setError(err.message));
  }, []);

  useEffect(load, [load]);

  const dismiss = async (alertId: string) => {
    try {
      const updated = await api.dismissAlert(alertId);
      setAlerts((current) => current.map((alert) => (alert.alert_id === alertId ? updated : alert)));
    } catch (err) {
      setError((err as Error).message);
    }
  };

  const active = alerts.filter((alert) => !alert.dismissed);
  const visible = showDismissed ? alerts : active;

  return (
    <div className="panel-card span-two">
      <div className="panel-heading">
        <div>
          <p className="section-kicker">Smart Alerts</p>
          <h3>{active.length} active alert{active.length === 1 ? "" : "s"}</h3>
        </div>
        <BellRing size={18} />
      </div>
      <div className="alerts-toolbar">
        <button type="button" className="ghost-button small" onClick={load}>Refresh</button>
        <label className="alerts-toggle">
          <input type="checkbox" checked={showDismissed} onChange={(event) => setShowDismissed(event.target.checked)} /> Show dismissed
        </label>
      </div>
      {error ? <p className="alerts-error">Could not load alerts: {error}</p> : null}
      {visible.length === 0 && !error ? (
        <p className="alerts-empty"><CheckCircle2 size={16} /> No active alerts. Escalation patterns will appear here after a pipeline run.</p>
      ) : null}
      <div className="alerts-list">
        {visible.map((alert) => (
          <article key={alert.alert_id} className={`subpanel alert-card severity-${alert.severity}${alert.dismissed ? " is-dismissed" : ""}`}>
            <div className="alert-head">
              <span className="status-chip">{alert.severity}</span>
              <h4>{alert.title}</h4>
            </div>
            <p>{alert.summary}</p>
            <div className="tag-row">
              {alert.evidence_call_ids.map((callId) => (
                <button key={callId} type="button" className="tag action-tag" onClick={() => onOpenCall(callId)}>{callId}</button>
              ))}
            </div>
            {alert.dismissed ? (
              <small>Dismissed{alert.dismissed_at ? ` ${new Date(alert.dismissed_at).toLocaleString()}` : ""}</small>
            ) : (
              <button type="button" className="ghost-button small" onClick={() => dismiss(alert.alert_id)}>Dismiss</button>
            )}
          </article>
        ))}
      </div>
    </div>
  );
}
