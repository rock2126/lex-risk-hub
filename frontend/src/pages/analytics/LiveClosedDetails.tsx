import {
  positionFields,
  positionCaptions,
  positionCell,
} from "./reportNumbers";
import { Button, Pagination } from "antd";
import { useState } from "react";
import { useResource } from "../../api/client";
import { apiUrl } from "../../api/mode";
import type { Page, Row } from "../../api/types";
import { Failure, ResultTable, accountPage } from "../../components/Results";
import { t } from "../../i18n/locale";
export default function LiveClosedDetails({
  query,
  server,
}: {
  query: string;
  server?: string;
}) {
  const [page, setPage] = useState(1);
  const path = "/mt5/closed",
    data = useResource<Page<Row>>(
      path + "?" + query + "&page=" + page + "&size=50",
    );
  const rows = (data.data?.rows ?? []).map((row) => ({
    ...row,
    server,
    group: row.groupName,
    direction: Number(row.action) === 1 ? "buy" : "sell",
    volume: Number(row.entryType) === 2 ? row.closedLots : row.lots,
    closeTimeUtc: row.dealTime,
    priceClose: row.price,
  }));
  return (
    <>
      <Failure error={data.error} retry={data.reload} />
      <Button href={apiUrl(path + "/csv?" + query)}>{t("导出 CSV")}</Button>
      <ResultTable
        preferenceKey="live-closed-tickets"
        rows={rows}
        fields={positionFields(true)}
        captions={positionCaptions(true)}
        formatCell={positionCell}
        loading={data.loading}
        cellLink={(k, r) => (k === "login" ? accountPage(r, "mt5") : undefined)}
      />
      <Pagination
        current={page}
        pageSize={50}
        showSizeChanger={false}
        onChange={setPage}
        total={data.data?.total ?? 0}
      />
    </>
  );
}
