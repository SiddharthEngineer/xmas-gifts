import type { ReactNode } from "react";

/** The admin pages' confirm dialog: a sheet with the action and Cancel (focused first). Escape or a click outside
 * cancels. */
export default function ConfirmSheet({
  title,
  body,
  action,
  danger = true,
  onConfirm,
  onCancel,
}: {
  title: string;
  body: ReactNode;
  action: string;
  danger?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <div
      className="sheet-backdrop"
      onClick={(e) => e.target === e.currentTarget && onCancel()}
      onKeyDown={(e) => e.key === "Escape" && onCancel()}
    >
      <div className="sheet stack" role="alertdialog" aria-modal="true" aria-labelledby="confirm-title">
        <h2 id="confirm-title">{title}</h2>
        <p className="muted">{body}</p>
        <div className="form-actions">
          <button type="button" className={danger ? "button button-danger" : "button button-primary"} onClick={onConfirm}>
            {action}
          </button>
          <button type="button" className="button" onClick={onCancel} autoFocus>
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}
