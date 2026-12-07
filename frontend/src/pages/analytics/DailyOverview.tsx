import { useState } from "react";
import { Button, Input, Space } from "antd";
import { apiUrl } from "../../api/mode";
import { useResource } from "../../api/client";
import type { Row, Page } from "../../api/types";
import { Failure } from "../../components/Results";
import ReportLayout from "../../components/ReportLayout";
import { t } from "../../i18n/locale";
import { dailyPanels } from "./dailyPanels";
import ScopeSelect, { allScope } from "./ScopeSelect";
import { periodEnding, presets, type Preset } from "./period";

const base = "/reports/hub-daily/series";
const names: Record<Preset, string> = {
  today: "今天",
  three: "近三日",
  week: "本周",
  month: "本月",
  seven: "近七日",
  thirty: "近三十日",
};
type Period = { from: string; to: string };
export default function DailyOverview() {
  const anchor = useResource<Page<Row>>(
    "/reports/hub-daily/rows?sort=date&directionOrder=desc&size=1",
  );
  const end = String(anchor.data?.rows[0]?.date ?? "");
  return (
    <>
      <Failure error={anchor.error} retry={anchor.reload} />
      <DailySeries end={end} />
    </>
  );
}
function DailySeries({ end }: { end: string }) {
  const initial = end ? periodEnding(end, "seven") : { from: "", to: "" };
  const [applied, setPeriod] = useState<Period>();
  const [edit, setDraft] = useState<Period>();
  const period = applied ?? initial,
    draft = edit ?? initial;
  const [scope, setScope] = useState(allScope);
  const query = new URLSearchParams({
    ...period,
    scope,
    sort: "date",
    directionOrder: "desc",
  });
  const data = useResource<Row[]>(
    period.from && period.to ? base + "?" + query : null,
  );
  const [server, group, selectedBook] = JSON.parse(scope);
  function bookPeriod(book: string) {
    const params = new URLSearchParams(query);
    params.set("scope", JSON.stringify([server, group, book]));
    return !period.from || !period.to || selectedBook
      ? null
      : base + "?" + params;
  }
  const bookA = useResource<Row[]>(bookPeriod("a"));
  const bookB = useResource<Row[]>(bookPeriod("b"));
  function bookVolume(day: Row, book: string, breakdown?: Row[]) {
    if (selectedBook === book) return day.volumeUsd;
    if (selectedBook && selectedBook !== "hybrid") return 0;
    return breakdown?.find((row) => row.date === day.date)?.volumeUsd ?? null;
  }
  const rows: Row[] = (data.data ?? []).map((day) => ({
    ...day,
    executions: day.trades,
    volumeAUsd: bookVolume(day, "a", bookA.data),
    volumeBUsd: bookVolume(day, "b", bookB.data),
  }));
  function choose(p: Period) {
    setDraft(p);
    setPeriod(p);
  }
  return (
    <>
      <form
        className="dealer-query"
        onSubmit={(e) => {
          e.preventDefault();
          setPeriod(draft);
        }}
      >
        <ScopeSelect value={scope} onChange={setScope} />
        <label>
          {t("起始日期")}
          <Input
            type="date"
            required
            max={draft.to}
            value={draft.from}
            onChange={(e) => setDraft({ ...draft, from: e.target.value })}
          />
        </label>
        <label>
          {t("截止日期")}
          <Input
            type="date"
            required
            min={draft.from}
            value={draft.to}
            onChange={(e) => setDraft({ ...draft, to: e.target.value })}
          />
        </label>
        <Button type="primary" htmlType="submit">
          {t("查询")}
        </Button>
        <Space wrap>
          {presets.map((k) => (
            <Button
              key={k}
              aria-label={t(names[k])}
              size="small"
              disabled={!end}
              onClick={() => choose(periodEnding(end, k))}
            >
              {t(names[k])}
            </Button>
          ))}
        </Space>
        <Button href={apiUrl(base + "/csv?layout=console&" + query)}>
          {t("导出 CSV")}
        </Button>
      </form>
      <Failure error={data.error} retry={data.reload} />
      <ReportLayout
        name="demo-daily"
        panels={dailyPanels(rows, !end || data.loading)}
      />
    </>
  );
}
