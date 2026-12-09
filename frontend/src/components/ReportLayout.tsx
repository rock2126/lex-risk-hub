import { t } from "../i18n/locale";
import { ProfileOutlined } from "@ant-design/icons";
import { Button, Space, Switch } from "antd";
import { useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { GridStack, type GridStackWidget } from "gridstack";
import "gridstack/dist/gridstack.min.css";

export interface ReportPanel {
  id: string;
  title: string;
  icon?: ReactNode;
  headerAction?: ReactNode;
  subtitle?: string;
  width: number;
  height: number;
  fitSummary?: boolean;
  content: ReactNode;
}

function savedPositions(key: string, ids: Set<string>): GridStackWidget[] {
  try {
    const parsed: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
    if (!Array.isArray(parsed)) return [];
    return parsed
      .filter(
        (p) =>
          p &&
          ids.has(p.id) &&
          [p.x, p.y, p.w, p.h].every(
            (n) => Number.isSafeInteger(n) && n >= 0,
          ) &&
          p.w > 0 &&
          p.h > 0 &&
          p.x + p.w <= 12 &&
          p.y + p.h <= 500,
      )
      .map(({ id, x, y, w, h }) => ({ id, x, y, w, h }));
  } catch {
    return [];
  }
}

function LayoutSwitch({
  checked,
  onChange,
}: {
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <label className="report-layout-switch">
      <Switch
        size="small"
        checked={checked}
        onChange={onChange}
        aria-label={t("编辑布局")}
      />
      {t("编辑布局")}
    </label>
  );
}

export default function ReportLayout({
  name,
  panels,
  toolbarTarget,
  cellHeight = 46,
  margin = 7,
}: {
  name: string;
  panels: ReportPanel[];
  toolbarTarget?: HTMLElement | null;
  cellHeight?: number;
  margin?: number;
}) {
  const container = useRef<HTMLDivElement>(null);
  const grid = useRef<GridStack>();
  const [editing, setEditing] = useState(false);
  const [revision, setRevision] = useState(0);
  const layoutKey = "lex:layout:v1:" + name;
  const identity = JSON.stringify(
    panels.map(({ id, width, height }) => [id, width, height]),
  );
  useLayoutEffect(() => {
    if (!container.current) return;
    const instance = GridStack.init(
      {
        column: 12,
        cellHeight,
        margin,
        staticGrid: true,
        handle: ".panel-handle",
        columnOpts: { breakpoints: [{ w: 720, c: 1 }] },
      },
      container.current,
    );
    grid.current = instance;
    const ids = new Set(
      instance.getGridItems().map((el) => el.getAttribute("gs-id") ?? ""),
    );
    const saved = savedPositions(layoutKey, ids);
    if (saved.length) instance.load(saved, false);
    // The natural height includes wrapped metrics and changes after asynchronous data loads.
    const observer = new ResizeObserver((entries) => {
      for (const { target } of entries) {
        const item = instance.getGridItems().find((el) => el.contains(target));
        const node = item?.gridstackNode;
        const section = target.parentElement;
        if (!item || !node || !section || !item.clientWidth) continue;
        const style = getComputedStyle(section);
        const chrome =
          section.offsetHeight -
          section.clientHeight +
          parseFloat(style.paddingTop) +
          parseFloat(style.paddingBottom) +
          2 * instance.getMargin();
        const minH = Math.max(
          2,
          Math.ceil(
            (target.getBoundingClientRect().height + chrome) /
              instance.getCellHeight(true),
          ),
        );
        if (node.minH !== minH || (node.h ?? 0) < minH) {
          const h = node.h === node.minH ? minH : Math.max(node.h ?? 0, minH);
          instance.update(item, { minH, h });
        }
      }
    });
    container.current
      .querySelectorAll(".report-summary-content")
      .forEach((el) => observer.observe(el));
    instance.on("change", () => {
      if (instance.opts.staticGrid || instance.getColumn() !== 12) return;
      const positions = instance.getGridItems().map(({ gridstackNode: n }) => ({
        id: n?.id,
        x: n?.x,
        y: n?.y,
        w: n?.w,
        h: n?.h,
      }));
      localStorage.setItem(layoutKey, JSON.stringify(positions));
    });
    return () => {
      observer.disconnect();
      instance.destroy(false);
      grid.current = undefined;
    };
  }, [layoutKey, revision, identity, cellHeight, margin]);
  useLayoutEffect(() => {
    grid.current?.setStatic(!editing);
  }, [editing, revision, identity]);
  const toolbar = (
    <Space className={toolbarTarget ? undefined : "layout-toolbar"}>
      <LayoutSwitch checked={editing} onChange={setEditing} />
      {editing && (
        <Button
          onClick={() => {
            localStorage.removeItem(layoutKey);
            setEditing(false);
            setRevision((v) => v + 1);
          }}
        >
          {t("重置布局")}
        </Button>
      )}
    </Space>
  );
  return (
    <>
      {toolbarTarget ? createPortal(toolbar, toolbarTarget) : toolbar}
      <div
        className={"grid-stack report-layout" + (editing ? " is-editing" : "")}
        ref={container}
        key={revision}
      >
        {panels.map((p) => {
          const body = (
            <>
              {p.title && (
                <h2 className="panel-handle">
                  <span className="report-panel-title">
                    <span className="report-panel-icon" aria-hidden="true">
                      {p.icon ?? <ProfileOutlined />}
                    </span>
                    {p.title}
                  </span>
                  {p.subtitle && <small>{p.subtitle}</small>}
                  {p.headerAction && (
                    <span
                      className="panel-action"
                      onPointerDown={(e) => e.stopPropagation()}
                    >
                      {p.headerAction}
                    </span>
                  )}
                </h2>
              )}
              {p.content}
            </>
          );
          return (
            <div
              className="grid-stack-item"
              key={p.id}
              gs-id={p.id}
              gs-w={p.width}
              gs-h={p.height}
              gs-min-h={Math.min(p.height, 2)}
            >
              <section className="grid-stack-item-content">
                {p.fitSummary ? (
                  <div className="report-summary-content">{body}</div>
                ) : (
                  body
                )}
              </section>
            </div>
          );
        })}
      </div>
    </>
  );
}
