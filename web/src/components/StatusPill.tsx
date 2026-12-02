import type { Status } from "../api";
import { STATUS_CLASS, STATUS_LABEL } from "../status";

/** The status colour, always with its word (plan 7, decision 1). */
export function StatusPill({ status }: { status: Status }) {
  return <span className={STATUS_CLASS[status]}>{STATUS_LABEL[status]}</span>;
}
