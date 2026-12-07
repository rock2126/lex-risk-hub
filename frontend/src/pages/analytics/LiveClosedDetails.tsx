import { Button, Pagination } from "antd";
import { useState } from "react";
import { useResource } from "../../api/client";
import { apiUrl } from "../../api/mode";
import type { Page, Row } from "../../api/types";
import { Failure, ResultTable, accountPage } from "../../components/Results";
import { t } from "../../i18n/locale";
export default function LiveClosedDetails({ query }: { query: string }) {
  const [page, setPage] = useState(1);
  const path = "/mt5/closed",
    data = useResource<Page<Row>>(
      path + "?" + query + "&page=" + page + "&size=50",
    );
  const rows = data.data?.rows ?? [];
  return (
    <>
      <Failure error={data.error} retry={data.reload} />
      <Button href={apiUrl(path + "/csv?" + query)}>{t("导出 CSV")}</Button>
      <ResultTable
        preferenceKey="live-closed-tickets"
        rows={rows}
        fields={Object.keys(rows[0] ?? {})}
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
