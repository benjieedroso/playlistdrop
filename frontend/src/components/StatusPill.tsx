import { AlertTriangle, Ban, CheckCircle2, Clock3, LoaderCircle, XCircle } from "lucide-react";
import type { JobStatus } from "../types";
import { cx, isActiveJob } from "../utils";

const LABELS: Record<JobStatus, string> = {
  queued: "Queued",
  processing: "Downloading",
  completed: "Ready",
  partial: "Partly ready",
  failed: "Failed",
  cancelled: "Stopped",
};

export function StatusPill({
  status,
  cancelRequested = false,
  size = "md",
}: {
  status: JobStatus;
  cancelRequested?: boolean;
  size?: "sm" | "md";
}) {
  let label = LABELS[status] ?? status;
  if (cancelRequested && isActiveJob(status)) label = "Stopping";

  let Icon = Clock3;
  if (status === "processing") Icon = LoaderCircle;
  else if (status === "completed") Icon = CheckCircle2;
  else if (status === "partial") Icon = AlertTriangle;
  else if (status === "failed") Icon = XCircle;
  else if (status === "cancelled") Icon = Ban;

  return (
    <span className={cx("status-pill", `status-pill-${status}`, size === "sm" && "status-pill-sm")}>
      <Icon
        size={size === "sm" ? 13 : 14}
        className={cx(status === "processing" && "spin")}
        aria-hidden="true"
      />
      {label}
    </span>
  );
}
