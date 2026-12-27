import { ProgressiveRows } from "./ProgressiveRows";
import { t } from "../i18n/locale";
import {
  Alert,
  Button,
  Descriptions,
  Drawer,
  Empty,
  Spin,
  Table,
  Checkbox,
  Popover,
} from "antd";
import { useContext, useState, type ReactNode } from "react";
import { TradingReportContext } from "./TradingReportContext";
import type { Row } from "../api/types";
import { label } from "../labels";
import { reconnectingMessage, unavailableMessage } from "../api/client";

export function Failure({
  error,
  retry,
}: {
  error?: string;
  retry?: () => void;
}) {
  if (error === reconnectingMessage())
    return (
      <div className="network-status" role="status">
        {error}
      </div>
    );
  if (error === unavailableMessage())
    return (
      <div className="network-status" role="status">
        {error}
        {retry && (
          <Button size="small" type="link" onClick={retry}>
            {t("刷新")}
          </Button>
        )}
      </div>
    );
  return error ? (
    <div className="request-failure">
      <Alert
        type="error"
        showIcon
        message={error}
        action={
          retry && (
            <Button size="small" type="link" onClick={retry}>
              {t("重试")}
            </Button>
          )
        }
      />
    </div>
  ) : null;
}
const plainNumber = new Intl.NumberFormat("zh-CN", {
  maximumFractionDigits: 8,
  useGrouping: false,
});
export function display(value: unknown, field?: string): string {
  if (field && /book/i.test(field) && String(value).toLowerCase() === "hybrid")
    return "Hybrid";
  if (value === null || value === undefined || value === "") return "—";
  if (typeof value === "number") return plainNumber.format(value);
  if (typeof value === "boolean") return value ? t("是") : t("否");
  if (typeof value === "object") return JSON.stringify(value, null, 2);
  return String(value);
}
export function Detail({ row, onClose }: { row?: Row; onClose: () => void }) {
  return (
    <Drawer
      title={t("记录明细")}
      width="min(640px,100vw)"
      open={!!row}
      onClose={onClose}
    >
      <Descriptions
        column={1}
        bordered
        size="small"
        items={Object.entries(row || {}).map(([key, value]) => ({
          key,
          label: label(key),
          children: <span className="value">{display(value, key)}</span>,
        }))}
      />
    </Drawer>
  );
}
// Trading reports link to business pages or expand an aggregate in place.

export function accountPage(row: Row, platform?: string) {
  if (!/^\d{1,20}$/.test(String(row.login))) return undefined;
  const query = new URLSearchParams({ login: String(row.login) });
  if (row.server) query.set("server", String(row.server));
  if (platform) query.set("platform", platform);
  return "#/hub-account?" + query;
}

export function ResultTable({
  rows,
  fields,
  preferenceKey,
  expansion,
  cellLink,
  captions,
  rowClassName,
  formatCell,
  columnActions,
  toolbarLeading,
  pageSize,
  onSort,
  sort,
  showDetail = true,
  loading,
}: {
  pageSize?: number;
  rows: Row[];
  fields: string[];
  preferenceKey?: string;
  cellLink?: (key: string, row: Row) => string | undefined;
  captions?: Record<string, string>;
  rowClassName?: (row: Row) => string;
  formatCell?: (key: string, value: unknown, row: Row) => ReactNode;
  columnActions?: ReactNode;
  toolbarLeading?: ReactNode;
  expansion?: {
    field: string;
    render: (row: Row) => ReactNode;
    onOpen?: (row: Row) => void;
  };
  onSort?: (key: string, order: "asc" | "desc") => void;
  sort?: { key: string; order: "asc" | "desc" };
  showDetail?: boolean;
  loading: boolean;
}) {
  const trading = useContext(TradingReportContext);
  const [selected, setSelected] = useState<Row>();
  const storageKey = "lex:columns:" + preferenceKey;
  const [hidden, setHidden] = useState<string[]>(() => {
    if (!preferenceKey) return [];
    try {
      const stored = JSON.parse(localStorage.getItem(storageKey) ?? "[]");
      return Array.isArray(stored)
        ? stored.filter((k): k is string => typeof k === "string")
        : [];
    } catch {
      return [];
    }
  });
  const visible = fields.filter((key) => !hidden.includes(key));
  function selectColumns(selected: string[]) {
    if (!selected.length) return;
    const next = fields.filter((key) => !selected.includes(key));
    setHidden(next);
    localStorage.setItem(storageKey, JSON.stringify(next));
  }
  const identifierFields = new Set([
    "login",
    "ticket",
    "positionId",
    "order",
    "clientId",
  ]);
  const columns = (visible.length ? visible : fields).map((key) => ({
    title: captions?.[key] ?? label(key),
    key,
    dataIndex: key,
    ...(onSort
      ? {
          sorter: true,
          sortOrder:
            sort?.key === key
              ? sort.order === "asc"
                ? ("ascend" as const)
                : ("descend" as const)
              : null,
        }
      : {}),
    ellipsis: !trading,
    width: trading ? undefined : 150,
    align:
      trading &&
      !identifierFields.has(key) &&
      typeof rows.find((r) => r[key] != null)?.[key] === "number"
        ? ("right" as const)
        : ("left" as const),
    render: (value: unknown, row: Row) => {
      const href = cellLink?.(key, row);
      const text = formatCell?.(key, value, row) ?? display(value, key);
      if (href)
        return (
          <a href={href} onClick={(event) => event.stopPropagation()}>
            {text}
          </a>
        );
      if (typeof value === "object" && value !== null) {
        return trading ? (
          <details>
            <summary>{t("查看明细")}</summary>
            <pre>{text}</pre>
          </details>
        ) : (
          t("查看明细")
        );
      }
      return text;
    },
  }));
  return (
    <>
      {preferenceKey && fields.length > 0 && (
        <div
          className={
            columnActions
              ? "column-options eod-column-actions"
              : "column-options"
          }
        >
          {toolbarLeading}
          <Popover
            trigger="click"
            placement={columnActions ? "bottomLeft" : "bottomRight"}
            arrow={!columnActions}
            content={
              <div
                className={
                  columnActions ? "column-list eod-column-menu" : "column-list"
                }
              >
                {columnActions && (
                  <Button
                    type="link"
                    size="small"
                    onClick={() => selectColumns(fields)}
                  >
                    {t("全部显示")}
                  </Button>
                )}
                <Checkbox.Group
                  value={visible.length ? visible : fields}
                  onChange={selectColumns}
                  options={fields.map((key) => ({
                    value: key,
                    label: captions?.[key] ?? label(key),
                  }))}
                />
                {columnActions ? (
                  <small>
                    {t("保存在本浏览器。导出 CSV 始终包含全部列。")}
                  </small>
                ) : (
                  <Button size="small" onClick={() => selectColumns(fields)}>
                    {t("恢复全部列")}
                  </Button>
                )}
              </div>
            }
          >
            <Button size={columnActions ? "middle" : "small"}>
              {columnActions ? t("列显示") + " ▾" : t("显示列")}
            </Button>
          </Popover>
          {columnActions}
        </div>
      )}
      {trading && columnActions && loading && !rows.length ? (
        <Spin />
      ) : trading &&
      columnActions &&
      onSort &&
      !expansion &&
      !pageSize &&
      rows.length > 0 ? (
        <div
          className="symbol-table position-scroll"
          tabIndex={0}
          aria-busy={loading}
        >
          <table>
            <thead>
              <tr>
                {columns.map(({ key, title, align, sortOrder }) => (
                  <th
                    key={key}
                    scope="col"
                    data-numeric={align === "right"}
                    aria-sort={
                      sortOrder === "ascend"
                        ? "ascending"
                        : sortOrder === "descend"
                          ? "descending"
                          : "none"
                    }
                  >
                    <button
                      type="button"
                      onClick={() =>
                        onSort(
                          sortOrder === "descend" ? "" : key,
                          sortOrder === "ascend" ? "desc" : "asc",
                        )
                      }
                    >
                      {title}{" "}
                      {sortOrder === "ascend"
                        ? "▲"
                        : sortOrder === "descend"
                          ? "▼"
                          : "↕"}
                    </button>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <ProgressiveRows count={rows.length} batch={50}>
                {(index) => {
                  const row = rows[index];
                  return (
                    <tr
                      key={index}
                      data-row-key={index}
                      className={rowClassName?.(row)}
                    >
                      {columns.map(({ key, align, render }) => (
                        <td key={key} data-numeric={align === "right"}>
                          {render(row[key], row)}
                        </td>
                      ))}
                    </tr>
                  );
                }}
              </ProgressiveRows>
            </tbody>
          </table>
        </div>
      ) : (
        <Table
          size="small"
          rowClassName={rowClassName}
          loading={loading}
          rowKey={expansion?.field ?? "index"}
          expandable={
            expansion && {
              expandedRowRender: expansion.render,
              expandRowByClick: true,
              onExpand: (open, row) => {
                if (open) expansion.onOpen?.(row);
              },
            }
          }
          onChange={(_, __, sorter) => {
            if (!onSort || Array.isArray(sorter)) return;
            onSort(
              sorter.order ? String(sorter.columnKey) : "",
              sorter.order === "descend" ? "desc" : "asc",
            );
          }}
          pagination={
            pageSize
              ? { pageSize, hideOnSinglePage: true, showSizeChanger: false }
              : false
          }
          locale={{ emptyText: <Empty description={t("没有匹配的记录")} /> }}
          scroll={
            columnActions ? { x: "max-content", y: 360 } : { x: "max-content" }
          }
          columns={
            expansion || trading || !showDetail
              ? columns
              : [
                  {
                    title: "",
                    key: "detail",
                    fixed: "left",
                    width: 62,
                    render: (_, item) => (
                      <Button
                        type="link"
                        size="small"
                        onClick={() => setSelected(rows[item.index])}
                      >
                        {t("明细")}
                      </Button>
                    ),
                  },
                  ...columns,
                ]
          }
          dataSource={rows.map((row, index) => ({ ...row, index }))}
        />
      )}
      {!trading && showDetail && (
        <Detail row={selected} onClose={() => setSelected(undefined)} />
      )}
    </>
  );
}
