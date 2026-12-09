import { Button, Select, Space, Switch } from "antd";
import type { LiveLedger } from "./useLiveLedger";
import { downloadTable } from "./dealerTable";
import { exposureColumns } from "./tradingColumns";
import { t } from "../../i18n/locale";

export function LiveRiskToolbar({
  data,
  server,
  groups,
  book,
  auto,
  onServer,
  onGroups,
  onBook,
  onAuto,
}: {
  data: LiveLedger;
  server: string;
  groups: string[];
  book: string;
  auto: boolean;
  onServer: (v: string) => void;
  onGroups: (v: string[]) => void;
  onBook: (v: string) => void;
  onAuto: (v: boolean) => void;
}) {
  const rows = data.riskExposure;
  function selector(
    label: string,
    placeholder: string,
    value: string,
    values: string[],
    change: (v: string) => void,
  ) {
    return (
      <Select
        aria-label={t(label)}
        showSearch
        optionFilterProp="label"
        style={{ minWidth: label === "账户组" ? 170 : 105 }}
        value={value}
        onChange={change}
        options={[
          { value: "", label: t(placeholder) },
          ...values.map((v) => ({
            value: v,
            label:
              label === "A/B 分仓"
                ? v === "hybrid"
                  ? "Hybrid"
                  : v.toUpperCase()
                : v,
          })),
        ]}
      />
    );
  }
  return (
    <>
      <div className="table-toolbar">
        <Space wrap>
          {selector(
            "服务器",
            "全部服务器",
            server,
            data.scope.data?.servers ?? [],
            onServer,
          )}
          {selector(
            "账户组",
            "全部账户组",
            groups[0] ?? "",
            data.scope.data?.groups ?? [],
            (v) => onGroups(v ? [v] : []),
          )}
          {selector("A/B 分仓", "全部分仓", book, ["a", "b", "hybrid"], onBook)}
          {(server || groups.length > 0 || book) && (
            <Button
              onClick={() => {
                onServer("");
                onGroups([]);
                onBook("");
              }}
            >
              {t("重置")}
            </Button>
          )}
        </Space>
        <label className="report-layout-switch">
          <Switch size="small" checked={auto} onChange={onAuto} />
          {t("自动刷新")}
        </label>
        <Button
          disabled={!rows.length}
          onClick={() =>
            downloadTable(
              "risk-exposure",
              Object.entries(exposureColumns),
              rows,
            )
          }
        >
          {t("导出 CSV")}
        </Button>
        <Button onClick={data.refresh}>{t("刷新")}</Button>
      </div>
      <div className="risk-servers">
        <strong>{t("服务器状态")}</strong>
        {data.connections
          .filter((s) => !server || s.sourceName === server || s.name === server)
          .map((s) => (
            <span key={s.name}>
              <i
                className={
                  s.connected ? "server-online-dot" : "server-offline-dot"
                }
                role="img"
                aria-label={t(s.connected ? "在线" : "离线")}
              />{" "}
              {s.name}
            </span>
          ))}
      </div>
    </>
  );
}
