import {
  closestCenter,
  DndContext,
  KeyboardSensor,
  PointerSensor,
  TouchSensor,
  useSensor,
  useSensors,
  type Announcements,
  type DragEndEvent,
  type KeyboardCoordinateGetter,
} from "@dnd-kit/core";
import {
  arrayMove,
  rectSortingStrategy,
  SortableContext,
  useSortable,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";
import { useRef, type ReactNode } from "react";

function SortableCell({ id, label, children }: { id: number; label: string; children: (handle: ReactNode) => ReactNode }) {
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } = useSortable({
    id,
  });
  const handle = (
    <button
      type="button"
      ref={setActivatorNodeRef}
      className="drag-handle"
      aria-label={`Drag to reorder ${label}`}
      {...attributes}
      {...listeners}
    >
      ⠿
    </button>
  );
  return (
    <div
      ref={setNodeRef}
      className={isDragging ? "sortable dragging" : "sortable"}
      style={{ transform: CSS.Transform.toString(transform), transition }}
    >
      {children(handle)}
    </div>
  );
}

const previousKeys = ["ArrowLeft", "ArrowUp"];
const nextKeys = ["ArrowRight", "ArrowDown"];

/**
 * Keyboard moves in list order rather than by geometry: Left/Up go to the previous item, Right/Down to the next. The
 * grid's first cell is the non-sortable `before` card, so spatial moves get stuck beside it.
 */
function listKeyboardCoordinates(ids: number[]): KeyboardCoordinateGetter {
  return (event, { context: { active, over, droppableRects } }) => {
    const step = previousKeys.includes(event.code) ? -1 : nextKeys.includes(event.code) ? 1 : 0;
    if (!step || !active) return undefined;
    event.preventDefault();
    const from = ids.indexOf(Number(over?.id ?? active.id));
    const target = from < 0 ? undefined : ids[from + step];
    const rect = target === undefined ? undefined : droppableRects.get(target);
    // Line the dragged card up with the target, so its centre sits on the target's centre.
    return rect ? { x: rect.left, y: rect.top } : undefined;
  };
}

/** A grid whose cells drag by their handle; `onReorder` gets the new full order of ids on drop. */
export function SortableGrid<T extends { id: number; title: string }>({
  items,
  before,
  render,
  onReorder,
}: {
  items: T[];
  before?: ReactNode;
  render: (item: T, handle: ReactNode) => ReactNode;
  onReorder: (ids: number[]) => void;
}) {
  const ids = items.map((i) => i.id);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(TouchSensor, { activationConstraint: { delay: 200, tolerance: 6 } }),
    // A move to the next row is diagonal; the sensor turns its vertical part into a page scroll when the target is past
    // the middle of the screen. A smooth scroll leaves the card beside a later gift until it lands, so that gift wins
    // the collision; an instant one lines the target up before dnd-kit checks.
    useSensor(KeyboardSensor, { coordinateGetter: listKeyboardCoordinates(ids), scrollBehavior: "auto" }),
  );

  const title = (id: number | string) => items.find((i) => i.id === Number(id))?.title ?? "the gift";
  const position = (id: number | string) => ids.indexOf(Number(id)) + 1;
  // Name the gifts instead of dnd-kit's default "Draggable item 19 was moved over droppable area 1".
  // dnd-kit reports the picked-up card as over itself right away; staying quiet then keeps "Picked up" in the region.
  const moved = useRef(false);
  const announcements: Announcements = {
    onDragStart: ({ active }) => {
      moved.current = false;
      return `Picked up ${title(active.id)}. Use the arrow keys to move it, Space to drop, Escape to cancel.`;
    },
    onDragOver: ({ active, over }) => {
      if (!over || (!moved.current && over.id === active.id)) return undefined;
      moved.current = true;
      return `Moved over ${title(over.id)}, position ${position(over.id)} of ${ids.length}.`;
    },
    onDragEnd: ({ active, over }) =>
      `Dropped ${title(active.id)} at position ${position(over?.id ?? active.id)} of ${ids.length}.`,
    onDragCancel: ({ active }) => `Cancelled. ${title(active.id)} is back at position ${position(active.id)}.`,
  };

  function onDragEnd({ active, over }: DragEndEvent) {
    if (!over || active.id === over.id) return;
    onReorder(arrayMove(ids, ids.indexOf(Number(active.id)), ids.indexOf(Number(over.id))));
  }

  return (
    <DndContext
      sensors={sensors}
      collisionDetection={closestCenter}
      onDragEnd={onDragEnd}
      accessibility={{ announcements }}
    >
      <SortableContext items={ids} strategy={rectSortingStrategy}>
        <div className="gift-grid">
          {before}
          {items.map((item) => (
            <SortableCell key={item.id} id={item.id} label={item.title}>
              {(handle) => render(item, handle)}
            </SortableCell>
          ))}
        </div>
      </SortableContext>
    </DndContext>
  );
}
