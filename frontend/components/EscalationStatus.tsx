import type { EscalationStatus as S, EscalationUrgency } from "@/lib/api";
import { Badge } from "@/components/ui/primitives";

export const STATUS_LABEL: Record<S, string> = {
  requested: "Waiting for review",
  in_review: "In review",
  responded: "Clinician responded",
  closed: "Closed",
  cancelled: "Cancelled",
};

export function StatusBadge({ status }: { status: S }) {
  const tone = status === "responded" ? "success" : status === "in_review" ? "brand" : status === "requested" ? "warning" : "neutral";
  return <Badge tone={tone}>{STATUS_LABEL[status]}</Badge>;
}

export function UrgencyBadge({ urgency }: { urgency: EscalationUrgency }) {
  return <Badge tone={urgency === "urgent" ? "danger" : urgency === "soon" ? "warning" : "neutral"}>{urgency}</Badge>;
}

export function eventLabel(e: { event_type: string; to_status: string | null }) {
  switch (e.event_type) {
    case "created":
      return "Request created";
    case "notification_sent":
      return "Clinician team notified";
    case "notification_not_configured":
      return "Added to the clinician review queue";
    case "notification_failed":
      return "Added to the review queue (automatic notification failed)";
    case "status_changed":
      return `Status: ${STATUS_LABEL[(e.to_status ?? "requested") as S]}`;
    case "assigned":
      return "A clinician picked up the request";
    case "response_added":
      return "Clinician added a response";
    case "cancelled":
      return "Cancelled";
    case "note":
      return "Internal note";
    default:
      return e.event_type;
  }
}
