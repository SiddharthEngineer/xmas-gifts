import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { errorMessage } from "../api";

interface Props {
  /** Columns the row spans: the table's full width. */
  colSpan: number;
  /** What the row adds: the button reads "+ {action}". */
  action: string;
  /** The field's accessible label. */
  label: string;
  type?: "text" | "email";
  placeholder?: string;
  maxLength?: number;
  hint?: string;
  /** Choices for the field. Without `freeText` the field is a dropdown of them; with it, a text field that suggests
   * them and also takes any other value. */
  options?: { value: string; label?: string; disabled?: boolean }[];
  freeText?: boolean;
  /** Sends the value. Resolves to null when it's added (the row closes), or to a message to show with the value kept;
   * a thrown error is shown the same way. */
  onAdd: (value: string) => Promise<string | null>;
}

/** §11 item 4: the last row of an admin table. A full-width "+ {action}" button that opens one field with Add and
 * Cancel in the row; Enter adds, Escape cancels, and focus returns to the button when the row closes. */
export default function AddRow({
  colSpan,
  action,
  label,
  type = "text",
  placeholder,
  maxLength,
  hint,
  options,
  freeText,
  onAdd,
}: Props) {
  const [open, setOpen] = useState(false);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sending = useRef(false);
  const wasOpen = useRef(false);
  const button = useRef<HTMLButtonElement>(null);
  const field = useRef<HTMLInputElement & HTMLSelectElement>(null);
  const listId = useId();
  const dropdown = options !== undefined && !freeText;

  useEffect(() => {
    if (open) field.current?.focus();
    else if (wasOpen.current) button.current?.focus();
    wasOpen.current = open;
  }, [open]);

  function close() {
    if (sending.current) return;
    setOpen(false);
    setValue("");
    setError(null);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    const v = value.trim();
    if (!v || sending.current) return;
    sending.current = true;
    setBusy(true);
    setError(null);
    let problem: string | null;
    try {
      problem = await onAdd(v);
    } catch (err) {
      problem = errorMessage(err);
    }
    sending.current = false;
    setBusy(false);
    if (problem) {
      setError(problem);
      field.current?.focus();
    } else close();
  }

  function onKeyDown(e: KeyboardEvent) {
    if (e.key === "Escape") {
      e.preventDefault();
      close();
    }
  }

  return (
    <tr className="add-row">
      <td colSpan={colSpan}>
        {open ? (
          <form className="add-row-form" onSubmit={submit} noValidate onKeyDown={onKeyDown}>
            <div className="add-row-fields">
              {dropdown ? (
                <select
                  ref={field}
                  className="input"
                  aria-label={label}
                  aria-invalid={error ? true : undefined}
                  value={value}
                  onChange={(e) => setValue(e.target.value)}
                >
                  <option value="">{placeholder ?? "Choose…"}</option>
                  {options.map((o) => (
                    <option key={o.value} value={o.value} disabled={o.disabled}>
                      {o.label ?? o.value}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  ref={field}
                  className="input"
                  type={type}
                  inputMode={type === "email" ? "email" : undefined}
                  autoComplete="off"
                  aria-label={label}
                  aria-invalid={error ? true : undefined}
                  placeholder={placeholder}
                  maxLength={maxLength}
                  list={options ? listId : undefined}
                  value={value}
                  onChange={(e) => setValue(e.target.value)}
                />
              )}
              {options && freeText && (
                <datalist id={listId}>
                  {options.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label && o.label !== o.value ? o.label : undefined}
                    </option>
                  ))}
                </datalist>
              )}
              <div className="add-row-actions">
                <button type="submit" className="button button-primary button-small" disabled={busy || !value.trim()}>
                  {busy ? "Adding…" : "Add"}
                </button>
                <button type="button" className="button button-small" disabled={busy} onClick={close}>
                  Cancel
                </button>
              </div>
            </div>
            {hint && <p className="field-hint">{hint}</p>}
            {error && (
              <p className="error" role="alert">
                {error}
              </p>
            )}
          </form>
        ) : (
          <button ref={button} type="button" className="add-row-button" onClick={() => setOpen(true)}>
            + {action}
          </button>
        )}
      </td>
    </tr>
  );
}
