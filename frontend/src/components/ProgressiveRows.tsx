import { memo, useEffect, useState, type ReactNode } from "react";

type Render = (index: number) => ReactNode;
const Block = memo(function Block({
  start,
  count,
  render,
}: {
  start: number;
  count: number;
  render: Render;
}) {
  return Array.from({ length: count }, (_, i) => render(start + i));
});

// Keep native table semantics, keyboard navigation and find-in-page. Only mounting is
// incremental. Sorting, totals and export always operate on the entire input.
export function ProgressiveRows({
  count,
  children,
  batch = 40,
}: {
  count: number;
  children: Render;
  batch?: number;
}) {
  const [limit, setLimit] = useState(batch);
  useEffect(() => {
    if (limit >= count) {
      if (limit > batch && count <= batch) setLimit(batch);
      return;
    }
    const frame = requestAnimationFrame(() => setLimit(limit + batch));
    return () => cancelAnimationFrame(frame);
  }, [count, limit, batch]);
  return Array.from(
    { length: Math.ceil(Math.min(limit, count) / batch) },
    (_, i) => (
      <Block
        key={i}
        start={i * batch}
        count={Math.min(batch, count - i * batch)}
        render={children}
      />
    ),
  );
}
