import { Button, Input } from "antd";
import { useState } from "react";
import { useResource } from "../../api/client";
import { apiUrl, dataMode } from "../../api/mode";
import type { Page, Row } from "../../api/types";
import { Failure } from "../../components/Results";
import ReportLayout from "../../components/ReportLayout";
import { t } from "../../i18n/locale";
import {
  BalanceCards,
  BalanceDetails,
  balanceKinds,
  balanceRange,
  type CashFlow,
} from "./BalancePresentation";
import BalanceGroups from "./BalanceGroups";
import {
  emptyBalanceOptions,
  period,
  presets,
  queryFor,
  type BalanceOptions,
  type BalanceFilters,
} from "./balanceFilters";
import "./balanceReport.css";

const base = "/reports/hub-balance";
type Access = { readProfiles: boolean; writeProfiles: boolean };

function BalanceView({
  options,
  ...access
}: { options: BalanceOptions } & Access) {
  const defaults: BalanceFilters = {
    server: "",
    ...period("近 30 天", options),
    kind: "",
    currency: "",
    groups: [],
    book: "",
    login: "",
    comment: "",
    commentNot: "",
  };
  const [edits, setDraft] = useState<Partial<BalanceFilters>>({});
  const draft = { ...defaults, ...edits };
  const scoped = useResource<BalanceOptions>(
    draft.server
      ? base + "/options?" + new URLSearchParams({ server: draft.server })
      : null,
  );
  const groupOptions = draft.server
    ? (scoped.data?.groups ?? [])
    : options.groups;
  const [submitted, setApplied] = useState<BalanceFilters>();
  const applied = submitted ?? defaults;
  const [toolbarTarget, setToolbarTarget] = useState<HTMLDivElement | null>(
    null,
  );
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(1000);
  const [sort, setSort] = useState("dealTimeUtc");
  const [direction, setDirection] = useState<"asc" | "desc">("desc");
  const filters = queryFor(applied, dataMode() === "live");
  const totals = useResource<CashFlow[]>(
    options.asOf ? base + "/totals?" + filters : null,
  );
  const sorted = new URLSearchParams(filters);
  sorted.set("sort", sort);
  sorted.set("directionOrder", direction);
  const pageQuery = new URLSearchParams(sorted);
  pageQuery.set("page", String(page));
  pageQuery.set("size", String(pageSize));
  const rows = useResource<Page<Row>>(
    options.asOf ? base + "/rows?" + pageQuery : null,
  );
  const csv = new URLSearchParams(sorted);
  csv.set("layout", "console");

  function field<K extends keyof BalanceFilters>(
    key: K,
    value: BalanceFilters[K],
  ) {
    setDraft((prev) => ({ ...prev, [key]: value }));
  }
  function run(next: BalanceFilters) {
    if (!options.asOf) return;
    const selected = new Set(next.groups);
    const allSelected =
      selected.size > 0 &&
      selected.size === groupOptions.length &&
      groupOptions.every((group) => selected.has(group));
    const effective = allSelected ? { ...next, groups: [] } : next;
    if (
      page === 1 &&
      queryFor(effective, dataMode() === "live").toString() ===
        filters.toString()
    ) {
      totals.reload();
      rows.reload();
    }
    setPage(1);
    setApplied(effective);
  }
  function select(
    key: "server" | "currency" | "kind" | "book",
    title: string,
    values: string[][],
    all = "全部",
  ) {
    return (
      <label>
        {t(title)}
        <select
          aria-label={t(title)}
          value={draft[key]}
          onChange={(e) => {
            const value = e.target.value;
            if (key === "server")
              setDraft((prev) => ({ ...prev, server: value, groups: [] }));
            else field(key, value);
          }}
        >
          <option value="">{t(all)}</option>
          {values.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </label>
    );
  }
  return (
    <>
      <form
        className="panel balance-filters"
        onSubmit={(e) => {
          e.preventDefault();
          run(draft);
        }}
      >
        <div className="balance-filter-line">
          {select(
            "server",
            "服务器",
            options.servers.map((v) => [v, v]),
            "全部服务器",
          )}
          {(["fromAt", "toAt"] as const).map((key) => (
            <label key={key}>
              {t(key === "fromAt" ? "开始时间" : "结束时间")}
              <input
                type="datetime-local"
                required
                value={draft[key]}
                min={key === "toAt" ? draft.fromAt : undefined}
                max={key === "fromAt" ? draft.toAt : undefined}
                onChange={(e) => field(key, e.target.value)}
              />
            </label>
          ))}
          {select(
            "kind",
            "类型",
            Object.entries(balanceKinds).map(([v, l]) => [v, t(l)]),
          )}
          {select(
            "currency",
            "货币 / CCY",
            options.currencies.map((v) => [v, v]),
          )}
          <BalanceGroups
            key={draft.server}
            groups={groupOptions}
            error={scoped.error}
            retry={scoped.reload}
            selected={draft.groups}
            change={(g) => field("groups", g)}
            {...access}
          />
        </div>
        <div className="balance-filter-line">
          {select("book", "A/B Book", [
            ["a", "A Book - 100%"],
            ["b", "B Book - 0%"],
            ["hybrid", "Hybrid"],
          ])}
          {(
            [
              ["login", "账号 (Login)", "可填多个，逗号分隔"],
              ["comment", "备注包含", "如 TP,WD（逗号=任一）"],
              ["commentNot", "备注不包含", "如 ADJ,PRC（逗号=全排除）"],
            ] as const
          ).map(([key, title, hint]) => (
            <label key={key}>
              {t(title)}
              <Input
                value={draft[key]}
                placeholder={t(hint)}
                onChange={(e) => field(key, e.target.value)}
              />
            </label>
          ))}
          <Button type="primary" htmlType="submit" autoInsertSpace={false}>
            {t("查询")}
          </Button>
          {presets.map((preset) => (
            <Button
              key={preset}
              disabled={!options.asOf}
              onClick={() => {
                const next = { ...draft, ...period(preset, options) };
                setDraft(next);
                run(next);
              }}
            >
              {t(preset)}
            </Button>
          ))}
          <a
            className="balance-export"
            href={apiUrl(base + "/rows/csv?" + csv)}
            download
          >
            ⬇ {t("导出 CSV")}
          </a>
          <div ref={setToolbarTarget} />
        </div>
      </form>
      <Failure error={totals.error} retry={totals.reload} />
      <Failure error={rows.error} retry={rows.reload} />
      <ReportLayout
        name={dataMode() + "-balance-report"}
        toolbarTarget={toolbarTarget}
        cellHeight={46}
        margin={7}
        panels={[
          {
            id: "kpi",
            title: "",
            width: 12,
            height: 4,
            fitSummary: true,
            content: <BalanceCards totals={totals.data} />,
          },
          {
            id: "table",
            title: t("余额变化明细"),
            width: 12,
            height: 13,
            headerAction: rows.data && (
              <span>{balanceRange(rows.data.total, page, pageSize)}</span>
            ),
            content: (
              <BalanceDetails
                rows={rows.data?.rows ?? []}
                total={rows.data?.total ?? 0}
                page={page}
                pageSize={pageSize}
                loading={rows.loading}
                sort={sort}
                direction={direction}
                onSort={(key, dir) => {
                  setSort(key);
                  setDirection(dir);
                  setPage(1);
                }}
                onPage={(p, size) => {
                  setPage(p);
                  setPageSize(size);
                }}
              />
            ),
          },
        ]}
      />
    </>
  );
}

export default function BalanceReport(access: Access) {
  const options = useResource<BalanceOptions>(base + "/options");
  return (
    <div className="balance-report">
      <div className="balance-heading">
        <h1>{t("余额变化")}</h1>
        <span>{t("出入金 / 信用调整明细（时间为服务器时间）")}</span>
      </div>
      <Failure error={options.error} retry={options.reload} />
      <BalanceView options={options.data ?? emptyBalanceOptions} {...access} />
    </div>
  );
}
